# SPDX-License-Identifier: MIT
# qt_common.py, from the desktop-app-style skill (UA-Revit\.claude\skills\desktop-app-style).
# Copy it into an app unchanged; the app's test keeps the copy identical to the skill's master.
"""The house look and frame for small Windows desktop apps (PySide6).

One module carries the appearance and the parts every app needs, so a new app looks and behaves
like the others by import, not by re-describing it:

* the theme: black and greys with an orange accent, the same in Windows' light and dark modes
  (Fusion style + a fixed palette + a style sheet)                      -> apply(), colours below
* small widgets: label(), table(), item(), fit_columns(), ElidedLabel
* LogView: a time-stamped, coloured log that also writes to the log file
* BusyPanel: what a long job is doing, a progress bar and the elapsed time
* StartPage: the page shown before anything is open: what the app is for, the ways in (big
  buttons with a sentence each) and recent items as clickable cards
* action() and add_help_menu(): menus that show their shortcuts; Help with User guide, Report a
  problem, Open log folder and About
* AboutDialog: name, version, author, licence notice, source link, library versions
* setup_logging() / install_excepthook(): a rotating log file, crash.log, and a dialog with a
  copyable report for anything unexpected (the installed app has no console)
* start_app(): the start-up: own taskbar button, icon, theme, logging

Everything app-specific comes in through one AppInfo.
"""

from __future__ import annotations

import faulthandler
import html
import io
import logging
import logging.handlers
import os
import platform
import re
import sys
import traceback
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable

from PySide6.QtCore import QElapsedTimer, QSize, Qt, QTimer, QUrl, Signal, qVersion
from PySide6.QtGui import (
    QAction, QBrush, QColor, QDesktopServices, QFontDatabase, QGuiApplication, QIcon, QKeySequence, QPainter,
    QPalette, QPixmap,
)
from PySide6.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QHeaderView, QLabel, QListWidget,
    QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QSizePolicy,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

# =========================================================================================== colours
ACCENT = "#f99d1b"        # orange: titles, the main button, header underlines, progress, focus
ACCENT_HOVER = "#ffa347"
ACCENT_DIM = "#8a4f12"
SELECT = "#fdbf68"        # selection everywhere (lists, tables, menus, text), with BLACK text on it
BLACK = "#141414"
BG = "#1e1e1e"            # window
PANEL = "#262626"         # group boxes, panels, cards
FIELD = "#2b2b2b"         # inputs, table headers, menus
LINE = "#3a3a3a"          # borders
BUTTON = "#363636"
TEXT = "#e8e8e8"
MUTED = "#9a9a9a"
DISABLED = "#6a6a6a"
OK = "#8fcf6a"            # finished, fine
WARN = "#ffb347"          # needs a look
ERROR = "#ff6b5a"         # failed, missing
PROBLEM = "#f15a3080"     # background of a table row that is wrong (translucent red)

