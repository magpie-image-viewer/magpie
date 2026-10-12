# THROWAWAY research code (RAW noise spike, round-5 phone rater, 2026-10-07). Not runtime code: nothing under field/, the
# viewer or sharplib imports it. Raw folders, drives and cards are read only (symlinks live in the scratch folder). No
# human ratings are shown by the page; the ratings copy is read only to exclude graded frames and to choose the anchors.
"""Builder of the round-5 BLIND phone rater: more human grades on R5 Mark II frames, to measure which RAW reading agrees
best with the user (README.md in this folder).

Stages (run in this order; all output goes to --out, default $MAGPIE_SCRATCH/rawnoise/rater5):

  select  bursts to analyse. Survey rows (rawnoise/fsurvey/frames.csv) of the R5 Mark II in the field sets (the four
          home folders and the mounted drives' field shoots), minus every frame already graded (ratings copy), of rounds
          1-4 (items, candidates, picks, strata) and of the 854 set. Identity = (file name, time stamp), because R52 file
          names wrap; a card path of the ratings copy matches by (folder, file name). Per set a quota of bursts, a round
          robin over the ISO bands; per burst a run of up to RUN consecutive eligible frames; the run plus up to PAD
          frames each side (so the burst focus score `es` sees a burst) are symlinked into work/links/<burst>/. Anchor
          frames (already graded, the user's four grades) are linked the same way. -> work/sel.csv, work/links
  af      af_field.py (current main, MAGPIE_DETECTOR=0, cpp box backend) on work/links: AF box, burst, `es`, Frame Noise,
          RAW Detail, Fusion Score mg_p, JPEG fa_p. -> work/af
  cand    the run frames (and anchors) that are single-AF-box frames with a usable box; items.json and a frames.csv of
          the layout the picker Measurer reads. -> work/cand.csv, work/items.json, work/mframes/frames.csv
  v2      RAW Detail v2 features of the candidates (pooled noise), as round 3 and 4. -> work/v2.csv
  read    the RAW readings of the AF box of every candidate: v1, v2, n1, n4, e1, the zone SNR, and the sums of the
          Edge Width points. -> work/readings.csv
  items   strata, the shuffle, the crops. -> items.json, img/, strata.csv

Usage: build_rater5.py <stage> [--out DIR] [--jobs N] [--limit N]   (env as rater4; at most 8 jobs)
"""

import argparse
import csv
import glob
import json
import math
import os
import sys
import time
from multiprocessing import get_context

HERE = os.path.dirname(os.path.abspath(__file__))
RN = os.path.join(HERE, '..')
for p in (HERE, os.path.join(RN, 'rater4'), os.path.join(RN, 'rater3'), os.path.join(RN, 'picker'), os.path.join(RN, 'v3n'),
          os.path.join(RN, 'edge'), RN, os.path.join(RN, '..', '..')):  # fmt: skip
    sys.path.insert(0, p)
import numpy as np

SCRATCH = os.environ.get('MAGPIE_SCRATCH', '.')
RAWS = os.environ.get('MAGPIE_RAWS', '.')
R5DIR = os.path.join(SCRATCH, 'rawnoise', 'rater5')
SURVEY = os.path.join(SCRATCH, 'rawnoise', 'fsurvey', 'frames.csv')
BASE = os.path.join(SCRATCH, 'rawnoise', 'base')
LABELS = os.path.join(SCRATCH, 'rawnoise', 'labels', 'ratings_user_2026-10-07.csv')  # scratch copy, never the live file
EDGE854 = os.path.join(SCRATCH, 'rawnoise', 'edge', 'feat854_edge.csv')
OLDDIRS = [os.path.join(SCRATCH, 'rawnoise', d) for d in ('pick', 'rater3', 'rater4')]  # rounds 1-2, 3, 4
SEED = 20261010  # burst, run and anchor order seed
BODY = 'Canon EOS R5m2'  # survey body name of the R5 Mark II
RUN = 5  # frames per burst run (consecutive eligible frames)
PAD = 4  # linked frames each side of a run
MIN_RUN = 3  # shortest run a burst needs to be selected
MIN_BOX = 96  # smallest AF box side (embedded-JPEG px) of a usable box
BANDS = ('lt1600', '1600-5000', 'ge6400')
ISO_BANDS = (('lt1600', 0, 1600), ('1600-5000', 1600, 6400), ('ge6400', 6400, 1e9))  # as rawnoise/disagree.py
GROUPS = [  # (group, burst quota, survey shoot prefix tested in this order)
    ('park1', 32, 'r52-raws/shoots/park1'),
    ('park30sep', 16, 'r52-raws/shoots/park30sep'),
    ('cam0929-card1', 6, 'r52-raws/shoots/cam0929-card1'),
    ('stack0929', 8, 'r52-raws/shoots/stack0929'),
    ('ssd-2026-raws', 40, '6AF8-F29F/2026-raws'),
    ('ssd-0930', 12, '6AF8-F29F/2026-September-30'),
    ('ssd-field0925', 22, '4dd7c628-6cd7-4a31-aaa6-b46f38909542/r52/field0925'),
    ('ssd-gdrive0924', 12, '4dd7c628-6cd7-4a31-aaa6-b46f38909542/r52/field_gdrive0924'),
]
N_ANCHOR_CAND = 40  # anchor candidates linked (a few turn out multi-box); 18 are shown
GRADES = ('sharp', 'slight', 'soft', 'verysoft')  # the user's four grades


