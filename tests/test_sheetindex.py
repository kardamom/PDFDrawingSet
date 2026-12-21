# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

from pathlib import Path

import pymupdf
import pytest

from dset import DsetError
from dset.sheetindex import compare, parse_index

INDEX = [("A0.0", "TITLE SHEET"), ("A1.0", "SITE PLAN"), ("A1.1", "FLOOR PLAN WITH A VERY LONG NAME",),
         ("A3.2", "NOT USED"), ("S1.0", "FOUNDATION PLAN"), ("E1.0", "ELECTRICAL PLAN")]


def make_set(path: Path, bookmarks: list[tuple[str, int]], wrap_third=True,
             headers=("NUMBER", "SHEET NAME")) -> Path:
    doc = pymupdf.open()
    pages = max(p for _, p in bookmarks) if bookmarks else 1
    for _ in range(pages):
        doc.new_page(width=2592, height=1728)
    pg = doc[0]
    if headers[0] == "NUMBER":
        pg.insert_text((50, 100), "SHEET", fontsize=14)
    if len(headers) == 1:  # both headings in one line of text
        pg.insert_text((48, 118), headers[0], fontsize=14)
    else:
        pg.insert_text((48, 118), headers[0], fontsize=14)
        pg.insert_text((220, 118), headers[1], fontsize=14)
    y = 150
    for sid, name in INDEX:
        pg.insert_text((44, y), sid, fontsize=10)
        if wrap_third and sid == "A1.1":
            pg.insert_text((108, y), "FLOOR PLAN WITH A", fontsize=10)
            y += 15
            pg.insert_text((108, y), "VERY LONG NAME", fontsize=10)
        else:
            pg.insert_text((108, y), name, fontsize=10)
        y += 15
    pg.insert_text((270, 165), "1", fontsize=7)  # stray drawing text overlapping the table
    doc.set_toc([[1, t, p] for t, p in bookmarks])
    doc.save(path)
    return path


def test_parse_index(tmp_path):
    idx = parse_index(make_set(tmp_path / "a.pdf", [("A0.0 - TITLE SHEET", 1)]))
    assert [(e.sheet_id, e.name) for e in idx] == INDEX


@pytest.mark.parametrize("headers", [("NAME", "TITLE"), ("NUMBER", "TITLE"), ("NO.", "NAME"), ("SHEET", "NAME"),
                                     ("NUMBER NAME",), ("NAME TITLE",)])
def test_parse_index_other_headers(tmp_path, headers):
    """Sheet lists titled NAME | TITLE (the number under NAME), other plain header words, or both
    headings in one line of text."""
    idx = parse_index(make_set(tmp_path / "a.pdf", [("A0.0 - TITLE SHEET", 1)], headers=headers))
    assert [(e.sheet_id, e.name) for e in idx] == INDEX


def test_compare(tmp_path):
    bm = [("A0.0 - TITLE SHEET", 1), ("A1.0 - SITE PLN", 2), ("A1.1 - FLOOR PLAN WITH A VERY LONG NAME", 3),
          ("E1.0 - ELECTRICAL PLAN", 4), ("X9.9 - EXTRA", 5), ("Calcs", 6)]
    rep = compare(make_set(tmp_path / "b.pdf", bm))
    status = {r.sheet_id: r.status for r in rep.rows}
    assert status["A0.0"] == "OK" and status["A1.1"] == "OK"
    assert status["A1.0"] == "Name differs from the Revit sheet index"
    assert status["A3.2"].startswith("Not used")
    assert status["S1.0"] == "Missing from the PDF"
    assert status["X9.9"] == "Not in the Revit sheet index"
    assert set(rep.problems) == {"Name differs between the Revit sheet index and the PDF", "In the Revit sheet index but missing from the PDF",
                                 "In the PDF but not in the Revit sheet index", "Pages without a sheet number"}


def test_out_of_order(tmp_path):
    bm = [("A0.0 - TITLE SHEET", 1), ("A1.1 - FLOOR PLAN WITH A VERY LONG NAME", 2), ("A1.0 - SITE PLAN", 3)]
    rep = compare(make_set(tmp_path / "c.pdf", bm))
    assert any("Out of order" in k for k in rep.problems)


