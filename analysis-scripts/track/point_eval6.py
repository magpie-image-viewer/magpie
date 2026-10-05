# SPDX-License-Identifier: GPL-3.0-or-later
"""Point and box carry spike, round 6: the Region Crawler as tracking context (RESEARCH, THROWAWAY; not imported by the
runtime). Protocol, tables and caveats: notes/2026-10-06-crawl-track.md. Rounds 1 to 4: point_eval.py, point_eval2.py,
point_eval3.py, point_eval4.py (this file reuses them and changes no default of them; the round 3 and round 4 caches
and result pickles are read only).

The user's words: "There is a crawler API in the sharplib I think, it tried to get the whole subject encapsulated in a
mask, maybe we can use that for motion tracking? User selects a dot, we crawl from that dot to get more "context"
around the dot, and use that for tracking?"

Region Crawler = sharplib sharp_crawl_at (include/sharp/crawl.h, on top of sharp_subject_rgb_seeded): the seeded colour
subject finder on a 1/4 RGB frame. It takes a BOX (not a point) and an optional prior mask over that box (none: the
ellipse inscribed in the box); the crawled mask is the largest connected part of the finder's mask that meets the prior
and never leaves the dilated seed's bounding box. A click is therefore seeded as a small box around it, and the mask
is grown by repeating the crawl with the previous mask as the prior (method "grow").

Methods (one click per target, long run forward, never reseeded):
  C0  crawl at the seed frame only; the tracking context is the dense KLT tracks (cell 16, round 4 cache) inside the
      mask; the mask is carried by the step's similarity fit; the dot moves by the distance-weighted similarity fit of the
      context tracks, the "non-background" ones (residual to the RANSAC background above the round 4 threshold) or all
  C1  as C0, re-crawled every N frames with the carried mask as the prior (identity by overlap with the carried mask)
  C2  C0 / C1 prediction, then the H3 patch refinement (NCC on the 1/2 grey, patch 128, radius 32) centred on it
  C3  region template: masked NCC of the crawled region (bounding box of the carried mask, masked) instead of the fixed
      128 px square
Stages (python analysis-scripts/track/point_eval6.py STAGE --labels CSV --root R2 --root3 R3 --root4 R4 --out OUT):
rgb (1/4 RGB cache), explore (seed crawls and mask images), run, report, timing, images. Environment: MAGPIE_SHARPLIB.
Raws and the labels are read only.
"""

import argparse
import ctypes
import json
import os
import pickle
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import point_eval as pe  # noqa: E402
import point_eval2 as p2  # noqa: E402
import point_eval3 as p3  # noqa: E402
import point_eval4 as p4  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from field import cr3, imgapi, tjdec, track  # noqa: E402

CS = 4  # crawl decode scale: 1/4 RGB (as the Crawl Tracker)
BOOT = 2000  # bootstrap resamples (clusters = bursts)
DECODE_JOBS = 4  # threads decoding the RGB frames


# ---- the 1/4 RGB cache -------------------------------------------------------------------------------------


def _decode_rgb(path):
    jpg = cr3.read_cr3(path)[1]
    return np.ascontiguousarray(tjdec.decode(jpg, None, scale=CS, gray=False))


def rgb_one(args):
    root, out, burst, bursts_dir = args
    o = os.path.join(out, 'cache6', burst)
    f = os.path.join(o, 'rgb4.npy')
    if os.path.exists(f):
        return burst, 'cached'
    os.makedirs(o, exist_ok=True)
    paths = pe.burst_paths(bursts_dir, burst)
    t0 = time.perf_counter()
    with ThreadPoolExecutor(DECODE_JOBS) as ex:
        fr = list(ex.map(_decode_rgb, paths))
    g4 = np.load(os.path.join(root, 'cache', burst, 'g4.npy'), mmap_mode='r')
    assert fr[0].shape[:2] == g4.shape[1:], (fr[0].shape, g4.shape)
    np.save(f + '.tmp.npy', np.stack(fr))
    os.replace(f + '.tmp.npy', f)
    return burst, f'{len(fr)} frames {fr[0].shape} {time.perf_counter() - t0:.1f} s'


def rgb_stage(a):
    from multiprocessing import Pool

    ns = p3.burst_frames(a.root)
    jobs = [(a.root, a.out, b, a.bursts) for b in ns if not a.only or b in a.only.split(',')]
    with Pool(min(a.jobs, len(jobs))) as pool:
        for r in pool.imap_unordered(rgb_one, jobs):
            print(*r, flush=True)


# ---- the crawl call ----------------------------------------------------------------------------------------

MASK_M = 128  # the crawl's mask is resampled to this many px a side over its box


def crawl(rgb, prior, box, grow, dil, max_side=320, m=MASK_M):
    """sharp_crawl_at on the 1/4 RGB frame at box (full-res px; the library's candidate box) with the prior mask (bool,
    over the box) or None (the ellipse in box); -> dict(box full px, conf, area full px^2, iou, cover, mask (m, m) bool
    over the returned box, ms) or None when nothing was crawled. As field.track.crawl with a larger mask and max_side."""
    lib = track._load()
    if lib is None:
        raise SystemExit(f'no crawl export: {track.status()}')
    b = (ctypes.c_float * 4)(*(float(v) / CS for v in box))
    if not (b[2] - b[0] >= 2 and b[3] - b[1] >= 2):
        return None
    p = None if prior is None else np.ascontiguousarray(prior, np.uint8)
    r = track._CrawlRes()
    mk = np.zeros((m, m), np.uint8)
    rgb_im, _k1 = imgapi.view(rgb)
    mask_im, _k2 = imgapi.view(mk)
    prior_im = None if p is None else imgapi.view(p)[0]
    rc = lib.sharp_crawl_at(
        ctypes.byref(rgb_im),
        None if p is None else ctypes.byref(prior_im),
        ctypes.byref(b),
        float(grow),
        float(dil),
        int(max_side),
        ctypes.byref(r),
        ctypes.byref(mask_im),
    )
    if rc != 0 or not r.conf > 0:
        return None
    return dict(
        box=tuple(float(v) * CS for v in r.box),
        conf=float(r.conf),
        area=float(r.area) * CS * CS,
        iou=float(r.iou),
        cover=float(r.cover),
        mask=mk > 0,
        ms=float(r.ms),
    )


# ---- the seed crawl (a click -> a region) -----------------------------------------------------------------

