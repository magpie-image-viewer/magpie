"""RESEARCH SCRIPT, not runtime code: the ladder scoreboard. Ranks every sharpness reading on how well it orders each
burst's softening ladder on the user's pair scale (Pair Rating picks, HUMAN labels: frames_u.csv u_log2 and D_px).

Spec: notes/2026-10-15-registered-green-detail-spec.md section 5. Run from the repository root after
`source <magpie-data>/agent-env.sh`:

  python analysis-scripts/nn/ladder.py [--boot 1000] [--onnx <model.onnx or linear.npz>] [--out <dir>]

Inputs (defaults under $MAGPIE_DATA/_scratch; every reading is a column of one per-frame table, key (item, frame)):
  r1-weights/frames_u.csv   labels: u_log2 (pair scale, log2 px, larger = blurrier), D_px, in_fits; p_merged11
  s1-term/reg_P.csv         Green Detail on the AF box (b_*), the pair crop (c_*), the registered crop (r_*), reg_ok
  rgd-spec/golden_P.csv     the registered crop origins (x0, y0), its Green Detail gd_z and term x_rel
                            (notes/eagle/proto/2026-10-15-rgd-reference.py --parity)
  r1-weights/af/frames.csv  the af_field row of every frame: es_rel, lum_r2post, raw_ew_x, fa_p, raw_a_used, raw_bg
--onnx: a blur regressor (train.py's model.onnx, or linear_control.py's linear.npz) read on the registered crop of
every registered frame (eval.py's input and frame score; larger = sharper is -log2 D).

Metrics per reading, all within bursts (a reading is compared only where it has a value; larger = sharper):
  pacc     share of frame pairs with |du| > 0.28 log2 that the reading orders as the picks do (ties count half)
  pacc_s   the same over pairs whose frames are both below 3 px (the sharp end)
  rho      mean within-burst Spearman of the reading with -u (bursts with >= 4 frames that have a value)
  top      share of bursts where the reading's top frame lies within 0.28 log2 of the burst's sharpest frame
  d_m11    paired pacc difference to merged11 on the pairs both have, burst-bootstrap 95 % CI
Per ISO band (< 1600, 1600-5000, >= 6400): pacc and d_m11. Levels: purity and reach of the sharp cut (0.82, target
D < 3.02 px) and the likely cut (0.45, target D < 6.90 px), merged11 against merged11 + Registered Green Detail.
"""

import argparse
import csv
import importlib.util
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
sys.path.insert(0, HERE)
_spec = importlib.util.spec_from_file_location('nneval', os.path.join(HERE, 'eval.py'))
nneval = importlib.util.module_from_spec(_spec)
sys.modules["nneval"] = nneval  # the worker pool pickles eval.read_job by this module name
_spec.loader.exec_module(nneval)

GAP = 0.28  # log2 gap of a counted pair (5p protocol)
L1_PX, L2_PX = 3.02, 6.90  # the user's sharp and likely limits on the pair scale (notes/2026-10-14-r1-weights-final.md)
CUTS = (0.82, 0.45)  # merged.LEVELS sharp and likely cuts
W_TERM = 2.19  # logit per unit of the burst-relative ln Green Detail (spec section 3)
FLOOR = 0.1
BANDS = (('ISO<1600', 0, 1600), ('ISO1600-5000', 1600, 6400), ('ISO>=6400', 6400, 1e9))
num = nneval.num


# ------------------------------------------------------------------------------------------------------------------
# the per-frame table


def key_of(path):
    return (os.path.basename(os.path.dirname(path)), os.path.basename(path))


def read_csv(path):
    with open(path, newline='') as fh:
        return list(csv.DictReader(fh))


def burst_rel_log(gd, ok, burst):
    """x_rel = ln(max(gd, 0) + FLOOR) minus its median over the burst's frames with ok and a value; 0 elsewhere and in
    bursts with fewer than 2 such frames (the runtime rule, spec section 3)"""
    x = np.log(np.maximum(gd, 0.0) + FLOOR)
    out = np.zeros(len(gd))
    for b in np.unique(burst):
        m = (burst == b) & ok & np.isfinite(x)
        if m.sum() >= 2:
            out[m] = x[m] - np.median(x[m])
    return out


def row_noise_gd(E_S, var_hp, mean_m, ab_old, ab_new):
    """Green Detail with another noise line: the noise power is linear in m, so its mean scales with a m_mean + b"""
    v0 = ab_old[0] * mean_m + ab_old[1]
    v1 = ab_new[0] * mean_m + ab_new[1]
    var1 = var_hp * v1 / v0
    return (E_S + var_hp - var1) / var1


