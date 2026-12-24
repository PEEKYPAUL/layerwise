<p align="center"><img src="assets/branding/layerwise-logo.png" alt="LayerWise" width="520"></p>

# LayerWise

**DfAM checker for FDM 3D printing.** Open a STEP, STL, OBJ or 3MF model and LayerWise checks it against the
ten rules of the DfAM cheat sheet, colours the model so you can see exactly where it breaks them, and tells you
what to change. Windows desktop app in the CDG 3D TECH colours.

Proprietary software, all rights reserved: see [LICENSE](LICENSE). This repository is private.

> Design for the process, not against it.

<p align="center"><img src="docs/screenshots/overview.webp" alt="LayerWise with the sample bracket seen from below, problem faces in red and amber" width="900"></p>

## Features

Every picture here is the real app (0.6.18) on a sample part. Green prints cleanly, amber struggles, red fails.

| | STEP | STL, OBJ, 3MF |
|---|:---:|:---:|
| The ten checks, colours and findings | ✅ | ✅ |
| Orientation tools | ✅ | ✅ |
| G Code Viewer | ✅ | ✅ |
| Reports and schematics | ✅ | ✅ |
| Scan and Fix, and Compare | ✅ | - |

### It finds the problems

| Check | What it looks for | On a part |
|---|---|---|
| **01 The 45° rule** | Undersides that lean out too far to print in mid air. The limit follows your layer height. | <img src="docs/screenshots/check-01.webp" alt="Check 01, The 45° rule" width="430"> |
| **02 Bridging** | Flat undersides: how far the filament has to stretch, and what is holding each end. | <img src="docs/screenshots/check-02.webp" alt="Check 02, Bridging" width="430"> |
| **03 Chamfers** | Rounded inside corners under an overhang, where a 45° chamfer would print without support. | <img src="docs/screenshots/check-03.webp" alt="Check 03, Chamfers" width="430"> |
| **04 Fillets** | Sharp edges worth a 0.4 mm break. Advice only, it never fails a part. | <img src="docs/screenshots/check-04.webp" alt="Check 04, Fillets" width="430"> |
| **05 Draft angles** | Walls left sloping for a mould that a printed part does not need. | <img src="docs/screenshots/check-05.webp" alt="Check 05, Draft angles" width="430"> |
| **06 Horizontal holes** | Holes and slots on their side, whose tops sag. | <img src="docs/screenshots/check-06.webp" alt="Check 06, Horizontal holes" width="430"> |
| **07 Floating holes** | A small hole above a bigger one, left starting in mid air. | <img src="docs/screenshots/check-07.webp" alt="Check 07, Floating holes" width="430"> |
| **08 Custom supports** | Where support is still needed, what it stands on and how much it takes. | <img src="docs/screenshots/check-08.webp" alt="Check 08, Custom supports" width="430"> |
| **09 Orientation of part** | Every sensible way to lay the part down, scored. One click applies the best. | <img src="docs/screenshots/check-09.webp" alt="Check 09, Orientation of part" width="430"> |
| **10 The 4-5-5 strength check** | Walls and floors too thin for the nozzle. Off until you tick it. | <img src="docs/screenshots/check-10.webp" alt="Check 10, The 4-5-5 strength check" width="430"> |