SEED_GROW_STOP = 1.15  # the grow loop stops when the mask's area grows by less than this factor
MAX_AREA = 0.25  # ... or when the mask covers more than this share of the frame (a leak onto the background)


def seed_box(p, side):
    """-> the square box of full-res side `side` centred on the click p"""
    h = 0.5 * side
    return (p[0] - h, p[1] - h, p[0] + h, p[1] + h)


def clip_box(b, W, H):
    return (max(0.0, b[0]), max(0.0, b[1]), min(float(W), b[2]), min(float(H), b[3]))


def seed_crawl(rgb, p, W, H, side_pct, dil, grow, iters, dil2=0.15, grow2=0.5):
    """-> the Region Crawler seeded from the click p (full px): the first crawl is the ellipse in the square box of
    side_pct % of the image width (dilation dil, region grown by grow x its side); then up to iters - 1 crawls seeded
    with the previous mask over its bounding box (dilation dil2, grow2) while the area grows by SEED_GROW_STOP or
    more and stays under MAX_AREA of the frame. dict(box, mask (MASK_M x MASK_M over box), area, conf, n_crawl, ms
    (total), hist (boxes)) or None when the first crawl separates nothing"""
    t0 = time.perf_counter()
    c = crawl(rgb, None, clip_box(seed_box(p, side_pct / 100.0 * W), W, H), grow, dil)
    if c is None:
        return None
    hist = [c['box']]
    n = 1
    for _ in range(iters - 1):
        nb = clip_box(c['box'], W, H)
        d = crawl(rgb, c['mask'], nb, grow2, dil2)
        n += 1
        if d is None or d['area'] < SEED_GROW_STOP * c['area'] or d['area'] > MAX_AREA * W * H:
            break
        c = d
        hist.append(c['box'])
    c = dict(c)
    c.update(n_crawl=n, ms=(time.perf_counter() - t0) * 1000, hist=hist)
    return c


def box_iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    i = ix * iy
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i
    return i / u if u > 0 else 0.0


def seed_list(a):
    """-> [dict(burst, t, kind, k0, p0, ubox (user box at the seed or None), W, H, n)] of the long-run targets in a
    fixed order"""
    ns = p3.burst_frames(a.root)
    tgs = p3.load_targets(a.labels, ns)
    out = []
    for (b, t), tg in tgs.items():
        if a.only and b not in a.only.split(','):
            continue
        k0 = int(tg.f[tg.vis][0])
        i = tg.at(k0)
        ub = tuple(tg.box[i]) if tg.kind == 'box' else None
        out.append(dict(burst=b, t=t, kind=tg.kind, k0=k0, p0=tg.c[i].copy(), ubox=ub, n=ns[b]))
    return out


def rgb_of(out, burst):
    return np.load(os.path.join(out, 'cache6', burst, 'rgb4.npy'), mmap_mode='r')


# ---- the seed stage ----------------------------------------------------------------------------------------

SEEDS = {'a': (4.0, 0.5, 2.0, 4), 'b': (2.0, 1.0, 2.0, 4)}  # seed configs: side % of the width, dilate, grow, crawls
DENS6 = 16  # KLT grid cell (as round 4's headline)
MINP = 3  # context tracks needed in the mask for a fit, else the dot coasts
SIGS6 = (0, 3, 6)  # dot fit: 0 = every context track, else Gaussian weight sigma of the distance to the dot, % width
MODELS6 = ('T', 'S')  # translation or similarity (scale about the weighted centroid, rotation ignored)
KS6 = (3.0, 6.0)  # moving threshold of the round 4 segmentation (only for the non-background context)
C1_N = (5, 10, 20)  # C1: frames between re-crawls
C1_MODE = ('d', 'p')  # C1: seed of the re-crawl, the dot ('d') or the carried mask as the prior ('p')
C1_OV = (0.3, 0.5)  # C1: least raster IoU of the new mask with the carried one to be accepted
C2_R = (16, 32)  # C2: H3 patch search radius, 1/2 grey px
C3_R = (8, 16)  # C3: masked template search radius, 1/4 grey px
C3_FLOOR = (0.0, 0.3)  # C3: least NCC score to apply the template's shift
C3_TMAX = 128  # C3: template side limit, 1/4 grey px (a larger region is cropped around its centre)
RASTER = 64  # C1: samples a side of the identity test


def seed_file(out, burst, t, s):
    return os.path.join(out, 'cache6', burst, f'seed_{t}_{s}.pkl')


def seeds_stage(a):
    """seed crawl of every target and seed config -> OUT/cache6/<burst>/seed_<t>_<s>.pkl and a summary (OUT/seeds6.txt)"""
    ns = p3.burst_frames(a.root)
    L = ['SEED CRAWLS (one click per target at its first visible label): config side %, dilate, grow, crawls']
    for s in seed_list(a):
        rgb = np.ascontiguousarray(rgb_of(a.out, s['burst'])[s['k0']])
        meta = json.load(open(os.path.join(a.root, 'cache', s['burst'], 'meta.json')))
        W, H = meta['w'], meta['h']
        for sk, cfg in SEEDS.items():
            r = seed_crawl(rgb, s['p0'], W, H, *cfg)
            with open(seed_file(a.out, s['burst'], s['t'], sk), 'wb') as f:
                pickle.dump(r, f)
            if r is None:
                L.append(f'  {s["burst"]} t{s["t"]} {s["kind"]} seed {sk}: none')
                continue
            iou = box_iou(r['box'], s['ubox']) if s['ubox'] else float('nan')
            L.append(
                f'  {s["burst"]} t{s["t"]} {s["kind"]} seed {sk}: area {100 * r["area"] / W / H:.2f} % conf {r["conf"]:.2f} '
                f'crawls {r["n_crawl"]} {r["ms"]:.0f} ms bbox-vs-user-box IoU {iou:.2f}'
            )
    open(os.path.join(a.out, 'seeds6.txt'), 'w').write('\n'.join(L) + '\n')
    print('\n'.join(L))


# ---- the region core ---------------------------------------------------------------------------------------


def in_mask(mask, box, P):
    """-> (n,) bool: which of the points P (n, 2, full px) fall in the mask (MASK_M x MASK_M, stretched over box)"""
    x0, y0, x1, y1 = box
    out = np.zeros(len(P), bool)
    if x1 - x0 <= 1 or y1 - y0 <= 1 or not len(P):
        return out
    u = np.floor((P[:, 0] - x0) / (x1 - x0) * MASK_M).astype(int)
    v = np.floor((P[:, 1] - y0) / (y1 - y0) * MASK_M).astype(int)
    ok = (u >= 0) & (u < MASK_M) & (v >= 0) & (v < MASK_M)
    out[ok] = mask[v[ok], u[ok]]
    return out


