# SPDX-License-Identifier: GPL-3.0-or-later
"""Library View rows (GET /api/libview/rows): one row per algorithm of the frame the Library View explains, with its name,
its weight at the frame's noise, its contribution to the Fusion Score's logit, its state and the image area it evaluates
(display only: no version bump, nothing here feeds a score). Three families: the score terms (Box Edges, RAW Edge Width, Edge
Steepness, RAW Noise, Green Detail, Burst Octaves), the rules that
cap a level at likely (Noise Ceiling, No-Edge Rule: the frame is still scored and ranked) and the
display maps (Band Detail, Texture Map, Alias Map, Noise Map: the area and the Library View layer id only, no pixels).

Contract: the contributions of the term rows (RAW Noise included) plus the reply's bias are the reply's logit to rounding (the
burst-centred share of every term included), so the page can draw the sum; bias is the model's intercept. The reply's p (the chance of the Sharp level; p_blur3 is the old P(D < 3 px), the sigmoid of the logit) is the
scored row's mg_p when the caller passes the frame's burst explain dict (ex). The reply's blur dict (u_hat, px, airy, du, c, level,
capped) is the blur estimate behind the level: u_hat in log2 sensor px, px = 2^u_hat. Areas are rectangles {x, y, w, h} in the frame's embedded-JPEG pixels, unrotated: the frame of the AF
boxes (af_boxes) and of the Library View's region / box / img; sensor px = image px + (crop_left, crop_top) of the reply.

Everything here is pure (the caller in af_viewer.py gathers the frame's rows, the RAW features, the registration and the image
geometry), so field/ stays free of the server's state."""

import logging
import math

from field import bandladder, cppmodel, cutofflib, libview, merged, rawcrop, rawfeat, rawgate, regdetail

EDGE_ZONE_MARGIN = 16  # sensor px the RAW Edge Width zone lies inside the RAW window (rawedge.ZONE_MARGIN half px)
ZONE_PX = 2 * bandladder.ZONE_PL  # sensor px of the Burst Octaves zone side (288)
LAYER_OF = dict(
    tiles='tiles',
    edges='edges',
    points='points',
    grain='grain',
    band='band',
    tex='tex2',
    alias='alias',
)  # map row id -> Library View layer id
# Weak-edge warning of the No-Edge Rule row (display only, no score or cache change): an AF box whose tile steepness (fa_tile75)
# is at most this value. Human check against the user's grades (854 set, 833 rows): <= 0.16 flags 17.5 % of the rows and 97 % of those are
# soft; a threshold of 0.35 flagged 98.9 % of the rows; at ISO >= 6400 4.3 % of the rows are flagged and P(soft) among them is 1.00.
WEAK_EDGE_TILE = 0.16
BLUR_MIN_TILES = 3  # fewer rated tiles: the value is too noisy to name a level (the page's BLUR_MIN_TILES)
MAP_WHY = 'open the layer to compute'  # the why of a map row whose value the caches do not hold yet
# map row id -> (what the bar shows, value at the empty end, value at the full end): the scales of the Library View cards
# (hf_n 0 to 5, tx 0.2 to 0.65, grain sigma 8 to 1, the Alias Map's tile share
# 0 to 1), the good end of a card on the right
MAP_SCALE = dict(
    tiles=('Tile steepness es_c50', 0.15, 0.32),
    edges=('Outline steepness es_n50', 0.12, 0.30),
    points=('Blur sigma (px), log scale', 4.0, 0.6),
    grain=('grain sigma', 8.0, 1.0),
    band=('Band detail hf_n', 0.0, 5.0),
    tex=('Texture tx', 0.2, 0.65),
    alias=('share of tiles with a reading', 0.0, 1.0),
)
log = logging.getLogger(__name__)
# The reach of each score term row on the page's shared contribution bars: the 1st and 99th percentile of the row's contribution
# (logit) over the reference corpus (the 40 validation bursts as the viewer scores them, plus the frames of the pair sets), made by
# analysis-scripts/pairval/term_reach.py for the model REACH_V. REACH_MAX is the largest |bound| rounded up to 0.5: the page draws
# -REACH_MAX..+REACH_MAX on every row of every frame. A reach of another model is not sent (the page falls back to its own fixed
# scale with no reach line) and the mismatch is logged once.
REACH_V = 'merged14n'  # MODEL_V the REACH numbers were computed for
REACH = {
    'afbox': (-2.42, 2.38),
    'edgewidth': (-1.91, 2.01),
    'edgesteep': (-2.76, 1.54),
    'detailsnr': (-7.96, 6.39),
    'rawnoise': (-2.3, 0.23),
}  # row id -> (low, high); 2026-10-19, merged14, 1477 values per row: the 697 frames of the 40 validation bursts (viewer rows) and the 780 scored frames of the pair sets H, C, P (R not mounted: its frames are not in the pool); Green Detail and Burst Octaves are advisories with no bar
REACH_MAX = 8.0
_reach_warned = []
BLIND_WHY = 'hidden while scores are hidden'  # the why of a blind row that would show a value


