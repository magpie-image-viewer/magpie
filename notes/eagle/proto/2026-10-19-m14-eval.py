#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-19). merged14: refit without Green Detail / Burst Octaves, low-ISO box input.
"""merged14 evaluation on the owner's pair picks (HUMAN labels, copies), the cached crops of 2026-10-19-m14-score.py.

Fit sets H, C, P, R (stage A: pairwise ridge logistic, lambda 1 on sd-standardised differences of the burst-centred terms;
stage B: least squares on the R frames with a pair-fit u, se < 1, HUMAN-derived). Held out = leave one scene out (H 6 scenes,
C 9 groups, P ruler / cage / one per field burst, R one per burst): stage A and stage B refit without the scene. V1 and V2
(the validation bursts, owner picks) are never fitted: they are scored with the all-rows fit (a true hold-out).

Agreement: a pair agrees when the frame with the lower u_hat is the one the owner picked; a tie or a missing score is no
verdict. Bootstrap unit: the burst (2000 draws); paired differences on the pairs both arms order.

usage: m14-eval.py --scores shrink.json [--prune prune.json] --picks-dir DIR (H/C/P/R picks.csv) --live DIR (C.csv P.csv V1.csv
       V2.csv) --frames-u frames_u.csv --rate-set rate-2026-10.json --ugeo ugeo.json --park NAME=frames.csv ... --n-csv N.csv
       --what main|lowiso|fold|advisory   --out FILE"""

import argparse
import csv
import importlib.util
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


L = _load('m14lib', os.path.join(HERE, '2026-10-19-m14-lib.py'))
import validate as V  # noqa: E402
import spike_nogdbo as SP  # noqa: E402  (item_map, cross_stack, cross_ci)

from field import merged  # noqa: E402

FIT_SETS = ('H', 'C', 'P', 'R')
EVAL_SETS = FIT_SETS + ('V1', 'V2')
PILOT = None


def scene_of(sname, key):
    global PILOT
    if PILOT is None:
        os.environ.setdefault('REFIT_SCRATCH', os.environ.get('M14_SCRATCH', '.'))
        PILOT = _load('pilot', os.path.join(HERE, '2026-10-18-refit-pilot.py'))
    if sname in ('V1', 'V2'):
        return 'V-' + key.split('/')[0]
    return PILOT.scene_of(sname, key)[0]


# ---------------------------------------------------------------------------------------------------------------------
# data
# ---------------------------------------------------------------------------------------------------------------------
class Data:
    def __init__(self, a):
        self.cache = json.load(open(a.scores))
        self.prune = json.load(open(a.prune)) if a.prune and os.path.isfile(a.prune) else {}
        paths = {s: os.path.join(a.picks_dir, s, 'picks.csv') for s in ('H', 'R')}
        paths.update({s: os.path.join(a.live, f'{s}.csv') for s in ('C', 'P', 'V1', 'V2')})
        self.recs = []
        for sname in EVAL_SETS:
            for (key, crop), g in V.read_picks(paths[sname], sname).items():
                ck = f'{sname}|{key}|{crop}'
                e = self.cache.get(ck)
                if not e:
                    continue
                idx = {n: i for i, n in enumerate(e['names'])}
                for a_, b_, pick, kind in g['rows'].values():
                    if pick == 'T':
                        continue
                    self.recs.append(
                        dict(
                            set=sname,
                            ck=ck,
                            a=idx[a_],
                            b=idx[b_],
                            y=1 if pick == 'L' else 0,
                            iso=e['iso'] if e['iso'] is not None else -1,
                            scene=scene_of(sname, key),
                            kind=kind,
                        )
                    )
        tdp = os.path.join(os.path.dirname(a.scores), 'td.json')
        self.n_td = 0
        if os.path.isfile(tdp):  # the Empty Target reading of every crop (lite run): merged into the frames' raw dicts
            td = json.load(open(tdp))
            for ck, e in self.cache.items():
                t = td.get(ck)
                if not t or t['names'] != e['names']:
                    continue
                for fm, ft in zip(e['frames'], t['frames']):
                    if fm.get('raw') is not None and ft.get('raw'):
                        fm['raw']['td'] = ft['raw'].get('td')
                        self.n_td += fm['raw']['td'] is not None
        self.scene_ck = {ck: scene_of(ck.split('|')[0], ck.split('|')[1]) for ck in self.cache}
        self.fu = {}
        for r in csv.DictReader(open(a.frames_u)):
            self.fu[(int(r['item']), r['frame'])] = (float(r['u_log2']), float(r['se_log2']))
        self.item_of = SP.item_map(self.cache, a.rate_set)
        self.ugeo = json.load(open(a.ugeo)) if a.ugeo else {}

    def frames(self, ck, src):
        """the cached frames of a burst for an input source: 'shrink' / 'jpg' (the main cache) or 'prune' (the lite cache, with
        the lum / xs / burst readings of the main cache; the main cache where the burst has no prune entry)"""
        e = self.cache[ck]['frames']
        if src != 'prune' or ck not in self.prune:
            return e
        p = self.prune[ck]['frames']
        out = []
        for fm, fp in zip(e, p):
            f = dict(fm)
            f['raw'] = fp.get('raw')
            f['tg_state'] = fp.get('tg_state')
            out.append(f)
        return out


# ---------------------------------------------------------------------------------------------------------------------
# extra single-frame readings (named terms beyond merged.PHI)
# ---------------------------------------------------------------------------------------------------------------------
def extra_of(k, fr):
    r2p, z2, r2 = L.lum_of(fr)
    xb = L.xs_bands(fr)
    out = dict(z2=z2, r2p=r2p, r2=r2)
    if xb:
        (sc, nc), (sm, nm), (sf, nf) = xb['coarse'], xb['mid'], xb['fine']
        out['xsf'] = math.log10(max(sf / max(nf, 1e-9), 0.3))  # fine-band detection z of the cross spectrum, floored
        out['xsm'] = math.log10(max(sm / max(nm, 1e-9), 0.3))
        out['xsc'] = math.log10(max(sc / max(nc, 1e-9), 0.3))
    else:
        out.update(xsf=math.nan, xsm=math.nan, xsc=math.nan)
    out.update(td_terms(fr))
    fc = cutoff_f(fr)
    out['lcut'] = (
        math.log2(fc) if math.isfinite(fc) and fc > 0 else math.nan
    )  # the cross-spectrum cutoff (item 1b side detector)
    out.update(FOLD_EXTRA(k, fr, out) if FOLD_EXTRA else {})
    return out


def td_z(fr):
    """(z_coarse, z_mid, z_fine) of the Empty Target reading of a frame: band sum S over its noise-only SD kappa sigma^2
    sqrt(nb) / N, sigma^2 = a m + b from the frame's noise line (a, b_g) (field/emptytarget.py decide). None when missing"""
    from field import emptytarget

    raw = fr.get('raw') or {}
    td = emptytarget.unpack(raw.get('td') or '')
    nl = fr.get('noise')
    if td is None or not nl or nl[0] is None:
        return None
    a_, b_ = float(nl[0]), float(nl[1])
    s2 = a_ * max(td['m'], 0.0) + b_
    out = []
    for S_, nb in zip(td['S'], td['nb']):
        sd = td['kappa'] * s2 * math.sqrt(max(nb, 1)) / td['N']
        out.append(S_ / sd if sd > 0 and math.isfinite(S_) else math.nan)
    return out


