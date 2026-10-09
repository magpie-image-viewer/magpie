# THROWAWAY research code (RAW noise spike, round-6 phone rater for Edge Gated Cross, 2026-10-10). Not runtime code.
# Reads the three af_field runs of build_rater6.py; writes work/pool.csv, items.json, img/ and the hidden strata.csv.
"""Pool, strata, crops and card images of round 6 (README.md in this folder).

  rank   the three af_field runs (ungated, gated floor 0.02, gated floor 0) joined per frame -> work/pool.csv (every usable
         frame with its readings and its within-ISO-band percentile ranks)
  items  strata (gated-versus-ungated disagreement, focus pulsing, featureless frames, agreeing controls), shuffle, crops and
         the three card images of each item -> items.json, img/, strata.csv

Readings (P(sharp) of the Fusion Score, field/merged.py, for the two RAW cards; the library p of the JPEG for the JPEG card):
  mg_u   Fusion p of the default (ungated) pass
  mg_g   Fusion p of the Edge Gated Cross pass with the library's gamma floor 0.02 (the sharplib main value)
  mg_z   Fusion p of the Edge Gated Cross pass with a scratch build whose floor is 0 (fallback only when the mask has
         under 16 support pixels); an offline floor f is then: mg_u when gamma < f, else mg_z (analyse6.py)
  fa_p   the library p of the embedded JPEG (cache.json 'fa_p'; the JPEG card, with the library's own level word fa_level,
         whose cuts differ from the Fusion ones)
"""

import csv
import io
import json
import os
import sys
import time
from multiprocessing import get_context

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
RN = os.path.join(HERE, '..')
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
for p in (os.path.join(RN, 'rater5'), RN, REPO):
    sys.path.insert(0, p)
import build_rater5 as B  # noqa: E402
import items5 as I5  # noqa: E402  (pct_rank, shuffle_items)

CUT = 0.31  # the level cut of the "opposite sides" test: the likely / unsure boundary of merged.LEVELS
GAP = 0.5  # rank gap of gated versus ungated that counts as a disagreement (within the ISO band)
AGREE = 0.15  # control frames: rank gap under this and the same side of CUT
FLOOR = 0.02  # the gamma floor of the sharplib main build (what the gated card shows)
N_DIS, N_PULSE, N_FLOOR, N_FEAT, N_CTRL = 48, 40, 20, 36, 22  # quotas (about 150 items)
FLOOR_HI = 0.05  # 'floor' stratum: frames with gamma under this whose floor-0 reading disagrees with the ungated one
PER_BURST = 5  # frames per burst in all strata together
DIS_PER_BURST = 3  # disagreement frames per burst (the rest of a burst stays free for pulse runs)
FD_STEP = 0.01  # pulsing: a focus distance step counts when it is at least this fraction of the distance
FD_MAX = 30000.0  # pulsing: only distances below this (mm); beyond it the tag is near infinity and its steps are coarse
FD_REV = 1  # pulsing: sign reversals of the significant steps a burst needs
PULSE_RUN = 5  # frames of one pulse run (consecutive, spanning the movement)
FEAT_TILES = 2  # featureless: at most this many JPEG edge tiles (fa_tiles; median 6, 25 % at 1)
CAP_W, CAP_H = 1080, 1500  # largest crop (device px as shown); a bigger zone is scaled down, the scale is stored
CARD = 360  # longest side of a card visual
WIDE_W, WIDE_H = (
    900,
    1200,
)  # wide context crop at 100 % (one JPEG pixel per CSS px): about 2.2 x 2.3 phone stages, the page pans in it
WIDE_MARGIN = 60  # a zone larger than the wide crop gets this margin on every side instead
SEED = 20261012
SHUFFLE_SEED = 20261013
ORI = {'Rotate 270 CW': 'ROTATE_90', 'Rotate 90 CW': 'ROTATE_270', 'Rotate 180': 'ROTATE_180'}


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return float('nan')


def fmt(v, d=5):
    return ('%.*f' % (d, v)) if v is not None and np.isfinite(v) else ''


