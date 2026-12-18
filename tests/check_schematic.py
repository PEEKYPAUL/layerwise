"""Headless check of the schematics sheet's line views (drawing.py, schematic.py).

Every STEP test part is projected into its top, front and right views, and each view is held against the mesh:
the lines must fill exactly the box the part's own vertices fill on that view's paper axes. The three views must
be the third-angle set round one front, so a hole keeps its place from one view to the next (the sheet used to
draw the front from behind, mirrored against the top). The front is the view cube's FRONT unless another side
hides a good deal less. A mesh has no solid to project. Last, the sheet itself is written and read back.

Run:  python tests/models/make_test_models.py   (once, the parts are not in the repo)
      python tests/check_schematic.py
"""
from __future__ import annotations

import io
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from layerwise import drawing, schematic                         # noqa: E402
from layerwise.model import load_model                           # noqa: E402
from layerwise.model.loader import model_from_shape              # noqa: E402
from layerwise.rules import ALL_RULES, PrinterProfile, geometry  # noqa: E402

MODELS = ROOT / "tests" / "models"
BRACKET = ROOT / "assets" / "tutorial" / "bracket.step"
TOL = 0.05                                                       # mm: the mesh is tessellated to this
FAILED: list[str] = []


def check(what: str, ok: bool, detail: str = "") -> None:
    if not ok:
        FAILED.append(what)
    print(f"  {'ok  ' if ok else 'FAIL'} {what}{'  ' + detail if detail and not ok else ''}")


def box_of(lines: list[np.ndarray]) -> tuple[float, float, float, float]:
    p = np.vstack(lines)
    return float(p[:, 0].min()), float(p[:, 0].max()), float(p[:, 1].min()), float(p[:, 1].max())


def close(a, b, tol: float = TOL) -> bool:
    return bool(np.allclose(np.asarray(a, dtype=float), np.asarray(b, dtype=float), atol=tol))


def third_angle(d: drawing.Drawing) -> bool:
    top, front, right = d.views["top"], d.views["front"], d.views["right"]
    return (close(top.xdir, front.xdir, 1e-9) and close(front.ydir, drawing.Z, 1e-9) and close(right.ydir, drawing.Z, 1e-9)
            and close(right.eye, front.xdir, 1e-9)                # the RIGHT view is seen from the front viewer's right
            and close(top.ydir, -front.eye, 1e-9))                # the front edge is the bottom edge of the TOP view


def views_fit(model, d: drawing.Drawing) -> tuple[bool, str]:
    for key, view in d.views.items():
        if not view.visible:
            return False, f"{key}: no visible lines"
        mesh = view.on_paper(model.mesh.vertices)
        want = (mesh[:, 0].min(), mesh[:, 0].max(), mesh[:, 1].min(), mesh[:, 1].max())
        if not close(view.box, want, 0.08):                       # the box is the solid's own: a facet short of it
            return False, f"{key}: box {np.round(view.box, 2)} against the mesh's {np.round(want, 2)}"
        if not close(box_of(view.visible), view.box, 0.02):
            return False, f"{key}: lines fill {np.round(box_of(view.visible), 2)}, the box is {np.round(view.box, 2)}"
        inside = view.hidden + view.smooth
        if inside:
            b = box_of(inside)
            if b[0] < want[0] - TOL or b[1] > want[1] + TOL or b[2] < want[2] - TOL or b[3] > want[3] + TOL:
                return False, f"{key}: a hidden or smooth line leaves the part's outline"
    return True, ""


