# SPDX-License-Identifier: MIT
# app.spec, from the desktop-app-style skill. Copy unchanged into <app>\packaging\.
# PyInstaller spec: one folder, dist\<name>\, holding the window app (<name>.exe) and, if
# [tool.desktop-app] names one, a console app (<cli-name>.exe) beside it, sharing one copy of
# Python and the libraries. Build with packaging\build.cmd. Settings: [tool.desktop-app] in
# pyproject.toml (see packaging\meta.py and the skill's SKILL.md).

import sys
from datetime import date
from pathlib import Path

from PyInstaller.utils.hooks import copy_metadata
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

sys.path.insert(0, SPECPATH)
import meta  # noqa: E402

ROOT, CFG = meta.ROOT, meta.CONFIG
AUTHOR = meta.author()[0] or meta.APP
LICENCE = CFG.get("licence", "")
WORK = ROOT / "build"
WORK.mkdir(exist_ok=True)


def launcher(entry: str, name: str) -> str:
    """A two-line script that starts `module:function` (PyInstaller needs a script file)."""
    module, func = entry.split(":")
    script = WORK / f"launch_{name}.py"
    script.write_text(f"import sys\nfrom {module} import {func}\nsys.exit({func}())\n", encoding="utf-8")
    return str(script)


def version_info(description: str, exe: str) -> VSVersionInfo:
    """What Windows shows in the .exe's Properties > Details."""
    v, nums = meta.version(), meta.version_tuple()
    copyright_ = f"(c) {date.today().year} {AUTHOR}" + (f". {LICENCE}" if LICENCE else "")
    strings = [("CompanyName", AUTHOR), ("FileDescription", description), ("FileVersion", v),
               ("InternalName", exe), ("LegalCopyright", copyright_), ("OriginalFilename", f"{exe}.exe"),
               ("ProductName", meta.APP), ("ProductVersion", v)]
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=nums, prodvers=nums),
        kids=[StringFileInfo([StringTable("040904B0", [StringStruct(k, val) for k, val in strings])]),
              VarFileInfo([VarStruct("Translation", [1033, 1200])])])


ICON = meta.path("icon") or None
DATAS = [(str(ROOT / src), dest) for src, dest in CFG.get("data", [])]
licence_file = meta.path("licence-file", "LICENSE")
if licence_file and Path(licence_file).is_file():
    DATAS.append((licence_file, "."))
# Qt parts a small window app doesn't use: leaving them out saves tens of megabytes.
EXCLUDES = ["tkinter", "pytest", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick",
            "PySide6.QtWebEngineCore", "PySide6.QtMultimedia", "PySide6.QtOpenGL", "PySide6.QtPdf",
            "PySide6.Qt3DCore"] + CFG.get("excludes", [])
# Files pulled in that are never used: Qt's software OpenGL and translations, plus the app's own.
DROP = ["opengl32sw.dll", "PySide6/translations/", "PySide6\\translations\\"] + CFG.get("drop", [])


def keep(toc):
    return [t for t in toc if not any(d in t[0] for d in DROP)]


gui = Analysis([launcher(CFG["gui-entry"], "gui")], pathex=[str(ROOT)],
               datas=DATAS + copy_metadata(meta.DISTRIBUTION),
               hiddenimports=["PySide6.QtSvg"] + CFG.get("hidden-imports", []), excludes=EXCLUDES)
gui.binaries[:] = keep(gui.binaries)
gui.datas[:] = keep(gui.datas)
parts = [EXE(PYZ(gui.pure), gui.scripts, [], exclude_binaries=True, name=meta.APP, icon=ICON, console=False,
             version=version_info(meta.APP, meta.APP)), gui.binaries, gui.datas]

if CFG.get("cli-entry"):
    cli_name = CFG.get("cli-name", meta.PACKAGE)
    cli = Analysis([launcher(CFG["cli-entry"], "cli")], pathex=[str(ROOT)],
                   datas=copy_metadata(meta.DISTRIBUTION), excludes=EXCLUDES + ["PySide6"])
    cli.binaries[:] = keep(cli.binaries)
    cli.datas[:] = keep(cli.datas)
    parts += [EXE(PYZ(cli.pure), cli.scripts, [], exclude_binaries=True, name=cli_name, icon=ICON, console=True,
                  version=version_info(f"{meta.APP} command line", cli_name)), cli.binaries, cli.datas]

COLLECT(*parts, name=meta.APP)
