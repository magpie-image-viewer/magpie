"""RESEARCH SCRIPT, not runtime code: score the human test sets with a trained ONNX blur regressor and apply the go / kill
rules of notes/2026-10-14-nn-sharpness-design.md (sections 5.1 to 5.5).

Run from the repository root with the repository's Python (needs onnxruntime), after `source <magpie-data>/agent-env.sh`:

  python analysis-scripts/nn/eval.py --onnx <run>/model.onnx --out <dir>

Needs onnxruntime and numpy only; the network's input is rebuilt here in numpy (train.py holds the torch twin: keep equal).
Human labels are used here and nowhere else.

Sets (all human labels):
  P  Pair Rating fit set: frames_u.csv with in_fits = 1 (the user's picks as pair-scale u and D per frame), region = the pair
     crop of the picks file. Metrics pacc, pacc_s, auc12, rho_wb of the 5p protocol, the network against merged11
     (p_merged11 column) and, when --s1-csv is given, against S1 (in-band fine-detail energy of the Alias Meter run).
  G  854 set and N near-miss set: a table (--g-table, --n-table) with columns path, burst, iso, grade (sharp / slight /
     soft / verysoft), p (merged11), box_cx, box_cy, box_w, box_h (AF box, crop px as af_field writes them). G: frame AUC
     of sharp against the rest per ISO band; N: within-burst pair accuracy of sharp against the rest.
Frame score: inverse-variance mean of the cell log2 D over the region (--score mean) or its 25th percentile (--score q25);
the statistic is -score so that larger = sharper. All CIs: burst bootstrap, 500 draws, seeded, paired differences on the
same draws.
"""

import argparse
import csv
import json
import math
import os
import sys
from multiprocessing import Pool

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

MARGIN = 32  # sensor px decoded around a region
OFFSET = (0.5, -0.5)  # G2 grid relative to G1, plane px (equal to train.py)
HALF_TAPS = 8
CELL = 8
S1_PACC = 0.854  # 5p baselines on the same pairs
M11_PACC = 0.761
TRUSTED = ('pr3-png', 'pr4-png', 'pr5-png', 'pr6-png')
BANDS = (('ISO < 1600', 0, 1600), ('ISO 1600-5000', 1600, 6400), ('ISO >= 6400', 6400, 1e9))


# ------------------------------------------------------------------------------------------------------------------
# network input (numpy twin of train.py normalise)


def half_shift_taps(s, n=HALF_TAPS):
    m = np.arange(-n + 1, n + 1, dtype=np.float64)
    x = s - m
    h = np.sinc(x) * np.sinc(x / n)
    return m.astype(int), h / h.sum()


def shift_axis(P, s, axis):
    m, h = half_shift_taps(s)
    pad = [(0, 0), (0, 0)]
    pad[axis] = (-m[0], m[-1])
    Q = np.pad(P, pad, mode='reflect')
    out = np.zeros_like(P, dtype=np.float64)
    L = P.shape[axis]
    for mi, hi in zip(m, h):
        sl = [slice(None), slice(None)]
        sl[axis] = slice(mi - m[0], mi - m[0] + L)
        out += hi * Q[tuple(sl)]
    return out


