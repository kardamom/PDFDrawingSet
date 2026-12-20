# SPDX-License-Identifier: AGPL-3.0-only
"""Render every icons/concepts/*.svg at large and taskbar sizes, on dark and light backgrounds,
into icons/concepts/comparison.png.   Run: .venv\\Scripts\\python icons\\render_sheet.py"""
import os
import sys
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

app = QGuiApplication(sys.argv)
here = Path(__file__).resolve().parent / "concepts"
svgs = [q for pat in (sys.argv[1:] or ["*.svg"]) for q in sorted(here.glob(pat))]
SIZES = [16, 24, 32, 48]
BIG, PAD, ROW = 192, 28, 250
W = PAD + BIG + PAD + 2 * (sum(SIZES) + 20 * len(SIZES) + 40)
img = QImage(W, ROW * len(svgs) + 40, QImage.Format.Format_ARGB32)
img.fill(QColor("#141414"))
p = QPainter(img)
p.setRenderHint(QPainter.RenderHint.Antialiasing)
p.setFont(QFont("Segoe UI", 12))
for row, path in enumerate(svgs):
    y = 30 + row * ROW
    r = QSvgRenderer(str(path))
    p.setPen(QColor("#e8e8e8"))
    p.drawText(PAD, y + 2, path.stem)
    r.render(p, QRectF(PAD, y + 10, BIG, BIG))
    x = PAD + BIG + PAD
    for bg in ("#202020", "#f3f3f3"):  # Windows taskbar, dark and light
        p.fillRect(x, y + 10, sum(SIZES) + 20 * len(SIZES) + 20, BIG, QColor(bg))
        xx = x + 14
        for s in SIZES:
            # Rendered at true pixel size, as Windows would show it, then drawn 1:1.
            small = QImage(s, s, QImage.Format.Format_ARGB32)
            small.fill(Qt.GlobalColor.transparent)
            sp = QPainter(small)
            r.render(sp)
            sp.end()
            p.drawImage(xx, y + 10 + BIG // 2 - s // 2, small)
            xx += s + 20
        x += sum(SIZES) + 20 * len(SIZES) + 40
p.end()
name = "comparison.png" if len(sys.argv) < 2 else "comparison-" + sys.argv[1].strip("*.").replace("*", "") + ".png"
img.save(str(here / name))
print(here / name)
