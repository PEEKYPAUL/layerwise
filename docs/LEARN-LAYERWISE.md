# Learn LayerWise

**Temporary handover file, written 16/12/2026 at version 0.6.18 and brought up to 0.7.2 on 24/12/2026.** LayerWise is moving to a new GitHub account and a
new Claude account. This file carries over what the old Claude had learned: how Paul likes to work, what has been
decided, what bites, and where things stand. The README says what the app does and why each release changed;
this file says how to pick the work up.

When Paul says **"learn layerwise"**:

1. Read this file to the end.
2. Read the [README](../README.md) down to "Status and next steps", then the last
   two or three releases in it (search for `0.7.2 (`, `0.7.1 (` and `0.7.0 (`: they sit mid-section, not at its end).
3. Skim [ROADMAP.md](ROADMAP.md) (the design of Scan and Fix) and the docstrings of `src/layerwise/fix/base.py`,
   `src/layerwise/rules/base.py` and `src/layerwise/ui/fix_wizard.py`.
4. Do the health check under "Starting a session" below.
5. If your Claude has a memory, save sections 1 to 4 of this file into it as working rules, so they survive this
   file being removed.
6. Tell Paul in a few plain lines what LayerWise is, what state it is in, what is missing on this PC, and ask what
   to work on.

---

## 1. How we work together

**Talking to Paul**

- Plain English first: what it means for the app and the user, then the decision needed. Kernel and toolkit detail goes
  in the commit and the README, not the chat. Paul knows 3D printing and DfAM better than you do; use those words freely.
- Never use a long dash, in chat, commits, README, code comments or app text. Use commas, full stops or a plain hyphen.
- UK dates (16/12/2026), UK spelling, millimetres.
- Say what was tested and what was not. A check that failed is reported with its output. "My call" is labelled as such, so
  Paul can veto it.
- Give a recommendation, not a survey. Ask one question at a time, and do not ask again if Paul passed over it.
- Files are given as full Windows paths (`C:\dev\layerwise\installer\Output\...`). Commands to paste must work in
  Windows PowerShell 5.1 from any folder (`git -C C:\dev\layerwise ...`, `;` and never `&&`).
- When handing Paul a manual step, give one step, stop, and wait for the result.

**Building**

- Paul brings a part, a screenshot or a sentence. Reproduce it first, find the cause, then fix it. Study the pictures
  closely: the arrows point at exactly what is meant.
- A safe, clearly wanted, reversible fix: just do it and say so.
- A change to how the app looks or to its icons that Paul did not ask for: describe it and wait. For a big new piece of
  interface, show a mock-up with your own pick for each decision. "I like it" means build it with those picks.
- Paul's wording for app text is used as given. Tidy typos only, and list each change. For a batch of text, number the
  lines so they can be pasted back.
- If a fix cannot be done well, refuse it honestly on the card ("Left as it is") and leave the face for the slicer's
  support. Never apply a broken solid.
- Paul installs each build personally, over the last one. Give the installer's full path. Ask which version is
  installed before reading any report.

**Committing and releasing**

- Work is committed straight to `master`, one commit per release, with a message that starts with the version and
  says it in plain words (`0.6.16: speed. The repeated work is gone and the spare cores work ahead`).
- Commit locally while working. Push when Paul says so or at the end of a session.
- The version lives in two places: `src/layerwise/__init__.py` and `installer/layerwise.iss`.
- Every release updates the README: the tables if a feature changed, and "Status and next steps". Measured numbers only.

## 2. Hard rules

- **A customer's part never goes in the repo**, and neither does its part number: not in a commit, a comment, the README
  or a file name. Call it by what it is ("the cowl", "the moulded trim"). Copy it to a scratch folder to work on it.
  Reproduce its problem as a generated part in `tests/models/make_test_models.py`.
- **The licence signing key never goes in the repo**, the installer or a message. The app holds only the public half.
- **The slicing engine is OrcaSlicer (AGPL)**. LayerWise runs it as a separate program. Never copy its code or link to it.
  The app and its reports only ever say "the slicing engine"; the README and code may name it.
- **Never describe LayerWise as AI or machine learning.** Every check and fix is geometry.
- Fixes are STEP only. A mesh has no faces to edit.
- **A feature that lands in the menu bar gets its name confirmed by Paul first** (his rule, 18/12/2026): put the exact
  label to him before building it in. A name he gives in the request is confirmed already. Do not add a second
  menu entry for something that has a home already.
- Keep the code's hand-written style and line length. No reformatters.
- Commercial and ownership matters are deliberately not in this repo. Do not raise them unless Paul does.
- The repo is private since 16/12/2026. Do not make it public, add people to it or share it without Paul's word.

