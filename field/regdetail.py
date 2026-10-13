# SPDX-License-Identifier: GPL-3.0-or-later
"""Green Detail (`gd_z`): the noise-debiased in-band fine-detail power of the two green planes on a 480 px crop, in units
of its own noise power. Step S1 of Registered Green Detail (spec: notes/2026-10-15-registered-green-detail-spec.md; the
numpy reference is notes/eagle/proto/2026-10-15-rgd-reference.py). This module holds the reading only; Burst
Registration (the same 480 px of scene in every frame of a burst), the burst term, the scoring hook and the cache come in
later steps and are not here yet.

Burst Registration (step S2, pure functions plan_burst and register_frame): the reference frame of a burst is the
candidate with the highest base mg_p (NaN counts as -1, ties the first); its crop is CROP px centred on its AF box,
origin a multiple of 4 inside the crop area (pairs._origin). The template is the middle TEMPLATE px of that crop, G1
plane. Every other frame is searched in a DECODE px green-only window (middle SEARCH px matched, the rest is the filters'
margin of the crop) centred on the reference's AF box centre and, when its own AF box centre is more than
(SEARCH - TEMPLATE) / 4 px from it, also on its own; pairs.match_part runs on each and the better by (good, score) wins,
good = not on the search edge, ceiling > 0, score >= SCORE_MIN, ncc >= NCC_MIN. The frame's crop origin is the reference's
plus the match displacement (even sensor px, no resampling); outside the crop area the frame is not registered. The reading
is taken on the crop cut out of the decoded window when it lies inside, else on a second decode. A frame that does not
register has ok 0 and no reading.

Reading (sensor px unless stated; a plane px is 2 sensor px). The window decoded around the crop is cut into the
black-subtracted green planes G1 and G2 (rawedge.planes_of). G2 is moved onto the G1 positions by the half-px Lanczos
shift of the Alias Map (aliasmap.g2_on_g1), S = G1 + G2s, and hp(S) = S minus its Gaussian blur (sigma 1 plane px) keeps
the in-band fine detail (about 0.1-0.25 cycles per sensor px). Each sample has noise variance v = a m + b (DN^2; m the
signal above black from the 5 x 5 box mean of S / 2, a the Frame Noise slope, b the green read variance of the Dark
Strip), so hp(S) has noise variance var_hp = v (1 + gs) g_hp, with gs the variance gain of the shift and g_hp the white
noise gain of the high-pass. Over the px free of clipping (no px of G1 or G2 above 0.9 of white minus black within a 9 x 9
neighbourhood; 16 x 16 plane px tiles more than half clean, at least 4 of them, after cutting the filters' reach from
every side): gd_z = mean(hp(S)^2 - var_hp) / mean(var_hp). Dimensionless; about 0 on noise; falls with blur. Blur lowers
the in-band power of the scene while the noise power is known, so the reading is a blur reading with the noise bias
removed by the model (a model error of d, relative, moves gd_z by about -d).

Inputs from the file, none per body: the CFA phase, the white level and the crop area from rawcrop.info; the black levels
are the MEASURED ones (Dark Strip, rawcrop.info(path) with measure=True), never the decoder's tag black (it differs by up
to 5.6 DN and moves gd_z by up to 83 % on a dark crop). The noise line (a, b) is the caller's: the viewer's rows carry it
as raw_a_used and raw_bg. The decode asks crxfast for the two green planes only (plane_mask GREEN_MASK 6, equal to a
full decode on G1 and G2); when crxfast is not available or fails, rawcrop falls back to rawpy, which decodes the full
mosaic and ignores the mask (same values, slower), so no code path here depends on crxfast.

Burst term (step S3, burst_term and apply): x = ln(max(gd_z, 0) + FLOOR), x_rel = x minus its median over the burst's
registered frames with a reading, clipped to [XREL_MIN, XREL_MAX]; logit(mg_p) and logit(mg_rank) each gain W_TERM x_rel.
No intercept: the burst's median frame keeps its p. A frame that is not registered, or a burst with fewer than MIN_REG
registered frames with a reading, or a burst that has a single-box frame with no registration entry yet (incomplete: the
term applies to complete bursts only, so p does not flicker while a burst is half done), keeps the Fusion Score alone.
apply runs after rawgate.score_frames (which already holds the user's fusion weights) and before the levels are derived
from mg_p (cppmodel.classify_row reads mg_p and the cuts in force, merged.cuts_of through mg_cuts). MAGPIE_RGD=0 turns
the term off: apply returns at once and mg_p is what score_frames wrote, bit for bit.

Decisions for the later steps (magpie, 2026-10-15; recorded here so they are not lost):
- The weight of the burst term is W = 2.19 (the tested value); refit later with analysis-scripts/nn/ladder.py.
- x_rel is clipped to [-2.0, +1.0], a guard against a misregistered crop. The tested range on set P is -1.88..+0.89, so
  the tested numbers do not move.
- Version 1 does not touch Subject-mode overlays (tracked.json): the term applies to the AF-box scoring only.
- The progress text of the Burst Registration pass goes to the one activity area in the top bar of the viewer page.

RGD_V bumps when the crop, the template, the search, the accept rule, the reading or pairs.match_part changes. Nothing in
the pipeline uses this module yet, so no other version constant moves. numpy only.
"""

