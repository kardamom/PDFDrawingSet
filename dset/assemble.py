# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

"""Plan and build a combined drawing set."""

from __future__ import annotations

import os
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Callable

import pikepdf

from . import DsetError, freshness, sheets, sources
from .recipe import Anchor, Recipe, select_pages

PRIMARY = "primary"

# progress(step, done, total): what a long job is doing; total 0 means it can't be counted.
Progress = Callable[[str, int, int], None]


def _quiet(step: str, done: int, total: int) -> None:
    pass


@dataclass
class Entry:
    source: str  # "primary" or insert name
    page_index: int  # 0-based within its source file
    sheet_id: str | None
    title: str
    size: str


@dataclass
class SourceDoc:
    name: str
    path: Path
    info: sheets.DocInfo


@dataclass
class Plan:
    recipe: Recipe
    output: Path
    docs: dict[str, SourceDoc]
    entries: list[Entry]
    removed: list[Entry]  # primary pages dropped by `replace`
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- planning


def _is_pattern(s: str) -> bool:
    return any(c in s for c in "*?[")


def _matches(entries: list[Entry], pattern: str) -> list[int]:
    return [i for i, e in enumerate(entries)
            if e.source == PRIMARY and e.sheet_id and fnmatchcase(e.sheet_id.upper(), pattern.upper())]


def _skip_inserts(entries: list[Entry], i: int) -> int:
    """Move past inserts already placed at this spot, so same-anchor inserts keep recipe order."""
    while i < len(entries) and entries[i].source != PRIMARY:
        i += 1
    return i


def _place(entries: list[Entry], anchor: Anchor, new: list[Entry], name: str,
           primary_ids_known: bool) -> tuple[list[Entry], list[Entry], list[str]]:
    """Return (entries, removed, warnings) with `new` placed at `anchor`."""
    warnings: list[str] = []
    removed: list[Entry] = []

    if anchor.kind in ("before", "after", "replace"):
        if not primary_ids_known:
            raise DsetError(f"{name}: '{anchor.describe()}' needs sheet numbers, but none were "
                            f"found in the primary set (try `dset inspect` on it)")
        pattern = str(anchor.value)
        hits = _matches(entries, pattern)
        if not hits:
            raise DsetError(f"{name}: no sheet in the primary set matches {pattern!r}")
        if not _is_pattern(pattern) and len(hits) > 1:
            raise DsetError(f"{name}: sheet {pattern!r} appears {len(hits)} times in the primary set")

    if anchor.kind == "start":
        at = _skip_inserts(entries, 0)
    elif anchor.kind == "end":
        at = len(entries)
    elif anchor.kind == "before":
        at = hits[0]
    elif anchor.kind == "after":
        at = _skip_inserts(entries, hits[-1] + 1)
    elif anchor.kind == "after_page":
        n = int(anchor.value)
        idx = [i for i, e in enumerate(entries) if e.source == PRIMARY and e.page_index == n - 1]
        if not idx:
            raise DsetError(f"{name}: primary set has no page {n}")
        at = _skip_inserts(entries, idx[0] + 1)
        warnings.append(f"{name}: placed by page number (after page {n}); this breaks if sheets "
                        f"are added or removed — a sheet-number anchor is safer")
    elif anchor.kind == "replace":
        hit_set = set(hits)
        if hits != list(range(hits[0], hits[-1] + 1)) and any(
                entries[i].source == PRIMARY for i in range(hits[0], hits[-1] + 1) if i not in hit_set):
            warnings.append(f"{name}: sheets matching {anchor.value!r} are not together in the "
                            f"primary set; all are removed and {name} goes where the first one was")
        removed = [entries[i] for i in hits]
        at = hits[0]
        entries = [e for i, e in enumerate(entries) if i not in hit_set]
    else:  # pragma: no cover - recipe validation prevents this
        raise DsetError(f"{name}: unknown position {anchor.kind}")

    return entries[:at] + new + entries[at:], removed, warnings


