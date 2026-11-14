# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

"""Command-line interface: dset inspect | preview | build | purge | sheets."""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from . import DsetError, __version__, recipe as recipe_mod, sheets
from .assemble import PRIMARY, Plan, build, display_title, plan

OK, ERROR, WARNINGS = 0, 1, 2


def _print_messages(p: Plan) -> None:
    for n in p.notes:
        print(f"  note: {n}")
    for w in p.warnings:
        print(f"  WARNING: {w}")


def _print_plan(p: Plan) -> None:
    r = p.recipe
    print(f"Output: {p.output}")
    print(f"Sources:")
    for name, doc in p.docs.items():
        print(f"  {name:<12} {doc.path.name}  ({len(doc.info.pages)} pages, sheet numbers from {doc.info.method})")
    if p.removed:
        print(f"Removed from primary: {', '.join(e.sheet_id or f'p{e.page_index+1}' for e in p.removed)}")
    print()
    print(f"{'#':>4}  {'Sheet':<9} {'Title':<52} {'Source':<12} {'Page':>4}  Size")
    prev = None
    for i, e in enumerate(p.entries, 1):
        title = display_title(e)
        if e.sheet_id and title.startswith(e.sheet_id):
            title = title[len(e.sheet_id):].lstrip(" -:")
        mark = "+" if e.source != PRIMARY else " "
        if prev is not None and prev != e.source:
            print()
        prev = e.source
        print(f"{i:>4}{mark} {e.sheet_id or '-':<9} {title[:52]:<52} {e.source[:12]:<12} {e.page_index + 1:>4}  {e.size}")
    print()
    print(f"{len(p.entries)} pages")


def cmd_inspect(args) -> int:
    for f in args.files:
        info = sheets.inspect(Path(f), args.sheet_ids)
        print(f"{Path(f).name}: {len(info.pages)} pages, sheet numbers from {info.method}")
        for pg in info.pages:
            rot = f"  rot {pg.rotate}" if pg.rotate else ""
            print(f"  {pg.index + 1:>4}  {pg.sheet_id or '-':<9} {pg.title[:60]:<60} {pg.size}{rot}")
        if info.dangling_bookmarks:
            print(f"  {len(info.dangling_bookmarks)} bookmark(s) point to missing pages: "
                  f"{', '.join(info.dangling_bookmarks)}")
        if info.has_form_fields:
            print("  has form/signature fields")
        print()
    return OK


def cmd_preview(args) -> int:
    p = plan(recipe_mod.load(args.recipe))
    if args.output:
        p.output = Path(args.output)
    _print_plan(p)
    _print_messages(p)
    return WARNINGS if p.warnings else OK


def cmd_build(args) -> int:
    t0 = time.time()
    p = plan(recipe_mod.load(args.recipe))
    if args.output:
        p.output = Path(args.output).resolve()
    if args.verbose:
        _print_plan(p)
    else:
        for name, doc in p.docs.items():
            print(f"  {name:<12} {doc.path.name}")
    out = build(p)
    _print_messages(p)
    size_mb = out.stat().st_size / 1e6
    print(f"Built {out}  ({len(p.entries)} pages, {size_mb:.1f} MB, {time.time() - t0:.1f}s)")
    if args.open:
        os.startfile(out)  # type: ignore[attr-defined]  (Windows)
    return WARNINGS if p.warnings else OK


def cmd_purge(args) -> int:
    if args.keep < 1:
        raise DsetError("--keep must be at least 1 (the newest output is always kept)")
    r = recipe_mod.load(args.recipe)
    outputs = r.existing_outputs()
    keep, old = outputs[:args.keep], outputs[args.keep:]
    print(f"{len(outputs)} output(s) of {r.path.name}; keeping the newest {len(keep)}:")
    for p in keep:
        print(f"  keep    {p.name}")
    if not old:
        print("Nothing to purge.")
        return OK
    for p in old:
        print(f"  {'delete' if args.yes else 'would delete'}  {p.name}")
    if not args.yes:
        print(f"\nNothing deleted. Re-run with --yes to delete these {len(old)} file(s).")
        return OK
    failed = 0
    for p in old:
        try:
            p.unlink()
        except OSError as e:
            failed += 1
            print(f"  could not delete {p.name} (open in another program?): {e}")
    print(f"Deleted {len(old) - failed} file(s).")
    return WARNINGS if failed else OK