import json
import math
import os
from collections import deque

import numpy as np

from field import aliasmap, pairs, rawcrop, rawedge, rawfeat_cpp

RGD_V = 'rgd1'  # version of the Green Detail reading and of Burst Registration (stored in regdetail.json)
CACHE_FILE = 'regdetail.json'  # the burst cache in the viewer's state folder (af_field: its --out folder)
CROP = 480  # side of the registered crop (sensor px)
MARGIN = 32  # sensor px decoded around the crop for the filters; MARGIN / 2 plane px are cut after filtering
HP_SIGMA = 1.0  # plane px, the Gaussian of the high-pass
TILE = 16  # plane px, the tile of the clipping rule
SAT = 0.9  # a px above this share of (white - black) counts as clipped
MIN_TILES = 4  # tiles needed for a reading
TEMPLATE = 360  # side of the reference's template, the middle of its crop (sensor px)
SEARCH = 600  # side of the matched search window (sensor px)
DECODE = SEARCH + 2 * MARGIN  # side of the decoded window: the matched window plus the crop's filter margin
SCORE_MIN = 0.7  # registration accepts a match with this correlation over its noise ceiling (copy of pairs.SCORE_MIN)
NCC_MIN = 0.5  # and this correlation (copy of pairs.NCC_MIN); a Pair Rating change must not move the scores silently
FLOOR = 0.1  # floor of the log term: keeps ln finite when the detail is below the noise
MIN_REG = 2  # registered frames with a reading a burst needs for a burst-relative term
W_TERM = 2.19  # logit per unit x_rel (offset logistic fit on set P, human Pair Rating picks; 2.188 fitted)
XREL_MIN, XREL_MAX = -2.0, 1.0  # clip of x_rel (the tested range on set P is -1.88..+0.89)
GREEN_MASK = 6  # crxfast plane_mask of the two green planes (G1 and G2)


def _gauss_taps(sigma):
    """(radius, taps) of the Gaussian, radius ceil(3 sigma), taps sum to 1"""
    r = math.ceil(3 * sigma)
    t = np.arange(-r, r + 1)
    g = np.exp(-0.5 * (t / sigma) ** 2)
    return r, g / g.sum()


def _gauss_blur(x, sigma):
    """separable Gaussian blur, reflect padding"""
    r, g = _gauss_taps(sigma)
    p = np.pad(x, r, mode='reflect')
    y = sum(g[k] * p[k : k + x.shape[0], :] for k in range(2 * r + 1))
    return sum(g[k] * y[:, k : k + x.shape[1]] for k in range(2 * r + 1))


def _hp_noise_gain(sigma):
    """variance gain of white noise through x - gauss_blur(x, sigma): 1 - 2 g0 + sum g^2 (2-D)"""
    r, g = _gauss_taps(sigma)
    g2 = np.outer(g, g)
    return float(1 - 2 * g2[r, r] + (g2**2).sum())


def green_detail(G1, G2, off2, a, b, white_mb, margin):
    """Green Detail of two black-subtracted green planes (DN, the same index grid). off2: the G2 grid offset relative to
    G1 in plane px (each +-0.5, rawedge.planes_of); a (DN^2 per DN) and b (DN^2): the noise line var = a m + b; white_mb:
    white minus black (DN) for the clipping mask, or None for no mask; margin: plane px cut off every side after
    filtering. Returns dict(gd_z (dimensionless), E_S (mean of hp(S)^2 minus the noise power, DN^2), var_hp (mean noise
    power of hp(S), DN^2), ok_share (share of the interior in the counted tiles), tiles) or None when the noise model is
    missing (a or b not finite, a < 0, or 1000 a + b <= 0) or fewer than MIN_TILES tiles are usable"""
    if not (math.isfinite(a) and math.isfinite(b)) or a < 0 or a * 1000 + b <= 0:
        return None  # no noise model: no debiasing possible, no reading
    S = G1 + aliasmap.g2_on_g1(G2, off2)
    hpS = S - _gauss_blur(S, HP_SIGMA)
    m = np.maximum(aliasmap.box_mean(S / 2, 2), 0.0)  # local signal above black, DN
    v = a * m + b  # per-plane noise variance, DN^2
    var_hp = v * (1 + aliasmap.noise_gains()[0]) * _hp_noise_gain(HP_SIGMA)
    ok = np.ones(S.shape, bool)
    if white_mb is not None:
        sat = (G1 > SAT * white_mb) | (G2 > SAT * white_mb)
        ok = aliasmap.box_mean(sat.astype(float), 4) == 0  # no clipped px within 4 plane px
    sl = (slice(margin, -margin), slice(margin, -margin))
    e, var, ok = np.where(ok, hpS**2 - var_hp, 0.0)[sl], np.where(ok, var_hp, 0.0)[sl], ok[sl]
    ny, nx = e.shape[0] // TILE, e.shape[1] // TILE

    def tile_sum(x):
        return x[: ny * TILE, : nx * TILE].reshape(ny, TILE, nx, TILE).sum((1, 3)).ravel()

    n = tile_sum(ok.astype(float))
    keep = n > 0.5 * TILE * TILE  # a tile counts when more than half of it is free of clipping
    if keep.sum() < MIN_TILES:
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


