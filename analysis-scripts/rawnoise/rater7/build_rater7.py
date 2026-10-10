# THROWAWAY research code (RAW Edge Width spike, round-7 BLIND phone rater, 2026-10-10). Not runtime code: nothing under
# field/, the viewer or sharplib imports it. Raw folders, drives and cards are read only (symlinks live in the scratch
# folder). The page is blind: no reading, score, ISO or file name reaches it. The ratings copy is read only (exclusions).
"""Builder of the round-7 phone rater: high-ISO thin-subject and JPEG-noedge frames, to test RAW Edge Width (proposed) inside
the Fusion Score (form F1) and the noise-gated No-Edge Rule (rescue). README.md in this folder.

Stages (all output goes to --out, default $MAGPIE_SCRATCH/rater7):

  read   the pool of the round-6 af_ungated run (work of rater6): every frame that is new (not in rounds 1-6, the 854 set, nor
         graded in the ratings copy), a single AF box of at least 96 px, RAW gate on, and either JPEG `noedge` at Ln >= L_R or
         scored by the main model at ISO >= 6400 (or Ln >= L_R). RAW Edge Width readings (spike code edgewidth/extract.py,
         eagle's constants unchanged) -> work/pool7.csv (frame table), work/ew7.csv (readings), work/links
  pick   F1 and M0 fits on the 854 set (spike D5 form, ISO >= 1600, all rows), the strata, the rescue rate of the pool ->
         strata.csv (hidden), work/rescue.txt, items.json (blind: position, id, crop size and zone only)
  crops  wide 100 % context crops img/<n>_x.jpg (rater6's items6.wide_job)
  overlays  edge overlays img/<n>_e.png: the confirmed core of the RAW Edge Width mask (what the reading measures), same geometry
         as the crop; items.json gets 'e' (1 when drawn: state edge or texture)

Usage: build_rater7.py <stage> [--out DIR] [--jobs N]
Env: MAGPIE_SCRATCH (holds rater6/ with the af_ungated run, rawnoise/ and edgewidth/), MAGPIE_RAWS. Run it through a python with
the spike environment (the PYTHONPATH of edgewidth/, rater5/, rater6/ and rater7/).
"""

import argparse
import csv
import io
import json
import math
import os
import pickle
import sys
import time
from multiprocessing import Pool, get_context

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
RN = os.path.join(HERE, '..')
for p in (os.path.join(RN, 'edgewidth'), os.path.join(RN, 'rater6'), os.path.join(RN, 'rater5'), RN):
    sys.path.insert(0, p)
import build_rater5 as B  # noqa: E402  (single_box, read_csv, BANDS)
import items5 as I5  # noqa: E402  (shuffle_items)
import items6 as I6  # noqa: E402  (pulse_windows, wide_job)

SCRATCH = os.environ.get('MAGPIE_SCRATCH', '.')
OUT7 = os.path.join(SCRATCH, 'rater7')
R6 = os.path.join(SCRATCH, 'rater6')
EWD = os.path.join(SCRATCH, 'edgewidth')
L_R = 0.47  # rescue noise floor: Ln of the labelled set's ISO 6400 median fa_sn (eagle design C4)
SE_R = 0.35  # rescue: largest standard error of the log2 edge width (eagle design C4)
CUTS = (0.31, 0.78)  # Fusion level cuts the disagreement test uses (likely / sharp)
DP = 0.25  # disagreement: also a difference of this size in p
AGREE_DP = 0.10  # control: F1 and merged8 closer than this and on the same side of both cuts
THIN_SHARE = 0.5  # state edge means a core share <= 0.5 (eagle); thin subjects = low share, preferred
QUOTA = dict(rescue=35, noedge_none=15, disagree=35, pulse=15, control=10)
CAP = 3  # frames per burst, all strata (pulse runs may take up to PULSE_RUN)
SEED = 20261014
SHUFFLE_SEED = 20261015


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return float('nan')


def fmt(v, d=5):
    return ('%.*f' % (d, v)) if isinstance(v, float) and math.isfinite(v) else ('' if isinstance(v, float) else v)


