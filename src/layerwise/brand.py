"""CDG 3D TECH palette and the Qt stylesheet built from it.

Same hex values as the CDG Mesh Fixer so the two tools sit together. Montserrat is the site font;
we fall back to Segoe UI when it is not installed, exactly as the website does.
"""
from __future__ import annotations

import sys
from pathlib import Path

NAVY = "#142A79"
BLUE = "#547FBC"
SKY = "#6EC1E4"
GREY = "#606060"
LIGHT_GREY = "#ADADAD"
TRACK = "#E9EEF6"
PAPER = "#FFFFFF"
DISABLED = "#BEC4D4"
PANEL = "#F6F8FC"

# Traffic colours for rule results (match the cheat sheet)
OK = "#2E8B57"
WARN = "#E0A030"
FAIL = "#C8322D"
NEUTRAL = "#C9D3E3"   # model body when no rule colouring is active

HEADING_FONT = 'Montserrat, "Segoe UI", Arial, sans-serif'
BODY_FONT = '"Segoe UI", Arial, sans-serif'

# Source checkout: <repo>/assets. PyInstaller build: assets/ sits next to the bundled modules.
_frozen_root = getattr(sys, "_MEIPASS", None) if getattr(sys, "frozen", False) else None
ASSETS = Path(_frozen_root) / "assets" if _frozen_root else Path(__file__).resolve().parents[2] / "assets"
ICON_PATH = ASSETS / "layerwise.ico"
LOGO_PATH = ASSETS / "branding" / "layerwise-logo.png"


def hex_to_rgb01(hex_colour: str) -> tuple[float, float, float]:
    h = hex_colour.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))  # type: ignore[return-value]


STYLESHEET = f"""
QMainWindow, QWidget {{
    background: {PAPER};
    color: {GREY};
    font-family: {BODY_FONT};
    font-size: 10pt;
}}
QWidget#SidePanel {{
    background: {PANEL};
    border-right: 1px solid {TRACK};
}}
QLabel#Heading {{
    color: {NAVY};
    font-family: {HEADING_FONT};
    font-weight: 700;
    font-size: 9pt;
    letter-spacing: 1px;
    padding-top: 10px;
}}
QLabel#Title {{
    color: {NAVY};
    font-family: {HEADING_FONT};
    font-weight: 700;
    font-size: 16pt;
}}
QLabel#Sub {{
    color: {GREY};
    font-size: 8.5pt;
}}
QGroupBox {{
    border: 1px solid {TRACK};
    border-radius: 6px;
    margin-top: 14px;
    padding: 8px 6px 6px 6px;
    background: {PAPER};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
    color: {NAVY};
    font-family: {HEADING_FONT};
    font-weight: 700;
    font-size: 9pt;
    letter-spacing: 1px;
}}
QPushButton {{
    background: {NAVY};
    color: {PAPER};
    border: 1px solid {NAVY};
    border-radius: 4px;
    padding: 6px 14px;
    font-family: {HEADING_FONT};
    font-weight: 700;
}}
QPushButton:hover {{ background: {BLUE}; border-color: {BLUE}; }}
QPushButton:disabled {{ background: {DISABLED}; border-color: {DISABLED}; }}
QPushButton#Secondary {{
    background: {PAPER};
    color: {BLUE};
    border: 1px solid {BLUE};
}}
QPushButton#Secondary:hover {{ background: {TRACK}; }}
QComboBox, QDoubleSpinBox, QSpinBox, QLineEdit {{
    background: {PAPER};
    border: 1px solid {LIGHT_GREY};
    border-radius: 4px;
    padding: 3px 6px;
    min-height: 22px;
}}
QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus {{ border-color: {BLUE}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QCheckBox {{ spacing: 8px; padding: 3px 0; }}
QCheckBox::indicator {{
    width: 16px; height: 16px;
    border: 1px solid {LIGHT_GREY};
    border-radius: 3px;
    background: {PAPER};
}}
QCheckBox::indicator:checked {{
    background: {NAVY};
    border-color: {NAVY};
}}
QCheckBox:disabled {{ color: {LIGHT_GREY}; }}
QListWidget {{
    background: {PAPER};
    border: 1px solid {TRACK};
    border-radius: 4px;
    outline: none;
}}
QListWidget::item {{ padding: 6px 8px; border-bottom: 1px solid {TRACK}; }}
QListWidget::item:selected {{ background: {TRACK}; color: {NAVY}; }}
QStatusBar {{ background: {PANEL}; color: {GREY}; border-top: 1px solid {TRACK}; }}
QMenuBar {{ background: {PAPER}; color: {NAVY}; }}
QMenuBar::item:selected {{ background: {TRACK}; }}
QMenu {{ background: {PAPER}; border: 1px solid {TRACK}; }}
QMenu::item:selected {{ background: {TRACK}; color: {NAVY}; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ width: 10px; background: {PANEL}; }}
QScrollBar::handle:vertical {{ background: {LIGHT_GREY}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QToolTip {{ background: {NAVY}; color: {PAPER}; border: none; padding: 4px 8px; }}
QProgressDialog {{ background: {PAPER}; }}
QProgressDialog QLabel {{ color: {NAVY}; font-family: {HEADING_FONT}; font-weight: 700; padding: 6px 4px 2px 4px; }}
QProgressBar {{
    border: 1px solid {TRACK};
    border-radius: 4px;
    background: {PANEL};
    text-align: center;
    color: {GREY};
    min-height: 18px;
}}
QProgressBar::chunk {{ background: {BLUE}; border-radius: 3px; }}
QSplitter::handle {{ background: {TRACK}; width: 3px; }}
"""
