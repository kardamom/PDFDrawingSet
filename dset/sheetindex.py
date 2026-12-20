# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

"""Read the sheet index (sheet list) printed on a cover sheet, and compare it with bookmarks.

The index is found by its header (a text block containing SHEET / NUMBER / NAME). Below
the header, sheet numbers sit in a left-aligned column and names in a second column on
the same baseline; names that wrap continue on the next line with no sheet number.
Several header/column groups on one page (a long list split into columns) are supported.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pikepdf

from . import DsetError, sheets


@dataclass
class IndexEntry:
    sheet_id: str
    name: str
    page: int  # 0-based page the index is printed on


@dataclass
class Row:
    sheet_id: str | None
    index_name: str | None
    bookmark: str | None
    page: int | None  # 0-based page the bookmark points to
    status: str
    problem: bool


@dataclass
class Report:
    path: Path
    index: list[IndexEntry]
    rows: list[Row]
    problems: dict[str, list[str]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


NOT_USED = re.compile(r"^\s*(NOT\s+USED|INTENTIONALLY\s+(LEFT\s+)?BLANK|N/?A|VOID|DELETED)\s*$", re.I)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip().upper()


def _lines(page) -> list[dict]:
    out = []
    for b in page.get_text("dict").get("blocks", []):
        for ln in b.get("lines", []):
            spans = [s for s in ln.get("spans", []) if s.get("text", "").strip()]
            if not spans:
                continue
            out.append({
                "bbox": ln["bbox"],
                "text": " ".join(s["text"].strip() for s in spans),
                "size": round(spans[0]["size"], 1),
                "font": spans[0]["font"],
                "base": spans[0]["origin"][1],  # baseline: rows in different font sizes share it
            })
    return out


def _is_id(text: str) -> bool:
    sid, rest = sheets.parse_title(text)
    return sid is not None and not rest


_NUMBER_HEADERS = ("NUMBER", "SHEET NUMBER", "SHEET NO.", "NO.", "SHEET", "NAME")  # NAME | TITLE tables too
_NAME_HEADERS = ("SHEET NAME", "NAME", "SHEET TITLE", "TITLE", "DESCRIPTION")
# Both headings in one line of text, as some exports write them ("NUMBER NAME", "NAME TITLE").
_BOTH_HEADERS = {f"{a} {b}" for a in _NUMBER_HEADERS for b in _NAME_HEADERS if a != b}


def _style(l: dict) -> tuple:
    return l["size"], l["font"]


def _same_row(a: dict, b: dict) -> bool:
    """Numbers and names in different font sizes share either their top edge or their baseline."""
    return abs(a["bbox"][1] - b["bbox"][1]) < 3 or abs(a["base"] - b["base"]) < 2


def _parse_page(page, pno: int) -> list[IndexEntry]:
    lines = _lines(page)
    # A number header counts only with a SHEET NAME / NAME / TITLE partner to its right on roughly
    # the same row, and with sheet numbers under it: so in a NUMBER | NAME table the NAME header,
    # which may have another table's NAME to its right, isn't taken for a number column.
    headers = [h for h in lines if (_norm(h["text"]) in _BOTH_HEADERS or _norm(h["text"]) in _NUMBER_HEADERS
               and any(_norm(l["text"]) in _NAME_HEADERS and abs(l["bbox"][3] - h["bbox"][3]) < 8
                       and l["bbox"][0] > h["bbox"][0] for l in lines))
               and any(_is_id(l["text"]) and l["bbox"][1] >= h["bbox"][3] - 1
                       and abs(l["bbox"][0] - h["bbox"][0]) < 25 for l in lines)]
    entries: list[IndexEntry] = []
    for h in headers:
        hx0, hy1 = h["bbox"][0], h["bbox"][3]
        # A long list may be split into side-by-side tables: this one ends where the next begins.
        # (Numbers may start a little left of their header, hence the margin.)
        right = min((o["bbox"][0] - 25 for o in headers if o["bbox"][0] > hx0 + 30
                     and abs(o["bbox"][3] - hy1) < 8), default=float(page.rect.width))
        below = [l for l in lines if l["bbox"][1] >= hy1 - 1 and l["bbox"][0] < right]
        ids = [l for l in below if _is_id(l["text"]) and abs(l["bbox"][0] - hx0) < 25]
        if not ids:
            continue
        idx_x = Counter(round(l["bbox"][0]) for l in ids).most_common(1)[0][0]
        id_style = Counter(_style(l) for l in ids if abs(l["bbox"][0] - idx_x) < 3).most_common(1)[0][0]
        # Every line in the number column, in the number column's style, is a row - including
        # numbers dset can't otherwise read, like "1 OF 1" for a consultant's survey.
        col = sorted((l for l in below if abs(l["bbox"][0] - idx_x) < 3 and _style(l) == id_style
                      and (_is_id(l["text"]) or len(l["text"]) <= 12)), key=lambda l: l["bbox"][1])

        # Keep the contiguous run of rows starting under the header (stop at a big gap).
        pitch = min((b["bbox"][1] - a["bbox"][1] for a, b in zip(col, col[1:])
                     if b["bbox"][1] - a["bbox"][1] > 1), default=15)
        run = [col[0]]
        for l in col[1:]:
            if l["bbox"][1] - run[-1]["bbox"][1] > pitch * 4:
                break
            run.append(l)
        top, bottom = run[0]["bbox"][1] - 2, run[-1]["bbox"][3] + pitch * 3

        # The name column: the nearest text to the right of each sheet number on the same row.
        # Its style is taken from those lines, since names are often smaller than the numbers.
        in_col = {id(l) for l in col}
        firsts = []
        for r in run:
            beside = [l for l in below if _same_row(l, r)
                      and l["bbox"][0] > r["bbox"][2] and id(l) not in in_col]
            if beside:
                firsts.append(min(beside, key=lambda l: l["bbox"][0]))
        names = []
        if firsts:
            name_x = Counter(round(l["bbox"][0]) for l in firsts).most_common(1)[0][0]
            at_x = [l for l in firsts if abs(l["bbox"][0] - name_x) < 4]
            name_style = Counter(_style(l) for l in at_x).most_common(1)[0][0]
            names = sorted((l for l in below if top <= l["bbox"][1] <= bottom
                            and abs(l["bbox"][0] - name_x) < 4 and _style(l) == name_style),
                           key=lambda l: l["bbox"][1])

        rows = [[l, ""] for l in run]
        for n in names:
            same = [r for r in rows if _same_row(r[0], n)]
            if same:
                same[0][1] = (same[0][1] + " " + n["text"]).strip()
            else:  # wrapped continuation of the row above
                y = n["base"]
                above = [r for r in rows if r[0]["base"] < y]
                if above and y - above[-1][0]["base"] < pitch * 3:
                    above[-1][1] = (above[-1][1] + " " + n["text"]).strip()
        entries += [IndexEntry(l["text"], name, pno) for l, name in rows]
    return entries


def parse_index(path: Path, pages: int = 3) -> list[IndexEntry]:
    """Find and read the sheet index on the first `pages` pages."""
    import pymupdf

    with pymupdf.open(path) as doc:
        for pno in range(min(pages, len(doc))):
            found = _parse_page(doc[pno], pno)
            if found:
                return found
    return []


def _strip_id(title: str, sid: str) -> str | None:
    """The name part of a bookmark that starts with `sid` ("1 OF 1 - SURVEY" -> "SURVEY"), else None."""
    t, n = _norm(title), _norm(sid)
    if t == n:
        return ""
    if t.startswith(n) and not t[len(n)].isalnum():
        return t[len(n):].lstrip(" -–—:")
    return None


def compare(path: Path, index_pages: int = 3) -> Report:
    index = parse_index(path, index_pages)
    if not index:
        raise DsetError(f"{path.name}: no sheet index found on the first {index_pages} page(s) "
                        f"(looked for a sheet list headed NUMBER / NAME, NAME / TITLE or similar)")

    with pikepdf.open(path) as pdf:
        entries = sheets.outline_entries(pdf)

    bms = []  # (sheet_id, title, page)
    for title, page, _depth in entries:
        bms.append((sheets.parse_title(title)[0], title, page))
    by_id: dict[str, list[tuple]] = {}
    for b in bms:
        if b[0]:
            by_id.setdefault(b[0].upper(), []).append(b)

    rep = Report(Path(path), index, [])
    problems = rep.problems

    def add(kind, text):
        problems.setdefault(kind, []).append(text)

    index_ids = Counter(e.sheet_id.upper() for e in index)
    for sid, n in index_ids.items():
        if n > 1:
            add("Listed more than once in the Revit sheet index", f"{sid} ({n} times)")

    # Rows in sheet-index order.
    seen_bm: set[int] = set()
    for e in index:
        key = e.sheet_id.upper()
        hits = by_id.get(key, [])
        if not hits:  # a sheet number dset can't read on its own, e.g. "1 OF 1": match it as text
            hits = [b for b in bms if b[0] is None and _strip_id(b[1], e.sheet_id) is not None]
        not_used = bool(NOT_USED.match(e.name))
        if not hits:
            if not_used:
                rep.rows.append(Row(e.sheet_id, e.name, None, None, "not used - no sheet expected", False))
            else:
                rep.rows.append(Row(e.sheet_id, e.name, None, None, "NO PDF BOOKMARK", True))
                add("In the Revit sheet index but no PDF bookmark", f"{e.sheet_id} {e.name}")
            continue
        b = hits[0]
        seen_bm.update(id(h) for h in hits)
        if len(hits) > 1:
            add("More than one PDF bookmark", f"{e.sheet_id} ({len(hits)} PDF bookmarks)")
        if b[2] is None:
            rep.rows.append(Row(e.sheet_id, e.name, b[1], None, "PDF BOOKMARK POINTS TO NO PAGE", True))
            add("PDF bookmark points to a page that isn't in the file", f"{e.sheet_id} {e.name}")
            continue
        if not_used:
            rep.rows.append(Row(e.sheet_id, e.name, b[1], b[2], "REVIT INDEX SAYS NOT USED, but sheet is in the PDF", True))
            add("Marked NOT USED in the Revit sheet index but present in the PDF", f"{e.sheet_id}")
            continue
        bname = sheets.parse_title(b[1])[1] if b[0] else _strip_id(b[1], e.sheet_id)
        if not bname:
            rep.rows.append(Row(e.sheet_id, e.name, b[1], b[2], "ok (PDF bookmark has number only)", False))
        elif _norm(bname) == _norm(e.name):
            rep.rows.append(Row(e.sheet_id, e.name, b[1], b[2], "ok", False))
        else:
            rep.rows.append(Row(e.sheet_id, e.name, b[1], b[2], "NAME DIFFERS", True))
            add("Name differs between Revit sheet index and PDF bookmark",
                f"{e.sheet_id}: Revit {e.name!r} vs PDF {bname!r}")

    # Bookmarks that the index doesn't mention, slotted in after the previous sheet in page order.
    extra = [b for b in bms if id(b) not in seen_bm]
    for b in extra:
        status = "NOT IN REVIT SHEET INDEX" if b[0] else "NO SHEET NUMBER"
        if b[2] is None:
            status += ", points to no page"
        rep.rows.append(Row(b[0], None, b[1], b[2], status, True))
        if b[0]:
            add("PDF bookmark not in the Revit sheet index", f"{b[1]}" + ("" if b[2] is not None else " (no page)"))
        else:
            add("PDF bookmarks without a sheet number", f"{b[1]}" + (f" (page {b[2] + 1})" if b[2] is not None else ""))

    # Order: index order vs page order, for sheets that have both.
    ordered = [r for r in rep.rows if r.index_name is not None and r.page is not None]
    last = -1
    for r in ordered:
        if r.page < last:
            add("Out of order (PDF page order differs from the Revit sheet index)", f"{r.sheet_id} is on PDF page {r.page + 1}")
        last = max(last, r.page)

    # Present rows in page order where possible, index order otherwise.
    def sort_key(item):
        i, r = item
        if r.page is not None:
            return (r.page, 0, i)
        # unpaged rows: keep them next to the preceding index row
        prev = [x.page for x in rep.rows[:i] if x.page is not None]
        return ((prev[-1] if prev else -1), 1, i)

    rep.rows = [r for _, r in sorted(enumerate(rep.rows), key=sort_key)]
    if index:
        rep.notes.append(f"Revit sheet index: the table on PDF page {index[0].page + 1}, {len(index)} entries")
    rep.notes.append(f"PDF bookmarks:     the navigation panel, {len(bms)} bookmarks")
    return rep
