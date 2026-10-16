# SPDX-License-Identifier: GPL-3.0-or-later
"""Library View rows (GET /api/libview/rows): one row per algorithm of the frame the Library View explains, with its name,
its weight at the frame's noise, its contribution to the Fusion Score's logit, its state and the image area it evaluates
(display only: no version bump, nothing here feeds a score). Three families: the score terms (Box Edges, RAW Detail, RAW
Edge Width, RAW Noise, Green Detail, Band Ladder), the rules that withhold a score (Noise Ceiling, No-Edge Rule) and the
display maps (Band Detail, Texture Map, Alias Map, Defocus Map, Noise Map: the area and the Library View layer id only, no pixels).

Contract: the contributions of the term rows plus the reply's bias are the reply's logit to rounding (a Fusion Score with the
Registered Green Detail and Band Ladder shifts included), so the page can draw the sum. The reply's p is the same logistic as
the scored row's mg_p. Areas are rectangles {x, y, w, h} in the frame's embedded-JPEG pixels, unrotated: the frame of the AF
boxes (af_boxes) and of the Library View's region / box / img; sensor px = image px + (crop_left, crop_top) of the reply.

Everything here is pure (the caller in af_viewer.py gathers the frame's rows, the RAW features, the registration and the image
geometry), so field/ stays free of the server's state."""

import math

from field import bandladder, cppmodel, defocusview, libview, merged, rawcrop, rawfeat, rawgate, regdetail, resfilm

