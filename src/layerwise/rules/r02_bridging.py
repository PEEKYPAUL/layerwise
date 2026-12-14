"""Rule 02: bridging, anchored both ends.

Every flat underside (overhang angle 80 degrees or more, not on the plate) is a ceiling. We walk
its boundary: an edge where the neighbouring surface goes DOWN has material under it (an anchor),
an edge where it goes up is a free edge. A ceiling anchored at both ends along some direction is a
bridge and its free span decides the verdict; one anchored side is a cantilever and fails; no
anchors is an island and fails.

A strip anchored along its whole inner edge AND at both ends (a lip off the top of a wall, closed by buttresses)
used to read as a bridge of its full length (Paul's 800 x 600 panel, 07/12/2026: sixteen 8 mm lips listed as 75
to 184 mm bridges). Its lines hang from the wall, not between the ends, so it is judged by its reach like a
cantilever, listed as a lip, and when it is straight it carries the geometry Scan and fix needs to chamfer under it.

A cantilever that is one flat face hanging from one straight edge (a tab, a clip frame, the flat under a boss:
the first training part, 11/12/2026, a moulded trim with seventeen of them and nothing the wizard could do) carries the
geometry for a wedge under it as well: shelf_geometry.
"""
from __future__ import annotations

import math

import numpy as np

from layerwise.model import LoadedModel
from layerwise.rules.base import Finding, PrinterProfile, Rule, RuleResult, Severity, worst_of
from layerwise.rules.geometry import ceilings, face_tables, held_undersides

SPAN_SLACK_MM = 0.05
SLIVER_MM = 0.3     # a flat underside narrower than this is less than a printed line: not listed
OFF_PLATE_MM = 1.0  # a flat underside this close above the plate is the part's bottom not being flat, not a bridge
LIP_MM = 2.0        # a cantilever hanging out less than this is a lip that droops, not a shelf that falls
ISLAND_MM2 = 2.0    # an unsupported ceiling smaller than this is not worth a support block of its own
ROOT_MM = 2.0       # the least length of straight anchored edge a wedge can stand on
WEAK_ROOT_MM = 0.8  # shorter than ROOT_MM but still an edge the face hangs from: enough for the join, not a wedge
TWIN_LEVEL_MM = 0.3 # what lies under a face is level with it when the gap varies by no more than this
TWIN_AREA = 0.25    # and is its twin when its area is within this fraction of the face's own
LIP_FRACTION = 0.25 # a strip narrower than this fraction of its length is a lip (hangs off the edge along it),
                    # not a bridge between its ends and not a shelf
ALONG_COS = math.cos(math.radians(5.0))     # a boundary segment within 5° of the lip's axis runs along it