def td_terms(fr):
    """Detail SNR terms from the Empty Target reading: tdX = log10(max(z_X, 0.3)) for the coarse, mid and fine bands, and
    tdr = tdf - tdc (the fine-over-coarse detection ratio)"""
    z = td_z(fr)
    if z is None:
        return dict(tdc=math.nan, tdm=math.nan, tdf=math.nan, tdr=math.nan)
    c, m, f = (math.log10(max(x, 0.3)) if math.isfinite(x) else math.nan for x in z)
    return dict(tdc=c, tdm=m, tdf=f, tdr=f - c)


FOLD_EXTRA = None  # set by the fold study: fn(k, fr, readings) -> dict of folded readings


# ---------------------------------------------------------------------------------------------------------------------
# arms
# ---------------------------------------------------------------------------------------------------------------------
def src_rule(cut, variant):
    """box-input source of a burst: `variant` below ISO `cut`, the shipped shrink above"""
    return lambda iso: variant if (iso is not None and iso >= 0 and iso < cut) else 'shrink'


class Arm:
    """a model arm: term names, input-source rule; its bursts are built once"""

    def __init__(self, D, names, rule=None):
        self.D, self.names = D, list(names)
        self.rule = rule or (lambda iso: 'shrink')
        self.B = {}
        for ck, e in D.cache.items():
            src = self.rule(e['iso'])
            fr = D.frames(ck, 'prune' if src == 'prune' else 'shrink')
            self.B[ck] = L.Burst(fr, self.names, 'jpg' if src == 'jpg' else 'raw', extra_of)

    def pair_X(self, recs):
        """difference rows (a - b) of the centred terms for recs whose two frames are scored; -> X, y, mask"""
        X, y, m = [], [], np.zeros(len(recs), bool)
        for i, r in enumerate(recs):
            B = self.B[r['ck']]
            pos = {k: j for j, k in enumerate(B.idx)}
            if r['a'] in pos and r['b'] in pos:
                X.append(B.D[pos[r['a']]] - B.D[pos[r['b']]])
                y.append(r['y'])
                m[i] = True
        return np.array(X).reshape(-1, len(self.names)), np.array(y, float), m

    def stage_b_rows(self, w, cks):
        rows = []
        for ck in cks:
            if not ck.startswith('R|'):
                continue
            it = self.D.item_of.get(ck)
            B = self.B[ck]
            if it is None or not B.n:
                continue
            _uh, C = B.uhat(w, np.zeros(5))
            med = np.median(B.Z, axis=0)
            for j, k in enumerate(B.idx):
                n = self.D.cache[ck]['names'][k]
                if (it, n) in self.D.fu and self.D.fu[(it, n)][1] < 1.0:
                    rows.append((ck, np.array([1.0, B.L[j], C[j], med[1], med[2]]), self.D.fu[(it, n)][0]))
        return rows

    def fit(self, recs_fit, cks_fit, lam=None):
        X, y, m = self.pair_X(recs_fit)
        lam = float(os.environ.get('M14_LAM', '1')) if lam is None else lam
        mode = os.environ.get(
            'M14_WEIGHT', 'pair'
        )  # pair: every pair 1; burst: every burst 1; sqrt: 1 / sqrt(pairs of the burst)
        sw = None
        if mode != 'pair':
            cks = np.array([r['ck'] for r, k in zip(recs_fit, m) if k])
            u, inv, cnt = np.unique(cks, return_inverse=True, return_counts=True)
            sw = 1.0 / cnt[inv] if mode == 'burst' else 1.0 / np.sqrt(cnt[inv])
        w = L.fit_stage_a(X, y, lam, sw)
        rows = self.stage_b_rows(w, cks_fit)
        return w, L.fit_stage_b(rows), rows

    def uhat_all(self, w, b, cks=None):
        out = {}
        for ck in cks if cks is not None else self.B:
            B = self.B[ck]
            u = [None] * len(self.D.cache[ck]['frames'])
            if B.n:
                uh, _ = B.uhat(w, b)
                for j, k in enumerate(B.idx):
                    u[k] = float(uh[j])
            out[ck] = u
        return out

    def scores_all(self, w, b, cks=None):
        """S per frame (the shown score) and u_abs, e"""
        out = {}
        for ck in cks if cks is not None else self.B:
            B = self.B[ck]
            s = [None] * len(self.D.cache[ck]['frames'])
            if B.n:
                _uh, _ua, e, S, _lv, _c = B.levels(w, b)
                for j, k in enumerate(B.idx):
                    s[k] = (float(S[j]), float(e[j]))
            out[ck] = s
        return out

    def loso(self, lam=None):
        """held-out u_hat and S of every burst: fit sets leave one scene out; V bursts from the all-rows fit"""
        D = self.D
        fit_recs = [r for r in D.recs if r['set'] in FIT_SETS]
        fit_cks = [ck for ck in D.cache if ck.split('|')[0] in FIT_SETS]
        U, S, W = {}, {}, {}
        scenes = sorted({D.scene_ck[ck] for ck in fit_cks})
        for s in scenes:
            tr = [r for r in fit_recs if r['scene'] != s]
            w, b, _rows = self.fit(tr, [ck for ck in fit_cks if D.scene_ck[ck] != s], lam)
            cks = [ck for ck in fit_cks if D.scene_ck[ck] == s]
            U.update(self.uhat_all(w, b, cks))
            S.update(self.scores_all(w, b, cks))
            W[s] = (w, b)
        w, b, rows = self.fit(fit_recs, fit_cks, lam)
        rest = [ck for ck in D.cache if ck not in U]
        U.update(self.uhat_all(w, b, rest))
        S.update(self.scores_all(w, b, rest))
        return U, S, (w, b, rows), W


def verdicts(recs, U, lower_better=True):
    v = np.full(len(recs), np.nan)
    for i, r in enumerate(recs):
        ua, ub = U[r['ck']][r['a']], U[r['ck']][r['b']]
        if ua is None or ub is None or ua == ub:
            continue
        a_sharper = ua < ub if lower_better else ua > ub
        v[i] = float(a_sharper == bool(r['y']))
    return v