SHEET = f"""
QGroupBox {{
    background: {PANEL}; border: 1px solid {LINE}; border-radius: 6px;
    margin-top: 14px; padding: 10px 8px 8px 8px;
}}
QGroupBox::title {{
    subcontrol-origin: margin; left: 10px; padding: 0 4px;
    color: {ACCENT}; font-weight: 600;
}}
QPushButton {{
    background: {BUTTON}; color: {TEXT}; border: 1px solid #484848; border-radius: 4px;
    padding: 5px 14px;
}}
QPushButton:hover {{ background: #444444; border-color: {ACCENT}; }}
QPushButton:pressed {{ background: #2c2c2c; }}
QPushButton:disabled {{ background: #2a2a2a; color: {DISABLED}; border-color: #323232; }}
QPushButton#accent {{
    background: {ACCENT}; color: {BLACK}; border: 1px solid {ACCENT}; font-weight: 600;
}}
QPushButton#accent:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton#accent:disabled {{ background: #4a3318; color: #2a2a2a; border-color: #4a3318; }}
QComboBox {{
    background: {FIELD}; border: 1px solid #484848; border-radius: 4px; padding: 4px 8px;
}}
QComboBox:hover {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{
    background: {FIELD}; border: 1px solid {ACCENT}; outline: 0;
    selection-background-color: {SELECT}; selection-color: {BLACK};
}}
/* Needs a QStyledItemDelegate on the combo box (Fusion's own menu delegate ignores these): combo(). */
QComboBox QAbstractItemView::item {{ color: {TEXT}; padding: 5px 8px; min-height: 22px; }}
QComboBox QAbstractItemView::item:hover,
QComboBox QAbstractItemView::item:selected {{ background: {SELECT}; color: {BLACK}; }}
QLineEdit, QSpinBox {{
    background: {FIELD}; border: 1px solid #484848; border-radius: 4px; padding: 4px 6px;
    selection-background-color: {SELECT}; selection-color: {BLACK};
}}
QLineEdit:focus, QSpinBox:focus {{ border-color: {ACCENT}; }}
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
QListWidget#recent::item:hover {{ background: {BUTTON}; border-color: {ACCENT}; }}
QListWidget#recent::item:selected {{ background: {BUTTON}; border-color: {ACCENT}; }}
QLabel#recentName {{ color: {TEXT}; font-weight: 600; background: transparent; }}
QLabel#recentPath {{ color: {MUTED}; background: transparent; }}
QLabel#recentOpen {{ color: {ACCENT}; font-weight: 600; background: transparent; }}
QTableWidget {{
    background: #222222; gridline-color: #303030; border: 1px solid {LINE};
    selection-background-color: {SELECT}; selection-color: {BLACK};
}}
QHeaderView::section {{
    background: {FIELD}; color: #c8c8c8; border: none; border-right: 1px solid {LINE};
    border-bottom: 2px solid {ACCENT}; padding: 4px 6px; font-weight: 600;
}}
QTabWidget::pane {{ border: 1px solid {LINE}; top: -1px; }}
QTabBar::tab {{
    background: #292929; color: #a8a8a8; padding: 6px 18px; margin-right: 2px;
    border: 1px solid {LINE}; border-bottom: none;
    border-top-left-radius: 4px; border-top-right-radius: 4px;
}}
QTabBar::tab:hover {{ color: {TEXT}; }}
QTabBar::tab:selected {{ background: {BG}; color: {ACCENT}; border-top: 2px solid {ACCENT}; }}
QProgressBar {{
    background: {FIELD}; border: 1px solid #484848; border-radius: 4px;
    text-align: center; color: {TEXT}; min-height: 18px;
}}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}
QPlainTextEdit {{ background: {BLACK}; border: 1px solid {LINE}; }}
QFrame#busy {{ background: #2a2118; border: 1px solid {ACCENT}; border-radius: 6px; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#title {{ color: {ACCENT}; font-weight: 600; }}
QStatusBar {{ background: {BLACK}; color: #bdbdbd; }}
QToolTip {{ background: {FIELD}; color: {TEXT}; border: 1px solid {ACCENT}; }}
QSplitter::handle {{ background: {BG}; }}
"""


def qcolor(value: str) -> QColor:
    """A colour from "#rrggbb" or "#rrggbbaa" (alpha last, as in CSS; Qt itself wants it first)."""
    v = value.strip()
    if len(v) == 9 and v.startswith("#"):
        v = "#" + v[7:9] + v[1:7]
    c = QColor(v)
    if not c.isValid():
        raise ValueError(f"{value!r} is not a colour; use \"#rrggbb\" or \"#rrggbbaa\"")
    return c


def apply(app: QApplication, extra_sheet: str = "") -> None:
    """The theme, on the whole application. `extra_sheet`: the app's own style rules, added last."""
    app.setStyle("Fusion")
    pal = QPalette()
    for role, colour in [
        (QPalette.ColorRole.Window, BG), (QPalette.ColorRole.WindowText, TEXT),
        (QPalette.ColorRole.Base, "#222222"), (QPalette.ColorRole.AlternateBase, "#282828"),
        (QPalette.ColorRole.Text, TEXT), (QPalette.ColorRole.Button, BUTTON),
        (QPalette.ColorRole.ButtonText, TEXT), (QPalette.ColorRole.Highlight, SELECT),
        (QPalette.ColorRole.HighlightedText, BLACK), (QPalette.ColorRole.ToolTipBase, FIELD),
        (QPalette.ColorRole.ToolTipText, TEXT), (QPalette.ColorRole.PlaceholderText, MUTED),
        (QPalette.ColorRole.Link, ACCENT), (QPalette.ColorRole.BrightText, ACCENT),
    ]:
        pal.setColor(role, QColor(colour))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor(DISABLED))
    app.setPalette(pal)
    app.setStyleSheet(SHEET + extra_sheet)