def read_csv(p):
    with open(p, newline='') as f:
        return list(csv.DictReader(f))


def iso_band(iso):
    for name, lo, hi in ISO_BANDS:
        if lo <= iso < hi:
            return name
    return ''


def group_of(shoot):
    for g, _, pre in GROUPS:
        if shoot.startswith(pre):
            return g
    return ''


# ---------------------------------------------------------------- exclusion
def old_paths():
    """every path or rel of rounds 1-4 and the 854 set, as strings"""
    out = set()
    for d in OLDDIRS:
        for p in glob.glob(os.path.join(d, 'picks*.csv')) + glob.glob(os.path.join(d, 'strata.csv')):
            for r in read_csv(p):
                out |= {r[k] for k in ('rel', 'path') if r.get(k)}
        for p in glob.glob(os.path.join(d, 'items.json')) + glob.glob(os.path.join(d, 'work', 'items.json')):
            js = json.load(open(p))
            for it in js['items'] if isinstance(js, dict) else js:
                out |= {it[k] for k in ('rel', 'path') if it.get(k)}
        for p in glob.glob(os.path.join(d, 'work', 'cand.csv')) + glob.glob(os.path.join(d, 'work', 'sel.csv')):
            for r in read_csv(p):
                out |= {r[k] for k in ('rel', 'path', 'use') if r.get(k)}
        p = os.path.join(d, 'exclude.txt')
        if os.path.isfile(p):
            out |= {ln.strip() for ln in open(p) if ln.strip()}
    for r in read_csv(EDGE854):
        out.add(r['path'])
    return out


def ident_maps(survey):
    """(by path: {path or location: (file name, time stamp)}, by folder and name: {(folder, file name): set of idents})"""
    byp, byfn = {}, {}
    for r in survey:
        idt = (os.path.basename(r['path']), r['datetime'])
        for p in [r['path']] + r['locations'].split('|'):
            byp[p] = idt
            byfn.setdefault((os.path.basename(os.path.dirname(p)), os.path.basename(p)), set()).add(idt)
    return byp, byfn


def excluded_idents(survey, byp, byfn):
    """(set of idents of frames that may not be items, ratings by ident {ident: latest rating row})"""
    ex = set()
    root = os.path.join(RAWS, '')
    for p in old_paths():
        if p.startswith('/'):
            q = p
        else:
            q = root + p  # a rel under the raw root; rounds 1-3 use <folder>/<camera folder>/<file> or <folder>/<file>
        if q in byp:
            ex.add(byp[q])
        else:
            ex |= byfn.get((os.path.basename(os.path.dirname(q)), os.path.basename(q)), set())
    rated = {}
    for r in read_csv(LABELS):
        p = r['path']
        idt = byp.get(p)
        if idt is not None:
            if idt not in rated or r['t'] >= rated[idt]['t']:
                rated[idt] = r
            ex.add(idt)
        else:  # a card path or a file the survey does not know: match by (folder, file name)
            ex |= byfn.get((os.path.basename(os.path.dirname(p)), os.path.basename(p)), set())
    return ex, rated