def raster_iou(ma, ba, mb, bb):
    """-> IoU of two masks (each stretched over its own box) sampled on a RASTER x RASTER grid over the union box"""
    x0, y0, x1, y1 = min(ba[0], bb[0]), min(ba[1], bb[1]), max(ba[2], bb[2]), max(ba[3], bb[3])
    g = (np.arange(RASTER) + 0.5) / RASTER
    X, Y = np.meshgrid(x0 + g * (x1 - x0), y0 + g * (y1 - y0))
    P = np.stack([X.ravel(), Y.ravel()], 1)
    A, B = in_mask(ma, ba, P), in_mask(mb, bb, P)
    u = (A | B).sum()
    return float((A & B).sum() / u) if u else 0.0


def fit_region(p, P0, D, model, sig, w, spacing):
    """-> the step's motion of the context tracks (positions P0, displacements D): ('T', translation) or ('S', centroid,
    moved centroid, scale), the scale real (rotation ignored) and clipped to SCALE_CLIP. sig 0: median translation / equal
    weights, else Gaussian weights of the distance to the dot p (sig % of the width w)"""
    n = len(P0)
    if sig > 0:
        wt = np.exp(-((P0 - p) ** 2).sum(1) / (2.0 * (sig / 100.0 * w) ** 2))
        if wt.sum() < 1e-9:
            wt = np.ones(n)
    else:
        wt = np.ones(n)
    wt = wt / wt.sum()
    if model == 'S' and n >= 3:
        c, c1 = wt @ P0, wt @ (P0 + D)
        z, z1 = P0 - c, P0 + D - c1
        den = float((wt * (z**2).sum(1)).sum())
        if den > (0.5 * spacing) ** 2:
            sc = float(np.clip((wt * (z * z1).sum(1)).sum() / den, *p4.SCALE_CLIP))
            return ('S', c, c1, sc)
    return ('T', np.median(D, 0) if sig == 0 else wt @ D)


def apply_fit(T, X):
    X = np.asarray(X, float)
    return X + T[1] if T[0] == 'T' else T[2] + T[3] * (X - T[1])


def parse6(name):
    """-> (kind, base name or None, rest): 'C0_a_S3_n3' (kind C0, rest 'a_S3_n3'), 'C1(C0_a_S3_n3)_N5_md_o30' (kind C1, base
    the C0 name, rest 'N5_md_o30')"""
    if '(' not in name:
        return name.split('_')[0], None, name.split('_', 1)[1]
    i = name.index('(')
    d, j = 0, i
    while True:
        d += name[j] == '('
        d -= name[j] == ')'
        if d == 0:
            break
        j += 1
    return name[:i], name[i + 1 : j], name[j + 2 :]


def c0_names():
    out = []
    for sk in SEEDS:
        for m in MODELS6:
            for sg in SIGS6:
                out.append(f'C0_{sk}_{m}{sg}_a0')
                for K in KS6:
                    out.append(f'C0_{sk}_{m}{sg}_n{K:g}')
    return out


def c1_names(base):
    return [f'C1({base})_N{n}_m{m}_o{int(100 * o)}' for n in C1_N for m in C1_MODE for o in C1_OV]


def c2_names(bases):
    return [f'C2({b})_S{r}' for b in bases for r in C2_R]


def c3_names(bases):
    return [f'C3({b})_R{r}_f{int(100 * f)}' for b in bases for r in C3_R for f in C3_FLOOR]


class Core6:
    """the region state machine: the crawled mask of the seed frame, the context tracks inside it, the step's fit
    (predict), the mask carried by the fit (finish), optional re-crawls (C1). State in the dict st: mask (bool,
    MASK_M^2) and box (full px) or None, scale (cumulative), vres (coast velocity relative to the background), log."""

    def __init__(self, name):
        kind, base, rest = parse6(name)
        self.refresh = None
        if kind == 'C1':
            f = rest.split('_')
            self.refresh = (int(f[0][1:]), f[1][1], int(f[2][1:]) / 100.0)
            name = base
            kind, base, rest = parse6(name)
        f = rest.split('_')
        self.seed, self.model, self.sig = f[0], f[1][0], int(f[1][1:])
        self.sets, self.K = f[2][0], (float(f[2][1:]) if f[2][0] == 'n' else 3.0)

    def start(self, ctx, k0, p0):
        with open(seed_file(ctx.out6, ctx.burst, ctx.tid, self.seed), 'rb') as f:
            sd = pickle.load(f)
        st = dict(
            mask=None if sd is None else sd['mask'],
            box=None if sd is None else sd['box'],
            scale=1.0,
            vres=np.zeros(2),
            log=[],
            k0=k0,
            seed_ok=sd is not None,
            n_crawl=0,
            acc=0,
            rej=0,
            late=0,
            masks=[],
        )
        return st

    def predict(self, ctx, st, k, p):
        """-> (the dot moved by the step's fit, info); mode 0 background carry (no mask), 1 fit, 2 coast"""
        segs, sp = ctx.seg(DENS6, self.K)
        sg = segs[k]
        M = sg['M']
        bgp = M[:, :2] @ p + M[:, 2]
        st['bgp'] = bgp
        T, n = None, 0
        if st['mask'] is not None and sg['n'] > 0:
            P0 = sg['P0'].astype(np.float64)
            sel = in_mask(st['mask'], st['box'], P0)
            if self.sets == 'n':
                sel &= sg['lab'] != -1
            n = int(sel.sum())
            if n >= MINP:
                T = fit_region(p, P0[sel], sg['D'][sel].astype(np.float64), self.model, self.sig, ctx.w, sp)
        if T is None:
            pf = bgp + st['vres']
            T = ('T', pf - p)
            st['mode'] = 2 if st['mask'] is not None else 0
        else:
            pf = apply_fit(T, p)
            st['mode'] = 1
        st['T'], st['pfit'], st['size'] = T, pf, n
        return pf

    def finish(self, ctx, st, k, p, pn, keep=False):
        """the step's result pn: the mask (box) follows the fit and the result's shift; re-crawl when due; log"""
        T, pf = st['T'], st['pfit']
        if st['mask'] is not None:
            b = st['box']
            A = apply_fit(T, np.array([[b[0], b[1]], [b[2], b[3]]])) + (pn - pf)
            st['box'] = (A[0, 0], A[0, 1], A[1, 0], A[1, 1])
        st['scale'] *= T[3] if T[0] == 'S' else 1.0
        st['vres'] = pn - st['bgp']
        k1 = k + 1
        if self.refresh and (k1 - st['k0']) % self.refresh[0] == 0:
            self.recrawl(ctx, st, k1, pn)
        st['log'].append(dict(size=st['size'], mode=st['mode'], scale=st['scale'], box=st['box']))
        if keep:
            st['masks'].append(st['mask'])

    def recrawl(self, ctx, st, k1, pn):
        mode, ov = self.refresh[1], self.refresh[2]
        rgb = np.ascontiguousarray(ctx.rgb[k1])
        if st['mask'] is None:  # no region yet: seed at the dot (a late seed, no identity to test)
            c = seed_crawl(rgb, pn, ctx.w, ctx.h, *SEEDS[self.seed])
            st['n_crawl'] += 1
            if c is not None:
                st['mask'], st['box'], st['late'] = c['mask'], c['box'], st['late'] + 1
            return
        if mode == 'd':
            c = seed_crawl(rgb, pn, ctx.w, ctx.h, *SEEDS[self.seed])
        else:
            c = crawl(rgb, st['mask'], clip_box(st['box'], ctx.w, ctx.h), 0.5, 0.15)
        st['n_crawl'] += 1
        if c is not None and raster_iou(c['mask'], c['box'], st['mask'], st['box']) >= ov:
            st['mask'], st['box'] = c['mask'], c['box']
            st['acc'] += 1
        else:
            st['rej'] += 1


