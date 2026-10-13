# PROTOTYPE, not runtime code. eagle, 2026-10-15. numpy only (plus the repository's RAW readers, read only).
"""Registered Green Detail: the reference implementation for the production spec
(notes/2026-10-15-registered-green-detail-spec.md). Readable first; no speed tricks.

What it computes, per burst
---------------------------
1. Reference frame: the frame with the highest base Fusion Score p (merged11, before this term), among the frames that
   have an AF box. Its registered crop is CROP x CROP sensor px centred on its AF box centre, kept inside the image.
2. Template: the centre TEMPLATE x TEMPLATE sensor px of that crop, G1 plane only (TEMPLATE / 2 plane px a side).
3. Every other frame: decode a SEARCH x SEARCH sensor window centred on the reference's AF box centre (the part did not
   move) and, when the frame's own AF box centre is more than (SEARCH - TEMPLATE) / 4 sensor px away, one centred on that
   (the part moved). In each window, field.pairs.match_part finds the template (low-passed zero-mean NCC, noise ceiling).
   Accept the better window when: not at the search edge, ceiling > 0, score >= SCORE_MIN, ncc >= NCC_MIN, and the
   displaced crop lies inside the frame. The frame's crop = reference crop + displacement (an even number of sensor px,
   so the Bayer phase is kept and no resampling is needed).
4. Green Detail of each registered crop (gd_z, dimensionless):
       S      = G1 + G2s                       G2 moved onto the G1 positions (aliasmap.g2_on_g1, 16-tap Lanczos)
       hpS    = S - Gauss(S, sigma 1 plane px) in-band fine detail
       v      = a * m + b                      per-plane noise variance (DN^2); m = 5 x 5 box mean of S / 2 (DN above black)
       var_hp = v * (1 + gs) * g_hp            noise variance of hpS; gs = gain of the half-px shift, g_hp of the high-pass
       ok     = no px above SAT * (white - black) in a 9 x 9 neighbourhood, in G1 or G2
       E_S    = sum_ok(hpS^2 - var_hp) / n_ok  over the 16 x 16 plane-px tiles that are at least half ok
       gd_z   = E_S / (sum_ok var_hp / n_ok)    noise-debiased fine-detail power in units of its own noise power
5. Burst term: x = ln(max(gd_z, 0) + FLOOR); x_rel = x - median(x over the registered frames of the burst); a frame that
   is not registered (or a burst with fewer than MIN_REG registered frames) gets x_rel = 0.
6. Score: logit(p) = logit(p_base) + W_TERM * x_rel (no intercept: the burst's median frame keeps its p).

Run:
  python notes/eagle/proto/2026-10-15-rgd-reference.py                # synthetic self-test (no RAWs needed)
  $MAGPIE_PY notes/eagle/proto/2026-10-15-rgd-reference.py --parity [--bursts 3] [--jobs 8] [--out <csv>]
      re-registers bursts of set P (human Pair Rating fit set) and compares gd_z with the 2026-10-15 run
      (<scratch>/s1-term/reg_P.csv, column r_S1); writes the golden table (crop origins, gd_z, x_rel) for sparrow.
"""

import argparse
import csv
import importlib.util
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)

# ---------------------------------------------------------------------------------------------------------------------
# constants (sensor px unless stated)

CROP = 480  # side of the registered crop
TEMPLATE = 360  # side of the reference's template (centre of its crop)
SEARCH = 600  # side of a search window
MARGIN = 32  # decoded around the crop for the filters; MARGIN / 2 plane px are cut off after filtering
SCORE_MIN = 0.7  # pairs.SCORE_MIN: correlation over the ceiling the noise allows
NCC_MIN = 0.5  # pairs.NCC_MIN
HP_SIGMA = 1.0  # plane px, the Gaussian of the high-pass
TILE = 16  # plane px, the tile of the ok-share rule
SAT = 0.9  # saturation share of white - black
FLOOR = 0.1  # floor of the log term (keeps ln finite when the detail is below the noise)
MIN_REG = 2  # registered frames a burst needs for a burst-relative term
W_TERM = 2.19  # logit per unit x_rel (OFF fit on set P, human pair picks, 371 rows; 2.188 in reg-eval-main.txt)
SHIFT_TAPS = 8  # half-width of the Lanczos window (aliasmap.SHIFT_TAPS)


