<p align="center"><img src="assets/branding/layerwise-logo.png" alt="LayerWise" width="520"></p>

# LayerWise

**DfAM checker for FDM 3D printing.** Open a STEP, STL, OBJ or 3MF model and LayerWise checks it against the
ten rules of the DfAM cheat sheet, colours the model so you can see exactly where it breaks them, and tells you
what to change. Windows desktop app in the CDG 3D TECH colours.

> Design for the process, not against it.

<p align="center">
<img src="docs/screenshots/rule01-from-below.png" alt="Rule 01 overhang colouring seen from below" width="800">
</p>
<p align="center">
<img src="docs/screenshots/rule06-holes-step.png" alt="Rule 06 on a STEP file: the horizontal hole is red, vertical ones green" width="400">
<img src="docs/screenshots/rule08-supports.png" alt="Rule 08 support regions with pillars dropped to the plate" width="400">
</p>
<p align="center">
<img src="docs/screenshots/rule09-applied.png" alt="Rule 09 after applying the suggested orientation: zero support" width="400">
<img src="docs/screenshots/rule10-thin-walls.png" alt="Rule 10 thin-wall map: 0.6 mm red, 1.2 mm amber, 2 and 3 mm green" width="400">
</p>

## The ten checks

| # | Rule | What LayerWise does |
|---|------|---------------------|
| 01 | The 45° rule | Colours every sloped underside green / amber / red. Thresholds follow the layer height (see below). |
| 02 | Bridging, anchored both ends | Finds flat undersides, walks their boundary to see which edges have material below, and measures the free span. Bridge, cantilever or island. |
| 03 | Chamfers beat fillets underneath | Finds concave fillets (cylinder patches, torus faces in STEP) and flags the ones that run to horizontal under an overhang. |
| 04 | Where fillets win, 0.4 mm edge break | Advisory. Lists sharp convex edge chains by length, bottom edges separately (elephant's foot). Never fails a part. |
| 05 | Draft angles, leave them out | Planar walls tilted 0.5° to 6° from vertical with some height to them. Reports the top/bottom size difference. |
| 06 | Horizontal holes, reshape them | Recognises round holes (B-rep faces in STEP, least-squares cylinder fits in meshes). Horizontal ones are amber up to Ø8, red above. Vertical ones listed as OK. |
| 07 | Recessed holes, two 0.2 mm steps | A flat ceiling whose boundary touches a vertical hole is a downward counterbore shoulder. Explains the two-step bridge. |
| 08 | Custom supports, 0.2 mm breakaway gap | Groups everything 01, 02 and 03 failed into support regions, drops a ray to see what each stands on (plate: clean, part: scars), estimates the volume, draws the pillars. |
| 09 | Orientation decides strength | Scores laying each large hull face down plus the six axes by support area and height. Pick one and click **Apply this orientation**; every check re-runs. |
| 10 | The 4-5-5 rule, settings finish the job | Ray-casts the local thickness from every face: walls in extrusion lines, floors and roofs in layers. Bed-fit check and the settings card (4 · 5 · 5 · 30% strong, 2 · 5 · 3 · 5% prototype). |

## How it works

- **Left pane:** printer profile (preset, layer height, nozzle, line width, bed size), one toggle per rule with a
  traffic-light status dot, a "colour the model by" picker, view buttons, and a findings list. Clicking a finding
  flies the camera to it, outlines the triangles involved and draws any helper lines (hole axes, bridge spans,
  support pillars, sharp edges).
- **Right pane:** the model on a build plate, coloured green / amber / red by the selected rule. The plate is
  invisible from below so the undersides are easy to inspect (the **Below** button).
- **Layer height matters.** Rule 01's thresholds are not fixed at 45° / 60°. A layer can only step out by about
  half an extrusion width and still land on the layer below, so the safe angle is `atan(0.5 x line_width / layer_height)`.
  At 0.2 mm that gives the sheet's 48° / 61°; at 0.1 mm you earn 66° / 74°; at 0.3 mm you drop to 37° / 50°.
  Change the dropdown and the model recolours.
- **Each problem is reported once, with the right fix.** Rule 01 leaves flat ceilings to rule 02, round holes to
  rule 06 and downward fillets to rule 03, so a hole is "teardrop it", not "an 80° overhang".
- **STEP keeps its geometry.** STEP files load through OpenCascade and every triangle remembers which B-rep face it
  came from (plane, cylinder, torus, with axis and radius). The hole and fillet rules use that directly. STL, OBJ
  and 3MF get the mesh-based versions of the same checks, which fit cylinders to curved patches.

## Running from source

Requires Python 3.12 on Windows.

```bat
setup.cmd
run.cmd
```

`run.cmd path\to\model.step` opens a model straight away.
`run.cmd model.stl --screenshot out.png` renders the window to a file and exits (used for smoke tests).

Developer scripts:

- `python tools\make_branding.py` regenerates the logo, lockup and icon.
- `python tests\models\make_test_models.py` builds one test part per rule (bracket, bridge, fillet, draft, holes
  as STL and as STEP written through OpenCascade, thin walls).
- `python tests\check_rules.py [name] [--layer 0.2] [--geometry] [-v]` runs every rule over the test models headless.

## Stack

PySide6 (window), pyvista / VTK (viewport), trimesh + manifold3d (STL, OBJ, 3MF, booleans), embree via `embreex`
(ray casting), OpenCascade via `cadquery-ocp` (STEP read and write), numpy / scipy (analysis).
Packaging target: PyInstaller plus Inno Setup.

## Layout

```
src/layerwise/
  app.py            entry point, Qt setup, --screenshot flag
  brand.py          CDG palette + stylesheet
  model/            loader.py (all formats -> LoadedModel, transform()), step_loader.py (OpenCascade)
  rules/            base.py (Rule, RuleResult, Finding, PrinterProfile), geometry.py (ceilings, cylinders, rays, hull),
                    r01_overhang.py ... r10_settings.py
  ui/               main_window.py, side_panel.py, viewport.py
assets/             layerwise.ico + branding/ (SVG + PNG logo and icon)
tools/              make_branding.py
tests/              check_rules.py, models/make_test_models.py
docs/screenshots/
```

## Credits

Designed by Paul Sharman for CDG 3D TECH. Colours and type follow the CDG site (navy `#142A79`, blue `#547FBC`,
sky `#6EC1E4`, Montserrat with Segoe UI fallback).
