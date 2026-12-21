# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

"""End-to-end tests against the sample Revit export in test_projects/.

The sample is a real Revit template export (23 sheets, A0.0 … P1.0) whose cover carries a
"NUMBER / NAME" sheet index. Consultant PDFs are generated per test. The whole module is
skipped if the sample PDF is not present.
"""

import time
from pathlib import Path

import pikepdf
import pymupdf
import pytest

from dset import assemble, recipe, sheets
from dset.sheetindex import compare, parse_index

SAMPLE = Path(__file__).resolve().parents[1] / "test_projects" / "UA-Test Project-1.pdf"
pytestmark = pytest.mark.skipif(not SAMPLE.is_file(), reason=f"sample project not found: {SAMPLE}")

SAMPLE_IDS = ["A0.0", "A0.1", "A0.2", "A0.2.1", "A0.3.1", "A0.3.2", "A0.3.3", "A0.3.4", "A0.3.5",
              "A0.4", "A0.4.1", "A0.5", "GN", "V1.0", "A1.0", "A1.1", "A1.2", "A1.3", "A2.0", "A3.0",
              "A5.1", "E1.0", "P1.0"]


# --------------------------------------------------------------------------- helpers


def consultant_pdf(path: Path, sheets_: list[tuple[str, str]]) -> Path:
    """A 36x24 consultant set: sheet number in the title-block corner, one bookmark per sheet."""
    doc = pymupdf.open()
    for sid, name in sheets_:
        page = doc.new_page(width=2592, height=1728)
        page.insert_text((200, 200), f"{name} (generated test sheet)", fontsize=40)
        page.insert_text((2400, 1680), sid, fontsize=36)
    doc.set_toc([[1, f"{sid} - {name}", i + 1] for i, (sid, name) in enumerate(sheets_)])
    doc.save(path)
    return path


def make_project(folder: Path, inserts: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "TEST.dset.yaml").write_text(
        f'address: TEST PROJECT\nprimary:\n  file: "{SAMPLE.as_posix()}"\ninserts:\n{inserts}',
        encoding="utf-8")
    return folder


def render(doc: pymupdf.Document, i: int) -> bytes:
    return doc[i].get_pixmap(dpi=12).samples


def labels(path: Path) -> list[str]:
    with pikepdf.open(path) as pdf:
        return [sheets.clean(p.label) for p in pdf.pages]


def outline(path: Path) -> list[tuple[str, int]]:
    with pikepdf.open(path) as pdf:
        return [(t, i) for t, i, _ in sheets.outline_entries(pdf)]


def internal_links(path: Path) -> list[tuple[str, str]]:
    """(label of page the link is on, label of page it goes to) for every internal link."""
    doc = pymupdf.open(path)
    labs = labels(path)
    out = []
    for i, page in enumerate(doc):
        for link in page.get_links():
            if link["kind"] in (pymupdf.LINK_GOTO, pymupdf.LINK_NAMED):
                target = link.get("page", -1)
                out.append((labs[i], labs[target] if target is not None and 0 <= target < len(labs) else "BROKEN"))
    return out


# --------------------------------------------------------------------------- the sample itself


def test_sheet_detection():
    info = sheets.inspect(SAMPLE)
    assert info.method == "labels"
    assert info.ids() == SAMPLE_IDS
    assert info.dangling_bookmarks == []
    assert {p.size for p in info.pages} == {"36x24"}


def test_sheet_index_number_name_header():
    idx = parse_index(SAMPLE)
    assert [e.sheet_id for e in idx] == SAMPLE_IDS
    assert idx[0].name == "PROJECT INFORMATION"
    assert idx[-1].name == "PLUMBING PLAN"
    rep = compare(SAMPLE)
    assert rep.problems == {}
    assert all(r.status == "OK" for r in rep.rows)


def test_sample_has_sheet_links():
    links = internal_links(SAMPLE)
    assert len(links) == 6
    assert {src.split(" ")[0] for src, _ in links} == {"A1.0", "A1.1"}
    assert {dst.split(" ")[0] for _, dst in links} == {"A2.0", "A3.0"}


# --------------------------------------------------------------------------- build: insert after the last A-sheet


@pytest.fixture(scope="module")
def built_insert(tmp_path_factory):
    folder = tmp_path_factory.mktemp("insert") / "Test Project"
    consultant_pdf(folder.parent / "structural.pdf", [("S1.0", "FOUNDATION PLAN"), ("S2.0", "ROOF FRAMING")])
    make_project(folder, f'  - name: Structural\n    file: "{(folder.parent / "structural.pdf").as_posix()}"\n'
                         f'    position: {{ after: "A*" }}\n')
    p = assemble.plan(recipe.load(folder))
    t0 = time.time()
    out = assemble.build(p)
    return p, out, time.time() - t0


