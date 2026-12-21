# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.
"""The version and author for the packaged app, each read from its one place:
__version__ in dset/__init__.py, and authors in pyproject.toml. Run directly, it prints
VER=, AUTHOR= and EMAIL= lines for packaging/installer.cmd."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = "PDF Drawing Set"


def version() -> str:
    text = (ROOT / "dset" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'^__version__\s*=\s*"([^"]+)"', text, re.M).group(1)


def author() -> tuple[str, str]:
    """(name, email) of the first author in pyproject.toml; ("", "") if none is set."""
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    authors = data.get("project", {}).get("authors") or [{}]
    return authors[0].get("name", ""), authors[0].get("email", "")


def version_tuple() -> tuple[int, int, int, int]:
    nums = [int(n) for n in re.findall(r"\d+", version())[:4]]
    return tuple(nums + [0] * (4 - len(nums)))


if __name__ == "__main__":
    name, email = author()
    print(f"VER={version()}")
    print(f"AUTHOR={name or APP}")
    print(f"EMAIL={email}")