def load_mode(work, mode):
    """(dir, file) -> dict of the frames.csv row (strings) and, under '_c', the cache.json row of the run"""
    import pandas as pd

    fr = pd.read_csv(os.path.join(work, 'af_' + mode, 'frames.csv'), low_memory=False)
    cache = json.load(open(os.path.join(work, 'af_' + mode, 'cache.json')))
    crow = {(c.get('dir'), c.get('file')): c for c in cache.values() if isinstance(c, dict) and 'file' in c}
    out = {}
    for r in fr.to_dict('records'):
        k = (r['dir'], r['file'])
        out[k] = dict(r, _c=crow.get(k, {}))
    return out


def pulse_windows(sel, ung, valid):
    """focus-pulsing runs: for every burst (tag) whose focus distance track has at least FD_REV sign reversals among its
    significant steps (|step| >= FD_STEP of the distance, distances under FD_MAX), the PULSE_RUN consecutive frames with the
    most significant steps plus twice the reversals (one window per burst, at least one reversal inside and at least 3 usable
    frames, those in valid = {(tag, file)}; the more usable frames the better on equal scores). A step with a missing, zero or
    far (over FD_MAX) distance at either end is not counted.
    -> {tag: (first position, [file, ...] of the window, reversals of the burst, significant steps of the window)}"""
    bytag = {}
    for s in sel:
        bytag.setdefault(s['tag'], []).append(s)
    out = {}
    for tag, rows in bytag.items():
        rows.sort(key=lambda s: int(s['i']))
        fd = np.array([num(ung.get((tag, s['file']), {}).get('fd_mm')) for s in rows])
        if len(fd) < PULSE_RUN:
            continue
        near = np.isfinite(fd) & (fd > 0) & (fd <= FD_MAX)
        d = np.diff(np.where(near, fd, np.nan))
        sig = np.nan_to_num(np.abs(d), nan=0.0) >= FD_STEP * 0.5 * np.nan_to_num(fd[1:] + fd[:-1], nan=1e12)
        sig &= near[1:] & near[:-1]
        d = np.nan_to_num(d)
        sg = np.sign(d) * sig
        idx = np.nonzero(sg)[0]
        rev = int(sum(sg[idx[k]] != sg[idx[k + 1]] for k in range(len(idx) - 1)))
        if rev < FD_REV:
            continue
        best = None
        for p0 in range(len(rows) - PULSE_RUN + 1):
            sgw = sg[p0 : p0 + PULSE_RUN - 1]
            iw = np.nonzero(sgw)[0]
            rw = int(sum(sgw[iw[k]] != sgw[iw[k + 1]] for k in range(len(iw) - 1)))
            if rw < 1:
                continue
            nv = sum((tag, r['file']) in valid for r in rows[p0 : p0 + PULSE_RUN])
            if nv < 3:
                continue
            sc = (len(iw) + 2 * rw, nv)
            if best is None or sc > best[0]:
                best = (sc, p0, len(iw))
        if best:
            out[tag] = (best[1], [r['file'] for r in rows[best[1] : best[1] + PULSE_RUN]], rev, best[2])
    return out