def box_mean(x, r):
    k = 2 * r + 1
    p = np.pad(x, r, mode='reflect')
    c = np.pad(np.cumsum(np.cumsum(p, 0), 1), ((1, 0), (1, 0)))
    return (c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / (k * k)


def network_input(G1, G2, a, b):
    """[1, 2, H, W] float32: G1 and G2 on the G1 positions, each (P - 7 x 7 mean) / sqrt(a m + b); planes in DN above black"""
    g2s = shift_axis(shift_axis(G2, -OFFSET[0], 0), -OFFSET[1], 1)
    m1, m2 = box_mean(G1, 3), box_mean(g2s, 3)
    m = np.maximum(0.5 * (m1 + m2), 0.0)
    sd = np.maximum(np.sqrt(a * m + b), 1e-3)
    return np.stack([(G1 - m1) / sd, (g2s - m2) / sd])[None].astype(np.float32)


# ------------------------------------------------------------------------------------------------------------------
# frame reading

_SESS = {}


def session(path):
    if path not in _SESS:
        import onnxruntime as ort

        so = ort.SessionOptions()
        so.intra_op_num_threads = 1
        so.inter_op_num_threads = 1
        _SESS[path] = ort.InferenceSession(path, so, providers=['CPUExecutionProvider'])
    return _SESS[path]


def score_region(onnx, G1, G2, ab, margin_plane):
    """network readings of one region: the cells whose 8 x 8 plane block lies inside the plane window minus the margin"""
    if onnx.endswith('.npz'):  # linear control (linear_control.py), same readings dict
        import linear_control

        if onnx not in _SESS:
            _SESS[onnx] = linear_control.load_model(onnx)
        return linear_control.region_readings(_SESS[onnx], network_input(G1, G2, ab[0], ab[1]), margin_plane)
    y = session(onnx).run(None, {'x': network_input(G1, G2, ab[0], ab[1])})[0][0]
    mu, s = y[0], np.clip(y[1], -4.0, 3.0)
    c0 = math.ceil(margin_plane / CELL)
    c1 = (G1.shape[0] - margin_plane) // CELL
    d1 = (G1.shape[1] - margin_plane) // CELL
    mu, s = mu[c0:c1, c0:d1], s[c0:c1, c0:d1]
    w = np.exp(-2.0 * s)
    return {
        'mean': float((mu * w).sum() / w.sum()),
        'q25': float(np.percentile(mu, 25)),
        'se': float(1.0 / math.sqrt(w.sum())),
        'mean_sd': float(np.exp(s).mean()),
        'motion': float(y[2][c0:c1, c0:d1].mean()),
    }


def read_job(t):
    """decode the region of one frame and score it; t: onnx, path, x0, y0, side (sensor px, region origin and side)"""
    from field import framenoise, rawcrop, rawedge

    out = {}
    try:
        inf = rawcrop.info(t['path'])
        nz = framenoise.measure_file(t['path'], inf)
        ab = (float(nz['a']), float(nz['b_g']))
        x0, y0 = int(t['x0']) & ~1, int(t['y0']) & ~1
        wx, wy, S = x0 - MARGIN, y0 - MARGIN, t['side'] + 2 * MARGIN
        win = rawcrop.sensor(t['path'], wx, wy, wx + S, wy + S)
        pl, off = rawedge.planes_of(win, inf['ph'], (wx, wy), inf['black'])
        if abs(off['G2'][0] - OFFSET[0]) > 1e-6 or abs(off['G2'][1] - OFFSET[1]) > 1e-6:
            raise ValueError(f'G2 offset {off["G2"]}')
        out = score_region(t['onnx'], pl['G1'], pl['G2'], ab, MARGIN // 2)
        out.update(iso=float(inf['iso']), a=ab[0], b=ab[1])
    except Exception as e:  # report and go on
        out['err'] = f'{type(e).__name__}: {e}'
    return out


def run_jobs(tasks, jobs):
    if jobs <= 1:
        return [read_job(t) for t in tasks]
    with Pool(jobs) as p:
        return list(p.imap(read_job, tasks, chunksize=2))


# ------------------------------------------------------------------------------------------------------------------
# statistics (from notes/eagle/proto/2026-10-14-alias-meter-eval.py, numpy only)


def rank(x):
    o = np.argsort(x, kind='mergesort')
    r = np.empty(len(x))
    r[o] = np.arange(len(x))
    xs = x[o]
    i = 0
    while i < len(x):
        j = i
        while j + 1 < len(x) and xs[j + 1] == xs[i]:
            j += 1
        r[o[i : j + 1]] = (i + j) / 2
        i = j + 1
    return r


def spearman(a, b):
    if len(a) < 3:
        return math.nan
    ra, rb = rank(a), rank(b)
    if ra.std() == 0 or rb.std() == 0:
        return math.nan
    return float(np.corrcoef(ra, rb)[0, 1])


def auc(score, lab):
    pos, neg = score[lab == 1], score[lab == 0]
    if len(pos) == 0 or len(neg) == 0:
        return math.nan
    d = pos[:, None] - neg[None, :]
    return float(((d > 0) + 0.5 * (d == 0)).mean())


def pairs_acc(s, u, D, burst, mode):
    c = n = 0.0
    for b in np.unique(burst):
        ix = np.where(burst == b)[0]
        for a in range(len(ix)):
            for bb in range(a + 1, len(ix)):
                i, j = ix[a], ix[bb]
                if mode == 'all' and abs(u[i] - u[j]) <= 0.28:
                    continue
                if mode == 'sharp' and (abs(u[i] - u[j]) <= 0.28 or D[i] >= 3 or D[j] >= 3):
                    continue
                if mode == '12' and not ((D[i] < 2 and 2 <= D[j] < 3) or (D[j] < 2 and 2 <= D[i] < 3)):
                    continue
                n += 1
                x = (s[i] - s[j]) * (u[j] - u[i])
                c += 1.0 if x > 0 else 0.5 if x == 0 else 0.0
    return c, n


def wb_rho(s, u, D, burst, sharp=False, nmin=4):
    out = []
    for b in np.unique(burst):
        m = burst == b
        if sharp:
            m &= D < 3
        if m.sum() < (3 if sharp else nmin):
            continue
        r = spearman(s[m], -u[m])
        if not math.isnan(r):
            out.append(r)
    return float(np.mean(out)) if out else math.nan


def metrics(s, u, D, burst):
    ok = np.isfinite(s)
    s, u, D, burst = s[ok], u[ok], D[ok], burst[ok]
    c, n = pairs_acc(s, u, D, burst, 'all')
    cs, ns = pairs_acc(s, u, D, burst, 'sharp')
    c12, n12 = pairs_acc(s, u, D, burst, '12')
    return {
        'n': len(s),
        'rho_wb': wb_rho(s, u, D, burst),
        'pacc': c / n if n else math.nan,
        'npairs': int(n),
        'pacc_s': cs / ns if ns else math.nan,
        'auc12': c12 / n12 if n12 else math.nan,
    }


def boot(fn, burst, B, seed=14):
    rng = np.random.default_rng(seed)
    ub = np.unique(burst)
    by = {b: np.where(burst == b)[0] for b in ub}
    out = []
    for _ in range(B):
        pick = rng.choice(ub, len(ub), replace=True)
        ix = np.concatenate([by[b] for b in pick])
        lab = np.concatenate([np.full(len(by[b]), k) for k, b in enumerate(pick)])  # a burst drawn twice is two bursts
        out.append(fn(ix, lab))
    return out


def ci(v):
    v = np.array([x for x in v if not math.isnan(x)])
    return (float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))) if len(v) else (math.nan, math.nan)


