# SPDX-License-Identifier: GPL-3.0-or-later
"""Breakthrough push E: the Point Runner, one C++ call for H3 carry plus Leapfrog Steering (RESEARCH, THROWAWAY; not
imported by the runtime; runs in the repo venv, numpy only).

A ctypes binding of sharplib's sharp_ptrack_* exports (include/sharp/ptrack.h of the sharplib branch ptrack-runner),
loaded from MAGPIE_SHARPLIB (a build folder or the library file), and the checks of the runner against the Python
research code on the same cached inputs: the round 2 frame caches (1/4 and 1/2 grey, Pan Diff pan), the round 3 run
records (results3.pkl: truth, visibility, the H3 baseline), agent B's Semantic Seed Match and XFeat runs and agent A's
Detection Chain (all read only). Everything but the candidate source (DINO or XFeat) runs inside the library: the KLT
over the burst, the H3 and M2 carries, the candidate NCC refine, the steering, the agreement tries and the bridge.

Stages:

- h3: the runner in mode H3 (no candidates) against results3.pkl m['H3_r4_b4_n3_s32'] on the 19 targets: point
  difference (% width) and hit@1 / hit@3 on the scored rows (bt_b_eval.rows_of), plus the KLT tracks of the runner
  against the cached klt.npz.
- lf: mode LF, prior ch3, G 10, lam 0.05, A 3 (bt_c_eval's LF_ch3_G10_l0.05_A3) with the SM_S2048_T3_R32_g1 candidates
  (bt_c_eval Tgt._cands) against agent C's res_c.pkl, paired; the same with one XFeat candidate per frame
  (XF_r1.5_b1_R0_t: its point, score NM / (NM + 8), used as it is, tau 0.15, coasting frames skipped).
- timing: ms per frame per stage (the library's sharp_ptrack_times) and perf_counter around the calls, per burst, with
  1 and N threads; the 1/4 and 1/2 grey decode of one burst timed separately (outside the runner, as XFeat and DINO).

Usage: python bt_e_runner.py <stage> --root <scratch>/point-spike2 --root3 <scratch>/point-spike3 --bdir
<scratch>/breakthrough/b --adir <scratch>/breakthrough/a --cdir <scratch>/breakthrough/c --out <scratch>/breakthrough/e
[--bursts <bursts folder>] [--threads N]. Truth rows are the user's own labels (bt_b_eval); no agent labels."""

import argparse
import ctypes as C
import os
import pickle
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import bt_b_eval as ev

from field import imgapi

H3 = 'H3_r4_b4_n3_s32'  # the round 3 H3 run the runner's H3 mode reproduces
SM = 'SM_S2048_T3_R32_g1'  # the Semantic Seed Match source
XF = 'XF_r1.5_b1_R0_t'  # B's XFeat pick
CH = 'DC_s8_p1_dax'  # A's Detection Chain (box, link state)
LF = 'LF_ch3_G10_l0.05_A3'  # C's Leapfrog Steering pick
MDIST = 1.5  # bt_c_eval: margin distance of the SM peaks (% width); only the dedupe and top flag matter here
XF_K = 8.0  # XFeat score NM / (NM + XF_K)
XF_TAU = 0.15  # XFeat least score (NM >= 2)

MODE_H3, MODE_M2, MODE_LF = 0, 1, 2
PRIOR = {'none': 0, 'h3': 1, 'ch3': 2}
SID_PARAMS, SID_CAND, SID_INPUT, SID_TIMES = 30, 31, 32, 33  # SHARP_STRUCT_PTRACK_*