def pool_table(out):
    """-> list of dicts of the usable frames: eligible, single AF box of at least B.MIN_BOX px, RAW gate on, finite Fusion p
    in both passes and finite JPEG p; with the three readings, gamma, mask px, fallback flags, ranks within the ISO band"""
    from field import merged

    work = os.path.join(out, 'work')
    sel = B.read_csv(os.path.join(work, 'sel.csv'))
    ung, gat, gz = (load_mode(work, m) for m in ('ungated', 'gated', 'gated0'))
    rows = []
    for s in sel:
        k = (s['tag'], s['file'])
        u, g, z = ung.get(k), gat.get(k), gz.get(k)
        if not (u and g and z) or int(s['eligible']) != 1:
            continue
        box = B.single_box(u)
        if box is None or u.get('raw_gate') != 'on':
            continue
        mg_u, mg_g, mg_z = num(u.get('mg_p')), num(g.get('mg_p')), num(z.get('mg_p'))
        fa_p = num(
            u['_c'].get('fa_p')
        )  # the library p of the JPEG: frames.csv overwrites fa_p with the Fusion p on scored frames
        if not (np.isfinite(mg_u) and np.isfinite(mg_g) and np.isfinite(fa_p)):
            continue
        cg, cz = g['_c'], z['_c']
        o = dict(tag=s['tag'], i=int(s['i']), file=s['file'], link=s['link'], orig=s['path'], iso=float(s['iso']),
                 band=s['band'], datetime=s['datetime'], burst=s['burst'], lvl_j=str(u['_c'].get('fa_level', '')), box=box, ori=str(u.get('Orientation', '')),
                 mg_u=mg_u, mg_g=mg_g, mg_z=mg_z if np.isfinite(mg_z) else mg_g, fa_p=fa_p,
                 gamma=num(cz.get('raw_gamma')), mask_px=num(cg.get('raw_mask_px')), gated=int(num(cg.get('raw_gated')) == 1.0),
                 gated0=int(num(cz.get('raw_gated')) == 1.0),
                 fa_tiles=num(u.get('fa_tiles')), fd_mm=num(u.get('fd_mm')),
                 pulse=0)  # fmt: skip
        o['bid'] = o['tag']
        rows.append(o)
    pw = pulse_windows(sel, ung, {(o['tag'], o['file']) for o in rows})
    for tag, (p0, files, rev, ns) in pw.items():
        for o in rows:
            if o['tag'] == tag and o['file'] in files:
                o['pulse'] = 1
    for b in B.BANDS:  # within-ISO-band percentile ranks over the usable frames
        sub = [o for o in rows if o['band'] == b]
        for key, name in (('mg_u', 'rk_u'), ('fa_p', 'rk_j'), ('mg_g', 'rk_g'), ('mg_z', 'rk_z')):
            ref = [o[key] for o in sub]
            for o in sub:
                o[name] = I5.pct_rank(o[key], ref) if len(ref) > 2 else float('nan')
    for o in rows:
        o['gap'] = abs(o['rk_g'] - o['rk_u'])
        o['opp'] = int((o['mg_g'] >= CUT) != (o['mg_u'] >= CUT))
        o['disagree'] = int(o['gap'] >= GAP or o['opp'])
        o['fl_dis'] = int(
            o['gated0'] == 1
            and o['gamma'] < FLOOR_HI
            and (abs(o['rk_z'] - o['rk_u']) >= GAP or (o['mg_z'] >= CUT) != (o['mg_u'] >= CUT))
        )
        o['agree'] = int(o['gap'] < AGREE and not o['opp'])
        o['feat'] = int(np.isfinite(o['fa_tiles']) and o['fa_tiles'] <= FEAT_TILES)
        o['lvl_u'], o['lvl_g'] = (merged.level(o[k]) for k in ('mg_u', 'mg_g'))
    return rows, pw


POOL_COLS = ['tag', 'i', 'file', 'orig', 'iso', 'band', 'datetime', 'burst', 'mg_u', 'fa_p', 'mg_g', 'mg_z', 'gamma',
             'mask_px', 'gated', 'gated0', 'fa_tiles', 'fd_mm', 'rk_u', 'rk_j', 'rk_g', 'rk_z', 'gap', 'opp', 'disagree', 'fl_dis', 'agree',
             'feat', 'pulse']  # fmt: skip


