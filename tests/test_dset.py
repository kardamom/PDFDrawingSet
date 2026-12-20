# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

import os
import time
from pathlib import Path

import pikepdf
import pytest

from dset import DsetError, assemble, recipe, sheets, sources
from dset.cli import main


# --------------------------------------------------------------------------- helpers


def make_pdf(path: Path, tag: str, ids: list[str | None], how: str = "labels",
             size=(36 * 72, 24 * 72), named_dests: bool = False) -> Path:
    """Create a PDF whose pages carry /DsetTag = '<tag>:<n>' and sheet numbers via labels or bookmarks."""
    pdf = pikepdf.new()
    for i, _ in enumerate(ids):
        pdf.add_blank_page(page_size=size)
        pdf.pages[-1].obj["/DsetTag"] = pikepdf.String(f"{tag}:{i + 1}")
    if how == "labels":
        nums = pikepdf.Array()
        for i, sid in enumerate(ids):
            nums.extend([i, pikepdf.Dictionary(P=pikepdf.String(f"{sid} - SHEET {i + 1}\x00" if sid else f"p{i}"))])
        pdf.Root.PageLabels = pikepdf.Dictionary(Nums=nums)
    elif how == "bookmarks":
        with pdf.open_outline() as ol:
            for i, sid in enumerate(ids):
                if sid:
                    ol.root.append(pikepdf.OutlineItem(f"{sid} SHEET {i + 1}", i))
    if named_dests:
        names = pikepdf.Array()
        for i, sid in enumerate(ids):
            names.extend([pikepdf.String(f"Dest{i}"), pikepdf.Array([pdf.pages[i].obj, pikepdf.Name.Fit])])
        pdf.Root.Names = pikepdf.Dictionary(Dests=pikepdf.Dictionary(Names=names))
    pdf.save(path)
    return path


def tags(path: Path) -> list[str]:
    with pikepdf.open(path) as pdf:
        return [str(p.obj["/DsetTag"]) for p in pdf.pages]


def write_recipe(folder: Path, text: str) -> Path:
    p = folder / "job.dset.yaml"
    p.write_text(text, encoding="utf-8")
    return p


@pytest.fixture
def job(tmp_path):
    make_pdf(tmp_path / "2026_1113_100 MAIN ST.pdf", "P",
             ["A0.0", "A0.1", "C-1", "C-2", "A1.0", "A1.1", "E1.0"], named_dests=True)
    make_pdf(tmp_path / "Civil.pdf", "C", ["C-1", "C-2", "C-3"], how="bookmarks")
    make_pdf(tmp_path / "Struct.pdf", "S", ["S1.0", "S2.0"], how="none")
    return tmp_path


BASIC = """
address: 100 MAIN ST
output: "{date:%Y_%m%d}_{address} - COMBINED.pdf"
primary: { file: "*100 MAIN ST.pdf" }
inserts:
  - name: Civil
    file: Civil.pdf
    position: { replace: "C-*" }
  - name: Structural
    file: Struct.pdf
    position: { after: "A*" }
"""


# --------------------------------------------------------------------------- parsing


@pytest.mark.parametrize("s,expected", [
    ("A0.0 - TITLE SHEET & PROJECT INFORMATION\x00", "A0.0"),
    ("A1.1.2 - SECOND LEVEL FLOOR PLAN", "A1.1.2"),
    ("T24-1.1 - RESIDENTIAL ENERGY", "T24-1.1"),
    ("GN - L.A. COUNTY PW STANDARD NOTES", "GN"),
    ("C-0.1 TITLE SHEET", "C-0.1"),
    ("S2.01", "S2.01"),
    ("A1.0-W1 - SITE WALL PLAN", "A1.0-W1"),
    ("T24-a - TITLE 24", "T24-a"),  # a single-letter suffix, any case
    ("T24-B", "T24-B"),
    ("A-North elevation", None),
    ("Detail-S0.1", None),
    ("123 Main St,-S2.1.pdf", None),
    ("Sheets and Views", None),
])
def test_parse_title(s, expected):
    assert sheets.parse_title(s)[0] == expected


def test_parse_pages():
    assert recipe.parse_pages("all", 4) == [0, 1, 2, 3]
    assert recipe.parse_pages("2-end", 4) == [1, 2, 3]
    assert recipe.parse_pages("1,3-4", 4) == [0, 2, 3]
    with pytest.raises(DsetError):
        recipe.parse_pages("5", 4)


def test_output_name(job):
    r = recipe.load(write_recipe(job, BASIC))
    from datetime import datetime
    assert r.output_path(datetime(2026, 11, 13)).name == "2026_1113_100 MAIN ST - COMBINED.pdf"


def test_bad_position(job):
    with pytest.raises(DsetError, match="position"):
        recipe.load(write_recipe(job, BASIC.replace('{ after: "A*" }', "middle")))


# --------------------------------------------------------------------------- sources


