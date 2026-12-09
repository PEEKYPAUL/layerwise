"""CDG 3D TECH palette, the light and dark themes, and the Qt stylesheet built from them.

Same accent hex values as the CDG Mesh Fixer so the two tools sit together. Montserrat is the site font;
we fall back to Segoe UI when it is not installed, exactly as the website does.

Two themes: "light" (paper white, the CDG site) and "dark" (OrcaSlicer-like greys with the same accents).
`set_theme()` rewrites the module-level colour names and the STYLESHEET, so code that reads `brand.PAPER`
at call time follows the theme. The reports always use the light palette (`THEMES["light"]`).
"""
from __future__ import annotations

import sys
from pathlib import Path

# ---- accents, the same in both themes -------------------------------------------------------------
NAVY = "#142A79"
BLUE = "#547FBC"
SKY = "#6EC1E4"

# Traffic colours for rule results (match the cheat sheet)
OK = "#2E8B57"
WARN = "#E0A030"
FAIL = "#C8322D"

HEADING_FONT = 'Montserrat, "Segoe UI", Arial, sans-serif'
BODY_FONT = '"Segoe UI", Arial, sans-serif'

# Source checkout: <repo>/assets. PyInstaller build: assets/ sits next to the bundled modules.
_frozen_root = getattr(sys, "_MEIPASS", None) if getattr(sys, "frozen", False) else None
ASSETS = Path(_frozen_root) / "assets" if _frozen_root else Path(__file__).resolve().parents[2] / "assets"
ICON_PATH = ASSETS / "layerwise.ico"

# ---- the two palettes -------------------------------------------------------------------------------
THEMES: dict[str, dict[str, str]] = {
    "light": {
        "GREY": "#606060",         # body text
        "LIGHT_GREY": "#ADADAD",   # secondary text, grid
        "TRACK": "#E9EEF6",        # borders, separators
        "PAPER": "#FFFFFF",        # widget background
        "PANEL": "#F6F8FC",        # side panel background
        "DISABLED": "#BEC4D4",
        "HEADING": NAVY,           # headings, titles, list highlight text
        "BUTTON": NAVY,            # primary button background
        "BUTTON_HOVER": BLUE,
        "NEUTRAL": "#C9D3E3",      # model body when no rule colouring is active
        "SUPPORT": "#8E959E",      # an underside that needs support, grey on a coloured model
        "VIEW_BOTTOM": "#FFFFFF",  # viewport gradient
        "VIEW_TOP": "#EEF2F8",
        "PLATE": "#D9DEE8",
        "GRID": "#ADADAD",
        "HIGHLIGHT": NAVY,         # outlines of the selected finding
        "LOGO": "layerwise-logo.png",
        "ARROWS": "navy",          # arrow icon set in assets/ui
        "GIZMO_DRAG": "#29334F",   # the dragged ring; Orca uses white on its dark canvas
    },
    "dark": {
        "GREY": "#D5D8DE",
        "LIGHT_GREY": "#8E95A1",
        "TRACK": "#3C414B",
        "PAPER": "#2B2E34",
        "PANEL": "#22252A",
        "DISABLED": "#4A505B",
        "HEADING": "#8FB8EA",
        "BUTTON": BLUE,
        "BUTTON_HOVER": "#6A95D0",
        "NEUTRAL": "#6F7682",
        "SUPPORT": "#A9AFB8",
        "VIEW_BOTTOM": "#1E2024",
        "VIEW_TOP": "#2B2E34",
        "PLATE": "#3A3F48",
        "GRID": "#5A616C",
        "HIGHLIGHT": SKY,
        "LOGO": "layerwise-logo-dark.png",
        "ARROWS": "light",
        "GIZMO_DRAG": "#FFFFFF",
    },
}

CURRENT = "light"