def survey_rows(survey, byp):
    """R5 Mark II survey rows of the field sets with 'use' (the path to read: under the raw root when the frame has a
    location there, else the first location that exists), 'group', 'band' and 'ident'"""
    out = []
    root = os.path.join(RAWS, '')
    for r in survey:
        if r['body'] != BODY:
            continue
        locs = [r['path']] + [p for p in r['locations'].split('|') if p != r['path']]
        shoot = r['shoot']
        home = [p for p in locs if p.startswith(root)]
        g = group_of('r52-raws/' + home[0][len(root) :] if home else shoot)
        if not g:
            continue
        use = [p for p in home + locs if os.path.isfile(p)]
        if not use or '/EOS_DIGITAL' in use[0]:
            continue
        out.append(dict(r, group=g, use=use[0], band=iso_band(float(r['iso'])), ident=(os.path.basename(r['path']), r['datetime'])))  # fmt: skip
    return out


# ---------------------------------------------------------------- stage select
def stage_select(a):
    """see the module docstring"""
    survey = read_csv(SURVEY)
    byp, byfn = ident_maps(survey)
    ex, rated = excluded_idents(survey, byp, byfn)
    rows = survey_rows(survey, byp)
    print('survey R5m2 field rows', len(rows), 'excluded idents', len(ex), 'rated frames', len(rated))
    rng = np.random.default_rng(SEED)
    work = os.path.join(a.out, 'work')
    ldir = os.path.join(work, 'links')
    os.makedirs(ldir, exist_ok=True)
    byb = {}
    for r in rows:
        byb.setdefault(r['burst'], []).append(r)
    for b in byb.values():
        b.sort(key=lambda r: (r['datetime'], os.path.basename(r['path'])))
    sel = []
    n_link = 0

    def link(tag, frames, role, extra):
        nonlocal n_link
        d = os.path.join(ldir, tag)
        os.makedirs(d, exist_ok=True)
        for k, r in frames:
            lp = os.path.join(d, os.path.basename(r['use']))
            if not os.path.islink(lp):
                os.symlink(r['use'], lp)
            sel.append(dict(tag=tag, role=role if k == 'core' else 'pad', link=lp, use=r['use'], path=r['path'], group=r['group'],
                            iso=r['iso'], band=r['band'], datetime=r['datetime'], burst=r['burst'], **extra))  # fmt: skip
            n_link += 1

    def window(fr, lo, hi):
        return [
            ('core' if lo <= i <= hi else 'pad', fr[i]) for i in range(max(0, lo - PAD), min(len(fr), hi + PAD + 1))
        ]

    # ---- burst runs
    nb = 0
    for g, quota, _ in GROUPS:
        ok = {}
        for bu, fr in byb.items():
            if fr[0]['group'] != g:
                continue
            best, cur = [], []  # longest contiguous run of eligible frames
            for i, r in enumerate(fr):
                if r['ident'] in ex:
                    cur = []
                    continue
                cur.append(i)
                if len(cur) > len(best):
                    best = list(cur)
            if len(best) >= MIN_RUN:
                ok[bu] = (best, fr)
        byband = {b: sorted(bu for bu, (_, fr) in ok.items() if fr[0]['band'] == b) for b in BANDS}
        for b in BANDS:
            byband[b] = [byband[b][i] for i in rng.permutation(len(byband[b]))]
        order, k = [], 0
        while len(order) < min(quota, len(ok)):
            b = BANDS[k % 3]
            if byband[b]:
                order.append(byband[b].pop(0))
            k += 1
            if k > 3 * len(ok) + 9:
                break
        for bu in order:
            best, fr = ok[bu]
            s0 = int(rng.integers(0, max(1, len(best) - RUN + 1)))
            run = best[s0 : s0 + RUN]
            link('b%03d' % nb, window(fr, run[0], run[-1]), 'run', dict(grade='', pool=g))
            nb += 1
        print('%-15s eligible bursts %4d, taken %3d' % (g, len(ok), len(order)))
    # ---- anchors: frames of the ratings copy with one of the four grades, spread over the grades
    pool = [(idt, r) for idt, r in rated.items() if r['rating'] in GRADES]
    byid = {}
    for r in rows:
        byid[r['ident']] = r
    per = {g: [(i, r) for i, r in pool if r['rating'] == g and i in byid] for g in GRADES}
    for g in GRADES:
        idx = rng.permutation(len(per[g]))
        per[g] = [per[g][j] for j in idx]
    na = 0
    for k in range(N_ANCHOR_CAND):
        g = GRADES[k % 4]
        if not per[g]:
            continue
        idt, rr = per[g].pop(0)
        s = byid[idt]
        fr = byb[s['burst']]
        i = next(j for j, x in enumerate(fr) if x['ident'] == idt)
        link('a%03d' % na, window(fr, i, i), 'anchor', dict(grade=rr['rating'], pool='anchor'))
        na += 1
    print(
        'anchor candidates', na, {g: sum(1 for s in sel if s['role'] == 'anchor' and s['grade'] == g) for g in GRADES}
    )
    with open(os.path.join(work, 'sel.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, list(sel[0].keys()))
        w.writeheader()
        w.writerows(sel)
    print('bursts', nb, 'anchor windows', na, 'frames linked', n_link)


# ---------------------------------------------------------------- stage af
def stage_af(a):
    """af_field on work/links: the runtime pipeline of current main"""
    import subprocess

    work = os.path.join(a.out, 'work')
    env = dict(os.environ, MAGPIE_DETECTOR='0')
    cmd = [sys.executable, os.path.join(HERE, '..', '..', '..', 'af_field.py'), os.path.join(work, 'links'), '--out',
           os.path.join(work, 'af'), '-j', str(min(a.jobs, 8)), '--no-sheets', '--no-plots', '--box-backend', 'cpp']  # fmt: skip
    t0 = time.time()
    rc = subprocess.call(cmd, env=env)
    print('af_field exit', rc, '%.0f s' % (time.time() - t0))


def single_box(r):
    """(x0, y0, x1, y1) of a single-AF-box af_field row with a usable box, or None"""
    try:
        b = [int(v) for v in str(r['af_boxes']).split(';')[0].split(',')]
    except ValueError:
        return None
    if r['af_mode'] != 'single' or len(b) != 4 or min(b[2] - b[0], b[3] - b[1]) < MIN_BOX:
        return None
    return tuple(b)


def stage_cand(a):
    """the run and anchor frames that are single-AF-box frames with a usable box -> work/cand.csv, work/items.json,
    work/mframes/frames.csv (the layout of the picker Measurer: rel, es, stratum, j5_logit, raw_proxy)"""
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
    stats = {}
    cand = []
    for _, r in fr.iterrows():
        p = path.get((r['dir'], r['file']))
        s = byl.get(os.path.abspath(p)) if p else None
        if s is None:
            stats['af row without a link'] = stats.get('af row without a link', 0) + 1
            continue
        if s['role'] == 'pad':
            continue
        box = single_box(r)
        if box is None:
            stats['not a single AF box or box too small'] = stats.get('not a single AF box or box too small', 0) + 1
            continue
        iso = float(r['iso'])
        cand.append(dict(rel='r5/%s/%s' % (r['dir'], r['file']), folder='r5', dir=r['dir'], file=r['file'], tag=s['tag'], role=s['role'],
                         grade=s['grade'], pool=s['pool'], burst=int(r['burst']), bid='%s:%s' % (r['dir'], r['burst']), iso=iso,
                         band=iso_band(iso), stratum='r5/' + iso_band(iso), af_boxes=','.join(str(v) for v in box), es=r['es'],
                         path=s['use'], orig=s['path'], datetime=s['datetime'],
                         mg_p=r.get('mg_p'), fa_p=r.get('fa_p'), mg_model=r.get('mg_model'), fa_sn=r.get('fa_sn')))  # fmt: skip
    cand.sort(key=lambda c: (c['tag'], c['datetime'], c['file']))
    print('af frames dropped', stats)
    mf = os.path.join(work, 'mframes')
    os.makedirs(mf, exist_ok=True)
    with open(os.path.join(mf, 'frames.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, ['rel', 'folder', 'dir', 'file', 'stratum', 'es', 'j5_logit', 'raw_proxy', 'af_boxes', 'iso', 'path'],
                           extrasaction='ignore')  # fmt: skip
        w.writeheader()
        w.writerows(cand)
    items = []
    for i, r in enumerate(cand):
        _, jpg = cr3.read_cr3(r['path'])
        W, H = Image.open(io.BytesIO(jpg)).size
        items.append(dict(idx=i, rel=r['rel'], folder='r5', file=r['file'], burst=r['bid'], iso=int(r['iso']), stratum=r['stratum'],
                          band=r['band'], af=[int(v) for v in r['af_boxes'].split(',')], crop=dict(jpeg_size=[W, H]), role=r['role'],
                          path=r['path']))  # fmt: skip
    with open(os.path.join(work, 'cand.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, list(cand[0].keys()))
        w.writeheader()
        w.writerows(cand)
    json.dump(items, open(os.path.join(work, 'items.json'), 'w'))
    print(
        'candidates',
        len(cand),
        'runs',
        len({c['tag'] for c in cand if c['role'] == 'run'}),
        'anchors',
        sum(1 for c in cand if c['role'] == 'anchor'),
    )


def stage_v2(a):
    import build_picker as BP

    work = os.path.join(a.out, 'work')
    rows = read_csv(os.path.join(work, 'cand.csv'))
    BP.load_base = lambda out: (rows, [])
    raw_path = BP.raw_path
    BP.raw_path = lambda r: r['path'] if r.get('path') else raw_path(r)
    BP.REF_PER_STRATUM = 10**6
    BP.stage_v2(argparse.Namespace(out=work, jobs=min(a.jobs, 8)))


# ---------------------------------------------------------------- stage read
_M = None


_AF = {}  # (dir, file) -> row of work/af/frames.csv (the af_field run of current main)
_FALLBACK = [0]  # calls of the patched rawfeat.noise_a (a reading fell back to the pooled ISO slope)


def init_read(work):
    global _M
    try:
        os.nice(10)
    except OSError:
        pass
    from field import rawcrop

    rawcrop.THREADS = 1
    from field import rawfeat

    # main no longer has rawfeat.noise_a(iso) (Frame Noise replaced the ISO table); the pickers and edge.py call it only
    # for the predicted noise of a diagnostic and as a fallback, so it is the median pooled slope of the same ISO here.
    # Every call is counted (_FALLBACK) and read_job writes the count to the row. The v1 reading does NOT use it: see
    # runtime_v1 and the a_lum of read_job (the first version of this builder passed the ISO as the slope a)
    pool = {}
    for r in read_csv(os.path.join(work, 'v2.csv')):
        if r.get('noise_a') and r.get('pool_key'):
            pool.setdefault(float(r['pool_key'].split('|')[1]), []).append(float(r['noise_a']))
    med = {k: float(np.median(v)) for k, v in pool.items()}

    def noise_a(iso):
        _FALLBACK[0] += 1
        return med.get(float(iso), float(np.median(list(med.values()))))

    rawfeat.noise_a = noise_a
    for r in read_csv(os.path.join(work, 'af', 'frames.csv')):
        _AF[(r['dir'], r['file'])] = r
    import measure

    import tilejob4

    tilejob4.patch_measurer()
    measure.KEEP = 2
    _M = measure.Measurer(work, os.path.join(work, 'mframes'))


def af_row(it):
    """the af_field row of the item's frame (dir of cand.csv = folder of the link, so the key is the link's folder)"""
    return _AF.get((os.path.basename(os.path.dirname(it['rel'])), it['file'])) or _AF.get((it.get('dir'), it['file']))


def chain_slope(row, nz):
    """(a, step) of the Frame Noise chain (framenoise.resolve) for a frame whose own estimate is not usable: the frame's
    own record (nz, rawgate.features noise) is appended to the records of the af_field rows with the RAW features on"""
    from field import framenoise, rawgate

    f = rawgate._f
    keyed = [
        dict(iso=f(r.get('iso')), model=r.get('Model'), shutter=r.get('ShutterMode'), nbits=f(r.get('raw_nbits')),
             a=f(r.get('raw_a')), a_se=f(r.get('raw_a_se')), n_bins=f(r.get('raw_bins')), m_w=f(r.get('raw_mw')),
             b_g=f(r.get('raw_bg')), contam=f(r.get('raw_contam')))
        for r in _AF.values() if r.get('raw_gate') == 'on'
    ]  # fmt: skip
    keyed.append(dict(iso=f(row.get('iso')), model=row.get('Model'), shutter=row.get('ShutterMode'), nbits=nz['nbits'],
                      a=nz['a'], a_se=nz['a_se'], n_bins=nz['n_bins'], m_w=nz['m_w'], b_g=nz['b_g'], contam=nz['contam']))  # fmt: skip
    a_used, step = framenoise.resolve(keyed)
    return float(a_used[-1]), int(step[-1])


def runtime_v1(path, row):
    """v1 as the runtime computes it, forced on whatever the noise gate says: the a-independent sums of the AF box
    window (rawgate.features), the Frame Noise slope of the frame (the chain value of the af_field row, else the
    frame's own estimate), lum_from_sums with the Diffraction Correction of the row, then the merged RAW proxy of the
    reading (readings.v1). -> dict(v1, lum_r2post, lum_z2_log10, a, step, mg_main (merged8 'main' p on these RAW inputs))"""
    import readings as RD

    from field import cppmodel, diffraction, merged, rawfeat, rawgate

    f = rawgate.features(path, row, threads=1)
    nz = f['noise']
    r2 = dict(row)
    if not math.isfinite(rawgate._f(r2.get('raw_a_used'))):  # a gate-off row has no stored own estimate
        r2.update(raw_a=nz['a'], raw_a_se=nz['a_se'], raw_bins=nz['n_bins'], raw_mw=nz['m_w'], raw_bg=nz['b_g'],
                  raw_contam=nz['contam'])  # fmt: skip
    a, step = rawgate.noise_of(r2)
    if not math.isfinite(a):  # own estimate not usable: the chain over the frames the runtime scored (pool, slope)
        a, step = chain_slope(r2, nz)
    lum = rawfeat.lum_from_sums(f['sums'], a, diffraction.r2_shift(r2) or 0.0)
    feats = {k: row.get(k) for k in merged.JPEG + merged.NOISE}
    feats['fa_p'] = cppmodel.lib_level(row)[0]  # the library's box-only p (the row's fa_p column holds the merged p)
    feats['fa_tile75'] = diffraction.tile75(row)
    feats.update(lum_r2post=lum['lum_r2post'], lum_z2_log10=lum['lum_z2_log10'])
    tot = RD.v1(feats)[0] if all(math.isfinite(lum[k]) for k in ('lum_r2post', 'lum_z2_log10')) else math.nan
    mg = merged.score(feats) if merged.which(feats) == 'main' else math.nan
    return dict(v1=tot, lum_r2post=lum['lum_r2post'], lum_z2_log10=lum['lum_z2_log10'], a=a, step=int(step), mg_main=mg)


def zone_snr(b, a_fn, bg):
    """zone SNR = m / sqrt(a m + b): m = mean of the two green planes of the AF box window (black taken off), a the Frame
    Noise slope of the frame, b the green read-noise variance (Dark Strip). -> (snr, m, a, b)"""
    import rawdetail_v2 as R

    offs = R.plane_offsets(b['ph'], b['origin'])
    pl, _ = R.split(b['win'], offs, b['black'])
    m = float(0.5 * (pl[1].mean() + pl[2].mean()))
    v = a_fn * max(m, 0.0) + bg
    return (m / math.sqrt(v) if v > 0 else float('nan')), m


def read_job(job):
    """(idx, rel, box) -> dict of the readings of the AF box of one candidate"""
    import edge as E
    import v3

    from field import cppmodel, framenoise

    idx, rel, box = job
    out = dict(idx=idx, rel=rel, err='')
    fb0 = _FALLBACK[0]
    t0 = time.perf_counter()
    try:
        row = af_row(_M.items[rel])
        rv = runtime_v1(_M.prep(rel)['path'], row)
        _M.prep(rel)['bundle']['a_lum'] = rv['a']  # the slope lum_features takes (it was the ISO in the first version)
        res = _M.measure_box(rel, tuple(box))
        out['v1_meas'] = res['readings'][1]['score']  # the Measurer's v1 with a_lum (no Diffraction Correction)
        out['v2'] = res['readings'][2]['score']
        out['v2_state'] = res['readings'][2].get('state')
        out['jpeg_j5'] = res['readings'][0]['score']
        out['fa_tile75'] = res['fa_tile75']
        out.update(v1=rv['v1'], lum_r2post=rv['lum_r2post'], lum_z2_log10=rv['lum_z2_log10'], a_lum=rv['a'], a_step=rv['step'],
                   mg_main=rv['mg_main'], mg_p=float(row['mg_p']) if row.get('mg_p') not in (None, '') else math.nan,
                   mg_model=row.get('mg_model'), raw_gate=row.get('raw_gate'),
                   fa_p_lib=cppmodel.lib_level(row)[0])  # fmt: skip
        t1 = time.perf_counter()
        sc = v3.scores(_M, rel, tuple(box))
        out['n1'], out['n4'] = sc.get('n1'), sc.get('n4')
        t2 = time.perf_counter()
        path = _M.prep(rel)['path']
        b = E.prepare_edge(path, tuple(box))
        o = E.measure(b, path, tuple(box), ('e1', 'e2'))
        out['e1'] = o['e1_t75']
        out['e1_p'] = o['e1_p']
        for k in ('e2k6_med', 'e2k6_n', 'e2_ncand', 'e2_nkept'):
            out[k] = o.get(k)
        t3 = time.perf_counter()
        try:
            fn = framenoise.measure_file(path)
            a_fn = float(fn['a'])
            out['a_src'] = 'frame'
        except Exception as e:  # noqa
            a_fn, out['a_src'] = b['a'], 'v2:' + type(e).__name__
        snr, m = zone_snr(b, a_fn, b['bgr'])
        out.update(snr=snr, m=m, a=a_fn, bgr=b['bgr'])
        out['noise_a_fallbacks'] = _FALLBACK[0] - fb0  # calls of the pooled ISO fallback during this item's readings
        out.update(
            ms_v12=1e3 * (t1 - t0),
            ms_n=1e3 * (t2 - t1),
            ms_edge=1e3 * (t3 - t2),
            ms_total=1e3 * (time.perf_counter() - t0),
        )
    except Exception as e:  # noqa
        out['err'] = repr(e)
    return out


def stage_read(a):
    work = os.path.join(a.out, 'work')
    items = json.load(open(os.path.join(work, 'items.json')))
    items = items[: a.limit] if a.limit else items
    jobs = [(it['idx'], it['rel'], it['af']) for it in items]
    rows = []
    t0 = time.time()
    with get_context('spawn').Pool(min(a.jobs, 8), init_read, (work,)) as P:
        for i, x in enumerate(P.imap(read_job, jobs, chunksize=1)):
            rows.append(x)
            if x['err']:
                print('FAIL', x['idx'], x['err'], flush=True)
            if i % 20 == 0:
                print('read', i, len(jobs), '%.0f s' % (time.time() - t0), flush=True)
    cols = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    dst = os.path.join(work, 'readings.csv' if not a.limit else 'readings_test.csv')
    with open(dst, 'w', newline='') as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(rows)
    ms = [r['ms_total'] for r in rows if not r['err']]
    print('read done', len(rows), 'errors', sum(1 for r in rows if r['err']), '%.0f s wall' % (time.time() - t0),
          'median %.0f ms per frame' % np.median(ms) if ms else '')  # fmt: skip


def stage_items(a):
    """strata, shuffle, crops (items5.py)"""
    import items5

    items5.run(a)


def stage_fix(a):
    """strata_fix.csv: the rows of the hidden strata.csv whose frame lies under the local raw root, with the readings of
    work/readings.csv (the fixed read stage of current main) in place of the old ones; the old values stay as old_<k>. v1 is
    the runtime v1 (runtime_v1), mg_p the af_field merged p of the frame (what the runtime shows), fa_p the library's
    box-only JPEG p (the old column of that name held the merged p), mg_main the merged 'main' model on the forced RAW inputs"""
    work = os.path.join(a.out, 'work')
    old = read_csv(os.path.join(R5DIR, 'strata.csv'))
    rd = {r['rel']: r for r in read_csv(os.path.join(work, 'readings.csv'))}
    items = {it['path']: it for it in json.load(open(os.path.join(work, 'items.json')))}
    rows = []
    for s in old:
        it = items.get(s['path'])
        if it is None:
            continue
        r = rd[it['rel']]
        o = dict(s)
        for k in ('v1', 'v2', 'n1', 'n4', 'e1', 'mg_p', 'fa_p', 'zone_snr'):
            o['old_' + k] = s[k] if k != 'zone_snr' else s['zone_snr']
        for k in (
            'v1',
            'v2',
            'n1',
            'n4',
            'e1',
            'mg_p',
            'mg_main',
            'lum_r2post',
            'a_lum',
            'a_step',
            'raw_gate',
            'mg_model',
            'noise_a_fallbacks',
        ):
            o[k] = r.get(k, '')  # fmt: skip
        o['fa_p'] = r['fa_p_lib']
        o['zone_snr'] = r['snr']
        rows.append(o)
    dst = os.path.join(a.out, 'strata_fix.csv')
    with open(dst, 'w', newline='') as f:
        w = csv.DictWriter(f, list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print('strata_fix', len(rows), dst)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=['select', 'af', 'cand', 'v2', 'read', 'items', 'fix'])
    ap.add_argument('--out', default=R5DIR)
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    globals()['stage_' + a.stage](a)


if __name__ == '__main__':
    main()
