# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

"""What makes the window a proper app: a log file, a readable report when something goes wrong,
and the About box (which also carries the licence's legal notices)."""

from __future__ import annotations

import faulthandler
import io
import logging
import logging.handlers
import os
import platform
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import Qt, qVersion
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from .. import __version__

APP = "PDF Drawing Set"
SOURCE_URL = "https://github.com/kardamom/PDFDrawingSet"
ISSUES_URL = SOURCE_URL + "/issues"
GUIDE_URL = SOURCE_URL + "#readme"
LICENCE_URL = "https://www.gnu.org/licenses/agpl-3.0.html"
COPYRIGHT_YEAR = 2026

log = logging.getLogger("dset.gui")


def log_dir() -> Path:
    """Where the log files go: %LOCALAPPDATA%\\PDF Drawing Set\\logs."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / APP / "logs"


def setup_logging(folder: Path | None = None) -> Path | None:
    """Log to a file (kept small: three files of 1 MB), and record hard crashes there too.
    Returns the log file, or None if it can't be written."""
    folder = folder or log_dir()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "dset-gui.log"
        handler = logging.handlers.RotatingFileHandler(path, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    except OSError:
        return None
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(message)s"))
    root = logging.getLogger("dset")
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    # The installed app has no console: anything printed would be lost (or fail), so keep it.
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, _LogStream(logging.WARNING if name == "stderr" else logging.INFO))
    try:  # a crash inside a PDF library takes Python down with it: at least leave a trace
        faulthandler.enable(open(folder / "crash.log", "a", encoding="utf-8"))  # noqa: SIM115 (kept open)
    except (OSError, RuntimeError, ValueError):
        pass
    log.info("%s %s started (Python %s, Qt %s, %s)", APP, __version__, platform.python_version(), qVersion(),
             platform.platform())
    return path


class _LogStream(io.TextIOBase):
    def __init__(self, level: int):
        self.level = level

    def write(self, s: str) -> int:
        if s.strip():
            log.log(self.level, s.rstrip())
        return len(s)


def error_report(exc_type, exc, tb) -> str:
    lines = "".join(traceback.format_exception(exc_type, exc, tb))
    return f"{APP} {__version__}, Python {platform.python_version()}, {platform.platform()}\n\n{lines}"


def install_excepthook(parent_getter, opener) -> None:
    """Show anything unexpected as a dialog (with a copyable report) and write it to the log,
    instead of the app failing silently."""
    showing = [False]

    def hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        report = error_report(exc_type, exc, tb)
        log.error("Unexpected error\n%s", report)
        if showing[0] or QGuiApplication.instance() is None:
            return
        showing[0] = True
        try:
            show_error(parent_getter(), report, opener)
        finally:
            showing[0] = False

    sys.excepthook = hook


def show_error(parent: QWidget | None, report: str, opener) -> None:
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Critical)
    box.setWindowTitle(f"{APP}: something went wrong")
    box.setText("Something went wrong. The details are below and in the log file.")
    box.setInformativeText("You can carry on, but if it happens again, copy the details and report it "
                           "(Help > Report a problem).")
    box.setDetailedText(report)
    copy = box.addButton("Copy details", QMessageBox.ButtonRole.ActionRole)
    logs = box.addButton("Open log folder", QMessageBox.ButtonRole.ActionRole)
    box.addButton(QMessageBox.StandardButton.Close)
    box.exec()
    if box.clickedButton() is copy:
        QGuiApplication.clipboard().setText(report)
    elif box.clickedButton() is logs:
        opener(log_dir())


def author() -> str:
    """From the installed package's metadata (pyproject.toml's authors)."""
    try:
        from importlib.metadata import metadata
        md = metadata("dset")
    except Exception:
        return ""
    name = md.get("Author") or ""
    if not name and md.get("Author-email"):  # "Name <email>" or just the email
        name = md["Author-email"].split("<")[0].strip().strip('"')
    return name


def library_versions() -> list[tuple[str, str]]:
    out = [("Python", platform.python_version()), ("Qt", qVersion())]
    try:
        import PySide6
        out.append(("PySide6", PySide6.__version__))
    except Exception:
        pass
    try:
        import pikepdf
        out.append(("pikepdf", pikepdf.__version__))
    except Exception:
        pass
    try:
        import pymupdf
        out.append(("PyMuPDF", pymupdf.VersionBind))
    except Exception:
        pass
    return out


class AboutDialog(QDialog):
    def __init__(self, parent: QWidget | None, icon_path: Path, licence_path: Path | None):
        super().__init__(parent)
        self.setWindowTitle(f"About {APP}")
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        pic = QLabel()
        pm = QPixmap(str(icon_path))
        if not pm.isNull():
            pic.setPixmap(pm.scaled(72, 72, Qt.AspectRatioMode.KeepAspectRatio,
                                    Qt.TransformationMode.SmoothTransformation))
        pic.setAlignment(Qt.AlignmentFlag.AlignTop)
        top.addWidget(pic)
        who = author()
        self.text = QLabel(
            f"<h2 style='margin:0'>{APP}</h2>"
            f"<p>Version {__version__}</p>"
            f"<p>Combines the Revit sheet export with the consultants' PDFs into one drawing set, "
            f"and checks it against the sheet index on the cover.</p>"
            f"<p>Copyright © {COPYRIGHT_YEAR}{' ' + who if who else ''}</p>"
            f"<p>This program is free software: you can redistribute it and/or modify it under the terms of "
            f"the <a href='{LICENCE_URL}'>GNU Affero General Public License, version 3</a>. It comes with "
            f"<b>absolutely no warranty</b>.</p>"
            f"<p>Source code: <a href='{SOURCE_URL}'>{SOURCE_URL.removeprefix('https://')}</a></p>")
        self.text.setWordWrap(True)
        self.text.setOpenExternalLinks(True)
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        self.text.setMinimumWidth(420)
        top.addWidget(self.text, 1)
        v.addLayout(top)
        libs = QLabel("Built with " + ", ".join(f"{n} {ver}" for n, ver in library_versions()))
        libs.setObjectName("muted")
        libs.setWordWrap(True)
        libs.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(libs)
        self.versions = libs.text()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        if licence_path is not None and licence_path.is_file():
            show = QPushButton("Licence…")
            show.clicked.connect(lambda: os.startfile(licence_path))  # type: ignore[attr-defined]
            buttons.addButton(show, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.rejected.connect(self.reject)
        v.addWidget(buttons)


def licence_file() -> Path | None:
    """LICENSE: beside the package in the installed app, at the repository root otherwise."""
    here = Path(__file__).resolve().parent
    for p in (here.parents[1] / "LICENSE", here.parents[0] / "LICENSE"):
        if p.is_file():
            return p
    return None
