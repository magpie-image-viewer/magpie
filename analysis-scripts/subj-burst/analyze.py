# throwaway spike, 2026-10-15 (subj-burst). Metrics of A (per-frame subject) against B (per-burst subject).
"""Reads run*.jsonl of run_ab.py (all pieces of a set), the human labels of G / N (grade) and P (picks-5.csv),
prints AUC, pair accuracy, agreement, shape-change counts and burst-level bootstrap CIs (2000 resamples, paired
B - A), and writes the failure-example overlays. numpy + pandas + PIL only."""

import csv
import glob
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import common as C  # noqa: E402

RNG = np.random.default_rng(20261015)
NB = 2000
TRUSTED = ('pr3-png', 'pr4-png', 'pr5-png', 'pr6-png')


def auc(score, pos):
    """rank AUC of score for pos (bool); ties half; NaN when a class is empty"""
    score, pos = np.asarray(score, float), np.asarray(pos, bool)
    n1, n0 = pos.sum(), (~pos).sum()
    if n1 == 0 or n0 == 0:
        return np.nan
    order = np.argsort(score, kind='mergesort')
    s = score[order]
    r = np.empty(len(s))
    i = 0
    while i < len(s):
        j = i
        while j + 1 < len(s) and s[j + 1] == s[i]:
            j += 1
        r[i : j + 1] = (i + j) / 2 + 1
        i = j + 1
    rk = np.empty(len(s))
    rk[order] = r
    return (rk[pos].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)


def load_runs(name):
    """frame table of a set: one row per measured frame with A and B results"""
    rows, bursts = [], []
    for fn in sorted(glob.glob(os.path.join(C.OUT, f'run{name}*.jsonl'))):
        for line in open(fn):
            o = json.loads(line)
            bursts.append(o)
            if 'A' not in o or 'B' not in o or 'frames' not in o.get('A', {}) or 'frames' not in o.get('B', {}):
                continue
            for f, a in o['A']['frames'].items():
                b = o['B']['frames'].get(f, {})
                rows.append(
                    dict(
                        set=name,
                        burst=o['key'],
                        file=f,
                        seed=(f == o['A']['frames'] and False),
                        a=a,
                        b=b,
                        seed_i=o['seed_i'],
                    )
                )
    return rows, bursts


def frame_df(name):
    rows, bursts = load_runs(name)
    d = C.load_set(name)
    lab = {(r['burst'], r['file']): r for r in d.to_dict('records')}
    # the set's burst keys of load_set and of C.bursts agree except G's split bursts
    out = []
    for r in rows:
        a, b = r['a'], r['b']
        l = None
        for key in (r['burst'], r['burst'].split('#')[0]):
            l = lab.get((key, r['file']))
            if l:
                break
        if l is None:
            continue
        out.append(
            dict(
                set=name,
                burst=r['burst'],
                file=r['file'],
                iso=l['iso'],
                grade=l['grade'],
                item=l.get('item'),
                a_p=a.get('p'),
                b_p=b.get('p'),
                a_src=a.get('src'),
                b_src=b.get('src'),
                a_level=a.get('level'),
                b_level=b.get('level'),
                a_zone=a.get('zone'),
                b_zone=b.get('zone'),
                a_mask=a.get('mask'),
                b_mask=b.get('mask'),
                a_box=a.get('box'),
                b_box=b.get('box'),
                a_how=a.get('how'),
                b_how=b.get('how'),
                a_sbox=a.get('sbox'),
                cached_p=l['a_p'],
                path=None,
            )
        )
    return pd.DataFrame(out), bursts


def boot(fn, units, nb=NB):
    """fn(list of unit indices) -> tuple of stats; resample units with replacement -> (point, lo, hi) per stat"""
    point = np.array(fn(np.arange(len(units))), float)
    res = []
    for _ in range(nb):
        idx = RNG.integers(0, len(units), len(units))
        res.append(fn(idx))
    res = np.array(res, float)
    lo, hi = np.nanpercentile(res, [2.5, 97.5], axis=0)
    return point, lo, hi


def fmt(p, lo, hi, n=3):
    return f'{p:.{n}f} [{lo:.{n}f}, {hi:.{n}f}]'


