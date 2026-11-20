@echo off
rem SPDX-License-Identifier: AGPL-3.0-only
rem Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.
rem Double-click to build this project's combined drawing set into pdf_out\.
rem Generic: copy this file unchanged into any Clients\<project>\Drawing Set\ folder.
call "%~dp0..\..\..\Apps\PDFDrawingSet\scripts\dset-window.cmd" build "%~dp0."
