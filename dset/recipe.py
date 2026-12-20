# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

"""Recipe file (*.dset.yaml) parsing and validation."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

from . import DsetError
from .sheets import METHODS

ANCHOR_KINDS = ("start", "end", "before", "after", "replace", "after_page")


@dataclass
class Source:
    file: str
    pick: str = "newest"
    pages: str = "all"
    exclude: str = ""
    sheet_ids: str = "auto"


@dataclass
class Anchor:
    kind: str
    value: str | int | None = None

    def describe(self) -> str:
        if self.value is None:
            return self.kind
        return f"{self.kind} {self.value}"


def placement_words(a: Anchor) -> str:
    """An insert's position in words: 'after the last A*', 'replaces C-*', 'at the end'."""
    v = a.value
    pattern = isinstance(v, str) and any(c in v for c in "*?")
    return {
        "start": "at the start",
        "end": "at the end",
        "before": f"before the first {v}" if pattern else f"before {v}",
        "after": f"after the last {v}" if pattern else f"after {v}",
        "replace": f"replaces {v}",
        "after_page": f"after page {v}",
    }.get(a.kind, a.describe())


@dataclass
class Insert:
    name: str
    source: Source
    position: Anchor


@dataclass
class Options:
    bookmarks: str = "flat"  # flat | grouped | none
    page_labels: bool = True
    names_from_index: bool = True  # name consultant bookmarks from the cover's sheet index


def project_folder_name(folder: Path) -> str:
    """'123 Main St' for …/123 Main St/Drawing Set (or …/123 Main St): the project's own folder."""
    folder = Path(folder)
    name = folder.name
    if name.casefold() in ("drawing set", "drawings", "pdf", "pdfs") and folder.parent.name:
        name = folder.parent.name
    return name


@dataclass
class Recipe:
    path: Path
    output: str
    primary: Source
    inserts: list[Insert]
    options: Options
    variables: dict = field(default_factory=dict)

    @property
    def base(self) -> Path:
        return self.path.parent

    @property
    def name(self) -> str:
        """What to call the project: its `name:`, else its `address:`, else its folder."""
        for key in ("name", "address"):
            value = str(self.variables.get(key) or "").strip()
            if value and not (key == "address" and value == self.variables.get("project")):
                return value
        return project_folder_name(self.base)

    def output_path(self, when: datetime | None = None) -> Path:
        name = _format(self.output, self.variables, when or datetime.now(), "output")
        p = Path(name)
        return p if p.is_absolute() else self.base / p

    def output_glob(self) -> str:
        """The output template with the date wildcarded, used to stop outputs being picked as inputs."""
        return _format(self.output, self.variables, _Wild(), "output")

    def existing_outputs(self) -> list[Path]:
        """Previously built outputs of this recipe, newest first."""
        import glob

        pattern = self.output_glob()
        full = pattern if Path(pattern).is_absolute() else str(self.base / pattern)
        found = [Path(p) for p in glob.glob(full.replace("[", "[[]"))]
        found = [p for p in found if p.is_file() and p.suffix.lower() == ".pdf"]
        return sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)

    def master_path(self) -> Path:
        """The primary (Revit export) file the recipe currently resolves to."""
        from . import sources

        path, _ = sources.resolve(self.primary.file, self.base, self.primary.pick,
                                  set(self.existing_outputs()), "primary")
        return path

    def newest_output(self) -> Path:
        """The most recently built output; an error if nothing has been built yet."""
        outs = self.existing_outputs()
        if not outs:
            raise DsetError(f"{self.path.parent.name}: nothing built yet — run build first, "
                            "or check the Revit export instead")
        return outs[0]


class _Wild:
    def __format__(self, spec):
        return "*"


def _format(template: str, variables: dict, date, what: str) -> str:
    try:
        return template.format(date=date, **variables)
    except KeyError as e:
        raise DsetError(f"{what}: unknown name {{{e.args[0]}}} — define '{e.args[0]}:' at the top of the recipe")
    except (ValueError, IndexError) as e:
        raise DsetError(f"{what}: bad template {template!r}: {e}")


