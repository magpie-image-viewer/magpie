# SPDX-License-Identifier: GPL-3.0-or-later
"""Library View rows (GET /api/libview/rows): one row per algorithm of the frame the Library View explains, with its name,
its readings, its state and the image area it evaluates (display only: no version bump, nothing here feeds a score). Three
families: the score terms (Box Edges, Spectral Cutoff, RAW Edge Width, Detail SNR, RAW Noise, Level Cap), the rules that
cap a level at likely (Noise Ceiling, No-Edge Rule: the frame is still scored and ranked) and the
display maps (Band Detail, Texture Map, Alias Map, Noise Map: the area and the Library View layer id only, no pixels). The score terms
are the readings level v3 reads (Box Edges, Spectral Cutoff, RAW Edge Width, the Detail SNR gate, RAW Noise, the Level Cap); each
carries its weight and its contribution to S in log2 sensor px from levelv3.breakdown (display only: the composition is computed
beside level_of, S and the rank are not touched). Edge Steepness is not read by level v3 and is listed with the advisories.

The reply's p is S / 100 (the scored row's mg_p when the caller passes the frame's explain dict ex). The reply's blur dict (u_abs, u_lim, e,
airy, level, capped) is the blur estimate behind the level: u_abs the frame's blur and u_lim the limit of the body, lens and noise, both in
log2 sensor px (S = 100 * 2^-max(0, e), e = u_abs - u_lim). Areas are rectangles {x, y, w, h} in the frame's embedded-JPEG pixels, unrotated: the frame of the AF
boxes (af_boxes) and of the Library View's region / box / img; sensor px = image px + (crop_left, crop_top) of the reply.

Everything here is pure (the caller in af_viewer.py gathers the frame's rows, the RAW features, the registration and the image
geometry), so field/ stays free of the server's state."""

import math

from field import bandladder, cppmodel, cutofflib, levelv3, libview, merged, rawcrop, rawfeat, rawgate, regdetail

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
BLIND_WHY = 'hidden while scores are hidden'  # the why of a blind row that would show a value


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


# the term rows of the main model that read the box: id, name, the inputs it holds, the area key (A(): raw_box / edge / box)
TERMS = (
    ('afbox', 'Box Edges', ('fa_p', 'fa_tile75'), 'raw_box'),
    ('edgewidth', 'RAW Edge Width', ('x_E',), 'edge'),
    ('edgesteep', 'Edge Steepness', ('les',), 'raw_box'),
    ('detailsnr', 'Detail SNR', ('tdf', 'tdm'), 'raw_box'),
)


# the box readings a score can be made of: with none of them the score rows are off ('no box reading'); Box Edges (fa_p, fa_tile75,
# es_n50) alone missing is not enough, the level reads the others
BOX_READINGS = ('fa_p', 'fa_tile75', 'es_n50', 'x_E', 'ew_s', 'tdf', 'tdm', 'raw_cut')
# log2 sensor px: how far the composition's recomputed u may sit from the scored u_abs and still be shown. A Subject zone's inputs come
# from its fa_sm_ columns, rounded to 4 decimals (sn_ref, airy, tdf, raw_cut), which moves u by about 1e-6; inputs of another frame or
# reading move it by far more than 1e-4 (0.007 % of the blur diameter)
U_TOL = 1e-4


# the Info panel's Edge crispness card (eagle, 2026-12-19, KNOWLEDGE 00.6-21): level v3's own blur over the limit e = u - u_lim
# (log2 sensor px, before the smear cap) at the level cuts, worded by what set u. A single reading's scatter in u is wider than one
# band (Box Edges ~1.1 log2 px), so the card reads the combined u, as the level does. Display only
EDGE_CUTS = tuple(math.log2(100.0 / b) for b in levelv3.BANDS)  # 0.434, 1.152, 1.837 log2 px
EDGE_KEYS = ('strong', 'good', 'neutral', 'weak')
EDGE_WORDS = ('crisp', 'fairly crisp', 'soft', 'very soft')