class BridgingRule(Rule):
    id = "02"
    title = "Bridging"
    short = "Finds flat undersides, measures the span, and checks both ends are anchored."
    implemented = True

    def run(self, model: LoadedModel, profile: PrinterProfile) -> RuleResult:
        cats = np.full(len(model.mesh.faces), int(Severity.NEUTRAL), dtype=np.int8)
        findings: list[Finding] = []
        n_bridge = n_fail = n_off = 0
        z_plate = float(model.mesh.bounds[0][2])
        for c in ceilings(model):
            if _sliver(model, c):
                continue
            lines = c.anchored if len(c.anchored) else None
            extra: dict = {}
            # a strip hanging off one straight wall (closed at its ends or not) is a lip: judged by its width
            gap = float(c.z - z_plate)
            off = gap <= OFF_PLATE_MM
            narrow = not off and (c.kind == "cantilever" or (c.kind == "bridge" and not c.corner and c.span
                                                             and c.reach < LIP_FRACTION * c.span))
            fix = lip_geometry(model, c) if narrow and c.reach >= LIP_MM else None
            # A strip held along its long edge that is not a plain lip off a plane wall (its wall is a freeform
            # skin, or it is closed at one end only) still hangs from that edge. It used to drop through to
            # "bridge" and be judged by its length: 18.7 mm, under the 20 mm limit, green (the second training
            # part, 14/12/2026: a 19 x 3.6 mm tab hanging off the skin). It is a cantilever by its reach.
            hangs = c.kind == "cantilever" or (narrow and fix is None and c.reach >= LIP_MM)
            if off:
                # a flat underside a layer or two above the plate: not a bridge to judge by its span, the part's
                # bottom is simply not flat there (Paul's filter housing, 10/12/2026: one module of the model sits
                # 0.2 to 0.5 mm higher than the rest, 2,200 mm² of wall bottoms)
                n_off += 1
                sev = Severity.FAIL
                title = f"Underside {gap:.1f} mm above the plate"
                detail = (f"{c.area:.0f} mm² of the part's bottom sits {gap:.1f} mm above the plate with nothing under "
                          "it: the bottom is not flat here, and its first layers would print in the air. Extend it "
                          "down to the plate (Scan and Fix), or sink the part into the plate in the slicer.")
                kind, value = "off the plate", gap
                group = "{n} undersides {lo:.1f} to {hi:.1f} mm above the plate"
                advice = ("{area:.0f} mm² of the part's bottom in {n} places sits just above the plate: the bottom is "
                          "not flat. Extend them down to the plate (Scan and Fix), or sink the part in the slicer.")
                if model.face_ids is not None:
                    extra["fix"] = {"center": np.asarray(c.centroid, dtype=float), "z": float(c.z), "floor": z_plate,
                                    "faces": [int(i) for i in np.unique(model.face_ids[c.tris])]}
            elif fix is not None:
                sev = Severity.FAIL
                extra["fix"] = fix
                reach = fix["width"]
                length = fix["t_hi"] - fix["t_lo"]
                ends = ("both ends" if fix["lo_anchored"] and fix["hi_anchored"] else
                        "one end" if fix["lo_anchored"] or fix["hi_anchored"] else "neither end")
                title = f"Lip {reach:.1f} mm, anchored along one edge"
                detail = (f"{c.area:.0f} mm² at Z {c.z:.1f}: a straight strip {reach:.1f} mm wide and {length:.0f} mm "
                          f"long, closed at {ends}, held along its inner edge by the wall under it. Its lines hang from "
                          "the wall, not between the ends, so it droops or falls. Chamfer it to 45° underneath (Scan "
                          "and fix), or support it.")
                kind, value = "lip", reach
                group = "{n} lips, {lo:.1f} to {hi:.1f} mm, anchored along one edge"
                advice = ("{area:.0f} mm² in {n} places hangs out from a wall, held along one edge. They droop or "
                          "fall. Chamfer them to 45° underneath (Scan and fix), or support them.")
                o, ax, out = (np.asarray(fix[k], dtype=float) for k in ("origin", "axis", "out"))
                tm = (fix["t_lo"] + fix["t_hi"]) / 2.0
                a = o + fix["s_in"] * out + tm * ax + np.array([0.0, 0.0, c.z])
                b = o + fix["s_out"] * out + tm * ax + np.array([0.0, 0.0, c.z])
                seg = np.array([[a, b]])
                lines = np.vstack([lines, seg]) if lines is not None else seg
            elif narrow and c.reach < LIP_MM:
                # a lip a line or two wide: the edge droops a little, it does not fall
                sev = Severity.WARN
                reach = c.reach
                title = f"Short lip {reach:.1f} mm"
                detail = f"{c.area:.0f} mm² hangs {reach:.1f} mm out, a line or two. The edge droops a little, nothing falls."
                kind, value = "short lip", reach
                group = "{n} short lips, {lo:.1f} to {hi:.1f} mm"
                advice = "{area:.0f} mm² in {n} places hangs a line or two out. The edges droop a little, nothing falls."
            elif c.kind == "bridge" and not hangs:
                strip = None if c.corner else _spans_of(model, c)
                if strip:
                    # a straight strip: one finding for each free span between its supports, and every one that is
                    # flagged (amber or red) with something to stand a corner on is a target for Scan and Fix
                    for sp in strip:
                        n_bridge += 1
                        sev, verdict = _band(sp["span"], profile)
                        ex: dict = {}
                        if sev > Severity.OK:
                            ex["fix" if sp["fix"] is not None else "where"] = sp["fix"] or {"center": sp["center"]}
                        if len(sp["tris"]):
                            cats[sp["tris"]] = np.maximum(cats[sp["tris"]], int(sev))
                        seg = np.array([[sp["a"], sp["b"]]])
                        findings.append(Finding(
                            sev, f"Bridge {sp['span']:.0f} mm, anchored both ends",
                            f"{sp['area']:.0f} mm² at Z {c.z:.1f}. {verdict}", centroid=sp["center"],
                            triangles=sp["tris"], lines=seg if len(strip) > 1 else np.vstack([lines, seg]),
                            area_mm2=sp["area"], kind="bridge", value=float(sp["span"]),
                            group="{n} bridges, {lo:.0f} to {hi:.0f} mm, anchored both ends",
                            advice=f"{{area:.0f}} mm² in {{n}} places. {verdict}", extra=ex))
                    continue
                n_bridge += 1
                span = c.span or 0.0
                sev, verdict = _band(span, profile)
                if sev > Severity.OK:
                    # not a wizard target (no one prism fits it), but a fix beside it must still find it flagged
                    extra["where"] = {"center": np.asarray(c.centroid, dtype=float)}
                if c.corner:
                    title = f"Corner bridge {span:.0f} mm"
                    detail = (f"{c.area:.0f} mm² at Z {c.z:.1f}, anchored on two edges that meet; its far point is "
                              f"{c.reach:.1f} mm out. {verdict}")
                    kind, value = "corner bridge", span
                    group = "{n} corner bridges, {lo:.0f} to {hi:.0f} mm"
                    advice = f"{{area:.0f}} mm² in {{n}} places, each anchored on two edges that meet. {verdict}"
                else:
                    title = f"Bridge {span:.0f} mm, anchored both ends"
                    detail = f"{c.area:.0f} mm² at Z {c.z:.1f}. {verdict}"
                    kind, value = "bridge", span
                    group = "{n} bridges, {lo:.0f} to {hi:.0f} mm, anchored both ends"
                    advice = f"{{area:.0f}} mm² in {{n}} places. {verdict}"
                # draw the span through the centroid along the bridging direction
                if c.axis is not None:
                    ax3 = np.array([c.axis[0], c.axis[1], 0.0])
                    seg = np.array([[c.centroid - ax3 * span / 2, c.centroid + ax3 * span / 2]])
                    lines = np.vstack([lines, seg]) if lines is not None else seg
            elif hangs:
                n_fail += 1
                sev = Severity.FAIL
                reach = c.reach                      # how far the ceiling hangs out from its anchored edge
                title = f"Cantilever {reach:.0f} mm, anchored one side only"
                detail = (f"{c.area:.0f} mm² hangs {reach:.0f} mm out with nothing under the far end. It will fall. "
                          f"Anchor the far end, chamfer it to 45°, or support it.")
                shelf = shelf_geometry(model, c) if c.reach >= LIP_MM else None
                if shelf is None and c.reach >= LIP_MM:
                    # not one flat face on one straight edge (several faces, a freeform one, rounded edges): no
                    # wedge or join can be built, but a support block can stand under any flat underside
                    hang = hang_geometry(model, c)
                    if hang is not None:
                        extra["fix"] = hang
                        detail = (f"{c.area:.0f} mm² hangs {reach:.0f} mm out with nothing under the far end. It will "
                                  "fall. Stand a custom support under it (Scan and Fix), anchor the far end, or "
                                  "let the slicer support it.")
                if shelf is not None:
                    extra["fix"] = shelf
                    wedge = shelf["wedge"] and not (shelf["window"] and (shelf["below"] or shelf["plate"] is not None))
                    how = ("Put a 45° wedge under it" if wedge else "Join it to the feature below" if shelf["below"]
                           else "Stand a custom support under it")
                    if wedge and shelf["below"]:
                        how += (f", or join it to {'its twin' if shelf['below']['twin'] else 'the feature'} "
                                f"{shelf['below']['gap']:.1f} mm below")
                    detail = (f"{c.area:.0f} mm² hangs {reach:.0f} mm out with nothing under the far end. It will fall. "
                              f"{how} (Scan and Fix), anchor the far end, or support it.")
                kind, value = "cantilever", reach
                group = "{n} cantilevers, {lo:.0f} to {hi:.0f} mm, anchored one side only"
                advice = ("{area:.0f} mm² in {n} places hangs out with nothing under the far end. They will fall. "
                          "Anchor the far ends, chamfer them to 45°, or support them.")
            else:
                n_fail += 1
                sev = Severity.FAIL
                title = "Unsupported ceiling"
                detail = f"{c.area:.0f} mm² at Z {c.z:.1f} with nothing under any edge. It needs support."
                hang = hang_geometry(model, c) if c.area >= ISLAND_MM2 else None
                if hang is not None:
                    extra["fix"] = hang
                    detail = (f"{c.area:.0f} mm² at Z {c.z:.1f} with nothing under any edge. Stand a custom support "
                              "under it (Scan and Fix), or let the slicer support it.")
                kind, value = "unsupported ceiling", c.area
                group = "{n} unsupported ceilings, {lo:.0f} to {hi:.0f} mm²"
                advice = "{area:.0f} mm² in {n} places with nothing under any edge. They need support."
            if sev > Severity.OK and "fix" not in extra and "where" not in extra:
                # nothing Scan and Fix can do here, but a fix beside it, or one that did not take, must still find
                # it flagged (a support that held only part of a face read as "Clears this", 14/12/2026)
                extra["where"] = {"center": np.asarray(c.centroid, dtype=float)}
            cats[c.tris] = int(sev)
            findings.append(Finding(sev, title, detail, centroid=c.centroid, triangles=c.tris, lines=lines, area_mm2=c.area,
                                    kind=kind, value=float(value), group=group, advice=advice, extra=extra))

        # an underside with a top a layer under it (a support modelled as its own body, check 08) rests on that
        held = held_undersides(model)
        for h in held:
            cats[h.tris] = int(Severity.OK)
            findings.append(Finding(
                Severity.OK, f"Underside resting on a support, {h.gap:.1f} mm under it",
                f"{h.area:.0f} mm² at Z {h.z:.1f} has a top {h.gap:.1f} mm straight under it: a support body, or the "
                "part itself a layer away. It prints resting on that and breaks away from it.",
                centroid=h.centroid, triangles=h.tris, area_mm2=h.area, kind="held underside", value=float(h.gap),
                group="{n} undersides resting on supports, {lo:.1f} to {hi:.1f} mm under them",
                advice="{area:.0f} mm² in {n} places has a top a layer straight under it: support bodies, or the part "
                       "itself a layer away. They print resting on those and break away from them."))
        worst = worst_of(cats)
        if not findings:
            summary = "No flat undersides above the plate. Nothing to bridge."
        else:
            n_lip = sum(1 for f in findings if f.kind == "short lip")
            n_lips = sum(1 for f in findings if f.kind == "lip")
            summary = (f"{n_bridge} bridge(s), {n_fail} unanchored ceiling(s)"
                       + (f", {n_off} underside(s) just above the plate" if n_off else "")
                       + (f", {n_lips} lip(s)" if n_lips else "")
                       + (f", {n_lip} short lip(s)" if n_lip else "")
                       + (f", {len(held)} resting on a support" if held else "")
                       + (f". Clean to {profile.bridge_ok_mm:.0f} mm, rough to {profile.bridge_limit_mm:.0f} mm."
                          if profile.bridge_limit_mm > profile.bridge_ok_mm else
                          f". A bridge is clean to {profile.bridge_ok_mm:.0f} mm and fails beyond."))
        return RuleResult(rule_id=self.id, summary=summary, categories=cats, findings=findings, worst=worst)


