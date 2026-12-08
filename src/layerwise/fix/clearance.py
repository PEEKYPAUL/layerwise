"""Clearance: would a fix that ADDS material (a chamfer under a lip, a chamfer or fillet in a recovered corner) cover
a feature in the faces it attaches to (a hole, a slot, a pocket, the end of a wall)?

Paul, 08/12/2026, on the tutorial bracket: the lip's chamfer ran the whole length of the lip and fused straight over
the hole, the slot and the boss bore that open on the wall under it. "The software needs to always check if a
chamfer is going to be applied to an edge that it won't overlap a feature behind it, for example a hole; if this
happens then the chamfer doesn't need to be applied and support structures should be used instead when slicing."
The 800 x 600 panel's sixteen lips sit on plain wall, so those still chamfer.

The test is on the mesh: each face the fix attaches to is sampled over the band the fix would cover, every sample
is pushed a little way INTO that face's material, and all of them must lie inside the solid. Over an opening the
pushed point is in air. trimesh answers 3,000 points in under 10 ms, so a 184 mm lip costs nothing. A failing
sample names the hole or slot it fell in when the rule helpers know it, else "an opening".

A `Blocked` fix is not an error of the kernel's: build_candidate shows its message as the verdict, the card greys
Apply, and Apply to all skips the finding and carries on. The finding stays flagged for the slicer's support.
"""
from __future__ import annotations

import math

import numpy as np

from layerwise.model import LoadedModel

DEPTH = 0.35      # mm the samples are pushed into the material (a wall is 0.8 mm or more)
INSET = 0.3       # mm a band is held back from its own edges (the corner, a free end)
STEP = 1.5        # mm between samples along a band
ROW = 1.0         # mm between rows across a band


class Blocked(ValueError):
    """The fix would cover something behind it; left for support."""


def span(lo: float, hi: float, step: float) -> np.ndarray:
    """Sample positions from lo to hi, inset from both ends, at least three of them."""
    lo, hi = lo + INSET, hi - INSET
    if hi <= lo:
        return np.array([(lo + hi) / 2.0])
    n = max(3, int(math.ceil((hi - lo) / step)) + 1)
    return np.linspace(lo, hi, n)


def grid(along: tuple[float, float], across: tuple[float, float]) -> tuple[np.ndarray, np.ndarray]:
    """Every (along, across) pair of a band's samples, flattened."""
    a = span(along[0], along[1], STEP)
    b = span(across[0], across[1], ROW)
    A, B = np.meshgrid(a, b, indexing="ij")
    return A.ravel(), B.ravel()


def check(model: LoadedModel, pts, inward, what: str) -> None:
    """`pts` lie on a face of the solid; pushed DEPTH along `inward` (one vector, or one per point) they must all be
    inside it. Raises Blocked, naming what is behind, when any is not."""
    pts = np.asarray(pts, dtype=float).reshape(-1, 3)
    if len(pts) == 0:
        return
    inward = np.asarray(inward, dtype=float)
    probe = pts + (inward if inward.ndim == 2 else inward[None, :]) * DEPTH
    inside = np.asarray(model.mesh.contains(probe), dtype=bool)
    if inside.all():
        return
    raise Blocked(f"{what} here would cover {describe(model, pts[~inside])} behind it. "
                  "Left as it is: let the slicer support this one.")


def describe(model: LoadedModel, pts: np.ndarray) -> str:
    """The hole or slot the failing samples fall in, else an opening."""
    from layerwise.rules.geometry import cylinders, slots
    for cyl in cylinders(model):
        if not cyl.is_hole:
            continue
        off = pts - cyl.center
        along = off @ cyl.axis
        perp = np.linalg.norm(off - along[:, None] * cyl.axis, axis=1)
        if np.any((perp <= cyl.radius + 0.5) & (np.abs(along) <= cyl.length / 2.0 + 0.5)):
            return f"the Ø{cyl.diameter:.1f} mm hole"
    for s in slots(model):
        off = pts - s.center
        along = off @ s.axis
        acr = off @ s.across
        rest = np.linalg.norm(off - along[:, None] * s.axis - acr[:, None] * s.across, axis=1)
        if np.any((np.abs(along) <= s.length / 2.0 + 0.5) & (np.abs(acr) <= s.long / 2.0 + 0.5) & (rest <= s.radius + 0.5)):
            return f"the {s.width:.0f} x {s.long:.0f} mm slot"
    return "an opening (a hole, a slot or a pocket) or the end of the face"
