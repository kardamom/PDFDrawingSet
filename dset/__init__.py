# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

"""dset — assemble architectural drawing sets from a recipe."""

__version__ = "0.1.0"  # the one place to change the version (pyproject.toml and the installer read it)


class DsetError(Exception):
    """A user-facing error: bad recipe, missing file, unresolvable anchor, etc."""
