# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.
"""The shared look (dset/gui/qt_common.py) and the packaging files are copies of the
desktop-app-style skill's masters: they must not drift. Skipped where the skill isn't present
(e.g. a clone of this repository on another machine)."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKILL = Path(r"D:\Projects\UA-Revit\.claude\skills\desktop-app-style")
COPIES = [
    ("scripts/qt_common.py", "dset/gui/qt_common.py"),
    ("packaging/app.spec", "packaging/app.spec"),
    ("packaging/meta.py", "packaging/meta.py"),
    ("packaging/build.cmd", "packaging/build.cmd"),
    ("packaging/installer.cmd", "packaging/installer.cmd"),
    ("packaging/installer.iss", "packaging/installer.iss"),
]


@pytest.mark.skipif(not SKILL.is_dir(), reason=f"desktop-app-style skill not found: {SKILL}")
@pytest.mark.parametrize("master, copy", COPIES)
def test_copy_matches_the_skill(master, copy):
    def text(p: Path) -> bytes:  # git may check either repository out with Windows line endings
        return p.read_bytes().replace(b"\r\n", b"\n")
    assert text(SKILL / master) == text(ROOT / copy), \
        f"{copy} differs from the skill's {master}: change the master, then copy it here"