# =========================================================================================== the app


@dataclass
class AppInfo:
    """Everything app-specific the shared parts need."""
    name: str                        # "PDF Drawing Set": window title, log folder, About, error dialogs
    version: str
    description: str                 # one or two sentences, for the About box
    package: str                     # the Python distribution (pyproject name): author, logger name
    source_url: str = ""             # the repository; User guide and Report a problem derive from it
    icon: Path | None = None         # .ico: window, taskbar
    about_icon: Path | None = None   # bigger artwork for the About box (an .svg is best); default: icon
    licence_name: str = ""           # "GNU Affero General Public License, version 3"
    licence_url: str = ""
    licence_file: Path | None = None  # the full text, opened by About > Licence…
    free_software: bool = False      # GPL-family notice: "free software: you can redistribute it…"
    copyright_year: int = datetime.now().year
    author: str | None = None        # default: the package metadata's author (pyproject authors)
    app_id: str = ""                 # Windows AppUserModelID: its own taskbar button; match the installer
    libraries: tuple[tuple[str, str, str], ...] = ()  # (label, module, version attribute) for About
    guide_url: str = ""              # default: source_url + "#readme"
    issues_url: str = ""             # default: source_url + "/issues"
    extra: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.source_url:
            self.guide_url = self.guide_url or self.source_url + "#readme"
            self.issues_url = self.issues_url or self.source_url + "/issues"
        if self.author is None:
            self.author = package_author(self.package)

    @property
    def log(self) -> logging.Logger:
        return logging.getLogger(f"{self.package}.gui")

    def log_dir(self) -> Path:
        """%LOCALAPPDATA%\\<name>\\logs"""
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / self.name / "logs"


def package_author(package: str) -> str:
    """The first author in the installed package's metadata (pyproject.toml's authors)."""
    try:
        from importlib.metadata import metadata
        md = metadata(package)
    except Exception:
        return ""
    name = md.get("Author") or ""
    if not name and md.get("Author-email"):  # "Name <email>" or just the email
        name = md["Author-email"].split("<")[0].strip().strip('"')
    return name


def open_path(path: Path | str) -> None:
    """Open a file or folder the way Explorer would."""
    os.startfile(path)  # type: ignore[attr-defined]  (Windows)


def open_url(url: str) -> None:
    QDesktopServices.openUrl(QUrl(url))


def set_taskbar_id(app_id: str) -> None:
    """Give the app its own taskbar button and icon instead of grouping under python.exe."""
    if app_id and sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        except (AttributeError, OSError):
            pass


def start_app(info: AppInfo, extra_sheet: str = "", log_folder: Path | None = None) -> QApplication:
    """Taskbar button, QApplication, icon, theme and log file. Then make the window and call
    install_excepthook(info, lambda: window)."""
    set_taskbar_id(info.app_id)
    app = QApplication.instance() or QApplication([sys.argv[0]])
    app.setApplicationName(info.package)
    app.setApplicationDisplayName(info.name)
    if info.icon is not None:
        app.setWindowIcon(QIcon(str(info.icon)))
    apply(app, extra_sheet)
    setup_logging(info, log_folder)
    return app


# =========================================================================================== logging, errors


class _LogStream(io.TextIOBase):
    def __init__(self, log: logging.Logger, level: int):
        self.log, self.level = log, level

    def write(self, s: str) -> int:
        if s.strip():
            self.log.log(self.level, s.rstrip())
        return len(s)


