# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

"""Editing recipes from code (dset.recipe_edit) and starting new projects from a folder."""

from pathlib import Path

import pikepdf
import pytest

from dset import DsetError, assemble, recipe, recipe_edit as ed
from dset.recipe import Anchor, Source

RECIPE = """\
# A hand-written recipe
address: 123 MAIN ST          # used in the output name

primary:
  # the Revit export
  file: "*123 MAIN ST.pdf"

inserts:
  - name: Civil
    file: "*(Civil).pdf"
    position: { replace: "C-*" }         # Revit has image copies

  - name: Structural
    file: "*Structural*.pdf"
    position: { after: "A*" }            # after the last A-sheet

options:
  bookmarks: flat           # flat | grouped | none
"""


def labelled_pdf(path: Path, ids: list[str]) -> Path:
    pdf = pikepdf.new()
    nums = pikepdf.Array()
    for i, sid in enumerate(ids):
        pdf.add_blank_page(page_size=(36 * 72, 24 * 72))
        nums.extend([i, pikepdf.Dictionary(P=pikepdf.String(f"{sid} - SHEET {i + 1}"))])
    pdf.Root.PageLabels = pikepdf.Dictionary(Nums=nums)
    pdf.save(path)
    return path


def plain_pdf(path: Path, pages: int = 2) -> Path:
    pdf = pikepdf.new()
    for _ in range(pages):
        pdf.add_blank_page(page_size=(36 * 72, 24 * 72))
    pdf.save(path)
    return path


@pytest.fixture
def project(tmp_path) -> Path:
    folder = tmp_path / "123 Main St"
    folder.mkdir()
    (folder / "123 MAIN ST.dset.yaml").write_text(RECIPE, encoding="utf-8")
    return folder


def text(project: Path) -> str:
    return (project / "123 MAIN ST.dset.yaml").read_text(encoding="utf-8")


# --------------------------------------------------------------------------- edits


def test_edit_insert_keeps_everything_else_exactly(project):
    r = ed.set_insert(project, 1, "Structural", Source("Consultants/*Struc*.pdf", pages="2-end"),
                      Anchor("after", "A5.1"))
    assert r.inserts[1].source.file == "Consultants/*Struc*.pdf"
    assert r.inserts[1].source.pages == "2-end"
    assert r.inserts[1].position == Anchor("after", "A5.1")
    t = text(project)
    # Untouched lines are byte-for-byte the same, comments and spacing included.
    for line in RECIPE.splitlines()[:12]:
        assert line in t.splitlines()
    assert "options:\n  bookmarks: flat           # flat | grouped | none\n" in t
    assert '    file: "Consultants/*Struc*.pdf"\n    pages: "2-end"\n    position: { after: "A5.1" }' in t


def test_default_settings_are_left_out(project):
    ed.set_insert(project, 0, "Civil", Source("*(Civil).pdf", pages="2-end"), Anchor("replace", "C-*"))
    assert 'pages: "2-end"' in text(project)
    ed.set_insert(project, 0, "Civil", Source("*(Civil).pdf"), Anchor("replace", "C-*"))
    assert "pages:" not in text(project)
    assert '    position: { replace: "C-*" }         # Revit has image copies' in text(project)


def test_add_remove_and_move_inserts(project):
    r = ed.set_insert(project, None, "Title 24", Source("*T24*.pdf"), Anchor("end"))
    assert [i.name for i in r.inserts] == ["Civil", "Structural", "Title 24"]
    assert "  - name: Title 24\n    file: \"*T24*.pdf\"\n    position: end\n" in text(project)
    r = ed.move_insert(project, 2, -1)
    assert [i.name for i in r.inserts] == ["Civil", "Title 24", "Structural"]
    r = ed.remove_insert(project, 0)
    assert [i.name for i in r.inserts] == ["Title 24", "Structural"]
    with pytest.raises(DsetError, match="any further"):
        ed.move_insert(project, 0, -1)


def test_set_primary_and_string_form(project):
    r = ed.set_primary(project, Source("Revit/*123 MAIN ST.pdf", pick="name"))
    assert r.primary.file == "Revit/*123 MAIN ST.pdf" and r.primary.pick == "name"
    assert "  # the Revit export\n" in text(project)
    (project / "123 MAIN ST.dset.yaml").write_text('primary: "*.pdf"\n', encoding="utf-8")
    r = ed.set_primary(project, Source("*X.pdf"))
    assert r.primary.file == "*X.pdf"


def test_adding_to_an_empty_inserts_list(project):
    (project / "123 MAIN ST.dset.yaml").write_text(
        'primary:\n  file: "*.pdf"\n\ninserts:\n#  - name: Civil   (an example)\n\noptions:\n  page_labels: true\n',
        encoding="utf-8")
    r = ed.set_insert(project, None, "Civil", Source("*Civil*.pdf"), Anchor("before", "A1*"))
    assert [i.name for i in r.inserts] == ["Civil"]
    assert "#  - name: Civil   (an example)" in text(project)


