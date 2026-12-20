# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

"""Dialogs that edit the recipe: one source (the Revit export or a consultant set), and the
project settings. They only collect values; dset.recipe_edit writes them."""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from .. import recipe_edit as ed
from ..recipe import Anchor, Recipe, Source
from ..sheets import METHODS
from . import style

PLACEMENTS = [
    ("after", "After sheet(s)"),
    ("before", "Before sheet(s)"),
    ("replace", "Replace sheet(s)"),
    ("after_page", "After page number"),
    ("start", "At the start"),
    ("end", "At the end"),
]
SHEET_IDS = {"auto": "Automatic (best of the below)", "labels": "Revit page labels",
             "bookmarks": "Bookmarks", "text": "Title blocks", "none": "None (pages get no sheet numbers)"}


def sheet_choices(ids: list[str | None]) -> list[str]:
    """Patterns then sheet numbers for the placement list: 'A*', 'S-*', …, 'A0.0', 'A1.0', …"""
    ids = [i for i in ids if i]
    prefixes: list[str] = []
    for i in ids:
        m = re.match(r"^([A-Za-z]+-?)", i)
        if m and m.group(1) + "*" not in prefixes:
            prefixes.append(m.group(1) + "*")
    return prefixes + ids


def _row(*widgets, stretch_first: bool = True) -> QWidget:
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    for i, x in enumerate(widgets):
        h.addWidget(x, 1 if (i == 0 and stretch_first) else 0)
    return w


def _muted(text: str = "") -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("muted")
    lab.setWordWrap(True)
    return lab


class SourceDialog(QDialog):
    """Edit one source. `index` is None for the Revit export; -1 means a new consultant set."""

    def __init__(self, r: Recipe, index: int | None, revit_ids: list[str | None], parent=None):
        super().__init__(parent)
        self.recipe = r
        self.index = index
        self.base = r.base
        primary = index is None
        new = index == -1
        if primary:
            name, src, pos = "Revit export", r.primary, None
        elif new:
            name, src, pos = "", Source(""), Anchor("end")
        else:
            ins = r.inserts[index]
            name, src, pos = ins.name, ins.source, ins.position
        self.setWindowTitle("Revit export" if primary else ("Add consultant set" if new else f"Edit {name}"))
        self.setMinimumWidth(720)

        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        self.name = QLineEdit(name)
        self.name.setPlaceholderText("e.g. Civil, Structural, Title 24 (the bookmark group and colour)")
        if not primary:
            form.addRow("Name", self.name)

        folder, pattern = ed.split_file(src.file, self.base) if src.file else (self.base.resolve(), "")
        self.folder = QLineEdit(str(folder))
        browse = QPushButton("Choose…")
        browse.setToolTip("The folder this source's PDFs are in")
        browse.clicked.connect(self._choose_folder)
        form.addRow("Folder", _row(self.folder, browse))

        self.pattern = QLineEdit(pattern)
        self.pattern.setPlaceholderText("*Civil*.pdf   (* = any text; the newest matching file is used)")
        pick_file = QPushButton("From a file…")
        pick_file.setToolTip("Choose one of the PDFs; the folder and a pattern that also matches its later "
                             "revisions are filled in")
        pick_file.clicked.connect(self._choose_file)
        form.addRow("File pattern", _row(self.pattern, pick_file))

        self.match = _muted()
        form.addRow("", self.match)

        self.pick = QComboBox()
        self.pick.addItem("Newest file (by date modified)", "newest")
        self.pick.addItem("Last by name (e.g. highest revision number)", "name")
        self.pick.setCurrentIndex(max(0, self.pick.findData(src.pick)))
        form.addRow("If several match", self.pick)

        self.pages = QLineEdit("" if src.pages == "all" else src.pages)
        self.pages.setPlaceholderText("all   (or e.g. 2-end, 1-3,5)")
        form.addRow("Pages", self.pages)
        self.exclude = QLineEdit(src.exclude)
        self.exclude.setPlaceholderText("none   (sheet numbers or pages to leave out, e.g. C-0.0)")
        form.addRow("Leave out", self.exclude)

        self.sheet_ids = QComboBox()
        for m in METHODS:
            self.sheet_ids.addItem(SHEET_IDS.get(m, m), m)
        self.sheet_ids.setCurrentIndex(max(0, self.sheet_ids.findData(src.sheet_ids)))
        form.addRow("Sheet numbers from", self.sheet_ids)

        self.kind = QComboBox()
        self.value = QComboBox()
        self.value.setEditable(True)
        self.value.setMinimumWidth(160)
        self.value.addItems(sheet_choices(revit_ids))
        self.value.lineEdit().setPlaceholderText("A* or A1.0")
        if not primary:
            for k, label in PLACEMENTS:
                self.kind.addItem(label, k)
            self.kind.setCurrentIndex(max(0, self.kind.findData(pos.kind)))
            self.value.setCurrentText("" if pos.value is None else str(pos.value))
            self.kind.currentIndexChanged.connect(self._kind_changed)
            form.addRow("Placement", _row(self.kind, self.value, stretch_first=False))
            self.place_hint = _muted("Sheet numbers are the Revit export's. A pattern like A* means the first "
                                     "(before) or last (after) A-sheet; Replace removes those Revit pages.")
            form.addRow("", self.place_hint)
            self._kind_changed()

        self.error = QLabel("")
        self.error.setStyleSheet(f"color: {style.ERROR};")
        self.error.setWordWrap(True)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        v = QVBoxLayout(self)
        v.addLayout(form)
        v.addWidget(self.error)
        v.addWidget(buttons)

        self.folder.textChanged.connect(self._update_match)
        self.pattern.textChanged.connect(self._update_match)
        self.pick.currentIndexChanged.connect(self._update_match)
        self._update_match()

    # ----------------------------------------------------------------- helpers

    def _choose_folder(self) -> None:
        f = QFileDialog.getExistingDirectory(self, "Folder with this source's PDFs", self.folder.text())
        if f:
            self.folder.setText(str(Path(f)))

    def _choose_file(self, path: str | None = None) -> None:
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Choose a PDF", self.folder.text(), "PDF files (*.pdf)")
        if not path:
            return
        p = Path(path)
        others = [x.name for x in p.parent.glob("*.pdf")]
        name = None if self.index is None else (self.name.text().strip() or None)
        if name is None and self.index is not None:
            k = ed.kind_of(p.name)
            if k:
                name = k[0]
                self.name.setText(name)
        self.folder.setText(str(p.parent))
        self.pattern.setText(ed.suggest_pattern(p.name, name, others))

    def _kind_changed(self) -> None:
        k = self.kind.currentData()
        self.value.setEnabled(k not in ("start", "end"))
        self.value.lineEdit().setPlaceholderText("page number" if k == "after_page" else "A* or A1.0")

    def file_value(self) -> str:
        return ed.join_file(self.folder.text().strip() or None, self.pattern.text(), self.base)

    def source(self) -> Source:
        return Source(file=self.file_value(), pick=self.pick.currentData(),
                      pages=self.pages.text().strip() or "all", exclude=self.exclude.text().strip(),
                      sheet_ids=self.sheet_ids.currentData())

    def position(self) -> Anchor:
        k = self.kind.currentData()
        if k in ("start", "end"):
            return Anchor(k)
        v = self.value.currentText().strip()
        return Anchor(k, int(v) if k == "after_page" and v.isdigit() else v)

    def _update_match(self) -> None:
        if not self.pattern.text().strip():
            self.match.setText("Type a pattern, or use From a file…")
            return
        outputs = set(self.recipe.existing_outputs())
        path, n, msg = ed.find_match(self.source(), self.base, outputs)
        if path is None:
            self.match.setText(f"<span style='color:{style.ERROR}'>No match yet:</span> {msg}")
        else:
            more = f" (newest of {n} matches)" if n > 1 and self.pick.currentData() == "newest" else (
                f" (last by name of {n} matches)" if n > 1 else "")
            self.match.setText(f"<span style='color:{style.OK}'>Uses</span> {path.name}{more}")

    def accept(self) -> None:
        problems = []
        if self.index is not None and not self.name.text().strip():
            problems.append("Give the consultant set a name.")
        if not self.pattern.text().strip():
            problems.append("Choose a file or type a file pattern.")
        if self.index is not None:
            k = self.kind.currentData()
            v = self.value.currentText().strip()
            if k not in ("start", "end") and not v:
                problems.append("Placement needs a sheet number, a pattern like A*, or a page number.")
            if k == "after_page" and not v.isdigit():
                problems.append("After page number needs a whole number.")
        if problems:
            self.error.setText(" ".join(problems))
            return
        super().accept()