def test_no_index(tmp_path):
    doc = pymupdf.open()
    doc.new_page()
    doc.save(tmp_path / "d.pdf")
    with pytest.raises(DsetError, match="no sheet index"):
        compare(tmp_path / "d.pdf")


def make_split_set(path: Path, bookmarks: list[tuple[str, int]]) -> Path:
    """A cover laid out like some real Revit sets: the list split into two side-by-side tables, numbers
    in a bigger font than names, and a project description in the numbers' font to the right."""
    doc = pymupdf.open()
    for _ in range(max(p for _, p in bookmarks)):
        doc.new_page(width=2592, height=1728)
    pg = doc[0]
    tables = [(47, [("A0.0", "COVER SHEET"), ("GN", "LA COUNTY NOTES"), ("1 OF 1", "SURVEY"),
                    ("A1.0", "SITE PLAN"), ("A1.0-W1", "SITE WALL PLAN")]),
              (335, [("S-1.1", "STRUCTURAL TITLE SHEET"), ("T24-1", "T24-1"), ("E1.1", "ELECTRICAL PLAN")])]
    for x, rows in tables:
        pg.insert_text((x, 130), "NUMBER", fontsize=14)
        pg.insert_text((x + 125, 130), "SHEET NAME", fontsize=14)
        y = 150
        for sid, name in rows:
            pg.insert_text((x, y), sid, fontsize=14)
            pg.insert_text((x + 75, y), name, fontsize=10)
            y += 20
    for i, text in enumerate(["PROJECT DESCRIPTION", "(N) R-3/U", "2,762 SF (1,562 HOUSE + 600 SF GARAGE +",
                              "600 SF BADMINTON COURT)"]):
        pg.insert_text((2088, 130 + 20 * i), text, fontsize=14)
    pg.insert_text((638, 150), "DEFERRED SUBMITTALS WILL BE MADE FOR:", fontsize=14)
    doc.set_toc([[1, t, p] for t, p in bookmarks])
    doc.save(path)
    return path


def test_parse_split_index(tmp_path):
    idx = parse_index(make_split_set(tmp_path / "s.pdf", [("A0.0 - COVER SHEET", 1)]))
    assert [(e.sheet_id, e.name) for e in idx] == [
        ("A0.0", "COVER SHEET"), ("GN", "LA COUNTY NOTES"), ("1 OF 1", "SURVEY"), ("A1.0", "SITE PLAN"),
        ("A1.0-W1", "SITE WALL PLAN"), ("S-1.1", "STRUCTURAL TITLE SHEET"), ("T24-1", "T24-1"),
        ("E1.1", "ELECTRICAL PLAN")]


def test_compare_unreadable_sheet_number(tmp_path):
    bm = [("A0.0 - COVER SHEET", 1), ("GN - LA COUNTY NOTES", 2), ("1 OF 1 - SURVEY", 3), ("A1.0 - SITE PLAN", 4),
          ("A1.0-W1 - SITE WALL PLAN", 5), ("T24-1 - T24-1", 6), ("E1.1 - ELECTRICAL PLAN", 7)]
    rep = compare(make_split_set(tmp_path / "c.pdf", bm))
    status = {r.sheet_id: r.status for r in rep.rows}
    assert status["1 OF 1"] == "OK" and status["A1.0-W1"] == "OK"
    assert set(rep.problems) == {"In the Revit sheet index but missing from the PDF"}


def test_every_status_is_explained():
    """Each status the check can give has a plain-words meaning for the window's tooltip and the README."""
    from dset import sheetindex as si
    statuses = [si.OK, si.OK_NUMBER_ONLY, si.NOT_USED_OK, si.MISSING, si.BROKEN, si.USED_NOT_USED,
                si.NAME_DIFFERS, si.NOT_LISTED, si.NO_NUMBER]
    assert set(statuses) == set(si.MEANING)
    for st in statuses + [si.NOT_LISTED + si.AND_BROKEN, si.NO_NUMBER + si.AND_BROKEN]:
        assert si.meaning(st), st
        assert st[0].isupper() and (st == "OK" or not st.isupper())  # sentence case, not shouting
    readme = (Path(__file__).parent.parent / "README.md").read_text(encoding="utf-8")
    for st in statuses:
        assert st in readme, f"README's Check output messages doesn't list {st!r}"