def setup_logging(info: AppInfo, folder: Path | None = None) -> Path | None:
    """Log to <folder>\\<package>-gui.log (three files of 1 MB at most) and record hard crashes in
    crash.log. Returns the log file, or None if it can't be written."""
    folder = folder or info.log_dir()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{info.package}-gui.log"
        handler = logging.handlers.RotatingFileHandler(path, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    except OSError:
        return None
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(message)s"))
    root = logging.getLogger(info.package)
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    # The installed app has no console: anything printed would be lost (or fail), so keep it.
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, _LogStream(info.log, logging.WARNING if name == "stderr" else logging.INFO))
    try:  # a crash inside a C library takes Python down with it: at least leave a trace
        faulthandler.enable(open(folder / "crash.log", "a", encoding="utf-8"))  # noqa: SIM115 (kept open)
    except (OSError, RuntimeError, ValueError):
        pass
    info.log.info("%s %s started (Python %s, Qt %s, %s)", info.name, info.version, platform.python_version(),
                  qVersion(), platform.platform())
    return path


def error_report(info: AppInfo, exc_type, exc, tb) -> str:
    lines = "".join(traceback.format_exception(exc_type, exc, tb))
    return f"{info.name} {info.version}, Python {platform.python_version()}, {platform.platform()}\n\n{lines}"


def install_excepthook(info: AppInfo, parent_getter: Callable[[], QWidget | None],
                       opener: Callable[[Path], None] = open_path) -> None:
    """Show anything unexpected as a dialog (with a copyable report) and write it to the log,
    instead of the app failing silently."""
    showing = [False]

    def hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        report = error_report(info, exc_type, exc, tb)
        info.log.error("Unexpected error\n%s", report)
        if showing[0] or QGuiApplication.instance() is None:
            return
        showing[0] = True
        try:
            show_error(info, parent_getter(), report, opener)
        finally:
            showing[0] = False

    sys.excepthook = hook


def show_error(info: AppInfo, parent: QWidget | None, report: str,
               opener: Callable[[Path], None] = open_path) -> None:
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Critical)
    box.setWindowTitle(f"{info.name}: something went wrong")
    box.setText("Something went wrong. The details are below and in the log file.")
    box.setInformativeText("You can carry on, but if it happens again, copy the details and report it"
                           + (" (Help > Report a problem)." if info.issues_url else "."))
    box.setDetailedText(report)
    copy = box.addButton("Copy details", QMessageBox.ButtonRole.ActionRole)
    logs = box.addButton("Open log folder", QMessageBox.ButtonRole.ActionRole)
    box.addButton(QMessageBox.StandardButton.Close)
    box.exec()
    if box.clickedButton() is copy:
        QGuiApplication.clipboard().setText(report)
    elif box.clickedButton() is logs:
        opener(info.log_dir())


# =========================================================================================== About


def library_versions(info: AppInfo) -> list[tuple[str, str]]:
    out = [("Python", platform.python_version()), ("Qt", qVersion())]
    for label_, module, attr in (("PySide6", "PySide6", "__version__"), *info.libraries):
        try:
            mod = __import__(module)
            out.append((label_, str(getattr(mod, attr))))
        except Exception:
            pass
    return out