def reach_of():
    """the reach of the term rows for the page's shared bars: ({row id: [low, high]}, REACH_MAX), or ({}, None) when REACH was
    computed for another merged.MODEL_V than the running one (a warning is logged once): the page then draws no reach line"""
    if REACH_V != merged.MODEL_V or not REACH:
        if not _reach_warned:
            _reach_warned.append(1)
            log.warning(
                'librows.REACH was computed for %s, the model is %s: no reach is sent, rerun analysis-scripts/pairval/term_reach.py',
                REACH_V,
                merged.MODEL_V,
            )
        return {}, None
    return {k: [v[0], v[1]] for k, v in REACH.items()}, REACH_MAX


def _num(v):
    """float of v, or None when missing / not finite"""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _rect(x0, y0, x1, y1, W=None, H=None):
    """the area dict of the corners (image px), clipped to the W x H image when it is known; None when empty"""
    x0, y0 = max(0, int(math.floor(x0))), max(0, int(math.floor(y0)))
    x1, y1 = int(math.ceil(x1)), int(math.ceil(y1))
    if W is not None:
        x1, y1 = min(int(W), x1), min(int(H), y1)
    if x1 <= x0 or y1 <= y0:
        return None
    return dict(kind='rect', x=x0, y=y0, w=x1 - x0, h=y1 - y0)


def regions(box, geom):
    """the evaluated areas of an AF box (x0, y0, x1, y1, image px) as dict(box, raw_box, shrink, window, edge, crop), each an area dict or
    None. geom: dict(img (W, H) or None, crop (left, top, W, H) or None, sensor (W, H) or None). box: the AF box as measured. raw_box:
    the RAW Box (rawgate.box_region: the box clipped to the image, measured on the Scoring Tone grey). shrink: the sensor window
    the Box Shrink decodes for that box (rawcrop.shrink_box, with the demosaic pad and the shrink margin). window: the RAW
    window (rawfeat.box_window: the box plus MARGIN, the pixels the RAW readings read). edge: the RAW Edge Width zone
    (the window less EDGE_ZONE_MARGIN px: about the box plus 16 px). crop: the Library View's crop of the AF box (libview.region:
    the box plus the library's margin, which every library layer of the box mode covers). Without geom['crop'] (a file that is not a CR3) only box and crop are given, on geom['img']"""
    img, crop, sensor = geom.get('img'), geom.get('crop'), geom.get('sensor')
    W, H = img if img else (None, None)
    out = dict(box=_rect(*box, W, H), raw_box=None, shrink=None, window=None, edge=None, crop=None)
    if img:
        out['crop'] = _rect(*libview.region(box, W, H), W, H)
    if not (crop and sensor and img):
        return out
    cl, ct, cw, ch = crop
    reg = rawgate.box_region(box, cw, ch)
    if reg is not None:
        Rd, ib, _ = reg
        out['raw_box'] = _rect(*ib, W, H)
        try:
            sx0, sy0, sx1, sy1 = rawcrop.shrink_box(Rd, (cl, ct), sensor)
            out['shrink'] = _rect(sx0 - cl, sy0 - ct, sx1 - cl, sy1 - ct, W, H)
        except Exception:  # noqa: BLE001 - a display area only: a failing geometry leaves it out
            out['shrink'] = None
    (wx0, wy0, wx1, wy1), _ = rawfeat.box_window(box, cl, ct, sensor[0], sensor[1])
    out['window'] = _rect(wx0 - cl, wy0 - ct, wx1 - cl, wy1 - ct, W, H)
    m = EDGE_ZONE_MARGIN
    out['edge'] = _rect(wx0 - cl + m, wy0 - ct + m, wx1 - cl - m, wy1 - ct - m, W, H)
    return out


def green_areas(reg, geom):
    """(Green Detail crop area, Burst Octaves zone area) of a frame's registration entry (reg: dict(x0, y0), the registered crop's
    sensor origin, or None). The crop is regdetail.CROP sensor px square (the decode adds regdetail.MARGIN px around it for the
    filters, cut after filtering); the zone is its middle ZONE_PX px. Both in image px, clipped; None without a registration"""
    crop, img = geom.get('crop'), geom.get('img')
    if not (reg and crop and img and _num(reg.get('x0')) is not None and _num(reg.get('y0')) is not None):
        return None, None
    ix, iy = reg['x0'] - crop[0], reg['y0'] - crop[1]
    c = regdetail.CROP
    k = (c - ZONE_PX) // 2
    return _rect(ix, iy, ix + c, iy + c, *img), _rect(ix + k, iy + k, ix + k + ZONE_PX, iy + k + ZONE_PX, *img)


def inputs(fr, row, rawf):
    """the merged model's inputs of a frame (rawgate.merged_inputs reads them as the scoring does) -> (features dict, raw_box bool,
    the merged row); the features carry fa_p, fa_tile75, sn_ref, es_n50, x_E, tdf, tdm (Detail SNR), airy, and the burst advisories gd_z (Green Detail) and bl_rel (Burst Octaves), not in the score.
    fr: the scored frame row (its mg_gd and bl_rel are the registration's), row: the stored analysis row, rawf: rawgate.stored() /
    libview.raw_for_view() or None (its RAW Box columns rb are read)"""
    r = {**fr, **row}
    if rawf and isinstance(rawf.get('rb'), dict):
        r.update(rawf['rb'])
    r['mg_gd'], r['bl_rel'] = fr.get('mg_gd'), fr.get('bl_rel')
    f, _, _ = rawgate.merged_inputs(r, rawf)
    return f, cppmodel.has_raw_box(r), r