class Params(C.Structure):
    _fields_ = [
        ('mode', C.c_int32),
        ('patch', C.c_int32),
        ('search', C.c_int32),
        ('klt_rad', C.c_double),
        ('min_tracks', C.c_int32),
        ('hist_w', C.c_double),
        ('hist_n', C.c_int32),
        ('h3_affine', C.c_int32),
        ('seed_near', C.c_int32),
        ('seed_min', C.c_double),
        ('seed_gap', C.c_double),
        ('prior', C.c_int32),
        ('gap', C.c_int32),
        ('lam', C.c_double),
        ('agree', C.c_double),
        ('tau', C.c_double),
        ('tries', C.c_int32),
        ('rho0', C.c_double),
        ('rho1', C.c_double),
        ('chain_tol', C.c_double),
        ('ncc_t', C.c_int32),
        ('ncc_r', C.c_int32),
        ('pan_src', C.c_int32),
        ('klt_min_inl', C.c_int32),
        ('threads', C.c_int32),
    ]


class Cand(C.Structure):
    _fields_ = [('x', C.c_double), ('y', C.c_double), ('score', C.c_double), ('top', C.c_int32), ('pad', C.c_int32)]


class Input(C.Structure):
    _fields_ = [
        ('k0', C.c_int32),
        ('m', C.c_int32),
        ('x0', C.c_double),
        ('y0', C.c_double),
        ('cand', C.c_void_p),
        ('cand_off', C.c_void_p),
        ('src_xy', C.c_void_p),
        ('src_coast', C.c_void_p),
        ('chain_box', C.c_void_p),
        ('chain_det', C.c_void_p),
    ]


class Times(C.Structure):
    _fields_ = [
        ('klt', C.c_double),
        ('carry', C.c_double),
        ('refine', C.c_double),
        ('steer', C.c_double),
        ('bridge', C.c_double),
        ('total', C.c_double),
        ('h3_steps', C.c_int32),
        ('m2_steps', C.c_int32),
        ('refines', C.c_int32),
        ('carries', C.c_int32),
        ('anchors', C.c_int32),
        ('klt_tracks', C.c_int32),
    ]


TIME_KEYS = ('klt', 'carry', 'refine', 'steer', 'bridge', 'total')
COUNT_KEYS = ('h3_steps', 'm2_steps', 'refines', 'carries', 'anchors', 'klt_tracks')


def load_lib():
    """-> the sharplib ctypes library from MAGPIE_SHARPLIB (a folder or the file), with the ptrack exports typed and
    the struct sizes checked"""
    p = os.environ.get('MAGPIE_SHARPLIB', '')
    if os.path.isdir(p):
        for name in ('libsharp.so', 'sharp.dll', 'libsharp.dylib'):
            if os.path.exists(os.path.join(p, name)):
                p = os.path.join(p, name)
                break
    lib = C.CDLL(p)
    if not hasattr(lib, 'sharp_ptrack_open'):
        raise RuntimeError('this sharplib build has no sharp_ptrack_* exports')
    for sid, cls in ((SID_PARAMS, Params), (SID_CAND, Cand), (SID_INPUT, Input), (SID_TIMES, Times)):
        imgapi.check_struct(lib, 'sharp', sid, cls)
    lib.sharp_ptrack_params_default.argtypes = [C.POINTER(Params)]
    lib.sharp_ptrack_open.argtypes = [
        C.c_void_p,
        C.c_void_p,
        C.c_int32,
        C.c_double,
        C.c_void_p,
        C.c_void_p,
        C.POINTER(Params),
        C.POINTER(C.c_void_p),
        C.POINTER(Times),
    ]
    lib.sharp_ptrack_run.argtypes = [C.c_void_p, C.POINTER(Input), C.c_void_p, C.c_void_p, C.POINTER(Times)]
    lib.sharp_ptrack_close.argtypes = [C.c_void_p]
    lib.sharp_ptrack_close.restype = None
    return lib


def _ptr(a):
    return None if a is None else a.ctypes.data


def times_dict(t):
    return {k: getattr(t, k) for k in TIME_KEYS + COUNT_KEYS}


