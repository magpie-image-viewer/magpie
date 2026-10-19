#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Stage 3: held-out comparison of the probabilistic sharpness score.
"""Arms (all read the same merged14 held-out u_hat; labels: the owner's pair picks (HUMAN), 'cannot tell' kept as a class):
  m14   merged14: in-burst order of u_hat, no confidence (its |du| is the only confidence it has)
  c0    ordered probit, one constant spread s (the homoscedastic reference of baseline c)
  c1    ordered probit, s_f = exp(th . z_f), z = [1, Ln, log2 ISO, softness]   (heteroscedastic, baseline c)
  c2    c1 plus a mean term on the burst-centred log2(shutter x focal length) (EXIF)
  nbr   control prior: mean of the two neighbouring frames' u_hat (file order), constant spread, combined with the reading
  ts    Timestral prior (stage 2: forward and backward one-step forecasts, product of Gaussians) combined with the reading
Scene-held-out (leave one scene out, as merged14) for H, C, P, R; V1 / V2 from the all-rows fit.

usage: prob-eval.py --tables T.json --S T.json.S.json --ts TS.json --ugeo F --out OUT.md"""

import argparse
import importlib.util
import json
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
os.environ.setdefault('MAGPIE_REPO', REPO)
os.environ.setdefault('M14_WEIGHT', 'sqrt')
sys.path.insert(0, REPO)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


PL = _load('problib', os.path.join(HERE, '2026-10-20-prob-lib.py'))
M14 = _load('m14eval', os.path.join(HERE, '2026-10-19-m14-eval.py'))
L, SP = M14.L, M14.SP
FIT_SETS = ('H', 'C', 'P', 'R')
Z80 = 1.2815516


# ---------------------------------------------------------------------------------------------------------------------
# frame features
# ---------------------------------------------------------------------------------------------------------------------
def log2_or_nan(x):
    return math.log2(x) if x is not None and x > 0 else math.nan


def burst_features(b):
    """per scored frame of a burst table: dict k -> feature dict (u_hat, Ln, iso, motion, softness, ...)"""
    rows = b['rows']
    u = np.array([r['uhat'] for r in rows], float)
    umin = np.nanmin(u) if np.isfinite(u).any() else 0.0
    mot = np.array(
        [
            log2_or_nan((r['exif'] or {}).get('exp_s', 0) * (r['exif'] or {}).get('fl', 0))
            if r.get('exif') and r['exif'].get('exp_s') and r['exif'].get('fl')
            else math.nan
            for r in rows
        ]
    )
    mot_c = mot - (np.nanmedian(mot) if np.isfinite(mot).any() else 0.0)
    out = {}
    for j, r in enumerate(rows):
        iso = (r.get('exif') or {}).get('iso') or b['iso'] or 100
        out[r['k']] = dict(
            u=float(r['uhat']),
            Ln=float(r['Ln']),
            isoL=math.log2(max(iso, 50) / 3200.0),
            mot=0.0 if not math.isfinite(mot_c[j]) else float(mot_c[j]),
            soft=float(np.clip(r['uhat'] - umin, 0, 6)) / 2.0,
            name=r['name'],
            fu=r.get('fu'),
            ugeo=r.get('ugeo'),
        )
    return out


SPECS = {
    'c0': dict(x=[], z=[], hetero=False),
    'c1': dict(x=[], z=['Ln', 'isoL', 'soft'], hetero=True),
    'c2': dict(x=['mot'], z=['Ln', 'isoL', 'soft'], hetero=True),
}


def mat(feats, names):
    return np.array([[f[n] for n in names] for f in feats], float).reshape(len(feats), len(names))


def pair_rows(pairs, F, spec):
    """arrays for the pairs whose two frames are scored: (rows dict for PairModel, y, ck, meta index)"""
    keep, fa, fb = [], [], []
    for i, p in enumerate(pairs):
        f = F[p['ck']]
        if p['a'] in f and p['b'] in f:
            keep.append(i)
            fa.append(f[p['a']])
            fb.append(f[p['b']])
    rows = dict(
        ua=np.array([f['u'] for f in fa]),
        ub=np.array([f['u'] for f in fb]),
        xa=mat(fa, spec['x']),
        xb=mat(fb, spec['x']),
        za=np.hstack([np.ones((len(fa), 1)), mat(fa, spec['z'])]),
        zb=np.hstack([np.ones((len(fb), 1)), mat(fb, spec['z'])]),
    )
    return rows, np.array(keep)


