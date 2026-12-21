# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

"""Changing a recipe from code (the GUI's editor), and starting a new project from a folder.

Recipes are hand-edited files, so edits go through ruamel.yaml, which keeps comments and layout.
Lines an edit doesn't touch are written back exactly as they were. After each write the recipe is
loaded again; if that fails, the original file is restored and the error raised.
"""

from __future__ import annotations

import io
import os
import sys
import re
from collections import defaultdict, deque
from datetime import datetime
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

import pikepdf
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import DoubleQuotedScalarString as DQ

from . import DsetError, recipe, sheets, sources
from .recipe import Anchor, Recipe, Source

SOURCE_DEFAULTS = {"pick": "newest", "pages": "all", "exclude": "", "sheet_ids": "auto"}


# --------------------------------------------------------------------------- reading and writing


def _yaml() -> YAML:
    y = YAML()
    y.preserve_quotes = True
    y.indent(mapping=2, sequence=4, offset=2)
    y.width = 4096
    return y


def _norm(line: str) -> str:
    return re.sub(r"\s+", "", line)


def _spaced_braces(line: str) -> str:
    """`{after: "A*"}` -> `{ after: "A*" }`, the style the recipes use."""
    return re.sub(r"(:\s*)\{(?! )([A-Za-z_]+: [^{}]*?)(?<! )\}", r"\1{ \2 }", line)


def _keep_untouched(original: str, new: str) -> str:
    """Put back the user's own formatting on every line the edit didn't change."""
    pool: dict[str, deque] = defaultdict(deque)
    for line in original.splitlines():
        pool[_norm(line)].append(line)
    out = []
    for line in new.splitlines():
        q = pool.get(_norm(line))
        out.append(q.popleft() if q else _spaced_braces(line))
    return "\n".join(out) + "\n"


def _edit(path: str | Path, change) -> Recipe:
    """Load the recipe as a document, let `change(doc)` modify it, write it back, reload it."""
    rp = recipe.find(path)
    return recipe._rewrite(rp, _edited_text(rp, change))


def _edited_text(rp: Path, change) -> str:
    """The recipe's text after `change(doc)`, untouched lines kept byte for byte."""
    raw = rp.read_bytes().decode("utf-8")
    nl = "\r\n" if "\r\n" in raw else "\n"
    text = raw.replace("\r\n", "\n")
    y = _yaml()
    doc = y.load(text)
    if doc is None:
        doc = CommentedMap()
    if not isinstance(doc, CommentedMap):
        raise DsetError(f"{rp.name}: expected settings at the top level")
    change(doc)
    buf = io.StringIO()
    y.dump(doc, buf)
    return _keep_untouched(text, buf.getvalue()).replace("\n", nl)


def _set(m: CommentedMap, key: str, value, before: str | None = None) -> None:
    """Set m[key], adding a new key before `before` (if present) rather than at the end."""
    if key in m or before is None or before not in m:
        m[key] = value
    else:
        m.insert(list(m.keys()).index(before), key, value)


def _put_source(m: CommentedMap, src: Source, before: str | None = None) -> None:
    _set(m, "file", DQ(src.file), before)
    for key, default in SOURCE_DEFAULTS.items():
        value = getattr(src, key)
        if (value or "") == default:
            m.pop(key, None)
        else:
            _set(m, key, DQ(value) if key in ("pages", "exclude") else value, before)


def _anchor_value(a: Anchor):
    if a.kind in ("start", "end"):
        return a.kind
    m = CommentedMap()
    m[a.kind] = int(a.value) if a.kind == "after_page" else DQ(str(a.value))
    m.fa.set_flow_style()
    return m


def _inserts(doc: CommentedMap) -> CommentedSeq:
    seq = doc.get("inserts")
    if not isinstance(seq, CommentedSeq):
        seq = CommentedSeq()
        if "inserts" in doc:
            doc["inserts"] = seq
        else:
            _set(doc, "inserts", seq, "options")
    return seq