class Runner:
    """one burst opened in the library: frames (n, h, w) uint8 1/4 and 1/2 grey, full width, pan (n, 2) full px.
    params: dict of Params fields over the library defaults. The arrays stay referenced while the handle lives."""

    def __init__(self, lib, g4, g2, w, pan, params):
        self.lib = lib
        self.g4, self.g2 = np.ascontiguousarray(g4), np.ascontiguousarray(g2)
        self.pan = np.ascontiguousarray(pan, np.float64)
        n = len(self.g4)
        self.v4 = (imgapi.IcImage * n)(*[imgapi.view(self.g4[k])[0] for k in range(n)])
        self.v2 = (imgapi.IcImage * n)(*[imgapi.view(self.g2[k])[0] for k in range(n)])
        self.p4 = (C.c_void_p * n)(*[C.addressof(self.v4[k]) for k in range(n)])
        self.p2 = (C.c_void_p * n)(*[C.addressof(self.v2[k]) for k in range(n)])
        P = Params()
        lib.sharp_ptrack_params_default(C.byref(P))
        for k, v in params.items():
            setattr(P, k, v)
        self.P = P
        self.h = C.c_void_p()
        tm = Times()
        t0 = time.perf_counter()
        st = lib.sharp_ptrack_open(
            C.addressof(self.p4),
            C.addressof(self.p2),
            n,
            float(w),
            _ptr(self.pan),
            None,
            C.byref(P),
            C.byref(self.h),
            C.byref(tm),
        )
        self.open_ms = (time.perf_counter() - t0) * 1e3
        imgapi.check(lib, 'sharp', st, 'sharp_ptrack_open')
        self.open_times = times_dict(tm)

    def run(self, k0, m, p0, cands=None, src_xy=None, coast=None, box=None, det=None):
        """-> (P (m, 2) full px, flags (m,) uint8, times dict, wall ms). cands: list over the m frames of lists of
        (x, y, score, top) in the order the source ranks them."""
        keep = []
        I = Input(int(k0), int(m), float(p0[0]), float(p0[1]))
        if cands is not None:
            flat = [c for cs in cands for c in cs]
            arr = (Cand * max(1, len(flat)))(*[Cand(float(c[0]), float(c[1]), float(c[2]), int(c[3]), 0) for c in flat])
            off = np.zeros(m + 1, np.int32)
            off[1:] = np.cumsum([len(cs) for cs in cands])
            keep += [arr, off]
            I.cand, I.cand_off = C.addressof(arr), off.ctypes.data
        for name, a, dt in (
            ('src_xy', src_xy, np.float64),
            ('src_coast', coast, np.uint8),
            ('chain_box', box, np.float64),
            ('chain_det', det, np.uint8),
        ):
            if a is not None:
                a = np.ascontiguousarray(a, dt)
                keep.append(a)
                setattr(I, name, a.ctypes.data)
        out = np.empty((m, 2), np.float64)
        fl = np.empty(m, np.uint8)
        tm = Times()
        t0 = time.perf_counter()
        st = self.lib.sharp_ptrack_run(self.h, C.byref(I), out.ctypes.data, fl.ctypes.data, C.byref(tm))
        wall = (time.perf_counter() - t0) * 1e3
        imgapi.check(self.lib, 'sharp', st, 'sharp_ptrack_run')
        return out, fl, times_dict(tm), wall

    def close(self):
        if self.h:
            self.lib.sharp_ptrack_close(self.h)
            self.h = C.c_void_p()


# ---- inputs -------------------------------------------------------------------------------------------------