def _band(span: float, profile: PrinterProfile) -> tuple[Severity, str]:
    """A bridge's verdict from its span (a twentieth of a millimetre of slack: a flat cut to exactly 20 mm
    measures 20.00001 off the mesh)."""
    if span <= profile.bridge_ok_mm + SPAN_SLACK_MM:
        return Severity.OK, "Bridges cleanly."
    if span <= profile.bridge_limit_mm + SPAN_SLACK_MM:
        return Severity.WARN, ("Long for a bridge: expect sag. Put a corner under each end to shorten it (Scan and "
                               "Fix), add a rib, or turn it the short way.")
    return Severity.FAIL, (f"Too long to bridge (over {profile.bridge_limit_mm:.0f} mm): it will sag or fall. Put a "
                           "corner under each end, 45° where there is room (Scan and Fix), add a rib, support it, or "
                           "re-orient.")


def _spans_of(model: LoadedModel, c) -> list[dict] | None:
    """bridge_spans, worked out once per model and ceiling: check 08 runs this rule too, and the wizard runs it
    again after every fix it tries."""
    from layerwise.rules.geometry import cached
    store = cached(model, "bridge_spans", dict)
    key = id(c)
    if key not in store:
        store[key] = bridge_spans(model, c)
    return store[key]


def bridge_spans(model: LoadedModel, c) -> list[dict] | None:
    """The free spans of the straight strips a ceiling is made of, one dict each, or None when it has none (a wide
    plate, a notched shape: one prism will not fit those and they stay one finding with no fix).

    Paul, 10/12/2026, on the filter housing (window openings 24 to 175 mm wide through its 2.5 mm walls): every
    bridge that is too long should be offered corners, a gusset under each end. Four things about real ceilings,
    all from that part:

    - A ceiling is the underside of walls, so it is made of strips: a stretch with a free edge down each side. Two
      walls that cross share one T-shaped underside; each arm is a strip of its own, found from its own pair of
      edges, along the ceiling's axis or square to it.
    - A strip is often held part-way along: a wall crosses under it, or one of its long edges runs along a thicker
      stretch of wall. Its lines bridge from support to support, so each free stretch between two supports is its
      own bridge with its own span (a 175 mm strip over a crossing wall is a 111 mm bridge and a 62 mm one, and a
      76 mm window top whose last 28 mm sits along a wall is a 48 mm bridge).
    - An end is an upright wall, or a rounded corner that runs down into one. The corner need not be a cylinder:
      the housing's slots end in a spline corner 1.3 mm wide and 2 mm tall, which the translator wrote as a
      general surface. Any surface that starts level with the ceiling, faces down or sideways all the way, runs
      straight across the wall and lands on an upright face will do; the wall's face is then that corner's width
      back from the end of the flat.
    - An end can be several faces side by side (a fillet over part of the width, a plain wall over the rest), or
      no wall at all: where an arm of a T runs into the other arm it hangs from that arm, and is listed with no fix.

    Each span: span (the flat, support to support), tris (its triangles), area, center, a / b (the ends of the
    span line), fix (what Scan and Fix needs, or None when an end is not something a corner can stand on).
    """
    if c.axis is None or c.anchored_nbr is None or len(c.anchored) == 0 or len(c.free) == 0:
        return None
    mesh = model.mesh
    V, F = mesh.vertices, mesh.faces
    pts = V[np.unique(F[c.tris])][:, :2]
    ctr = pts.mean(axis=0)
    main = _strip_axis(c)
    origin = np.array([ctr[0], ctr[1], 0.0])
    tri2 = V[F[c.tris]][:, :, :2] - ctr                                # (m, 3, 2) the ceiling's triangles in plan

    def inside(p: np.ndarray) -> bool:
        a, b, cc = tri2[:, 0], tri2[:, 1], tri2[:, 2]
        d1 = (p[0] - b[:, 0]) * (a[:, 1] - b[:, 1]) - (a[:, 0] - b[:, 0]) * (p[1] - b[:, 1])
        d2 = (p[0] - cc[:, 0]) * (b[:, 1] - cc[:, 1]) - (b[:, 0] - cc[:, 0]) * (p[1] - cc[:, 1])
        d3 = (p[0] - a[:, 0]) * (cc[:, 1] - a[:, 1]) - (cc[:, 0] - a[:, 0]) * (p[1] - a[:, 1])
        neg = (d1 < -1e-9) | (d2 < -1e-9) | (d3 < -1e-9)
        pos = (d1 > 1e-9) | (d2 > 1e-9) | (d3 > 1e-9)
        return bool((~(neg & pos)).any())

    spans: list[dict] = []
    def split(segs, axis, across):
        """Each boundary segment in a frame: its two ends along the strip, its place across it, its length, and
        whether it runs along the strip or square to it."""
        d = segs[:, 1, :2] - segs[:, 0, :2]
        n = np.linalg.norm(d, axis=1)
        ok = n > 1e-6
        st = (segs[:, :, :2] - ctr) @ axis
        sw = (segs[:, :, :2] - ctr) @ across
        run = ok & (np.abs(d @ axis) > ALONG_COS * np.maximum(n, 1e-12))
        sq = ok & (np.abs(d @ across) > ALONG_COS * np.maximum(n, 1e-12))
        return st, sw, n, run, sq

    for way in (main, np.array([-main[1], main[0]])):
        axis, across = way, np.array([-way[1], way[0]])
        f_t, f_w, f_n, f_run, f_sq = split(c.free, axis, across)
        # the free edges that run this way, gathered into lines by where they sit across
        lines_w: list[tuple[float, np.ndarray]] = []
        group: list[int] = []
        order = [i for i in np.argsort(f_w.mean(axis=1)) if f_run[i] and f_n[i] > 0.5]
        for i in order + [None]:
            if i is not None and (not group or f_w[i].mean() - f_w[group[-1]].mean() <= 0.15):
                group.append(int(i))
                continue
            if group and f_n[group].sum() >= 5.0:
                lines_w.append((float(np.average(f_w[group].mean(axis=1), weights=f_n[group])), np.array(group)))
            group = [] if i is None else [int(i)]
        pairs = list(zip(lines_w[:-1], lines_w[1:]))
        for (_, g_lo), (_, g_hi) in pairs:
            # The strip's own frame, exact. A corner's side faces are flush with the wall's two faces, and flush
            # means the same plane to the kernel's tolerance: a direction averaged off the ceiling's edges, or a
            # position averaged off mesh points in a frame a hair askew, puts them a twentieth of a micron to a
            # few hundredths of a millimetre apart, and the kernel then leaves spikes of the old ceiling in the
            # solid (the housing, 10/12/2026: two arms of an L fixed one after the other came out with a face the
            # mesher would not touch). So the frame is read off the wall's own B-rep planes: their normal is the
            # direction across, their own points give where they stand.
            own = c.free[np.concatenate([g_lo, g_hi])]
            od = own[:, 1, :2] - own[:, 0, :2]
            od = (od * np.sign(od @ way)[:, None]).sum(axis=0)
            axis = od / np.linalg.norm(od)
            across = np.array([-axis[1], axis[0]])
            planes = [_side_plane(model, c.free_nbr[g], np.linalg.norm(c.free[g][:, 1, :2] - c.free[g][:, 0, :2], axis=1))
                      for g in (g_lo, g_hi)]
            exact = next((pl for pl in planes if pl is not None), None)
            if exact is not None:
                across = exact[0] * np.sign(float(exact[0] @ across))
                axis = np.array([across[1], -across[0]])
            axis3 = np.array([axis[0], axis[1], 0.0])
            across3 = np.array([across[0], across[1], 0.0])
            f_t, f_w, f_n, f_run, f_sq = split(c.free, axis, across)
            a_t, a_w, a_n, a_run, a_sq = split(c.anchored, axis, across)
            sides = []
            for g, pl in zip((g_lo, g_hi), planes):
                if pl is not None and abs(float(pl[0] @ axis)) < 1e-6:        # this wall is parallel to the frame
                    sides.append(float(np.sign(float(pl[0] @ across)) * pl[1] - ctr @ across))
                else:
                    sides.append(float(np.average(f_w[g].mean(axis=1), weights=f_n[g])))
            w_lo, w_hi = sides
            if w_hi < w_lo:
                w_lo, w_hi, g_lo, g_hi = w_hi, w_lo, g_hi, g_lo
            width = w_hi - w_lo
            if width < 0.8:
                continue
            e_lo, e_hi = f_t[g_lo], f_t[g_hi]
            t_min, t_max = float(min(e_lo.min(), e_hi.min())), float(max(e_lo.max(), e_hi.max()))
            lap = min(e_lo.max(), e_hi.max()) - max(e_lo.min(), e_hi.min())
            w_mid = (w_lo + w_hi) / 2.0
            if lap < 2.0 or t_max - t_min <= 1.5 * width:
                continue                                   # the two edges do not face each other: not a strip

            def covered(e: np.ndarray, u: float, v: float) -> float:
                return float(np.clip(np.minimum(e.max(axis=1), v) - np.maximum(e.min(axis=1), u), 0.0, None).sum())

            mine = (a_w.mean(axis=1) >= w_lo - 0.15) & (a_w.mean(axis=1) <= w_hi + 0.15) & \
                   (a_t.mean(axis=1) >= t_min - 1.5) & (a_t.mean(axis=1) <= t_max + 1.5)
            # the stretches held along a long edge (or along a wall that takes part of the width), merged
            held: list[list[float]] = []
            for lo, hi in sorted((float(min(p)), float(max(p))) for p in a_t[mine & a_run & (a_n > 0.05)]):
                if held and lo <= held[-1][1] + 0.1:
                    held[-1][1] = max(held[-1][1], hi)
                else:
                    held.append([lo, hi])
            # the places a wall stands under the strip: square segments at one position, covering enough of the width
            walls: list[tuple[float, np.ndarray]] = []
            mid_t = a_t.mean(axis=1)
            group = []
            order = [i for i in np.argsort(mid_t) if mine[i] and a_sq[i]]
            for i in order + [None]:
                if i is not None and (not group or mid_t[i] - mid_t[group[-1]] <= 0.15):
                    group.append(int(i))
                    continue
                if group and a_n[group].sum() >= max(0.3 * width, 0.8):
                    walls.append((float(np.average(mid_t[group], weights=a_n[group])), np.array(group)))
                group = [] if i is None else [int(i)]
            marks = {round(p, 3) for p, _ in walls} | {round(v, 3) for h in held for v in h}
            # an end with no wall and no free edge across it runs into another arm of the ceiling: it hangs there
            for end, step in ((t_min, -1.0), (t_max, 1.0)):
                if any(abs(m - end) <= 1.5 for m in marks):       # (an edge can stop a little short of its wall)
                    continue
                tip = f_sq & (np.abs(f_t.mean(axis=1) - end) <= 0.3) & (f_w.mean(axis=1) > w_lo - 0.15) & \
                      (f_w.mean(axis=1) < w_hi + 0.15)
                if not tip.any() and inside(axis * (end + step * 0.3) + across * w_mid):
                    marks.add(round(end, 3))
            marks = sorted(marks)

            def end_at(p: float, into: float):
                for at, idx in walls:
                    if abs(at - p) <= 0.15:
                        return _bridge_end(model, c.anchored_nbr[idx], a_w[idx].min(axis=1), a_w[idx].max(axis=1),
                                           axis3, across3, float(c.z), origin + at * axis3, into)
                return None

            for u, v in zip(marks[:-1], marks[1:]):
                mid = (u + v) / 2.0
                if v - u < 0.5 or any(lo - 1e-6 <= mid <= hi + 1e-6 for lo, hi in held):
                    continue                               # no length, or held along its edge all the way
                if covered(e_lo, u, v) < 0.9 * (v - u) or covered(e_hi, u, v) < 0.9 * (v - u):
                    continue                               # not its full width with both edges free: no one prism fits
                lo_end, hi_end = end_at(u, -1.0), end_at(v, 1.0)
                fix = None
                if lo_end is not None and hi_end is not None:
                    (r_lo, rz_lo, drop_lo, share_lo), (r_hi, rz_hi, drop_hi, share_hi) = lo_end, hi_end
                    fix = {"origin": origin, "axis": axis3, "across": across3,
                           "t_lo": u - r_lo, "t_hi": v + r_hi, "f_lo": u, "f_hi": v, "r_lo": r_lo, "r_hi": r_hi,
                           "rz_lo": rz_lo, "rz_hi": rz_hi, "w_lo": w_lo, "w_hi": w_hi,
                           "wall_lo": share_lo, "wall_hi": share_hi, "z": float(c.z), "floor": float(mesh.bounds[0][2]),
                           "span": float(v + r_hi - u + r_lo), "width": float(width),
                           "drop_lo": drop_lo, "drop_hi": drop_hi}
                a3 = origin + u * axis3 + w_mid * across3 + np.array([0.0, 0.0, c.z])
                b3 = origin + v * axis3 + w_mid * across3 + np.array([0.0, 0.0, c.z])
                spans.append({"span": float(v - u), "fix": fix, "a": a3, "b": b3, "area": float((v - u) * width),
                              "center": (a3 + b3) / 2.0,
                              "box": (axis, across, u, v, w_lo, w_hi)})
    if not spans:
        return None
    # each triangle goes to the span whose rectangle its centre is in, else to the nearest one
    centres = mesh.triangles_center[c.tris][:, :2] - ctr

    def gap(sp: dict, p: np.ndarray) -> float:
        axis, across, u, v, w_lo, w_hi = sp["box"]
        t, w = float(p @ axis), float(p @ across)
        return max(u - t, t - v, 0.0) + max(w_lo - w, w - w_hi, 0.0)

    owner = np.array([min(range(len(spans)), key=lambda k: gap(spans[k], p)) for p in centres], dtype=int)
    for k, sp in enumerate(spans):
        sp["tris"] = c.tris[owner == k]
        if len(spans) == 1:
            sp["area"] = float(c.area)
        if sp["fix"] is not None:
            sp["fix"]["center"] = sp["center"]
        del sp["box"]
    return spans