# --------------------------------------------------------------------------- file locations


def join_file(folder: str | Path | None, pattern: str, base: Path) -> str:
    """The recipe's `file:` for a pattern in a folder: relative to the project when inside it."""
    pattern = pattern.strip()
    if not folder:
        return pattern
    folder = Path(folder).resolve()
    try:
        rel = folder.relative_to(Path(base).resolve()).as_posix()
    except ValueError:
        return f"{folder.as_posix()}/{pattern}"
    return pattern if rel in ("", ".") else f"{rel}/{pattern}"


def split_file(file: str, base: Path) -> tuple[Path, str]:
    """The folder and the file-name pattern of a recipe `file:` entry."""
    p = PurePosixPath(file.replace("\\", "/"))
    parent = str(p.parent)
    if Path(parent).is_absolute():
        return Path(parent), p.name
    return (Path(base) / parent).resolve() if parent != "." else Path(base).resolve(), p.name


def find_match(src: Source, base: Path, exclude: set[Path] | None = None) -> tuple[Path | None, int, str]:
    """(chosen file, number of matches, message) for a source, without raising."""
    try:
        path, notes = sources.resolve(src.file, base, src.pick, exclude or set(), "")
    except DsetError as e:
        return None, 0, str(e).lstrip(": ")
    count = 1
    for n in notes:
        m = re.search(r"of (\d+) matches", n)
        if m:
            count = int(m.group(1))
    return path, count, ""


# --------------------------------------------------------------------------- edits


def set_primary(path: str | Path, src: Source) -> Recipe:
    def change(doc):
        m = doc.get("primary")
        if not isinstance(m, CommentedMap):
            m = CommentedMap()
            _set(doc, "primary", m, "inserts")
        _put_source(m, src)
    return _edit(path, change)


def set_insert(path: str | Path, index: int | None, name: str, src: Source, position: Anchor) -> Recipe:
    """Change insert number `index` (0-based), or add a new one at the end when index is None."""
    def change(doc):
        seq = _inserts(doc)
        if index is None:
            m = CommentedMap()
            m["name"] = name
            _put_source(m, src)
            m["position"] = _anchor_value(position)
            seq.append(m)
            return
        m = seq[index]
        m["name"] = name
        _put_source(m, src, before="position")
        m["position"] = _anchor_value(position)
    return _edit(path, change)


def remove_insert(path: str | Path, index: int) -> Recipe:
    return _edit(path, lambda doc: _inserts(doc).pop(index))


def move_insert(path: str | Path, index: int, delta: int) -> Recipe:
    """Move insert `index` up (delta -1) or down (+1); inserts are placed in recipe order."""
    def change(doc):
        seq = _inserts(doc)
        j = index + delta
        if not (0 <= index < len(seq) and 0 <= j < len(seq)):
            raise DsetError("can't move that insert any further")
        seq.insert(j, seq.pop(index))
    return _edit(path, change)


def set_settings(path: str | Path, name: str, address: str, output_name: str, bookmarks: str,
                 page_labels: bool, names_from_index: bool) -> Recipe:
    """Project settings: project name (empty = none), address (empty = the folder name), output
    file name (the folder part of `output:` is kept), and the options."""
    r = recipe.load(path)
    if not output_name.strip() or re.search(r"[\\/]", output_name):
        raise DsetError("the output file name can't be empty or contain a folder")
    folder = re.split(r"[\\/]", r.output)[:-1]
    output = "/".join(folder + [output_name.strip()])

    def change(doc):
        if name.strip():
            before = next((k for k in ("address", "output", "primary") if k in doc), None)
            _set(doc, "name", name.strip(), before)
        else:
            doc.pop("name", None)
        if address.strip():
            _set(doc, "address", address.strip(), "output" if "output" in doc else "primary")
        else:
            doc.pop("address", None)
        _set(doc, "output", DQ(output), "primary")
        opts = doc.get("options")
        if not isinstance(opts, CommentedMap):
            opts = CommentedMap()
            doc["options"] = opts
        defaults = recipe.Options()
        for key, value in (("bookmarks", bookmarks), ("page_labels", page_labels),
                           ("names_from_index", names_from_index)):
            if key in opts or value != getattr(defaults, key):
                opts[key] = value
    return _edit(path, change)


