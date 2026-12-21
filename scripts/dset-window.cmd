@echo off
rem SPDX-License-Identifier: AGPL-3.0-only
rem Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.
rem Shared runner for the project folders' Build.cmd / Sheets.cmd.
rem   call dset-window.cmd <build|sheets> "<project folder>"
rem Opens a tall, purple console window, runs dset, and waits for a key.
rem Window size and colours are set here, once, for every project.

setlocal EnableDelayedExpansion
set "COLS=80"
set "ROWS=50"
set "COLOUR=0A"
rem COLOUR: background+text digits (see `color /?`). 5F = purple background, bright white text.

set "ROOT=%~dp0.."
rem dset.exe: beside the installed app (this file is in its _internal\scripts\), else the repository's venv.
set "DSET=%~dp0..\..\dset.exe"
if not exist "%DSET%" set "DSET=%ROOT%\.venv\Scripts\dset.exe"
set "VERB=%~1"
set "PROJ=%~2"
set "RC=1"

rem Double-clicked (cmd /c ...) and not yet relaunched: reopen in a window of the right size.
set "CL=!CMDCMDLINE!"
if /i not "%~3"=="--inner" if /i not "!CL:/c=!"=="!CL!" (
    where wt.exe >nul 2>nul && (
        rem "cmd /c call ..." because Windows Terminal re-quotes arguments; a leading quote would be stripped.
        start "" wt.exe -w new --size %COLS%,%ROWS% --title "dset %VERB%" cmd /c call "%~f0" %VERB% "%PROJ%" --inner
        exit /b 0
    )
)

rem Classic console (no Windows Terminal): resize in place, keeping a long scrollback.
if not defined WT_SESSION (
    powershell -NoProfile -Command "$u=$Host.UI.RawUI; $b=$u.BufferSize; $b.Width=[Math]::Max($b.Width,%COLS%); $b.Height=3000; $u.BufferSize=$b; $w=$u.WindowSize; $w.Width=[Math]::Min(%COLS%,$u.MaxPhysicalWindowSize.Width); $w.Height=[Math]::Min(%ROWS%,$u.MaxPhysicalWindowSize.Height); $u.WindowSize=$w" >nul 2>nul
)

color %COLOUR%
title dset %VERB% - %PROJ%

if not exist "%DSET%" (
    echo Can't find dset at:
    echo   %DSET%
    echo Reinstall PDF Drawing Set, or open the project in it and use Build there.
    goto :done
)

"%DSET%" %VERB% "%PROJ%"
set RC=%ERRORLEVEL%

echo.
if /i "%VERB%"=="build" (
    if !RC!==0 echo Done.
    if !RC!==2 echo Done, with warnings - see above.
    if !RC!==1 echo BUILD FAILED - see the error above. Nothing was written.
)

:done
echo.
pause
