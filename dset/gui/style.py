# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

"""This app's own colours: the source colours and the problem-row red. The look itself (palette,
style sheet, widgets) is the shared one in qt_common.py, from the desktop-app-style skill."""

from __future__ import annotations

from .qt_common import (  # noqa: F401  the shared palette, re-exported for this app's modules
    ACCENT, BG, BLACK, BUTTON, DISABLED, ERROR, FIELD, LINE, MUTED, OK, PANEL, SELECT, TEXT, WARN, apply, qcolor,
)

# ===========================================================================================
# SOURCE COLOURS: the background of each source's rows in Page order and of its name in
# Input files. Change the "#rrggbb" values here. Keep them dark: the text on them is light.
# For transparency add two digits at the end, "#rrggbbaa": ff = solid, 80 = half, 00 = invisible
# (the table's dark grey shows through), e.g. "#ff8c1a40" is a faint orange.
# -------------------------------------------------------------------------------------------

REVIT_EXPORT_COLOUR = None    # the core set; None = no colour, or a "#rrggbb" string

# Matched to the insert's `name:` in the recipe, ignoring case. A name that isn't listed exactly
# uses the first entry whose name it contains ("Civil Plans" -> Civil). Add consultants freely.
CONSULTANT_COLOURS = {
    "Civil":       "#ae522450",   
    "Structural":  "#006eb850",  
    "Title 24":    "#00978d50",   
    "Survey":      "#45243f",   # plum
    "Landscape":   "#1f4240",   # teal
    "Mechanical":  "#4a2a1f",   # rust
    "Electrical":  "#33284a",   # violet
    "Plumbing":    "#3d3d1a",   # khaki
}

# Consultants matching none of the above get these, in recipe order.
OTHER_CONSULTANT_COLOURS = ["#3a3a3a", "#2f2f45", "#452f2f", "#2f452f"]

# Check output: rows that disagree between the Revit sheet index and the PDF bookmarks.
PROBLEM = "#f15a3080"
# ===========================================================================================


def consultant_colour(name: str, others_used: int = 0) -> str:
    """The colour for an insert called `name` (see CONSULTANT_COLOURS); `others_used` counts the
    unlisted consultants before it, to pick from OTHER_CONSULTANT_COLOURS."""
    key = name.strip().casefold()
    for listed, colour in CONSULTANT_COLOURS.items():
        if listed.casefold() == key:
            return colour
    for listed, colour in CONSULTANT_COLOURS.items():
        if listed.casefold() in key:
            return colour
    return OTHER_CONSULTANT_COLOURS[others_used % len(OTHER_CONSULTANT_COLOURS)]


def is_listed(name: str) -> bool:
    key = name.strip().casefold()
    return any(listed.casefold() in key for listed in CONSULTANT_COLOURS)