class CTrack:
    """C0 / C1: the fit of the region is the result"""

    def __init__(self, name):
        self.core = Core6(name)

    def start(self, ctx, k0, p0):
        return self.core.start(ctx, k0, p0)

    def step(self, ctx, st, k, p, dirn, keep=False):
        pn = self.core.predict(ctx, st, k, p)
        self.core.finish(ctx, st, k, p, pn, keep)
        return pn, np.nan, float(st['size'])

    def aux(self, st):
        return float(st['mode'])


class C2Track(pe.M3):
    """C2: the H3 patch search (128 px patch, 1/2 grey, drift correction) centred on the region fit"""

    def __init__(self, name):
        kind, base, rest = parse6(name)
        super().__init__(128, int(rest[1:]), 'd')
        self.core = Core6(base)

    def start(self, ctx, k0, p0):
        st = super().start(ctx, k0, p0)
        st['c'] = self.core.start(ctx, k0, p0)
        return st

    def predict(self, ctx, st, k, p, dirn):
        return self.core.predict(ctx, st['c'], k, p) / ctx.s2

    def step(self, ctx, st, k, p, dirn, keep=False):
        pn, fb, sc = super().step(ctx, st, k, p, dirn)
        self.core.finish(ctx, st['c'], k, p, pn, keep)
        return pn, fb, float(st['c']['size'])

    def aux(self, st):
        return float(st['c']['mode'])


def masked_ncc(region, T, m):
    """-> normalised cross-correlation map ((H - th + 1) x (W - tw + 1)) of the template T (th x tw) over its mask m
    (0/1 float) against region: sum m (T - mean_m T)(I - mean_m I) over the masked pixels, three FFT correlations"""
    th, tw = T.shape
    n = float(m.sum())
    region = region.astype(np.float64) - float(region.mean())
    mu = float((m * T).sum() / n)
    Tz = m * (T - mu)
    tn = float(np.sqrt((Tz**2).sum()))
    shp = region.shape
    oh, ow = shp[0] - th + 1, shp[1] - tw + 1
    RF, R2F = np.fft.rfft2(region), np.fft.rfft2(region**2)

    def corr(F, K):
        return np.fft.irfft2(F * np.conj(np.fft.rfft2(K, s=shp)), s=shp)[:oh, :ow]

    cross, s1, s2 = corr(RF, Tz), corr(RF, m), corr(R2F, m)
    var = np.maximum(s2 - s1**2 / n, 0.0)
    ok = (var > n) & (tn > 1e-6)
    return np.where(ok, cross / (tn * np.sqrt(np.maximum(var, 1e-9)) + 1e-9), 0.0)


class C3Track:
    """C3: region template. The template is the carried mask's bounding box cut from the 1/4 grey of frame k (pixels
    outside the mask do not count), searched in frame k + 1 around the region fit in a window of +-R px; the shift is
    applied when the peak score is at least the floor"""

    def __init__(self, name):
        kind, base, rest = parse6(name)
        f = rest.split('_')
        self.R, self.floor = int(f[0][1:]), int(f[1][1:]) / 100.0
        self.core = Core6(base)

    def start(self, ctx, k0, p0):
        return self.core.start(ctx, k0, p0)

    def aux(self, st):
        return float(st['mode'])

    def step(self, ctx, st, k, p, dirn, keep=False):
        pf = self.core.predict(ctx, st, k, p)
        pn, score = pf, np.nan
        if st['mode'] == 1:
            s4, R = ctx.s4, self.R
            x0, y0, x1, y1 = (v / s4 for v in st['box'])
            tw, th = int(np.clip(round(x1 - x0), 8, C3_TMAX)), int(np.clip(round(y1 - y0), 8, C3_TMAX))
            wx, wy = int(round(0.5 * (x0 + x1) - tw / 2)), int(round(0.5 * (y0 + y1) - th / 2))
            u = np.floor((wx + np.arange(tw) + 0.5 - x0) / max(x1 - x0, 1e-6) * MASK_M).astype(int)
            v = np.floor((wy + np.arange(th) + 0.5 - y0) / max(y1 - y0, 1e-6) * MASK_M).astype(int)
            uu, vv = np.meshgrid(np.clip(u, 0, MASK_M - 1), np.clip(v, 0, MASK_M - 1))
            ok = ((u >= 0) & (u < MASK_M))[None, :] & ((v >= 0) & (v < MASK_M))[:, None]
            m = (st['mask'][vv, uu] & ok).astype(np.float64)
            if m.sum() >= 16:
                T = pe._crop(ctx.g4[k], wx, wy, tw, th).astype(np.float64)
                disp = (pf - p) / s4
                q = (int(round(disp[0])), int(round(disp[1])))
                region = pe._crop(ctx.g4[k + 1], wx + q[0] - R, wy + q[1] - R, tw + 2 * R, th + 2 * R)
                mp = masked_ncc(region, T, m)
                ry, rx, score = pe._peak(mp)
                if score >= self.floor:
                    pn = pf + (np.array([q[0] - R + rx, q[1] - R + ry]) - disp) * s4
        self.core.finish(ctx, st, k, p, pn, keep)
        return pn, np.nan, score