# ---- pool ----------------------------------------------------------------------------------------------------------
def load_pool():
    """every frame of the round-6 af_ungated run -> list of dicts: identity, box, orientation, Ln, JPEG level, merged8 p and
    the exact merged8 inputs (as field/rawgate.score_frames builds them; mg_p is reproduced to 1e-15), flags new / usable"""
    import pandas as pd

    from field import cppmodel, diffraction, merged, rawgate

    f = pd.read_csv(os.path.join(R6, 'work', 'af_ungated', 'frames.csv'), low_memory=False)
    sel = {(s['tag'], s['file']): s for s in B.read_csv(os.path.join(R6, 'work', 'sel.csv'))}
    r6 = {(r['file'], r['datetime']) for r in B.read_csv(os.path.join(R6, 'strata.csv'))}  # round 6 items (shown)
    out = []
    for r in f.to_dict('records'):
        r = {k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in r.items()}
        s = sel.get((r['dir'], r['file']))
        if s is None:
            continue
        o = dict(tag=s['tag'], i=int(s['i']), file=s['file'], link=s['link'], use=s['use'], iso=float(s['iso']), band=s['band'],
                 datetime=s['datetime'], burst=s['burst'], new=int(s['eligible']) == 1 and (s['file'], s['datetime']) not in r6,
                 box=B.single_box(r), ori=str(r.get('Orientation') or ''), gate=r.get('raw_gate') == 'on', level=str(r.get('level')),
                 fa_sn=num(r.get('fa_sn')), fa_tiles=num(r.get('fa_tiles')), fd_mm=num(r.get('fd_mm')), mg_p=num(r.get('mg_p')),
                 mg_model=r.get('mg_model') or '')  # fmt: skip
        o['ln'] = merged.noise_term({'fa_sn': o['fa_sn']})
        o['ln'] = float('nan') if o['ln'] is None else o['ln']
        o['noedge'] = o['level'] == 'noedge'
        o['scored'] = o['mg_model'] == 'main' and math.isfinite(o['mg_p'])
        o['X4'] = [float('nan')] * 4
        o['X4r'] = [
            float('nan')
        ] * 3  # noedge frames: fa_p, lum_r2post, lum_z2_log10 (the rescue model drops fa_tile75)
        if o['scored']:  # the exact inputs of merged8 (rawgate.score_frames)
            lp = cppmodel.lib_level(r)[0]
            rawf, _ = rawgate.stored(r)
            if rawf:
                o['X4'] = [
                    float(lp),
                    float(diffraction.tile75(r)),
                    float(rawf['lum_r2post']),
                    float(rawf['lum_z2_log10']),
                ]
                feats = dict(
                    fa_p=o['X4'][0],
                    fa_tile75=o['X4'][1],
                    lum_r2post=o['X4'][2],
                    lum_z2_log10=o['X4'][3],
                    fa_sn=o['fa_sn'],
                )
                assert abs(merged.score(feats) - o['mg_p']) < 1e-9, ('merged8 not reproduced', o['file'])
        elif o['noedge'] and o['gate'] and o['ln'] >= L_R:
            lp = cppmodel.lib_level(r)[0]
            rawf, _ = rawgate.stored(r)
            if rawf:
                o['X4r'] = [float(lp), float(rawf['lum_r2post']), float(rawf['lum_z2_log10'])]
        out.append(o)
    return out


def want_ew(o):
    """frames that get a RAW Edge Width reading: usable box, RAW gate on, and JPEG noedge at Ln >= L_R (the pool of the rescue
    rate: new or not) or a new frame the main model scores at ISO >= 6400 or Ln >= L_R"""
    if o['box'] is None or not o['gate'] or not math.isfinite(o['ln']):
        return False
    if o['noedge']:
        return o['ln'] >= L_R
    return o['new'] and o['scored'] and all(np.isfinite(o['X4'])) and (o['iso'] >= 6400 or o['ln'] >= L_R)


def ew_job(j):
    """(key, link, box) -> dict of the reading (extract.zone_row of the spike)"""
    import extract as X
    import rawdetail_v2 as R

    key, path, box = j
    try:
        return dict(key=key, **X.zone_row(R.prepare(path, box), box))
    except Exception as e:  # noqa
        return dict(key=key, err=repr(e))


