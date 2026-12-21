# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

"""This app's details for the shared frame (qt_common.py): the About box, the log folder, the
error dialog, the Help menu and the taskbar button all read them from INFO."""

from __future__ import annotations

from pathlib import Path

from .. import __version__
from .qt_common import AppInfo

HERE = Path(__file__).resolve().parent


def licence_file() -> Path | None:
    """LICENSE: beside the package in the installed app, at the repository root otherwise."""
    for p in (HERE.parents[1] / "LICENSE", HERE.parents[0] / "LICENSE"):
        if p.is_file():
            return p
    return None


INFO = AppInfo(
    name="PDF Drawing Set",
    version=__version__,
    description="Combines a Revit sheet export with consultants' PDFs into one drawing set, "
                "and checks it against a Revit sheet index on the cover.",
    package="dset",
    source_url="https://github.com/kardamom/PDFDrawingSet",
    icon=HERE / "dset.ico",
    about_icon=HERE / "dset.svg",
    licence_name="GNU Affero General Public License, version 3",
    licence_url="https://www.gnu.org/licenses/agpl-3.0.html",
    licence_file=licence_file(),
    free_software=True,
    copyright_year=2026,
    app_id="dset.drawingset.gui",  # also in pyproject.toml's [tool.desktop-app], for the installer
    libraries=(("pikepdf", "pikepdf", "__version__"), ("PyMuPDF", "pymupdf", "VersionBind")),
)