class SettingsDialog(QDialog):
    def __init__(self, r: Recipe, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Project settings")
        self.setMinimumWidth(620)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        folder_name = r.base.name
        self.recipe_file = QLineEdit(str(r.path))
        self.recipe_file.setToolTip("Where this project's .dset.yaml file lives. Change it to move the file: its paths "
                                    "are rewritten so they still find the same PDFs and output folder.")
        move = QPushButton("Choose…")
        move.clicked.connect(self._choose_recipe_file)
        form.addRow("Project file", _row(self.recipe_file, move))
        self.name = QLineEdit(str(r.variables.get("name") or ""))
        self.name.setPlaceholderText(f"{r.name}   (shown in the window; the address or folder, if left empty)")
        form.addRow("Project name", self.name)
        self.address = QLineEdit("" if r.variables.get("address") == folder_name else r.variables.get("address", ""))
        self.address.setPlaceholderText(f"{folder_name}   (the folder name, if left empty)")
        form.addRow("Address", self.address)
        self.output_name = QLineEdit(re.split(r"[\\/]", r.output)[-1])
        form.addRow("Output file name", self.output_name)
        form.addRow("", _muted("{address} is the address; {date:%Y_%m%d} is today's date (e.g. 2026_1220). "
                               "The folder is set under Output."))
        self.bookmarks = QComboBox()
        for v, label in [("flat", "One list, in page order"), ("grouped", "Grouped by source"),
                         ("none", "None")]:
            self.bookmarks.addItem(label, v)
        self.bookmarks.setCurrentIndex(max(0, self.bookmarks.findData(r.options.bookmarks)))
        form.addRow("Bookmarks", self.bookmarks)
        self.page_labels = QCheckBox("Label pages with their sheet numbers")
        self.page_labels.setChecked(r.options.page_labels)
        form.addRow("", self.page_labels)
        self.names_from_index = QCheckBox("Name consultant bookmarks from the cover's sheet index")
        self.names_from_index.setChecked(r.options.names_from_index)
        form.addRow("", self.names_from_index)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        v = QVBoxLayout(self)
        v.addLayout(form)
        v.addWidget(buttons)

    def _choose_recipe_file(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Move the project file to", self.recipe_file.text(),
                                              "dset recipes (*.dset.yaml)")
        if path:
            self.recipe_file.setText(str(Path(path)))

    def values(self) -> tuple[str, str, str, str, bool, bool]:
        return (self.name.text().strip(), self.address.text().strip(), self.output_name.text().strip(), self.bookmarks.currentData(),
                self.page_labels.isChecked(), self.names_from_index.isChecked())