def load_burst(root, b):
    """-> (g4, g2 (in memory), w, pan (n, 2) Pan Diff full px, klt x, y (tracks, n) full px) of a round 2 cache"""
    import json

    d = os.path.join(root, 'cache', b)
    with open(os.path.join(d, 'meta.json')) as f:
        meta = json.load(f)
    with open(os.path.join(d, 'pdiff.pkl'), 'rb') as f:
        r = pickle.load(f)
    pan = np.array([s['pan'] for s in r['steps']], np.float64).reshape(-1, 2)
    g4 = np.load(os.path.join(d, 'g4.npy'))
    g2 = np.load(os.path.join(d, 'g2.npy'))
    kz = np.load(os.path.join(d, 'klt.npz'))
    s = meta['w'] / g4.shape[2]
    return g4, g2, meta['w'], pan, kz['x'].astype(np.float64) * s, kz['y'].astype(np.float64) * s


def sm_cands(dino, m):
    """bt_c_eval Tgt._cands: per frame the SM peaks deduped on the rounded point, the top one replaced by the SM point
    (used as it is), sorted by similarity -> (cands, src_xy, coast)"""
    P = dino[SM]
    _, _, SRC = dino[SM + '#aux']
    Cs = dino[SM + '#cand']
    out = [[] for _ in range(m)]
    for j in range(1, m):
        cs = Cs[j]
        if not cs:
            continue
        top = int(np.argmax([c[2] for c in cs]))
        seen = set()
        for i, c in enumerate(cs):
            key = (round(c[0]), round(c[1]))
            if key in seen:
                continue
            seen.add(key)
            p = P[j] if i == top else c[:2]
            out[j].append((float(p[0]), float(p[1]), float(c[2]), int(i == top)))
        out[j].sort(key=lambda t: -t[2])
    coast = np.array([s == 2 for s in SRC], np.uint8)
    return out, np.asarray(P, np.float64), coast


def xf_cands(xf, m):
    """one XFeat candidate per frame: its point, score NM / (NM + XF_K), used as it is -> (cands, src_xy, coast)"""
    P = np.asarray(xf[XF], np.float64)
    NM, SRC = xf[XF + '#aux']
    out = [[] for _ in range(m)]
    for j in range(1, m):
        if np.isfinite(P[j]).all() and np.isfinite(NM[j]):
            out[j].append((P[j, 0], P[j, 1], NM[j] / (NM[j] + XF_K), 1))
    coast = np.array([s == 2 for s in SRC], np.uint8)
    return out, P, coast


def chain_of(ch, m):
    """A's chain at the run frames -> (box (m, 4) full px, det (m,) uint8)"""
    _, BOX, HOW = ch[CH]
    box = np.nan_to_num(np.asarray(BOX, np.float64).reshape(m, 4))
    det = np.array([h == 'det' for h in HOW], np.uint8)
    return box, det


def lf_params(threads):
    return dict(mode=MODE_LF, prior=PRIOR['ch3'], gap=10, lam=0.05, agree=3.0, threads=threads)


# ---- stages -------------------------------------------------------------------------------------------------


def _pct(a):
    a = np.asarray(a, float)
    a = a[np.isfinite(a)]
    if not len(a):
        return 'n/a'
    return 'max %.3g median %.3g p95 %.3g (n %d)' % (a.max(), np.median(a), np.percentile(a, 95), len(a))


def _row_stats(runs, rows, getP, mask):
    E = ev.errors(runs, rows, getP)
    return E, ev.stats(E, rows, mask)


