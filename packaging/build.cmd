@echo off
rem SPDX-License-Identifier: AGPL-3.0-only
rem Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.
rem Build dist\PDF Drawing Set\ (the window app and dset.exe) with PyInstaller.
rem Needs the build tools once: uv pip install -e .[gui,build]   (or .venv\Scripts\pip install ...)
setlocal
cd /d "%~dp0.."
".venv\Scripts\pyinstaller.exe" --noconfirm --clean --distpath dist --workpath build packaging\dset.spec
