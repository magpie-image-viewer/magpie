# SPDX-License-Identifier: GPL-3.0-or-later
"""Per-frame algorithm scores of a Pair Rating burst, on the region the user judges (Gap Pairs).

Pair Rating shows a registered 480 px crop of every frame of a burst (field/pairs.py: the burst's crop and each frame's
registration shift). score_burst reads each frame of the burst there with the runtime's own functions, no
reimplementation: track.measure on the pair crop as a user box (the Fusion Score's base logit, its inputs and the library box p; logit_crop adds
the burst terms of Green Detail and Band Ladder as regdetail.apply does, so it is the Fusion Score the viewer shows),
track.measure on the frame's AF box (the Fusion Score the viewer shows by default), regdetail.region_gd on the crop (Green
Detail and the Band Ladder octave features; the Band Ladder is burst-relative, bandladder.burst_scores). The Fusion logit of
a frame with no level (no edge tile) is the burst ranking's indicative one (track.measure's 'logit'), so a soft frame is
not left out. Gap Pairs (pairs.Manager) orders the pairs of a burst by the gap of bl_rel, the Band Ladder score, and records
the crop's Fusion logit beside it. bl_rel is burst-relative: bandladder.burst_scores over every registered frame of the burst
with a reading (not only the frames the user answers), against the median of those frames and their pooled noise line, as the
runtime's burst ranking does. The validator (analysis-scripts/pairval/validate.py) reads every column against the user's picks.

Store keeps the scores in <state>/pair_scores.json, keyed by the burst key, its crop and registration, and VERSION (the
versions of every algorithm read here), so a version bump or another crop recomputes them. Display and data only: nothing
here changes a level, a feature or a cache of the viewer"""

import hashlib
import json
import math
import os
import threading
import time

import numpy as np

SCORE_V = 'ps2'  # version of the layout of the stored scores: bump when a column is added, removed or read differently
CS = 480  # side of the pair crop, sensor px (field/pairs.py CS)
KEYS = (
    'logit_crop',
    'logit_base',
    'p_crop',
    'logit_af',
    'p_af',
    'fa_p',
    'fa_tile75',
    'es_n50',
    'lum_r2post',
    'lum_z2_log10',
    'x_E',
    'rb_sn',
    'gd_z',
    'bl_rel',
)  # the per-frame columns: the Fusion logit and p on the pair crop, on the AF box, then the Fusion
# inputs and the other algorithms' readings on the pair crop: fa_p (Detail Contrast, the library's box p), fa_tile75, es_n50
# (the RAW Box's edge steepness at its median tile, lib_es_n50 when the RAW Box has none), lum_r2post and lum_z2_log10 (RAW
# Detail), x_E (RAW Edge Width), rb_sn (RAW noise), gd_z (Green Detail), bl_rel (Band Ladder, burst-relative)


def version():
    """the string the stored scores are keyed by: every version constant of the algorithms read here -> str"""
    from field import merged, rawgate, regdetail, track

    return '|'.join(str(v) for v in (SCORE_V, track.VERSION, merged.MODEL_V, rawgate.GATE_V, regdetail.RGD_V))


def _num(v):
    """float or None (None, NaN and infinity are None) -> float or None"""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def frame_row(path):
    """(row, jpg, box, crop_origin) of one CR3: the frame's row for track.measure (the keys of track.ROW_KEYS, read from the
    maker notes as fastframe.analyse reads them), its full JPEG, its AF box (the single box, else the union of the in-focus
    boxes; None when it has none) in JPEG px, and (left, top) of the RAW crop area in sensor px (rawcrop.info), which turns the
    pair's sensor px into JPEG px"""
    from field import fastframe, frame, meta, optics, rawcrop, tjdec

    name = os.path.basename(path)
    e, head, jpg = fastframe._meta(path, name, False)
    W, H, _ = tjdec.header(jpg)
    fd, _src = meta.focus_mm(e)
    row = dict(
        file=name,
        dir=os.path.basename(os.path.dirname(os.path.abspath(path))),
        img_w=W,
        img_h=H,
        fd_mm=fd,
        fl=e.get('FocalLength'),
        fnum=e.get('FNumber'),
        sensor_diag=e.get('FocalPlaneDiagonal') or optics.sensor_diag_of(head, None, W, H),
        exp_s=e.get('ExposureTime'),
        iso=e.get('ISO'),
    )
    for k in meta.TEXT_TAGS[1:]:
        if k != 'AFPointsInFocus':
            row[k] = e.get(k)
    boxes = meta.af_boxes(e, W, H)
    mode, use, mbox = fastframe._use_box(boxes, frame._in_focus_points(e), W, H)
    box = use[0] if mode == 'single' else mbox
    inf = rawcrop.info(path)
    return row, jpg, tuple(box) if box is not None else None, tuple(inf['crop'][:2])


