# SPDX-License-Identifier: AGPL-3.0-only
"""Build dset/gui/dset.ico from dset/gui/dset.svg (PNG-compressed entries, 16-256 px).
Run after changing the SVG:   .venv\\Scripts\\python icons\\make_ico.py"""
import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]  # Windows picks per DPI and view


def render(svg: Path, size: int) -> bytes:
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(str(svg)).render(p)
    p.end()
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(data)


def main() -> None:
    app = QGuiApplication(sys.argv)  # noqa: F841
    gui = Path(__file__).resolve().parents[1] / "dset" / "gui"
    pngs = [render(gui / "dset.svg", s) for s in SIZES]
    out = struct.pack("<HHH", 0, 1, len(SIZES))
    offset = 6 + 16 * len(SIZES)
    for s, png in zip(SIZES, pngs):
        out += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(png), offset)
        offset += len(png)
    out += b"".join(pngs)
    (gui / "dset.ico").write_bytes(out)
    print(gui / "dset.ico", len(out), "bytes")


if __name__ == "__main__":
    main()
