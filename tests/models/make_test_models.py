"""Build the test models used to exercise the rules. Run: python tests/models/make_test_models.py

dfam_test_bracket.stl: one watertight prism whose cross-section (in XZ, extruded along Y) has
  - vertical walls (0 deg, green)
  - a 45 deg chamfer (green at 0.2 mm, amber at 0.3 mm)
  - a 65 deg overhang (red at 0.2 mm, amber at 0.1 mm)
  - a flat 40 mm cantilever ceiling (red, an unsupported ceiling)
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import trimesh
from shapely.geometry import Polygon

HERE = Path(__file__).resolve().parent


def bracket() -> trimesh.Trimesh:
    # 2D profile in (x, z), counter-clockwise, no self-intersections. Extruded 30 mm along Y.
    #   base 20..60 on the plate, a 65 deg overhang on the right, a 45 deg chamfer on the left,
    #   and a flat 40 mm ceiling (cantilever) at z = 34 on the far left.
    dx65 = 10 * np.tan(np.radians(65))
    pts = [
        (20, 0), (60, 0),            # bottom, sits on the plate
        (60, 10),                    # right wall
        (60 + dx65, 20),             # 65 deg overhang (red at 0.2 mm, amber at 0.1 mm)
        (60 + dx65, 40),             # right wall
        (-30, 40),                   # top
        (-30, 34),                   # cantilever end
        (10, 34),                    # flat ceiling, 40 mm span (always red here)
        (10, 30),
        (20, 20),                    # 45 deg chamfer (green at 0.2 mm, amber at 0.3 mm)
    ]
    poly = Polygon(pts)
    assert poly.is_valid, poly.explain_validity() if hasattr(poly, "explain_validity") else "invalid polygon"
    mesh = trimesh.creation.extrude_polygon(poly, height=30.0)
    # extrude_polygon puts the profile in XY and extrudes along Z; rotate so the profile is XZ and depth is Y
    rot = trimesh.transformations.rotation_matrix(np.radians(90), [1, 0, 0])
    mesh.apply_transform(rot)
    mesh.apply_translation([0, 0, -mesh.bounds[0][2]])
    return mesh


def main() -> None:
    m = bracket()
    out = HERE / "dfam_test_bracket.stl"
    m.export(out)
    print(f"wrote {out}  watertight={m.is_watertight}  extents={m.extents.round(2)}  faces={len(m.faces)}")


if __name__ == "__main__":
    main()
