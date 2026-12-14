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
    several stay together in a compound of solids only; a file with no solid at all goes to `_solid_from_skin`.
    """
    from OCP.BRep import BRep_Builder
    from OCP.TopAbs import TopAbs_COMPOUND, TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS_Compound
    solids = []
    ex = TopExp_Explorer(shape, TopAbs_SOLID)
    while ex.More():
        solids.append(ex.Current())
        ex.Next()
    if not solids:
        return _solid_from_skin(shape, notes)
    if shape.ShapeType() != TopAbs_COMPOUND:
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


SEW_TOLERANCES = (1e-3, 1e-2, 0.05)     # mm, tried in turn: the tightest that leaves no free edge wins
MAX_GAPS = 200                          # more holes in a skin than this is a surface model, not a leaky solid
SKIN_NOTE = ("This STEP file holds a surface skin, not a solid, and it could not be closed into one{why}. The checks "
             "run on the skin; Scan and Fix needs a solid body, so re-export the part from CAD as a solid.")


def solids_of(shape) -> list:
    """Every solid of the shape, in explorer order (a part and the support bodies standing beside it)."""
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    out = []
    ex = TopExp_Explorer(shape, TopAbs_SOLID)
    while ex.More():
        out.append(ex.Current())
        ex.Next()
    return out


def compound_of(shapes: list):
    """One compound holding these shapes, in this order."""
    from OCP.BRep import BRep_Builder
    from OCP.TopoDS import TopoDS_Compound
    comp = TopoDS_Compound()
    b = BRep_Builder()
    b.MakeCompound(comp)
    for s in shapes:
        b.Add(comp, s)
    return comp


def count_solids(shape) -> int:
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    n = 0
    ex = TopExp_Explorer(shape, TopAbs_SOLID)
    while ex.More():
        n += 1
        ex.Next()
    return n


def _solid_from_skin(shape, notes: list[str]):
    """A file that holds faces but no solid, closed into a solid when its skin can be made watertight.

    Paul's filter housing (10/12/2026, a SpinFire / HOOPS Exchange AP203 export) arrives as ONE open shell of 1,711
    faces: the translator dropped eight narrow curved strips, so nothing bounds a volume. The checks ran on the
    skin's triangles and looked right, and every Scan and Fix option failed with "the edit left 0 solids instead of
    one", because a boolean on a shell has no material to cut. Here each closed loop of free edges gets a patch (a
    plane where the loop is flat, else a surface filled to its edges), everything is sewn, and each closed shell
    becomes a solid. Anything that will not close is left as it came, with a note that says why Scan and Fix cannot
    work on it.
    """
    from OCP.BRep import BRep_Builder
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepFill import BRepFill_Filling
    from OCP.BRepGProp import BRepGProp
    from OCP.GeomAbs import GeomAbs_C0
    from OCP.GProp import GProp_GProps
    from OCP.ShapeAnalysis import ShapeAnalysis_FreeBounds
    from OCP.ShapeFix import ShapeFix_Solid
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_SHELL, TopAbs_WIRE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS, TopoDS_Compound

    def each(s, kind):
        ex = TopExp_Explorer(s, kind)
        while ex.More():
            yield ex.Current()
            ex.Next()

    if next(each(shape, TopAbs_FACE), None) is None:
        return shape                                   # curves or points only: nothing to close
    try:
        bounds = ShapeAnalysis_FreeBounds(shape, False)
        gaps = [_static(TopoDS, "Wire")(w) for w in each(bounds.GetClosedWires(), TopAbs_WIRE)]
        n_open = sum(1 for _ in each(bounds.GetOpenWires(), TopAbs_WIRE))
        if len(gaps) > MAX_GAPS:
            notes.append(SKIN_NOTE.format(why=f" ({len(gaps)} openings)"))
            return shape
        patches = []
        for wire in gaps:
            flat = BRepBuilderAPI_MakeFace(wire, True)
            if flat.IsDone():
                patches.append(flat.Face())
                continue
            fill = BRepFill_Filling()
            for e in each(wire, TopAbs_EDGE):
                fill.Add(_static(TopoDS, "Edge")(e), GeomAbs_C0)
            fill.Build()
            if fill.IsDone():
                patches.append(fill.Face())
        for tol in SEW_TOLERANCES:
            sew = BRepBuilderAPI_Sewing(tol)
            sew.Add(shape)
            for p in patches:
                sew.Add(p)
            sew.Perform()
            sewn = sew.SewedShape()
            shells = list(each(sewn, TopAbs_SHELL))
            if sew.NbFreeEdges() or not shells:
                continue
            solids = []
            for sh in shells:
                fix = ShapeFix_Solid(BRepBuilderAPI_MakeSolid(_static(TopoDS, "Shell")(sh)).Solid())
                fix.Perform()
                solid = fix.Solid()
                props = GProp_GProps()
                _static(BRepGProp, "VolumeProperties")(solid, props)
                if props.Mass() < 0:
                    solid = solid.Reversed()
                solids.append(solid)
            if len(solids) == 1:
                out = solids[0]
            else:
                out = TopoDS_Compound()
                b = BRep_Builder()
                b.MakeCompound(out)
                for sol in solids:
                    b.Add(out, sol)
            if not BRepCheck_Analyzer(out).IsValid():
                continue
            if gaps:
                notes.append(f"The STEP file held a surface skin with {len(gaps)} small opening"
                             f"{'s' if len(gaps) != 1 else ''}, not a solid. They were patched and the skin closed into "
                             "a solid, so the checks and Scan and Fix work on it.")
            else:
                notes.append("The STEP file held a closed surface skin, not a solid. It was made into a solid, so the "
                             "checks and Scan and Fix work on it.")
            return out
        left = f" ({n_open} open edge run{'s' if n_open != 1 else ''})" if n_open else ""
        notes.append(SKIN_NOTE.format(why=left))
    except Exception as exc:
        notes.append(SKIN_NOTE.format(why=f" ({exc.__class__.__name__})"))
    return shape


# ---- tessellation ----------------------------------------------------------------------------

def tessellate(shape) -> tuple[trimesh.Trimesh, np.ndarray, dict[int, FaceInfo]]:
    """Triangulate every face of the shape into one mesh.

    Returns the mesh, one B-rep face index per triangle, and a FaceInfo per face. Face indices count
    every face the explorer visits (including any that failed to triangulate), so they line up with
    `brep_faces(shape)`.

    A face's triangles are read out of the kernel once. Reading them is a Python loop over every node and every
    triangle (2.5 s for the trim's quarter of a million), and a fix changes a handful of faces: the kernel hands
    the rest back with the very triangulation they had, the mesher leaves those alone, and so their arrays and
    their surface data are taken from the last shape that was tessellated in this process (`_FACE_CACHE`). What
    says a face is unchanged is its triangulation being the same object, at the same place, the same way round.
    """
    global _FACE_CACHE
    from dataclasses import replace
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
    seen: dict[int, tuple] = {}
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
        reversed_face = face.Orientation() == o["TopAbs_REVERSED"]
        plain = bool(loc.IsIdentity())
        trsf = loc.Transformation()
        where = None if plain else tuple(round(trsf.Value(r, c), 12) for r in (1, 2, 3) for c in (1, 2, 3, 4))
        n_nodes = tri.NbNodes()
        n_tris = tri.NbTriangles()
        hit = _FACE_CACHE.get(id(tri))
        if (hit is not None and hit[0] is tri and hit[1] == reversed_face and hit[2] == where
                and (hit[6] is None or hit[6] == n_nodes) and len(hit[4]) == n_tris):
            verts, tris, info = hit[3], hit[4], replace(hit[5], index=face_index)
        else:
            verts = np.empty((n_nodes, 3), dtype=np.float64)
            node = tri.Node
            if plain:
                for i in range(1, n_nodes + 1):
                    p = node(i)
                    verts[i - 1] = (p.X(), p.Y(), p.Z())
            else:
                for i in range(1, n_nodes + 1):
                    p = node(i).Transformed(trsf)
                    verts[i - 1] = (p.X(), p.Y(), p.Z())
            tris = np.empty((n_tris, 3), dtype=np.int64)
            triangle = tri.Triangle
            for i in range(1, n_tris + 1):
                tris[i - 1] = triangle(i).Get()
            tris -= 1
            if reversed_face:
                tris = tris[:, [0, 2, 1]]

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
            # The face's area, off its own triangles. (The kernel's exact integral, BRepGProp, cost 1.3 s of every
            # load of the trim for a number only the draft fix reads, to tell a chamfer from a wall.)
            if n_tris:
                p = verts[tris]
                info.area = float(np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1).sum() / 2.0)
        faces[face_index] = info
        seen[id(tri)] = (tri, reversed_face, where, verts, tris, replace(info), hit[6] if hit is not None and hit[3] is verts else n_nodes)

        all_vertices.append(verts)
        all_faces.append(tris + offset)
        all_face_ids.append(np.full(n_tris, face_index, dtype=np.int64))
        offset += len(verts)                 # (a seeded face can have fewer vertices than the kernel has nodes)
        face_index += 1

    _FACE_CACHE = seen                       # the faces of this shape only: one model's worth of memory
    if not all_faces:
        raise ValueError("STEP tessellation produced no triangles")

    mesh = trimesh.Trimesh(vertices=np.vstack(all_vertices), faces=np.vstack(all_faces), process=False)
    face_ids = np.concatenate(all_face_ids)

    # Merge the duplicated vertices along face boundaries so adjacency works, keeping triangle order.
    mesh.merge_vertices()
    return mesh, face_ids, faces


_FACE_CACHE: dict[int, tuple] = {}       # id(triangulation) -> (it, reversed, where, vertices, triangles, FaceInfo,
                                         #                        its node count, or None when seeded from a mesh)


def seed_faces(shape, mesh: trimesh.Trimesh, face_ids: np.ndarray, infos: dict[int, FaceInfo]) -> None:
    """Tell `tessellate` what the faces of this shape look like, from a mesh that was made of it in another
    process: a fix engine's worker is handed the solid (with its triangulation) and the finished mesh, and
    without this the first fix it builds would read every face of the result out of the kernel again.

    Each face's triangles are its rows of the mesh, in the order the kernel has them (a face whose count does not
    agree, because the clean-up dropped a degenerate triangle of it, is left out and read afresh when needed);
    its vertices are the mesh's merged ones, so there can be fewer of them than the kernel's nodes."""
    global _FACE_CACHE
    from dataclasses import replace
    o = _ocp()
    face_ids = np.asarray(face_ids)
    order = np.argsort(face_ids, kind="stable")
    n = int(face_ids.max()) + 2 if len(face_ids) else 1
    start = np.searchsorted(face_ids[order], np.arange(n + 1))
    F = np.asarray(mesh.faces)
    V = np.asarray(mesh.vertices)
    seen: dict[int, tuple] = {}
    explorer = o["TopExp_Explorer"](shape, o["TopAbs_FACE"])
    index = -1
    while explorer.More():
        face = _static(o["TopoDS"], "Face")(explorer.Current())
        explorer.Next()
        index += 1
        loc = o["TopLoc_Location"]()
        tri = _static(o["BRep_Tool"], "Triangulation")(face, loc)
        if tri is None or index >= n or index not in infos:
            continue
        rows = order[start[index]:start[index + 1]]
        if len(rows) != tri.NbTriangles():
            continue
        ids, inv = np.unique(F[rows], return_inverse=True)
        trsf = loc.Transformation()
        where = None if loc.IsIdentity() else tuple(round(trsf.Value(r, c), 12) for r in (1, 2, 3) for c in (1, 2, 3, 4))
        seen[id(tri)] = (tri, face.Orientation() == o["TopAbs_REVERSED"], where, V[ids], inv.reshape(-1, 3).astype(np.int64),
                         replace(infos[index]), None)
    _FACE_CACHE = seen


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
