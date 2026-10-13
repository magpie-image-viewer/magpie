# PROTOTYPE, not runtime code. eagle, 2026-10-15. numpy only.
"""Does an S1 term (in-band G1 + G2s fine-detail energy) added to merged11 improve the ranking? Part B of
notes/2026-10-15-weak-spots-ranking.md.

Inputs: <scratch>/s1-term/s1_{G,N,P}.csv from 2026-10-15-s1-term-run.py. Labels are HUMAN only:
  G  854 set grades (sharp vs slight / soft / very soft), AUC per ISO band + within-burst pair accuracy
  N  near-miss user_grade (sharp vs rest), within-burst pair accuracy + AUC
  P  Pair Rating pair scale (picks-5): within-burst pair accuracy over pairs with |du| > 0.28 log2 (pacc), the same with
     both frames below 3 px (pacc_s), fit target y = [D < 3 px]

Term (pre-declared): x = ln(max(S1, 0) + 0.1), S1 = E_S / var_hpS on the region.
  abs  x as is (an absolute fine-detail SNR: depends on scene contrast as well as blur)
  rel  x minus the burst median of x (needs the burst, as es_rel does)
Models, each scored leave-one-burst-out (LOBO) inside the set, logistic, ridge 1 on the non-intercept weights, x
standardised on the training fold:
  M0      logit(p_merged11)                           (no fit; the reference)
  OFF     logit(p_merged11) as a fixed offset + c + w x   (merged11 weights untouched; the primary variant)
  JOINT   c + a logit(p_merged11) + w x                (secondary)
  S1only  c + w x                                       (reference)
Regions: box (AF box), zone (subject mask zone; rows without a zone use the box: "zone-else-box"), zone-only rows
(head to head with box on the same rows), crop (P only: the pair crop, circular because the user judged it).
CIs: burst bootstrap (bursts resampled, paired differences on the same draws), LOBO scores fixed.

  $MAGPIE_PY notes/eagle/proto/2026-10-15-s1-term-eval.py [--boot 1000] [--drop-items 2,27]
"""

import argparse
import csv
import math
import os

import numpy as np

DATA = os.environ.get(
    'MAGPIE_DATA',
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))),
        'magpie-data',
    ),
)
DIR = os.path.join(DATA, '_scratch', 's1-term')
BANDS = (('ISO<1600', 0, 1600), ('ISO1600-5000', 1600, 6400), ('ISO>=6400', 6400, 1e9))
L1_PX = 3.0  # the user's sharp limit on the pair scale (3.02 px, notes/2026-10-14-r1-weights-final.md)
GAP = 0.28  # log2 gap for a P pair (5p protocol)


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return math.nan


