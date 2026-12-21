# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

"""The runner window: open a project, then Preview, Build and check the output.

Everything here is presentation; the work is done by the same library calls the CLI uses,
run on a background thread so the window stays responsive during a build.
"""

from __future__ import annotations

import html
import logging
import os
import re
import sys
import time
import traceback
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QElapsedTimer, QSettings, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtCore import QUrl
from PySide6.QtGui import QAction, QBrush, QColor, QDesktopServices, QFontDatabase, QIcon, QKeySequence, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QListWidget, QListWidgetItem, QMainWindow, QPlainTextEdit, QProgressBar, QPushButton, QSizePolicy,
    QSplitter,
    QStackedWidget, QStyledItemDelegate, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from .. import DsetError, __version__, freshness, recipe as recipe_mod, recipe_edit, sources
from ..assemble import PRIMARY, Plan, build, display_title, plan
from ..recipe import Anchor, Recipe
from ..sheetindex import Report, compare
from . import style, support
from .editor import SettingsDialog, SourceDialog

MAX_RECENT = 10
START_TEXT = (
    "Combines the Revit sheet export with the consultants' PDFs into one drawing set, in sheet order, "
    "with bookmarks and page labels, and checks it against the sheet index on the cover.\n\n"
    "Each drawing set is a project: a small file ending in .dset.yaml that says which PDFs to use, where "
    "each goes in the set, and where the combined PDF is saved. The PDFs stay where they are; when a "
    "consultant sends a new revision, drop it in their folder and build again."
)
INK = QColor(style.TEXT)  # text on tinted rows
PROBLEM = style.qcolor(style.PROBLEM)
NOT_CHECKED = ("Nothing checked yet. Build the set, or choose a PDF above and click Check, to compare the "
               "cover's Revit sheet index with the PDF bookmarks.")


# --------------------------------------------------------------------------- background jobs


@dataclass
class Built:
    plan: Plan
    path: Path
    seconds: float
    report: Report | None  # check of the new build
    report_error: str | None


def do_preview(recipe_path: Path, progress=None) -> Plan:
    return plan(recipe_mod.load(recipe_path), progress=progress)


def do_build(recipe_path: Path, progress=None) -> Built:
    t0 = time.time()
    p = plan(recipe_mod.load(recipe_path), progress=progress)
    out = build(p, progress=progress)
    seconds = time.time() - t0
    if progress:
        progress(f"Checking the sheets of {out.name}", 0, 0)
    try:
        return Built(p, out, seconds, compare(out), None)
    except DsetError as e:
        return Built(p, out, seconds, None, str(e))


def do_sheets(target: Path, master: bool = False, progress=None) -> Report:
    path = recipe_mod.sheets_target(target, master)
    if progress:
        progress(f"Checking the sheets of {path.name}", 0, 0)
    return compare(path)


class Task(QThread):
    """Runs fn(*args, progress=…) off the GUI thread; reports progress, then the result or a
    readable error."""

    succeeded = Signal(object)
    failed = Signal(str)
    # step, done, total (0 = can't be counted), when (time.monotonic() on this thread: the PDF
    # libraries can hold up the GUI thread, so times measured there would be wrong)
    progress = Signal(str, int, int, float)

    def __init__(self, fn: Callable, *args, parent=None):
        super().__init__(parent)
        self._fn, self._args = fn, args
        self.started_at = self.ended_at = time.monotonic()

    def run(self) -> None:
        self.started_at = time.monotonic()
        report = lambda step, done, total: self.progress.emit(step, done, total, time.monotonic())
        try:
            result = self._fn(*self._args, progress=report)
        except DsetError as e:
            self.ended_at = time.monotonic()
            self.failed.emit(f"ERROR: {e}")
            return
        except Exception:
            self.ended_at = time.monotonic()
            self.failed.emit("Unexpected error:\n" + traceback.format_exc())
            return
        self.ended_at = time.monotonic()
        self.succeeded.emit(result)


# --------------------------------------------------------------------------- helpers


def project_name(recipe_path: Path) -> str:
    """What to call the project: the recipe's `name:`, else its address, else its folder."""
    try:
        return recipe_mod.load(recipe_path).name
    except Exception:  # a broken or missing recipe still needs a label
        return recipe_edit.project_folder_name(Path(recipe_path).parent)


placement = recipe_mod.placement_words  # an insert's position in words


def relative_folder(folder: Path, base: Path) -> str:
    """Where `folder` is, said from the project folder: 'project folder', 'project folder\\T24',
    '2 folders up', '2 folders up\\Structural'; a folder far away (or on another drive) in full."""
    try:
        rel = Path(os.path.relpath(folder, base))
    except ValueError:  # another drive
        return str(folder)
    parts = rel.parts
    if parts in ((), (".",)):
        return "project folder"
    ups = 0
    while ups < len(parts) and parts[ups] == "..":
        ups += 1
    if ups > 2:  # further away than that, the full path says more
        return str(folder)
    head = "project folder" if ups == 0 else ("1 folder up" if ups == 1 else f"{ups} folders up")
    return "\\".join((head, *parts[ups:]))


def source_tints(r: Recipe) -> dict[str, QColor | None]:
    """The colour each source gets in the tables, by name; set in style.py (SOURCE COLOURS)."""
    revit = style.REVIT_EXPORT_COLOUR
    tints: dict[str, QColor | None] = {PRIMARY: style.qcolor(revit) if revit else None}
    others = 0
    for ins in r.inserts:
        tints[ins.name] = style.qcolor(style.consultant_colour(ins.name, others))
        if not style.is_listed(ins.name):
            others += 1
    return tints


def _stamp(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")


def _fresh_item(f) -> QTableWidgetItem:
    """Input files' "Since last build" cell: new / unchanged / OLDER, plus warnings."""
    if f is None:
        return _item("")
    words = {"new": "new", "unchanged": "unchanged", "older": "OLDER", "": ""}[f.status]
    extra = (["being written?"] if f.writing else []) + (["newer file nearby"] if f.newer else [])
    text = "  ·  ".join([w for w in [words] if w] + extra)
    if f.status == "older" or f.newer:
        colour = style.ERROR
    elif f.writing:
        colour = style.WARN
    elif f.status == "new":
        colour = style.ORANGE
    else:
        colour = style.MUTED
    tip = "\n".join([f.detail] + [w for w in f.warnings if w != f.detail]) or None
    return _item(text, bold=f.status in ("new", "older") or bool(extra), colour=colour, tip=tip)


def _item(text, tint: QColor | None = None, bold: bool = False, right: bool = False,
          colour: str | None = None, tip: str | None = None) -> QTableWidgetItem:
    it = QTableWidgetItem("" if text is None else str(text))
    it.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
    if tint is not None:
        it.setBackground(QBrush(tint))
        it.setForeground(QBrush(INK))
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


def _table(headers: list[str], stretch: int) -> QTableWidget:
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


def _fit_columns(t: QTableWidget) -> None:
    """Size every column to its contents (plus padding; Qt under-measures bold text), once filled.
    Columns stay draggable."""
    t.resizeColumnsToContents()
    h = t.horizontalHeader()
    for i in range(t.columnCount()):
        if h.sectionResizeMode(i) != QHeaderView.ResizeMode.Stretch:
            t.setColumnWidth(i, t.columnWidth(i) + 18)


class _ElidedLabel(QLabel):
    """A one-line label that shortens long text in the middle rather than widening its window."""

    def __init__(self, text: str, name: str):
        super().__init__(text)
        self.setObjectName(name)
        self.setMinimumWidth(40)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        text = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideMiddle, self.width())
        p.drawText(self.rect(), int(self.alignment()), text)


