# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.
"""Entry point of the packaged command line, dset.exe (used by Build.cmd and Sheets.cmd)."""

import sys

from dset.cli import main

sys.exit(main())
