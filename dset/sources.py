# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

"""Resolve recipe file patterns to actual files, Google-Drive-safely."""

from __future__ import annotations

import glob
import re
from pathlib import Path

from . import DsetError

# Files that are never real sources: Office/Bluebeam lock files, temp/partial downloads.
_IGNORE = re.compile(r"^(~\$|\.~)|^desktop\.ini$|\.(tmp|partial|crdownload|download)$", re.I)
# Google Drive conflict copies: "Name (1).pdf"
_CONFLICT = re.compile(r" \(\d+\)\.pdf$", re.I)


def _glob_escape_brackets(pattern: str) -> str:
    # Only * and ? are wildcards in recipes; '[' in a real file name must be literal.
    return pattern.replace("[", "[[]")


def resolve(pattern: str, base: Path, pick: str = "newest", exclude: set[Path] | None = None,
            label: str = "") -> tuple[Path, list[str]]:
    """Return (path, notes). Notes are human-readable warnings/info."""
    exclude = {p.resolve() for p in (exclude or set())}
    notes: list[str] = []
    full = Path(pattern) if Path(pattern).is_absolute() else base / pattern

    if "*" not in pattern and "?" not in pattern:
        if not full.is_file():
            raise DsetError(f"{label}: file not found: {full}")
        return full, notes

    matches = [Path(m) for m in glob.glob(_glob_escape_brackets(str(full)))]
    matches = [m for m in matches if m.is_file() and not _IGNORE.search(m.name)
               and m.resolve() not in exclude]
    if not matches:
        raise DsetError(f"{label}: no file matches {pattern!r} in {full.parent}")

    conflicts = [m for m in matches if _CONFLICT.search(m.name)]
    clean = [m for m in matches if m not in conflicts]
    for c in conflicts:
        notes.append(f"{label}: ignoring what looks like a Google Drive conflict copy: {c.name}")
    pool = clean or matches

    if pick == "name":
        chosen = max(pool, key=lambda m: m.name.casefold())
    elif pick == "newest":
        chosen = max(pool, key=lambda m: m.stat().st_mtime)
    else:
        raise DsetError(f"{label}: pick must be 'newest' or 'name', not {pick!r}")

    if len(pool) > 1:
        notes.append(f"{label}: using {chosen.name} ({pick} of {len(pool)} matches)")
    return chosen, notes
