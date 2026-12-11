"""Original against fixed: which of the model's surface is new, and which of the original's is gone.

Paul, 11/12/2026, after the first training part: "Compare vs the original model vs the fixed one". Scan and Fix
changes a part a few faces at a time, and once the card has moved on there was no way to see, on the part, what it
had done. This works that out from the two meshes, with no kernel in it, so it is the same for the window (the
Compare view) and for the report's 3D view.

A triangle of one mesh is UNCHANGED when it lies on the other's surface. Nearly all of them are the very same
triangle: a fix rebuilds the faces it touches and the kernel hands the rest back with the mesh they had, so those
are matched by their corners, exactly, in one pass. What is left (a few hundred to a few thousand triangles round
each fix) is tested properly: its centre and three points toward its corners must all lie within TOL of the other
surface. A face that was only re-meshed (the wall a wedge was fused into, cut along the wedge's foot) passes that
test and stays grey; the wedge's own faces do not, and are `added`; the stretch of wall the wedge now covers is
on the original and not on the fixed surface, and is `removed`.

TOL has to be wider than the mesher's own error on a curved face (step_loader's LINEAR_DEFLECTION), or a curved
face re-meshed a little differently would read as changed.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

TOL_MM = 0.06           # a point this close to the other surface is on it
MAX_TESTED = 120_000    # above this many left-over triangles only their centres are tested


@dataclass
class Diff:
    added: np.ndarray            # triangles of the fixed mesh that are not on the original's surface
    removed: np.ndarray          # triangles of the original that are not on the fixed mesh's surface
    area_added: float            # mm²
    area_removed: float
    volume_before: float | None  # mm³, None when that mesh is not closed
    volume_after: float | None

    @property
    def changed(self) -> bool:
        return bool(len(self.added) or len(self.removed))

    def summary(self) -> str:
        """'312 mm³ added' / '85 mm³ removed' / 'no change in volume', or the changed area when a volume is not
        to be had."""
        if not self.changed:
            return "No difference from the original."
        if self.volume_before is not None and self.volume_after is not None:
            dv = self.volume_after - self.volume_before
            pct = 100.0 * dv / self.volume_before if self.volume_before > 1e-9 else 0.0
            if abs(dv) < 0.5:
                vol = "volume unchanged"
            else:
                vol = f"{abs(dv):,.0f} mm³ {'added' if dv > 0 else 'removed'} ({pct:+.1f}%)"
            return f"{vol}; {self.area_added:,.0f} mm² of new surface."
        return f"{self.area_added:,.0f} mm² of new surface, {self.area_removed:,.0f} mm² of the original's gone."


def _keys(mesh) -> np.ndarray:
    """One row per triangle that is the same for the same three corners in any order: the corners, rounded to a
    micron and sorted."""
    tri = np.round(np.asarray(mesh.triangles, dtype=np.float64) * 1000.0).astype(np.int64)      # (n, 3, 3)
    order = np.lexsort((tri[:, :, 2], tri[:, :, 1], tri[:, :, 0]), axis=1)
    tri = np.take_along_axis(tri, order[:, :, None], axis=1)
    return np.ascontiguousarray(tri.reshape(len(tri), 9))


def _rows(a: np.ndarray) -> np.ndarray:
    return a.view(np.dtype((np.void, a.dtype.itemsize * a.shape[1]))).ravel()


def _off_surface(mesh, idx: np.ndarray, other, tol: float) -> np.ndarray:
    """Which of these triangles of `mesh` do not lie on `other`'s surface."""
    if len(idx) == 0:
        return idx
    import trimesh
    T = np.asarray(mesh.triangles[idx], dtype=np.float64)
    C = T.mean(axis=1)
    if len(idx) > MAX_TESTED:
        pts = C
        per = 1
    else:
        pts = np.vstack([C] + [C + 0.7 * (T[:, k] - C) for k in range(3)])
        per = 4
    _, dist, _ = trimesh.proximity.closest_point(other, pts)
    far = (np.asarray(dist).reshape(per, len(idx)) > tol).any(axis=0)
    return idx[far]


def diff(before, after, tol: float = TOL_MM) -> Diff:
    """Compare two trimesh meshes of the same part in the same place: `before` the original, `after` the fixed."""
    kb, ka = _rows(_keys(before)), _rows(_keys(after))
    left_after = np.flatnonzero(~np.isin(ka, kb))
    left_before = np.flatnonzero(~np.isin(kb, ka))
    added = _off_surface(after, left_after, before, tol)
    removed = _off_surface(before, left_before, after, tol)

    def volume(m) -> float | None:
        try:
            return float(abs(m.volume)) if m.is_watertight else None
        except Exception:
            return None

    return Diff(added=added, removed=removed,
                area_added=float(after.area_faces[added].sum()) if len(added) else 0.0,
                area_removed=float(before.area_faces[removed].sum()) if len(removed) else 0.0,
                volume_before=volume(before), volume_after=volume(after))
