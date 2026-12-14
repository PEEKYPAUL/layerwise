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
    radius: float | None = None       # cylinders / spheres: the radius; tori: the minor (tube) radius
    major: float | None = None        # tori: the major radius (axis to the tube's centre)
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
    shape: object | None = field(default=None, repr=False)   # the OpenCascade TopoDS_Shape (brep only),
                                                             # kept in the same frame as the mesh
    _brep_faces: list | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        self._freeze()

    def _freeze(self) -> None:
        """Tell the mesh its data will not change, so it stops checking.

        trimesh keeps normals, adjacency, areas and the rest in a cache and, on EVERY read of one, re-hashes the
        vertex and face arrays to see whether they changed: 1.5 ms a read on a 90,000 triangle part, and any
        arithmetic on an array it handed out marks it for another hash. The checks read those properties
        thousands of times: on Paul's filter housing (10/12/2026, "the software was running a bit slow") the
        hashing alone was 5 to 6 s of each of checks 01, 02 and 08, every time they ran, and they run again
        after every fix. A loaded model's mesh is never edited in place except by `transform`, which thaws it,
        moves it and freezes it again; every other change builds a new model. Holding the cache's own lock is
        how trimesh itself skips the check inside its `with mesh._cache:` blocks."""
        self.mesh._cache._lock = max(int(getattr(self.mesh._cache, "_lock", 0)), 1)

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
        self.mesh._cache._lock = 0                   # thaw: the mesh is about to move (see _freeze)
        self.mesh.apply_transform(m)
        zmin = float(self.mesh.bounds[0][2])
        shift = np.array([0.0, 0.0, -zmin])
        if abs(zmin) > 1e-9:
            self.mesh.apply_translation(shift)
        self.mesh._cache.verify()                    # drop whatever was cached for the old position
        self._freeze()
        R = m[:3, :3]
        for info in self.faces.values():
            if info.normal is not None:
                info.normal = R @ info.normal
            if info.axis is not None:
                info.axis = R @ info.axis
            if info.location is not None:
                info.location = R @ info.location + m[:3, 3] + shift
        if self.shape is not None:
            from layerwise.model.step_loader import transform_shape
            full = np.eye(4)
            full[:3, 3] = shift
            try:
                self.shape = transform_shape(self.shape, full @ m)
            except ValueError as exc:   # a scaled or sheared matrix: the mesh moves, the solid is dropped
                self.shape = None
                self.load_notes.append(f"B-rep solid dropped: {exc}")
            self._brep_faces = None
        self.cache.clear()

    # ---- B-rep (STEP only) ---------------------------------------------------------------------
    def brep_face(self, index: int):
        """The OpenCascade face behind FaceInfo.index (None for mesh formats)."""
        if self.shape is None:
            return None
        if self._brep_faces is None:
            from layerwise.model.step_loader import brep_faces
            self._brep_faces = brep_faces(self.shape)
        return self._brep_faces[index]

    def rebuild_from_shape(self, shape, note: str | None = None) -> "LoadedModel":
        """A new LoadedModel from an edited solid: re-tessellated, re-seated on the plate, empty cache.

        The returned model keeps this one's path; its load notes are the given note plus whatever the
        tessellation reports. The caller re-runs the checks on it.
        """
        return model_from_shape(self.path, shape, [note] if note else [])

    def with_bodies(self, shape, bodies: list, note: str | None = None) -> "LoadedModel":
        """A new LoadedModel with these solids stood beside what is already here. `shape` is the whole model (what
        was here, then the new solids, in that order); only the new solids are meshed, and their triangles and
        faces are numbered on after the ones that were here.

        A custom support changes nothing of the part, and meshing a quarter of a million triangles again for every
        one of them made Apply to all on the trim's ten supports four and a half minutes (14/12/2026)."""
        from layerwise.model.step_loader import compound_of, tessellate
        self.brep_face(0)
        base = len(self._brep_faces)
        extra, ids, infos = tessellate(compound_of(list(bodies)))
        n = len(self.mesh.vertices)
        mesh = trimesh.Trimesh(vertices=np.vstack([np.asarray(self.mesh.vertices), np.asarray(extra.vertices)]),
                               faces=np.vstack([np.asarray(self.mesh.faces), np.asarray(extra.faces) + n]), process=False)
        faces = dict(self.faces)
        for k, info in infos.items():
            info.index = k + base
            faces[k + base] = info
        notes = [note] if note else []
        if not mesh.is_watertight:
            notes.append("Mesh is not watertight; results near open edges are approximate.")
        return LoadedModel(path=self.path, mesh=mesh, kind="brep",
                           face_ids=np.concatenate([np.asarray(self.face_ids), np.asarray(ids) + base]),
                           faces=faces, load_notes=notes, shape=shape)

    def validate_shape(self) -> tuple[bool, int]:
        """(valid, number of solids) from the kernel's own check; (False, 0) for mesh formats."""
        if self.shape is None:
            return False, 0
        from layerwise.model.step_loader import check_shape
        return check_shape(self.shape)

    def export_step(self, path: str | Path) -> Path:
        """Write the solid as it stands (seated on the plate, any orientation applied) to a STEP file."""
        if self.shape is None:
            raise ValueError("Only models loaded from STEP can be exported as STEP")
        from layerwise.model.step_loader import write_step
        path = Path(path)
        write_step(self.shape, path)
        return path

    def describe(self) -> str:
        x, y, z = self.size
        wt = "watertight" if self.mesh.is_watertight else "NOT watertight"
        src = "STEP (B-rep)" if self.kind == "brep" else self.path.suffix.upper().lstrip(".")
        return f"{self.name}" + chr(10) + f"{src}  |  {x:.1f} x {y:.1f} x {z:.1f} mm  |  {self.triangle_count:,} triangles  |  {wt}"


