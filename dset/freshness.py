# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

"""Is each input the file you meant? Stale-file checks against what the last build used.

Every build records its input files (path, size, modified time) in the PDF's own metadata, under
/DsetSources, so no extra file sits next to the build. Before the next build each input is
compared with that record, checked for being written right now, and looked for nearby: a newer
PDF matching the same name one or two folders up is the classic "Revit exported somewhere else".
"""

from __future__ import annotations

import glob
import json
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath

import pikepdf

from . import DsetError, sources
from .recipe import Recipe

KEY = "/DsetSources"
WRITING_SECONDS = 120   # modified this recently: maybe still being written (Revit, Drive sync)
SLACK = 2.0             # seconds of modified-time noise (FAT, Drive) treated as "the same"
PRIMARY = "primary"     # the Revit export's name in records (as in dset.assemble)


def _stat(path: Path) -> dict:
    st = path.stat()
    return {"path": str(path.absolute()), "size": st.st_size, "mtime": st.st_mtime}


def record(docs: dict[str, Path]) -> str:
    """The /DsetSources value for a build made from these files (source name -> path)."""
    return json.dumps({"version": 1, "built": time.time(),
                       "sources": {name: _stat(p) for name, p in docs.items()}})


def read_record(pdf_path: Path) -> dict[str, dict] | None:
    """What a build was made from, or None for a build made before records (or not by dset)."""
    try:
        with pikepdf.open(pdf_path) as pdf:
            raw = pdf.docinfo.get(KEY)
        if raw is None:
            return None
        return dict(json.loads(str(raw)).get("sources") or {})
    except Exception:  # unreadable, half-synced or foreign: no record
        return None


@dataclass
class Fresh:
    status: str = ""           # "new" | "unchanged" | "older" | "" (no last build to compare with)
    detail: str = ""           # one line saying what changed, for tooltips and the log
    writing: bool = False      # modified in the last WRITING_SECONDS
    newer: list[Path] = field(default_factory=list)  # newer PDFs matching the name, nearby

    @property
    def warnings(self) -> list[str]:
        out = []
        if self.status == "older":
            out.append(self.detail)
        if self.writing:
            out.append("modified moments ago: it may still be being written (wait for Revit or Drive to finish)")
        for p in self.newer:
            out.append(f"a newer file matching its name is in {p.parent}: {p.name} ({_when(p.stat().st_mtime)})")
        return out


def _when(t: float) -> str:
    return datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M")


def current_files(r: Recipe) -> dict[str, Path]:
    """The file each source resolves to now (sources that resolve to nothing are left out)."""
    outputs = set(r.existing_outputs())
    found = {}
    for name, src in [(PRIMARY, r.primary)] + [(i.name, i.source) for i in r.inserts]:
        try:
            found[name], _ = sources.resolve(src.file, r.base, src.pick, outputs, name)
        except DsetError:
            pass
    return found


def _nearby_newer(r: Recipe, pattern: str, pick: str, chosen: Path, outputs: set[Path]) -> list[Path]:
    """Newer PDFs matching the pattern's file name in the chosen file's folder and the project
    folder, and up to two folders above each."""
    name = PurePosixPath(pattern.replace("\\", "/")).name
    if len(name.replace("*", "").replace("?", "").replace(".pdf", "")) < 3:
        return []  # "*.pdf" would match everything; nothing useful to say
    folders: list[Path] = []
    for start in (chosen.parent, r.base):
        f = start.resolve()
        for _ in range(3):
            if f not in folders:
                folders.append(f)
            f = f.parent
    if pick == "newest":  # the chosen file's own folder already gave its newest match
        folders = [f for f in folders if f != chosen.parent.resolve()]
    t = chosen.stat().st_mtime + SLACK
    skip = {p.resolve() for p in outputs} | {chosen.resolve()}
    newer = []
    for f in folders:
        for m in glob.glob(str(f / name).replace("[", "[[]")):
            p = Path(m)
            try:
                if p.is_file() and p.resolve() not in skip and p.stat().st_mtime > t \
                        and not sources._IGNORE.search(p.name) and not sources._CONFLICT.search(p.name):
                    newer.append(p)
            except OSError:
                pass
    return sorted(newer, key=lambda p: p.stat().st_mtime, reverse=True)[:3]


def check(r: Recipe, current: dict[str, Path] | None = None, now: float | None = None) -> dict[str, Fresh]:
    """Freshness of each source that resolves to a file, keyed by source name."""
    current = current_files(r) if current is None else current
    now = time.time() if now is None else now
    outputs = r.existing_outputs()
    last = read_record(outputs[0]) if outputs else None
    picks = {PRIMARY: (r.primary.file, r.primary.pick)}
    picks.update({i.name: (i.source.file, i.source.pick) for i in r.inserts})
    out = {}
    for name, path in current.items():
        f = Fresh()
        try:
            st = path.stat()
        except OSError:
            continue
        f.writing = now - st.st_mtime < WRITING_SECONDS
        if last is not None:
            was = last.get(name)
            if was is None:
                f.status, f.detail = "new", "not in the last build"
            else:
                same_file = os.path.normcase(str(path.absolute())) == os.path.normcase(was["path"])
                if st.st_mtime < was["mtime"] - SLACK:
                    f.status = "older"
                    f.detail = (f"older than the file the last build used: {Path(was['path']).name} "
                                f"({_when(was['mtime'])}) vs this one ({_when(st.st_mtime)})")
                elif same_file and abs(st.st_mtime - was["mtime"]) <= SLACK and st.st_size == was["size"]:
                    f.status, f.detail = "unchanged", "the same file the last build used"
                else:
                    f.status = "new"
                    f.detail = ("changed since the last build" if same_file else
                                f"a different file from the last build's ({Path(was['path']).name})")
        pattern, pick = picks.get(name, ("", "newest"))
        if pattern:
            f.newer = _nearby_newer(r, pattern, pick, path, set(outputs))
        out[name] = f
    return out
