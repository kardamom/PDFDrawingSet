# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

from pathlib import Path

import pymupdf
import pytest

from dset import DsetError
from dset.sheetindex import compare, parse_index

INDEX = [("A0.0", "TITLE SHEET"), ("A1.0", "SITE PLAN"), ("A1.1", "FLOOR PLAN WITH A VERY LONG NAME",),
         ("A3.2", "NOT USED"), ("S1.0", "FOUNDATION PLAN"), ("E1.0", "ELECTRICAL PLAN")]


def make_set(path: Path, bookmarks: list[tuple[str, int]], wrap_third=True) -> Path:
    doc = pymupdf.open()
    pages = max(p for _, p in bookmarks) if bookmarks else 1
    for _ in range(pages):
        doc.new_page(width=2592, height=1728)
    pg = doc[0]
    pg.insert_text((50, 100), "SHEET", fontsize=14)
    pg.insert_text((48, 118), "NUMBER", fontsize=14)
    pg.insert_text((220, 118), "SHEET NAME", fontsize=14)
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


def test_compare(tmp_path):
    bm = [("A0.0 - TITLE SHEET", 1), ("A1.0 - SITE PLN", 2), ("A1.1 - FLOOR PLAN WITH A VERY LONG NAME", 3),
          ("E1.0 - ELECTRICAL PLAN", 4), ("X9.9 - EXTRA", 5), ("Calcs", 6)]
    rep = compare(make_set(tmp_path / "b.pdf", bm))
    status = {r.sheet_id: r.status for r in rep.rows}
    assert status["A0.0"] == "ok" and status["A1.1"] == "ok"
    assert status["A1.0"] == "NAME DIFFERS"
    assert status["A3.2"].startswith("not used")
    assert status["S1.0"] == "NO PDF BOOKMARK"
    assert status["X9.9"] == "NOT IN REVIT SHEET INDEX"
    assert set(rep.problems) == {"Name differs between Revit sheet index and PDF bookmark", "In the Revit sheet index but no PDF bookmark",
                                 "PDF bookmark not in the Revit sheet index", "PDF bookmarks without a sheet number"}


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