# ---------------------------------------------------------------------------------------------------------------------
# small filters (each equal to the one the 2026-10-15 run used; see 2026-10-14-alias-meter.py)


def half_shift_taps(s, n=SHIFT_TAPS):
    """taps of a Lanczos-windowed sinc that samples a plane at index i + s (s = +-0.5 plane px); they sum to 1"""
    m = np.arange(-n + 1, n + 1, dtype=float)
    x = s - m
    h = np.sinc(x) * np.sinc(x / n)
    return m.astype(int), h / h.sum()


def shift_axis(P, s, axis):
    """P resampled at index + s plane px along one axis, reflect padding"""
    m, h = half_shift_taps(s)
    pad = [(0, 0), (0, 0)]
    pad[axis] = (-m[0], m[-1])
    Q = np.pad(P, pad, mode='reflect')
    L = P.shape[axis]
    out = np.zeros(P.shape, float)
    for mi, hi in zip(m, h):
        sl = [slice(None), slice(None)]
        sl[axis] = slice(mi - m[0], mi - m[0] + L)
        out += hi * Q[tuple(sl)]
    return out


def g2_on_g1(G2, off):
    """G2 moved onto the G1 positions (field.aliasmap.g2_on_g1). off: G2 grid offset relative to G1, plane px (+-0.5)"""
    return shift_axis(shift_axis(G2, -off[0], 0), -off[1], 1)


def shift_noise_gain():
    """variance gain of white noise through the 2-D half-px shift: (sum h^2)^2 (aliasmap.noise_gains()[0])"""
    _, h = half_shift_taps(0.5)
    return float((h**2).sum() ** 2)


def gauss_taps(sigma):
    r = math.ceil(3 * sigma)
    t = np.arange(-r, r + 1)
    g = np.exp(-0.5 * (t / sigma) ** 2)
    return r, g / g.sum()


def gauss_blur(x, sigma):
    """separable Gaussian, radius ceil(3 sigma), reflect padding"""
    r, g = gauss_taps(sigma)
    p = np.pad(x, r, mode='reflect')
    y = sum(g[k] * p[k : k + x.shape[0], :] for k in range(2 * r + 1))
    return sum(g[k] * y[:, k : k + x.shape[1]] for k in range(2 * r + 1))


def hp_noise_gain(sigma):
    """variance gain of white noise through x - gauss_blur(x, sigma): 1 - 2 g0 + sum g^2 (2-D)"""
    r, g = gauss_taps(sigma)
    g2 = np.outer(g, g)
    return float(1 - 2 * g2[r, r] + (g2**2).sum())