def auc_report(df, label, pos_fn, title):
    d = df.dropna(subset=['a_p', 'b_p'])
    if not len(d) or len(d.burst.unique()) < 2:
        print(f'  {title:34s} {label}: no rows')
        return
    pos = pos_fn(d.grade).values
    if pos.sum() == 0 or (~pos).sum() == 0:
        print(f'  {title:34s} {label}: one class only (n={len(d)})')
        return
    bursts = sorted(d.burst.unique())
    grp = {b: np.where((d.burst == b).values)[0] for b in bursts}
    A, B = d.a_p.values, d.b_p.values

    def fn(idx):
        ii = np.concatenate([grp[bursts[i]] for i in idx])
        a, b = auc(A[ii], pos[ii]), auc(B[ii], pos[ii])
        return a, b, b - a

    p, lo, hi = boot(fn, bursts)
    print(
        f'  {title:34s} {label:10s} n={len(d):4d} (pos {pos.sum():3d}) bursts={len(bursts):3d}  '
        f'A {fmt(p[0], lo[0], hi[0])}  B {fmt(p[1], lo[1], hi[1])}  B-A {fmt(p[2], lo[2], hi[2])}'
    )


SHARP = lambda g: g == 'sharp'
SLIGHT = lambda g: g.isin(['sharp', 'slight'])


def zone_iou(a, b):
    if not a or not b:
        return np.nan
    a = [float(v) for v in a.split(',')]
    b = [float(v) for v in b.split(',')]
    iw = min(a[2], b[2]) - max(a[0], b[0])
    ih = min(a[3], b[3]) - max(a[1], b[1])
    if iw <= 0 or ih <= 0:
        return 0.0
    i = iw * ih
    return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i)


def mask_iou(sa, sb, down=4):
    """IoU of two packed masks (full-res frame coordinates), on a 1/down grid; NaN when one is missing"""
    from field import subject_cpu

    ma, mb = subject_cpu.unpack_mask(sa or ''), subject_cpu.unpack_mask(sb or '')
    if ma is None or mb is None:
        return np.nan
    x0, y0 = min(ma[0], mb[0]), min(ma[1], mb[1])
    x1, y1 = max(ma[2], mb[2]), max(ma[3], mb[3])
    W, H = (x1 - x0) // down + 2, (y1 - y0) // down + 2
    ca, cb = np.zeros((H, W), bool), np.zeros((H, W), bool)
    for c, m in ((ca, ma), (cb, mb)):
        s = m[4][::down, ::down]
        ox, oy = (m[0] - x0) // down, (m[1] - y0) // down
        c[oy : oy + s.shape[0], ox : ox + s.shape[1]] = s[: H - oy, : W - ox]
    u = (ca | cb).sum()
    return (ca & cb).sum() / u if u else np.nan


def centred_iou(sa, sb, down=4):
    """IoU of two packed masks after moving the centroid of b onto the centroid of a (shape-change measure)"""
    from field import subject_cpu

    ma, mb = subject_cpu.unpack_mask(sa or ''), subject_cpu.unpack_mask(sb or '')
    if ma is None or mb is None:
        return np.nan
    A, B = ma[4][::down, ::down], mb[4][::down, ::down]
    if not A.any() or not B.any():
        return np.nan
    ya, xa = np.nonzero(A)
    yb, xb = np.nonzero(B)
    # the grids differ in cell size when the masks differ in size, so compare in the grid of a, scaling b by its box ratio
    sx = (ma[2] - ma[0]) / max(1, (mb[2] - mb[0]))
    sy = (ma[3] - ma[1]) / max(1, (mb[3] - mb[1]))
    ca = np.array([ya.mean(), xa.mean()])
    pts = np.stack([(yb - yb.mean()) * sy + ca[0], (xb - xb.mean()) * sx + ca[1]], 1).round().astype(int)
    H, W = A.shape[0] + 2 * A.shape[0], A.shape[1] + 2 * A.shape[1]
    off = np.array([A.shape[0], A.shape[1]])
    cbm = np.zeros((H, W), bool)
    p = pts + off
    ok = (p[:, 0] >= 0) & (p[:, 0] < H) & (p[:, 1] >= 0) & (p[:, 1] < W)
    cbm[p[ok, 0], p[ok, 1]] = True
    caa = np.zeros((H, W), bool)
    caa[off[0] : off[0] + A.shape[0], off[1] : off[1] + A.shape[1]] = A
    u = (caa | cbm).sum()
    return (caa & cbm).sum() / u if u else np.nan