def take(rows, m):
    return {k: v[m] for k, v in rows.items()}


# ---------------------------------------------------------------------------------------------------------------------
# held-out fits
# ---------------------------------------------------------------------------------------------------------------------
def loso(pairs, F, spec):
    """per pair: class probabilities (pa, pt, pb), frame means / spreads, from the scene-held-out fit (V: all-rows fit); also
    the all-rows model"""
    rows, keep = pair_rows(pairs, F, spec)
    P = [pairs[i] for i in keep]
    y = np.array([p['y'] for p in P])
    ck = np.array([p['ck'] for p in P])
    scene = np.array([p['scene'] for p in P])
    isfit = np.array([p['set'] in FIT_SETS for p in P])
    w = PL.burst_weights(ck)
    n_x, n_z = len(spec['x']), 1 + len(spec['z'])
    out = {k: np.full(len(P), np.nan) for k in ('pa', 'pt', 'pb', 'ma', 'sa', 'mb', 'sb')}

    def run(model, m):
        pa, pt, pb = model.class_probs(take(rows, m))
        ma, sa = model.frame_ms(rows['ua'][m], rows['xa'][m], rows['za'][m])
        mb, sb = model.frame_ms(rows['ub'][m], rows['xb'][m], rows['zb'][m])
        for k, v in zip(('pa', 'pt', 'pb', 'ma', 'sa', 'mb', 'sb'), (pa, pt, pb, ma, sa, mb, sb)):
            out[k][m] = v

    for s in sorted(set(scene[isfit])):
        tr, te = isfit & (scene != s), isfit & (scene == s)
        mdl = PL.PairModel(n_x, n_z, spec['hetero']).fit(take(rows, tr), y[tr], w[tr])
        run(mdl, te)
    full = PL.PairModel(n_x, n_z, spec['hetero']).fit(take(rows, isfit), y[isfit], w[isfit])
    run(full, ~isfit)
    return dict(out, y=y, keep=keep, P=P, model=full, rows=rows)


# ---------------------------------------------------------------------------------------------------------------------
# metrics
# ---------------------------------------------------------------------------------------------------------------------
def three_class_nll(r):
    pr = np.where(r['y'] == 1, r['pa'], np.where(r['y'] == 0, r['pb'], r['pt']))
    return -np.log(np.clip(pr, 1e-9, 1))


def decided_verdict(ma, mb, y):
    """1 if the arm's sharper frame (lower m) is the picked one, 0 if not, NaN on a tie or a cannot-tell pick"""
    v = np.where(y < 0, np.nan, ((ma < mb) == (y == 1)).astype(float))
    return np.where(ma == mb, np.nan, v)


def auc(score, pos):
    """P(score of a random positive > a random negative), ties half"""
    s = np.asarray(score, float)
    p = np.asarray(pos, bool)
    if p.all() or (~p).all():
        return math.nan
    order = np.argsort(s)
    ranks = np.empty(len(s))
    ranks[order] = np.arange(1, len(s) + 1)
    for v in np.unique(s):  # average ranks of ties
        m = s == v
        if m.sum() > 1:
            ranks[m] = ranks[m].mean()
    n1, n0 = p.sum(), (~p).sum()
    return float((ranks[p].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def boot_stat(units, fn, draws=1000, seed=5):
    """cluster bootstrap (by burst) of a statistic fn(index array): (point, lo, hi)"""
    u, inv = np.unique(units, return_inverse=True)
    idx = [np.where(inv == i)[0] for i in range(len(u))]
    rng = np.random.default_rng(seed)
    pt = fn(np.arange(len(units)))
    bs = []
    for _ in range(draws):
        pick = rng.integers(0, len(u), len(u))
        ii = np.concatenate([idx[j] for j in pick])
        v = fn(ii)
        if np.isfinite(v):
            bs.append(v)
    return pt, float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))


def fmt3(t, pct=False, sign=False):
    f = (lambda x: f'{100 * x:{"+" if sign else ""}.1f}') if pct else (lambda x: f'{x:{"+" if sign else ""}.3f}')
    return f'{f(t[0])} [{f(t[1])}, {f(t[2])}]'


