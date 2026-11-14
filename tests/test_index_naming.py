# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

from pathlib import Path

import pikepdf
import pymupdf

from dset import assemble, recipe

INDEX = [("A0.0", "TITLE SHEET"), ("A1.0", "SITE PLAN"), ("S1.0", "FOUNDATION PLAN"), ("S2.0", "FRAMING PLAN"),
         ("HF1", "HARDY FRAME DETAILS"), ("HF2", "HARDY FRAME DETAILS"), ("E1.0", "ELECTRICAL PLAN")]


def primary(path: Path, index=INDEX):
    doc = pymupdf.open()
    ids = ["A0.0", "A1.0", "E1.0"]
    for _ in ids:
        doc.new_page(width=2592, height=1728)
    pg = doc[0]
    pg.insert_text((48, 118), "NUMBER", fontsize=14)
    pg.insert_text((220, 118), "SHEET NAME", fontsize=14)
    for k, (sid, name) in enumerate(index):
        pg.insert_text((44, 150 + 15 * k), sid, fontsize=10)
        pg.insert_text((108, 150 + 15 * k), name, fontsize=10)
    doc.set_toc([[1, f"{sid} - X", i + 1] for i, sid in enumerate(ids)])
    doc.save(path)


def structural(path: Path, numbered: int, unnumbered: int):
    """Pages carry sheet numbers via bookmarks (number only), then unnumbered pages."""
    doc = pymupdf.open()
    for _ in range(numbered + unnumbered):
        doc.new_page(width=2592, height=1728)
    doc.set_toc([[1, f"S{k + 1}.0", k + 1] for k in range(numbered)])
    doc.save(path)


RECIPE = """
output: out.pdf
primary: { file: master.pdf }
inserts:
  - { name: Structural, file: struct.pdf, position: { after: "A*" } }
"""


def run(tmp_path, numbered, unnumbered, index=INDEX, extra=""):
    primary(tmp_path / "master.pdf", index)
    structural(tmp_path / "struct.pdf", numbered, unnumbered)
    (tmp_path / "r.dset.yaml").write_text(RECIPE + extra)
    return assemble.plan(recipe.load(tmp_path / "r.dset.yaml"))


def titles(p):
    return [assemble.display_title(e) for e in p.entries if e.source == "Structural"]


def test_names_and_numbers_filled(tmp_path):
    p = run(tmp_path, 2, 2)
    assert titles(p) == ["S1.0 - FOUNDATION PLAN", "S2.0 - FRAMING PLAN",
                         "HF1 - HARDY FRAME DETAILS", "HF2 - HARDY FRAME DETAILS"]
    out = assemble.build(p)
    with pikepdf.open(out) as pdf, pdf.open_outline() as ol:
        assert [i.title for i in ol.root][2:6] == titles(p)


def test_count_mismatch_leaves_pages_alone(tmp_path):
    p = run(tmp_path, 2, 3)  # index lists 2 sheets between S2.0 and E1.0, PDF has 3 unnumbered pages
    assert titles(p)[2:] == ["Structural p.3", "Structural p.4", "Structural p.5"]
    assert any("lists 2 sheet(s) between S2.0 and E1.0" in n for n in p.notes)


def test_existing_names_not_overwritten(tmp_path):
    p = run(tmp_path, 2, 0)
    p.entries[2].title = "S1.0 - CONSULTANT NAME"  # simulate a named consultant bookmark
    # rerun the naming step directly
    assemble._names_from_index(tmp_path / "master.pdf", p.entries, [])
    assert p.entries[2].title == "S1.0 - CONSULTANT NAME"


def test_option_off(tmp_path):
    p = run(tmp_path, 2, 2, extra="options: { names_from_index: false }\n")
    assert titles(p) == ["S1.0", "S2.0", "Structural p.3", "Structural p.4"]


def test_no_index_is_harmless(tmp_path):
    p = run(tmp_path, 1, 1, index=[])
    assert titles(p) == ["S1.0", "Structural p.2"]