def _rebase(folder: str, old_base: Path, new_base: Path) -> str:
    """A recipe folder (relative to old_base, or absolute) as seen from new_base: still relative
    where it was (as ../.. if need be), unless it is on another drive."""
    if not folder or folder == ".":
        folder = "."
    if Path(folder).is_absolute():
        return folder
    target = (old_base / folder).resolve()
    try:
        rel = Path(os.path.relpath(target, new_base.resolve())).as_posix()
    except ValueError:  # another drive
        return target.as_posix()
    return "" if rel == "." else rel


def _rebase_file(file: str, old_base: Path, new_base: Path) -> str:
    p = PurePosixPath(file.replace("\\", "/"))
    folder = _rebase(str(p.parent), old_base, new_base)
    return f"{folder}/{p.name}" if folder else p.name


def move_recipe(path: str | Path, new_path: str | Path) -> tuple[Recipe, list[str]]:
    """Move the recipe to `new_path` (a .dset.yaml file, or a folder to keep its name in),
    rewriting its relative paths so the Revit export, the consultant sets and the output still
    point at the same places. Returns the moved recipe and notes for the log."""
    rp = recipe.find(path)
    new = Path(new_path)
    if new.is_dir() or not new.name.lower().endswith(".dset.yaml"):
        if new.suffix and not new.is_dir():
            raise DsetError(f"a recipe's file name must end in .dset.yaml, not {new.name}")
        new = new / rp.name
    new = new.absolute()
    if os.path.normcase(str(new)) == os.path.normcase(str(rp.absolute())):
        return recipe.load(rp), []
    if new.exists() and not new.samefile(rp):
        raise DsetError(f"{new} already exists")
    others = [q for q in new.parent.glob("*.dset.yaml") if not q.samefile(rp)] if new.parent.is_dir() else []
    if others:
        raise DsetError(f"{new.parent} already has a recipe ({others[0].name}); one project per folder")

    old_base, new_base = rp.parent, new.parent
    r = recipe.load(rp)

    def change(doc):
        prim = doc.get("primary")
        if isinstance(prim, CommentedMap) and prim.get("file"):
            prim["file"] = DQ(_rebase_file(str(prim["file"]), old_base, new_base))
        for ins in doc.get("inserts") or []:
            if isinstance(ins, CommentedMap) and ins.get("file"):
                ins["file"] = DQ(_rebase_file(str(ins["file"]), old_base, new_base))
        parts = re.split(r"[\\/]", r.output)
        folder = "/".join(parts[:-1]).replace("{{", "{").replace("}}", "}")
        folder = _rebase(folder, old_base, new_base).replace("{", "{{").replace("}", "}}")
        _set(doc, "output", DQ(f"{folder}/{parts[-1]}" if folder else parts[-1]), "primary")

    text = _edited_text(rp, change)
    new_base.mkdir(parents=True, exist_ok=True)
    new.write_bytes(text.encode("utf-8"))
    try:
        moved = recipe.load(new)
    except DsetError:
        new.unlink()
        raise
    rp.unlink()
    notes = [f"Recipe moved from {rp} to {new}; its paths now start from {new_base}"]
    written = _write_cmds(new_base)
    if written:
        notes.append(f"wrote {' and '.join(written)} beside it")
    left = [n for n in ("Build.cmd", "Sheets.cmd") if (old_base / n).is_file()]
    if left and not list(old_base.glob("*.dset.yaml")):
        notes.append(f"{' and '.join(left)} in {old_base} no longer have a recipe beside them; "
                     f"delete them, or use the copies in {new_base}")
    return moved, notes