def risk_coverage(conf, ok, covs=(1.0, 0.8, 0.6, 0.4)):
    """agreement of the most confident `cov` share of the decided pairs; NaN-safe"""
    m = np.isfinite(ok) & np.isfinite(conf)
    c, o = conf[m], ok[m]
    order = np.argsort(-c, kind='stable')
    o = o[order]
    return [float(o[: max(1, int(round(f * len(o))))].mean()) for f in covs], float(
        np.mean([o[:k].mean() for k in range(1, len(o) + 1)])
    )


# ---------------------------------------------------------------------------------------------------------------------
# priors (nbr control, Timestral)
# ---------------------------------------------------------------------------------------------------------------------
def nbr_prior(b):
    """control prior per frame name: mean of the previous and next frame's u_hat in file order (one-sided at the ends)"""
    rows = sorted(b['rows'], key=lambda r: r['num'])
    out = {}
    for i, r in enumerate(rows):
        nb = [rows[j]['uhat'] for j in (i - 1, i + 1) if 0 <= j < len(rows)]
        if nb:
            out[r['name']] = float(np.mean(nb))
    return out


def ts_prior(ts, ck, name, levels):
    """(mean, sd) of the Timestral prior of one frame: product of the forward and backward Gaussians, or one of them"""
    r = ts['burst'].get(ck, {}).get(name)
    if not r:
        return None
    i10, i50, i90 = levels.index(0.1), levels.index(0.5), levels.index(0.9)
    g = []
    for d in ('fwd', 'rev'):
        if d in r:
            q = r[d]
            g.append((q[i50], max((q[i90] - q[i10]) / 2.5631, 1e-3)))
    if not g:
        return None
    prec = sum(1 / s**2 for _m, s in g)
    return sum(m / s**2 for m, s in g) / prec, math.sqrt(1 / prec), g


def posterior(m, s, mp, sp):
    prec = 1 / s**2 + 1 / sp**2
    return (m / s**2 + mp / sp**2) / prec, math.sqrt(1 / prec)