def plan(recipe: Recipe, when: datetime | None = None, progress: Progress | None = None) -> Plan:
    """progress(step, done, total), if given, is told what is being read (total 0 = no count)."""
    progress = progress or _quiet
    output = recipe.output_path(when)
    exclude_outputs = {output}
    out_glob = recipe.output_glob()
    import glob as _g
    exclude_outputs |= {Path(p) for p in _g.glob(str(recipe.base / out_glob).replace("[", "[[]"))}

    notes: list[str] = []
    warnings: list[str] = []
    docs: dict[str, SourceDoc] = {}

    def load(name: str, src) -> SourceDoc:
        path, n = sources.resolve(src.file, recipe.base, src.pick, exclude_outputs, name)
        notes.extend(n)
        what = f"Reading the {'Revit export' if name == PRIMARY else name + ' set'}, {path.name}"
        progress(what, 0, 0)
        try:
            info = sheets.inspect(path, src.sheet_ids,
                                  progress=lambda step, i, total: progress(f"{what}: {step}", i, total))
        except pikepdf.PasswordError:
            raise DsetError(f"{name}: {path.name} is password-protected")
        except pikepdf.PdfError as e:
            raise DsetError(f"{name}: can't read {path.name} (still syncing or damaged?): {e}")
        docs[name] = SourceDoc(name, path, info)
        return docs[name]

    prim = load(PRIMARY, recipe.primary)
    pidx = select_pages(recipe.primary, len(prim.info.pages), PRIMARY)
    entries = [_entry(PRIMARY, prim.info.pages[i]) for i in pidx]
    if prim.info.dangling_bookmarks:
        shown = ", ".join(prim.info.dangling_bookmarks[:8])
        more = len(prim.info.dangling_bookmarks) - 8
        warnings.append(f"primary: {len(prim.info.dangling_bookmarks)} bookmark(s) point to pages that "
                        f"aren't in the file: {shown}{f' (+{more} more)' if more > 0 else ''}")
    primary_ids_known = any(e.sheet_id for e in entries)

    removed: list[Entry] = []
    for ins in recipe.inserts:
        doc = load(ins.name, ins.source)
        idx = select_pages(ins.source, len(doc.info.pages), ins.name)
        new = [_entry(ins.name, doc.info.pages[i]) for i in idx]
        entries, rem, w = _place(entries, ins.position, new, ins.name, primary_ids_known)
        removed += rem
        warnings += w
        if doc.info.has_form_fields:
            notes.append(f"{ins.name}: has form/signature fields; they will be flattened so they stay visible")

    if recipe.options.names_from_index:
        progress("Reading the Revit sheet index on the cover", 0, 0)
        _names_from_index(prim.path, entries, notes)

    # Duplicate sheet numbers in the final set usually mean a placeholder wasn't replaced.
    seen: dict[str, str] = {}
    for e in entries:
        if e.sheet_id:
            key = e.sheet_id.upper()
            if key in seen and seen[key] != e.source:
                warnings.append(f"sheet {e.sheet_id} appears in both {seen[key]} and {e.source}")
            seen.setdefault(key, e.source)

    # Size mismatches against the primary set's most common sheet size.
    sizes = [e.size for e in entries if e.source == PRIMARY]
    if sizes:
        common = max(set(sizes), key=sizes.count)
        odd: dict[str, int] = {}
        for e in entries:
            if e.source != PRIMARY and e.size != common:
                odd[e.source] = odd.get(e.source, 0) + 1
        for src, n in odd.items():
            notes.append(f"{src}: {n} page(s) are not {common} in")

    return Plan(recipe, output, docs, entries, removed, warnings, notes)


def _pages(run: list[int]) -> str:
    return f"page {run[0] + 1}" if len(run) == 1 else f"pages {run[0] + 1}-{run[-1] + 1}"


def _names_from_index(primary: Path, entries: list[Entry], notes: list[str]) -> None:
    """Use the cover's sheet index to name consultant pages — only where it's unambiguous.

    1. A consultant page with a sheet number but no name gets the index's name.
    2. A run of consultant pages with no sheet number gets numbers + names from the index
       when the index lists exactly that many unused sheets between the run's neighbours.
    """
    from collections import Counter

    from .sheetindex import NOT_USED, parse_index

    try:
        index = parse_index(primary)
    except Exception as e:  # never let the index break a build
        notes.append(f"sheet index: could not be read ({e}); bookmarks named from the PDFs only")
        return
    if not index:
        return
    counts = Counter(x.sheet_id.upper() for x in index)
    dupes = sorted(k for k, n in counts.items() if n > 1)
    if dupes:
        notes.append(f"sheet index lists {', '.join(dupes)} more than once; not used for naming")
        return
    pos = {x.sheet_id.upper(): i for i, x in enumerate(index)}

    # 1. Fill missing names.
    filled: dict[str, int] = {}
    for e in entries:
        if e.source == PRIMARY or not e.sheet_id or e.sheet_id.upper() not in pos:
            continue
        if not sheets.parse_title(e.title)[1]:
            name = index[pos[e.sheet_id.upper()]].name
            if name and not NOT_USED.match(name):
                e.title = f"{e.sheet_id} - {name}"
                filled[e.source] = filled.get(e.source, 0) + 1
    for src, n in filled.items():
        notes.append(f"{src}: {n} bookmark name(s) taken from the sheet index")

    # 2. Number unnumbered runs.
    present = {e.sheet_id.upper() for e in entries if e.sheet_id}
    i = 0
    while i < len(entries):
        e = entries[i]
        if e.source == PRIMARY or e.sheet_id:
            i += 1
            continue
        j = i
        while j < len(entries) and entries[j].source == e.source and not entries[j].sheet_id:
            j += 1
        run = list(range(i, j))
        prev = entries[i - 1] if i > 0 else None
        nxt = entries[j] if j < len(entries) else None
        lo = -1 if prev is None else pos.get((prev.sheet_id or "").upper())
        hi = len(index) if nxt is None else pos.get((nxt.sheet_id or "").upper())
        where = f"{e.source}: {len(run)} page(s) without a sheet number ({_pages(run)})"
        if lo is None or hi is None or hi <= lo:
            notes.append(f"{where} left unnamed — the pages around them aren't in the sheet index in order")
        else:
            gap = [x for x in index[lo + 1:hi] if not NOT_USED.match(x.name)]
            between = (f"between {prev.sheet_id if prev else 'the start'} "
                       f"and {nxt.sheet_id if nxt else 'the end'}")
            if any(x.sheet_id.upper() in present for x in gap):
                notes.append(f"{where} left unnamed — the sheet index {between} lists sheets found elsewhere")
            elif len(gap) != len(run):
                notes.append(f"{where} left unnamed — the sheet index lists {len(gap)} sheet(s) {between}")
            else:
                for k, x in zip(run, gap):
                    entries[k].sheet_id = x.sheet_id
                    entries[k].title = f"{x.sheet_id} - {x.name}"
                    present.add(x.sheet_id.upper())
                notes.append(f"{where} named from the sheet index: {', '.join(x.sheet_id for x in gap)}")
        i = j


