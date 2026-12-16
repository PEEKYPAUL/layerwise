# LayerWise roadmap

Written 23/10/2026 against 0.4.1. This is where the app goes next, in order, with what each stage needs from the code
that exists today. Dates are deliberately absent: the work happens in Paul's own time and each phase ships when it is
right on real parts, the same way the ten checks did.

## The idea: Scan and fix

Today LayerWise finds the problems. The next big feature fixes them. Load a STEP file, press **Scan and fix**, and the
app walks you through every finding, one at a time: the camera flies to it, the area lights up in the check's colour,
and a small card offers two or three ways to fix it. You flick between the options and the model previews each one as
a ghost over the original. Apply the one you like, or skip it, and the wizard moves to the next finding. At the end you
export the fixed solid as a new STEP file and get a plain list of what changed, to mirror in your CAD if you want to.

The shape may change a lot by the end. That is fine and expected: a long fillet around the base of a part that is only
there for looks can become a 2 mm fillet, a chamfer, or nothing at all, and the part prints better for it.

## Decisions already made

- **STEP only.** A STEP file is a B-rep: real faces with exact surface types, shared edges and a solid you can operate
  on. That is what makes a fix a precise operation. STL, OBJ and 3MF are triangle meshes with no face identity, so the
  button does not appear for them and the checks stay as they are for those formats. 3MF files from slicers hold
  meshes only, never the original STEP, so there is no way in through 3MF either.
- **Geometry, not machine learning.** Every fix on this roadmap is a deterministic operation in OpenCascade, the CAD
  kernel the app already bundles to read STEP (the `OCP` package). A learned model could not edit geometry reliably and
  there is no training data for it. Where learning might one day help is at the very end of the list: remembering
  which option you tend to pick for which kind of finding. The feature is described as geometry rules, because it is.
- **The exported STEP is a plain solid.** It carries no feature tree, so the user's own CAD file stays the master. The
  wizard's change summary exists so the same edits can be made there.
- **Every applied fix is checked.** After each apply the solid is validated by the kernel and the affected checks
  re-run. A fix the kernel cannot perform on that topology is greyed out with a note, never applied broken.

## What exists today and what is missing

| Needed by the wizard | State in 0.4.1 |
|---|---|
| Which faces are the fillet, the drafted wall, the hole, the shoulder | Done. Rules 03, 05, 06 and 07 already work from the B-rep face metadata (`model/step_loader.py` records surface type, axis and radius per face, and every triangle knows its face). |
| Camera flown to a finding, faces highlighted | Partly. The viewport can colour faces per check and the hover tip finds the face under the cursor; a "fly to this face set" camera move is new. |
| The B-rep solid kept in memory after loading | **Done (phase 0, 23/10/2026).** `LoadedModel.shape` holds the `TopoDS_Shape` in the same frame as the mesh (seated on the plate, orientation changes applied to both), and `brep_face(index)` returns the `TopoDS_Face` behind a `FaceInfo`. |
| Fix operations (boolean cut and fuse, fillet, chamfer, defeaturing, draft) | **All done (phases 1 to 3).** `fix/holes.py`: oversize, teardrop, diamond, bridging steps, countersink, all boolean cuts. `fix/fillets.py`: defeaturing, then chamfer, fillet or nothing on the recovered edge. `fix/drafts.py`: the draft-angle operation about the top or bottom edge. |
| Re-tessellate and re-run the checks on a changed solid | **Done (phase 0).** `LoadedModel.rebuild_from_shape(shape)` gives a fresh model from an edited solid; the caller re-runs the checks. |
| STEP export | **Done (phase 0).** `LoadedModel.export_step(path)` writes AP214 in millimetres. |
| Solid validity check | **Done (phase 0).** `LoadedModel.validate_shape()` wraps the kernel's analyzer and counts solids. |
| Undo | **Done (phase 1).** A stack of models in the wizard. |
| Camera flown to a finding, faces highlighted | **Done (phase 1).** `Viewport.focus_on()`: an eased 300 ms flight that frames the finding, along the axis for a horizontal hole, from below for a floating one. |