def build6(name):
    kind = parse6(name)[0]
    if kind in ('C0', 'C1'):
        return CTrack(name)
    if kind == 'C2':
        return C2Track(name)
    if kind == 'C3':
        return C3Track(name)
    return p4.build4(name)


class Ctx6(p4.Ctx4):
    """Ctx4 plus the 1/4 grey (C3), the 1/4 RGB (C1) and the folder of this round"""

    def __init__(self, root, root3, root4, out, burst):
        super().__init__(root, root3, root4, burst)
        self.out6 = out
        g4 = np.load(os.path.join(root, 'cache', burst, 'g4.npy'), mmap_mode='r')
        self.g4, self.s4 = g4, self.w / g4.shape[2]
        self.rgb = rgb_of(out, burst)
        self.tid = None


def carry6(ctx, name, k0, p0, tid, keep=False):
    """-> (P, FB, SC, AUX, g) of the method `name` seeded at k0 with p0 over the frames k0 .. n - 1; g holds per frame
    the context size, mode (0 no mask, 1 fit, 2 coast), cumulative scale, the carried mask box (m, 4), and the run's seed /
    re-crawl counts (and the masks per frame with keep)"""
    ctx.tid = tid
    tk = build6(name)
    st = tk.start(ctx, k0, p0)
    core = st['c'] if 'c' in st else st
    nst = ctx.n - 1 - k0
    P = np.full((nst + 1, 2), np.nan)
    FB, SC, AUX = (np.full(nst + 1, np.nan) for _ in range(3))
    P[0] = p0
    p = np.array(p0, float)
    for j in range(nst):
        p, fb, sc = tk.step(ctx, st, k0 + j, p, 1, keep)
        P[j + 1], FB[j + 1], SC[j + 1], AUX[j + 1] = p, fb, sc, tk.aux(st)
    m = nst + 1
    g = dict(size=np.full(m, np.nan), mode=np.zeros(m, np.int8), scale=np.ones(m), bbox=np.full((m, 4), np.nan))
    for j, inf in enumerate(core['log']):
        g['size'][j + 1], g['mode'][j + 1], g['scale'][j + 1] = inf['size'], inf['mode'], inf['scale']
        if inf['box'] is not None:
            g['bbox'][j + 1] = inf['box']
    for key in ('seed_ok', 'n_crawl', 'acc', 'rej', 'late'):
        g[key] = core[key]
    if keep:
        g['masks'] = core['masks']
    return P, FB, SC, AUX, g


# ---- the long runs -----------------------------------------------------------------------------------------


def run_burst6(args):
    root, root3, root4, out, burst, names, recs3 = args
    ctx = Ctx6(root, root3, root4, out, burst)
    res = {}
    for rec in recs3:
        if rec['burst'] != burst:
            continue
        p0 = rec['truth'][0].copy()
        res[(burst, rec['target'])] = {nm: carry6(ctx, nm, rec['k0'], p0, rec['target']) for nm in names}
    print(burst, len(res), 'runs', flush=True)
    return res


def load_recs(a, files=(), with_r4=False):
    """-> (recs with every method of the given round 6 result files (and round 4's G, GH with with_r4) merged into
    rec['m'] and rec['g'], names)"""
    with open(os.path.join(a.root3, 'results3.pkl'), 'rb') as f:
        recs = pickle.load(f)
    names = list(p3.all_names3())
    srcs = [os.path.join(a.out, f) for f in files]
    if with_r4:
        srcs.append(os.path.join(a.root4, 'results4.pkl'))
    for src in srcs:
        with open(src, 'rb') as f:
            res = pickle.load(f)
        new = None
        for r in recs:
            d = res.get((r['burst'], r['target']))
            if d is None:
                continue
            r.setdefault('g', {})
            for nm, (P, FB, SC, AUX, g) in d.items():
                r['m'][nm] = (P, FB, SC, AUX)
                r['g'][nm] = g
            new = list(d)
        names += new or []
    return recs, names


def pick_in_sample(a, fam_files, fam_names):
    """-> the in-sample best config (hit@3, ties hit@1, median error) of fam_names from the result files fam_files"""
    recs, names = load_recs(a, fam_files)
    R = p3.Rows(recs, names, p3.box_diag(p3.load_targets(a.labels, p3.burst_frames(a.root))))
    return p3.choose3(R, fam_names, R.vis)[1]


def names_of(a, method):
    """-> the config names of a method; C1, C2, C3 are built on the in-sample picks of the earlier ones"""
    if method == 'c0':
        return c0_names()
    b0 = pick_in_sample(a, ['results6_c0.pkl'], c0_names())
    if method == 'c1':
        return c1_names(b0)
    b1 = pick_in_sample(a, ['results6_c0.pkl', 'results6_c1.pkl'], c1_names(b0))
    print('bases', b0, b1, flush=True)
    return c2_names([b0, b1]) if method == 'c2' else c3_names([b0, b1])


def run_stage(a):
    """long runs of one method family (--method c0|c1|c2|c3) over every burst -> OUT/results6_<method>.pkl"""
    from multiprocessing import Pool

    with open(os.path.join(a.root3, 'results3.pkl'), 'rb') as f:
        recs3 = pickle.load(f)
    bursts = sorted({r['burst'] for r in recs3})
    if a.only:
        bursts = [b for b in bursts if b in a.only.split(',')]
    names = names_of(a, a.method)
    print(len(names), 'configs', a.method, flush=True)
    t0 = time.perf_counter()
    with Pool(min(len(bursts), a.jobs)) as pool:
        res = pool.map(run_burst6, [(a.root, a.root3, a.root4, a.out, b, names, recs3) for b in bursts], chunksize=1)
    out = {k: v for rr in res for k, v in rr.items()}
    with open(os.path.join(a.out, f'results6_{a.method}.pkl'), 'wb') as f:
        pickle.dump(out, f)
    json.dump(names, open(os.path.join(a.out, f'names6_{a.method}.json'), 'w'), indent=1)
    print(f'{len(out)} runs, {len(names)} configs, {time.perf_counter() - t0:.0f} s', flush=True)


