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
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from dset.gui import style  # noqa: E402
from dset.gui.app import NOT_CHECKED, PROBLEM, MainWindow, app_icon, placement  # noqa: E402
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
    # Another PDF can still be checked without a project.
    assert window.check_target.currentData() == "pdf" and window.check_btn.isEnabled()


def test_buttons_start_disabled_until_a_project_is_open(window):
    for b in (window.preview_btn, window.build_btn, window.output_choose_btn, window.output_open_btn,
              window.newest_btn, window.check_last_btn):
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
        assert w.project_box.itemText(1).startswith("Old Job")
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
    assert window.windowTitle().startswith("123 MAIN ST — PDF Drawing Set")
    assert window.recent() == [str(project / '123 MAIN ST.dset.yaml')]
    assert window.project_box.itemText(0) == f"123 MAIN ST    —    {project / '123 MAIN ST.dset.yaml'}"


@needs_sample
def test_check_list_before_any_build(window, project):
    window.open_project(project)
    wait_idle(window)
    choices = [window.check_target.itemText(i) for i in range(window.check_target.count())]
    assert choices == ["Last build  —  none yet", "Revit export  —  123 MAIN ST.pdf", "Another PDF…"]
    assert not window.check_target.model().item(0).isEnabled()
    assert window.check_target.currentData() == "revit"  # the last build can't be chosen yet
    assert not window.check_last_btn.isEnabled()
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

    # The Check list now offers the build; Check (and the Output panel's Check) check it again.
    assert window.check_target.currentData() == "build"
    assert window.check_target.currentText() == f"Last build  —  {outs[0].name}"
    assert window.check_last_btn.isEnabled()
    window.report = None
    window.run_check()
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
    window.check_target.setCurrentIndex(window.check_target.findData("revit"))
    window.run_check()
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
    # No project yet: the start page explains what a project is, instead of an empty workspace.
    assert window.stack.currentWidget() is window.start_page
    assert ".dset.yaml" in window.start_page.findChildren(QLabel)[1].text()
    assert window.start_new_btn.isEnabled() and window.start_open_btn.isEnabled()
    assert not window.start_recent.isVisibleTo(window)  # nothing recent yet


def test_start_page_lists_recent_project_files(qapp, tmp_path):
    """Recent projects are remembered by their project file; folders saved by older versions still
    work, and a click on the start page opens the project."""
    folder = tmp_path / "Old Job" / "Drawing Set"
    folder.mkdir(parents=True)
    rp = folder / "OLD JOB.dset.yaml"
    rp.write_text('name: Old Job\naddress: OLD JOB\nprimary:\n  file: "*.pdf"\n', encoding="utf-8")
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    settings.setValue("recent", [str(folder)])  # as older versions saved it
    w = MainWindow(settings)
    w.opener = lambda p: None
    try:
        assert w.recent() == [str(rp)]
        assert w.stack.currentWidget() is w.start_page
        assert w.start_recent.isVisibleTo(w) and w.start_recent.count() == 1
        card = w.start_recent.itemWidget(w.start_recent.item(0))
        assert [lb.text() for lb in card.findChildren(QLabel)] == ["Old Job", str(rp), "Open  ›"]
        w.start_recent.itemClicked.emit(w.start_recent.item(0))
        wait_idle(w)
        assert w.recipe_path == rp and w.stack.currentWidget() is w.work_page
    finally:
        w.close()


@needs_sample
def test_input_files_listed_before_and_after_reading(window, project):
    window.open_project(project)
    t = window.inputs_table
    # Straight away, from the recipe: files found, not read yet.
    assert column(t, 0) == ["Revit export", "Structural"]
    assert column(t, 1) == ["123 MAIN ST.pdf", "Smith (Structural).pdf"]
    assert column(t, 2) == ["project folder", "project folder"]
    assert window.project_folder_label.text() == str(project)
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


# --------------------------------------------------------------------------- editing the recipe


def recipe_text(project: Path) -> str:
    return (project / "123 MAIN ST.dset.yaml").read_text(encoding="utf-8")


@needs_sample
def test_edit_buttons_follow_the_selection(window, project):
    window.open_project(project)
    wait_idle(window)
    assert not window.edit_btn.isEnabled() and window.add_btn.isEnabled()
    window.inputs_table.selectRow(0)  # the Revit export: editable, not removable or movable
    assert window.edit_btn.isEnabled() and not window.remove_btn.isEnabled()
    window.inputs_table.selectRow(1)  # the only consultant: removable, not movable
    assert window.remove_btn.isEnabled()
    assert not window.up_btn.isEnabled() and not window.down_btn.isEnabled()


