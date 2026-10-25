# PROTOTYPE, not runtime code (eagle 2026-10-25, signal gate)
"""Signal gate on the 2026-10-25 stack card, from the stored per-frame outputs (no decode).

Labels: per stack the Burst Octaves peak frame(s) (analysis-scripts/stackcard/labels.json, key x0_bl_rel; owner-endorsed reference,
NOT per-frame owner ratings). sharp = the peak frames; soft = frames at least 4 after the last peak frame.

The gate (shared, one statistic): z_f, the detection SNR of the structure the two green planes share in the fine band
[0.08, 0.25] cycles per sensor px over the whole target window (field/emptytarget.py; stored as tdf = log10 max(z_f, 0.3)).
Null: N(0, 1) under independent plane noise (derived SD kappa sigma^2 sqrt(nb) / N; checked: sd 0.92-0.98 on synthetic noise,
proto 2026-10-25-sg-null.py). A reading counts only when z_f >= Z_GATE = 3 (one-sided false-alarm rate 0.13 % per target under
pure noise; the same K_SD = 3 the Empty Target uses). Frames whose tdf is at the floor (z_f <= 0.3) fail.

Readings (sharpness sign: larger = sharper):
  EW    RAW Edge Width, -log2 ew_s, when ew_state is edge or texture (the shipped reading)
  EWg   EW and z_f >= 3
  RD    RAW Detail lum_z2_log10 (shipped, always present)
  RDg   RD and z_f >= 3 (shared gate)
  RDo   RD and its own null: z_B2 / kappa_Hann >= 3, kappa_Hann = 1.944 (z_B2 = 10^lum_z2_log10; null sd 1.8-2.0 checked)
  EWx   optional: a recomputed reading from --extra (JSON per stack: {stack: {frame_i: {key: value}}}), e.g. EW with the core detected
        on R / B (proto 2026-10-25-sg-recompute.py); EWxg the same with the gate
  BO    Burst Octaves bl_rel (reference), CUT Spectral Cutoff raw_cut, BE Box Edges fa_tile75

usage: .venv/bin/python notes/eagle/proto/2026-10-25-sg-eval.py --scores DIR --labels labels.json --stacks stacks.csv [--extra J]"""

import argparse
import csv
import glob
import json
import math
import os
import sys

import numpy as np

Z_GATE = 3.0
KAPPA_HANN = 1.944
SOFT_AFTER = 4
N_BOOT = 400
BANDS = (('<1600', lambda i: i < 1600), ('1600-5000', lambda i: 1600 <= i <= 5000), ('>=6400', lambda i: i >= 6400))


