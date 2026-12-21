# SPDX-License-Identifier: AGPL-3.0-only
"""Render the README's screenshots of the window into docs/images/.

    .venv\\Scripts\\python docs\\make_screenshots.py

Builds a made-up "123 Main St" project from the checked-in sample (test_projects/UA-Test Project-1.pdf)
plus two small generated consultant sets in build/demo/ (git-ignored; emptied each run), and draws each
screen off-screen at a fixed size. The demo lives in the repo rather than the temp folder so that the
paths in the pictures don't show your user name. The window gets its own settings file, so your recent
projects stay as they are. Run it again whenever the window changes.
"""

from __future__ import annotations

import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pymupdf  # noqa: E402
from PySide6.QtCore import QCoreApplication, QSettings, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from dset import recipe  # noqa: E402
from dset.gui import qt_common, style  # noqa: E402
from dset.gui.app import MainWindow  # noqa: E402
from dset.gui.editor import SettingsDialog, SourceDialog  # noqa: E402
from dset.gui.support import INFO  # noqa: E402

SAMPLE = ROOT / "test_projects" / "UA-Test Project-1.pdf"
OUT = ROOT / "docs" / "images"
DEMO = ROOT / "build" / "demo"
SIZE = (1280, 860)

RECIPE = """\
# A made-up project for the README's screenshots.
name: 123 Main St
address: 123 MAIN ST
primary:
  file: "*123 MAIN ST.pdf"
inserts:
  - name: Structural
    file: "*(Structural).pdf"
    position: { after: "A*" }
  - name: Title 24
    file: "T24/*.pdf"
    position: end
output: "pdf_out/{date:%Y_%m%d}_{address}_COMBINED.pdf"
"""


def consultant_set(path: Path, sheets: list[tuple[str, str]]) -> None:
    """A consultant's PDF: one page per sheet, with bookmarks, like a structural engineer sends."""
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    for sid, name in sheets:
        page = doc.new_page(width=2592, height=1728)
        page.insert_text((200, 200), name, fontsize=40)
        page.insert_text((2400, 1680), sid, fontsize=36)
    doc.set_toc([[1, f"{sid} - {name}", i + 1] for i, (sid, name) in enumerate(sheets)])
    doc.save(path)


def make_projects(base: Path) -> list[Path]:
    main = base / "123 Main St" / "Drawing Set"
    main.mkdir(parents=True)
    shutil.copy(SAMPLE, main / "123 MAIN ST.pdf")
    consultant_set(main / "Smith Engineering (Structural).pdf",
                   [("S-1.0", "STRUCTURAL NOTES"), ("S-2.0", "FOUNDATION PLAN"), ("S-3.0", "ROOF FRAMING")])
    consultant_set(main / "T24" / "Energy compliance.pdf", [("T24-1", "TITLE 24 REPORT"), ("T24-2", "TITLE 24 REPORT")])
    (main / "123 MAIN ST.dset.yaml").write_text(RECIPE, encoding="utf-8")
    recipes = [main / "123 MAIN ST.dset.yaml"]
    # Files from yesterday, so the window doesn't warn that they may still be being written.
    then = time.time() - 24 * 3600
    for f in main.rglob("*.pdf"):
        os.utime(f, (then, then))
    # Two more, only so the start page has a few recent projects to list.
    for name in ("45 Oak Avenue", "9 Hill Road ADU"):
        folder = base / name / "Drawing Set"
        folder.mkdir(parents=True)
        p = folder / f"{name.upper()}.dset.yaml"
        p.write_text(f'name: {name}\naddress: {name.upper()}\nprimary:\n  file: "*.pdf"\n', encoding="utf-8")
        recipes.append(p)
    return recipes


def settle(w: MainWindow, timeout: float = 120) -> None:
    end = time.time() + timeout
    while w.task is not None:
        QCoreApplication.processEvents()
        time.sleep(0.02)
        if time.time() > end:
            raise TimeoutError("background job did not finish")
    for _ in range(5):
        QCoreApplication.processEvents()


def save(widget: QWidget, name: str) -> None:
    widget.grab().save(str(OUT / name))
    print(f"  docs/images/{name}")


def dialog(d: QWidget, name: str) -> None:
    d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    d.show()
    QCoreApplication.processEvents()
    save(d, name)
    d.close()


def main() -> int:
    if not SAMPLE.is_file():
        print(f"sample project not found: {SAMPLE}")
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    app = QApplication(sys.argv[:1])
    style.apply(app)
    shutil.rmtree(DEMO, ignore_errors=True)
    DEMO.mkdir(parents=True)
    try:
        base = DEMO
        recipes = make_projects(base)
        # The window's own settings file, beside (not in) the demo, which Qt may still be writing at exit.
        settings = QSettings(str(DEMO.parent / "screenshot-settings.ini"), QSettings.Format.IniFormat)
        settings.clear()
        settings.setValue("recent", [str(p) for p in reversed(recipes)])
        w = MainWindow(settings=settings)
        w.opener = lambda p: None  # never open Explorer or a PDF viewer
        w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        w.resize(*SIZE)
        w.show()
        QCoreApplication.processEvents()
        print("Writing:")
        save(w, "start-page.png")

        w.open_project(recipes[0])
        settle(w)
        w.tabs.setCurrentIndex(0)
        save(w, "project.png")

        w.build()
        settle(w)
        w.tabs.setCurrentIndex(1)
        t = w.sheets_table  # show the red rows: scroll so the first problem sits near the top
        first = next(i for i, r in enumerate(w.report.rows) if r.problem)
        t.scrollToItem(t.item(max(first - 2, 0), 0), t.ScrollHint.PositionAtTop)
        t.selectRow(first)
        t.clearSelection()
        save(w, "check-output.png")

        r = recipe.load(w.recipe_path)
        dialog(SourceDialog(r, 0, w._revit_ids(), w), "edit-source.png")
        dialog(SettingsDialog(r, w), "project-settings.png")
        dialog(qt_common.AboutDialog(INFO, w), "about.png")
        w.close()
    finally:
        shutil.rmtree(DEMO, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