# --------------------------------------------------------------------------- new projects

# Consultant kinds recognised from file names, in the order they go into a new recipe.
KINDS = [
    ("Survey", ["survey", "topo"]),
    ("Civil", ["civil"]),
    ("Landscape", ["landscape"]),
    ("Structural", ["structural", "struc"]),
    ("Title 24", ["title 24", "title24", "title-24", "t24", "energy"]),
    ("Mechanical", ["mechanical", "mech"]),
    ("Electrical", ["electrical", "elec"]),
    ("Plumbing", ["plumbing", "plumb"]),
]

_DATE_PREFIX = re.compile(r"^(\d{4}[._-]?\d{2}[._-]?\d{2}|\d{4}_\d{4})[ _.-]*")


def kind_of(filename: str) -> tuple[str, str] | None:
    """(consultant name, the matching text as written in the file name), or None."""
    low = filename.casefold()
    for name, words in KINDS:
        for w in words:
            i = low.find(w)
            if i >= 0:
                return name, filename[i:i + len(w)]
    return None


# Sheet-number prefixes that identify a consultant set whose file name doesn't.
PREFIXES = {"V": "Survey", "SU": "Survey", "C": "Civil", "L": "Landscape", "S": "Structural",
            "T": "Title 24", "T24": "Title 24", "M": "Mechanical", "E": "Electrical", "P": "Plumbing"}


def kind_from_sheets(path: Path, ids: list[str] | None = None) -> tuple[str, str] | None:
    """(consultant name, prefix) when most of a PDF's sheet numbers share a known prefix."""
    if ids is None:
        try:
            ids = [i for i in sheets.inspect(path).ids() if i]
        except Exception:
            return None
    if not ids:
        return None
    counts: dict[str, int] = defaultdict(int)
    for i in ids:
        m = re.match(r"^([A-Za-z]+\d*?)(?=-|\d)", i)
        if m:
            counts[m.group(1).upper()] += 1
    if not counts:
        return None
    prefix, n = max(counts.items(), key=lambda kv: kv[1])
    if n < 0.6 * len(ids) or prefix not in PREFIXES:
        return None
    return PREFIXES[prefix], prefix


def suggest_pattern(filename: str, name: str | None = None, others: list[str] | None = None) -> str:
    """A pattern that matches `filename` and its later revisions but none of `others`.

    Consultant sets: `*<keyword>*.pdf` (e.g. *Civil*.pdf); otherwise a leading date is dropped
    (2026_1114_123 MAIN ST.pdf -> *123 MAIN ST.pdf). Falls back to the exact name."""
    others = [o for o in (others or []) if o != filename]
    candidates = []
    words = [w for n, ws in KINDS if name is None or n.casefold() == name.casefold() for w in ws]
    if name and name.casefold() not in [n.casefold() for n, _ in KINDS]:
        words.append(name.casefold())
    low = filename.casefold()
    for w in sorted(words, key=len, reverse=True):
        i = low.find(w)
        if i >= 0:
            candidates.append(f"*{filename[i:i + len(w)]}*.pdf")
    stem = filename[:-4] if filename.lower().endswith(".pdf") else filename
    candidates.append("*" + _DATE_PREFIX.sub("", stem) + ".pdf")
    for c in candidates:
        if fnmatchcase(filename.casefold(), c.casefold()) and not any(
                fnmatchcase(o.casefold(), c.casefold()) for o in others):
            return c
    return filename


def _labelled_ids(path: Path) -> tuple[list[str], int]:
    """Sheet numbers from Revit page labels (fast), and the page count."""
    try:
        with pikepdf.open(path) as pdf:
            cands = sheets._from_labels(pdf) or []
            return [sid for sid, _ in cands if sid], len(pdf.pages)
    except Exception:
        return [], 0


