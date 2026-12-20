# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

"""The runner window, driven headless (Qt's offscreen platform). Skipped without PySide6."""

import os
import re
import shutil
import time
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf  # noqa: E402
from PySide6.QtCore import QCoreApplication, QSettings, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from dset.gui import style  # noqa: E402
from dset.gui.app import NOT_CHECKED, PROBLEM, MainWindow, placement  # noqa: E402
from dset.recipe import Anchor  # noqa: E402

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
    app = QApplication.instance() or QApplication([])
    style.apply(app)
    return app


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
              window.output_choose_btn, window.output_open_btn, window.newest_btn):
        assert not b.isEnabled()


def test_starts_without_loading_a_recent_project(qapp, tmp_path):
    folder = tmp_path / "Old Job"
    folder.mkdir()
    (folder / "OLD JOB.dset.yaml").write_text('primary: "*.pdf"\n', encoding="utf-8")
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    settings.setValue("recent", [str(folder)])
    w = MainWindow(settings=settings)
    try:
        assert w.recipe_path is None and w.task is None
        assert w.project_box.currentText() == "Choose a project…"
        assert w.project_box.itemText(1).startswith("OLD JOB")
        w._recent_chosen(0)  # the placeholder does nothing
        assert w.recipe_path is None
    finally:
        w.close()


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
    assert column(window.inputs_table, 1) == ["123 MAIN ST.pdf", "Smith (Structural).pdf"]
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


@needs_sample
def test_choose_output_folder_saves_it_in_the_recipe(window, project, tmp_path):
    window.open_project(project)
    wait_idle(window)
    assert window.output_label.text().startswith(str(project / "pdf_out"))
    assert "created by the first build" in window.output_label.text()
    assert window.project_box.currentText().startswith("123 MAIN ST")  # no placeholder once open

    out = tmp_path / "Issued sets"
    assert window.choose_output_folder(out)
    assert window.task is None  # nothing is read again; only the output path changes
    assert window.plan.output.parent == out.resolve()
    assert window.next_label.text() == window.plan.output.name
    recipe_text = (project / "123 MAIN ST.dset.yaml").read_text(encoding="utf-8")
    assert f'output: "{out.resolve().as_posix()}/' in recipe_text
    assert recipe_text.startswith("address: 123 MAIN ST")  # the rest is untouched
    assert window.output_label.text().startswith(str(out.resolve()))
    assert "Output folder set to" in log_text(window)

    window.build()
    wait_idle(window)
    assert len(list(out.glob("*123 MAIN ST - COMBINED.pdf"))) == 1
    assert not (project / "pdf_out").exists()
    assert "created by the first build" not in window.output_label.text()
    window.open_output_folder()
    assert window.opened[-1] == out.resolve()


@needs_sample
def test_progress_panel_shows_while_working(window, project):
    seen: list[tuple[str, int, int]] = []
    shown = window._progress
    window._progress = lambda *a: (seen.append(a), shown(*a))
    window.open_project(project)
    assert window.busy_panel.isVisibleTo(window)
    assert not window.tabs.isEnabled()
    assert window.busy_title.text().startswith("Preview of 123 MAIN ST")
    wait_idle(window)
    assert not window.busy_panel.isVisibleTo(window)
    assert window.tabs.isEnabled()
    steps = [a[0] for a in seen]
    assert any(s.startswith("Reading the Revit export, 123 MAIN ST.pdf") for s in steps)
    assert any(s.startswith("Reading the Structural set, Smith (Structural).pdf") for s in steps)

    seen.clear()
    window.build()
    wait_idle(window)
    steps = [a[0] for a in seen]
    assert any(s.startswith("Saving ") for s in steps)
    assert steps[-1].startswith("Checking the sheets of ")
    assert QApplication.overrideCursor() is None


def test_placement_in_words():
    assert placement(Anchor("after", "A*")) == "after the last A*"
    assert placement(Anchor("after", "A5.1")) == "after A5.1"
    assert placement(Anchor("before", "S*")) == "before the first S*"
    assert placement(Anchor("replace", "C-*")) == "replaces C-*"
    assert placement(Anchor("after_page", 3)) == "after page 3"
    assert placement(Anchor("end")) == "at the end"