def _entry(source: str, p: sheets.PageInfo) -> Entry:
    return Entry(source, p.index, p.sheet_id, p.title, p.size)


def display_title(e: Entry) -> str:
    return e.title or e.sheet_id or f"{e.source} p.{e.page_index + 1}"


# --------------------------------------------------------------------------- building


def build(p: Plan, progress: Progress | None = None) -> Path:
    progress = progress or _quiet
    opened: dict[str, pikepdf.Pdf] = {}
    try:
        progress("Opening the source PDFs", 0, 0)
        for name, doc in p.docs.items():
            opened[name] = pikepdf.open(doc.path)
        out = opened[PRIMARY]

        for name, pdf in opened.items():
            if name != PRIMARY and p.docs[name].info.has_form_fields:
                try:
                    pdf.flatten_annotations("all")
                except Exception as e:  # keep going; stamps in content are unaffected
                    p.warnings.append(f"{name}: could not flatten form fields ({e})")

        old_pages = list(out.pages)
        removed_ids = {id(old_pages[e.page_index].obj): e for e in p.removed}

        progress(f"Arranging {len(p.entries)} pages", 0, 0)
        del out.pages[:]
        new_pages: list[pikepdf.Page] = []
        for e in p.entries:
            if e.source == PRIMARY:
                out.pages.append(old_pages[e.page_index])
            else:
                out.pages.append(opened[e.source].pages[e.page_index])
            new_pages.append(out.pages[-1])

        _merge_layers(out, [opened[n] for n in opened if n != PRIMARY], p)
        _fix_named_dests(out, old_pages, p, new_pages)
        _write_outline(out, p, new_pages)
        _write_page_labels(out, p)

        # What went in, so the next build can tell new, unchanged and older inputs apart.
        out.docinfo[freshness.KEY] = freshness.record({n: d.path for n, d in p.docs.items()})

        progress(f"Saving {p.output.name}", 0, 0)
        _atomic_save(out, p.output)
    finally:
        for pdf in opened.values():
            pdf.close()
    return p.output


def _copy(out: pikepdf.Pdf, obj):
    """copy_foreign that also accepts direct arrays/dictionaries."""
    if isinstance(obj, (pikepdf.Array, pikepdf.Dictionary)):
        if obj.is_indirect:
            return out.copy_foreign(obj)
        if isinstance(obj, pikepdf.Array):
            return pikepdf.Array([_copy(out, o) for o in obj])
        return pikepdf.Dictionary({k: _copy(out, v) for k, v in obj.items()})
    return obj