# ---------------------------------------------------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tables', required=True)
    ap.add_argument('--ts', default=None)
    ap.add_argument('--ugeo', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    T = json.load(open(a.tables))
    ugeo = json.load(open(a.ugeo))
    ts = json.load(open(a.ts)) if a.ts and os.path.isfile(a.ts) else None
    frames, pairs = T['frames'], T['pairs']
    F = {ck: burst_features(b) for ck, b in frames.items() if b['rows']}
    lines = []

    def say(*x):
        t = ' '.join(str(y) for y in x)
        print(t, flush=True)
        lines.append(t)

    R = {}
    for name, spec in SPECS.items():
        t0 = time.perf_counter()
        R[name] = loso(pairs, F, spec)
        say(f'<!-- fitted {name} in {time.perf_counter() - t0:.0f} s -->')
    base = R['c1']
    P, y, keep = base['P'], base['y'], base['keep']
    n = len(P)
    ck = np.array([p['ck'] for p in P])
    sets = np.array([p['set'] for p in P])
    iso = np.array([p['iso'] for p in P])
    ua, ub = base['ma'], base['mb']
    say(
        f'pairs with both frames scored: {n} ({int((y < 0).sum())} cannot-tell); per set: '
        + ', '.join(f'{s} {int((sets == s).sum())}' for s in ('H', 'C', 'P', 'R', 'V1', 'V2'))
    )
    for nm, r in R.items():
        a_, th, tau = r['model'].unpack(r['model'].p)
        say(
            f'- all-rows {nm}: tau {tau:.3f} log2 px; a {np.round(a_, 3).tolist()}; th (const, Ln, isoL, soft) {np.round(th, 3).tolist()}'
        )

    # ---- priors
    ctx_prior = {}
    for arm in ('nbr', 'ts'):
        m_, s_, ok_ = np.full((2, n), np.nan), np.full((2, n), np.nan), np.zeros(n, bool)
        ctx_prior[arm] = (m_, s_, ok_)
    # constant spread of the nbr prior: sd of u_hat - neighbour mean over the fit-set frames
    res = []
    NB = {ck_: nbr_prior(b) for ck_, b in frames.items() if b['rows']}
    for ck_, b in frames.items():
        if ck_.split('|')[0] in FIT_SETS:
            for r in b['rows']:
                if r['name'] in NB[ck_]:
                    res.append(r['uhat'] - NB[ck_][r['name']])
    sd_nbr = float(np.std(res))
    levels = tuple(round(x, 4) for x in ts['levels']) if ts else None
    ts_cov, ts_n = [], 0
    for arm_i, (arm, which) in enumerate((('nbr', 0), ('ts', 1))):
        pass

    def frame_prior(arm, ck_, k):
        f = F[ck_][k]
        if arm == 'nbr':
            v = NB[ck_].get(f['name'])
            return None if v is None else (v, sd_nbr)
        if ts is None:
            return None
        r = ts_prior(ts, ck_, f['name'], levels)
        return None if r is None else (r[0], r[1])

    # ---- arms as (ma, mb, sa, sb) per pair
    arms = {
        'm14': (ua, ub, None, None),
        'c0': (R['c0']['ma'], R['c0']['mb'], R['c0']['sa'], R['c0']['sb']),
        'c1': (base['ma'], base['mb'], base['sa'], base['sb']),
        'c2': (R['c2']['ma'], R['c2']['mb'], R['c2']['sa'], R['c2']['sb']),
    }
    for arm in ('nbr', 'ts'):
        ma_, mb_, sa_, sb_ = (np.full(n, np.nan) for _ in range(4))
        for i, p in enumerate(P):
            pa_, pb_ = frame_prior(arm, p['ck'], p['a']), frame_prior(arm, p['ck'], p['b'])
            if pa_ is None or pb_ is None:
                continue
            ma_[i], sa_[i] = posterior(base['ma'][i], base['sa'][i], *pa_)
            mb_[i], sb_[i] = posterior(base['mb'][i], base['sb'][i], *pb_)
        arms[arm] = (ma_, mb_, sa_, sb_)
    have_ts = ts is not None and np.isfinite(arms['ts'][0]).any()

    # ---- 1. in-burst pair agreement per set and ISO band, paired against m14
    tau1 = base['model'].unpack(base['model'].p)[2]
    verd = {k: decided_verdict(v[0], v[1], y) for k, v in arms.items()}
    groups = (
        ('all fit sets', np.isin(sets, FIT_SETS)),
        ('H', sets == 'H'),
        ('C', sets == 'C'),
        ('P', sets == 'P'),
        ('R', sets == 'R'),
        ('V (held out)', np.isin(sets, ('V1', 'V2'))),
        ('fit ISO < 1600', np.isin(sets, FIT_SETS) & (iso < 1600) & (iso >= 0)),
        ('fit ISO 1600-5000', np.isin(sets, FIT_SETS) & (iso >= 1600) & (iso < 6400)),
        ('fit ISO >= 6400', np.isin(sets, FIT_SETS) & (iso >= 6400)),
    )
    say(
        '\n### 1. In-burst pair agreement % (decided pairs, owner HUMAN picks), burst bootstrap; difference paired against m14'
    )
    names = [k for k in verd if k != 'ts' or have_ts]
    say('| group | ' + ' | '.join(names) + ' | ' + ' | '.join(f'{k} - m14' for k in names if k != 'm14') + ' |')
    say('|---' * (2 * len(names)) + '|')
    for g, m in groups:
        if not m.any():
            continue
        cells = [L.fmt(L.boot(ck[m], verd[k][m])) for k in names]
        diffs = [L.fmt(L.boot(ck[m], verd[k][m], verd['m14'][m]), True) for k in names if k != 'm14']
        say(f'| {g} | ' + ' | '.join(cells) + ' | ' + ' | '.join(diffs) + ' |')

    # ---- 2. probabilities: log loss and reliability
    say('\n### 2. Class probabilities (decided + cannot-tell picks), held out: mean 3-class log loss, lower is better')
    for nm in ('c0', 'c1', 'c2'):
        nl = three_class_nll(R[nm])
        w = PL.burst_weights(ck)
        say(
            f'- {nm}: all {nl.mean():.4f}; fit sets {nl[np.isin(sets, FIT_SETS)].mean():.4f}; V {nl[np.isin(sets, ("V1", "V2"))].mean():.4f}'
        )
    for nm, ref in (('c1', 'c0'), ('c2', 'c1')):
        d = three_class_nll(R[nm]) - three_class_nll(R[ref])
        say(f'- {nm} - {ref} log loss: {fmt3(boot_stat(ck, lambda ii: d[ii].mean()), sign=True)}')
    # reliability of P(a sharper) on decided pairs
    for nm in ('c0', 'c1'):
        r = R[nm]
        dec = y >= 0
        pa_cond = r['pa'][dec] / np.clip(r['pa'][dec] + r['pb'][dec], 1e-9, 1)  # P(a | decided)
        yy = y[dec].astype(float)
        edges = [0, 0.1, 0.3, 0.5, 0.7, 0.9, 1.0001]
        say(f'- reliability {nm} (P(a sharper | decided) bin: predicted mean / observed / n):')
        cells = []
        for lo, hi in zip(edges[:-1], edges[1:]):
            m = (pa_cond >= lo) & (pa_cond < hi)
            if m.sum():
                cells.append(f'[{lo:.1f},{min(hi, 1):.1f}) {pa_cond[m].mean():.2f}/{yy[m].mean():.2f}/{int(m.sum())}')
        say('  ' + '; '.join(cells))

    # ---- 3. cannot-tell vs interval width
    say('\n### 3. Does the owner say "cannot tell" more when the interval is wide?')
    sig = np.sqrt(base['sa'] ** 2 + base['sb'] ** 2)
    d = np.abs(base['mb'] - base['ma'])
    z = d / sig
    isT = y < 0
    ok = np.isfinite(z)
    say(
        f'- owner cannot-tell rate {100 * isT.mean():.1f} % ({int(isT.sum())}/{n}); by set: '
        + ', '.join(f'{s} {100 * isT[sets == s].mean():.1f}' for s in ('H', 'C', 'P', 'R', 'V2') if (sets == s).any())
    )
    for lab, v in (('sigma_ab (interval width)', sig), ('|du| (m14 alone)', -d), ('z = |du| / sigma_ab', -z)):
        sc = v if lab.startswith('sigma') else v
        # AUC for detecting cannot-tell: larger sigma / smaller |du| / smaller z means more likely T
        t = boot_stat(ck, lambda ii, sc=sc: auc(sc[ii], isT[ii]))
        say(f'- AUC of "{lab}" detecting a cannot-tell pick: {fmt3(t)}')
    tt = boot_stat(ck, lambda ii: auc(-z[ii], isT[ii]) - auc(-d[ii], isT[ii]))
    say(f'- AUC(z) - AUC(|du|), cannot-tell detection: {fmt3(tt, sign=True)}')
    tt = boot_stat(ck, lambda ii: auc(sig[ii], isT[ii]) - 0.5)
    say(f'- AUC(sigma_ab) - 0.5 (width alone): {fmt3(tt, sign=True)}')
    # T rate by sigma tercile within |du| tercile (does width add beyond |du|?)
    qd = np.quantile(d[ok], [1 / 3, 2 / 3])
    qs = np.quantile(sig[ok], [1 / 3, 2 / 3])
    say('- T rate % by |du| tercile (rows) x width tercile (cols narrow..wide), n in brackets:')
    for i in range(3):
        cells = []
        for j in range(3):
            m = ok & (np.digitize(d, qd) == i) & (np.digitize(sig, qs) == j)
            cells.append(f'{100 * isT[m].mean():.1f} ({int(m.sum())})' if m.sum() else '-')
        say(f'  |du| t{i + 1}: ' + ' | '.join(cells))
    # called cannot-tell
    # the middle class is never the argmax at these spreads (tau is small against the noise): a pair is called "cannot tell"
    # when neither pick reaches CALL_P of the probability (CALL_P 0.5: no class has a majority)
    CALL_P = 0.5
    called = np.maximum(base['pa'], base['pb']) < CALL_P
    called_m14 = d < 0.5 * tau1  # a fixed-scale analogue: m14 calls cannot-tell below the same tie width
    say(f'\n### 4. Share of pairs called "cannot tell" (class probability argmax), and agreement on the rest')
    for lab, cl in (
        ('c1 (width-aware)', called),
        ('c0 (constant spread)', np.maximum(R['c0']['pa'], R['c0']['pb']) < CALL_P),
    ):
        dec = y >= 0
        vv = np.where(cl, np.nan, verd['c1'])
        m14_called = np.abs(ub - ua) < np.quantile(
            np.abs(ub - ua), cl.mean()
        )  # m14 abstaining on the same share, smallest |du|
        vm = np.where(m14_called, np.nan, verd['m14'])
        say(
            f'  (m14 abstaining on the same share, smallest |du| first: agreement {100 * np.nanmean(vm):.1f} %, precision {100 * isT[m14_called].mean():.1f} %, recall {100 * m14_called[isT].mean():.1f} %)'
        )
        say(
            f'- {lab}: called {100 * cl.mean():.1f} % of all pairs; precision of the call (owner also said cannot-tell) '
            f'{100 * isT[cl].mean() if cl.any() else math.nan:.1f} %; recall {100 * cl[isT].mean():.1f} %; '
            f'agreement on decided pairs it did not call {100 * np.nanmean(vv):.1f} % (m14 on all: {100 * np.nanmean(verd["m14"]):.1f} %)'
        )

    # ---- 5. risk-coverage on decided pairs
    say(
        '\n### 5. Risk-coverage: agreement among the most confident share of decided pairs (confidence: m14 |du|; c1 z; c2 z; ts z)'
    )
    covs = (1.0, 0.8, 0.6, 0.4)
    confs = {'m14 |du|': (np.abs(ub - ua), verd['m14'])}
    for nm in ('c0', 'c1', 'c2'):
        zz = np.abs(R[nm]['mb'] - R[nm]['ma']) / np.sqrt(R[nm]['sa'] ** 2 + R[nm]['sb'] ** 2)
        confs[f'{nm} z'] = (zz, verd[nm])
    if have_ts:
        zz = np.abs(arms['ts'][1] - arms['ts'][0]) / np.sqrt(arms['ts'][2] ** 2 + arms['ts'][3] ** 2)
        confs['ts z'] = (zz, verd['ts'])
    say(
        '| confidence | '
        + ' | '.join(f'top {int(100 * c)} %' for c in covs)
        + ' | area (mean agreement over all depths) |'
    )
    say('|---' * (len(covs) + 2) + '|')
    for k, (cf, vv) in confs.items():
        r4, ar = risk_coverage(cf, vv, covs)
        say(f'| {k} | ' + ' | '.join(f'{100 * x:.1f}' for x in r4) + f' | {100 * ar:.1f} |')
    base_k = 'm14 |du|'
    for k in confs:
        if k == base_k:
            continue
        m = (
            np.isfinite(confs[k][1])
            & np.isfinite(confs[base_k][1])
            & np.isfinite(confs[k][0])
            & np.isfinite(confs[base_k][0])
        )
        idxm = np.where(m)[0]

        def areadiff(ii, k=k, idxm=idxm):
            j = idxm[ii]
            return (
                risk_coverage(confs[k][0][j], confs[k][1][j])[1]
                - risk_coverage(confs[base_k][0][j], confs[base_k][1][j])[1]
            )

        t = boot_stat(ck[idxm], areadiff, draws=300)
        say(f'- area {k} - {base_k}: {fmt3(t, pct=True, sign=True)} ({len(idxm)} pairs)')

    # ---- 6. interval calibration against pair-fit u (R, HUMAN-derived) and u_geo (HUMAN-derived)
    say('\n### 6. 80 % interval of the reading (m +- 1.2816 s_f, k fixed 1): coverage of the owner-derived blur scale')
    for nm in ('c0', 'c1'):
        rr = R[nm]
        model = rr['model']
        # frames: use the all-rows model on every scored frame (frame-level; the spread has no held-out version beyond the pairs)
        res = dict(abs_fu=[], cen_fu=[], abs_ug=[], cen_ug=[], w_fu=[], w_ug=[])
        spec = SPECS[nm]
        for ck_, b in frames.items():
            if not b['rows']:
                continue
            fs = list(F[ck_].values())
            uu = np.array([f['u'] for f in fs])
            xx = mat(fs, spec['x'])
            zz = np.hstack([np.ones((len(fs), 1)), mat(fs, spec['z'])])
            m_, s_ = model.frame_ms(uu, xx, zz)
            for tag, key in (('fu', 'fu'), ('ug', 'ugeo')):
                tv = [f[key] for f in fs]
                if tag == 'fu':
                    ok_ = [v is not None and v[1] < 1.0 for v in tv]
                    tu = np.array([v[0] if v is not None else math.nan for v in tv])
                    se = np.array([v[1] if v is not None else 0.0 for v in tv])
                else:
                    ok_ = [v is not None for v in tv]
                    tu = np.array([v if v is not None else math.nan for v in tv])
                    se = np.zeros(len(fs))
                ok_ = np.array(ok_)
                if ok_.sum() < 4:
                    continue
                sd = np.sqrt(s_[ok_] ** 2 + se[ok_] ** 2)
                res['abs_' + tag] += list(np.abs(tu[ok_] - m_[ok_]) / sd)
                cen = (tu[ok_] - np.median(tu[ok_])) - (m_[ok_] - np.median(m_[ok_]))
                res['cen_' + tag] += list(np.abs(cen) / sd)
                res['w_' + tag] += list(np.full(ok_.sum(), ck_))
        for lab in ('abs_fu', 'cen_fu', 'abs_ug', 'cen_ug'):
            v = np.array(res[lab])
            if len(v) == 0:
                continue
            units = np.array(res['w_' + lab[-2:]])
            c = boot_stat(units, lambda ii, v=v: float((v[ii] < Z80).mean()), draws=500)
            say(
                f'- {nm} {lab}: coverage {fmt3(c, pct=True)} (nominal 80.0; {len(v)} frames, {len(set(units))} bursts); median |z| {np.median(v):.2f}'
            )
    say(
        '  (abs: the level scale as u_hat; cen: both centred on the burst median, i.e. the in-burst blur differences only; fu: R pair-fit u with se < 1; ug: stack u_geo, no se.)'
    )

    # ---- 7. Timestral prior calibration (its own 80 % interval of u_hat_t)
    if ts:
        tot = cov = 0
        zs = []
        wid = []
        for ck_, rr in ts['burst'].items():
            for name, r in rr.items():
                f = next((f for f in F.get(ck_, {}).values() if f['name'] == name), None)
                pr = ts_prior(ts, ck_, name, levels) if f else None
                if pr is None:
                    continue
                i10, i90 = levels.index(0.1), levels.index(0.9)
                g = pr[2]
                for d_ in g:
                    pass
                lo = pr[0] - Z80 * pr[1]
                hi = pr[0] + Z80 * pr[1]
                tot += 1
                cov += lo <= f['u'] <= hi
                zs.append(abs(f['u'] - pr[0]) / pr[1])
                wid.append(pr[1])
        say(
            '\n### 7. Timestral-123M one-step prior of u_hat_t (leave-one-frame-out), target = merged14 u_hat itself (circular)'
        )
        say(
            f'- forward x backward product interval, nominal 80 %: covers {100 * cov / max(tot, 1):.1f} % of {tot} frames; median |z| {np.median(zs):.2f}; median sd {np.median(wid):.2f} log2 px'
        )
        say(f'- constant-spread neighbour control: sd {sd_nbr:.2f} log2 px (fit sets)')
        # prior-only pair agreement
        for arm in ('nbr', 'ts'):
            pm = {}
        mae_ts, mae_nb = [], []
        for ck_, b in frames.items():
            for r in b['rows']:
                pr = ts_prior(ts, ck_, r['name'], levels) if ck_ in ts['burst'] else None
                nb = NB[ck_].get(r['name']) if ck_ in NB else None
                if pr is not None and nb is not None:
                    mae_ts.append(abs(pr[0] - r['uhat']))
                    mae_nb.append(abs(nb - r['uhat']))
        say(
            f'- median absolute error of the prior mean vs u_hat_t (same frames): Timestral {np.median(mae_ts):.2f}, neighbour mean {np.median(mae_nb):.2f} log2 px ({len(mae_ts)} frames)'
        )
        say(
            f'- Timestral cost: {1000 * ts["t_forecast"] / max(ts["n_forecasts"], 1):.0f} ms per one-step forecast; per scored frame (fwd + rev) about {2000 * ts["t_forecast"] / max(ts["n_forecasts"], 1):.0f} ms under taskset -c 0-3; load {ts["t_load"]:.1f} s'
        )

    # ---- 8. cross-stack with u_geo
    say(
        '\n### 8. Cross-stack agreement with u_geo (pairs of frames from different stacks, |du_geo| >= 0.5, stack bootstrap)'
    )
    S = {}
    for arm, key in (('m14', 'c1'), ('c1', 'c1'), ('c2', 'c2')):
        pass
    cs = {}
    for nm, spec in SPECS.items():
        if nm == 'c0':
            continue
        mdl = R[nm]['model']
        for ck_, b in frames.items():
            fs = F.get(ck_)
            if not fs:
                continue
            ks = list(fs)
            uu = np.array([fs[k]['u'] for k in ks])
            xx = mat([fs[k] for k in ks], spec['x'])
            zz = np.hstack([np.ones((len(ks), 1)), mat([fs[k] for k in ks], spec['z'])])
            m_, s_ = mdl.frame_ms(uu, xx, zz)
            cs.setdefault(nm, {})[ck_] = {k: (float(m_[i]), float(s_[i])) for i, k in enumerate(ks)}
    rows = []
    for ck_, g in ugeo.items():
        if ck_ not in F or g['n_pairs'] < 20:
            continue
        for k, f in F[ck_].items():
            u = g['u'].get(f['name'])
            if u is not None:
                rows.append((ck_, k, u))
    stacks = sorted({r[0] for r in rows})
    if len(stacks) >= 2:
        si_ = {s: i for i, s in enumerate(stacks)}
        st = np.array([si_[r[0]] for r in rows])
        ug = np.array([r[2] for r in rows])
        mm = {nm: np.array([cs[nm][r[0]][r[1]][0] for r in rows]) for nm in cs}
        ss = {nm: np.array([cs[nm][r[0]][r[1]][1] for r in rows]) for nm in cs}
        mm['m14'] = np.array([F[r[0]][r[1]]['u'] for r in rows])
        I, J = np.triu_indices(len(rows), 1)
        kp = (st[I] != st[J]) & (np.abs(ug[I] - ug[J]) >= 0.5)
        I, J = I[kp], J[kp]
        sharp = ug[I] < ug[J]
        res = {}
        for nm in mm:
            dd = mm[nm][J] - mm[nm][I]  # > 0: I is sharper by the arm
            res[nm] = np.where(dd == 0, np.nan, ((dd > 0) == sharp).astype(float))
        tau_ = {nm: R[nm]['model'].unpack(R[nm]['model'].p)[2] for nm in ('c1', 'c2')}
        for nm in ('c1', 'c2'):
            sig_ = np.sqrt(ss[nm][I] ** 2 + ss[nm][J] ** 2)
            dd = np.abs(mm[nm][J] - mm[nm][I])
            conf = dd > tau_[nm]  # class T = |d| within tau (the argmax of the middle class is rarer: see section 4)
            res[nm + ' confident'] = np.where(conf, res[nm], np.nan)
            zc = dd / sig_
            res[nm + ' z>=1'] = np.where(zc >= 1.0, res[nm], np.nan)
        dm14 = np.abs(mm['m14'][J] - mm['m14'][I])  # m14 abstaining at the same share of pairs, smallest |du| first
        for nm in ('c1',):
            for tag in ('confident', 'z>=1'):
                share = np.isfinite(res[nm + ' ' + tag]).mean()
                res[f'm14 top {100 * share:.0f} % by |du| (same share as {nm} {tag})'] = np.where(
                    dm14 >= np.quantile(dm14, 1 - share), res['m14'], np.nan
                )
        for lab in res:
            r_ = res[lab]
            c = SP.cross_ci(r_, st[I], st[J], len(stacks), draws=1000)
            c = (c[0], c[1], c[2], c[3], len(stacks))
            share = np.isfinite(r_).mean()
            extra = (
                ''
                if lab == 'm14'
                else ' ; minus m14 '
                + L.fmt((*SP.cross_ci(r_, st[I], st[J], len(stacks), ref=res['m14'], draws=1000), len(stacks)), True)
            )
            say(f'- {lab}: {L.fmt(c)} (answered {100 * share:.0f} % of {len(I)} pairs, {len(stacks)} stacks){extra}')
    # cost of the baseline readout: mean and interval of every scored frame, numpy, one core
    allf = [f for fs in F.values() for f in fs.values()]
    spec = SPECS['c1']
    uu, xx = np.array([f['u'] for f in allf]), mat(allf, spec['x'])
    zz = np.hstack([np.ones((len(allf), 1)), mat(allf, spec['z'])])
    t0 = time.perf_counter()
    for _ in range(50):
        m_, s_ = R['c1']['model'].frame_ms(uu, xx, zz)
        lo, hi = m_ - Z80 * s_, m_ + Z80 * s_
    dt = (time.perf_counter() - t0) / 50 / len(allf)
    say(
        f'\n### 9. Cost: baseline c1 readout (mean, s, 80 % interval) {1e6 * dt:.2f} microseconds per frame, numpy, one core ({len(allf)} frames, vectorised)'
    )
    open(a.out, 'w').write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