def pair_rows(name='P'):
    """the user's trusted picks on frame pairs: (burst item, a file, b file, pick, pipeline)"""
    S = json.load(open(os.path.join(C.DATA, 'pair-sets', 'rate-2026-10.json')))['bursts']
    key2item = {}
    for k, it in enumerate(S, 1):
        p0 = it['frames'][0]['path']
        key2item[f'{os.path.basename(os.path.dirname(p0))}/{os.path.basename(p0)}+{len(it["frames"])}'] = k
    rows = []
    for r in csv.DictReader(open(os.path.join(C.SCR, 'pair-check', 'picks-5.csv'), newline='')):
        if r['pipeline'] not in TRUSTED or r['pick'] not in ('L', 'R', 'T'):
            continue
        if r['a'].startswith('anchor') or r['b'].startswith('anchor'):
            continue
        it = key2item.get(r['burst'])
        if it is None:
            continue
        rows.append(dict(item=str(it), a=r['a'], b=r['b'], pick=r['pick'], pipe=r['pipeline']))
    return pd.DataFrame(rows)


def pair_report(df, title):
    pr = pair_rows()
    pm = {(r.burst, r.file): (r.a_p, r.b_p) for r in df.itertuples()}
    recs = []
    for r in pr.itertuples():
        x, y = pm.get(('P:' + r.item, r.a)), pm.get(('P:' + r.item, r.b))
        if x is None or y is None or any(v is None or v != v for v in (*x, *y)):
            recs.append(dict(item=r.item, ok=False, pick=r.pick))
            continue
        recs.append(dict(item=r.item, ok=True, pick=r.pick, a=x, b=y))
    ok = [r for r in recs if r['ok']]
    ties_pick = sum(r['pick'] == 'T' for r in ok)
    use = [r for r in ok if r['pick'] != 'T']
    print(
        f'  {title}: pick rows {len(recs)}, with p in A and B {len(ok)} (user tie T {ties_pick} excluded), '
        f'usable {len(use)}, without p {len(recs) - len(ok)}'
    )
    if not use:
        return
    items = sorted({r['item'] for r in use})
    grp = {i: [r for r in use if r['item'] == i] for i in items}

    def acc(rs, which):
        if not rs:
            return np.nan, 0
        s, t = 0.0, 0
        for r in rs:
            # r['a'] / r['b'] hold (p_A, p_B) of the pair's left and right frame
            l, rr = r['a'][which], r['b'][which]
            if l == rr:
                t += 1
                s += 0.5
            else:
                s += float((l > rr) == (r['pick'] == 'L'))
        return s / len(rs), t

    def fn(idx):
        rs = [r for i in idx for r in grp[items[i]]]
        a, b = acc(rs, 0)[0], acc(rs, 1)[0]
        return a, b, b - a

    p, lo, hi = boot(fn, items)
    ta, tb = acc(use, 0)[1], acc(use, 1)[1]
    print(
        f'  {title}: items={len(items)} A {fmt(p[0], lo[0], hi[0])}  B {fmt(p[1], lo[1], hi[1])}  B-A {fmt(p[2], lo[2], hi[2])}'
        f'  (equal-p pairs counted half: A {ta}, B {tb})'
    )