def write_pool(out, rows):
    with open(os.path.join(out, 'work', 'pool.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(POOL_COLS)
        for o in rows:
            w.writerow([fmt(o[c], 5) if isinstance(o[c], float) else o[c] for c in POOL_COLS])


def pick_by_band(cands, n, used, rng, cap=PER_BURST, per=None):
    """n rows from cands (already in preference order, shuffled inside equal keys by the caller) spread over the three ISO
    bands round robin (a band that runs dry gives its turn to the others); at most cap frames per burst in used"""
    per = per if per is not None else {}
    by = {b: [o for o in cands if o['band'] == b] for b in B.BANDS}
    got, k = [], 0
    while len(got) < n and any(by.values()):
        b = B.BANDS[k % 3]
        k += 1
        while by[b]:
            o = by[b].pop(0)
            if used.get(o['bid'], 0) < cap and per.get(o['bid'], 0) < cap:
                used[o['bid']] = used.get(o['bid'], 0) + 1
                per[o['bid']] = per.get(o['bid'], 0) + 1
                got.append(o)
                break
    return got


def choose_items(rows, pw, rng):
    """-> list of (row, stratum)"""
    used, chosen, taken = {}, [], set()

    def take(lst, st):
        for o in lst:
            taken.add((o['tag'], o['file']))
            chosen.append((o, st))

    shuf = lambda l: [l[j] for j in rng.permutation(len(l))]  # noqa: E731
    # 1: gated versus ungated disagreement, the largest rank gaps first
    dis = sorted(shuf([o for o in rows if o['disagree']]), key=lambda o: -(o['gap'] + o['opp']))
    take(pick_by_band(dis, N_DIS, used, rng, per={}, cap=DIS_PER_BURST), 'disagree')
    # 2: focus pulsing runs, bursts spread over the ISO bands; the frames of the window that are usable
    byk = {(o['tag'], o['file']): o for o in rows}
    tags = shuf(sorted(pw))
    tags.sort(key=lambda t: -pw[t][2])  # most significant steps first (stable)
    npulse, bandk = 0, 0
    wins = {b: [] for b in B.BANDS}
    for t in tags:
        fr = [byk[(t, f)] for f in pw[t][1] if (t, f) in byk]
        if len(fr) >= 3:
            wins[fr[0]['band']].append(fr)
    while npulse < N_PULSE and any(wins.values()):
        b = B.BANDS[bandk % 3]
        bandk += 1
        if not wins[b]:
            continue
        fr = wins[b].pop(0)
        new = [o for o in fr if (o['tag'], o['file']) not in taken and used.get(o['bid'], 0) < PER_BURST]
        new = new[: max(0, N_PULSE - npulse)]
        for o in new:
            used[o['bid']] = used.get(o['bid'], 0) + 1
        take(new, 'pulse')
        npulse += len(new)
    # 3: floor-sensitive frames: a small mask (gamma under FLOOR_HI) whose floor-0 gated reading disagrees with the ungated one
    fl = shuf([o for o in rows if o['fl_dis'] and (o['tag'], o['file']) not in taken])
    fl.sort(key=lambda o: -abs(o['rk_z'] - o['rk_u']))
    take(pick_by_band(fl, N_FLOOR, used, rng, per={}), 'floor')
    # 4: featureless frames (few JPEG edge tiles); those with a real mask (gated reading not a fallback) first
    ft = shuf([o for o in rows if o['feat'] and (o['tag'], o['file']) not in taken])
    ft.sort(key=lambda o: (-o['gated'], o['fa_tiles']))
    take(pick_by_band(ft, N_FEAT, used, rng, per={}), 'featureless')
    # 5: controls, frames on which gated and ungated agree
    ag = shuf([o for o in rows if o['agree'] and (o['tag'], o['file']) not in taken])
    take(pick_by_band(ag, N_CTRL, used, rng, per={}), 'control')
    return chosen


def _overlay(base, pngs):
    from PIL import Image

    im = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), 'L').convert('RGBA')
    for p in pngs:
        im = Image.alpha_composite(im, Image.open(io.BytesIO(p)).convert('RGBA'))
    return im.convert('RGB')


def crop_job(job):
    """(n, row dict, cache row, img folder) -> dict(n, scale, size) after writing <n>_c.jpg (plain crop of the AF box zone),
    <n>_u.jpg (RAW detail map), <n>_j.jpg (JPEG edge tiles and points), <n>_g.jpg (RAW edge mask)"""
    from PIL import Image

    from field import cr3, libview

    n, o, crow, img = job
    path = o['link']
    _, jpg = cr3.read_cr3(path)
    im = Image.open(io.BytesIO(jpg)).convert('RGB')
    x0, y0, x1, y1 = o['box']
    rot = getattr(getattr(Image, 'Transpose', Image), ORI[o['ori']]) if o['ori'] in ORI else None
    plain = im.crop((x0, y0, x1, y1))
    if rot is not None:
        plain = plain.transpose(rot)
    s = min(1.0, CAP_W / plain.width, CAP_H / plain.height)
    if s < 1.0:
        plain = plain.resize((max(1, round(plain.width * s)), max(1, round(plain.height * s))), Image.LANCZOS)
    plain.save(os.path.join(img, f'{n}_c.jpg'), quality=92)
    row = dict(crow, path=path)
    res_j = libview.analyse(row, jpg)  # JPEG grey crop with the library's edge tiles and points
    res_r = libview.analyse(row, jpg, raw=path, path=path)  # RAW grey crop: detail map and edge mask

    def card(res, layers, name):
        base = res['dbg']['crop']
        R = res['R']
        v = _overlay(base, [libview.render_layer(res, k) for k in layers]).crop(
            (x0 - R[0], y0 - R[1], x1 - R[0], y1 - R[1])
        )
        if rot is not None:
            v = v.transpose(rot)
        k = min(CARD / max(v.size), 3.0)
        v = v.resize((max(1, round(v.width * k)), max(1, round(v.height * k))), Image.BILINEAR)
        v.save(os.path.join(img, f'{n}_{name}.jpg'), quality=88)

    card(res_r, ['band'], 'u')
    card(res_j, ['edges_c', 'points'], 'j')
    card(res_r, ['raw_mask'], 'g')
    return dict(n=n, scale=s, size=list(plain.size))