def _side_plane(model: LoadedModel, nbr: np.ndarray, lengths: np.ndarray):
    """The wall face that runs along one edge of a strip, as the kernel has it: (its unit normal in plan, where it
    stands along that normal), or None when the edge is not on one upright plane (a mesh model, a curved wall)."""
    if model.face_ids is None or len(nbr) == 0:
        return None
    ids = model.face_ids[nbr]
    best = max(np.unique(ids), key=lambda f: float(lengths[ids == f].sum()))
    info = model.faces.get(int(best))
    if info is None or info.surface != "plane" or info.normal is None:
        return None
    normal = np.asarray(info.normal, dtype=float)
    if abs(float(normal[2])) > 1e-6:
        return None
    n2 = normal[:2] / np.linalg.norm(normal[:2])
    V, F = model.mesh.vertices, model.mesh.faces
    P = V[np.unique(F[face_tables(model).tris(int(best))])][:, :2]
    return n2, float(np.median(P @ n2))


def _strip_axis(c) -> np.ndarray:
    """The way the ceiling's strips run: the direction most of its free edge runs in. (The ceiling's own axis
    comes from the scatter of a few vertices: half a degree off on a plain strip, enough to read a 2.5 mm strip as
    2.9 wide, and ten degrees off on a T.) Falls back to that axis when there are no free edges to go by."""
    axis = np.asarray(c.axis, dtype=float)[:2]
    axis = axis / max(float(np.linalg.norm(axis)), 1e-12)
    if len(c.free) == 0:
        return axis
    d = c.free[:, 1, :2] - c.free[:, 0, :2]
    n = np.linalg.norm(d, axis=1)
    keep = n > 1.0
    if not keep.any():
        return axis
    d, n = d[keep] / n[keep, None], n[keep]
    best, best_len = axis, 0.0
    for seed in d[np.argsort(-n)][:8]:                       # the longest few edges as candidate directions
        par = np.abs(d @ seed) > ALONG_COS
        total = float(n[par].sum())
        if total > best_len * 1.001:
            true = (d[par] * np.sign(d[par] @ seed)[:, None] * n[par, None]).sum(axis=0)
            best, best_len = true / np.linalg.norm(true), total
    return best if float(best @ axis) >= 0 else -best