def fnum(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def scenes_of(rows):
    """falloff_card.scenes_of, copied (research scripts are not imported across folders): new scene when ISO drops x4 or fd moves 3 %"""
    out, n, prev = {}, -1, None
    for r in rows:
        iso, fd = float(r['iso']), float(r['fd_first_mm'])
        if prev is None or iso * 4.0 <= prev[0] or abs(fd - prev[1]) / prev[1] > 0.03:
            n += 1
        out[int(r['stack'])] = f'S{n}'
        prev = (iso, fd)
    return out


EXTRA_KEYS = []


def load(a):
    lab = json.load(open(a.labels))['x0_bl_rel']['stacks']
    sc = scenes_of(list(csv.DictReader(open(a.stacks))))
    extra = json.load(open(a.extra)) if a.extra else {}
    EXTRA_KEYS[:] = sorted({k for v in extra.values() for fr in v.values() for k in fr})
    stacks = []
    for fn in sorted(glob.glob(os.path.join(a.scores, '*.json'))):
        d = json.load(open(fn))
        st = str(int(d['stack']))
        if st not in lab:
            continue
        pk = lab[st]['frames']
        frames = []
        for f in d['frames']:
            ft, pr = f.get('feats') or {}, f.get('pair') or {}
            tdf = fnum(pr.get('tdf'))
            zf = 10**tdf if tdf is not None else None
            ok_ew = ft.get('ew_state') in ('edge', 'texture') and fnum(ft.get('ew_s'))
            ew = -math.log2(ft['ew_s']) if ok_ew else None
            rd = fnum(ft.get('lum_z2_log10'))
            gate = zf is not None and zf >= Z_GATE
            r = dict(i=f['i'], zf=zf, gate=gate, EW=ew, EWg=ew if gate else None, RD=rd, RDg=rd if gate else None,
                     RDo=rd if (rd is not None and 10**rd / KAPPA_HANN >= Z_GATE) else None,
                     BO=fnum(pr.get('bl_rel')), CUT=fnum(ft.get('raw_cut')), BE=fnum(pr.get('fa_tile75')),
                     pinned=ok_ew and abs(ft['ew_s'] - 0.4) < 1e-9)  # fmt: skip
            x = (extra.get(st) or {}).get(str(f['i']))
            for kx in EXTRA_KEYS:  # every extra reading, and its gated copy (suffix g)
                v = None if x is None else x.get(kx)
                r[kx] = v
                r[kx + 'g'] = v if gate else None
            frames.append(r)
        stacks.append(dict(st=st, iso=int(d['iso']), scene=sc[int(st)], peak=pk, last=max(pk), frames=frames))
    return stacks


def rank(v):
    v = np.asarray(v, float)
    o = np.argsort(v, kind='mergesort')
    r = np.empty(len(v))
    r[o] = np.arange(len(v))
    for x in np.unique(v):  # mid-ranks for ties
        m = v == x
        r[m] = r[m].mean()
    return r


def spearman(a, b):
    ra, rb = rank(a), rank(b)
    ra -= ra.mean()
    rb -= rb.mean()
    den = math.sqrt(float((ra**2).sum() * (rb**2).sum()))
    return float((ra * rb).sum() / den) if den > 0 else float('nan')


def auc(pos, neg):
    """P(pos > neg) + 0.5 P(tie), Mann-Whitney"""
    if not len(pos) or not len(neg):
        return float('nan')
    r = rank(np.concatenate([pos, neg]))
    n1, n0 = len(pos), len(neg)
    return (
        float((r[:n1].sum() + n1 - n1 * (n1 + 1) / 2 - 0 * n0) / (n1 * n0))
        if False
        else float((r[:n1].sum() - n1 * (n1 - 1) / 2) / (n1 * n0))
    )


def rebound(st, key, min_n):
    """magpie's tail rebound: on frames from the BO peak on that have a reading: (mean of the last 3 - worst) / (first - worst)"""
    ser = [f[key] for f in st['frames'] if f['i'] >= st['last'] and f[key] is not None]
    if len(ser) < min_n:
        return None
    top, worst, tail = ser[0], min(ser), sum(ser[-3:]) / 3
    return (tail - worst) / (top - worst) if top > worst else None


def per_stack(st, key):
    have = [f for f in st['frames'] if f[key] is not None]
    sp = None
    both = [f for f in have if f['BO'] is not None]
    if len(both) >= 5:
        sp = spearman([f[key] for f in both], [f['BO'] for f in both])
    pkd = None
    if (
        have
    ):  # ties at the maximum (a censored floor reading) share the credit: the expected hit under random tie-breaking
        top = max(f[key] for f in have)
        best = [f['i'] for f in have if f[key] >= top - 1e-12]
        pkd = float(np.mean([min(abs(b - p) for p in st['peak']) <= 1 for b in best]))
    sharp = [f for f in st['frames'] if f['i'] in st['peak']]
    soft = [f for f in st['frames'] if f['i'] >= st['last'] + SOFT_AFTER]
    return dict(sp=sp, pkd=pkd, sharp=sharp, soft=soft)


def pooled_auc(stacks, key, missing_soft):
    """sharp vs soft AUC pooled over the stacks. missing_soft False: frames with a reading only; True: a frame with no reading
    ranks below every reading (no fine detail = soft)"""
    pos, neg = [], []
    for st in stacks:
        for f in st['frames']:
            lab = 1 if f['i'] in st['peak'] else (0 if f['i'] >= st['last'] + SOFT_AFTER else None)
            if lab is None:
                continue
            v = f[key]
            if v is None:
                if not missing_soft:
                    continue
                v = -1e9
            (pos if lab else neg).append(v)
    return auc(np.array(pos), np.array(neg)), len(pos), len(neg)


def boot_ci(stacks, fn, rng, n=N_BOOT):
    vals = []
    for _ in range(n):
        smp = [stacks[k] for k in rng.integers(0, len(stacks), len(stacks))]
        v = fn(smp)
        if v == v:
            vals.append(v)
    return (float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))) if vals else (math.nan, math.nan)


