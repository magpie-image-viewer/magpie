# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-11-11 (eagle) -- levelcheck adapter: the runtime level of this checkout (cand_runtime.measure) with eagle's Spectral
Cutoff candidate swapped into field.levelv3 (notes/eagle/proto/2026-11-11-cutoff-two-limit.py, install()). CUTOFF2_FORM selects it:
TL4 (two-limit cut line in place of CUT2), nocontent (part content off), ship (no change); CUTOFF2_LOWER: grid (default) or floor.
Installed once per worker process before the first frame. Use: levelcheck.py --measure cand_cutoff2:measure. Throwaway research code."""

import importlib.util
import os

import cand_runtime
from readings import REPO

_DONE = []


def _install():
    if _DONE:
        return
    from field import levelv3

    form = os.environ.get('CUTOFF2_FORM', 'TL4')
    if form != 'ship':
        sp = importlib.util.spec_from_file_location(
            'cutoff2', os.path.join(REPO, 'notes/eagle/proto/2026-11-11-cutoff-two-limit.py')
        )
        mod = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(mod)
        mod.install(levelv3, form, os.environ.get('CUTOFF2_LOWER', 'grid'))
    _DONE.append(form)


def measure(path, box, meta):
    """f(path, box, meta) -> the levelcheck record of the runtime level with the candidate cut line"""
    _install()
    r = cand_runtime.measure(path, box, meta)
    r['cutoff2'] = _DONE[0]
    return r
