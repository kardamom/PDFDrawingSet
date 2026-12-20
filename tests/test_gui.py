# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

"""The runner window, driven headless (Qt's offscreen platform). Skipped without PySide6."""

import os
import shutil
import time
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf  # noqa: E402
from PySide6.QtCore import QCoreApplication, QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from dset.gui.app import PROBLEM, MainWindow  # noqa: E402

SAMPLE = Path(__file__).resolve().parents[1] / "test_projects" / "UA-Test Project-1.pdf"
needs_sample = pytest.mark.skipif(not SAMPLE.is_file(), reason=f"sample project not found: {SAMPLE}")

RECIPE = """\
address: 123 MAIN ST
primary:
  file: "*123 MAIN ST.pdf"
inserts:
  - name: Structural
    file: "*(Structural).pdf"
    position: { after: "A*" }
"""


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path):
    w = MainWindow(settings=QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    opened: list[Path] = []
    w.opener = opened.append
    w.opened = opened
    yield w
    wait_idle(w)
    w.close()


@pytest.fixture
def project(tmp_path) -> Path:
    folder = tmp_path / "123 Main St" / "Drawing Set"
    folder.mkdir(parents=True)
    shutil.copy(SAMPLE, folder / "123 MAIN ST.pdf")
    doc = pymupdf.open()
    sheets = [("S-1.0", "STRUCTURAL NOTES"), ("S-2.0", "FOUNDATION PLAN")]
    for sid, name in sheets:
        page = doc.new_page(width=2592, height=1728)
        page.insert_text((200, 200), name, fontsize=40)
        page.insert_text((2400, 1680), sid, fontsize=36)
    doc.set_toc([[1, f"{sid} - {name}", i + 1] for i, (sid, name) in enumerate(sheets)])
    doc.save(folder / "Smith (Structural).pdf")
    (folder / "123 MAIN ST.dset.yaml").write_text(RECIPE, encoding="utf-8")
    return folder


def wait_idle(w: MainWindow, timeout: float = 120) -> None:
    end = time.time() + timeout
    while w.task is not None:
        QCoreApplication.processEvents()
        time.sleep(0.01)
        if time.time() > end:
            raise TimeoutError("background job did not finish")
    QCoreApplication.processEvents()


def log_text(w: MainWindow) -> str:
    return w.log_view.toPlainText()


def column(table, col: int) -> list[str]:
    return [table.item(r, col).text() for r in range(table.rowCount())]


# --------------------------------------------------------------------------- no sample needed


def test_folder_without_recipe_is_refused(window, tmp_path):
    assert not window.open_project(tmp_path)
    assert "expected one *.dset.yaml recipe" in log_text(window)
    assert window.recipe_path is None
    assert not window.build_btn.isEnabled()
    assert window.sheets_pdf_btn.isEnabled()


def test_buttons_start_disabled_until_a_project_is_open(window):
    for b in (window.preview_btn, window.build_btn, window.sheets_build_btn, window.sheets_master_btn,
              window.folder_btn, window.newest_btn):
        assert not b.isEnabled()


# --------------------------------------------------------------------------- against the sample project


@needs_sample
def test_open_runs_preview_and_colours_inserts(window, project):
    assert window.open_project(project)
    wait_idle(window)
    t = window.pages_table
    assert t.rowCount() == 25
    sheets = column(t, 1)
    sources = column(t, 3)
    # Structural goes after the last A-sheet (A5.1), before E1.0.
    i = sheets.index("S-1.0")
    assert sheets[i - 1] == "A5.1" and sheets[i + 2] == "E1.0"
    assert sources[i] == "Structural" and sources[0] == "Revit export"
    assert t.item(i, 0).background().color() != t.item(0, 0).background().color()
    assert "Smith (Structural).pdf" in window.sources_label.text()
    assert window.windowTitle().startswith("123 MAIN ST")
    assert window.recent() == [str(project)]
    assert window.project_box.itemText(0).startswith("123 MAIN ST")


@needs_sample
def test_sheets_of_newest_build_before_any_build(window, project):
    window.open_project(project)
    wait_idle(window)
    window.check_sheets(master=False)
    wait_idle(window)
    assert "nothing built yet" in log_text(window)


@needs_sample
def test_build_writes_output_and_checks_its_sheets(window, project):
    window.open_project(project)
    wait_idle(window)
    window.open_after.setChecked(True)
    window.build()
    wait_idle(window)

    outs = list((project / "pdf_out").glob("*123 MAIN ST - COMBINED.pdf"))
    assert len(outs) == 1
    assert window.opened == outs
    assert "Built " in log_text(window)

    # The two structural sheets aren't in the sample's Revit sheet index.
    assert window.tabs.currentIndex() == 1
    rep = window.report
    assert rep is not None and rep.path == outs[0]
    problems = [r.sheet_id for r in rep.rows if r.problem]
    assert set(problems) >= {"S-1.0", "S-2.0"}
    t = window.sheets_table
    row = column(t, 0).index("S-1.0")
    assert t.item(row, 0).background().color() == PROBLEM

    window.problems_only.setChecked(True)
    hidden = [t.isRowHidden(i) for i in range(t.rowCount())]
    assert hidden == [not r.problem for r in rep.rows]

    # The newest build and a renamed copy can be checked again.
    window.check_sheets(master=False)
    wait_idle(window)
    assert window.report.path == outs[0]
    renamed = shutil.copy(outs[0], project / "pdf_out" / "renamed_v2.pdf")
    window.check_pdf(renamed)
    wait_idle(window)
    assert window.report.path == Path(renamed)

    window.open_newest()
    assert window.opened[-1] == outs[0]


@needs_sample
def test_sheets_of_revit_export(window, project):
    window.open_project(project)
    wait_idle(window)
    window.check_sheets(master=True)
    wait_idle(window)
    assert window.report.path.name == "123 MAIN ST.pdf"
    assert window.sheets_table.rowCount() >= 23


@needs_sample
def test_recipe_error_is_shown_not_raised(window, project):
    (project / "123 MAIN ST.dset.yaml").write_text(RECIPE.replace('"*(Structural).pdf"', '"*(Civil).pdf"'),
                                                   encoding="utf-8")
    window.open_project(project)
    wait_idle(window)
    assert "ERROR: Structural: no file matches" in log_text(window)
    assert window.build_btn.isEnabled()  # fix the recipe and try again