def _bridge_end(model: LoadedModel, nbr: np.ndarray, w0: np.ndarray, w1: np.ndarray, axis: np.ndarray,
                across: np.ndarray, z: float, at: np.ndarray, into: float):
    """What stands under one end of a span: (how far back the wall's face is from the end of the flat, how far down
    the corner in front of it reaches, how far the wall runs down from the ceiling, the stretch of the width that
    wall covers), or None when any of it is neither an upright wall nor a corner that runs down into one."""
    mesh = model.mesh
    V, F = mesh.vertices, mesh.faces
    ids = model.face_ids[nbr] if model.face_ids is not None else np.zeros(len(nbr), dtype=int)
    parts = []
    for f in np.unique(ids):
        sel = ids == f
        share = (float(w0[sel].min()), float(w1[sel].max()))
        nz = mesh.face_normals[nbr[sel]][:, 2]
        if np.abs(nz).max() <= 0.1:
            wall = _whole_faces(model, nbr[sel])
            parts.append((0.0, 0.0, float(z - V[F[wall]][:, :, 2].min()), share))
            continue
        if model.face_ids is None or nz.max() > -0.5:
            return None
        corner = _corner(model, int(f), axis, across, z, at, into)
        if corner is None:
            return None
        parts.append((*corner, share))
    back = max(p[0] for p in parts)
    deep = [p for p in parts if p[0] >= back - 0.05]           # the faces whose wall is the one furthest back
    return (back, max(p[1] for p in deep), min(p[2] for p in parts),
            (min(p[3][0] for p in deep), max(p[3][1] for p in deep)))


