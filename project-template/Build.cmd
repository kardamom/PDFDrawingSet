@echo off
rem Double-click to build this project's combined drawing set into pdf_out\.
rem Generic: copy this file unchanged into any project folder under PDFConcat\Projects\.
call "%~dp0..\..\scripts\dset-window.cmd" build "%~dp0."
