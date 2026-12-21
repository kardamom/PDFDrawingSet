# SPDX-License-Identifier: MIT
# meta.py, from the desktop-app-style skill. Copy unchanged into <app>\packaging\.
"""The packaged app's details, each read from its one place:

* the version: __version__ in <package>/__init__.py
* the author: [project] authors in pyproject.toml
* everything else: [tool.desktop-app] in pyproject.toml (see the skill's SKILL.md)

app.spec imports this; run directly, it prints KEY=VALUE lines for installer.cmd."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
PROJECT = _PYPROJECT.get("project", {})
CONFIG = _PYPROJECT.get("tool", {}).get("desktop-app", {})

APP = CONFIG["name"]                          # "PDF Drawing Set"
DISTRIBUTION = PROJECT["name"]                # "dset": its metadata goes into the app (About box)
PACKAGE = CONFIG.get("package", DISTRIBUTION)  # the import package holding __version__


def version() -> str:
    text = (ROOT / PACKAGE / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'^__version__\s*=\s*"([^"]+)"', text, re.M).group(1)


def version_tuple() -> tuple[int, int, int, int]:
    nums = [int(n) for n in re.findall(r"\d+", version())[:4]]
    return tuple(nums + [0] * (4 - len(nums)))


def author() -> tuple[str, str]:
    """(name, email) of the first author in pyproject.toml; ("", "") if none is set."""
    authors = PROJECT.get("authors") or [{}]
    return authors[0].get("name", ""), authors[0].get("email", "")


def path(key: str, default: str = "") -> str:
    """A file named in [tool.desktop-app], as an absolute path ("" if not set)."""
    value = CONFIG.get(key, default)
    return str((ROOT / value).resolve()) if value else ""


if __name__ == "__main__":
    name, email = author()
    values = {
        "NAME": APP,
        "VER": version(),
        "AUTHOR": name or APP,
        "EMAIL": email,
        "EXE": APP + ".exe",
        "GUID": CONFIG["app-guid"],
        "APPID": CONFIG.get("app-id", ""),
        "URL": CONFIG.get("url", ""),
        "LICENCE": CONFIG.get("licence", ""),
        "LICENCEFILE": path("licence-file", "LICENSE"),
        "ICON": path("icon"),
        "OUTBASE": f"{APP.replace(' ', '-')}-{version()}-setup",
        "OPENWITH": CONFIG.get("open-with", ""),
        "TYPENAME": CONFIG.get("file-type-name", f"{APP} file"),
        "PROGID": CONFIG.get("prog-id", ""),
    }
    for k, v in values.items():
        print(f"{k}={v}")
