# SPDX-License-Identifier: GPL-3.0-or-later
"""Breakthrough push, idea agent B: shared scoring of a one-click long run (RESEARCH, THROWAWAY; not imported by the
runtime). Reads the round 3 run records (results3.pkl: truth, visibility, the H3 baseline) and a method pickle of
{(burst, target): {config: P (n, 2) full px, NaN when no point}} and prints the round 3 report: hit@1 / hit@3 (error
below 1 % / 3 % of the image width), box tolerance (0.25 x box diagonal on the bursts with a box target), median
error, paired gain over H3 with a burst bootstrap 95 % CI (2000 draws), per-burst signs, LOBO and in-sample config
picks, first-loss survival, never-lost share and recovery within 5 frames after an occlusion episode. All truth is
the user's own labels (src user and prop_ok); no agent labels."""

import os
import pickle
import sys

import numpy as np

BASE = 'H3_r4_b4_n3_s32'  # the H3 baseline of every paired difference
LOST_AT = 3.0  # % width
REC_WITHIN = 5  # frames
BOOT = 2000


def load_runs(root3):
    """-> the 19 round 3 run records (list of dicts) with the H3 baseline P under m[BASE]"""
    with open(os.path.join(root3, 'results3.pkl'), 'rb') as f:
        return pickle.load(f)


def rows_of(runs):
    """-> (burst id per row, run index, frame index, truth (N, 2), width, box diagonal (NaN without box), visible mask,
    occluded mask) of every scored row: visible truth rows after the seed, plus the occluded truth rows"""
    B, RI, FI, T, W, D, V = [], [], [], [], [], [], []
    boxes = {}
    for r in runs:
        if r['kind'] == 'box':
            boxes[r['burst']] = {
                int(f): r['truthbox'][j] for j, f in enumerate(r['frames']) if np.isfinite(r['truthbox'][j]).all()
            }
    for i, r in enumerate(runs):
        n = len(r['frames'])
        tb = boxes.get(r['burst'])
        for j in range(1, n):
            if not r['lab'][j]:
                continue
            B.append(r['burst'])
            RI.append(i)
            FI.append(j)
            T.append(r['truth'][j])
            W.append(r['w'])
            V.append(bool(r['vis'][j]))
            bx = tb.get(int(r['frames'][j])) if tb is not None else None
            if bx is not None:
                D.append(float(np.hypot(bx[2] - bx[0], bx[3] - bx[1])))
            else:
                D.append(np.nan)
    return (
        np.array(B),
        np.array(RI),
        np.array(FI),
        np.array(T, float),
        np.array(W, float),
        np.array(D, float),
        np.array(V),
    )


def errors(runs, rows, getP):
    """-> error in % width per row (NaN when the method has no point) for getP(run) -> P (n, 2)"""
    B, RI, FI, T, W, D, V = rows
    E = np.full(len(B), np.nan)
    for i, r in enumerate(runs):
        P = getP(r)
        if P is None:
            continue
        m = RI == i
        p = P[FI[m]]
        E[m] = np.hypot(p[:, 0] - T[m, 0], p[:, 1] - T[m, 1]) / W[m] * 100
    return E


def _hit(E, t):
    return float(np.mean(np.nan_to_num(E, nan=1e9) < t) * 100)


def stats(E, rows, mask):
    """-> dict of hit1, hit3, med, boxtol (NaN when no box rows) over the rows in mask"""
    B, RI, FI, T, W, D, V = rows
    e = E[mask]
    out = dict(hit1=_hit(e, 1.0), hit3=_hit(e, 3.0), med=float(np.nanmedian(e)) if np.isfinite(e).any() else np.nan)
    bm = mask & np.isfinite(D)
    if bm.any():
        eb = np.nan_to_num(E[bm], nan=1e9) * W[bm] / 100
        out['boxtol'] = float(
            np.mean((eb < 0.25 * D[bm]) | (eb < 0.03 * W[bm])) * 100
        )  # hit within 3 % or the box tolerance
    else:
        out['boxtol'] = np.nan
    return out