## 3. Decisions already made (do not reopen unless Paul does)

| Decision | Detail |
|---|---|
| Bridges | Green to 20 mm, amber to 40 mm, red beyond |
| Corner under a bridge | Up to 45°, less where there is no room. The user can change the numbers. Nothing is ever drawn below the plate |
| Overhang limits | Follow the layer height: `atan(0.5 x line width / layer height)`, 48° clean and 61° fail at 0.2 mm |
| Horizontal holes | Amber up to Ø8, red above |
| A fix that would cover a hole, slot or pocket | Refused, and left for support |
| Sharp edges (check 04) | Advice only, never fails a part, not in Scan and Fix |
| Strength check (10) | Off until ticked; Run DfAM Simulation Check leaves it as set |
| Custom support | One layer of air above and below, 0.4 mm to the sides, a separate body in the STEP. Not the starred option where another will do |
| Join to the feature below | The starred option when the feature below is the twin of the one hanging |
| Preview colour | Blue, with the finding outlined through it on an overlay layer |
| Compare | Added in green, removed in red, overlay by default, side by side on S |
| Tutorial | Nothing in it is compulsory. The bracket's lip chamfer is refused on purpose, to teach Skip |
| Demo mode (`--demo`, Help menu) | Temporary. Marked "DEMO MODE (temporary" in the code. Remove only when Paul asks |
| Licensing | Offline signed keys and a 14 day trial. A licence server is for later |

## 4. The routines

### Starting a session ("layerwise start")

```powershell
git -C C:\dev\layerwise pull --ff-only
git -C C:\dev\layerwise status --short
git -C C:\dev\layerwise log --oneline -5
```

On a fresh clone, run `setup.cmd` and then `.venv\Scripts\python.exe tests\models\make_test_models.py` first.

Then, from the repo: `.venv\Scripts\python.exe tests\check_rules.py` (about 15 s, must exit 0).
Compare the dates of `dist\LayerWise\LayerWise.exe` and the newest installer with the last code commit. Check the
signing key is where `tools/licence_issuer.py` looks. Find out which version Paul has installed (Windows' uninstall
list says). Report in plain English, with what is untested, and ask what to work on.

### Testing a change

| Suite | Proves |
|---|---|
| `tests\check_rules.py` | Every part loads and no check falls over. It does not judge the verdicts: read them |
| `tests\check_fix.py [part]` | Every option on every target builds, clears its check and survives a STEP round trip, with a watertight mesh. The slow one |
| `tests\check_brep.py` | The solid survives load, rotate, cut, rebuild and export |
| `tests\check_compare.py` | Compare sees a fix, and sees nothing where nothing changed |
| `tests\check_rotations.py` | Check 07 over two parts in every orientation |
| `tests\check_schematic.py` | The schematics sheet's line views hold each part's outline, line up round one front, and the sheet is written |
| `tests\check_samples.py` | The seven sample parts load, flag what they were built to flag, and every recommended fix clears |
| `tests\check_dimensions.py` | What the schematics sheet dimensions: true figures, known callouts, a mesh against its STEP twin |
| `tests\check_layout.py` | Where the dimensions go: nothing overlapping or out of its cell at any level, and the picker. Needs real fonts: not the offscreen Qt platform |

The test parts are generated and not in the repo: run `python tests\models\make_test_models.py` first. It also rewrites
`assets/tutorial/bracket.step` (only a date changes): put that file back with git.

A change the user sees also gets proved in the real window, driven by a scratch script, with a picture to look at.
A change that adds or cuts material also goes through the G Code Viewer once. The tutorial only needs walking through
again when something it points at or clicks has changed.

`python tools\make_screenshots.py` retakes the README's pictures from the real window. Name one or more to retake only
those.

### Training mode ("start training mode on ...", with a STEP file)

Paul hands over a real part Scan and Fix struggles with, and says how it is positioned and what went wrong.

1. Copy the part to a scratch folder. Look at it: render it with the colours of checks 01 and 02, and ask what a DfAM
   engineer would change. What the wizard does not offer matters more than what it refuses.
2. `python tools\train_part.py <part>` tries every option on every target through the same engine the window uses.
   `--apply` applies them in turn, `--out fixed.step` writes the result. The refusals are the work list.
3. Find each refusal's cause on the kernel before changing code.
4. Every new kind of fix gets a generated test part and a row in `check_fix.py`.
5. Report: what the part is, why each thing refused, what changed, what is still refused and why, and which calls were
   yours.

Real parts are the only thing that finds real faults. The generated ones are too clean.

### Building

`build.cmd` (about 7 to 10 minutes) makes `dist\LayerWise` and `installer\Output\LayerWise-Setup-<version>.exe`.