def main():
    allf = {}
    for nm in ('G', 'N', 'P'):
        df, bursts = frame_df(nm)
        allf[nm] = df
        nb = len(bursts)
        errs = [b for b in bursts if 'err' in b]
        print(f'== {nm}: bursts run {nb}, with error/no seed {len(errs)}, frames measured {len(df)}')
        for e in errs:
            print('   ', e['key'], e['err'])
    print('\n== frame availability of p (Subject Score; src mask gives p)')
    for nm, df in allf.items():
        a, b = df.a_p.notna(), df.b_p.notna()
        print(
            f'  {nm}: frames {len(df)}  A has p {a.sum()}  B has p {b.sum()}  both {(a & b).sum()}  A only {(a & ~b).sum()}  B only {(~a & b).sum()}  neither {(~a & ~b).sum()}'
        )
        print(f'      A box-less (tracker lost) {df.a_box.isna().sum()}  B box-less {df.b_box.isna().sum()}')

    print(
        '\n== (1) AUC of subj_p for the human grade; rows = frames with p in both A and B; CI = burst bootstrap, paired'
    )
    GN = pd.concat([allf['G'], allf['N']])
    for label, df in (('G', allf['G']), ('N', allf['N']), ('G+N', GN)):
        auc_report(df, label, SHARP, 'sharp vs not sharp, pooled')
        auc_report(df, label, SLIGHT, 'slight-or-better vs soft, pooled')
    for b in C.ISO_BANDS:
        for label, df in (('G', allf['G']), ('N', allf['N']), ('G+N', GN)):
            s = df[[C.band(i) == b[0] for i in df.iso]]
            auc_report(s, label, SHARP, f'sharp vs not, ISO {b[0]}')
            auc_report(s, label, SLIGHT, f'slight+ vs soft, ISO {b[0]}')

    print('\n== (2) P pair accuracy of subj_p on the user picks (pipelines pr3-pr6)')
    pair_report(allf['P'], 'P all rows')

    print('\n== (3) agreement A vs B (frames with p in both)')
    for nm, df in list(allf.items()) + [('G+N+P', pd.concat(allf.values()))]:
        d = df.dropna(subset=['a_p', 'b_p'])
        if not len(d):
            continue
        ag = (d.a_level == d.b_level).mean()
        zi = np.array([zone_iou(x, y) for x, y in zip(d.a_zone, d.b_zone)])
        mi = np.array([mask_iou(x, y) for x, y in zip(d.a_mask, d.b_mask)])
        dp = (d.b_p - d.a_p).abs()
        print(
            f'  {nm}: n={len(d)} level agreement {100 * ag:.1f}%  |pA-pB| median {dp.median():.3f} mean {dp.mean():.3f} '
            f'corr(pA,pB) {np.corrcoef(d.a_p, d.b_p)[0, 1]:.3f}'
        )
        print(
            f'      zone IoU median {np.nanmedian(zi):.2f} mean {np.nanmean(zi):.2f}; zone lost (IoU<0.3) {np.nansum(zi < 0.3)} = {100 * np.nanmean(zi < 0.3):.1f}%; '
            f'mask IoU median {np.nanmedian(mi):.2f}, mask lost (IoU<0.3) {np.nansum(mi < 0.3)} = {100 * np.nanmean(mi < 0.3):.1f}%'
        )
    print(
        '\n   B tracked box against A detector box (sbox) IoU, and A re-run against the cached per-frame run (eagle-b46, GPU, AF box x 2.5):'
    )
    for nm, df in allf.items():
        d = df.dropna(subset=['a_p', 'b_p'])
        bi = np.array(
            [
                zone_iou(','.join(map(str, b)) if b else '', ','.join(map(str, a)) if a else '')
                for a, b in zip(d.a_sbox, d.b_box)
            ]
        )
        c = d.dropna(subset=['cached_p'])
        cc = np.corrcoef(c.a_p, c.cached_p.astype(float))[0, 1] if len(c) > 2 else float('nan')
        print(
            f'   {nm}: B box vs A sbox IoU median {np.nanmedian(bi):.2f}, <0.3: {np.nansum(bi < 0.3)} ({100 * np.nanmean(bi < 0.3):.1f}%); A rerun vs cached p: n={len(c)} corr {cc:.3f}'
        )
    print('\n   frames where A has a mask zone and B has none (or the reverse):')
    for nm, df in allf.items():
        print(
            f'   {nm}: A mask / B box {((df.a_src == "mask") & (df.b_src != "mask")).sum()}, A box / B mask {((df.a_src != "mask") & (df.b_src == "mask")).sum()}'
        )

    print('\n== shape change across the burst (A masks; seed frame mask vs frame mask, centroids aligned, IoU < 0.7)')
    runs = {nm: load_runs(nm)[1] for nm in allf}
    for nm in allf:
        tot = ch = 0
        bch = set()
        vals = []
        for o in runs[nm]:
            if 'A' not in o or 'frames' not in o['A']:
                continue
            fr = o['A']['frames']
            names = sorted(fr)
            # the seed frame's mask: the file at seed_i of the burst list is not stored; use A mask of the seed row
            sf = next((f for f, v in fr.items() if v.get('how') == 'seed'), None)
            if sf is None or not fr[sf].get('mask'):
                continue
            for f, v in fr.items():
                if f == sf or not v.get('mask'):
                    continue
                iou = centred_iou(fr[sf]['mask'], v['mask'])
                if iou == iou:
                    tot += 1
                    vals.append(iou)
                    if iou < 0.7:
                        ch += 1
                        bch.add(o['key'])
        print(
            f'  {nm}: frames compared {tot}, IoU<0.7: {ch} ({100 * ch / max(tot, 1):.1f}%) in {len(bch)} of {len(runs[nm])} bursts; median IoU {np.median(vals) if vals else float("nan"):.2f}'
        )
    return allf


if __name__ == '__main__':
    main()