def test_bad_edit_is_rolled_back(project):
    before = text(project)
    with pytest.raises(DsetError, match="unique"):
        ed.set_insert(project, 1, "Civil", Source("*x.pdf"), Anchor("end"))
    assert text(project) == before


def test_windows_line_endings_survive(project):
    p = project / "123 MAIN ST.dset.yaml"
    p.write_bytes(RECIPE.replace("\n", "\r\n").encode())
    ed.remove_insert(project, 0)
    raw = p.read_bytes()
    assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b"")


def test_settings(project):
    r = ed.set_settings(project, "", "123 MAIN STREET", "{date:%Y-%m-%d} {address} PERMIT.pdf", "grouped", False, True)
    assert r.variables["address"] == "123 MAIN STREET"
    assert r.output == "pdf_out/{date:%Y-%m-%d} {address} PERMIT.pdf"
    assert r.options.bookmarks == "grouped" and r.options.page_labels is False
    r = ed.set_settings(project, "", "", "{address}.pdf", "flat", True, True)
    assert r.variables["address"] == "123 Main St"  # back to the folder name
    with pytest.raises(DsetError, match="can't be empty"):
        ed.set_settings(project, "", "", "sub/x.pdf", "flat", True, True)


def test_project_name(project):
    p = project / "123 MAIN ST.dset.yaml"
    assert recipe.load(p).name == "123 MAIN ST"  # no name: the address
    r = ed.set_settings(project, "Smith Residence", "123 MAIN ST", "{address}.pdf", "flat", True, True)
    assert r.name == "Smith Residence"
    text = p.read_text(encoding="utf-8")
    assert text.index("name: Smith Residence") < text.index("address: 123 MAIN ST")
    r = ed.set_settings(project, "", "", "{address}.pdf", "flat", True, True)
    assert not any(line.startswith("name:") for line in p.read_text(encoding="utf-8").splitlines())
    assert r.name == "123 Main St"  # no name or address: the project folder, not "Drawing Set"


def _resolved(r):
    """Where each source pattern and the output folder point, as absolute paths."""
    folders = [ed.split_file(r.primary.file, r.base)] + [ed.split_file(i.source.file, r.base) for i in r.inserts]
    return [(f.resolve(), n) for f, n in folders], r.output_path().parent.resolve()


def test_move_recipe_keeps_every_path_pointing_at_the_same_place(project):
    before = _resolved(recipe.load(project))
    target = project / "SHEET BUILD" / "Drawing Set" / "Smith.dset.yaml"
    r, notes = ed.move_recipe(project, target)
    assert r.path == target and target.is_file()
    assert not (project / "123 MAIN ST.dset.yaml").exists()
    assert _resolved(r) == before
    t = target.read_text(encoding="utf-8")
    assert 'file: "../../*123 MAIN ST.pdf"' in t and 'file: "../../*(Civil).pdf"' in t
    assert 'output: "../../pdf_out/' in t
    assert "# the Revit export" in t and "# Revit has image copies" in t  # comments survive
    assert (target.parent / "Build.cmd").is_file()
    assert any(n.startswith("Recipe moved from") for n in notes)

    # And back up again, by naming only the folder: the file keeps its name.
    r, _ = ed.move_recipe(target, project)
    assert r.path == project / "Smith.dset.yaml"
    assert _resolved(r) == before
    assert 'file: "*123 MAIN ST.pdf"' in r.path.read_text(encoding="utf-8")


def test_move_recipe_refuses_a_folder_with_a_recipe_or_a_bad_name(project, tmp_path):
    other = tmp_path / "Other"
    other.mkdir()
    (other / "OTHER.dset.yaml").write_text(RECIPE, encoding="utf-8")
    with pytest.raises(DsetError, match="already has a recipe"):
        ed.move_recipe(project, other / "X.dset.yaml")
    with pytest.raises(DsetError, match="must end in .dset.yaml"):
        ed.move_recipe(project, tmp_path / "x.yaml")
    assert (project / "123 MAIN ST.dset.yaml").is_file()
    # Renaming in place works too.
    r, _ = ed.move_recipe(project, project / "SMITH.dset.yaml")
    assert r.path.name == "SMITH.dset.yaml" and len(list(project.glob("*.dset.yaml"))) == 1


# --------------------------------------------------------------------------- locations and patterns


def test_join_and_split_file(tmp_path):
    base = tmp_path / "Proj"
    (base / "Consultants").mkdir(parents=True)
    assert ed.join_file(base, "*.pdf", base) == "*.pdf"
    assert ed.join_file(base / "Consultants", "*Civil*.pdf", base) == "Consultants/*Civil*.pdf"
    out = tmp_path / "Shared"
    assert ed.join_file(out, "*.pdf", base) == f"{out.resolve().as_posix()}/*.pdf"
    assert ed.split_file("Consultants/*Civil*.pdf", base) == ((base / "Consultants").resolve(), "*Civil*.pdf")
    assert ed.split_file("*.pdf", base) == (base.resolve(), "*.pdf")
    assert ed.split_file(f"{out.resolve().as_posix()}/*.pdf", base) == (out.resolve(), "*.pdf")