def round_features_line_up(model, d: drawing.Drawing) -> tuple[bool, str]:
    """Every upright hole or boss: a cross in the TOP view, and its axis in FRONT and RIGHT at the same place."""
    top, front, right = d.views["top"], d.views["front"], d.views["right"]
    n = 0
    for c in geometry.cylinders(model):
        if c.coverage_deg < drawing.ROUND_DEG or abs(float(c.axis[2])) < drawing.FACE_ON:
            continue
        n += 1
        u, v = top.on_paper(c.center)[0]
        if not any(abs(m[0] - u) < 0.02 and abs(m[1] - v) < 0.02 for m in top.marks):
            return False, f"no centre cross in TOP at ({u:.1f}, {v:.1f})"
        for view in (front, right):
            at = float(view.on_paper(c.center)[0][0])
            if not any(abs(a[0][0] - at) < 0.02 and abs(a[1][0] - at) < 0.02 for a in view.axes):
                return False, f"no axis line in {view.key.upper()} at u = {at:.1f}"
        if abs(float(front.on_paper(c.center)[0][0]) - u) > 1e-6:      # one paper X for TOP and FRONT
            return False, "TOP and FRONT put the feature at different places across the sheet"
    return n > 0, "no upright round feature on this part"


def blind_plate():
    """An upright plate with shallow blind holes in its BACK face: from the cube's front they are all hidden."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    shape = BRepPrimAPI_MakeBox(80.0, 10.0, 40.0).Shape()
    for x in (12.0, 26.0, 40.0, 54.0, 68.0):
        for z in (12.0, 28.0):
            hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x, 7.0, z), gp_Dir(0, 1, 0)), 5.0, 4.0).Shape()
            shape = BRepAlgoAPI_Cut(shape, hole).Shape()
    return model_from_shape(Path("blind_plate.step"), shape)


def sheet_written(model, d: drawing.Drawing | None, tmp: Path, name: str) -> tuple[bool, str]:
    from PIL import Image
    from PySide6.QtCore import QSize
    from PySide6.QtPdf import QPdfDocument
    buf = io.BytesIO()
    Image.new("RGB", (400, 300), (255, 255, 255)).save(buf, "PNG")
    views = {"iso": buf.getvalue()}
    out = tmp / f"{name}.pdf"
    schematic.build_schematic(out, model, PrinterProfile(), {}, ALL_RULES, views, d)
    doc = QPdfDocument(None)
    doc.load(str(out))
    if doc.pageCount() != 1:
        return False, f"{doc.pageCount()} pages"
    img = doc.render(0, QSize(1485, 1050))                             # 5 px a mm of A4 landscape
    front = img.copy(40, 525, 700, 380).convertToFormat(img.Format.Format_Grayscale8)   # the FRONT cell
    ptr = front.constBits()
    dark = int((np.frombuffer(ptr, dtype=np.uint8, count=front.sizeInBytes()) < 90).sum())
    return dark > 400, f"{dark} dark pixels in the FRONT cell, {out.stat().st_size} bytes"


def main() -> int:
    parts = sorted(MODELS.glob("*.step"))
    if not parts:
        print("The test parts are missing. Make them first: python tests/models/make_test_models.py")
        return 1
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    tmp = Path(tempfile.mkdtemp(prefix="layerwise_schematic_"))

    for path in [BRACKET, *parts]:
        print(path.name)
        model = load_model(path)
        d = drawing.make(model)
        check("three line views", d is not None and set(d.views) == {"top", "front", "right"})
        if d is None:
            continue
        check("the views are the third-angle set round one front", third_angle(d))
        check("each view's lines fill the part's own outline", *views_fit(model, d))
        sizes = sorted([d.views["top"].width, d.views["top"].height, d.views["front"].height])
        check("the three sizes are the part's", close(sizes, sorted(model.size), 0.12))

    print("the tutorial bracket")
    model = load_model(BRACKET)
    d = drawing.make(model)
    check("its front is the view cube's FRONT", close(d.front, drawing.CUBE_FRONT, 1e-9))
    check("an upright hole has its cross in TOP and its axis in FRONT and RIGHT, in line", *round_features_line_up(model, d))
    check("hidden edges are found (the counterbore from the side)", len(d.views["front"].hidden) > 0)
    check("the sheet is written with its line views", *sheet_written(model, d, tmp, "bracket"))
    turn = np.eye(4)
    turn[:3, :3] = [[1, 0, 0], [0, 0, -1], [0, 1, 0]]
    model.transform(turn)
    d = drawing.make(model)
    check("turned a quarter turn, the views follow the part", *views_fit(model, d))

    print("which side is the front")
    plate = blind_plate()
    d = drawing.make(plate)
    check("blind holes in the back face: the back becomes the front", close(d.front, (0.0, 1.0, 0.0), 1e-9),
          f"front {np.round(d.front, 2)}")
    check("and the views still line up round it", third_angle(d) and views_fit(plate, d)[0])
    seen_from = {name: drawing.length(drawing.project(plate.shape, eye, np.cross(drawing.Z, eye))[2])
                 for name, eye in (("front", np.array(drawing.CUBE_FRONT)), ("back", np.array((0.0, 1.0, 0.0))))}
    check("the cube's front hides all ten holes, two circles each", abs(seen_from["front"] - 20 * 2 * np.pi * 5.0) < 2.0,
          f"{seen_from['front']:.0f} mm hidden")
    check("the back hides nothing: an edge straight behind a visible one is not counted", seen_from["back"] < 1.0,
          f"{seen_from['back']:.1f} mm hidden")

    print("the view cube, the view buttons and the sheet")
    from layerwise.ui import viewcube, viewport
    cube = {label.lower(): normal for label, normal, _up in viewcube.FACES}
    check("the sheet's front is the cube's FRONT face", close(drawing.CUBE_FRONT, cube["front"], 1e-9))
    check("every view button takes its side from the cube (Front and Back were once swapped)",
          all(close(viewport.CUBE_SIDES[k][0], cube[k], 1e-9) for k in ("top", "front", "back", "left", "right"))
          and not close(viewport.CUBE_SIDES["front"][0], viewport.CUBE_SIDES["back"][0], 1e-9))

    print("a mesh")
    stl = next(iter(sorted(MODELS.glob("*.stl"))), None)
    if stl is not None:
        for stl in sorted(MODELS.glob("*.stl")):
            mesh = load_model(stl)
            d = drawing.make(mesh)
            ok = d is not None and not d.exact and third_angle(d)
            fits, why = views_fit(mesh, d) if ok else (False, "no views")
            check(f"{stl.name}: line views read off its facets, in line and filling its outline", ok and fits, why)
        mesh = load_model(MODELS / "dfam_test_holes.stl")
        d, twin = drawing.make(mesh), drawing.make(load_model(MODELS / "dfam_test_holes.step"))
        same = all(abs(drawing.length(d.views[k].visible) - drawing.length(twin.views[k].visible)) < 0.03 * drawing.length(twin.views[k].visible) + 1.0
                   and len(d.views[k].marks) == len(twin.views[k].marks) and len(d.views[k].axes) == len(twin.views[k].axes)
                   for k in d.views)
        check("the holes part as a mesh draws the same visible line and centre lines as its STEP twin", same,
              str({k: (round(drawing.length(d.views[k].visible)), round(drawing.length(twin.views[k].visible))) for k in d.views}))
        check("and its counterbores are found as hidden edges", drawing.length(d.views["front"].hidden) > 10.0)
        buf = io.BytesIO()
        from PIL import Image
        Image.new("RGB", (400, 300), (255, 255, 255)).save(buf, "PNG")
        out = tmp / "mesh.pdf"
        schematic.build_schematic(out, mesh, PrinterProfile(), {}, ALL_RULES, {k: buf.getvalue() for k in schematic.VIEW_ORDER})
        check("its sheet can still be written from pictures", out.stat().st_size > 2000)
        check("and is written from its lines", *sheet_written(mesh, d, tmp, "mesh_lines"))

    del app
    print("all good" if not FAILED else f"{len(FAILED)} FAILED: " + "; ".join(FAILED))
    return 0 if not FAILED else 1


if __name__ == "__main__":
    sys.exit(main())