def wide_job(job):
    """(n, link, box, orientation, img folder) -> dict(n, size, zone) after writing <n>_x.jpg: the embedded JPEG at its native
    scale (no resampling), cropped around the AF zone to WIDE_W x WIDE_H in the displayed orientation (larger when the zone
    needs it), the zone as centred as the frame edges allow. zone is [x, y, w, h] of the AF box in that image."""
    from PIL import Image

    from field import cr3

    n, path, (x0, y0, x1, y1), ori, img = job
    _, jpg = cr3.read_cr3(path)
    im = Image.open(io.BytesIO(jpg)).convert('RGB')
    fw, fh = im.size
    rot = getattr(getattr(Image, 'Transpose', Image), ORI[ori]) if ori in ORI else None
    swap = ori in ('Rotate 270 CW', 'Rotate 90 CW')
    zw, zh = (y1 - y0, x1 - x0) if swap else (x1 - x0, y1 - y0)  # zone size as displayed
    W = max(WIDE_W, zw + 2 * WIDE_MARGIN)
    H = max(WIDE_H, zh + 2 * WIDE_MARGIN)
    rw, rh = (H, W) if swap else (W, H)  # the same crop in the stored (unrotated) frame
    rw, rh = min(rw, fw), min(rh, fh)
    cx0 = int(min(max(round((x0 + x1) / 2 - rw / 2), 0), fw - rw))
    cy0 = int(min(max(round((y0 + y1) / 2 - rh / 2), 0), fh - rh))
    c = im.crop((cx0, cy0, cx0 + rw, cy0 + rh))
    bx0, by0, bx1, by1 = x0 - cx0, y0 - cy0, x1 - cx0, y1 - cy0  # zone in the stored crop
    if ori == 'Rotate 270 CW':  # ROTATE_90: (x, y) -> (y, w - x)
        zx, zy = by0, rw - bx1
    elif ori == 'Rotate 90 CW':  # ROTATE_270: (x, y) -> (h - y, x)
        zx, zy = rh - by1, bx0
    elif ori == 'Rotate 180':
        zx, zy = rw - bx1, rh - by1
    else:
        zx, zy = bx0, by0
    if rot is not None:
        c = c.transpose(rot)
    c.save(os.path.join(img, f'{n}_x.jpg'), quality=88)
    return dict(n=n, size=list(c.size), zone=[int(zx), int(zy), int(zw), int(zh)])


def wide_run(a):
    """xcrops stage: wide context crops <n>_x.jpg of every item of strata.csv, and the 'x' entry (size, zone) of each item
    in items.json. Item order, ids and the other files stay as they are."""
    out = a.out
    img = os.path.join(out, 'img')
    with open(os.path.join(out, 'strata.csv'), newline='') as f:
        rows = list(csv.DictReader(f))
    jobs = [(int(r['idx']), os.path.join(out, 'work', 'links', r['tag'], r['file']), tuple(int(v) for v in r['box'].split(',')),
             r['orientation'], img) for r in rows]  # fmt: skip
    t0 = time.time()
    with get_context('spawn').Pool(min(a.jobs, 6)) as P:
        res = {r['n']: r for r in P.imap_unordered(wide_job, jobs, chunksize=2)}
    print('wide crops %d in %.0f s' % (len(res), time.time() - t0))
    p = os.path.join(out, 'items.json')
    d = json.load(open(p))
    for it in d['items']:
        r = res[it['idx']]
        it['x'] = dict(size=r['size'], zone=r['zone'])
    json.dump(d, open(p + '.tmp', 'w'))
    os.replace(p + '.tmp', p)