def boot_pairs(rows, EA, EB, mask, seed=1):
    """-> (est, lo, hi) of hit3 gain A minus B and of hit1 gain, burst bootstrap over the bursts in mask"""
    B = rows[0]
    bursts = sorted(set(B[mask]))
    idx = {b: np.flatnonzero(mask & (B == b)) for b in bursts}
    rng = np.random.default_rng(seed)
    out = {}
    for t, key in ((3.0, 'hit3'), (1.0, 'hit1')):
        est = _hit(EA[mask], t) - _hit(EB[mask], t)
        d = np.empty(BOOT)
        for i in range(BOOT):
            pick = rng.choice(len(bursts), len(bursts), replace=True)
            ii = np.concatenate([idx[bursts[k]] for k in pick])
            d[i] = _hit(EA[ii], t) - _hit(EB[ii], t)
        out[key] = (est, float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5)))
    return out


def boot_ci(rows, E, mask, t=3.0, seed=1):
    """-> (est, lo, hi) of hit@t over mask with a burst bootstrap"""
    B = rows[0]
    bursts = sorted(set(B[mask]))
    idx = {b: np.flatnonzero(mask & (B == b)) for b in bursts}
    rng = np.random.default_rng(seed)
    d = np.empty(BOOT)
    for i in range(BOOT):
        pick = rng.choice(len(bursts), len(bursts), replace=True)
        ii = np.concatenate([idx[bursts[k]] for k in pick])
        d[i] = _hit(E[ii], t)
    return _hit(E[mask], t), float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))


def signs(rows, EA, EB, mask, t=3.0):
    B = rows[0]
    n = [0, 0, 0]
    per = {}
    for b in sorted(set(B[mask])):
        m = mask & (B == b)
        d = _hit(EA[m], t) - _hit(EB[m], t)
        per[b] = d
        n[0 if d > 1e-9 else (1 if d < -1e-9 else 2)] += 1
    return '%d+/%d-/%d=' % tuple(n), per


def _key(E, rows, mask):
    s = stats(E, rows, mask)
    return (round(s['hit3'], 6), round(s['hit1'], 6), -round(np.nan_to_num(s['med'], nan=1e9), 6))


def lobo(rows, EC, vis):
    """EC: {config: E}. -> (E of the held-out picks, {burst: config}, in-sample config)"""
    B = rows[0]
    names = list(EC)
    bursts = sorted(set(B))
    EL = np.full(len(B), np.nan)
    picks = {}
    for b in bursts:
        tr = vis & (B != b)
        best = max(names, key=lambda c: _key(EC[c], rows, tr))
        picks[b] = best
        EL[B == b] = EC[best][B == b]
    ins = max(names, key=lambda c: _key(EC[c], rows, vis))
    return EL, picks, ins


def survival(runs, rows, E):
    """-> (median visible frames before the first error >= LOST_AT over runs, share of runs never lost %)"""
    B, RI, FI, T, W, D, V = rows
    surv, never = [], []
    for i in range(len(runs)):
        m = (RI == i) & V
        e = np.nan_to_num(E[m], nan=1e9)
        bad = np.flatnonzero(e >= LOST_AT)
        surv.append(len(e) if len(bad) == 0 else int(bad[0]))
        never.append(len(bad) == 0)
    return float(np.median(surv)), float(np.mean(never) * 100), np.array(never)


def episodes(runs, rows):
    """-> list of (run index, first visible frame index after an occlusion episode) over all runs"""
    out = []
    for i, r in enumerate(runs):
        occ = False
        for j in range(1, len(r['frames'])):
            if not r['lab'][j]:
                continue
            if not r['vis'][j]:
                occ = True
            elif occ:
                out.append((i, j))
                occ = False
    return out


