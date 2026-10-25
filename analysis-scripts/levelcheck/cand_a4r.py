# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-10-25 -- levelcheck adapter: eagle's content-correction level (notes/eagle/2026-10-25-content-correction.md,
prototype notes/eagle/proto/2026-10-25-cc-round2.py). Arms (LEVELCHECK_CC_ARM, default C3):
  A1   v3 posterior with the blur-dependent JPEG offset of Box Edges (source split); level and order from u1
  A4r  level from min(u2, u_ew): u2 = u1 + the cutoff's content-SNR term, u_ew = RAW Edge Width (gated z_f >= 3); order from u1
  C2   A4r + R2 (a smear-detected frame is held between Soft and Probably sharp)
  C3   C2 + R5 (u_lim = log2 hypot(D_PIX, k_d airy) + BETA Ln, k_d fitted on the u_geo stacks)
  C4   C3 + R1b (no fine band, no RAW Edge Width, no cutoff reading -> not measurable; smear-detected frames are rated by R2)
  C3n  C3 without RAW Edge Width;  C3c  C3 without the content-SNR term
Constants: LEVELCHECK_CC_CONSTANTS, else $MAGPIE_DATA/eagle-content-correction/constants_r2.json (stored Box Edges arm, u_geo fits).
The order value is -u1 (higher = sharper). A frame without a level state 'measured' or 'blur-evidenced' is unrated. Throwaway research code."""

import importlib.util
import json
import math
import os

from readings import REPO, read_frame

ARMS = {
    'A1': dict(rules=(), ew=False, content=False, k='base'),
    'A4r': dict(rules=(), ew=True, content=True, k='base'),
    'C2': dict(rules=('R2',), ew=True, content=True, k='base'),
    'C3': dict(rules=('R2', 'R5'), ew=True, content=True, k='kd'),
    'C4': dict(rules=('R1b', 'R2', 'R5'), ew=True, content=True, k='kd'),
    'C3n': dict(rules=('R2', 'R5'), ew=False, content=True, k='kd'),
    'C3c': dict(rules=('R2', 'R5'), ew=True, content=False, k='kd'),
}
_STATE = {}


def _load():
    if not _STATE:
        sp = importlib.util.spec_from_file_location(
            'cc_r2', os.path.join(REPO, 'notes/eagle/proto/2026-10-25-cc-round2.py')
        )
        mod = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(mod)
        cpath = os.environ.get('LEVELCHECK_CC_CONSTANTS') or os.path.join(
            os.environ['MAGPIE_DATA'], 'eagle-content-correction/constants_r2.json'
        )
        with open(cpath) as fh:
            _STATE['K'] = json.load(fh)
        _STATE['mod'] = mod
        from field import pairscore

        orig = pairscore._read

        def wrapped(
            path, jpg, row, box, ro=None
        ):  # keep the raw columns (Empty Target bands, cross spectrum, noise line)
            r = orig(path, jpg, row, box, ro)
            _STATE['ro'] = ro
            return r

        pairscore._read = wrapped
    return _STATE['mod'], _STATE['K']


def measure(path, box, meta):
    """f(path, box, meta) -> the levelcheck record of the selected arm on this frame"""
    from field import cutofflib, emptytarget, framenoise, merged, rawcrop

    mod, K = _load()
    arm = ARMS[os.environ.get('LEVELCHECK_CC_ARM', 'C3')]
    _STATE['ro'] = None
    f = read_frame(path, box)
    if 'err' in f:
        return dict(S=None, level=None, u=None, state='unrated', error=f['err'])
    ro = _STATE.get('ro') or {}
    cx = cutofflib.unpack(ro.get('raw_cx') or '')
    f['c_zc'] = mod.CC.coarse_z(cx) if cx else None
    f['td'] = emptytarget.unpack(ro.get('raw_td') or '')
    try:
        nz = framenoise.measure_file(path, rawcrop.info(path))
        f['a'], f['b_g'] = (
            (float(nz['a']), float(nz['b_g'])) if nz['status'] == 0 and math.isfinite(nz['a']) else (None, None)
        )
    except Exception:  # noqa: BLE001
        f['a'] = f['b_g'] = None
    if f.get('sn_ref') is None:
        return dict(S=None, level=None, u=None, state='unrated', error='no sn_ref')
    smear = bool(merged.motion_smear(dict(box_mb=f.get('box_mb'), box_es_dirs=f.get('box_es_dirs'))))

    def one(a):
        Kc = dict(K[a['k']], t_ref=K['t_ref'])
        r = mod.level(f, Kc, a['rules'], smear, a['ew'], a['content'])
        rated = r['state'] in ('measured', 'blur-evidenced') and r['S'] is not None
        rec = dict(
            S=r['S'] if rated else None,
            level=r['level'] if rated else None,
            u=r['u'],
            rank=None if r['rank'] is None else -r['rank'],
            state='measured' if rated else ('noise-limited' if r['state'] == 'noise-limited' else 'unrated'),
        )
        return rec, r

    out, r = one(arm)
    out.update(smear=smear, u1=r['u1'], u2=r['u2'], ue=r['ue'], u_lim=r['u_lim'], ew_s=f.get('ew_s'), tdf=f.get('tdf'))
    out['arms'] = {name: one(a)[0] for name, a in ARMS.items()}  # every arm, for re-judging with --scores
    return out
