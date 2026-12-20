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

# Per-source row colours (dark, so light text stays readable) and the problem colour.
TINTS = ["#4a3214", "#1f3a4a", "#2f4220", "#45243f", "#1f4240", "#4a2a1f", "#33284a", "#3d3d1a"]
PROBLEM = "#6b2020"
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
