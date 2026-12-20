# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

"""The runner window: open a project, then Preview, Build and check sheets.

Everything here is presentation; the work is done by the same library calls the CLI uses,
run on a background thread so the window stays responsive during a build.
"""

from __future__ import annotations

import os
import sys
import time
import traceback
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QSettings, Qt, QThread, Signal
from PySide6.QtGui import QBrush, QColor, QFontDatabase, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
    QMainWindow, QPlainTextEdit, QProgressBar, QPushButton, QSplitter, QTableWidget,
    QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from .. import DsetError, __version__, recipe as recipe_mod
from ..assemble import PRIMARY, Plan, build, display_title, plan
from ..sheetindex import Report, compare

MAX_RECENT = 10
INK = QColor("#1a1a1a")  # text on tinted rows, so they stay readable in dark mode too
TINTS = [QColor(c) for c in ("#dbeafe", "#dcfce7", "#fef3c7", "#fce7f3", "#e0e7ff", "#ccfbf1",
                             "#ffedd5", "#f3e8ff")]
PROBLEM = QColor("#f6cfcf")


# --------------------------------------------------------------------------- background jobs


@dataclass
class Built:
    plan: Plan
    path: Path
    seconds: float
    report: Report | None  # sheet check of the new build
    report_error: str | None


def do_preview(recipe_path: Path) -> Plan:
    return plan(recipe_mod.load(recipe_path))


def do_build(recipe_path: Path) -> Built:
    t0 = time.time()
    p = plan(recipe_mod.load(recipe_path))
    out = build(p)
    seconds = time.time() - t0
    try:
        return Built(p, out, seconds, compare(out), None)
    except DsetError as e:
        return Built(p, out, seconds, None, str(e))


def do_sheets(target: Path, master: bool = False) -> Report:
    return compare(recipe_mod.sheets_target(target, master))


class Task(QThread):
    """Runs fn(*args) off the GUI thread; reports the result or a readable error."""

    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable, *args, parent=None):
        super().__init__(parent)
        self._fn, self._args = fn, args

    def run(self) -> None:
        try:
            result = self._fn(*self._args)
        except DsetError as e:
            self.failed.emit(f"ERROR: {e}")
            return
        except Exception:
            self.failed.emit("Unexpected error:\n" + traceback.format_exc())
            return
        self.succeeded.emit(result)


# --------------------------------------------------------------------------- helpers


def project_name(recipe_path: Path) -> str:
    """'123 MAIN ST' for '…/123 MAIN ST.dset.yaml'."""
    name = recipe_path.name
    return name[: -len(".dset.yaml")] if name.lower().endswith(".dset.yaml") else recipe_path.stem


def _item(text, tint: QColor | None = None, bold: bool = False, right: bool = False) -> QTableWidgetItem:
    it = QTableWidgetItem("" if text is None else str(text))
    it.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
    if tint is not None:
        it.setBackground(QBrush(tint))
        it.setForeground(QBrush(INK))
    if bold:
        f = it.font()
        f.setBold(True)
        it.setFont(f)
    if right:
        it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return it


def _table(headers: list[str], stretch: int) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(22)
    t.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    t.setWordWrap(False)
    h = t.horizontalHeader()
    h.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    h.setSectionResizeMode(stretch, QHeaderView.ResizeMode.Stretch)
    return t


def _fit_columns(t: QTableWidget) -> None:
    """Size every column to its contents (plus padding; Qt under-measures bold text), once filled.
    Columns stay draggable."""
    t.resizeColumnsToContents()
    h = t.horizontalHeader()
    for i in range(t.columnCount()):
        if h.sectionResizeMode(i) != QHeaderView.ResizeMode.Stretch:
            t.setColumnWidth(i, t.columnWidth(i) + 18)


def _open_file(path: Path) -> None:
    os.startfile(path)  # type: ignore[attr-defined]  (Windows)