EDGE_ZONE_MARGIN = (
    16  # sensor px the RAW Edge Width zone lies inside the RAW Detail window (rawedge.ZONE_MARGIN half px)
)
ZONE_PX = 2 * bandladder.ZONE_PL  # sensor px of the Band Ladder zone side (288)
LAYER_OF = dict(
    tiles='tiles',
    edges='edges',
    points='points',
    defocus='defocus',
    grain='grain',
    band='band',
    tex='tex2',
    alias='alias',
    raw_mask='raw_mask',
)  # map row id -> Library View layer id
# Weak-edge warning of the No-Edge Rule row (display only, no score or cache change): an AF box whose tile steepness (fa_tile75)
# is at most this value. Human check against the user's grades (854 set, 833 rows): <= 0.16 flags 17.5 % of the rows and 97 % of those are
# soft; a threshold of 0.35 flagged 98.9 % of the rows; at ISO >= 6400 4.3 % of the rows are flagged and P(soft) among them is 1.00.
WEAK_EDGE_TILE = 0.16
BLUR_MIN_TILES = 3  # fewer rated tiles: the value is too noisy to name a level (the page's BLUR_MIN_TILES)
MAP_WHY = 'open the layer to compute'  # the why of a map row whose value the caches do not hold yet
# map row id -> (what the bar shows, value at the empty end, value at the full end): the scales of the Library View cards
# (hf_n 0 to 5, tx 0.2 to 0.65, grain sigma 8 to 1, the Defocus Map's 16 to 0.5 px on a log axis, the Alias Map's tile share
# 0 to 1), the good end of a card on the right
MAP_SCALE = dict(
    tiles=('Tile steepness es_c50', 0.15, 0.32),
    edges=('Outline steepness es_n50', 0.12, 0.30),
    points=('Blur sigma (px), log scale', 4.0, 0.6),
    defocus=('blur sigma, log scale', 16.0, 0.5),
    grain=('grain sigma', 8.0, 1.0),
    band=('Band detail hf_n', 0.0, 5.0),
    tex=('Texture tx', 0.2, 0.65),
    alias=('share of tiles with a reading', 0.0, 1.0),
    raw_mask=('RAW edge coverage fraction', 0.0, 1.0),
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
    """the evaluated areas of an AF box (x0, y0, x1, y1, image px) as dict(box, raw_box, shrink, window, edge, crop, defocus), each an area dict or
    None. geom: dict(img (W, H) or None, crop (left, top, W, H) or None, sensor (W, H) or None). box: the AF box as measured. raw_box:
    the RAW Box (rawgate.box_region: the box clipped to the image, measured on the Scoring Tone grey). shrink: the sensor window
    the Box Shrink decodes for that box (rawcrop.shrink_box, with the demosaic pad and the shrink margin). window: the RAW
    Detail window (rawfeat.box_window: the box plus MARGIN, the pixels the RAW Detail sums read). edge: the RAW Edge Width zone
    (the window less EDGE_ZONE_MARGIN px: about the box plus 16 px). crop: the Library View's crop of the AF box (libview.region:
    the box plus the library's margin, which every library layer of the box mode covers). defocus: the Defocus View's region
    (defocusview.region). Without geom['crop'] (a file that is not a CR3) only box, crop and defocus are given, on geom['img']"""
    img, crop, sensor = geom.get('img'), geom.get('crop'), geom.get('sensor')
    W, H = img if img else (None, None)
    out = dict(box=_rect(*box, W, H), raw_box=None, shrink=None, window=None, edge=None, crop=None, defocus=None)
    if img:
        out['crop'] = _rect(*libview.region(box, W, H), W, H)
        out['defocus'] = _rect(*defocusview.region(box, W, H), W, H)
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
    """(Green Detail crop area, Band Ladder zone area) of a frame's registration entry (reg: dict(x0, y0), the registered crop's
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
    """the merged model's inputs of a frame (as libview.merged_view reads them) -> (features dict, raw_box bool); the features
    carry fa_p, fa_tile75, rb_sn and, with rawf, the RAW pair and x_E. rawf: rawgate.stored() / libview.raw_for_view() or None"""
    r = {**fr, **row}
    if rawf and isinstance(rawf.get('rb'), dict):
        r.update(rawf['rb'])
    lp, _, tile, sn = cppmodel.scoring_box(r)
    raw_box = cppmodel.has_raw_box(r)
    f = dict(fa_p=lp, fa_tile75=tile, rb_sn=sn if raw_box and math.isfinite(sn) else None)
    if rawf:
        f.update({k: rawf.get(k) for k in merged.RAW + merged.EDGE})
    return f, raw_box, r


def zone_inputs(zone):
    """the merged model's inputs of a Subject Fusion zone -> (features dict, raw_box bool), as inputs() gives them for an AF box.
    zone: the fa_sm_ columns of track.measure_zone (the overlay's per-frame fusion dict): fa_p, fa_tile75 and rb_sn of the zone's
    scoring box and its RAW Detail and RAW Edge Width readings. raw_box: the zone had a RAW Box (it has a RAW noise reading)"""
    f = dict(
        fa_p=_num(zone.get('fa_sm_fa_p')),
        fa_tile75=_num(zone.get('fa_sm_fa_tile75')),
        rb_sn=_num(zone.get('fa_sm_rb_sn')),
        lum_r2post=_num(zone.get('fa_sm_lum_r2post')),
        lum_z2_log10=_num(zone.get('fa_sm_lum_z2_log10')),
        x_E=_num(zone.get('fa_sm_x_E')),
    )
    return f, f['rb_sn'] is not None


def _w_why(k, ex, L):
    """one sentence on the effective weight of input k of an explain() dict ex at Ln L: shipped base w, slope w' x Ln, user factor"""
    if ex['model'] == 'J5':
        return f'{k}: fixed weight {ex_term(ex, k)["w"]:.3f} (the JPEG-only fallback has no noise slope and no user weights)'
    base = next(t for t in merged.MAIN['terms'] if t[0] == k)
    t = ex_term(ex, k)
    w, wl = base[1], base[2]
    uf = t['w'] / t['w0'] if t['w0'] else 1.0
    return (
        f"{k}: base w {w:.3f} + slope w' {wl:+.3f} x Ln {L:.2f} = {t['w0']:.3f}, user factor x{uf:.2f} = {t['w']:.3f}"
    )


def ex_term(ex, k):
    """the term dict named k of an explain() result"""
    return next(t for t in ex['terms'] if t['name'] == k)


# the term rows of the main model: id, name, the inputs it holds
TERMS = (
    ('afbox', 'Box Edges', ('fa_p', 'fa_tile75'), 'raw_box'),
    ('rawdetail', 'RAW Detail', ('lum_r2post', 'lum_z2_log10'), 'window'),
    ('edgewidth', 'RAW Edge Width', ('x_E',), 'edge'),
)


def _term_row(rid, name, keys, ex, L, area, blind, off_why=None):
    """the row of a group of inputs of the explain() dict ex: weight = the sum of the inputs' effective weights, contrib = the sum
    of their contributions, z = contrib / weight (the weight-averaged z), value / value_txt the readings. off_why: the row is off
    (no model term: the frame is scored by J5, or has no inputs), with that reason"""
    if off_why or ex is None:
        return dict(
            id=rid,
            name=name,
            group='term',
            weight=None,
            weight_why=off_why,
            contrib=None,
            value=None,
            value_txt='',
            z=None,
            state='off',
            why=off_why,
            area=area,
            layer=None,
        )
    ts = [ex_term(ex, k) for k in keys]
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


def map_value(rid, v):
    """(value, value_txt, bar) of a display-map row from the number its Library View card shows (band: hf_n, tex: tx, alias: the
    share of tiles drawn, defocus: the median blur sigma in the box in px, grain: the grain sigma, tiles: es_c50, edges: es_n50,
    points: ob_med, raw_mask: raw_gamma), or (None, '', None) when v is missing. bar is the position on the card's own scale, 0..1, the good end at 1"""
    v = _num(v)
    if v is None:
        return None, '', None
    _, lo, hi = MAP_SCALE[rid]
    if rid in ('defocus', 'points'):
        t = (math.log(max(v, 1e-3)) - math.log(lo)) / (math.log(hi) - math.log(lo))
    else:
        t = (v - lo) / (hi - lo)
    txt = (
        f'{100 * v:.0f} %'
        if rid in ('alias', 'raw_mask')
        else f'σ {v:.2f}'
        if rid == 'grain'
        else f'{v:.1f} px'
        if rid == 'defocus'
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
    the page switched the Motion measurements off); model: the headline method and its input. Text follows libSect in viewer/index.html"""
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
        mo = dict(short='disabled', detail='Disabled (Motion measurements are off in Settings, Experimental)')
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
        mod = dict(
            short='Fusion Score · ' + ('RAW' if raw else 'J5'),
            detail='Fusion Score · '
            + ('RAW' if raw else 'JPEG only (no RAW reading)')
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
):
    """the reply of GET /api/libview/rows for one frame (the module docstring has the contract). fr: the scored frame row; row:
    the stored analysis row; rawf, why_raw: the RAW features and why not (libview.raw_for_view); uw: the active user fusion weights
    (merged.WSet) or None; geom: dict(img, crop, sensor) of regions(); reg: the frame's regdetail registration entry (x0, y0 in
    sensor px) or None; bm: Motion measurements on; blind: hide values; box: the box the areas and the Library View crop are
    taken from (image px; default the AF box of the row, None when the frame has none); scored False (a selected subject has its
    own score): the score rows are off with scored_why. burst: dict(n, reg, pending) of the frame's burst (frames, registered frames
    with a Green Detail reading, single-box frames the registration has not reached) or None: the burst terms are then taken as
    applied for a registered frame, else off when the burst is a single frame, incomplete or below regdetail.MIN_REG. maps: the numbers of the display-map rows the caller took from its caches
    (dict of band, tex, alias, defocus, grain; a missing or None entry leaves that row empty with MAP_WHY; see map_value). zone: the
    fa_sm_ columns of a Subject Fusion zone (track.measure_zone) or None: the score rows then read the zone's inputs (zone_inputs)
    as those of a single AF box, and box is the zone. burst_why: the burst terms are off with that reason (they read the AF box's
    registration). maps_why: the display-map rows are off with that reason (their numbers read the AF box); map_box: the box their
    areas are taken from (default box: a map row's layer is the one the page shows). -> dict as the endpoint returns it (model, p, level, logit, bias, noise, status, rows,
    img, crop_left, crop_top)"""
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
    single = fr.get('af_mode') in ('single', 'zone')
    noedge = (
        (single or zone is not None) and merged.no_edge(feats)
        if _num(feats.get('fa_p')) is not None
        else (single or zone is not None)
    )
    over = merged.over_noise(feats)
    ex, g = None, regdetail.describe(fr)
    off_why = None
    if not scored:
        off_why = scored_why
    elif not single and zone is None:
        off_why = 'the Fusion Score reads the AF box of single-box frames, or the Subject Fusion zone'
    elif _num(feats.get('fa_p')) is None:
        off_why = 'no AF box probability'
    if off_why is None:
        ex = merged.explain(feats, uw)
    L = ex['noise']['ln'] if ex and ex['noise'] else None
    rows = []
    # the score terms
    for rid, name, keys, ak in TERMS:
        area = A(ak) or A('box')
        if ex and ex['model'] == 'J5' and ak != 'raw_box':
            rows.append(
                _term_row(
                    rid,
                    name,
                    keys,
                    None,
                    L,
                    area,
                    blind,
                    'the frame is scored by the JPEG-only fallback: ' + (why_raw or 'no RAW reading'),
                )
            )
        else:
            rows.append(_term_row(rid, name, keys, ex, L, area, blind, off_why))
        if rid == 'afbox' and A('shrink') and raw_box:
            rows[-1]['area_shrink'] = A('shrink')  # the sensor window the Box Shrink decodes for the box
    # RAW noise: the noise weight x Ln, the main model's intercept term
    nz = ex['noise'] if ex else None
    nrow = dict(id='rawnoise', name='RAW Noise', group='term', area=A('raw_box') or A('box'), layer=None)
    if nz:
        nrow.update(
            weight=nz['w'],
            weight_why=f"noise weight w {merged.MAIN['w_noise']:.3f} x (1 + noise prior n {nz['w'] / merged.MAIN['w_noise'] - 1:+.2f}) = {nz['w']:.3f} on Ln {nz['ln']:.2f}",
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
            value=_num(feats.get('rb_sn')),
            value_txt='',
            z=None,
            state='off',
            why=off_why or 'the frame is scored by the JPEG-only fallback: it has no noise term',
        )
    rows.append(nrow)
    # the burst terms: shifts of the logit, no model weight at the frame's noise
    ga, ba = (None, None) if burst_why else green_areas(reg, geom)
    shift_why = lambda w: (
        f'burst-relative term: a fixed {w:.2f} logit per unit of the frame\'s value against its burst, not a model weight (no noise slope)'
    )
    # a burst term moved the frame's logit only when the frame has a Fusion Score (regdetail.apply leaves a NaN p alone), is
    # registered, and its burst is complete with at least MIN_REG registered frames (else every x_rel of the burst is 0)
    no_score = _num(fr.get('mg_p')) is None and _num(fr.get('mg_rank')) is None
    base_why = None
    if burst_why:
        base_why = burst_why
    elif not scored:
        base_why = scored_why
    elif no_score:
        base_why = 'no Fusion Score' + (f": {fr['mg_why']}" if fr.get('mg_why') else '') + ', so no burst term is added'
    elif g['state'] != 'registered':
        base_why = g['why'] or 'no registration'
    elif burst and burst.get('pending'):
        base_why = 'the burst is incomplete: the registration has not reached every frame of it, so no burst term yet'
    base_off = base_why is not None
    gd_why = base_why
    if not base_off and burst and burst.get('reg', 0) < regdetail.MIN_REG:
        gd_why = (
            'a single frame, no burst: there is nothing to compare with'
            if burst.get('n', 0) <= 1
            else f"the burst has {burst.get('reg', 0)} registered frame(s) with a reading, fewer than {regdetail.MIN_REG}: no burst term"
        )
    gd_off = gd_why is not None
    gd = dict(id='greendetail', name='Green Detail', group='term', area=ga, layer=None)
    if not gd_off:
        gd.update(
            weight=g['w'],
            weight_why=shift_why(g['w']),
            contrib=g['shift'] + 0.0,
            value=g['x_rel'],
            value_txt=f"x_rel {g['x_rel']:+.3f}" + (f" · z {g['gd_z']:.2f}" if g['gd_z'] is not None else ''),
            z=g['gd_z'],
            state='ok',
            why='',
        )
    else:
        gd.update(
            weight=None,
            weight_why=None,
            contrib=None,
            value=None,
            value_txt='',
            z=None,
            state='off',
            why=gd_why,
        )
    rows.append(gd)
    bl = dict(id='bandladder', name='Band Ladder', group='term', area=ba, layer=None)
    if ga:
        bl['area_crop'] = ga
    bl_off = base_off or g['bl_rel'] is None
    if not bl_off:
        bl.update(
            weight=g['bl_w'],
            weight_why=(
                f"{g['bl_w']:.2f} at this frame's noise level Ln {g['bl_ln']:+.2f}"
                f" (full {bandladder.W_TERM:.2f} from Ln {bandladder.GATE_LN0 + bandladder.GATE_LNW:.2f}, 0 below Ln {bandladder.GATE_LN0:.2f})"
                if g['bl_ln'] is not None
                else 'weight 0: no noise reading for this frame'
            ),
            contrib=g['bl_shift'] + 0.0,
            value=g['bl_rel'],
            value_txt=f"bl_rel {g['bl_rel']:+.3f} · term {g['bl_term']:+.3f}",
            z=None,
            state='ok' if g['bl_w'] else 'off',
            why=''
            if g['bl_w']
            else 'below its noise gate (Ln %s < %.2f) or no noise reading: shown, not scored'
            % ('?' if g['bl_ln'] is None else f"{g['bl_ln']:+.2f}", bandladder.GATE_LN0),
        )
    else:
        bl.update(
            weight=None,
            weight_why=None,
            contrib=None,
            value=None,
            value_txt='',
            z=None,
            state='off',
            why=base_why if base_off else 'no Band Ladder reading for this frame',
        )
    rows.append(bl)
    rf = dict(id='resfilm', name='ResFiLM Neural', group='term', area=ga, layer=None)
    if ga:
        rf['area_crop'] = ga
    rf_off = base_off or not resfilm.enabled() or g['rf_delta'] is None
    if base_off:
        rf_why = base_why
    elif not resfilm.enabled():
        rf_why = resfilm.why_off()  # off by default (MAGPIE_RESFILM=1 to try)
    else:
        rf_why = 'no ResFiLM reading for this frame'
    if not rf_off:
        burst_len = burst.get('n', '?') if burst else '?'
        rf.update(
            weight=g['rf_w'],
            weight_why=(
                f"{g['rf_w']:.2f} at this frame's noise level Ln {g['bl_ln']:+.2f}"
                f" (full {resfilm.W_TERM:.2f} from Ln {resfilm.GATE_LN0 + resfilm.GATE_LNW:.2f}, 0 below Ln {resfilm.GATE_LN0:.2f})"
                if g['bl_ln'] is not None
                else 'weight 0: no noise reading for this frame'
            ),
            contrib=g['rf_shift'] + 0.0,
            value=g['rf_delta'],
            value_txt=f"delta {g['rf_delta']:+.3f} · rank #{g['rf_rank'] + 1} of {burst_len}"
            if g['rf_rank'] is not None
            else f"delta {g['rf_delta']:+.3f}",
            z=None,
            state='ok' if g['rf_w'] > 0 else 'off',
            why=''
            if g['rf_w'] > 0
            else 'below its noise gate (Ln %s < %.2f) or no noise reading: shown, not scored'
            % ('?' if g['bl_ln'] is None else f"{g['bl_ln']:+.2f}", resfilm.GATE_LN0),
        )
    else:
        rf.update(
            weight=None,
            weight_why=None,
            contrib=None,
            value=None,
            value_txt='',
            z=None,
            state='off',
            why=rf_why,
        )
    rows.append(rf)
    # sorted by weight at the frame's noise, the off rows (no weight) last
    if not blind:  # blind keeps the fixed order: the weight order would show which rows are off
        rows.sort(key=lambda r: (r['weight'] is None, -(r['weight'] or 0.0)))
    sn = _num(feats.get('rb_sn'))
    ceil = merged.noise_max()
    noceil_state = 'fired' if (over and noedge) else 'warn' if over else 'pass' if single else 'off'
    noceil_badge = 'peak noise' if (over and noedge) else 'above ceiling' if over else 'within range'
    rows.append(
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
            why=merged.OVERNOISE_WHY
            if (over and noedge)
            else (
                'above the ceiling, but an edge tile is measurable: scored' if over else 'noise within the fitted range'
            ),
            badge=noceil_badge if single else None,
            area=None,
            layer=None,
        )
    )
    tile = _num(feats.get('fa_tile75'))
    noedge_state = (
        'fired'
        if noedge
        else 'warn'
        if (tile is not None and tile <= WEAK_EDGE_TILE)
        else 'pass'
        if (single or zone is not None)
        else 'off'
    )
    noedge_badge = 'no edge' if noedge else 'weak edge' if (tile is not None and tile <= WEAK_EDGE_TILE) else 'edges ok'
    rows.append(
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
            state=noedge_state,
            why=merged.NOEDGE_WHY
            if noedge
            else (
                f'weak edge tile steepness {tile:.3f}'
                if (tile is not None and tile <= WEAK_EDGE_TILE)
                else 'a measurable edge tile'
            )
            if (single or zone is not None)
            else 'the Fusion Score reads the AF box of single-box frames, or the Subject Fusion zone',
            badge=noedge_badge if (single or zone is not None) else None,
            area=None,
            layer=None,
        )
    )
    is_raw = bool(geom.get('crop') or (fr.get('file') and fr['file'].lower().endswith('.cr3')))
    for rid, name in (
        ('tiles', 'Tile Map'),
        ('edges', 'Edge Map'),
        ('points', 'Blur Points'),
        ('defocus', 'Defocus Map'),
        ('grain', 'Noise Map'),
        ('band', 'Band Detail'),
        ('tex', 'Texture Map'),
        ('alias', 'Alias Map'),
        ('raw_mask', 'RAW Mask'),
    ):
        if rid == 'raw_mask' and not rawgate.GATED_CROSS:
            continue  # the layer exists only with MAGPIE_RAW_GATED_CROSS=1 (libview.layers_for): no row without it
        mv, mtxt, mbar = map_value(rid, None if maps_why else (maps or {}).get(rid))
        raw_only = rid in ('alias', 'raw_mask')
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
        rows.append(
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
                area=map_areas.get('defocus' if rid == 'defocus' else 'crop'),
            )
        )
    if blind:
        rows = [_blind(r) for r in rows]
    p = lg = bias = None
    if ex:
        sh = sum(
            r['contrib']
            for r in rows
            if r['group'] == 'term' and r['id'] in ('greendetail', 'bandladder', 'resfilm') and r['contrib'] is not None
        )
        lg = ex['logit'] + sh
        pb = (
            min(1 - 1e-6, max(1e-6, ex['p'])) if sh else ex['p']
        )  # regdetail.apply_term clips the model's p before the logit
        z = math.log(pb / (1 - pb)) + sh if sh else None
        p = 1.0 / (1.0 + math.exp(-z)) if sh else ex['p']
        bias = ex['intercept']
    out = dict(
        model=merged.MODEL_V,
        p=p,
        level=fr.get('level'),
        logit=lg,
        bias=bias,
        noise=dict(ln=L, rb_sn=sn),
        scorer=ex['model'] if ex else None,
        status=status_of(fr, bm),
        rows=rows,
        img=list(geom['img']) if geom.get('img') else None,
        crop_left=geom['crop'][0] if geom.get('crop') else None,
        crop_top=geom['crop'][1] if geom.get('crop') else None,
        coords='image px of the embedded JPEG, unrotated; sensor px = image px + (crop_left, crop_top)',
    )
    if blind:
        out.update(p=None, level=None, logit=None, bias=None, blind=True)
        out['noise'] = dict(ln=None, rb_sn=None)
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