def zone_inputs(zone):
    """the merged model's inputs of a Subject Fusion zone -> (features dict, raw_box bool), as inputs() gives them for an AF box.
    zone: the fa_sm_ columns of track.measure_zone (the overlay's per-frame fusion dict): fa_p, fa_tile75, sn_ref, x_E, es_n50 and
    airy of the zone's scoring box (no registration readings: the burst terms are not part of a zone). raw_box: the zone had a RAW
    Box and its frame a Frame Noise line (it has a sn_ref)"""
    f = dict(
        fa_p=_num(zone.get('fa_sm_fa_p')),
        fa_tile75=_num(zone.get('fa_sm_fa_tile75')),
        sn_ref=_num(zone.get('fa_sm_sn_ref')),
        x_E=_num(zone.get('fa_sm_x_E')),
        es_n50=_num(zone.get('fa_sm_es_n50')),
        airy=_num(zone.get('fa_sm_airy')) or 0.0,
        box_src=zone.get('fa_sm_box_src') or 'raw',
        jpeg_reject=zone.get('fa_sm_jpeg_reject') or '',
        tdm=_num(zone.get('fa_sm_tdm')),
        tdf=_num(zone.get('fa_sm_tdf')),
    )
    if isinstance(zone.get('fa_sm_row'), dict):
        f.update(
            rawgate.parity_inputs(zone['fa_sm_row'])
        )  # RAW Detail, RAW Edge Width and the smear readings of the zone's row
    return f, f['sn_ref'] is not None


def ex_term(ex, k):
    """the term dict named k of an explain() result, or None (the JPEG-only fallback has only fa_p and fa_tile75)"""
    return next((t for t in ex['terms'] if t['name'] == k), None)


def _w_why(k, ex, L):
    """one sentence on the effective weight of input k of an explain() dict ex at Ln L: the total linear weight (its own stage-B
    term plus its share of the burst-centred term), and the user's factor"""
    t = ex_term(ex, k)
    if ex['model'] == 'J5':
        return f'{k}: fixed weight {t["w"]:.3f} (the JPEG-only fallback has no noise slope and no user weights)'
    uf = t['w'] / t['w0'] if t['w0'] else 1.0
    return f"{k}: weight {t['w0']:.3f} at Ln {L:.2f} (own stage-B term plus its burst-centred share), user factor x{uf:.2f} = {t['w']:.3f}"


# the term rows of the main model that read the box: id, name, the inputs it holds, the area key (A(): raw_box / edge / box)
TERMS = (
    ('afbox', 'Box Edges', ('fa_p', 'fa_tile75'), 'raw_box'),
    ('edgewidth', 'RAW Edge Width', ('x_E',), 'edge'),
    ('edgesteep', 'Edge Steepness', ('les',), 'raw_box'),
    ('detailsnr', 'Detail SNR', ('tdf', 'tdm'), 'raw_box'),
)


def _off_row(rid, name, area, why):
    """a term row that is off (no model term, no reading), with its reason"""
    return dict(
        id=rid,
        name=name,
        group='term',
        weight=None,
        weight_why=why,
        contrib=None,
        value=None,
        value_txt='',
        z=None,
        state='off',
        why=why,
        area=area,
        layer=None,
    )


def _term_row(rid, name, keys, ex, L, area, blind, off_why=None, miss_off=None):
    """the row of a group of inputs of the explain() dict ex: weight = the sum of the inputs' effective weights, contrib = the sum
    of their contributions, z = contrib / weight (the weight-averaged z), value / value_txt the readings. off_why: the row is off
    (no model term: the frame is scored by J5, or has no inputs), with that reason. miss_off: with that text the row is off
    when every one of its inputs has no reading (a burst-centred input then adds 0)"""
    ts = [ex_term(ex, k) for k in keys] if ex is not None else []
    if off_why or ex is None or not ts or None in ts or (miss_off and all(t['missing'] for t in ts)):
        return _off_row(rid, name, area, off_why or miss_off)
    w = sum(t['w'] for t in ts)
    c = sum(t['term'] for t in ts)
    miss = [t['name'] for t in ts if t['missing']]
    clip = [t['name'] for t in ts if t['clip']]
    why = (
        'no reading for ' + ', '.join(miss) + ': the median stands in'
        if miss
        else ('z clipped at 6 for ' + ', '.join(clip) if clip else '')
    )
    txt = ' · '.join(f"{t['name']} {t['value']:.3g}" if t['value'] is not None else f"{t['name']} –" for t in ts)
    return dict(
        id=rid,
        name=name,
        group='term',
        weight=w,
        weight_why='; '.join(_w_why(k, ex, L) for k in keys),
        contrib=c,
        value=ts[0]['value'],
        value_txt=txt,
        z=c / w if w else None,
        state='ok',
        why=why,
        area=area,
        layer=None,
        parts=[dict(name=t['name'], value=t['value'], w=t['w'], z=t['z'], contrib=t['term']) for t in ts],
    )


def _adv_why(why, g, *keys):
    """the reason a burst advisory row is off: why when given, else a missing reading of g (the registration readings)"""
    if why:
        return why
    if any(g.get(k) is None for k in keys):
        return 'no reading for this frame'
    return None