# --------------------------------------------------------------------------- window


class MainWindow(QMainWindow):
    def __init__(self, settings: QSettings | None = None):
        super().__init__()
        self.settings = settings or QSettings("dset", "dset")
        self.recipe_path: Path | None = None
        self.task: Task | None = None
        self.report: Report | None = None
        self.opener: Callable[[Path], None] = _open_file  # replaced in tests

        self.setWindowTitle(f"dset {__version__}")
        self.setAcceptDrops(True)
        self._build_ui()
        self._load_recent()
        geo = self.settings.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        else:
            self.resize(1150, 820)
        self._set_busy(False)

    # ----------------------------------------------------------------- layout

    def _build_ui(self) -> None:
        central = QWidget()
        v = QVBoxLayout(central)

        row = QHBoxLayout()
        row.addWidget(QLabel("Project:"))
        self.project_box = QComboBox()
        self.project_box.setMinimumWidth(480)
        self.project_box.activated.connect(self._recent_chosen)
        row.addWidget(self.project_box, 1)
        self.open_btn = QPushButton("Open folder…")
        self.open_btn.clicked.connect(lambda: self.choose_project())
        row.addWidget(self.open_btn)
        v.addLayout(row)

        acts = QHBoxLayout()
        self.preview_btn = QPushButton("Preview")
        self.preview_btn.setToolTip("Show the final page order without writing anything (F5)")
        self.preview_btn.clicked.connect(self.preview)
        self.build_btn = QPushButton("Build")
        self.build_btn.setToolTip("Build the combined PDF into pdf_out, then check its sheets (Ctrl+B)")
        self.build_btn.clicked.connect(self.build)
        self.open_after = QCheckBox("Open when built")
        self.open_after.setChecked(self.settings.value("open_after", False, type=bool))
        self.open_after.toggled.connect(lambda on: self.settings.setValue("open_after", on))
        self.sheets_build_btn = QPushButton("Sheets: newest build")
        self.sheets_build_btn.setToolTip("Compare the Revit sheet index with the PDF bookmarks of the newest build")
        self.sheets_build_btn.clicked.connect(lambda: self.check_sheets(master=False))
        self.sheets_master_btn = QPushButton("Sheets: Revit export")
        self.sheets_master_btn.setToolTip("Compare the Revit sheet index with the bookmarks of the Revit export")
        self.sheets_master_btn.clicked.connect(lambda: self.check_sheets(master=True))
        self.sheets_pdf_btn = QPushButton("Sheets: other PDF…")
        self.sheets_pdf_btn.setToolTip("Check any PDF, e.g. a build you renamed (or drop a PDF on the window)")
        self.sheets_pdf_btn.clicked.connect(lambda: self.check_pdf())
        self.folder_btn = QPushButton("Output folder")
        self.folder_btn.clicked.connect(self.open_output_folder)
        self.newest_btn = QPushButton("Open newest build")
        self.newest_btn.clicked.connect(self.open_newest)
        for w in (self.preview_btn, self.build_btn, self.open_after):
            acts.addWidget(w)
        acts.addSpacing(24)
        for w in (self.sheets_build_btn, self.sheets_master_btn, self.sheets_pdf_btn):
            acts.addWidget(w)
        acts.addStretch(1)
        acts.addWidget(self.folder_btn)
        acts.addWidget(self.newest_btn)
        v.addLayout(acts)

        self.sources_label = QLabel("Open a project folder (one with a .dset.yaml recipe), or drop it here.")
        self.sources_label.setWordWrap(True)
        self.sources_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(self.sources_label)

        self.tabs = QTabWidget()
        self.pages_table = _table(["#", "Sheet", "Title", "Source", "Source page", "Size"], stretch=2)
        self.tabs.addTab(self.pages_table, "Page order")

        sheets_tab = QWidget()
        sv = QVBoxLayout(sheets_tab)
        sv.setContentsMargins(0, 4, 0, 0)
        top = QHBoxLayout()
        self.report_label = QLabel("No sheet check yet.")
        self.report_label.setWordWrap(True)
        top.addWidget(self.report_label, 1)
        self.problems_only = QCheckBox("Problems only")
        self.problems_only.toggled.connect(self._filter_report)
        top.addWidget(self.problems_only)
        sv.addLayout(top)
        self.sheets_table = _table(["Sheet", "Revit sheet index", "PDF bookmark", "PDF page", "Status"], stretch=1)
        sv.addWidget(self.sheets_table)
        self.tabs.addTab(sheets_tab, "Sheet check")

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(5000)
        self.log_view.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))

        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.tabs)
        split.addWidget(self.log_view)
        split.setStretchFactor(0, 4)
        split.setStretchFactor(1, 1)
        v.addWidget(split, 1)
        self.setCentralWidget(central)

        self.status_label = QLabel("")
        self.spinner = QProgressBar()
        self.spinner.setRange(0, 0)
        self.spinner.setMaximumWidth(160)
        self.statusBar().addWidget(self.status_label, 1)
        self.statusBar().addPermanentWidget(self.spinner)

        QShortcut(QKeySequence("F5"), self, self.preview)
        QShortcut(QKeySequence("Ctrl+B"), self, self.build)
        QShortcut(QKeySequence("Ctrl+O"), self, lambda: self.choose_project())

    # ----------------------------------------------------------------- state

    def log(self, text: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        for i, line in enumerate(text.splitlines() or [""]):
            self.log_view.appendPlainText(f"{stamp if i == 0 else ' ' * len(stamp)}  {line}")

    def _set_busy(self, busy: bool, what: str = "") -> None:
        has_project = self.recipe_path is not None
        for b in (self.preview_btn, self.build_btn, self.sheets_build_btn, self.sheets_master_btn,
                  self.folder_btn, self.newest_btn):
            b.setEnabled(has_project and not busy)
        for b in (self.sheets_pdf_btn, self.open_btn, self.project_box):
            b.setEnabled(not busy)
        self.spinner.setVisible(busy)
        if busy:
            self.status_label.setText(what + "…")

    def _start(self, what: str, fn: Callable, *args, then: Callable) -> bool:
        if self.task is not None:
            return False
        self.task = Task(fn, *args, parent=self)
        self.task.succeeded.connect(then)
        self.task.failed.connect(self._failed)
        self.task.finished.connect(self._task_ended)
        self._set_busy(True, what)
        self.log(what + "…")
        self.task.start()
        return True

    def _failed(self, message: str) -> None:
        self.log(message)
        self.status_label.setText(message.splitlines()[0])

    def _task_ended(self) -> None:
        if self.task is not None:
            self.task.deleteLater()
        self.task = None
        self._set_busy(False)

    # ----------------------------------------------------------------- recent projects

    def recent(self) -> list[str]:
        v = self.settings.value("recent", [])
        if isinstance(v, str):
            v = [v]
        return [p for p in (v or []) if Path(p).is_dir()]

    def _remember(self, folder: Path) -> None:
        key = os.path.normcase(str(folder))
        rest = [p for p in self.recent() if os.path.normcase(p) != key]
        self.settings.setValue("recent", ([str(folder)] + rest)[:MAX_RECENT])
        self._load_recent()

    def _load_recent(self) -> None:
        self.project_box.blockSignals(True)
        self.project_box.clear()
        for folder in self.recent():
            try:
                name = project_name(recipe_mod.find(folder))
            except DsetError:
                name = Path(folder).name
            self.project_box.addItem(f"{name}    —    {folder}", folder)
        if self.project_box.count() == 0:
            self.project_box.addItem("(no recent projects)", None)
        self.project_box.setCurrentIndex(0)
        self.project_box.blockSignals(False)

    def _recent_chosen(self, index: int) -> None:
        folder = self.project_box.itemData(index)
        if folder and (self.recipe_path is None or Path(folder) != self.recipe_path.parent):
            self.open_project(folder)

    # ----------------------------------------------------------------- actions

    def choose_project(self) -> None:
        start = str(self.recipe_path.parent.parent) if self.recipe_path else ""
        folder = QFileDialog.getExistingDirectory(self, "Open project folder", start)
        if folder:
            self.open_project(folder)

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
        self._remember(rp.parent)
        self.setWindowTitle(f"{project_name(rp)} — dset {__version__}")
        self.pages_table.setRowCount(0)
        self.sheets_table.setRowCount(0)
        self.report = None
        self.report_label.setText("No sheet check yet.")
        self.sources_label.setText(str(rp))
        self.log(f"Opened {rp}")
        self._set_busy(False)
        self.preview()
        return True

    def preview(self) -> None:
        if self.recipe_path is not None:
            self._start(f"Preview of {project_name(self.recipe_path)}", do_preview, self.recipe_path,
                        then=self._show_plan)

    def build(self) -> None:
        if self.recipe_path is not None:
            self._start(f"Building {project_name(self.recipe_path)}", do_build, self.recipe_path,
                        then=self._built)

    def check_sheets(self, master: bool = False) -> None:
        if self.recipe_path is not None:
            what = "Revit export" if master else "newest build"
            self._start(f"Checking sheets of the {what}", do_sheets, self.recipe_path, master,
                        then=self._show_report)

    def check_pdf(self, path: str | Path | None = None) -> None:
        if path is None:
            start = ""
            if self.recipe_path is not None:
                out = self._output_folder()
                start = str(out if out.is_dir() else self.recipe_path.parent)
            path, _ = QFileDialog.getOpenFileName(self, "Check sheets of a PDF", start, "PDF files (*.pdf)")
            if not path:
                return
        self._start(f"Checking sheets of {Path(path).name}", do_sheets, Path(path), False,
                    then=self._show_report)

    def _output_folder(self) -> Path:
        r = recipe_mod.load(self.recipe_path)
        return r.output_path().parent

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

    def _show_plan(self, p: Plan) -> None:
        tints: dict[str, QColor | None] = {PRIMARY: None}
        for name in p.docs:
            if name not in tints:
                tints[name] = TINTS[(len(tints) - 1) % len(TINTS)]

        lines = []
        for name, doc in p.docs.items():
            label = "Revit export" if name == PRIMARY else name
            lines.append(f"{label}: {doc.path.name}  ({len(doc.info.pages)} pages, "
                         f"sheet numbers from {doc.info.method})")
        lines.append(f"Output: {p.output.name}")
        self.sources_label.setText("\n".join(lines))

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
        msg = f"Built {b.path.name}  ({len(b.plan.entries)} pages, {size_mb:.1f} MB, {b.seconds:.1f}s)"
        self.log(msg)
        if b.report is not None:
            self._show_report(b.report)
        elif b.report_error:
            self.log(f"Sheet check of the build failed: {b.report_error}")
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

        self.log(f"Sheet check of {rep.path.name}:")
        for n in rep.notes:
            self.log(f"  {n}")
        if rep.problems:
            for kind, items in rep.problems.items():
                self.log(f"  {kind} ({len(items)}):")
                for it in items:
                    self.log(f"    - {it}")
        else:
            self.log("  no discrepancies")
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

    def closeEvent(self, e) -> None:
        if self.task is not None:
            self.status_label.setText("Waiting for the current job to finish…")
            self.task.wait()
        self.settings.setValue("geometry", self.saveGeometry())
        super().closeEvent(e)


def run(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    app = QApplication.instance() or QApplication([sys.argv[0]])
    app.setApplicationName("dset")
    w = MainWindow()
    w.show()
    if argv:
        w.open_project(argv[0])
    elif w.recent():
        w.open_project(w.recent()[0])
    return app.exec()
