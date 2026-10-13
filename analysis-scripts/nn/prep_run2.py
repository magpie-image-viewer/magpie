"""RESEARCH SCRIPT, not runtime code: build the run 2 training package of the NN sharpness experiment (real defocus data).

Run from the repository root with the repository's Python, after `source <magpie-data>/agent-env.sh` (MAGPIE_DATA and
MAGPIE_RAWS set; the RAW folders and the card are only read). Four steps, each one a sub-command, each resumable:

  python analysis-scripts/nn/prep_run2.py disp                     # DPRaw: per-tile A/B disparity of the cached zones
  python analysis-scripts/nn/prep_run2.py fit      # DPRaw: per-tile focus distance and the tile filter
  python analysis-scripts/nn/prep_run2.py ladder --raws <card root> --jobs 3   # decode the ladder tiles
  python analysis-scripts/nn/prep_run2.py assemble [--seed 0]      # masks, ranking pairs, scene split, package, manifest

Labels are PHYSICAL and agent-made (lens focus distance against the scene or patch distance, and the Dual Pixel RAW A/B
disparity), never the user's ratings; the manifest says so. Two pools:

  ladder: card-1 and card-2 focus ladders (labels.csv of analysis-scripts/ladders). One camera AF box per frame (288 sensor
    px square) cut into 2 x 2 windows, and on card 2 the fixed patch squares of patches.csv (one window each, centred),
    with c from the patch's own d_mm. The same pixels at every ISO of a scene; no adaptive zone picking. Label D = |c| px.
  dpraw: Dual Pixel RAW frames (card 1 scenes 12, 13, 0). Per 128 sensor px tile (64 plane px) z_tile is the zero
    crossing of the A/B disparity over the lens distance on the scene's lowest-ISO stack (7 x 7 smoothed variant), kept
    only when the disparity fit is good (alpha, rms residual, enough frames); the label in every frame of every ISO of
    the scene is c from z_tile and the frame's smoothed lens distance (ladders_lib.blur_disc_px). The AF-box zone is not
    used here (the ladder pool has it).

A tile is an 80 x 80 plane-px window (G1 and G2, int16 DN above black, black per frame and CFA phase from the
optical-black strip); the label belongs to its 64 x 64 centre (train.py crops it). Noise (a, b) is the frame's own
(frames.csv raw_a_used, raw_bg). Tiles with |c| > CAP_PX are dropped. Human test sets (pair picks, 854, near-miss, high-ISO
pairs) are test-only: any ladder frame whose (folder, file) key is in them is dropped, and assemble asserts none is left.

The DPRaw functions (hp_rows, box_smooth and the lag search) are tile versions of the throwaway spike code of branch
spike-dpraw (analysis-scripts/dpraw/dp_disp.py there); the cache they read is made by its dp_cache.py.
"""

import argparse
import csv
import json
import os
import sys
from multiprocessing import Pool

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

DATA = os.environ.get('MAGPIE_DATA', os.path.join(os.path.dirname(REPO), 'magpie-data'))
SCR = os.path.join(DATA, '_scratch')
OUT = os.path.join(SCR, 'nn-run2')
CARDS = {  # card tag: (ladders folder, af_field folder)
    'c1': (os.path.join(SCR, 'card-1014', 'ladders'), os.path.join(SCR, 'card-1014', 'field-out')),
    'c2': (os.path.join(SCR, 'card-1014b', 'ladders'), os.path.join(SCR, 'card-1014b', 'field-out')),
}
DP_CACHE = os.path.join(SCR, 'dpraw', 'cache')  # zone cache of the DPRaw spike (dp_cache.py)

WIN = 80  # plane px of a stored tile window (the 64 centre is the label tile)
TILE = 64  # plane px of a label tile
CAP_PX = 24.0  # |c| above this is dropped (sensor px)
D_MIN = 2.0  # regression mask: label cells with D below this are left out of the NLL
PAIR_GAP = 3.0  # px, |delta D| of a ranking pair
PAIRS_PER_KEY = 6  # ranking pairs kept per (tile position, stack)
OFF_G2 = (0.5, -0.5)  # G2 grid relative to G1, plane px (train.py)
ISO_NAMES = ('<1600', '1600-5000', '6400', '12800', '25600', '51200')
ISO_EDGES = (
    1600,
    5001,
    9051,
    18101,
    36203,
)  # a band starts at each edge; the stops 6400, 12800, 25600, 51200 sit between them