def _advisory_row(rid, name, area, off_why, g, keys):
    """a burst advisory row (Green Detail, Burst Octaves): the frame's registration reading against its burst, shown for the
    owner but not in the score (no weight, no contribution; group 'advisory'). keys: the readings of g it shows, the first the value"""
    row = dict(
        id=rid,
        name=name,
        group='advisory',
        weight=None,
        weight_why='burst-relative advisory, not in the score',
        contrib=None,
        value=None,
        value_txt='',
        z=None,
        state='off',
        why=off_why or '',
        area=area,
        layer=None,
    )
    if off_why:
        return row
    row['state'] = 'ok'
    row['why'] = 'burst-relative reading against burst median (not in the score)'
    row['value'] = g[keys[0]]
    row['value_txt'] = ' · '.join(f'{k} {g[k]:+.3f}' for k in keys if g.get(k) is not None)
    row['z'] = g.get('gd_z') if rid == 'greendetail' else None
    return row


def cutoff_row(text, win, why=None, iso=None, gate=None):
    """the Spectral Cutoff advisory row (cutofflib: the highest frequency the two green planes still share signal at; shown for the
    owner, not in the score). text: the stored raw_cx of the ACTIVE target's reading (the AF box's analysis row, or the Subject
    zone's fa_sm_row); win: the RAW window area (regions()['window']) the centred square lies in, or None; why: the reason the
    row is off when the caller knows one (no subject); iso, gate: the frame's ISO and raw_gate, for the reason of a missing
    reading. The value is cut_i in cycles per sensor px (Nyquist 0.5); value_txt is short ('0.094 c/px · 19 %', the share of
    Nyquist); `sub` is the line under the name (the mask flag 'mask bbox, not masked': a Subject target is cut from the mask's
    bounding box, the mask itself is not applied in the display); the hover (why) names the other flags: 'range limit' (the run
    reached 0.25: a lower bound) and 'floor' (no shared signal in the first bins: half the second bin)"""
    row = dict(
        id='cutoff',
        name='Spectral Cutoff',
        group='advisory',
        weight=None,
        weight_why='advisory reading, not in the score',
        contrib=None,
        value=None,
        value_txt='',
        z=None,
        state='off',
        why=why or '',
        area=None,
        layer=None,
        sub='advisory reading, not in the score',
    )
    if why:
        return row
    cx = cutofflib.unpack(text)
    if cx is None:
        if not cutofflib.available():
            row['why'] = f'no reading: the library has no sharp_raw_cutoff ({cutofflib.reason})'
        elif gate not in (None, 'on'):
            row['why'] = f'no reading: this frame has no RAW step (raw_gate {gate})'
        elif win and cutofflib.square(win['h'], win['w'], iso) is None:
            row['why'] = (
                f"no reading: the target window is {win['w']} x {win['h']} px, under the minimum side of "
                f'{cutofflib.min_side(iso)} px at this ISO'
            )
        else:
            row['why'] = (
                'no reading stored for this frame (analysed before the Spectral Cutoff, or its RAW step failed): re-analyse the folder'
            )
        return row
    cut, st = cutofflib.cut_of(cx['S'], cx['V'])
    flag = {
        'pinned': ' Range limit: the shared signal reaches 0.250, so this is a lower bound.',
        'floor': ' Floor: no shared signal in the first bins.',
    }.get(st, '')
    row.update(
        state='ok',
        value=cut,
        value_txt=f'{cut:.3f} c/px · {200 * cut:.0f} %',
        why=f"cut_i {cut:.4f} cycles per sensor px, {200 * cut:.0f} % of Nyquist (0.5), read on the centred {cx['side']} px square of the target window.{flag}",
    )
    if cx['masked']:
        row['sub'] += ' · mask bbox, not masked'
    if win:
        side = min(cx['side'], win['w'], win['h'])
        row['area'] = dict(
            kind='rect', x=win['x'] + (win['w'] - side) // 2, y=win['y'] + (win['h'] - side) // 2, w=side, h=side
        )
    return row


def map_value(rid, v):
    """(value, value_txt, bar) of a display-map row from the number its Library View card shows (band: hf_n, tex: tx, alias: the
    share of tiles drawn, grain: the grain sigma, tiles: es_c50, edges: es_n50,
    points: ob_med), or (None, '', None) when v is missing. bar is the position on the card's own scale, 0..1, the good end at 1"""
    v = _num(v)
    if v is None:
        return None, '', None
    _, lo, hi = MAP_SCALE[rid]
    if rid == 'points':
        t = (math.log(max(v, 1e-3)) - math.log(lo)) / (math.log(hi) - math.log(lo))
    else:
        t = (v - lo) / (hi - lo)
    txt = (
        f'{100 * v:.0f} %'
        if rid == 'alias'
        else f'σ {v:.2f}'
        if rid == 'grain'
        else f'{v:.2f} px'
        if rid == 'points'
        else f'{v:.3f}'
        if rid in ('tiles', 'edges')
        else f'{v:.2f}'
    )
    return v, txt, min(1.0, max(0.0, t))


def _blind(row):
    """a row with the readings that hint at the level removed (names, ids and areas stay)"""
    for k in ('weight', 'contrib', 'value', 'z'):
        row[k] = None
    row['value_txt'] = ''
    if 'bar' in row:
        row['bar'] = None
    row['weight_why'] = None
    if row['group'] in (
        'term',
        'rule',
        'advisory',
    ):  # the state, the reason and the badge would show which rows fired, scored or are off
        row['state'] = None
        row['why'] = ''
        row['badge'] = None
    if 'parts' in row:
        row['parts'] = [dict(name=p['name']) for p in row['parts']]
    return row