## The wizard, step by step

1. **Scan and fix** sits next to **Run Simulation** and is visible only when the loaded model is a STEP file. Pressing it
   runs the checks if they have not run and builds the queue: every FAIL and WARN finding from checks 03, 05, 06 and 07, the round bosses and flared lips of check 01 and the lips of check 02,
   grouped the way the findings list collates them.
2. For each finding the camera flies to the faces (a short animated move, framed to the finding's bounding box) and the
   faces glow in the check's colour. The rest of the part dims.
3. A card shows the finding in the words the findings list uses, and its options as tabs. The first tab is the
   recommended fix. Flicking to a tab computes that candidate (cached per option) and shows it as a translucent ghost
   over the original; the finding's own check re-runs on the candidate and the card says whether it would pass.
4. Each option has at most two numbers to set (a radius, a size, a step thickness) with sensible defaults, the layer
   height from Settings among them.
5. **Apply** commits the candidate, pushes the previous solid onto the undo stack, re-tessellates, re-runs every check,
   and rebuilds the queue (a fix can remove other findings or create one). **Skip** leaves the finding and moves on.
   **Apply to all similar** repeats the choice over every finding of the same kind in one go, for the twenty identical
   holes case. **Undo** pops the stack.
6. **Finish** asks whether to export the STEP now (`name_fixed.step` beside the original, then the change summary) or
   go back to the view with the fixes in place; **Export STEP** on the viewport (bottom right, Ctrl+S) writes the solid
   as it stands at any time (0.5.5). The change summary: one line per
   applied fix, with the option and its numbers, ready to copy.

## Fix options per finding

**Chamfers (check 03): a concave fillet running to horizontal under an overhang**
- Chamfer instead: remove the fillet, chamfer the recovered edge at 45° with the same size. The course tip "fillet in
  XY, chamfer in Z" as a button. Recommended.
- Smaller fillet: remove the fillet, re-fillet at a radius you set (default 2 mm, floor 1 mm since the printer cannot
  resolve less).
- Remove it: leave the sharp edge.
- Skip.
- A ring the kernel will not remove (0.5.10): Chamfer fuses a revolved triangle into the corner instead; the other
  two say the kernel left the solid unchanged.

**Fillets (check 04): a sharp edge the advisory lists**
- Not in the wizard. The check never fails a part; adding fillets everywhere would change the design for no print gain.

**Draft angles (check 05): a wall tilted 0.5° to 6° from vertical**
- Straighten from the top edge: the wall becomes vertical through its top edge (the part gets slightly bigger at the
  bottom).
- Straighten from the bottom edge: vertical through the bottom edge (slightly smaller at the top). Recommended when
  the bottom sits on the plate, since it keeps the footprint.
- Skip.

**Horizontal holes (check 06): a round hole with a horizontal axis**
- Oversize: cut the hole 0.1 to 0.2 mm larger in diameter (you set it) to allow for the sag at the crown. Recommended
  for small holes.
- Teardrop: re-cut the hole with a 45° pointed crown so it prints with no sag. Recommended above the amber limit.
- Diamond: the same idea with a pointed top and bottom, for holes a bolt passes through.
- Skip.

**Floating holes (check 07): a flat ceiling meeting a vertical hole, the ring shoulder that sags**
- Bridging steps: fuse two thin discs across the shoulder before the hole, each one layer thick, the first spanning the
  full bore and the second only the remaining gap. This is the fix already modelled by hand on the sample part, and
  check 07 already reads it as green bridged steps with amber corners. Recommended.
- Countersink: replace the flat shoulder with a 45° cone, which needs no support and no post-processing. Changes the
  seat if a bolt head sits on that shoulder, and the card says so.
- Skip.
- Only a shoulder RECESSED into the part is a target (0.5.3, the bracket on its side): the ceiling's only free edge is
  the hole's own rim. A hole through an underside that is open to the air is that face's problem (checks 02 and 08),
  reads grey on check 07, and is never queued; through a bridge within limits it is simply fine.

**Round boss on its side (check 01, 0.5.6): a convex cylinder with a horizontal axis, its curved underside awkward to support**
- Square with chamfers: the boss becomes a square of side 2r with a 45° chamfer on its four long edges (an octagonal
  prism fused along the axis, the coaxial hole cut again). Paul's own DfAM move. Recommended.
- Flat underside: the round top and sides stay, the underside becomes a flat with 45° chamfers up to the round sides.
- Skip.

**Flared lip (check 01, 0.5.8): a revolved skin that leaves its flat lip almost horizontal, the ring at the bottom an overhang**
- Fill under the flare: a cone at the chosen angle from the lip's plane up to where the skin reaches that angle, fused
  as a body of revolution about the lip's own axis; the opening, the inside and the height stay. Recommended.
- Extend the lip: the cone carried on below the lip to the opening's radius plus a small flat; the part grows longer.
- Trim the lip flat: everything below that height comes off; a thin skin gets a feather edge inside (check 10 says so).
- Skip.

**Horizontal slot (check 06, 0.5.9): an obround through-hole on a horizontal axis, its rounded ends crowns like a hole**
- Teardrop the ends: each crown re-cut as a 45° slope up to the slot's flat top (an apex over the top arc of an upright
  slot); the flat top is a short bridge and stays. Recommended.
