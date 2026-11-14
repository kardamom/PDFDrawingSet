@echo off
rem Double-click to compare the Revit sheet index with the PDF bookmarks of the newest
rem combined set in pdf_out\. Generic: copy unchanged into any project folder.
call "%~dp0..\..\scripts\dset-window.cmd" sheets "%~dp0."
