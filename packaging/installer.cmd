@echo off
rem SPDX-License-Identifier: AGPL-3.0-only
rem Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.
rem Build the app folder, then the installer: dist\installer\PDF-Drawing-Set-<version>-setup.exe
rem Needs PyInstaller (pip install -e .[gui,build]) and Inno Setup 6 (winget install JRSoftware.InnoSetup).
setlocal
cd /d "%~dp0.."
call packaging\build.cmd || exit /b 1
rem VER, AUTHOR and EMAIL: from dset\__init__.py and pyproject.toml (packaging\meta.py).
for /f "usebackq tokens=1,* delims==" %%a in (`".venv\Scripts\python.exe" packaging\meta.py`) do set "%%a=%%b"
set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" (
    echo Inno Setup 6 not found. Install it with: winget install JRSoftware.InnoSetup
    exit /b 1
)
"%ISCC%" /Q "/DAppVersion=%VER%" "/DAppAuthor=%AUTHOR%" "/DAppEmail=%EMAIL%" packaging\installer.iss || exit /b 1
echo Built dist\installer\PDF-Drawing-Set-%VER%-setup.exe
