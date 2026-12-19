# SPDX-License-Identifier: GPL-3.0-or-later
"""web/buildinfo_versions.py - the version constants of the runtime as the Debug package's manifest lists them
(field/debugpack.py collect_versions: the field modules and af_field, imported), printed as JSON {versions, gaps}, for
web/buildinfo.mjs at build time. Run from the repository root: python web/buildinfo_versions.py"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from field import debugpack

versions, gaps = debugpack.collect_versions()
print(json.dumps({'versions': versions, 'gaps': gaps}, sort_keys=True))
