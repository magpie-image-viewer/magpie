# THROWAWAY research code (zone-reach spike, 2026-10-11). Not runtime code.
"""Stage run: Zone Reach (grow, step 7, score) and the negative control S on the cached windows of zr_fetch.py, plus the box
reading of the same pipeline (a check against the stored box x_E) and the rescue score p of every reading -> <ZR_OUT>/run.pkl.

  zr_run.py [index ...]

The rescue score is spot9.fit_rescue()'s model (F1 without fa_tile75) on (fa_p, lum_r2post, lum_z2_log10, x_E, fa_sn) with x_E of
the reading; the three other inputs are the frame's own (spot-9: the viewer cache rows of the 861 card frames; round 7:
work/pool7.csv). Levels at the cuts 0.78 / 0.31 / 0.14."""

import math
import os
import pickle
import sys
import time

import numpy as np

import zr_core as Z
from field import rawedge as RE

OUT = os.environ['ZR_OUT']
SCR = os.environ['MAGPIE_SCRATCH']
CUTS = (0.78, 0.31, 0.14)
LEVELS = ('soft', 'unsure', 'likely', 'sharp')
SHARP_K = 1.64  # sharp-only variant: y_post + SHARP_K * se <= log2(1.2) (design 6)
SHARP_W = math.log2(1.2)


def level_of(p):
    return int(p >= CUTS[2]) + int(p >= CUTS[1]) + int(p >= CUTS[0])