class AboutDialog(QDialog):
    """Name, version, description, copyright, licence notice with no-warranty, source link,
    library versions; Licence… opens the full text."""

    def __init__(self, info: AppInfo, parent: QWidget | None = None, opener: Callable[[Path], None] = open_path):
        super().__init__(parent)
        self.setWindowTitle(f"About {info.name}")
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        pic = QLabel()
        art = info.about_icon or info.icon
        pm = QPixmap(str(art)) if art else QPixmap()
        if not pm.isNull():
            pic.setPixmap(pm.scaled(72, 72, Qt.AspectRatioMode.KeepAspectRatio,
                                    Qt.TransformationMode.SmoothTransformation))
        pic.setAlignment(Qt.AlignmentFlag.AlignTop)
        top.addWidget(pic)
        parts = [f"<h2 style='margin:0'>{html.escape(info.name)}</h2>",
                 f"<p>Version {html.escape(info.version)}</p>",
                 f"<p>{html.escape(info.description)}</p>",
                 f"<p>Copyright © {info.copyright_year}{' ' + html.escape(info.author) if info.author else ''}</p>"]
        if info.licence_name:
            name = (f"<a href='{info.licence_url}'>{html.escape(info.licence_name)}</a>" if info.licence_url
                    else html.escape(info.licence_name))
            lead = ("This program is free software: you can redistribute it and/or modify it under the terms of "
                    f"the {name}." if info.free_software else f"Licensed under the {name}.")
            parts.append(f"<p>{lead} It comes with <b>absolutely no warranty</b>.</p>")
        if info.source_url:
            parts.append(f"<p>Source code: <a href='{info.source_url}'>"
                         f"{html.escape(info.source_url.removeprefix('https://'))}</a></p>")
        self.text = QLabel("".join(parts))
        self.text.setWordWrap(True)
        self.text.setOpenExternalLinks(True)
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        self.text.setMinimumWidth(420)
        top.addWidget(self.text, 1)
        v.addLayout(top)
        libs = label("Built with " + ", ".join(f"{n} {ver}" for n, ver in library_versions(info)), "muted",
                     selectable=True)
        libs.setWordWrap(True)
        v.addWidget(libs)
        self.versions = libs.text()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        if info.licence_file is not None and info.licence_file.is_file():
            show = QPushButton("Licence…")
            show.clicked.connect(lambda: opener(info.licence_file))
            buttons.addButton(show, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.rejected.connect(self.reject)
        v.addWidget(buttons)


# =========================================================================================== menus


def action(menu: QMenu, parent: QWidget, text: str, slot: Callable[[], object], shortcut: str | None = None,
           tip: str = "") -> QAction:
    """A menu item; its shortcut shows beside it in the menu (so don't also make a QShortcut)."""
    a = QAction(text, parent)
    if shortcut:
        a.setShortcut(QKeySequence(shortcut))
    if tip:
        a.setStatusTip(tip)
    a.triggered.connect(lambda _checked=False: slot())
    menu.addAction(a)
    return a


def add_help_menu(window: QMainWindow, info: AppInfo, show_about: Callable[[], object],
                  opener: Callable[[Path], None] = open_path) -> QMenu:
    """Help: User guide (F1), Report a problem…, Open log folder, About <name>."""
    h = window.menuBar().addMenu("&Help")
    if info.guide_url:
        action(h, window, "&User guide", lambda: open_url(info.guide_url), "F1")
    if info.issues_url:
        action(h, window, "&Report a problem…", lambda: open_url(info.issues_url))
    action(h, window, "Open &log folder", lambda: opener(info.log_dir()),
           tip="Where the app writes what it did, and any errors")
    h.addSeparator()
    action(h, window, f"&About {info.name}", show_about)
    return h


# =========================================================================================== widgets


def label(text: str = "", name: str | None = None, selectable: bool = False) -> QLabel:
    """name: "muted" (grey), "title" (orange, bold), or your own style-sheet name."""
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    if selectable:
        lb.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return lb


def heading(text: str, scale: float = 1.8) -> QLabel:
    """A big orange page heading."""
    lb = label(text, "title")
    f = lb.font()
    f.setPointSizeF(f.pointSizeF() * scale)
    lb.setFont(f)
    return lb


class ElidedLabel(QLabel):
    """A one-line label that shortens long text in the middle rather than widening its window."""

    def __init__(self, text: str = "", name: str | None = None):
        super().__init__(text)
        if name:
            self.setObjectName(name)
        self.setMinimumWidth(40)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        text = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideMiddle, self.width())
        p.drawText(self.rect(), int(self.alignment()), text)


def table(headers: list[str], stretch: int) -> QTableWidget:
    """Read-only rows, whole-row selection, no grid; column `stretch` takes the spare width."""
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(24)
    t.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    t.setWordWrap(False)
    t.setShowGrid(False)
    h = t.horizontalHeader()
    h.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    h.setSectionResizeMode(stretch, QHeaderView.ResizeMode.Stretch)
    h.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    return t


def item(text, tint: QColor | None = None, bold: bool = False, right: bool = False,
         colour: str | None = None, tip: str | None = None) -> QTableWidgetItem:
    """A table cell. tint: row background (text stays light); colour: text colour, e.g. MUTED."""
    it = QTableWidgetItem("" if text is None else str(text))
    it.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
    if tint is not None:
        it.setBackground(QBrush(tint))
        it.setForeground(QBrush(QColor(TEXT)))
    if colour:
        it.setForeground(QBrush(QColor(colour)))
    if bold:
        f = it.font()
        f.setBold(True)
        it.setFont(f)
    if right:
        it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    if tip:
        it.setToolTip(tip)
    return it


