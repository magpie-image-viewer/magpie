# THROWAWAY research code (RAW noise spike, round-4 phone rater, 2026-10-07). Not runtime code: nothing under field/,
# the viewer or sharplib imports it. Raw folders are read only. No human ratings and no agent ratings are read or
# shown: the frames are unlabelled and only the readings are displayed.
"""Builder of the round-4 phone rater: an aperture set for the diffraction study.

Frames of one body and lens (R5 Mark II, RF100-500) at f/10 and narrower, shot with the RF1.4x and the RF2x. The user's
picks tell blur that rises with the f-number (diffraction) from blur that jumps with the extender at the same f-number.

Stages (run in this order; all output goes to --out, default $MAGPIE_SCRATCH/rawnoise/rater4):

  select bursts to analyse: survey rows (rawnoise/fsurvey/frames.csv) of the body, lens and f-number of the study, in
         one of the six strata (extender x f-number). A frame is excluded when it is in round 1, 2 or 3 (build_rater3
         used_rels, the round-3 items, candidates and reference frames; identity = file name + time stamp, because R52 file
         names wrap) or in the 854 graded set (file name + body). Per stratum the bursts with an eligible frame are ordered
         by a round robin over the ISO bands (a prefix is spread as evenly as the bursts allow), the first N_BURSTS are
         kept and ALL their frames are symlinked into work/links/<burst>/ (a path under the raw root is preferred over
         other locations). -> work/sel.csv, work/links
  af     af_field.py on work/links: AF box, burst and `es` of the frames, as for the base. -> work/af
  cand   ONE random frame per burst among its analysed single-AF-box, non-excluded frames; the first N_ITEMS + N_SPARE
         bursts per stratum (the N_SPARE replace frames that turn out to have no content tile). The rows are appended to a
         copy of the base frames.csv (work/base4/frames.csv). -> work/cand.csv, work/items.json, work/base4
  v2     RAW Detail v2 features of the candidates, with the round-2 and round-3 reference frames as pool members
         (same call as build_rater3.stage_v2). -> work/v2.csv
  tiles  the registry readings of every 256 px grid tile of every candidate -> work/grid/<idx>.json. Resumable. The
         reference tiles are NOT rebuilt.
  items  ranks against the round-3 reference (<scratch>/rawnoise/rater3/work/ref_tiles_v3.json, read only), the content
         tile of largest |d| of every frame (rater3 choose_tile), no |d| threshold; per stratum the first N_ITEMS
         candidates that have a content tile; the items are shuffled over the strata (seeded). Card images of every
         item. -> items.json, img/, strata.csv, reference.json is not written (it is the round-3 file)

Ranks, verdicts, d and the card images are those of round 3 (rater3/README.md). The page shows no f-number, lens,
extender or ISO; strata.csv (item id, path, stratum, fnumber, extender, iso, burst, d) holds them for the analysis.

Usage: build_rater4.py <stage> [--out DIR] [--jobs N] [--limit N]   (env as build_rater3.py)
"""

import argparse
import csv
import json
import os
import sys
import time
from multiprocessing import get_context

HERE = os.path.dirname(os.path.abspath(__file__))
R3 = os.path.join(HERE, '..', 'rater3')
sys.path.insert(0, HERE)
sys.path.insert(0, R3)
sys.path.insert(0, os.path.join(HERE, '..', 'picker'))  # build_picker, grid, measure, readings
sys.path.insert(0, os.path.join(HERE, '..'))  # rawdetail_v2
sys.path.insert(0, os.path.join(HERE, '..', '..', '..'))  # field
import numpy as np

import registry4  # noqa: F401  (before any registry user: appends the extra readings to the round-3 registry)
import build_rater3 as B3

