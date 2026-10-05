# SPDX-License-Identifier: GPL-3.0-or-later
"""Breakthrough spike A (research, throwaway): subject-level point carry with the YOLO detector, scored on the round 3
long-run protocol (one click per target, never reseeded) against H3.

Methods (names are the config strings used in the result pickles):
  DT_<m>            field.track.track (the runtime Detector Tracker, nn=True), seeded with the whole-frame detection
                    that holds the click (the user's box for a box target); m = 0 / 1 Seed Merge. The dot is its
                    relative position in the tracked box.
  DC_s<S>_p<P>_d<D> Detection Chain over the cached whole-frame detections (bt_a_cache.py): S = scale set
                    (8, 4, b = both), P = 0 / 1 pan in the prediction, D = dot carry (box: relative position in the
                    detection box; mb: in the mask's bounding box; ax: mask centroid plus principal axes).
  DH_<chain>_R<R>_c<C>  the chain's dot refined by the H3 patch search (128 px, 1/2 grey) of radius R centred on
                    it; C = snap back to the chain dot when the match is farther than C/100 x box side (0: never).
  DK_<chain>_r<R>   the chain's dot moved by the median of the KLT tracks inside the mask (R = 0) or within R % of
                    the width (R > 0), fallback to the chain dot.

Stages: dt, chain, report, strips, timing.
python analysis-scripts/track/bt_a_eval.py <stage> --labels <snapshot.csv> --root <scratch>/point-spike2
  --root3 <scratch>/point-spike3 --bursts <labels>/bursts --out <scratch>/breakthrough/a [--jobs N] [--only b1,b2]
"""