def edge_card(bd, feats):
    """the Edge crispness card of one frame from its levelv3.breakdown bd: dict(band ('strong'..'weak', None when unrated), e (log2 sensor
    px, None when unrated), source ('ew', 'be', 'mixed', 'texture' or 'unrated'), sentence)"""
    r = bd['level']
    if r['S'] is None or r['u'] is None:
        s = (
            'No edge or fine detail clear enough to measure.'
            if r['state'] == 'not-measurable'
            else 'Edges cannot be told from the noise at this noise level.'
            if r['state'] == 'noise-limited'
            else 'No edge reading.'
        )
        return dict(band=None, e=None, source='unrated', sentence=s)
    e = r['u'] - r['u_lim']
    i = next((k for k, c in enumerate(EDGE_CUTS) if e < c), 3)
    w = EDGE_WORDS[i]
    be = bd['rows']['be']
    if bd['binding'] == 'ew':
        ew = feats.get('ew_s')
        src = 'ew'
        tail = (
            ' (edge width at the 0.40 px floor).'
            if ew is not None and ew <= 0.40 + 1e-9
            else f' (edge width {ew:.2f} px).'
        )
        s = f'The crispest edges are {w}' + tail
    elif (be['w'] or 0.0) >= 0.5:
        src, s = 'be', f'The target edges are {w}.'
    elif be['sd_u'] is not None:
        src, s = 'mixed', f'The target edges and fine texture read {w}.'
    else:
        src, s = 'texture', f'Few clean edges: the fine texture reads {w}.'
    s_pre = 100.0 * 2.0 ** -max(0.0, e)  # S before the smear rule (it caps S at CAP_S and floors it at the Soft cut)
    if r['S'] < s_pre - 1e-9:  # the tolerance: the browser's power differs from Python's in the last bit
        s += ' Motion smear holds the level lower.'
    elif r['S'] > s_pre + 1e-9:
        s += ' With motion smear the level stays at Soft.'
    return dict(band=EDGE_KEYS[i], e=e, source=src, sentence=s)


def _off_row(rid, name, area, why):
    """a term row that is off (no model term, no reading), with its reason"""
    return dict(
        id=rid,
        name=name,
        group='term',
        value=None,
        value_txt='',
        z=None,
        state='off',
        why=why,
        area=area,
        layer=None,
    )


def _term_row(rid, name, keys, ex, L, area, blind, off_why=None, miss_off=None):
    """the row of a group of inputs of the explain() dict ex: z = the mean of the inputs' standardised readings (None when one has none),
    value / value_txt the readings. off_why: the row is off (no model term: the frame is scored by J5, or has no inputs), with that
    reason. miss_off: with that text the row is off when every one of its inputs has no reading"""
    ts = [ex_term(ex, k) for k in keys] if ex is not None else []
    if off_why or ex is None or not ts or None in ts or (miss_off and all(t['missing'] for t in ts)):
        return _off_row(rid, name, area, off_why or miss_off)
    zs = [t['z'] for t in ts]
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
        value=ts[0]['value'],
        value_txt=txt,
        z=sum(zs) / len(zs) if None not in zs else None,
        state='ok',
        why=why,
        area=area,
        layer=None,
        parts=[dict(name=t['name'], value=t['value'], z=t['z']) for t in ts],
    )


def _comp(row, b, rated, name):
    """add the composition of S to a term row (display only): weight (w, the reading's share of the posterior's curvature at u, or 1 / 0
    when the RAW Edge Width alone sets u), contrib (c in log2 sensor px, levelv3.breakdown: the reading's share of the gap to the noise-free limit plus its pull; positive pushes S up), weight_why (the reading's
    own blur m and its scatter sd_u). b: one entry of levelv3.breakdown()['rows']; rated: the frame has an S"""
    if row.get('state') != 'ok' or not rated or b['w'] is None:
        if row.get('state') == 'ok' and b['why']:
            row['weight_why'] = b['why']
        return row
    bits = [f"{b['w']:.2f} of the blur u"]
    if b['m'] is not None:
        bits.append(
            f"its own blur {b['m']:.2f} log2 px" + (' (a bound: the reading is at its pin)' if b['censored'] else '')
        )
    if b['sd_u'] is not None and b['w'] > 0:
        bits.append(f"scatter ± {b['sd_u']:.2f} log2 px")
    if b['why']:
        bits.append(b['why'])
    row.update(weight=b['w'], contrib=b['c'], weight_why=f'{name}: ' + '; '.join(bits))
    return row