# ---- the report --------------------------------------------------------------------------------------------

FAMS6 = ('c0', 'c1', 'c2', 'c3')


def fam_names(a, m):
    return c0_names() if m == 'c0' else json.load(open(os.path.join(a.out, f'names6_{m}.json')))


def columns6(a, R):
    """-> (labels, X held-out, XI in-sample, picks {label: (lobo, in-sample)}): the round 3 columns, G[L] and GH[L] of
    round 4, and C0[L] .. C3[L] (LOBO pick over each family; C1 .. C3 are built on the in-sample picks of the earlier)"""
    labels, X, XI, picks = p3.columns(R)
    X, XI, labels = X[:, :-1], XI[:, :-1], labels[:-1]
    X, XI = [X], [XI]
    fams = [('G[L]', p4.g_names('G')), ('GH[L]', p4.g_names('GH'))] + [
        (m.upper() + '[L]', fam_names(a, m)) for m in FAMS6
    ]
    for lab, nms in fams:
        lobo, ins = p3.choose3(R, nms, R.vis)
        picks[lab] = (lobo, ins)
        labels.append(lab)
        X.append(p3.lobo_col(R, lobo)[:, None])
        XI.append(R.col(ins)[:, None])
    X, XI = np.hstack(X), np.hstack(XI)
    labels.append('oracle')
    X = np.hstack([X, X.min(1, keepdims=True)])
    XI = np.hstack([XI, XI.min(1, keepdims=True)])
    return labels, X, XI, picks


def dim_table6(R, nms, title):
    """-> report lines: in-sample hit@3 / hit@1 % averaged over the configs with each value of each C0 dimension"""
    h3 = np.array([(R.col(n)[R.vis] < 3).mean() * 100 for n in nms])
    h1 = np.array([(R.col(n)[R.vis] < 1).mean() * 100 for n in nms])
    L = [f'{title} DIMENSIONS (mean over the configs with that value of in-sample hit@3 / hit@1 %)']
    P = [n.split('_') for n in nms]
    keys = dict(
        seed=lambda p: p[1],
        model=lambda p: p[2][0],
        sigma=lambda p: p[2][1:],
        context=lambda p: 'non-background' if p[3][0] == 'n' else 'all in mask',
        K=lambda p: p[3][1:] if p[3][0] == 'n' else '-',
    )
    for k, fn in keys.items():
        vals = sorted({fn(p) for p in P})
        L.append(
            f'  {k}: '
            + ', '.join(
                f'{v}: {h3[[i for i, p in enumerate(P) if fn(p) == v]].mean():.1f} / {h1[[i for i, p in enumerate(P) if fn(p) == v]].mean():.1f}'
                for v in vals
            )
        )
    o = np.lexsort((-h1, -h3))[:8]
    L.append('  top 8 (in-sample): ' + '; '.join(f'{nms[i]} {h3[i]:.1f}/{h1[i]:.1f}' for i in o))
    L.append(f'  best {h3.max():.1f}, mean {h3.mean():.1f}, worst {h3.min():.1f}')
    return L


def config_table6(R, nms, title):
    """-> report lines: every config of a family, in-sample hit@3 / hit@1 / median error on the visible rows"""
    L = [f'{title}: every config, in-sample hit@3 / hit@1 % / median error % width (visible rows)']
    for n in nms:
        e = R.col(n)[R.vis]
        L.append(f'  {n:44s} {100 * (e < 3).mean():5.1f} / {100 * (e < 1).mean():5.1f} / {np.median(e):6.2f}')
    return L


def box_block6(recs, R, picks):
    """-> report lines: box targets, visible rows after the seed: IoU with the user's box of the carried box (seed size
    x the method's cumulative scale, centred on the dot) for H3 and the C picks, and of the carried mask's bounding
    box (the free subject box) for the C picks"""
    rows, runs = {}, []
    nm = {k: picks[k][1] for k in ('C0[L]', 'C1[L]', 'C2[L]', 'C3[L]')}
    for r in recs:
        if r['kind'] != 'box':
            continue
        tb = r['truthbox']
        sz = np.array([tb[0, 2] - tb[0, 0], tb[0, 3] - tb[0, 1]])
        sel = np.where(r['vis'] & np.isfinite(tb[:, 0]))[0]
        sel = sel[sel >= 1]

        def box_from(P, sc):
            return np.stack(
                [
                    P[:, 0] - sz[0] * sc / 2,
                    P[:, 1] - sz[1] * sc / 2,
                    P[:, 0] + sz[0] * sc / 2,
                    P[:, 1] + sz[1] * sc / 2,
                ],
                1,
            )

        one = np.ones(len(r['frames']))
        rows.setdefault('H3 (fixed size)', []).append(p4.iou(box_from(r['m'][p4.H3_NAME][0], one)[sel], tb[sel]))
        for k, n in nm.items():
            g = r['g'][n]
            rows.setdefault(f'{k[:2]} carried box ({n})', []).append(
                p4.iou(box_from(r['m'][n][0], g['scale'])[sel], tb[sel])
            )
            gb = g['bbox'][sel]
            rows.setdefault(f'{k[:2]} mask bbox (free box)', []).append(
                np.where(np.isfinite(gb[:, 0]), p4.iou(np.nan_to_num(gb), tb[sel]), 0.0)
            )
        runs.append((r['burst'].split('-')[0], r['target'], len(sel)))
    L = [
        f'BOX TARGETS: IoU with the user box on visible rows after the seed (runs {runs}); median and share of rows with IoU >= 0.5'
    ]
    for k, v in rows.items():
        x = np.concatenate(v)
        L.append(f'  {k:62s} median IoU {np.median(x):.3f}, IoU>=0.5 {100 * (x >= 0.5).mean():5.1f} % (rows {len(x)})')
    return L