def _corner(model: LoadedModel, f: int, axis: np.ndarray, across: np.ndarray, z: float, at: np.ndarray, into: float):
    """A rounded corner between a ceiling and the wall under its end, whatever surface it is written as: (how far
    back from the end of the flat, `at`, it reaches the wall, its height, how far the wall it lands on runs down
    from the ceiling), or None. The flat can end a little way into the corner (its first half millimetre is as
    good as level), so the distance is measured from `at`, not taken as the corner's own width."""
    mesh = model.mesh
    V, F = mesh.vertices, mesh.faces
    tables = face_tables(model)
    tris = tables.tris(f)
    P = V[np.unique(F[tris])]
    if abs(float(P[:, 2].max()) - z) > 0.05:
        return None
    r_z = float(z - P[:, 2].min())
    r_t = float(((P - at) @ axis * into).max())
    if not (0.2 < r_z <= 30.0 and 0.2 < r_t <= 30.0) or float(np.ptp(P @ axis)) > 30.0:
        return None
    normals = mesh.face_normals[tris]
    if normals[:, 2].max() > 0.05 or np.abs(normals @ across).max() > 0.1:
        return None                                       # it turns upward, or it is not straight across the wall
    other = tables.touching(f)
    nb = mesh.face_normals[other]
    jamb = other[(np.abs(nb[:, 2]) <= 0.1) & (np.abs(nb @ axis) > 0.9)]
    if len(jamb) == 0:
        return None                                       # nothing upright under it to stand a corner on
    wall = _whole_faces(model, jamb)
    return r_t, r_z, float(z - V[F[wall]][:, :, 2].min())


def lip_geometry(model: LoadedModel, c) -> dict | None:
    """What Scan and fix needs to chamfer under a lip, or None when the strip is not a straight lip off a plane wall.

    The strip's long axis comes from its points; the anchored boundary segments that run along it are the inner
    edge (the wall), the free ones that run along it the outer edge. Both must be straight (every segment on one
    line) and cover most of the length. The wall under the inner edge must be vertical, and how far it runs down
    is read off its own B-rep face, so the fix knows how tall a chamfer it can build.
    """
    mesh = model.mesh
    V, F = mesh.vertices, mesh.faces
    pts3 = V[np.unique(F[c.tris])]
    pts = pts3[:, :2]
    ctr = pts.mean(axis=0)
    _, sv, vt = np.linalg.svd(pts - ctr, full_matrices=False)
    if sv[1] < 1e-6:
        return None
    axis, out = vt[0], vt[1]
    t_all = (pts - ctr) @ axis
    t_lo, t_hi = float(t_all.min()), float(t_all.max())
    length = t_hi - t_lo

    def split(segs):
        d = segs[:, 1, :2] - segs[:, 0, :2]
        n = np.linalg.norm(d, axis=1)
        keep = n > 1e-6
        along = np.zeros(len(segs), dtype=bool)
        along[keep] = np.abs(d[keep] @ axis) / n[keep] > ALONG_COS
        return along, n

    a_along, a_len = split(c.anchored)
    f_along, f_len = split(c.free) if len(c.free) else (np.zeros(0, dtype=bool), np.zeros(0))
    if a_along.sum() == 0 or f_along.sum() == 0:
        return None
    if a_len[a_along].sum() < 0.8 * length or f_len[f_along].sum() < 0.8 * length:
        return None
    inner, outer = c.anchored[a_along], c.free[f_along]
    s_inner = ((inner.mean(axis=1)[:, :2] - ctr) @ out)
    s_outer = ((outer.mean(axis=1)[:, :2] - ctr) @ out)
    s_in = float(np.average(s_inner, weights=a_len[a_along]))
    s_out = float(np.average(s_outer, weights=f_len[f_along]))
    if s_out < s_in:
        out, s_in, s_out, s_inner, s_outer = -out, -s_in, -s_out, -s_inner, -s_outer
    if np.abs(s_inner - s_in).max() > 0.1 or np.abs(s_outer - s_out).max() > 0.1:
        return None                                   # a curved or stepped edge: not a straight lip
    width = s_out - s_in
    if width < 0.5 or width >= LIP_FRACTION * length:
        return None                                   # a shelf, not a lip: its reach is the story, not its edge
    # the wall under the inner edge: vertical, and how far down it runs
    nbr = c.anchored_nbr[a_along] if c.anchored_nbr is not None else None
    if nbr is None or len(nbr) == 0:
        return None
    if np.abs(mesh.face_normals[nbr][:, 2]).max() > 0.1:
        return None
    wall_tris = _whole_faces(model, nbr)
    wall_zmin = float(V[F[wall_tris]][:, :, 2].min())
    # the lip's outer face: how far up it goes
    fnbr = c.free_nbr[f_along] if c.free_nbr is not None else None
    if fnbr is None or len(fnbr) == 0:
        return None
    outer_tris = _whole_faces(model, fnbr)
    z_top = float(V[F[outer_tris]][:, :, 2].max())
    # the ends: an anchored segment that does not run along the lip, near each end
    ends_t = ((c.anchored[~a_along].mean(axis=1)[:, :2] - ctr) @ axis) if (~a_along).any() else np.zeros(0)
    lo_anchored = bool((np.abs(ends_t - t_lo) < 0.5).any())
    hi_anchored = bool((np.abs(ends_t - t_hi) < 0.5).any())
    return {"center": np.asarray(c.centroid, dtype=float), "origin": np.array([ctr[0], ctr[1], 0.0]),
            "axis": np.array([axis[0], axis[1], 0.0]), "out": np.array([out[0], out[1], 0.0]),
            "s_in": s_in, "s_out": s_out, "t_lo": t_lo, "t_hi": t_hi,
            "lo_anchored": lo_anchored, "hi_anchored": hi_anchored,
            "z": float(c.z), "z_top": z_top, "width": float(width), "wall_drop": float(c.z - wall_zmin)}


