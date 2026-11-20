@echo off
rem SPDX-License-Identifier: AGPL-3.0-only
rem Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.
rem Double-click to compare the Revit sheet index with the PDF bookmarks of the newest
rem combined set in pdf_out\. Generic: copy unchanged into any project folder.
call "%~dp0..\..\..\Apps\PDFDrawingSet\scripts\dset-window.cmd" sheets "%~dp0."