def _sheets_target(arg: str, master: bool) -> Path:
    """A PDF as given; for a project/recipe, the newest built output (or the master with --master)."""
    p = Path(arg)
    if p.suffix.lower() == ".pdf":
        if not p.is_file():
            raise DsetError(f"file not found: {p}")
        return p
    r = recipe_mod.load(arg)
    if master:
        from . import sources
        path, _ = sources.resolve(r.primary.file, r.base, r.primary.pick, set(r.existing_outputs()), "primary")
        return path
    outs = r.existing_outputs()
    if not outs:
        raise DsetError(f"{r.path.parent.name}: nothing built yet — run build first, or use --master")
    return outs[0]


def cmd_sheets(args) -> int:
    from .sheetindex import compare

    path = _sheets_target(args.target, args.master)
    rep = compare(path, args.index_pages)
    print(f"{path.name}")
    for n in rep.notes:
        print(f"  {n}")
    print()
    print(f"{'Sheet':<9} {'Revit sheet index name':<46} {'PDF pg':>6}  Status")
    for r in rep.rows:
        name = r.index_name if r.index_name is not None else f"(PDF bookmark: {r.bookmark})"
        page = str(r.page + 1) if r.page is not None else "-"
        print(f"{(r.sheet_id or '-'):<9} {name[:46]:<46} {page:>6}  {r.status}")
    print()
    ok = sum(1 for r in rep.rows if not r.problem)
    if not rep.problems:
        print(f"No discrepancies: all {ok} sheet(s) in the Revit sheet index match the PDF bookmarks.")
        return OK
    print(f"Discrepancies between the Revit sheet index and the PDF bookmarks ({sum(len(v) for v in rep.problems.values())}):")
    for kind, items in rep.problems.items():
        print(f"  {kind} ({len(items)}):")
        for it in items:
            print(f"    - {it}")
    return WARNINGS


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # type: ignore[attr-defined]
        except Exception:
            pass

    ap = argparse.ArgumentParser(prog="dset", description="Assemble drawing sets from a recipe.")
    ap.add_argument("--version", action="version", version=f"dset {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("inspect", help="list pages, sizes and detected sheet numbers of PDFs")
    a.add_argument("files", nargs="+")
    a.add_argument("--sheet-ids", default="auto", choices=sheets.METHODS)
    a.set_defaults(func=cmd_inspect)

    a = sub.add_parser("preview", help="show the final page order without writing a PDF")
    a.add_argument("recipe")
    a.add_argument("--output")
    a.set_defaults(func=cmd_preview)

    a = sub.add_parser("build", help="build the combined PDF")
    a.add_argument("recipe")
    a.add_argument("--output", help="override the output path")
    a.add_argument("--open", action="store_true", help="open the result when done")
    a.add_argument("-v", "--verbose", action="store_true", help="print the full page order")
    a.set_defaults(func=cmd_build)

    a = sub.add_parser("purge", help="delete all but the newest N built outputs of a recipe")
    a.add_argument("recipe")
    a.add_argument("--keep", type=int, required=True, metavar="N", help="how many of the newest outputs to keep")
    a.add_argument("--yes", action="store_true", help="actually delete (otherwise only lists what would go)")
    a.set_defaults(func=cmd_purge)

    a = sub.add_parser("sheets", help="compare the Revit sheet index on the cover with the PDF bookmarks")
    a.add_argument("target", help="a PDF, or a project folder/recipe (checks its newest built output)")
    a.add_argument("--master", action="store_true", help="check the project's master (Revit export) instead")
    a.add_argument("--index-pages", type=int, default=3, metavar="N",
                   help="look for the sheet index on the first N pages (default 3)")
    a.set_defaults(func=cmd_sheets)

    for name in ("preview", "build", "purge"):
        sub.choices[name].description = "RECIPE may be a .dset.yaml file or a project folder containing one."

    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except DsetError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return ERROR


if __name__ == "__main__":
    sys.exit(main())