@needs_sample
def test_edit_a_consultant_set_in_the_dialog(window, project):
    window.open_project(project)
    wait_idle(window)
    sub = project / "Consultants"
    sub.mkdir()
    shutil.move(project / "Smith (Structural).pdf", sub / "2026.12.15 Smith (Structural).pdf")

    def fill(d):
        assert d.name.text() == "Structural"
        assert d.kind.currentData() == "after" and d.value.currentText() == "A*"
        assert "A*" in [d.value.itemText(i) for i in range(d.value.count())]  # from the Revit export
        assert "No match yet" in d.match.text()
        d._choose_file(str(sub / "2026.12.15 Smith (Structural).pdf"))
        assert d.pattern.text() == "*Structural*.pdf"
        assert "Uses</span> 2026.12.15 Smith (Structural).pdf" in d.match.text()
        d.kind.setCurrentIndex(d.kind.findData("before"))
        d.value.setCurrentText("A1.0")
        return True

    window.dialog_runner = fill
    assert window.edit_source(1)
    t = recipe_text(project)
    assert '  - name: Structural\n    file: "Consultants/*Structural*.pdf"\n    position: { before: "A1.0" }' in t
    wait_idle(window)
    assert window.plan is not None
    assert "before A1.0" in window.inputs_table.item(1, 3).text()
    assert "Consultants" in window.inputs_table.item(1, 2).text()
    assert "Recipe saved: edited Structural" in window.log_view.toPlainText()


@needs_sample
def test_add_move_and_remove_consultants(window, project):
    window.open_project(project)
    wait_idle(window)
    pymupdf.open(project / "Smith (Structural).pdf").save(project / "Jones Civil Plans.pdf")

    def add(d):
        assert d.windowTitle() == "Add consultant set"
        d._choose_file(str(project / "Jones Civil Plans.pdf"))
        assert d.name.text() == "Civil" and d.pattern.text() == "*Civil*.pdf"
        d.kind.setCurrentIndex(d.kind.findData("after"))
        d.value.setCurrentText("A0.0")
        return True

    window.dialog_runner = add
    assert window.add_source()
    wait_idle(window)
    assert [window.inputs_table.item(i, 0).text() for i in range(3)] == ["Revit export", "Structural", "Civil"]
    assert window.inputs_table.selectionModel().selectedRows()[0].row() == 2
    assert window.move_source(-1)
    wait_idle(window)
    assert [window.inputs_table.item(i, 0).text() for i in range(3)] == ["Revit export", "Civil", "Structural"]
    window.confirm = lambda name: name == "Structural"
    window.inputs_table.selectRow(2)
    assert window.remove_source()
    wait_idle(window)
    assert window.inputs_table.rowCount() == 2
    assert "Structural" not in recipe_text(project)


@needs_sample
def test_dialog_refuses_incomplete_values(window, project):
    window.open_project(project)
    wait_idle(window)
    before = recipe_text(project)

    def blank(d):
        d.name.setText("")
        d.accept()
        assert "Give the consultant set a name" in d.error.text() and not d.result()
        return False

    window.dialog_runner = blank
    assert not window.add_source()
    assert recipe_text(project) == before


@needs_sample
def test_project_settings(window, project):
    window.open_project(project)
    wait_idle(window)

    def fill(d):
        assert d.address.text() == "123 MAIN ST"
        d.output_name.setText("{address} PERMIT SET.pdf")
        d.bookmarks.setCurrentIndex(d.bookmarks.findData("grouped"))
        return True

    window.dialog_runner = fill
    assert window.edit_settings()
    wait_idle(window)
    t = recipe_text(project)
    assert 'output: "pdf_out/{address} PERMIT SET.pdf"' in t and "bookmarks: grouped" in t
    assert window.plan.output.name == "123 MAIN ST PERMIT SET.pdf"

    def name(d):
        assert d.name.text() == ""
        d.name.setText("Smith Residence")
        return True

    window.dialog_runner = name
    assert window.edit_settings()
    wait_idle(window)
    assert "name: Smith Residence" in recipe_text(project)
    assert window.windowTitle().startswith("Smith Residence — PDF Drawing Set")
    assert window.project_box.itemText(0).startswith("Smith Residence    —    ")

    # Moving the recipe: the window follows it, and the old folder leaves the recent list.
    target = project / "Sheets" / "Smith.dset.yaml"

    def move(d):
        assert d.recipe_file.text() == str(project / "123 MAIN ST.dset.yaml")
        d.recipe_file.setText(str(target))
        return True

    window.dialog_runner = move
    assert window.edit_settings()
    wait_idle(window)
    assert window.recipe_path == target and target.is_file()
    assert window.recent() == [str(target)]
    assert window.plan is not None and window.plan.docs  # the preview still finds every PDF
    assert "Recipe moved from" in log_text(window)