def stage_h3(a, lib):
    runs = ev.load_runs(a.root3)
    rows = ev.rows_of(runs)
    res, tms = {}, {}
    for b in sorted({r['burst'] for r in runs}):
        g4, g2, w, pan, _, _ = load_burst(a.root, b)
        R = Runner(lib, g4, g2, w, pan, dict(mode=MODE_H3, threads=a.threads))
        for i, r in enumerate(runs):
            if r['burst'] != b:
                continue
            P, _, tm, wall = R.run(r['k0'], len(r['frames']), r['truth'][0])
            res[i] = P
            tms[i] = (tm, wall, R.open_times)
        R.close()
        print(b, 'done, KLT %.0f ms, %d tracks' % (R.open_times['klt'], R.open_times['klt_tracks']), flush=True)
    d = []
    for i, r in enumerate(runs):
        ref = np.asarray(r['m'][H3][0], float)
        dd = np.hypot(*(res[i] - ref).T) / r['w'] * 100
        d.append(dd[1:])
        print(
            '%-24s t%d k0 %2d m %2d: |dP| max %.4f %% med %.4f %%, frames > 0.05 %%: %d, first at %s'
            % (
                r['burst'],
                r['target'],
                r['k0'],
                len(r['frames']),
                np.nanmax(dd),
                np.nanmedian(dd[1:]),
                int(np.sum(dd > 0.05)),
                (np.flatnonzero(dd > 0.05)[:1].tolist() or ['-'])[0],
            )
        )
    print('H3 runner vs Python |dP| % width over all frames:', _pct(np.concatenate(d)))
    mask = np.ones(len(rows[0]), bool)
    vis = rows[6]
    Ep, sp = _row_stats(runs, rows, lambda r: np.asarray(r['m'][H3][0], float), mask)
    Er, sr = _row_stats(runs, rows, lambda r: res[runs.index(r)], mask)
    for nm, msk in (('all', mask), ('visible', vis)):
        a1, a2 = ev.stats(Ep, rows, msk), ev.stats(Er, rows, msk)
        print(
            '%-8s rows %d: Python hit1 %.2f hit3 %.2f med %.3f | runner hit1 %.2f hit3 %.2f med %.3f'
            % (nm, int(msk.sum()), a1['hit1'], a1['hit3'], a1['med'], a2['hit1'], a2['hit3'], a2['med'])
        )
    hp1, hr1 = np.nan_to_num(Ep, nan=1e9) < 1, np.nan_to_num(Er, nan=1e9) < 1
    hp3, hr3 = np.nan_to_num(Ep, nan=1e9) < 3, np.nan_to_num(Er, nan=1e9) < 3
    print('rows whose hit@1 differs: %d, hit@3 differs: %d' % (int((hp1 != hr1).sum()), int((hp3 != hr3).sum())))
    with open(os.path.join(a.out, 'res_e_h3.pkl'), 'wb') as f:
        pickle.dump(dict(P=res, times=tms), f)


def _lf_runs(a, lib, which, threads):
    """-> {run index: (P, flags, times, wall)} of the LF pick with the candidate source which ('sm' or 'xf')"""
    runs = ev.load_runs(a.root3)
    with open(os.path.join(a.bdir, 'res_dino.pkl' if which == 'sm' else 'res_xfeat.pkl'), 'rb') as f:
        src = pickle.load(f)
    with open(os.path.join(a.adir, 'res_chain.pkl'), 'rb') as f:
        chain = pickle.load(f)
    params = lf_params(threads)
    if which == 'xf':
        params['tau'] = XF_TAU
    out, opens = {}, {}
    for b in sorted({r['burst'] for r in runs}):
        g4, g2, w, pan, _, _ = load_burst(a.root, b)
        R = Runner(lib, g4, g2, w, pan, params)
        opens[b] = (R.open_times, R.open_ms)
        for i, r in enumerate(runs):
            if r['burst'] != b:
                continue
            key = (r['burst'], r['target'])
            m = len(r['frames'])
            cands, sxy, coast = (sm_cands if which == 'sm' else xf_cands)(src[key], m)
            box, det = chain_of(chain[key], m)
            out[i] = R.run(r['k0'], m, r['truth'][0], cands, sxy, coast, box, det)
        R.close()
    return runs, out, opens