def _put_rd(terms, advs, rd_on, row):
    """place the RAW Detail row: a score term before RAW Noise when level v3 reads it (part rd), else an advisory"""
    if not rd_on:
        advs.append(row)
        return
    i = next((k for k, t in enumerate(terms) if t.get('id') == 'rawnoise'), len(terms))
    terms.insert(i, row)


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
        weight_why='burst-relative advisory, not in the score',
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
        weight_why='advisory reading, not in the score',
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
    for k in ('value', 'z', 'weight', 'contrib'):
        row[k] = None
    row['value_txt'] = ''
    row.pop('weight_txt', None)
    row.pop('weight_why', None)
    if 'bar' in row:
        row['bar'] = None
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
        word = 'RAW'  # a main-model frame reads its RAW Box (merged33); J5 is named below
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
    the stored analysis row; rawf, why_raw: the RAW features and why not (libview.raw_for_view);
    geom: dict(img, crop, sensor) of regions(); reg: the frame's regdetail registration entry (x0, y0 in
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
    # the No-Edge Rule row shows the cap the level applies: level v3 caps no frame for a missing Box Edges reading since merged35 (a
    # texture-only target reads its RAW Edge Width, Spectral Cutoff and Detail SNR), so the row warns only on the merged27 level
    # and for J5 (set below, once the model is known)
    texture = scoring and levelv3.ON and _num(feats.get('fa_tile75')) is None
    noedge = scoring and not levelv3.ON and merged.no_edge(feats)
    over = merged.over_noise(feats)
    g = regdetail.describe(fr)
    off_why = None
    if not scored:
        off_why = scored_why
    elif not scoring:
        off_why = 'the Fusion Score reads the AF box of single-box frames, or the Subject Fusion zone'
    elif zone is None and fr.get('tg_state') and fr.get('mg_why'):
        off_why = fr['mg_why']  # Empty Target: the target has no detail (or is too noisy to tell), the frame is unrated
    elif all(_num(feats.get(k)) is None for k in BOX_READINGS):
        # no reading at all; a box with no Box Edges tile (fa_p, fa_tile75 and es_n50 missing) is still scored from its other
        # readings (level v3, a texture-only target), so its rows stay on
        off_why = 'no box reading'
    if off_why is not None:
        ex = None
    elif ex is None:
        ex = merged.explain(feats)
    L = ex['noise']['ln'] if ex and ex['noise'] else None
    j5 = bool(ex and ex['model'] == 'J5')
    j5_why = 'the frame is scored by the JPEG-only fallback: ' + (why_raw or 'no RAW reading')
    if j5:  # J5 has no texture readings to fall back on and still caps a no-edge frame (merged.cap_why): the row warns
        texture, noedge = False, scoring and merged.no_edge(feats)
    terms = []
    # the composition of S (level v3's readings, their weights and contributions; display only, levelv3.breakdown)
    bd = None
    if ex is not None and not j5 and levelv3.ON:
        bd = levelv3.breakdown(feats, bool(merged.motion_smear(feats)))
        bu = bd['level']['u']
        if ex.get('u_abs') is not None and (bu is None or abs(bu - ex['u_abs']) > U_TOL):
            bd = None  # the explain dict came from other inputs than these: show no composition rather than a wrong one
    rated = bd is not None and bd['total'] is not None
    adv_es = None
    # the score terms
    for rid, name, keys, ak in TERMS:
        area = A(ak) or A('box')
        if j5 and rid != 'afbox':
            row_t = _off_row(rid, name, area, j5_why)
        else:
            row_t = _term_row(rid, name, keys, ex, L, area, blind, off_why)
        if rid == 'afbox' and A('shrink') and raw_box:
            row_t['area_shrink'] = A('shrink')  # the sensor window the Box Shrink decodes for the box
        if rid == 'edgesteep' and levelv3.ON:  # not read by level v3: shown with the advisories, outside the score
            row_t.update(group='advisory', weight_why='not read by the level (level v3): advisory, not in the score')
            adv_es = row_t
            continue
        if bd is not None:
            if rid == 'afbox':
                t75 = _num(feats.get('fa_tile75'))
                if row_t['state'] == 'ok':  # the reading level v3 reads (fa_p, the library p, stays in the tip)
                    row_t['value_txt'] = f'q75 {t75:.3f}' if t75 is not None else 'q75 –'
                    if t75 is None:  # level v3 has no median stand-in: the reading is left out and S is capped
                        row_t['why'] = (
                            'no edge tile qualified: Box Edges is left out of the level, which reads the other readings (texture only)'
                        )
                _comp(row_t, bd['rows']['be'], rated, 'Box Edges')
                fp = _num(feats.get('fa_p'))
                if row_t['state'] == 'ok' and fp is not None:
                    row_t['weight_why'] = (
                        row_t.get('weight_why') or ''
                    ) + f' (fa_p {fp:.3g}, the library p, is not read by the level)'
            elif rid == 'edgewidth':
                ew = _num(feats.get('ew_s'))
                if row_t['state'] == 'ok' and ew is not None:
                    row_t['value'], row_t['value_txt'] = ew, f'{ew:.2f} px'
                _comp(row_t, bd['rows']['ew'], rated, 'RAW Edge Width')
            elif rid == 'detailsnr' and row_t['state'] == 'ok':
                tdf = _num(feats.get('tdf'))
                zf = 10.0**tdf if tdf is not None else None
                row_t['weight_txt'] = 'gate'
                row_t['weight_why'] = (
                    'a gate, not a weight: the fine band is detected when z_f = 10^tdf reaches '
                    f'{levelv3.Z_F_MIN:g}; then the frame is measured and the RAW Edge Width may join the level'
                )
                if zf is not None:
                    row_t['value_txt'] = f'z_f {zf:.1f}'
                    row_t['weight_why'] += (
                        '; ' + ('detected' if zf >= levelv3.Z_F_MIN else 'not detected') + ' on this frame'
                    )
        terms.append(row_t)
    # RAW noise: the reference-exposure noise sn_ref and its Ln; it raises the limit by BETA Ln (its contribution to S)
    nz = ex['noise'] if ex else None
    nrow = dict(id='rawnoise', name='RAW Noise', group='term', area=A('raw_box') or A('box'), layer=None)
    if nz:
        nrow.update(
            value=nz['value'],
            value_txt=f"σ {nz['value']:.2f}" if nz['value'] is not None else '',
            z=nz['ln'],
            state='ok',
            why=f"Ln clipped ({nz['clipped']})" if nz['clipped'] else '',
        )
        if bd is not None:
            nrow.update(
                weight=levelv3.BETA,
                weight_txt=f'w {levelv3.BETA:.2f}/Ln',
                weight_why=f"the limit rises by {levelv3.BETA:g} log2 px per Ln unit of noise (Ln {bd['level']['ln']:.2f}, "
                'floored at 0); the noise also widens the scatter of every reading, which sets their weights',
                contrib=bd['noise'] if rated else None,
            )
    else:
        nrow.update(
            value=_num(feats.get('sn_ref')),
            value_txt='',
            z=None,
            state='off',
            why=off_why or 'the frame is scored by the JPEG-only fallback: it has no noise term',
        )
    terms.append(nrow)
    # the level cap (motion smear; since merged35 not a missing Box Edges reading): its change of S in log2; always listed under level v3, so blind mode
    # cannot tell a frame without a composition by a missing row
    if bd is None and levelv3.ON:
        terms.append(
            _off_row(
                'levelcap', 'Level Cap', None, off_why or (j5_why if j5 else 'no level v3 composition for this frame')
            )
        )
    if bd is not None:
        lv3 = bd['level']
        sm = bool(merged.motion_smear(feats))
        crow = dict(id='levelcap', name='Level Cap', group='term', area=None, layer=None, value=None, z=None)
        if not rated:
            crow.update(value_txt='', state='off', why='no score: nothing to cap')
        else:
            what = 'motion smear: S held between Soft and Probably sharp' if sm else ''
            crow.update(
                value=bd['cap'],
                value_txt='cap' if bd['cap'] < 0 else 'floor' if bd['cap'] > 0 else 'none' if not what else 'no change',
                state='ok',
                why=what or 'no cap: no motion smear',
                weight_txt='rule',
                weight_why='a rule, not a weight: a smear-detected frame is held at most at '
                f'{levelv3.CAP_S:g}; a smeared frame at least at {levelv3.BANDS[2]:g}',
                contrib=bd['cap'],
            )
        terms.append(crow)

    # the burst terms (Green Detail, Burst Octaves): the frame's registration readings against its burst, centred in the score
    ga, ba = (None, None) if burst_why or no_area else green_areas(reg, geom)
    no_score = ex is None or (zone is None and _num(fr.get('mg_p')) is None)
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
    crw = cutoff_row(
        cutoff[0], A('window'), cutoff[1], _num(row.get('iso')) or _num(fr.get('iso')), row.get('raw_gate')
    )
    if levelv3.ON and not j5:  # level v3 reads the Spectral Cutoff (raw_cut): a score term, after Box Edges
        crw.update(group='term', weight_why='', sub='')
        if crw['state'] == 'ok' and crw['value'] is not None:
            crw['value_txt'] = f"{crw['value']:.3f} c/px"  # the share of Nyquist stays in the tip (why)
        if off_why is not None:  # the frame's own reason (no target, not scored) wins over a missing-reading reason
            crw.update(state='off', why=off_why)
        if bd is not None:
            _comp(crw, bd['rows']['cut'], rated, 'Spectral Cutoff')
        terms.insert(1, crw)
    else:
        advs.append(crw)
    if adv_es is not None:
        advs.append(adv_es)
    # RAW Detail: Fourier cross-spectrum of the green Bayer planes ((G1 + G2) x conj(R + B))
    # a Subject frame reads its own zone (feats), never the AF box's readings of fr, row and rawf; with no subject there is no reading
    if no_area:
        z2, r2 = None, None
    elif zone is not None:
        z2, r2 = _num(feats.get('lum_z2_log10')), _num(feats.get('lum_r2post'))
    else:
        z2 = _num(fr.get('lum_z2_log10') or row.get('lum_z2_log10') or feats.get('lum_z2_log10'))
        r2 = _num(fr.get('lum_r2post') or row.get('lum_r2post') or feats.get('lum_r2post'))
    if z2 is None and rawf and not no_area and zone is None:
        z2 = _num(rawf.get('lum_z2_log10'))
        r2 = _num(rawf.get('lum_r2post'))
    rd_on = levelv3.ON and levelv3.part('rd') and not j5
    if z2 is not None or r2 is not None:
        txt = []
        if z2 is not None:
            txt.append(f'z2 {10.0**z2:.1f} ({10.0**z2 / 1.94:.1f} null sd)')
        if r2 is not None:
            txt.append(f'r2 {r2:+.2f}')
        detected = z2 is not None and z2 >= levelv3.RD_Z
        # merged38: with part rd on, a plain target's read enters the level whether detected or not (censored only at the stored floor)
        used = rd_on and bd is not None and bd['rows']['rd']['sd_u'] is not None
        shown = detected or used
        rdr = dict(
            id='rawdetail',
            name='RAW Detail',
            group='term' if rd_on else 'advisory',
            weight_why='Fourier cross-spectrum (G1+G2) x conj(R+B) in 0.15-0.25 c/px; read by the level on plain targets only'
            if rd_on
            else 'Fourier cross-spectrum (G1+G2) x conj(R+B); not in the score',
            value=z2 if shown else None,
            value_txt=(' · '.join(txt) + ('' if detected else ' · not detected')) if shown else 'not detected',
            z=z2,
            state='ok' if shown else 'off',
            why=(
                (
                    'fine-band detail between the green and the red/blue planes; it joins the level only on a plain target '
                    '(no Box Edges reading, little coarse content), detected (3 null sd) or not, with its value (a read at '
                    'its floor as a censored reading); its scatter is about 10 log2 px, so its weight is tiny; it never rates '
                    'a frame on its own'
                )
                if rd_on
                else 'fine-band detail between the green and the red/blue planes, detected (3 null sd); advisory, not in the '
                'score (the level part rd is off)'
            )
            if shown
            else (
                f'not detected: z2 {10.0**z2:.1f} is below 3 null sd ({10.0**levelv3.RD_Z:.1f}); the fine band reads noise here'
                if z2 is not None
                else 'no z2 reading'
            ),
            area=A('window') or A('box'),
            layer=None,
        )
        if off_why is not None:
            rdr.update(state='off', why=off_why)
        if rd_on and bd is not None and not shown and off_why is None and bd['rows']['rd']['why']:
            # not detected and not used (not a plain target): say why it is not used, not only that it is not detected
            rdr['why'] = bd['rows']['rd']['why'] + '; ' + rdr['why']
        if rd_on and bd is not None:
            if rdr['state'] == 'ok' and bd['rows']['rd']['sd_u'] is None:  # detected, but not a plain target (or no S)
                rdr['weight_why'] = bd['rows']['rd']['why']
            _comp(rdr, bd['rows']['rd'], rated, 'RAW Detail')
        _put_rd(terms, advs, rd_on, rdr)
    else:
        _put_rd(
            terms,
            advs,
            rd_on,
            dict(
                id='rawdetail',
                name='RAW Detail',
                group='term' if rd_on else 'advisory',
                weight_why='Fourier cross-spectrum (G1+G2) x conj(R+B); read by the level on plain targets only'
                if rd_on
                else 'Fourier cross-spectrum (G1+G2) x conj(R+B); not in the score',
                value=None,
                value_txt='',
                z=None,
                state='off',
                why='no RAW Detail reading',
                area=A('window') or A('box'),
                layer=None,
            ),
        )

    # Individual re-added algorithm rows: lum_z2 and lum_r2
    if z2 is not None:
        advs.append(
            dict(
                id='lum_z2',
                name='Fourier Cross-Z (z2)',
                group='advisory',
                weight_why='Fourier cross-spectrum z-score of Bayer green planes',
                value=z2,
                value_txt=f'{z2:.2f}',
                z=z2,
                state='ok',
                why='advisory, not in the score: the raw z of RAW Detail (log10), before its detection test',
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
                weight_why='Fourier cross-spectrum z-score of Bayer green planes',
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
                weight_why='Fourier cross-spectrum energy ratio (G1+G2) x conj(R+B)',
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
                weight_why='Fourier cross-spectrum energy ratio (G1+G2) x conj(R+B)',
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
            value=tile,
            value_txt=f'edge steepness {tile:.3f}' if tile is not None else 'no edge tile',
            z=None,
            state='warn' if (noedge or weak) else 'pass' if scoring else 'off',
            why=merged.NOEDGE_WHY
            if noedge
            else 'no edge tile: a texture-only target, rated from its other readings with no cap'
            if texture
            else (f'weak edge tile steepness {tile:.3f}' if weak else 'a measurable edge tile')
            if scoring
            else 'the Fusion Score reads the AF box of single-box frames, or the Subject Fusion zone',
            badge=(
                'no edge: capped at likely'
                if noedge
                else 'texture only'
                if texture
                else 'weak edge'
                if weak
                else 'edges ok'
            )
            if scoring
            else None,
            area=None,
            layer=None,
        )
    )
    rows = terms + advs + map_rows + rule_rows
    if blind:
        rows = [_blind(r) for r in rows]
    p = blur = None
    if ex:
        p = ex['p']
        if ex['model'] == 'main':
            blur = dict(
                u_abs=ex['u_abs'],
                u_lim=ex['u_lim'],
                e=ex['e'],
                airy=ex['airy'],
                level=ex['level'],
                capped=ex['capped'],
            )
            if (
                bd is not None and rated
            ):  # the composition's check figures (display only): the rows sum to total less rest, before the cap
                blur.update(base=bd['base'], total=bd['total'], rest=bd['rest'], cap=bd['cap'], binding=bd['binding'])
    out = dict(
        model=merged.MODEL_V,
        p=p,
        level=fr.get('level'),
        noise=dict(ln=L, sn_ref=sn),
        box_src=(feats.get('box_src') or 'raw')
        if ex
        else None,  # always 'raw' since merged33 (the JPEG Box Switch is retired)
        scorer=ex['model'] if ex else None,
        blur=blur,
        status=status_of(fr, bm),
        rows=rows,
        img=list(geom['img']) if geom.get('img') else None,
        crop_left=geom['crop'][0] if geom.get('crop') else None,
        crop_top=geom['crop'][1] if geom.get('crop') else None,
        coords='image px of the embedded JPEG, unrotated; sensor px = image px + (crop_left, crop_top)',
        bar_log2=levelv3.BAR_LOG2,
        edge=edge_card(bd, feats) if bd is not None else None,
    )
    if blind:
        out.update(p=None, level=None, blur=None, blind=True, edge=None)
        out['noise'] = dict(ln=None, sn_ref=None)
        out['status']['model'] = dict(
            short='model hidden', detail=BLIND_WHY
        )  # the method would tell a scored frame from an unscored one
    return out
