# THROWAWAY research code (RAW noise spike, round-3 phone rater, 2026-10-06). Not runtime code: nothing under field/,
# the viewer or sharplib imports it. Raw folders are read only. No human ratings and no agent ratings are read or
# shown: the frames are unlabelled and only the readings are displayed.
"""Builder of the round-3 phone rater: a NEW set of frames, one zone per frame, top-disagreement tiles only.

Stages (run in this order; all output goes to --out, default $MAGPIE_SCRATCH/rawnoise/rater3):

  cand   candidate frames: every analysed frame of base/frames.csv with a JPEG and a RAW v1 rank that is not in round 1
         or round 2 (picks files, the round-2 items list, exclude.txt), ONE random frame per burst. Bursts without any
         excluded frame first (tier A), bursts that held one after them (tier B). Plus the reference frames: REF_PER_BAND
         random frames per ISO band from the pool, none of them a candidate. -> work/cand.csv, work/items.json
  v2     RAW Detail v2 features (noise pooled per key) of the candidates and reference frames, together with the round-2
         reference sample as extra pool members (build_picker.stage_v2). -> work/v2.csv
  tiles  the registry readings (registry.py) of (a) REF_TILES random 256 px grid tiles of every reference frame ->
         work/ref_tiles.json and (b) every 256 px grid tile of every candidate -> work/grid/<idx>.json. Resumable.
  items  common-reference ranks (reference.py), the top tile of every frame, the frames with |d| >= MIN_D ordered by
         |d| descending, card images of every item. -> items.json, img/, reference.json (the reference list)

Ranks: every reading is ranked against ONE reference set, the content tiles of the reference frames, within ISO band
(lt1600, 1600-5000, ge6400). Not AF boxes, not the round-2 stratum distributions. Verdict: rank >= 0.67 SHARP,
<= 0.33 SOFT, else MID. d = rank_JPEG - rank of a RAW reading; the item's d is the one of largest |d|.
Zone choice per frame: the content tile of largest |d|; when the frame also has a tile where J is further than MIN_D
from EVERY RAW reading on the same side ("J against both RAWs"), that tile of largest min |d| is used instead.

Usage: build_rater3.py <stage> [--out DIR] [--jobs N] [--limit N]   (env as build_picker.py)
"""

import argparse
import csv
import io
import json
import math
import os
import sys
import time
from multiprocessing import get_context

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'picker'))  # build_picker, grid, measure, readings
sys.path.insert(0, os.path.join(HERE, '..'))  # rawdetail_v2
sys.path.insert(0, os.path.join(HERE, '..', '..', '..'))  # field
import numpy as np

SCRATCH = os.environ.get('MAGPIE_SCRATCH', '.')
BASE = os.path.join(SCRATCH, 'rawnoise', 'base')
OLD = os.path.join(SCRATCH, 'rawnoise', 'pick')  # round 1 and round 2 files
SEED = 20261007  # candidate and reference order seed
MIN_D = 0.5  # smallest top-tile |d| of an item (the user's threshold)
REF_PER_BAND = 70  # reference frames per ISO band
REF_TILES = 72  # random grid tiles measured per reference frame (about 15 % are content tiles)
BANDS = ('lt1600', '1600-5000', 'ge6400')


def read_csv(p):
    with open(p, newline='') as f:
        return list(csv.DictReader(f))


def fin(v):
    return v is not None and math.isfinite(v)


def used_rels():
    """rel paths of every frame of round 1 and round 2: both picks files, the round-2 items list, exclude.txt"""
    import glob

    s = set()
    for p in glob.glob(os.path.join(OLD, 'picks*.csv')):
        s |= {r['rel'] for r in read_csv(p)}
    s |= {it['rel'] for it in json.load(open(os.path.join(OLD, 'items.json')))}
    p = os.path.join(OLD, 'exclude.txt')
    if os.path.isfile(p):
        s |= {l.strip() for l in open(p) if l.strip()}
    return s