def diag_block6(recs, picks):
    """-> report lines: seed success, share of steps per mode and the crawl counts of the in-sample picks"""
    L = [
        'REGION DIAGNOSTICS of the in-sample picks: runs with a seed mask; share of steps with no mask / fitted / coasting; crawls, accepted, rejected, late seeds (sum over runs)'
    ]
    for k in ('C0[L]', 'C1[L]', 'C2[L]', 'C3[L]'):
        n = picks[k][1]
        ok = sum(r['g'][n]['seed_ok'] for r in recs)
        md = np.mean([[np.mean(r['g'][n]['mode'][1:] == v) for v in (0, 1, 2)] for r in recs], 0) * 100
        c = [sum(r['g'][n][q] for r in recs) for q in ('n_crawl', 'acc', 'rej', 'late')]
        L.append(
            f'  {n}: seed ok {ok}/{len(recs)}; steps {md[0]:.1f} / {md[1]:.1f} / {md[2]:.1f} %; crawls {c[0]} acc {c[1]} rej {c[2]} late {c[3]}'
        )
    return L


def report(a):
    recs, names = load_recs(a, [f'results6_{m}.pkl' for m in FAMS6], True)
    tgs = p3.load_targets(a.labels, p3.burst_frames(a.root))
    R = p3.Rows(recs, names, p3.box_diag(tgs))
    labels, X, XI, picks = columns6(a, R)
    show = ['S0', 'M0a', 'H3[L]', 'G[L]', 'GH[L]', 'C0[L]', 'C1[L]', 'C2[L]', 'C3[L]', 'oracle']
    jx = [labels.index(c) for c in show]
    Xs, XIs = X[:, jx], XI[:, jx]
    c0 = picks['C0[L]'][1]
    ok = np.array([recs[i]['g'][c0]['seed_ok'] for i in R.run])
    L = [
        'SPIKE 6 REPORT (Region Crawler as tracking context). truth = user labels (src user + prop_ok), one click per target (the seed), long run forward, never reseeded; all labels are human labels.',
        '',
    ]
    L += p3.count_block(a, R, recs, tgs) + ['']
    L += open(os.path.join(a.out, 'seeds6.txt')).read().rstrip().split('\n') + ['']
    L += p3.table_block('LONG RUN, held-out picks [L], truth set', R, show, Xs, R.vis, 'H3[L]') + ['']
    L += p3.table_block('LONG RUN, in-sample picks, truth set', R, show, XIs, R.vis, 'H3[L]') + ['']
    L += p3.table_block('LONG RUN, held-out picks, src=user only', R, show, Xs, R.vis & (R.src == 'user'), 'H3[L]') + [
        ''
    ]
    L += p3.table_block(
        f'LONG RUN, held-out picks, runs whose seed crawl worked for the in-sample C0 pick ({c0})',
        R,
        show,
        Xs,
        R.vis & ok,
        'H3[L]',
    ) + ['']
    L += p4.burst_table(R, show, Xs, ['H3[L]', 'GH[L]', 'C0[L]', 'C1[L]', 'C2[L]', 'C3[L]']) + ['']
    L += p3.survival_block(R, show, Xs) + ['']
    L += p3.recovery_block(R, show, Xs) + ['']
    L += p3.box_block(R, show, Xs) + ['']
    L += box_block6(recs, R, picks) + ['']
    L += diag_block6(recs, picks) + ['']
    L += dim_table6(R, fam_names(a, 'c0'), 'C0') + ['']
    for m in FAMS6:
        L += config_table6(R, fam_names(a, m), m.upper()) + ['']
    L.append('LOBO picks (held-out burst: config); in-sample pick last')
    for k in ('C0[L]', 'C1[L]', 'C2[L]', 'C3[L]'):
        lobo, ins = picks[k]
        L.append(f'  {k}: ' + ', '.join(f'{b.split("-")[0]}: {c}' for b, c in lobo.items()) + f' | in-sample {ins}')
    with open(os.path.join(a.out, 'report6.txt'), 'w') as f:
        f.write('\n'.join(L) + '\n')
    print('\n'.join(L))


# ---- images ------------------------------------------------------------------------------------------------

IMG_JOBS = (
    ('tern-flight-0807', 2),
    ('wagtail-flight-0503', 2),
    ('soccer-0613', 2),
    ('reeds-two-birds-0705', 2),
    ('crow-ground-0930', 1),
    ('crow-ground-0930', 2),
    ('crow-ground-0930', 3),
)
IMG_STEP = 5  # a cell every this many frames from the seed
IMG_CELL = (392, 294)  # cell size px
IMG_CROP = 280  # crop width, 1/4 RGB px (the height keeps the cell's aspect)