def shelf_geometry(model: LoadedModel, c) -> dict | None:
    """What Scan and Fix needs to put a wedge under a cantilever, or None when it is not one flat face hanging from
    one straight edge.

    The face must be a single plane of the solid (so its true outline, holes and rounded corners included, can be
    carried down by the kernel). The edge it hangs from is the longest run of anchored boundary on one straight
    line; short anchors elsewhere (a rib end under the face) are ignored. Everything is in the edge's own frame:
    origin (a point on that line, on the plate), axis (unit, along it), out (unit, from the wall outward), width
    (how far the face reaches out from the line), t_lo / t_hi (the ends of the anchored run), f_lo / f_hi (the
    face's own extent along the axis, wider than the run when the face flares), z (the underside), face (its
    B-rep index), alts (the same frame for up to two more anchored runs, for the fix to fall back on: the flat
    under a round boss is held along the boss and along the wall). What stands under the edge, how far down and how steeply, is not read here: the wall can be any
    surface (the trim's are freeform skins leaning 20 to 55 degrees), and the fix measures it with rays.

    Since 0.6.13 (Paul, 11/12/2026, on the same trim: "it could have been joined together instead"): `below`,
    what lies straight under the face (see _below), for the join; `wedge`, False when no anchored edge is long
    enough to stand a wedge on and the frame is only there for the join and the camera (a rib's end, held across
    its 1.4 mm thickness and hanging 19 mm); `window`, whether the face has an opening through it (a wedge is
    refused under one, so where there is something to join it to the join is the only option offered); and the
    face need not be written as a plane, only be flat: the trim's end tabs are flat faces the translator wrote as
    general surfaces."""
    if model.face_ids is None or c.anchored_nbr is None or len(c.anchored) == 0:
        return None
    fids = np.unique(model.face_ids[c.tris])
    if len(fids) != 1:
        return None
    info = model.faces.get(int(fids[0]))
    if info is None:
        return None
    if info.surface != "plane" and len(face_tables(model).tris(int(fids[0]))) != len(c.tris):
        return None                                           # only part of a curved face is level: not one flat face
    mesh = model.mesh
    pts = mesh.vertices[np.unique(mesh.faces[c.tris])][:, :2]
    ctr = pts.mean(axis=0)
    d = c.anchored[:, 1, :2] - c.anchored[:, 0, :2]
    n = np.linalg.norm(d, axis=1)
    keep = n > 1e-6
    if not keep.any():
        return None
    d, n, segs = d[keep] / n[keep, None], n[keep], c.anchored[keep]
    lines: dict[tuple, tuple] = {}                          # every straight run of anchored edge, by its members
    for seed in d[np.argsort(-n)][:6]:                       # the longest few anchored edges as candidate directions
        par = np.abs(d @ seed) > ALONG_COS
        true = (d[par] * np.sign(d[par] @ seed)[:, None] * n[par, None]).sum(axis=0)
        axis = true / np.linalg.norm(true)
        across = np.array([-axis[1], axis[0]])
        w = (segs[par].mean(axis=1)[:, :2] - ctr) @ across
        order = np.argsort(w)
        group: list[int] = []
        for i in list(order) + [None]:                       # the parallel edges, gathered into lines by where they sit
            if i is not None and (not group or w[i] - w[group[-1]] <= 0.15):
                group.append(int(i))
                continue
            total = float(n[par][group].sum()) if group else 0.0
            if total >= WEAK_ROOT_MM:
                idx = np.flatnonzero(par)[group]
                lines.setdefault(tuple(idx.tolist()),
                                 (total, axis, across, float(np.average(w[group], weights=n[par][group])), idx))
            group = [] if i is None else [int(i)]
    frames = []
    for total, axis, across, w_line, idx in sorted(lines.values(), key=lambda ln: -ln[0])[:4]:
        s = (pts - ctr) @ across - w_line
        if s.mean() < 0:
            across, s, w_line = -across, -s, -w_line
            axis = -axis
        width = float(s.max())
        if width < LIP_MM or float(s.min()) < -0.5:
            continue                                          # the face runs on behind this edge: it does not hang from it
        if len(frames) == 3:
            break
        origin2 = ctr + across * w_line
        t_root = (segs[idx][:, :, :2] - origin2) @ axis
        t_face = (pts - origin2) @ axis
        frames.append({"origin": np.array([origin2[0], origin2[1], 0.0]),
                       "axis": np.array([axis[0], axis[1], 0.0]), "out": np.array([across[0], across[1], 0.0]),
                       "width": width, "t_lo": float(t_root.min()), "t_hi": float(t_root.max()),
                       "f_lo": float(t_face.min()), "f_hi": float(t_face.max()), "wedge": total >= ROOT_MM})
    frames.sort(key=lambda fr: not fr["wedge"])               # the edges a wedge can stand on first, longest first
    below = _below(model, c)
    plate = None if below else _over_plate(model, c)
    if not frames or not (frames[0]["wedge"] or below or plate is not None):
        return None                 # nothing straight to hang a wedge from, nothing to join to or stand a support on
    # an opening through the face (a clip frame's window): one hole fewer in V - E + F for each
    tri = mesh.faces[c.tris]
    edges = np.sort(np.vstack([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]), axis=1)
    window = len(np.unique(tri)) - len(np.unique(edges, axis=0)) + len(tri) < 1
    return {"center": np.asarray(c.centroid, dtype=float), **frames[0], "z": float(c.z), "face": int(fids[0]),
            "alts": frames[1:], "below": below, "plate": plate, "window": bool(window)}