# ---------------------------------------------------------------- stage cand
def stage_cand(a):
    from PIL import Image
    from field import cr3
    import build_picker as BP

    frames = read_csv(os.path.join(BASE, 'frames.csv'))
    used = used_rels()
    touched = {r['bid'] for r in frames if r['rel'] in used}
    pool = [r for r in frames if r['rel'] not in used and r['af_boxes'] and r['rank_jpeg'] and r['rank_raw']]
    byb = {}
    for r in pool:
        byb.setdefault(r['bid'], []).append(r)
    rng = np.random.default_rng(SEED)
    A, B = [], []
    for b in sorted(byb):
        r = byb[b][int(rng.integers(len(byb[b])))]
        (B if b in touched else A).append(r)
    A = [A[i] for i in rng.permutation(len(A))]
    B = [B[i] for i in rng.permutation(len(B))]
    print('frames %d, used %d, pool %d frames in %d bursts, tier A %d bursts, tier B %d bursts'
          % (len(frames), len(used), len(pool), len(byb), len(A), len(B)))  # fmt: skip
    cand = [dict(r, tier='A', role='cand') for r in A] + [dict(r, tier='B', role='cand') for r in B]
    crel = {r['rel'] for r in cand}
    refs = []
    for band in BANDS:
        rest = [r for r in pool if r['isoband'] == band and r['rel'] not in crel]
        pick = rng.permutation(len(rest))[:REF_PER_BAND]
        refs += [dict(rest[i], tier='', role='ref') for i in sorted(pick)]
        print('reference frames', band, len(pick), 'of', len(rest))
    work = os.path.join(a.out, 'work')
    os.makedirs(work, exist_ok=True)
    allr = cand + refs
    items = []
    for i, r in enumerate(allr):
        _, jpg = cr3.read_cr3(BP.raw_path(r))
        W, H = Image.open(io.BytesIO(jpg)).size
        items.append(dict(idx=i, rel=r['rel'], folder=r['folder'], file=r['file'], burst=r['burst'],
                          iso=int(float(r['iso'])), stratum=r['stratum'], band=r['isoband'], af=list(BP.box_of(r)),
                          crop=dict(jpeg_size=[W, H]), tier=r['tier'], role=r['role']))  # fmt: skip
        r['W'], r['H'] = W, H
    with open(os.path.join(work, 'cand.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, list(allr[0].keys()))
        w.writeheader()
        w.writerows(allr)
    json.dump(items, open(os.path.join(work, 'items.json'), 'w'))
    print('candidates', len(cand), 'reference frames', len(refs))


# ---------------------------------------------------------------- stage v2
def stage_v2(a):
    import build_picker as BP

    work = os.path.join(a.out, 'work')
    rows = read_csv(os.path.join(work, 'cand.csv'))
    refrel = {r['rel'] for r in read_csv(os.path.join(OLD, 'v2.csv')) if r['role_v2'] == 'ref'}
    have = {r['rel'] for r in rows}
    extra = [r for r in read_csv(os.path.join(BASE, 'frames.csv')) if r['rel'] in refrel and r['rel'] not in have]
    print('frames', len(rows), 'extra pool members (round-2 reference sample)', len(extra))
    BP.load_base = lambda out: (rows, extra)
    BP.REF_PER_STRATUM = 10**6
    BP.stage_v2(argparse.Namespace(out=work, jobs=a.jobs))


# ---------------------------------------------------------------- stage tiles
def _j(o):
    """json default: numpy scalars to python numbers"""
    if isinstance(o, np.generic):
        return o.item()
    raise TypeError(type(o).__name__)


def stage_tiles(a):
    import grid
    import tilejob

    work = os.path.join(a.out, 'work')
    gdir = os.path.join(work, 'grid')
    os.makedirs(gdir, exist_ok=True)
    items = json.load(open(os.path.join(work, 'items.json')))
    cands = [it for it in items if it['role'] == 'cand']
    refs = [it for it in items if it['role'] == 'ref']
    if a.limit:  # smoke test: few candidates and few reference frames per band
        cands = cands[: a.limit]
        refs = [r for b in BANDS for r in [x for x in refs if x['band'] == b][: a.limit * 3]]
    t0 = time.time()
    with get_context('spawn').Pool(a.jobs, tilejob.init_worker, (work, BASE)) as P:
        rp = os.path.join(work, 'ref_tiles.json')
        rdir = os.path.join(work, 'ref')  # one file per reference frame: a late crash loses nothing
        os.makedirs(rdir, exist_ok=True)
        rdone = {int(f[:-5]) for f in os.listdir(rdir) if f[:-5].isdigit() and f.endswith('.json')}
        rng = np.random.default_rng(SEED + 1)
        jobs = []
        for it in refs:
            W, H = it['crop']['jpeg_size']
            nx, ny, x0, y0 = grid.geometry(W, H)
            ks = rng.permutation(nx * ny)[:REF_TILES]  # drawn for every frame so a rerun gets the same tiles
            if it['idx'] in rdone:
                continue
            boxes = [[x0 + (k % nx) * grid.TILE, y0 + (k // nx) * grid.TILE, x0 + (k % nx + 1) * grid.TILE,
                      y0 + (k // nx + 1) * grid.TILE] for k in ks]  # fmt: skip
            jobs.append((it['rel'], it['idx'], boxes))
        print('reference frames todo', len(jobs), 'of', len(refs), flush=True)
        for res in P.imap_unordered(tilejob.box_job, jobs):
            tmp = os.path.join(rdir, '%d.json.tmp' % res['idx'])
            json.dump(res, open(tmp, 'w'), default=_j)
            os.replace(tmp, os.path.join(rdir, '%d.json' % res['idx']))
        tiles = []
        for it in refs:
            res = json.load(open(os.path.join(rdir, '%d.json' % it['idx'])))
            for b, rec in zip(res['boxes'], res['tiles']):
                tiles.append(dict(idx=it['idx'], rel=it['rel'], band=it['band'], box=b, rec=rec))
        json.dump(dict(frames=[it['rel'] for it in refs], tiles=tiles), open(rp + '.tmp', 'w'), default=_j)
        os.replace(rp + '.tmp', rp)
        print('reference tiles', len(tiles), 'content', sum(t['rec']['c'] for t in tiles),
              '%.0f s' % (time.time() - t0), flush=True)  # fmt: skip
        done = {int(f[:-5]) for f in os.listdir(gdir) if f[:-5].isdigit() and f.endswith('.json')}
        jobs = []
        for it in cands:
            if it['idx'] in done:
                continue
            W, H = it['crop']['jpeg_size']
            jobs += [(it['rel'], it['idx'], r, W, H) for r in range(grid.geometry(W, H)[1])]
        print('frames todo', len(cands) - len(done & {c['idx'] for c in cands}), 'row jobs', len(jobs), flush=True)
        rows = {}
        n = 0
        for res in P.imap(tilejob.row_job, jobs, chunksize=1):
            i = res['idx']
            rows.setdefault(i, {})[res['row']] = res['tiles']
            W, H = items[i]['crop']['jpeg_size']
            nx, ny, x0, y0 = grid.geometry(W, H)
            if len(rows[i]) == ny:
                tl = [t for r in range(ny) for t in rows[i][r]]
                out = dict(idx=i, W=W, H=H, tile=grid.TILE, nx=nx, ny=ny, x0=x0, y0=y0, tiles=tl)
                tmp = os.path.join(gdir, f'{i}.json.tmp')
                json.dump(out, open(tmp, 'w'), separators=(',', ':'), default=_j)
                os.replace(tmp, os.path.join(gdir, f'{i}.json'))
                del rows[i]
                n += 1
                if n % 10 == 0:
                    print('frames %d, %.0f s' % (n, time.time() - t0), flush=True)
    print('tiles done', n, 'frames in %.0f s' % (time.time() - t0))


# ---------------------------------------------------------------- stage v3
def stage_v3(a):
    """RAW v3 (n1, n4) of the content tiles of the reference frames, one decode of each frame, one checkpoint file per
    frame (work/v3ref/<idx>.json) -> work/ref_tiles_v3.json (ref_tiles.json with the v3 values in the records)"""
    import tilejob

    work = os.path.join(a.out, 'work')
    vdir = os.path.join(work, 'v3ref')
    os.makedirs(vdir, exist_ok=True)
    items = json.load(open(os.path.join(work, 'items.json')))
    refd = json.load(open(os.path.join(work, 'ref_tiles.json')))
    by = {}
    for t in refd['tiles']:
        if t['rec']['c']:
            by.setdefault(t['idx'], []).append(t)
    done = {int(f[:-5]) for f in os.listdir(vdir) if f[:-5].isdigit() and f.endswith('.json')}
    jobs = [(items[i]['rel'], i, [t['box'] for t in ts]) for i, ts in by.items() if i not in done]
    print(
        'v3 reference frames todo',
        len(jobs),
        'of',
        len(by),
        'content tiles',
        sum(len(v) for v in by.values()),
        flush=True,
    )
    t0 = time.time()
    with get_context('spawn').Pool(a.jobs, tilejob.init_worker, (work, BASE)) as P:
        for k, res in enumerate(P.imap_unordered(tilejob.v3_job, jobs)):
            tmp = os.path.join(vdir, '%d.json.tmp' % res['idx'])
            json.dump(res, open(tmp, 'w'), default=_j)
            os.replace(tmp, os.path.join(vdir, '%d.json' % res['idx']))
            if k % 20 == 0:
                print('v3 ref frames', k + 1, '%.0f s' % (time.time() - t0), flush=True)
    for i, ts in by.items():
        vals = json.load(open(os.path.join(vdir, '%d.json' % i)))['vals']
        for t, v in zip(ts, vals):
            t['rec'].update(v)
    out = os.path.join(work, 'ref_tiles_v3.json')
    json.dump(refd, open(out + '.tmp', 'w'), default=_j)
    os.replace(out + '.tmp', out)
    print('v3 reference done %.0f s' % (time.time() - t0))


# ---------------------------------------------------------------- stage n4ref, n4items (n4 subtiles tiling the zone)
def stage_n4ref(a):
    """n4 of the content tiles of the reference frames with the subtiles that tile the zone (v3n.zone_starts): same jobs as
    stage v3, checkpoints in work/v3ref_n4fix/<idx>.json; only the n4 value of every record is replaced in
    work/ref_tiles_v3.json (the file as it was is kept once as ref_tiles_v3.pre_n4fix.json). n1 is recomputed with it and the
    largest |old - new| of n1 over all tiles is printed (0 = bit-identical)"""
    import shutil

    import tilejob

    work = os.path.join(a.out, 'work')
    vdir = os.path.join(work, 'v3ref_n4fix')
    os.makedirs(vdir, exist_ok=True)
    items = json.load(open(os.path.join(work, 'items.json')))
    rtp = os.path.join(work, 'ref_tiles_v3.json')
    old = os.path.join(work, 'ref_tiles_v3.pre_n4fix.json')
    if not os.path.isfile(old):
        shutil.copyfile(rtp, old)
    refd = json.load(open(old))
    by = {}
    for t in refd['tiles']:
        if t['rec']['c']:
            by.setdefault(t['idx'], []).append(t)
    done = {int(f[:-5]) for f in os.listdir(vdir) if f[:-5].isdigit() and f.endswith('.json')}
    jobs = [(items[i]['rel'], i, [t['box'] for t in ts]) for i, ts in by.items() if i not in done]
    print('n4 reference frames todo', len(jobs), 'of', len(by), flush=True)
    t0 = time.time()
    with get_context('spawn').Pool(a.jobs, tilejob.init_worker, (work, BASE)) as P:
        for k, res in enumerate(P.imap_unordered(tilejob.v3_job, jobs)):
            tmp = os.path.join(vdir, '%d.json.tmp' % res['idx'])
            json.dump(res, open(tmp, 'w'), default=_j)
            os.replace(tmp, os.path.join(vdir, '%d.json' % res['idx']))
            if k % 20 == 0:
                print('n4 ref frames', k + 1, '%.0f s' % (time.time() - t0), flush=True)
    dn1, dn4, n = 0.0, [], 0
    for i, ts in by.items():
        vals = json.load(open(os.path.join(vdir, '%d.json' % i)))['vals']
        for t, v in zip(ts, vals):
            o1, n1 = t['rec'].get('n1'), v.get('n1')
            if o1 is not None and n1 is not None:
                dn1 = max(dn1, abs(o1 - n1))
            elif (o1 is None) != (n1 is None):
                dn1 = float('inf')
            if t['rec'].get('n4') is not None and v.get('n4') is not None:
                dn4.append(abs(t['rec']['n4'] - v['n4']))
            t['rec']['n4'] = v.get('n4')
            n += 1
    out = rtp
    json.dump(refd, open(out + '.tmp', 'w'), default=_j)
    os.replace(out + '.tmp', out)
    print('n4 reference done %.0f s, tiles %d, max |old - new| n1 %g, n4 mean |diff| %.3f max %.3f'
          % (time.time() - t0, n, dn1, np.mean(dn4), np.max(dn4)))  # fmt: skip


def stage_n4items(a):
    """n4 of the 119 items with the zone-tiling subtiles: value, rank, verdict (cards) and dj of n4 are replaced in items.json
    (temporary file, then rename); every other field stays. Prints the n4 verdict changes and the n1 check"""
    import readings as RD
    import measure
    import reference
    import registry
    import v3

    work = os.path.join(a.out, 'work')
    ids = [r['id'] for r in registry.READINGS]
    ranker = reference.load(os.path.join(work, 'ref_tiles_v3.json'), ids)
    path = os.path.join(a.out, 'items.json')
    meta = json.load(open(path))
    M = measure.Measurer(work, BASE)
    ch, dn1 = [], 0.0
    for it in meta['items']:
        sc = v3.scores(M, it['rel'], it['box'])
        if it['scores'].get('n1') is not None and sc['n1'] is not None:
            dn1 = max(dn1, abs(it['scores']['n1'] - sc['n1']))
        old = it['cards'].get('n4')
        rk = ranker.rank(it['band'], 'n4', sc['n4'])
        it['scores']['n4'] = None if sc['n4'] is None else round(sc['n4'], 5)
        if rk is None:
            it['cards'].pop('n4', None)
            it['dj'].pop('n4', None)
        else:
            it['cards']['n4'] = [RD.verdict(rk), round(rk, 4)]
            if it['cards'].get('jpeg'):
                it['dj']['n4'] = round(it['cards']['jpeg'][1] - rk, 4)
        new = it['cards'].get('n4')
        if (old or [None])[0] != (new or [None])[0]:
            ch.append((it['idx'], old, new))
        if it['idx'] in (25, 31):
            print('item', it['idx'], 'n4', it['scores']['n4'], 'old', old, 'new', new)
    tmp = path + '.tmp'
    json.dump(meta, open(tmp, 'w'), default=_j)
    os.replace(tmp, path)
    print('n1 max |diff| (items.json is rounded to 5 decimals) %g' % dn1)
    print('n4 verdict changes %d of %d' % (len(ch), len(meta['items'])), [c[0] for c in ch])
    from collections import Counter

    print(Counter((c[1][0] if c[1] else None, c[2][0] if c[2] else None) for c in ch))


# ---------------------------------------------------------------- stage items
def choose_tile(g, ranker, band):
    """the zone of a frame grid -> dict(k, ranks, dj, which, both) or None. Content tiles only. ranks: {id: rank} of
    the readings of the zone choice (JPEG and the RAW readings with select True; RAW v3 is not measured on the grid),
    dj: {raw id: rank_JPEG - rank_id}, which: the raw id of largest |d|, d its value. A tile is 'both' when every selecting
    raw reading (v1 and v2) differs from the JPEG by >= MIN_D, all on the same side."""
    import registry

    raw = [r['id'] for r in registry.READINGS if r['kind'] == 'raw' and r['select']]
    best = bestboth = None
    for k, t in enumerate(g['tiles']):
        if not t['c']:
            continue
        rk = {i: ranker.rank(band, i, t[i]) for i in raw + ['jpeg']}
        if any(v is None for v in rk.values()):
            continue
        dj = {i: rk['jpeg'] - rk[i] for i in raw}
        which = max(raw, key=lambda i: abs(dj[i]))
        both = all(abs(dj[i]) >= MIN_D for i in raw) and len({dj[i] > 0 for i in raw}) == 1
        c = dict(k=k, ranks=rk, dj=dj, which=which, d=dj[which], both=both, rec=t)
        if best is None or abs(c['d']) > abs(best['d']):
            best = c
        if both and (
            bestboth is None or min(abs(v) for v in dj.values()) > min(abs(v) for v in bestboth['dj'].values())
        ):
            bestboth = c
    return bestboth or best


def stage_items(a):
    import readings as RD
    import measure
    import reference
    import registry
    import v3
    import viz

    work = os.path.join(a.out, 'work')
    items = json.load(open(os.path.join(work, 'items.json')))
    ids = [r['id'] for r in registry.READINGS]
    rtp = os.path.join(work, 'ref_tiles_v3.json')  # ref_tiles.json with the RAW v3 values (stage v3)
    ranker = reference.load(rtp, ids)
    refd = json.load(open(rtp))
    counts = {b: {i: ranker.count(b, i) for i in ids} for b in BANDS}
    print('reference content tiles per band and reading', counts)
    gdir = os.path.join(work, 'grid')
    cand, stats = [], dict(frames=0, grids=0, content=0)
    for it in items:
        if it['role'] != 'cand':
            continue
        stats['frames'] += 1
        p = os.path.join(gdir, f'{it["idx"]}.json')
        if not os.path.isfile(p):
            continue
        stats['grids'] += 1
        g = json.load(open(p))
        c = choose_tile(g, ranker, it['band'])
        if c is None:
            continue
        stats['content'] += 1
        k = c['k']
        r, cc = divmod(k, g['nx'])
        c['box'] = [
            g['x0'] + cc * g['tile'],
            g['y0'] + r * g['tile'],
            g['x0'] + (cc + 1) * g['tile'],
            g['y0'] + (r + 1) * g['tile'],
        ]
        c['it'] = it
        cand.append(c)
    q = sorted([c for c in cand if abs(c['d']) >= MIN_D], key=lambda c: -abs(c['d']))
    print(stats, 'with |d| >= %.2f: %d, of them J against both RAWs: %d' % (MIN_D, len(q), sum(c['both'] for c in q)))
    if a.limit:
        q = q[: a.limit]
    M = measure.Measurer(work, BASE)
    img = os.path.join(a.out, 'img')
    os.makedirs(img, exist_ok=True)
    out = []
    t0 = time.time()
    for n, c in enumerate(q):
        it = c['it']
        p = M.prep(it['rel'])
        box = c['box']
        crop = viz.zone_crop(p['jpg'], box)
        cells = viz.cell_scores(M, it['rel'], box, registry.READINGS)
        cells.update(v3.cells(M, it['rel'], box))  # RAW v3 maps: the 64 px tiles of the v3n map, one decode
        sc3 = v3.scores(M, it['rel'], box)
        scores = {i: c['rec'][i] for i in c['ranks']}
        scores.update(sc3)
        for i, x in sc3.items():
            rk3 = ranker.rank(it['band'], i, x)
            c['ranks'][i] = rk3
            if rk3 is not None:
                c['dj'][i] = c['ranks']['jpeg'] - rk3
        cells['nodetail'] = viz.nodetail_mask(cells.pop('_v2state'), v3.cell_zr(M, it['rel'], box))
        ctx = dict(M=M, rel=it['rel'], box=box, jpg=p['jpg'], crop=crop, iso=it['iso'], W=p['W'], H=p['H'], cells=cells,
                   nodetail=cells.pop('nodetail'), n4sub=v3.n4_subtiles(M, it['rel'], box),
                   rank_cells=lambda rid, sc, b=it['band']: ranker.ranks(b, rid, sc))  # fmt: skip
        viz.save_jpg(crop, os.path.join(img, f'{n}_c.jpg'), q=90)
        for r in registry.READINGS:
            viz.save_jpg(r['image'](ctx), os.path.join(img, f'{n}_{r["id"]}.jpg'))
        order = [r['id'] for r in registry.READINGS]
        cards = {
            i: [RD.verdict(c['ranks'][i]), round(c['ranks'][i], 4)] for i in order if c['ranks'].get(i) is not None
        }
        out.append(dict(idx=n, rel=it['rel'], file=it['file'], folder=it['folder'], burst=it['burst'], iso=it['iso'],
                        band=it['band'], box=box, d=round(c['d'], 4), which=c['which'], both=c['both'],
                        dj={i: round(v, 4) for i, v in c['dj'].items()}, tier=it['tier'], cards=cards,
                        scores={i: None if v is None else round(v, 5) for i, v in scores.items()}))  # fmt: skip
        if n % 10 == 0:
            print('items', n, '%.0f s' % (time.time() - t0), flush=True)
    meta = dict(variants=[dict(id=r['id'], name=r['name'], kind=r['kind']) for r in registry.READINGS], items=out)
    tmp = os.path.join(a.out, 'items.json.tmp')
    json.dump(meta, open(tmp, 'w'), default=_j)
    os.replace(tmp, os.path.join(a.out, 'items.json'))
    ref = dict(frames=refd['frames'], counts=counts, tiles=[dict(rel=t['rel'], band=t['band'], box=t['box'], content=t['rec']['c']) for t in refd['tiles']])  # fmt: skip
    json.dump(ref, open(os.path.join(a.out, 'reference.json'), 'w'), default=_j)
    for i in ('n1', 'n4'):
        dv = sum(1 for o in out if i in o['cards'] and o['cards'][i][0] != o['cards']['v1'][0])
        dr = [abs(o['cards'][i][1] - o['cards']['v1'][1]) for o in out if i in o['cards']]
        print('%s differs from v1 in verdict on %d of %d items, mean |rank diff| %.3f, |rank diff| >= 0.5 on %d'
              % (i, dv, len(out), np.mean(dr) if dr else float('nan'), sum(1 for x in dr if x >= 0.5)))  # fmt: skip
    ds = np.array([abs(o['d']) for o in out])
    print('items', len(out), '|d| quantiles', np.round(np.quantile(ds, [0, 0.25, 0.5, 0.75, 1]), 3) if len(ds) else '-')


def stage_cards(a):
    """display-only regeneration of the v1, n1 and n4 card images (img/<idx>_v1|n1|n4.jpg) of the items already in
    items.json: each file is written to a temporary name and renamed over the old one, so a running server never serves
    a half-written image. items.json, the picks and the other images are not touched. --only limits the item indices."""
    import measure
    import reference
    import registry
    import v3
    import viz

    work = os.path.join(a.out, 'work')
    meta = json.load(open(os.path.join(a.out, 'items.json')))
    ids = [r['id'] for r in registry.READINGS]
    ranker = reference.load(os.path.join(work, 'ref_tiles_v3.json'), ids)
    M = measure.Measurer(work, BASE)
    img = os.path.join(a.out, 'img')
    only = {int(x) for x in a.only.split(',')} if a.only else None
    t0 = time.time()
    for it in meta['items']:
        n = it['idx']
        if only is not None and n not in only:
            continue
        p = M.prep(it['rel'])
        box = it['box']
        crop = viz.zone_crop(p['jpg'], box)
        cells = viz.cell_scores(M, it['rel'], box, registry.READINGS)
        cells.update(v3.cells(M, it['rel'], box))
        nd = viz.nodetail_mask(cells.pop('_v2state'), v3.cell_zr(M, it['rel'], box))
        ctx = dict(M=M, rel=it['rel'], box=box, jpg=p['jpg'], crop=crop, iso=it['iso'], W=p['W'], H=p['H'], cells=cells,
                   nodetail=nd, n4sub=v3.n4_subtiles(M, it['rel'], box),
                   rank_cells=lambda rid, sc, b=it['band']: ranker.ranks(b, rid, sc))  # fmt: skip
        for rid in a.ids.split(','):
            path = os.path.join(img, f'{n}_{rid}.jpg')
            tmp = os.path.join(img, f'.{n}_{rid}.tmp.jpg')
            viz.save_jpg(registry.BY_ID[rid]['image'](ctx), tmp)
            os.replace(tmp, path)
        if n % 10 == 0:
            print('cards', n, '%.0f s' % (time.time() - t0), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=['cand', 'v2', 'tiles', 'v3', 'items', 'cards', 'n4ref', 'n4items'])
    ap.add_argument('--out', default=os.path.join(SCRATCH, 'rawnoise', 'rater3'))
    ap.add_argument('--jobs', type=int, default=10)
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--ids', default='v1,n1,n4')  # stage cards: which card images to rewrite
    ap.add_argument('--only', default='')  # stage cards: comma-separated item indices
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    globals()['stage_' + a.stage](a)


if __name__ == '__main__':
    main()
