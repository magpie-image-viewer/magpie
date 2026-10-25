# SPDX-License-Identifier: GPL-3.0-or-later
"""Per-frame algorithm scores of a Pair Rating burst, on the region the user judges (Gap Pairs).

Pair Rating shows a registered 480 px crop of every frame of a burst (field/pairs.py: the burst's crop and each frame's
registration shift). score_burst reads each frame of the burst there with the runtime's own functions, no
reimplementation: track.measure on the pair crop as a user box (the Fusion Score's inputs and the library box p), track.measure on the frame's AF
box (the Fusion Score of the box alone), regdetail.region_gd on the crop (Green Detail and the Burst Octaves octave features; the
Burst Octaves is burst-relative, bandladder.burst_scores). The merged12 Fusion Score depends on the burst (its burst-centred term), so
logit_crop is merged.burst_explain over the crops of the registered frames of the burst with their Green Detail and Burst Octaves
readings, the Fusion Score the viewer shows for a frame in its burst; logit_base is the same crop scored alone (a burst of one:
C = 0); logit_af is the AF box scored alone. A frame with no edge tile or high noise is still scored (merged12 caps its level, it
does not withhold it), so a soft frame is not left out. Gap Pairs (pairs.Manager) orders the pairs of a burst by the gap of bl_rel, the Burst Octaves score, and records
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

SCORE_V = 'ps12'  # version of the layout of the stored scores: bump when a column is added, removed or read differently (ps12: the crop carries the same inputs as an AF-box row: RAW Detail (lum_z2_log10, lum_r2post), RAW Edge Width (ew_s, ew_se, ew_state), raw_cut, fa_tiles, so the z_x_E fill and ramp and the no-edge path apply; ps11: the crop's box_mb, box_mb_dir and box_es_dirs reach the score, so the smear cap applies; ps10: merged25, no registration-gated Stage A (STAGE_A on every page), no graded smear penalty; ps9: merged14, tdm and tdf (the Detail SNR) and box_src added, fa_p, fa_tile75 and es_n50 are the box inputs the score read (the JPEG box's when sn_ref is below 1.70); ps8: merged13, s_crop (the absolute score S, 0 to 100), e_crop and uabs_crop added, level_crop from the fixed score bands, p_lvl_crop the chance of the Sharp level kept as a diagnostic; ps7: p_lvl_crop, the chance of the Sharp level, added; p_crop is the old P(D < 3 px); ps6: Empty Target, a crop with no detail or too noisy to tell is withheld from the burst: tg_state, tg_l, tg_u, logit_crop_nr the in-burst score with no frame withheld; ps5: sn_ref may come from the frame's own slope or, on a crop whose own slope is too short, the frame's or the burst's noise line; ps4: the sn_ref column, the Fusion Score's noise input since merged12n; ps3: merged12, logit_crop is the in-burst score)
CS = 480  # side of the pair crop, sensor px (field/pairs.py CS)
KEYS = (
    'logit_crop',
    'logit_base',
    'logit_crop_nr',
    'tg_state',
    'tg_l',
    'tg_u',
    'p_crop',
    'p_lvl_crop',
    's_crop',
    'e_crop',
    'uabs_crop',
    'level_crop',
    'logit_af',
    'p_af',
    'fa_p',
    'fa_tile75',
    'es_n50',
    'x_E',
    'rb_sn',
    'sn_ref',
    'tdm',
    'tdf',
    'box_src',
    'gd_z',
    'bl_rel',
)  # the per-frame columns: the Fusion logit and p on the pair crop, on the AF box, then the Fusion
# inputs and the other algorithms' readings on the pair crop: fa_p (Detail Contrast, the library's box p), fa_tile75, es_n50
# (the RAW Box's edge steepness at its median tile, lib_es_n50 when the RAW Box has none), x_E (RAW Edge Width), rb_sn (RAW noise of the crop, display), sn_ref (the Reference-Exposure Noise of the frame, the Fusion Score's noise input), tdm and tdf (the Detail SNR of the mid and fine bands, from the crop's Empty Target bands over the frame's noise line), box_src ('raw', or 'jpeg' when sn_ref is below 1.70 (merged14n): fa_p, fa_tile75 and es_n50 are then the embedded JPEG box's), gd_z (Green Detail) and bl_rel (Burst Octaves, burst-relative), burst advisories not in the score since merged14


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
    from field import bandladder, framenoise, rawcrop, rawgate, regdetail

    t0 = time.perf_counter()
    say = say or (lambda s: None)
    x0, y0, side = (int(v) for v in crop.split(','))
    n = len(paths)
    out = [dict.fromkeys(KEYS) for _ in range(n)]
    afb = [None] * n
    feats = [None] * n  # per frame the merged12 inputs measured on the crop (None: no reading there)
    bl = [
        None
    ] * n  # per frame the Burst Octaves tile octave features (E per tile, mloc, m per tile) and the frame's noise line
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
            sn_ref = _num(m.get('sn_ref'))
            if (
                sn_ref is None and noise[k] is not None
            ):  # the crop's own slope is too short: the frame's line (or the burst's)
                b_g = _num(ro.get('raw_bg'))
                sn_ref = _num(rawgate.sn_ref_of(noise[k][0], noise[k][1] if b_g is None else b_g, ro.get('raw_full')))
            tg, tl, tu = m.get('tg_state') or '', _num(m.get('tg_l')), _num(m.get('tg_u'))
            if (
                tl is None and noise[k] is not None
            ):  # no slope of the crop's own: Empty Target reads the frame's (or the burst's) line
                tg, tl, tu = rawgate.target_state(ro, noise[k][0])
                tl, tu = _num(tl), _num(tu)
            jpeg = m.get('box_src') == 'jpeg'  # merged14n: sn_ref below 1.70: the JPEG box's inputs
            es_in = _num(ro.get('lib_es_n50')) if jpeg else _num(m.get('es_n50'))
            nz = noise[k] if noise[k] is not None else (None, None)
            tdm, tdf = (
                _num(v) for v in rawgate.detail_snr_of(ro, nz[0], nz[1])
            )  # the frame's noise line, as the Pair Rating's scores read it
            feats[k] = dict(
                fa_p=_num(m.get('in_fa_p')),
                fa_tile75=_num(m.get('in_fa_tile75')),
                sn_ref=sn_ref,
                es_n50=es_in,
                x_E=_num(m.get('x_E')),
                tdm=tdm,
                tdf=tdf,
                box_src=m.get('box_src') or 'raw',
                airy=_num(m.get('airy')) or 0.0,
                box_mb=_num(ro.get('box_mb')),  # the crop's edge anisotropy: merged.motion_smear caps a smeared crop
                box_mb_dir=_num(ro.get('box_mb_dir')),
                box_es_dirs=ro.get('box_es_dirs'),
            )
            feats[k].update(
                rawgate.parity_inputs(ro)
            )  # ps12: RAW Detail and RAW Edge Width, as an AF-box row carries them
            r.update(
                logit_crop=_num(m.get('logit')),
                p_crop=_num(m.get('p_blur3')),
                p_lvl_crop=_num(m.get('p_lvl')),
                fa_p=feats[k]['fa_p'],
                fa_tile75=feats[k]['fa_tile75'],
                es_n50=es_in if jpeg else (es if es is not None else _num(ro.get('lib_es_n50'))),
                x_E=_num(m.get('x_E')),
                rb_sn=_num(m.get('rb_sn')),
                sn_ref=sn_ref,
                tdm=tdm,
                tdf=tdf,
                box_src=feats[k]['box_src'],
                tg_state=tg,
                tg_l=tl,
                tg_u=tu,
            )
        try:  # Green Detail and the Burst Octaves features on the same crop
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
    if have:  # Burst Octaves is burst-relative: the octave readings of the frames, the burst's pooled noise line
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
    _fusion_terms(out, ok, feats, reg=reg)
    return dict(frames=out, af_box=afb, feats=feats, ms=round(1e3 * (time.perf_counter() - t0)))


def _fusion_terms(out, ok, feats, reg=None):
    """the Fusion Score of the crops as the viewer scores a burst (merged.burst_explain): the burst's registered frames with a
    reading on the crop, each with its Green Detail (gd_z) and Burst Octaves (bl_rel) reading, one burst, so the burst-centred term and
    the level see the whole burst. logit_crop and p_crop are the in-burst score, logit_base the crop alone (merged.explain: C = 0). A
    frame with no reading on the crop stays None. out: the per-frame dicts, changed in place; ok: registered flags; feats: the
    per-frame merged inputs measured on the crop or None"""
    from field import bandladder, merged

    allk = [k for k in range(len(out)) if ok[k] and feats[k] is not None]
    if not allk:
        return

    def inputs(idx):
        f = []
        for k in idx:
            d = dict(feats[k], gd_z=out[k]['gd_z'])
            d['bl_rel'] = out[k]['bl_rel'] if bandladder.enabled() else None
            f.append(d)
        return f

    for k, e in zip(allk, merged.burst_explain(inputs(allk))):  # no frame withheld (the score before Empty Target)
        out[k]['logit_crop_nr'] = _num(e['logit'])
    idx = [
        k for k in allk if not out[k].get('tg_state')
    ]  # Empty Target: a withheld crop is no score and not in the burst
    for k in set(allk) - set(idx):
        out[k]['logit_crop'] = out[k]['logit_base'] = out[k]['p_crop'] = out[k]['p_lvl_crop'] = out[k][
            'level_crop'
        ] = out[k]['s_crop'] = out[k]['e_crop'] = out[k]['uabs_crop'] = None
    if not idx:
        return
    f = inputs(idx)
    for k, e, a in zip(idx, merged.burst_explain(f), (merged.explain(x) for x in f)):
        out[k]['logit_crop'], out[k]['p_crop'], out[k]['p_lvl_crop'] = (
            _num(e['logit']),
            _num(e['p_blur3']),
            _num(e['p_lvl']),
        )
        out[k]['s_crop'], out[k]['e_crop'], out[k]['uabs_crop'] = _num(e['score']), _num(e['e']), _num(e['u_abs'])
        out[k]['logit_base'] = _num(a['logit'])
        out[k]['level_crop'] = e['level']
        if (
            e.get('v3') and not e['v3']['rated']
        ):  # level v3 (MAGPIE_LEVEL): unrated, a pair with it is a tie (no column in KEYS: only set when on)
            out[k]['lv3_unrated'] = True
            out[k]['lv3_logit'] = _num(e['logit_own'])  # its burst-order logit (no-edge frames also have logit_crop)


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