- Oversize: the slot cut a little wider; the check still marks it amber.
- Skip.

**Lip (check 02, 0.5.13): a flat strip hanging out sideways from a plane wall, held along its inner edge, free along its outer edge**
- Chamfer underneath: a triangular prism fused under the lip along its whole length, the slanted face from the
  lip's outer bottom edge down to the wall at the chosen angle (45° by default, steeper if the wall is tall
  enough). The lip's top, its outer face and the wall below stay. Recommended.
- Trim the lip flush: the lip cut off level with the wall under it; the outer face moves in by the lip's width.
- Skip.
- Only a straight strip narrower than a quarter of its length off a vertical plane wall is a target; a curved rim,
  a stepped edge or a wide shelf keeps its plain check 02 reading.

**The other checks**
- 01's other findings (sloped overhangs) are shape problems, not feature problems; the fix is orientation or supports,
  which checks 08 and 09 already offer. 02's bridges and cantilevers were left out here at first and have been in the
  wizard since 0.6.8 and 0.6.12 (see the README). 08, 09 and 10 are not in the wizard.

## The fix table

| Fix | Kernel operation | Confidence |
|---|---|---|
| Oversize a hole | Boolean cut of a larger cylinder on the hole's axis | High |
| Teardrop or diamond hole | Boolean cut of a swept profile on the hole's axis | High |
| Bridging steps on a counterbore | Boolean fuse of two thin discs | High |
| Countersink a shoulder | Boolean cut of a cone on the hole's axis | High |
| Chamfer for fillet | Defeaturing to remove the fillet faces, then a chamfer on the recovered edge | Medium |
| Smaller fillet | Defeaturing, then a fillet at the new radius | Medium |
| Remove a fillet | Defeaturing | Medium |
| Straighten a drafted wall | Draft-angle operation back to vertical about the chosen edge, or rebuild the planar face | Medium, lower next to fillets |
| Chamfer under a lip | Boolean fuse of a triangular prism along the lip | High |
| Trim a lip | Boolean cut of a box | High |
| Export | STEP writer | High |

High means a boolean on a simple primitive, which the kernel does reliably on any solid. Medium means an operation that
depends on the surrounding topology: fillet removal can fail where a long fillet blends into other fillets at the
corners, and a draft change next to a fillet usually needs the fillet removed first. Those are the cases the wizard
greys out rather than forces.

## Phases