@needs_sample
def test_new_project_from_a_folder(window, tmp_path):
    folder = tmp_path / "9 Elm St" / "Drawing Set"
    folder.mkdir(parents=True)
    shutil.copy(SAMPLE, folder / "2026_1220_9 ELM ST.pdf")
    doc = pymupdf.open()
    doc.new_page(width=2592, height=1728)
    doc.save(folder / "Elm (Struc) signed.pdf")
    assert window.new_project(folder)
    wait_idle(window)
    assert (folder / "9 ELM ST.dset.yaml").is_file()
    assert [window.inputs_table.item(i, 0).text() for i in range(2)] == ["Revit export", "Structural"]
    log = window.log_view.toPlainText()
    assert "New project: wrote 9 ELM ST.dset.yaml" in log and "Structural: Elm (Struc) signed.pdf" in log
    assert window.plan is not None and window.plan.output.name.endswith("9 ELM ST - COMBINED.pdf")
    assert not window.new_project(folder)  # already has a recipe


@needs_sample
def test_open_last_build_only_when_there_is_one(window, project):
    window.open_project(project)
    wait_idle(window)
    assert window.newest_btn.text() == "Open last build" and window.newest_btn.objectName() == "accent"
    assert not window.newest_btn.isEnabled() and window.newest_label.text() == "none yet"
    window.build()
    wait_idle(window)
    assert window.newest_btn.isEnabled()
    window.open_newest()
    assert window.opened and window.opened[-1].suffix == ".pdf"


def test_app_icon_has_every_taskbar_size(qapp):
    icon = app_icon()
    assert not icon.isNull()
    sizes = {s.width() for s in icon.availableSizes()}
    assert {16, 24, 32, 48, 256} <= sizes


@needs_sample
def test_stale_inputs_are_flagged_beside_build_without_asking(window, project):
    window.open_project(project)
    wait_idle(window)
    t = window.inputs_table
    assert t.horizontalHeaderItem(7).text() == "Since last build"
    assert "being written?" in t.item(0, 7).text()  # the sample was copied in moments ago
    assert window.stale_label.isVisibleTo(window)
    assert "Check 2 input files" in window.stale_label.text()
    assert "may still be being written" in window.stale_label.toolTip()
    window.build()  # builds straight away, noting the warnings in the log
    wait_idle(window)
    assert list((project / "pdf_out").glob("*.pdf"))
    assert "WARNING: Revit export: modified moments ago" in log_text(window)

    # Aging the inputs now makes them older than what that build used: flagged as OLDER.
    old = time.time() - 3 * 24 * 3600
    for pdf in project.glob("*.pdf"):
        os.utime(pdf, (old, old))
    window.open_project(project)
    wait_idle(window)
    assert window.inputs_table.item(0, 7).text() == "OLDER"
    # With no build to compare with and nothing being written, the line goes away.
    shutil.rmtree(project / "pdf_out")
    window.open_project(project)
    wait_idle(window)
    assert not window.stale_label.isVisibleTo(window)


# --------------------------------------------------------------------------- menus, About, errors


def test_menus_show_the_shortcuts(window):
    menus = {m.title().replace("&", ""): m for m in (a.menu() for a in window.menuBar().actions())}
    assert list(menus) == ["File", "Edit", "Build", "Help"]

    def actions(name):
        return {a.text().replace("&", ""): a.shortcut().toString() for a in menus[name].actions() if a.text()}
    assert actions("File")["New project…"] == "Ctrl+N" and actions("File")["Open project…"] == "Ctrl+O"
    assert actions("Build") == {"Preview": "F5", "Build": "Ctrl+B", "Check": "Ctrl+K", "Open last build": "",
                                "Open output folder": ""}
    assert "About PDF Drawing Set" in actions("Help") and actions("Help")["User guide"] == "F1"
    # No project: the Build menu's commands are off, like the buttons.
    window._sync_menus()
    assert not window.act_preview.isEnabled() and not window.act_build.isEnabled()
    assert window.act_new.isEnabled() and window.act_open.isEnabled()


@needs_sample
def test_open_recent_menu(window, project):
    window.open_project(project)
    wait_idle(window)
    texts = [a.text() for a in window.recent_menu.actions()]
    assert texts == [f"123 MAIN ST    —    {project / '123 MAIN ST.dset.yaml'}"]
    window._sync_menus()
    assert window.act_preview.isEnabled() and window.act_settings.isEnabled()


def test_about_box_has_the_legal_notices(window):
    from dset import __version__
    from dset.gui.support import INFO
    seen = []
    window.dialog_runner = lambda d: seen.append(d) or False
    window.show_about()
    text = seen[0].text.text()
    assert f"Version {__version__}" in text and "GNU Affero General Public License" in text
    assert "free software" in text and "absolutely no warranty" in text and INFO.source_url in text
    assert "PyMuPDF" in seen[0].versions and "Qt" in seen[0].versions
    assert INFO.licence_file is not None and INFO.licence_file.is_file()


