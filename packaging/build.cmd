@echo off
rem SPDX-License-Identifier: MIT
rem build.cmd, from the desktop-app-style skill. Copy unchanged into <app>\packaging\.
rem Build dist\<name>\ (the window app, and the console app if there is one) with PyInstaller.
rem Needs PyInstaller in the app's venv once: uv pip install pyinstaller (or a "build" extra).
setlocal
cd /d "%~dp0.."
".venv\Scripts\pyinstaller.exe" --noconfirm --clean --distpath dist --workpath build packaging\app.spec