def run(a):
    """rank / items stages"""
    from field import merged

    out = a.out
    rows, pw = pool_table(out)
    write_pool(out, rows)
    print('pool', len(rows), 'frames; bands', {b: sum(1 for o in rows if o['band'] == b) for b in B.BANDS},
          '| disagree', sum(o['disagree'] for o in rows), 'agree', sum(o['agree'] for o in rows),
          'featureless', sum(o['feat'] for o in rows), 'in pulse windows', sum(o['pulse'] for o in rows),
          'pulse bursts', len(pw))  # fmt: skip
    if a.stage == 'rank':
        return
    rng = np.random.default_rng(SEED)
    chosen = choose_items(rows, pw, rng)
    order = I5.shuffle_items(chosen, np.random.default_rng(SHUFFLE_SEED))
    img = os.path.join(out, 'img')
    os.makedirs(img, exist_ok=True)
    cache = {}
    for m in ('ungated',):
        cache = load_mode(os.path.join(out, 'work'), m)
    jobs = [
        (n, o, {k: v for k, v in cache[(o['tag'], o['file'])]['_c'].items()}, img) for n, (o, _) in enumerate(order)
    ]
    t0 = time.time()
    with get_context('spawn').Pool(min(a.jobs, 6)) as P:
        res = {r['n']: r for r in P.imap_unordered(crop_job, jobs, chunksize=2)}
    print('crops %.0f s' % (time.time() - t0))

    def card(p, sub):
        return dict(p=round(float(p), 4), level=merged.level(p), sub=sub)

    items, ids = [], []
    for n, (o, st) in enumerate(order):
        ids.append('i%03d' % n)
        gsub = 'edge mask, floor %.2f' % FLOOR if o['gated'] else 'fallback: = ungated'
        items.append(dict(idx=n, id=ids[n], scale=round(res[n]['scale'], 4), size=res[n]['size'], iso=int(o['iso']),
                          gamma=o['gamma'] if np.isfinite(o['gamma']) else None,
                          cards=dict(ungated=card(o['mg_u'], 'detail map'), jpeg=dict(card(o['fa_p'], 'edge tiles'), level=o['lvl_j'] or 'nodata'),
                                     gated=card(o['mg_g'], gsub))))  # fmt: skip
    json.dump(dict(items=items), open(os.path.join(out, 'items.json'), 'w'))
    cols = ['idx', 'id', 'stratum', 'burst', 'tag', 'i', 'iso', 'band', 'file', 'datetime', 'box', 'scale', 'orientation',
            'mg_u', 'fa_p', 'mg_g', 'mg_z', 'gamma', 'mask_px', 'gated', 'gated0', 'fa_tiles', 'fd_mm', 'rk_u', 'rk_j',
            'rk_g', 'rk_z', 'gap', 'opp', 'disagree', 'agree', 'feat', 'pulse']  # fmt: skip
    with open(os.path.join(out, 'strata.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(cols)
        for n, (o, st) in enumerate(order):
            w.writerow([n, ids[n], st, o['burst'], o['tag'], o['i'], int(o['iso']), o['band'], o['file'], o['datetime'],
                        ','.join(str(v) for v in o['box']), '%.4f' % res[n]['scale'], o['ori'],
                        *(fmt(o[c]) if isinstance(o[c], float) else o[c] for c in cols[13:])])  # fmt: skip
    print('items', len(order))
    wide_run(a)
    for st in ('disagree', 'pulse', 'floor', 'featureless', 'control'):
        sel = [o for o, s in order if s == st]
        print('%-12s %3d  bands %s  bursts %d' % (st, len(sel), [sum(1 for o in sel if o['band'] == b) for b in B.BANDS],
              len({o['bid'] for o in sel})))  # fmt: skip
    print('bands overall', [sum(1 for o, _ in order if o['band'] == b) for b in B.BANDS])