# DPRaw spike geometry (dp_cache.py) and disparity constants (dp_disp.py)
DP_Z, DP_PAD, DP_CORE = 35, 16, 144  # zones, plane-px column margin of a cached zone, plane-px zone width
DP_AF = 17  # the AF-box zone, covered by the ladder pool
HPW, LAG, LPW = 33, 16, 7  # high-pass width, largest lag (plane px), smoothing width of the used variant
DP_REF = {12: [63], 13: [68, 69], 0: [2]}  # DPRaw scene (card 1): its lowest-ISO stack(s) that fix z_tile
DP_STACKS = {12: [63, 64, 65, 66, 67], 13: [68, 69], 0: [2, 4]}  # cached stacks of the scene
ALPHA_RANGE = (0.35, 0.50)  # accepted disparity per px of blur
MIN_FRAMES = 8  # frames with |c| <= 30 that a tile fit needs
RMS_MAX = 1.0  # raw px, rms residual cutoff of the ISO 100 tile fit (set from the data: scenes 12 and 13 plateau here)


def iso_band(iso):
    """index into ISO_NAMES of an ISO value"""
    return int(np.searchsorted(ISO_EDGES, iso, side='right'))


def fnum(v, d=float('nan')):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


def load_labels(card):
    """rows of the card's ladders/labels.csv with floats, labelled rows only (z_mm set)"""
    rows = []
    with open(os.path.join(CARDS[card][0], 'labels.csv'), newline='') as fh:
        for r in csv.DictReader(fh):
            if r['z_mm'] == '':
                continue
            rows.append(
                dict(
                    path=r['path'],
                    scene=int(r['scene']),
                    stack=int(r['stack']),
                    idx=int(r['idx']),
                    iso=float(r['iso']),
                    fnum=float(r['fnum']),
                    fl=float(r['fl_mm']),
                    dfs=float(r['d_f_smooth_mm']),
                    z=float(r['z_mm']),
                    c=float(r['c_px_signed']),
                )
            )
    return rows


def load_frames(card):
    """af_field frames.csv of the card as {dir/file: row} (only the columns this script needs)"""
    out = {}
    with open(os.path.join(CARDS[card][1], 'frames.csv'), newline='') as fh:
        for r in csv.DictReader(fh):
            out[r['dir'] + '/' + r['file']] = r
    return out


def pitch_of(frames):
    """sensor pixel pitch (mm) from the first row of a frames.csv"""
    r = next(iter(frames.values()))
    return float(r['sensor_diag']) / float(np.hypot(float(r['img_w']), float(r['img_h'])))


def blur_disc_px(d, z, f, n, pitch):
    """signed blur-disc diameter (px) of ladders_lib.blur_disc_px, copied so this script has no spike import:
    c = f^2 / (N (d - f)) * |z - d| / z / pitch, positive when the lens is focused in front of the subject (d < z)"""
    c = f * f / (n * (d - f)) * np.abs(z - d) / z / pitch
    return np.where(z > d, c, -c)


def noise_of(row):
    """(a, b) of a frames.csv row: raw_a_used, raw_bg; None when missing"""
    a, b = fnum(row.get('raw_a_used')), fnum(row.get('raw_bg'))
    if not (np.isfinite(a) and np.isfinite(b)) or a <= 0 or b <= 0:
        return None
    return a, b


# ------------------------------------------------------------------------------------------------------------------
# human test sets


def human_keys():
    """(folder, file) keys of every human test set: Pair Rating set, high-ISO pair set (and its label table), 854 set,
    near-miss set"""
    from prep_sources import test_keys

    pdir = os.path.join(DATA, 'pair-sets')
    tdir = os.path.join(SCR, 'nn-design', 'tables')
    keys = set()
    for js in ('rate-2026-10.json', 'hiiso-2026-10-14.json'):
        keys |= test_keys(os.path.join(pdir, js), [], None)
    csvs = [os.path.join(tdir, 'G.csv'), os.path.join(tdir, 'N.csv'), os.path.join(pdir, 'hiiso-2026-10-14-labels.csv')]
    near = os.path.join(REPO, 'analysis-scripts', 'testsets', 'noise_bands.json')
    keys |= test_keys(None, csvs, near)
    return keys


# ------------------------------------------------------------------------------------------------------------------
# DPRaw: tile disparity


def hp_rows(x):
    """row-wise high-pass: x minus its running mean of width HPW along the last axis (edge-replicated)"""
    h = HPW // 2
    p = np.concatenate([np.repeat(x[..., :1], h, -1), x, np.repeat(x[..., -1:], h, -1)], -1)
    c = np.cumsum(p, -1)
    c = np.concatenate([np.zeros_like(c[..., :1]), c], -1)
    return x - (c[..., HPW:] - c[..., :-HPW]) / HPW