def images_stage(a):
    """OUT/images6/<burst>-t<target>.png: crops of the 1/4 RGB around the user's item at the seed and every IMG_STEP
    frames, with the carried mask of the best in-sample C pick (red tint, red box outline), the pick's dot (red cross), the
    H3 dot (blue cross) and the user's click / box (green)"""
    from PIL import Image, ImageDraw

    recs, names = load_recs(a, [f'results6_{m}.pkl' for m in FAMS6], True)
    R = p3.Rows(recs, names, p3.box_diag(p3.load_targets(a.labels, p3.burst_frames(a.root))))
    labels, X, XI, picks = columns6(a, R)
    cb = max(('C0[L]', 'C1[L]', 'C2[L]', 'C3[L]'), key=lambda k: float((XI[R.vis, labels.index(k)] < 3).mean()))
    name = picks[cb][1]
    print('C-best in-sample pick', cb, name)
    os.makedirs(os.path.join(a.out, 'images6'), exist_ok=True)
    cw, ch = IMG_CELL
    hw = IMG_CROP
    hh = int(IMG_CROP * ch / cw)
    for b, t in IMG_JOBS:
        r = next((q for q in recs if q['burst'] == b and q['target'] == t), None)
        if r is None:
            continue
        ctx = Ctx6(a.root, a.root3, a.root4, a.out, b)
        P, _, _, _, g = carry6(ctx, name, r['k0'], r['truth'][0].copy(), t, keep=True)
        masks = [None] + list(g['masks'])  # masks[j]: the mask carried into frame j (row 0: the seed mask)
        sd = pickle.load(open(seed_file(a.out, b, t, 'a'), 'rb'))
        masks[0] = None if sd is None else sd['mask']
        boxes = np.vstack([[np.nan] * 4, g['bbox'][1:]])
        boxes[0] = np.nan if sd is None else sd['box']
        H3 = r['m'][p4.H3_NAME][0]
        n = len(r['frames'])
        cells, last = [], r['truth'][0]
        for j in range(0, n, IMG_STEP):
            k = int(r['frames'][j])
            if np.isfinite(r['truth'][j][0]):
                last = r['truth'][j]
            c4 = last / CS
            x0, y0 = int(c4[0] - hw / 2), int(c4[1] - hh / 2)
            rr = np.stack([pe._crop(ctx.rgb[k][..., c], x0, y0, hw, hh) for c in range(3)], -1)
            im = Image.fromarray(np.clip(rr, 0, 255).astype(np.uint8)).resize((cw, ch))
            f = cw / hw / CS  # px of the cell per full px
            if masks[j] is not None and np.isfinite(boxes[j][0]):
                gx, gy = np.meshgrid((np.arange(cw) + 0.5) / f + x0 * CS, (np.arange(ch) + 0.5) / f + y0 * CS)
                inside = in_mask(masks[j], boxes[j], np.stack([gx.ravel(), gy.ravel()], 1)).reshape(ch, cw)
                arr = np.asarray(im).astype(np.float32)
                arr[inside] = 0.55 * arr[inside] + 0.45 * np.array([255, 40, 40])
                im = Image.fromarray(arr.astype(np.uint8))
            d = ImageDraw.Draw(im)

            def at(p):
                return (p[0] - x0 * CS) * f, (p[1] - y0 * CS) * f

            if np.isfinite(boxes[j][0]):
                bx = boxes[j]
                d.rectangle([*at(bx[:2]), *at(bx[2:])], outline=(255, 80, 80), width=2)
            for p, col in ((H3[j], (90, 140, 255)), (P[j], (255, 0, 0))):
                if np.isfinite(p[0]):
                    x, y = at(p)
                    d.line([(x - 10, y), (x + 10, y)], fill=col, width=3)
                    d.line([(x, y - 10), (x, y + 10)], fill=col, width=3)
            tru = r['truth'][j]
            if np.isfinite(tru[0]):
                x, y = at(tru)
                d.ellipse([x - 13, y - 13, x + 13, y + 13], outline=(0, 255, 0), width=3)
                tb = r['truthbox'][j]
                if r['kind'] == 'box' and np.isfinite(tb[0]):
                    d.rectangle([*at(tb[:2]), *at(tb[2:])], outline=(0, 255, 0), width=2)
            ec = np.hypot(*(P[j] - tru)) * 100 / r['w'] if np.isfinite(tru[0]) else np.nan
            eh = np.hypot(*(H3[j] - tru)) * 100 / r['w'] if np.isfinite(tru[0]) else np.nan
            st = 'vis' if r['vis'][j] else ('occl' if r['lab'][j] else 'no label')
            d.text(
                (4, 3),
                f'f{k} +{j} {st} err C {ec:.1f} H3 {eh:.1f} %w' + ('' if masks[j] is not None else ' (no mask)'),
                fill=(255, 255, 0),
            )
            cells.append(im)
        per = 4
        rows = [cells[i : i + per] for i in range(0, len(cells), per)]
        sheet = Image.new('RGB', (cw * per, ch * len(rows) + 18), (0, 0, 0))
        for ri, row in enumerate(rows):
            for ci, im in enumerate(row):
                sheet.paste(im, (ci * cw, 18 + ri * ch))
        ImageDraw.Draw(sheet).text(
            (4, 3),
            f'{b} t{t} {r["kind"]}: red tint/box = carried crawl mask of {name}, red cross = its dot, blue cross = H3, green = user click/box',
            fill=(255, 255, 255),
        )
        out = os.path.join(a.out, 'images6', f'{b}-t{t}.png')
        sheet.save(out)
        print(out)


def timing_stage(a):
    """per-step cost of the in-sample picks of C0 .. C3 (one process, one burst, every run of it; --only picks the burst)
    -> OUT/timing6.txt; the seed crawl costs are in the seed pickles (seeds6.txt)"""
    with open(os.path.join(a.root3, 'results3.pkl'), 'rb') as f:
        recs3 = pickle.load(f)
    burst = a.only or 'wagtail-flight-0503'
    b0 = pick_in_sample(a, ['results6_c0.pkl'], c0_names())
    b1 = pick_in_sample(a, ['results6_c0.pkl', 'results6_c1.pkl'], c1_names(b0))
    b2 = pick_in_sample(a, ['results6_c0.pkl', 'results6_c1.pkl', 'results6_c2.pkl'], fam_names(a, 'c2'))
    b3 = pick_in_sample(a, ['results6_c0.pkl', 'results6_c1.pkl', 'results6_c3.pkl'], fam_names(a, 'c3'))
    ctx = Ctx6(a.root, a.root3, a.root4, a.out, burst)
    lines = [f'burst {burst}; picks {b0} | {b1} | {b2} | {b3}']
    for lab, nm in (('C0', b0), ('C1', b1), ('C2', b2), ('C3', b3)):
        ts, steps = [], 0
        for rec in recs3:
            if rec['burst'] != burst:
                continue
            t0 = time.perf_counter()
            carry6(ctx, nm, rec['k0'], rec['truth'][0].copy(), rec['target'])
            ts.append(time.perf_counter() - t0)
            steps += ctx.n - 1 - rec['k0']
        lines.append(
            f'{lab}: {sum(ts) / steps * 1e3:.1f} ms per step over {steps} steps, {len(ts)} runs (KLT tracks read from cache, not included)'
        )
    txt = '\n'.join(lines)
    print(txt)
    open(os.path.join(a.out, 'timing6.txt'), 'w').write(txt + '\n')


# @@MAIN@@
def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('stage', choices=list(STAGES))
    ap.add_argument('--labels', required=True, help='scratch snapshot of points.csv')
    ap.add_argument('--root', required=True, help='round 1 / 2 scratch folder with cache/ (read only)')
    ap.add_argument('--root3', required=True, help='round 3 scratch folder: cache3, results3.pkl (read only)')
    ap.add_argument(
        '--root4', required=True, help='round 4 scratch folder: cache4 (dense KLT, segmentation; read only)'
    )
    ap.add_argument('--bursts', help='folder of the burst folders (CR3 symbolic links; read only), stage rgb')
    ap.add_argument('--out', required=True, help='round 6 scratch folder')
    ap.add_argument('--only', help='comma list of bursts')
    ap.add_argument('--jobs', type=int, default=5, help='processes')
    ap.add_argument('--method', default='c0', help='stage run: c0, c1, c2 or c3')
    a = ap.parse_args()
    STAGES[a.stage](a)


STAGES = {
    'rgb': rgb_stage,
    'seeds': seeds_stage,
    'run': run_stage,
    'report': report,
    'images': images_stage,
    'timing': timing_stage,
}

if __name__ == '__main__':
    main()