def test_tab_and_empty_check_message(window):
    assert window.tabs.tabText(1) == "Check output"
    assert window.report_label.text() == NOT_CHECKED
    assert window.inputs_hint.isVisibleTo(window) and not window.inputs_table.isVisibleTo(window)


@needs_sample
def test_input_files_listed_before_and_after_reading(window, project):
    window.open_project(project)
    t = window.inputs_table
    # Straight away, from the recipe: files found, not read yet.
    assert column(t, 0) == ["Revit export", "Structural"]
    assert column(t, 1) == ["123 MAIN ST.pdf", "Smith (Structural).pdf"]
    assert column(t, 2) == ["project folder", "project folder"]
    assert column(t, 3) == ["core set", "after the last A*"]
    assert column(t, 4) == ["…", "…"]
    wait_idle(window)
    assert column(t, 4) == ["23", "2"]
    assert column(t, 5) == ["Revit page labels", "bookmarks"]
    assert t.item(1, 0).background().color() == window.pages_table.item(21, 0).background().color()


@needs_sample
def test_missing_input_file_is_shown(window, project):
    (project / "Smith (Structural).pdf").unlink()
    window.open_project(project)
    t = window.inputs_table
    assert t.item(1, 1).text() == "missing: nothing matches *(Structural).pdf"
    wait_idle(window)
    assert "no file matches" in log_text(window)


@needs_sample
def test_log_times_each_step(window, project):
    window.open_project(project)
    wait_idle(window)
    text = log_text(window).replace("\xa0", " ")
    assert "Preview of 123 MAIN ST…" in text
    assert re.search(r"\d+\.\d s   Reading the Revit export, 123 MAIN ST\.pdf", text)
    assert re.search(r"\d+\.\d s   Reading the Structural set, Smith \(Structural\)\.pdf", text)
    assert re.search(r"Preview of 123 MAIN ST: done in \d+\.\d s", text)
    window.build()
    wait_idle(window)
    text = log_text(window).replace("\xa0", " ")
    assert re.search(r"\d+\.\d s   Saving ", text)
    assert re.search(r"Building 123 MAIN ST: done in \d+\.\d s", text)


@needs_sample
def test_input_files_never_need_scrollbars(window, project):
    # Eight inserts and a narrow window: every row still shows, with no scrollbars.
    inserts = "".join(f'  - name: Extra {i}\n    file: "*(Structural).pdf"\n    position: end\n' for i in range(8))
    (project / "123 MAIN ST.dset.yaml").write_text(RECIPE + inserts, encoding="utf-8")
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.resize(700, 900)
    window.show()
    window.open_project(project)
    wait_idle(window)
    t = window.inputs_table
    assert t.rowCount() == 10
    assert t.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert t.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert t.verticalScrollBar().maximum() == 0  # nothing hidden below
    assert t.viewport().height() >= t.verticalHeader().length()


def test_consultant_colours_go_by_name():
    c = style.CONSULTANT_COLOURS
    assert style.consultant_colour("Civil") == c["Civil"]
    assert style.consultant_colour("structural") == c["Structural"]
    assert style.consultant_colour("Civil Plans") == c["Civil"]
    assert style.consultant_colour("Title 24") == c["Title 24"]
    others = style.OTHER_CONSULTANT_COLOURS
    assert style.consultant_colour("Arborist", 0) == others[0]
    assert style.consultant_colour("Geotech", 1) == others[1]


def test_colours_can_be_transparent_in_css_order():
    c = style.qcolor("#ff8c1a40")
    assert (c.red(), c.green(), c.blue(), c.alpha()) == (0xff, 0x8c, 0x1a, 0x40)
    assert style.qcolor("#4a3214").alpha() == 255
    with pytest.raises(ValueError, match="not a colour"):
        style.qcolor("HIGH#f99d1b")