def default_position(kind: str, ids: list[str]) -> Anchor:
    """Where a consultant set goes by default, from the Revit sheet numbers. Never `replace`, so
    a new recipe removes no pages; duplicates show up as warnings in the preview."""
    def has(pattern):
        return any(fnmatchcase(i.upper(), pattern) for i in ids)

    if kind == "Survey":
        if has("V*"):
            return Anchor("after", "V*")
        return Anchor("before", "A1*") if has("A1*") else Anchor("after_page", 1)
    if kind in ("Civil", "Landscape"):
        if kind == "Civil" and has("V*"):
            return Anchor("after", "V*")
        return Anchor("before", "A1*") if has("A1*") else Anchor("after_page", 1)
    if kind == "Structural":
        return Anchor("after", "A*") if has("A*") else Anchor("end")
    if kind == "Title 24":
        if has("Q*"):
            return Anchor("after", "Q*")
        return Anchor("after", "A*") if has("A*") else Anchor("end")
    return Anchor("end")


project_folder_name = recipe.project_folder_name


def project_address(folder: Path) -> str:
    """'123 MAIN ST' for …/123 Main St/Drawing Set (or …/123 Main St)."""
    return project_folder_name(folder).upper()


def _yaml_text(s: str) -> str:
    return s if re.fullmatch(r"[\w .,'&()-]+", s) and not s[0] in "'&" else recipe._yaml_quote(s)


def _position_text(a: Anchor) -> str:
    if a.kind in ("start", "end"):
        return a.kind
    v = a.value if a.kind == "after_page" else recipe._yaml_quote(str(a.value))
    return f"{{ {a.kind}: {v} }}"


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts" / "dset-window.cmd"

_CMD = """@echo off
rem Double-click to {what}. Written by dset "New project".
call "{runner}" {cmd} "%~dp0."
"""


def _write_cmds(folder: Path) -> list[str]:
    try:
        if getattr(sys, "frozen", False):  # the installed app: its own folder, wherever the project is
            raise ValueError
        runner = "%~dp0" + os.path.relpath(SCRIPTS, folder)
    except ValueError:  # another drive, or the installed app
        runner = str(SCRIPTS)
    written = []
    for name, cmd, what in [("Build.cmd", "build", "build this project's combined drawing set"),
                            ("Sheets.cmd", "sheets", "compare the Revit sheet index with the newest build")]:
        target = folder / name
        if not target.exists():
            target.write_text(_CMD.format(what=what, runner=runner, cmd=cmd), encoding="utf-8", newline="\r\n")
            written.append(name)
    return written