def centred(s, burst):
    out = np.full(len(s), np.nan)
    for b in np.unique(burst):
        m = (burst == b) & np.isfinite(s)
        if m.sum() == 1:
            out[m] = 0.0
        elif m.sum() > 1:
            out[m] = rank(s[m]) / (m.sum() - 1) - 0.5
    return out


def logistic(X, y, lam=1.0, iters=50):
    w = np.zeros(X.shape[1])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-(X @ w)))
        g = X.T @ (p - y) + lam * np.r_[0, w[1:]]
        H = (X * (p * (1 - p))[:, None]).T @ X + lam * np.diag(np.r_[0, np.ones(len(w) - 1)])
        w -= np.linalg.solve(H + 1e-6 * np.eye(len(w)), g)
    return w


def lobo(X, y, burst):
    sc = np.full(len(y), np.nan)
    for b in np.unique(burst):
        te = burst == b
        sc[te] = X[te] @ logistic(X[~te], y[~te])
    return sc


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return math.nan


def logit(p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


# ------------------------------------------------------------------------------------------------------------------
# set P


def crops_of_picks(picks):
    """(burst key, frame name) -> (x0, y0, side) of the frame's pair crop, from the picks file (as the Alias Meter run)"""
    by = {}
    with open(picks, newline='') as fh:
        for r in csv.DictReader(fh):
            if r['pipeline'] in TRUSTED and r['pick'] in ('L', 'R', 'T'):
                by.setdefault(r['burst'], []).append(r)
    out = {}
    for key, rs in by.items():
        crop = rs[-1]['crop']
        x, y, s = (int(v) for v in crop.split(','))
        for r in rs:
            if r['crop'] != crop:
                continue
            for nm, rg in zip((r['a'], r['b']), r['reg'].split('/')):
                if nm.startswith('anchor:'):
                    continue
                dy, dx = (int(v) for v in rg.split(','))
                out[(key, nm)] = (x + 2 * dx, y + 2 * dy, s)
    return out


def burst_key(item):
    p0 = item['frames'][0]['path']
    return f'{os.path.basename(os.path.dirname(p0))}/{os.path.basename(p0)}+{len(item["frames"])}'


def frame_paths(raws, path):
    """the CR3 of a pair-set path under the raws root (the set stores the layout of its day)"""
    if os.path.exists(path):
        return path
    base = os.path.basename(path)
    d = os.path.basename(os.path.dirname(path))
    for sub in (('shoots', 'park1', d), ('shoots', d), (d,)):
        p = os.path.join(raws, *sub, base)
        if os.path.exists(p):
            return p
    raise FileNotFoundError(path)


def read_p(a):
    S = json.load(open(a.pair_set))['bursts']
    U = [r for r in csv.DictReader(open(a.frames_u, newline='')) if r['in_fits'] == '1']
    crops = crops_of_picks(a.picks)
    tasks, rows = [], []
    for r in U:
        it = S[int(r['item']) - 1]
        key = burst_key(it)
        path = next(f['path'] for f in it['frames'] if os.path.basename(f['path']) == r['frame'])
        c = crops.get((key, r['frame']))
        if c is None:
            continue
        rows.append(r)
        tasks.append({'onnx': a.onnx, 'path': frame_paths(a.raws, path), 'x0': c[0], 'y0': c[1], 'side': c[2]})
    if a.limit:
        tasks, rows = tasks[: a.limit], rows[: a.limit]
    res = run_jobs(tasks, a.jobs)
    return rows, res


def s1_of(a, rows):
    """S1 (in-band fine-detail energy, noise-normalised) per row from the Alias Meter run csv, nan when absent"""
    out = np.full(len(rows), np.nan)
    if not a.s1_csv or not os.path.exists(a.s1_csv):
        return out
    idx = {}
    with open(a.s1_csv, newline='') as fh:
        for r in csv.DictReader(fh):
            idx[(r['item'], r['frame'])] = num(r.get('c_E_S')) / num(r.get('c_varH'))
    for i, r in enumerate(rows):
        out[i] = idx.get((r['item'], r['frame']), np.nan)
    return out


def eval_p(a, res_out):
    rows, res = read_p(a)
    burst = np.array([int(r['item']) for r in rows])
    u = np.array([num(r['u_log2']) for r in rows])
    D = np.array([num(r['D_px']) for r in rows])
    p11 = np.array([num(r['p_merged11']) for r in rows])
    nerr = sum(1 for q in res if 'err' in q)
    print(f'\n== P: {len(rows)} frames, {len(np.unique(burst))} bursts, {nerr} read errors')
    for q in res:
        if 'err' in q:
            print('  error:', q['err'])
            break
    key = 'mean' if a.score == 'mean' else 'q25'
    nn = np.array([-q.get(key, math.nan) for q in res])  # larger = sharper
    s1 = s1_of(a, rows)
    stats = {'network': nn, 'merged11': p11}
    if np.isfinite(s1).any():
        stats['S1'] = s1
    print(f'{"stat":9s} {"n":>4s} rho_wb  pacc (pairs)    pacc_s  auc12')
    mt = {}
    for k, s in stats.items():
        mt[k] = metrics(s, u, D, burst)
        m = mt[k]
        print(
            f'{k:9s} {m["n"]:4d} {m["rho_wb"]:+.3f}  {m["pacc"]:.3f} ({m["npairs"]:4d})  {m["pacc_s"]:.3f}   {m["auc12"]:.3f}'
        )
    print(f'(5p baselines on the same pairs: merged11 {M11_PACC}, S1 {S1_PACC})')
    out = {'n': len(rows), 'bursts': len(np.unique(burst)), 'errors': nerr, 'metrics': mt}
    ok = np.isfinite(nn)
    if ok.sum() < 8:
        print('too few readings for the bootstrap and the combination')
        res_out['P'] = out
        return out
    B = a.boot

    def pair_diff(other):
        def fn(ix, lab):
            return metrics(nn[ix], u[ix], D[ix], lab)['pacc'] - metrics(other[ix], u[ix], D[ix], lab)['pacc']

        d = metrics(nn, u, D, burst)['pacc'] - metrics(other, u, D, burst)['pacc']
        return d, ci(boot(fn, burst, B))

    d11, c11 = pair_diff(p11)
    out['pacc_diff_vs_m11'] = [d11, *c11]
    print(f'network - merged11 pacc {d11:+.3f} CI [{c11[0]:+.3f}, {c11[1]:+.3f}]')
    nn_ci = ci([metrics(nn[ix], u[ix], D[ix], lab)['pacc'] for ix, lab in _draws(burst, B)])
    out['pacc_ci'] = list(nn_ci)
    print(f'network pacc {mt["network"]["pacc"]:.3f} CI [{nn_ci[0]:.3f}, {nn_ci[1]:.3f}]')
    d1 = c1 = None
    if 'S1' in stats:
        d1, c1 = pair_diff(s1)
        out['pacc_diff_vs_s1'] = [d1, *c1]
        print(f'network - S1 pacc {d1:+.3f} CI [{c1[0]:+.3f}, {c1[1]:+.3f}]')
    # combination: LOBO logistic y = [D < 3 px] on merged11 (+ S1) with and without the burst-centred network score
    y = (D < 3).astype(float)
    cen = centred(nn, burst)
    cols = [logit(p11)] + ([centred(s1, burst)] if 'S1' in stats else [])
    okc = np.isfinite(cen) & np.all([np.isfinite(c) for c in cols], 0)
    X0 = np.stack([np.ones(okc.sum())] + [c[okc] for c in cols], 1)
    X1 = np.concatenate([X0, cen[okc][:, None]], 1)
    bo, uo, Do, yo = burst[okc], u[okc], D[okc], y[okc]
    s0, s1b = lobo(X0, yo, bo), lobo(X1, yo, bo)

    def fnc(ix, lab):
        return metrics(s1b[ix], uo[ix], Do[ix], lab)['pacc'] - metrics(s0[ix], uo[ix], Do[ix], lab)['pacc']

    dc = metrics(s1b, uo, Do, bo)['pacc'] - metrics(s0, uo, Do, bo)['pacc']
    cc = ci(boot(fnc, bo, B))
    out['combo_pacc_gain'] = [dc, *cc]
    print(
        f'combination (LOBO, merged11{" + S1" if "S1" in stats else ""} + network) pacc gain {dc:+.3f} CI [{cc[0]:+.3f}, {cc[1]:+.3f}]'
    )
    out['verdict_p'] = verdict_p(mt['network']['pacc'], d1, c1, dc, cc)
    print('P verdict:', out['verdict_p'])
    for nm, lo, hi in BANDS:
        m = np.array([(q.get('iso', math.nan) >= lo) and (q.get('iso', math.nan) < hi) for q in res])
        if m.sum() > 5:
            e = metrics(nn[m], u[m], D[m], burst[m])
            print(
                f'  {nm}: {m.sum()} frames, network pacc {e["pacc"]:.3f} ({e["npairs"]} pairs), pacc_s {e["pacc_s"]:.3f}'
            )
    res_out['P'] = out
    return out


def _draws(burst, B, seed=15):
    """(index, relabelled burst) of B bootstrap draws"""
    rng = np.random.default_rng(seed)
    ub = np.unique(burst)
    by = {b: np.where(burst == b)[0] for b in ub}
    for _ in range(B):
        pick = rng.choice(ub, len(ub), replace=True)
        yield (
            np.concatenate([by[b] for b in pick]),
            np.concatenate([np.full(len(by[b]), k) for k, b in enumerate(pick)]),
        )


def verdict_p(pacc, d_s1, c_s1, d_combo, c_combo):
    """go / kill on P by the design's section 5.5 (the second kill clause, 'beats S1 only where nothing is new', is not scored)"""
    go = (pacc >= S1_PACC and d_s1 is not None and c_s1[0] > -0.03) or (d_combo >= 0.02 and c_combo[0] > 0)
    kill = pacc < 0.80 or (d_s1 is not None and c_s1[1] < 0 and d_combo < 0.01 and c_combo[0] <= 0 <= c_combo[1])
    return 'GO (P part)' if go and not kill else 'KILL' if kill else 'neither go nor kill (grey zone)'


# ------------------------------------------------------------------------------------------------------------------
# sets G and N (a table of graded frames)


def read_table(a, table):
    from field import rawcrop

    tasks, rows, missing = [], [], 0
    for r in csv.DictReader(open(table, newline='')):
        try:
            path = frame_paths(a.raws, r['path'])
        except FileNotFoundError:  # a frame whose card is not mounted: left out, counted
            missing += 1
            continue
        rows.append(r)
        inf = rawcrop.info(path)
        cl, ct, _cw, _ch = inf['crop']
        w, h = num(r.get('box_w')), num(r.get('box_h'))
        side = int(max(256, min(768, max(w, h)))) if not (math.isnan(w) or math.isnan(h)) else 256
        tasks.append(
            {
                'onnx': a.onnx,
                'path': path,
                'x0': cl + num(r['box_cx']) - side / 2,
                'y0': ct + num(r['box_cy']) - side / 2,
                'side': side,
            }
        )
    if missing:
        print(f'  {missing} table rows left out: RAW file not found')
    if a.limit:
        tasks, rows = tasks[: a.limit], rows[: a.limit]
    return rows, run_jobs(tasks, a.jobs)


def eval_table(a, name, table, res_out, pooled):
    rows, res = read_table(a, table)
    key = 'mean' if a.score == 'mean' else 'q25'
    nn = np.array([-q.get(key, math.nan) for q in res])
    p = np.array([num(r.get('p')) for r in rows])
    y = np.array([1 if r['grade'] == 'sharp' else 0 for r in rows])
    iso = np.array([q.get('iso', num(r.get('iso'))) for r, q in zip(rows, res)])
    ids = {}
    burst = np.array([ids.setdefault(r['burst'], len(ids)) for r in rows])
    print(
        f'\n== {name}: {len(rows)} frames, {len(np.unique(burst))} bursts, sharp {int(y.sum())}, {sum(1 for q in res if "err" in q)} read errors'
    )
    out = {'n': len(rows)}
    if pooled:  # G: AUC per ISO band and pooled, paired difference to merged11
        for nm, lo, hi in (('pooled', 0, 1e9), *BANDS):
            m = (iso >= lo) & (iso < hi) & np.isfinite(nn) & np.isfinite(p)
            if m.sum() < 10 or len(np.unique(y[m])) < 2:
                continue

            def fn(ix, lab, m=m):
                ii = ix[m[ix]]
                return auc(nn[ii], y[ii]) - auc(p[ii], y[ii])

            d = auc(nn[m], y[m]) - auc(p[m], y[m])
            c = ci(boot(fn, burst, a.boot))
            out[nm] = {
                'n': int(m.sum()),
                'auc_nn': auc(nn[m], y[m]),
                'auc_m11': auc(p[m], y[m]),
                'diff': d,
                'ci': list(c),
            }
            print(
                f'  {nm:14s} n {m.sum():4d}: AUC network {out[nm]["auc_nn"]:.3f}, merged11 {out[nm]["auc_m11"]:.3f}, diff {d:+.3f} CI [{c[0]:+.3f}, {c[1]:+.3f}]'
            )
        bad = [nm for nm, _lo, _hi in BANDS if nm in out and out[nm]['diff'] < -0.01]
        out['regression_bands'] = bad
        print('  G check (no band more than 0.01 below merged11):', 'FAIL ' + ', '.join(bad) if bad else 'pass')
    else:  # N: within-burst binary pair accuracy
        fin = np.isfinite(nn) & np.isfinite(p)  # the same pairs for both scores

        def pa(s, ix, lab):
            c = n = 0.0
            for b in np.unique(lab):
                jj = ix[lab == b]
                for i in range(len(jj)):
                    for j in range(i + 1, len(jj)):
                        if y[jj[i]] == y[jj[j]] or not (
                            np.isfinite(s[jj[i]]) and np.isfinite(s[jj[j]]) and fin[jj[i]] and fin[jj[j]]
                        ):
                            continue
                        n += 1
                        x = (s[jj[i]] - s[jj[j]]) * (y[jj[i]] - y[jj[j]])
                        c += 1.0 if x > 0 else 0.5 if x == 0 else 0.0
            return c / n if n else math.nan

        allx, alll = np.arange(len(rows)), burst
        out['pacc_nn'], out['pacc_m11'] = pa(nn, allx, alll), pa(p, allx, alll)
        c = ci(boot(lambda ix, lab: pa(nn, ix, lab) - pa(p, ix, lab), burst, a.boot))
        out['diff'], out['ci'] = out['pacc_nn'] - out['pacc_m11'], list(c)
        print(
            f'  within-burst sharp-vs-rest pair accuracy: network {out["pacc_nn"]:.3f}, merged11 {out["pacc_m11"]:.3f}, diff {out["diff"]:+.3f} CI [{c[0]:+.3f}, {c[1]:+.3f}]'
        )
    res_out[name] = out


def main():
    data = os.environ.get('MAGPIE_DATA', os.path.join(os.path.dirname(REPO), 'magpie-data'))
    scr = os.path.join(data, '_scratch')
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--onnx', required=True, help='model.onnx from train.py (or linear.npz of linear_control.py)')
    ap.add_argument('--out', required=True, help='folder for eval.json')
    ap.add_argument('--raws', default=os.environ.get('MAGPIE_RAWS', ''))
    ap.add_argument('--pair-set', default=os.path.join(data, 'pair-sets', 'rate-2026-10.json'))
    ap.add_argument('--frames-u', default=os.path.join(scr, 'r1-weights', 'frames_u.csv'))
    ap.add_argument('--picks', default=os.path.join(scr, 'pair-check', 'picks-4.csv'))
    ap.add_argument(
        '--s1-csv',
        default=os.path.join(scr, 'alias-meter', 'frames.csv'),
        help='Alias Meter run frames.csv (S1 baseline), optional',
    )
    ap.add_argument(
        '--g-table',
        default=os.path.join(scr, 'nn-design', 'tables', 'G.csv'),
        help='graded 854-set table (docstring); built by build_tables.py',
    )
    ap.add_argument(
        '--n-table',
        default=os.path.join(scr, 'nn-design', 'tables', 'N.csv'),
        help='graded near-miss table; built by build_tables.py',
    )
    ap.add_argument('--score', choices=('mean', 'q25'), default='mean')
    ap.add_argument('--boot', type=int, default=500)
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--limit', type=int, default=0, help='plumbing smoke: first N frames of each set')
    a = ap.parse_args()
    if not a.raws:
        raise SystemExit('set MAGPIE_RAWS (source <magpie-data>/agent-env.sh) or pass --raws')
    os.makedirs(a.out, exist_ok=True)
    res = {
        'onnx': os.path.basename(a.onnx),
        'score': a.score,
        'note': 'labels are HUMAN (Pair Rating picks, the 854 and near-miss grades)',
    }
    eval_p(a, res)
    if a.g_table and os.path.exists(a.g_table):
        eval_table(a, 'G', a.g_table, res, True)
    if a.n_table and os.path.exists(a.n_table):
        eval_table(a, 'N', a.n_table, res, False)
    with open(os.path.join(a.out, 'eval.json'), 'w') as fh:
        json.dump(res, fh, indent=1)
    print('\nwrote', os.path.join(a.out, 'eval.json'))


if __name__ == '__main__':
    main()