def status_of(fr, bm=True):
    """the footer of the page's Library numbers block on the server: dict(detector, motion, model), each dict(short, detail).
    detector: the Subject Detector's finding on the frame; motion: the Blur Meter's reading (the box's, blur_* columns; bm False:
    the page switched the Motion measurements off: the always-on smear detector's verdict from mg_cap); model: the headline method and its input. Text follows libSect in viewer/index.html"""
    cov = _num(fr.get('fa_s_cov'))
    if fr.get('subj_box'):
        det = dict(
            short=f"found {_num(fr.get('fa_s_conf')) or 0:.2f}",
            detail=(
                f"found {_num(fr.get('fa_s_conf')) or 0:.2f} · outline edge fit σ25 {_num(fr.get('fa_s_bf25')) or math.nan:.2f} px "
                f"({int(_num(fr.get('fa_s_bfn')) or 0)} pts) · boundary σ {_num(fr.get('fa_s_bb')) or math.nan:.2f} px · interior σ25 "
                f"{_num(fr.get('fa_s_ob25')) or math.nan:.2f} px"
                + (f' · {100 * cov:.0f} % of box on subject' if cov is not None else '')
            ),
        )
    elif _num(fr.get('fa_s_conf')) == 0:
        det = dict(short='none found', detail='no subject found near the box')
    else:
        det = dict(short='not run', detail='detector not run')
    px = _num(fr.get('blur_px'))
    if not bm:
        # the always-on smear detector (merged.motion_smear, in the Fusion Score's cap) still has a verdict: show it, labelled
        if _num(fr.get('mg_p')) is None:
            mo = dict(short='–', detail='Blur Meter off (Settings, Experimental); smear detector: frame not rated')
        elif fr.get('mg_cap') == merged.MOTION_WHY:
            mo = dict(
                short='smear',
                detail='smear detector: motion smear detected, level capped at most likely (Blur Meter off in Settings, Experimental)',
            )
        else:
            mo = dict(
                short='none',
                detail='smear detector: no motion smear detected (Blur Meter off in Settings, Experimental)',
            )
    elif px is None or not fr.get('blur_lvl'):
        mo = dict(short='–', detail='no Blur Meter reading')
    else:
        tiles = int(_num(fr.get('blur_tiles')) or 0)
        meas, mx = _num(fr.get('blur_meas')), _num(fr.get('blur_max'))
        capped = meas is not None and meas > px
        sat = not capped and mx is not None and px >= mx
        exp = _num(fr.get('exp_s'))
        lvl = 'unsure' if tiles < BLUR_MIN_TILES else str(fr.get('blur_lvl'))
        mo = dict(
            short=lvl,
            detail=(
                f"{lvl} · {'≥ ' if sat else '≤ ' if capped else ''}{px:.0f} px"
                + (
                    f" (limited by the 1/{round(1 / exp)} s exposure; measured {meas:.0f} px)"
                    if capped and exp and exp > 0
                    else ''
                )
                + f" along {_num(fr.get('blur_dir')) or 0:.0f}° (0° = horizontal) · smooth length {_num(fr.get('blur_la')) or math.nan:.0f} px "
                f"along, {_num(fr.get('blur_lc')) or math.nan:.0f} px across · {tiles} tile{'' if tiles == 1 else 's'}"
                + (' (box and its surroundings)' if fr.get('blur_region') == 'ring' else '')
            ),
        )
    if _num(fr.get('mg_p')) is not None:
        raw = fr.get('mg_model') == 'main'
        word = 'JPEG box' if fr.get('mg_box_src') == 'jpeg' else 'RAW'
        if word == 'RAW' and fr.get('mg_jpeg_reject'):
            word = f"RAW (JPEG box unusable: {fr['mg_jpeg_reject']})"
        mod = dict(
            short='Fusion Score · ' + (word if raw else 'J5'),
            detail='Fusion Score · '
            + (word if raw else 'JPEG only (no RAW reading)')
            + (f" ({fr['mg_why']})" if fr.get('mg_why') else ''),
        )
    else:
        mod = dict(
            short='Detail Contrast',
            detail='Detail Contrast' + (f" (Fusion Score: {fr['mg_why']})" if fr.get('mg_why') else ''),
        )
    return dict(detector=det, motion=mo, model=mod)


