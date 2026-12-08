# LayerWise first-run tutorial: plan of action

Written 08/12/2026 against 0.5.15 (Paul: "Look and feel for first time users... a welcome screen... highlights
areas of the UI... a part appears on the build plate... prompts the user through the fixing wizard... available in
the options at the top"). Approved the same day with the picks below ("i like it, build it with your picks") and
built as 0.6.0; see the README's First-run tutorial section for what shipped. This is the design record.

## What the user gets

1. **First start.** After the licence box (trial started or key activated) a welcome card appears over the
   window: a graphic, two lines on what LayerWise does, **Start the tutorial** and **Not now**. It appears once;
   Help > **Start the tutorial** brings it back any time.
2. **The window tour.** Coach marks: the window dims, one area at a time is lit by a rounded spotlight, and a
   card beside it says what that area is for, with Back / Next / Skip the tour and "step 3 of 10". Enter is Next,
   Esc is Skip.
3. **The part.** The tutorial bracket loads itself onto the plate, the checks run and nearly everything is red.
   The tour walks orientation (orbit, the rings, lay on face, auto-orient, reset) with "try it" steps that wait
   for the user to do the thing, then opens Scan and fix and walks every kind of fix on the bracket.
4. **Finish.** The fixed part is exported, the G-code preview and the report are shown once each, and the last
   card says where the tutorial and the sample part live from now on.

## The tour, step by step

Part 1 is overlays only, over whatever is loaded (nothing, on a first start). Part 2 loads the bracket.

| # | Spotlight | The card says | Try it |
|---|---|---|---|
| 1 | The whole window | What LayerWise does: open a part, see where it breaks the ten DfAM rules, fix it, print it. | |
| 2 | Open model button, and the drop zone | STEP, STL, OBJ, 3MF; drop a file anywhere. STEP is the one the fixes need. | |
| 3 | Printer profile | Layer height and nozzle set the thresholds under it: overhang angle, bridge span, line widths. | |
| 4 | DfAM checks list | The ten rules, their traffic-light dots, the tick boxes that choose what Run Simulation paints. | |
| 5 | Findings list | Every finding in words, collated; click one and the camera flies to it; hover the model for the tip. | |
| 6 | The viewport and view cube | Orbit, pan, zoom; the cube's faces; Home resets; W for wireframe. | Orbit the view |
| 7 | Colour the model by | One check at a time, or all of them; the colours mean clean, rough, fails. | |
| 8 | Orientation group | R the rings, F lay on face, Auto-orient, Reset; every rotation re-seats the part and re-runs the checks. | |
| 9 | Run Simulation, Preview G-code, Export | Paint everything; slice with the bundled engine and page through layers; report as HTML or PDF, screenshot, STEP. | |
| 10 | Theme toggle, View > UI size, Help > Licence | Light and dark, bigger UI, where the licence lives. | |
| 11 | The plate | The tutorial bracket appears, checks run: read the dots and the findings. | |
| 12 | Viewport | Look underneath: the overhangs, the cantilever shelf, the counterbore. | Orbit under the part |
| 13 | Rotate button, then the rings | Turn it 90° about X; watch the colours change and the checks re-run. | Drag a ring |
| 14 | Lay on face button | Click the back face to lay it down. | Click a face |
| 15 | Auto-orient, Reset | The best orientation the app finds, then back to as designed: the wizard works on the design. | Press both |
| 16 | Scan and fix | The repair wizard, STEP only. | Press it |
| 17 | The fix card | Options as tabs, the recommended star, the blue preview over the faint original, the verdict line, numbers under the tabs. | |
| 18 | Each finding in turn | Horizontal hole: teardrop. Floating hole: bridging steps. Chamfer under an overhang. Drafted walls: from the bottom edge. Lip: chamfer underneath. Round boss: square it. Slot: teardrop the ends. Apply to all similar when there are several. | Apply each |
| 19 | Finish | Export the STEP next to the original and copy the change summary. | Finish |
| 20 | Preview G-code | Slice the fixed part; the layer slider; the walls, top and bottom, infill toggles. | |
| 21 | Export report | One HTML or PDF with every check's picture. | |
| 22 | Help menu | Start the tutorial again from here; File > Open the sample part. Done. | |

Paul's choice: one tour of 22 steps, or two tours (the window, 10 steps; fix a part, 12 steps), both in Help. The
plan below assumes two, with the welcome card offering the first and the first's last card offering the second.

## The tutorial bracket

A new generated STEP part, `tutorial_bracket_step()` beside the others in `tests/models/make_test_models.py`,
shipped in the installer as `assets/tutorial/bracket.step` and offered under File > Open the sample part. An
injection-moulded wall bracket, 90 x 60 x 40, that trips every check and carries every fix kind:

| Feature | Check | Wizard option |
|---|---|---|
| Back plate with 2° draft on its rim walls | 05 | From the bottom edge |
| Shelf cantilevered 22 mm from the plate | 01, 02 | (orientation; the tour lays it down) |
| R6 fillet under the shelf where it meets the plate | 03 | Chamfer |
| Ø8 horizontal hole through a side boss | 06 | Teardrop |
| Ø6 vertical fixing hole with a counterbore from below | 07 | Bridging steps |
| Round Ø14 boss on its side, Ø6 hole through it | 01 (boss) | Square with chamfers |
| 8 mm lip along the top edge between two buttresses | 02 (lip) | Chamfer underneath |
| 6 x 14 horizontal slot through the plate | 06 (slot) | Teardrop the ends |
| 1.0 mm stiffening rib | 10 | (advice only) |
| Sharp edges everywhere | 04 | (advisory) |
| The shelf's underside and the bosses | 08 | (support regions) |
| As loaded, plate upright: worst orientation | 09 | Auto-orient |

Proof before it ships: `check_rules` lists every check red or amber on it; `check_fix` gets it as a part with
its kinds listed and the recommended options clear it through a STEP round trip; the whole tour runs on the
frozen exe under 60 s on the build PC.

## How it is built

- `src/layerwise/ui/tutorial.py`: `WelcomeDialog` (frameless, centred, like the please-wait box), `Tour` (the
  step list and the current index), `CoachOverlay` (one translucent widget over the whole window: a rounded
  cut-out around the target widget's geometry, mapped at every resize; the card drawn beside it; mouse events
  swallowed outside the cut-out and passed through inside it for try-it steps; Enter, Esc).
- Targets are the widgets themselves (`panel.btn_open`, `panel.cmb_layer`, the checks group, the findings list,
  `viewport`, the view cube, the buttons), never pixel positions, so UI size and window size do not matter.
- Try-it steps wait on the window's own signals (a rotation applied, lay mode used, the wizard opened, a fix
  applied) and offer "Do it for me" on the card for anyone who wants to watch.
