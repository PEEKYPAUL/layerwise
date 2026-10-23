"""Draft fixes: the options for check 05 (a planar wall tilted a few degrees off vertical).

Both use the kernel's own draft-angle operation (BRepOffsetAPI_DraftAngle): the wall is rotated about its
intersection with a horizontal "neutral" plane until it stands at the requested angle to vertical, and the
faces either side are re-trimmed to meet it. Pivoting on the top edge moves the bottom of the wall; pivoting on
the bottom edge moves the top. Material is added or removed as the lean demands; nothing else moves.

The kernel reads an angle of zero, or anything under about a hundredth of a degree, as "leave the face alone",
so vertical is asked for as 0.01° (STRAIGHT_DEG): 0.007 mm over a 40 mm wall, far under the 0.5° the check
looks for.

Data from the rule: faces (B-rep face indices), center, normal, z_lo, z_hi, deg, leans_in.
"""
from __future__ import annotations

import math

from layerwise.fix.base import FixOption, Target
from layerwise.model import LoadedModel
from layerwise.rules.base import PrinterProfile

STRAIGHT_DEG = 0.01


def _straighten(model: LoadedModel, target: Target, pivot_z: float) -> object:
    from OCP.BRepOffsetAPI import BRepOffsetAPI_DraftAngle
    from OCP.gp import gp_Dir, gp_Pln, gp_Pnt
    faces = [model.brep_face(i) for i in target.data["faces"]]
    if not faces or any(f is None for f in faces):
        raise ValueError("the wall's faces could not be found on the solid")
    op = BRepOffsetAPI_DraftAngle(model.shape)
    up = gp_Dir(0, 0, 1)
    neutral = gp_Pln(gp_Pnt(0, 0, float(pivot_z)), up)
    for f in faces:
        op.Add(f, up, math.radians(STRAIGHT_DEG), neutral, True)
        if not op.AddDone():
            op.Remove(f)
            raise ValueError("the kernel could not re-trim the faces next to this wall (a fillet or a curved face in the way)")
    op.Build()
    if not op.IsDone():
        raise ValueError("the kernel could not rebuild the solid with this wall vertical")
    return op.Shape()


def build_from_top(model: LoadedModel, target: Target, params: dict) -> object:
    return _straighten(model, target, target.data["z_hi"])


def build_from_bottom(model: LoadedModel, target: Target, params: dict) -> object:
    return _straighten(model, target, target.data["z_lo"])


def draft_options(target: Target, profile: PrinterProfile) -> list[FixOption]:
    leans_in = bool(target.data.get("leans_in", True))
    shift = (float(target.data["z_hi"]) - float(target.data["z_lo"])) * math.tan(math.radians(float(target.data["deg"])))
    bottom_effect = "the bottom moves in" if leans_in else "the bottom moves out"
    top_effect = "the top moves out" if leans_in else "the top moves in"
    return [
        FixOption("bottom", "From the bottom edge",
                  f"Makes the wall vertical through its bottom edge: {top_effect} by {shift:.2f} mm, the footprint on the "
                  "plate stays as it is.",
                  build_from_bottom, recommended=True),
        FixOption("top", "From the top edge",
                  f"Makes the wall vertical through its top edge: {bottom_effect} by {shift:.2f} mm, the top face keeps "
                  "its size.",
                  build_from_top),
    ]