def fit_columns(t: QTableWidget) -> None:
    """Size every column to its contents (plus padding; Qt under-measures bold text), once filled.
    Columns stay draggable."""
    t.resizeColumnsToContents()
    h = t.horizontalHeader()
    for i in range(t.columnCount()):
        if h.sectionResizeMode(i) != QHeaderView.ResizeMode.Stretch:
            t.setColumnWidth(i, t.columnWidth(i) + 18)


def combo_delegate(box) -> None:
    """Let the style sheet colour a combo box's drop-down items (see SHEET)."""
    from PySide6.QtWidgets import QStyledItemDelegate
    box.setItemDelegate(QStyledItemDelegate(box))


class LogView(QPlainTextEdit):
    """The window's log: one line per message with a time stamp, coloured by kind, and each
    message also written to the log file (through `logger`).

    kind: info, job (orange, bold: a job starts), step (grey: a timed step), done (green),
    warn (amber) or error (red, bold). By default worked out from the text: "ERROR…" and
    "WARNING…" lines."""

    COLOURS = {"job": ACCENT, "step": MUTED, "done": OK, "warn": WARN, "error": ERROR}

    def __init__(self, logger: logging.Logger | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.logger = logger
        self.setReadOnly(True)
        self.setMaximumBlockCount(5000)
        self.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))

    def add(self, text: str, kind: str | None = None) -> None:
        if kind is None:
            kind = ("error" if text.startswith(("ERROR", "Unexpected error")) else
                    "warn" if text.startswith("WARNING") else "info")
        if self.logger is not None:
            self.logger.log({"warn": logging.WARNING, "error": logging.ERROR}.get(kind, logging.INFO), "%s", text)
        colour = self.COLOURS.get(kind, TEXT)
        stamp = datetime.now().strftime("%H:%M:%S")
        for i, line in enumerate(text.splitlines() or [""]):
            body = re.sub(r" {2,}", lambda m: "&nbsp;" * len(m.group()), html.escape(line))
            weight = "font-weight:600;" if kind in ("job", "error") else ""
            self.appendHtml(
                f'<span style="color:{MUTED}">{stamp if i == 0 else "&nbsp;" * len(stamp)}</span>'
                f'&nbsp;&nbsp;<span style="color:{colour};{weight}">{body}</span>')