def box_mean(x, r):
    """(2r+1)^2 box mean, reflect padding"""
    k = 2 * r + 1
    p = np.pad(x, r, mode='reflect')
    c = np.pad(np.cumsum(np.cumsum(p, 0), 1), ((1, 0), (1, 0)))
    return (c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / (k * k)


# ---------------------------------------------------------------------------------------------------------------------
# 4. Green Detail of one region


def green_detail(G1, G2, off2, a, b, white_mb, margin):
    """Green Detail of two black-subtracted green planes (DN, same index grid).
    off2: G2 grid offset relative to G1 (plane px); a (DN^2 per DN), b (DN^2): the noise line var = a m + b;
    white_mb: white minus black (DN) or None (no saturation mask); margin: plane px cut off every side after filtering.
    Returns dict(gd_z, E_S (DN^2), var_hp (DN^2), ok_share, tiles) or None when fewer than 4 tiles are usable or the
    noise model is missing"""
    if not (math.isfinite(a) and math.isfinite(b)) or a < 0 or a * 1000 + b <= 0:
        return None  # no noise model: no debiasing possible, no reading
    S = G1 + g2_on_g1(G2, off2)
    hpS = S - gauss_blur(S, HP_SIGMA)
    m = np.maximum(box_mean(S / 2, 2), 0.0)  # local signal above black, DN
    v = a * m + b  # per-plane noise variance, DN^2
    var_hp = v * (1 + shift_noise_gain()) * hp_noise_gain(HP_SIGMA)
    ok = np.ones(S.shape, bool)
    if white_mb is not None:
        sat = (G1 > SAT * white_mb) | (G2 > SAT * white_mb)
        ok = box_mean(sat.astype(float), 4) == 0  # no clipped px within 4 plane px
    sl = (slice(margin, -margin), slice(margin, -margin))
    e, var, ok = np.where(ok, hpS**2 - var_hp, 0.0)[sl], np.where(ok, var_hp, 0.0)[sl], ok[sl]
    ny, nx = e.shape[0] // TILE, e.shape[1] // TILE

    def tile_sum(x):
        return x[: ny * TILE, : nx * TILE].reshape(ny, TILE, nx, TILE).sum((1, 3)).ravel()

    n = tile_sum(ok.astype(float))
    keep = n > 0.5 * TILE * TILE  # a tile counts when more than half of it is free of clipping
    if keep.sum() < 4:
        return None
    n_ok = n[keep].sum()
    E_S = tile_sum(e)[keep].sum() / n_ok
    var_mean = tile_sum(var)[keep].sum() / n_ok
    return {
        'gd_z': E_S / var_mean,
        'E_S': E_S,
        'var_hp': var_mean,
        'ok_share': float(n_ok / (ny * nx * TILE * TILE)),
        'tiles': int(keep.sum()),
    }


# ---------------------------------------------------------------------------------------------------------------------
# RAW access (the runtime's readers)


def window_planes(path, inf, x0, y0, size):
    """black-subtracted planes of the sensor window [x0, x0 + size)^2, the G2 offset (plane px) and the sensor offset
    (row, col) of the first G1 sample"""
    from field import rawcrop, rawedge, rawfeat_cpp

    win = rawcrop.sensor(path, x0, y0, x0 + size, y0 + size)
    pl, off = rawedge.planes_of(win, inf['ph'], (x0, y0), inf['black'])
    g1 = rawfeat_cpp.plane_offsets(inf['ph'], (x0, y0))[1]
    return pl, off['G2'], g1


def origin(cx, cy, crop, size):
    """top-left of the size x size window centred on (cx, cy), inside the crop area, multiples of 4 (pairs._origin)"""
    cl, ct, cw, ch = crop
    x0 = min(max(int(cx - size / 2) & ~3, (cl + 3) & ~3), (cl + cw - size) & ~3)
    y0 = min(max(int(cy - size / 2) & ~3, (ct + 3) & ~3), (ct + ch - size) & ~3)
    return x0, y0


def region_gd(path, inf, ab, x0, y0, side=CROP):
    """Green Detail of the sensor square [x0, x0 + side)^2: decoded with MARGIN around it"""
    x0, y0 = int(x0) & ~1, int(y0) & ~1
    pl, off2, _g1 = window_planes(path, inf, x0 - MARGIN, y0 - MARGIN, side + 2 * MARGIN)
    wmb = inf['white'] - max(inf['black'])
    return green_detail(pl['G1'], pl['G2'], off2, ab[0], ab[1], wmb, MARGIN // 2)


# ---------------------------------------------------------------------------------------------------------------------
# 1-3. burst registration


def register_burst(frames, timer=None):
    """frames: list of dict(path, inf (rawcrop.info), ab (a, b), box (cx, cy) sensor px or None, p (base p or nan)).
    Returns (ref index, list of dict(ok, x0, y0, ncc, score, why)) with x0, y0 the top-left of each frame's crop"""
    from field import pairs

    t = timer or (lambda k, dt: None)
    cand = [k for k, f in enumerate(frames) if f['box'] is not None]
    if not cand:
        return None, [{'ok': 0, 'why': 'no AF box in the burst'} for _ in frames]
    ps = [f['p'] if math.isfinite(f['p']) else -1.0 for f in frames]
    ref = max(cand, key=lambda k: (ps[k], -k))  # highest base p, ties: the first
    R = frames[ref]
    cx, cy = R['box']
    x0, y0 = origin(cx, cy, R['inf']['crop'], CROP)
    t0 = time.perf_counter()
    plr, _o, g1r = window_planes(R['path'], R['inf'], x0, y0, CROP)
    k0 = (CROP - TEMPLATE) // 4  # plane index of the template's top-left inside the crop
    T = plr['G1'][k0 : k0 + TEMPLATE // 2, k0 : k0 + TEMPLATE // 2]
    tref = (y0 + g1r[0] + 2 * k0, x0 + g1r[1] + 2 * k0)  # template top-left, sensor (y, x)
    t('template', time.perf_counter() - t0)
    out = []
    for k, f in enumerate(frames):
        if k == ref:
            out.append({'ok': 1, 'x0': x0, 'y0': y0, 'ncc': 1.0, 'score': 1.0, 'why': 'reference'})
            continue
        centres = [(cx, cy)]
        if f['box'] is not None and math.hypot(f['box'][0] - cx, f['box'][1] - cy) > (SEARCH - TEMPLATE) / 4:
            centres.append(f['box'])
        best = None
        for hc in centres:
            t0 = time.perf_counter()
            wx, wy = origin(hc[0], hc[1], f['inf']['crop'], SEARCH)
            pl, _o, g1 = window_planes(f['path'], f['inf'], wx, wy, SEARCH)
            t('decode search', time.perf_counter() - t0)
            t0 = time.perf_counter()
            m = pairs.match_part(T, pl['G1'], R['ab'], f['ab'])
            t('match', time.perf_counter() - t0)
            m['pos'] = (wy + g1[0] + 2 * m['iy'], wx + g1[1] + 2 * m['ix'])
            m['good'] = (not m['edge']) and m['ceil'] > 0 and m['score'] >= SCORE_MIN and m['ncc'] >= NCC_MIN
            if best is None or (m['good'], m['score']) > (best['good'], best['score']):
                best = m
        r = {
            'ok': 0,
            'ncc': best['ncc'],
            'score': best['score'],
            'why': f'ncc {best["ncc"]:.2f} score {best["score"]:.2f}',
        }
        if best['good']:
            fx, fy = x0 + best['pos'][1] - tref[1], y0 + best['pos'][0] - tref[0]
            cl, ct, cw, ch = f['inf']['crop']
            if cl <= fx and ct <= fy and fx + CROP <= cl + cw and fy + CROP <= ct + ch:
                r.update(ok=1, x0=int(fx), y0=int(fy))
            else:
                r['why'] += ' outside'
        out.append(r)
    return ref, out


# ---------------------------------------------------------------------------------------------------------------------
# 5-6. the burst term and the score


def burst_term(gd_z, ok):
    """x_rel per frame: ln(max(gd_z, 0) + FLOOR) minus its median over the registered frames with a reading; 0 for the
    others and for a burst with fewer than MIN_REG such frames"""
    gd_z, ok = np.asarray(gd_z, float), np.asarray(ok, bool)
    use = ok & np.isfinite(gd_z)
    x_rel = np.zeros(len(gd_z))
    if use.sum() < MIN_REG:
        return x_rel
    x = np.log(np.maximum(gd_z[use], 0.0) + FLOOR)
    x_rel[use] = x - np.median(x)
    return x_rel


def apply_term(p_base, x_rel, w=W_TERM):
    """p after the term: logit(p) = logit(p_base) + w x_rel; NaN p stays NaN"""
    p = np.clip(np.asarray(p_base, float), 1e-6, 1 - 1e-6)
    z = np.log(p / (1 - p)) + w * np.asarray(x_rel, float)
    return np.where(np.isfinite(p_base), 1 / (1 + np.exp(-z)), np.nan)


# ---------------------------------------------------------------------------------------------------------------------
# synthetic self-test (no RAWs): Green Detail falls with blur and reads about 0 on noise; the term orders a burst


def synth_planes(rng, n, D_disc, level, a, b):
    """two green planes of a 1/f^2 texture (sensor grid 2n), blurred by a disc of diameter D_disc sensor px and a 2 x 2
    pixel box, sampled at G1 (2i, 2j+1) and G2 (2i+1, 2j), Poisson-Gaussian noise var = a m + b. Returns G1, G2, off2"""
    N = 2 * n
    fy, fx = np.fft.fftfreq(N)[:, None], np.fft.fftfreq(N)[None, :]
    f = np.hypot(fy, fx)
    spec = (rng.standard_normal((N, N)) + 1j * rng.standard_normal((N, N))) / np.maximum(f, 1.0 / N)
    img = np.real(np.fft.ifft2(spec))
    img = level * (1 + 0.5 * img / img.std())
    if D_disc > 0:  # disc OTF 2 J1(pi D f) / (pi D f) via its series, enough for f D < 4
        x = math.pi * D_disc * f
        J = np.where(x < 1e-6, 1.0, 2 * _j1(x) / np.maximum(x, 1e-12))
        img = np.real(np.fft.ifft2(np.fft.fft2(img) * J))
    img = np.real(np.fft.ifft2(np.fft.fft2(img) * np.sinc(fy) * np.sinc(fx)))  # pixel aperture
    G1, G2 = img[0::2, 1::2], img[1::2, 0::2]
    noisy = [P + rng.standard_normal(P.shape) * np.sqrt(a * np.maximum(P, 0) + b) for P in (G1, G2)]
    # G2 (row 2i+1, col 2j) relative to G1 (row 2i, col 2j+1): +0.5 plane px down, -0.5 plane px left
    return noisy[0], noisy[1], (0.5, -0.5)


def _j1(x):
    """Bessel J1 by its integral 1/pi int_0^pi cos(t - x sin t) dt (numpy only), on a 1-D grid, interpolated"""
    t = np.linspace(0, math.pi, 401)
    grid = np.linspace(0.0, float(x.max()) + 1e-9, 4001)
    j = np.trapezoid(np.cos(t[None, :] - grid[:, None] * np.sin(t[None, :])), t, axis=1) / math.pi
    return np.interp(x, grid, j)


def synthetic_test():
    rng = np.random.default_rng(7)
    a, b, level = 2.0, 30.0, 800.0  # about ISO 3200-like: noise sd about 40 DN at 800 DN
    print('Green Detail on a 240 x 240 plane-px texture (seed 7); a 2, b 30, level 800 DN')
    gds = []
    for D in (0.0, 1.5, 3.0, 4.5, 6.0):
        G1, G2, off2 = synth_planes(np.random.default_rng(11), 256, D, level, a, b)
        r = green_detail(G1, G2, off2, a, b, None, 8)
        gds.append(r['gd_z'])
        print(f'  disc {D:3.1f} px: gd_z {r["gd_z"]:8.3f}  E_S {r["E_S"]:9.1f} DN^2  var_hp {r["var_hp"]:7.1f} DN^2')
    flat = [level + rng.standard_normal((256, 256)) * math.sqrt(a * level + b) for _ in range(2)]
    r0 = green_detail(flat[0], flat[1], (0.5, -0.5), a, b, None, 8)
    print(f'  flat field, noise only: gd_z {r0["gd_z"]:+.4f} (expect about 0)')
    xr = burst_term(gds, [True] * len(gds))
    print('  x_rel of the 5-frame burst:', np.round(xr, 3))
    print('  p after the term from p_base 0.6:', np.round(apply_term(np.full(5, 0.6), xr), 3))
    assert all(gds[i] > gds[i + 1] for i in range(len(gds) - 1)), 'gd_z must fall with blur'
    assert abs(r0['gd_z']) < 0.05, 'gd_z on noise must be about 0'
    print('synthetic test: OK')


# ---------------------------------------------------------------------------------------------------------------------
# parity on set P (human Pair Rating fit set): re-run the registration and compare with the 2026-10-15 run


def _load(name, fn):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, fn))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def parity_burst(job):
    """job: list of (row, path, box JPEG px, p) of one P burst (2026-10-15-green-detail-reg-run.jobs_p)"""
    from field import framenoise, rawcrop

    s1run = _load('s1run', '2026-10-15-s1-term-run.py')
    times = {}

    def timer(k, dt):
        times.setdefault(k, []).append(dt)

    frames = []
    for row, path, box, p in job:
        path = s1run.frame_path(path)
        t0 = time.perf_counter()
        inf = rawcrop.info(path)
        timer('info', time.perf_counter() - t0)
        t0 = time.perf_counter()
        z = framenoise.measure_file(path, inf)
        timer('noise (runtime: in the row)', time.perf_counter() - t0)
        cxy = None if box is None else (inf['crop'][0] + box[0], inf['crop'][1] + box[1])
        frames.append(
            {'row': row, 'path': path, 'inf': inf, 'ab': (float(z['a']), float(z['b_g'])), 'box': cxy, 'p': p}
        )
    ref, reg = register_burst(frames, timer)
    gd = []
    for f, r in zip(frames, reg):
        g = None
        if r['ok']:
            t0 = time.perf_counter()
            g = region_gd(f['path'], f['inf'], f['ab'], r['x0'], r['y0'])
            timer('crop decode + Green Detail', time.perf_counter() - t0)
        gd.append(g['gd_z'] if g else math.nan)
    xr = burst_term(gd, [r['ok'] for r in reg])
    out = []
    for k, (f, r) in enumerate(zip(frames, reg)):
        row = f['row']
        out.append(
            {
                'item': row['item'],
                'frame': row['frame'],
                'ref': int(k == ref),
                'ok': r['ok'],
                'x0': r.get('x0', ''),
                'y0': r.get('y0', ''),
                'ncc': round(r.get('ncc', math.nan), 4),
                'score': round(r.get('score', math.nan), 4),
                'a': f['ab'][0],
                'b': f['ab'][1],
                'gd_z': gd[k],
                'x_rel': xr[k],
                'p_base': f['p'],
                'p_rgd': float(apply_term(np.array([f['p']]), np.array([xr[k]]))[0]),
                'old_ok': row.get('reg_ok', ''),
                'old_gd': row.get('r_S1', ''),
            }
        )
    return out, {k: (len(v), sum(v)) for k, v in times.items()}


def parity(n_bursts, jobs, out_csv):
    from multiprocessing import Pool

    regrun = _load('regrun', '2026-10-15-green-detail-reg-run.py')
    old = {
        (r['item'], r['frame']): r
        for r in csv.DictReader(open(os.path.join(regrun.s1run.OUT, 'reg_P.csv'), newline=''))
    }
    bursts = regrun.jobs_p()
    bursts.sort(key=lambda j: int(j[0][0]['item']))
    if n_bursts:
        bursts = bursts[:n_bursts]
    for j in bursts:  # carry the old registered readings through
        for row, *_ in j:
            o = old.get((row['item'], row['frame']), {})
            row['reg_ok'], row['r_S1'] = o.get('reg_ok', ''), o.get('r_S1', '')
    rows, tot = [], {}
    with Pool(jobs) as pool:
        for res, times in pool.imap_unordered(parity_burst, bursts):
            rows.extend(res)
            for k, (n, s) in times.items():
                tot[k] = (tot.get(k, (0, 0))[0] + n, tot.get(k, (0, 0))[1] + s)
    nf = len(rows)
    same_ok = sum(1 for r in rows if str(r['ok']) == str(r['old_ok']))
    d = [
        abs(r['gd_z'] - float(r['old_gd'])) / max(abs(float(r['old_gd'])), 1e-9)
        for r in rows
        if r['ok'] and r['old_gd'] not in ('', None) and math.isfinite(r['gd_z'])
    ]
    print(f'parity: {nf} frames in {len(bursts)} bursts; registration decision equal on {same_ok}')
    if d:
        print(
            f'  gd_z relative difference vs reg_P.csv r_S1: max {max(d):.2e}, median {np.median(d):.2e} ({len(d)} frames)'
        )
    print('  time per call (one core):')
    for k, (n, s) in sorted(tot.items()):
        print(f'    {k:28s} {n:5d} calls  {1e3 * s / max(n, 1):7.1f} ms each')
    if out_csv:
        with open(out_csv, 'w', newline='') as fh:
            w = csv.DictWriter(fh, list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        print('wrote', out_csv)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--parity', action='store_true')
    ap.add_argument('--bursts', type=int, default=0, help='first N bursts of P only (0: all)')
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--out', default='')
    a = ap.parse_args()
    if a.parity:
        parity(a.bursts, a.jobs, a.out)
    else:
        synthetic_test()


if __name__ == '__main__':
    main()