def stage_read(a):
    os.makedirs(os.path.join(a.out, 'work'), exist_ok=True)
    t0 = time.time()
    pool = load_pool()
    print('pool frames', len(pool), '%.0f s' % (time.time() - t0), flush=True)
    jobs = []
    for o in pool:
        if want_ew(o):
            d = os.path.join(a.out, 'work', 'links', o['tag'])
            os.makedirs(d, exist_ok=True)
            lp = os.path.join(d, o['file'])
            if not os.path.islink(lp):
                os.symlink(o['use'], lp)  # symlink to the raw in the raw root (read only)
            jobs.append(('%s/%s' % (o['tag'], o['file']), lp, tuple(o['box'])))
    print('readings to run', len(jobs), flush=True)
    rows = []
    with Pool(min(a.jobs, 12)) as P:
        for k, r in enumerate(P.imap(ew_job, jobs, chunksize=2)):
            if 'err' in r:
                print('FAIL', r, flush=True)
            else:
                rows.append(r)
            if k % 100 == 0:
                print('ew', k, len(jobs), '%.0f s' % (time.time() - t0), flush=True)
    cols = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    with open(os.path.join(a.out, 'work', 'ew7.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(rows)
    cc = ['tag', 'i', 'file', 'iso', 'band', 'datetime', 'burst', 'new', 'level', 'fa_sn', 'ln', 'fa_tiles', 'fd_mm', 'mg_p',
          'mg_model', 'noedge', 'scored', 'gate', 'box', 'ori', 'X0', 'X1', 'X2', 'X3']  # fmt: skip
    with open(os.path.join(a.out, 'work', 'pool7.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(cc)
        for o in pool:
            w.writerow(
                [fmt(o[c], 6) if c in o else fmt(o['X4'][int(c[1])], 6) for c in cc[:-4]] + [fmt(v, 6) for v in o['X4']]
            )
    print('done', len(rows), 'readings %.0f s' % (time.time() - t0))


# ---- strata --------------------------------------------------------------------------------------------------------
def fit_models():
    """M0 (merged8 form, refit) and F1 (+ x_E with its own Ln interaction) on all ISO >= 1600 rows of the 854 set (spike D5, as
    analyze_r6.py: stored inputs, no leave-one-out), the EB prior of the reading -> (f0, f1, mu0, tau0)"""
    import common as C

    S = C.load_set()
    Dd = S['D']
    S['Xn'] = np.stack([Dd['fa_p'], Dd['fa_tile75'], Dd['lum_r2post'], Dd['lum_z2_log10']], 1)
    eb = pickle.load(open(os.path.join(EWD, 'eb.pkl'), 'rb'))
    mu0, tau0 = eb['mu0'], eb['tau0']
    E = C.join_ew(S, C.read_ew('854'))
    x = C.xe(E['y'], E['se'], mu0, tau0)
    f0, f1, _ = C.final_models(S, x, S['iso'] >= 1600)
    import t4_fusion as T4

    keep = [0, 2, 3]  # the rescue model: F1 without fa_tile75 (design C4), x_E last
    fr = T4.fit_fus(
        np.hstack([S['Xn'][:, keep], x[:, None]]), np.zeros((S['n'], 0)), S['sn'], S['iso'], S['y_a'], S['iso'] >= 1600
    )
    return f0, f1, fr, mu0, tau0


def sig(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def side(p):
    return (p >= CUTS[0], p >= CUTS[1])


def build_table(out):
    """pool frames joined to their readings and the F1 / M0 scores -> list of dicts (frames with a reading only)"""
    import common as C

    pool = load_pool()
    ew = {r['key']: r for r in B.read_csv(os.path.join(out, 'work', 'ew7.csv'))}
    f0, f1, fr, mu0, tau0 = fit_models()
    rows = []
    for o in pool:
        e = ew.get('%s/%s' % (o['tag'], o['file']))
        if e is None:
            continue
        y, se = num(e['y']), num(e['se'])
        o['state'], o['y'], o['se'] = e['state'], y, se
        o['share'], o['n_core'], o['sat_px'] = num(e['share']), num(e['n_core']), num(e['sat_px'])
        o['s_hat'] = 2.0**y if math.isfinite(y) else float('nan')
        o['x_E'] = float(C.xe(np.array([y]), np.array([se]), mu0, tau0)[0])
        o['rescue'] = int(o['noedge'] and o['ln'] >= L_R and e['state'] == 'edge' and se <= SE_R)
        o['p_F1'] = o['p_M0'] = o['p_R'] = float('nan')
        if o['rescue'] and all(np.isfinite(o['X4r'])):
            o['p_R'] = float(sig(fr.logit(np.array([o['X4r'] + [o['x_E']]]), np.array([o['fa_sn']])))[0])
        if o['scored'] and all(np.isfinite(o['X4'])):
            X4 = np.array([o['X4']])
            sn = np.array([o['fa_sn']])
            o['p_M0'] = float(sig(f0.logit(X4, sn))[0])
            o['p_F1'] = float(sig(f1.logit(np.hstack([X4, [[o['x_E']]]]), sn))[0])
            o['dp'] = abs(o['p_F1'] - o['mg_p'])
            o['dis'] = int(side(o['p_F1']) != side(o['mg_p']) or o['dp'] >= DP)
            o['dis_x'] = int(side(o['p_F1']) != side(o['p_M0']) or abs(o['p_F1'] - o['p_M0']) >= 0.15)  # driven by x_E
            o['agree'] = int(side(o['p_F1']) == side(o['mg_p']) and o['dp'] < AGREE_DP)
        rows.append(o)
    return rows


def level_of(p):
    from field import merged

    return merged.level(p) if math.isfinite(p) else 'noedge'


def choose(rows, rng):
    """-> (list of (row, stratum), dict of short notes)"""
    used, taken, chosen, notes = {}, set(), [], {}
    key = lambda o: (o['tag'], o['file'])  # noqa: E731
    shuf = lambda l: [l[j] for j in rng.permutation(len(l))]  # noqa: E731
    new = [o for o in rows if o['new']]

    def take(lst, st, n, cap=CAP):
        got = 0
        for o in lst:
            if got >= n:
                break
            if key(o) in taken or used.get(o['tag'], 0) >= cap:
                continue
            taken.add(key(o))
            used[o['tag']] = used.get(o['tag'], 0) + 1
            chosen.append((o, st))
            got += 1
        if got < n:
            notes[st] = 'short: %d of %d' % (got, n)
        return got

    def by_iso(lst):  # spread over ISO values round robin, shuffled inside
        g = {}
        for o in lst:
            g.setdefault(o['iso'], []).append(o)
        out = []
        while any(g.values()):
            for k in sorted(g):
                if g[k]:
                    out.append(g[k].pop(0))
        return out

    ne = [o for o in new if o['noedge'] and o['ln'] >= L_R]
    resc = [o for o in ne if o['rescue']]
    top = [
        o for o in resc if level_of(o['p_R']) in ('sharp', 'likely')
    ]  # the rescued-sharp precision is the test: these first
    take(shuf(top), 'rescue', QUOTA['rescue'])
    take(
        by_iso(shuf([o for o in resc if id(o) not in {id(t) for t in top}])),
        'rescue',
        QUOTA['rescue'] - sum(1 for _, s in chosen if s == 'rescue'),
    )
    notes.pop('rescue', None)
    none = [o for o in ne if o['state'] in ('none', 'texture')]
    take(by_iso(shuf(none)), 'noedge_none', QUOTA['noedge_none'])
    if notes.get('noedge_none'):  # fill from noedge frames the rescue would not fire on (lowsnr, edge with large se)
        rest = [o for o in ne if not o['rescue'] and o['state'] not in ('none', 'texture')]
        take(by_iso(shuf(rest)), 'noedge_none', QUOTA['noedge_none'] - sum(1 for _, s in chosen if s == 'noedge_none'))
    # pulse: bursts whose focus distance moves (items6.pulse_windows over every frame of the burst); runs of 3-5 usable frames
    valid = {key(o) for o in new}
    allsel = B.read_csv(os.path.join(R6, 'work', 'sel.csv'))
    pw = I6.pulse_windows(allsel, fdtab, valid)
    byk = {key(o): o for o in new}
    tags = shuf(sorted(pw))
    tags.sort(key=lambda t: -pw[t][2])
    npulse = 0
    for t in tags:
        if npulse >= QUOTA['pulse']:
            break
        fr = [byk[(t, f)] for f in pw[t][1] if (t, f) in byk and key(byk[(t, f)]) not in taken]
        fr = fr[: QUOTA['pulse'] - npulse]
        if len(fr) >= 3 or (fr and npulse and False):
            npulse += take(fr, 'pulse', len(fr), cap=I6.PULSE_RUN)
    if npulse < QUOTA['pulse']:
        notes['pulse'] = 'short: %d of %d' % (npulse, QUOTA['pulse'])
    sc = [o for o in new if o['scored'] and all(np.isfinite(o['X4'])) and (o['iso'] >= 6400 or o['ln'] >= L_R)]
    dis = [o for o in sc if o['dis']]
    # the F1 versus merged8 gap includes the refit difference of the two forms; frames where x_E itself moves the score (F1 against
    # the refit M0, dis_x) come first, then thin subjects (state edge, low core share), then the larger gap
    head = sorted(
        [o for o in dis if o['dis_x']],
        key=lambda o: (o['state'] != 'edge', round(o['share'], 1) if math.isfinite(o['share']) else 9, -o['dp']),
    )
    tail = sorted(
        [o for o in dis if not o['dis_x']],
        key=lambda o: (o['state'] != 'edge', round(o['share'], 1) if math.isfinite(o['share']) else 9, -o['dp']),
    )
    notes['disagree_pool'] = (
        '%d disagree (F1 vs merged8) of %d scored high-noise new frames; x_E-driven %d (state edge %d)'
        % (len(dis), len(sc), len(head), sum(o['state'] == 'edge' for o in head))
    )
    take(head + tail, 'disagree', QUOTA['disagree'])
    ctl = [o for o in sc if o['agree']]
    want = {'sharp': 3, 'likely': 3, 'unsure': 2, 'soft': 2}
    for lv, n in want.items():
        take(shuf([o for o in ctl if level_of(o['mg_p']) == lv]), 'control', n)
    got = sum(1 for _, s in chosen if s == 'control')
    if got < QUOTA['control']:
        take(shuf(ctl), 'control', QUOTA['control'] - got)
    return chosen, notes


fdtab = {}  # (tag, file) -> dict(fd_mm) for every frame of the pool, set by stage_pick


def stage_pick(a):
    """see the module docstring"""
    from field import merged

    rows = build_table(a.out)
    pool = load_pool()
    for o in pool:  # the focus distance track needs every frame of a burst, readings or not
        fdtab[(o['tag'], o['file'])] = dict(fd_mm=o['fd_mm'])
    rng = np.random.default_rng(SEED)
    chosen, notes = choose(rows, rng)
    order = I5.shuffle_items([(dict(o, bid=o['tag']), st) for o, st in chosen], np.random.default_rng(SHUFFLE_SEED))
    # rescue rate of the pool (all frames, new or not): JPEG noedge, RAW gate on, single box, Ln >= L_R
    allrows = rows
    ne_all = [o for o in allrows if o['noedge'] and o['ln'] >= L_R]
    nresc = sum(o['rescue'] for o in ne_all)
    ne394 = [o for o in pool if o['noedge'] and o['gate']]
    ne_box = [o for o in ne_all]
    txt = [
        'rescue rate of the pool (round-6 af_ungated run, home folders, new and old frames)',
        'JPEG noedge frames, RAW gate on: %d (single AF box of >= 96 px: %d)' % (len(ne394), sum(o['box'] is not None for o in ne394)),
        'of them Ln >= %.2f (high noise), with a reading: %d' % (L_R, len(ne_all)),
        'rescue fires (state edge, se <= %.2f): %d  = %.3f of the high-noise noedge frames, %.3f of all gate-on noedge frames' % (
            SE_R, nresc, nresc / max(1, len(ne_all)), nresc / max(1, len(ne394))),
        'states of the high-noise noedge frames: ' + ', '.join('%s %d' % (s, sum(o['state'] == s for o in ne_all)) for s in ('none', 'texture', 'edge', 'lowsnr')),
        'rescued frames by rescue-model level: ' + ', '.join('%s %d' % (l, sum(level_of(o['p_R']) == l for o in ne_all if o['rescue'])) for l in ('sharp', 'likely', 'unsure', 'soft')),
        'edge with se > %.2f (no rescue): %d' % (SE_R, sum(o['state'] == 'edge' and o['se'] > SE_R for o in ne_all)),
        'new (rater 7 eligible) among them: %d, rescue %d' % (sum(o['new'] for o in ne_all), sum(o['rescue'] for o in ne_all if o['new'])),
        'notes: ' + json.dumps(notes),
    ]  # fmt: skip
    open(os.path.join(a.out, 'work', 'rescue.txt'), 'w').write('\n'.join(txt) + '\n')
    print('\n'.join(txt))
    os.makedirs(os.path.join(a.out, 'img'), exist_ok=True)
    cols = ['idx', 'id', 'stratum', 'burst', 'tag', 'i', 'file', 'datetime', 'iso', 'band', 'box', 'orientation', 'level_m8', 'p_m8',
            'level_F1', 'p_F1', 'p_M0', 'p_R', 'level_R', 'x_E', 's_hat', 'se', 'state', 'share', 'ln', 'fa_tiles', 'noedge', 'rescue', 'fd_mm']  # fmt: skip
    with open(os.path.join(a.out, 'strata.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(cols)
        for n, (o, st) in enumerate(order):
            w.writerow([n, 'i%03d' % n, st, o['burst'], o['tag'], o['i'], o['file'], o['datetime'], int(o['iso']), o['band'],
                        ','.join(str(v) for v in o['box']), o['ori'], level_of(o['mg_p']), fmt(o['mg_p']), level_of(o['p_F1']) if not o['noedge'] else 'noedge',
                        fmt(o['p_F1']), fmt(o['p_M0']), fmt(o['p_R']), level_of(o['p_R']) if o['rescue'] else '', fmt(o['x_E']), fmt(o['s_hat']), fmt(o['se']), o['state'], fmt(o['share']), fmt(o['ln']),
                        fmt(o['fa_tiles'], 1), int(o['noedge']), o['rescue'], fmt(o['fd_mm'], 1)])  # fmt: skip
    json.dump(
        dict(items=[dict(idx=n, id='i%03d' % n) for n in range(len(order))]),
        open(os.path.join(a.out, 'items.json'), 'w'),
    )
    print('items', len(order))
    for st in QUOTA:
        s = [o for o, t in order if t == st]
        print(
            '%-12s %3d  ISO %s  bursts %d'
            % (
                st,
                len(s),
                dict(sorted({int(i): sum(1 for o in s if o['iso'] == i) for i in {o['iso'] for o in s}}.items())),
                len({o['tag'] for o in s}),
            )
        )
    print(
        'ISO overall',
        dict(sorted({int(i): sum(1 for o, _ in order if o['iso'] == i) for i in {o['iso'] for o, _ in order}}.items())),
    )


WIDE7 = (
    560,
    720,
)  # crop of the page at 100 % (rater6: 900 x 1200): a little wider than the phone stage (about 400 x 640 css px)


def wide_job7(job):
    """items6.wide_job with this round's crop size (set in the worker process)"""
    I6.WIDE_W, I6.WIDE_H = WIDE7
    return I6.wide_job(job)


def stage_crops(a):
    """wide crops img/<n>_x.jpg and the 'x' entry (size, zone) of every item of items.json"""
    img = os.path.join(a.out, 'img')
    os.makedirs(img, exist_ok=True)
    rows = B.read_csv(os.path.join(a.out, 'strata.csv'))
    jobs = [(int(r['idx']), os.path.join(a.out, 'work', 'links', r['tag'], r['file']), tuple(int(v) for v in r['box'].split(',')),
             r['orientation'], img) for r in rows]  # fmt: skip
    t0 = time.time()
    with get_context('spawn').Pool(min(a.jobs, 6)) as P:
        res = {r['n']: r for r in P.imap_unordered(wide_job7, jobs, chunksize=2)}
    print('wide crops %d in %.0f s' % (len(res), time.time() - t0))
    p = os.path.join(a.out, 'items.json')
    d = json.load(open(p))
    for it in d['items']:
        r = res[it['idx']]
        it['x'] = dict(size=r['size'], zone=r['zone'])
    json.dump(d, open(p + '.tmp', 'w'))
    os.replace(p + '.tmp', p)


CORE_RGBA = (255, 0, 200, 110)  # overlay colour of the core pixels (magenta, semi-transparent)


def overlay_job(job):
    """(n, path, box, orientation, img folder, state) -> dict(n, e) after writing <n>_e.png: the RAW Edge Width core mask as an RGBA
    image of the exact size and orientation of <n>_x.jpg (wide_job geometry), one 2 x 2 sensor px block per core pixel. e = 1
    when drawn (state edge or texture), 0 for none / lowsnr (nothing drawn, no file)."""
    from PIL import Image

    import extract as X
    import ew
    import rawdetail_v2 as R
    from field import cr3, rawfeat_cpp

    n, path, box, ori, img, state = job
    if state not in ('edge', 'texture'):
        return dict(n=n, e=0)
    b = R.prepare(path, box)
    planes, off, a, bd, wmb, _ = X.planes_of(b, box)
    r = ew.reading(planes, a, bd, off=off, excl=ew.sat_mask(planes, wmb, a, bd), keep=True)
    core = r['core']
    (sx0, sy0, _, _), _ = rawfeat_cpp.box_window(box, b['crop'][0], b['crop'][1], b['sensor'][0], b['sensor'][1])
    offs = rawfeat_cpp.plane_offsets(b['ph'], (sx0, sy0))
    q = ew.NAMES.index('G1')
    _, jpg = cr3.read_cr3(path)
    fw, fh = Image.open(io.BytesIO(jpg)).size
    x0, y0, x1, y1 = box
    swap = ori in I6.ORI and ori in ('Rotate 270 CW', 'Rotate 90 CW')
    zw, zh = (y1 - y0, x1 - x0) if swap else (x1 - x0, y1 - y0)
    W = max(WIDE7[0], zw + 2 * I6.WIDE_MARGIN)
    H = max(WIDE7[1], zh + 2 * I6.WIDE_MARGIN)
    rw, rh = (H, W) if swap else (W, H)
    rw, rh = min(rw, fw), min(rh, fh)
    cx0 = int(min(max(round((x0 + x1) / 2 - rw / 2), 0), fw - rw))
    cy0 = int(min(max(round((y0 + y1) / 2 - rh / 2), 0), fh - rh))
    canvas = np.zeros((rh, rw, 4), np.uint8)
    ii, jj = np.nonzero(core)
    jx = sx0 + offs[q][1] + 2 * jj - b['crop'][0] - cx0  # JPEG px of the 2 x 2 block, in the stored crop
    jy = sy0 + offs[q][0] + 2 * ii - b['crop'][1] - cy0
    for dy in (0, 1):
        for dx in (0, 1):
            xx, yy = jx + dx, jy + dy
            ok = (xx >= 0) & (xx < rw) & (yy >= 0) & (yy < rh)
            canvas[yy[ok], xx[ok]] = CORE_RGBA
    im = Image.fromarray(canvas, 'RGBA')
    rot = getattr(getattr(Image, 'Transpose', Image), I6.ORI[ori]) if ori in I6.ORI else None
    if rot is not None:
        im = im.transpose(rot)
    im.save(os.path.join(img, f'{n}_e.png'), optimize=True)
    return dict(n=n, e=1, size=list(im.size))


def stage_overlays(a):
    """edge overlays img/<n>_e.png of the items with a measured edge, and the 'e' entry of every item of items.json"""
    img = os.path.join(a.out, 'img')
    rows = B.read_csv(os.path.join(a.out, 'strata.csv'))
    jobs = [(int(r['idx']), os.path.join(a.out, 'work', 'links', r['tag'], r['file']), tuple(int(v) for v in r['box'].split(',')),
             r['orientation'], img, r['state']) for r in rows]  # fmt: skip
    t0 = time.time()
    with get_context('spawn').Pool(min(a.jobs, 6)) as P:
        res = {r['n']: r for r in P.imap_unordered(overlay_job, jobs, chunksize=2)}
    p = os.path.join(a.out, 'items.json')
    d = json.load(open(p))
    for it in d['items']:
        r = res[it['idx']]
        it['e'] = r['e']
        if r['e']:
            assert r['size'] == it['x']['size'], ('overlay size differs from the crop', it['idx'])
    json.dump(d, open(p + '.tmp', 'w'))
    os.replace(p + '.tmp', p)
    print('overlays %d drawn of %d in %.0f s' % (sum(r['e'] for r in res.values()), len(res), time.time() - t0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=('read', 'pick', 'crops', 'overlays'))
    ap.add_argument('--out', default=OUT7)
    ap.add_argument('--jobs', type=int, default=12)
    a = ap.parse_args()
    {'read': stage_read, 'pick': stage_pick, 'crops': stage_crops, 'overlays': stage_overlays}[a.stage](a)


if __name__ == '__main__':
    main()