def _label(text: str = "", name: str | None = None, selectable: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    if selectable:
        lb.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return lb


def _open_file(path: Path) -> None:
    os.startfile(path)  # type: ignore[attr-defined]  (Windows)


# --------------------------------------------------------------------------- window


class MainWindow(QMainWindow):
    def __init__(self, settings: QSettings | None = None):
        super().__init__()
        self.settings = settings or QSettings("dset", "dset")
        self.recipe_path: Path | None = None
        self._undo: list[tuple[Path, bytes, str]] = []  # (recipe path, its bytes, what changed) before each edit
        self.task: Task | None = None
        self.report: Report | None = None
        self.plan: Plan | None = None  # the last preview or build
        self.opener: Callable[[Path], None] = _open_file  # replaced in tests

        self._job = ""
        self._step: str | None = None
        self._step_total = 0
        self._step_at = 0.0

        self.setWindowTitle(f"PDF Drawing Set {__version__}")
        self.setAcceptDrops(True)
        self._build_ui()
        self._load_recent()
        geo = self.settings.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        else:
            self.resize(1250, 900)
        self._set_busy(False)

    # ----------------------------------------------------------------- layout

    def _build_ui(self) -> None:
        central = QWidget()
        v = QVBoxLayout(central)
        v.setSpacing(8)

        row = QHBoxLayout()
        row.addWidget(_label("Project", "title"))
        self.project_box = QComboBox()
        self.project_box.setMinimumWidth(480)
        self.project_box.setItemDelegate(QStyledItemDelegate(self.project_box))  # so the list's highlight follows the style sheet
        self.project_box.activated.connect(self._recent_chosen)
        row.addWidget(self.project_box, 1)
        self.open_btn = QPushButton("Open project…")
        self.open_btn.setToolTip("Open a project file (.dset.yaml) you made before (Ctrl+O)")
        self.open_btn.clicked.connect(lambda: self.choose_project())
        row.addWidget(self.open_btn)
        self.new_btn = QPushButton("New project…")
        self.new_btn.setToolTip("Start a project from a folder of PDFs: it finds the Revit export and the "
                                "consultants' sets and writes the project file there (Ctrl+N)")
        self.new_btn.clicked.connect(lambda: self.new_project())
        row.addWidget(self.new_btn)
        v.addLayout(row)

        work = QWidget()
        wv = QVBoxLayout(work)
        wv.setContentsMargins(0, 0, 0, 0)
        wv.setSpacing(8)

        acts = QHBoxLayout()
        self.preview_btn = QPushButton("Preview")
        self.preview_btn.setToolTip("Show the final page order without writing anything (F5)")
        self.preview_btn.clicked.connect(self.preview)
        self.build_btn = QPushButton("Build")
        self.build_btn.setObjectName("accent")
        self.build_btn.setToolTip("Build the combined PDF into the output folder, then check it (Ctrl+B)")
        self.build_btn.clicked.connect(self.build)
        self.open_after = QCheckBox("Open when built")
        self.open_after.setChecked(self.settings.value("open_after", False, type=bool))
        self.open_after.toggled.connect(lambda on: self.settings.setValue("open_after", on))
        for w in (self.preview_btn, self.build_btn, self.open_after):
            acts.addWidget(w)
        acts.addSpacing(16)
        # Stale-file warnings, from Input files' "Since last build" column: one line, details on hover.
        self.stale_label = QLabel("")
        self.stale_label.setStyleSheet(f"color: {style.ERROR}; font-weight: bold;")
        self.stale_label.setVisible(False)
        acts.addWidget(self.stale_label)
        acts.addStretch(1)
        wv.addLayout(acts)

        # Input files: one row per source PDF, editable (double-click a row, or the buttons below).
        inputs = QGroupBox("Input files")
        iv = QVBoxLayout(inputs)
        where = QHBoxLayout()
        where.addWidget(_label("Project folder", "muted"))
        self.project_folder_label = _label("-", selectable=True)
        self.project_folder_label.setToolTip(
            "The folder that holds the project file (.dset.yaml). File patterns in the project are looked "
            "for from here; the Folder column below says where each file is found, relative to it.")
        where.addWidget(self.project_folder_label, 1)
        self.project_open_btn = QPushButton("Open")
        self.project_open_btn.setToolTip("Open the project folder in Explorer")
        self.project_open_btn.clicked.connect(
            lambda: self.recipe_path is not None and self.opener(self.recipe_path.parent))
        where.addWidget(self.project_open_btn)
        iv.addLayout(where)
        self.inputs_hint = _label("", "muted")
        self.inputs_hint.setVisible(False)
        iv.addWidget(self.inputs_hint)
        self.inputs_table = _table(["Source", "File", "Folder", "Placement", "Pages", "Sheet numbers from",
                                    "Modified", "Since last build"], stretch=1)
        # Always tall enough for every file: no scrollbars; long names are shortened in the middle
        # (the full path is in the tooltip).
        self.inputs_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.inputs_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.inputs_table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.inputs_table.setVisible(False)
        self.inputs_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.inputs_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.inputs_table.cellDoubleClicked.connect(lambda row, _col: self.edit_source(row))
        self.inputs_table.itemSelectionChanged.connect(self._update_edit_buttons)
        iv.addWidget(self.inputs_table)
        edits = QHBoxLayout()
        self.edit_btn = QPushButton("Edit…")
        self.edit_btn.setToolTip("Change the selected source: its folder, file pattern, pages and placement "
                                 "(or double-click the row)")
        self.edit_btn.clicked.connect(lambda: self.edit_source())
        self.add_btn = QPushButton("Add consultant…")
        self.add_btn.setToolTip("Add a consultant set to the recipe")
        self.add_btn.clicked.connect(lambda: self.add_source())
        self.remove_btn = QPushButton("Remove")
        self.remove_btn.setToolTip("Take the selected consultant set out of the recipe (its PDF is not touched)")
        self.remove_btn.clicked.connect(lambda: self.remove_source())
        self.up_btn = QPushButton("Move up")
        self.down_btn = QPushButton("Move down")
        for b in (self.up_btn, self.down_btn):
            b.setToolTip("Consultant sets are placed in this order; it matters when two go at the same place")
        self.up_btn.clicked.connect(lambda: self.move_source(-1))
        self.down_btn.clicked.connect(lambda: self.move_source(1))
        self.settings_btn = QPushButton("Project settings…")
        self.settings_btn.setToolTip("Address, output file name, bookmarks and page labels")
        self.settings_btn.clicked.connect(lambda: self.edit_settings())
        for b in (self.edit_btn, self.add_btn, self.remove_btn, self.up_btn, self.down_btn):
            edits.addWidget(b)
        edits.addStretch(1)
        edits.addWidget(self.settings_btn)
        iv.addLayout(edits)
        wv.addWidget(inputs)

        output = QGroupBox("Output")
        og = QGridLayout(output)
        og.setColumnStretch(1, 1)
        og.addWidget(_label("Folder", "muted"), 0, 0)
        self.output_label = _label("-", selectable=True)
        og.addWidget(self.output_label, 0, 1)
        self.output_choose_btn = QPushButton("Choose…")
        self.output_choose_btn.setToolTip("Pick where builds are written; saved in the project's recipe")
        self.output_choose_btn.clicked.connect(lambda: self.choose_output_folder())
        self.output_open_btn = QPushButton("Open")
        self.output_open_btn.setToolTip("Open the output folder in Explorer")
        self.output_open_btn.clicked.connect(self.open_output_folder)
        og.addWidget(self.output_choose_btn, 0, 2)
        og.addWidget(self.output_open_btn, 0, 3)
        og.addWidget(_label("Next build", "muted"), 1, 0)
        self.next_label = _label("-", selectable=True)
        og.addWidget(self.next_label, 1, 1, 1, 3)
        og.addWidget(_label("Last build", "muted"), 2, 0)
        self.newest_label = _label("-", selectable=True)
        og.addWidget(self.newest_label, 2, 1)
        self.newest_btn = QPushButton("Open last build")
        self.newest_btn.setObjectName("accent")
        self.newest_btn.setToolTip("Open the most recent build in your PDF viewer")
        self.newest_btn.clicked.connect(self.open_newest)
        og.addWidget(self.newest_btn, 2, 2)
        self.check_last_btn = QPushButton("Check")
        self.check_last_btn.setToolTip("Compare the last build's PDF bookmarks with the Revit sheet index")
        self.check_last_btn.clicked.connect(lambda: self.check_sheets(master=False))
        og.addWidget(self.check_last_btn, 2, 3)
        wv.addWidget(output)

        self.busy_panel = QFrame()
        self.busy_panel.setObjectName("busy")
        bp = QVBoxLayout(self.busy_panel)
        head = QHBoxLayout()
        self.busy_title = _label("", "title")
        f = self.busy_title.font()
        f.setPointSizeF(f.pointSizeF() * 1.15)
        self.busy_title.setFont(f)
        self.busy_time = QLabel("")
        head.addWidget(self.busy_title, 1)
        head.addWidget(self.busy_time)
        bp.addLayout(head)
        self.busy_bar = QProgressBar()
        self.busy_bar.setTextVisible(True)
        bp.addWidget(self.busy_bar)
        self.busy_step = QLabel("")
        self.busy_step.setWordWrap(True)
        bp.addWidget(self.busy_step)
        self.busy_panel.setVisible(False)
        wv.addWidget(self.busy_panel)
        self._clock = QElapsedTimer()
        self._ticker = QTimer(self)
        self._ticker.setInterval(500)
        self._ticker.timeout.connect(self._tick)

        self.tabs = QTabWidget()
        self.pages_table = _table(["#", "Sheet", "Title", "Source", "Source page", "Size"], stretch=2)
        self.tabs.addTab(self.pages_table, "Page order")

        check_tab = QWidget()
        sv = QVBoxLayout(check_tab)
        sv.setContentsMargins(6, 6, 6, 6)
        bar = QHBoxLayout()
        bar.addWidget(_label("Check", "muted"))
        self.check_target = QComboBox()
        self.check_target.setItemDelegate(QStyledItemDelegate(self.check_target))
        for data in ("build", "revit", "pdf"):
            self.check_target.addItem("", data)
        self.check_target.setMinimumWidth(420)
        self.check_target.currentIndexChanged.connect(lambda _i: self._update_check_button())
        self.check_target.activated.connect(lambda _i: setattr(self, "_check_auto", False))  # the user chose
        bar.addWidget(self.check_target, 1)
        self.check_btn = QPushButton("Check")
        self.check_btn.setToolTip("Compare the chosen PDF's bookmarks with the cover's Revit sheet index (Ctrl+K). "
                                  "Dropping a PDF on the window checks it too.")
        self.check_btn.clicked.connect(self.run_check)
        bar.addWidget(self.check_btn)
        sv.addLayout(bar)
        top = QHBoxLayout()
        self.report_label = QLabel(NOT_CHECKED)
        self.report_label.setWordWrap(True)
        top.addWidget(self.report_label, 1)
        self.problems_only = QCheckBox("Problems only")
        self.problems_only.toggled.connect(self._filter_report)
        top.addWidget(self.problems_only)
        sv.addLayout(top)
        self.sheets_table = _table(["Sheet", "Revit sheet index", "PDF bookmark", "PDF page", "Status"], stretch=1)
        sv.addWidget(self.sheets_table)
        self.tabs.addTab(check_tab, "Check output")

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(5000)
        self.log_view.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))

        wv.addWidget(self.tabs, 1)

        self.stack = QStackedWidget()
        self.start_page = self._build_start_page()
        self.stack.addWidget(self.start_page)
        self.stack.addWidget(work)
        self.work_page = work

        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.stack)
        split.addWidget(self.log_view)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        v.addWidget(split, 1)
        self.setCentralWidget(central)

        self.status_label = QLabel("")
        self.statusBar().addWidget(self.status_label, 1)

        self._build_menus()

    def _build_menus(self) -> None:
        """File, Build and Help. The shortcuts live here, so the menus show them."""
        bar = self.menuBar()

        def act(menu, text: str, slot, shortcut: str | None = None, tip: str = "") -> QAction:
            a = QAction(text, self)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            if tip:
                a.setStatusTip(tip)
            a.triggered.connect(lambda _checked=False: slot())
            menu.addAction(a)
            return a

        f = bar.addMenu("&File")
        self.act_new = act(f, "&New project…", self.new_project, "Ctrl+N", "Start a project from a folder of PDFs")
        self.act_open = act(f, "&Open project…", self.choose_project, "Ctrl+O", "Open a .dset.yaml project file")
        self.recent_menu = f.addMenu("Open &recent")
        self.act_close = act(f, "&Close project", self.close_project, "Ctrl+W", "Back to the start page")
        f.addSeparator()
        self.act_settings = act(f, "Project &settings…", self.edit_settings)
        f.addSeparator()
        act(f, "E&xit", self.close, "Alt+F4")

        e = bar.addMenu("&Edit")
        self.act_undo = act(e, "&Undo", self.undo, "Ctrl+Z", "Put the project file back as it was before the last change")

        b = bar.addMenu("&Build")
        self.act_preview = act(b, "&Preview", self.preview, "F5", "Show the final page order without writing anything")
        self.act_build = act(b, "&Build", self.build, "Ctrl+B", "Build the combined PDF, then check it")
        self.act_check = act(b, "&Check", self.run_check, "Ctrl+K", "Check the PDF chosen in Check output")
        b.addSeparator()
        self.act_open_last = act(b, "Open &last build", self.open_newest)
        self.act_open_folder = act(b, "Open output &folder", self.open_output_folder)

        h = bar.addMenu("&Help")
        act(h, "&User guide", lambda: self.open_url(support.GUIDE_URL), "F1", "The README, on GitHub")
        act(h, "&Report a problem…", lambda: self.open_url(support.ISSUES_URL), tip="GitHub issues")
        act(h, "Open &log folder", lambda: self.opener(support.log_dir()),
            tip="Where the app writes what it did, and any errors")
        h.addSeparator()
        act(h, f"&About {support.APP}", self.show_about)

        for m in (f, e, b):  # enabled like the matching buttons, checked as the menu opens
            m.aboutToShow.connect(self._sync_menus)

    def _sync_menus(self) -> None:
        idle = self.task is None
        for a, w in ((self.act_preview, self.preview_btn), (self.act_build, self.build_btn),
                     (self.act_check, self.check_btn), (self.act_open_last, self.newest_btn),
                     (self.act_open_folder, self.output_open_btn), (self.act_settings, self.settings_btn)):
            a.setEnabled(w.isEnabled() and idle)
        for a in (self.act_new, self.act_open):
            a.setEnabled(idle)
        self.act_close.setEnabled(idle and self.recipe_path is not None)
        self.act_undo.setEnabled(idle and bool(self._undo))
        self.act_undo.setText(f"&Undo: {self._undo[-1][2]}" if self._undo else "&Undo")
        self.recent_menu.setEnabled(idle and bool(self.recent_menu.actions()))

    def open_url(self, url: str) -> None:
        QDesktopServices.openUrl(QUrl(url))

    def show_about(self) -> None:
        d = support.AboutDialog(self, ICON.with_suffix(".svg"), support.licence_file())
        self._run_dialog(d)

    def _build_start_page(self) -> QWidget:
        """What the window shows before a project is open: what a project is, the two ways in, and
        the recent projects."""
        page = QWidget()
        outer = QHBoxLayout(page)
        col = QVBoxLayout()
        col.setSpacing(10)
        outer.addStretch(1)
        outer.addLayout(col, 3)
        outer.addStretch(1)

        col.addStretch(1)
        head = _label("PDF Drawing Set", "title")
        f = head.font()
        f.setPointSizeF(f.pointSizeF() * 1.8)
        head.setFont(f)
        col.addWidget(head)
        about = QLabel(START_TEXT)
        about.setWordWrap(True)
        col.addWidget(about)
        col.addSpacing(10)

        def choice(button: QPushButton, text: str) -> None:
            f = button.font()
            f.setPointSizeF(f.pointSizeF() * 1.2)
            button.setFont(f)
            button.setMinimumHeight(44)
            button.setMinimumWidth(200)
            row = QHBoxLayout()
            row.addWidget(button)
            lb = QLabel(text)
            lb.setWordWrap(True)
            row.addWidget(lb, 1)
            col.addLayout(row)

        self.start_new_btn = QPushButton("New project…")
        self.start_new_btn.setObjectName("accent")
        self.start_new_btn.clicked.connect(lambda: self.new_project())
        choice(self.start_new_btn, "Start from a folder of PDFs: the Revit export and the consultants' sets. "
                                   "It works out which is which and where each goes, and writes the project "
                                   "file in that folder. You can change anything afterwards.")
        self.start_open_btn = QPushButton("Open project…")
        self.start_open_btn.clicked.connect(lambda: self.choose_project())
        choice(self.start_open_btn, "Open a project file (.dset.yaml) you made before. "
                                    "You can also drop one, or its folder, on this window.")

        col.addSpacing(10)
        self.start_recent_label = _label("Recent projects", "title")
        col.addWidget(self.start_recent_label)
        # Each recent project is a card: its name, its project file, and "Open"; the card lights up
        # under the mouse and the pointer becomes a hand, so it reads as something to click.
        self.start_recent = QListWidget()
        self.start_recent.setObjectName("recent")
        self.start_recent.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.start_recent.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.start_recent.setMouseTracking(True)
        self.start_recent.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_recent.itemClicked.connect(lambda it: self.open_project(it.data(Qt.ItemDataRole.UserRole)))
        col.addWidget(self.start_recent)
        col.addStretch(1)
        return page

    # ----------------------------------------------------------------- log

    def log(self, text: str, kind: str | None = None) -> None:
        """One or more lines with a time stamp. kind: info, job, step, done, warn or error (by
        default worked out from the text)."""
        if kind is None:
            kind = ("error" if text.startswith(("ERROR", "Unexpected error")) else
                    "warn" if text.startswith("WARNING") else "info")
        colour = {"job": style.ORANGE, "step": style.MUTED, "done": style.OK, "warn": style.WARN,
                  "error": style.ERROR}.get(kind, style.TEXT)
        support.log.log({"warn": logging.WARNING, "error": logging.ERROR}.get(kind, logging.INFO), "%s", text)
        stamp = datetime.now().strftime("%H:%M:%S")
        for i, line in enumerate(text.splitlines() or [""]):
            body = re.sub(r" {2,}", lambda m: "&nbsp;" * len(m.group()), html.escape(line))
            weight = "font-weight:600;" if kind in ("job", "error") else ""
            self.log_view.appendHtml(
                f'<span style="color:{style.MUTED}">{stamp if i == 0 else "&nbsp;" * len(stamp)}</span>'
                f'&nbsp;&nbsp;<span style="color:{colour};{weight}">{body}</span>')

    def _end_step(self, at: float) -> None:
        if self._step is None:
            return
        secs = max(0.0, at - self._step_at)
        n = self._step_total
        count = f"  ({n} page{'s' if n != 1 else ''})" if n else ""
        self.log(f"{secs:6.1f} s   {self._step}{count}", "step")
        self._step = None

    def _finish_job(self, ok: bool) -> None:
        self._end_step(self.task.ended_at)
        secs = self.task.ended_at - self.task.started_at
        if ok:
            self.log(f"{self._job}: done in {secs:.1f} s", "done")
        else:
            self.log(f"{self._job}: stopped after {secs:.1f} s", "error")

    # ----------------------------------------------------------------- state

    def _set_busy(self, busy: bool, what: str = "") -> None:
        has_project = self.recipe_path is not None
        for b in (self.preview_btn, self.build_btn, self.output_choose_btn, self.output_open_btn,
                  self.project_open_btn):
            b.setEnabled(has_project and not busy)
        for b in (self.newest_btn, self.check_last_btn):
            b.setEnabled(has_project and not busy and self._has_last_build)
        for b in (self.open_btn, self.new_btn, self.project_box, self.start_new_btn, self.start_open_btn,
                  self.start_recent):
            b.setEnabled(not busy)
        self.tabs.setEnabled(not busy)
        self._update_edit_buttons()
        self._refresh_check_choices()
        if busy:
            for b in (self.edit_btn, self.add_btn, self.remove_btn, self.up_btn, self.down_btn, self.settings_btn):
                b.setEnabled(False)
        self.busy_panel.setVisible(busy)
        if busy:
            self.status_label.setText(what + "…")
            self.busy_title.setText(what + "…")
            self.busy_step.setText("Starting")
            self.busy_bar.setRange(0, 0)  # moving bar until there is something to count
            self.busy_time.setText("")
            self._clock.start()
            self._ticker.start()
            if QApplication.overrideCursor() is None:
                QApplication.setOverrideCursor(Qt.CursorShape.BusyCursor)
        else:
            self._ticker.stop()
            while QApplication.overrideCursor() is not None:
                QApplication.restoreOverrideCursor()

    def _tick(self) -> None:
        secs = self._clock.elapsed() // 1000
        self.busy_time.setText(f"{secs // 60}:{secs % 60:02d}")

    def _progress(self, step: str, done: int, total: int, at: float | None = None) -> None:
        at = time.monotonic() if at is None else at
        if step != self._step:
            self._end_step(at)
            self._step = step
            self._step_at = at
        self._step_total = total
        self.busy_step.setText(step)
        if total > 0:
            self.busy_bar.setRange(0, total)
            self.busy_bar.setValue(min(done + 1, total))
            self.busy_bar.setFormat("page %v of %m")
        else:
            self.busy_bar.setRange(0, 0)

    def _start(self, what: str, fn: Callable, *args, then: Callable) -> bool:
        if self.task is not None:
            return False
        self._job = what
        self._step = None
        self.task = Task(fn, *args, parent=self)
        self.task.succeeded.connect(lambda result: (self._finish_job(True), then(result)))
        self.task.failed.connect(lambda message: (self._finish_job(False), self._failed(message)))
        self.task.progress.connect(self._progress)
        self.task.finished.connect(self._task_ended)
        self._set_busy(True, what)
        self.log(what + "…", "job")
        self.task.start()
        return True

    def _failed(self, message: str) -> None:
        self.log(message, "error")
        self.status_label.setText(message.splitlines()[0])

    def _task_ended(self) -> None:
        if self.task is not None:
            self.task.deleteLater()
        self.task = None
        self._set_busy(False)

    # ----------------------------------------------------------------- recent projects

    def recent(self) -> list[str]:
        """The recent project files, newest first. Older settings remembered project folders: those
        are read as the folder's project file."""
        v = self.settings.value("recent", [])
        if isinstance(v, str):
            v = [v]
        out: list[str] = []
        for p in v or []:
            path = Path(p)
            if path.is_dir():
                try:
                    path = recipe_mod.find(path)
                except DsetError:
                    continue
            if path.is_file() and os.path.normcase(str(path)) not in {os.path.normcase(x) for x in out}:
                out.append(str(path))
        return out

    def _forget(self, recipe: Path) -> None:
        key = os.path.normcase(str(recipe))
        self.settings.setValue("recent", [p for p in self.recent() if os.path.normcase(p) != key])

    def _remember(self, recipe: Path) -> None:
        key = os.path.normcase(str(recipe))
        rest = [p for p in self.recent() if os.path.normcase(p) != key]
        self.settings.setValue("recent", ([str(recipe)] + rest)[:MAX_RECENT])
        self._load_recent()

    def _load_recent(self) -> None:
        self.project_box.blockSignals(True)
        self.project_box.clear()
        self.start_recent.clear()
        if self.recipe_path is None:
            self.project_box.addItem("Choose a project…", None)
        for rp in self.recent():
            name = project_name(Path(rp))
            self.project_box.addItem(f"{name}    —    {rp}", rp)
            it = QListWidgetItem()
            it.setData(Qt.ItemDataRole.UserRole, rp)
            it.setData(Qt.ItemDataRole.AccessibleTextRole, f"Open {name}, {rp}")
            it.setToolTip(f"Open {rp}")
            card = self._recent_card(name, rp)
            it.setSizeHint(QSize(0, card.sizeHint().height()))  # as wide as the list, no wider
            self.start_recent.addItem(it)
            self.start_recent.setItemWidget(it, card)
        self.recent_menu.clear()
        for rp in self.recent():
            a = self.recent_menu.addAction(f"{project_name(Path(rp))}    —    {rp}")
            a.triggered.connect(lambda _checked=False, rp=rp: self.open_project(rp))
        self.project_box.setCurrentIndex(0)  # the current project is always first once one is open
        self.project_box.blockSignals(False)
        has = self.start_recent.count() > 0
        if has:  # tall enough for every recent project, no taller
            rows = sum(self.start_recent.item(i).sizeHint().height() + 6 for i in range(self.start_recent.count()))
            self.start_recent.setFixedHeight(rows + 2 * self.start_recent.frameWidth() + 4)
        self.start_recent.setVisible(has)
        self.start_recent_label.setVisible(has)

    def _recent_card(self, name: str, path: str) -> QWidget:
        card = QWidget()
        card.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)  # clicks go to the list
        card.setStyleSheet("background: transparent;")
        h = QHBoxLayout(card)
        h.setContentsMargins(12, 7, 12, 7)
        text = QVBoxLayout()
        text.setSpacing(1)
        title = _label(name, "recentName")
        f = title.font()
        f.setPointSizeF(f.pointSizeF() * 1.1)
        title.setFont(f)
        text.addWidget(title)
        text.addWidget(_ElidedLabel(path, "recentPath"))  # long paths shortened in the middle
        h.addLayout(text, 1)
        h.addWidget(_label("Open  ›", "recentOpen"))
        return card

    def _recent_chosen(self, index: int) -> None:
        rp = self.project_box.itemData(index)
        if rp and (self.recipe_path is None or os.path.normcase(rp) != os.path.normcase(str(self.recipe_path))):
            self.open_project(rp)

    # ----------------------------------------------------------------- actions

    def choose_project(self) -> None:
        start = str(self.recipe_path.parent) if self.recipe_path else (self.recent()[0] if self.recent() else "")
        path, _ = QFileDialog.getOpenFileName(self, "Open a project", start, "Drawing set projects (*.dset.yaml)")
        if path:
            self.open_project(path)

    def _show_title(self) -> None:
        if self.recipe_path is not None:
            self.setWindowTitle(f"{project_name(self.recipe_path)} — PDF Drawing Set {__version__}")

    def open_project(self, path: str | Path) -> bool:
        if self.task is not None:
            return False
        try:
            rp = recipe_mod.find(path)
        except DsetError as e:
            self.log(f"ERROR: {e}")
            self.status_label.setText(str(e))
            return False
        self.recipe_path = rp
        self._undo.clear()
        self._revit_file = None
        self._check_auto = True
        self._fresh = {}
        self._show_stale()
        self._remember(rp)
        self.stack.setCurrentWidget(self.work_page)
        self._show_title()
        self.pages_table.setRowCount(0)
        self.sheets_table.setRowCount(0)
        self.report = None
        self.plan = None
        self.report_label.setText(NOT_CHECKED)
        self.log(f"Opened {rp}")
        self._show_inputs()
        self._refresh_output()
        self._set_busy(False)
        self.preview()
        return True

    def close_project(self) -> bool:
        """Back to the start page, with no project open."""
        if self.recipe_path is None or self.task is not None:
            return False
        self.log(f"Closed {self.recipe_path}")
        self.recipe_path = None
        self.project_folder_label.setText("-")
        self._undo.clear()
        self.plan = None
        self.report = None
        self._fresh = {}
        self._revit_file = None
        self._show_stale()
        self.pages_table.setRowCount(0)
        self.sheets_table.setRowCount(0)
        self.report_label.setText(NOT_CHECKED)
        self.status_label.setText("")
        self.setWindowTitle(f"PDF Drawing Set {__version__}")
        self._load_recent()
        self.stack.setCurrentWidget(self.start_page)
        self._has_last_build = False
        self._set_busy(False)
        return True

    UNDO_DEPTH = 30

    def _snapshot(self, what: str) -> None:
        """Remember the project file as it is, before a change, so Undo can put it back."""
        if self.recipe_path is not None and self.recipe_path.is_file():
            self._undo.append((self.recipe_path, self.recipe_path.read_bytes(), what))
            del self._undo[:-self.UNDO_DEPTH]

    def undo(self) -> bool:
        """Put the project file back as it was before the last change (a move goes back too)."""
        if not self._undo or self.recipe_path is None or self.task is not None:
            return False
        path, data, what = self._undo.pop()
        current = self.recipe_path
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            recipe_mod.load(path)  # it loaded before; make sure it still does
        except (DsetError, OSError) as e:
            self.log(f"ERROR: could not undo {what}: {e}", "error")
            return False
        if os.path.normcase(str(path.absolute())) != os.path.normcase(str(current.absolute())):
            try:
                current.unlink()  # the copy the move made; its old place now has the file again
            except OSError:
                pass
            self._forget(current)
            self.recipe_path = path
            self._remember(path)
        self.log(f"Undone: {what}", "done")
        self._show_title()
        self._load_recent()
        self._show_inputs()
        self._refresh_output()
        self.preview()
        return True

    def preview(self) -> None:
        if self.recipe_path is not None:
            self._start(f"Preview of {project_name(self.recipe_path)}", do_preview, self.recipe_path,
                        then=self._show_plan)

    def _show_stale(self) -> None:
        lines = [f"{'Revit export' if n == PRIMARY else n}: {w}" for n, f in self._fresh.items() for w in f.warnings]
        names = sorted({("Revit export" if n == PRIMARY else n) for n, f in self._fresh.items() if f.warnings})
        if lines:
            self.stale_label.setText(f"⚠  Check {', '.join(names)}: it may not be the file you meant"
                                     if len(names) == 1 else
                                     f"⚠  Check {len(names)} input files: they may not be the files you meant")
            self.stale_label.setToolTip("\n".join(lines) + "\n\nSee Since last build in Input files.")
        self.stale_label.setVisible(bool(lines))

    def _stale_warnings(self) -> list[str]:
        try:
            fresh = freshness.check(recipe_mod.load(self.recipe_path))
        except Exception:
            return []
        return [f"{'Revit export' if n == PRIMARY else n}: {w}" for n, f in fresh.items() for w in f.warnings]

    def build(self) -> None:
        if self.recipe_path is None or self.task is not None:
            return
        for w in self._stale_warnings():  # no question: the warning line by Build already says so
            self.log(f"WARNING: {w}", "warn")
        if self.recipe_path is not None:
            self._start(f"Building {project_name(self.recipe_path)}", do_build, self.recipe_path,
                        then=self._built)

    def run_check(self) -> None:
        """Check what the Check output tab's list has chosen."""
        if self.task is not None or not self.check_btn.isEnabled():
            return
        choice = self.check_target.currentData()
        if choice == "pdf":
            self.check_pdf()
        else:
            self.check_sheets(master=choice == "revit")

    def _check_choice(self, data: str) -> None:
        i = self.check_target.findData(data)
        if self._check_item(i).isEnabled():
            self.check_target.setCurrentIndex(i)

    def _check_item(self, i: int):
        return self.check_target.model().item(i)

    def _refresh_check_choices(self) -> None:
        """Name the files the Check list would check: the last build and the Revit export."""
        has_project = self.recipe_path is not None
        last = self._last_build_name if has_project else None
        revit = self._revit_file if has_project else None
        texts = {
            "build": f"Last build  —  {last}" if last else "Last build  —  none yet",
            "revit": f"Revit export  —  {revit}" if revit else "Revit export  —  not found",
            "pdf": "Another PDF…",
        }
        for i in range(self.check_target.count()):
            data = self.check_target.itemData(i)
            self.check_target.setItemText(i, texts[data])
            self._check_item(i).setEnabled({"build": bool(last), "revit": bool(revit), "pdf": True}[data])
        if self._check_auto or not self._check_item(self.check_target.currentIndex()).isEnabled():
            # Until the user picks one: the last build, else the Revit export, else another PDF.
            best = next(d for d in ("build", "revit", "pdf")
                        if self._check_item(self.check_target.findData(d)).isEnabled())
            self.check_target.setCurrentIndex(self.check_target.findData(best))
        self._update_check_button()

    def _update_check_button(self) -> None:
        i = self.check_target.currentIndex()
        self.check_btn.setEnabled(self.task is None and i >= 0 and self._check_item(i).isEnabled())

    def check_sheets(self, master: bool = False) -> None:
        if self.recipe_path is not None:
            self._check_choice("revit" if master else "build")
            what = "Revit export" if master else "newest build"
            self._start(f"Checking the {what}", do_sheets, self.recipe_path, master,
                        then=self._show_report)

    def check_pdf(self, path: str | Path | None = None) -> None:
        if path is None:
            start = ""
            if self.recipe_path is not None:
                try:
                    out = self._output_folder()
                    start = str(out if out.is_dir() else self.recipe_path.parent)
                except DsetError:
                    start = str(self.recipe_path.parent)
            path, _ = QFileDialog.getOpenFileName(self, "Check the sheets of a PDF", start, "PDF files (*.pdf)")
            if not path:
                return
        self._start(f"Checking {Path(path).name}", do_sheets, Path(path), False,
                    then=self._show_report)

    def _output_folder(self) -> Path:
        r = recipe_mod.load(self.recipe_path)
        return r.output_path().parent

    _has_last_build = False
    _fresh: dict = {}
    _last_build_name: str | None = None
    _check_auto = True  # the Check list follows the best choice until the user picks one
    _revit_file: str | None = None

    def _refresh_output(self) -> None:
        try:
            r = recipe_mod.load(self.recipe_path)
        except DsetError as e:
            self.output_label.setText(f"(recipe error: {e})")
            self.next_label.setText("-")
            self.newest_label.setText("-")
            self._has_last_build = False
            self._last_build_name = None
            self.newest_btn.setEnabled(False)
            self.check_last_btn.setEnabled(False)
            self._refresh_check_choices()
            return
        out = r.output_path()
        self.output_label.setText(str(out.parent) + ("" if out.parent.is_dir() else "   (created by the first build)"))
        self.next_label.setText(out.name)
        outs = r.existing_outputs()
        self.newest_label.setText(f"{outs[0].name}   ({_stamp(outs[0])})" if outs else "none yet")
        self._has_last_build = bool(outs)
        self._last_build_name = outs[0].name if outs else None
        self.newest_btn.setEnabled(bool(outs) and self.task is None)
        self.check_last_btn.setEnabled(bool(outs) and self.task is None)
        self._refresh_check_choices()

    def choose_output_folder(self, folder: str | Path | None = None) -> bool:
        """Point the project's builds at another folder; the choice is saved in its recipe."""
        if self.recipe_path is None or self.task is not None:
            return False
        try:
            old = self._output_folder()
        except DsetError as e:
            self.log(f"ERROR: {e}")
            return False
        if folder is None:
            start = old if old.is_dir() else self.recipe_path.parent
            folder = QFileDialog.getExistingDirectory(self, "Choose the output folder", str(start))
            if not folder:
                return False
        folder = Path(folder)
        if os.path.normcase(str(folder.resolve())) == os.path.normcase(str(old.resolve())):
            return False
        before = recipe_mod.load(self.recipe_path).existing_outputs()
        self._snapshot("changed output folder")
        try:
            r = recipe_mod.set_output_folder(self.recipe_path, folder)
        except (DsetError, OSError) as e:
            self._undo.pop()
            self.log(f"ERROR: could not change the output folder: {e}")
            self.status_label.setText(str(e))
            return False
        self.log(f"Output folder set to {folder}  (saved in {r.path.name} as output: {r.output})")
        if before:
            self.log(f"note: the {len(before)} earlier build(s) in {old} stay there; "
                     "'newest build' now looks in the new folder")
        if self.plan is not None:  # only the output path changes; no need to read the PDFs again
            self.plan.output = r.output_path()
        self._refresh_output()
        return True

    def open_output_folder(self) -> None:
        if self.recipe_path is None:
            return
        try:
            out = self._output_folder()
        except DsetError as e:
            self.log(f"ERROR: {e}")
            return
        self.opener(out if out.is_dir() else self.recipe_path.parent)

    def open_newest(self) -> None:
        if self.recipe_path is None:
            return
        try:
            self.opener(recipe_mod.load(self.recipe_path).newest_output())
        except DsetError as e:
            self.log(f"ERROR: {e}")
            self.status_label.setText(str(e))

    # ----------------------------------------------------------------- results

    # ----------------------------------------------------------------- recipe editing

    dialog_runner = None  # tests replace this: fn(dialog) -> bool (accepted)

    def _run_dialog(self, d: QDialog) -> bool:
        if self.dialog_runner is not None:
            return bool(self.dialog_runner(d))
        return d.exec() == QDialog.DialogCode.Accepted

    def _revit_ids(self) -> list[str | None]:
        if self.plan is not None and PRIMARY in self.plan.docs:
            return self.plan.docs[PRIMARY].info.ids()
        return []

    def _selected_source(self) -> int | None:
        rows = self.inputs_table.selectionModel().selectedRows() if self.inputs_table.selectionModel() else []
        return rows[0].row() if rows else None

    def _update_edit_buttons(self) -> None:
        ready = self.recipe_path is not None and self.task is None
        row = self._selected_source()
        n = self.inputs_table.rowCount()
        self.edit_btn.setEnabled(ready and row is not None)
        self.add_btn.setEnabled(ready)
        self.settings_btn.setEnabled(ready)
        self.remove_btn.setEnabled(ready and row is not None and row > 0)
        self.up_btn.setEnabled(ready and row is not None and row > 1)
        self.down_btn.setEnabled(ready and row is not None and 0 < row < n - 1)

    def _saved(self, change: Callable[[], Recipe], what: str, select: int | None = None) -> bool:
        """Run a recipe edit, then show the result and preview again."""
        self._snapshot(what)
        try:
            change()
        except DsetError as e:
            self._undo.pop()
            self.log(f"ERROR: recipe not changed: {e}", "error")
            self.status_label.setText(f"Recipe not changed: {e}")
            return False
        self.log(f"Recipe saved: {what}", "done")
        self._show_title()
        self._load_recent()
        self._show_inputs()
        if select is not None and 0 <= select < self.inputs_table.rowCount():
            self.inputs_table.selectRow(select)
        self._refresh_output()
        self.preview()
        return True

    def _load_for_edit(self) -> Recipe | None:
        if self.recipe_path is None or self.task is not None:
            return None
        try:
            return recipe_mod.load(self.recipe_path)
        except DsetError as e:
            self.log(f"ERROR: {e}", "error")
            return None

    def edit_source(self, row: int | None = None) -> bool:
        """Edit row `row` of Input files (0 = the Revit export)."""
        r = self._load_for_edit()
        row = self._selected_source() if row is None else row
        if r is None or row is None:
            return False
        index = None if row == 0 else row - 1
        d = SourceDialog(r, index, self._revit_ids(), self)
        if not self._run_dialog(d):
            return False
        if index is None:
            return self._saved(lambda: recipe_edit.set_primary(r.path, d.source()), "edited Revit export", select=0)
        name = d.name.text().strip()
        return self._saved(lambda: recipe_edit.set_insert(r.path, index, name, d.source(), d.position()),
                           f"edited {name}", select=row)

    def add_source(self) -> bool:
        r = self._load_for_edit()
        if r is None:
            return False
        d = SourceDialog(r, -1, self._revit_ids(), self)
        if not self._run_dialog(d):
            return False
        name = d.name.text().strip()
        return self._saved(lambda: recipe_edit.set_insert(r.path, None, name, d.source(), d.position()),
                           f"added {name}", select=len(r.inserts) + 1)

    def remove_source(self) -> bool:
        r = self._load_for_edit()
        row = self._selected_source()
        if r is None or not row:
            return False
        name = r.inserts[row - 1].name
        if self.confirm is not None:
            ok = self.confirm(name)
        else:
            from PySide6.QtWidgets import QMessageBox
            ok = QMessageBox.question(self, "Remove consultant set",
                                      f"Take {name} out of the recipe? Its PDF stays where it is.") \
                == QMessageBox.StandardButton.Yes
        if not ok:
            return False
        return self._saved(lambda: recipe_edit.remove_insert(r.path, row - 1), f"removed {name}")

    confirm = None  # tests replace this: fn(name) -> bool

    def move_source(self, delta: int) -> bool:
        r = self._load_for_edit()
        row = self._selected_source()
        if r is None or not row:
            return False
        name = r.inserts[row - 1].name
        return self._saved(lambda: recipe_edit.move_insert(r.path, row - 1, delta),
                           f"moved {name} {'up' if delta < 0 else 'down'}", select=row + delta)

    def edit_settings(self) -> bool:
        r = self._load_for_edit()
        if r is None:
            return False
        d = SettingsDialog(r, self)
        if not self._run_dialog(d):
            return False
        target = d.recipe_file.text().strip().strip('"')

        def change():
            path = r.path
            if target and os.path.normcase(os.path.abspath(target)) != os.path.normcase(str(r.path.absolute())):
                moved, notes = recipe_edit.move_recipe(r.path, target)
                path = moved.path
                self._forget(r.path)
                self.recipe_path = path
                self._remember(path)
                for n in notes:
                    self.log(n)
            return recipe_edit.set_settings(path, *d.values())

        return self._saved(change, "edited project settings")

    def new_project(self, folder: str | Path | None = None) -> bool:
        if self.task is not None:
            return False
        if folder is None:
            start = str(self.recipe_path.parent.parent) if self.recipe_path else ""
            folder = QFileDialog.getExistingDirectory(self, "New project: the folder with its PDFs", start)
            if not folder:
                return False
        try:
            path, notes = recipe_edit.new_project(folder)
        except DsetError as e:
            self.log(f"ERROR: {e}", "error")
            self.status_label.setText(str(e))
            return False
        self.log(f"New project: wrote {path.name}", "job")
        for n in notes:
            self.log(f"   {n}", "warn" if n.startswith("not added") else None)
        self.log("Check the Input files and the Page order; double-click a row to change it.")
        return self.open_project(path.parent)

    def _show_inputs(self, p: Plan | None = None) -> None:
        """The source PDFs: from the recipe straight away (finding each file), then with page
        counts and sheet-number sources once a preview or build has read them."""
        t = self.inputs_table
        try:
            r = p.recipe if p is not None else recipe_mod.load(self.recipe_path)
        except DsetError as e:
            self.inputs_hint.setText(f"The project file can't be read: {e}")
            self.inputs_hint.setVisible(True)
            t.setVisible(False)
            return
        self.project_folder_label.setText(str(r.base))
        tints = source_tints(r)
        outputs = set(r.existing_outputs())
        rows = [(PRIMARY, r.primary, None)] + [(i.name, i.source, i.position) for i in r.inserts]
        found: dict[str, Path] = {}
        for name, src, _pos in rows:
            doc = p.docs.get(name) if p is not None else None
            if doc is not None:
                found[name] = doc.path
            else:
                try:
                    found[name], _ = sources.resolve(src.file, r.base, src.pick, outputs, name)
                except DsetError:
                    pass
        try:
            self._fresh = freshness.check(r, found)
        except Exception as e:  # never let a freshness check stop the window showing the inputs
            self._fresh = {}
            self.log(f"Couldn't check whether the inputs are new: {e}", "warn")
        self._show_stale()
        t.setRowCount(len(rows))
        for row, (name, src, pos) in enumerate(rows):
            label = "Revit export" if name == PRIMARY else name
            doc = p.docs.get(name) if p is not None else None
            path, problem = (doc.path, None) if doc else (None, None)
            if path is None:
                try:
                    path, _ = sources.resolve(src.file, r.base, src.pick, outputs, label)
                except DsetError:
                    problem = f"missing: nothing matches {src.file}"
            if name == PRIMARY:
                self._revit_file = path.name if path is not None else None
            cells = [_item(label, tints.get(name), bold=True)]
            if path is not None:
                cells += [_item(path.name, tip=f"{path}\nrecipe pattern: {src.file}"),
                          _item(relative_folder(path.parent, r.base), colour=style.MUTED, tip=str(path.parent))]
            else:
                cells += [_item(problem, bold=True, colour=style.ERROR, tip=f"in {r.base}"), _item("")]
            cells.append(_item("core set" if pos is None else placement(pos), colour=style.MUTED))
            if doc is not None:
                total = len(doc.info.pages)
                used = sum(1 for e in p.entries if e.source == name)
                cells.append(_item(str(total) if used == total else f"{used} of {total}", right=True))
                how = {"labels": "Revit page labels", "text": "title blocks", "none": "none found"}.get(
                    doc.info.method, doc.info.method.replace("labels", "page labels"))
                cells.append(_item(how, colour=style.WARN if doc.info.method == "none" else None))
            else:
                cells += [_item("…" if path is not None else "", right=True, colour=style.MUTED), _item("")]
            cells.append(_item(_stamp(path) if path is not None else "", colour=style.MUTED))
            cells.append(_fresh_item(self._fresh.get(name)))
            for col, it in enumerate(cells):
                t.setItem(row, col, it)
        _fit_columns(t)
        self._fit_inputs_height()
        self._refresh_check_choices()
        t.setVisible(True)
        self.inputs_hint.setVisible(False)

    def _fit_inputs_height(self) -> None:
        t = self.inputs_table
        h = t.horizontalHeader()
        header = max(h.height(), h.sizeHint().height())  # the real height is only known once shown
        t.setFixedHeight(header + t.verticalHeader().length() + 2 * t.frameWidth())

    def _show_plan(self, p: Plan) -> None:
        self.plan = p
        self._show_inputs(p)
        for name, f in self._fresh.items():
            label = "Revit export" if name == PRIMARY else name
            for w in f.warnings:
                self.log(f"WARNING: {label}: {w}", "warn")
        tints = source_tints(p.recipe)

        t = self.pages_table
        t.setUpdatesEnabled(False)
        t.setRowCount(len(p.entries))
        for i, e in enumerate(p.entries):
            tint = tints.get(e.source)
            title = display_title(e)
            if e.sheet_id and title.startswith(e.sheet_id):
                title = title[len(e.sheet_id):].lstrip(" -:")
            source = "Revit export" if e.source == PRIMARY else e.source
            for col, (text, right) in enumerate([(i + 1, True), (e.sheet_id or "-", False), (title, False),
                                                 (source, False), (e.page_index + 1, True), (e.size, False)]):
                t.setItem(i, col, _item(text, tint, bold=col == 1, right=right))
        t.setUpdatesEnabled(True)
        _fit_columns(t)

        if p.removed:
            self.log("Removed from the Revit export: "
                     + ", ".join(e.sheet_id or f"p{e.page_index + 1}" for e in p.removed))
        for n in p.notes:
            self.log(f"note: {n}")
        for w in p.warnings:
            self.log(f"WARNING: {w}")
        summary = f"{len(p.entries)} pages"
        if p.warnings:
            summary += f", {len(p.warnings)} warning(s) — see the messages below"
        self.status_label.setText(summary)
        self.log(summary)
        self.tabs.setCurrentIndex(0)

    def _built(self, b: Built) -> None:
        self._show_plan(b.plan)
        size_mb = b.path.stat().st_size / 1e6
        msg = f"Built {b.path.name}  ({len(b.plan.entries)} pages, {size_mb:.1f} MB, {b.seconds:.1f} s)"
        self.log(msg, "done")
        self._refresh_output()
        self._check_choice("build")
        if b.report is not None:
            self._show_report(b.report)
        elif b.report_error:
            self.log(f"The check of the build failed: {b.report_error}", "error")
        self.status_label.setText(msg + ("" if b.report is None else f" — {self._report_summary(b.report)}"))
        if self.open_after.isChecked():
            self.opener(b.path)

    @staticmethod
    def _report_summary(rep: Report) -> str:
        n = sum(len(v) for v in rep.problems.values())
        return "no discrepancies" if n == 0 else f"{n} discrepancies"

    def _show_report(self, rep: Report) -> None:
        self.report = rep
        bookmarks = sum(1 for r in rep.rows if r.bookmark is not None)
        self.report_label.setText(
            f"{rep.path.name}:  {len(rep.index)} sheets in the Revit sheet index, {bookmarks} PDF bookmarks"
            f" — {self._report_summary(rep)}")

        t = self.sheets_table
        t.setUpdatesEnabled(False)
        t.setRowCount(len(rep.rows))
        for i, r in enumerate(rep.rows):
            tint = PROBLEM if r.problem else None
            page = r.page + 1 if r.page is not None else "-"
            for col, (text, right) in enumerate([(r.sheet_id or "-", False), (r.index_name or "", False),
                                                 (r.bookmark or "", False), (page, True), (r.status, False)]):
                t.setItem(i, col, _item(text, tint, bold=col == 0 or (col == 4 and r.problem), right=right))
        t.setUpdatesEnabled(True)
        _fit_columns(t)
        self._filter_report()

        self.log(f"Check of {rep.path.name}:")
        for n in rep.notes:
            self.log(f"  {n}")
        if rep.problems:
            for kind, items in rep.problems.items():
                self.log(f"  {kind} ({len(items)}):", "warn")
                for it in items:
                    self.log(f"    - {it}")
        else:
            self.log("  no discrepancies", "done")
        self.status_label.setText(f"{rep.path.name}: {self._report_summary(rep)}")
        self.tabs.setCurrentIndex(1)

    def _filter_report(self) -> None:
        if self.report is None:
            return
        only = self.problems_only.isChecked()
        for i, r in enumerate(self.report.rows):
            self.sheets_table.setRowHidden(i, only and not r.problem)

    # ----------------------------------------------------------------- window events

    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        urls = e.mimeData().urls()
        if not urls:
            return
        p = Path(urls[0].toLocalFile())
        if p.suffix.lower() == ".pdf":
            self.check_pdf(p)
        else:
            self.open_project(p)

    def showEvent(self, e) -> None:
        super().showEvent(e)
        if self.inputs_table.rowCount():
            self._fit_inputs_height()

    def closeEvent(self, e) -> None:
        if self.task is not None:
            self.status_label.setText("Waiting for the current job to finish…")
            self.task.wait()
        self.settings.setValue("geometry", self.saveGeometry())
        super().closeEvent(e)


ICON = Path(__file__).resolve().parent / "dset.ico"


def app_icon() -> QIcon:
    return QIcon(str(ICON))


def _own_taskbar_button() -> None:
    """Give dset its own taskbar button and icon instead of grouping under python.exe."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("dset.drawingset.gui")
        except (AttributeError, OSError):
            pass


def run(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    _own_taskbar_button()
    app = QApplication.instance() or QApplication([sys.argv[0]])
    app.setApplicationName("dset")
    app.setWindowIcon(app_icon())
    style.apply(app)
    support.setup_logging()
    w = MainWindow()
    support.install_excepthook(lambda: w, _open_file)
    w.show()
    if argv:  # a project named on the command line; otherwise the user picks one
        w.open_project(argv[0])
    return app.exec()
