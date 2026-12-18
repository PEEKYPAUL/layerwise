"""The sample parts behind File > Import Sample Part (Paul, 18/12/2026: "we should create 7 sample parts and it
picks a random one each time the user clicks that button so they can test features").

Seven STEP parts, each built to bring up a different handful of checks and to give Scan and Fix something it can
do: the tutorial's bracket and the six of assets/samples (made by tools/make_samples.py, bundled by
layerwise.spec). The pick is random, dealt like a hand of cards: all seven come up before any comes round again,
and never the part that is open already, so every click shows something new.
"""
from __future__ import annotations

import random
from pathlib import Path

from layerwise import brand

# file under assets, the part's name, what it is there to show
SAMPLES: tuple[tuple[str, str, str], ...] = (
    ("tutorial/bracket.step", "Wall bracket", "a bit of everything: all ten checks have something to say"),
    ("samples/cable_clip.step", "Cable clip", "an arm hanging off a post, and a hole on its side"),
    ("samples/enclosure.step", "Electronics enclosure", "windows, a cable cut-out, vent slots and a connector hole in thin walls"),
    ("samples/moulded_cover.step", "Moulded cover", "drafted walls with a chamfer and a fillet, and a rib too thin to print"),
    ("samples/duct_adapter.step", "Duct adapter", "a thin flared shell under a bolted flange"),
    ("samples/mounting_plate.step", "Mounting plate", "lips along the top of its walls, and holes counterbored from below"),
    ("samples/pillow_block.step", "Pillow block", "a round boss on its side with a bore through it"),
)
_hand: list[Path] = []                               # the parts not dealt yet this time round


def sample_paths() -> list[Path]:
    """The sample parts this copy of the app has (all seven, unless a file has gone missing)."""
    return [p for p in (brand.ASSETS / rel for rel, _name, _what in SAMPLES) if p.exists()]


def describe(path: Path) -> str:
    """"Cable clip: an arm hanging off a post, and a hole on its side" for the status bar."""
    for rel, name, what in SAMPLES:
        if (brand.ASSETS / rel) == Path(path):
            return f"{name}: {what}"
    return Path(path).name


def next_sample(current: Path | None = None, rng: random.Random | None = None) -> Path | None:
    """The next part of the hand, shuffling a new hand when it runs out, and passing over `current` (the part in
    the window) so that a click never appears to do nothing. None when no sample part is installed."""
    paths = sample_paths()
    if not paths:
        return None
    current = Path(current) if current is not None else None
    for _attempt in range(2):
        if not _hand or any(p not in paths for p in _hand):
            _hand[:] = paths
            (rng or random).shuffle(_hand)
        for i, p in enumerate(_hand):
            if p != current or len(paths) == 1:
                return _hand.pop(i)
        _hand.clear()                                # only the open part was left in the hand: deal again
    return paths[0]