def table(stacks, keys, rng, title):
    print(f'\n### {title} ({len(stacks)} stacks)\n')
    print(
        '| reading | rebound med (n stacks, >=8 pts) | rebound >60 % | Spearman vs BO med (n) | peak within 1 of BO (ties shared) | AUC read-only [95 % CI] (n sharp/soft) | AUC no-reading=soft [95 % CI] | in-focus lose reading | soft no reading |'
    )
    print('|---|---|---|---|---|---|---|---|---|')
    for k in keys:
        reb = [r for r in (rebound(s, k, 8) for s in stacks) if r is not None]
        ps = [per_stack(s, k) for s in stacks]
        sps = [p['sp'] for p in ps if p['sp'] is not None and p['sp'] == p['sp']]
        pk = [p['pkd'] for p in ps if p['pkd'] is not None]
        a1, n1, n0 = pooled_auc(stacks, k, False)
        c1 = boot_ci(stacks, lambda s: pooled_auc(s, k, False)[0], rng)
        a2, m1, m0 = pooled_auc(stacks, k, True)
        c2 = boot_ci(stacks, lambda s: pooled_auc(s, k, True)[0], rng)
        sh = [f for p in ps for f in p['sharp']]
        so = [f for p in ps for f in p['soft']]
        lose = sum(f[k] is None for f in sh)
        nore = sum(f[k] is None for f in so)
        med = lambda v: float(np.median(v)) if v else float('nan')  # noqa: E731
        print(
            f'| {k} | {med(reb):.2f} ({len(reb)}) | {sum(r > 0.6 for r in reb)} | {med(sps):+.2f} ({len(sps)}) | {sum(pk):.1f}/{len(pk)} | '
            f'{a1:.3f} [{c1[0]:.3f}, {c1[1]:.3f}] ({n1}/{n0}) | {a2:.3f} [{c2[0]:.3f}, {c2[1]:.3f}] ({m1}/{m0}) | {lose}/{len(sh)} | {nore}/{len(so)} |'
        )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scores', required=True)
    ap.add_argument('--labels', required=True)
    ap.add_argument('--stacks', required=True)
    ap.add_argument('--extra', default='')
    ap.add_argument('--only', default='', help='comma list of stacks (e.g. the recompute sample)')
    a = ap.parse_args()
    stacks = load(a)
    if a.only:
        keep = set(a.only.split(','))
        stacks = [s for s in stacks if s['st'] in keep]
    keys = ['EW', 'EWg', 'RD', 'RDg', 'RDo', 'BO', 'CUT']
    for kx in EXTRA_KEYS:
        keys += [kx, kx + 'g']
    rng = np.random.default_rng(25)
    table(stacks, keys, rng, 'all bands')
    for name, f in BANDS:
        sub = [s for s in stacks if f(s['iso'])]
        if sub:
            table(sub, keys, rng, f'ISO {name}')
    # gate facts
    pinned = [(s['st'], f['i'], f['gate']) for s in stacks for f in s['frames'] if f['pinned']]
    print(f'\nEW pinned at 0.40 px: {len(pinned)} frames, gate passes on {sum(g for *_, g in pinned)}')
    sh = [f for s in stacks for f in s['frames'] if f['i'] in s['peak']]
    print(
        'in-focus z_f min / q10 / median:',
        np.round(np.percentile([f['zf'] for f in sh if f['zf'] is not None], [0, 10, 50]), 1),
        'n',
        len(sh),
        'missing zf',
        sum(f['zf'] is None for f in sh),
    )


if __name__ == '__main__':
    main()
