# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-10-25 -- levelcheck adapter: eagle's level v3 prototype (notes/eagle/proto/2026-10-25-level-v3.py) with its stored-arm
constants, as eagle-level-v3/f_pairs.py wraps it: S is held at 73.9 when the crop is smear-capped (merged.motion_smear) or has no Box Edges
reading. Constants: LEVELCHECK_V3_CONSTANTS, else $MAGPIE_DATA/eagle-level-v3/constants.json (the 'stored' arm, k_sig inside). The level is
read from S on the fixed bands; a noise-limited frame is unrated. Use: levelcheck.py --measure cand_v3:measure. Throwaway research code."""

import importlib.util
import json
import os

from readings import REPO, read_frame

_STATE = {}


def _load():
    """the prototype module and the constants, once per process -> (module, K)"""
    if not _STATE:
        sp = importlib.util.spec_from_file_location(
            'level_v3', os.path.join(REPO, 'notes/eagle/proto/2026-10-25-level-v3.py')
        )
        mod = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(mod)
        cpath = os.environ.get('LEVELCHECK_V3_CONSTANTS') or os.path.join(
            os.environ['MAGPIE_DATA'], 'eagle-level-v3/constants.json'
        )
        with open(cpath) as fh:
            _STATE['K'] = json.load(fh)['stored']
        _STATE['mod'] = mod
    return _STATE['mod'], _STATE['K']


def measure(path, box, meta):
    """f(path, box, meta) -> the levelcheck record of level v3 on this frame"""
    from field import merged

    mod, K = _load()
    f = read_frame(path, box)
    if 'err' in f:
        return dict(S=None, level=None, u=None, state='unrated', error=f['err'])
    r = mod.level_v3(f, K, False)
    s = r.get('S')
    capped = False
    if s is not None:
        capped = (
            bool(merged.motion_smear(dict(box_mb=f.get('box_mb'), box_es_dirs=f.get('box_es_dirs'))))
            or f.get('fa_tile75') is None
        )
        if capped:
            s = min(s, 73.9)
    state = 'measured' if s is not None else ('noise-limited' if r.get('state') == 'noise-limited' else 'unrated')
    return dict(S=s, level=None, u=r.get('u_abs'), state=state, capped=capped, v3_state=r.get('state'))
