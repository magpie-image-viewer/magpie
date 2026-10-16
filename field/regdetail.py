# SPDX-License-Identifier: GPL-3.0-or-later
"""Green Detail (`gd_z`): the noise-debiased in-band fine-detail power of the two green planes on a 480 px crop, in units
of its own noise power. Step S1 of Registered Green Detail (spec: notes/2026-10-15-registered-green-detail-spec.md; the
numpy reference is notes/eagle/proto/2026-10-15-rgd-reference.py). Since RGD_V rgd2 the reading and the matcher run in
sharplib (sharp_raw_mosaic_green_detail, sharp_match_part; field/rgdlib.py binds them): this module decodes the windows,
cuts them and keeps the rest of Burst Registration (the same 480 px of scene in every frame of a burst), the burst term and
the cache. A libsharp without the exports switches the whole term off for the run (enabled() False, why_off() says why);
there is no numpy fallback, and self_test is a parity check of the export against the oracle's numbers.

Burst Registration (step S2, pure functions plan_burst and register_frame): the reference frame of a burst is the
candidate with the highest base mg_p (NaN counts as -1, ties the first); its crop is CROP px centred on its AF box,
origin a multiple of 4 inside the crop area (pairs._origin). The template is the middle TEMPLATE px of that crop, G1
plane. Every other frame is searched in a DECODE px green-only window (middle SEARCH px matched, the rest is the filters'
margin of the crop) centred on the reference's AF box centre and, when its own AF box centre is more than
(SEARCH - TEMPLATE) / 4 px from it, also on its own; sharp_match_part (rgdlib.match_part) runs on each and the better by (good, score) wins,
good = not on the search edge, ceiling > 0, score >= SCORE_MIN, ncc >= NCC_MIN. The frame's crop origin is the reference's
plus the match displacement (even sensor px, no resampling); outside the crop area the frame is not registered. The reading
is taken on the crop cut out of the decoded window when it lies inside, else on a second decode. A frame that does not
register has ok 0 and no reading.

Reading (sensor px unless stated; a plane px is 2 sensor px). The window decoded around the crop is cut into the
black-subtracted green planes G1 and G2 (the export cuts them from the mosaic window like rawedge.planes_of). G2 is moved
onto the G1 positions by the half-px Lanczos shift of the Alias Map, S = G1 + G2s, and hp(S) = S minus its Gaussian blur (sigma 1 plane px) keeps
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

Band Ladder (field/bandladder.py) rides the same decoded window: the middle 288 sensor px of each registered crop give five
octave features per frame, stored in the cache entry (bl_e, bl_mloc, bl_m, since RGD_V rgd3). apply adds the display columns
bl_x, bl_rel and bl_term (apply_bl, bandladder.burst_term) for complete bursts, and adds bandladder.W_TERM x bl_term to the
same logit shift as Green Detail's term (W_TERM 0.0 since the joint fit on set P did not support more: no change of mg_p).
MAGPIE_BL=0 stores and shows nothing of it and removes its term; frames registered while it was off keep no features until
their cache entry is rebuilt.

Decisions for the later steps (magpie, 2026-10-15; recorded here so they are not lost):
- The weight of the burst term is W = 2.19 (the tested value); refit later with analysis-scripts/nn/ladder.py.
- x_rel is clipped to [-2.0, +1.0], a guard against a misregistered crop. The tested range on set P is -1.88..+0.89, so
  the tested numbers do not move.
- Version 1 does not touch Subject-mode overlays (tracked.json): the term applies to the AF-box scoring only.
- The progress text of the Burst Registration pass goes to the one activity area in the top bar of the viewer page.

RGD_V bumps when the crop, the template, the search, the accept rule, the reading or the matcher
export changes. numpy and ctypes only.
"""

import json
import math
import os
from collections import deque

import numpy as np

from field import bandladder, framenoise, pairs, rawcrop, rawfeat_cpp, resfilm, rgdlib

RGD_V = (
    'rgd5'  # version of the Green Detail reading, Burst Registration, Band Ladder and ResFiLM features (regdetail.json)
) + (
    '-' + resfilm.RF_V if resfilm.enabled() else ''
)  # a cache made with ResFiLM on carries its version (resfilm.RF_V); the default (off) key is the plain one
CACHE_FILE = 'regdetail.json'  # the burst cache in the viewer's state folder (af_field: its --out folder)
CROP = 480  # side of the registered crop (sensor px)
MARGIN = 32  # sensor px decoded around the crop for the filters; MARGIN / 2 plane px are cut after filtering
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


def window(path, x0, y0, size):
    """the uint16 Bayer mosaic of the sensor window [x0, x0 + size)^2 of a CR3, decoded green only (the other planes are not
    decoded: the reading and the matcher use G1 and G2 only)"""
    return rawcrop.sensor(path, x0, y0, x0 + size, y0 + size, plane_mask=GREEN_MASK)