def _merge_layers(out: pikepdf.Pdf, others: list[pikepdf.Pdf], p: Plan) -> None:
    """Register consultants' layers (OCGs) so viewers list and honour them."""
    for src, name in zip(others, [n for n in p.docs if n != PRIMARY]):
        if "/OCProperties" not in src.Root:
            continue
        sp = src.Root.OCProperties
        if "/OCProperties" not in out.Root:
            out.Root.OCProperties = pikepdf.Dictionary(OCGs=pikepdf.Array(), D=pikepdf.Dictionary())
        op = out.Root.OCProperties
        if "/OCGs" not in op:
            op.OCGs = pikepdf.Array()
        if "/D" not in op:
            op.D = pikepdf.Dictionary()
        ocgs = _copy(out, sp.OCGs) if "/OCGs" in sp else pikepdf.Array()
        have = {o.objgen for o in op.OCGs}
        for o in ocgs:
            if o.objgen not in have:
                op.OCGs.append(o)
        sd = sp.get("/D", pikepdf.Dictionary())
        if "/OFF" in sd:
            if "/OFF" not in op.D:
                op.D.OFF = pikepdf.Array()
            for o in _copy(out, sd.OFF):
                op.D.OFF.append(o)
        if "/Order" in op.D or "/Order" in sd:
            if "/Order" not in op.D:
                op.D.Order = pikepdf.Array(list(op.OCGs))
            order = _copy(out, sd.Order) if "/Order" in sd else ocgs
            op.D.Order.append(pikepdf.Array([pikepdf.String(name)] + list(order)))


def _fix_named_dests(out: pikepdf.Pdf, old_pages, p: Plan, new_pages) -> None:
    """Keep Revit's sheet hyperlinks working.

    Links on the primary sheets point to named destinations. For replaced sheets,
    re-point the destination to the consultant page with the same sheet number;
    otherwise drop it (and with it the old page's content)."""
    if "/Names" not in out.Root or "/Dests" not in out.Root.Names:
        return
    kept = {pg.obj.objgen for pg in new_pages}
    old_by_objgen = {pg.obj.objgen: i for i, pg in enumerate(old_pages)}
    prim_info = p.docs[PRIMARY].info
    by_sheet = {}
    for e, pg in zip(p.entries, new_pages):
        if e.source != PRIMARY and e.sheet_id:
            by_sheet.setdefault(e.sheet_id.upper(), pg)

    nt = pikepdf.NameTree(out.Root.Names.Dests)
    for key, val in list(nt.items()):
        arr = val.get("/D") if isinstance(val, pikepdf.Dictionary) else val
        if not isinstance(arr, pikepdf.Array) or not len(arr) or not isinstance(arr[0], pikepdf.Dictionary):
            continue
        if arr[0].objgen in kept:
            continue
        old_i = old_by_objgen.get(arr[0].objgen)
        sid = prim_info.pages[old_i].sheet_id if old_i is not None else None
        target = by_sheet.get(sid.upper()) if sid else None
        if target is not None:
            nt[key] = pikepdf.Array([target.obj, pikepdf.Name.Fit])
        else:
            del nt[key]


def _write_outline(out: pikepdf.Pdf, p: Plan, new_pages) -> None:
    mode = p.recipe.options.bookmarks
    with out.open_outline() as ol:
        ol.root.clear()
        if mode == "none":
            return
        group: pikepdf.OutlineItem | None = None
        group_src = None
        for i, e in enumerate(p.entries):
            item = pikepdf.OutlineItem(display_title(e), i)
            if mode == "grouped" and e.source != PRIMARY:
                if group is None or group_src != e.source:
                    group = pikepdf.OutlineItem(e.source, i)
                    group_src = e.source
                    ol.root.append(group)
                group.children.append(item)
            else:
                group = None
                ol.root.append(item)
    # Open the bookmarks panel when the file is opened, as Revit exports do.
    out.Root.PageMode = pikepdf.Name.UseOutlines


def _write_page_labels(out: pikepdf.Pdf, p: Plan) -> None:
    if not p.recipe.options.page_labels:
        if "/PageLabels" in out.Root:
            del out.Root.PageLabels
        return
    nums = pikepdf.Array()
    for i, e in enumerate(p.entries):
        nums.append(i)
        nums.append(pikepdf.Dictionary(P=pikepdf.String(display_title(e))))
    out.Root.PageLabels = pikepdf.Dictionary(Nums=nums)


def _atomic_save(pdf: pikepdf.Pdf, target: Path) -> None:
    """Write to local temp, then move into place, so a half-written file is never synced."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(suffix=".pdf", prefix="dset-")
    os.close(fd)
    tmp = Path(tmp)
    try:
        pdf.save(tmp, object_stream_mode=pikepdf.ObjectStreamMode.generate)
        if os.path.splitdrive(str(tmp.resolve()))[0].lower() != os.path.splitdrive(str(target.resolve()))[0].lower():
            staged = target.with_name(f".~{target.name}.partial")
            shutil.copyfile(tmp, staged)
        else:
            staged = tmp
        last = None
        for _ in range(5):
            try:
                os.replace(staged, target)
                return
            except PermissionError as e:
                last = e
                time.sleep(1)
        if staged != tmp:
            staged.unlink(missing_ok=True)
        raise DsetError(f"can't write {target.name} - is it open in Bluebeam/Acrobat? ({last})")
    finally:
        tmp.unlink(missing_ok=True)