import argparse
import os
import pickle
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
for p in (REPO, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import point_eval as pe  # noqa: E402
import point_eval2 as p2  # noqa: E402
import point_eval3 as p3  # noqa: E402

BASE = 'H3_r4_b4_n3_s32'  # the H3 config of round 3 (the baseline of every paired difference)
SEED_SIDE = 1 / 12  # seed box side (share of the width) around a click without a detection
GATE_IOU = 0.25  # chain: a detection is linked when its IoU with the prediction is at least this ...
GATE_DIST = 0.6  # ... or its centre within this x box side x (1 + gap) of the prediction
SIZE_RATIO = (0.4, 2.5)  # ... and its area within these ratios of the last linked box
REATTACH_CONF = 0.5  # after more than MAX_GAP frames without a link, a link needs this confidence
MAX_GAP = 5
V_KEEP = 0.5  # velocity update: share of the old velocity kept
PAN_W = 1.0  # chain prediction with pan: the box moves by the pan plus its own (pan-cancelled) velocity
NEAR_K = 3  # DK: fewest KLT tracks for a median move

# ---- labels, context, detections --------------------------------------------------------------------------


def load_dets(out, burst):
    with open(os.path.join(out, 'det', f'{burst}.pkl'), 'rb') as f:
        return pickle.load(f)


def dets_at(D, k, scales):
    """-> the cached detections of frame k over the scale set ('8', '4', 'b')"""
    row = D['frames'][k]
    if scales == 'b':
        return row[8] + row[4]
    return row[int(scales)]


def inside(b, p):
    return b[0] <= p[0] <= b[2] and b[1] <= p[1] <= b[3]


def seed_box(D, k0, p0, tbox, W):
    """-> (box, det or None): the user's box for a box target, else the most confident whole-frame detection holding
    the click (1/4 first, then 1/8), else a SEED_SIDE x W square around the click"""
    if tbox is not None and np.isfinite(tbox[0]):
        return tuple(float(v) for v in tbox), None
    best = None
    for sc in (4, 8):
        ds = [d for d in D['frames'][k0][sc] if inside(d['box'], p0)]
        if ds:
            best = max(ds, key=lambda d: d['conf'])
            break
    if best is not None:
        return tuple(best['box']), best
    s = SEED_SIDE * W / 2
    return (p0[0] - s, p0[1] - s, p0[0] + s, p0[1] + s), None


def mask_bbox(d):
    """-> the bounding box (full px) of a detection's mask, or its box without a mask"""
    m = d.get('mask')
    b = d['box']
    if m is None or not m.any():
        return tuple(b)
    k = d['mask_k']
    rows, cols = np.where(m)
    return (b[0] + cols.min() * k, b[1] + rows.min() * k, b[0] + (cols.max() + 1) * k, b[1] + (rows.max() + 1) * k)


def mask_axes(d):
    """-> (centroid (2,), A (2, 2)) of the mask: columns of A are the principal axes scaled by 2 sqrt(eigenvalue),
    full px; None without a mask or a degenerate one"""
    m = d.get('mask')
    if m is None or m.sum() < 16:
        return None
    k, b = d['mask_k'], d['box']
    rows, cols = np.where(m)
    x, y = b[0] + (cols + 0.5) * k, b[1] + (rows + 0.5) * k
    c = np.array([x.mean(), y.mean()])
    C = np.cov(np.stack([x - c[0], y - c[1]]))
    w, V = np.linalg.eigh(C)
    if w.min() <= 1e-6:
        return None
    return c, V * (2 * np.sqrt(w))[None, :]


# ---- the Detection Chain -----------------------------------------------------------------------------------


def pe_iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - ix
    return ix / u if u > 0 else 0.0


def centre(b):
    return np.array([(b[0] + b[2]) / 2, (b[1] + b[3]) / 2])


def shift(b, v):
    return (b[0] + v[0], b[1] + v[1], b[2] + v[0], b[3] + v[1])


def chain(ctx, D, k0, box0, scales, pan):
    """-> list over frames k0 .. n - 1 of (box, det or None, how): the detection linked per frame, forward from box0.
    Prediction = the last box moved by the pan (pan = 1) and its velocity; link = the best gated detection by
    conf + IoU - distance; without a link the box coasts on the prediction (velocity decays) and the gate widens
    with the gap; after MAX_GAP frames a link needs REATTACH_CONF."""
    out = [(tuple(box0), None, 'seed')]
    box, v, gap = tuple(box0), np.zeros(2), 0
    for k in range(k0 + 1, ctx.n):
        side = max(box[2] - box[0], box[3] - box[1], 1.0)
        mv = v + (ctx.pan_step(k - 1, 1) if pan else 0.0)
        pred = shift(box, mv)
        a0 = max(1.0, (box[2] - box[0]) * (box[3] - box[1]))
        best, bs = None, -1e9
        for d in dets_at(D, k, scales):
            b = d['box']
            ov = pe_iou(b, pred)
            dist = float(np.hypot(*(centre(b) - centre(pred)))) / side
            ar = (b[2] - b[0]) * (b[3] - b[1]) / a0
            if not (ov >= GATE_IOU or dist <= GATE_DIST * (1 + gap)):
                continue
            if not (SIZE_RATIO[0] / (1 + 0.1 * gap) <= ar <= SIZE_RATIO[1] * (1 + 0.1 * gap)):
                continue
            if gap > MAX_GAP and d['conf'] < REATTACH_CONF:
                continue
            s = d['conf'] + ov - dist
            if s > bs:
                best, bs = d, s
        if best is None:
            gap += 1
            v = v * 0.9
            box = pred
            out.append((box, None, 'coast'))
            continue
        nb = tuple(best['box'])
        dv = centre(nb) - centre(box) - (ctx.pan_step(k - 1, 1) if pan else 0.0)
        v = V_KEEP * v + (1 - V_KEEP) * dv if gap == 0 else dv / (gap + 1)
        gap = 0
        box = nb
        out.append((box, best, 'det'))
    return out


def dot_carry(ch, p0, mode):
    """-> (P (m, 2), B (m, 4), HOW (m,)) of the dot carried through the chain ch by its relative position in the box
    (mode box), the mask bounding box (mb) or the mask axes (ax; fallback to the box)"""
    box0, d0, _ = ch[0]
    rel_box = None
    frame0 = box0
    if mode == 'mb' and d0 is not None:
        frame0 = mask_bbox(d0)
    u = (p0 - np.array(frame0[:2])) / np.maximum(np.array(frame0[2:]) - np.array(frame0[:2]), 1.0)
    ax0 = mask_axes(d0) if mode == 'ax' and d0 is not None else None
    if ax0 is not None:
        rel_box = np.linalg.solve(ax0[1], p0 - ax0[0])
    P, B, HOW = [], [], []
    for box, d, how in ch:
        p = None
        if mode == 'ax' and rel_box is not None and d is not None:
            ax = mask_axes(d)
            if ax is not None:
                p = ax[0] + ax[1] @ rel_box
        if p is None:
            fr = box
            if mode == 'mb' and d is not None:
                fr = mask_bbox(d)
            p = np.array(fr[:2]) + u * (np.array(fr[2:]) - np.array(fr[:2]))
        P.append(p)
        B.append(box)
        HOW.append(how)
    return np.array(P, float), np.array(B, float), np.array(HOW)


class Refine(pe.M3):
    """DH: H3's patch search (128 px, drift correction) with the search centred on the chain dot; the match is kept
    when it is within snap x box side of the chain dot (snap 0: always)"""

    def __init__(self, R, snap):
        super().__init__(128, R, 'd')
        self.snap = snap

    def predict(self, ctx, st, k, p, dirn):
        return st['P'][k + dirn - st['k0']] / ctx.s2

    def run(self, ctx, k0, p0, P, B):
        st = self.start(ctx, k0, p0)
        st.update(P=P, k0=k0)
        out, p = [p0.copy()], p0.copy()
        for j, k in enumerate(range(k0, ctx.n - 1)):
            pn, fb, sc = self.step(ctx, st, k, p, 1)
            q = P[j + 1]
            if self.snap > 0 and np.isfinite(q[0]):
                b = B[j + 1]
                side = max(b[2] - b[0], b[3] - b[1], 1.0)
                if np.hypot(*(pn - q)) > self.snap * side:
                    pn = q.copy()
            out.append(pn)
            p = pn
        return np.array(out)


def klt_carry(ctx, ch, P, rad):
    """DK: the chain dot moved from frame k to k + 1 by the median displacement of the KLT tracks inside the mask of
    frame k (rad 0) or within rad % of the width of the dot; with fewer than NEAR_K tracks the chain dot stands"""
    out = [P[0].copy()]
    p = P[0].copy()
    for j in range(len(ch) - 1):
        d = ch[j][1]
        kf = j + ctx._k0
        q = P[j + 1]
        if d is not None and np.isfinite(p[0]):
            x0, y0, x1, y1 = ctx.kx[:, kf], ctx.ky[:, kf], ctx.kx[:, kf + 1], ctx.ky[:, kf + 1]
            ok = np.isfinite(x0) & np.isfinite(x1)
            if rad > 0:
                ok &= (x0 - p[0]) ** 2 + (y0 - p[1]) ** 2 <= (rad / 100 * ctx.w) ** 2
            else:
                m, b, kmask = d.get('mask'), d['box'], d.get('mask_k', 1.0)
                if m is not None:
                    ci = np.nan_to_num((x0 - b[0]) / kmask, nan=-1).astype(int)
                    ri = np.nan_to_num((y0 - b[1]) / kmask, nan=-1).astype(int)
                    ins = ok & (ci >= 0) & (ri >= 0) & (ci < m.shape[1]) & (ri < m.shape[0])
                    ok = ins.copy()
                    ok[ins] = m[ri[ins], ci[ins]]
                else:
                    ok &= False
            if ok.sum() >= NEAR_K:
                mv = np.array([np.median(x1[ok] - x0[ok]), np.median(y1[ok] - y0[ok])])
                pn = p + mv
                # keep the moved dot near the chain dot: the chain re-anchors it when they part by half a box side
                bb = ch[j + 1][0]
                side = max(bb[2] - bb[0], bb[3] - bb[1], 1.0)
                if np.hypot(*(pn - q)) > 0.5 * side:
                    pn = q.copy()
            else:
                pn = q.copy()
        else:
            pn = q.copy()
        out.append(pn)
        p = pn
    return np.array(out)


def chain_configs():
    names = []
    for s in ('8', '4', 'b'):
        for pan in (0, 1):
            for d in ('box', 'mb', 'ax'):
                names.append(f'DC_s{s}_p{pan}_d{d}')
    return names


def parse_dc(name):
    _, s, p, d = name.split('_')
    return s[1:], int(p[1:]), d[1:]


def run_burst_chain(args):
    """-> {(burst, target): {name: (P, B, HOW)}} of every chain, DH and DK config of one burst"""
    root, root3, out, labels, burst = args
    ctx = p3.Ctx3(root, root3, burst)
    D = load_dets(out, burst)
    tgs = p3.load_targets(labels, {burst: ctx.n})
    res = {}
    for (b, t), tg in tgs.items():
        if b != burst:
            continue
        k0 = int(tg.f[tg.vis][0])
        i0 = tg.at(k0)
        p0 = tg.c[i0].copy()
        tbox = tg.box[i0] if tg.kind == 'box' else None
        ctx._k0 = k0
        R = {}
        chains = {}
        for nm in chain_configs():
            s, pan, d = parse_dc(nm)
            key = (s, pan)
            if key not in chains:
                b0, _ = seed_box(D, k0, p0, tbox, ctx.w)
                ch = chain(ctx, D, k0, b0, s, pan)
                # the seed entry carries the detection that holds the click (its mask) when there is one
                _, d0 = seed_box(D, k0, p0, None, ctx.w)
                ch[0] = (ch[0][0], d0, 'seed')
                chains[key] = ch
            ch = chains[key]
            P, B, HOW = dot_carry(ch, p0, d)
            R[nm] = (P, B, HOW)
        # DH and DK on the chain picks that are cheap to carry: every chain config x the refinement grid
        for nm in list(R):
            P, B, HOW = R[nm]
            s, pan, d = parse_dc(nm)
            ch = chains[(s, pan)]
            for Rr in (16, 32):
                for snap in (0, 15, 30):
                    P2 = Refine(Rr, snap).run(ctx, k0, p0, P, B)
                    R[f'DH_{nm}_R{Rr}_c{snap}'] = (P2, B, HOW)
            for rad in (0, 2):
                P3 = klt_carry(ctx, ch, P, rad)
                R[f'DK_{nm}_r{rad}'] = (P3, B, HOW)
        res[(b, t)] = R
    print(f'{burst}: {len(res)} runs, {len(next(iter(res.values())))} configs', flush=True)
    return res


def chain_stage(a):
    from multiprocessing import Pool

    ns = p3.burst_frames(a.root)
    bursts = [b for b in sorted(ns) if not a.only or b in a.only.split(',')]
    t0 = time.perf_counter()
    with Pool(min(len(bursts), a.jobs)) as pool:
        parts = pool.map(run_burst_chain, [(a.root, a.root3, a.out, a.labels, b) for b in bursts], chunksize=1)
    res = {}
    for p in parts:
        res.update(p)
    with open(os.path.join(a.out, 'res_chain.pkl'), 'wb') as f:
        pickle.dump(res, f)
    print(f'{len(res)} runs, {time.perf_counter() - t0:.0f} s', flush=True)


# ---- the runtime Detector Tracker ----------------------------------------------------------------------------


def run_burst_dt(args):
    """-> {(burst, target): {DT_m: (P, B, HOW, ms_per_frame)}}: field.track.track from the seed box, dot carried as its
    relative position in the tracked box"""
    root, root3, out, labels, bursts_dir, burst = args
    from field import cr3, track

    ctx = p3.Ctx3(root, root3, burst)
    D = load_dets(out, burst)
    files = D['meta']['files']
    tgs = p3.load_targets(labels, {burst: ctx.n})

    def read(i):
        for attempt in range(3):  # the raw folder gave a transient EIO once under load
            try:
                _, jpg = cr3.read_cr3(os.path.join(bursts_dir, burst, files[i]))
                return jpg, D['meta']['W'], D['meta']['H']
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(1.0)

    res = {}
    for (b, t), tg in tgs.items():
        if b != burst:
            continue
        k0 = int(tg.f[tg.vis][0])
        i0 = tg.at(k0)
        p0 = tg.c[i0].copy()
        tbox = tg.box[i0] if tg.kind == 'box' else None
        b0, d0 = seed_box(D, k0, p0, tbox, ctx.w)
        u = (p0 - np.array(b0[:2])) / np.maximum(np.array(b0[2:]) - np.array(b0[:2]), 1.0)
        R = {}
        for merge in (0, 1):
            t0 = time.perf_counter()
            sm = d0.get('mask') if d0 is not None and tbox is None else None
            sc = d0.get('cls') if d0 is not None and tbox is None else None
            rows = track.track(read, ctx.n, k0, b0, nn=True, seed_mask=sm, seed_cls=sc, merge=bool(merge))
            wall = 1e3 * (time.perf_counter() - t0) / max(1, ctx.n - 1)
            P, B, HOW = [], [], []
            for k in range(k0, ctx.n):
                r = rows[k]
                if r is None or r.get('box') is None:
                    P.append((np.nan, np.nan))
                    B.append((np.nan,) * 4)
                    HOW.append('none' if r is None else r['how'])
                    continue
                bx = np.array(r['box'], float)
                P.append(bx[:2] + u * (bx[2:] - bx[:2]))
                B.append(tuple(bx))
                HOW.append(r['how'])
            R[f'DT_{merge}'] = (np.array(P, float), np.array(B, float), np.array(HOW), wall)
            print(
                f'  {b} t{t} merge {merge}: {wall:.0f} ms/frame, how {dict(zip(*np.unique(HOW, return_counts=True)))}',
                flush=True,
            )
        res[(b, t)] = R
    return res


def dt_stage(a):
    from multiprocessing import Pool

    ns = p3.burst_frames(a.root)
    bursts = [b for b in sorted(ns) if not a.only or b in a.only.split(',')]
    t0 = time.perf_counter()
    with Pool(min(len(bursts), a.jobs)) as pool:
        parts = pool.map(run_burst_dt, [(a.root, a.root3, a.out, a.labels, a.bursts, b) for b in bursts], chunksize=1)
    res = {}
    for p in parts:
        res.update(p)
    pth = os.path.join(a.out, 'res_dt.pkl')
    old = {}
    if os.path.exists(pth) and a.only:
        with open(pth, 'rb') as f:
            old = pickle.load(f)
    old.update(res)
    with open(pth, 'wb') as f:
        pickle.dump(old, f)
    print(f'{len(res)} runs, {time.perf_counter() - t0:.0f} s', flush=True)


# ---- the report ---------------------------------------------------------------------------------------------


def load_all(a):
    """-> (recs with every result merged into rec['m'] as (P, ...) tuples, {family: [names]}, {name: (B, HOW)})"""
    with open(os.path.join(a.root3, 'results3.pkl'), 'rb') as f:
        recs = pickle.load(f)
    fams, boxes = {}, {}
    for stem in ('dt', 'chain'):
        pth = os.path.join(a.out, f'res_{stem}.pkl')
        if not os.path.exists(pth):
            continue
        with open(pth, 'rb') as f:
            res = pickle.load(f)
        for rec in recs:
            key = (rec['burst'], rec['target'])
            if key not in res:
                continue
            for nm, v in res[key].items():
                rec['m'][nm] = (v[0],)
                boxes[(key, nm)] = v[1]
        names = sorted(res[next(iter(res))])
        for nm in names:
            fam = nm.split('_')[0]
            fams.setdefault(fam, []).append(nm)
    # drop runs without every method (a burst without cached results)
    allnames = [n for v in fams.values() for n in v]
    recs = [r for r in recs if all(n in r['m'] for n in allnames)]
    return recs, fams, boxes


def hit_block(R, labels, X, m, title):
    est, bs = p2.boot(X[m], R.burst[m], dict(h1=p2.hit(1.0), h3=p2.hit(3.0), md=p2.med))
    jb = labels.index('H3')
    L = [f'{title} (rows {int(m.sum())}, bursts {len(set(R.burst[m]))})']
    for j, nm in enumerate(labels):
        row = (
            f'  {nm:12s} hit@1 {p2.f_ci(est["h1"], bs["h1"], j, scale=100)}  hit@3 {p2.f_ci(est["h3"], bs["h3"], j, scale=100)}'
            f'  median {est["md"][j]:.2f}'
        )
        if j != jb:
            row += (
                f' | d hit@3 {p2.f_pair(est["h3"], bs["h3"], j, jb, scale=100)} {p3.signs(X[m], R.burst[m], j, jb, 3.0)}'
                f' | d hit@1 {p2.f_pair(est["h1"], bs["h1"], j, jb, scale=100)} {p3.signs(X[m], R.burst[m], j, jb, 1.0)}'
            )
        L.append(row)
    return L


def per_burst_block(R, labels, X, m):
    L = ['per burst hit@3 % (vis rows)']
    for b in R.bursts:
        mb = m & (R.burst == b)
        L.append(
            f'  {b:22s} n {int(mb.sum()):3d} '
            + ' '.join(f'{nm} {100 * (X[mb, j] < 3).mean():5.1f}' for j, nm in enumerate(labels))
        )
    return L


def box_iou_block(recs, boxes, names):
    """tracked subject box against the user's box on the box targets (rows with a truth box after the seed)"""
    L = ['subject box IoU vs the user box (box targets, vis rows after the seed): median, share >= 0.5, rows']
    for nm in names:
        vals, per = [], []
        for rec in recs:
            if rec['kind'] != 'box':
                continue
            B = boxes.get(((rec['burst'], rec['target']), nm))
            if B is None:
                continue
            sel = np.where(rec['lab'] & rec['vis'])[0]
            sel = sel[sel >= 1]
            v = []
            for j in sel:
                tb = rec['truthbox'][j]
                if np.isfinite(tb[0]) and np.isfinite(B[j][0]):
                    v.append(pe_iou(B[j], tb))
                elif np.isfinite(tb[0]):
                    v.append(0.0)
            vals += v
            per.append(f'{rec["burst"]}/t{rec["target"]} {np.median(v):.2f}' if v else f'{rec["burst"]} -')
        if vals:
            vals = np.array(vals)
            L.append(
                f'  {nm:28s} median {np.median(vals):.2f}  >=0.5 {100 * (vals >= 0.5).mean():.1f} %  rows {len(vals)}  [{", ".join(per)}]'
            )
    return L


def report_stage(a):
    recs, fams, boxes = load_all(a)
    tgs = p3.load_targets(a.labels, p3.burst_frames(a.root))
    diag = p3.box_diag(tgs)
    names = [BASE] + [n for v in fams.values() for n in v]
    R = p3.Rows(recs, names, diag)
    L = [
        f'breakthrough A report: {len(recs)} runs, {len(R.bursts)} bursts, {int(R.vis.sum())} vis rows, {int((~R.vis).sum())} occl rows'
    ]
    L.append('configs per family: ' + ', '.join(f'{k} {len(v)}' for k, v in fams.items()))
    # fixed single methods (DT) and the families (LOBO + in-sample)
    labels, X, XI = ['H3'], [R.col(BASE)], [R.col(BASE)]
    picks = {}
    for fn, nm in fams.items():
        if fn == 'DT':
            for n in nm:
                labels.append(n)
                X.append(R.col(n))
                XI.append(R.col(n))
            continue
        lobo, ins = p3.choose3(R, nm, R.vis)
        picks[fn] = (lobo, ins)
        labels += [fn + '[L]', fn + '[i]']
        X += [p3.lobo_col(R, lobo), R.col(ins)]
        XI += [R.col(ins), R.col(ins)]
    X, XI = np.stack(X, 1), np.stack(XI, 1)
    L += hit_block(R, labels, X, R.vis, 'long run, vis rows, held-out picks')
    L += hit_block(R, labels, X, R.vis & (R.src == 'user'), 'src=user only')
    L += [
        'picks: '
        + '; '.join(f'{fn}: in-sample {ins}, LOBO {sorted(set(lobo.values()))}' for fn, (lobo, ins) in picks.items())
    ]
    L += per_burst_block(R, labels, X, R.vis)
    L += p3.survival_block(R, labels, X)
    L += rec_block(R, labels, X)
    L += tol_block(R, labels, X)
    # every config in sample
    L.append('every config (in-sample, vis rows): hit@1 / hit@3 / median; d hit@3 vs H3 with CI')
    jb = 0
    rows = []
    for n in names[1:]:
        j = R.ix[n]
        E = R.E[R.vis]
        d, lo, hi = p5_gain(R, R.E, j, R.ix[BASE], R.vis)
        rows.append((100 * (E[:, j] < 3).mean(), n, 100 * (E[:, j] < 1).mean(), np.median(E[:, j]), d, lo, hi))
    for h3, n, h1, md, d, lo, hi in sorted(rows, reverse=True):
        L.append(f'  {n:34s} {h1:5.1f} / {h3:5.1f} / {md:5.2f}   d {d:+.1f} [{lo:+.1f}, {hi:+.1f}]')
    L += box_iou_block(recs, boxes, [n for n in names[1:] if n.startswith('DT') or n.startswith('DC')])
    txt = '\n'.join(L)
    with open(os.path.join(a.out, 'report.txt'), 'w') as f:
        f.write(txt + '\n')
    print(txt)


def p5_gain(R, E, ja, jb, mask):
    est, bs = p2.boot(E[mask][:, [ja, jb]], R.burst[mask], dict(h=p2.hit(3.0)))
    d = bs['h'][:, 0] - bs['h'][:, 1]
    lo, hi = np.percentile(d, [2.5, 97.5])
    return 100 * (est['h'][0] - est['h'][1]), 100 * lo, 100 * hi


def rec_block(R, labels, X):
    bs, dl = p3.episodes(R, X)
    if len(dl) == 0:
        return ['recovery: no episodes']
    rec = (dl <= p3.REC_WITHIN).astype(float)
    nev = (~np.isfinite(dl)).astype(float)
    est, bb = p2.boot(rec, bs, dict(r=lambda X: X.mean(0)))
    est2, bb2 = p2.boot(nev, bs, dict(r=lambda X: X.mean(0)))
    jb = labels.index('H3')
    L = [
        f'recovery after occlusion: {len(dl)} episodes in {len(np.unique(bs))} bursts (back within 3 % at most {p3.REC_WITHIN} frames after visible again)'
    ]
    for j, nm in enumerate(labels):
        row = f'  {nm:12s} recovered {p2.f_ci(est["r"], bb["r"], j, scale=100)} % median delay {np.median(dl[:, j]):.1f} never {p2.f_ci(est2["r"], bb2["r"], j, scale=100)} %'
        if j != jb:
            row += f' | d {p2.f_pair(est["r"], bb["r"], j, jb, scale=100)} {p3.signs(-dl, bs, j, jb, -p3.REC_WITHIN - 0.5)}'
        L.append(row)
    return L


def tol_block(R, labels, X):
    m = R.vis & np.isfinite(R.tol)
    if not m.any():
        return []
    Z = X[m] / R.tol[m][:, None]
    est, bs = p2.boot(Z, R.burst[m], dict(h=p2.hit(1.0)))
    jb = labels.index('H3')
    L = [f'hit within {p3.BOX_TOL:g} x box diagonal (rows {int(m.sum())}; bursts {sorted(set(R.burst[m]))})']
    for j, nm in enumerate(labels):
        row = f'  {nm:12s} {p2.f_ci(est["h"], bs["h"], j, scale=100)} %'
        if j != jb:
            row += f' | d {p2.f_pair(est["h"], bs["h"], j, jb, scale=100)} {p3.signs(Z, R.burst[m], j, jb, 1.0)}'
        L.append(row)
    return L


# ---- strips ------------------------------------------------------------------------------------------------

STRIP_JOBS = [
    ('tern-flight-0807', 2),
    ('wagtail-flight-0503', 2),
    ('soccer-0613', 2),
    ('crow-ground-0930', 1),
    ('crow-ground-0930', 2),
    ('reeds-two-birds-0705', 2),
]


def strips_stage(a):
    """one PNG per STRIP_JOBS entry in OUT/strips: every 3rd frame, crop around the user's item (green = user, dark green
    = prop_ok); H3 blue, the best method (--best) red with its subject box, DT_0 orange"""
    from PIL import Image, ImageDraw

    recs, fams, boxes = load_all(a)
    os.makedirs(os.path.join(a.out, 'strips'), exist_ok=True)
    meth = [(BASE, 'H3', (90, 120, 255)), (a.best, a.best, (255, 60, 60)), ('DT_0', 'DT_0', (255, 150, 0))]
    for b, t in STRIP_JOBS:
        cand = [r for r in recs if r['burst'] == b and r['target'] == t]
        if not cand:
            print('no run', b, t)
            continue
        r = cand[0]
        ctx = p3.Ctx3(a.root, a.root3, b)
        tb0 = r['truthbox'][0]
        size0 = (tb0[2] - tb0[0], tb0[3] - tb0[1]) if r['kind'] == 'box' and np.isfinite(tb0[0]) else None
        box = size0 is not None
        Bbest = boxes.get(((b, t), a.best))
        cells, last = [], np.array([np.nan, np.nan])
        for j in range(0, len(r['frames']), p2.STRIP_STEP):
            k = int(r['frames'][j])
            tru = r['truth'][j]
            if np.isfinite(tru[0]):
                last = tru
            if not np.isfinite(last[0]):
                continue
            half = (0.85 * max(size0) if box else 0.02 * ctx.w * 2.2) / ctx.s2
            ci, cj = int(round(last[0] / ctx.s2)), int(round(last[1] / ctx.s2))
            hh = int(max(32, half))
            img = pe._crop(ctx.g2[k], ci - hh, cj - hh, 2 * hh, 2 * hh)
            sc = p2.STRIP_PX / (2 * hh)
            im = (
                Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
                .convert('RGB')
                .resize((p2.STRIP_PX, p2.STRIP_PX), Image.BILINEAR)
            )
            d = ImageDraw.Draw(im)

            def xy(p):
                return ((p[0] / ctx.s2 - (ci - hh)) * sc, (p[1] / ctx.s2 - (cj - hh)) * sc)

            def mark(p, col):
                x, y = xy(p)
                d.line([(x - 7, y), (x + 7, y)], fill=col, width=2)
                d.line([(x, y - 7), (x, y + 7)], fill=col, width=2)

            if Bbest is not None and np.isfinite(Bbest[j][0]):
                bb = Bbest[j]
                d.rectangle([*xy(bb[:2]), *xy(bb[2:])], outline=(160, 30, 30), width=1)
            for nm, _, col in meth:
                if nm not in r['m']:
                    continue
                p = r['m'][nm][0][j]
                if np.isfinite(p[0]):
                    mark(p, col)
            if np.isfinite(tru[0]):
                gc = (0, 255, 0) if r['src'][j] == 'user' else (0, 130, 0)
                if box:
                    tb = r['truthbox'][j]
                    d.rectangle([*xy(tb[:2]), *xy(tb[2:])], outline=gc, width=3)
                else:
                    x, y = xy(tru)
                    d.ellipse([x - 10, y - 10, x + 10, y + 10], outline=gc, width=3)
            d.text(
                (4, 4),
                f'f{k} {"vis" if r["vis"][j] else ("occl" if r["lab"][j] else "-")} {r["src"][j]}',
                fill=(255, 255, 255),
            )
            cells.append(im)
        per_row = 5
        rows = [cells[i : i + per_row] for i in range(0, len(cells), per_row)]
        sheet = Image.new('RGB', (p2.STRIP_PX * per_row, p2.STRIP_PX * len(rows) + 18), (0, 0, 0))
        for ri, row in enumerate(rows):
            for cj_, im in enumerate(row):
                sheet.paste(im, (cj_ * p2.STRIP_PX, 18 + ri * p2.STRIP_PX))
        d = ImageDraw.Draw(sheet)
        d.text((4, 3), f'{b} t{t} ({"box" if box else "dot"}) green = user item;', fill=(0, 255, 0))
        x = 330
        for _, lab, col in meth:
            d.text((x, 3), lab, fill=col)
            x += 7 * len(lab) + 12
        out = os.path.join(a.out, 'strips', f'{b}-t{t}.png')
        sheet.save(out)
        print(out)


def timing_stage(a):
    """ms per step of the chain, the DH refinement and DK on one burst (detections cached), perf_counter"""
    b = a.only or 'wagtail-flight-0503'
    ctx = p3.Ctx3(a.root, a.root3, b)
    D = load_dets(a.out, b)
    tgs = p3.load_targets(a.labels, {b: ctx.n})
    L = [f'timing on {b} (cached detections: {D["meta"]["ms"]} ms per frame per scale, bt_a_cache.py)']
    for (bb, t), tg in tgs.items():
        if bb != b:
            continue
        k0 = int(tg.f[tg.vis][0])
        p0 = tg.c[tg.at(k0)].copy()
        ctx._k0 = k0
        b0, d0 = seed_box(D, k0, p0, None, ctx.w)
        n = ctx.n - k0 - 1
        t0 = time.perf_counter()
        ch = chain(ctx, D, k0, b0, 'b', 1)
        ch[0] = (ch[0][0], d0, 'seed')
        t1 = time.perf_counter()
        P, B, HOW = dot_carry(ch, p0, 'box')
        t2 = time.perf_counter()
        Refine(32, 30).run(ctx, k0, p0, P, B)
        t3 = time.perf_counter()
        klt_carry(ctx, ch, P, 0)
        t4 = time.perf_counter()
        L.append(
            f'  t{t}: chain {1e3 * (t1 - t0) / n:.2f} ms, dot carry {1e3 * (t2 - t1) / n:.2f} ms, DH R32 {1e3 * (t3 - t2) / n:.2f} ms, DK {1e3 * (t4 - t3) / n:.2f} ms per step'
        )
    txt = '\n'.join(L)
    with open(os.path.join(a.out, 'timing.txt'), 'w') as f:
        f.write(txt + '\n')
    print(txt)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('stage', choices=['dt', 'chain', 'report', 'strips', 'timing'])
    ap.add_argument('--labels', required=True)
    ap.add_argument('--root', required=True)
    ap.add_argument('--root3', required=True)
    ap.add_argument('--bursts', default='')
    ap.add_argument('--out', required=True)
    ap.add_argument('--jobs', type=int, default=4)
    ap.add_argument('--only', default='')
    ap.add_argument('--best', default='DC_sb_p1_dbox')
    a = ap.parse_args()
    dict(dt=dt_stage, chain=chain_stage, report=report_stage, strips=strips_stage, timing=timing_stage)[a.stage](a)


if __name__ == '__main__':
    main()