def new_project(folder: str | Path) -> tuple[Path, list[str]]:
    """Write a recipe for the PDFs in `folder`, guessing the Revit export and the consultant sets.

    Returns (recipe path, notes describing what was guessed)."""
    folder = Path(folder).resolve()
    if not folder.is_dir():
        raise DsetError(f"not a folder: {folder}")
    existing = sorted(folder.glob("*.dset.yaml"))
    if existing:
        raise DsetError(f"{folder} already has a recipe: {existing[0].name}")

    address = project_address(folder)
    pdfs = sorted(p for p in folder.glob("*.pdf")
                  if p.is_file() and not sources._IGNORE.search(p.name) and not sources._CONFLICT.search(p.name))
    names = [p.name for p in pdfs]
    notes: list[str] = []

    # The Revit export: preferring a file named after the project, then the PDF with the most
    # Revit page labels, passing over files that look like a consultant set by name or sheets.
    info = {p: _labelled_ids(p) for p in pdfs}
    compact = re.sub(r"\W", "", address).casefold()

    def score(p: Path):
        ids, pages = info[p]
        named = bool(compact) and compact in re.sub(r"\W", "", p.stem).casefold()
        return (kind_of(p.name) is None and kind_from_sheets(p, ids) is None, named, len(ids), pages)
    primary = max(pdfs, key=score, default=None)
    ids = info[primary][0] if primary else []
    if primary:
        pattern = suggest_pattern(primary.name, None, names)
        how = f"{len(ids)} sheet numbers from Revit page labels" if ids else "no Revit page labels found"
        notes.append(f"Revit export: {primary.name} ({how}) -> file: {pattern}")
    else:
        pattern = f"*{address}.pdf"
        notes.append(f"Revit export: no PDFs in the folder yet; the recipe looks for {pattern}")

    inserts: list[tuple[str, str, Anchor]] = []
    unused = []
    seen: dict[str, list[str]] = defaultdict(list)
    for p in pdfs:
        if p == primary:
            continue
        k = kind_of(p.name)
        if k is None:
            k = kind_from_sheets(p)
            if k is not None:
                notes.append(f"{k[0]}: {p.name} has {k[1]}-sheets, so it looks like the {k[0]} set")
        if k is None:
            unused.append(p.name)
        else:
            seen[k[0]].append(p.name)
    for kind, _ in KINDS:
        files = seen.get(kind)
        if not files:
            continue
        newest = max(files, key=lambda n: (folder / n).stat().st_mtime)
        others = [n for n in names if n not in files]
        pat = suggest_pattern(newest, kind, others)
        if pat == newest and len(files) > 1:
            notes.append(f"{kind}: {len(files)} files look like {kind}; using the newest, {newest}")
        pos = default_position(kind, ids)
        inserts.append((kind, pat, pos))
        notes.append(f"{kind}: {newest} -> file: {pat}, {recipe.placement_words(pos)}")
        try:
            theirs = [i for i in sheets.inspect(folder / newest).ids() if i]
        except Exception:
            theirs = []
        both = [i for i in theirs if i.casefold() in {x.casefold() for x in ids}]
        if both:
            k = kind_from_sheets(folder / newest, theirs)
            hint = f"Replace {k[1]}{'-' if both[0][len(k[1]):].startswith('-') else ''}*" if k else "Replace"
            notes.append(f"   the Revit export also has {', '.join(both[:4])}{' …' if len(both) > 4 else ''} "
                         f"({len(both)} of its {len(theirs)} sheets): if those are placeholder copies, edit "
                         f"{kind} and choose {hint}")
    for n in unused:
        notes.append(f"not added: {n} (not recognised; add it with Add consultant if it belongs in the set)")

    lines = [
        f"# dset recipe for {address}, started by New project on {datetime.now():%Y-%m-%d}.",
        "# Paths are relative to this file. Edit it here or in the dset window.",
        "",
        f"name: {_yaml_text(project_folder_name(folder))}        # what the project is called in the window",
        f"address: {_yaml_text(address)}",
        f'output: "{recipe.DEFAULT_OUTPUT}"',
        "",
        "primary:",
        "  # The Revit export; the newest matching file is used.",
        f"  file: {recipe._yaml_quote(pattern)}",
        "",
        "inserts:",
    ]
    if not inserts:
        lines.append("  # Add consultant sets in the dset window (Input files > Add consultant).")
    for name, pat, pos in inserts:
        lines += [f"  - name: {_yaml_text(name)}",
                  f"    file: {recipe._yaml_quote(pat)}",
                  f"    position: {_position_text(pos)}"]
    lines += [
        "",
        "options:",
        "  bookmarks: flat           # flat | grouped | none",
        "  page_labels: true",
        "  names_from_index: true    # name consultant bookmarks from the cover's sheet index",
        "",
    ]
    stem = re.sub(r'[<>:"/\\|?*]', "", address) or "PROJECT"
    target = folder / f"{stem}.dset.yaml"
    target.write_text("\n".join(lines), encoding="utf-8")
    try:
        recipe.load(target)
    except DsetError:
        target.unlink()
        raise
    written = _write_cmds(folder)
    if written:
        notes.append(f"added {' and '.join(written)} (double-click helpers)")
    return target, notes