def window_planes(path, inf, x0, y0, size):
    """the black-subtracted green planes of the sensor window [x0, x0 + size)^2 of a CR3, decoded green only. inf:
    rawcrop.info(path) (measured black). Returns (G1, G2, off2): the planes in DN and the G2 grid offset in plane px"""
    win = rawcrop.sensor(path, x0, y0, x0 + size, y0 + size, plane_mask=GREEN_MASK)
    pl, off = rawedge.planes_of(win, inf['ph'], (x0, y0), inf['black'])
    return pl['G1'], pl['G2'], off['G2']


def region_gd(path, inf, ab, x0, y0, side=CROP):
    """Green Detail of the sensor square [x0, x0 + side)^2 of a CR3 (the origin is rounded down to even sensor px so the
    Bayer phase is kept; MARGIN px are decoded around it). inf: rawcrop.info(path) with the Dark Strip measured; ab: the
    frame's noise line (a, b). Returns the green_detail dict or None"""
    x0, y0 = int(x0) & ~1, int(y0) & ~1
    G1, G2, off2 = window_planes(path, inf, x0 - MARGIN, y0 - MARGIN, side + 2 * MARGIN)
    wmb = inf['white'] - max(inf['black'])
    return green_detail(G1, G2, off2, ab[0], ab[1], wmb, MARGIN // 2)


_trapezoid = getattr(np, 'trapezoid', None) or np.trapz  # numpy 2 renamed trapz


def _cut_gd(G1, G2, off2, k, inf, ab, side=CROP):
    """Green Detail of the crop whose margin-included planes start at plane index k (row, col) of the planes G1, G2 of a
    larger window; the crop's planes have the shape a direct decode of side + 2 MARGIN gives"""
    n = (side + 2 * MARGIN) // 2 - 1
    sl = (slice(k[0], k[0] + n), slice(k[1], k[1] + n))
    wmb = inf['white'] - max(inf['black'])
    return green_detail(G1[sl], G2[sl], off2, ab[0], ab[1], wmb, MARGIN // 2)


def pick_ref(frames):
    """index of the reference of a burst: the candidate (AF box, af_single true or absent) with the highest p (NaN counts as
    -1, ties: the first); None when there is no candidate. frames as plan_burst"""
    cand = [k for k, f in enumerate(frames) if f['box'] is not None and f.get('af_single', True)]
    if not cand:
        return None
    ps = [f['p'] if math.isfinite(f['p']) else -1.0 for f in frames]
    return max(cand, key=lambda k: (ps[k], -k))


def plan_burst(frames, ref=None):
    """the reference, crop and template of a burst. frames: list of dict(path, inf (rawcrop.info), ab (a, b), box (cx, cy)
    in sensor px or None, p (base mg_p or NaN), af_single (optional, default True: the frame is a candidate)). The
    reference is pick_ref's, or the frame ref (an index) when given (a reference kept from an earlier pass). Returns None
    when the burst has no candidate, else dict(ref (index), x0, y0 (reference crop origin), T (template plane), tref (template
    top-left on the sensor, (y, x)), centre (the reference's AF box centre), ab, gd (the reference's own Green Detail
    dict or None))"""
    if ref is None:
        ref = pick_ref(frames)
    if ref is None:
        return None
    R = frames[ref]
    cx, cy = R['box']
    x0, y0 = pairs._origin(cx, cy, R['inf']['crop'], CROP)
    G1, G2, off2 = window_planes(R['path'], R['inf'], x0 - MARGIN, y0 - MARGIN, CROP + 2 * MARGIN)
    k0 = (CROP - TEMPLATE) // 4  # plane index of the template's top-left inside the crop
    m = MARGIN // 2  # plane px of the margin
    T = G1[m + k0 : m + k0 + TEMPLATE // 2, m + k0 : m + k0 + TEMPLATE // 2]
    g1 = rawfeat_cpp.plane_offsets(R['inf']['ph'], (x0 - MARGIN, y0 - MARGIN))[1]
    tref = (y0 - MARGIN + g1[0] + 2 * (m + k0), x0 - MARGIN + g1[1] + 2 * (m + k0))
    gd = _cut_gd(G1, G2, off2, (0, 0), R['inf'], R['ab'])
    return dict(ref=ref, x0=x0, y0=y0, T=T, tref=tref, centre=(cx, cy), ab=R['ab'], gd=gd)


def register_frame(plan, f, is_ref=False):
    """register one frame against plan_burst's plan and read its Green Detail. f: the frame dict of plan_burst. Returns
    dict(ok (1 or 0), x0, y0 (crop origin, only when ok), ncc, score, why, gd (the green_detail dict or None))"""
    if is_ref:
        return dict(ok=1, x0=plan['x0'], y0=plan['y0'], ncc=1.0, score=1.0, why='reference', gd=plan['gd'])
    cx, cy = plan['centre']
    centres = [(cx, cy)]
    if f['box'] is not None and math.hypot(f['box'][0] - cx, f['box'][1] - cy) > (SEARCH - TEMPLATE) / 4:
        centres.append(f['box'])
    inf = f['inf']
    cl, ct, cw, ch = inf['crop']
    if cw < DECODE or ch < DECODE:
        return dict(ok=0, ncc=math.nan, score=math.nan, why='crop area smaller than the decode window', gd=None)
    best = None
    for c in centres:
        wx, wy = pairs._origin(c[0], c[1], inf['crop'], DECODE)
        G1, G2, off2 = window_planes(f['path'], inf, wx, wy, DECODE)
        g1 = rawfeat_cpp.plane_offsets(inf['ph'], (wx, wy))[1]
        n = SEARCH // 2 - 1
        sr = G1[MARGIN // 2 : MARGIN // 2 + n, MARGIN // 2 : MARGIN // 2 + n]  # the middle SEARCH px
        mt = pairs.match_part(plan['T'], sr, plan['ab'], f['ab'])
        mt['pos'] = (wy + MARGIN + g1[0] + 2 * mt['iy'], wx + MARGIN + g1[1] + 2 * mt['ix'])
        mt['good'] = (not mt['edge']) and mt['ceil'] > 0 and mt['score'] >= SCORE_MIN and mt['ncc'] >= NCC_MIN
        mt['win'] = (wx, wy, G1, G2, off2)
        if best is None or (mt['good'], mt['score']) > (best['good'], best['score']):
            best = mt
    r = dict(
        ok=0, ncc=best['ncc'], score=best['score'], why=f'ncc {best["ncc"]:.2f} score {best["score"]:.2f}', gd=None
    )
    if not best['good']:
        return r
    fx = plan['x0'] + best['pos'][1] - plan['tref'][1]
    fy = plan['y0'] + best['pos'][0] - plan['tref'][0]
    if not (cl <= fx and ct <= fy and fx + CROP <= cl + cw and fy + CROP <= ct + ch):
        r['why'] += ' outside'
        return r
    fx, fy = int(fx), int(fy)
    wx, wy, G1, G2, off2 = best['win']
    kx, ky = (
        (fx & ~1) - MARGIN - wx,
        (fy & ~1) - MARGIN - wy,
    )  # the reading's origin is even sensor px; crop-with-margin origin inside the decoded window, sensor px
    if kx >= 0 and ky >= 0 and kx + CROP + 2 * MARGIN <= DECODE and ky + CROP + 2 * MARGIN <= DECODE:
        r['gd'] = _cut_gd(G1, G2, off2, (ky // 2, kx // 2), inf, f['ab'])
    else:
        r['gd'] = region_gd(f['path'], inf, f['ab'], fx, fy)
    r.update(ok=1, x0=fx, y0=fy)
    return r


def register_burst(frames):
    """serial Burst Registration of a whole burst (frames as plan_burst). Returns (plan or None, list of register_frame
    results in frame order); with no candidate every frame is ok 0 with why 'no AF box in the burst'"""
    plan = plan_burst(frames)
    if plan is None:
        return None, [dict(ok=0, why='no AF box in the burst', gd=None) for _ in frames]
    return plan, [register_frame(plan, f, k == plan['ref']) for k, f in enumerate(frames)]


def file_sig(path):
    """signature of a CR3 for the burst cache: absolute path, size and mtime (seconds), no CACHE_V, so a CACHE_V bump does
    not throw the registrations away; a changed file gets a new signature -> str"""
    return f'{os.path.abspath(path)}:{os.path.getsize(path)}:{int(os.path.getmtime(path))}'


def _clean(v):
    """v with every non-finite float replaced by None (strict JSON), through nested dicts, lists and tuples"""
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean(x) for x in v]
    if isinstance(v, np.generic):
        return _clean(v.item())
    return v


class Cache:
    """the burst cache regdetail.json: one JSON object {"v": RGD_V, "bursts": {reference sig: {"x0", "y0", "tref",
    "noise_ref": [a, b], "frames": {frame sig: {"ok", "x0", "y0", "ncc", "score", "why", "gd_z", "gd_es", "gd_var",
    "gd_ok", "gd_tiles", "a", "b"}}}}} (spec 3.5; the entry keys are the caller's, this class only stores them). path:
    the file. load() reads it (a missing, unreadable or malformed file, or another "v", gives an empty cache); save() writes
    it atomically (.tmp then rename), non-finite numbers as null; prune(live) drops what is no longer in the folder. numpy
    scalars are accepted; tuples come back as lists"""

    def __init__(self, path):
        self.path = str(path)
        self.bursts = {}
        self.dirty = False

    def load(self):
        """read the file; returns the number of bursts held. A version mismatch or a bad file discards everything"""
        self.bursts = {}
        try:
            with open(self.path, encoding='utf-8') as fh:
                d = json.load(fh)
            if isinstance(d, dict) and d.get('v') == RGD_V and isinstance(d.get('bursts'), dict):
                self.bursts = d['bursts']
        except (OSError, ValueError):
            pass
        self.dirty = False
        return len(self.bursts)

    def get(self, ref_sig):
        """the burst entry of a reference signature, or None"""
        return self.bursts.get(ref_sig)

    def put(self, ref_sig, burst):
        """store (replace) a burst entry (dict as in the class docstring)"""
        self.bursts[ref_sig] = burst
        self.dirty = True

    def prune(self, live):
        """drop what the folder no longer holds. live: the set of file signatures of the folder's frames. A burst whose
        reference signature is not in it goes; of the others, the frame entries with a signature not in it go. Returns
        (bursts dropped, frame entries dropped)"""
        live = set(live)
        nb = nf = 0
        for ref in list(self.bursts):
            if ref not in live:
                nf += len(self.bursts[ref].get('frames', {}))
                del self.bursts[ref]
                nb += 1
                continue
            fr = self.bursts[ref].get('frames', {})
            for sig in [k for k in fr if k not in live]:
                del fr[sig]
                nf += 1
        if nb or nf:
            self.dirty = True
        return nb, nf

    def registrations(self, keys):
        """the reg dict that apply takes. keys: dict (dir, file) -> file signature of the folder's frames. Returns dict
        (dir, file) -> dict(ok, gd_z, ref, why) of the frames that have an entry (the reference has ref 1)"""
        ent = {}
        for ref, b in self.bursts.items():
            for sig, e in b.get('frames', {}).items():
                ent[sig] = dict(ok=e.get('ok', 0), gd_z=e.get('gd_z'), ref=int(sig == ref), why=e.get('why', ''))
        return {k: ent[sig] for k, sig in keys.items() if sig in ent}

    def save(self):
        """write the file atomically (.tmp, then rename); no write when nothing changed since load / the last save"""
        if not self.dirty:
            return False
        tmp = self.path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(_clean({'v': RGD_V, 'bursts': self.bursts}), fh, allow_nan=False)
        os.replace(tmp, self.path)
        self.dirty = False
        return True


def frame_dict(spec, measure=True):
    """the frame dict of plan_burst / register_frame from a pool-task spec (path, ab, rel_box, p, single): path of the CR3;
    ab the frame's noise line (a, b); rel_box the AF box centre (cx, cy) in the RAW crop's image px or None; p the base
    mg_p (NaN for none); single true when the frame may be a reference. measure False leaves the Dark Strip unmeasured
    (enough to place the box; the reference is measured). Returns the dict"""
    path, ab, rel, p, single = spec
    inf, box = None, None
    if rel is not None:
        inf = rawcrop.info(path, measure=measure)
        box = (inf['crop'][0] + rel[0], inf['crop'][1] + rel[1])
    return dict(path=path, inf=inf, ab=ab, box=box, p=p, af_single=single)


def entry_of(res, ab):
    """the cache entry of a frame (spec 3.5) from a register_frame result and the frame's noise line (a, b)"""
    g = res.get('gd') or {}
    return dict(
        ok=int(res['ok']),
        x0=res.get('x0'),
        y0=res.get('y0'),
        ncc=res.get('ncc', math.nan),
        score=res.get('score', math.nan),
        why=res.get('why', ''),
        gd_z=g.get('gd_z'),
        gd_es=g.get('E_S'),
        gd_var=g.get('var_hp'),
        gd_ok=g.get('ok_share'),
        gd_tiles=g.get('tiles'),
        a=ab[0],
        b=ab[1],
    )


def _one_thread():
    """set rawcrop.THREADS to 1 in this process (a pool task decodes with one crxfast thread; the pool fills the cores)
    -> the value it had, for the caller to put back: the viewer's box pool also serves other passes"""
    old, rawcrop.THREADS = rawcrop.THREADS, 1
    return old


def plan_task(specs, ref=None):
    """pool task: the plan of one burst (plan_burst on the frames of specs, see frame_dict). ref: index of a reference kept
    from an earlier pass, else the best p. Returns the plan (with plan['entry'], the reference's own cache entry), None
    when the burst has no candidate, or dict(error=text) when it fails"""
    old = _one_thread()
    try:
        frames = [frame_dict(sp, measure=False) for sp in specs]
        k = pick_ref(frames) if ref is None else ref
        if k is None:
            return None
        frames[k] = frame_dict(specs[k])  # the reference with its Dark Strip measured
        plan = plan_burst(frames, k)
        plan['entry'] = entry_of(register_frame(plan, None, True), specs[k][1])
        return plan
    except Exception as e:  # the burst keeps no entry, the Fusion Score alone
        return dict(error=f'{type(e).__name__}: {e}')
    finally:
        rawcrop.THREADS = old


def frame_task(plan, spec):
    """pool task: register one frame against a plan and read its Green Detail -> its cache entry (ok 0 and the error as
    why when the frame cannot be read)"""
    old = _one_thread()
    try:
        return entry_of(register_frame(plan, frame_dict(spec)), spec[1])
    except Exception as e:
        return entry_of(dict(ok=0, why=f'error: {type(e).__name__}: {e}'), spec[1])
    finally:
        rawcrop.THREADS = old


def pass_jobs(fr, cache, sigs):
    """the bursts of the scored table fr that need work, as jobs for run_pass. fr: columns dir, file, path, burst, af_mode,
    mg_p, box_cx, box_cy, raw_a_used, raw_bg (after rawgate.score_frames); sigs: file_sig of every row; cache: Cache.
    Only single-box frames take part. A burst whose cached reference is among its frames keeps it and gets tasks for the
    frames with no entry; a burst with no cached reference chooses one. A frame with no noise line gets its ok 0 entry
    here. Returns the jobs: dict(burst, specs, sigs, ref (index or None), todo (indices for frame tasks), done (sig ->
    entry), plan (None until planned))"""
    single = (fr['af_mode'] == 'single').to_numpy()
    bursts = fr['burst'].to_numpy()
    path = fr['path'].to_numpy()
    p = fr['mg_p'].to_numpy(float)
    a, b = fr['raw_a_used'].to_numpy(float), fr['raw_bg'].to_numpy(float)
    cx, cy = fr['box_cx'].to_numpy(float), fr['box_cy'].to_numpy(float)
    jobs = []
    for bid in np.unique(bursts):
        idx = [i for i in np.flatnonzero(bursts == bid) if single[i]]
        if not idx:
            continue
        ss = [sigs[i] for i in idx]
        ref = next((k for k, g in enumerate(ss) if cache.get(g) is not None), None)
        have = cache.get(ss[ref])['frames'] if ref is not None else {}
        specs, todo, done = [], [], {}
        for k, i in enumerate(idx):
            ok_ab = bool(np.isfinite(a[i]) and np.isfinite(b[i]) and a[i] >= 0 and a[i] * 1000 + b[i] > 0)
            rel = (float(cx[i]), float(cy[i])) if np.isfinite(cx[i]) and np.isfinite(cy[i]) else None
            specs.append((str(path[i]), (float(a[i]), float(b[i])), rel, float(p[i]), ok_ab))
            if ss[k] in have:
                continue
            if not ok_ab:
                done[ss[k]] = entry_of(dict(ok=0, why='no noise line'), specs[k][1])
            elif k != ref:
                todo.append(k)
        if ref is None and not any(sp[2] is not None and sp[4] for sp in specs):
            continue  # no frame can be a reference (no AF box): the burst stays without a term
        if ref is None or todo or done:
            jobs.append(dict(burst=int(bid), specs=specs, sigs=ss, ref=ref, todo=todo, done=done, plan=None))
    return jobs


def finish_job(job, cache):
    """store a finished job in the cache: the reference's burst entry with the frames it held and the new ones. A job whose
    plan failed or found no candidate stores nothing. Returns True when stored"""
    plan = job['plan']
    ss = job['sigs']
    if job['ref'] is None:
        if not plan or 'error' in plan:
            return False
        ref = plan['ref']
        cache.put(
            ss[ref],
            dict(x0=plan['x0'], y0=plan['y0'], tref=list(plan['tref']), noise_ref=list(plan['ab']), frames={}),
        )
        job['done'][ss[ref]] = plan['entry']
    else:
        ref = job['ref']
    cache.get(ss[ref])['frames'].update(job['done'])
    cache.dirty = True
    return True


def run_pass(pool, jobs, cache, window, cancelled=None):
    """generator over Burst Registration of the jobs of pass_jobs: yields each job when it is finished and stored in the
    cache, in the order they finish. pool: a process pool whose workers can import this module (the viewer's box pool; the
    workers' crxfast threads should be 1); window: tasks in flight (the worker count + 2). A burst takes one plan task
    (its reference and template), then one frame task per frame; frame tasks go first so bursts finish early. cancelled()
    true stops the pass (queued tasks are dropped, CancelledError is raised); finished bursts are already in the cache"""
    from concurrent.futures import CancelledError, FIRST_COMPLETED, wait

    plans, frames, futs, left = deque(jobs), deque(), {}, {}
    try:
        while True:
            if cancelled is not None and cancelled():
                raise CancelledError
            while len(futs) < window and (frames or plans):
                if frames:
                    j, k = frames.popleft()
                    futs[pool.submit(frame_task, j['plan'], j['specs'][k])] = (j, k)
                else:
                    j = plans.popleft()
                    if (
                        j['ref'] is not None and not j['todo']
                    ):  # a kept reference, nothing to read: only the immediate entries
                        finish_job(j, cache)
                        yield j
                        continue
                    futs[pool.submit(plan_task, j['specs'], j['ref'])] = (j, None)
            if not futs:
                break
            done, _ = wait(list(futs), timeout=0.1, return_when=FIRST_COMPLETED)
            for f in done:
                j, k = futs.pop(f)
                r = f.result()
                if k is None:  # a plan came back
                    j['plan'] = r
                    if r is None or 'error' in r:
                        yield j
                        continue
                    j['todo'] = [t for t in j['todo'] if t != r['ref']]  # the chosen reference needs no task
                    left[id(j)] = len(j['todo'])
                    frames.extend((j, t) for t in j['todo'])
                    if not j['todo']:
                        finish_job(j, cache)
                        yield j
                    continue
                j['done'][j['sigs'][k]] = r
                left[id(j)] -= 1
                if not left[id(j)]:
                    del left[id(j)]
                    finish_job(j, cache)
                    yield j
    finally:
        for f in futs:
            f.cancel()


def worker_init():
    """pool initializer of the Burst Registration workers: one crxfast thread per decode (the pool fills the cores)"""
    rawcrop.THREADS = 1


def cache_self_test(folder):
    """round trip, version mismatch and prune of Cache in an existing scratch folder; raises AssertionError on a failure"""
    path = os.path.join(folder, CACHE_FILE)
    entry = dict(ok=1, x0=4, y0=8, ncc=0.9, score=1.1, why='', gd_z=float('nan'), gd_tiles=np.int64(9))
    c = Cache(path)
    c.put('ref', dict(x0=4, y0=8, tref=(1, 2), noise_ref=[1.0, 2.0], frames={'ref': entry, 'gone': entry, 'b': entry}))
    c.put('other', dict(x0=0, y0=0, tref=[0, 0], noise_ref=[1.0, 2.0], frames={'other': entry}))
    assert c.save() and not c.save(), 'save writes once when dirty, not again'
    assert not os.path.exists(path + '.tmp'), 'the .tmp file is renamed away'
    d = Cache(path)
    assert d.load() == 2
    f = d.get('ref')['frames']['ref']
    assert d.get('ref')['tref'] == [1, 2] and f['gd_z'] is None and f['gd_tiles'] == 9 and f['x0'] == 4
    assert d.prune({'ref', 'b'}) == (1, 2) and sorted(d.get('ref')['frames']) == ['b', 'ref'] and d.get('other') is None
    assert d.save()
    e = Cache(path)
    assert e.load() == 1 and e.get('ref') is not None
    with open(path, encoding='utf-8') as fh:
        raw = json.load(fh)
    raw['v'] = RGD_V + 'x'
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(raw, fh)
    assert Cache(path).load() == 0, 'another RGD_V discards the file'
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write('{not json')
    assert Cache(path).load() == 0, 'a malformed file gives an empty cache'


def enabled():
    """True unless the environment variable MAGPIE_RGD is 0 (the term and its pass are off: the Fusion Score alone)"""
    return os.environ.get('MAGPIE_RGD', '1') != '0'


def burst_term(gd_z, ok):
    """x_rel per frame of a burst: ln(max(gd_z, 0) + FLOOR) minus its median over the registered frames with a reading,
    clipped to [XREL_MIN, XREL_MAX]; 0 for the other frames and for a burst with fewer than MIN_REG such frames. gd_z:
    Green Detail per frame (NaN for none); ok: registered flag per frame -> numpy array"""
    gd_z, ok = np.asarray(gd_z, float), np.asarray(ok, bool)
    use = ok & np.isfinite(gd_z)
    x_rel = np.zeros(len(gd_z))
    if use.sum() < MIN_REG:
        return x_rel
    x = np.log(np.maximum(gd_z[use], 0.0) + FLOOR)
    x_rel[use] = np.clip(x - np.median(x), XREL_MIN, XREL_MAX)
    return x_rel


def apply_term(p_base, x_rel, w=W_TERM):
    """p after the term: logit(p) = logit(p_base) + w x_rel (p_base clipped to [1e-6, 1 - 1e-6] for the logit); NaN p stays
    NaN -> numpy array"""
    pb = np.asarray(p_base, float)
    p = np.clip(pb, 1e-6, 1 - 1e-6)
    z = np.log(p / (1 - p)) + w * np.asarray(x_rel, float)
    return np.where(np.isfinite(pb), 1 / (1 + np.exp(-z)), np.nan)


def apply(fr, reg):
    """Burst Registration's term on a scored frame table: moves mg_p and mg_rank of the frames of complete bursts and adds
    the columns mg_p_base, mg_rank_base (the values before), gd_z, gd_rel (x_rel), rgd_ok (1 registered, 0 not, '' no entry
    yet), rgd_ref (1 on the burst's reference) and rgd_why. Call after rawgate.score_frames and before the levels. fr: the
    table (columns dir, file, burst, af_mode, mg_p, mg_rank), changed in place; reg: dict (dir, file) -> dict(ok, gd_z,
    ref, why) of the registered frames (a missing key means pending). A burst is complete when every single-box frame of
    it has an entry. Does nothing (no columns, no change) when MAGPIE_RGD is 0 or reg is empty. Returns fr"""
    if not enabled() or not reg or 'mg_p' not in fr:
        return fr
    n = len(fr)
    keys = list(zip(fr['dir'], fr['file']))
    single = (fr['af_mode'] == 'single').to_numpy()
    ent = [reg.get(k) for k in keys]
    ok = np.array([bool(e and e.get('ok')) for e in ent])
    gd = np.array([float(e['gd_z']) if e and e.get('gd_z') is not None else np.nan for e in ent])
    pb, rb = fr['mg_p'].to_numpy(float), fr['mg_rank'].to_numpy(float)
    rel = np.zeros(n)
    bursts = fr['burst'].to_numpy()
    pending = np.array([e is None for e in ent]) & single
    for b in np.unique(bursts):
        idx = np.flatnonzero(bursts == b)
        if pending[idx].any():
            continue  # incomplete burst: the Fusion Score alone
        rel[idx] = burst_term(gd[idx], ok[idx])
    mv = rel != 0
    p, r = pb.copy(), rb.copy()
    p[mv] = apply_term(pb[mv], rel[mv])
    r[mv] = apply_term(rb[mv], rel[mv])
    fr['mg_p_base'], fr['mg_rank_base'] = pb, rb
    fr['mg_p'], fr['mg_rank'] = p, r
    fr['gd_z'], fr['gd_rel'] = gd, rel
    fr['rgd_ok'] = ['' if e is None else int(bool(e.get('ok'))) for e in ent]
    fr['rgd_ref'] = [int(bool(e and e.get('ref'))) for e in ent]
    fr['rgd_why'] = ['' if e is None else e.get('why', '') for e in ent]
    return fr


def _j1(x):
    """Bessel J1 by its integral 1/pi int_0^pi cos(t - x sin t) dt (numpy only), on a 1-D grid, interpolated"""
    t = np.linspace(0, math.pi, 401)
    grid = np.linspace(0.0, float(x.max()) + 1e-9, 4001)
    j = _trapezoid(np.cos(t[None, :] - grid[:, None] * np.sin(t[None, :])), t, axis=1) / math.pi
    return np.interp(x, grid, j)


def _synth_planes(rng, n, d_disc, level, a, b):
    """two green planes of a 1/f^2 texture (sensor grid 2n), blurred by a disc of diameter d_disc sensor px and a 2 x 2
    pixel box, sampled at G1 (2i, 2j+1) and G2 (2i+1, 2j), Poisson-Gaussian noise var = a m + b. Returns G1, G2, off2"""
    N = 2 * n
    fy, fx = np.fft.fftfreq(N)[:, None], np.fft.fftfreq(N)[None, :]
    f = np.hypot(fy, fx)
    spec = (rng.standard_normal((N, N)) + 1j * rng.standard_normal((N, N))) / np.maximum(f, 1.0 / N)
    img = np.real(np.fft.ifft2(spec))
    img = level * (1 + 0.5 * img / img.std())
    if d_disc > 0:  # disc OTF 2 J1(pi D f) / (pi D f)
        x = math.pi * d_disc * f
        J = np.where(x < 1e-6, 1.0, 2 * _j1(x) / np.maximum(x, 1e-12))
        img = np.real(np.fft.ifft2(np.fft.fft2(img) * J))
    img = np.real(np.fft.ifft2(np.fft.fft2(img) * np.sinc(fy) * np.sinc(fx)))  # pixel aperture
    G1, G2 = img[0::2, 1::2], img[1::2, 0::2]
    noisy = [P + rng.standard_normal(P.shape) * np.sqrt(a * np.maximum(P, 0) + b) for P in (G1, G2)]
    return noisy[0], noisy[1], (0.5, -0.5)  # G2 is half a plane px down and left of G1


def self_test(verbose=True):
    """synthetic check (no RAWs): Green Detail falls with the blur disc and reads about 0 on a flat noise field. Expected
    (numpy 2, seeds 11 and 7): 32.898 / 26.393 / 15.890 / 8.099 / 4.161 at disc 0 / 1.5 / 3 / 4.5 / 6 px, flat -0.0296.
    Returns (gd_z per disc, flat gd_z); raises AssertionError on a failure"""
    rng = np.random.default_rng(7)
    a, b, level = 2.0, 30.0, 800.0
    gds = []
    for D in (0.0, 1.5, 3.0, 4.5, 6.0):
        G1, G2, off2 = _synth_planes(np.random.default_rng(11), 256, D, level, a, b)
        gds.append(green_detail(G1, G2, off2, a, b, None, 8)['gd_z'])
        if verbose:
            print(f'  disc {D:3.1f} px: gd_z {gds[-1]:8.3f}')
    flat = [level + rng.standard_normal((256, 256)) * math.sqrt(a * level + b) for _ in range(2)]
    flat_gd = green_detail(flat[0], flat[1], (0.5, -0.5), a, b, None, 8)['gd_z']
    if verbose:
        print(f'  flat field, noise only: gd_z {flat_gd:+.4f}')
    ref = (32.898, 26.393, 15.890, 8.099, 4.161)
    assert all(abs(g - r) < 1e-3 for g, r in zip(gds, ref)), f'synthetic gd_z {gds} differs from {ref}'
    assert abs(flat_gd - (-0.0296)) < 1e-3, f'flat gd_z {flat_gd} differs from -0.0296'
    return gds, flat_gd


if __name__ == '__main__':
    import tempfile

    self_test()
    with tempfile.TemporaryDirectory() as td:
        cache_self_test(td)
    print('regdetail cache self-test: OK')
    print('regdetail self-test: OK')