# Filled in by set_theme(); listed here so editors and linters know the names
GREY = LIGHT_GREY = TRACK = PAPER = PANEL = DISABLED = HEADING = BUTTON = BUTTON_HOVER = NEUTRAL = SUPPORT = ""
VIEW_BOTTOM = VIEW_TOP = PLATE = GRID = HIGHLIGHT = GIZMO_DRAG = ""
LOGO_PATH = ASSETS / "branding" / "layerwise-logo.png"
STYLESHEET = ""


def hex_to_rgb01(hex_colour: str) -> tuple[float, float, float]:
    h = hex_colour.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))  # type: ignore[return-value]


def _url(path: Path) -> str:
    return path.as_posix()


def build_stylesheet(p: dict[str, str]) -> str:
    arrows = ASSETS / "ui"
    up = _url(arrows / f"arrow-up-{p['ARROWS']}.png")
    down = _url(arrows / f"arrow-down-{p['ARROWS']}.png")
    return f"""
QMainWindow, QWidget {{
    background: {p['PAPER']};
    color: {p['GREY']};
    font-family: {BODY_FONT};
    font-size: 10pt;
}}
QWidget#SidePanel {{
    background: {p['PANEL']};
    border-right: 1px solid {p['TRACK']};
}}
QLabel#Heading {{
    color: {p['HEADING']};
    font-family: {HEADING_FONT};
    font-weight: 700;
    font-size: 9pt;
    letter-spacing: 1px;
    padding-top: 10px;
}}
QLabel#Title {{
    color: {p['HEADING']};
    font-family: {HEADING_FONT};
    font-weight: 700;
    font-size: 16pt;
}}
QLabel#Sub {{
    color: {p['GREY']};
    font-size: 8.5pt;
}}
QGroupBox {{
    border: 1px solid {p['TRACK']};
    border-radius: 6px;
    margin-top: 14px;
    padding: 8px 6px 6px 6px;
    background: {p['PAPER']};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
    color: {p['HEADING']};
    font-family: {HEADING_FONT};
    font-weight: 700;
    font-size: 9pt;
    letter-spacing: 1px;
}}
QPushButton {{
    background: {p['BUTTON']};
    color: #FFFFFF;
    border: 1px solid {p['BUTTON']};
    border-radius: 4px;
    padding: 6px 14px;
    font-family: {HEADING_FONT};
    font-weight: 700;
}}
QPushButton:hover {{ background: {p['BUTTON_HOVER']}; border-color: {p['BUTTON_HOVER']}; }}
QPushButton:disabled {{ background: {p['DISABLED']}; border-color: {p['DISABLED']}; }}
QPushButton#Secondary {{
    background: {p['PAPER']};
    color: {p['HEADING']};
    border: 1px solid {BLUE};
}}
QPushButton#Secondary:hover {{ background: {p['TRACK']}; }}
QPushButton#Secondary:checked {{ background: {BLUE}; color: #FFFFFF; }}
QPushButton[held="true"] {{ border: 2px solid {SKY}; }}
QComboBox, QDoubleSpinBox, QSpinBox, QLineEdit {{
    background: {p['PAPER']};
    color: {p['GREY']};
    border: 1px solid {p['LIGHT_GREY']};
    border-radius: 4px;
    padding: 3px 6px;
    min-height: 22px;
    selection-background-color: {BLUE};
    selection-color: #FFFFFF;
}}
QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus, QLineEdit:focus {{ border-color: {BLUE}; }}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 22px;
    border: none;
}}
QComboBox::down-arrow {{ image: url({down}); width: 10px; height: 6px; }}
QComboBox QAbstractItemView {{
    background: {p['PAPER']};
    color: {p['GREY']};
    border: 1px solid {p['TRACK']};
    selection-background-color: {p['TRACK']};
    selection-color: {p['HEADING']};
}}
QSpinBox::up-button, QDoubleSpinBox::up-button {{
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 18px;
    border-left: 1px solid {p['TRACK']};
    border-bottom: 1px solid {p['TRACK']};
    border-top-right-radius: 4px;
}}
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 18px;
    border-left: 1px solid {p['TRACK']};
    border-bottom-right-radius: 4px;
}}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{ background: {p['TRACK']}; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({up}); width: 10px; height: 6px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url({down}); width: 10px; height: 6px; }}
QCheckBox {{ spacing: 8px; padding: 3px 0; }}
QCheckBox::indicator {{
    width: 16px; height: 16px;
    border: 1px solid {p['LIGHT_GREY']};
    border-radius: 3px;
    background: {p['PAPER']};
}}
QCheckBox::indicator:checked {{
    background: {p['BUTTON']};
    border-color: {p['BUTTON']};
}}
QCheckBox:disabled {{ color: {p['LIGHT_GREY']}; }}
QListWidget {{
    background: {p['PAPER']};
    border: 1px solid {p['TRACK']};
    border-radius: 4px;
    outline: none;
}}
QListWidget::item {{ padding: 6px 8px; border-bottom: 1px solid {p['TRACK']}; }}
QListWidget::item:selected {{ background: {p['TRACK']}; color: {p['HEADING']}; }}
QStatusBar {{ background: {p['PANEL']}; color: {p['GREY']}; border-top: 1px solid {p['TRACK']}; }}
QMenuBar {{ background: {p['PAPER']}; color: {p['HEADING']}; }}
QMenuBar::item:selected {{ background: {p['TRACK']}; }}
QMenu {{ background: {p['PAPER']}; color: {p['GREY']}; border: 1px solid {p['TRACK']}; }}
QMenu::item:selected {{ background: {p['TRACK']}; color: {p['HEADING']}; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ width: 10px; background: {p['PANEL']}; }}
QScrollBar::handle:vertical {{ background: {p['LIGHT_GREY']}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QToolTip {{ background: {NAVY}; color: #FFFFFF; border: none; padding: 4px 8px; }}
QSplitter::handle {{ background: {p['TRACK']}; width: 3px; }}
QToolButton#ThemeToggle {{ border: none; background: transparent; padding: 2px; border-radius: 6px; }}
QToolButton#ThemeToggle:hover {{ background: {p['TRACK']}; }}
QProgressDialog {{ background: {p['PAPER']}; }}
QProgressDialog QLabel {{ color: {p['HEADING']}; font-family: {HEADING_FONT}; font-weight: 700; padding: 6px 4px 2px 4px; }}
QProgressBar {{
    border: 1px solid {p['TRACK']};
    border-radius: 4px;
    background: {p['PANEL']};
    text-align: center;
    color: {p['GREY']};
    min-height: 18px;
}}
QProgressBar::chunk {{ background: {BLUE}; border-radius: 3px; }}
QFrame#TransformPanel {{ background: {p['PAPER']}; border: 1px solid {p['TRACK']}; border-radius: 6px; }}
QFrame#TransformPanel QLabel {{ background: transparent; }}
QFrame#PreviewPanel {{ background: {p['PAPER']}; border: 1px solid {p['TRACK']}; border-radius: 6px; }}
QFrame#PreviewPanel QLabel, QFrame#PreviewPanel QCheckBox {{ background: transparent; }}
QFrame#TransformPanel QToolButton {{ border: none; color: {BLUE}; font-size: 14pt; background: transparent; }}
QFrame#TransformPanel QToolButton:hover {{ color: {p['HEADING']}; }}
"""


def set_theme(name: str) -> dict[str, str]:
    """Switch the module's colour names and STYLESHEET to the named theme; returns the palette."""
    global CURRENT, LOGO_PATH, STYLESHEET
    if name not in THEMES:
        name = "light"
    p = THEMES[name]
    g = globals()
    for key, value in p.items():
        if key not in ("LOGO", "ARROWS"):
            g[key] = value
    CURRENT = name
    LOGO_PATH = ASSETS / "branding" / p["LOGO"]
    STYLESHEET = build_stylesheet(p)
    return p


def palette() -> dict[str, str]:
    return THEMES[CURRENT]


set_theme("light")
