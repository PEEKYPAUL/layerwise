"""STEP import and export through OpenCascade (the `OCP` module from the cadquery-ocp wheel).

`read_step` reads the file into a B-rep shape. `tessellate` turns a shape into a single triangle mesh plus
the per-face metadata (surface type, axis, radius) that lets the rules reason about real holes and fillets.
The shape itself stays on the LoadedModel (see loader.py) so it can be edited, re-tessellated and written
back out: `transform_shape`, `brep_faces`, `check_shape` and `write_step` are the pieces for that.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import trimesh

from layerwise.model.loader import FaceInfo

# Tessellation quality: linear deflection in mm, angular deflection in radians. 0.25 rad meshed a curved skin in
# strips up to 14 degrees of slope wide, so a 13-degree amber band came out as a saw-tooth of whole triangles
# (Paul's cowl, 29/10/2026); 0.10 costs about twice the triangles and keeps the bands' edges honest.
LINEAR_DEFLECTION = 0.05
ANGULAR_DEFLECTION = 0.10


def _static(cls, name: str):
    """OCP exposes static methods as Name_s in some builds and Name in others."""
    return getattr(cls, name + "_s", None) or getattr(cls, name)


def _ocp():
    try:
        import OCP  # noqa: F401
    except ImportError as exc:  # pragma: no cover
        raise ImportError("STEP support needs the cadquery-ocp package (pip install cadquery-ocp)") from exc
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepGProp import BRepGProp
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.GeomAbs import (GeomAbs_BezierSurface, GeomAbs_BSplineSurface, GeomAbs_Cone,
                             GeomAbs_Cylinder, GeomAbs_Plane, GeomAbs_Sphere, GeomAbs_SurfaceOfRevolution,
                             GeomAbs_Torus)
    from OCP.gp import gp_Trsf
    from OCP.GProp import GProp_GProps
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Reader, STEPControl_Writer
    from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED, TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS
    return locals()


# ---- reading ---------------------------------------------------------------------------------

def read_step(path: Path) -> tuple[object, list[str]]:
    """Read a STEP file into one OpenCascade shape (several roots are compounded into one)."""
    o = _ocp()
    notes: list[str] = []
    reader = o["STEPControl_Reader"]()
    status = reader.ReadFile(str(path))
    if status != o["IFSelect_RetDone"]:
        raise ValueError("OpenCascade could not read this STEP file")
    n_roots = reader.TransferRoots()
    if n_roots == 0:
        raise ValueError("STEP file contains no transferable shapes")
    shape = reader.OneShape()
    if n_roots > 1:
        notes.append(f"STEP file had {n_roots} root shapes; they were merged into one model.")
    return _solids_only(shape, notes), notes


def _solids_only(shape, notes: list[str]):
    """The solid(s) alone, out of whatever else the file wrapped them with.

    A Creo AP242 export (Paul's 800 x 600 panel, 07/12/2026) arrives as a compound holding the solid and a second,
    empty compound of presentation curves. The kernel's booleans refuse to FUSE anything into a compound of mixed
    dimension (BOPAlgo_AlertBOPNotAllowed, every fix option "could not build") while a CUT quietly works, so the
    checks all passed and only Scan and fix failed. One solid becomes the model as a bare solid, as the cowl was;
    several stay together in a compound of solids only; a file with no solid at all is left as it came.
    """
    from OCP.BRep import BRep_Builder
    from OCP.TopAbs import TopAbs_COMPOUND, TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS_Compound
    if shape.ShapeType() != TopAbs_COMPOUND:
        return shape
    solids = []
    ex = TopExp_Explorer(shape, TopAbs_SOLID)
    while ex.More():
        solids.append(ex.Current())
        ex.Next()
    if not solids:
        return shape
    if len(solids) == 1:
        return solids[0]
    comp = TopoDS_Compound()
    b = BRep_Builder()
    b.MakeCompound(comp)
    for sol in solids:
        b.Add(comp, sol)
    notes.append(f"STEP file holds {len(solids)} solids.")
    return comp


# ---- tessellation ----------------------------------------------------------------------------

def tessellate(shape) -> tuple[trimesh.Trimesh, np.ndarray, dict[int, FaceInfo]]:
    """Triangulate every face of the shape into one mesh.

    Returns the mesh, one B-rep face index per triangle, and a FaceInfo per face. Face indices count
    every face the explorer visits (including any that failed to triangulate), so they line up with
    `brep_faces(shape)`.
    """
    o = _ocp()
    o["BRepMesh_IncrementalMesh"](shape, LINEAR_DEFLECTION, False, ANGULAR_DEFLECTION, True)

    type_names = {
        o["GeomAbs_Plane"]: "plane",
        o["GeomAbs_Cylinder"]: "cylinder",
        o["GeomAbs_Cone"]: "cone",
        o["GeomAbs_Sphere"]: "sphere",
        o["GeomAbs_Torus"]: "torus",
        o["GeomAbs_SurfaceOfRevolution"]: "revolution",
        o["GeomAbs_BezierSurface"]: "bezier",
        o["GeomAbs_BSplineSurface"]: "bspline",
    }

    all_vertices: list[np.ndarray] = []
    all_faces: list[np.ndarray] = []
    all_face_ids: list[np.ndarray] = []
    faces: dict[int, FaceInfo] = {}
    offset = 0

    explorer = o["TopExp_Explorer"](shape, o["TopAbs_FACE"])
    face_index = 0
    while explorer.More():
        face = _static(o["TopoDS"], "Face")(explorer.Current())
        explorer.Next()
        loc = o["TopLoc_Location"]()
        tri = _static(o["BRep_Tool"], "Triangulation")(face, loc)
        if tri is None:
            face_index += 1
            continue
        trsf = loc.Transformation()
        n_nodes = tri.NbNodes()
        n_tris = tri.NbTriangles()
        verts = np.empty((n_nodes, 3), dtype=np.float64)
        for i in range(1, n_nodes + 1):
            p = tri.Node(i).Transformed(trsf)
            verts[i - 1] = (p.X(), p.Y(), p.Z())
        tris = np.empty((n_tris, 3), dtype=np.int64)
        reversed_face = face.Orientation() == o["TopAbs_REVERSED"]
        for i in range(1, n_tris + 1):
            a, b, c = tri.Triangle(i).Get()
            if reversed_face:
                tris[i - 1] = (a - 1, c - 1, b - 1)
            else:
                tris[i - 1] = (a - 1, b - 1, c - 1)

        # Surface metadata
        adaptor = o["BRepAdaptor_Surface"](face)
        stype = type_names.get(adaptor.GetType(), "other")
        info = FaceInfo(index=face_index, surface=stype)
        try:
            if stype == "plane":
                pl = adaptor.Plane()
                d = pl.Axis().Direction()
                nrm = np.array([d.X(), d.Y(), d.Z()])
                if reversed_face:
                    nrm = -nrm
                info.normal = nrm
            elif stype in ("cylinder", "cone", "torus"):
                geom = adaptor.Cylinder() if stype == "cylinder" else adaptor.Cone() if stype == "cone" else adaptor.Torus()
                ax = geom.Axis()
                d, lp = ax.Direction(), ax.Location()
                info.axis = np.array([d.X(), d.Y(), d.Z()])
                info.location = np.array([lp.X(), lp.Y(), lp.Z()])
                if stype == "cylinder":
                    info.radius = float(geom.Radius())
                elif stype == "torus":
                    info.radius = float(geom.MinorRadius())
                    info.major = float(geom.MajorRadius())
            elif stype == "revolution":
                # A profile curve swept round an axis (CATIA writes blended shells this way): axis + a point on it
                ax = adaptor.AxeOfRevolution()
                d, lp = ax.Direction(), ax.Location()
                info.axis = np.array([d.X(), d.Y(), d.Z()])
                info.location = np.array([lp.X(), lp.Y(), lp.Z()])
            elif stype == "sphere":
                sp = adaptor.Sphere()
                lp = sp.Location()
                info.location = np.array([lp.X(), lp.Y(), lp.Z()])
                info.radius = float(sp.Radius())
        except Exception:
            pass
        props = o["GProp_GProps"]()
        _static(o["BRepGProp"], "SurfaceProperties")(face, props)
        info.area = float(props.Mass())
        faces[face_index] = info

        all_vertices.append(verts)
        all_faces.append(tris + offset)
        all_face_ids.append(np.full(n_tris, face_index, dtype=np.int64))
        offset += n_nodes
        face_index += 1

    if not all_faces:
        raise ValueError("STEP tessellation produced no triangles")

    mesh = trimesh.Trimesh(vertices=np.vstack(all_vertices), faces=np.vstack(all_faces), process=False)
    face_ids = np.concatenate(all_face_ids)

    # Merge the duplicated vertices along face boundaries so adjacency works, keeping triangle order.
    mesh.merge_vertices()
    return mesh, face_ids, faces


# ---- working on the shape --------------------------------------------------------------------

def brep_faces(shape) -> list:
    """Every face of the shape in explorer order, so list index == FaceInfo.index."""
    o = _ocp()
    out = []
    explorer = o["TopExp_Explorer"](shape, o["TopAbs_FACE"])
    while explorer.More():
        out.append(_static(o["TopoDS"], "Face")(explorer.Current()))
        explorer.Next()
    return out


def transform_shape(shape, matrix: np.ndarray):
    """Apply a rigid 4x4 (rotation + translation) to the shape.

    The geometry is shared, only the shape's location changes, so this is cheap and keeps any
    triangulation. A matrix with scale or shear is refused by the kernel (ValueError here).
    """
    o = _ocp()
    m = np.asarray(matrix, dtype=float)
    trsf = o["gp_Trsf"]()
    try:
        trsf.SetValues(*(float(v) for v in m[:3, :4].ravel()))
    except Exception as exc:
        raise ValueError("Only rotations and translations can be applied to a B-rep shape") from exc
    return o["BRepBuilderAPI_Transform"](shape, trsf, False).Shape()


def check_shape(shape) -> tuple[bool, int]:
    """(valid, number of solids): the kernel's own topology check plus a solid count."""
    o = _ocp()
    valid = bool(o["BRepCheck_Analyzer"](shape).IsValid())
    n_solids = 0
    explorer = o["TopExp_Explorer"](shape, o["TopAbs_SOLID"])
    while explorer.More():
        n_solids += 1
        explorer.Next()
    return valid, n_solids


def write_step(shape, path: Path) -> None:
    """Write the shape as an AP214 STEP file in millimetres."""
    o = _ocp()
    writer = o["STEPControl_Writer"]()
    _static(o["Interface_Static"], "SetCVal")("write.step.schema", "AP214")
    _static(o["Interface_Static"], "SetCVal")("write.step.unit", "MM")
    if writer.Transfer(shape, o["STEPControl_AsIs"]) != o["IFSelect_RetDone"]:
        raise ValueError("OpenCascade could not translate the shape for STEP export")
    if writer.Write(str(path)) != o["IFSelect_RetDone"]:
        raise ValueError(f"OpenCascade could not write {path}")
