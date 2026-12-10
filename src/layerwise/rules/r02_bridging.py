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
"""
from __future__ import annotations

import math

import numpy as np

from layerwise.model import LoadedModel
from layerwise.rules.base import Finding, PrinterProfile, Rule, RuleResult, Severity, worst_of
from layerwise.rules.geometry import ceilings

LIP_MM = 2.0        # a cantilever hanging out less than this is a lip that droops, not a shelf that falls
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
        n_bridge = n_fail = 0
        for c in ceilings(model):
            lines = c.anchored if len(c.anchored) else None
            extra: dict = {}
            # a strip hanging off one straight wall (closed at its ends or not) is a lip: judged by its width
            narrow = (c.kind == "cantilever" or (c.kind == "bridge" and not c.corner and c.span
                                                 and c.reach < LIP_FRACTION * c.span))
            fix = lip_geometry(model, c) if narrow and c.reach >= LIP_MM else None
            if fix is not None:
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
            elif c.kind == "bridge":
                n_bridge += 1
                span = c.span or 0.0
                if span <= profile.bridge_ok_mm:
                    sev = Severity.OK
                    verdict = "Bridges cleanly."
                elif span <= profile.bridge_limit_mm:
                    sev = Severity.WARN
                    verdict = "Long for a bridge: expect sag. Shorten it, add a rib, or turn it the short way."
                else:
                    sev = Severity.FAIL
                    verdict = (f"Too long to bridge (over {profile.bridge_limit_mm:.0f} mm): it will sag or fall. Put a "
                               "45° corner under each end (Scan and Fix), add a rib, support it, or re-orient.")
                    geo = bridge_geometry(model, c)
                    if geo is not None:
                        extra["fix"] = geo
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
            elif c.kind == "cantilever":
                n_fail += 1
                sev = Severity.FAIL
                reach = c.reach                      # how far the ceiling hangs out from its anchored edge
                title = f"Cantilever {reach:.0f} mm, anchored one side only"
                detail = (f"{c.area:.0f} mm² hangs {reach:.0f} mm out with nothing under the far end. It will fall. "
                          f"Anchor the far end, chamfer it to 45°, or support it.")
                kind, value = "cantilever", reach
                group = "{n} cantilevers, {lo:.0f} to {hi:.0f} mm, anchored one side only"
                advice = ("{area:.0f} mm² in {n} places hangs out with nothing under the far end. They will fall. "
                          "Anchor the far ends, chamfer them to 45°, or support them.")
            else:
                n_fail += 1
                sev = Severity.FAIL
                title = "Unsupported ceiling"
                detail = f"{c.area:.0f} mm² at Z {c.z:.1f} with nothing under any edge. It needs support."
                kind, value = "unsupported ceiling", c.area
                group = "{n} unsupported ceilings, {lo:.0f} to {hi:.0f} mm²"
                advice = "{area:.0f} mm² in {n} places with nothing under any edge. They need support."
            cats[c.tris] = int(sev)
            findings.append(Finding(sev, title, detail, centroid=c.centroid, triangles=c.tris, lines=lines, area_mm2=c.area,
                                    kind=kind, value=float(value), group=group, advice=advice, extra=extra))

        worst = worst_of(cats)
        if not findings:
            summary = "No flat undersides above the plate. Nothing to bridge."
        else:
            n_lip = sum(1 for f in findings if f.kind == "short lip")
            n_lips = sum(1 for f in findings if f.kind == "lip")
            summary = (f"{n_bridge} bridge(s), {n_fail} unanchored ceiling(s)"
                       + (f", {n_lips} lip(s)" if n_lips else "")
                       + (f", {n_lip} short lip(s)" if n_lip else "")
                       + (f". Clean to {profile.bridge_ok_mm:.0f} mm, rough to {profile.bridge_limit_mm:.0f} mm."
                          if profile.bridge_limit_mm > profile.bridge_ok_mm else
                          f". A bridge is clean to {profile.bridge_ok_mm:.0f} mm and fails beyond."))
        return RuleResult(rule_id=self.id, summary=summary, categories=cats, findings=findings, worst=worst)


def bridge_geometry(model: LoadedModel, c) -> dict | None:
    """What Scan and Fix needs to put a 45° corner under each end of a bridge, or None when the ceiling is not a
    plain rectangle between two upright walls.

    Paul, 10/12/2026, on the filter housing (window openings 57 to 175 mm wide through its walls): a bridge that is
    too long should be offered 45° corners, a gusset under each end, so only a short flat is left to bridge. The
    gusset is a straight prism across the bridge's width, so the ceiling must be a rectangle: both ends anchored on
    one straight edge square to the span and running most of the width, and the area the span times the width. The
    wall under each end must be vertical; how far it runs down is read off its own B-rep face, so the fix knows how
    big a corner it can stand on it.
    """
    if c.axis is None or c.corner or not c.span or c.anchored_nbr is None or len(c.anchored) == 0:
        return None
    mesh = model.mesh
    V, F = mesh.vertices, mesh.faces
    pts = V[np.unique(F[c.tris])][:, :2]
    ctr = pts.mean(axis=0)
    axis = np.asarray(c.axis, dtype=float)[:2]
    axis = axis / max(float(np.linalg.norm(axis)), 1e-12)
    across = np.array([-axis[1], axis[0]])
    t, w = (pts - ctr) @ axis, (pts - ctr) @ across
    t_min, t_max, w_lo, w_hi = float(t.min()), float(t.max()), float(w.min()), float(w.max())
    width, ext = w_hi - w_lo, t_max - t_min
    if width < 0.8 or ext < 1.0:
        return None
    d = c.anchored[:, 1, :2] - c.anchored[:, 0, :2]
    n = np.linalg.norm(d, axis=1)
    keep = n > 1e-6
    square = np.zeros(len(d), dtype=bool)
    square[keep] = np.abs(d[keep] @ across) / n[keep] > ALONG_COS       # runs across the bridge, square to the span
    mid_t = (c.anchored.mean(axis=1)[:, :2] - ctr) @ axis
    ends = {}
    for name, sel in (("lo", square & (mid_t < t_min + 0.2 * ext)), ("hi", square & (mid_t > t_max - 0.2 * ext))):
        if not sel.any():
            return None
        at = float(np.average(mid_t[sel], weights=n[sel]))
        if np.abs(mid_t[sel] - at).max() > 0.1 or n[sel].sum() < 0.8 * width:
            return None                                   # a stepped or partly open end: not one straight wall
        nbr = c.anchored_nbr[sel]
        if np.abs(mesh.face_normals[nbr][:, 2]).max() > 0.1:
            return None                                   # the wall under this end leans
        wall = _whole_faces(model, nbr)
        ends[name] = (at, float(c.z - V[F[wall]][:, :, 2].min()))
    (t_lo, drop_lo), (t_hi, drop_hi) = ends["lo"], ends["hi"]
    span = t_hi - t_lo
    if span <= 0.0 or abs(c.area - span * width) > 0.1 * span * width:
        return None                                       # an L, a T or a notched ceiling: one prism will not fit it
    return {"center": np.asarray(c.centroid, dtype=float), "origin": np.array([ctr[0], ctr[1], 0.0]),
            "axis": np.array([axis[0], axis[1], 0.0]), "across": np.array([across[0], across[1], 0.0]),
            "t_lo": t_lo, "t_hi": t_hi, "w_lo": w_lo, "w_hi": w_hi, "z": float(c.z), "span": float(span),
            "width": float(width), "drop_lo": drop_lo, "drop_hi": drop_hi}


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


def _whole_faces(model: LoadedModel, tris: np.ndarray) -> np.ndarray:
    """Every triangle of the B-rep faces these triangles belong to (the triangles themselves on a mesh)."""
    if model.face_ids is None:
        return np.asarray(tris)
    fids = np.unique(model.face_ids[tris])
    return np.flatnonzero(np.isin(model.face_ids, fids))