def stage_lf(a, lib):
    rows = None
    with open(os.path.join(a.cdir, 'res_c.pkl'), 'rb') as f:
        resc = pickle.load(f)
    for which in ('sm', 'xf'):
        runs, out, _ = _lf_runs(a, lib, which, a.threads)
        rows = rows or ev.rows_of(runs)
        mask = np.ones(len(rows[0]), bool)
        Er = ev.errors(runs, rows, lambda r: out[runs.index(r)][0])
        tag = 'DINO (SM)' if which == 'sm' else 'XFeat'
        if which == 'sm':
            d = []
            nfr = 0
            for i, r in enumerate(runs):
                ref = np.asarray(resc[(r['burst'], r['target'])][LF], float)
                dd = np.hypot(*(out[i][0] - ref).T) / r['w'] * 100
                d.append(dd[1:])
                nfr += int(np.sum(dd > 0.05))
                print(
                    '%-24s t%d: |dP| max %.4f %% med %.4f %%, frames > 0.05 %%: %d, anchors %d'
                    % (
                        r['burst'],
                        r['target'],
                        np.nanmax(dd),
                        np.nanmedian(dd[1:]),
                        int(np.sum(dd > 0.05)),
                        out[i][2]['anchors'],
                    )
                )
            print('LF runner vs Python |dP| % width:', _pct(np.concatenate(d)), 'frames > 0.05 %%: %d' % nfr)
            Ep = ev.errors(runs, rows, lambda r: np.asarray(resc[(r['burst'], r['target'])][LF], float))
        Eh = ev.errors(runs, rows, lambda r: np.asarray(r['m'][H3][0], float))
        if which == 'xf':
            with open(os.path.join(a.bdir, 'res_xfeat.pkl'), 'rb') as f:
                xr = pickle.load(f)
            Ex = ev.errors(runs, rows, lambda r: np.asarray(xr[(r['burst'], r['target'])][XF], float))
            for nm, msk in (('all', mask), ('visible', rows[6])):
                sx = ev.stats(Ex, rows, msk)
                print('XFeat point alone %-8s: hit1 %.2f hit3 %.2f med %.3f' % (nm, sx['hit1'], sx['hit3'], sx['med']))
        for nm, msk in (('all', mask), ('visible', rows[6])):
            sr, sh = ev.stats(Er, rows, msk), ev.stats(Eh, rows, msk)
            line = '%s %-8s rows %d: runner hit1 %.2f hit3 %.2f med %.3f | H3 hit1 %.2f hit3 %.2f' % (
                tag,
                nm,
                int(msk.sum()),
                sr['hit1'],
                sr['hit3'],
                sr['med'],
                sh['hit1'],
                sh['hit3'],
            )
            if which == 'sm':
                sp = ev.stats(Ep, rows, msk)
                line += ' | Python LF hit1 %.2f hit3 %.2f med %.3f' % (sp['hit1'], sp['hit3'], sp['med'])
            print(line)
        if which == 'sm':
            for t in (1.0, 3.0):
                hp, hr = np.nan_to_num(Ep, nan=1e9) < t, np.nan_to_num(Er, nan=1e9) < t
                print(
                    'rows whose hit@%g differs: %d (runner only %d, Python only %d)'
                    % (t, int((hp != hr).sum()), int((hr & ~hp).sum()), int((hp & ~hr).sum()))
                )
        with open(os.path.join(a.out, 'res_e_lf_%s.pkl' % which), 'wb') as f:
            pickle.dump({(runs[i]['burst'], runs[i]['target']): v[0] for i, v in out.items()}, f)


def decode_timing(a, b, nmax):
    """-> ms per frame of the 1/4 and 1/2 grey decode of the first nmax frames of burst b (CR3 read, JPEG decode at
    1/4 and at 1/2), one thread"""
    import point_eval as pe

    from field import cr3, tjdec

    paths = pe.burst_paths(a.bursts, b)[:nmax]
    t_read = t4 = t2 = 0.0
    for p in paths:
        t0 = time.perf_counter()
        jpg = cr3.read_cr3(p)[1]
        t1 = time.perf_counter()
        tjdec.decode_gray(jpg, None, scale=pe.QUART)
        t2_ = time.perf_counter()
        tjdec.decode_gray(jpg, None, scale=pe.HALF)
        t3 = time.perf_counter()
        t_read += t1 - t0
        t4 += t2_ - t1
        t2 += t3 - t2_
    n = max(1, len(paths))
    return dict(read=t_read / n * 1e3, g4=t4 / n * 1e3, g2=t2 / n * 1e3, n=len(paths))