def _read(path, jpg, row, box, ro=None):
    """track.measure of one box, or None when the box fails (under 32 px, an error) -> dict or None"""
    from field import track

    if box is None:
        return None
    try:
        m = track.measure(path, jpg, row, box, ro)
    except Exception:
        return None
    return None if 'error' in m else m


def score_burst(paths, crop, reg, ok, noise=None, say=None):
    """the scores of every frame of a burst on its Pair Rating crop. paths: the CR3 files; crop: 'x,y,480', the reference
    frame's crop origin in sensor px (pairs.Burst.crop); reg: per frame (dy, dx) in half sensor px, the shift of the frame's
    crop against the reference's (pairs.Burst.reg), so frame k's crop starts at (x + 2 dx, y + 2 dy); ok: per frame, registered
    (an unregistered frame has no crop, all its columns are None); noise: per frame (a, b) noise line or None (then the
    frame's own, framenoise.measure_file, the burst's median where a frame has none, as pairs.prepare); say(text): progress. Returns dict(frames: a dict of KEYS per frame (None for a
    missing reading), af_box: per frame the AF box (JPEG px) or None, ms: wall time)"""
    from field import bandladder, framenoise, rawcrop, regdetail

    t0 = time.perf_counter()
    say = say or (lambda s: None)
    x0, y0, side = (int(v) for v in crop.split(','))
    n = len(paths)
    out = [dict.fromkeys(KEYS) for _ in range(n)]
    afb = [None] * n
    bl = [
        None
    ] * n  # per frame the Band Ladder tile octave features (E per tile, mloc, m per tile) and the frame's noise line
    if noise is None:  # as pairs.prepare: the frame's own line, the burst's median one where a frame has none
        say('noise lines')
        own = []
        for p in paths:
            try:
                r = framenoise.measure_file(p, rawcrop.info(p))
                own.append((float(r['a']), float(r['b_g'])) if r['status'] == 0 and math.isfinite(r['a']) else None)
            except Exception:
                own.append(None)
        got = [v for v in own if v]
        fill = (float(np.median([v[0] for v in got])), float(np.median([v[1] for v in got]))) if got else None
        noise = [v or fill for v in own]
    for k, p in enumerate(paths):
        say(f'scoring {k + 1}/{n}')
        try:
            row, jpg, af, (cl, ct) = frame_row(p)
        except Exception:
            continue
        afb[k] = None if af is None else [round(float(v), 1) for v in af]
        r = out[k]
        m = _read(p, jpg, row, af)
        if m is not None:
            r.update(logit_af=_num(m.get('logit')), p_af=_num(m.get('p')))
        if not ok[k]:
            continue
        dy, dx = reg[k]
        sx, sy = x0 + 2 * int(dx), y0 + 2 * int(dy)
        ro = {}
        m = _read(p, jpg, row, (sx - cl, sy - ct, sx - cl + side, sy - ct + side), ro)
        if m is not None:
            es = _num(ro.get('rb_es_n50'))
            r.update(
                logit_crop=_num(m.get('logit')),
                p_crop=_num(m.get('p')),
                fa_p=_num(m.get('lib_p')),
                fa_tile75=_num(m.get('fa_tile75')),
                es_n50=es if es is not None else _num(ro.get('lib_es_n50')),
                lum_r2post=_num(m.get('lum_r2post')),
                lum_z2_log10=_num(m.get('lum_z2_log10')),
                x_E=_num(m.get('x_E')),
                rb_sn=_num(m.get('rb_sn')),
            )
        try:  # Green Detail and the Band Ladder features on the same crop
            inf = rawcrop.info(p)
            ab = noise[k]
            if ab is None:
                continue
            g = regdetail.region_gd(p, inf, ab, sx, sy, side=side)
            if g:
                r['gd_z'] = _num(g.get('gd_z'))
                if g.get('bl'):
                    b = g['bl']
                    bl[k] = (np.asarray(b['E'], float), np.asarray(b['mloc'], float), np.asarray(b['m'], float), ab)
        except Exception:
            pass
    have = [k for k in range(n) if bl[k] is not None]
    if have:  # Band Ladder is burst-relative: the octave readings of the frames, the burst's pooled noise line
        ab = bandladder.pool_noise(
            np.array([bl[k][3][0] for k in have], float), np.array([bl[k][3][1] for k in have], float)
        )
        if ab is not None and len(have) >= bandladder.MIN_BURST:
            _x, rel = bandladder.burst_scores(
                np.array([bl[k][0] for k in have]),
                np.array([bl[k][1] for k in have]),
                np.array([bl[k][2] for k in have]),
                ab[0],
                ab[1],
            )
            for k, v in zip(have, rel):
                out[k]['bl_rel'] = _num(v)
    _fusion_terms(out, ok)
    return dict(frames=out, af_box=afb, ms=round(1e3 * (time.perf_counter() - t0)))