**Phase 0: keep the B-rep. DONE 23/10/2026.** The STEP loader is split into `read_step()` and `tessellate()`, the
`LoadedModel` keeps the solid and a face-index map, `rebuild_from_shape()` re-tessellates an edited solid, plus a
STEP writer and a validity check. No visible change. Proof: `tests/check_brep.py` loads the holes test part, rotates
it (the solid follows the mesh), cuts a new hole through the solid, rebuilds, sees rule 06 count one more hole, writes
the STEP, reads it back and gets the same ten verdicts.

**Phase 1: the wizard shell with the hole fixes. DONE 23/10/2026 (0.5.0).** The Scan and fix button (STEP only) and
File menu entry, the queue, the camera flight, the card with the option tabs, numbers and the kernel's verdict, the
candidate drawn over the ghosted original, Apply, Skip, Apply to all N similar, Undo, Finish with the STEP export and
the change summary (with Copy). Check 06 and 07 options only. Proof: `tests/check_fix.py` (every option builds,
validates and judges as expected; the recommended ones leave the holes part clean through a STEP round trip) and a
scripted run of the real window through apply, undo, skip and done. The bracket test part (`dfam_test_bracket.step`,
six targets including a blind hole and a hole through two bodies on one axis) goes clean through it with Apply to
all similar. Still to see: a real customer part, and the sample test part with its hand-modelled steps.

**Phase 2: fillet and chamfer options. DONE 24/10/2026 (0.5.1).** The check 03 options on top of the kernel's
defeaturing: Chamfer (recommended), Smaller fillet, Remove, for cylinder and torus fillets. The recovered edge is
found from the fillet's two neighbours. Proof: `tests/check_fix.py` over `dfam_test_fillet.step` (chamfer clears
03 with 01, 02 and 10 no worse; the other two carry their stated knock-ons) and a scripted window run. Not yet
seen: a fillet that blends into other fillets at a corner (the refusal path is handled, the success path untried).

**Phase 3: draft straightening. DONE 24/10/2026 (0.5.2).** The check 05 options, From the bottom edge (recommended)
and From the top edge, through the kernel's draft-angle operation with a 0.01° target (it ignores zero). Proof:
`tests/check_fix.py` over `dfam_test_draft.step` (every wall clears either way; all four from the bottom give back a
clean cube) and a scripted window run. Not yet seen: a drafted wall next to a fillet or a curved face, and the real
parts with drafted walls (the friend's part, the housing) which live on the work box.

**Phase 3b: fillets and chamfers round a drafted wall. DONE 24/10/2026 (0.5.4).** The complex draft part
(`dfam_test_draft_complex.step`: drafted bosses with filleted corners, a filleted or chamfered top and a filleted base, a
drafted pocket with a filleted floor, a drafted rib) showed the 0.5.2 straightening failing on every wall that met a fillet
or a chamfer. The fix now lifts those features off with the kernel's defeaturing (following each through the blends it
runs into), straightens the wall through its true bottom or top edge, and puts the fillets back at their radii in one pass
and the chamfers at their distances. Check 05 records what each wall meets and the card says what will happen to it.
Proof: all 28 candidates on the complex part build and clear, and the face census is unchanged after all 14 fixes.
0.5.5: a fillet or chamfer on the wall's own bottom or top keeps its line on the flat face and is resized to meet the
moved edge, so the footprint of a base fillet never moves.

**Phase 4, only if ever: learned preferences.** Remember which option is chosen for which kind of finding and put it
first. Needs apply and skip history from real use before it is worth a line of code.

## Alongside, not blocking

- STEP import proving: more real STEP files through the loader, since the wizard only ever sees STEP. Mesh formats stay
  read-only and are not a target for editing.
- The items still open from 0.4.1 in the README: the UI-size restart end to end, a clean-PC install, the course deck's
  extra tips in the hover tips.
- Orientation proving: `tests/check_rotations.py` runs check 07 over the bracket and the holes part in all 24
  axis-aligned orientations. The other checks have no such sweep yet; the first real part that is rotated in the app
  may teach the next lesson, the way the bracket taught 0.5.3.

## Not on the roadmap

- Editing STL, OBJ or mesh 3MF.
- Any machine-learning component in the fix path.
- A feature tree or parametric history in the exported file.