class BusyPanel(QFrame):
    """Shown while a long job runs: its title, the elapsed time, a progress bar (counting when it
    can, moving otherwise) and the current step. start(), progress(), stop()."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("busy")
        v = QVBoxLayout(self)
        head = QHBoxLayout()
        self.title = label("", "title")
        f = self.title.font()
        f.setPointSizeF(f.pointSizeF() * 1.15)
        self.title.setFont(f)
        self.time = QLabel("")
        head.addWidget(self.title, 1)
        head.addWidget(self.time)
        v.addLayout(head)
        self.bar = QProgressBar()
        self.bar.setTextVisible(True)
        v.addWidget(self.bar)
        self.step = QLabel("")
        self.step.setWordWrap(True)
        v.addWidget(self.step)
        self._clock = QElapsedTimer()
        self._ticker = QTimer(self)
        self._ticker.setInterval(500)
        self._ticker.timeout.connect(self._tick)
        self.setVisible(False)

    def start(self, what: str) -> None:
        self.title.setText(what + "…")
        self.step.setText("Starting")
        self.bar.setRange(0, 0)  # moving bar until there is something to count
        self.time.setText("")
        self._clock.start()
        self._ticker.start()
        self.setVisible(True)
        if QApplication.overrideCursor() is None:
            QApplication.setOverrideCursor(Qt.CursorShape.BusyCursor)

    def progress(self, step: str, done: int = 0, total: int = 0, unit: str = "page") -> None:
        self.step.setText(step)
        if total > 0:
            self.bar.setRange(0, total)
            self.bar.setValue(min(done + 1, total))
            self.bar.setFormat(f"{unit} %v of %m" if unit else "%v of %m")
        else:
            self.bar.setRange(0, 0)

    def stop(self) -> None:
        self._ticker.stop()
        self.setVisible(False)
        while QApplication.overrideCursor() is not None:
            QApplication.restoreOverrideCursor()

    def _tick(self) -> None:
        secs = self._clock.elapsed() // 1000
        self.time.setText(f"{secs // 60}:{secs % 60:02d}")


class StartPage(QWidget):
    """The page before anything is open: a heading, what the app is for, the ways in (add_choice:
    a big button with a sentence beside it) and recent items as cards (set_recent). Clicking a
    card emits recent_chosen(data)."""

    recent_chosen = Signal(object)

    def __init__(self, title: str, text: str, recent_title: str = "Recent", parent: QWidget | None = None):
        super().__init__(parent)
        outer = QHBoxLayout(self)
        self.column = QVBoxLayout()
        self.column.setSpacing(10)
        outer.addStretch(1)
        outer.addLayout(self.column, 3)
        outer.addStretch(1)
        col = self.column
        col.addStretch(1)
        col.addWidget(heading(title))
        about = QLabel(text)
        about.setWordWrap(True)
        col.addWidget(about)
        col.addSpacing(10)
        self._choices = QVBoxLayout()
        self._choices.setSpacing(10)
        col.addLayout(self._choices)
        col.addSpacing(10)
        self.recent_label = label(recent_title, "title")
        col.addWidget(self.recent_label)
        # Each recent item is a card: its name, its path, and "Open"; the card lights up under the
        # mouse and the pointer becomes a hand, so it reads as something to click.
        self.recent = QListWidget()
        self.recent.setObjectName("recent")
        self.recent.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.recent.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.recent.setMouseTracking(True)
        self.recent.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
        self.recent.itemClicked.connect(lambda it: self.recent_chosen.emit(it.data(Qt.ItemDataRole.UserRole)))
        col.addWidget(self.recent)
        col.addStretch(1)
        self.set_recent([])

    def add_choice(self, text: str, blurb: str, accent: bool = False) -> QPushButton:
        button = QPushButton(text)
        if accent:
            button.setObjectName("accent")
        f = button.font()
        f.setPointSizeF(f.pointSizeF() * 1.2)
        button.setFont(f)
        button.setMinimumHeight(44)
        button.setMinimumWidth(200)
        row = QHBoxLayout()
        row.addWidget(button)
        lb = QLabel(blurb)
        lb.setWordWrap(True)
        row.addWidget(lb, 1)
        self._choices.addLayout(row)
        return button

    def set_recent(self, entries: Iterable[tuple[str, str, object]]) -> None:
        """entries: (name, path, data); data comes back in recent_chosen."""
        self.recent.clear()
        for name, path, data in entries:
            it = QListWidgetItem()
            it.setData(Qt.ItemDataRole.UserRole, data)
            it.setData(Qt.ItemDataRole.AccessibleTextRole, f"Open {name}, {path}")
            it.setToolTip(f"Open {path}")
            card = recent_card(name, path)
            it.setSizeHint(QSize(0, card.sizeHint().height()))  # as wide as the list, no wider
            self.recent.addItem(it)
            self.recent.setItemWidget(it, card)
        has = self.recent.count() > 0
        if has:  # tall enough for every item, no taller
            rows = sum(self.recent.item(i).sizeHint().height() + 6 for i in range(self.recent.count()))
            self.recent.setFixedHeight(rows + 2 * self.recent.frameWidth() + 4)
        self.recent.setVisible(has)
        self.recent_label.setVisible(has)


def recent_card(name: str, path: str) -> QWidget:
    card = QWidget()
    card.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)  # clicks go to the list
    card.setStyleSheet("background: transparent;")
    h = QHBoxLayout(card)
    h.setContentsMargins(12, 7, 12, 7)
    text = QVBoxLayout()
    text.setSpacing(1)
    title = label(name, "recentName")
    f = title.font()
    f.setPointSizeF(f.pointSizeF() * 1.1)
    title.setFont(f)
    text.addWidget(title)
    text.addWidget(ElidedLabel(path, "recentPath"))  # long paths shortened in the middle
    h.addLayout(text, 1)
    h.addWidget(label("Open  ›", "recentOpen"))
    return card