def stage_timing(a, lib):
    print('load average before: %s' % open('/proc/loadavg').read().strip() if os.path.exists('/proc/loadavg') else '')
    tabs = {}
    for th in (1, a.threads):
        runs, out, opens = _lf_runs(a, lib, 'sm', th)
        per = {}
        for i, r in enumerate(runs):
            P, fl, tm, wall = out[i]
            d = per.setdefault(r['burst'], dict(frames=0, wall=0.0, **{k: 0.0 for k in TIME_KEYS[1:]}))
            d['frames'] += len(r['frames'])
            d['wall'] += wall
            for k in TIME_KEYS[1:]:
                d[k] += tm[k]
        tabs[th] = (per, opens)
        print('\nthreads %d (ms per frame of the target runs; KLT ms per burst frame, at open)' % th)
        print(
            '%-22s %6s %7s %7s %7s %7s %7s %7s %7s'
            % ('burst', 'frames', 'klt', 'carry', 'refine', 'steer', 'bridge', 'total', 'wall')
        )
        tot = dict(frames=0, klt=0.0, nb=0, **{k: 0.0 for k in TIME_KEYS[1:] + ('wall',)})
        for b in sorted(per):
            d = per[b]
            nb = len(np.load(os.path.join(a.root, 'cache', b, 'g4.npy'), mmap_mode='r'))
            kl = opens[b][0]['klt'] / nb
            f = d['frames']
            print(
                '%-22s %6d %7.2f %7.2f %7.2f %7.2f %7.2f %7.2f %7.2f'
                % (
                    b,
                    f,
                    kl,
                    d['carry'] / f,
                    d['refine'] / f,
                    d['steer'] / f,
                    d['bridge'] / f,
                    d['total'] / f,
                    d['wall'] / f,
                )
            )
            tot['frames'] += f
            tot['klt'] += opens[b][0]['klt']
            tot['nb'] += nb
            for k in TIME_KEYS[1:] + ('wall',):
                tot[k] += d[k]
        f = tot['frames']
        print(
            '%-22s %6d %7.2f %7.2f %7.2f %7.2f %7.2f %7.2f %7.2f'
            % (
                'all',
                f,
                tot['klt'] / tot['nb'],
                tot['carry'] / f,
                tot['refine'] / f,
                tot['steer'] / f,
                tot['bridge'] / f,
                tot['total'] / f,
                tot['wall'] / f,
            )
        )
    print('load average after: %s' % open('/proc/loadavg').read().strip() if os.path.exists('/proc/loadavg') else '')
    if a.bursts:
        dt = decode_timing(a, 'soccer-0613', 20)
        print(
            'decode outside the runner (soccer-0613, %d frames, 1 thread): CR3 read %.1f ms, 1/4 grey %.1f ms, '
            '1/2 grey %.1f ms per frame' % (dt['n'], dt['read'], dt['g4'], dt['g2'])
        )
    with open(os.path.join(a.out, 'timing_e.pkl'), 'wb') as f:
        pickle.dump(tabs, f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=['h3', 'lf', 'timing'])
    ap.add_argument('--root', required=True)
    ap.add_argument('--root3', required=True)
    ap.add_argument('--bdir', required=True)
    ap.add_argument('--adir', required=True)
    ap.add_argument('--cdir', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--bursts', default='')
    ap.add_argument('--threads', type=int, default=1)
    a = ap.parse_args()
    lib = load_lib()
    {'h3': stage_h3, 'lf': stage_lf, 'timing': stage_timing}[a.stage](a, lib)


if __name__ == '__main__':
    main()
