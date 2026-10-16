"""STEP import through OpenCascade (the `OCP` module from the cadquery-ocp wheel).

Reads the file, tessellates every face, and returns a single triangle mesh plus the per-face
metadata (surface type, axis, radius) that lets the rules reason about real holes and fillets.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import trimesh

from layerwise.model.loader import FaceInfo

# Tessellation quality: linear deflection in mm, angular deflection in radians.
LINEAR_DEFLECTION = 0.05
ANGULAR_DEFLECTION = 0.25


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
    from OCP.BRepGProp import BRepGProp
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.GeomAbs import (GeomAbs_BezierSurface, GeomAbs_BSplineSurface, GeomAbs_Cone,
                             GeomAbs_Cylinder, GeomAbs_Plane, GeomAbs_Sphere, GeomAbs_Torus)
    from OCP.GProp import GProp_GProps
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader
    from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS
    return locals()


def load_step(path: Path) -> tuple[trimesh.Trimesh, np.ndarray, dict[int, FaceInfo], list[str]]:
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

    o["BRepMesh_IncrementalMesh"](shape, LINEAR_DEFLECTION, False, ANGULAR_DEFLECTION, True)

    type_names = {
        o["GeomAbs_Plane"]: "plane",
        o["GeomAbs_Cylinder"]: "cylinder",
        o["GeomAbs_Cone"]: "cone",
        o["GeomAbs_Sphere"]: "sphere",
        o["GeomAbs_Torus"]: "torus",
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
    return mesh, face_ids, faces, notes
