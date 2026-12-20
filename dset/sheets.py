# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

"""Work out which page of a PDF is which sheet.

Three sources of sheet numbers, tried in this order by ``method="auto"``:

* ``labels``    – PDF page labels. Revit writes one per sheet, e.g. "A0.0 - TITLE SHEET".
* ``bookmarks`` – the outline. Used when every bookmark points to a distinct page.
* ``text``      – the sheet number printed in the title block (bottom-right corner).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pikepdf

# A sheet number at the start of a label/bookmark: "A0.0", "A1.1.2", "C-0.1",
# "T24-1.1", "S2.01", "A1.0-W1", "T24-a", "GN". Followed by a separator (" - ", ":", space) or the end.
_TITLE_RE = re.compile(
    r"^\s*(?P<id>[A-Z]{1,4}\d*(?:[-.](?:[A-Z]?\d+[A-Z]?|[A-Za-z](?![A-Za-z])))+|[A-Z]{1,4}\d+[A-Z]?|[A-Z]{2,4})"
    r"(?:\s*[-–—:]\s+|\s+|$)(?P<title>.*)$"
)
# A sheet number standing alone in title-block text. Requires a dot ("S0.1",
# "C-2.2") so that stray words and zip codes are not mistaken for sheet numbers.
_WORD_RE = re.compile(r"^[A-Z]{1,3}-?\d+(?:\.\d+)+[A-Z]?$")

METHODS = ("auto", "labels", "bookmarks", "text", "none")


def clean(s: str) -> str:
    return str(s).replace("\x00", "").strip()


def parse_title(s: str) -> tuple[str | None, str]:
    """Split "A0.0 - TITLE SHEET" into ("A0.0", "TITLE SHEET")."""
    s = clean(s)
    m = _TITLE_RE.match(s)
    if not m:
        return None, s
    return m.group("id"), m.group("title").strip()


@dataclass
class PageInfo:
    index: int  # 0-based
    sheet_id: str | None
    title: str  # display title, e.g. "A0.0 - TITLE SHEET" or "S0.1"
    width_in: float
    height_in: float
    rotate: int

    @property
    def size(self) -> str:
        w, h = self.width_in, self.height_in
        if self.rotate % 180:
            w, h = h, w
        return f"{w:g}x{h:g}"


@dataclass
class DocInfo:
    path: Path
    pages: list[PageInfo]
    method: str  # method actually used
    dangling_bookmarks: list[str] = field(default_factory=list)
    has_form_fields: bool = False

    def ids(self) -> list[str | None]:
        return [p.sheet_id for p in self.pages]


# --------------------------------------------------------------------------- outline


def _named_dests(pdf: pikepdf.Pdf) -> dict[str, pikepdf.Object]:
    out: dict[str, pikepdf.Object] = {}
    root = pdf.Root
    if "/Names" in root and "/Dests" in root.Names:
        for k, v in pikepdf.NameTree(root.Names.Dests).items():
            out[str(k)] = v
    if "/Dests" in root:  # PDF 1.1 style dictionary
        for k, v in root.Dests.items():
            out[str(k)[1:]] = v
    return out


def resolve_dest(pdf: pikepdf.Pdf, dest, named: dict, page_index: dict) -> int | None:
    """Turn an explicit or named destination into a 0-based page index (or None)."""
    for _ in range(3):  # named -> dict -> array
        if dest is None:
            return None
        if isinstance(dest, (pikepdf.String, pikepdf.Name, str)):
            key = str(dest)
            if isinstance(dest, pikepdf.Name):
                key = key[1:]
            dest = named.get(key)
            continue
        if isinstance(dest, pikepdf.Dictionary):
            dest = dest.get("/D")
            continue
        break
    if isinstance(dest, pikepdf.Array) and len(dest):
        target = dest[0]
        if isinstance(target, pikepdf.Dictionary):
            return page_index.get(target.objgen)
        if isinstance(target, int):
            return int(target) if 0 <= int(target) < len(pdf.pages) else None
    return None


def outline_entries(pdf: pikepdf.Pdf) -> list[tuple[str, int | None, int]]:
    """Flatten the outline into (title, page_index_or_None, depth)."""
    named = _named_dests(pdf)
    page_index = {p.obj.objgen: i for i, p in enumerate(pdf.pages)}
    result: list[tuple[str, int | None, int]] = []

    def walk(items, depth):
        for it in items:
            dest = it.destination
            if dest is None and it.action is not None and it.action.get("/S") == "/GoTo":
                dest = it.action.get("/D")
            try:
                idx = resolve_dest(pdf, dest, named, page_index)
            except Exception:
                idx = None
            result.append((clean(it.title), idx, depth))
            walk(it.children, depth + 1)

    try:
        with pdf.open_outline() as ol:
            walk(ol.root, 0)
    except Exception:
        pass
    return result


# --------------------------------------------------------------------------- methods


def _from_labels(pdf: pikepdf.Pdf) -> list[tuple[str | None, str]] | None:
    if "/PageLabels" not in pdf.Root:
        return None
    out = []
    for p in pdf.pages:
        try:
            label = clean(p.label)
        except Exception:
            label = ""
        sid, _ = parse_title(label)
        # Keep a Revit-style "number - name" label as the title even when the number isn't one
        # dset reads ("1 OF 1 - SURVEY"); plain page-number labels ("1", "ii") are dropped.
        out.append((sid, label if sid or " - " in label else ""))
    return out


def _from_bookmarks(pdf: pikepdf.Pdf, entries) -> list[tuple[str | None, str]] | None:
    """One sheet per page from bookmarks; None if bookmarks contradict each other."""
    per_page: dict[int, set[str]] = {}
    title_for: dict[int, str] = {}
    for title, idx, _depth in entries:
        if idx is None:
            continue
        sid, _ = parse_title(title)
        if not sid:
            continue
        per_page.setdefault(idx, set()).add(sid)
        title_for.setdefault(idx, title)
    if not per_page or any(len(s) > 1 for s in per_page.values()):
        return None  # e.g. many bookmarks all pointing at page 1
    out = []
    for i in range(len(pdf.pages)):
        s = per_page.get(i)
        out.append((next(iter(s)), title_for[i]) if s else (None, ""))
    return out


def _from_text(path: Path, progress=None, only: list[int] | None = None) -> list[tuple[str | None, str]]:
    """Sheet numbers from the title-block corner of each page (slow: the text has to be laid out).
    With `only`, just those pages are read; the others come back empty."""
    import pymupdf

    with pymupdf.open(path) as doc:
        todo = range(len(doc)) if only is None else only
        out: list[tuple[str | None, str]] = [(None, "")] * len(doc)
        for k, i in enumerate(todo):
            if progress:
                progress("reading sheet numbers from the title blocks", k, len(todo))
            page = doc[i]
            r = page.rect
            corner = pymupdf.Rect(r.x0 + r.width * 0.80, r.y0 + r.height * 0.80, r.x1, r.y1)
            best: tuple[float, str] | None = None
            for block in page.get_text("dict", clip=corner).get("blocks", []):
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        for word in span.get("text", "").split():
                            if _WORD_RE.match(word) and (best is None or span["size"] > best[0]):
                                best = (span["size"], word)
            out[i] = (best[1], best[1]) if best else (None, "")
    return out


def _score(cands) -> int:
    """Pages with a sheet number; -1 if the same number appears on two pages."""
    if cands is None:
        return -1
    ids = [c[0] for c in cands if c[0]]
    if len(ids) != len(set(ids)):
        return -1
    return len(ids)


def inspect(path: Path, method: str = "auto", pdf: pikepdf.Pdf | None = None, progress=None) -> DocInfo:
    """progress(step, done, total), if given, is told about the slow title-block text pass."""
    if method not in METHODS:
        raise ValueError(f"unknown sheet_ids method {method!r}; use one of {', '.join(METHODS)}")
    own = pdf is None
    if own:
        pdf = pikepdf.open(path)
    try:
        n = len(pdf.pages)
        entries = outline_entries(pdf)
        dangling = [t for t, idx, _ in entries if idx is None and parse_title(t)[0]]

        cands = None
        used = method
        if method == "labels":
            cands = _from_labels(pdf)
        elif method == "bookmarks":
            cands = _from_bookmarks(pdf, entries)
        elif method == "text":
            cands = _from_text(path, progress)
        elif method == "auto":
            options = [("labels", _from_labels(pdf)), ("bookmarks", _from_bookmarks(pdf, entries))]
            best_name, best = max(options, key=lambda o: _score(o[1]))
            if _score(best) <= 0:
                text = _from_text(path, progress)
                if _score(text) > _score(best):
                    best_name, best = "text", text
            elif _score(best) < n:
                # Read title blocks only where the labels/bookmarks have no number, and fill those
                # gaps — never with a number another page already has.
                gaps = [i for i, (sid, _) in enumerate(best) if not sid]
                text = _from_text(path, progress, only=gaps)
                used_ids = {sid.upper() for sid, _ in best if sid}
                filled = list(best)
                for i in gaps:
                    sid = text[i][0]
                    if sid and sid.upper() not in used_ids:
                        filled[i] = text[i]
                        used_ids.add(sid.upper())
                if filled != best:
                    best_name, best = f"{best_name} + title blocks", filled
            if _score(best) > 0:
                used, cands = best_name, best
        if cands is None:
            used, cands = "none", [(None, "")] * n

        pages = []
        for i, p in enumerate(pdf.pages):
            mb = [float(x) for x in p.mediabox]
            sid, title = cands[i]
            pages.append(
                PageInfo(
                    index=i,
                    sheet_id=sid,
                    title=title or (sid or ""),
                    width_in=round(abs(mb[2] - mb[0]) / 72, 2),
                    height_in=round(abs(mb[3] - mb[1]) / 72, 2),
                    rotate=int(p.obj.get("/Rotate", 0)) % 360,
                )
            )
        has_fields = "/AcroForm" in pdf.Root and len(pdf.Root.AcroForm.get("/Fields", [])) > 0
        return DocInfo(Path(path), pages, used, dangling, has_fields)
    finally:
        if own:
            pdf.close()
