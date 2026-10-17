# THROWAWAY spike (under-rating of outline-dominated subjects, 2026-10-17). Not runtime.
"""Builds and caches (OUT/data.pkl) the inputs of the under-rating spike for the three data sets: the 854 set (835 usable
rows, HUMAN grades), the burst R52_0012..0024 and the Pair Rating picks (frames of the picks stacks). Per frame: the five
runtime Fusion inputs (fa_p, fa_tile75, lum_r2post, lum_z2_log10, x_E), the RAW noise sigma rb_sn, es_n50 of the RAW Box
with the Diffraction Correction (the C1 input), the ten radial bin sums of the RAW Detail cross spectrum (x, n), the
a-independent sums (mean, ob, w2), the chain noise slope a, and n_eff and pitch for the C2 diffraction shift.
Run: python data.py"""

import importlib.util
import math
import os
import pickle
import sys

import ulib as U

env = U.env
sys.path.insert(0, os.path.join(env.R, 'calib'))
import numpy as np  # noqa: E402

import common as C  # noqa: E402
import m1_models as M1  # noqa: E402
from field import diffraction, framenoise, merged, rawgate  # noqa: E402

NOTES_PROTO = os.path.join(env.REPO, 'notes', 'eagle', 'proto')
F854 = os.path.join(
    env.TOP, 'magpie-data', '_scratch', 'eagle-refit', 'f854.csv'
)  # RAW Box rows of the 854 set (eagle)
CACHE = os.path.join(U.OUT, 'data.pkl')
NAMES = ['fa_p', 'fa_tile75', 'lum_r2post', 'lum_z2_log10', 'x_E']


def load_sr():
    spec = importlib.util.spec_from_file_location('sr', os.path.join(NOTES_PROTO, '2026-10-12-shrink-refit-fit.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def build_set():
    """the 854 set: X5 (runtime RAW Box shrink inputs), sigma, es_n50 (corrected), bins, chain slope, labels"""
    SR = load_sr()
    S, X, _ = M1.load()
    D = S['D']
    rows = SR.rows_of(F854, 'rb1_')
    Xv, sg = SR.inputs(S, X, rows)
    n = len(D['path'])
    esn = np.full(n, np.nan)
    for i, p in enumerate(D['path']):
        r = rows.get(p)
        if r is None or float(r['rc']) != 0:
            continue
        v = float(r['es_n50'])
        sa = float(D['s_airy_px'][i])
        esn[i] = float(diffraction.es_fix(v, sa)) if sa > 0 else v
    fr = {
        o['path']: o for o in pickle.load(open(os.path.join(C.NOISE_OUT, 'refit_frames.pkl'), 'rb')) if 'err' not in o
    }
    recs = []
    for i, p in enumerate(D['path']):
        f = fr[p]
        recs.append(dict(dict(f['noise']), iso=float(D['iso'][i]), model=f['model'], shutter=f['shutter']))
        recs[-1].setdefault('contam', 1.0)
    a_used = np.full(n, np.nan)
    folders = np.array([os.path.dirname(p) for p in D['path']])
    for fo in np.unique(folders):
        ix = np.where(folders == fo)[0]
        a_u, _ = framenoise.resolve([recs[i] for i in ix])
        a_used[ix] = a_u
    sums = []
    for i, p in enumerate(D['path']):
        st = fr[p]['sums']
        sums.append(
            dict(
                x=np.array([D['v1_bin%d_x' % k][i] for k in range(10)], float),
                n=np.array([D['v1_bin%d_n' % k][i] for k in range(10)], float),
                mean=list(st['mean']),
                ob=list(st['ob']),
                w2=float(st['w2']),
            )
        )
    return dict(
        X5=Xv,
        sn=sg,
        esn=esn,
        a=a_used,
        sums=sums,
        n_eff=np.asarray(D['n_eff'], float),
        pitch=np.asarray(D['pitch_um'], float),
        iso=np.asarray(S['iso'], float),
        y=np.asarray(S['y_a']),
        grp=np.asarray(S['grp']),
        ord=np.asarray(S['ord']),
        grade=np.asarray(S['grade']),
        path=list(D['path']),
    )


def frame_inputs(r0, T, wex):
    """one burst or picks frame -> dict (X5, sn, esn, a, s, n_eff, pitch), or None when it has no row, RAW box or window"""
    k = r0['key']
    if not r0.get('row') or k not in T or k not in wex:
        return None
    a, st = T[k]['a'], T[k]['st']
    r = dict(r0['row'], raw_a_used=a, raw_step=int(st))
    rawf = None
    if r.get('raw_gate') == 'on' and math.isfinite(a):
        rawf, _ = rawgate.stored(r)
    feats, rawf, _ = rawgate.merged_inputs(r, rawf=rawf)
    ex = wex[k]['ex']
    st = rawgate.unpack_sums(r0['row'].get('raw_sums')) if r0['row'].get('raw_sums') else None
    obv = (
        ex['obv'] if 'obv' in ex else (st['ob'] if st else None)
    )  # the burst extract keeps the read variances in its stored sums
    if obv is None:
        return None
    s = U.bins10(ex['win'], tuple(ex['ph']), ex['black'], obv, (ex['window'][0], ex['window'][1]))
    if s is None:
        return None
    t = diffraction.terms(r0['row'])
    esn = float(diffraction.lib_row(r0['row'], 'rb_').get('rb_es_n50', float('nan')))
    return dict(
        key=k,
        X5=np.array([feats.get(c) if feats.get(c) is not None else np.nan for c in NAMES], float),
        sn=feats.get('rb_sn'),
        esn=esn,
        a=a,
        s=s,
        n_eff=t['n_eff'] if t['sa'] is not None else float('nan'),
        pitch=t['pitch'] if t['sa'] is not None else float('nan'),
        p_v0=float(merged.score(feats)) if feats.get('rb_sn') is not None else float('nan'),
    )


def build_frames(extract, win, table):
    res = pickle.load(open(os.path.join(env.SCR, extract), 'rb'))
    wex = {r['key']: r for r in pickle.load(open(os.path.join(env.SCR, win), 'rb')) if r.get('ex')}
    T = pickle.load(open(os.path.join(env.SCR, table), 'rb'))
    T = T.get('Tc', T)  # the burst table keeps the frames under 'Tc'
    out = {}
    for r0 in res:
        d = frame_inputs(r0, T, wex)
        if d is not None:
            out[d['key']] = d
    return out


def main():
    d = dict(set=build_set())
    d['burst'] = build_frames('extract_burst.pkl', 'extract_burst.pkl', 'r2_burst_table.pkl')
    d['picks'] = build_frames('extract_picks.pkl', 'extract_pickswin.pkl', 'r2_picks_table.pkl')
    pickle.dump(d, open(CACHE, 'wb'))
    print('set rows', len(d['set']['path']), 'burst frames', len(d['burst']), 'picks frames', len(d['picks']))


if __name__ == '__main__':
    main()
