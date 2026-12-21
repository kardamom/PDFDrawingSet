# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.
# PyInstaller spec: one folder, "dist\PDF Drawing Set\", holding the window app
# ("PDF Drawing Set.exe") and the command line ("dset.exe") side by side, sharing one copy
# of Python, Qt and the PDF libraries. Build with packaging\build.cmd.

import sys
from datetime import date
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

ROOT = Path(SPECPATH).parent
sys.path.insert(0, SPECPATH)
import meta  # noqa: E402  the version (dset/__init__.py) and author (pyproject.toml)

AUTHOR = meta.author()[0] or meta.APP


def version_info(description: str, exe: str) -> VSVersionInfo:
    """What Windows shows in the .exe's Properties > Details."""
    v, nums = meta.version(), meta.version_tuple()
    strings = [("CompanyName", AUTHOR), ("FileDescription", description), ("FileVersion", v),
               ("InternalName", exe), ("LegalCopyright", f"(c) {date.today().year} {AUTHOR}. AGPL-3.0"),
               ("OriginalFilename", f"{exe}.exe"), ("ProductName", meta.APP), ("ProductVersion", v)]
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=nums, prodvers=nums),
        kids=[StringFileInfo([StringTable("040904B0", [StringStruct(k, val) for k, val in strings])]),
              VarFileInfo([VarStruct("Translation", [1033, 1200])])])

ICON = str(ROOT / "dset" / "gui" / "dset.ico")
DATAS = [
    (str(ROOT / "dset" / "gui" / "dset.ico"), "dset/gui"),
    (str(ROOT / "dset" / "gui" / "dset.svg"), "dset/gui"),
    (str(ROOT / "scripts" / "dset-window.cmd"), "scripts"),
    (str(ROOT / "LICENSE"), "."),
]
# Qt parts the window never uses: leaving them out saves tens of megabytes.
EXCLUDES = ["tkinter", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtWebEngineCore",
            "PySide6.QtMultimedia", "PySide6.QtOpenGL", "PySide6.QtPdf", "PySide6.Qt3DCore", "matplotlib",
            "numpy", "PIL", "pytest"]

# The package's details (version, author) for the About box: importlib.metadata reads them.
from PyInstaller.utils.hooks import copy_metadata  # noqa: E402

gui = Analysis([str(ROOT / "packaging" / "gui_main.py")], pathex=[str(ROOT)], datas=DATAS + copy_metadata("dset"),
               hiddenimports=["PySide6.QtSvg"], excludes=EXCLUDES)
cli = Analysis([str(ROOT / "packaging" / "cli_main.py")], pathex=[str(ROOT)], excludes=EXCLUDES + ["PySide6"])

# Files pulled in that the app never uses (about 80 MB): Qt's software OpenGL and translations,
# PyMuPDF's layout-analysis add-on and its developer headers and libraries.
DROP = ("opengl32sw.dll", "PySide6/translations/", "PySide6\\translations\\", "pymupdf/layout/",
        "pymupdf\\layout\\", "pymupdf/mupdf-devel/", "pymupdf\\mupdf-devel\\")


def keep(toc):
    return [t for t in toc if not any(d in t[0] for d in DROP)]


for a in (gui, cli):
    a.binaries[:] = keep(a.binaries)
    a.datas[:] = keep(a.datas)

gui_exe = EXE(PYZ(gui.pure), gui.scripts, [], exclude_binaries=True, name="PDF Drawing Set",
              icon=ICON, console=False,
              version=version_info(meta.APP, "PDF Drawing Set"))
cli_exe = EXE(PYZ(cli.pure), cli.scripts, [], exclude_binaries=True, name="dset", icon=ICON, console=True,
              version=version_info(f"{meta.APP} command line", "dset"))

COLLECT(gui_exe, gui.binaries, gui.datas, cli_exe, cli.binaries, cli.datas, name="PDF Drawing Set")