def _finish(mesh: trimesh.Trimesh, notes: list[str],
            face_ids: np.ndarray | None = None) -> tuple[trimesh.Trimesh, np.ndarray | None, float]:
    """Clean-ups every loaded mesh gets, plus sit it on Z = 0 (the build plate).

    Returns the mesh, the per-triangle face ids filtered the same way the triangles were, and the Z
    shift that seated the mesh (so a B-rep solid can be moved by the same amount).
    """
    if not isinstance(mesh, trimesh.Trimesh):
        raise ValueError("Not a triangle mesh")
    # STL stores every triangle on its own, so merge coincident vertices first or adjacency is empty
    mesh.merge_vertices()
    mesh.remove_unreferenced_vertices()
    # One mask at a time: each is computed on the mesh as the previous one left it
    for make_mask in (mesh.nondegenerate_faces, mesh.unique_faces):
        mask = np.asarray(make_mask(), dtype=bool)
        mesh.update_faces(mask)
        if face_ids is not None:
            face_ids = face_ids[mask]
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
    zmin = float(mesh.bounds[0][2])
    shift = 0.0
    if abs(zmin) > 1e-9:
        shift = -zmin
        mesh.apply_translation([0.0, 0.0, shift])
    return mesh, face_ids, shift


def model_from_shape(path: Path, shape, notes: list[str] | None = None) -> LoadedModel:
    """A LoadedModel from an OpenCascade solid: tessellated, cleaned, seated on the plate.

    The shape is moved by the same Z shift as the mesh, so the two stay in one frame and a face's
    FaceInfo, its triangles and its TopoDS_Face all describe the same thing in the same place.
    """
    from layerwise.model.step_loader import tessellate, transform_shape
    notes = list(notes or [])
    mesh, face_ids, faces = tessellate(shape)
    mesh, face_ids, shift = _finish(mesh, notes, face_ids)
    if shift:
        seat = np.eye(4)
        seat[2, 3] = shift
        shape = transform_shape(shape, seat)
        # The face data moves too (0.5.8: a CATIA part sitting at z = -76 in its own frame had every axis
        # location 76 mm out, which the generated parts, all drawn on z >= 0, never showed)
        for info in faces.values():
            if info.location is not None:
                info.location = info.location + np.array([0.0, 0.0, shift])
    return LoadedModel(path=path, mesh=mesh, kind="brep", face_ids=face_ids, faces=faces,
                       load_notes=notes, shape=shape)


def load_model(path: str | Path) -> LoadedModel:
    path = Path(path)
    ext = path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported file type: {ext}")
    notes: list[str] = []

    if ext in (".step", ".stp"):
        from layerwise.model.step_loader import read_step
        shape, step_notes = read_step(path)
        notes.extend(step_notes)
        return model_from_shape(path, shape, notes)

    loaded = trimesh.load(str(path), force="mesh", process=False)
    if isinstance(loaded, trimesh.Scene):
        geoms = [g for g in loaded.dump() if isinstance(g, trimesh.Trimesh)]
        if not geoms:
            raise ValueError("File contains no mesh geometry")
        if len(geoms) > 1:
            notes.append(f"File contained {len(geoms)} meshes; they were merged into one.")
        loaded = trimesh.util.concatenate(geoms)
    mesh, _, _ = _finish(loaded, notes)
    return LoadedModel(path=path, mesh=mesh, kind="mesh", load_notes=notes)
