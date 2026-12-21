# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

"""The window's look: black and greys with an orange accent, the same in Windows' light and
dark modes (Fusion style + a fixed palette + a small style sheet)."""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

ORANGE = "#f99d1b"
ORANGE_HOVER = "#ffa347"
ORANGE_DIM = "#8a4f12"
SELECT = "#fdbf68"      # selection everywhere (lists, tables, text), with BLACK text
BLACK = "#141414"
BG = "#1e1e1e"         # window
PANEL = "#262626"      # group boxes, panels
FIELD = "#2b2b2b"      # inputs, headers
LINE = "#3a3a3a"       # borders
BUTTON = "#363636"
TEXT = "#e8e8e8"
MUTED = "#9a9a9a"
DISABLED = "#6a6a6a"

# ===========================================================================================
# SOURCE COLOURS: the background of each source's rows in Page order and of its name in
# Input files. Change the "#rrggbb" values here. Keep them dark: the text on them is light.
# For transparency add two digits at the end, "#rrggbbaa": ff = solid, 80 = half, 00 = invisible
# (the table's dark grey shows through), e.g. "#ff8c1a40" is a faint orange.
# -------------------------------------------------------------------------------------------

REVIT_EXPORT_COLOUR = None    # the core set; None = no colour, or a "#rrggbb" string

# Matched to the insert's `name:` in the recipe, ignoring case. A name that isn't listed exactly
# uses the first entry whose name it contains ("Civil Plans" -> Civil). Add consultants freely.
CONSULTANT_COLOURS = {
    "Civil":       "#ae522450",   
    "Structural":  "#006eb850",  
    "Title 24":    "#00978d50",   
    "Survey":      "#45243f",   # plum
    "Landscape":   "#1f4240",   # teal
    "Mechanical":  "#4a2a1f",   # rust
    "Electrical":  "#33284a",   # violet
    "Plumbing":    "#3d3d1a",   # khaki
}

# Consultants matching none of the above get these, in recipe order.
OTHER_CONSULTANT_COLOURS = ["#3a3a3a", "#2f2f45", "#452f2f", "#2f452f"]

# Check output: rows that disagree between the Revit sheet index and the PDF bookmarks.
PROBLEM = "#f15a3080"
# ===========================================================================================
WARN = "#ffb347"
ERROR = "#ff6b5a"
OK = "#8fcf6a"