def build_table(scr, golden_csv):
    U = [r for r in read_csv(os.path.join(scr, 'r1-weights', 'frames_u.csv')) if r['in_fits'] == '1']
    reg = {(r['item'], r['frame']): r for r in read_csv(os.path.join(scr, 's1-term', 'reg_P.csv'))}
    gold = {(r['item'], r['frame']): r for r in read_csv(golden_csv)} if os.path.exists(golden_csv) else {}
    af = {(r['dir'], r['file']): r for r in read_csv(os.path.join(scr, 'r1-weights', 'af', 'frames.csv'))}
    T = []
    for u in U:
        k = (u['item'], u['frame'])
        r, g = reg.get(k, {}), gold.get(k, {})
        a = af.get(key_of(r.get('path', ''))) or {}
        T.append({'u': u, 'r': r, 'g': g, 'a': a})
    return T


def readings(T):
    """name -> per-frame array (larger = sharper), plus the label arrays"""
    col = lambda src, c: np.array([num(t[src].get(c)) for t in T])
    burst = np.array([int(t['u']['item']) for t in T])
    u, D, p = col('u', 'u_log2'), col('u', 'D_px'), col('u', 'p_merged11')
    iso = col('r', 'iso_file')
    # the registered Green Detail: the golden table's (or a production run's, same columns ok / gd_z) when it has the
    # frame, else the 2026-10-15 run's (equal on every frame: notes/eagle/proto/2026-10-15-rgd-reference.py --parity)
    has_g = np.array([bool(t['g'].get('ok')) for t in T])
    ok = np.where(has_g, [t['g'].get('ok') == '1' for t in T], [t['r'].get('reg_ok') == '1' for t in T])
    gd_reg = np.where(has_g, col('g', 'gd_z'), col('r', 'r_S1'))
    L = nneval.logit(p)
    x_rel = burst_rel_log(gd_reg, ok, burst)
    # Green Detail with the noise line af_field stores in the row (raw_a_used, raw_bg) instead of measure_file's
    gd_row = row_noise_gd(
        col('r', 'r_E_S'),
        col('r', 'r_varH'),
        col('r', 'r_mean_m'),
        (col('r', 'a'), col('r', 'b')),
        (col('a', 'raw_a_used'), col('a', 'raw_bg')),
    )
    x_row = burst_rel_log(gd_row, ok, burst)
    R = {
        'merged11': L,
        'merged11 + RGD (w 2.19)': L + W_TERM * x_rel,
        'merged11 + RGD, row noise': L + W_TERM * x_row,
        'Green Detail registered': np.where(ok, gd_reg, np.nan),
        'Green Detail AF box': col('r', 'b_S1'),
        'Green Detail pair crop (circular)': col('r', 'c_S1'),
        'A1 registered': np.where(ok, col('r', 'r_E_D') / col('r', 'r_varD'), np.nan),
        'A1 AF box': col('r', 'b_E_D') / col('r', 'b_varD'),
        'es_rel': col('a', 'es_rel'),
        'RAW Detail (lum_r2post)': col('a', 'lum_r2post'),
        'RAW Box p (fa_p)': col('a', 'fa_p'),
        'RAW Edge Width (x_E)': col('a', 'raw_ew_x'),
    }
    return R, {'burst': burst, 'u': u, 'D': D, 'p': p, 'iso': iso, 'ok': ok, 'L': L, 'x_rel': x_rel}


def onnx_reading(T, onnx, jobs):
    """-log2 D of a blur regressor on each registered crop (eval.py's read_job, 480 px)"""
    tasks, idx = [], []
    for i, t in enumerate(T):
        g = t['g']
        if g.get('ok') == '1' and g.get('x0'):
            path = nneval.frame_paths(os.environ.get('MAGPIE_RAWS', ''), t['r']['path'])
            tasks.append({'onnx': onnx, 'path': path, 'x0': int(g['x0']), 'y0': int(g['y0']), 'side': 480})
            idx.append(i)
    res = nneval.run_jobs(tasks, jobs)
    out = np.full(len(T), np.nan)
    for i, q in zip(idx, res):
        out[i] = -q.get('mean', math.nan)
    return out


# ------------------------------------------------------------------------------------------------------------------
# LOBO offset model: merged11 logit as a fixed offset + c + w x_rel (shows the fixed weight is not an in-sample artefact)


def fit_offset(x, y, off, lam=1.0, iters=60):
    w = np.zeros(2)
    X = np.stack([np.ones(len(x)), x], 1)
    for _ in range(iters):
        q = 1 / (1 + np.exp(-(off + X @ w)))
        g = X.T @ (q - y) + lam * np.r_[0.0, w[1]]
        H = (X * (q * (1 - q))[:, None]).T @ X + lam * np.diag([0.0, 1.0]) + 1e-8 * np.eye(2)
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-9:
            break
    return w