How each check works, in detail: [The ten checks](#the-ten-checks).

### It fixes them

**Scan and Fix** goes to each problem in turn, offers the ways to fix it and previews each one on the part. You choose,
change the numbers if you like, apply it to one or to all the same, and undo anything. The result exports as a new STEP file.

<p align="center"><img src="docs/screenshots/scan-and-fix.webp" alt="The Scan and Fix card offering corners under a long bridge, with the preview in blue" width="900"></p>

| Problem | Ways to fix it (pictured in bold) | Before and after |
|---|---|---|
| Horizontal hole | **Teardrop**, oversize or diamond | <img src="docs/screenshots/fix-hole-teardrop.webp" alt="Horizontal hole, before and after" width="430"> |
| Horizontal slot | **Teardrop the ends** or oversize | <img src="docs/screenshots/fix-slot-teardrop.webp" alt="Horizontal slot, before and after" width="430"> |
| Floating hole | **Bridging steps**, one layer each, or a countersink | <img src="docs/screenshots/fix-counterbore-steps.webp" alt="Floating hole, before and after" width="430"> |
| Round boss on its side | **Square with chamfers** or a flat underside | <img src="docs/screenshots/fix-boss-square.webp" alt="Round boss on its side, before and after" width="430"> |
| Flared lip | **Fill under the flare**, extend the lip or trim it flat | <img src="docs/screenshots/fix-flared-lip.webp" alt="Flared lip, before and after" width="430"> |
| Overhanging lip | **Chamfer underneath** or trim it flush | <img src="docs/screenshots/fix-lip-chamfer.webp" alt="Overhanging lip, before and after" width="430"> |
| Long bridge | **Corners** under each end or a peak | <img src="docs/screenshots/fix-bridge-corners.webp" alt="Long bridge, before and after" width="430"> |
| Bottom not flat | **Extend to the plate** | <img src="docs/screenshots/fix-off-plate.webp" alt="Bottom not flat, before and after" width="430"> |
| Shelf or tab | **Wedge underneath**, at a slope you can set | <img src="docs/screenshots/fix-wedge.webp" alt="Shelf or tab, before and after" width="430"> |
| Shelf above another feature | **Join to the feature below** | <img src="docs/screenshots/fix-join.webp" alt="Shelf above another feature, before and after" width="430"> |
| Shelf you want left as it is | **Custom support**, a separate block with a layer of air above and below | <img src="docs/screenshots/fix-support.webp" alt="Shelf you want left as it is, before and after" width="430"> |
| Fillet under an overhang | **Chamfer**, a smaller fillet or none | <img src="docs/screenshots/fix-fillet-chamfer.webp" alt="Fillet under an overhang, before and after" width="430"> |
| Drafted wall | **Straighten** from the bottom or the top edge; fillets and chamfers go back on | <img src="docs/screenshots/fix-draft.webp" alt="Drafted wall, before and after" width="430"> |

A fix that would cover a hole, or that the part has no room for, is refused with the reason and left for support.
More on every option: [Scan and fix](#scan-and-fix).

### And the rest

| Feature | What it does | |
|---|---|---|
| **Hover to learn** | Point at a coloured face and a small box names every check it fails, with the cheat sheet's picture. | <img src="docs/screenshots/hover-tip.webp" alt="Hover to learn" width="430"> |
| **Rotate with rings** | Drag a ring or type an angle. The part settles back on the plate and every check runs again. | <img src="docs/screenshots/rotate-rings.webp" alt="Rotate with rings" width="430"> |
| **Lay on face** | Click any flat side to put it on the plate. | <img src="docs/screenshots/lay-on-face.webp" alt="Lay on face" width="430"> |
| **Auto-orient** | Turns the part to the way up that needs the least support. | <img src="docs/screenshots/auto-orient.webp" alt="Auto-orient" width="430"> |
| **Compare, overlay** | What the fixes added in green and removed in red, with arrows to step from one change to the next. | <img src="docs/screenshots/compare-overlay.webp" alt="Compare, overlay" width="430"> |
| **Compare, side by side** | The original and the fixed part turning together. | <img src="docs/screenshots/compare-side.webp" alt="Compare, side by side" width="430"> |
| **G Code Viewer** | Slices the part inside LayerWise and plays it layer by layer. No slicer to install. | <img src="docs/screenshots/gcode-viewer.webp" alt="G Code Viewer" width="430"> |
| **DfAM report, web page** | One file to email, with a 3D view the reader can turn. Nothing to install. | <img src="docs/screenshots/report-html.webp" alt="DfAM report, web page" width="430"> |
| **DfAM report, PDF** | What passes, what fails and what to change, with pictures. | <img src="docs/screenshots/report-pdf.webp" alt="DfAM report, PDF" width="430"> |
| **Schematics PDF** | A one page drawing sheet, to ISO / BS 8888 or ASME, that dimensions itself: holes with their counterbores, slots, steps, radii and angles, measured from one corner, on true line drawings. Works on STL files too. | <img src="docs/screenshots/schematic.webp" alt="Schematics PDF" width="430"> |
| **Choose how much** | Three cards for each view, Basic, Standard or Complete, with the sheet shown as it will be written. | <img src="docs/screenshots/schematic-picker.webp" alt="The schematics picker" width="430"> |
| **Guided tutorial** | Two short tours on a sample part: one of the window, one of fixing. | <img src="docs/screenshots/tutorial.webp" alt="Guided tutorial" width="430"> |
| **Import Sample Part** | Seven sample parts under File, a different one on every click, each built to show a different handful of checks and fixes. | <img src="docs/screenshots/sample-parts.webp" alt="The seven sample parts" width="430"> |
| **Light and dark** | Switch at any time. Reports always print light. | <img src="docs/screenshots/theme-dark.webp" alt="Light and dark" width="430"> |

Also: STEP, STL, OBJ and 3MF export, wireframe, a view cube, five interface sizes, and printer settings for layer
height and nozzle that move every limit with them.

## The ten checks

| # | Rule | What LayerWise does |
|---|------|---------------------|
| 01 | The 45° rule | Colours every sloped underside green / amber / red. Thresholds follow the layer height (see below). A chamfer or fillet in the bottom 0.5 mm is the elephant's-foot fix, not an overhang, and stays green. A round boss on its side (a convex cylinder with a horizontal axis) is listed as its own finding: its curved underside is awkward to support, and Scan and fix squares it off (0.5.6). A flared lip (a revolved skin that leaves its flat lip almost horizontal, a bell mouth or a cowl inlet) is one finding too, with the skin's exact profile attached, and Scan and fix fills under it with a cone (0.5.8). |
| 02 | Bridging | Finds flat undersides, walks their boundary to see which edges have material below, and measures the free span. Bridge (opposite or meeting anchors), lip, short lip, cantilever or island. A narrow strip held along its whole inner edge by a wall (a lip off the top of a wall, closed by buttresses or not) is a lip judged by its width, not a bridge of its length (0.5.13), and when it is straight Scan and fix chamfers under it. A bridge is clean to 20 mm, rough to 40 mm and fails beyond (0.6.9; it had been amber to 50 mm), and every flagged one (amber or red, 0.6.10) that is a straight strip between two things a corner can stand on is offered corners under its ends. A ceiling is read as the strips it is made of, each cut at its supports, so a strip over a crossing wall is two bridges and a T-shaped underside is an arm and a stem (0.6.10). An edge that runs into a rounded corner is anchored like one over a wall (0.6.9: the top of a window with filleted corners had read as a ceiling with nothing under any edge), a slope under an edge only anchors it when the slope stands on something, a flat underside within 1 mm of the plate is listed as the bottom not being flat, not as a bridge, and a strip narrower than 0.3 mm is not listed at all. Since 0.6.14 a flat underside with a top a layer (up to 0.35 mm) straight under all of it is listed green as resting on a support: a custom support modelled as a body of its own, or the part itself a layer away. |
| 03 | Chamfers | Finds concave fillets (cylinder patches, torus faces in STEP) and flags the ones that run to horizontal under an overhang: a 45° chamfer there prints support-free. |
| 04 | Fillets | Advisory. Lists sharp convex edge chains by length, bottom edges separately (elephant's foot); a 0.4 mm fillet or chamfer finishes them. Never fails a part. |
| 05 | Draft angles | Planar walls tilted 0.5° to 6° from vertical with some height to them. Reports the top/bottom size difference. |
| 06 | Horizontal holes | Recognises round holes (B-rep faces in STEP, least-squares cylinder fits in meshes). Horizontal ones are amber up to Ø8, red above. Vertical ones listed as OK. Slots too (0.5.9): two concave half-cylinders of one radius on parallel axes, arcs facing away from each other, are one obround whose rounded ends are crowns like a hole of its width; a horizontal slot is judged like that hole, and reads as self-supporting once nothing on its arcs leans down past 45°. |
| 07 | Floating holes | A flat ceiling touching a vertical hole. A ring shoulder recessed into the part sags into the hole (red); the modelled two-step fix reads as bridged steps (green to 20 mm) with amber corner fillers. A hole that merely passes through an underside open to the air is not floating: through a bridge it lands on the bridged layer (green or amber with the span), through a cantilever or island the face itself needs support and reads grey here (checks 02 and 08 own it). A blind hole printed mouth-down is a small circular bridge, banded by its diameter. |
| 08 | Custom supports | Groups everything 01, 02 and 03 failed into support regions, drops a ray to see what each stands on (plate: clean, part: scars), estimates the volume, draws the pillars. |
| 09 | Orientation of part | Scores laying each large hull face down plus the six axes by support area and height. Pick one and click **Apply this orientation**; every check re-runs. Since 0.6.17 it also says, in red and first in its list, when the part as it stands has almost nothing in its first layer (under 2 mm²: standing on a point or an edge of a curved face): there is no first layer to print and a slicer refuses it without supports. |
| 10 | The 4-5-5 strength check | In the list but unticked by default, and Run DfAM Simulation checks leaves it as set. Measures thickness the way the printer sees it: walls in the layer plane (a horizontal ray into the part, what the perimeters have to fit into) in extrusion lines, floors and roofs straight up or down in layers; a sloped face gets both and keeps the worse verdict. Six rays per face and the median, so a long STL sliver is judged along its length. A ray that leaves through a surface more than 60° off facing back (a slot wall, a corner, a wedge) has crossed no wall and counts as thick. Thin material around a hole that breaks out through a sloped face is reported as one "thin lip" finding per hole. The settings card (4 · 5 · 5 · 30% strong, 2 · 5 · 3 · 5% prototype). |

## Scan and fix

The repair wizard, 0.5.0 (phase 1 of [docs/ROADMAP.md](docs/ROADMAP.md)). STEP files only: the fixes edit the
solid's faces, and a mesh has none to edit, so the button only appears for a STEP model. Press **Scan and fix**
(or Ctrl+F) and the wizard queues every flagged finding of checks 03, 05, 06 and 07, the round bosses and flared lips of check 01, and the lips, bridges and cantilevers of check 02,
flies the camera to each one, marks it (its faces tinted in the finding's colour and outlined, drawn on an overlay
layer so the mark reads through the model and the preview from any angle, 0.5.14), and shows a card at the bottom-right of the view with the ways to fix it as tabs. A fix that adds
material (a chamfer under a lip, a chamfer or fillet in a recovered corner) is first checked for clearance (0.6.1,
`src/layerwise/fix/clearance.py`): the faces it attaches to are sampled over the band it would cover and every
sample pushed a little way into the material must lie inside the solid, so a hole, a slot or a pocket opening
there refuses the fix with its name ("would cover the Ø8.0 mm hole behind it") and the finding is left for the
slicer's support; Apply to all skips it and carries on. The chosen option is cut into
a copy of the solid straight away and drawn, in blue, over the faint original; the card says whether the check
would clear. The numbers an option takes (an oversize amount, a step thickness) sit under the tabs. **Apply** cuts
it into the model and re-runs every check; **Skip** leaves it; **Apply to all N similar** repeats the choice over the
rest of that kind and **Skip all N similar** leaves them all; **Back** returns to what was skipped last and **Forward**
skips it again (0.6.12); **Undo** puts the previous solid back; **Finish** asks whether to export the STEP now or go back to
the view with the fixes in place; **Export STEP** (bottom right of the viewport, Ctrl+S, also File > Export Model As.. > STEP) writes
`name_fixed.step` next to the original at any time
and lists what changed, ready to copy into your CAD (the exported file is a plain solid with no feature tree, so
your CAD model stays the master). Esc or the cross closes the wizard; applied fixes stay in the model until you
reload the file.

**Compare** (View > Compare with the original, the Compare button beside Export STEP, or C) shows what the
fixes changed once the wizard is closed. Since 0.6.15 it works the way the CAD tools' own comparisons do
(SolidWorks' Compare Geometry, Autodesk's viewer, NX's Compare Body: material added and material removed each in
a hard colour of its own, as an overlay or side by side). **Overlay** draws one model in grey with what the fixes
**added in green** and what they **took away in red**; Original / Fixed (O) picks which of the two is the solid
one, and the other's changes are drawn over it half transparent. **Side by side** (S) puts the original on the
left and the fixed model on the right, on one camera, so they turn together. Each colour has a tick to hide it;
**See-through** fades everything that did not change, so a change behind a wall shows; **Wireframe** draws the
other model's edges over the solid one; and the arrows (N and P) fly the camera from one changed place to the
next ("Change 3 of 10"), which is what finds ten 5 mm blocks on a 230 mm trim. The panel bottom-left also gives
the change in volume and the new surface. Esc, or picking a check, goes back to the checks. The original is kept from the first fix on and
turns with the model, so the comparison holds after a rotation (`src/layerwise/compare.py`: triangles the two
meshes share corner for corner are unchanged, and the few hundred left round each fix are tested against the
other surface). The HTML report carries the two flat views in its **3D view** (`src/layerwise/report3d.py`): the
model itself, to turn, zoom and move in the browser, coloured by the checks, with Fixed and Original beside it
when Scan and Fix has changed the part. It is inside the one report file (the mesh packed and deflated, a small
WebGL viewer written for it, nothing fetched from anywhere) and is left off the printed page.

The options, every one a boolean cut by OpenCascade (`src/layerwise/fix/holes.py`):

| Finding | Options |
|---|---|
| 06 Horizontal slot (0.5.9) | An obround through-hole with a horizontal axis: two concave half-cylinders of one radius on parallel axes, arcs facing away from each other (`slots()` in `rules/geometry.py`). Its rounded ends are crowns like a hole of the slot's width, its flat top a short bridge. **Teardrop the ends** (each crown re-cut as a 45° slope up to the flat top, or an apex over the top arc of an upright slot; recommended), **Oversize** (the slot cut a little wider; still amber). |
| 06 Horizontal hole | **Teardrop** (45° apex on top, the bottom stays round; recommended over Ø8), **Oversize** by 0.05 to 1 mm (recommended at Ø8 and under; the check still marks it amber, it is still a horizontal hole), **Diamond** (apex top and bottom). |
| 07 Floating hole | **Bridging steps** (a one-layer slot across the bore, then a one-layer square across the slot: Paul's hand-modelled fix, recommended; the check then reads the four corner fillers amber, nothing to change), **Countersink** (a 45° cone from the bore up to the hole; changes the seat of a bolt head). Only a shoulder recessed into the part is a target (0.5.3): a hole through an unsupported underside is that face's problem, grey, never queued. |
| 01 Round boss on its side (0.5.6) | A cylinder sticking out of a wall with a horizontal axis, wrapping all the way round (`src/layerwise/fix/bosses.py`). **Square with chamfers** (the boss becomes a square of side 2r with a 45° chamfer on its four long edges, the round boss inscribed so nothing is lost; one fuse of an octagonal prism along the axis, then the coaxial hole through it cut again; recommended, Paul's own DfAM move), **Flat underside** (the round top and sides stay, the underside becomes a flat of the chosen width with 45° chamfers up to the round sides; one cut trimmed to the boss's own envelope). Either way a plain block of support sits under a flat face and comes away clean; the card notes that check 02 will read the flat as a cantilever. |
| 01 Flared lip (0.5.8) | A revolved skin (a surface of revolution or a torus on a vertical axis, convex) that leaves its flat lip almost horizontal, so the ring at the bottom is an overhang right where support scars the surface; the skin's profile is read off the B-rep, so the height where it reaches the safe angle is exact (`src/layerwise/fix/flares.py`). **Fill under the flare** (a solid ring revolved about the lip's own axis: a cone at the chosen angle, 45° by default, from the lip's plane up to where the skin reaches that angle, meeting it tangent; one fuse; the opening, the inside and the height stay exactly as they are; recommended), **Extend the lip** (the same cone carried on below the lip until it reaches the opening's radius plus a small flat, so the lip keeps its own radius outside and the part grows longer by the drop), **Trim the lip flat** (one cut at that height; the part gets shorter and the opening wider, and on a thin skin the flat cut leaves a feather edge inside, which check 10 flags and the card says so). All three are bodies of revolution, so features blended into the skin higher up (a side hole) are never touched; notches cut into the lip band are filled by the first two. |
| 02 Lip (0.5.13) | A flat strip hanging out sideways from a plane wall, held along its whole inner edge (the wall under it) and free along its outer edge, closed at its ends or not: the overhanging top of a perimeter wall, a flange along a rim, the proud part of a wall thicker above than below. Read off the ceiling's boundary (`rules/r02_bridging.py`, `lip_geometry`): the inner and outer edges must both be straight, the wall under the inner edge vertical, and the strip narrower than a quarter of its length (`src/layerwise/fix/lips.py`). **Chamfer underneath** (one fuse of a triangular prism the lip's full length: a flat face from the lip's outer bottom edge down to the wall at the chosen angle, 45° by default and up to what the wall's height allows, so the overhang prints as a chamfer; the lip's top, its outer face and the wall below the chamfer are untouched; recommended), **Trim the lip flush** (one cut; the outer face moves in by the lip's width). The prism runs 0.3 mm past the wall, into the lip and into a buttress at a closed end, the cowl's lesson, so the fuse never silently does nothing. |
| 02 Bridge (0.6.8 to 0.6.10) | A flat ceiling anchored at both ends and longer than the profile's 20 mm clean span (amber to 40 mm, red beyond): the top of a window or slot through a wall, the roof of a pocket open at the front. A target is one free span of a straight strip (`rules/r02_bridging.py`, `bridge_spans`): a stretch with a free edge down each side, from one support to the next, where a support is a wall standing under the strip or a stretch held along a long edge. Under each end there must be an upright wall, or a rounded corner that runs down into one (any surface that starts level with the ceiling, faces down or sideways all the way and runs straight across the wall; the housing's slots end in a spline corner the translator wrote as a general surface). The arm of a T that runs into the other arm hangs from it and is listed with no fix until that arm has its corners. **Corners** (one fuse of a prism across the full width: a gusset under each end, with two numbers, the flat left in the middle and the corner's angle from the ceiling; recommended), **Peak** (the two slopes meet in the middle, nothing left to bridge). The numbers a card opens with are fitted to that opening: 20 mm of flat at 45° where the wall under the bridge is tall enough, else 45° with as little flat as fits up to 40 mm (the bridge goes amber), else 40 mm with the steepest angle that still stands on the wall (the slopes are then an overhang check 01 marks, and the card says at what angle). A corner taller than its wall is refused with the angle that would fit, and is drawn cut off at the wall's bottom, never below the plate. At a rounded corner the prism runs through the fillet to the wall behind. Refused too where it would cover a hole or slot in the wall (`src/layerwise/fix/bridges.py`). |
| 02 Off the plate (0.6.9) | A flat underside within 1 mm of the plate with nothing under it: the part's bottom is not flat there (copies of a module placed a fraction of a millimetre out of level). **Extend to the plate** (each B-rep face of it is extruded straight down to the plate and fused on, starting 0.3 mm inside the wall; `src/layerwise/fix/plate.py`). |
| 02 Cantilever (0.6.12) | A flat face hanging out from a wall on one straight edge with nothing under the rest: a tab, the flat under a boss, a shelf. It must be a single plane of the solid. **Wedge underneath** (a 45° slope from the face's outer edge down and back to the wall, its sides the face's own outline carried straight down; the wall is measured with rays level by level, so it can be any surface and lean away, and the wedge's back is buried in it). Refused, and left for support, where the wall under the shelf has an opening, where the shelf has a window through it, where the wall leans away faster than the slope, or where it is too thin or too curved to fuse into. The slope can be set from 45° to 70°. **Join to the feature below** (0.6.13: offered when the whole face has a top standing straight under it, which a part with symmetry has under nearly every tab; the face is carried straight down onto it, outline, window and all, buried in it no deeper than it is thick, and where the wall behind leans away the gap is filled back to the wall's measured line). It is the first choice when what stands under the face is its twin (one level face within a quarter of its area), when the wedge would run into the feature anyway, and when no wedge can be built (a window through the face, or an edge too short to stand one on: a rib's end); otherwise the wedge is. Refused where part of the face has nothing under it, where it would land on a slope, where the feature below is too thin to bury it in, or where the wall behind has an opening. Since 0.6.13 the face need only be flat, however the translator wrote it. **Custom support** (0.6.14: offered wherever the join is; a block of its own stood between the face and what is under it, with one layer of air above it and one below, so the part is not changed and the block breaks away. Its top is the face's own plane one layer lower, its bottom the plane of the top under it one layer higher, and its outline the face's outline less everything that comes within the side gap (0.4 mm, settable from 0.2 to 2) of the column between the two. Refused where part of the face has nothing under it, where what is under it is not one flat top, where less than a millimetre (or five layers) of block would fit, or where no piece two line widths wide is left clear of the walls. The block is a separate solid in the exported STEP: keep it with the part when you slice.) Since 0.6.15 it is also offered where none of the part is under the face: the block then stands on the build plate, with a layer of air under the face only, and is refused when it would be more than twenty times taller than it is wide. Since 0.6.18 the face need not be one plane on one straight edge for the support: any flat hanging underside (several faces, a freeform face, one with rounded edges, an unsupported ceiling of 2 mm² or more) is a target with the Custom support as its option, and a block may be two layers thin. **Apply to its mirror twin too** is a tick box on any card whose finding has the same feature, mirrored along one axis, in the queue with the same option. |
| 03 Fillet under an overhang (0.5.1) | All three start by removing the fillet's faces with the kernel's defeaturing, which extends the faces either side until they meet on a sharp edge (`src/layerwise/fix/fillets.py`). **Chamfer** (a 45° chamfer on that edge, the fillet's size by default; recommended), **Smaller fillet** (a new radius; the check still flags it and the flat left behind can read as a cantilever on 02), **Remove** (the sharp corner). Curved (torus) fillets take the same options; where the kernel's defeaturing will not remove a ring (it hands the solid back untouched, which the code now detects), **Chamfer** falls back to fusing a revolved triangle into the corner instead, which holds the whole cove, so no removal is needed (0.5.10). |
| 05 Drafted wall (0.5.2, fillets and chamfers 0.5.4) | The kernel's draft-angle operation turns the wall vertical about a horizontal pivot line and re-trims the faces either side (`src/layerwise/fix/drafts.py`). **From the bottom edge** (the bottom edge stays put, the top moves, the footprint on the plate is unchanged; recommended), **From the top edge** (the top edge stays put, the bottom moves, the top face keeps its size). The card says how far the moving edge goes and what the wall meets along its edges. A wall that meets fillets or chamfers (corner fillets, a filleted or chamfered top, a fillet at its base, a filleted pocket floor) has them lifted off first with the kernel's defeaturing, together with every blend they run into, is straightened, and gets them back; the pivot is the wall's true bottom or top edge once the fillets are gone. A fillet or chamfer on the wall's own bottom or top keeps its line on the flat face it sits on, so it comes back bigger or smaller to meet the moved edge (0.5.5; the card says the new radius); corner fillets between two walls keep their radius. |

Tools are cut 0.02 mm proud of the faces they replace so the kernel never resolves two coincident surfaces, and
run 1 mm past an open end of a hole (a blind end is found by probing just beyond it) so no skin is left. The
recovered edge after a fillet removal is found from the fillet's two neighbours (the faces sharing its long
boundary edges): the edges their rebuilt images have in common. A fillet the kernel cannot remove (one that blends
into others at a corner) comes back as an error on the card, never as a broken solid. Every
candidate is validated by the kernel before it is offered; one it cannot build is reported on the card, never
applied. The card judges the hole in front of you, not the count: after the cut it looks for a flagged hole of the
same kind on the same axis at the same place. Checks 01, 02 and 10 are confirmed clean after every option on the
holes test part (`tests\check_fix.py`), and the bracket test part (six targets, a blind hole, a hole that runs
through a boss and the wall on one axis) goes fully clean on 06 and 07 through the wizard: four teardrops and two
pairs of steps, 0.05 to 0.1 s per candidate.

## First-run tutorial

On a first start, once the licence box is out of the way (trial started or key entered), a welcome card first
asks for the look, Light or Dark, as two small painted pictures of the window that apply the moment one is
clicked (Paul, 08/12/2026), then offers **Start the tutorial** (0.6.0, `src/layerwise/ui/tutorial.py`). Two tours, both in Help from then on: **Start the
tutorial** walks the window in eleven coach-mark steps (the window dims, one area is lit, a card beside it says
what it is for; Enter is Next, Esc is Skip; the sample bracket loads as the tour opens, after a prompt if another
model is in the view, and the colour step cycles the box), and **Fix a part** (offered on a centred Yes /
No card when the first tour finishes) loads the tutorial bracket, an injection-moulded wall bracket that fails
every check (`assets/tutorial/bracket.step`, also one of the seven under File > Import Sample Part), and walks orbiting, the
rings, Lay on face, Auto-orient and Reset (a call-out, not a try-it), Scan and fix with every kind of fix (the
spotlight moves to the wizard's Skip button while a refused fix is current), Finish, and call-outs for the G-code
preview and the report. Try-it steps keep the lit area live to the mouse (the view is cut out as well
on the steps that act on the model, so it stays clear and takes the ring drags) and say Done on the window's own
signal (a rotation applied, the wizard opened, the queue emptied); "Do it for me" on each calls the same method a
click would. Nothing is mandatory (0.6.5): Next and Back work on every step, and each step sets up what it needs
(the sample as loaded on step 2, the part back in its loaded pose for Scan and Fix, the wizard opened or closed,
the fixes so far carried across a close and reopen so Finish still writes them), so a step reads right reached
either way or with the steps before it skipped. Esc skips the tour. A wizard closed by hand on the Fix every
finding step (Finish pressed early, or its X) moves the tour on to Finish, shown as done over the fixed part
(0.6.6). A target inside the lit view (the wizard's card, or its Skip button while a refused fix is current) gets
its own frame, amber for Skip. Targets are the window's own widgets, so UI size and window size do not
matter; nothing in the window itself changes for the tour, which is one translucent widget over it. The welcome
card is shown once per PC (`tutorial/offered` in the settings).

## How it works

- **Left pane:** printer profile (layer height and nozzle; the line width is nozzle x 1.125), one toggle per rule with a
  traffic-light status dot, a "colour the model by" picker, view buttons, and a findings list. Clicking a finding
  flies the camera to it, outlines the triangles involved and draws any helper lines (hole axes, bridge spans,
  support pillars, sharp edges). Findings of one kind collate into a single line with the count and the range
  ("4 vertical holes, Ø6.0 to Ø12.0", "42 drafted walls, all 5.5° off vertical"); clicking it outlines all of them.
- **Right pane:** the model on a build plate, coloured green / amber / red by the selected rule. The plate is
  invisible from below so the undersides are easy to inspect (the **Below** button). The plate sizes itself to
  the part: a square 40 mm wider than the part's footprint, so every model lands on a plate with room around it.
- **Hover the model** and a small box by the cursor names every check that struggles or fails on that face, with
  the finding it belongs to (nothing shows on clean faces).
- **G Code Viewer** (under Scan and Fix, F7) slices the part with the slicing engine that ships inside
  LayerWise at the **Print preview** settings (walls, top and bottom layers, infill pattern and density, with the
  two 4-5-5 card presets as one-click chips) and draws the toolpaths over a ghost of the model. A layer slider
  on the right edge plays the print from the bed up, the legend bottom-left lists each feature with its length and
  hides it on a tick, **Back to checks** (or Esc) returns to the DfAM colouring. See "Print preview" below.
- **Run DfAM Simulation Check** (top of the action stack at the bottom of the left pane, F6) switches every check
  on (the optional strength check, 10, stays as you set it), runs them behind the progress box and colours the model by the worst result per face. It is also the way out
  when a file was opened with "Position the part first": until it is pressed no check runs while the part is moved.
  **Scan and Fix** sits under it for STEP files. The **Export As** menu beside G Code Viewer (the same items are
  under File) offers the **DfAM Overview Document** (the report, PDF or HTML, Ctrl+E: asks where to save and opens
  it when done), **Create Schematics PDF** (Ctrl+D: a one-page A4 landscape drawing sheet, top, front,
  right and isometric views to one stated scale with overall dimensions, a title block and each check's verdict in
  the notes; since 0.6.19 the three views are true line drawings with centre lines on holes, bosses and slots, and
  since 0.7.0 the sheet dimensions itself: a picker offers Basic, Standard or Complete for each view (three tiers since 0.7.1), the drawing standard (ISO / BS 8888 in first angle, or ASME Y14.5 in third angle) and the line, text and part colours (both since 0.7.2), the
  corner to measure from, and the sheet as it will be written, for STL files as well as STEP) and **Export Model As..** STEP, STL, OBJ or 3MF (the model as it sits, orientation and fixes included). **Wireframe** (under Orientation, W) draws the triangle edges
  instead of solid faces, still coloured by the checks.
- **View cube** (top right, as in Fusion 360): the labelled cube follows the camera. Hovering highlights the face,
  edge or corner under the cursor; click it to snap the view that way (a corner gives an isometric view). Click
  and drag on the cube to orbit. The four arrows around it turn the view by 90°, the two curved arrows roll it by
  90°, and the house goes home (isometric, framed on the model; the Home key does the same).
- **Light and dark themes.** The sun / moon button at the top right of the left pane switches between the paper
  white CDG look and an OrcaSlicer-like dark theme (same navy / blue / sky accents on dark greys); the choice
  is remembered. Reports are always rendered in the light palette.
- **Colour the model by** defaults to **All checks (worst result per face)**: every face takes the worst colour
  any check gave it, and the findings list shows every finding from every check, failures first. Pick a single
  check to see its own colouring and advice. A check with findings but no face colouring (rule 09) keeps the
  all-checks colouring on the model.
- **Orientation group**, OrcaSlicer style. **Rotate (R)** puts three rings around the part (X red, Y green,
  Z blue); drag a ring to turn the part about that axis. Tick marks every 5° and the eight 45° snap spokes
  appear on the ring you hover, the angle snaps to 5° steps while the cursor is on the ring band and to 45°
  steps inside it (on the spokes), and a value box follows the cursor with the angle. Releasing re-seats the
  part on the plate and re-runs every check. While Rotate is on, a transform panel floats at the top-left of
  the viewer, as in Orca: **Rotate (relative)** applies what you type and clears, **Rotate (absolute)** shows
  the rotation since the file was loaded (world XYZ) and accepts a target, the arrows reset each row, Size is
  the current bounding box, and Done leaves the mode and re-runs every check behind a "Reapplying DfAM checks"
  progress box (the same box appears on its own whenever a re-run takes more than about half a second).
  **Lay on face (F)**
  draws the flat faces of the part's convex hull as translucent patches; hover one and click it to put that face
  on the plate. The X / Y / Z step buttons turn it by 90, 45, 15, 5 or 1 degrees, **Auto-orient for printing**
  (Ctrl+R) applies the orientation rule 09 scores best (least support, then lowest), and **Reset** goes back to
  the as-loaded pose.
- **File > Export report (HTML)** (Ctrl+E) writes a single self-contained HTML file next to the model
  (`<model>_layerwise_report.html`): logo, model and printer details, a failing / struggling / clean summary,
  isometric and from-below views coloured by the worst rule, then every rule's summary and findings. Nothing to
  install on the reader's side; mail it or drop it on the share.
- **File > Export report (PDF)** (Ctrl+P) writes `<model>_layerwise_report.pdf`: page 1 is the pass / fail list
  beside the isometric view, page 2 the top, below, front, back, left and right views coloured by the worst rule,
  then one section per rule with its findings and, for the rules that struggle or fail, the part coloured by that
  rule. Rendered by Qt itself (QTextDocument into QPdfWriter), so there is nothing extra to install.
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

Requires Python 3.12 or 3.13 on Windows (3.13 since 23/10/2026: cadquery-ocp 8.0, PySide6 6.12, trimesh 5.1).

```bat
setup.cmd
run.cmd
```

`requirements-lock.txt` holds the exact versions the current release was built with, for when a newer library misbehaves.

`setup.cmd` installs the app plus the `dev` extras (`mapbox-earcut` and `manifold3d` for the test-model generator,
`embreex` for the fast ray engine). Without `embreex` the thickness and support checks fall back to a sample of
the faces and say so in the model notes.

`run.cmd path\to\model.step` opens a model straight away.
`run.cmd model.stl --screenshot out.png` renders the window to a file and exits (used for smoke tests); add
`--preview` to press Preview G-code first and grab once the toolpaths are up, which is how the frozen build's
bundled slicing engine is checked (`dist\LayerWise\LayerWise.exe part.stp --preview --screenshot out.png`; the frozen exe
ignores `--no-licence-check` since 0.5.12, so the build PC needs its own licence key or a live trial),
or `--fix` to open Scan and fix on the loaded STEP and grab once the first preview is up. Run these bare: wrapped
in Git Bash's `timeout` the window never renders and the grab never comes.

Developer scripts:

- `python tools\make_branding.py` regenerates the logo, lockup and icon.
- `python tools\make_arrows.py` regenerates the spin-box and dropdown arrow icons in `assets\ui` (Qt drops the
  native arrows once a border is styled).
- `python tests\models\make_test_models.py` builds one test part per rule (bracket, bridge, fillet, draft, holes
  as STL and as STEP written through OpenCascade, thin walls, everything) plus `dfam_test_bracket.step`, a mounting
  bracket with six hole targets for Scan and fix (Ø5 / Ø8 / Ø12 through a wall, a blind Ø6 in a boss, two
  counterbores from below, one from above, an overhanging shelf, a filleted inner corner), and `dfam_test_fillet.step`,
  the fillet part as a solid (R8 concave fillet under one wing of the slab, an 8 mm chamfer under the other), and
  `dfam_test_draft.step`, a 40 mm cube with its four walls drafted 2° by the kernel's own draft-angle operation.
- `python tools\make_screenshots.py [name ...]` retakes this README's pictures from the real window on the generated parts.
- `python tests\check_rules.py [name] [--layer 0.2] [--geometry] [-v]` runs every rule over the test models headless.
- `python tests\check_samples.py` proves the seven sample parts of File > Import Sample Part: each loads, flags what it
  was built to flag, every recommended fix clears, and the deal never repeats a part. `python tools\make_samples.py`
  remakes the six generated ones.
- `python tests\check_compare.py` proves Compare: a fixed hole shows as changed, a model against itself does not.
- `python tests\check_schematic.py` proves the schematics sheet's line views: every STEP part's three views hold the
  part's outline and line up round one front, a mesh's views are read off its facets, and the sheet is written and read back.
- `python tests\check_dimensions.py` proves what the sheet dimensions: every figure is the true distance from the datum to
  something that is there, the callouts of parts built to a drawing, a mesh against its STEP twin, the hole table.
- `python tests\check_layout.py` proves where the dimensions go: every part at every level laid out with nothing
  overlapping, crossing or out of its cell, and the picker's logic. It measures text, so it needs real fonts: it
  runs on the ordinary Qt platform, not the offscreen one (which draws every letter as a box).
- `python tests\check_brep.py` proves the B-rep path on the holes STEP part: the solid kept after loading, rotated
  with the mesh, cut, rebuilt, re-checked, written to STEP and read back with the same verdicts.
- `python tests\check_fix.py [--keep]` proves Scan and fix headless on the same part: every option on every target
  builds, validates and gives the expected verdict; the recommended ones applied in turn leave checks 06 and 07
  clean, through a STEP round trip (`--keep` leaves `dfam_test_holes_fixed.step` for the app).

## Stack

PySide6 (window), pyvista / VTK (viewport), trimesh + manifold3d (STL, OBJ, 3MF, booleans), embree via `embreex`
(ray casting), OpenCascade via `cadquery-ocp` (STEP read and write), numpy / scipy (analysis).
Packaged with PyInstaller plus Inno Setup (see Packaging).

## Licensing

LayerWise runs as a 14 day trial after the first start, then needs a licence key. The key is an Ed25519 signature
over the licensee's name, company, machine ID (or `*` for any PC), issue date and optional expiry; the app
verifies it offline against the public key in `src/layerwise/licence.py`, no server involved. The trial start is
recorded in the registry and in a hidden file under LocalAppData, tagged with the machine ID, so a reinstall does
not restart it, and the app refuses to run if the clock has been set back past its last run.

What the customer sees: on first start a box offers **Try free for 14 days** or a key field, with the machine ID
(`LW-XXXX-XXXX-XXXX`) and a Copy button. During the trial the title bar shows the days left and Help > Licence
shows the status. When the trial ends, opening a model brings the box back asking them to email
paul.sharman@cdg.uk.com with the machine ID (the button prefills the email).

Issuing a key (Paul's PC only; the private key lives in `C:\dev\layerwise-keys`, never in the repo):

```bat
.venv\Scripts\python.exe tools\make_licence.py --name "Jane Smith" --company "Acme Ltd" --machine LW-1A2B-3C4D-5E6F
.venv\Scripts\python.exe tools\make_licence.py --name "Acme Ltd" --company "Acme Ltd" --machine * --expires 2027-10-19
.venv\Scripts\python.exe tools\make_licence.py --check LW1-....
```

**Licence Maker** is the easier way: `tools\build_licence_maker.cmd` builds `dist\LicenceMaker\LicenceMaker.exe`
(PySide6 + cryptography only, about 60 MB, never shipped to customers). Leave `layerwise_signing.key` in
`C:\dev\layerwise-keys`, where it looks: never keep it in `dist`, which the next build wipes, and a second copy of the key
starts a second list of issued keys beside it. Fill in name, company and the customer's machine ID (or tick Any PC), set an
expiry if you want one, press Generate: the key is on the clipboard, **Copy email text** gives a ready-to-send
email, **Save as .lwlic** writes a file the customer can load, **Check a key** shows who any key belongs to, and
the ledger below lists every key issued (click a row to copy it again).

Every key is appended to `licences.csv` beside the private key. Keys start with `LW1-` and are about 240
characters; customers paste them or load a `.lwlic` file. `run.cmd model.stl --no-licence-check` skips the gate
for smoke tests.

## Packaging

`build.cmd` makes the one-folder app with PyInstaller and, when Inno Setup 6 is installed, the installer.
When ISCC.exe is missing it says where it looked (`%ProgramFiles(x86)%\Inno Setup 6`,
`%LocalAppData%\Programs\Inno Setup 6`) and how to install it (`winget install --id JRSoftware.InnoSetup -e`);
`build.cmd --no-exe` rebuilds only the installer from an existing `dist\LayerWise`.

- `layerwise.spec`: one-folder, windowed (no console), `assets\layerwise.ico` as the exe icon, `assets\` bundled.
  OCP, VTK and embree keep their DLLs in delvewheel `*.libs` folders that PyInstaller does not see, so the spec
  copies those folders in under their own names and the packages' import-time `add_dll_directory` calls find them.
  OCP's ~320 re-export subpackages are collected whole. `embreex` also needs its dist-info (`copy_metadata`): its
  import reads its own version, and without it trimesh silently loses embree (see Status). Unused Qt modules
  (WebEngine, Pdf, Qml, Quick, 3D, Charts, Multimedia, designer tooling) are excluded.
- Since 0.6.16 there are two such processes (the one a fix waits for, and one that works ahead on the next
  card), both started when a STEP file opens, and the window keeps what it made of each STEP file it opens in
  `%LOCALAPPDATA%\LayerWise\cache` (the last twelve files or 600 MB) to reopen it in a fraction of a second.
- The fix engine (0.5.10, `src/layerwise/fix/engine.py`) runs the kernel's work for Scan and fix in a second
  process, which in the frozen app is `LayerWise.exe` re-launched by `multiprocessing` (spawn). That only works
  because `app.main()` calls `multiprocessing.freeze_support()` before anything else: the re-launched exe then
  acts as the worker and returns instead of opening a second window. The worker is started on the first fix,
  kept for the session, and killed on exit or Cancel. Checked by launching the built exe with `--fix`.
- `installer\layerwise.iss`: installs to `Program Files\LayerWise` (or per-user when the installer is run
  without admin rights), Start Menu shortcut, optional desktop icon, optional "Open with" entries for STEP, STL,
  OBJ and 3MF (never the default handler), uninstaller.
- Output: `dist\LayerWise\LayerWise.exe` and `installer\Output\LayerWise-Setup-<version>.exe`. Both are
  git-ignored.

Measured on the build box on 16/10/2026 (Python 3.12.10, PyInstaller 6.22.3, Inno Setup 6.7.3, Windows 11):

| | |
|---|---|
| `dist\LayerWise` on disk | 790 MB (1,093 files) |
| `LayerWise-Setup-<version>.exe` (lzma2/ultra64, solid) | 152 MB (207 MB from 0.3.0, with the slicing engine inside) |
| PyInstaller build | about 8 minutes |
| Inno Setup compile | about 3 minutes |
| First launch of a fresh build, `dfam_test_holes.step` loaded and all ten checks run | about 8 s to the window |
| First launch, `dfam_test_bracket.stl` | 6.5 s to the window |
| Later launches, same STL | 5.5 s to the window |

Launch times come from `LayerWise.exe <model> --screenshot out.png`, which quits 3 s after the window is up, so
they are the total run time minus 3 s. A true cold start straight after a reboot was not measured; expect a few
seconds more while Windows reads the VTK and OpenCascade DLLs from disk for the first time.

The size is the stack: VTK alone is about 265 MB of DLLs, OpenCascade about 170 MB, Qt about 100 MB.

## Print preview (the bundled slicing engine)

LayerWise does not slice. It drives OrcaSlicer's command-line program, which ships inside the installation as
`engine\` (`_internal\engine\` in the frozen app), and reads the G-code it writes. Orca is AGPL-3.0, so none of
its code is in LayerWise: it runs as a separate program and LayerWise never links to it, which keeps LayerWise
proprietary; its LICENSE.txt and a NOTICE.txt (what it is, where its source is) sit in that folder, and the About
box says a third-party engine is included. The product never names it otherwise (Paul, 20/10 and 22/10): every
user-facing string says "the slicing engine", the status bar says "sliced in 2.7 s", and the reports say "Sliced in".
This README and the code keep the real name so the next developer knows what is being driven.

Why bundled (0.3.0, 22/10): up to 0.2.2 the app used whatever Orca was installed on the PC, with a download link and
**Help > Locate the slicing engine...** when it was missing. A friend of Paul's trying LayerWise hit "exit code
3221225477" (0xC0000005, an access violation inside the engine) on a part that slices in 1.8 s here; his Orca
version is unknown, and older releases had a known CLI segfault on `--slice` / `--export-3mf`. Shipping one known
engine version removes that whole class of problem, and the Locate item and download dialog are gone with it.

The bundle is made by `tools\make_engine.py` from an installed OrcaSlicer (default `C:\Program Files\OrcaSlicer`):
the top-level exe and DLLs (OrcaSlicer.dll alone is 120 MB), LICENSE.txt, and `resources\profiles\Custom*` (the
generic printers the machine preset inherits), 157 MB in all against the 372 MB install. The fonts, images, web
UI, translations, printer database and HMS data are the GUI's and stay out. `engine\` is git-ignored (the DLL is
over GitHub's 100 MB file limit); run the tool once per checkout and `layerwise.spec` / `build.cmd` refuse to build
without it. VERSION.txt holds the version the engine reports (`--debug 4 --help` writes it to its log; the binaries
carry no version resource).

The preview is sliced with the slicer's own supports off: it shows the part as designed. Since 0.6.17 a part with
almost nothing in its first layer (`first_layer_area` under 2 mm²), which the engine refuses outright with the one
word "Errors", is sliced with them on, any other refusal gets the same second try, and a note says so once.

What happens on the button (`src/layerwise/slicer/engine.py`):

1. The current mesh (STL, OBJ, 3MF or the STEP's triangulation, in its current orientation) goes out as an STL to
   `%LOCALAPPDATA%\LayerWise\slicer\<key>\`, the key being a hash of the triangles, the profile and the settings.
   It is written already centred on the bed with its floor at Z 0, and the bed in the machine preset is sized to
   the part (250 mm square or the footprint plus 40 mm, whichever is bigger), so no part is ever refused for size.
2. Three preset files are written there. The machine preset inherits Orca's own generic `MyKlipper <nozzle> nozzle`
   printer (vendor Custom, shipped with every Orca) and overrides the nozzle and a `G92 E0` layer change; a
   home-made printer has no "system name" and fails Orca's compatibility check. The process preset carries the
   profile's layer height and line width plus the Print preview settings; the filament is a plain PLA.
3. `orca-slicer.exe --debug 4 --load-settings machine;process --load-filaments filament --arrange 0 --orient 0
   --slice 0 --export-3mf out.3mf model.stl` runs hidden, in that folder (its working folder must be writable or it
   exits in silence), off the UI thread behind a progress box. 2 to 10 s on the parts tried so far. `--debug 4`
   makes it log every stage to `00000.log` there (about 400 lines), so when it fails the message box names the
   exit code in plain words ("crashed (access violation)") and **Show details** carries the engine, its version,
   the folder, stderr and the log's last 60 lines, ready to email to Paul. `--arrange 0` matters:
   without it Orca's auto-arrange turns a part 90° about Z whenever that packs better (the 0.2.0 preview came back
   rotated on a real part, 21/10), and the 3mf's `transform` carries the rotation. Orca keeps `--orient 0` by
   default, but it is spelled out so a later Orca cannot change that.
4. `Metadata/plate_1.gcode` is read out of the 3mf and parsed (`slicer/gcode.py`): Orca tags every block of moves
   with `; FEATURE: Outer wall` (Bambu flavour) or `;TYPE:Outer wall` (Klipper, Marlin, RRF) and every layer with
   `; CHANGE_LAYER` / `;LAYER_CHANGE` plus the Z. Every extrusion move becomes a segment with its feature and layer;
   378,000 segments parse in under a second.
5. The toolpaths are shifted back onto the model by the outer-wall extents (they come out half a line width inside
   the mesh), then drawn as one line actor coloured per feature (`ui/viewport.py`), the model ghosted at 12% under them. The
   slider and legend are small Qt panels floating over the viewport (`ui/preview_overlay.py`). The last six
   slices are cached in memory, so flipping between settings is instant.

The reports include the preview when one is showing: an isometric capture, the settings line and the extrusion
length per feature.

Colours follow Orca's defaults (outer wall orange, inner wall yellow, sparse infill dark red, internal solid infill
purple, top surface red, bridges blue, overhang walls bright blue). They are read from Orca's viewer source and
shift a little between Orca releases.

## Layout

```
src/layerwise/
  app.py            entry point, Qt setup, --screenshot / --preview smoke flags
  report.py         HTML and PDF report export (inline CSS / QTextDocument, embedded PNG views)
  report3d.py       the HTML report's 3D view: the mesh as packed data and a small WebGL viewer, all inline
  compare.py        original against fixed: which triangles the fixes added and which they removed
  brand.py          CDG palette, light + dark themes, stylesheet builder
  model/            loader.py (all formats -> LoadedModel, transform(), rebuild_from_shape(), export_step()),
                    step_loader.py (OpenCascade: read, tessellate, transform, check and write the solid)
  rules/            base.py (Rule, RuleResult, Finding, PrinterProfile), geometry.py (ceilings, cylinders, rays, hull),
                    r01_overhang.py ... r10_settings.py
  fix/              base.py (Target, FixOption, Candidate: findings -> targets -> options -> candidate solids),
                    holes.py (the 06 and 07 options as OpenCascade boolean cuts), shelves.py (wedge and join under
                    a cantilever), supports.py (the custom support, built off the mesh), engine.py (the two worker
                    processes: the one a fix waits for and the one that works ahead)
  slicer/           engine.py (find and drive the bundled engine, presets, cache key, failure details),
                    gcode.py (G-code -> segments per feature)
  ui/               main_window.py, side_panel.py, viewport.py, hover_tip.py (cheat-sheet picture + checks under the cursor),
                    fix_wizard.py (Scan and fix: the card over the viewport and the controller behind it),
                    gizmos.py (rotate rings, lay on face),
                    transform_panel.py (the floating rotate panel), viewcube.py (Fusion-style view cube),
                    preview_overlay.py (the layer slider and legend of the G-code preview),
                    compare_bar.py (the panel of the Compare view: overlay or side by side, the colours, the stepper)
assets/             layerwise.ico + branding/ (SVG + PNG logo and icon) + ui/ (arrow icons)
installer/          layerwise.iss (Inno Setup); layerwise.spec + build.cmd at the root
tools/              make_branding.py, make_engine.py (the slicing engine bundle), make_cheatsheet.py (hover-tip pictures),
                    train_part.py (training mode: one customer STEP through Scan and fix, every option tried),
                    make_licence.py, licence_maker.py, make_screenshots.py (the pictures in this README),
                    make_samples.py (the six generated sample parts of File > Import Sample Part)
assets/cheatsheet/  rule_01.png .. rule_10.png, the cheat-sheet panels the hover tip shows
engine/             the bundled slicing engine (git-ignored; made by tools/make_engine.py)
tests/              check_rules.py, check_brep.py, check_fix.py, check_compare.py, check_rotations.py, check_schematic.py, check_dimensions.py, check_layout.py, check_samples.py, models/make_test_models.py
docs/screenshots/   the pictures in this README (tools/make_screenshots.py retakes them)
docs/ROADMAP.md     where the app goes next: the Scan and fix wizard, phased
```

## Status and next steps

As of 24/12/2026 (0.7.2 in source and built on Paul's home PC for him to try; his work PC still has 0.6.18): all ten checks, the orientation tools, reports, themes,
view cube, the hover tips with the cheat-sheet pictures, View > UI size, licensing, the Licence Maker, the G-code
preview (with the slicing engine inside the installer) and now Scan and fix for holes are built and verified on the
ten generated test parts; everything up to 0.5.15 on real parts too.
The newest releases (0.6.12 to 0.7.2) are in the middle of this section, not at its end: search for the number.
Read down for each release. Where the app goes next is in [docs/ROADMAP.md](docs/ROADMAP.md): phase 0 (the B-rep
solid kept on the loaded model, rebuilt after an edit, written back to STEP) and phase 1 (the wizard with the hole
fixes) both landed on 23/10/2026, phase 2 (the fillet fixes, 0.5.1) and phase 3 (draft straightening, 0.5.2) on
24/10/2026; 0.5.3 (same day) is the first lesson from rotating the bracket in the installed 0.5.2: check 07 now
tells a recessed shoulder from a hole through an unsupported underside; 0.5.4 (same evening) straightens drafted
walls that meet fillets and chamfers, proven on the new complex draft part; 0.5.5 (same night) keeps a base fillet's
line on the plate when the wall's edge moves, asks on Finish, and puts Export STEP on the viewport; 0.5.6 (24/10,
late) squares off a round boss on its side, the move Paul made by hand on his own part; 0.5.7 (25/10) loads the
first real CATIA part, which the mesh clean-up had been refusing over two zero-area triangles; 0.5.8 (29/10)
names the flared lip on that cowl and fills under it with a cone, the first fix proven on a real customer part;
0.5.9 (same day) acts on Paul's first screenshots of it: slots are slots, round-overs are not fillets, a torus
ring is one target, a smooth skin is not a drafted wall, and the mesh is twice as fine; 0.5.10 (same day) puts
the kernel's work behind a please-wait box in a worker process, so the window never freezes, and chamfers a
ring fillet the kernel will not remove by filling its corner; 0.5.11 (same day) fixes that box in place and
finds the wall for the filled chamfer by casting its line against the mesh, refusing a size that has no wall
to reach; 0.5.12 (07/12) makes the built exe ignore the licence-gate switch; 0.5.13 (same day) reads the
second real part, an 800 x 600 moulding panel from Creo, whose sixteen perimeter lips check 02 had been calling
bridges, names them lips and chamfers under them, and unwraps the solid from the file's compound so the kernel
will fuse into it at all; 0.5.14 (08/12) draws the selected finding on an overlay layer so it
reads through the model and the preview; 0.5.15 (same day) keeps one please-wait box up for Apply to all, counting
the fixes, and re-runs the checks once at the end; 0.6.0 (same day) adds the first-run tutorial: a welcome card,
two coach-mark tours and a sample bracket that fails every check; 0.6.1 (same day) refuses a chamfer or fillet that
would cover a hole, slot or pocket behind it (the tutorial bracket's lip chamfer had fused over the wall's hole,
slot and boss bore) and leaves that finding for support, with a shelf-over-hole test part in check_fix; 0.6.2 (09/12)
counts an applied Oversize as dealt with: the hole is still horizontal by design, so the wizard had been queueing it
again at once (Apply grew it 0.2 mm a press, Apply to all ran 145 times on two holes, and the tutorial's wizard step
could never finish), and Undo un-marks it; 0.6.3 (same day) asks on open whether to run the checks now or position
the part first: held, nothing runs while the part is rotated, laid or reset (a big part had been slow to turn with
every move re-checking it), and Run Simulation, renamed Run DfAM Simulation checks, runs them and lets them go live
again; Scan and fix and Export run them first if they are held; 0.6.4 (same day) re-stacks the buttons (Run DfAM
Simulation Check, Scan and Fix, then G Code Viewer beside an Export As menu) and adds Create Schematics PDF, a
one-page drawing sheet with top, front, right and isometric views to one scale and overall dimensions, and
Download as STEP, STL, OBJ or 3MF; 0.6.5 (same day) takes every gate out of the tutorial (Next had been greyed on a
try-it step until it was done, and again on going Back to one just completed), has each step set up its own state,
makes Esc skip the tour (the window's own Esc shortcut had been taking the key), and matches a dealt-with finding
by place as well as by key: squaring the boss moved the centre of the hole through it, so an oversized hole came
round again. Both tours were walked in the window in both themes, forwards, backwards and through every button;
0.6.6 (10/12) keeps the findings pane as tall as its content (with 0.6.4's third button row it sat at a minimum
that counted the wrapping summary as one line, so the list ran about 10 px over the Run button at every window
size, and the tutorial's box round the findings with it), gives the window a minimum size of 940 x 660, actually
draws the box round the wizard's Skip button (it fell inside the view's cut-out, where the tour paints nothing),
moves the tour on when the wizard is closed by hand, and rewords the Scan and Fix step. The walk now also drags the
window to three other sizes on every step; 0.6.7 (same day) is wording only: Paul's own text for the welcome card
and for every step of both tours; 0.6.8 (same day) comes from the third real part, a 495 x 490 x 470 mm filter
housing in 2.5 mm walls exported by SpinFire: the file held ONE open shell of 1,711 faces and no solid (eight narrow
curved strips missing), so every Scan and Fix option failed with "the edit left 0 solids instead of one". The
loader now patches each closed loop of free edges, sews the skin and makes a solid of it (`_solid_from_skin` in
`model/step_loader.py`; the panel says so under the file name), and a skin that will not close gets a plain
sentence on the card in place of the kernel's. All ten Ø15 horizontal holes then take their teardrop. Bridges fail
over 20 mm (the amber band to 50 mm is gone), and a failing bridge that is a plain rectangle between two upright
walls is a wizard target with **45° corners** (a gusset under each end, 15 mm of flat left by default) and a
**45° peak**: on the housing 32 of the 62 red bridges qualify, 24 take the corners (all 24 applied in a row leave a
valid, watertight solid that survives the STEP round trip) and 8 are refused because the wall under them is lower
than the corner (six 175 mm openings 43 mm tall, two 65 mm ones 13 mm tall). The wizard looks at a bridge square on
from whichever side has a clear line of sight, and outlines the corners in amber over the preview. Two generated
parts cover it in check_fix (`dfam_test_window.step`, `dfam_test_window_low.step`); 0.6.9 (same day) is Paul's
verdict on 0.6.8 with the housing ("so far I am unable to fix this model... go back and study the object in
detail"). The study: the part is an egg-crate of 2.5 to 3.3 mm upright walls, four copies of one module, full of
windows and slots, most with R2 to R14 corners. (1) The 60 "unsupported ceilings" were the tops of those rounded
windows: the fillet leaves the ceiling tangent, its first facet drops a hundredth of a millimetre, and the edge
read as free. An edge over a neighbour that faces down and runs on down now counts as anchored
(`geometry._ceilings`), provided that neighbour is grounded (something it touches goes on below it, it stands on a
floor, or it reaches the plate): the tutorial bracket's shelf would otherwise have read as a bridge to the wedge
hanging under its front edge. (2) The copies are not level: 2,200 mm² of wall bottoms sit 0.2 to 0.5 mm above
the plate and read as 128 and 135 mm bridges and a 230 mm cantilever. They are now "Underside 0.4 mm above the
plate", with a fix that extends them down. (3) Six openings are 175 mm wide and only 43 mm tall, standing on the
plate: 45° corners down to 20 mm of flat would be 78 mm tall, so 0.6.8 refused them and drew the triangle below
the plate. The corners now take an angle as well as a flat, open fitted to each opening (40 mm at 32° on these),
and are cut off level with the bottom of their wall. (4) Paul's bands: green to 20 mm, amber to 40, red beyond.
(5) Strips 0.1 mm wide, where two walls overlap out of step, are no longer listed. On the housing: 64 red bridges
and 4 undersides are targets (it was 32 and 0), all 68 fixes apply in a row (822 s, about 12 s each on 89,000
triangles) and leave a valid, watertight solid that survives the STEP round trip; 34 of the bridges end green and
30 amber, the undersides clear. 18 red bridges still have no fix (ceilings shaped like an L or a T where two
walls' openings meet at one height, and ends only partly over a wall) and 8 cantilevers are untouched. Check 01
gains 4,600 mm² of amber on the flatter corners, as the card warns. New generated parts: `dfam_test_window_round.step`
and `dfam_test_offplate.step`; 0.6.10 (same day) answers Paul's next picture, a row of slot tops and window tops
0.6.9 left amber and red ("I am not sure why these didn't get added for 45 degrees?"). Four reasons, one per kind:
amber bridges (20 to 40 mm) were listed and never offered a fix; the slots end in a spline corner 1.2 mm wide and
2 mm tall that only a cylinder test would have recognised; some window tops are held part-way along (a wall
crosses under them, or one long edge runs along a thicker stretch of wall) and were measured end to end; and two
crossing walls share one T-shaped underside. `bridge_spans` replaces `bridge_geometry`: a ceiling is read as its
strips (pairs of free edges, along its main direction and square to it), each strip is cut at its supports, and
each free span is its own finding and, when flagged, its own target. Where a wall takes only part of the width
the corner is trimmed back to that wall's face (it stood 0.3 mm proud beside a half-thickness post, a ledge check
10 called thin). On the housing 175 of the 184 flagged bridges are targets (it was 64); the other nine are eight
T stems, which become targets once their arm has its corners, and one 2.4 mm lip along a wall. New generated parts:
`dfam_test_window_mid.step` (a post under a window top) and `dfam_test_window_tee.step` (a T beam on three posts).
The first run of all 185 fixes in a row left a valid solid whose mesh had 22 open edges: a leftover flat was not
matched to its bridge (it sits centred between the walls, a millimetre off the old centre when one end had a
fillet) so the same corner was fused onto itself, and a corner built in a frame averaged off the ceiling's edges
stood a hair off its wall after a neighbouring fix. `same_place` now asks whether a bridge finding lies on the same
strip between the same walls, a corner that adds nothing is refused, each strip's frame is read off the wall's own
B-rep planes, and check_fix requires the mesh of every fixed part to be watertight; 0.6.11 (11/12) is three asks
from Paul for a demo to his team. (1) **Demo mode**, temporary: Help > Demo: restart as a first-time user starts a
fresh copy with `--demo`, which opens in the light style with no model and shows what a new PC sees, the licence
box with the trial offer, then the style choice and the welcome card, without reading out or touching the real
licence; the saved style is put back when the demo closes. (2) **Apply to all asks first**: the first press
outlines every finding it would touch on the model (a bridge's corners in amber), pulls the camera back to take
them all in, and the card asks "Apply to all N?" with Cancel beside it; the model can be turned before answering.
(3) **Speed** ("it felt like the software was running a bit slow"): trimesh re-hashes the vertex and face arrays
on every read of a cached property, 1.5 ms a read on the housing's 89,000 triangles, and the checks read them
thousands of times. A loaded model's mesh is now frozen (the cache's own lock held; `transform` thaws and
re-freezes), the bridge spans are worked out once per model, and face lookups go through a table. On the housing
the ten checks take 2.1 s from cold where they took 23 s, and one fix about 5 s where it took 12 to 17; check_fix
over all 17 parts runs in 48 s. The tutorial walks are no longer run on every build, only when something they
drive changes (Paul's call).

0.6.12 (11/12/2026) is the first round of **training mode** (Paul: "I will pass you a model to improve the Scan
and Fix features"): a moulded trim printed on its long edge, 250,000 triangles, a freeform skin with clip frames,
tabs and screw bosses standing out of the inside of it. The wizard offered eight things on it, six R0.2 to R0.6
fillets and two drafted walls, and the kernel refused every option on all eight; the seventeen cantilevers that
are the part's real trouble were not offered at all. `tools/train_part.py <part.step>` is the scan behind that
sentence: every option on every target, built through the fix engine as the window builds them, with the
refusals listed (`--apply` then applies the recommended option to each in turn). Four changes came out of it.
(1) **Check 03 passes a fillet smaller than a printed line.** The band of a fillet past the overhang limit
steps out r x cos(limit) sideways, 0.1 mm for R0.2 at 0.2 mm layers; under one line width nothing hangs and it
prints as a square corner either way, so it is listed as fine ("too small to matter") and is no longer a target.
(2) **A wedge under a cantilever** (`src/layerwise/fix/shelves.py`): a flat face hanging from one straight edge
(check 02's "cantilever", when it is a single plane of the solid) gets "Wedge underneath", a 45° slope from its
outer edge down and back to the wall, its sides the face's own outline carried straight down. The wall is
measured with rays, level by level, not assumed: the trim's walls are freeform and lean 20 to 55 degrees away
under the tabs, so the wedge follows the wall down until its slope has run into it, with its back buried in the
wall behind. It is refused, and the shelf left for support, where the wall has an opening under the shelf, where
the shelf itself has a window through it, where the wall leans away faster than the slope, or where the wall is
too thin or too curved to fuse into; a face held along more than one edge (the flat under a round boss) is tried
from each. On the trim five tabs and boss flats take their wedges, one after another, and the two clip frames
with windows are refused. New test parts `dfam_test_shelf.step` (a plain tab, one with cut corners, one off a
leaning wall) and `dfam_test_shelf_window.step` (refused); the bracket and the shelf-over-hole part refuse theirs
(holes in the wall under the shelf), and on the tutorial bracket the wedge under the shelf takes the R6 fillet
with it. (3) **A drafted wall on a freeform skin says so**: the kernel cannot re-trim a styled surface against a
turned wall, and the card now reads "grows out of a freeform surface ... Left as it is" where it read "the
kernel could not build this option here". (4) Paul's two asks for the card: **Skip all N similar**, beside Apply
to all, leaves every remaining finding of that kind in one press, and **Back** / **Forward** walk the skips: Back
returns to the finding skipped last (the first of a group after Skip all, or after an Apply to all that refused
some), Forward skips it again, and a new Skip or Apply ends the Forward history as a browser's does. Found on the
way and not fixed: this part written to STEP and read back, with no fix applied, comes back a valid solid whose
mesh has 245 open edges on one freeform face (2 as loaded).

0.6.13 (11/12/2026, the same afternoon) is the second round on that part, from Paul's look at the first wedges:
"the part has a lot of symmetry ... you added a chamfer but it could have been joined together instead", with the
flat under one boss drawn straight down onto the top of its twin; and two features, "compare the original model
against the fixed one" and "a 3D view embedded in the report". (1) **Join to the feature below**, a second
option for a cantilever (`fix/shelves.py`, `build_join`; the table above has what it does and when it is the first
choice). Check 02 now measures what lies straight under each hanging face (`_below`) and whether it is the face's
twin; it takes a face that is flat however it is written (the trim's end tabs are general surfaces), keeps an
edge too short for a wedge when there is something to join the face to, and notes a window through the face,
under which the join is then the only option on the card. Apply to all takes an option only to the findings that
offer it and counts those. On the trim the wizard now has fourteen cards, twelve cantilevers and the two drafted walls: with the first choice taken on each, nine go on one after another through the fix engine (seven joins: the two clip frames, a rib's end, the two boss flats of Paul's drawing and two tabs; two wedges where nothing level stands under the face), three are refused in plain words (their landing is too thin, or the wall behind has an opening), the unanchored ceilings fall from 19 to 10 and the mesh has the same two open edges after as before. (2) **A fix must not crack the mesh.** One join on the trim came
back a valid solid with five open edges in its mesh, on the bowed wall beside it, where the original has a gap
of its own. An option can now be built more than one way (`FixOption.tries`), and `build_candidate` takes the
first way that adds no open edge; the join's second way meets the wall 0.3 mm wider than the edge it hangs from.
(3) **Compare** and (4) the report's **3D view**: see Scan and fix above. New test parts
`dfam_test_shelf_twin.step` (twin tabs and twin rib ends) and `dfam_test_shelf_frames.step` (twin clip frames);
the clip frame over the plate (`dfam_test_shelf_window.step`) is now joined to the plate where it was left for
support. Left as they are on the trim, by design: the short lips (amber: they droop a little, nothing falls, and
most stand a millimetre over a groove that a join would fill), the freeform top edge that curls past the
overhang limit, and the bottom edge, which is the styled skin itself touching the plate along 41 mm² and rising
3 mm from it: a raft, support, or a flat cut in the slicer, not a feature to fix.

0.6.14 (14/12/2026) is **Custom support**, a third option for a cantilever, from Paul's look at the join's card on
the trim: "instead of joining the parts together it puts a block in between them. The offset from the top of the
feature will always be the layer height and for the bottom as well." (1) The option (`fix/supports.py`; the table
above has what it builds and when it is refused) adds a body and never edits the part, so it is built off the mesh
with no boolean against the part's solid. A model can now hold more than one solid: an option says so with
`FixOption.bodies`, and `build_candidate` hands a fix that edits only the solid its target is on and puts the
others back beside the result. (2) The checks know a support when they see one. A flat underside with a top up to
0.35 mm straight under all of it (`held_undersides` in `rules/geometry.py`) is listed green by check 02 as resting
on a support, is no ceiling for checks 01, 02, 07 and 08, and is left out of check 09's score; a body of its own
with such an underside is a support body, and check 10 does not measure it for strength. That holds for a support
the user modelled in CAD as well. (3) The card's option tabs go onto a second row when their names do not fit one
(three options had clipped each other's first and last letters), the block is outlined in amber over the preview,
and Finish says how many support bodies the file holds. On the trim the option is offered on ten of the twelve
cantilevers (the other two have nothing under them) and all ten go on one after another, about 8 s each. Measured
on the exported file: every block stands 0.2 mm under its face and 0.2 mm over the feature below, 0.39 mm or more
clear of the walls beside it, none touches the part, the part's own solid is unchanged, and the unanchored
ceilings fall from 19 to 9. `check_fix.py` has `check_support` (at 0.2 and 0.3 mm layers: four supports in a row
on the twin part, the gaps measured, a STEP round trip, then one support with three ordinary fixes beside it).
Noticed on the way: the trim as loaded has one underside a tenth of a millimetre over a top, which now reads as
resting on it.

0.6.15 (14/12/2026, the same day) is two more asks. (1) **Custom support from the build plate**: "add the support
from the build plate option too". With none of the part under a hanging face (check 02 now records that, `plate`
in the finding's data) the block stands on the build plate, with a layer of air under the face and none under
itself. It is the only option where no wedge can be built (a window through the face, an edge too short to stand
one on) and sits beside the wedge elsewhere; a block more than twenty times taller than it is wide is refused,
since it would fall over before it held anything up. A body that a face rests on is a support body for check 10
whether or not it has a gap of its own underneath. New test part `dfam_test_shelf_plate.step` (a tab, a clip
frame with its window and a rib's end over the bare plate) and `check_plate_support` in `check_fix.py`. (2)
**Compare, reworked**: "side by side comparison or an overlay that you can toggle on and off ... maybe with a
wireframe or a hard colour changed parts ... look at how other industry software does comparison". See Compare
above for what it does now; `ui/compare_bar.py` has what the other tools do and `compare.places` gathers the
changed triangles into the places the arrows step through. The side by side view is a second renderer over the
right half of the window on the main one's camera and lights (`Viewport._split`). The report's 3D view uses the
same green and red. (3) A support is quick now: it changes nothing of the part, so only the new block is meshed
(`LoadedModel.with_bodies`) and it is built in the window, not through the fix engine. On the trim a preview
went from 20 s to 4 s and Apply to all on its ten supports from four and a half minutes to about a minute and a
half.

0.6.16 (14/12/2026, the same day) is speed. Paul: "the software feels a bit slow and I am wondering if we are
only using 1 CPU core". Measured on the trim (250,000 triangles, a 16-core PC): nearly everything ran on one
core, and of a 20 s preview of one join only 4 s was the CAD kernel; the rest was the same work done over and
over. What changed, in the order it paid:
(1) **The ray engine stopped hashing the mesh before every cast** (`LoadedModel._freeze` now holds the ray
engine's cache too): 20 ms a cast, hundreds of casts a check. The ten checks on the trim: 5.7 s -> 2.6 s.
(2) **A fix no longer sends, reads and meshes the whole part.** The window and the fix engine pass the solid in
the kernel's binary format (3 s -> 0.4 s a preview), the engine keeps the models it has seen and gets one it
lacks together with its finished mesh (`pack_model`), and `tessellate` reads a face out of the kernel once: a
face the fix did not touch keeps its triangulation, and its arrays are taken from the last shape meshed
(4.3 s -> 0.9 s). A face's area comes off its triangles and not from the kernel's integral (1.3 s of every load).
(3) **A check is run once per model** (`rules.base.run_rule`): the engine's verdict, the window after Apply, the
wizard's queue and check 08's own use of 01, 02 and 03 were each running it again.
(4) **The spare cores work ahead** (`fix/engine.py`): the engine that built a preview goes on to run every check
on it while the card is being read, so Apply does not re-check in the window; and a second engine
(`BackgroundEngine`) builds the preview of the card Apply will bring up, two cards deep. A guess that is wrong is
thrown away; one that is half built is waited for. Both engines start when a STEP file opens.
(5) **Opened files are remembered** (`load_model(remember=True)`, the window only; `%LOCALAPPDATA%\LayerWise\cache`,
the last twelve files or 600 MB): the solid, seated, with its mesh, named by the file's path, size and time of
last change. Reopening the trim: 7.2 s -> 0.2 s.
(6) The kernel's own parallel mode for the booleans (`kernel_parallel`: a join's fuse 3.1 s -> 2.4 s), each check's
dot filling in as that check finishes, and Compare testing the changed triangles against each other and not
against the whole of both meshes (10.5 s -> 4 s on the trim, the same answer triangle for triangle).
On the trim, in the window: open and check 4 s (from memory; 10 s the first time); the first card with its preview
10 s (was 25 or so); Apply to the next card's preview 0.5 to 7 s after a few seconds' reading and about 12 s with
none (was about 27 s). Tried and left out: running the ten checks on threads gave 1.3 times, not worth the risk;
the graphics card already draws the model and cannot help with the kernel or the checks. Still slow: reading a
STEP file for the first time (one core, in the kernel) and a boolean the kernel finds hard (one tab of the trim
takes 25 s whatever is done round it).

0.6.17 (14/12/2026) is one report: Paul sliced a part after adding custom supports and the engine stopped with
exit code 4294967196 and the one word "Errors". The supports were not the cause (a part with custom supports
slices as before; their gaps only earn the engine's "floating regions" warning). That part stands on a point of
its curved skin: 0.3 mm² in its first layer, so the engine has no first layer to print and refuses the whole
part, with or without the supports. Now: (1) `slicer.engine.first_layer_area` measures the cut half a layer up;
a part with less than 2 mm² there is sliced with the slicer's own supports switched on, and any other refusal
gets the same second try, so the preview comes up; a note says what was done and why, once, in plain words. If
it still cannot be sliced the message leads with the reason, not the exit code. (2) Check 09 says it before
anyone slices: "Almost nothing on the plate: 0.3 mm² in the first layer", red, at the top of its list. Seen on
the way and left: the wedge under a tab whose underside is a degree off level leaves a crumb on its top edge
(2.5 x 0.7 x 0.012 mm, 0.0006 mm³) that the mesh shows as a body of its own; no slicer cares.

0.6.18 (14/12/2026) is a training round on a second moulded trim (119 x 15 x 30 mm, 554,000 triangles, mirrored
top to bottom, printed on its long edge), from three of Paul's pictures of "things the fixer missed". The wizard
had three targets on it; the part had a dozen undersides hanging in the air. Why, and what changed:
(1) **A tilted face fooled the test for what holds an edge up.** `_ceilings` asked whether the neighbour across
an edge goes down from the ceiling's MEAN height. A moulded underside is half a degree off level, so every edge
on its low side read as held, and a block hanging from the wall by one edge read as a 6 mm bridge between its own
rounded sides: passed, green. The test is now from the edge's own height.
(2) **A strip held along its long edge is a cantilever, not a bridge.** One that is not a plain lip off a plane
wall used to drop through to "bridge" and be judged by its length (18.7 mm, under the limit, green). It is judged
by how far it hangs (`hangs` in check 02).
(3) **A flat face with rounded edges is still a ceiling.** A region bounded only by gentle bends was taken for
part of a curved surface and left to check 01 as "overhang 89 degrees": red, with nothing to offer. Now it is a
ceiling when 60% of it faces one way to within 3 degrees (`FLAT_CORE`).
(4) **A custom support can stand under any flat hanging underside** (`hang_geometry` in check 02, `generic` in the
fix data): several faces, a freeform face, one with a fillet round it, or an "unsupported ceiling" with no edge to
hang from. The block is built from the triangles, so it needs neither one face of the solid nor a straight edge.
A block may be two layers thin (it was five), and a support made of several pieces is recognised whole.
(5) **A verdict no longer says "Clears" when the face is still hanging.** A cantilever with no fix left carried no
place for the verdict to find it by; every flagged underside now does (`where`). A face a support holds all but a
strip of beside the wall it hangs from counts as held (`HELD_LIP_MM`).
(6) **Apply to its mirror twin too**: a tick box on the card when the same feature, mirrored along one axis, is
also in the queue and offers the same option (`FixWizard._twin_of`). Ticked, Apply fixes both the same way.
On the trim: 10 targets (were 3), and with the first option that builds taken on each, 8 fixes go on (three
supports, two wedges, a join, the slot) and the unanchored undersides fall from 11 to 5. Still refused, in plain
words: a freeform tab whose ground is at two heights and curved (a block needs one flat top to stand on), and two
undersides 0.7 mm wide (no room for a block). Not yet looked at: bosses with draft (cones, not cylinders, so
"round boss on its side" does not see them), and the curled lip. Test parts: the squared boss now gets a support
under its flat (that is what the flat is for), the bell-mouth's flange and two undersides of the slot part are
targets, and the tutorial's Do it for me ends on eleven fixes.

0.6.19 (18/12/2026) is phase 1 of the schematics plan (Paul: "i want to work on the schematics PDF part of the
app and really refine it", then "Start phase 1"): the sheet's top, front and right views of a STEP part are now
line drawings. The kernel's hidden-line removal (`HLRBRep_Algo`, in the new `drawing.py`) projects the solid along
each view and hands back its edges as visible, hidden and smooth; the sheet draws them as vectors, the outline
0.35 mm thick, hidden edges dashed, the seams of fillets thin, with a centre cross on every hole, boss and slot
seen face on and a centre line down the axis of every one seen from the side. Measured on the generated parts:
0.01 to 0.1 s a view, 2 s for the whole sheet of a plate with 256 holes; the kernel's polygon algorithm was tried
and is no faster. The same work found that the old sheet's views did not belong together. It took the Front
button's view, and that button looks from behind (the view cube's FRONT is the -Y side, the button puts the
camera at +Y): a hole on the left of the top view was on the right of the front view, and the view labelled
RIGHT was the left side. The three views are now the third-angle set round one front (`drawing.frames`), for
meshes too, whose views are still pictures because a mesh has no solid to project. The front is the view cube's
FRONT unless another side hides at least 15 % less line, counted without the edges that lie straight behind a
visible one (the kernel calls the far edge of a plain block hidden). The isometric is still a shaded picture,
now seen from the corner that shows the front, the right side and the top, and the axes in the viewport's corner
no longer stray into it. Proven by the new `tests\check_schematic.py` (107 checks: every STEP part's views hold
the part's own outline, line up round one front, follow the part when it is turned, and the sheet is written and
read back) and by sheets exported from the window for a prismatic part, a filleted one, a revolved one and a
mesh; `--schematic PATH` is the app's smoke flag for it. My calls, Paul's verdict owed: hidden edges are always
drawn; the line colours and widths; the isometric left as a picture. Not done here and still on the plan
(phases 2 to 5): the dimensions beyond the overall sizes, the cards to choose their depth, line views for meshes.
Found here and fixed in 0.6.20: the Front and Back buttons are swapped against the view cube. Not yet timed
on a freeform part of several hundred faces (the trims live on the work PC).

0.6.20 (18/12/2026, Paul: "Fix the buttons"): the Front and Back view buttons agree with the view cube. The
cube's FRONT face is the -Y side, where the printer's door is, but the Front button, View > Front and key 3 put
the camera on the +Y side and showed the part from behind, and Back showed the front. The six named views are
now read from the cube's own table of faces (`viewport.CUBE_SIDES`, built from `viewcube.FACES`), so a button
and the cube cannot disagree again. The DfAM overview document is put right by the same change: its Front and
Back pictures had been carrying each other's label. Top, Left, Right, From below and the isometric are as they
were. Proven in the window (each of the five buttons and both menu items leaves the camera on the side the cube
names) and held by two more checks in `tests\check_schematic.py`. Left as it is: the plain isometric still looks
from the back right corner, as it always has; the schematics sheet's own isometric looks from the front right.

0.6.21 (18/12/2026) is Paul's first look at the menus of 0.6.20, and a new feature of his. His names: File >
"Download model as" is now "Export Model As.." (and so is the same list under the side panel's Export As button);
File > "Export STEP..." is gone, because the STEP entry of that list is the same thing (Ctrl+S, which it had, is
on that entry now; the Export STEP button on the viewport stays); Orientation > "Back to the checks" is gone
("means nothing the user doesnt understand what it is": Esc and the Back to checks button on the preview itself
still leave the G-code preview). His rule from here on: a feature that lands in the menu bar has its name put to
him and confirmed first. And **File > Import Sample Part**, which takes the place of "Open the sample part":
seven sample parts, a different one on every click, so there is always something to try a feature on. They are
the tutorial's bracket and six new ones in `assets/samples`, generated by `tools\make_samples.py` and kept in the
repo because the app needs them: a cable clip (an arm hanging off a post, and a hole on its side), an
electronics enclosure (a 30 mm window, a 46 mm cable cut-out, vent slots and a connector hole in 2.5 mm walls),
a moulded cover (twenty drafted walls round a plinth with a chamfer and a fillet, and a rib too thin to print),
a duct adapter (a thin flared shell under a bolted flange), a mounting plate (lips along the top of its walls,
and holes counterbored from below) and a pillow block (a round boss on its side with a bore through it). Each
was built to bring up a different handful of checks, and on the six new ones every fix the wizard recommends
builds and clears its check. The pick is dealt like a hand of cards (`samples.py`): all seven come up before any
comes round again, and never the part that is open. The tutorial does not come through here and still loads its
own bracket; its last step now says File > Import Sample Part. Proven by the new `tests\check_samples.py` (the
seven load, flag what they were built to flag, the wizard finds its targets, every recommended fix clears, the
deal never repeats) and in the window (the menus read as above, seven clicks open seven parts). Found on the
way and left: on the duct adapter's first proportions (a flare 13.4 out over 16 up) the Fill under the flare
option built and changed nothing, and at 12 over 18 it was refused; the sample uses 12 over 15, where it works.
And the plain isometric looks from the back right, so a sample whose feature is on its front opens facing away.

0.7.0 (18/12/2026) finishes the schematics plan (Paul: "do all the parts but take your time and make sure its
done correctly. verify each stage and bug test"): the sheet now dimensions itself, and asks how far to go.
**What is dimensioned** (`dimensions.py`). The features a person needs to rebuild the part are read off the solid's
own faces: holes and bosses, grouped where they share an axis, so a counterbore belongs to its hole ("Ø6 THRU,
C'BORE Ø10 x 3"); blind holes with their depth; slots; the flat levels along X, Y and Z; fillets; and leaning
faces (a drafted wall, a chamfer, a wedge), each with its angle and the place of its lowest edge, measured to the
corner it would make with the floor when it stands on a fillet. Holes that read the same share one note ("4 x Ø5.5
THRU"). Every position is measured from one datum corner, so nothing is given twice, and each is drawn in one
view only: a hole where it is a circle, a level in the view that shows its edge as a visible line for longest.
**Four levels**, the same ranked list cut at four depths: Outline (overall sizes), Simple (+ the size of every
hole, boss and slot), Standard (+ where each sits, and the main levels that can be seen), Complex (+ every level,
radii and angles, with the hidden edges drawn). **The score** counts the solid's faces that the sheet pins down,
and counts against itself the ones nothing here can pin yet (cones, spheres, freeform skins, faces at a compound
angle): the bracket is 51 of 51 at Complex, the duct adapter 12 of 14. **Where it goes** (`dimlayout.py`). Under
the view and to its right: up to three positions stacked from the datum, more than three as running dimensions
from zero whose figures are spread where the places are too close to label. Above it: the sizes on leaders that
all rise at one angle, so none crosses another; a long note is broken at its commas. Nothing is put on the
drawing itself. The room that takes sets the scale, which is the largest ordinary one that fits (1:1, 1:1.5,
1:2 ...), and the paper is shared between the four cells by what each needs, so a flat part's deep top view gets
the height its shallow front view does not want. Sizes are the solid's own: a Ø108 flange reads 108, where its
facets measured 107.97. **The picker** (`ui/schematic_dialog.py`, Paul: "bring up cards that the user can pick
from.. maybe give the option of 4 for each orientation"). Create Schematics PDF opens it: four cards for each of
the top, front and right views with the suggested one marked, the corner everything is measured from, the score,
and the sheet as it will be written, drawn by the code that writes the PDF. A choice of the user's own is
remembered; left on the suggested cards, the next part gets its own suggestion. **Meshes** (STL, OBJ, 3MF) get
the same sheet: line views from their facets (sharp edges and the outline, hidden by sight lines cast with the
ray engine) and holes, slots and levels fitted to 0.1 mm, without a score since a mesh has no faces to count. The
holes test part gives the same notes and figures as an STL as it does as a STEP. **A hole table**: a view with
more than ten hole positions tags each hole (A1, A2 ...) and lists its place on a second page. **A cap**: a view
holds at most 14 positions a side and 7 notes, the least important beyond that are left out, and the picker says
how many. Proven stage by stage: `tests\check_dimensions.py` (332 checks: every figure is the true distance from
the datum to something that is there, no level in two views, the callouts of parts built to a drawing, a mesh
against its STEP twin, the hole table), `tests\check_layout.py` (259 sheets laid out at every level and from
opposite corners: nothing overlapping, crossing, missing or out of its cell, the views in line, plus the picker's
logic and the PDF read back as text), and the picker driven through the real menu in both themes. Then a bug hunt
over fifteen awkward parts at every level and corner (a sphere, a 1.5 mm cube, a 900 mm plate, a cone, a torus,
a 0.4 mm sheet, the bracket turned and tipped, a part with a support body, torn and turned meshes): it found one
real fault, a part tipped at 17 degrees whose many leaning faces drove the sheet to 1:100, which the cap cures.
Retaking this README's picture found another: a hole that Scan and Fix had given a teardrop roof was no longer
called out, because it is no longer a full circle (a round feature now needs 200 degrees of its circle, not 300),
and came out as Ø10.04 because the fix cuts 0.02 mm proud (a size within 0.045 of a tenth is written as the tenth).
My calls, Paul's verdict owed: the four names; hidden edges only at Complex; 14 and 7 as the caps; ten as the
table's threshold; the isometric left as a shaded picture. Not done: section views, and dimensioning a mirrored
feature once for both sides. Not tested: any real customer part (they live on the work PC), so the first look
at a freeform moulding is still to come.

0.7.1 (19/12/2026) is the first round of Paul's wording on the schematics picker. **Three tiers, his names**: Basic
(the overall sizes and the size of every hole, boss and slot: what Simple was), Standard (unchanged) and Complete
(what Complex was), chosen with a tiered product in mind ("the reason for this is we are going to make a tier
application in the future"). The Outline card is gone from the picker; the overall sizes alone live on only as
`dimensions.PLAIN`, the sheet a part gets when its dimensions cannot be worked out. A choice saved by 0.7.0 under
an old name is carried to its new tier (`dimensions.OLD_NAMES`). **His heading**: "Please select the level of
detail you require in your schematic drawings below." **Taken off at his word**: the bar under the heading (it
read as something still loading), the line "The dimensions pin down N of M faces" on the picker, and "DIMENSIONS
PIN N OF M FACES" in the sheet's notes strip. The count itself (`dimensions.defined`) is still worked out and
still tested; nothing shows it. A mesh keeps its one line ("Read from a mesh ...", "SIZES FITTED TO A MESH"), and
the hole table and datum notes stay. `tools\make_screenshots.py schematic-picker` now retakes the picker's picture
through the real menu. Proven: check_dimensions, check_layout and check_schematic, and the built app opening a
part; the picker in the BUILT app was left to Paul, who installed 0.7.1 the same day. Still his to word: the
"Set every view to" row, "Measured from the ... corner", the "suggested" tag and the three hover tips.

0.7.2 (24/12/2026) is the second round on the picker, and the sheet's first step towards a drawing standard. Paul
asked whether the callouts follow UK practice ("compare to fusion 360 on how it labels holes"): they did not, they
were plain words. **A drawing standard** (`dimensions.STANDARDS`, a dropdown on the picker, kept in the settings as
`schematic/standard`): **ISO / BS 8888** is the default at his word, **ASME Y14.5** the other choice. The features
are still found and written in one plain form ("4 x Ø5.5 THRU, C'BORE Ø10 x 2.5"); `dimensions.styled` turns that
into the standard's form as the last step, so nothing upstream changed: ISO gives "4x Ø5.5 ⌴ Ø10 ↧ 2.5" (no THRU,
a through hole being the default), ASME gives "4X Ø5.5 THRU ⌴ Ø10 ↧ 2.5". A long note now breaks after a comma or
before a counterbore symbol. **Projection follows the standard**: ISO lays the sheet out in first angle (right view
top left, front top right, top under the front, isometric bottom left), ASME in third angle as before, and the
title block says which, with the truncated cone symbol drawn the right way round. **Colours** (`schematic.Look`,
three rows under the nine tiles: "have a play"): line, text and part, each with five swatches, Default and
"Custom...", kept in the settings. The text colour also colours the dimension lines and arrows, the line colour
also the frame; the part colour tints the shaded isometric and keeps its shading; the verdicts keep their reds and
ambers whatever is chosen. **Taken off at his word**: the "Set every view to" row, and the word "suggested" on the
tiles, which now read the tier and "N dimensions". "Drawing standard" and "Measured from the" share one line.
Proven: all nine suites (check_layout now lays out 333 sheets, in both standards, and reads "FIRST ANGLE" and
"THIRD ANGLE" back from the PDFs), the picker through the real menu from source, and the built app opening a part.
My calls, Paul's verdict owed: first angle tied to ISO with no separate choice; the two colour pairings above; the
SLOT and DRAFT notes left as words; the sheet not printing the standard's name. **Not verified**: the ISO callout
form is from memory of ISO 129-1:2018, which is behind a paywall, so nobody should call the sheet "to BS 8888"
until someone with the standard has read it. Not tested: the picker in the BUILT app, and the two symbols and the
part colour on a printed PDF (Paul's to look at).

First real part (20/10/2026, a 35k-triangle STL): the installed 0.1.0 sat at "operation 10" for ever. The frozen
build was missing the `embreex` package metadata that its import reads, so trimesh fell back without a word to its
pure-Python ray caster, and the thickness ray cast (rule 10, the first check to cast a ray from every face) ran for
minutes instead of 0.1 s. 0.1.1 ships the metadata (`copy_metadata("embreex")` in the spec), caps the ray sample at
2,500 faces whenever embree is missing so the app always finishes, and says so in the model notes. Rule 10 also lists
the thin spots under 6 mm² as one finding per kind instead of failing the check with nothing to click. Paul installed
0.1.1 over 0.1.0 on the build PC the same morning (the upgrade install went through cleanly) and the part opens with all
ten checks in a few seconds.

0.1.2 (same day, Paul's second look at that part and at a slotted tube): the colouring had three artefacts. Rule 01
flagged the tiny bottom-edge chamfer (0.1 to 0.3 mm tall) on both parts as a 50 to 67° overhang; it is the
elephant's-foot fix and is now exempt below 0.5 mm. Rule 10 measured one ray per triangle along the face normal:
a strip beside the tube's slot read as "0.5 mm thick" because its ray left through the slot wall, the bottom edge of
the cone read as a thin floor (ray straight down to the plate), and the STL's 0.02 mm wide slivers carried one
sample's verdict for 10 mm. Thickness is now measured the way the printer sees it (in the layer plane for walls,
vertically for floors and roofs), from six samples per face with the median, and an exit through a surface more
than 60° off facing back counts as no wall. What is left on the cone is real: a 0.3 mm ring at the apex and a thin
lip under each hole that breaks out through the 43° slope, now reported as one finding per hole.

0.1.3 (same day, Paul's call): the 4-5-5 check reads every face of a chunky solid as walls and floors and shows lips
and corners nobody is going to thicken, so it has left the DfAM list (back in it, unticked, from 0.3.3). It sits in its own "Wall and layer thickness"
group, unticked by default, and Run Simulation leaves it alone. With it off nothing coloured the upward faces of a
solid, so "All checks" now paints a face green when no check had anything to say about it. Paul also asked for a
slicer view (walls, top and bottom layers, infill pattern, a Preview G-code button beside Run Simulation); the
research note recommends driving the installed OrcaSlicer's command line and drawing its G-code in the viewport
(tested here: Orca 2.4.2 slices the holes test part in 2 s, the G-code carries `; FEATURE:` and `; CHANGE_LAYER`
tags, a Python parse takes 0.46 s). Not built yet; Paul's decisions are pending.

0.2.0 (20/10/2026 afternoon, Paul: "go with your picks, build it"): the Print preview group and the Preview G-code
button, driven by the installed OrcaSlicer as described above. Built and tried on the build PC against the holes
test part (3 s to toolpaths, 378k moves), the Chemical Filter cone (2.6 s, 67k moves) and both report formats, in
both themes. Not yet tried: a PC without OrcaSlicer (the download / locate dialog is written but only exercised by
hand once), Orca versions other than 2.4.2, and a part big enough to take Orca past a few seconds.

0.2.1 (21/10/2026, Paul's first go at the preview on his PC, on a real 80k-triangle housing): the toolpaths came
back turned 90° on the plate, so the ghosted model and the G-code showed as two parts. Orca's auto-arrange was
rotating the STL to pack it; the part now goes out pre-centred with `--arrange 0 --orient 0` and the preview lands
on the model (checked headless on that housing: toolpath extents sit half a line width inside the mesh on every
side). Also from Paul: the scroll wheel was changing top / bottom layers and the combos while he scrolled the side
panel; an application-wide event filter (`app.py`) now hands every wheel event on a spin box or combo to its
parent, so the panel scrolls and the boxes keep their values (the layer slider in the preview still answers the
wheel).

0.2.2 (21/10/2026, Paul's second round, on a hexagonal ring): the findings list said "Drafted wall, 5.5° off
vertical" 42 times and the PDF ran to seven pages of it. Findings now collate: each rule tags a finding with a
`kind` (drafted wall, vertical hole, sharp edge, thin wall, support region, and so on) and the measurement that
varies, and `RuleResult` folds two or more of one kind and severity into a single entry that carries the count,
the range ("4 vertical holes, Ø6.0 to Ø12.0", "8 bottom edges, 57 to 226 mm (625 mm in all)", "42 drafted
walls, all 5.5° off vertical"), the total area and one piece of advice written in the plural (`rules/base.py`,
`collate`). The collated entry owns every member's triangles and lines, so clicking it outlines all of them, and
the camera flies to their area-weighted centre. Rule 09's orientation candidates and rule 10's settings card have
no kind and are never collated. The ring's report went from seven pages to three; the panel shows one line.

0.3.0 (22/10/2026, a friend of Paul's trying the app): his Preview G-code failed with "exit code 3221225477", an
access violation inside whatever OrcaSlicer his PC had, on a 20k-triangle STEP that slices in 1.8 s on the build
box. The slicing engine now ships inside LayerWise (`engine\`, made by `tools\make_engine.py`, see "Print preview"),
so every PC runs the version this code was tested with; **Help > Locate the slicing engine...**, the download
dialog and the remembered engine path are gone, and a missing bundle just says to reinstall. The engine runs with
`--debug 4`, and a failure box now says what happened in words and carries the engine's log behind Show details.
Paul also asked that nothing hint at the engine's maker: the module is `slicer/engine.py`, the work folder is
`%LOCALAPPDATA%\LayerWise\slicer\`, and the About box says only that a third-party engine is included (its licence
and notice sit in the engine folder, which the AGPL asks for). Rule 09 also stopped listing one orientation twice:
on the ring two chamfer faces both read "-Y (33° off)"; a leaning face now says which way it leans ("-Y (33° off,
leaning +X)") and candidates that score alike under one name are listed once. The installer grows by the engine.

0.3.1 (22/10/2026, Paul's "Sample Test Part.stl": a Ø40 counterbore opening onto the plate with the two 0.2 mm
bridging steps modelled, and rule 07 still painted them red). Rule 07 asked one question, "flat underside touching
a vertical hole?", and never looked at the shape. It now measures how much of the hole's rim the underside
borders: a ring shoulder wraps the whole hole (360°) and stays red; a modelled step borders only part of it (the
slot or the square breaks the ring; 60° to 180° on the sample) and rule 02 sees it as a bridge anchored both
ends, so it is the fix done right: amber up to the profile's 20 mm clean span ("Ø20.0 hole bridged in steps, 12 mm
span", collated as "4 hole steps bridged, 6 to 12 mm spans"), red beyond it with "shorten the span, or add a middle
step". Rule 09 had the same blind spot: it counted every flat underside as support, so the sample read "942 mm²,
flip it" against rule 02's green. The as-loaded score now leaves out the ceilings rule 02 passes as clean bridges
(`bridged_faces`, the detail text says how much was left out); candidates are rotated, so their ceilings are not
classified and get no such credit, which can only make a candidate look worse than it is, never better. On the
holes test part the ring shoulder's 85 mm² also drops out of rule 09 (rule 08 never counted it either).

0.3.2 (22/10/2026, the same sample part with both offsets modelled: slot step, square step, then the round hole,
0.4 mm steps). Rule 02 called the four corner fillers, where the Ø20 hole lands on the 20 mm square, "cantilevers
10 mm, anchored one side only" (red), and rule 07 then took them for ring shoulders. A corner filler is anchored
on the two square edges that meet at its corner; the printed lines run from one edge to the other, so it is a
bridge, just not between opposite edges. `geometry._ceilings` now checks that: a ceiling with anchors but no
opposite pair is a bridge when its points lie inside the convex hull of its anchored edges (`_between_anchors`,
scipy Delaunay; a flange hanging off a boss or a balcony outside a corner fails that and stays a cantilever),
with the span taken as twice the farthest distance from any point to an anchor (`Ceiling.reach`, also the honest
reach for true cantilevers in place of the old bounding-box width). The sample's corners read "corner bridge 6
mm" (their far point is 2.9 mm from an anchor). Rule 07 bands the straight steps like rule 02 (green to 20 mm,
amber to 50, red beyond; Paul: fully green) and shows the corner fillers amber, "expect that edge a little
rough, normal for the two-step fix, nothing to change" (Paul: slight yellow on the four corners). Step thickness
never enters any rule, so 0.2 or 0.4 mm steps read the same. The sample part is now green with four amber
corners; rules 08 and 09 see nothing to support. The honest reach also changed two old verdicts: a cantilever
that hangs out under 2 mm (`LIP_MM`) is now a "short lip" at WARN, the edge droops rather than falls. The
fillet test part's 1 mm sliver at the end of its fillet read "cantilever 30 mm" (its length) and the friend's
part's 1 mm lip read "cantilever 15 mm"; both are lips now, and rule 03 still fails the fillet itself.

0.3.3 (22/10/2026, Paul's naming round): the ten checks are now called The 45° rule, Bridging, Chamfers, Fillets,
Draft angles, Horizontal holes, Floating holes, Custom supports, Orientation of part and The 4-5-5 strength
check (rule 07's findings say "floating hole" instead of "counterbore shoulder"). The 4-5-5 check is back in the
DfAM CHECKS list, still unticked on start, and Run Simulation still leaves it as set (`OPTIONAL_RULES`); the
separate "Wall and layer thickness" group and its note are gone. Every finding's text was cut to the fact and
the fix, one or two short sentences, in the single and the collated form, and the rule summaries with them
("Overhang 63° (up to 90°): 271 mm² leans past 61°. It will droop without support. Chamfer it to 48° or less,
re-orient, or add a support."). Cross-references to other rules in the prose are gone; the measurements stay.

0.4.0 (22/10/2026, Paul: "pull pictures into the mouse overs"): the hover tip is now a Qt panel floating over
the viewport (`ui/hover_tip.py`, a child of the viewport like the transform panel, transparent to the mouse)
instead of a VTK text actor. It shows the matching panel of the DFAM Cheat Sheet, the sheet's one-line rule
under it, then one line per check that struggles or fails on the face with its finding; the picture follows
the first failing check on the face (rules in number order). The pictures are `assets/cheatsheet/rule_NN.png`,
cut by `tools/make_cheatsheet.py` from Paul's "DFAM Cheat Sheet - A3 Landscape (editable).svg" (the panel
rectangles, fill #F3F5F8) applied to the A3 PNG export at 2481 x 1754, since rendering the SVG here would swap
its Chakra Petch font; 720 px wide, shown at 340 px for 2x on high-DPI screens, 488 KB in all. A new test part,
`tests/models/dfam_test_everything.stl` (`everything()` in make_test_models.py), trips every check at once: a
65° overhang, a 22 mm cantilever with an R8 fillet under it, a 3° drafted wall, a horizontal Ø10 hole, a
floating Ø6 hole, the supports those need, an orientation worth changing and a 0.8 mm fin. The deck "CDG DfAM
Refresher - 2 Hour PS.pptx" was read for extra wording; its tips (bridge at 20 mm/s with the fan at 100%,
"fillet in XY, chamfer in Z", model holes 0.1 to 0.2 mm over) are not in the tips yet, pending Paul's feedback
on the first cut.

0.4.1 (22/10/2026, Paul: "the UI on the images is super small... at least 30% bigger... and an option in View to
adjust the UI size for everything"): the tip picture is 450 px wide (was 340). **View > UI size** offers 100 /
115 / 130 / 150 / 175%; the choice is saved (`ui_scale` in QSettings) and the app restarts to apply it, passing
the open model and flags to the new process (`MainWindow._restart`, `QProcess.startDetached`). It works through
Qt's own `QT_SCALE_FACTOR`, set in `app.main` before the QApplication exists, which scales every widget, font,
picture and the 3D view's pixel ratio together and multiplies the Windows display scaling rather than replacing
it. The hover tip's cursor mapping now divides VTK's device-pixel event position by the widget's pixel ratio
(VTK's Qt interactor scales mouse events by the screen's ratio, which the scale factor feeds), checked at 130%.

0.5.0 (23/10/2026, in source only, Paul: "Scan and fix... give options when reviewing each area in the wizard and
allow the user to flick between the options"): the STEP loader keeps the solid on the loaded model (phase 0: `read_step`
+ `tessellate`, `rebuild_from_shape`, `export_step`, `validate_shape`, the mesh clean-up filtering face ids with the
triangles), and **Scan and fix** (phase 1, see its section above) walks checks 06 and 07 with teardrop / oversize /
diamond and bridging steps / countersink, previews each as a cut solid over the ghosted original, applies, skips,
undoes, and writes `name_fixed.step` with a change list. Every option is a boolean cut (`src/layerwise/fix/`), the
card is a Qt child of the viewport like the hover tip, and the camera flight is `Viewport.focus_on`. Developer
side: Python 3.13 works, the `dev` extras cover the test-model generator and embree, `tests\check_brep.py` and
`tests\check_fix.py` prove the two phases (and `tests\check_rotations.py`, from 0.5.3, proves check 07 against orientation; `check_fix.py` takes a part name, `draft_complex` say, to run one part), `--fix` is the app's smoke flag for the wizard. Not yet seen on a real
part, and no installer has been built from it.

0.5.0 was built and installed on Paul's own PC on 23/10/2026 (the engine bundle from that PC's OrcaSlicer 2.4.0,
Inno Setup 6 per-user). The bracket test part followed the same day and tightened the hole fixes: the tool takes
its extent from the finding's own triangles (the rule's centre and length disagreed by up to a millimetre, leaving
a sliver of round hole), the card judges the hole in front of you rather than a count, and Teardrop is the
recommendation at every size.

0.5.1 (24/10/2026, roadmap phase 2): the fillet options on check 03. The fillet's faces go through the kernel's
defeaturing, the recovered edge between its two neighbours is chamfered (recommended, 45°, the fillet's size),
re-filleted smaller, or left sharp. Proven on the new `dfam_test_fillet.step`: the chamfer clears check 03 and
leaves 01, 02 and 10 no worse; the other two carry the knock-on findings their notes describe. Built on this
kernel's 8.0 binding, where the shape containers moved to `OCP.collections` (the code accepts either layout).

0.5.2 (24/10/2026, roadmap phase 3): drafted walls on check 05, straightened through the bottom edge (recommended)
or the top edge with the kernel's draft-angle operation, which re-trims the neighbouring faces itself. One kernel
quirk found on the way: it treats a requested angle of zero, or anything under about a hundredth of a degree, as
"leave the face alone", so vertical is asked for as 0.01°. Proven on the new `dfam_test_draft.step`: each wall
clears check 05 either way, and all four from the bottom edge give back a clean cube through a STEP round trip.

0.5.3 (24/10/2026, Paul rotated the bracket in the installed 0.5.2: "it tried to apply a hole bridge under a part that
would require support"): with the bracket on its side, check 07 painted a whole cantilever underside red and the
wizard offered bridging steps for the Ø5 hole that passed through it; the steps cut a slot into a face that needs
support anyway. The check asked only "flat underside touching a vertical hole, wrapping its rim?", which every hole
through an overhanging face satisfies. It now asks whether the shoulder is recessed into the part: a real shoulder's
only free edge is the small hole's own rim, everything else is the bore wall going down. A ceiling with free edges
elsewhere is open to the air and the hole merely passes through it: through a bridge within limits the hole lands on
the bridged layer (green, amber over 20 mm, with the span); through a cantilever, island or over-long bridge the face
itself needs support, and that face reads **grey** on check 07 with "hole in an underside that needs support",
never red and never a wizard target (checks 02 and 08 own it, and the hover tip says NEEDS SUPPORT). Grey is a new
category (`Severity.SUPPORT`) that never counts as a verdict: the check's dot and the report stay green when that is
all it found. A blind hole printed mouth-down (the bracket's Ø6 into the boss, on its side) used to read as a floating
hole over a "Ø6 x 15 mm deep counterbore"; its flat end hangs on its own wall, a 6 mm circular bridge, so it is
banded like one. Proven by the new `tests\check_rotations.py`: the bracket and the holes part in all 24 axis-aligned
orientations, the floating holes found are exactly the counterbores that open downwards in each (the plate's Ø5 and
Ø6.5 as modelled, the Ø4 upside down, none on any side; the holes part's Ø6 either way up), every grey finding sits
on a face check 02 fails, the wizard's targets match and the recommended fix clears each. The other three test parts
were run through the same 24 orientations by hand with nothing wrong left.

0.5.4 (24/10/2026 evening, Paul: "work out if it's applied around a fillet or chamfer... create a complex model for
the next set of tests"): the new `dfam_test_draft_complex.step` is a plate with a 3° boss whose slanted corners are
filleted R4 and whose top rim is filleted R2 (corner blends included), a 2° boss with a 2 mm top chamfer and an R3
fillet at its base, a 5° pocket with an R2 fillet round its floor, and a 1.5° rib with R1.5 base fillets: 14 drafted
walls, every one meeting a fillet or a chamfer. Check 05 finds all 14; the 0.5.2 straightening failed on every
one (the kernel refuses to re-trim a tangent fillet, and re-trimming the chamfer along a moving edge gave an invalid
solid). The fix now lifts the fillets and chamfers off the wall first with the kernel's defeaturing, following each
one through the blends it runs into (the corner patches, and the fillets and chamfers beyond them, so a boss's whole
top rim or base loop comes off together), straightens the wall through its true bottom or top edge, then puts
every fillet back at its old radius in one pass (the corner blends re-form) and every chamfer back at its old
distance. Two kernel lessons: the draft operation's history does not report the drafted face as modified, so
faces are found again by geometry (same surface type, same normal, nearest centre); and defeaturing's
`HasErrors` is not on the 8.0 binding. Check 05 now also records what each wall meets along its edges (a fillet
with its radius, a chamfer, another drafted wall, a flat face; at the bottom, top or sides) and the card says so:
"Meets an R3 fillet at the bottom; a chamfer along the top; 2 other drafted walls at the sides. The fillets and
chamfers come off, the wall is straightened, and they go back at the same sizes." Proven headlessly: all 28
candidates (both pivots on 14 walls) build and clear check 05, and applying all 14 either way leaves the face
census identical (4 R4, 8 R2, 4 R3, 2 R1.5 fillets, 4 corner blends, 4 chamfers) with the volume up 3.3 % from the
bottom and down 3.1 % from the top, as the lean demands.

0.5.5 (24/10/2026 night, Paul after running 0.5.4: "it moves the fillet at the bottom... keep the point, make the
fillet smaller or bigger"; "when you select Finish a prompt box should appear"; "add an Export STEP button"): a
fillet or chamfer on the drafted wall's own bottom or top now keeps its line on the flat face it sits on. The wall's
edge at that face moves by (height to the pivot) x tan(draft), so a concave base fillet comes back bigger when the
edge moves in and smaller when it moves out (boss B's R3 base fillet is R3.7 after From the top edge; the rib's
R1.5 is R1.9), and a convex top fillet or chamfer the other way round (boss B's 2 mm top chamfer is 2.7 mm after
From the bottom edge). A circular fillet's height is its radius, so the height follows; corner fillets between two
walls keep their radius. The card quotes the new size ("its line on the flat face stays put, so it comes back as
R3.6", from the wall's true extent: the check's band plus the fillet radii either end). Finish now asks: Export
STEP..., Back to the view (the fixes stay in the model, every check already re-run) or Cancel. Export STEP is a
button at the bottom right of the viewport with a save icon, shown for STEP models and stepping aside while the
Scan and fix card has that corner; File > Export STEP... (Ctrl+S) does the same, and the wizard's export goes
through it. Window check: the button, the card taking its corner, Apply, the prompt, Back to the view with the fix
kept and the button back.

0.5.6 (24/10/2026, late, Paul's own part before and after his DfAM pass: "we applied the circles to squares... would
be good if we can add this feature for floating cylinders, make the face flat with chamfers on the edges... it would
be simple to add support here over trying to support under a circle"): a round boss on its side is now its own
finding on check 01 (a convex cylinder with a horizontal axis wrapping at least 300°, up to R30, with its underside
past the limit), listed as "Ø16.0 round boss on its side, 15 mm long" with the overhang area, and Scan and fix
offers **Square with chamfers** (recommended) and **Flat underside** on a STEP model. The new one-feature
`dfam_test_boss.step` (a 60 x 8 x 60 wall with a Ø16 boss sticking 15 mm out of it and a Ø6 hole through both) is
in `check_fix.py`: both options build in under 0.1 s, clear check 01, keep the hole (check 06 still lists it), and
the square adds 0.7 % of volume while the flat takes 1.4 % off. Check 02 then reads the flat underside as a
cantilever, which is the point: it still needs support, but a plain block of it; the options say so. Paul's two
STLs, read as printed (standing on the 47 mm end): the DfAM pass cut the rough overhang area from 148 to 24 mm²
and the support regions from 26 to 23 at about the same support volume, while the red area went up (the flat
undersides are 90° to check 01); the mesh cylinder fit only catches round bosses on a STEP, where the faces say
what they are, so this finding is STEP-first.

0.5.7 (25/10/2026, "this model will not import into Layerwise, why is this?"): a real CATIA V5 part (a 149 mm
cowl inlet, AP203, one solid of 83 faces) read fine through OpenCascade and then died in the loader's mesh
clean-up with an index error. The clean-up drops degenerate triangles and then duplicate triangles, filtering
the per-triangle face ids alongside, and both masks were computed up front in one tuple: the second was sized
for the mesh before the first had removed anything. Every generated test part tessellates without a single
degenerate triangle, so it never showed; this part's blended surfaces left two. Each mask is now computed on the
mesh as the previous one left it. The cowl loads (31,622 triangles, watertight) and all ten checks run on it;
check_rules, check_brep, check_rotations and check_fix unchanged. Generated PDF reports next to the test models
are ignored like the HTML ones.

0.5.8 (29/10/2026, Paul on the cowl: "i am trying to see if i can resolve these problems in fusion 360 by importing
the step file and deleting the bottom curved face to turn it flat"): the cowl's problem is its shape, not its file.
It is a 1.5 mm skin revolved about its axis, a bell mouth whose outer surface leaves the flat lip almost
horizontal (82° at the lip) and only reaches 48° 3.5 mm up; the side hole's blends start 10 mm up. Fusion's
Delete Face fails on it because the healer has to extend both skins and the blends into the gap. Check 01 now
lists such a band as a flared lip: a surface of revolution or a torus on a vertical axis, convex, flagged from its
bottom edge, with the skin's (r, z) profile sampled off the B-rep attached to the finding, so the height where it
reaches the safe angle is exact. Scan and fix offers three bodies of revolution about the lip's own axis
(`src/layerwise/fix/flares.py`): Fill under the flare (a cone at the chosen angle, 45° by default, from the lip's
plane up to where the skin reaches that angle, its inner boundary 0.3 mm inside the skin, fused; the opening, the
inside and the height unchanged; recommended), Extend the lip (the cone carried on below the lip to the opening's
radius plus a small flat; the part grows by the drop), Trim the lip flat (everything below that height cut off;
on a thin skin the cut leaves a feather edge inside, which check 10 flags and the option's note admits). The new
generated `dfam_test_bellmouth.step` (a 1.5 mm revolved shell with a quarter-ellipse flare, a straight band, a
flange and a slot through the skin) is the first sheet-like test part, and check_fix proves all three options on
it and the recommended one through the STEP round trip. On the real cowl, lip down (check 09's pick): one finding
(Ø112, 82° at the lip, 48° at 3.5 mm); Fill clears it with the part's size unchanged, check 01's red area down from
2361 to 30 mm² (the side hole's own blends), support from 3.5 to 1.5 cm³, the result watertight through a STEP
round trip; Extend adds 9.1 mm of height; Trim takes 3.9 mm off and reddens check 10 as the note says. Found on
the way: the loader never moved the B-rep face data when it seated a part on the plate, so a STEP drawn below
z = 0 in its own frame (the cowl sits at z = -76) carried every axis location that far out; the generated parts
all sit on z >= 0 and never showed it. Fixed in `model_from_shape`. Faces of type surface of revolution (CATIA
writes blended shells this way) are now labelled with their axis, where they were "other". check_rules,
check_brep, check_rotations (230) and check_fix (seven parts) green. Blender was weighed and turned down: it edits
meshes, so there is no clean STEP back and both skins would need the same hand work; the B-rep boolean does the
job in one fuse.

0.5.9 (29/10/2026, Paul's three screenshots from the installed 0.5.8 on the cowl: "it select both halfs for
editing instead of the full circle?", "can the fillet not just be removed easily and applied a chamfer", and an
amber saw-tooth on the dome): four things, each run down on the kernel before it was touched. (1) The "R3.2
fillet under an overhang" was the slot's rounded end: a concave half-cylinder that pierces the skin, whose long
neighbours are the outer and inner skins themselves. Check 03 now asks whether a concave cylinder meets its
neighbours tangent (the length-weighted dihedral across the patch's boundary, `boundary_dihedral`, under 30°)
and leaves the square ones alone; check 06 pairs such half-cylinders (one radius, parallel axes, arcs facing
away from each other) into a slot, lists a horizontal one like a hole of its width, and Scan and fix teardrops
its ends (a 45° slope from each arc's 45° point up to the flat top, which is a short bridge and stays; an apex
over the top arc of an upright slot) or oversizes it. (2) The hole's rounded lip is two torus rings, each split
in halves by CATIA, and each half was a target: the pieces of one ring (same axis, centre and radii) are now one
finding. The outer R2.5 ring is a CONVEX round-over on the rim, not a fillet under an overhang, and check 03 now
checks concavity (normals toward the tube's centre circle) before calling a torus a fillet; its underside is
check 01's, a few square millimetres of overhang on a 2.5 mm radius, which prints. The inner R1.0 ring is
concave and stays, as one target. The chamfer failed because OCP 8's defeaturing is a SILENT no-op on these
rings and on the slot end: it reports success and hands the solid back untouched, so the card then said no edge
was recovered. The removal now counts faces and says the kernel left the solid unchanged. On the new generated
slot part the ring at a boss root does come off (one circular edge recovered), and the full-size chamfer round
it comes back with a topology slip that the kernel's ShapeFix mends, so the chamfer and fillet builders heal
their result when the check fails. (3) The saw-tooth: triangles are coloured whole, and 0.25 rad angular
deflection meshed the dome in strips up to 14° of slope wide against a 13° amber band. Now 0.10 rad: the cowl
goes from 31,622 to 67,080 triangles, eight checks from 0.8 to 1.7 s. (4) Not in the screenshots but behind
"1 of 109": check 05 listed the dome's 0.5° to 6° band as 78 drafted walls (115 at a finer mesh). On a STEP
model only flat and conical faces can be drafted walls now. The cowl's queue goes from 89 targets to 7 (four
horizontal holes, the flared lip, the slot, the inner ring); check_rules, check_brep, check_rotations and
check_fix (eight parts, the new `dfam_test_slot.step` with a sideways slot, an upright slot and an R2 ring
fillet) green. On the cowl itself the slot's teardrop first came back untouched: the kernel's cut is a silent
no-op on this imported solid when a tool face runs 0.02 mm from an existing face (the margin every other tool
uses, fine on the generated parts), and a glue mode either does nothing or eats the tool; the slot tool now
stands 0.05 mm proud and the cut takes every time, after which check 06 reads the slot's ends as
self-supporting. Not done: a convex round-over on a rim gets no fix of its own (a chamfer in its place would be
the move, if the specks ever matter).

0.5.10 (29/10/2026, Paul on 0.5.9: "when you click apply ... i want a Box to appear giving you progress bar on
the fix instead of the screen just freesing", and the inner ring's three options all refused): two things.
(1) The please-wait box. OpenCascade holds Python's interpreter lock for the whole of a boolean (measured: a
2.5 s fuse let the main thread run 0.5 s in all), so a thread cannot keep the window painting. The kernel's work
now runs in a worker PROCESS (`src/layerwise/fix/engine.py`): started on first use (the frozen app re-launches
itself, `multiprocessing.freeze_support()` in app.py makes that work), kept alive between fixes, fed the current
solid as a .brep file plus the target, option and parameters, and answering with the edited solid as .brep and
its tessellation, so the window builds the new model without meshing again. While it works the wizard shows a
modal box (`ui/please_wait.py`): "Please wait", what is being applied to what, the stage (starting the engine,
sending the solid, working in the kernel, handing back), a bar that creeps within each stage so it is visibly
alive, the elapsed seconds, and Cancel, which kills the worker (the next fix starts a fresh one). Measured on
the generated parts: the first fix pays about 2.5 s to start the engine, later ones about 0.6 s over an
in-window build, and the results match triangle for triangle. If the engine cannot start the wizard works in the
window under the wait cursor as before. The headless checks keep building in-process. (2) The ring fillet. On
the cowl Paul circled the whole raised lip and asked whether selecting the full feature would help; the real
block is that the ring's outer neighbour is a cone over only 40 % of its circumference and blend surfaces
elsewhere, which the defeaturing cannot extend, so it refuses. A concave fillet is a cove of material in an
inside corner, and a chamfer's triangle holds that cove entirely: Chamfer now falls back to FUSING a triangle,
read off the ring (torus centre, axis, radii), the flat face it is tangent to and the cone or cylinder on its
other side, revolved about the ring's axis, its hypotenuse carried 0.3 mm past both walls into the material
(a leg ending on a wall left a 0.02 mm sliver that check 10 called a thin spot) and its third vertex deep
inside. On the cowl: check 03 clears, the solid stays valid, check 10 unchanged. check_fix calls the fallback
directly on the slot part's boss-root ring as well (the shelf there was widened so the chamfer ring fits).
Smaller fillet and Remove still need the removal and still say, honestly, that the kernel left the solid
unchanged. Not done: the slicing preview and the rule runs themselves still happen in the window.

0.5.11 (29/10/2026, Paul on 0.5.10: "the popup box is resizeable i don't like this, it should also be fixed in
the middle of the view portal", and the ring's chamfer "applied to only a small part of the opening", with a
Fusion sketch of a wide cone out to the hole): the box is now frameless, fixed in size and centred over the
window when it appears, so it cannot be dragged or resized. The chamfer turned out to be complete all the way
round (one 126 mm² cone face), only the size of the fillet it replaced (1 mm) and lit as a crescent; what Paul's
sketch asked for, a chamfer out to the hole, has no wall to reach on this part. The lip is a hollow eyelet: a
tube wall rising from the skin, flaring out at about 60°, capped by a 1.8 mm ring with the Ø19 bore, the hollow
under the cap open to the outside; the R1.0 fillet is the inside corner under that cap, and a 45° line from the
bore edge leaves through the opening without meeting the wall (a line that did meet it would lean 65° off the
axis and print worse than the fillet). The filled chamfer now finds the wall by casting its line against the
mesh instead of extrapolating the cone the ring is tangent to (which ended the 3 mm attempt in mid-air with the
tool's return edges exposed, 22 mm² of check 10's thin spots), hugs the corner from inside the material (its
loop runs 0.3 mm past the wall, 0.5 mm inside it, up through the corner and back inside the flat face, and is
clamped 0.05 mm short of a bore on the ring's axis), and refuses a size that has no wall to reach, naming the
biggest that fits ("up to about 1.3 mm fits" on the cowl). The rule records the flat face's width out to such a
bore (`cap`) with the finding, unused for now. Pictures of the lip from outside and a measured section sketch
were drawn off the mesh for Paul's decision. check_fix (eight parts + the fused-ring check), check_rules,
check_rotations and check_brep green.

0.5.12 (07/12/2026): the repository went public with a proprietary LICENSE, and `--no-licence-check`, visible in
the source, is now honoured from source only; the built exe ignores it (see Licensing and Packaging).

0.5.13 (07/12/2026, Paul's second real part: an 800 x 600 x 90 moulding panel from Creo, AP242,
648 faces, printed flat face down with its rib lattice up; his screenshot from below with arrows on the
perimeter wall, "strange overhangs which I think could be turned into a 45 chamfer"). Sections through the wall
showed what the arrows were on: the 4 mm perimeter wall turns outward at its top into an 8 mm lip, 4 mm thick,
in sixteen stretches of 77 to 184 mm between buttresses at three wall heights. Three things came out of it.
(1) Check 02 read every lip as a bridge of its full length ("23 bridges, 75 to 370 mm"), because the buttresses
anchor both ends; its lines hang from the wall, not between the ends. A ceiling that is a cantilever, or a
"bridge" whose far point is nearer an anchored edge than a quarter of its span, is now put to `lip_geometry`:
if its anchored boundary runs straight along one long edge over most of its length, its free boundary runs
straight along the other, the wall under the inner edge is vertical and the strip is narrower than a quarter
of its length, it is a **lip** (red, judged by its width, with the geometry Scan and fix needs attached:
frame, both edges, both ends and whether each meets material, the lip's top, how far the wall runs down);
anything wider is a shelf and keeps its old reading. The reach itself was wrong on a coarse rectangle whose
every corner touches an anchor (a lip closed at both ends read 0.0 mm): it now samples the free edges and the
triangle centres too. (2) The lip fix, `fix/lips.py`: **Chamfer underneath** (a triangular prism fused under
the lip along its whole length, the slanted face from the lip's outer bottom edge to the wall at the chosen
angle, 45° to as steep as the wall's height allows; refuses honestly when the wall under the lip is too short,
naming the steepest that fits) and **Trim the lip flush**; the prism runs 0.3 mm past the wall, into the lip
and into a buttress at a closed end. On the panel: 16 lips found, every one chamfers (1 s each, 15 s in all),
check 02 lists no lip after, checks 01 and 10 no worse, the STEP round trip clean; the trim works too.
(3) Every fuse on the panel failed at first, even a box touching nothing, while cuts worked: the Creo file
arrives as a compound holding the solid and an empty compound of presentation curves, and the kernel's
booleans refuse to FUSE into a compound of mixed dimension (`BOPAlgo_AlertBOPNotAllowed`; the cowl was a bare
solid, so every fix until now was spared). `read_step` now hands back the solid alone (several solids as a
compound of solids only, a file with none as it came). New generated part `dfam_test_lip.step`: a wall with
a lip closed at both ends by buttresses, a lower lip closed at one end, and a 1.5 mm lip that must stay a
"short lip". check_fix (nine parts + the fused-ring check), check_rules, check_rotations (230) and check_brep
green. The panel is a work part and lives off the repo.

0.5.14 (08/12/2026, Paul on 0.5.13: chamfered lips on one side, laid the part on a face, ran the wizard again and
"it didn't highlight the area where the fixes need to apply"). Reproduced in the real window through the rings, the
Orientation path and Lay on face, with the fix engine running: the state was right every time (the lips re-found,
the red cells present, the outline drawn, the camera flown). What was wrong was visibility: in the dark theme the
outline of the selected finding was the preview's own light blue, and for a chamfer it sat on the lip's underside
inside the preview's wedge, so once Paul orbited away nothing on screen marked the lip the wizard was on. The
selected finding is now drawn on a second renderer layer over the main one (same camera, its own depth buffer):
its faces tinted in the finding's own colour at 40 % and outlined in the theme's highlight colour, plus the
finding's lines, so the mark reads through the model and through the preview from any angle, in the wizard and
when a finding is clicked in the panel. The preview stays blue (Paul's call). Also learned: laying the rib side
down flips the panel, and check 02 then lists sixteen new 8 mm lips at the same places, the base plate's rim
overhanging the wall, real in that orientation and a different feature from the wall lips.

0.5.15 (08/12/2026, Paul on 0.5.14: "the popup box does 1 fix then closes and pops up again... make the fix all
dialog box stay open and show the total amount of fixes its done and remaining"). Apply to all N similar now
keeps one please-wait box up for the whole run: "Chamfer underneath on 16 findings: 3 of 16 done, 13 to go",
the bar is the run's own progress (3 / 16) with each fix's kernel stages creeping inside its slice, and Cancel
stops after the fix in hand (the ones applied stay, Undo takes them back one at a time). The window's checks
no longer re-run after every fix of the run, which is where the second flashing box ("Reapplying DfAM checks")
came from; they run once at the end. On the panel the 16 chamfers took 29 s with one box and one re-run.

0.6.0 (08/12/2026, Paul: "Look and feel for first time users... a welcome screen... highlights areas of the UI...
a part appears on the build plate... prompts the user through the fixing wizard... available in the options at
the top"; the plan in docs/TUTORIAL-PLAN.md, approved with its picks). The first-run tutorial, see the section
above: the welcome card (the bracket's silhouette turning from red to green, drawn by the app), the coach overlay
(one translucent widget over the window with a rounded cut-out round the target widget, masked out of the widget
on try-it steps so the real control gets the clicks, re-laid on resize and on a timer), the window tour and the
fix-a-part tour. The tutorial bracket (`tutorial_bracket_step` in the generator, 90 x 60 x 6 plate lying flat as
moulded): a drafted boss (05, four walls at 2°), a Ø6 fixing hole with a counterbore from below (07), a 0.7 mm
rib (10), a 4 mm wall carrying a Ø8 horizontal hole, a 6 x 14 slot, a Ø14 round boss on its side with a Ø6 hole,
an 8 mm lip along its top, and a 20 mm shelf with an R6 fillet underneath (03) and a 65° wedge under its front
edge (01); check_rules lists every check red or amber on it, check_fix (ten parts now) clears its eleven targets
through the STEP round trip. Both tours run end to end in the real window in both themes, driven through their
own Do-it-for-me hooks. New: `modelTransformed` and `wizardStarted` signals on the window, `applied` on the
wizard, the panel's group boxes as attributes, File > Open the sample part, Help > Start the tutorial and Fix a
part; the smoke test's `--screenshot` runs skip the welcome card. Paul's one ask on seeing it built: ask for
Light or Dark first, between two icons; the welcome card now has that as its first page, two tiles painted
in each theme's own palette, applied to the window live, and Continue leads to the welcome. His first pass
through the tour: step 5 showed no findings, so the Findings step now loads the sample part if nothing is loaded
and fades the list in (and out and back as the tour moves on); the view cube step got a try-it of its own; the
Colour the model by step cycles the box through a few checks so the model and the dots change as the card
talks; and a target below the fold of the panel is scrolled into view before the cut-out is measured (steps 8
and 9 had shown a card in the corner and nothing lit).

Not yet done:

- Scan and fix on the sample test part with its hand-modelled steps (the wizard should find nothing to do there).
  The real cowl has been through the wizard in the installed 0.5.8 (29/10, Paul: "Installed, looks right"). Paul's own part is an STL: a STEP of it would put the round-boss fix to a real test. The roadmap's three fix phases
  are in; what is left there is learned preferences, only if ever.
- A drafted wall that meets a curved wall (a cylinder too big to be a fillet) or a chamfer at an angle other than
  45° has not been through the straightening step; such a neighbour is left to the kernel's own re-trim, and its
  refusal is handled on the card.
- A fillet that blends into other fillets at a corner has not been through the removal step; the kernel's refusal
  is handled, its success on such a corner is not yet seen.
- Check 06 reports two holes on one axis (the bracket's Ø5 through the boss and the wall) as one hole with its
  centre between them; the wizard's tool spans both, which is right, but the finding's text and camera framing
  treat them as one.

- The installer has not been run end to end on a clean PC (expect a SmartScreen warning; nothing is code-signed);
  only the upgrade install on the build PC has been tried.
- Real parts so far: three STLs (35k, 80k and 218k triangles) and two STEPs (20k and 32k triangles); meshes past 40k faces
  go through the ray-cast checks sampled at 40k faces.
- A PC where the bundled engine itself crashes has not been seen; the Show details log is what to ask for.
- OBJ and 3MF loading is untested with real files. Rule 09 has no load-direction input.
- View > UI size: the scaling and the tip placement were checked at 130% from the venv; the restart that applies
  a new size has not been exercised end to end (it would have opened a second copy on the build PC).
- The course deck's extra tips (bridge at 20 mm/s with the fan at 100%, "fillet in XY, chamfer in Z", model holes
  0.1 to 0.2 mm over) are not in the hover tips yet; Paul's verdict on the first cut decides.
- Paul's own PC holds a dev licence; customer keys come from the Licence Maker (see Licensing).

## Credits

Designed by Paul Sharman for CDG 3D TECH. Colours and type follow the CDG site (navy `#142A79`, blue `#547FBC`,
sky `#6EC1E4`, Montserrat with Segoe UI fallback).

<!-- LEARN LAYERWISE: START. Temporary, for the move to the new accounts. Remove from here to the END comment,
     with CLAUDE.md and docs/LEARN-LAYERWISE.md, once the migration is done. -->

---

## Learn LayerWise (temporary, for the handover)

LayerWise is moving to a new GitHub account and a new Claude account. Open this repository in Claude and say
**"learn layerwise"**. Claude then reads **[docs/LEARN-LAYERWISE.md](docs/LEARN-LAYERWISE.md)**, checks the project on that PC
and reports back ready to work. `CLAUDE.md` at the root is what makes the phrase work in Claude Code; anywhere else, say
"read docs/LEARN-LAYERWISE.md and follow it".

| What it teaches | In short |
|---|---|
| How we work together | Plain English, no long dashes, recommend rather than list, say what was not tested, ask before changing the look |
| Hard rules | No customer parts or part numbers, no signing key, no slicer code, never called AI |
| Decisions already made | The limits, the colours, which option gets the star, what is refused on purpose |
| The routines | "layerwise start", "layerwise end", "start training mode on" a part, testing, building, releasing |
| What bites | The lessons learned the hard way about the CAD kernel, the window and Windows itself |
| Where things stand | What is installed, what is untested, what comes next |
| Moving house | What a fresh clone does **not** bring, above all the licence signing key, and how to set up a new PC |

<!-- LEARN LAYERWISE: END -->