def test_insert_order(built_insert):
    p, out, _ = built_insert
    expected = SAMPLE_IDS[:21] + ["S1.0", "S2.0"] + SAMPLE_IDS[21:]
    assert [e.sheet_id for e in p.entries] == expected
    assert [l.split(" ")[0] for l in labels(out)] == expected
    assert out.name.endswith("_TEST PROJECT - COMBINED.pdf") and out.parent.name == "pdf_out"


def test_insert_pages_identical_to_sources(built_insert):
    p, out, _ = built_insert
    result = pymupdf.open(out)
    sources = {name: pymupdf.open(doc.path) for name, doc in p.docs.items()}
    assert len(result) == len(p.entries) == 25
    for i, e in enumerate(p.entries):
        assert render(result, i) == render(sources[e.source], e.page_index), f"page {i + 1} ({e.sheet_id}) differs"


def test_insert_bookmarks_and_labels(built_insert):
    p, out, _ = built_insert
    ol = outline(out)
    assert [i for _, i in ol] == list(range(25))  # one bookmark per page, in page order, none dangling
    assert ol[0][0] == "A0.0 - PROJECT INFORMATION"
    assert ol[21][0] == "S1.0 - FOUNDATION PLAN"
    assert [t for t, _ in ol] == labels(out)


def test_insert_links_still_work(built_insert):
    _, out, _ = built_insert
    assert sorted(internal_links(out)) == sorted(internal_links(SAMPLE))


def test_insert_sheets_check(built_insert):
    _, out, _ = built_insert
    rep = compare(out)
    # The generated S-sheets aren't on the sample's Revit sheet index; everything else matches.
    assert set(rep.problems) == {"In the PDF but not in the Revit sheet index"}
    assert len(rep.problems["In the PDF but not in the Revit sheet index"]) == 2
    assert sum(r.status == "OK" for r in rep.rows) == 23


def test_build_is_quick(built_insert):
    _, _, seconds = built_insert
    assert seconds < 30, f"build took {seconds:.1f}s"


# --------------------------------------------------------------------------- build: replace a placeholder sheet


@pytest.fixture(scope="module")
def built_replace(tmp_path_factory):
    folder = tmp_path_factory.mktemp("replace") / "Test Project"
    survey = consultant_pdf(folder.parent / "survey.pdf", [("V1.0", "SURVEY"), ("V1.1", "TOPOGRAPHIC SURVEY")])
    make_project(folder, f'  - name: Survey\n    file: "{survey.as_posix()}"\n    position: {{ replace: "V1.0" }}\n')
    p = assemble.plan(recipe.load(folder))
    return p, assemble.build(p)


def test_replace_order(built_replace):
    p, out = built_replace
    expected = SAMPLE_IDS[:13] + ["V1.0", "V1.1"] + SAMPLE_IDS[14:]
    assert [e.sheet_id for e in p.entries] == expected
    assert [e.sheet_id for e in p.removed] == ["V1.0"]
    assert [e.source for e in p.entries[13:15]] == ["Survey", "Survey"]
    assert len(labels(out)) == 24


def test_replace_links_follow_shifted_pages(built_replace):
    # Everything after the survey moved down one page; the A1.x callouts must still land on A2.0/A3.0.
    _, out = built_replace
    assert sorted(internal_links(out)) == sorted(internal_links(SAMPLE))


def test_replace_named_destination_redirected(built_replace):
    _, out = built_replace
    with pikepdf.open(out) as pdf:
        page_of = {pg.obj.objgen: i for i, pg in enumerate(pdf.pages)}
        targets = []
        for _, v in pikepdf.NameTree(pdf.Root.Names.Dests).items():
            arr = v.get("/D") if isinstance(v, pikepdf.Dictionary) else v
            targets.append(page_of.get(arr[0].objgen))
    assert None not in targets  # no destination points at the removed placeholder page
    assert 13 in targets        # the old V1.0 destination now opens the consultant's V1.0


def test_replace_sheets_check(built_replace):
    _, out = built_replace
    rep = compare(out)
    assert set(rep.problems) == {"In the PDF but not in the Revit sheet index"}  # only V1.1 is extra
    assert rep.problems["In the PDF but not in the Revit sheet index"] == ["V1.1 - TOPOGRAPHIC SURVEY"]
