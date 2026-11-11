# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-11-11 (eagle) -- levelcheck adapter: the runtime level of this checkout (cand_runtime.measure) with eagle's RAW
Edge Width bound form swapped into field.levelv3 (notes/eagle/proto/2026-11-11-ew-bound.py, install()). EWBOUND_FORM selects it: EWSD
(reading + 1 sd of its line), EWOFF (bound off), ship (no change). Installed once per worker process before the first frame. Use:
levelcheck.py --measure cand_ewbound:measure. Throwaway research code."""

import importlib.util
import os

import cand_runtime
from readings import REPO

_DONE = []


def _install():
    if _DONE:
        return
    from field import levelv3

    form = os.environ.get('EWBOUND_FORM', 'EWSD')
    if form != 'ship':
        sp = importlib.util.spec_from_file_location(
            'ewbound', os.path.join(REPO, 'notes/eagle/proto/2026-11-11-ew-bound.py')
        )
        mod = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(mod)
        mod.install(levelv3, form)
    _DONE.append(form)


def measure(path, box, meta):
    """f(path, box, meta) -> the levelcheck record of the runtime level with the candidate EW bound"""
    _install()
    r = cand_runtime.measure(path, box, meta)
    r['ewbound'] = _DONE[0]
    return r