def test_newest_match_and_conflict_copies(tmp_path):
    a = make_pdf(tmp_path / "100 MAIN ST.pdf", "x", ["A1"])
    b = make_pdf(tmp_path / "2026_1113_100 MAIN ST.pdf", "y", ["A1"])
    c = make_pdf(tmp_path / "2026_1113_100 MAIN ST (1).pdf", "z", ["A1"])
    now = time.time()
    os.utime(a, (now - 100, now - 100))
    os.utime(b, (now - 50, now - 50))
    os.utime(c, (now, now))
    path, notes = sources.resolve("*100 MAIN ST*.pdf", tmp_path, "newest", label="primary")
    assert path.name == b.name
    assert any("conflict" in n for n in notes)


def test_missing_file(tmp_path):
    with pytest.raises(DsetError, match="no file matches"):
        sources.resolve("*.pdf", tmp_path, label="x")


# --------------------------------------------------------------------------- sheet detection


def test_detection_methods(job):
    assert sheets.inspect(job / "2026_1113_100 MAIN ST.pdf").method == "labels"
    info = sheets.inspect(job / "Civil.pdf")
    assert info.method == "bookmarks" and info.ids() == ["C-1", "C-2", "C-3"]
    assert sheets.inspect(job / "Struct.pdf").method == "none"


def test_conflicting_bookmarks_rejected(tmp_path):
    pdf = pikepdf.new()
    for _ in range(2):
        pdf.add_blank_page()
    with pdf.open_outline() as ol:  # two different sheets both pointing at page 1
        ol.root.extend([pikepdf.OutlineItem("S1.0", 0), pikepdf.OutlineItem("S2.0", 0)])
    pdf.save(tmp_path / "x.pdf")
    info = sheets.inspect(tmp_path / "x.pdf", "bookmarks")
    assert info.method == "none" and info.ids() == [None, None]


# --------------------------------------------------------------------------- planning


def order(p):
    return [f"{e.source[0]}:{e.sheet_id or e.page_index + 1}" for e in p.entries]


def test_replace_and_after_pattern(job):
    p = assemble.plan(recipe.load(write_recipe(job, BASIC)))
    assert order(p) == ["p:A0.0", "p:A0.1", "C:C-1", "C:C-2", "C:C-3", "p:A1.0", "p:A1.1",
                        "S:1", "S:2", "p:E1.0"]
    assert [e.sheet_id for e in p.removed] == ["C-1", "C-2"]


@pytest.mark.parametrize("pos,expected_index", [
    ("start", 0), ("end", 7), ('{ before: "A1.0" }', 4), ('{ after: "A0.1" }', 2), ("{ after_page: 1 }", 1),
])
def test_anchors(job, pos, expected_index):
    r = write_recipe(job, f"""
output: out.pdf
primary: {{ file: "*100 MAIN ST.pdf" }}
inserts:
  - name: Structural
    file: Struct.pdf
    position: {pos}
""")
    p = assemble.plan(recipe.load(r))
    assert p.entries[expected_index].source == "Structural"
    assert p.entries[expected_index + 1].source == "Structural"


def test_same_anchor_keeps_recipe_order(job):
    r = write_recipe(job, """
output: out.pdf
primary: { file: "*100 MAIN ST.pdf" }
inserts:
  - { name: One, file: Struct.pdf, position: { after: "A0.0" } }
  - { name: Two, file: Civil.pdf, pages: "1", position: { after: "A0.0" } }
""")
    p = assemble.plan(recipe.load(r))
    assert [e.source for e in p.entries[:5]] == ["primary", "One", "One", "Two", "primary"]


def test_unknown_sheet_is_an_error(job):
    with pytest.raises(DsetError, match="no sheet"):
        assemble.plan(recipe.load(write_recipe(job, BASIC.replace('"A*"', '"X9.9"'))))


def test_outputs_are_never_inputs(job):
    r = recipe.load(write_recipe(job, BASIC.replace('"*100 MAIN ST.pdf"', '"*100 MAIN ST*.pdf"')))
    first = assemble.build(assemble.plan(r))
    os.utime(first, None)  # newest file in the folder
    assert assemble.plan(r).docs["primary"].path.name == "2026_1113_100 MAIN ST.pdf"


# --------------------------------------------------------------------------- building


def test_build_end_to_end(job):
    p = assemble.plan(recipe.load(write_recipe(job, BASIC)))
    out = assemble.build(p)
    assert tags(out) == ["P:1", "P:2", "C:1", "C:2", "C:3", "P:5", "P:6", "S:1", "S:2", "P:7"]
    with pikepdf.open(out) as pdf:
        assert pdf.pages[2].label == "C-1 SHEET 1"
        assert pdf.pages[7].label == "Structural p.1"
        with pdf.open_outline() as ol:
            assert len(ol.root) == 10
        # Named destinations to replaced C-sheets now point at the civil pages with the same number.
        page_of = {pg.obj.objgen: i for i, pg in enumerate(pdf.pages)}
        dests = dict(pikepdf.NameTree(pdf.Root.Names.Dests).items())
        assert page_of[dests["Dest2"][0].objgen] == 2  # old C-1 -> new C-1
        assert page_of[dests["Dest3"][0].objgen] == 3  # old C-2 -> new C-2
        assert page_of[dests["Dest6"][0].objgen] == 9  # E1.0 unchanged