def build(
    fr,
    row,
    rawf,
    why_raw,
    uw,
    geom,
    reg,
    bm=True,
    blind=False,
    box=None,
    scored=True,
    scored_why=None,
    maps=None,
    burst=None,
    zone=None,
    burst_why=None,
    maps_why=None,
    map_box=None,
    ex=None,
    cutoff=None,
):
    """the reply of GET /api/libview/rows for one frame (the module docstring has the contract). fr: the scored frame row; row:
    the stored analysis row; rawf, why_raw: the RAW features and why not (libview.raw_for_view); uw: the active user fusion weights
    (merged.WSet) or None; geom: dict(img, crop, sensor) of regions(); reg: the frame's regdetail registration entry (x0, y0 in
    sensor px) or None; bm: Motion measurements on; blind: hide values; box: the box the areas and the Library View crop are
    taken from (image px; default the AF box of the row, None when the frame has none; an empty tuple: no areas, as a Subject
     frame with no subject must not fall back to the AF box); scored False (a selected subject has its
    own score): the score rows are off with scored_why. burst: dict(n, reg, pending) of the frame's burst (frames, registered frames
    with a Green Detail reading, single-box frames the registration has not reached) or None: the burst terms are then taken as
    applied for a registered frame, else off when the burst is a single frame, incomplete or below regdetail.MIN_REG. maps: the numbers of the display-map rows the caller took from its caches
    (dict of band, tex, alias, grain; a missing or None entry leaves that row empty with MAP_WHY; see map_value). zone: the
    fa_sm_ columns of a Subject Fusion zone (track.measure_zone) or None: the score rows then read the zone's inputs (zone_inputs)
    as those of a single AF box, and box is the zone. burst_why: the burst terms are off with that reason (they read the AF box's
    registration). maps_why: the display-map rows are off with that reason (their numbers read the AF box); map_box: the box their
    areas are taken from (default box: a map row's layer is the one the page shows). ex: the frame's merged.burst_explain dict from its
    burst's scoring (the viewer keeps them, st['mgx']), the rows then show the in-burst terms; None: the frame is explained alone
    (merged.explain: a burst of one, C = 0). -> dict as the endpoint returns it (model, p, level, logit, bias, noise, blur, status,
    rows, img, crop_left, crop_top)"""
    no_area = (
        box is not None and len(box) == 0
    )  # a Subject frame with no subject: no areas at all, the burst terms' crops included
    if box is None:
        try:
            box = libview.af_box(row)
        except libview.Unavailable:
            box = None
    reg_areas = regions(box, geom) if box else {}
    map_areas = regions(map_box, geom) if map_box else reg_areas

    def A(k):
        """the area named k of this frame, or None"""
        return reg_areas.get(k)

    feats, raw_box = zone_inputs(zone) if zone is not None else inputs(fr, row, rawf)[:2]
    single = fr.get('af_mode') == 'single'
    scoring = single or zone is not None
    noedge = scoring and merged.no_edge(feats)
    over = merged.over_noise(feats)
    g = regdetail.describe(fr)
    off_why = None
    if not scored:
        off_why = scored_why
    elif not scoring:
        off_why = 'the Fusion Score reads the AF box of single-box frames, or the Subject Fusion zone'
    elif zone is None and fr.get('tg_state') and fr.get('mg_why'):
        off_why = fr['mg_why']  # Empty Target: the target has no detail (or is too noisy to tell), the frame is unrated
    elif _num(feats.get('fa_p')) is None and _num(feats.get('fa_tile75')) is None and _num(feats.get('es_n50')) is None:
        off_why = 'no AF box reading'
    if off_why is not None:
        ex = None
    elif ex is None:
        ex = merged.explain(feats, uw)
    L = ex['noise']['ln'] if ex and ex['noise'] else None
    j5 = bool(ex and ex['model'] == 'J5')
    j5_why = 'the frame is scored by the JPEG-only fallback: ' + (why_raw or 'no RAW reading')
    terms = []
    # the score terms
    for rid, name, keys, ak in TERMS:
        area = A(ak) or A('box')
        if j5 and rid != 'afbox':
            terms.append(_off_row(rid, name, area, j5_why))
        else:
            terms.append(_term_row(rid, name, keys, ex, L, area, blind, off_why))
        if rid == 'afbox' and A('shrink') and raw_box:
            terms[-1]['area_shrink'] = A('shrink')  # the sensor window the Box Shrink decodes for the box
    # RAW noise: the noise weight x Ln of the reference-exposure noise sn_ref, part of the logit's bias
    nz = ex['noise'] if ex else None
    nrow = dict(id='rawnoise', name='RAW Noise', group='term', area=A('raw_box') or A('box'), layer=None)
    if nz:
        nrow.update(
            weight=nz['w'],
            weight_why=f"reference-exposure noise weight {nz['w0']:.3f} per Ln x user prior {nz['w'] / nz['w0']:.2f} = {nz['w']:.3f} on Ln {nz['ln']:.2f}",
            contrib=nz['term'],
            value=nz['value'],
            value_txt=f"σ {nz['value']:.2f}" if nz['value'] is not None else '',
            z=nz['ln'],
            state='ok',
            why=f"Ln clipped ({nz['clipped']})" if nz['clipped'] else '',
        )
    else:
        nrow.update(
            weight=None,
            weight_why=None,
            contrib=None,
            value=_num(feats.get('sn_ref')),
            value_txt='',
            z=None,
            state='off',
            why=off_why or 'the frame is scored by the JPEG-only fallback: it has no noise term',
        )
    terms.append(nrow)
    # sorted by the size of the weight at the frame's noise, the off rows (no weight) last
    if not blind:  # blind keeps the fixed order: the weight order would show which rows are off
        terms.sort(key=lambda r: (r['weight'] is None, -abs(r['weight'] or 0.0)))

    # the burst terms (Green Detail, Burst Octaves): the frame's registration readings against its burst, centred in the score
    ga, ba = (None, None) if burst_why or no_area else green_areas(reg, geom)
    no_score = ex is None or (zone is None and _num(fr.get('mg_p')) is None and _num(fr.get('mg_rank')) is None)
    base_why = None
    if burst_why:
        base_why = burst_why
    elif not scored:
        base_why = scored_why
    elif j5:
        base_why = j5_why
    elif no_score:
        base_why = 'no Fusion Score' + (f": {fr['mg_why']}" if fr.get('mg_why') else '') + ', so no burst term is added'
    elif g['state'] != 'registered':
        base_why = g['why'] or 'no registration'
    elif burst and burst.get('pending'):
        base_why = 'the burst is incomplete: the registration has not reached every frame of it, so no burst term yet'
    gd_why = base_why
    if base_why is None and burst and burst.get('reg', 0) < regdetail.MIN_REG:
        gd_why = (
            'a single frame, no burst: there is nothing to compare with'
            if burst.get('n', 0) <= 1
            else f"the burst has {burst.get('reg', 0)} registered frame(s) with a reading, fewer than {regdetail.MIN_REG}: no burst term"
        )
    # the burst advisories: shown with their readings, not in the score (the owner's decision, merged14)
    advs = []
    advs.append(
        _advisory_row('greendetail', 'Green Detail', ga, _adv_why(gd_why, g, 'gd_z', 'x_rel'), g, ('x_rel', 'gd_z'))
    )
    adv = _advisory_row(
        'bandladder', 'Burst Octaves', ba, _adv_why(base_why, g, 'bl_rel', 'bl_rel'), g, ('bl_rel', 'bl_term')
    )
    if ga:
        adv['area_crop'] = ga
    advs.append(adv)
    if cutoff is None:  # an AF box: its own analysis row
        cutoff = (row.get('raw_cx') or fr.get('raw_cx'), None)
    advs.append(
        cutoff_row(cutoff[0], A('window'), cutoff[1], _num(row.get('iso')) or _num(fr.get('iso')), row.get('raw_gate'))
    )
    # RAW Detail: Fourier cross-spectrum of the green Bayer planes ((G1 + G2) x conj(R + B))
    z2 = _num(fr.get('lum_z2_log10') or row.get('lum_z2_log10') or feats.get('lum_z2_log10'))
    r2 = _num(fr.get('lum_r2post') or row.get('lum_r2post') or feats.get('lum_r2post'))
    if z2 is None and rawf:
        z2 = _num(rawf.get('lum_z2_log10'))
        r2 = _num(rawf.get('lum_r2post'))
    if z2 is not None or r2 is not None:
        txt = []
        if z2 is not None:
            txt.append(f'z2 {z2:.2f}')
        if r2 is not None:
            txt.append(f'r2 {r2:+.2f}')
        advs.append(
            dict(
                id='rawdetail',
                name='RAW Detail',
                group='advisory',
                weight=None,
                weight_why='Fourier cross-spectrum (G1+G2) x conj(R+B); subpixel detail without spatial smoothing',
                contrib=None,
                value=z2,
                value_txt=' · '.join(txt),
                z=z2,
                state='ok',
                why='subpixel organic texture detection; active fallback when edges are absent',
                area=A('window') or A('box'),
                layer=None,
            )
        )
    else:
        advs.append(
            dict(
                id='rawdetail',
                name='RAW Detail',
                group='advisory',
                weight=None,
                weight_why='Fourier cross-spectrum (G1+G2) x conj(R+B); subpixel detail without spatial smoothing',
                contrib=None,
                value=None,
                value_txt='',
                z=None,
                state='off',
                why='no RAW Detail reading',
                area=A('window') or A('box'),
                layer=None,
            )
        )

    # Individual re-added algorithm rows: lum_z2 and lum_r2
    if z2 is not None:
        advs.append(
            dict(
                id='lum_z2',
                name='Fourier Cross-Z (z2)',
                group='advisory',
                weight=None,
                weight_why='Fourier cross-spectrum z-score of Bayer green planes',
                contrib=None,
                value=z2,
                value_txt=f'{z2:.2f}',
                z=z2,
                state='ok',
                why='subpixel organic texture detection; active signal on fine eyelashes and hair',
                area=A('window') or A('box'),
                layer=None,
            )
        )
    else:
        advs.append(
            dict(
                id='lum_z2',
                name='Fourier Cross-Z (z2)',
                group='advisory',
                weight=None,
                weight_why='Fourier cross-spectrum z-score of Bayer green planes',
                contrib=None,
                value=None,
                value_txt='',
                z=None,
                state='off',
                why='no lum_z2 reading',
                area=A('window') or A('box'),
                layer=None,
            )
        )

    if r2 is not None:
        advs.append(
            dict(
                id='lum_r2',
                name='Fourier Ratio (r2)',
                group='advisory',
                weight=None,
                weight_why='Fourier cross-spectrum energy ratio (G1+G2) x conj(R+B)',
                contrib=None,
                value=r2,
                value_txt=f'{r2:+.2f}',
                z=r2,
                state='ok',
                why='Fourier correlation coefficient between green planes and red/blue channels',
                area=A('window') or A('box'),
                layer=None,
            )
        )
    else:
        advs.append(
            dict(
                id='lum_r2',
                name='Fourier Ratio (r2)',
                group='advisory',
                weight=None,
                weight_why='Fourier cross-spectrum energy ratio (G1+G2) x conj(R+B)',
                contrib=None,
                value=None,
                value_txt='',
                z=None,
                state='off',
                why='no lum_r2 reading',
                area=A('window') or A('box'),
                layer=None,
            )
        )

    is_raw = bool(geom.get('crop') or (fr.get('file') and fr['file'].lower().endswith('.cr3')))
    map_rows = []
    for rid, name in (
        ('tiles', 'Tile Map'),
        ('edges', 'Edge Map'),
        ('points', 'Blur Points'),
        ('grain', 'Noise Map'),
        ('band', 'Band Detail'),
        ('tex', 'Texture Map'),
        ('alias', 'Alias Map'),
    ):
        mv, mtxt, mbar = map_value(rid, None if maps_why else (maps or {}).get(rid))
        raw_only = rid == 'alias'
        state = 'off' if (raw_only and not is_raw) else ('ok' if (box or zone is not None) and not maps_why else 'off')
        why = (
            'CR3 RAW only'
            if (raw_only and not is_raw)
            else maps_why
            if maps_why
            else ('' if mv is not None else MAP_WHY)
            if (box or zone is not None)
            else 'the frame has no AF box'
        )
        map_rows.append(
            dict(
                id=rid,
                name=name,
                group='map',
                weight=None,
                weight_why=None,
                contrib=None,
                value=mv,
                value_txt=mtxt,
                bar=mbar,
                scale=f'bar: {MAP_SCALE[rid][0]}, {MAP_SCALE[rid][1]:g} to {MAP_SCALE[rid][2]:g}',
                z=None,
                state=state,
                why=why,
                layer=LAYER_OF[rid],
                area=map_areas.get('crop'),
            )
        )

    sn = _num(feats.get('sn_ref'))
    ceil = merged.noise_max()
    noceil_state = 'warn' if over else 'pass' if scoring else 'off'
    rule_rows = [
        dict(
            id='noceil',
            name='Noise Ceiling',
            group='rule',
            weight=None,
            weight_why=None,
            contrib=None,
            value=sn,
            value_txt=f'σ {sn:.2f} of {ceil:.2f}' if sn is not None else '',
            z=None,
            state=noceil_state,
            why=merged.OVERNOISE_WHY if over else 'noise within the fitted range',
            badge=('above ceiling: capped at likely' if over else 'within range') if scoring else None,
            area=None,
            layer=None,
        )
    ]
    tile = _num(feats.get('fa_tile75'))
    weak = tile is not None and tile <= WEAK_EDGE_TILE
    rule_rows.append(
        dict(
            id='noedge',
            name='No-Edge Rule',
            group='rule',
            weight=None,
            weight_why=None,
            contrib=None,
            value=tile,
            value_txt=f'edge steepness {tile:.3f}' if tile is not None else 'no edge tile',
            z=None,
            state='warn' if (noedge or weak) else 'pass' if scoring else 'off',
            why=merged.NOEDGE_WHY
            if noedge
            else (f'weak edge tile steepness {tile:.3f}' if weak else 'a measurable edge tile')
            if scoring
            else 'the Fusion Score reads the AF box of single-box frames, or the Subject Fusion zone',
            badge=('no edge: capped at likely' if noedge else 'weak edge' if weak else 'edges ok') if scoring else None,
            area=None,
            layer=None,
        )
    )
    rows = terms + advs + map_rows + rule_rows
    if blind:
        rows = [_blind(r) for r in rows]
    reach, reach_max = reach_of()  # derived from the scores: hidden in blind mode, the scale alone stays
    if not blind:
        for r in rows:
            if r['group'] == 'term' and r['id'] in reach:
                r['reach'] = reach[r['id']]
    p = lg = bias = blur = None
    if ex:
        p, lg, bias = ex['p'], ex['logit'], ex['intercept']
        if ex['model'] == 'main':
            blur = dict(
                uhat=ex['uhat'],
                px=ex['px'],
                airy=ex['airy'],
                du=ex['du'],
                c=ex['c'],
                level=ex['level'],
                capped=ex['capped'],
            )
    out = dict(
        model=merged.MODEL_V,
        p=p,
        p_blur3=ex['p_blur3'] if ex else None,
        level=fr.get('level'),
        logit=lg,
        bias=bias,
        noise=dict(ln=L, sn_ref=sn),
        box_src=(feats.get('box_src') or 'raw')
        if ex
        else None,  # 'jpeg': box inputs from the embedded JPEG (sn_ref below 1.70, about ISO 1600 on the R5 Mark II)
        scorer=ex['model'] if ex else None,
        blur=blur,
        status=status_of(fr, bm),
        rows=rows,
        reach_max=reach_max,
        img=list(geom['img']) if geom.get('img') else None,
        crop_left=geom['crop'][0] if geom.get('crop') else None,
        crop_top=geom['crop'][1] if geom.get('crop') else None,
        coords='image px of the embedded JPEG, unrotated; sensor px = image px + (crop_left, crop_top)',
    )
    if blind:
        out.update(p=None, p_blur3=None, level=None, logit=None, bias=None, blur=None, blind=True)
        out['noise'] = dict(ln=None, sn_ref=None)
        out['status']['model'] = dict(
            short='model hidden', detail=BLIND_WHY
        )  # the method would tell a scored frame from an unscored one
    return out


def sum_check(out):
    """|sum of the term contributions + bias - logit| of a (non-blind) reply, or None when it has no logit. The test of the
    contract in the module docstring (tools/check_librows.py)"""
    if out.get('logit') is None:
        return None
    s = sum(r['contrib'] for r in out['rows'] if r['group'] == 'term' and r['contrib'] is not None)
    return abs(s + out['bias'] - out['logit'])