def test_unexpected_errors_are_logged_and_shown(window, tmp_path, monkeypatch):
    import logging
    import sys
    from dset.gui import qt_common
    from dset.gui.support import INFO
    path = qt_common.setup_logging(INFO, tmp_path / "logs")
    shown = []
    monkeypatch.setattr(qt_common, "show_error", lambda info, parent, report, opener: shown.append(report))
    old = sys.excepthook
    try:
        qt_common.install_excepthook(INFO, lambda: window, window.opener)
        try:
            raise ValueError("something odd")
        except ValueError:
            sys.excepthook(*sys.exc_info())
    finally:
        sys.excepthook = old
    window.log("a line from the window")
    for h in logging.getLogger("dset").handlers:
        h.flush()
    text = path.read_text(encoding="utf-8")
    assert len(shown) == 1 and "ValueError: something odd" in shown[0]
    assert "ValueError: something odd" in text and "a line from the window" in text
    for h in list(logging.getLogger("dset").handlers):  # leave no file open for other tests
        if getattr(h, "baseFilename", "").startswith(str(tmp_path)):
            logging.getLogger("dset").removeHandler(h)
            h.close()


@needs_sample
def test_undo_puts_the_project_file_back(window, project):
    rp = project / "123 MAIN ST.dset.yaml"
    original = rp.read_bytes()
    window.open_project(project)
    wait_idle(window)
    window._sync_menus()
    assert not window.act_undo.isEnabled()
    window.inputs_table.selectRow(1)
    window.confirm = lambda name: True
    assert window.remove_source()
    wait_idle(window)
    assert b"Structural" not in rp.read_bytes()
    window._sync_menus()
    assert window.act_undo.isEnabled() and window.act_undo.text() == "&Undo: removed Structural"
    assert window.undo()
    wait_idle(window)
    assert rp.read_bytes() == original
    assert window.inputs_table.rowCount() == 2
    window._sync_menus()
    assert not window.act_undo.isEnabled()


@needs_sample
def test_undo_a_move_of_the_project_file(window, project, monkeypatch):
    from dset.gui.editor import SettingsDialog
    rp = project / "123 MAIN ST.dset.yaml"
    original = rp.read_bytes()
    window.open_project(project)
    wait_idle(window)
    target = project.parent / "Moved" / "123 MAIN ST.dset.yaml"

    def run(d):
        if isinstance(d, SettingsDialog):
            d.recipe_file.setText(str(target))
            return True
        return False
    window.dialog_runner = run
    assert window.edit_settings()
    wait_idle(window)
    assert window.recipe_path == target and not rp.exists()
    assert window.undo()
    wait_idle(window)
    assert window.recipe_path == rp and rp.read_bytes() == original and not target.exists()
    assert window.recent()[0] == str(rp) and str(target) not in window.recent()


@needs_sample
def test_close_project_returns_to_the_start_page(window, project):
    window.open_project(project)
    wait_idle(window)
    window._sync_menus()
    assert window.act_close.isEnabled()
    assert window.close_project()
    assert window.recipe_path is None and window.stack.currentWidget() is window.start_page
    assert window.windowTitle().startswith("PDF Drawing Set")
    assert window.project_box.currentText() == "Choose a project…"
    assert not window.preview_btn.isEnabled() and not window.build_btn.isEnabled()
    window._sync_menus()
    assert not window.act_close.isEnabled() and not window.act_preview.isEnabled()
    assert window.open_project(project)  # and it opens again
    wait_idle(window)


def test_relative_folder_names():
    from dset.gui.app import relative_folder
    base = Path("D:/Jobs/123 Main St/Sheet build/Drawing Set")
    assert relative_folder(base, base) == "project folder"
    assert relative_folder(base / "T24", base) == "project folder\\T24"
    assert relative_folder(base.parent, base) == "1 folder up"
    assert relative_folder(base.parents[1] / "Structural", base) == "2 folders up\\Structural"
    assert relative_folder(Path("D:/Elsewhere/PDFs"), base) == str(Path("D:/Elsewhere/PDFs"))
    assert relative_folder(Path("E:/Other"), base) == str(Path("E:/Other"))


@needs_sample
def test_project_folder_line_opens_the_folder(window, project):
    window.open_project(project)
    wait_idle(window)
    assert window.project_open_btn.isEnabled()
    window.project_open_btn.click()
    assert window.opened[-1] == project
    window.close_project()
    assert window.project_folder_label.text() == "-"