SCRATCH = B3.SCRATCH
RAWS = os.environ.get('MAGPIE_RAWS', '.')
BASE = B3.BASE
SURVEY = os.path.join(SCRATCH, 'rawnoise', 'fsurvey', 'frames.csv')
EDGE854 = os.path.join(SCRATCH, 'rawnoise', 'edge', 'feat854_edge.csv')
R3DIR = os.path.join(SCRATCH, 'rawnoise', 'rater3')  # round-3 folder: items, reference tiles (read only here)
SEED = 20261008  # burst, frame and shuffle order seed
BODY = 'Canon EOS R5m2'  # survey body name of the R5 Mark II
LENS = 'RF100-500'  # substring of the survey lens name (with or without the extender suffix)
MIN_F = 10.0  # smallest f-number of the study
STRATA = [  # (extender survey value, f-number): the study's strata, in this order
    ('Extender RF1.4x', 10.0),
    ('Extender RF1.4x', 11.0),
    ('Extender RF2x', 11.0),
    ('Extender RF2x', 13.0),
    ('Extender RF2x', 14.0),
    ('Extender RF2x', 16.0),
]
N_ITEMS = 20  # target frames per stratum
N_SPARE = 6  # extra bursts per stratum, used only to replace frames without a content tile
N_BURSTS = 40  # bursts per stratum sent to af_field (some turn out multi-box or without a usable frame)
BANDS = B3.BANDS
ISO_BANDS = (('lt1600', 0, 1600), ('1600-5000', 1600, 6400), ('ge6400', 6400, 1e9))  # as rawnoise/disagree.py
BASE4 = os.path.join(SCRATCH, 'rawnoise', 'rater4', 'work', 'base4')  # base frames.csv plus the round-4 rows


def sname(ext, f):
    return '%s f/%g' % ('2x' if '2x' in ext else '1.4x', f)


def read_csv(p):
    return B3.read_csv(p)


# ---------------------------------------------------------------- stage select
def iso_band(iso):
    for name, lo, hi in ISO_BANDS:
        if lo <= iso < hi:
            return name
    return ''


def survey_rows():
    """survey rows of the study (body, lens, f-number >= MIN_F, a stratum of STRATA) with 'key' (stratum name), 'band'
    (ISO band), 'use' (the path to read: under the raw root when the frame has a location there, else the first location
    that exists) and 'ident' (file name, time stamp)"""
    out = []
    keys = {sname(e, f) for e, f in STRATA}
    root = os.path.join(RAWS, '')
    for r in read_csv(SURVEY):
        if r['body'] != BODY or LENS not in r['lens']:
            continue
        try:
            f = float(r['fnumber'])
        except ValueError:
            continue
        key = sname(r['extender'], f)
        if f < MIN_F or key not in keys:
            continue
        locs = [r['path']] + [p for p in r['locations'].split('|') if p != r['path']]
        use = [p for p in locs if p.startswith(root)] + [p for p in locs if not p.startswith(root)]
        use = [p for p in use if os.path.isfile(p)]
        out.append(dict(r, key=key, band=iso_band(float(r['iso'])), use=use[0] if use else '',
                        ident=(os.path.basename(r['path']), r['datetime'])))  # fmt: skip
    return out


def excluded_idents(survey_all):
    """set of (file name, time stamp) of every frame of rounds 1-3: build_rater3.used_rels, the round-3 items and its
    candidates and reference frames. A rel is looked up in the survey by its folder and file name under the raw root; a rel
    the survey does not know is kept by file name alone (time stamp None)."""
    rels = set(B3.used_rels())
    rels |= {it['rel'] for it in json.load(open(os.path.join(R3DIR, 'items.json')))['items']}
    for r in read_csv(os.path.join(R3DIR, 'work', 'cand.csv')):
        rels.add(r['rel'])
    byff = {}
    root = os.path.join(RAWS, '')
    for r in survey_all:
        for p in [r['path']] + r['locations'].split('|'):
            if p.startswith(root):
                q = p[len(root) :].split('/')
                byff[(q[0], q[-1])] = (os.path.basename(r['path']), r['datetime'])
    ids = set()
    for rel in rels:
        q = rel.split('/')
        ids.add(byff.get((q[0], q[-1]), (q[-1], None)))
    return ids