def logit(p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def term(S1):
    return np.log(np.maximum(S1, 0.0) + 0.1)


def burst_rel(x, burst):
    out = np.full(len(x), np.nan)
    for b in np.unique(burst):
        m = (burst == b) & np.isfinite(x)
        if m.any():
            out[m] = x[m] - np.median(x[m])
    return out


# ------------------------------------------------------------------------------------------------------------------
# logistic regression with an offset, LOBO


def fit_logistic(X, y, off, lam=1.0, iters=60):
    """min sum logloss(sigmoid(off + X w)) + lam/2 |w[1:]|^2; X[:, 0] = 1"""
    w = np.zeros(X.shape[1])
    R = lam * np.diag(np.r_[0.0, np.ones(X.shape[1] - 1)])
    for _ in range(iters):
        z = off + X @ w
        p = 1 / (1 + np.exp(-z))
        g = X.T @ (p - y) + R @ w
        H = (X * (p * (1 - p))[:, None]).T @ X + R + 1e-8 * np.eye(len(w))
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-9:
            break
    return w


def lobo_score(model, L, x, y, burst):
    """LOBO score (logit scale) of one model. L: logit p11, x: term (nan allowed only where model ignores it)"""
    if model == 'M0':
        return L.copy(), None
    sc = np.full(len(y), np.nan)
    ws = []
    for b in np.unique(burst):
        te, tr = burst == b, burst != b
        mu, sd = x[tr].mean(), x[tr].std() + 1e-12
        xs = (x - mu) / sd
        if model == 'OFF':
            X = np.stack([np.ones(len(y)), xs], 1)
            w = fit_logistic(X[tr], y[tr], L[tr])
            sc[te] = L[te] + X[te] @ w
        elif model == 'JOINT':
            X = np.stack([np.ones(len(y)), L, xs], 1)
            w = fit_logistic(X[tr], y[tr], np.zeros(tr.sum()))
            sc[te] = X[te] @ w
        elif model == 'S1only':
            X = np.stack([np.ones(len(y)), xs], 1)
            w = fit_logistic(X[tr], y[tr], np.zeros(tr.sum()))
            sc[te] = X[te] @ w
        ws.append(w / np.r_[1.0, np.ones(len(w) - 1)])
    return sc, np.array(ws)


def full_weights(model, L, x, y):
    mu, sd = x.mean(), x.std() + 1e-12
    xs = (x - mu) / sd
    if model == 'OFF':
        return fit_logistic(np.stack([np.ones(len(y)), xs], 1), y, L), sd
    if model == 'JOINT':
        return fit_logistic(np.stack([np.ones(len(y)), L, xs], 1), y, np.zeros(len(y))), sd
    return None, sd


# ------------------------------------------------------------------------------------------------------------------
# metrics


def auc(s, y):
    pos, neg = s[y == 1], s[y == 0]
    if len(pos) == 0 or len(neg) == 0:
        return math.nan
    allv = np.concatenate([pos, neg])
    o = np.argsort(allv, kind='mergesort')
    r = np.empty(len(allv))
    r[o] = np.arange(1, len(allv) + 1)
    sv = allv[o]  # average ranks of ties
    i = 0
    while i < len(sv):
        j = i
        while j + 1 < len(sv) and sv[j + 1] == sv[i]:
            j += 1
        if j > i:
            r[o[i : j + 1]] = (i + j + 2) / 2
        i = j + 1
    return float((r[: len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def pair_lists(burst, mask_fn):
    """per burst: arrays (i, j, sgn) of the pairs that count; sgn = +1 when i should score higher"""
    out = {}
    for b in np.unique(burst):
        ix = np.where(burst == b)[0]
        I, J, S = [], [], []
        for a in range(len(ix)):
            for c in range(a + 1, len(ix)):
                sg = mask_fn(ix[a], ix[c])
                if sg:
                    I.append(ix[a])
                    J.append(ix[c])
                    S.append(sg)
        out[b] = (np.array(I, int), np.array(J, int), np.array(S, float))
    return out


def pacc_of(s, pl, bursts):
    c = n = 0.0
    for b in bursts:
        I, J, S = pl[b]
        if len(I) == 0:
            continue
        d = (s[I] - s[J]) * S
        ok = np.isfinite(d)
        c += (d[ok] > 0).sum() + 0.5 * (d[ok] == 0).sum()
        n += ok.sum()
    return c / n if n else math.nan, int(n)


def draws(burst, B, seed=14):
    rng = np.random.default_rng(seed)
    ub = np.unique(burst)
    by = {b: np.where(burst == b)[0] for b in ub}
    for _ in range(B):
        pick = rng.choice(ub, len(ub), replace=True)
        yield pick, np.concatenate([by[b] for b in pick])


def ci(v):
    v = np.array([x for x in v if np.isfinite(x)])
    return (float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))) if len(v) else (math.nan, math.nan)


def fmt(d, c):
    return f'{d:+.3f} [{c[0]:+.3f}, {c[1]:+.3f}]'


# ------------------------------------------------------------------------------------------------------------------
# sets


def load(name, drop_items=()):
    R = [r for r in csv.DictReader(open(os.path.join(DIR, f's1_{name}.csv'), newline='')) if not r.get('err')]
    if name == 'P':
        R = [r for r in R if r['item'] not in drop_items]
        burst = np.array([int(r['item']) for r in R])
        p = np.array([num(r['p_merged11']) for r in R])
        D = np.array([num(r['D_px']) for r in R])
        u = np.array([num(r['u_log2']) for r in R])
        y = (D < L1_PX).astype(float)
        iso = np.array([num(r['iso_file']) for r in R])
        extra = dict(D=D, u=u, part=np.array([r.get('part', '') for r in R]))
    else:
        ids = {}
        burst = np.array([ids.setdefault(r['burst'], len(ids)) for r in R])
        p = np.array([num(r['p']) for r in R])
        y = np.array([1.0 if r['grade'] == 'sharp' else 0.0 for r in R])
        iso = np.array([num(r['iso_file']) for r in R])
        extra = {}
    S1 = {k: np.array([num(r.get(f'{k}_S1')) for r in R]) for k in ('b', 'z', 'c')}
    return dict(R=R, burst=burst, p=p, y=y, iso=iso, S1=S1, **extra)


def region_terms(d):
    """x per region variant: box, zone-else-box, zone-only (nan where no zone), crop (P)"""
    b, z, c = term(d['S1']['b']), term(d['S1']['z']), term(d['S1']['c'])
    out = {'box': b, 'zone|box': np.where(np.isfinite(z), z, b), 'zone-only': z}
    if np.isfinite(c).any():
        out['crop'] = c
    return out


def evaluate(name, d, B, log):
    burst, y, iso = d['burst'], d['y'], d['iso']
    L = logit(d['p'])
    X = region_terms(d)
    base_ok = np.isfinite(d['p']) & np.isfinite(X['box'])
    log(
        f'\n=== set {name}: {base_ok.sum()} rows (merged11 p and box S1 present), {len(np.unique(burst[base_ok]))} bursts, '
        f'positives {int(y[base_ok].sum())}'
    )
    if name == 'P':
        D, u = d['D'], d['u']

        def pmask_all(i, j):
            return 0 if abs(u[i] - u[j]) <= GAP else (1 if u[i] < u[j] else -1)

        def pmask_s(i, j):
            if abs(u[i] - u[j]) <= GAP or D[i] >= L1_PX or D[j] >= L1_PX:
                return 0
            return 1 if u[i] < u[j] else -1

        pls = {'pacc': pmask_all, 'pacc_s': pmask_s}
    else:

        def pmask_bin(i, j):
            return 0 if y[i] == y[j] else (1 if y[i] > y[j] else -1)

        pls = {'pacc': pmask_bin}
    results = {}
    for reg, xr in X.items():
        for form in ('abs', 'rel'):
            ok = base_ok & np.isfinite(xr)
            if reg == 'zone-only' and ok.sum() < 30:
                continue
            idx = np.where(ok)[0]
            bb, yy, LL, ii = burst[idx], y[idx], L[idx], iso[idx]
            x = xr[idx] if form == 'abs' else burst_rel(xr[idx], bb)
            scores = {m: lobo_score(m, LL, x, yy, bb)[0] for m in ('M0', 'OFF', 'JOINT', 'S1only')}
            wo, sdx = full_weights('OFF', LL, x, yy)
            wj, _ = full_weights('JOINT', LL, x, yy)
            tag = f'{name} {reg} {form}'
            log(
                f'\n-- {tag}: {len(idx)} rows, {len(np.unique(bb))} bursts; full-data weights OFF w_x {wo[1] / sdx:+.3f} per unit x '
                f'(std {wo[1]:+.3f}); JOINT a {wj[1]:+.3f}, w_x {wj[2] / sdx:+.3f}'
            )
            res = {}
            # pair metrics
            for pk, fn in pls.items():
                local = {k: v for k, v in zip(range(len(idx)), idx)}
                pl = pair_lists(bb, lambda a, c, fn=fn: fn(local[a], local[c]))
                ub = np.unique(bb)
                base = {m: pacc_of(s, pl, ub) for m, s in scores.items()}
                diffs = {m: [] for m in ('OFF', 'JOINT', 'S1only')}
                for pick, _ix in draws(bb, B):
                    p0 = pacc_of(scores['M0'], pl, pick)[0]
                    for m in diffs:
                        diffs[m].append(pacc_of(scores[m], pl, pick)[0] - p0)
                line = f'  {pk} ({base["M0"][1]} pairs): M0 {base["M0"][0]:.3f}'
                for m in diffs:
                    line += f' | {m} {base[m][0]:.3f} d {fmt(base[m][0] - base["M0"][0], ci(diffs[m]))}'
                log(line)
                res[pk] = {m: (base[m][0], base[m][1]) for m in base}
                res[pk + '_d'] = {m: (base[m][0] - base['M0'][0], ci(diffs[m])) for m in diffs}
                # per ISO band (pairs inside a burst share the ISO)
                for bn, lo, hi in BANDS:
                    bm = np.array([lo <= ii[np.where(bb == b)[0][0]] < hi for b in ub])
                    ubb = ub[bm]
                    if len(ubb) < 2:
                        continue
                    bsub = {m: pacc_of(s, pl, ubb) for m, s in scores.items()}
                    if bsub['M0'][1] < 10:
                        continue
                    dd = {m: [] for m in ('OFF', 'JOINT')}
                    sel = np.isin(bb, ubb)
                    for pick, _ix in draws(bb[sel], B):
                        p0 = pacc_of(scores['M0'], pl, pick)[0]
                        for m in dd:
                            dd[m].append(pacc_of(scores[m], pl, pick)[0] - p0)
                    log(
                        f'     {bn:13s} {len(ubb):2d} bursts {bsub["M0"][1]:4d} pairs: M0 {bsub["M0"][0]:.3f} | OFF {bsub["OFF"][0]:.3f} d '
                        f'{fmt(bsub["OFF"][0] - bsub["M0"][0], ci(dd["OFF"]))} | JOINT {bsub["JOINT"][0]:.3f} d '
                        f'{fmt(bsub["JOINT"][0] - bsub["M0"][0], ci(dd["JOINT"]))} | S1only {bsub["S1only"][0]:.3f}'
                    )
                    res[f'{pk}_{bn}'] = {m: bsub[m] for m in bsub}
                    res[f'{pk}_{bn}_d'] = {m: (bsub[m][0] - bsub['M0'][0], ci(dd[m])) for m in dd}
            # AUC (pooled and per band) of y
            for bn, lo, hi in (('pooled', 0, 1e9), *BANDS):
                m = (ii >= lo) & (ii < hi)
                if m.sum() < 10 or len(np.unique(yy[m])) < 2:
                    continue
                a = {k: auc(s[m], yy[m]) for k, s in scores.items()}
                dd = {k: [] for k in ('OFF', 'JOINT')}
                for _pick, ix in draws(bb, B):
                    ix = ix[m[ix]]
                    if len(np.unique(yy[ix])) < 2:
                        continue
                    a0 = auc(scores['M0'][ix], yy[ix])
                    for k in dd:
                        dd[k].append(auc(scores[k][ix], yy[ix]) - a0)
                log(
                    f'  AUC {bn:13s} n {m.sum():4d} (pos {int(yy[m].sum())}): M0 {a["M0"]:.3f} | OFF {a["OFF"]:.3f} d '
                    f'{fmt(a["OFF"] - a["M0"], ci(dd["OFF"]))} | JOINT {a["JOINT"]:.3f} d {fmt(a["JOINT"] - a["M0"], ci(dd["JOINT"]))}'
                    f' | S1only {a["S1only"]:.3f}'
                )
                res[f'auc_{bn}'] = a
                res[f'auc_{bn}_d'] = {k: (a[k] - a['M0'], ci(dd[k])) for k in dd}
            results[(reg, form)] = res
    return results


def verdict(rP, rG, rN, reg, form, model, log):
    """kill rule of the brief: P pacc gain CI > 0 AND no G ISO-band AUC loss > 0.01 AND no clear N loss"""
    p = rP.get((reg, form), {}).get('pacc_d', {}).get(model)
    g = rG.get((reg, form), {})
    n = rN.get((reg, form), {})
    if p is None or not g:
        return
    okP = p[1][0] > 0
    gl = [(bn, g[f'auc_{bn}_d'][model][0]) for bn, _lo, _hi in BANDS if f'auc_{bn}_d' in g]
    okG = all(v >= -0.01 for _bn, v in gl)
    nd = n.get('pacc_d', {}).get(model)
    okN = nd is None or nd[1][1] >= 0
    log(
        f'  {reg:10s} {form} {model:5s}: P pacc d {fmt(p[0], p[1])} ({"pass" if okP else "FAIL"}); '
        f'G band AUC d {", ".join(f"{bn} {v:+.3f}" for bn, v in gl)} ({"pass" if okG else "FAIL"}); '
        f'N pacc d {fmt(nd[0], nd[1]) if nd else "n/a"} ({"pass" if okN else "FAIL"}) => '
        f'{"ADOPT" if okP and okG and okN else "KILL"}'
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--boot', type=int, default=1000)
    ap.add_argument('--drop-items', default='', help='P items to leave out, comma separated (sensitivity)')
    ap.add_argument('--sets', default='P,G,N')
    ap.add_argument('--out', default='')
    a = ap.parse_args()
    lines = []

    def log(s):
        print(s, flush=True)
        lines.append(s)

    drop = tuple(x for x in a.drop_items.split(',') if x)
    log(f'S1 term eval; labels HUMAN; boot {a.boot}; P items dropped: {drop or "none"}')
    res = {}
    for nm in a.sets.split(','):
        res[nm] = evaluate(nm, load(nm, drop), a.boot, log)
    if all(k in res for k in ('P', 'G', 'N')):
        log('\n=== kill rule (P pacc gain CI > 0; no G ISO-band AUC loss > 0.01; no N pair-accuracy CI below 0)')
        for reg in ('box', 'zone|box', 'zone-only', 'crop'):
            for form in ('abs', 'rel'):
                for model in ('OFF', 'JOINT'):
                    verdict(res['P'], res['G'], res['N'], reg, form, model, log)
    if a.out:
        with open(a.out, 'w') as fh:
            fh.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