- Part 2 drives the window exactly as a user would, through the same methods the smoke tests call
  (`open_path`, `scan_and_fix`, the wizard's `apply`), so nothing is duplicated.
- Settings: `tutorial/offered` (the welcome card was shown) and `tutorial/done`. The licence code is untouched:
  the welcome card is shown by the main window after `show_licence` returns with the app allowed to run.
- Help menu: **Start the tutorial** (the window tour), **Fix a part** (the second tour); File: **Open the sample
  part**. Nothing else in the UI changes; the overlays sit on top of it.
- Both themes and every UI size are checked by screenshot, and the frozen exe runs the tour in the smoke test.

## Phases

| Phase | What ships | Effort |
|---|---|---|
| T1 | The welcome card with the chosen graphic, the overlay engine, the window tour (steps 1 to 10), Help entry. | 3 days |
| T2 | The tutorial bracket: generator, STEP in assets, File > Open the sample part, check_rules and check_fix cover it. | 2 days |
| T3 | The fix-a-part tour (steps 11 to 22) with try-it hooks and "Do it for me". | 3 days |
| T4 | README, both themes, UI sizes, the frozen-exe smoke, installer. | 1 day |

About nine working days to 0.6.0.

## Decisions for Paul

1. **The welcome graphic**: A, the bracket's own silhouette turning from red to green (my pick: it is the promise
   of the product in one picture, drawn by the app so it is crisp at every UI size); B, the three plates of the
   logo in the three traffic colours; C, a short strip of real screenshots.
2. **One tour or two** (my pick: two, so a returning user can re-run just the fixing part).
3. **Try-it steps or watch-only** (my pick: try it, with "Do it for me" on every such card).
4. **The welcome card shows once** and never after an update; Help always has it (my pick: yes).
5. **The sample part under File** as well as inside the tour (my pick: yes).