def graded854(survey_all):
    """{(file name, body)} of the 854 graded set: a path of the set is looked up in the survey (path or location) for its
    body; a file name the survey does not know by path matches on the name with every body that has it"""
    where, names = {}, {}
    for r in survey_all:
        names.setdefault(os.path.basename(r['path']), set()).add(r['body'])
        for p in [r['path']] + r['locations'].split('|'):
            where[p] = r['body']
    out = set()
    for r in read_csv(EDGE854):
        n = os.path.basename(r['path'])
        for b in [where[r['path']]] if r['path'] in where else names.get(n, ()):
            out.add((n, b))
    return out


def excluded_reason(r, ids3, g854):
    """why a survey row may not be an item, or ''"""
    if (r['ident'][0], r['body']) in g854:
        return 'in the 854 graded set'
    if r['ident'] in ids3 or (r['ident'][0], None) in ids3:
        return 'round 1, 2 or 3'
    return ''


def stage_select(a):
    """bursts to analyse: per stratum the survey bursts that have a frame outside rounds 1-3 and the 854 set, ordered by a
    round robin over the ISO bands, the first N_BURSTS. Every frame of those bursts, excluded ones too, is linked into
    work/links/<burst>/ so that the af_field burst focus score `es` sees the whole burst. The frame of a burst is drawn
    in stage cand, among its analysed single-box frames. -> work/sel.csv, work/links"""
    survey_all = read_csv(SURVEY)
    ids3 = excluded_idents(survey_all)
    g854 = graded854(survey_all)
    rows = survey_rows()
    rng = np.random.default_rng(SEED)
    work = os.path.join(a.out, 'work')
    ldir = os.path.join(work, 'links')
    os.makedirs(ldir, exist_ok=True)
    why = {}
    sel = []
    nb = {}
    for si, (ext, f) in enumerate(STRATA):
        key = sname(ext, f)
        byb = {}
        for r in rows:
            if r['key'] == key:
                byb.setdefault(r['burst'], []).append(r)
        ok = {}
        for bu, fr in byb.items():
            good = []
            for r in fr:
                reason = '' if r['use'] else 'no readable location'
                reason = reason or excluded_reason(r, ids3, g854)
                if reason:
                    why[(key, reason)] = why.get((key, reason), 0) + 1
                else:
                    good.append(r)
            if good:
                ok[bu] = good
        nb[key] = (len(byb), len(ok), sum(len(v) for v in byb.values()))
        byband = {b: sorted(bu for bu, fr in ok.items() if fr[0]['band'] == b) for b in BANDS}  # a burst has one ISO
        for b in BANDS:
            byband[b] = [byband[b][i] for i in rng.permutation(len(byband[b]))]
        bands = list(BANDS[si % 3 :] + BANDS[: si % 3])  # the band that gets the odd frame rotates over the strata
        order, k = [], 0
        while len(order) < min(len(ok), N_BURSTS):
            b = bands[k % 3]
            if byband[b]:
                order.append(byband[b].pop(0))
            k += 1
        for j, bu in enumerate(order):
            d = os.path.join(ldir, 'b%03d' % (si * 100 + j))
            os.makedirs(d, exist_ok=True)
            for r in byb[bu]:
                if not r['use']:
                    continue
                lp = os.path.join(d, os.path.basename(r['path']))
                if not os.path.islink(lp):
                    os.symlink(r['use'], lp)
                sel.append(dict(skey=key, burst=bu, order=j, link=lp, use=r['use'], path=r['path'], fnumber=r['fnumber'],
                                extender=r['extender'], iso=r['iso'], band=r['band'], datetime=r['datetime'],
                                excl=excluded_reason(r, ids3, g854)))  # fmt: skip
    for k, n in sorted(why.items()):
        print('excluded frames', k, n)
    for key, (n_b, n_ok, n_f) in nb.items():
        print('%-10s survey frames %4d, bursts %3d, bursts with an eligible frame %3d' % (key, n_f, n_b, n_ok))
    with open(os.path.join(work, 'sel.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, list(sel[0].keys()))
        w.writeheader()
        w.writerows(sel)
    print('bursts', len({(s['skey'], s['burst']) for s in sel}), 'frames linked', len(sel))


# ---------------------------------------------------------------- stage af
def stage_af(a):
    """af_field on work/links (the runtime pipeline as the base: embedded-JPEG box features, AF box, burst and `es`)"""
    import subprocess

    work = os.path.join(a.out, 'work')
    env = dict(os.environ, MAGPIE_DETECTOR='0')
    cmd = [sys.executable, os.path.join(HERE, '..', '..', '..', 'af_field.py'), os.path.join(work, 'links'), '--out',
           os.path.join(work, 'af'), '-j', str(a.jobs), '--no-sheets', '--no-plots', '--box-backend', 'cpp']  # fmt: skip
    t0 = time.time()
    rc = subprocess.call(cmd, env=env)
    print('af_field exit', rc, '%.0f s' % (time.time() - t0))


# ---------------------------------------------------------------- stage cand
def single_box(r):
    """(x0, y0, x1, y1) of a single-AF-box af_field row, or None (as disagree.single_box)"""
    try:
        b = [int(v) for v in str(r['af_boxes']).split(';')[0].split(',')]
    except ValueError:
        return None
    if r['af_mode'] != 'single' or len(b) != 4 or b[2] <= b[0] or b[3] <= b[1]:
        return None
    return tuple(b)


def stage_cand(a):
    """one random frame of every selected burst among its analysed single-AF-box frames outside rounds 1-3 and the 854 set,
    the first N_ITEMS + N_SPARE bursts per stratum (the order of stage select). The new rows are appended to a copy of the
    base frames.csv (work/base4/frames.csv; the original is not touched; folder 'r4', rel 'r4/<burst folder>/<file>'), which
    the Measurer reads. -> work/cand.csv, work/items.json, work/base4/frames.csv"""
    import io

    import pandas as pd
    from PIL import Image

    from field import cr3

    work = os.path.join(a.out, 'work')
    sel = read_csv(os.path.join(work, 'sel.csv'))
    byl = {os.path.abspath(s['link']): s for s in sel}
    fr = pd.read_csv(os.path.join(work, 'af', 'frames.csv'), low_memory=False)
    cache = json.load(open(os.path.join(work, 'af', 'cache.json')))
    path = {(r['dir'], r['file']): r.get('path') for r in cache.values() if 'error' not in r}
    rng = np.random.default_rng(SEED + 2)
    cols = list(read_csv(os.path.join(BASE, 'frames.csv'))[0].keys()) + ['path']
    stats = {}
    bybu = {}
    for _, r in fr.iterrows():
        p = path.get((r['dir'], r['file']))
        s = byl.get(os.path.abspath(p)) if p else None
        if s is None:
            stats['af row without a link'] = stats.get('af row without a link', 0) + 1
            continue
        box = single_box(r)
        if box is None:
            stats['not a single AF box'] = stats.get('not a single AF box', 0) + 1
            continue
        if s['excl']:
            k = 'excluded: ' + s['excl']
            stats[k] = stats.get(k, 0) + 1
            continue
        iso = float(r['iso'])
        row = dict.fromkeys(cols, '')
        row.update(rel='r4/%s/%s' % (r['dir'], r['file']), folder='r4', dir=r['dir'], file=r['file'], burst=int(r['burst']),
                   bid='r4:%s:%s' % (r['dir'], r['burst']), iso=iso, isoband=iso_band(iso), stratum='r4/' + iso_band(iso),
                   af_boxes=','.join(str(v) for v in box), es=r['es'], path=s['use'], skey=s['skey'], sburst=s['burst'],
                   order=int(s['order']), fnumber=s['fnumber'], extender=s['extender'], tier='A')  # fmt: skip
        bybu.setdefault((s['skey'], s['burst']), []).append(row)
    picked = [bybu[k][int(rng.integers(len(bybu[k])))] for k in sorted(bybu)]
    cand = []
    for ext, f in STRATA:
        key = sname(ext, f)
        lst = sorted([r for r in picked if r['skey'] == key], key=lambda r: r['order'])
        print('%-10s bursts with a usable frame %d, listed %d' % (key, len(lst), min(len(lst), N_ITEMS + N_SPARE)))
        cand += lst[: N_ITEMS + N_SPARE]
    print('af frames dropped', stats)
    os.makedirs(BASE4, exist_ok=True)
    with open(os.path.join(BASE, 'frames.csv'), newline='') as f:
        oldrows = list(csv.DictReader(f))
    with open(os.path.join(BASE4, 'frames.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, cols, extrasaction='ignore')
        w.writeheader()
        w.writerows(oldrows)
        w.writerows(cand)
    items = []
    for i, r in enumerate(cand):
        _, jpg = cr3.read_cr3(r['path'])
        W, H = Image.open(io.BytesIO(jpg)).size
        items.append(dict(idx=i, rel=r['rel'], folder=r['folder'], file=r['file'], burst=r['sburst'], iso=int(float(r['iso'])),
                          stratum=r['stratum'], band=r['isoband'], af=[int(v) for v in r['af_boxes'].split(',')],
                          crop=dict(jpeg_size=[W, H]), tier=r['tier'], role='cand', skey=r['skey'], path=r['path'],
                          fnumber=float(r['fnumber']), extender=r['extender']))  # fmt: skip
    with open(os.path.join(work, 'cand.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, list(cand[0].keys()))
        w.writeheader()
        w.writerows(cand)
    json.dump(items, open(os.path.join(work, 'items.json'), 'w'))
    print('candidates', len(cand))


# ---------------------------------------------------------------- stage v2
def stage_v2(a):
    import build_picker as BP

    work = os.path.join(a.out, 'work')
    rows = read_csv(os.path.join(work, 'cand.csv'))
    refrel = {r['rel'] for r in read_csv(os.path.join(B3.OLD, 'v2.csv')) if r['role_v2'] == 'ref'}
    refrel |= {r['rel'] for r in read_csv(os.path.join(R3DIR, 'work', 'cand.csv')) if r['role'] == 'ref'}
    have = {r['rel'] for r in rows}
    extra = [r for r in read_csv(os.path.join(BASE, 'frames.csv')) if r['rel'] in refrel and r['rel'] not in have]
    print('frames', len(rows), 'extra pool members (round-2 and round-3 reference frames)', len(extra))
    BP.load_base = lambda out: (rows, extra)
    raw_path = BP.raw_path
    BP.raw_path = lambda r: r['path'] if r.get('path') else raw_path(r)  # round-4 frames may lie outside the raw root
    BP.REF_PER_STRATUM = 10**6
    BP.stage_v2(argparse.Namespace(out=work, jobs=a.jobs))


# ---------------------------------------------------------------- stage tiles
def stage_tiles(a):
    import grid
    import tilejob
    import tilejob4

    work = os.path.join(a.out, 'work')
    gdir = os.path.join(work, 'grid')
    os.makedirs(gdir, exist_ok=True)
    items = json.load(open(os.path.join(work, 'items.json')))
    cands = items[: a.limit] if a.limit else items
    t0 = time.time()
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
    with get_context('spawn').Pool(a.jobs, tilejob4.init_worker, (work, BASE4)) as P:
        for res in P.imap(tilejob.row_job, jobs, chunksize=1):
            i = res['idx']
            rows.setdefault(i, {})[res['row']] = res['tiles']
            W, H = items[i]['crop']['jpeg_size']
            nx, ny, x0, y0 = grid.geometry(W, H)
            if len(rows[i]) == ny:
                tl = [t for r in range(ny) for t in rows[i][r]]
                out = dict(idx=i, W=W, H=H, tile=grid.TILE, nx=nx, ny=ny, x0=x0, y0=y0, tiles=tl)
                tmp = os.path.join(gdir, f'{i}.json.tmp')
                json.dump(out, open(tmp, 'w'), separators=(',', ':'), default=B3._j)
                os.replace(tmp, os.path.join(gdir, f'{i}.json'))
                del rows[i]
                n += 1
                if n % 10 == 0:
                    print('frames %d, %.0f s' % (n, time.time() - t0), flush=True)
    print('tiles done', n, 'frames in %.0f s' % (time.time() - t0))


# ---------------------------------------------------------------- stage items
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
    ranker = reference.load(os.path.join(R3DIR, 'work', 'ref_tiles_v3.json'), ids)  # the round-3 reference, as it is
    print('reference content tiles', {b: {i: ranker.count(b, i) for i in ids} for b in BANDS})
    gdir = os.path.join(work, 'grid')
    chosen = {}
    nocontent = []
    for si, (ext, f) in enumerate(STRATA):
        key = sname(ext, f)
        its = sorted([it for it in items if it['skey'] == key], key=lambda it: it['idx'])  # idx follows rank_in_stratum
        got = []
        for it in its:
            if len(got) >= N_ITEMS:
                break
            p = os.path.join(gdir, f'{it["idx"]}.json')
            if not os.path.isfile(p):
                continue
            g = json.load(open(p))
            c = B3.choose_tile(g, ranker, it['band'])
            if c is None:
                nocontent.append((key, it['rel']))
                continue
            r, cc = divmod(c['k'], g['nx'])
            c['box'] = [g['x0'] + cc * g['tile'], g['y0'] + r * g['tile'], g['x0'] + (cc + 1) * g['tile'],
                        g['y0'] + (r + 1) * g['tile']]  # fmt: skip
            c['it'] = it
            got.append(c)
        chosen[key] = got
        print('%-10s items %d (no content tile: %d)' % (key, len(got), sum(1 for k, _ in nocontent if k == key)))
    rng = np.random.default_rng(SEED + 1)
    q = [c for key in chosen for c in chosen[key]]
    q = [q[i] for i in rng.permutation(len(q))]  # mixed over the strata, seeded
    if a.limit:
        q = q[: a.limit]
    import tilejob4

    tilejob4.patch_measurer()
    M = measure.Measurer(work, BASE4)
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
        cells.update(v3.cells(M, it['rel'], box))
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
            if r.get('image'):
                viz.save_jpg(r['image'](ctx), os.path.join(img, f'{n}_{r["id"]}.jpg'))
        cards = {i: [RD.verdict(c['ranks'][i]), round(c['ranks'][i], 4)] for i in ids if c['ranks'].get(i) is not None}
        out.append(dict(idx=n, rel=it['rel'], file=it['file'], folder=it['folder'], burst=it['burst'], iso=it['iso'],
                        band=it['band'], box=box, d=round(c['d'], 4), which=c['which'], both=c['both'],
                        dj={i: round(v, 4) for i, v in c['dj'].items()}, tier=it['tier'], cards=cards, skey=it['skey'],
                        scores={i: None if v is None else round(v, 5) for i, v in scores.items()}))  # fmt: skip
        if n % 10 == 0:
            print('items', n, '%.0f s' % (time.time() - t0), flush=True)
    meta = dict(variants=[dict(id=r['id'], name=r['name'], kind=r['kind']) for r in registry.READINGS], items=out)
    # the page and the server need no stratum: the folder of the file would give the shoot, never the aperture. skey is
    # kept out of items.json (it goes to strata.csv), so the page data holds nothing about f-number or extender
    for o in meta['items']:
        o.pop('skey')
    tmp = os.path.join(a.out, 'items.json.tmp')
    json.dump(meta, open(tmp, 'w'), default=B3._j)
    os.replace(tmp, os.path.join(a.out, 'items.json'))
    byrel = {it['rel']: it for it in items}
    with open(os.path.join(a.out, 'strata.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['id', 'path', 'stratum', 'fnumber', 'extender', 'iso', 'isoband', 'burst', 'd'])
        for o, c in zip(out, q):
            it = byrel[o['rel']]
            w.writerow([o['idx'], it['path'], it['skey'], it['fnumber'], it['extender'], it['iso'],
                        it['band'], it['burst'], o['d']])  # fmt: skip
    ds = np.array([abs(o['d']) for o in out])
    print('items', len(out), '|d| quantiles', np.round(np.quantile(ds, [0, 0.25, 0.5, 0.75, 1]), 3) if len(ds) else '-')
    print('no content tile', nocontent)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=['select', 'af', 'cand', 'v2', 'tiles', 'items'])
    ap.add_argument('--out', default=os.path.join(SCRATCH, 'rawnoise', 'rater4'))
    ap.add_argument('--jobs', type=int, default=10)
    ap.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    globals()['stage_' + a.stage](a)


if __name__ == '__main__':
    main()