def test_grouped_bookmarks(job):
    text = BASIC + "options: { bookmarks: grouped }\n"
    out = assemble.build(assemble.plan(recipe.load(write_recipe(job, text))))
    with pikepdf.open(out) as pdf, pdf.open_outline() as ol:
        titles = [i.title for i in ol.root]
        assert "Civil" in titles and "Structural" in titles
        civil = next(i for i in ol.root if i.title == "Civil")
        assert len(civil.children) == 3


def test_cli_build_exit_code(job, capsys):
    r = write_recipe(job, BASIC)
    assert main(["build", str(r)]) == 0
    assert "Built" in capsys.readouterr().out
    assert main(["build", str(job / "missing.dset.yaml")]) == 1


# --------------------------------------------------------------------------- project folders & purge


def test_defaults_from_project_folder(tmp_path):
    proj = tmp_path / "100 Main St"
    proj.mkdir()
    make_pdf(proj / "100 MAIN ST.pdf", "P", ["A1.0"])
    write_recipe(proj, 'primary: { file: "*100 MAIN ST.pdf" }\n')
    r = recipe.load(proj)  # a folder is accepted
    from datetime import datetime
    assert r.output_path(datetime(2026, 11, 14)) == proj / "pdf_out" / "2026_1114_100 Main St - COMBINED.pdf"


def test_folder_needs_exactly_one_recipe(tmp_path):
    with pytest.raises(DsetError, match="found no"):
        recipe.load(tmp_path)


def test_purge(job, capsys):
    r = write_recipe(job, BASIC.replace('output: "', 'output: "pdf_out/'))
    out_dir = job / "pdf_out"
    out_dir.mkdir()
    now = time.time()
    names = [f"2026_11{d:02d}_100 MAIN ST - COMBINED.pdf" for d in (1, 2, 3, 4)]
    for i, n in enumerate(names):
        (out_dir / n).write_bytes(b"%PDF")
        os.utime(out_dir / n, (now - 100 + i, now - 100 + i))
    (out_dir / "unrelated.pdf").write_bytes(b"%PDF")

    assert main(["purge", str(r), "--keep", "2"]) == 0  # dry run
    assert len(list(out_dir.iterdir())) == 5
    assert "would delete" in capsys.readouterr().out

    assert main(["purge", str(job), "--keep", "2", "--yes"]) == 0
    assert sorted(p.name for p in out_dir.iterdir()) == sorted(names[2:] + ["unrelated.pdf"])
    assert main(["purge", str(r), "--keep", "0"]) == 1



def test_title_block_pass_reports_page_progress(tmp_path):
    import pymupdf

    from dset import sheets

    path = tmp_path / "set.pdf"
    doc = pymupdf.open()
    for sid in ("A1.0", "A2.0", "A3.0"):
        page = doc.new_page(width=2592, height=1728)
        page.insert_text((2400, 1680), sid, fontsize=36)
    doc.save(path)
    calls = []
    info = sheets.inspect(path, "text", progress=lambda *a: calls.append(a))
    assert [p.sheet_id for p in info.pages] == ["A1.0", "A2.0", "A3.0"]
    assert [(d, t) for _, d, t in calls] == [(0, 3), (1, 3), (2, 3)]


def _stamp_corner(path: Path, texts: dict[int, str]) -> Path:
    """Write a sheet number in the title-block corner of the given pages (0-based)."""
    import pymupdf

    out = path.with_name("stamped-" + path.name)
    with pymupdf.open(path) as doc:
        for i, text in texts.items():
            r = doc[i].rect
            doc[i].insert_text((r.width - 150, r.height - 40), text, fontsize=36)
        doc.save(out)
    return out


def test_title_blocks_are_read_only_where_labels_have_no_number(tmp_path):
    src = make_pdf(tmp_path / "set.pdf", "A", ["A1.0", "A2.0", None, "A4.0"])
    # Page 1's corner disagrees with its label; the label wins because labelled pages aren't read.
    path = _stamp_corner(src, {0: "Z9.9", 2: "A3.0"})
    calls = []
    info = sheets.inspect(path, progress=lambda *a: calls.append(a))
    assert info.ids() == ["A1.0", "A2.0", "A3.0", "A4.0"]
    assert info.method == "labels + title blocks"
    assert [(d, t) for _, d, t in calls] == [(0, 1)]  # one page read, not four


def test_title_block_number_already_in_the_set_is_not_used(tmp_path):
    src = make_pdf(tmp_path / "set.pdf", "A", ["A1.0", "A2.0", None, "A4.0"])
    path = _stamp_corner(src, {2: "A2.0"})
    info = sheets.inspect(path)
    assert info.ids() == ["A1.0", "A2.0", None, "A4.0"]
    assert info.method == "labels"