def g1_plane(win, inf, origin):
    """the black-subtracted G1 plane (float64, DN, (h / 2 - 1) x (w / 2 - 1) samples, as the reading cuts it) of a mosaic window
    whose top-left is at the sensor (x, y) origin. inf: rawcrop.info(path)"""
    o = rawfeat_cpp.plane_offsets(inf['ph'], origin)[1]
    h2, w2 = win.shape[0] // 2, win.shape[1] // 2
    return win[o[0] : 2 * h2 : 2, o[1] : 2 * w2 : 2][: h2 - 1, : w2 - 1].astype(np.float64) - float(inf['black'][1])


def read_gd(win, inf, origin, ab, k=(0, 0), side=CROP):
    """Green Detail (sharp_raw_mosaic_green_detail) of the crop of side px (plus MARGIN px each side) that starts at the
    sensor px k = (ky, kx), both even, inside the mosaic window win, whose top-left is at the sensor (x, y) origin. inf:
    rawcrop.info(path) with the Dark Strip measured; ab: the frame's noise line (a, b). Returns dict(gd_z, E_S, var_hp, ok_share,
    tiles, and bl = bandladder.window_features' dict when Band Ladder is on) or None (no noise model, fewer than 4 tiles, no bl);
    with bl and no Green Detail the dict holds bl only"""
    n = side + 2 * MARGIN
    sub = win[k[0] : k[0] + n, k[1] : k[1] + n]
    org = (origin[0] + k[1], origin[1] + k[0])
    g = rgdlib.green_detail(sub, inf['ph'], org, inf['black'], ab[0], ab[1], inf['white'], MARGIN // 2)
    if (
        side == CROP and bandladder.enabled()
    ):  # Band Ladder rides the same decoded window: its zone is the crop's middle 288 px
        bl = None
        if rgdlib.band_ladder_ok():  # sharplib's export; the numpy window_features is the fallback and the reference
            bl = rgdlib.band_ladder(sub, inf['ph'], org, inf['black'])
        else:
            bl = bandladder.window_features(sub, rawfeat_cpp.plane_offsets(inf['ph'], org), inf['black'])
        if bl is not None:
            g = dict(g or {}, bl=bl)
    if side == CROP and resfilm.enabled():
        offs = rawfeat_cpp.plane_offsets(inf['ph'], org)
        r1, c1 = offs[1]
        r2, c2 = offs[2]
        g1_270 = sub[r1 + 2 : r1 + 2 + 540 : 2, c1 + 2 : c1 + 2 + 540 : 2].astype(np.float32) - float(inf['black'][1])
        g2_270 = sub[r2 + 2 : r2 + 2 + 540 : 2, c2 + 2 : c2 + 2 + 540 : 2].astype(np.float32) - float(inf['black'][2])
        g = dict(g or {}, rf_crops=(g1_270, g2_270))
    return g


def region_gd(path, inf, ab, x0, y0, side=CROP):
    """Green Detail of the sensor square [x0, x0 + side)^2 of a CR3 (the origin is rounded down to even sensor px so the
    Bayer phase is kept; MARGIN px are decoded around it). inf: rawcrop.info(path) with the Dark Strip measured; ab: the
    frame's noise line (a, b). Returns the read_gd dict or None"""
    x0, y0 = int(x0) & ~1, int(y0) & ~1
    wx, wy = x0 - MARGIN, y0 - MARGIN
    return read_gd(window(path, wx, wy, side + 2 * MARGIN), inf, (wx, wy), ab, side=side)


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
    org = (x0 - MARGIN, y0 - MARGIN)
    win = window(R['path'], org[0], org[1], CROP + 2 * MARGIN)
    G1 = g1_plane(win, R['inf'], org)
    k0 = (CROP - TEMPLATE) // 4  # plane index of the template's top-left inside the crop
    m = MARGIN // 2  # plane px of the margin
    T = G1[m + k0 : m + k0 + TEMPLATE // 2, m + k0 : m + k0 + TEMPLATE // 2]
    g1 = rawfeat_cpp.plane_offsets(R['inf']['ph'], (x0 - MARGIN, y0 - MARGIN))[1]
    tref = (y0 - MARGIN + g1[0] + 2 * (m + k0), x0 - MARGIN + g1[1] + 2 * (m + k0))
    gd = read_gd(win, R['inf'], org, R['ab'])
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
        win = window(f['path'], wx, wy, DECODE)
        G1 = g1_plane(win, inf, (wx, wy))
        g1 = rawfeat_cpp.plane_offsets(inf['ph'], (wx, wy))[1]
        n = SEARCH // 2 - 1
        sr = G1[MARGIN // 2 : MARGIN // 2 + n, MARGIN // 2 : MARGIN // 2 + n]  # the middle SEARCH px
        mt = rgdlib.match_part(plan['T'], sr, plan['ab'], f['ab'])
        mt['pos'] = (wy + MARGIN + g1[0] + 2 * mt['iy'], wx + MARGIN + g1[1] + 2 * mt['ix'])
        mt['good'] = (not mt['edge']) and mt['ceil'] > 0 and mt['score'] >= SCORE_MIN and mt['ncc'] >= NCC_MIN
        mt['win'] = (wx, wy, win)
        if best is None or (mt['good'], mt['score']) > (best['good'], best['score']):
            best = mt
    r = dict(
        ok=0, ncc=best['ncc'], score=best['score'], why=f'ncc {best["ncc"]:.2f} score {best["score"]:.2f}', gd=None
    )
    if not best['good']:
        if best['edge']:
            r['why'] += ', match at the search edge'
        elif best['ceil'] <= 0:
            r['why'] += ', no peak'
        return r
    fx = plan['x0'] + best['pos'][1] - plan['tref'][1]
    fy = plan['y0'] + best['pos'][0] - plan['tref'][0]
    if not (cl <= fx and ct <= fy and fx + CROP <= cl + cw and fy + CROP <= ct + ch):
        r['why'] += ' outside'
        return r
    fx, fy = int(fx), int(fy)
    wx, wy, win = best['win']
    kx, ky = (
        (fx & ~1) - MARGIN - wx,
        (fy & ~1) - MARGIN - wy,
    )  # the reading's origin is even sensor px; crop-with-margin origin inside the decoded window, sensor px
    if kx >= 0 and ky >= 0 and kx + CROP + 2 * MARGIN <= DECODE and ky + CROP + 2 * MARGIN <= DECODE:
        r['gd'] = read_gd(win, inf, (wx, wy), f['ab'], (ky, kx))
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
    "gd_ok", "gd_tiles", "bl_e" (5 octave mean squares), "bl_mloc", "bl_m", "a", "b"}}}}} (spec 3.5; the entry keys are the caller's, this class only stores them). path:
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
        """the reg dict that apply takes. keys: dict key_of(path) -> file signature of the folder's frames. Returns dict
        key_of(path) -> dict(ok, gd_z, ref, why, x0, y0, ncc, score) of the frames that have an entry (the reference has ref 1;
        x0, y0 the registered crop's origin in sensor px, None when not registered; ncc and score the match's, for the Registered follow)"""
        ent = {}
        for ref, b in self.bursts.items():
            for sig, e in b.get('frames', {}).items():
                ent[sig] = dict(
                    ok=e.get('ok', 0),
                    gd_z=e.get('gd_z'),
                    bl_e=e.get('bl_e'),
                    bl_mloc=e.get('bl_mloc'),
                    bl_m=e.get('bl_m'),
                    rf_score=e.get('rf_score'),
                    rf_delta=e.get('rf_delta'),
                    rf_rank=e.get('rf_rank'),
                    ref=int(sig == ref),
                    why=e.get('why', ''),
                    x0=e.get('x0'),
                    y0=e.get('y0'),
                    ncc=e.get('ncc'),
                    score=e.get('score'),
                )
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
    ent = dict(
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
        bl_e=[float(v) for v in g['bl']['E']] if g.get('bl') else None,
        bl_mloc=g['bl']['mloc'] if g.get('bl') else None,
        bl_m=g['bl']['m'] if g.get('bl') else None,
        a=ab[0],
        b=ab[1],
    )
    if 'rf_crops' in g:
        ent['rf_crops'] = g['rf_crops']
    return ent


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
    except Exception as e:  # noqa: BLE001 - the burst keeps no entry, the Fusion Score alone
        return dict(error=f'{type(e).__name__}: {e}')
    finally:
        rawcrop.THREADS = old


def frame_task(plan, spec):
    """pool task: register one frame against a plan and read its Green Detail -> its cache entry (ok 0 and the error as
    why when the frame cannot be read)"""
    old = _one_thread()
    try:
        return entry_of(register_frame(plan, frame_dict(spec)), spec[1])
    except Exception as e:  # noqa: BLE001 - a bad frame gets ok 0 and the error as why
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
    has_zone = (fr['zone_box'] != '').to_numpy() if 'zone_box' in fr else np.zeros(len(fr), bool)
    has_box = (
        (fr['box_cx'].notna() & fr['box_cy'].notna()).to_numpy()
        if ('box_cx' in fr and 'box_cy' in fr)
        else np.zeros(len(fr), bool)
    )
    mode_ok = (
        (fr['af_mode'].isin(['single', 'zone'])).to_numpy()
        if hasattr(fr['af_mode'], 'isin')
        else np.isin(fr['af_mode'], ['single', 'zone'])
    )
    target_ok = mode_ok | has_zone | has_box
    bursts = fr['burst'].to_numpy()
    path = fr['path'].to_numpy()
    p = fr['mg_p'].to_numpy(float)
    nan = np.full(len(fr), np.nan)  # a folder with no single-box frame has no raw_bg column (add_to_row never ran)
    a = fr['raw_a_used'].to_numpy(float) if 'raw_a_used' in fr else nan
    b = fr['raw_bg'].to_numpy(float) if 'raw_bg' in fr else nan
    cx, cy = fr['box_cx'].to_numpy(float), fr['box_cy'].to_numpy(float)
    jobs = []
    iso_arr = fr['iso'].to_numpy(float) if 'iso' in fr else nan
    sn_arr = fr['rb_noise_sigma'].to_numpy(float) if 'rb_noise_sigma' in fr else nan
    for bid in np.unique(bursts):
        idx = [i for i in np.flatnonzero(bursts == bid) if target_ok[i]]
        if not idx:
            continue
        ss = [sigs[i] for i in idx]
        ref = next((k for k, g in enumerate(ss) if cache.get(g) is not None), None)
        have = cache.get(ss[ref])['frames'] if ref is not None else {}
        specs, todo, done = [], [], {}
        for k, i in enumerate(idx):
            ai = (
                a[i]
                if np.isfinite(a[i]) and a[i] > 0
                else (iso_arr[i] if np.isfinite(iso_arr[i]) and iso_arr[i] > 0 else 1600.0)
                * framenoise.DEFAULT_SLOPE_FACTOR
            )
            bi = b[i] if (np.isfinite(b[i]) and b[i] > 0) else framenoise.fallback_read_variance(iso_arr[i], a=ai)
            ok_ab = bool(np.isfinite(ai) and np.isfinite(bi) and ai >= 0 and ai * 1000 + bi > 0)
            rel = (float(cx[i]), float(cy[i])) if np.isfinite(cx[i]) and np.isfinite(cy[i]) else None
            specs.append((str(path[i]), (float(ai), float(bi)), rel, float(p[i]), ok_ab))
            if ss[k] in have:
                continue
            if not ok_ab:
                done[ss[k]] = entry_of(dict(ok=0, why='no noise line'), specs[k][1])
            elif k != ref:
                todo.append(k)
        if ref is None and not any(sp[2] is not None and sp[4] for sp in specs):
            continue  # no frame can be a reference (no AF box): the burst stays without a term
        if ref is None or todo or done:
            iso_burst = int(np.nanmedian(iso_arr[idx])) if np.isfinite(iso_arr[idx]).any() else 100
            lns = [bandladder.noise_level(s) for s in sn_arr[idx]]
            max_ln = max([l for l in lns if math.isfinite(l)], default=-float('inf'))
            jobs.append(
                dict(
                    burst=int(bid),
                    specs=specs,
                    sigs=ss,
                    ref=ref,
                    todo=todo,
                    done=done,
                    plan=None,
                    iso=iso_burst,
                    max_ln=max_ln,
                )
            )
    return jobs


def settle(fr, keys, reg, jobs):
    """final entries for the single-box frames that the finished pass left without one, so that none stays pending. fr: the
    scored table (columns path, burst, af_mode); keys: dict key_of(path) -> file sig of the frames of the pass; reg: dict
    key_of(path) -> entry of the cache's registrations; jobs: the jobs of pass_jobs (with their plans after run_pass). A burst
    whose job plan failed gives each frame ok 0 with the error; any other burst without entries (no frame can be a reference:
    no AF box or no noise line, or the plan found no candidate) gives ok 0 'no reference candidate'. Not stored in the cache
    (a later pass tries again). A burst with an entry for any of its single-box frames is left alone: its missing frames stay
    pending and the burst stays incomplete (settling it would complete the burst and change mg_p). Returns dict key_of(path) -> entry dict(ok 0, why)"""
    failed = {}
    for j in jobs:
        plan = j.get('plan')
        if isinstance(plan, dict) and 'error' in plan:
            failed[j['burst']] = plan['error']
    out = {}
    has_zone = (fr['zone_box'] != '').to_numpy() if 'zone_box' in fr else np.zeros(len(fr), bool)
    has_box = (
        (fr['box_cx'].notna() & fr['box_cy'].notna()).to_numpy()
        if ('box_cx' in fr and 'box_cy' in fr)
        else np.zeros(len(fr), bool)
    )
    mode_ok = (
        (fr['af_mode'].isin(['single', 'zone'])).to_numpy()
        if hasattr(fr['af_mode'], 'isin')
        else np.isin(fr['af_mode'], ['single', 'zone'])
    )
    target_ok = mode_ok | has_zone | has_box
    covered = set()  # bursts where the cache holds an entry of some single-box frame: missing frames wait for a retry
    for i, (p, b) in enumerate(zip(fr['path'], fr['burst'])):
        if target_ok[i] and key_of(p) in reg:
            covered.add(int(b))
    for i, (p, b) in enumerate(zip(fr['path'], fr['burst'])):
        k = key_of(p)
        if not target_ok[i] or k not in keys or k in reg or int(b) in covered:
            continue
        why = (
            f'burst registration failed ({failed[int(b)]})'
            if int(b) in failed
            else 'no reference candidate in the burst'
        )
        out[k] = dict(ok=0, why=why, gd_z=None, ref=0)
    return out


def _eval_resfilm(job, burst_entry):
    """Evaluates ResFiLM neural ranking on complete bursts that meet the high-noise gate.
    Deletes raw crop arrays immediately after inference to keep memory low."""
    frames_dict = burst_entry.get('frames', {})
    sigs = job.get('sigs', [])
    iso = job.get('iso', 100)
    max_ln = job.get('max_ln', -float('inf'))

    # Candidate frames in this burst that are registered and have raw crops
    reg_sigs = [
        s for s in sigs if s in frames_dict and frames_dict[s].get('ok') and frames_dict[s].get('rf_crops') is not None
    ]

    # Camera-independent noise gate check: burst max(Ln) >= GATE_LN0 (0.60)
    gate_ok = max_ln >= resfilm.GATE_LN0

    if gate_ok and resfilm.enabled() and len(reg_sigs) >= 2:
        try:
            reg_entries = [frames_dict[s] for s in reg_sigs]
            g1_crops = [e['rf_crops'][0] for e in reg_entries]
            g2_crops = [e['rf_crops'][1] for e in reg_entries]
            noise_params = [(e['a'], e['b']) for e in reg_entries]

            # Pool noise for Band Ladder scores
            ab_pool = bandladder.pool_noise([np[0] for np in noise_params], [np[1] for np in noise_params])
            has_bl = all(e.get('bl_e') and e.get('bl_m') is not None for e in reg_entries)

            if ab_pool is not None and has_bl:
                E = np.array([e['bl_e'] for e in reg_entries], float)
                mloc = np.array([e['bl_mloc'] for e in reg_entries], float)
                m = np.array([e['bl_m'] for e in reg_entries], float)
                bx, _ = bandladder.burst_scores(E, mloc, m, ab_pool[0], ab_pool[1])
                bl_scores = bx  # NaN readings take the burst median in resfilm.bl_zscore
            else:
                bl_scores = [0.0] * len(reg_sigs)

            ranker = resfilm.get_ranker()
            scores, ranks = ranker.rank_burst(g1_crops, g2_crops, noise_params, iso, bl_scores)

            bl_norm = resfilm.bl_zscore(bl_scores)
            delta_rf = scores - bl_norm

            for k, s in enumerate(reg_sigs):
                e = frames_dict[s]
                e['rf_score'] = float(scores[k])
                e['rf_delta'] = float(delta_rf[k])
                e['rf_rank'] = int(ranks[k])
        except Exception:
            for s in reg_sigs:
                e = frames_dict[s]
                e['rf_score'] = None
                e['rf_delta'] = None
                e['rf_rank'] = None
    else:
        for s in reg_sigs:
            e = frames_dict[s]
            e['rf_score'] = None
            e['rf_delta'] = None
            e['rf_rank'] = None

    # Always immediately delete raw crops from all frames to minimize RAM
    for e in frames_dict.values():
        e.pop('rf_crops', None)
    for e in job.get('done', {}).values():
        e.pop('rf_crops', None)
    plan = job.get('plan')
    if isinstance(plan, dict) and 'entry' in plan:
        plan['entry'].pop('rf_crops', None)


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
    burst_entry = cache.get(ss[ref])
    burst_entry['frames'].update(job['done'])
    _eval_resfilm(job, burst_entry)
    cache.dirty = True
    return True


def run_pass(pool, jobs, cache, window, cancelled=None):
    """generator over Burst Registration of the jobs of pass_jobs: yields each job when it is finished and stored in the
    cache, in the order they finish. pool: a process pool whose workers can import this module (the viewer's box pool; the
    workers' crxfast threads should be 1); window: tasks in flight (the worker count + 2). A burst takes one plan task
    (its reference and template), then one frame task per frame; frame tasks go first so bursts finish early. cancelled()
    true stops the pass (queued tasks are dropped, CancelledError is raised); finished bursts are already in the cache"""
    from concurrent.futures import FIRST_COMPLETED, CancelledError, wait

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


def register_anchored(pool, specs, progress=None):
    """Burst Registration of one burst for display only (Registered follow on the subject): the same plan and frame tasks as
    the scoring pass (plan_task, frame_task), on the specs the caller gives, whose rel_box is the anchor of each frame (the
    subject box centre, else the AF box centre), so that the reference crop is centred on the reference's subject. The
    result never enters the scoring cache. pool: the viewer's box pool; progress(done, total): called after each frame.
    Returns dict(ref (index into specs), entries (the entry_of dicts in spec order)) or dict(error=text)"""
    from concurrent.futures import as_completed

    plan = pool.submit(plan_task, specs, None).result()
    if plan is None:
        return dict(error='no frame with a box in the burst')
    if 'error' in plan:
        return dict(error=plan['error'])
    ents = [None] * len(specs)
    ents[plan['ref']] = plan['entry']
    futs = {pool.submit(frame_task, plan, sp): k for k, sp in enumerate(specs) if k != plan['ref']}
    done = 1
    if progress:
        progress(done, len(specs))
    for f in as_completed(futs):
        ents[futs[f]] = f.result()
        done += 1
        if progress:
            progress(done, len(specs))
    return dict(ref=plan['ref'], entries=ents)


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
    """True unless the environment variable MAGPIE_RGD is 0 or libsharp lacks the two exports (rgdlib; no numpy fallback):
    the term and its pass are off, the Fusion Score alone. why_off says which"""
    return os.environ.get('MAGPIE_RGD', '1') != '0' and rgdlib.available()


def why_off():
    """the reason enabled() is False, for the log and the status; '' when it is True"""
    if os.environ.get('MAGPIE_RGD', '1') == '0':
        return 'MAGPIE_RGD=0'
    return rgdlib.reason


def key_of(path):
    """the key of a frame in the reg dict: (full path of its folder, file name). The folder's base name alone collides
    across folders of the same name -> tuple"""
    p = os.path.abspath(path)
    return os.path.dirname(p), os.path.basename(p)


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
    table (columns path, burst, af_mode, mg_p, mg_rank), changed in place; reg: dict key_of(path) -> dict(ok, gd_z,
    ref, why) of the registered frames (a missing key means pending). A burst is complete when every single-box frame of
    it has an entry. Does nothing (no columns, no change) when MAGPIE_RGD is 0 or reg is empty. Returns fr"""
    if not enabled() or not reg or 'mg_p' not in fr:
        return fr
    n = len(fr)
    keys = [key_of(p) for p in fr['path']]
    has_zone = (fr['zone_box'] != '').to_numpy() if 'zone_box' in fr else np.zeros(len(fr), bool)
    has_box = (
        (fr['box_cx'].notna() & fr['box_cy'].notna()).to_numpy()
        if ('box_cx' in fr and 'box_cy' in fr)
        else np.zeros(len(fr), bool)
    )
    mode_ok = (
        (fr['af_mode'].isin(['single', 'zone'])).to_numpy()
        if hasattr(fr['af_mode'], 'isin')
        else np.isin(fr['af_mode'], ['single', 'zone'])
    )
    target_ok = mode_ok | has_zone | has_box
    ent = [reg.get(k) for k in keys]
    ok = np.array([bool(e and e.get('ok')) for e in ent])
    gd = np.array([float(e['gd_z']) if e and e.get('gd_z') is not None else np.nan for e in ent])
    pb, rb = fr['mg_p'].to_numpy(float), fr['mg_rank'].to_numpy(float)
    rel = np.zeros(n)
    bursts = fr['burst'].to_numpy()
    pending = np.array([e is None for e in ent]) & target_ok
    for b in np.unique(bursts):
        idx = np.flatnonzero(bursts == b)
        if pending[idx].any():
            continue  # incomplete burst: the Fusion Score alone
        rel[idx] = burst_term(gd[idx], ok[idx])
    bx, br = apply_bl(fr, ent, ok, pending) if bandladder.enabled() else (None, None)
    blt = np.zeros(n) if br is None else bandladder.burst_term(br)
    # Band Ladder's weight follows the frame's noise level (bandladder.weight_at: exactly 0.0 below the gate, so a frame
    # below it keeps the bits of Green Detail's shift alone); a row without a noise reading gets 0.0
    sn = fr['rb_noise_sigma'].to_numpy(float) if 'rb_noise_sigma' in fr else np.full(n, np.nan)
    blw = bandladder.weight_at([bandladder.noise_level(v) for v in sn])
    delta_rf = np.array([float(e['rf_delta']) if e and e.get('rf_delta') is not None else np.nan for e in ent])
    rfw = resfilm.weight_at([bandladder.noise_level(v) for v in sn]) if resfilm.enabled() else np.zeros(n)
    rft = np.zeros(n) if not resfilm.enabled() else resfilm.burst_term(delta_rf)
    rf_shift = rfw * rft
    shift = W_TERM * rel + blw * blt + rf_shift  # the logit all terms add
    mv = shift != 0
    p, r = pb.copy(), rb.copy()
    p[mv] = apply_term(pb[mv], shift[mv], 1.0)
    r[mv] = apply_term(rb[mv], shift[mv], 1.0)
    fr['mg_p_base'], fr['mg_rank_base'] = pb, rb
    fr['mg_p'], fr['mg_rank'] = p, r
    fr['gd_z'], fr['gd_rel'] = gd, rel
    fr['rgd_ok'] = ['' if e is None else int(bool(e.get('ok'))) for e in ent]
    fr['rgd_ref'] = [int(bool(e and e.get('ref'))) for e in ent]
    fr['rgd_why'] = ['' if e is None else e.get('why', '') for e in ent]
    if bx is not None:
        fr['bl_x'], fr['bl_rel'], fr['bl_term'] = bx, br, blt
    fr['rf_score'] = [float(e['rf_score']) if e and e.get('rf_score') is not None else np.nan for e in ent]
    fr['rf_delta'] = delta_rf
    fr['rf_term'] = rft
    fr['rf_w'] = rfw
    fr['rf_shift'] = rf_shift
    fr['rf_rank'] = [int(e['rf_rank']) if e and e.get('rf_rank') is not None else np.nan for e in ent]
    return fr


def apply_bl(fr, ent, ok, pending):
    """Band Ladder readings of the table fr (not changed). ent: the reg entry of each row or None; ok: registered flags;
    pending: single-box rows with no entry. Returns (bl_x, bl_rel) arrays (NaN where none). The
    noise line is pooled per burst over the rows of the burst (raw_a_used, raw_bg: bandladder.pool_noise); a burst that is
    incomplete, has fewer than bandladder.MIN_BURST frames with a reading or no noise line keeps NaN. Frames that are not
    registered or have no stored features are NaN"""
    n = len(fr)
    bx, br = np.full(n, np.nan), np.full(n, np.nan)
    if 'raw_a_used' in fr and 'raw_bg' in fr:
        a, b = fr['raw_a_used'].to_numpy(float), fr['raw_bg'].to_numpy(float)
        bursts = fr['burst'].to_numpy()
        for bid in np.unique(bursts):
            idx = np.flatnonzero(bursts == bid)
            if pending[idx].any():
                continue
            has = [i for i in idx if ok[i] and ent[i] and ent[i].get('bl_e') and ent[i].get('bl_m') is not None]
            b_pool = b[idx].copy()
            bad_b = ~np.isfinite(b_pool) | (b_pool <= 0)
            if bad_b.any():
                iso_arr = fr['iso'].to_numpy(float) if 'iso' in fr else np.full(n, 1600.0)
                for j, i_idx in enumerate(idx):
                    if bad_b[j]:
                        b_pool[j] = framenoise.fallback_read_variance(iso_arr[i_idx], a=a[i_idx])
            ab = bandladder.pool_noise(a[idx], b_pool)
            if (ab is None or not (math.isfinite(ab[1]) and ab[1] > 0)) and len(has) >= bandladder.MIN_BURST:
                iso_burst = (
                    float(np.nanmedian(fr['iso'].iloc[idx]))
                    if 'iso' in fr and np.isfinite(fr['iso'].iloc[idx]).any()
                    else 1600.0
                )
                a_med = (
                    float(np.nanmedian(a[idx]))
                    if np.isfinite(a[idx]).any()
                    else iso_burst * framenoise.DEFAULT_SLOPE_FACTOR
                )
                b_med = framenoise.fallback_read_variance(iso_burst, a=a_med)
                ab = (ab[0] if ab is not None else a_med, b_med)
            if ab is None or len(has) < bandladder.MIN_BURST:
                continue
            E = np.array([ent[i]['bl_e'] for i in has], float)
            mloc = np.array([ent[i]['bl_mloc'] for i in has], float)
            m = np.array([ent[i]['bl_m'] for i in has], float)
            bx[has], br[has] = bandladder.burst_scores(E, mloc, m, ab[0], ab[1])
    return bx, br


def describe(f):
    """what the Registered Green Detail step did to one scored frame, for the Library View headline and the Weights page. f:
    the frame's scored row as a dict (the columns apply() adds: rgd_ok, rgd_ref, rgd_why, gd_z, gd_rel; absent when the pass
    has not run for the folder; bl_x, bl_rel and bl_term, the Band Ladder columns, may be there too). -> dict(state, why, ref, gd_z,
    x_rel, shift, w, bl_x, bl_rel (None when none), bl_term, bl_w, bl_shift (Band Ladder's logit, bl_w x bl_term), bl_ln (the frame's noise level Ln, None without a reading); bl_w is bandladder.weight_at(Ln), 0.0 below the gate): state is 'registered' (x_rel and shift =
    W_TERM x x_rel, the logit added to mg_p and mg_rank; gd_z None when the frame has no reading), 'unregistered' (why says
    why not, shift 0; also a frame that is not single-box AF, which the pass never takes), 'pending' (the pass has not reached the frame or the folder) or 'off' (MAGPIE_RGD=0 or no
    library; why says which)"""

    def num(k):
        try:
            v = float(f.get(k))
        except (TypeError, ValueError):
            return None
        return v if math.isfinite(v) else None

    ln = bandladder.noise_level(f.get('rb_noise_sigma'))
    rf_rank_val = f.get('rf_rank')
    rf_rank_int = int(rf_rank_val) if rf_rank_val is not None and math.isfinite(float(rf_rank_val)) else None
    rfw = resfilm.weight_at(ln) if resfilm.enabled() else 0.0  # off (the default): no weight, no shift
    out = dict(
        state='pending',
        why='',
        ref=False,
        gd_z=None,
        x_rel=0.0,
        shift=0.0,
        w=W_TERM,
        bl_x=num('bl_x'),
        bl_rel=num('bl_rel'),
        bl_term=0.0,
        bl_w=bandladder.weight_at(ln),
        bl_ln=ln if math.isfinite(ln) else None,
        bl_shift=0.0,
        rf_score=num('rf_score'),
        rf_delta=num('rf_delta'),
        rf_term=0.0,
        rf_w=rfw,
        rf_shift=0.0,
        rf_rank=rf_rank_int,
    )
    if not enabled():
        return dict(out, state='off', why=why_off() or 'switched off (MAGPIE_RGD=0)')
    ok = f.get('rgd_ok')
    mode = f.get('af_mode')
    if 'rgd_ok' in f and mode is not None and mode not in ('single', 'zone') and not f.get('zone_box'):
        # pass_jobs takes single-box and zone frames: any other frame never gets an entry, so it is final here, not pending
        return dict(
            out, state='unregistered', why=f'not a single-box or zone AF frame (AF mode {mode}), so not registered'
        )
    if ok is None or ok == '' or (isinstance(ok, float) and math.isnan(ok)):
        return dict(out, why='the registration pass has not reached this frame yet')
    out['ref'] = bool(f.get('rgd_ref'))
    if not int(ok):
        return dict(out, state='unregistered', why=str(f.get('rgd_why') or 'not registered'))
    rel = num('gd_rel') or 0.0
    blt = num('bl_term') or 0.0
    rft = num('rf_term') or 0.0
    return dict(
        out,
        state='registered',
        gd_z=num('gd_z'),
        x_rel=rel,
        shift=W_TERM * rel,
        bl_term=blt,
        bl_shift=bandladder.weight_at(ln) * blt,
        rf_term=rft,
        rf_shift=rfw * rft,
    )


_trapezoid = getattr(np, 'trapezoid', None) or np.trapz  # numpy 2 renamed trapz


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


SELF_BLACK = 256  # DN, the black level of the self-test mosaic
SELF_GOLD = (
    32.7494828437861,
    26.2963316062085,
    15.840777096487795,
    8.069617742190216,
    4.14518151534621,
)  # disc 0..6 px
SELF_FLAT = -0.03262944381206124  # the flat field
# SELF_GOLD and SELF_FLAT are the numbers of the numpy oracle (notes/eagle/proto/2026-10-15-rgd-reference.py, the code that
# field/regdetail.py held until RGD_V rgd1) on the planes of the mosaic that _self_mosaic builds (numpy 2, seeds 11 and 7)


def _self_mosaic(G1, G2, level):
    """uint16 RGGB mosaic (G1 at (0, 1), G2 at (1, 0), the other samples at level) of two green planes, SELF_BLACK added,
    rounded -> 2-D uint16 array of twice the plane size"""
    n = G1.shape[0]
    m = np.full((2 * n, 2 * n), level + SELF_BLACK, float)
    m[0::2, 1::2] = G1 + SELF_BLACK
    m[1::2, 0::2] = G2 + SELF_BLACK
    return np.clip(np.rint(m), 0, 65535).astype(np.uint16)


def self_test(verbose=True):
    """parity check of the sharplib Green Detail export (sharp_raw_mosaic_green_detail) against fixed golden numbers of
    the numpy oracle, on a synthetic RGGB mosaic (no RAWs): gd_z falls with the blur disc (disc 0 / 1.5 / 3 / 4.5 / 6 px:
    SELF_GOLD) and reads about 0 on a flat noise field (SELF_FLAT); agreement to 1e-6 relative. A libsharp without the
    export raises AssertionError with the reason. Returns (gd_z per disc, flat gd_z)"""
    assert rgdlib.available(), f'sharplib lacks the Burst Registration exports: {rgdlib.reason}'
    ph = [[0, 1], [1, 2]]  # RGGB
    black = (SELF_BLACK,) * 4
    rng = np.random.default_rng(7)
    a, b, level = 2.0, 30.0, 800.0
    gds = []
    for D in (0.0, 1.5, 3.0, 4.5, 6.0):
        G1, G2, _ = _synth_planes(np.random.default_rng(11), 256, D, level, a, b)
        gds.append(rgdlib.green_detail(_self_mosaic(G1, G2, level), ph, (0, 0), black, a, b, 0.0, 8)['gd_z'])
        if verbose:
            print(f'  disc {D:3.1f} px: gd_z {gds[-1]:8.3f}')
    flat = [level + rng.standard_normal((256, 256)) * math.sqrt(a * level + b) for _ in range(2)]
    flat_gd = rgdlib.green_detail(_self_mosaic(flat[0], flat[1], level), ph, (0, 0), black, a, b, 0.0, 8)['gd_z']
    if verbose:
        print(f'  flat field, noise only: gd_z {flat_gd:+.4f}')
    assert all(abs(g - r) <= 1e-6 * abs(r) for g, r in zip(gds, SELF_GOLD)), (
        f'synthetic gd_z {gds} differs from {SELF_GOLD}'
    )
    assert abs(flat_gd - SELF_FLAT) <= 1e-6 * abs(SELF_FLAT), f'flat gd_z {flat_gd} differs from {SELF_FLAT}'
    return gds, flat_gd


if __name__ == '__main__':
    import tempfile

    self_test()
    with tempfile.TemporaryDirectory() as td:
        cache_self_test(td)
    print('regdetail cache self-test: OK')
    print('regdetail self-test: OK')