def recovery(runs, rows, E, eps):
    """-> share of episodes recovered (an error below LOST_AT on a visible row at most REC_WITHIN frames after the first
    visible row) %"""
    B, RI, FI, T, W, D, V = rows
    rec = []
    for i, j in eps:
        m = (RI == i) & V & (FI >= j) & (FI < j + REC_WITHIN)
        e = np.nan_to_num(E[m], nan=1e9)
        rec.append(bool((e < LOST_AT).any()))
    return float(np.mean(rec) * 100) if rec else np.nan, np.array(rec)


def report(runs, methods, out=sys.stdout, fams=None):
    """methods: {name: {(burst, target): P or {config: P}}}; a dict of configs is a family (LOBO + in-sample picks),
    a plain P is a single config. Prints the report; returns {column: E}."""
    rows = rows_of(runs)
    B, RI, FI, T, W, D, V = rows
    vis = V
    eps = episodes(runs, rows)
    print(
        f'rows: {int(vis.sum())} visible, {int((~vis).sum())} occluded; {len(runs)} runs; {len(eps)} occlusion episodes',
        file=out,
    )
    EH = errors(runs, rows, lambda r: r['m'][BASE][0])
    cols = {'H3': EH}
    picks_txt = []
    for name, res in methods.items():
        sample = next(iter(res.values()))
        if isinstance(sample, dict):
            cfgs = sorted({c for v in res.values() for c in v})
            EC = {}
            for c in cfgs:
                EC[c] = errors(runs, rows, lambda r, c=c: res.get((r['burst'], r['target']), {}).get(c))
            EL, picks, ins = lobo(rows, EC, vis)
            cols[name + '[L]'] = EL
            cols[name + '[i]'] = EC[ins]
            picks_txt.append(
                f'{name}: {len(cfgs)} configs; in-sample {ins}; LOBO picks '
                + ', '.join(f'{b}:{c}' for b, c in picks.items())
            )
            for c in cfgs:
                cols[name + ':' + c] = EC[c]
        else:
            cols[name] = errors(runs, rows, lambda r: res.get((r['burst'], r['target'])))
    for t in picks_txt:
        print(t, file=out)
    print(
        '\n== long run, visible rows: hit@1 / hit@3 [CI] / median % / boxtol % | paired vs H3: d hit@3 [CI] signs; d hit@1 [CI] | survival med / never-lost % | recovery %',
        file=out,
    )
    for name, E in cols.items():
        s = stats(E, rows, vis)
        h3 = boot_ci(rows, E, vis)
        line = f'{name:36s} {s["hit1"]:5.1f} / {h3[0]:5.1f} [{h3[1]:.1f}, {h3[2]:.1f}] / {s["med"]:5.2f} / {s["boxtol"]:5.1f}'
        if name != 'H3':
            bp = boot_pairs(rows, E, EH, vis)
            sg, _ = signs(rows, E, EH, vis)
            line += f' | {bp["hit3"][0]:+5.1f} [{bp["hit3"][1]:+.1f}, {bp["hit3"][2]:+.1f}] {sg}; {bp["hit1"][0]:+5.1f} [{bp["hit1"][1]:+.1f}, {bp["hit1"][2]:+.1f}]'
        else:
            line += ' |' + ' ' * 48
        sv = survival(runs, rows, E)
        rc = recovery(runs, rows, E, eps)
        line += f' | {sv[0]:4.1f} / {sv[1]:4.1f} | {rc[0]:4.1f}'
        print(line, file=out)
    print('\n== per burst hit@3 % (visible rows)', file=out)
    bursts = sorted(set(B))
    print(' ' * 36 + ' '.join(f'{b[:10]:>10s}' for b in bursts), file=out)
    for name, E in cols.items():
        if ':' in name and not name.endswith('[L]'):
            continue
        print(f'{name:36s} ' + ' '.join(f'{_hit(E[vis & (B == b)], 3.0):10.1f}' for b in bursts), file=out)
    return cols