def _source(d, where: str) -> Source:
    if isinstance(d, str):
        d = {"file": d}
    if not isinstance(d, dict) or "file" not in d:
        raise DsetError(f"{where}: needs a 'file:' entry")
    unknown = set(d) - {"file", "pick", "pages", "exclude", "sheet_ids"}
    if unknown:
        raise DsetError(f"{where}: unknown setting(s): {', '.join(sorted(unknown))}")
    s = Source(
        file=str(d["file"]),
        pick=str(d.get("pick", "newest")),
        pages=str(d.get("pages", "all")),
        exclude=str(d.get("exclude", "") or ""),
        sheet_ids=str(d.get("sheet_ids", "auto")),
    )
    if s.pick not in ("newest", "name"):
        raise DsetError(f"{where}: pick must be 'newest' or 'name'")
    if s.sheet_ids not in METHODS:
        raise DsetError(f"{where}: sheet_ids must be one of {', '.join(METHODS)}")
    return s


def _anchor(v, where: str) -> Anchor:
    if isinstance(v, str) and v in ("start", "end"):
        return Anchor(v)
    if isinstance(v, dict) and len(v) == 1:
        (k, val), = v.items()
        if k in ("before", "after", "replace"):
            return Anchor(k, str(val))
        if k == "after_page":
            try:
                return Anchor(k, int(val))
            except (TypeError, ValueError):
                raise DsetError(f"{where}: after_page needs a page number")
    raise DsetError(
        f"{where}: position must be 'start', 'end', or one of "
        "{before: <sheet>}, {after: <sheet>}, {replace: <sheet>}, {after_page: <n>}"
    )


DEFAULT_OUTPUT = "pdf_out/{date:%Y_%m%d}_{address} - COMBINED.pdf"


def find(path: str | Path) -> Path:
    """Accept a recipe file or a project folder containing exactly one recipe."""
    path = Path(path).resolve()
    if path.is_dir():
        found = sorted(path.glob("*.dset.yaml"))
        if len(found) != 1:
            what = "no" if not found else f"{len(found)}"
            raise DsetError(f"{path}: expected one *.dset.yaml recipe, found {what}")
        return found[0]
    if not path.is_file():
        raise DsetError(f"recipe not found: {path}")
    return path


def sheets_target(arg: str | Path, master: bool = False) -> Path:
    """What `sheets` checks: a PDF as given; for a project folder or recipe, its newest built
    output, or its master (Revit export) when `master` is set."""
    p = Path(arg)
    if p.suffix.lower() == ".pdf":
        if not p.is_file():
            raise DsetError(f"file not found: {p}")
        return p
    r = load(arg)
    return r.master_path() if master else r.newest_output()


# --------------------------------------------------------------------------- editing a recipe in place
#
# Changes are made to the recipe's text, one line at a time, so the user's comments and layout
# survive. After writing, the recipe is loaded again; if that fails the original text is restored.

_OUTPUT_LINE = re.compile(
    r"""^output:[ \t]*(?P<value>"(?:[^"\\\r\n]|\\.)*"|'[^'\r\n]*'|[^#\r\n]*?)(?P<comment>[ \t]+\#[^\r\n]*)?[ \t]*(?=\r?$)""",
    re.M)