- Close any copy running from `dist` first. An installed copy can stay open.
- Do not edit source once it has started: it will pick up half the change.
- Prove the built exe: `dist\LayerWise\LayerWise.exe tests\models\dfam_test_holes.step --fix --screenshot out.png` must
  exit 0 and write the picture. The built exe ignores `--no-licence-check`, so the PC needs a licence or a live trial.
- `tools\build_licence_maker.cmd` rebuilds the Licence Maker, only when licence code changed.

### Issuing a licence

Paul does this personally with the Licence Maker. The customer sends the machine ID from the app's licence box. The steps, and
the command line version, are under "Licensing" in the README. The key stays in `C:\dev\layerwise-keys`: the list of issued
keys (`licences.csv`) is written beside whichever copy of the key is used, so keep one working copy, never in `dist`. Back the
folder up after each licence.

### Ending a session ("layerwise end")

Finish it without asking questions: everything committed and pushed, `check_rules.py` clean, README brought up to date,
installer built and copied to `E:\Software & Programs\LayerWise\` if code changed (check the copy by hash, move the last one to
`old\`), `C:\dev\layerwise-keys` copied to `signing-key-backup\` there, and a "next start" note written to memory: the commit, what is installed, what is untested, what Paul still
owes a verdict on, and the first thing to do next time. If that drive is not there (a new PC), say so
in the report and ask Paul next time where backups go.

## 5. What bites

**The CAD kernel (OpenCascade, OCP 8.0)**

- Defeaturing and booleans can fail silently: no error, the same solid back. Compare face counts or volume.
- A cutting tool whose face lies within about 0.02 mm of an existing face can do nothing. 0.05 mm works. Tools run a
  little past the faces they meet, except wedges, which stop 0.05 mm short of each end.
- A failed draft or defeaturing attempt can damage the solid it ran on. The fix engine gives each job a fresh copy, so
  test through the engine, not several tries in one process.
- A fuse into a compound that also holds loose curves is refused. `read_step` hands back the bare solid.
- A draft angle below about 0.01° does nothing, so "vertical" is asked for as 0.01°.
- A valid solid can still mesh with open edges. Check that the mesh is watertight too.
- Some parts arrive as one open shell. The loader closes small gaps and says so.
- `OCP.collections` replaced the old `TopTools` containers, and some static methods changed names.

**Reading the geometry**

- "Is this edge held up?" must be judged from that edge's own height and the neighbouring face, not an average. Faces half
  a degree off level and fillets that start with a 0.01 mm drop have both caught this out.
- After a fix, the same feature can come back with a new centre. Match it by place, not only by its key.

**The window (Qt and VTK)**

- A script that opens the window must sit under `if __name__ == "__main__":`. The fix engines re-run the script.
- A two-way pipe between processes locks up when both ends send at once. The worker reads on a thread for this reason.
- `win.grab()` can return an old 3D picture. Render first, and stop `_fly_timer` before placing the camera by hand.
- Do not run the window under Git Bash's `timeout`: it never renders.
- Scripts that switch the theme change Paul's saved setting. Put it back, or use separate settings as
  `tools/make_screenshots.py` does.
- A widget removed with `deleteLater` still paints for a moment. Hide it first.

**Windows**

- `sed -i` in Git Bash strips Windows line endings. Use an editor or a small Python script with `encoding="utf-8"`.
- For a commit message with quotes in it, write it to a file and use `git commit -F`.
- If slicing fails on Paul's PC, the mesh, the settings and the log are in `%LOCALAPPDATA%\LayerWise\slicer\<hash>`.

## 6. Where things stand (24/12/2026)

- Version **0.7.2** is built and pushed from Paul's HOME PC (24/12/2026), the installer handed to him to try; 0.7.1
  was installed there on 19/12/2026. His work PC still has 0.6.18
  installed and its checkout is well behind: pull there before anything else.
- 0.7.1 is Paul's first round of wording on the schematics picker: three tiers named Basic, Standard and Complete
  (his names, chosen because a tiered product is planned), his own heading, and the face count taken off both the
  picker and the sheet. He words the picker one line at a time from a picture: show him the picture after each change.
- 0.7.2 is his second round: a drawing standard on the picker (ISO / BS 8888 by default with first angle, ASME
  Y14.5 with third angle; `dimensions.styled`, `schematic.Look`), line, text and part colours under the tiles, the
  "Set every view to" row and the word "suggested" gone. The ISO callout form is from memory, NOT checked against
  the standard (paywalled): do not describe the sheet as "to BS 8888" until it has been.
- 0.6.19 to 0.7.0 were all made on the home PC in one session: the schematics sheet as line drawings that dimension
  themselves, with a picker (`drawing.py`, `dimensions.py`, `dimlayout.py`, `ui/schematic_dialog.py`); the Front and
  Back view buttons put right; Paul's menu names; File > Import Sample Part with seven sample parts.
- Nothing is half done. Still as first written on the picker: "Measured from the" (Paul: keep it) and the three
  hover tips.
- The home PC's backups go to `E:\Software & Programs\LayerWise` on that PC (Paul, 19/12/2026): the newest installer,
  the README and the Licence Maker. The home PC has no copy of the signing key, so the key backup is the work PC's job.
- The migration kit on the work PC (section 7) was made at 0.6.18: its repo bundle and installer are now out of date.

**Waiting for Paul's verdict** (let Paul bring these up): the rest of the wording on the schematics picker (his to revisit),
first angle tied to ISO with no separate projection choice, the text colour also colouring dimension lines and the
line colour the frame, SLOT and DRAFT left as words,
hidden edges drawn only at Complete, the caps of 14 positions a side and 7 notes a view, the hole table past ten
positions, the isometric left as a shaded picture; and from before, the custom supports and their 0.4 mm side gap,
supports from the plate, the new Compare, the speed work, the note shown for a part with no first layer, and the
mirror twin tick box.

**Not done on the schematics sheet**: section views; a mirrored feature dimensioned once for both sides; a tutorial
step for the picker.

**Found and left**: the flared lip's Fill option builds and changes nothing at some proportions (a flare 13.4 out over 16
up) and is refused at 12 over 18. The plain isometric view looks from the back right corner.

**Not tested yet**

- The schematics sheet on any real customer part: the trims and the housing are on the work PC only. A freeform
  moulding is the unknown (how long the kernel's projection takes, and how little of it can be dimensioned).
- 0.6.14 to 0.7.2 on a clean PC.
- The 0.7.2 picker in the built app, and the counterbore and depth symbols and the part colour on a saved PDF.
- A whole Scan and Fix run in the installed app, from start to finish.
- The side by side Compare with a real mouse.
- OBJ and 3MF with real files.

**Next on the second moulded trim**

1. Supports with a stepped bottom, for ground that is curved or at two heights.
2. The small "castle" tabs: several tiny undersides treated as one feature.
3. Tapered screw bosses. The round boss fix only sees straight cylinders.
4. The curled lip.
5. A slot that is flagged again after its teardrop.

Open design question, answer not yet given: should the mirror twin tick box also copy a fix onto a mirrored feature that
is *not* flagged? Today both must be flagged.

The README's "Not yet done" list has the older items.

## 7. Moving to the new accounts: what is not in this repo

A fresh clone does not bring these. Move each by hand, and never by committing it.

A kit with all of it was made on the old work PC on 16/12/2026, with a step by step README in each half: `Layerwise Migration`
on Paul's Desktop (installer, Licence Maker, engine) and `C:\dev\Layerwise Migration - PRIVATE` (signing key, plans, the
history as a git bundle). The private half must never go on a synced or shared drive: the key file has no password.

| What | Where it is now | Notes |
|---|---|---|
| Licence signing key and the list of issued keys | `C:\dev\layerwise-keys` | Without this key no licence can ever be issued for the copies already out there. Paul moves it personally. The backup on E: is a second disk in the SAME PC, so it needs a copy off that PC too |
| The slicing engine bundle | `C:\dev\layerwise\engine` | Copy it, or rebuild it with `tools\make_engine.py` from an installed OrcaSlicer. The bundle in 0.6.18 is 2.4.2; other versions are untested |
| `DEVELOPMENT-PLAN.md` and `LICENSING-PLAN.md` | `C:\dev\layerwise\docs` (ignored by `.gitignore`) | Kept out of the repo on purpose. Ask Paul what should happen to them |
| Past installers | `C:\dev\layerwise\installer\Output` | The newest also sits on Paul's backup drive |
| Python environment | `.venv` | Do not copy. Run `setup.cmd`. The tested one is Python 3.12.10 with the versions in `requirements-lock.txt`; setup picks 3.13 first if it is installed, and the newest libraries. If something misbehaves, install the lock file |
| Test parts | `tests\models` | Do not copy. Run the generator |
| Customer parts used in training | Not kept with the project | Ask Paul if one is needed again |

On a new PC, in order: clone, `setup.cmd`, the test part generator, `check_rules.py`, the engine bundle, the signing key,
then `build.cmd` (needs Inno Setup 6).

Transferring the repository in GitHub's settings keeps the history and the private setting. Afterwards, point the
local copy at the new address with `git remote set-url origin <new address>`, and check nobody has access who should not.

**Removing this handover afterwards:** delete this file and `CLAUDE.md`, and the block between the two
`LEARN LAYERWISE` comments at the bottom of the README.