def sig(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return float('nan')


def inputs(R):
    """(fa_p, lum_r2post, lum_z2_log10, fa_sn) per meta row index, from the frame caches"""
    import spot9

    s9 = {o['file']: o for o in spot9.load_rows()[0]}
    import build_rater7 as B7

    from field import merged

    class _Any:  # load_pool asserts the merged8 score of the scored rows, which this worktree's merged9 no longer gives; only X4r of the noedge rows is used here
        def __sub__(self, other):
            return 0.0

    merged.score = lambda feats: _Any()
    p7 = {(o['tag'], o['file']): o for o in B7.load_pool()}
    out = {}
    for i, m in enumerate(R):
        if m['set'] in ('s9', 'd4'):
            o = s9.get(m['file'])
            out[i] = None if o is None else (o['X'][0], o['X'][2], o['X'][3], o['fa_sn'])
        else:
            o = p7.get((m['tag'], m['file']))
            out[i] = None if o is None else (o['X4r'][0], o['X4r'][1], o['X4r'][2], o['fa_sn'])
    return out


def score(model, X, x_E):
    """rescue p of a reading x_E (nan when an input is missing)"""
    if X is None or not all(np.isfinite(list(X) + [x_E])):
        return float('nan')
    return float(sig(model.logit(np.array([[X[0], X[1], X[2], x_E]]), np.array([X[3]])))[0])


def reading_of(rd):
    return (
        None
        if rd is None
        else dict(
            y=rd['y'],
            se=rd['se'],
            s_hat=rd['s_hat'],
            x_E=rd['x_E'],
            p_exp=rd['p'],
            blocks=rd['blocks'],
            pinned=rd['pinned'],
        )
    )


def run_one(m, c, model, X):
    P = Z.prep(c['win'], c['ph'], (c['window'][0], c['window'][1]), c['black'], c['a'], c['obv'], c['white'], c['crop'])
    seed, c0, L, R_ = c['seed'], c['c0'], c['L'], c['R']
    o = dict(kind=c['kind'], L=L, R=R_, r_depth=c['r_depth'], unchecked=c['unchecked'], seed=seed, c0=c0)
    # the box reading of this pipeline (check against the stored x_E of the strata)
    bx = tuple(float(v) for v in m['box'])
    mkb = Z.edge_in(P, Z.rect_mask(P, bx))
    rdb = Z.read_band(P, mkb['band']) if mkb['state'] == 'edge' else None
    o['box'] = dict(
        state=mkb['state'],
        n_core=mkb['n_core'],
        rd=reading_of(rdb),
        p=score(model, X, rdb['x_E']) if rdb else float('nan'),
    )
    # detector region
    det = c['det']
    reg = None
    o['mask'] = 'none'
    if det is not None and det['mask'] is not None:
        mk_ = det['mask']
        cell = (det['box'][2] - det['box'][0]) / mk_.shape[1]
        u = max(Z.U_MIN, cell)
        reg = Z.region_mask(P, mk_, det['box'], u)
        o['mask'] = 'ok'
        o['u'] = u
        o['region_px'] = int(reg.sum())
    o['det_cls'] = None if det is None else det['cls']
    o['pending'] = reg is None
    out = {}
    for nm, region in (('mask', reg), ('free', None)):  # 'mask' is the design; 'free' = no region (information only)
        if nm == 'mask' and reg is None:
            out[nm] = dict(state='nomask')
            continue
        t0 = time.perf_counter()
        g = Z.grow(P, seed, c0, L, R_, region)
        res = dict(
            k=g['k'],
            radius=g['radius'],
            trace=g['trace'],
            n_core=g['mk']['n_core'],
            q=g['mk']['q'],
            mstate=g['mk']['state'],
        )
        if g['ok']:
            comps = Z.components(P, g['mk'], c0)
            keep, conflict, line = Z.consistency(comps)
            rd = g['rd']
            if conflict and keep is not None:
                rd = comps[keep]['rd']
            res.update(
                state='conflict' if conflict else 'edge',
                line=line,
                ncomp=len(comps),
                rd=reading_of(rd),
                reading_at=rd is not None,
            )
            xe = rd['x_E']
            p = score(model, X, xe)
            lv = level_of(p) if math.isfinite(p) else -1
            if conflict and lv > 2:
                lv = 2
            res.update(p=p, level=lv, sharp_only=bool(-xe + SHARP_K * rd['se'] <= SHARP_W))
            res['core_px'] = int(g['mk']['core'].sum())
            res['core'] = g['mk']['core']
        else:
            res.update(state='none', rd=None, p=float('nan'), level=-1, sharp_only=False)
        res['t'] = time.perf_counter() - t0
        out[nm] = res
    o['zr'] = out
    t0 = time.perf_counter()
    s = Z.rule_s(P, c0, L, R_, reg)
    o['S'] = None if s is None else dict(rd=reading_of(s['rd']), centre=s['centre'], n_windows=s['n_windows'], n_accepted=s['n_accepted'],
                                          p=score(model, X, s['rd']['x_E']))  # fmt: skip
    o['S_t'] = time.perf_counter() - t0
    o['S_level'] = -1 if o['S'] is None or not math.isfinite(o['S']['p']) else level_of(o['S']['p'])
    return o


if __name__ == '__main__':
    import spot9

    R = pickle.load(open(os.path.join(OUT, 'meta.pkl'), 'rb'))
    model = spot9.fit_rescue()[0]
    X = inputs(R)
    idx = [int(v) for v in sys.argv[1:]] or range(len(R))
    fn = os.path.join(OUT, 'run.pkl')
    res = pickle.load(open(fn, 'rb')) if os.path.exists(fn) else {}
    for i in idx:
        m = R[i]
        c = pickle.load(open(os.path.join(OUT, 'cache', '%s_%s.pkl' % (m['set'], m['file'])), 'rb'))
        if 'error' in c:
            res[i] = dict(error=c['error'])
            print(i, 'ERROR', c['error'], flush=True)
            continue
        t0 = time.perf_counter()
        try:
            res[i] = run_one(m, c, model, X[i])
        except Exception as e:
            import traceback

            traceback.print_exc()
            res[i] = dict(error='%s: %s' % (type(e).__name__, e))
        r = res[i]
        z = r.get('zr', {}).get('mask') or {}
        print(
            i,
            m['set'],
            m['file'],
            'box',
            r.get('box', {}).get('state'),
            'zr',
            z.get('state'),
            'k',
            z.get('k'),
            'p %.3f' % z.get('p', float('nan')) if z.get('p') is not None else '',
            'S',
            r.get('S') and round(r['S']['p'], 3),
            '%.1fs' % (time.perf_counter() - t0),
            flush=True,
        )
        pickle.dump(res, open(fn, 'wb'))