def hang_geometry(model: LoadedModel, c) -> dict | None:
    """What Scan and Fix needs to stand a custom support under ANY flat hanging underside (0.6.18), or None when
    nothing stands under it for a block to stand on and it is not clear down to the plate either.

    shelf_geometry wants one flat face of the solid hanging from one straight edge, because the wedge and the
    join are built from that face and that edge by the kernel. A support block is built from the triangles
    (fix/supports.py) and needs neither: the underside can be several faces, a face the translator wrote as a
    general surface, one with a fillet all round it, or an island with no edge to hang from at all. The frame
    (origin, axis, out, width, t_lo .. f_hi) is here for the camera only: the long direction of the region, and
    across it from the side it is held on."""
    if model.face_ids is None:
        return None                                            # Scan and Fix works on STEP models only
    below = _below(model, c)
    plate = None if below else _over_plate(model, c)
    if not below and plate is None:
        return None
    mesh = model.mesh
    pts = mesh.vertices[np.unique(mesh.faces[c.tris])][:, :2]
    ctr = pts.mean(axis=0)
    _, _, vt = np.linalg.svd(pts - ctr, full_matrices=False)
    axis, across = vt[0], vt[1]
    if len(c.anchored):
        mids = c.anchored.mean(axis=1)[:, :2]
        if float(((mids - ctr) @ across).mean()) > 0:
            across = -across                                   # out: away from the side it is held on
    s = (pts - ctr) @ across
    tt = (pts - ctr) @ axis
    origin2 = ctr + across * float(s.min())
    return {"center": np.asarray(c.centroid, dtype=float), "origin": np.array([origin2[0], origin2[1], 0.0]),
            "axis": np.array([axis[0], axis[1], 0.0]), "out": np.array([across[0], across[1], 0.0]),
            "width": float(s.max() - s.min()), "t_lo": float(tt.min()), "t_hi": float(tt.max()),
            "f_lo": float(tt.min()), "f_hi": float(tt.max()), "z": float(c.z), "face": -1, "alts": [],
            "below": below, "plate": plate, "window": False, "wedge": False, "generic": True,
            "tris": np.asarray(c.tris, dtype=np.int64)}


def _over_plate(model: LoadedModel, c) -> float | None:
    """How far above the build plate a flat face is when none of the part lies under any of it, else None: a
    custom support can then stand on the plate under it (0.6.15, Paul, 14/12/2026: "add the support from the
    build plate option too")."""
    mesh = model.mesh
    P = mesh.vertices[mesh.faces[c.tris]]
    C = P.mean(axis=1)
    pts = np.vstack([C] + [C + 0.9 * (P[:, k] - C) for k in range(3)])
    pts[:, 2] -= 0.02
    if np.asarray(mesh.ray.intersects_any(pts, np.tile([0.0, 0.0, -1.0], (len(pts), 1))), dtype=bool).any():
        return None
    return float(c.z - mesh.bounds[0][2])


def _below(model: LoadedModel, c) -> dict | None:
    """What lies straight under a flat face, for the join: {"gap": how far down the nearest of it is, "gap_max":
    the furthest, "twin": whether it is the face's own mirror image}, or None when any of the face has nothing
    under it or lands on something that is not a top (a slope, a wall's side). A part with symmetry has a lot of
    these: the trim is mirrored top to bottom, so nearly every tab hanging from its skin has its twin standing 2
    to 21 mm under it. A twin is one level face of the solid, parallel to this one and within a quarter of its
    area: the top of the mirrored tab, and not the floor of the part, which is under everything."""
    mesh = model.mesh
    P = mesh.vertices[mesh.faces[c.tris]]
    C = P.mean(axis=1)
    pts = np.vstack([C] + [C + 0.9 * (P[:, k] - C) for k in range(3)])
    pts[:, 2] -= 0.02                    # each from its own height: a moulded tab's underside is a degree off level
    down = np.tile([0.0, 0.0, -1.0], (len(pts), 1))
    loc, ray, tri = mesh.ray.intersects_location(pts, down, multiple_hits=False)
    if len(np.unique(ray)) < len(pts):
        return None
    if float((mesh.face_normals[tri][:, 2] > 0.5).mean()) < 0.97:
        return None
    gap = pts[ray][:, 2] - loc[:, 2] + 0.02
    twin = False
    if float(gap.max() - gap.min()) <= TWIN_LEVEL_MM:
        tables = face_tables(model)
        landed = np.unique(model.face_ids[tri])
        area = float(sum(mesh.area_faces[tables.tris(int(f))].sum() for f in landed))
        twin = len(landed) <= 2 and abs(area - float(c.area)) <= TWIN_AREA * float(c.area)
    return {"gap": float(gap.min()), "gap_max": float(gap.max()), "twin": bool(twin)}


def _sliver(model: LoadedModel, c) -> bool:
    """A flat underside narrower than a printed line is not a ceiling anyone prints: two walls of a model that
    overlap a tenth of a millimetre out of step leave strips like it (the filter housing, 10/12/2026: six "bridges"
    60 and 76 mm long and 0.1 mm wide)."""
    pts = model.mesh.vertices[np.unique(model.mesh.faces[c.tris])][:, :2]
    ctr = pts.mean(axis=0)
    _, _, vt = np.linalg.svd(pts - ctr, full_matrices=False)
    e = (pts - ctr) @ vt.T
    return float((e.max(axis=0) - e.min(axis=0)).min()) < SLIVER_MM


def _whole_faces(model: LoadedModel, tris: np.ndarray) -> np.ndarray:
    """Every triangle of the B-rep faces these triangles belong to (the triangles themselves on a mesh)."""
    if model.face_ids is None:
        return np.asarray(tris)
    tables = face_tables(model)
    return np.concatenate([tables.tris(int(f)) for f in np.unique(model.face_ids[tris])])