def test_suggest_pattern():
    assert ed.suggest_pattern("2026_1114_123 MAIN ST.pdf") == "*123 MAIN ST.pdf"
    assert ed.suggest_pattern("2026.12.15_ Smith - Civil Plans signed.pdf", "Civil") == "*Civil*.pdf"
    assert ed.suggest_pattern("PC 1 - Plans (Struc) signed.pdf", "Structural") == "*Struc*.pdf"
    assert ed.suggest_pattern("T24-PRJ-0547 SHEETS.pdf", "Title 24") == "*T24*.pdf"
    # Too broad (would also match another file): the file's own name, with any date dropped.
    assert ed.suggest_pattern("Civil A.pdf", "Civil", ["Civil B.pdf"]) == "*Civil A.pdf"
    assert ed.suggest_pattern("x.pdf", None, ["old x.pdf"]) == "x.pdf"
    assert ed.suggest_pattern("Arborist report.pdf", "Arborist") == "*Arborist*.pdf"


def test_find_match(tmp_path):
    plain_pdf(tmp_path / "a Civil.pdf")
    plain_pdf(tmp_path / "b Civil.pdf")
    path, n, msg = ed.find_match(Source("*Civil*.pdf", pick="name"), tmp_path)
    assert path.name == "b Civil.pdf" and n == 2 and msg == ""
    path, n, msg = ed.find_match(Source("*Survey*.pdf"), tmp_path)
    assert path is None and n == 0 and "no file matches" in msg


# --------------------------------------------------------------------------- new projects


def test_new_project_guesses_sources(tmp_path):
    folder = tmp_path / "123 Main St" / "Drawing Set"
    folder.mkdir(parents=True)
    labelled_pdf(folder / "2026_1220_123 MAIN ST.pdf", ["A0.0", "V1.0", "A1.0", "A2.0", "Q1.0", "E1.0"])
    plain_pdf(folder / "2026.12.15_ Smith - Civil Plans signed.pdf")
    plain_pdf(folder / "PC 1 - Plans (Struc) signed.pdf")
    plain_pdf(folder / "T24-PRJ-0547 SHEETS.pdf")
    plain_pdf(folder / "photos.pdf")

    path, notes = ed.new_project(folder)
    assert path == folder / "123 MAIN ST.dset.yaml"
    r = recipe.load(path)
    assert r.variables["address"] == "123 MAIN ST"
    assert r.name == "123 Main St"
    assert r.primary.file == "*123 MAIN ST.pdf"
    assert [(i.name, i.source.file, i.position) for i in r.inserts] == [
        ("Civil", "*Civil*.pdf", Anchor("after", "V*")),
        ("Structural", "*Struc*.pdf", Anchor("after", "A*")),
        ("Title 24", "*T24*.pdf", Anchor("after", "Q*")),
    ]
    assert any("not added: photos.pdf" in n for n in notes)
    assert any(n.startswith("Revit export: 2026_1220_123 MAIN ST.pdf (6 sheet numbers") for n in notes)
    assert (folder / "Build.cmd").is_file() and (folder / "Sheets.cmd").is_file()
    assert "dset-window.cmd" in (folder / "Build.cmd").read_text()
    # It plans: the consultant sets land where expected.
    p = assemble.plan(r)
    assert [e.source for e in p.entries] == ["primary", "primary", "Civil", "Civil", "primary", "primary",
                                             "Structural", "Structural", "primary", "Title 24", "Title 24",
                                             "primary"]
    with pytest.raises(DsetError, match="already has a recipe"):
        ed.new_project(folder)


def test_new_project_in_an_empty_folder(tmp_path):
    folder = tmp_path / "9 Elm"
    folder.mkdir()
    path, notes = ed.new_project(folder)
    r = recipe.load(path)
    assert r.primary.file == "*9 ELM.pdf" and r.inserts == []
    assert "no PDFs in the folder yet" in notes[0]


def test_default_positions_never_remove_pages():
    for kind, _ in ed.KINDS:
        for ids in ([], ["A0.0", "A1.0", "C-1.0", "S-1.0", "T24-1", "V1.0", "Q1.0"]):
            assert ed.default_position(kind, ids).kind != "replace"


def test_new_project_recognises_a_set_by_its_sheet_numbers(tmp_path):
    folder = tmp_path / "9 Elm"
    folder.mkdir()
    labelled_pdf(folder / "9 ELM.pdf", ["A0.0", "A1.0", "A2.0"])
    labelled_pdf(folder / "9 Elm Ave.DWGS.pdf", ["S0.1", "S1.1", "S2.1"])
    labelled_pdf(folder / "misc.pdf", ["X1", "X2"])
    path, notes = ed.new_project(folder)
    r = recipe.load(path)
    assert [(i.name, i.source.file) for i in r.inserts] == [("Structural", "*9 Elm Ave.DWGS.pdf")]
    assert any("has S-sheets" in n for n in notes) and any("not added: misc.pdf" in n for n in notes)
