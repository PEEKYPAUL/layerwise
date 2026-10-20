"""Load STL / OBJ / 3MF (trimesh) and STEP (OpenCascade) into one LoadedModel.

Every format ends up as a triangle mesh in millimetres with Z up. STEP additionally carries
per-triangle B-rep face ids and a FaceInfo per face (surface type, axis, radius), which the hole
and fillet rules use instead of guessing from triangles.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import trimesh
import trimesh.ray

SUPPORTED_EXTENSIONS = (".stl", ".obj", ".3mf", ".step", ".stp")
FILE_FILTER = (
    "3D models (*.stl *.obj *.3mf *.step *.stp);;"
    "STEP (*.step *.stp);;STL (*.stl);;OBJ (*.obj);;3MF (*.3mf);;All files (*.*)"
)


@dataclass
class FaceInfo:
    """One B-rep face from a STEP file (absent for mesh formats)."""
    index: int
    surface: str                      # plane, cylinder, cone, sphere, torus, bspline, bezier, other
    normal: np.ndarray | None = None  # planes: outward normal
    axis: np.ndarray | None = None    # cylinders / cones / tori: axis direction
    location: np.ndarray | None = None
    radius: float | None = None
    area: float = 0.0


@dataclass
class LoadedModel:
    path: Path
    mesh: trimesh.Trimesh
    kind: str                                   # "mesh" or "brep"
    face_ids: np.ndarray | None = None          # per triangle -> FaceInfo.index (brep only)
    faces: dict[int, FaceInfo] = field(default_factory=dict)
    load_notes: list[str] = field(default_factory=list)
    cache: dict = field(default_factory=dict)   # per-model analysis cache (see rules/geometry.py)

    # ---- convenience -------------------------------------------------------------
    @property
    def name(self) -> str:
        return self.path.name

    @property
    def bounds(self) -> np.ndarray:
        return self.mesh.bounds

    @property
    def size(self) -> np.ndarray:
        return self.mesh.extents

    @property
    def triangle_count(self) -> int:
        return len(self.mesh.faces)

    def transform(self, matrix: np.ndarray) -> None:
        """Rotate/move the model (4x4), re-seat it on the plate, and keep the B-rep face data in step."""
        m = np.asarray(matrix, dtype=float)
        self.mesh.apply_transform(m)
        zmin = float(self.mesh.bounds[0][2])
        shift = np.array([0.0, 0.0, -zmin])
        if abs(zmin) > 1e-9:
            self.mesh.apply_translation(shift)
        R = m[:3, :3]
        for info in self.faces.values():
            if info.normal is not None:
                info.normal = R @ info.normal
            if info.axis is not None:
                info.axis = R @ info.axis
            if info.location is not None:
                info.location = R @ info.location + m[:3, 3] + shift
        self.cache.clear()

    def describe(self) -> str:
        x, y, z = self.size
        wt = "watertight" if self.mesh.is_watertight else "NOT watertight"
        src = "STEP (B-rep)" if self.kind == "brep" else self.path.suffix.upper().lstrip(".")
        return f"{self.name}" + chr(10) + f"{src}  |  {x:.1f} x {y:.1f} x {z:.1f} mm  |  {self.triangle_count:,} triangles  |  {wt}"


def _finish(mesh: trimesh.Trimesh, notes: list[str]) -> trimesh.Trimesh:
    """Clean-ups every loaded mesh gets, plus sit it on Z = 0 (the build plate)."""
    if not isinstance(mesh, trimesh.Trimesh):
        raise ValueError("Not a triangle mesh")
    # STL stores every triangle on its own, so merge coincident vertices first or adjacency is empty
    mesh.merge_vertices()
    mesh.remove_unreferenced_vertices()
    mesh.update_faces(mesh.nondegenerate_faces())
    mesh.update_faces(mesh.unique_faces())
    if len(mesh.faces) == 0:
        raise ValueError("Mesh has no triangles")
    if not mesh.is_winding_consistent:
        notes.append("Triangle winding was inconsistent; normals fixed where possible.")
        trimesh.repair.fix_normals(mesh)
    if not mesh.is_watertight:
        notes.append("Mesh is not watertight; results near open edges are approximate.")
    if not trimesh.ray.has_embree:
        notes.append("Fast ray engine (embree) not loaded: thickness and support checks use a sample of the faces.")
    # Rest the model on the plate: translate so min Z = 0 (X/Y left alone so STEP origins are kept)
    zmin = mesh.bounds[0][2]
    if abs(zmin) > 1e-9:
        mesh.apply_translation([0.0, 0.0, -zmin])
    return mesh


def load_model(path: str | Path) -> LoadedModel:
    path = Path(path)
    ext = path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported file type: {ext}")
    notes: list[str] = []

    if ext in (".step", ".stp"):
        from layerwise.model.step_loader import load_step
        mesh, face_ids, faces, step_notes = load_step(path)
        notes.extend(step_notes)
        mesh = _finish(mesh, notes)
        return LoadedModel(path=path, mesh=mesh, kind="brep", face_ids=face_ids, faces=faces, load_notes=notes)

    loaded = trimesh.load(str(path), force="mesh", process=False)
    if isinstance(loaded, trimesh.Scene):
        geoms = [g for g in loaded.dump() if isinstance(g, trimesh.Trimesh)]
        if not geoms:
            raise ValueError("File contains no mesh geometry")
        if len(geoms) > 1:
            notes.append(f"File contained {len(geoms)} meshes; they were merged into one.")
        loaded = trimesh.util.concatenate(geoms)
    mesh = _finish(loaded, notes)
    return LoadedModel(path=path, mesh=mesh, kind="mesh", load_notes=notes)