def _fusion_terms(out, ok):
    """the Fusion Score the viewer shows is its base logit plus the burst terms (regdetail.apply: Green Detail's
    W_TERM x x_rel and Band Ladder's gated weight x bl_term). measure() returns the base logit (logit_base); this adds the
    terms from the burst's own gd_z and bl_rel with the runtime's functions, into logit_crop (a frame with no base logit
    stays None). out: the per-frame dicts, changed in place; ok: registered flags"""
    from field import bandladder, regdetail

    nan = float('nan')
    gd = np.array([nan if r['gd_z'] is None else r['gd_z'] for r in out], float)
    bl = np.array([nan if r['bl_rel'] is None else r['bl_rel'] for r in out], float)
    sn = [nan if r['rb_sn'] is None else r['rb_sn'] for r in out]
    if not bandladder.enabled():
        bl[:] = nan
    shift = regdetail.W_TERM * regdetail.burst_term(gd, ok) + bandladder.weight_at(
        [bandladder.noise_level(v) for v in sn]
    ) * bandladder.burst_term(bl)
    for r, d in zip(out, shift):
        r['logit_base'] = r['logit_crop']
        if r['logit_crop'] is not None:
            r['logit_crop'] = _num(r['logit_crop'] + d)


def burst_stamp(key, crop, reg, ok):
    """the cache key of a burst's scores: the burst key, its crop, the registration of every frame and version() -> str"""
    h = hashlib.sha1(f'{key}|{crop}|{list(map(list, reg))}|{list(map(bool, ok))}|{version()}'.encode()).hexdigest()
    return h[:20]


class Store:
    """<state>/pair_scores.json: stamp (burst_stamp) -> the score_burst result of that burst, written whole after each
    burst (rename). The stamp holds the versions, so a stale entry is never read; an entry of another stamp of the same
    burst is dropped when the burst is stored again"""

    def __init__(self, state_dir):
        self.path = os.path.join(state_dir, 'pair_scores.json')
        self.lock = threading.Lock()
        self.d = {}
        try:
            with open(self.path, encoding='utf-8') as f:
                self.d = json.load(f)
        except (OSError, ValueError):
            pass

    def get(self, key, stamp):
        """the stored result of the burst under the stamp, or None"""
        with self.lock:
            e = self.d.get(stamp)
        return e if e and e.get('key') == key else None

    def put(self, key, stamp, res):
        """store the result of a burst (dict(frames, af_box, ms)), dropping the earlier stamps of the same burst"""
        with self.lock:
            self.d = {s: e for s, e in self.d.items() if e.get('key') != key}
            self.d[stamp] = dict(res, key=key)
            tmp = self.path + '.new'
            os.makedirs(os.path.dirname(self.path) or '.', exist_ok=True)
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(self.d, f)
            os.replace(tmp, self.path)