def _yaml_quote(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _rewrite(path: Path, text: str) -> "Recipe":
    original = path.read_bytes()
    path.write_bytes(text.encode("utf-8"))
    try:
        return load(path)
    except DsetError:
        path.write_bytes(original)
        raise


def set_output_folder(path: str | Path, folder: str | Path) -> "Recipe":
    """Point the recipe's output at `folder`, keeping the file-name template.

    The folder is stored relative to the recipe when it is inside the project folder, otherwise
    as an absolute path. Returns the reloaded recipe."""
    r = load(path)
    folder = Path(folder).resolve()
    try:
        where = folder.relative_to(r.base.resolve()).as_posix()
    except ValueError:
        where = folder.as_posix()
    where = where.replace("{", "{{").replace("}", "}}")  # literal braces in a folder name
    name = re.split(r"[\\/]", r.output)[-1]
    template = name if where in ("", ".") else f"{where}/{name}"
    line = f"output: {_yaml_quote(template)}"

    with open(r.path, encoding="utf-8", newline="") as f:
        text = f.read()
    nl = "\r\n" if "\r\n" in text else "\n"
    m = _OUTPUT_LINE.search(text)
    if m:
        value = m.group("value").strip()
        if not value or value[0] in "|>":
            raise DsetError(f"{r.path.name}: 'output:' spans several lines; change it by hand")
        text = text[:m.start()] + line + (m.group("comment") or "") + text[m.end():]
    else:
        anchor = re.search(r"^address:[^\r\n]*\r?\n?", text, re.M)
        if anchor:
            at = anchor.end()
            prefix = "" if text[:at].endswith("\n") else nl
            text = text[:at] + prefix + line + nl + text[at:]
        else:
            anchor = re.search(r"^primary:", text, re.M)
            at = anchor.start() if anchor else 0
            text = text[:at] + line + nl + nl + text[at:]
    return _rewrite(r.path, text)


def load(path: str | Path) -> Recipe:
    path = find(path)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise DsetError(f"{path.name}: not valid YAML:\n{e}")
    if not isinstance(data, dict):
        raise DsetError(f"{path.name}: expected settings at the top level")

    if "primary" not in data:
        raise DsetError(f"{path.name}: missing 'primary:'")

    # {project} is the project folder's name; {address} defaults to it.
    variables = {"project": path.parent.name}
    variables.update({k: v for k, v in data.items()
                      if k not in ("output", "primary", "inserts", "options") and isinstance(v, (str, int, float))})
    variables.setdefault("address", variables["project"])

    inserts = []
    for i, d in enumerate(data.get("inserts") or [], 1):
        if not isinstance(d, dict):
            raise DsetError(f"insert #{i}: expected name/file/position settings")
        name = str(d.get("name") or f"Insert {i}")
        if "position" not in d:
            raise DsetError(f"{name}: missing 'position:'")
        src = _source({k: v for k, v in d.items() if k not in ("name", "position")}, name)
        inserts.append(Insert(name, src, _anchor(d["position"], name)))

    names = [i.name for i in inserts]
    dupes = {n for n in names if names.count(n) > 1}
    if dupes:
        raise DsetError(f"insert names must be unique: {', '.join(sorted(dupes))}")

    opt = data.get("options") or {}
    options = Options(bookmarks=str(opt.get("bookmarks", "flat")),
                      page_labels=bool(opt.get("page_labels", True)),
                      names_from_index=bool(opt.get("names_from_index", True)))
    if options.bookmarks not in ("flat", "grouped", "none"):
        raise DsetError("options.bookmarks must be flat, grouped or none")

    output = str(data.get("output") or DEFAULT_OUTPUT)
    return Recipe(path, output, _source(data["primary"], "primary"), inserts, options, variables)


# --------------------------------------------------------------------------- page ranges

_RANGE = re.compile(r"^\s*(\d+|end)\s*(?:-\s*(\d+|end))?\s*$", re.I)


def parse_pages(spec: str, n: int, where: str = "pages") -> list[int]:
    """'all', '2-end', '1,3,5-end' → 0-based indices (in the given order)."""
    spec = (spec or "all").strip()
    if spec.lower() == "all" or spec == "":
        return list(range(n))
    out: list[int] = []
    for part in spec.split(","):
        m = _RANGE.match(part)
        if not m:
            raise DsetError(f"{where}: can't read page range {part.strip()!r}")
        a = n if m.group(1).lower() == "end" else int(m.group(1))
        b = a if m.group(2) is None else (n if m.group(2).lower() == "end" else int(m.group(2)))
        if not (1 <= a <= n and 1 <= b <= n) or b < a:
            raise DsetError(f"{where}: range {part.strip()!r} is outside 1-{n}")
        out.extend(range(a - 1, b))
    return out


def select_pages(src: Source, n: int, where: str) -> list[int]:
    pages = parse_pages(src.pages, n, f"{where} pages")
    if src.exclude:
        drop = set(parse_pages(src.exclude, n, f"{where} exclude"))
        pages = [p for p in pages if p not in drop]
    if not pages:
        raise DsetError(f"{where}: page selection is empty")
    return pages