GROUPS = (
    ('all fit sets', lambda r: r['set'] in FIT_SETS),
    ('H', lambda r: r['set'] == 'H'),
    ('C', lambda r: r['set'] == 'C'),
    ('P', lambda r: r['set'] == 'P'),
    ('R', lambda r: r['set'] == 'R'),
    ('V (held out)', lambda r: r['set'] in ('V1', 'V2')),
    ('ISO < 1600', lambda r: 0 <= r['iso'] < 1600 and r['set'] in FIT_SETS),
    ('ISO 1600-3200', lambda r: 1600 <= r['iso'] <= 3200 and r['set'] in FIT_SETS),
    ('ISO 3201-6399', lambda r: 3200 < r['iso'] < 6400 and r['set'] in FIT_SETS),
    ('ISO 1600-5000 band', lambda r: 1600 <= r['iso'] < 6400 and r['set'] in FIT_SETS),
    ('ISO >= 6400', lambda r: r['iso'] >= 6400 and r['set'] in FIT_SETS),
    ('V ISO < 1600', lambda r: 0 <= r['iso'] < 1600 and r['set'] in ('V1', 'V2')),
    ('V ISO 1600-5000', lambda r: 1600 <= r['iso'] < 6400 and r['set'] in ('V1', 'V2')),
    ('V ISO >= 6400', lambda r: r['iso'] >= 6400 and r['set'] in ('V1', 'V2')),
    ('C ISO < 1600', lambda r: 0 <= r['iso'] < 1600 and r['set'] == 'C'),
    ('P ISO < 1600', lambda r: 0 <= r['iso'] < 1600 and r['set'] == 'P'),
    ('R ISO < 1600', lambda r: 0 <= r['iso'] < 1600 and r['set'] == 'R'),
)


def table(D, arms, ref, say, groups=GROUPS, draws=2000):
    """agreement per group for each arm (dict name -> verdict vector), and the paired difference against ref"""
    units = np.array([r['ck'] for r in D.recs])
    say('| group | ' + ' | '.join(arms) + ' | ' + ' | '.join(f'{k} - {ref}' for k in arms if k != ref) + ' |')
    say('|---' * (2 * len(arms)) + '|')
    for g, f in groups:
        m = np.array([f(r) for r in D.recs])
        if not m.any():
            continue
        cells = [L.fmt(L.boot(units[m], arms[k][m], draws=draws)) for k in arms]
        diffs = [L.fmt(L.boot(units[m], arms[k][m], arms[ref][m], draws=draws), True) for k in arms if k != ref]
        say(f'| {g} | ' + ' | '.join(cells) + ' | ' + ' | '.join(diffs) + ' |')


def cross(D, S_by_arm, say, ref, draws=2000):
    """cross-stack agreement with u_geo (HUMAN-derived) on the score S, stack bootstrap (spike_nogdbo.cross_stack)"""
    S = {k: {ck: [None if x is None else x[0] for x in v] for ck, v in s.items()} for k, s in S_by_arm.items()}
    for lab, lo, hi in (('all ISO', 0, 10**9), ('ISO <= 3200', 0, 3201), ('ISO > 3200', 3201, 10**9)):
        r = SP.cross_stack(D.cache, D.ugeo, S, lo, hi)
        if r is None:
            say(f'- cross-stack {lab}: fewer than two stacks')
            continue
        res, si, sj, ns, nf = r
        parts = []
        for k in res:
            c = SP.cross_ci(res[k], si, sj, ns, draws=draws)
            parts.append(f'{k} {100 * c[0]:.1f} [{100 * c[1]:.1f}, {100 * c[2]:.1f}]')
        for k in res:
            if k == ref:
                continue
            c = SP.cross_ci(res[k], si, sj, ns, ref=res[ref], draws=draws)
            parts.append(f'{k} - {ref} {100 * c[0]:+.1f} [{100 * c[1]:+.1f}, {100 * c[2]:+.1f}]')
        say(f'- cross-stack {lab} ({ns} stacks, {nf} frames, {len(si)} pairs): ' + '; '.join(parts))


# ---------------------------------------------------------------------------------------------------------------------
# park tables: level shares and the near-miss grades
# ---------------------------------------------------------------------------------------------------------------------
def park_bursts(path):
    import pandas as pd

    from field import rawgate

    f = pd.read_csv(path, low_memory=False)
    ok = np.isfinite(f['mg_uhat'].to_numpy(float))
    bk = rawgate.burst_keys(f)
    rp = f.to_dict('records')
    out = []
    for b in np.unique(bk[ok]):
        idx = list(np.flatnonzero((bk == b) & ok))
        frames = []
        for i in idx:
            d = rawgate.merged_inputs(rp[i])[0]
            td = rp[i].get('raw_td')
            d['td'] = td if isinstance(td, str) and td else None
            nl = (rp[i].get('raw_a_used'), rp[i].get('raw_bg'))
            nl = nl if all(isinstance(x, float) and math.isfinite(x) for x in nl) else None
            frames.append(dict(raw=d, gd_z=d.get('gd_z'), bl_rel=d.get('bl_rel'), tg_state='', noise=nl))
        out.append(([rp[i] for i in idx], frames))
    return out


def shares(bursts, names, w, b, extra=extra_of):
    cnt = {'all': np.zeros(4), 'lt1600': np.zeros(4), '1600-5000': np.zeros(4), 'ge6400': np.zeros(4)}
    es = {}
    for rows, frames in bursts:
        B = L.Burst(frames, names, 'raw', extra)
        if not B.n:
            continue
        _uh, _ua, e, _S, lv, _c = B.levels(w, b)
        for j, k in enumerate(B.idx):
            iso = float(rows[k]['iso'])
            band = 'lt1600' if iso < 1600 else '1600-5000' if iso < 6400 else 'ge6400'
            for t in ('all', band):
                cnt[t][int(lv[j])] += 1
            es[(str(rows[k]['dir']), str(rows[k]['file']))] = float(e[j])
    return cnt, es


def auc(pos, neg):
    pos, neg = np.asarray(pos), np.asarray(neg)
    if not len(pos) or not len(neg):
        return math.nan
    return float(
        ((pos[:, None] > neg[None, :]).sum() + 0.5 * (pos[:, None] == neg[None, :]).sum()) / (len(pos) * len(neg))
    )


# ---------------------------------------------------------------------------------------------------------------------
# studies
# ---------------------------------------------------------------------------------------------------------------------
T8 = ('z_fa_p', 'z_fa_tile75', 'z_x_E', 'Lx_z_fa_p', 'Lx_z_fa_tile75', 'Lx_z_x_E', 'les', 'Lx_les')
TERM_SETS = {
    'T8': T8,
    'T8+z2': T8 + ('z2', 'Lx_z2'),
    'T8+xs': T8 + ('xsf', 'Lx_xsf', 'xsm', 'Lx_xsm'),
    'T8+z2+xs': T8 + ('z2', 'Lx_z2', 'xsf', 'Lx_xsf', 'xsm', 'Lx_xsm'),
    'T5': ('z_fa_p', 'z_fa_tile75', 'z_x_E', 'Lx_z_x_E', 'les'),
    'T8+td': T8 + ('tdf', 'Lx_tdf', 'tdm', 'Lx_tdm'),
    'T8+td3': T8 + ('tdf', 'Lx_tdf', 'tdm', 'Lx_tdm', 'tdc', 'Lx_tdc'),
    'T8+td+z2': T8 + ('tdf', 'Lx_tdf', 'tdm', 'Lx_tdm', 'z2', 'Lx_z2'),
    'T8+td+cut': T8 + ('tdf', 'Lx_tdf', 'tdm', 'Lx_tdm', 'lcut', 'Lx_lcut'),
}