SHEET = f"""
QGroupBox {{
    background: {PANEL}; border: 1px solid {LINE}; border-radius: 6px;
    margin-top: 14px; padding: 10px 8px 8px 8px;
}}
QGroupBox::title {{
    subcontrol-origin: margin; left: 10px; padding: 0 4px;
    color: {ORANGE}; font-weight: 600;
}}
QPushButton {{
    background: {BUTTON}; color: {TEXT}; border: 1px solid #484848; border-radius: 4px;
    padding: 5px 14px;
}}
QPushButton:hover {{ background: #444444; border-color: {ORANGE}; }}
QPushButton:pressed {{ background: #2c2c2c; }}
QPushButton:disabled {{ background: #2a2a2a; color: {DISABLED}; border-color: #323232; }}
QPushButton#accent {{
    background: {ORANGE}; color: {BLACK}; border: 1px solid {ORANGE}; font-weight: 600;
}}
QPushButton#accent:hover {{ background: {ORANGE_HOVER}; border-color: {ORANGE_HOVER}; }}
QPushButton#accent:disabled {{ background: #4a3318; color: #2a2a2a; border-color: #4a3318; }}
QComboBox {{
    background: {FIELD}; border: 1px solid #484848; border-radius: 4px; padding: 4px 8px;
}}
QComboBox:hover {{ border-color: {ORANGE}; }}
QComboBox QAbstractItemView {{
    background: {FIELD}; border: 1px solid {ORANGE}; outline: 0;
    selection-background-color: {SELECT}; selection-color: {BLACK};
}}
/* Needs a QStyledItemDelegate on the combo box (Fusion's own menu delegate ignores these). */
QComboBox QAbstractItemView::item {{ color: {TEXT}; padding: 5px 8px; min-height: 22px; }}
QMenuBar {{ background: {BLACK}; color: {TEXT}; }}
QMenuBar::item {{ padding: 4px 10px; background: transparent; }}
QMenuBar::item:selected, QMenuBar::item:pressed {{ background: {SELECT}; color: {BLACK}; }}
QMenu {{ background: {FIELD}; color: {TEXT}; border: 1px solid {LINE}; padding: 4px 0; }}
QMenu::item {{ padding: 5px 28px 5px 20px; }}
QMenu::item:selected {{ background: {SELECT}; color: {BLACK}; }}
QMenu::item:disabled {{ color: {DISABLED}; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 4px 8px; }}
QListWidget#recent {{ background: transparent; border: none; }}
QListWidget#recent::item {{
    background: {PANEL}; border: 1px solid {LINE}; border-radius: 6px; margin-bottom: 6px;
}}
QListWidget#recent::item:hover {{ background: {BUTTON}; border-color: {ORANGE}; }}
QListWidget#recent::item:selected {{ background: {BUTTON}; border-color: {ORANGE}; }}
QLabel#recentName {{ color: {TEXT}; font-weight: 600; background: transparent; }}
QLabel#recentPath {{ color: {MUTED}; background: transparent; }}
QLabel#recentOpen {{ color: {ORANGE}; font-weight: 600; background: transparent; }}
QComboBox QAbstractItemView::item:hover,
QComboBox QAbstractItemView::item:selected {{ background: {SELECT}; color: {BLACK}; }}
QTableWidget {{
    background: #222222; gridline-color: #303030; border: 1px solid {LINE};
    selection-background-color: {SELECT}; selection-color: {BLACK};
}}
QHeaderView::section {{
    background: {FIELD}; color: #c8c8c8; border: none; border-right: 1px solid {LINE};
    border-bottom: 2px solid {ORANGE}; padding: 4px 6px; font-weight: 600;
}}
QTabWidget::pane {{ border: 1px solid {LINE}; top: -1px; }}
QTabBar::tab {{
    background: #292929; color: #a8a8a8; padding: 6px 18px; margin-right: 2px;
    border: 1px solid {LINE}; border-bottom: none;
    border-top-left-radius: 4px; border-top-right-radius: 4px;
}}
QTabBar::tab:hover {{ color: {TEXT}; }}
QTabBar::tab:selected {{ background: {BG}; color: {ORANGE}; border-top: 2px solid {ORANGE}; }}
QProgressBar {{
    background: {FIELD}; border: 1px solid #484848; border-radius: 4px;
    text-align: center; color: {TEXT}; min-height: 18px;
}}
QProgressBar::chunk {{ background: {ORANGE}; border-radius: 3px; }}
QPlainTextEdit {{ background: {BLACK}; border: 1px solid {LINE}; }}
QFrame#busy {{ background: #2a2118; border: 1px solid {ORANGE}; border-radius: 6px; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#title {{ color: {ORANGE}; font-weight: 600; }}
QStatusBar {{ background: {BLACK}; color: #bdbdbd; }}
QToolTip {{ background: {FIELD}; color: {TEXT}; border: 1px solid {ORANGE}; }}
QSplitter::handle {{ background: {BG}; }}
"""


def qcolor(value: str) -> QColor:
    """A colour from "#rrggbb" or "#rrggbbaa" (alpha last, as in CSS; Qt itself wants it first)."""
    v = value.strip()
    if len(v) == 9 and v.startswith("#"):
        v = "#" + v[7:9] + v[1:7]
    c = QColor(v)
    if not c.isValid():
        raise ValueError(f"style.py: {value!r} is not a colour; use \"#rrggbb\" or \"#rrggbbaa\"")
    return c


def consultant_colour(name: str, others_used: int = 0) -> str:
    """The colour for an insert called `name` (see CONSULTANT_COLOURS); `others_used` counts the
    unlisted consultants before it, to pick from OTHER_CONSULTANT_COLOURS."""
    key = name.strip().casefold()
    for listed, colour in CONSULTANT_COLOURS.items():
        if listed.casefold() == key:
            return colour
    for listed, colour in CONSULTANT_COLOURS.items():
        if listed.casefold() in key:
            return colour
    return OTHER_CONSULTANT_COLOURS[others_used % len(OTHER_CONSULTANT_COLOURS)]


def is_listed(name: str) -> bool:
    key = name.strip().casefold()
    return any(listed.casefold() in key for listed in CONSULTANT_COLOURS)


def apply(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    for role, colour in [
        (QPalette.ColorRole.Window, BG), (QPalette.ColorRole.WindowText, TEXT),
        (QPalette.ColorRole.Base, "#222222"), (QPalette.ColorRole.AlternateBase, "#282828"),
        (QPalette.ColorRole.Text, TEXT), (QPalette.ColorRole.Button, BUTTON),
        (QPalette.ColorRole.ButtonText, TEXT), (QPalette.ColorRole.Highlight, SELECT),
        (QPalette.ColorRole.HighlightedText, BLACK), (QPalette.ColorRole.ToolTipBase, FIELD),
        (QPalette.ColorRole.ToolTipText, TEXT), (QPalette.ColorRole.PlaceholderText, MUTED),
        (QPalette.ColorRole.Link, ORANGE), (QPalette.ColorRole.BrightText, ORANGE),
    ]:
        pal.setColor(role, QColor(colour))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor(DISABLED))
    app.setPalette(pal)
    app.setStyleSheet(SHEET)
