<p align="center"><img src="assets/branding/layerwise-logo.png" alt="LayerWise" width="520"></p>

# LayerWise

**DfAM checker for FDM 3D printing.** Open a STEP, STL, OBJ or 3MF model and LayerWise checks it against the
ten rules of the DfAM cheat sheet, colours the model so you can see exactly where it breaks them, and tells you
what to change. Windows desktop app in the CDG 3D TECH colours.

> Design for the process, not against it.

<p align="center">
<img src="docs/screenshots/rule01-from-below.png" alt="Rule 01 overhang colouring seen from below" width="800">
</p>

## Status

Early scaffold (v0.1.0). The window, the viewport, every loader and the rule framework are in place;
rule 01 is implemented, rules 02 to 10 are registered and listed as coming soon.

| # | Rule | Status |
|---|------|--------|
| 01 | The 45° rule (overhang heat map, layer-height aware) | done |
| 02 | Bridging, anchored both ends | planned |
| 03 | Chamfers beat fillets underneath | planned |
| 04 | Where fillets win, 0.4 mm edge break (advisory) | planned |
| 05 | Draft angles, leave them out | planned |
| 06 | Horizontal holes, reshape them | planned |
| 07 | Recessed holes, two 0.2 mm steps | planned |
| 08 | Custom supports with a 0.2 mm breakaway gap | planned |
| 09 | Orientation decides strength | planned |
| 10 | The 4-5-5 rule, settings finish the job | planned |

## How it works

- **Left pane:** printer profile (preset, layer height, nozzle, line width, bed size), one toggle per rule with a
  traffic-light status dot, a "colour the model by" picker, view buttons, and a findings list. Clicking a finding
  flies the camera to it and outlines the offending triangles.
- **Right pane:** the model on a build plate, coloured green / amber / red by the selected rule.
- **Layer height matters.** Rule 01's thresholds are not fixed at 45° / 60°. A layer can only step out by about
  half an extrusion width and still land on the layer below, so the safe angle is `atan(0.5 x line_width / layer_height)`.
  At 0.2 mm that gives the sheet's 48° / 61°; at 0.1 mm you earn 66° / 74°; at 0.3 mm you drop to 37° / 50°.
  Change the dropdown and the model recolours.
- **STEP keeps its geometry.** STEP files load through OpenCascade and every triangle remembers which B-rep face it
  came from (plane, cylinder, torus, with axis and radius). The hole and fillet rules use that instead of guessing from
  triangles. STL, OBJ and 3MF get the mesh-based versions of the same checks.

## Running from source

Requires Python 3.12 on Windows.

```bat
setup.cmd
run.cmd
```

`run.cmd path\to\model.step` opens a model straight away. `python tools\make_branding.py` regenerates the logo and
icon; `python tests\models\make_test_models.py` builds the test bracket (a 45° chamfer, a 65° overhang and a flat
40 mm ceiling in one watertight part).

## Stack

PySide6 (window), pyvista / VTK (viewport), trimesh (STL, OBJ, 3MF, mesh maths), OpenCascade via `cadquery-ocp`
(STEP), numpy / scipy / networkx (analysis). Packaging target: PyInstaller plus Inno Setup.

## Layout

```
src/layerwise/
  app.py            entry point, Qt setup, --screenshot smoke-test flag
  brand.py          CDG palette + stylesheet
  model/            loader.py (all formats -> LoadedModel), step_loader.py (OpenCascade)
  rules/            base.py (Rule, RuleResult, Finding, PrinterProfile), r01_overhang.py, placeholders.py
  ui/               main_window.py, side_panel.py, viewport.py
assets/             layerwise.ico + branding/ (SVG + PNG logo and icon)
tools/              make_branding.py
tests/models/       make_test_models.py
```

## Credits

Designed by Paul Sharman for CDG 3D TECH. Colours and type follow the CDG site (navy `#142A79`, blue `#547FBC`,
sky `#6EC1E4`, Montserrat with Segoe UI fallback).