def lobo_offset(L, x, y, burst):
    sc = np.full(len(y), np.nan)
    ws = []
    ok = np.isfinite(L) & np.isfinite(x)
    for b in np.unique(burst):
        te, tr = (burst == b) & ok, (burst != b) & ok
        w = fit_offset(x[tr], y[tr], L[tr])
        sc[te] = L[te] + w[0] + w[1] * x[te]
        ws.append(w[1])
    return sc, np.array(ws)


# ------------------------------------------------------------------------------------------------------------------
# metrics


def pair_index(burst, u, D):
    """all within-burst pairs (i, j) with |u_i - u_j| > GAP; sgn +1 when i is sharper (smaller u); sharp: both D < L1"""
    I, J, S, SH = [], [], [], []
    for b in np.unique(burst):
        ix = np.where(burst == b)[0]
        for a in range(len(ix)):
            for c in range(a + 1, len(ix)):
                i, j = ix[a], ix[c]
                if abs(u[i] - u[j]) <= GAP:
                    continue
                I.append(i)
                J.append(j)
                S.append(1.0 if u[i] < u[j] else -1.0)
                SH.append(D[i] < 3 and D[j] < 3)
    return np.array(I), np.array(J), np.array(S), np.array(SH, bool)


def pacc(s, P, mask=None, weight=None):
    I, J, S, _ = P
    d = (s[I] - s[J]) * S
    ok = np.isfinite(d) if mask is None else np.isfinite(d) & mask
    w = np.ones(len(d)) if weight is None else weight
    n = w[ok].sum()
    return float((w[ok] * ((d[ok] > 0) + 0.5 * (d[ok] == 0))).sum() / n) if n else math.nan, int(ok.sum())


def boot_weights(burst, P, B, seed=14):
    """pair weights of B burst-bootstrap draws (a burst drawn k times weighs k)"""
    rng = np.random.default_rng(seed)
    ub = np.unique(burst)
    pos = {b: k for k, b in enumerate(ub)}
    pb = np.array([pos[burst[i]] for i in P[0]])
    for _ in range(B):
        cnt = np.bincount(rng.integers(0, len(ub), len(ub)), minlength=len(ub)).astype(float)
        yield cnt[pb]


def top_hit(s, u, burst):
    hit = n = 0
    for b in np.unique(burst):
        m = (burst == b) & np.isfinite(s)
        if m.sum() < 2:
            continue
        ix = np.where(m)[0]
        n += 1
        hit += u[ix[np.argmax(s[ix])]] <= u[ix].min() + GAP
    return hit / n if n else math.nan


def ci(v):
    v = np.array([x for x in v if math.isfinite(x)])
    return (float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))) if len(v) else (math.nan, math.nan)


def purity_reach(p, D, cut, limit, burst, B):
    sel, pos = p >= cut, D < limit
    ok = np.isfinite(p) & np.isfinite(D)
    pur = (sel & pos & ok).sum() / max((sel & ok).sum(), 1)
    rea = (sel & pos & ok).sum() / max((pos & ok).sum(), 1)
    rng = np.random.default_rng(15)
    ub = np.unique(burst)
    by = {b: np.where(burst == b)[0] for b in ub}
    pu = []
    for _ in range(B):
        ix = np.concatenate([by[b] for b in rng.choice(ub, len(ub))])
        s, q, o = sel[ix], pos[ix], ok[ix]
        pu.append((s & q & o).sum() / max((s & o).sum(), 1))
    return pur, rea, ci(pu), int((sel & ok).sum())


# ------------------------------------------------------------------------------------------------------------------