def spearman(a, b):
    ra, rb = np.argsort(np.argsort(a)), np.argsort(np.argsort(b))
    return float(np.corrcoef(ra, rb)[0, 1])


def stage_b_report(arm, w, b, rows, say):
    k, s = L.k_of(rows, b)
    bk = np.array([r[0] for r in rows])
    X, u = np.array([r[1] for r in rows]), np.array([r[2] for r in rows])
    uh = np.zeros(len(u))
    for g in np.unique(bk):
        tr = bk != g
        uh[~tr] = X[~tr] @ np.linalg.lstsq(X[tr], u[tr], rcond=None)[0]
    say(
        f'  stage B: rows {len(rows)}, bursts {len(set(bk))}; b0 {b[0]:+.4f} b_Ln {b[1]:+.4f} b_C {b[2]:+.4f} b_zt {b[3]:+.4f} '
        f'b_zx {b[4]:+.4f}; in-sample s {s:.4f} (k {k:.4f}); LOBO rms {np.sqrt(np.mean((uh - u) ** 2)):.4f}, Spearman {spearman(uh, u):.3f}'
    )


def main_study(D, a, say):
    say(f'pairs: {len(D.recs)}; per set ' + str({s: sum(r["set"] == s for r in D.recs) for s in EVAL_SETS}))
    say(f'R bursts mapped to a rate-2026-10 item: {len(D.item_of)} of {sum(ck.startswith("R|") for ck in D.cache)}')
    dmax, mism = L.check_runtime([e['frames'] for e in D.cache.values()])
    say(
        f'runtime check (shipped weights, merged.burst_explain): max |d u_hat or S| {dmax:.2e}, level mismatches {mism}'
    )
    A = Arm(D, L.SHIP_NAMES)
    wB = L.SHIP_W.copy()
    for n in ('xrel', 'bl', 'Lx_bl'):
        wB[L.SHIP_NAMES.index(n)] = 0.0
    U = {'A': A.uhat_all(L.SHIP_W, L.SHIP_B), 'B': A.uhat_all(wB, L.SHIP_B)}
    S = {'A': A.scores_all(L.SHIP_W, L.SHIP_B), 'B': A.scores_all(wB, L.SHIP_B)}
    U['A_ho'], S['A_ho'], (wA11, bA11, rowsA11), _ = A.loso()
    fits = {}
    sel = os.environ.get('M14_SETS')
    for name, ts in TERM_SETS.items():
        if sel and name not in sel.split(','):
            continue
        arm = Arm(D, ts)
        U[name], S[name], fits[name], _ = arm.loso()
        fits[name] = fits[name] + (arm,)
    vv = {k: verdicts(D.recs, u) for k, u in U.items()}
    say(
        '\n### In-burst pair agreement % (u_hat order), burst bootstrap 95 % CI (pairs / bursts); A, B in-sample, others held out'
    )
    table(D, vv, 'B', say)
    say('\n### The same, paired against the held-out 11-term refit A_ho')
    table(D, {k: vv[k] for k in vv if k != 'B'}, 'A_ho', say, groups=GROUPS[:11])
    say('\n### Cross-stack against u_geo (score S; A, B in-sample, others held out)')
    cross(D, {k: S[k] for k in S}, say, 'B')
    say('\n### All-rows fits (raw units)')
    say(f'- 11-term refit check: ' + ', '.join(f'{n} {x:+.4f}' for n, x in zip(L.SHIP_NAMES, wA11)))
    stage_b_report(A, wA11, bA11, rowsA11, say)
    for name, (w, b, rows, arm) in fits.items():
        say(f'- {name}: ' + ', '.join(f'{n} {x:+.4f}' for n, x in zip(arm.names, w)))
        stage_b_report(arm, w, b, rows, say)
    json.dump(
        {k: dict(names=list(v[3].names), w=list(map(float, v[0])), b=list(map(float, v[1]))) for k, v in fits.items()},
        open(a.out + '.fits.json', 'w'),
        indent=1,
    )
    # levels and the near-miss grades on the park AF-box tables (T8 only: the tables have no lum / xs readings)
    if a.park:
        bursts = []
        for spec in a.park:
            bursts += park_bursts(spec.split('=', 1)[1])
        say(f'\n### Level shares on the park AF-box tables ({len(bursts)} bursts), sharp / likely / soft / very soft %')
        res = {}
        arms_lv = {'A shipped': (L.SHIP_NAMES, L.SHIP_W, L.SHIP_B), 'B zeroed': (L.SHIP_NAMES, wB, L.SHIP_B)}
        for k, v in fits.items():
            arms_lv[k] = (list(v[3].names), v[0], v[1])
        for lab, (names, w, b) in arms_lv.items():
            cnt, es = shares(bursts, names, w, b)
            res[lab] = es
            for band, c in cnt.items():
                say(f'- {lab}, {band}: n {int(c.sum())}: ' + ' / '.join(f'{100 * x / max(c.sum(), 1):.1f}' for x in c))
        if a.n_csv:
            rows = list(csv.DictReader(open(a.n_csv)))
            say('\n### Near-miss grades (HUMAN), AUC sharp vs the rest of -e (AF-box proxy)')
            for lab, es in res.items():
                pos, neg = [], []
                for r in rows:
                    key = (os.path.basename(os.path.dirname(r['path'])), os.path.basename(r['path']))
                    if key in es:
                        (pos if r['grade'] == 'sharp' else neg).append(-es[key])
                say(f'- {lab}: AUC {auc(pos, neg):.3f} ({len(pos)} sharp, {len(neg)} other)')
    return D, U, S, fits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scores', required=True)
    ap.add_argument('--prune')
    ap.add_argument('--picks-dir', required=True)
    ap.add_argument('--live', required=True)
    ap.add_argument('--frames-u', required=True)
    ap.add_argument('--rate-set', required=True)
    ap.add_argument('--ugeo')
    ap.add_argument('--park', action='append', default=[])
    ap.add_argument('--n-csv')
    ap.add_argument('--what', default='main')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    lines = []

    def say(*x):
        t = ' '.join(str(y) for y in x)
        print(t, flush=True)
        lines.append(t)

    D = Data(a)
    if a.what == 'main':
        main_study(D, a, say)
    else:
        globals()[a.what + '_study'](D, a, say)
    with open(a.out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')


# ---------------------------------------------------------------------------------------------------------------------
# item 1b: fold the U of lum_r2post with a single-frame side detector
# ---------------------------------------------------------------------------------------------------------------------
R_FLOOR = (
    -3.0
)  # log10 ratio below every near-focus r2post seen (sharp outline tiles -1.45..-1.65, defocused near branch -2.5)
R_TURN = -2.5  # the bottom of the U (synthetic minimum near d 8 px, KNOWLEDGE 5am): the reflection point


def cutoff_f(fr, zmin=2.0):
    """the highest frequency (cycles per sensor px) up to which the radial G1 x G2 cross spectrum stays significant: the
    centre of the last bin of the first run of bins with z >= zmin, counted from bin 1. A defocus disc of diameter d has
    its first MTF zero at 1.22 / d; with noise the measured cutoff sits below that zero, so 1.22 / f_cut is an upper
    estimate of d. NaN when missing"""
    p = L.xs_profile(fr)
    if p is None:
        return math.nan
    z = p[0]
    k = 1
    while k < len(z) and z[k] >= zmin:
        k += 1
    return (k - 0.5) * 0.25 / len(z) if k > 1 else 0.0125 / 2


def side_far(rule, fr, rd):
    """True when the frame is judged past the fine band's first disc zero (the rising branch of the U)"""
    xE = (fr.get('raw') or {}).get('x_E')
    if rule == 'z2':
        return math.isfinite(rd['z2']) and rd['z2'] < math.log10(3.0)
    if rule.startswith('xE'):
        t = float(rule[2:])
        return xE is not None and xE < t
    if rule == 'cut':
        f = cutoff_f(fr)
        return math.isfinite(f) and f < 0.15
    if rule == 'cut+z2':
        return side_far('cut', fr, rd) or side_far('z2', fr, rd)
    raise ValueError(rule)


def make_fold(rule, how):
    def fold(k, fr, rd):
        r = rd['r2p']
        if not math.isfinite(r):
            return dict(r2f=math.nan)
        if side_far(rule, fr, rd):
            r = R_FLOOR if how == 'gate' else min(2 * R_TURN - r, R_TURN)
        return dict(r2f=r)

    return fold


FOLDS = [
    ('z2', 'gate'),
    ('xE-1', 'gate'),
    ('xE-0.5', 'gate'),
    ('xE-1.5', 'gate'),
    ('cut', 'gate'),
    ('cut+z2', 'gate'),
    ('cut', 'reflect'),
    ('xE-1', 'reflect'),
]


def fold_study(D, a, say):
    global FOLD_EXTRA
    # 1. monotonicity on the stacks against u_geo (HUMAN-derived)
    say(
        '### Monotonicity on the through-focus stacks (u_geo, HUMAN-derived): per-stack Spearman of the reading with u_geo'
    )
    say(
        '(rho of minus the reading with u_geo: a monotone reading has rho near +1; the U shows as rho near 0 or negative on the far half)'
    )
    readers = {
        'r2post': lambda fr, rd: rd['r2p'],
        'r2 raw': lambda fr, rd: rd['r2'],
        'z2': lambda fr, rd: rd['z2'],
        'x_E': lambda fr, rd: (fr.get('raw') or {}).get('x_E'),
        'log cutoff f': lambda fr, rd: math.log(cutoff_f(fr)) if math.isfinite(cutoff_f(fr)) else math.nan,
    }
    for rule, how in FOLDS:
        f = make_fold(rule, how)
        readers[f'r2post fold {rule} {how}'] = lambda fr, rd, f=f: f(0, fr, rd)['r2f']
    stats = {k: [] for k in readers}
    far_stats = {k: [] for k in readers}
    for ck, g in D.ugeo.items():
        e = D.cache.get(ck)
        if not e or g['n_pairs'] < 20:
            continue
        rows = []
        for k, n in enumerate(e['names']):
            fr = e['frames'][k]
            if n not in g['u'] or fr.get('raw') is None:
                continue
            r2p, z2, r2 = L.lum_of(fr)
            rd = dict(r2p=r2p, z2=z2, r2=r2)
            rows.append((g['u'][n], {kk: fn(fr, rd) for kk, fn in readers.items()}))
        if len(rows) < 6:
            continue
        u = np.array([r[0] for r in rows])
        far = u >= np.median(u)
        for kk in readers:
            x = np.array([np.nan if r[1][kk] is None else r[1][kk] for r in rows], float)
            m = np.isfinite(x)
            if m.sum() >= 6 and np.ptp(x[m]) > 0:
                stats[kk].append(spearman(-x[m], u[m]))
            mf = m & far
            if mf.sum() >= 4 and np.ptp(x[mf]) > 0:
                far_stats[kk].append(spearman(-x[mf], u[mf]))
    say(
        '| reading | stacks | median rho (all frames) | stacks with rho > 0.5 | median rho, far half (u above the stack median) | far-half stacks with rho < 0 (U) |'
    )
    say('|---|---|---|---|---|---|')
    for kk in readers:
        s, fs = np.array(stats[kk]), np.array(far_stats[kk])
        if not len(s):
            continue
        say(
            f'| {kk} | {len(s)} | {np.median(s):+.2f} | {int((s > 0.5).sum())} | {np.median(fs) if len(fs) else float("nan"):+.2f} | {int((fs < 0).sum())} of {len(fs)} |'
        )
    # 2. add-on to the T8 base, leave one scene out
    say(
        f'\n### Add-on to the merged14 base ({os.environ.get("M14_TERMS", "T8")}), held out (leave one scene out), in-burst agreement'
    )
    bn = os.environ.get('M14_TERMS', 'T8')
    names = TERM_SETS[bn]
    base = Arm(D, names)
    r = base.loso()
    U, Sx = {bn: r[0]}, {bn: r[1]}
    FOLD_EXTRA = None
    arm = Arm(D, names + ('r2p', 'Lx_r2p'))
    U['+r2post'], Sx['+r2post'] = arm.loso()[:2]
    for rule, how in FOLDS:
        FOLD_EXTRA = make_fold(rule, how)
        arm = Arm(D, names + ('r2f', 'Lx_r2f'))
        lab = f'+fold {rule} {how}'
        U[lab], Sx[lab] = arm.loso()[:2]
    FOLD_EXTRA = None
    vv = {k: verdicts(D.recs, u) for k, u in U.items()}
    table(D, vv, bn, say, groups=GROUPS[:11])
    say('')
    cross(D, Sx, say, bn)


# ---------------------------------------------------------------------------------------------------------------------
# item 3: the box input below a cut (shrink = shipped, prune = crxfast pruned decode, jpg = embedded JPEG box, J5 pure)
# ---------------------------------------------------------------------------------------------------------------------
def j5_uhat(D, cut):
    """in-burst order of the JPEG-only J5 (shipped weights) for bursts below the cut: u = -J5 logit; None elsewhere"""
    out = {}
    for ck, e in D.cache.items():
        u = [None] * len(e['frames'])
        if e['iso'] is not None and 0 <= e['iso'] < cut:
            for k, fr in enumerate(e['frames']):
                j = fr.get('jpg') or {}
                if fr.get('raw') is None or fr.get('tg_state') or j.get('fa_p') is None:
                    continue
                u[k] = -merged._j5(dict(fa_p=j.get('fa_p'), fa_tile75=j.get('fa_tile75')))['logit']
        out[ck] = u
    return out


def lowiso_study(D, a, say):
    names = TERM_SETS[os.environ.get('M14_TERMS', 'T8')]
    say(f'term set {names}; prune cache bursts: {len(D.prune)}')
    U, Sx = {}, {}
    U['shrink'], Sx['shrink'] = Arm(D, names).loso()[:2]
    for cut in (1600, 3200):
        for var in ('prune', 'jpg'):
            lab = f'{var}<{cut}'
            U[lab], Sx[lab] = Arm(D, names, src_rule(cut, var)).loso()[:2]
        ju = j5_uhat(D, cut)
        U[f'J5<{cut}'] = {ck: (ju[ck] if any(x is not None for x in ju[ck]) else U['shrink'][ck]) for ck in ju}
    vv = {k: verdicts(D.recs, u) for k, u in U.items()}
    groups = (
        ('ISO < 1600, fit sets', lambda r: 0 <= r['iso'] < 1600 and r['set'] in FIT_SETS),
        ('ISO < 1600, fit sets + V', lambda r: 0 <= r['iso'] < 1600),
        ('ISO 1600-3200, fit sets', lambda r: 1600 <= r['iso'] <= 3200 and r['set'] in FIT_SETS),
        ('ISO 1600-3200, fit sets + V', lambda r: 1600 <= r['iso'] <= 3200),
        ('ISO < 1600 C', lambda r: 0 <= r['iso'] < 1600 and r['set'] == 'C'),
        ('ISO < 1600 P', lambda r: 0 <= r['iso'] < 1600 and r['set'] == 'P'),
        ('ISO < 1600 R', lambda r: 0 <= r['iso'] < 1600 and r['set'] == 'R'),
        ('ISO < 1600 V', lambda r: 0 <= r['iso'] < 1600 and r['set'] in ('V1', 'V2')),
        ('ISO 1600-3200 C', lambda r: 1600 <= r['iso'] <= 3200 and r['set'] == 'C'),
        ('ISO 1600-3200 P+R', lambda r: 1600 <= r['iso'] <= 3200 and r['set'] in ('P', 'R')),
        ('ISO 1600-3200 V', lambda r: 1600 <= r['iso'] <= 3200 and r['set'] in ('V1', 'V2')),
        ('all fit sets', lambda r: r['set'] in FIT_SETS),
        ('ISO >= 6400 (control)', lambda r: r['iso'] >= 6400 and r['set'] in FIT_SETS),
    )
    say('\n### In-burst agreement, held out; paired against the shipped input (shrink) on the same pairs')
    table(D, vv, 'shrink', say, groups=groups)
    say('')
    cross(D, {k: Sx[k] for k in Sx}, say, 'shrink')


# ---------------------------------------------------------------------------------------------------------------------
# the card's low-ISO sweeps against the geometric u (AGENT-derived geometry, c0 anchored by the owner's window picks)
# ---------------------------------------------------------------------------------------------------------------------
def sweeps_study(D, a, say):
    global FOLD_EXTRA
    S = os.environ.get('M14_SCRATCH_DIR', os.path.dirname(a.scores))
    sw = {f'S|{s["key"]}|{s["crop"]}': s for s in json.load(open(os.path.join(S, 'sweeps.json')))['sweeps']}
    sh = json.load(open(os.path.join(S, 'sweeps_shrink.json')))
    pr = (
        json.load(open(os.path.join(S, 'sweeps_prune.json')))
        if os.path.isfile(os.path.join(S, 'sweeps_prune.json'))
        else {}
    )
    names = TERM_SETS[os.environ.get('M14_TERMS', 'T8')]
    fit_recs = [r for r in D.recs if r['set'] in FIT_SETS]
    fit_cks = [ck for ck in D.cache if ck.split('|')[0] in FIT_SETS]
    variants = {'shrink': None, 'prune': 'prune', 'jpg': 'jpg'}
    W = {}
    for v, src in variants.items():
        arm = Arm(D, names, src_rule(10**9, src) if src else None)  # the variant on every fit burst below ISO 1e9
        if src == 'prune':
            arm = Arm(D, names, src_rule(3201, 'prune'))  # prune readings exist only for bursts at ISO <= 3200
        W[v] = arm.fit(fit_recs, fit_cks)[:2]
    say(
        f'term set {names}; sweeps scored: {len(sh)} (prune: {len(pr)}); all-rows fits per input (the C windows of these sweeps are in the fit rows)'
    )
    rows = []
    for ck, e in sh.items():
        s = sw.get(ck)
        if s is None:
            continue
        u = np.array([np.nan if x is None else x for x in s['u_geo']], float)
        Dpx = np.array([np.nan if x is None else x for x in s['D']], float)
        rec = dict(ck=ck, iso=e['iso'], conf=s['conf'], n=len(u))
        for v, src in variants.items():
            frames = e['frames']
            if v == 'prune':
                if ck not in pr:
                    continue
                frames = [
                    dict(fm, raw=fp.get('raw'), tg_state=fp.get('tg_state'))
                    for fm, fp in zip(e['frames'], pr[ck]['frames'])
                ]
            B = L.Burst(frames, names, 'jpg' if v == 'jpg' else 'raw', extra_of)
            if B.n < 6:
                continue
            uh, ua, ee, Ssc, lv, _c = B.levels(*W[v])
            ug = u[B.idx]
            m = np.isfinite(ug)
            rec[v] = spearman(uh[m], ug[m])
            rec[v + '_far'] = (
                spearman(uh[m & (Dpx[B.idx] > 8)], ug[m & (Dpx[B.idx] > 8)])
                if (m & (Dpx[B.idx] > 8)).sum() >= 5
                else math.nan
            )
            j = int(np.argmin(uh))
            rec[v + '_best_D'] = float(Dpx[B.idx][j])
            rec[v + '_best_e'] = float(ee[j])
            rec[v + '_e_geo'] = float(ug[j] - merged.u_limit(B.d[j].get('airy') or 0.0, B.L[j]))
        # J5 pure
        jl = []
        for k, fr in enumerate(e['frames']):
            j = fr.get('jpg') or {}
            if fr.get('raw') is None or j.get('fa_p') is None or not math.isfinite(u[k]):
                continue
            jl.append((-merged._j5(dict(fa_p=j['fa_p'], fa_tile75=j.get('fa_tile75')))['logit'], u[k]))
        if len(jl) >= 6:
            rec['J5'] = spearman(np.array([x[0] for x in jl]), np.array([x[1] for x in jl]))
        # single readings
        for lab, fn in (
            ('r2post', lambda fr: L.lum_of(fr)[0]),
            ('z2', lambda fr: L.lum_of(fr)[1]),
            ('x_E', lambda fr: (fr.get('raw') or {}).get('x_E')),
        ):
            x = np.array([np.nan if fn(fr) is None else fn(fr) for fr in e['frames']], float)
            m = np.isfinite(x) & np.isfinite(u)
            rec['rd_' + lab] = spearman(-x[m], u[m]) if m.sum() >= 6 else math.nan
            mf = m & (Dpx > 8)
            rec['rdfar_' + lab] = spearman(-x[mf], u[mf]) if mf.sum() >= 5 else math.nan
        for rule, how in FOLDS:
            f = make_fold(rule, how)
            x = []
            for fr in e['frames']:
                r2p, z2, r2 = L.lum_of(fr)
                x.append(f(0, fr, dict(r2p=r2p, z2=z2, r2=r2))['r2f'])
            x = np.array(x, float)
            m = np.isfinite(x) & np.isfinite(u)
            rec[f'fold {rule} {how}'] = spearman(-x[m], u[m]) if m.sum() >= 6 and np.ptp(x[m]) > 0 else math.nan
            mf = m & (Dpx > 8)
            rec[f'foldfar {rule} {how}'] = spearman(-x[mf], u[mf]) if mf.sum() >= 5 and np.ptp(x[mf]) > 0 else math.nan
        rows.append(rec)
    json.dump(rows, open(a.out + '.sweeps.json', 'w'), indent=1)

    def summary(key, ref=None, sel=lambda r: True):
        vals = [
            (r[key], r.get(ref, math.nan) if ref else 0.0, r['ck'])
            for r in rows
            if sel(r) and math.isfinite(r.get(key, math.nan)) and (ref is None or math.isfinite(r.get(ref, math.nan)))
        ]
        if not vals:
            return '-'
        x = np.array([v[0] - v[1] for v in vals])
        rng = np.random.default_rng(3)
        bs = [x[rng.integers(0, len(x), len(x))].mean() for _ in range(2000)]
        return f'{x.mean():+.3f} [{np.percentile(bs, 2.5):+.3f}, {np.percentile(bs, 97.5):+.3f}] ({len(x)})'

    bands = (
        ('ISO < 1600', lambda r: r['iso'] < 1600),
        ('ISO 1600-3200', lambda r: 1600 <= r['iso'] <= 3200),
        ('all', lambda r: True),
    )
    say(
        '\n### Spearman of u_hat with the geometric u per sweep (mean over sweeps, sweep bootstrap; AGENT-derived target)'
    )
    say(
        '| input | '
        + ' | '.join(b for b, _ in bands)
        + ' | '
        + ' | '.join(f'{b}, minus shrink' for b, _ in bands)
        + ' |'
    )
    say('|---' * 7 + '|')
    for v in ('shrink', 'prune', 'jpg', 'J5'):
        say(
            f'| {v} | '
            + ' | '.join(summary(v, sel=f) for _, f in bands)
            + ' | '
            + ' | '.join(summary(v, 'shrink', f) if v != 'shrink' else '-' for _, f in bands)
            + ' |'
        )
    say('\nFar side only (D > 8 px, past the fine band first zero), Spearman with u:')
    for v in ('shrink', 'prune', 'jpg'):
        say(f'- {v}: ' + '; '.join(f'{b} {summary(v + "_far", sel=f)}' for b, f in bands))
    say('\nBest frame of each sweep (u_hat minimum): its geometric D (px), its e (model) against the geometric e:')
    for v in ('shrink', 'prune', 'jpg'):
        d = [r[v + '_best_D'] for r in rows if v + '_best_D' in r]
        be = np.array([r[v + '_best_e'] - r[v + '_e_geo'] for r in rows if v + '_best_e' in r])
        say(
            f'- {v}: best-frame D median {np.median(d):.1f} px (p90 {np.percentile(d, 90):.1f}); e(model) - e(geo) median {np.median(be):+.2f} log2 (n {len(d)})'
        )
    say('\n### Item 1b on the sweeps: Spearman of the reading (sharper = higher, so -reading) with u, mean over sweeps')
    say('| reading | ' + ' | '.join(b for b, _ in bands) + ' | far side D > 8 px, all ISO |')
    say('|---|---|---|---|---|')
    for lab in ('r2post', 'z2', 'x_E'):
        say(
            f'| {lab} | '
            + ' | '.join(summary('rd_' + lab, sel=f) for _, f in bands)
            + f' | {summary("rdfar_" + lab)} |'
        )
    for rule, how in FOLDS:
        k = f'fold {rule} {how}'
        say(
            f'| r2post {k} | '
            + ' | '.join(summary(k, sel=f) for _, f in bands)
            + f' | {summary("foldfar " + rule + " " + how)} |'
        )


# ---------------------------------------------------------------------------------------------------------------------
# advisory question: where do Green Detail / Burst Octaves earn their keep (static vs moving content)?
# ---------------------------------------------------------------------------------------------------------------------
def advisory_study(D, a, say):
    S = os.path.dirname(a.scores)
    stab = {}
    for f in ('stab_P.json', 'stab_RV.json'):
        p = os.path.join(S, f)
        if os.path.isfile(p):
            stab.update(json.load(open(p)))
    A = Arm(D, L.SHIP_NAMES)
    U = {}
    U['A_ho'] = A.loso()[0]
    U['T8'] = Arm(D, T8).loso()[0]
    wB = L.SHIP_W.copy()
    for n in ('xrel', 'bl', 'Lx_bl'):
        wB[L.SHIP_NAMES.index(n)] = 0.0
    U['A'], U['B'] = A.uhat_all(L.SHIP_W, L.SHIP_B), A.uhat_all(wB, L.SHIP_B)
    vv = {k: verdicts(D.recs, u) for k, u in U.items()}
    cut = 0.9
    say(
        f'Content Stability = median NCC of the registered JPEG crops (8 px blocks) with the burst median; static >= {cut}'
    )
    for s in ('P', 'R', 'V1', 'V2'):
        n = [ck for ck in stab if ck.startswith(s + '|')]
        say(
            f'- {s}: {len(n)} bursts, median NCC '
            + ', '.join(f'{stab[ck]["median"]:.2f}' for ck in sorted(n, key=lambda c: stab[c]["median"]))
        )
    groups = []
    for sname, lab in (('P', 'P'), ('R', 'R'), ('V', 'V')):
        for st, f in (('static', lambda m: m >= cut), ('moving', lambda m: m < cut)):
            groups.append(
                (
                    f'{lab}, {st}',
                    lambda r, sname=sname, f=f: (
                        r['set'].startswith(sname) and r['ck'] in stab and f(stab[r['ck']]['median'])
                    ),
                )
            )
    say('\n### GD / BO contribution by content stability; A, B in-sample; A_ho (11 terms) and T8 held out')
    table(D, vv, 'T8', say, groups=tuple(groups))


# ---------------------------------------------------------------------------------------------------------------------
# the merged14 candidate: term set, row weights and the low-ISO input rule together; constants for sparrow
# ---------------------------------------------------------------------------------------------------------------------
def park_add_jpg(bursts):
    """the JPEG box readings of the park rows (library features of the embedded JPEG, lib_*), for the low-ISO input rule"""
    from field import cppmodel, diffraction

    for rows, frames in bursts:
        for r, f in zip(rows, frames):
            try:
                p, _ = cppmodel.lib_level(r)
                f['jpg'] = dict(fa_p=float(p), fa_tile75=diffraction.tile75(r), es_n50=r.get('lib_es_n50'))
            except Exception:
                f['jpg'] = None


def final_study(D, a, say):
    names = TERM_SETS[os.environ.get('M14_TERMS', 'T8+td')]
    cut = float(os.environ.get('M14_JPG_CUT', '1600'))
    say(
        f'merged14 candidate: terms {names}; row weights {os.environ.get("M14_WEIGHT", "pair")}; JPEG box inputs below ISO {cut:g}'
    )
    A = Arm(D, L.SHIP_NAMES)
    wB = L.SHIP_W.copy()
    for n in ('xrel', 'bl', 'Lx_bl'):
        wB[L.SHIP_NAMES.index(n)] = 0.0
    U = {'A': A.uhat_all(L.SHIP_W, L.SHIP_B), 'B': A.uhat_all(wB, L.SHIP_B)}
    S = {'A': A.scores_all(L.SHIP_W, L.SHIP_B), 'B': A.scores_all(wB, L.SHIP_B)}
    M = Arm(D, names, src_rule(cut, 'jpg'))
    U['M14'], S['M14'], (w, b, rows), _ = M.loso()
    M0 = Arm(D, names)
    U['M14 RAW only'], S['M14 RAW only'], (w0, b0, rows0), _ = M0.loso()
    vv = {k: verdicts(D.recs, u) for k, u in U.items()}
    say('\n### In-burst agreement %, held out (M14 arms) / in-sample (A, B); paired against B')
    table(D, vv, 'B', say)
    say('\n### Paired against the shipped merged13 (A, in-sample on H, C, P, R)')
    table(D, {k: vv[k] for k in ('A', 'M14', 'M14 RAW only')}, 'A', say, groups=GROUPS[:11])
    say('\n### Cross-stack (u_geo, HUMAN-derived)')
    cross(D, S, say, 'B')
    # constants
    bk = np.array([r[0] for r in rows])
    X, u = np.array([r[1] for r in rows]), np.array([r[2] for r in rows])
    uh = np.zeros(len(u))
    for g in np.unique(bk):
        tr = bk != g
        uh[~tr] = X[~tr] @ np.linalg.lstsq(X[tr], u[tr], rcond=None)[0]
    s_lobo = float(np.sqrt(np.mean((uh - u) ** 2)))
    K = math.pi / (math.sqrt(3) * s_lobo)
    say('\n### Constants (all rows of H, C, P, R)')
    say('STAGE_A (raw units): ' + ', '.join(f'{n} {x!r}' for n, x in zip(names, w)))
    say(f'STAGE_B (b0, b_Ln, b_C, b_zt, b_zx): {", ".join(repr(float(x)) for x in b)}')
    say(
        f'stage-B rows {len(rows)} in {len(set(bk))} R bursts; LOBO residual sd {s_lobo!r}, K_SLOPE {K!r}; LOBO Spearman {spearman(uh, u):.3f}'
    )
    fit_u = X @ b
    du, dh = [], []
    for g in np.unique(bk):
        m_ = bk == g
        if m_.sum() >= 2:
            du += list(u[m_] - u[m_].mean())
            dh += list(fit_u[m_] - fit_u[m_].mean())
    du, dh = np.array(du), np.array(dh)
    say(
        f'within-burst calibration on the R crops: slope of u on u_hat {float(dh @ du / (dh @ dh)):.3f} ({len(du)} frames)'
    )
    json.dump(
        dict(names=list(names), w=[float(x) for x in w], b=[float(x) for x in b], s_lobo=s_lobo, K=K, cut=cut),
        open(a.out + '.const.json', 'w'),
        indent=1,
    )
    # levels and the near-miss grades
    bursts = []
    for spec in a.park:
        bursts += park_bursts(spec.split('=', 1)[1])
    park_add_jpg(bursts)
    arms = {'A shipped': (L.SHIP_NAMES, L.SHIP_W, L.SHIP_B, None), 'B zeroed': (L.SHIP_NAMES, wB, L.SHIP_B, None)}
    arms['M14'] = (names, w, b, cut)
    arms['M14 RAW only'] = (names, w0, b0, None)
    rows_n = list(csv.DictReader(open(a.n_csv))) if a.n_csv else []
    say(
        '\n### Level shares, park AF-box tables (no labels), sharp / likely / soft / very soft %; owner expects about 30 / 41 / 14 / 15'
    )
    for lab, (nm, ww, bb, c) in arms.items():
        cnt = {k: np.zeros(4) for k in ('all', 'lt1600', '1600-5000', 'ge6400')}
        lv_of, e_of = {}, {}
        for rws, frames in bursts:
            iso = float(rws[0]['iso'])
            src = 'jpg' if (c is not None and iso < c) else 'raw'
            fr2 = frames
            if src == 'jpg':
                fr2 = [dict(f, raw=dict(f['raw'])) for f in frames]
                for f in fr2:
                    j = f.get('jpg') or {}
                    f['jpg'] = j
            B_ = L.Burst(fr2, nm, src, extra_of)
            if not B_.n:
                continue
            _uh, _ua, e, _S, lv, _c = B_.levels(ww, bb)
            for j, k in enumerate(B_.idx):
                isok = float(rws[k]['iso'])
                band = 'lt1600' if isok < 1600 else '1600-5000' if isok < 6400 else 'ge6400'
                cnt['all'][int(lv[j])] += 1
                cnt[band][int(lv[j])] += 1
                key = (str(rws[k]['dir']), str(rws[k]['file']))
                lv_of[key], e_of[key] = int(lv[j]), float(e[j])
        for band, cc in cnt.items():
            say(f'- {lab}, {band}: n {int(cc.sum())}: ' + ' / '.join(f'{100 * x / max(cc.sum(), 1):.1f}' for x in cc))
        if rows_n:
            pos, neg, tab = [], [], {}
            for r in rows_n:
                key = (os.path.basename(os.path.dirname(r['path'])), os.path.basename(r['path']))
                if key not in e_of:
                    continue
                (pos if r['grade'] == 'sharp' else neg).append(-e_of[key])
                tab.setdefault(r['grade'], np.zeros(4))[lv_of[key]] += 1
            tp = tab.get('sharp', np.zeros(4))[0] / max(tab.get('sharp', np.zeros(4)).sum(), 1)
            oth = sum(v for g, v in tab.items() if g != 'sharp')
            tn = 1 - oth[0] / max(oth.sum(), 1) if isinstance(oth, np.ndarray) else math.nan
            say(
                f'  near-miss grades (HUMAN): AUC sharp vs rest {auc(pos, neg):.3f}; Sharp-level balanced accuracy {(tp + tn) / 2:.3f}; levels by grade: '
                + '; '.join(f'{g} ' + '/'.join(str(int(x)) for x in v) for g, v in sorted(tab.items()))
            )


if __name__ == '__main__':
    main()
