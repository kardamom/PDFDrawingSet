# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

"""Windows GUI for dset. Needs the optional PySide6 dependency: pip install -e .[gui]"""

from __future__ import annotations


def main(argv: list[str] | None = None) -> int:
    from .app import run

    return run(argv)