def main():
    data = os.environ.get('MAGPIE_DATA', os.path.join(os.path.dirname(REPO), 'magpie-data'))
    scr = os.path.join(data, '_scratch')
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--boot', type=int, default=1000)
    ap.add_argument('--golden', default=os.path.join(scr, 'rgd-spec', 'golden_P.csv'))
    ap.add_argument('--onnx', default='', help='model.onnx or linear.npz, read on the registered crops')
    ap.add_argument('--onnx-name', default='blur regressor')
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--out', default='', help='folder for ladder.txt and ladder.csv')
    a = ap.parse_args()
    lines = []

    def log(s=''):
        print(s, flush=True)
        lines.append(s)

    T = build_table(scr, a.golden)
    R, lab = readings(T)
    if a.onnx:
        R[f'{a.onnx_name} registered'] = onnx_reading(T, a.onnx, a.jobs)
    burst, u, D, iso = lab['burst'], lab['u'], lab['D'], lab['iso']
    y = (D < L1_PX).astype(float)
    sc, ws = lobo_offset(lab['L'], lab['x_rel'], y, burst)
    R['merged11 + RGD (LOBO weight)'] = sc
    P = pair_index(burst, u, D)
    sharp = P[3]
    log(
        f'Ladder scoreboard, set P (HUMAN Pair Rating picks, pair scale u): {len(T)} frames, {len(np.unique(burst))} '
        f'bursts, {len(P[0])} pairs with |du| > {GAP}, {sharp.sum()} at the sharp end; boot {a.boot} (bursts)'
    )
    log(
        f'Registered frames: {int(lab["ok"].sum())} / {len(T)}; LOBO weight per unit x_rel: {ws.mean():.2f} ({ws.min():.2f}..{ws.max():.2f})'
    )
    log('')
    log(
        f'{"reading":36s} {"cover":>5s} {"pacc":>6s} {"pairs":>5s} {"pacc_s":>6s} {"rho":>6s} {"top":>5s}  d_m11 [95 % CI] (pairs both have)'
    )
    base = R['merged11']
    W = list(boot_weights(burst, P, a.boot))
    rows = []
    order = sorted(R, key=lambda k: -pacc(R[k], P)[0])
    for name in order:
        s = R[name]
        pa, n = pacc(s, P)
        ps, _ = pacc(s, P, sharp)
        rho = nneval.wb_rho(s, u, D, burst)
        top = top_hit(s, u, burst)
        both = np.isfinite(s[P[0]]) & np.isfinite(s[P[1]]) & np.isfinite(base[P[0]]) & np.isfinite(base[P[1]])
        d = pacc(s, P, both)[0] - pacc(base, P, both)[0]
        c = ci([pacc(s, P, both, w)[0] - pacc(base, P, both, w)[0] for w in W]) if name != 'merged11' else (0, 0)
        cover = np.isfinite(s).mean()
        log(
            f'{name:36s} {cover:5.2f} {pa:6.3f} {n:5d} {ps:6.3f} {rho:+6.3f} {top:5.2f}  {d:+.3f} [{c[0]:+.3f}, {c[1]:+.3f}] ({both.sum()})'
        )
        rows.append(
            {
                'reading': name,
                'cover': cover,
                'pacc': pa,
                'pairs': n,
                'pacc_s': ps,
                'rho': rho,
                'top': top,
                'd_m11': d,
                'lo': c[0],
                'hi': c[1],
            }
        )
    log('')
    log('Per ISO band: pacc (pairs) and d_m11 [95 % CI]')
    bi = iso[P[0]]
    for bn, lo, hi in BANDS:
        mb = (bi >= lo) & (bi < hi)
        log(f'  {bn} ({len(np.unique(burst[(iso >= lo) & (iso < hi)]))} bursts, {mb.sum()} pairs)')
        for name in order:
            s = R[name]
            both = mb & np.isfinite(s[P[0]]) & np.isfinite(s[P[1]]) & np.isfinite(base[P[0]]) & np.isfinite(base[P[1]])
            pa, n = pacc(s, P, mb)
            d = pacc(s, P, both)[0] - pacc(base, P, both)[0]
            c = ci([pacc(s, P, both, w)[0] - pacc(base, P, both, w)[0] for w in W]) if name != 'merged11' else (0, 0)
            log(f'    {name:36s} {pa:6.3f} ({n:4d})  {d:+.3f} [{c[0]:+.3f}, {c[1]:+.3f}]')
    log('')
    log('Levels on P (the user limits on the pair scale): purity [95 % CI] / reach / frames in the level or above')
    p0 = lab['p']
    p1 = 1 / (1 + np.exp(-R['merged11 + RGD (w 2.19)']))
    for cut, lim in zip(CUTS, (L1_PX, L2_PX)):
        for nm, pp in (('merged11', p0), ('merged11 + RGD', p1)):
            pu, re, c, n = purity_reach(pp, D, cut, lim, burst, a.boot)
            log(
                f'  cut {cut:.2f}, D < {lim:.2f} px, {nm:15s}: purity {pu:.3f} [{c[0]:.3f}, {c[1]:.3f}] reach {re:.3f} n {n}'
            )
    moved = np.isfinite(p0) & ((p0 >= CUTS[0]) != (p1 >= CUTS[0]))
    log(
        f'  frames that cross the sharp cut: {moved.sum()} (up {(moved & (p1 > p0)).sum()}, down {(moved & (p1 < p0)).sum()})'
    )
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        with open(os.path.join(a.out, 'ladder.txt'), 'w') as fh:
            fh.write('\n'.join(lines) + '\n')
        with open(os.path.join(a.out, 'ladder.csv'), 'w', newline='') as fh:
            w = csv.DictWriter(fh, list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)


if __name__ == '__main__':
    main()
