"""Read the G-code OrcaSlicer writes into line segments per feature and layer.

Orca (like Bambu Studio) tags every block of moves with `; FEATURE: Outer wall` and every layer with
`; CHANGE_LAYER` followed by `; Z_HEIGHT:` and `; LAYER_HEIGHT:`. Extrusion is relative (M83) in every
profile Orca ships, but absolute E is handled too. Travels (no E, or a retract) only move the head.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

# Orca's viewer colours for each feature, as hex. Values follow Orca's defaults closely enough for a
# preview; the exact numbers shift between Orca releases.
FEATURE_COLOURS: dict[str, str] = {
    "Outer wall": "#FF7D38",
    "Inner wall": "#F0D800",
    "Overhang wall": "#1F7CFF",
    "Sparse infill": "#B0302A",
    "Internal solid infill": "#9654CC",
    "Top surface": "#FF5050",
    "Bottom surface": "#FF5050",
    "Ironing": "#FFB4C8",
    "Bridge": "#4D80BA",
    "Internal Bridge": "#4D80BA",
    "Gap infill": "#FFFFFF",
    "Skirt": "#7FFF7F",
    "Brim": "#7FFF7F",
    "Support": "#00FF00",
    "Support interface": "#5A9E5A",
    "Support transition": "#5A9E5A",
    "Prime tower": "#B2B2B2",
    "Custom": "#B2B2B2",
}
DEFAULT_COLOUR = "#B2B2B2"

# Orca writes "; FEATURE: Outer wall" for Bambu printers and PrusaSlicer-style ";TYPE:External perimeter"
# for Klipper, Marlin and RRF flavours. Fold the second set onto the first.
PRUSA_NAMES: dict[str, str] = {
    "External perimeter": "Outer wall",
    "Perimeter": "Inner wall",
    "Overhang perimeter": "Overhang wall",
    "Internal infill": "Sparse infill",
    "Solid infill": "Internal solid infill",
    "Top solid infill": "Top surface",
    "Bottom solid infill": "Bottom surface",
    "Bridge infill": "Bridge",
    "Internal bridge infill": "Internal Bridge",
    "Gap fill": "Gap infill",
    "Support material": "Support",
    "Support material interface": "Support interface",
    "Support transition": "Support transition",
    "Wipe tower": "Prime tower",
}

# The order the legend lists them in
FEATURE_ORDER = ["Outer wall", "Inner wall", "Overhang wall", "Sparse infill", "Internal solid infill",
                 "Top surface", "Bottom surface", "Bridge", "Internal Bridge", "Gap infill", "Ironing",
                 "Skirt", "Brim", "Support", "Support interface", "Support transition", "Prime tower", "Custom"]


@dataclass
class Toolpaths:
    """Every extrusion move as a segment: start[i] -> end[i], with its feature, layer and line width."""
    start: np.ndarray                  # (n, 3) mm
    end: np.ndarray                    # (n, 3) mm
    feature: np.ndarray                # (n,) index into `features`
    layer: np.ndarray                  # (n,) 0-based layer index
    width: np.ndarray                  # (n,) mm, from ; LINE_WIDTH (0 when absent)
    features: list[str]
    layer_z: list[float]               # top Z of each layer
    layer_height: list[float]          # height of each layer
    generator: str = ""                # "OrcaSlicer 2.4.2"
    stats: dict = field(default_factory=dict)

    def __len__(self) -> int:
        return len(self.feature)

    @property
    def n_layers(self) -> int:
        return len(self.layer_z)

    def length_by_feature(self) -> dict[str, float]:
        d = np.linalg.norm(self.end - self.start, axis=1)
        return {f: float(d[self.feature == i].sum()) for i, f in enumerate(self.features)}

    def shift(self, dx: float, dy: float, dz: float = 0.0) -> None:
        """Move every segment (to lay the toolpaths over the model where it sits in the viewport)."""
        off = np.array([dx, dy, dz], dtype=float)
        self.start += off
        self.end += off
        self.layer_z = [z + dz for z in self.layer_z]

    @property
    def bounds(self) -> np.ndarray:
        pts = np.concatenate([self.start, self.end])
        return np.array([pts.min(axis=0), pts.max(axis=0)])


def parse(text: str) -> Toolpaths:
    """Parse Orca G-code text. Fast enough for a few hundred thousand lines; runs behind the progress box."""
    features: list[str] = []
    feat_index: dict[str, int] = {}
    starts: list[tuple[float, float, float]] = []
    ends: list[tuple[float, float, float]] = []
    feats: list[int] = []
    layers: list[int] = []
    widths: list[float] = []
    layer_z: list[float] = []
    layer_h: list[float] = []

    x = y = z = 0.0
    e_abs = False
    e_last = 0.0
    feat = -1
    layer = -1
    width = 0.0
    generator = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        c0 = line[0]
        if c0 == ";":
            if line.startswith("; FEATURE:") or line.startswith(";TYPE:"):
                name = line.split(":", 1)[1].strip()
                name = PRUSA_NAMES.get(name, name)
                if name not in feat_index:
                    feat_index[name] = len(features)
                    features.append(name)
                feat = feat_index[name]
            elif line.startswith("; CHANGE_LAYER") or line.startswith(";LAYER_CHANGE"):
                layer += 1
                layer_z.append(float("nan"))
                layer_h.append(float("nan"))
            elif line.startswith("; Z_HEIGHT:") or line.startswith(";Z:"):
                if layer_z:
                    layer_z[-1] = float(line.split(":", 1)[1])
            elif line.startswith("; LAYER_HEIGHT:") or line.startswith(";HEIGHT:"):
                if layer_h:
                    layer_h[-1] = float(line.split(":", 1)[1])
            elif line.startswith("; LINE_WIDTH:") or line.startswith(";WIDTH:"):
                try:
                    width = float(line.split(":", 1)[1])
                except ValueError:
                    pass
            elif not generator and "generated by" in line:
                generator = line.lstrip("; ").replace("generated by ", "").split(" on ")[0].strip()
            continue
        if c0 == "M":
            if line.startswith("M82"):
                e_abs = True
            elif line.startswith("M83"):
                e_abs = False
            elif line.startswith("G92"):
                pass
            continue
        if c0 != "G":
            continue
        head = line.split(";", 1)[0]
        parts = head.split()
        cmd = parts[0]
        if cmd == "G92":
            for tok in parts[1:]:
                if tok[0] == "E":
                    try:
                        e_last = float(tok[1:])
                    except ValueError:
                        pass
            continue
        if cmd not in ("G1", "G0", "G2", "G3"):
            continue
        nx, ny, nz, ne = x, y, z, None
        for tok in parts[1:]:
            k = tok[0]
            try:
                v = float(tok[1:])
            except ValueError:
                continue
            if k == "X":
                nx = v
            elif k == "Y":
                ny = v
            elif k == "Z":
                nz = v
            elif k == "E":
                ne = v
        extruding = False
        if ne is not None:
            if e_abs:
                extruding = ne > e_last + 1e-9
                e_last = ne
            else:
                extruding = ne > 1e-9
        if extruding and feat >= 0 and (nx != x or ny != y or nz != z):
            starts.append((x, y, z))
            ends.append((nx, ny, nz))
            feats.append(feat)
            layers.append(max(layer, 0))
            widths.append(width)
        x, y, z = nx, ny, nz

    # Layers that never got a Z (should not happen with Orca) take the Z of their first segment
    start = np.asarray(starts, dtype=float).reshape(-1, 3)
    end = np.asarray(ends, dtype=float).reshape(-1, 3)
    lay = np.asarray(layers, dtype=np.int32)
    for i, zz in enumerate(layer_z):
        if zz != zz:        # nan
            sel = lay == i
            layer_z[i] = float(end[sel][:, 2].max()) if sel.any() else (layer_z[i - 1] if i else 0.0)
    for i, hh in enumerate(layer_h):
        if hh != hh:
            layer_h[i] = layer_z[i] - (layer_z[i - 1] if i else 0.0)
    if layer < 0 and len(start):
        # No layer markers at all: derive layers from distinct Z values
        zs = np.unique(np.round(end[:, 2], 4))
        lookup = {zv: i for i, zv in enumerate(zs)}
        lay = np.array([lookup[zv] for zv in np.round(end[:, 2], 4)], dtype=np.int32)
        layer_z = [float(zv) for zv in zs]
        layer_h = [layer_z[0]] + list(np.diff(layer_z))
    return Toolpaths(start=start, end=end, feature=np.asarray(feats, dtype=np.int16), layer=lay,
                     width=np.asarray(widths, dtype=float), features=features, layer_z=layer_z,
                     layer_height=layer_h, generator=generator)


def colour_of(feature: str) -> str:
    return FEATURE_COLOURS.get(feature, DEFAULT_COLOUR)