def box_smooth(x, w, axis):
    """running mean of width w (odd) along axis, edge-replicated"""
    h = w // 2
    x = np.moveaxis(x, axis, -1)
    p = np.concatenate([np.repeat(x[..., :1], h, -1), x, np.repeat(x[..., -1:], h, -1)], -1)
    c = np.cumsum(p, -1)
    c = np.concatenate([np.zeros_like(c[..., :1]), c], -1)
    return np.moveaxis((c[..., w:] - c[..., :-w]) / w, -1, axis)


def tile_origin(t):
    """(row, column) of the 64 x 64 label tile t (0..3, row-major) inside the 144 x 144 zone core, plane px"""
    return 8 + 64 * (t // 2), 8 + 64 * (t % 2)


def tile_disparity(A, B):
    """A/B shift of every 64 x 64 plane-px tile of the 35 zones of a frame. A, B float [Z, 2, 144, 176] (zone, G1/G2,
    rows, columns with 16 px margin). The planes are smoothed 7 x 7, row-high-passed, and the score is the zero-mean
    normalised correlation summed over G1 and G2, the lag with the highest score refined by a parabola (as dp_disp.py,
    on the tile instead of the zone). Returns d [Z, 4] raw px (lag of the combined peak), pk [Z, 4] peak NCC, edge [Z, 4]"""
    Ah = hp_rows(box_smooth(box_smooth(A, LPW, -1), LPW, -2))
    Bh = hp_rows(box_smooth(box_smooth(B, LPW, -1), LPW, -2))
    lags = np.arange(-LAG, LAG + 1)
    d = np.zeros((DP_Z, 4))
    pk = np.zeros((DP_Z, 4))
    ed = np.zeros((DP_Z, 4))
    for t in range(4):
        r0, c0 = tile_origin(t)
        a = Ah[:, :, r0 : r0 + TILE, DP_PAD + c0 : DP_PAD + c0 + TILE]
        aa = (a * a).sum((1, 2, 3))
        y = np.zeros((DP_Z, len(lags)))
        for k, L in enumerate(lags):
            b = Bh[:, :, r0 : r0 + TILE, DP_PAD + c0 + L : DP_PAD + c0 + L + TILE]
            y[:, k] = (a * b).sum((1, 2, 3)) / np.sqrt(aa * (b * b).sum((1, 2, 3)) + 1e-9)
        k = np.argmax(y, 1)
        ki = np.clip(k, 1, len(lags) - 2)
        z = np.arange(DP_Z)
        ym, y0, yp = y[z, ki - 1], y[z, ki], y[z, ki + 1]
        den = ym - 2 * y0 + yp
        dl = np.where(np.abs(den) > 1e-12, 0.5 * (ym - yp) / np.where(den == 0, 1, den), 0.0)
        end = (k == 0) | (k == len(lags) - 1)
        dl = np.where(end, 0.0, np.clip(dl, -1, 1))
        d[:, t] = 2.0 * (lags[k] + dl)
        pk[:, t] = y[z, k]
        ed[:, t] = end
    return d, pk, ed


def cache_planes(name):
    """(AB, A) planes float64 [Z, 2, 144, 176] of a cached frame and the AB black per plane (G1, G2): the cache holds raw
    DN; each track loses its own optical-black mean of the CFA phase of the plane (G1 phase (0, 1), G2 phase (1, 0))"""
    z = np.load(os.path.join(DP_CACHE, name + '.npy')).astype(np.float64)
    ob = np.load(os.path.join(DP_CACHE, name + '_ob.npy'))  # [track, phase (0,0) (0,1) (1,0) (1,1)]
    blk = np.array([[ob[0, 1], ob[0, 2]], [ob[1, 1], ob[1, 2]]])
    ab = z[:, :, 0] - blk[0][None, :, None, None]
    a = z[:, :, 1] - blk[1][None, :, None, None]
    return ab, a, blk[0]


def cmd_disp(args):
    """tile disparity of every cached DPRaw frame -> tmp/dp_disp.npz"""
    lab = load_labels('c1')
    names, rows = [], []
    for r in lab:
        n = os.path.basename(r['path'])[:-4]
        if os.path.exists(os.path.join(DP_CACHE, n + '.npy')):
            names.append(n)
            rows.append(r)
    F = len(names)
    D, PK, ED = np.zeros((F, DP_Z, 4)), np.zeros((F, DP_Z, 4)), np.zeros((F, DP_Z, 4))
    for i, n in enumerate(names):
        ab, a, _ = cache_planes(n)
        D[i], PK[i], ED[i] = tile_disparity(a, ab - a)
        if i % 20 == 0:
            print('disp', i, F, flush=True)
    os.makedirs(os.path.join(OUT, 'tmp'), exist_ok=True)
    np.savez(
        os.path.join(OUT, 'tmp', 'dp_disp.npz'),
        d=D,
        pk=PK,
        edge=ED,
        path=np.array([r['path'] for r in rows]),
        name=names,
    )
    print('wrote dp_disp.npz', F, 'frames')


# ------------------------------------------------------------------------------------------------------------------
# DPRaw: per-tile focus distance and the tile filter


def ols(x, y):
    """(slope, intercept, rms residual, n) of a least-squares line"""
    x, y = np.asarray(x, float), np.asarray(y, float)
    A = np.vstack([x, np.ones(len(x))]).T
    (a, b), *_ = np.linalg.lstsq(A, y, rcond=None)
    return float(a), float(b), float(np.sqrt(np.mean((y - a * x - b) ** 2))), len(x)


def fit_tile(d, dfs, c0, fl, fn, pitch):
    """z_tile and the quality of one tile. d: disparity (raw px) of the reference frames; dfs: their smoothed lens distance
    (mm); c0: their blur c from the scene distance (px). Pass 1: the zero crossing of the line d against the diopter
    1000 / dfs over the frames with |c0| <= 40. Pass 2: c from z_tile, line d = alpha c + offset over |c| <= 30.
    Returns dict(z, alpha, off, rms, n, inside)"""
    k = np.abs(c0) <= 40
    out = dict(z=np.nan, alpha=np.nan, off=np.nan, rms=np.nan, n=int(k.sum()), inside=False)
    if k.sum() < MIN_FRAMES:
        return out
    a, b, _, _ = ols(1000.0 / dfs[k], d[k])
    if a == 0:
        return out
    z = 1000.0 / (-b / a)
    if not (np.isfinite(z) and z > 100):
        return out
    out['z'] = float(z)
    out['inside'] = bool(dfs.min() <= z <= dfs.max())
    c1 = blur_disc_px(dfs, z, fl, fn, pitch)
    m = np.abs(c1) <= 30
    out['n'] = int(m.sum())
    if m.sum() < MIN_FRAMES:
        return out
    out['alpha'], out['off'], out['rms'], _ = ols(c1[m], d[m])
    return out


def ref_frames(disp, lab, frames, scene):
    """reference frames of a DPRaw scene: rows into disp, smoothed lens distance, scene c, focal length, f-number"""
    pos = {p: i for i, p in enumerate(disp['path'])}
    sel = [r for r in lab if r['scene'] == scene and r['stack'] in DP_REF[scene] and r['path'] in pos]
    idx = np.array([pos[r['path']] for r in sel])
    return (
        idx,
        np.array([r['dfs'] for r in sel]),
        np.array([r['c'] for r in sel]),
        sel[0]['fl'],
        sel[0]['fnum'],
    )


def cmd_fit(args):
    """fit every tile of the scenes in DP_REF, apply the filter, write tmp/dp_fit.json and print the distributions"""
    disp = np.load(os.path.join(OUT, 'tmp', 'dp_disp.npz'))
    lab = load_labels('c1')
    frames = load_frames('c1')
    pitch = pitch_of(frames)
    res = {}
    for scene in sorted(DP_REF):
        idx, dfs, c0, fl, fn = ref_frames(disp, lab, frames, scene)
        fits = {}
        for z in range(DP_Z):
            if z == DP_AF:
                continue
            for t in range(4):
                f = fit_tile(disp['d'][idx, z, t], dfs, c0, fl, fn, pitch)
                f['pk'] = float(np.median(disp['pk'][idx, z, t]))
                f['edge'] = float(disp['edge'][idx, z, t].mean())
                fits[f'{z}_{t}'] = f
        res[scene] = fits
        al = np.array([f['alpha'] for f in fits.values()])
        rm = np.array([f['rms'] for f in fits.values()])
        ok = np.isfinite(rm)
        print(f'scene {scene}: ref frames {len(idx)}, tiles fitted {int(ok.sum())} of {len(fits)}')
        if ok.any():
            print('  rms percentiles 10/25/50/75/90:', np.round(np.percentile(rm[ok], [10, 25, 50, 75, 90]), 2))
            print('  alpha percentiles 10/25/50/75/90:', np.round(np.nanpercentile(al, [10, 25, 50, 75, 90]), 3))
            for cut in (0.8, 1.0, 1.25, 1.5, 2.0, 3.0):
                npass = sum(
                    1
                    for f in fits.values()
                    if np.isfinite(f['rms'])
                    and f['rms'] <= cut
                    and ALPHA_RANGE[0] <= f['alpha'] <= ALPHA_RANGE[1]
                    and f['inside']
                )
                print(f'  rms <= {cut}: {npass} tiles pass (alpha in {ALPHA_RANGE}, root inside the lens range)')
    json.dump({str(k): v for k, v in res.items()}, open(os.path.join(OUT, 'tmp', 'dp_fit.json'), 'w'))


def passing(f, rms_max):
    """the tile filter: good disparity fit"""
    return (
        np.isfinite(f['rms'])
        and f['rms'] <= rms_max
        and ALPHA_RANGE[0] <= f['alpha'] <= ALPHA_RANGE[1]
        and f['inside']
        and f['n'] >= MIN_FRAMES
    )


def to_i16(x):
    """float planes to int16 DN (rounded, clipped)"""
    return np.clip(np.round(x), -32768, 32767).astype(np.int16)


COLS = ('g1', 'g2', 'a', 'b', 'iso', 'c', 'scene', 'stack', 'frame', 'pos', 'src', 'fnum')  # columns of a tile pool


def dpraw_tiles(rms_max, human):
    """tiles of the DPRaw pool: for every passing tile of the fit and every cached frame of the scene (all ISOs) with
    |c| <= CAP_PX. Returns (dict of lists, filter report). Zones come from the cache, planes are the A+B track (the normal
    image) with the track's own optical-black mean removed per CFA phase"""
    fits = json.load(open(os.path.join(OUT, 'tmp', 'dp_fit.json')))
    lab = load_labels('c1')
    frames = load_frames('c1')
    pitch = pitch_of(frames)
    by_scene = {}
    for r in lab:
        by_scene.setdefault(r['scene'], []).append(r)
    out = {k: [] for k in COLS}
    rep = {}
    for scene in sorted(DP_REF):
        sf = fits[str(scene)]
        ok = {k: f for k, f in sf.items() if passing(f, rms_max)}
        why = dict(tiles_total=len(sf), fitted=sum(1 for f in sf.values() if np.isfinite(f['rms'])), passed=len(ok))
        why['fail_alpha'] = sum(
            1 for f in sf.values() if np.isfinite(f['rms']) and not (ALPHA_RANGE[0] <= f['alpha'] <= ALPHA_RANGE[1])
        )
        why['fail_rms'] = sum(1 for f in sf.values() if np.isfinite(f['rms']) and f['rms'] > rms_max)
        why['alpha_median_passed'] = float(np.median([f['alpha'] for f in ok.values()])) if ok else None
        why['rms_median_passed'] = float(np.median([f['rms'] for f in ok.values()])) if ok else None
        for r in by_scene.get(scene, []):
            if r['stack'] not in DP_STACKS[scene]:
                continue
            key_h = (os.path.basename(os.path.dirname(r['path'])), os.path.basename(r['path']))
            fr = frames[r['path']]
            ab = noise_of(fr)
            name = os.path.basename(r['path'])[:-4]
            if ab is None or key_h in human or not os.path.exists(os.path.join(DP_CACHE, name + '.npy')):
                continue
            zab, _a, _blk = cache_planes(name)
            for key, f in ok.items():
                z, t = (int(v) for v in key.split('_'))
                c = float(blur_disc_px(r['dfs'], f['z'], r['fl'], r['fnum'], pitch))
                if abs(c) > CAP_PX:
                    continue
                r0, c0 = 64 * (t // 2), DP_PAD + 64 * (t % 2)
                out['g1'].append(to_i16(zab[z, 0, r0 : r0 + WIN, c0 : c0 + WIN]))
                out['g2'].append(to_i16(zab[z, 1, r0 : r0 + WIN, c0 : c0 + WIN]))
                for k, v in (
                    ('a', ab[0]),
                    ('b', ab[1]),
                    ('iso', r['iso']),
                    ('c', c),
                    ('scene', 'c1s%d' % scene),
                    ('stack', 'c1-%d' % r['stack']),
                    ('frame', r['path']),
                    ('pos', 'c1s%d-dp%d_%d' % (scene, z, t)),
                    ('src', 2),
                    ('fnum', r['fnum']),
                ):
                    out[k].append(v)
        rep['scene %d' % scene] = why
        print('dpraw scene', scene, why, flush=True)
    return out, rep


# ------------------------------------------------------------------------------------------------------------------
# ladder pool


def ladder_job(job):
    """decode the windows of one frame. job: dict(path (absolute), cx, cy, tiles [(dx, dy)] tile centres relative to
    (cx, cy), image px). Returns (g1 [k, 80, 80], g2, error text or None). Planes are int16 DN above the frame's measured
    black (rawcrop.info, optical-black strip, per CFA phase)"""
    from field import rawcrop, rawedge

    try:
        inf = rawcrop.info(job['path'])
        cl, ct = inf['crop'][0], inf['crop'][1]
        g1, g2 = [], []
        for dx, dy in job['tiles']:
            x0 = int(round(cl + job['cx'] + dx - WIN))  # 160 sensor px centred on the tile, 2 more for the plane trim
            y0 = int(round(ct + job['cy'] + dy - WIN))
            x0 -= x0 % 2
            y0 -= y0 % 2
            win = rawcrop.sensor(job['path'], x0, y0, x0 + 2 * WIN + 2, y0 + 2 * WIN + 2)
            pl, off = rawedge.planes_of(win, inf['ph'], (x0, y0), inf['black'])
            if abs(off['G2'][0] - OFF_G2[0]) > 1e-6 or abs(off['G2'][1] - OFF_G2[1]) > 1e-6:
                return None, None, f'G2 offset {off["G2"]}'
            g1.append(to_i16(pl['G1'][:WIN, :WIN]))
            g2.append(to_i16(pl['G2'][:WIN, :WIN]))
        return np.stack(g1), np.stack(g2), None
    except Exception as e:  # report and go on
        return None, None, f'{type(e).__name__}: {e}'


def ladder_jobs(raws, human):
    """(jobs, metas, report) of the ladder pool: card-1 and card-2 AF boxes (2 x 2 tiles of the 288 px box) and card-2
    patches (one centred tile each), frames with |c| <= CAP_PX; human-set frames and frames without a noise estimate are
    dropped"""
    import pandas as pd

    jobs, metas = [], []
    rep = dict(human_frames_dropped=0, no_noise=0, af_frames_over_cap=0)
    for card in ('c1', 'c2'):
        lab = load_labels(card)
        frames = load_frames(card)
        pitch = pitch_of(frames)
        pf = os.path.join(CARDS[card][0], 'patches.csv')
        pats = pd.read_csv(pf) if os.path.exists(pf) else None
        for r in lab:
            if (os.path.basename(os.path.dirname(r['path'])), os.path.basename(r['path'])) in human:
                rep['human_frames_dropped'] += 1
                continue
            fr = frames[r['path']]
            ab = noise_of(fr)
            if ab is None:
                rep['no_noise'] += 1
                continue
            cx, cy = fnum(fr.get('box_cx')), fnum(fr.get('box_cy'))
            if not (np.isfinite(cx) and np.isfinite(cy)):
                continue
            tiles, meta = [], []
            base = dict(
                a=ab[0], b=ab[1], iso=r['iso'], fnum=r['fnum'], scene='%ss%d' % (card, r['scene']),
                stack='%s-%d' % (card, r['stack']), frame=r['path'],
            )  # fmt: skip
            if abs(r['c']) <= CAP_PX:
                for j in range(2):
                    for i in range(2):
                        tiles.append((-64 + 128 * i, -64 + 128 * j))
                        meta.append(dict(base, c=r['c'], pos='%ss%d-af%d_%d' % (card, r['scene'], j, i), src=0))
            else:
                rep['af_frames_over_cap'] += 1
            if pats is not None:
                for _, p in pats[pats['scene'] == r['scene']].iterrows():
                    c = float(blur_disc_px(r['dfs'], float(p['d_mm']), r['fl'], r['fnum'], pitch))
                    if abs(c) > CAP_PX:
                        continue
                    tiles.append(((p['x0'] + p['x1']) / 2.0 - cx, (p['y0'] + p['y1']) / 2.0 - cy))
                    meta.append(dict(base, c=c, pos='%ss%d-%s' % (card, r['scene'], p['pid']), src=1))
            if tiles:
                jobs.append(dict(path=os.path.join(raws, r['path']), cx=cx, cy=cy, tiles=tiles))
                metas.append(meta)
    return jobs, metas, rep


def save_pool(path, cols, rep):
    """stage a tile pool as an uncompressed npz (strings as unicode arrays) with its report"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    d = {k: np.stack(v) if k in ('g1', 'g2') else np.array(v) for k, v in cols.items()}
    np.savez(path, **d)
    with open(path[:-4] + '.json', 'w') as fh:
        json.dump(rep, fh, indent=1, default=str)


def cmd_ladder(args):
    """decode every ladder tile -> tmp/ladder_tiles.npz (at most args.jobs worker processes)"""
    jobs, metas, rep = ladder_jobs(args.raws, human_keys())
    print('ladder frames', len(jobs), 'tiles', sum(len(m) for m in metas), rep, flush=True)
    if args.limit:
        jobs, metas = jobs[: args.limit], metas[: args.limit]
    cols = {k: [] for k in COLS}
    err = 0
    with Pool(args.jobs) as pool:
        for n, (g1, g2, e) in enumerate(pool.imap(ladder_job, jobs, chunksize=4)):
            if e:
                err += 1
                print('error', jobs[n]['path'], e, flush=True)
                continue
            cols['g1'].extend(list(g1))
            cols['g2'].extend(list(g2))
            for m in metas[n]:
                for k in COLS[2:]:
                    cols[k].append(m[k])
            if n % 200 == 0:
                print('ladder', n, len(jobs), flush=True)
    rep['decode_errors'] = err
    save_pool(os.path.join(OUT, 'tmp', 'ladder_tiles.npz'), cols, rep)
    print('wrote ladder_tiles.npz', len(cols['c']), 'tiles', rep)


# ------------------------------------------------------------------------------------------------------------------
# assemble


VAL_POOL = ['c2s3', 'c2s4', 'c2s5', 'c2s6']  # f/4 scenes with ISO 25600 frames: the seeded second validation scene
TEST_POOL = [
    'c1s11',
    'c1s14',
    'c1s15',
    'c1s4',
    'c1s7',
]  # card-1 scenes with ISO 25600 frames: the seeded first test scene
DP_VAL_SCENE = (
    'c1s0'  # DPRaw scene held out for validation (scenes 12 and 13 stay in training: they hold the dense tiles)
)


def pick_split(scenes, seed):
    """seeded scene split. val = the DPRaw scene c1s0 plus one scene of VAL_POOL; test = one scene of TEST_POOL plus one
    other scene of VAL_POOL; every other scene is train. Returns {scene: split}"""
    rng = np.random.default_rng(seed)
    have = set(scenes)
    pv = [s for s in VAL_POOL if s in have]
    v2 = pv[int(rng.integers(len(pv)))]
    pt = [s for s in TEST_POOL if s in have]
    t1 = pt[int(rng.integers(len(pt)))]
    pt2 = [s for s in VAL_POOL if s in have and s != v2]
    t2 = pt2[int(rng.integers(len(pt2)))]
    out = {s: 'train' for s in scenes}
    out[DP_VAL_SCENE] = 'val'
    out[v2] = 'val'
    out[t1] = 'test'
    out[t2] = 'test'
    return out


def make_pairs(D, stack, pos, rng):
    """within-stack ranking pairs of one split: same tile position and stack, two frames, |delta D| >= PAIR_GAP.
    At most PAIRS_PER_KEY random pairs per (stack, pos). Returns int [P, 2], the blurrier tile (larger D) first"""
    groups = {}
    for i, k in enumerate(zip(stack.tolist(), pos.tolist())):
        groups.setdefault(k, []).append(i)
    out = []
    for idx in groups.values():
        idx = np.array(idx)
        d = D[idx]
        ii, jj = np.nonzero(np.triu(np.abs(d[:, None] - d[None, :]) >= PAIR_GAP, 1))
        if len(ii) == 0:
            continue
        for p in rng.permutation(len(ii))[:PAIRS_PER_KEY]:
            x, y = idx[ii[p]], idx[jj[p]]
            out.append((x, y) if D[x] > D[y] else (y, x))
    return np.array(out, np.int64).reshape(-1, 2)


def load_json(path):
    """parsed json file"""
    with open(path) as fh:
        return json.load(fh)


def cmd_assemble(args):
    """merge the DPRaw and ladder pools -> the training package OUT/real_{train,val,test}.npz (compressed), split.json,
    manifest.json. Every tile: int16 DN windows g1 g2 [80, 80], the frame's own (a, b), D = |c| (px), the mask reg
    (D >= D_MIN, regression loss), iso, scene, src (0 AF box, 1 patch, 2 DPRaw), stack, pos. Agent labels (physical blur
    disc), not human ratings. Asserts that no frame of a human set is in the package"""
    human = human_keys()
    lad = np.load(os.path.join(OUT, 'tmp', 'ladder_tiles.npz'))
    lad = {k: lad[k] for k in lad.files}
    dp, dprep = dpraw_tiles(args.rms_max, human)
    dp = {k: (np.stack(v) if k in ('g1', 'g2') else np.array(v)) for k, v in dp.items()}
    pool = {k: np.concatenate([lad[k], dp[k]]) for k in COLS}
    # the human sets may have grown since the ladder decode (the high-ISO pair set is still being made): drop again here
    hit = np.array(
        [(os.path.basename(os.path.dirname(f)), os.path.basename(f)) in human for f in pool['frame'].tolist()]
    )
    n_late = int(hit.sum())
    pool = {k: v[~hit] for k, v in pool.items()}
    keys = {(os.path.basename(os.path.dirname(f)), os.path.basename(f)) for f in set(pool['frame'].tolist())}
    assert not (keys & human), 'human-set frame in the package'
    pool['D'] = np.abs(pool['c']).astype(np.float32)
    pool['reg'] = pool['D'] >= D_MIN
    split = pick_split(sorted(set(pool['scene'].tolist())), args.seed)
    sp = np.array([split[s] for s in pool['scene']])
    rng = np.random.default_rng(args.seed + 1)
    man = dict(
        note='physical blur-disc labels from focus ladders and DPRaw (agent-made, not human ratings)',
        seed=args.seed, d_min_px=D_MIN, pair_gap_px=PAIR_GAP, cap_px=CAP_PX, win=WIN, tile=TILE,
        dpraw_filter=dprep, dpraw_rms_max=args.rms_max, tiles_dropped_for_human_sets_at_assemble=n_late, ladder_pool=load_json(os.path.join(OUT, 'tmp', 'ladder_tiles.json')),
        split=split, splits={},
    )  # fmt: skip
    for name in ('train', 'val', 'test'):
        m = sp == name
        d = {
            'g1': pool['g1'][m], 'g2': pool['g2'][m], 'a': pool['a'][m].astype(np.float32), 'b': pool['b'][m].astype(np.float32),
            'D': pool['D'][m], 'reg': pool['reg'][m], 'iso': pool['iso'][m].astype(np.float32), 'scene': pool['scene'][m],
            'src': pool['src'][m].astype(np.int8), 'stack': pool['stack'][m], 'pos': pool['pos'][m],
        }  # fmt: skip
        d['pairs'] = make_pairs(d['D'], d['stack'], d['pos'], rng)
        np.savez_compressed(os.path.join(OUT, f'real_{name}.npz'), **d)
        band = np.array([iso_band(v) for v in d['iso']], int)
        pb = band[d['pairs'][:, 0]] if len(d['pairs']) else np.zeros(0, int)
        man['splits'][name] = dict(
            tiles=int(len(d['D'])), reg_tiles=int(d['reg'].sum()), pairs=int(len(d['pairs'])),
            tiles_per_iso_band={ISO_NAMES[i]: int((band == i).sum()) for i in range(len(ISO_NAMES))},
            pairs_per_iso_band={ISO_NAMES[i]: int((pb == i).sum()) for i in range(len(ISO_NAMES))},
            tiles_per_scene={s: int((d['scene'] == s).sum()) for s in sorted(set(d['scene'].tolist()))},
            tiles_per_source={n: int((d['src'] == i).sum()) for i, n in enumerate(('af_box', 'patch', 'dpraw'))},
        )  # fmt: skip
        print(name, json.dumps(man['splits'][name]), flush=True)
    with open(os.path.join(OUT, 'split.json'), 'w') as fh:
        json.dump(split, fh, indent=1)
    with open(os.path.join(OUT, 'manifest.json'), 'w') as fh:
        json.dump(man, fh, indent=1, default=str)
    print('package', OUT)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('disp', help='DPRaw tile disparities').set_defaults(f=cmd_disp)
    sub.add_parser('fit', help='DPRaw tile fits (prints the filter pass counts per cutoff)').set_defaults(f=cmd_fit)
    p = sub.add_parser('ladder', help='decode the ladder tiles')
    p.add_argument('--raws', required=True, help='card root (read only) that holds the ladder folders')
    p.add_argument(
        '--jobs', type=int, default=3, help='decode workers (at most 3 while another job reads the same SSD)'
    )
    p.add_argument('--limit', type=int, default=0, help='first N frames only (test)')
    p.set_defaults(f=cmd_ladder)
    p = sub.add_parser('assemble', help='write the package')
    p.add_argument('--seed', type=int, default=0)
    p.add_argument('--rms-max', type=float, default=RMS_MAX)
    p.set_defaults(f=cmd_assemble)
    a = ap.parse_args()
    a.f(a)


if __name__ == '__main__':
    main()
