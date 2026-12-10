"""The fix for a flat underside that sits just above the plate (check 02, kind "off the plate").

Paul's filter housing (10/12/2026) is four copies of one module, and the copies were not placed level: with the
lowest on the plate, 2,200 mm² of the others' wall bottoms sit 0.2 to 0.5 mm above it. Check 02 read those as
bridges 128 and 135 mm long and a 230 mm cantilever, and nothing could fix them. They are not bridges: the part's
bottom is not flat, and the first layers of those walls would print in the air.

Data from the rule: center, z (the underside), floor (the plate), faces (the B-rep faces that make it up).

  fill   each of those faces is extruded straight down to the plate and fused on. The prism starts 0.3 mm above
         the face, inside the wall, so no tool face lies on an existing one; its sides are flush with the wall's
         own faces. The walls grow by the gap (a fraction of a millimetre); nothing else moves.
"""
from __future__ import annotations

from layerwise.fix.base import FixOption, Target
from layerwise.fix.bosses import _fuse
from layerwise.fix.holes import _o
from layerwise.model import LoadedModel
from layerwise.rules.base import PrinterProfile

PROUD = 0.3           # mm the prism starts above the face, inside the wall


def build_fill(model: LoadedModel, target: Target, params: dict) -> object:
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.gp import gp_Trsf, gp_Vec
    from layerwise.model.step_loader import brep_faces
    o = _o()
    gap = float(target.data["z"]) - float(target.data["floor"])
    if gap <= 1e-4:
        raise ValueError("this underside is already on the plate")
    faces = brep_faces(model.shape)
    lift = gp_Trsf()
    lift.SetTranslation(gp_Vec(0.0, 0.0, PROUD))
    shape = model.shape
    for i in target.data["faces"]:
        if not 0 <= int(i) < len(faces):
            raise ValueError("the model has changed under this finding; run the checks again")
        raised = BRepBuilderAPI_Transform(faces[int(i)], lift, True).Shape()
        prism = BRepPrimAPI_MakePrism(raised, gp_Vec(0.0, 0.0, -(gap + PROUD))).Shape()
        shape = _fuse(o, shape, prism)
    return shape


def plate_options(target: Target, profile: PrinterProfile) -> list[FixOption]:
    gap = float(target.data["z"]) - float(target.data["floor"])
    return [
        FixOption("fill", "Extend to the plate",
                  f"This part of the bottom sits {gap:.1f} mm above the plate. It is extended straight down to the "
                  "plate, so the bottom is flat and its first layer prints on the bed. The walls over it grow by "
                  "that much; nothing else moves.",
                  build_fill, recommended=True,
                  note="If the step is meant to be there (a clearance, a foot), skip this one and let the slicer "
                       "support it."),
    ]
