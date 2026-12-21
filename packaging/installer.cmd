@echo off
rem SPDX-License-Identifier: MIT
rem installer.cmd, from the desktop-app-style skill. Copy unchanged into <app>\packaging\.
rem Build the app folder, then the installer: dist\installer\<Name>-<version>-setup.exe
rem Needs PyInstaller and Inno Setup 6 (winget install JRSoftware.InnoSetup).
setlocal
cd /d "%~dp0.."
call packaging\build.cmd || exit /b 1
rem NAME, VER, AUTHOR, …: from pyproject.toml and the package (packaging\meta.py).
for /f "usebackq tokens=1,* delims==" %%a in (`".venv\Scripts\python.exe" packaging\meta.py`) do set "%%a=%%b"
set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" (
    echo Inno Setup 6 not found. Install it with: winget install JRSoftware.InnoSetup
    exit /b 1
)
"%ISCC%" /Q "/DAppName=%NAME%" "/DAppVersion=%VER%" "/DAppAuthor=%AUTHOR%" "/DAppEmail=%EMAIL%" ^
    "/DAppExe=%EXE%" "/DAppGuid=%GUID%" "/DAppUserModelID=%APPID%" "/DAppUrl=%URL%" ^
    "/DAppLicence=%LICENCE%" "/DLicenceFile=%LICENCEFILE%" "/DIconFile=%ICON%" "/DOutBase=%OUTBASE%" ^
    "/DOpenWith=%OPENWITH%" "/DTypeName=%TYPENAME%" "/DProgId=%PROGID%" packaging\installer.iss || exit /b 1
echo Built dist\installer\%OUTBASE%.exe
