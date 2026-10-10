# THROWAWAY research code (spot check 8, re-grade of the round-2 grass-over-sky frames: merged9 against merged8, 2026-10-10). Not
# runtime code: nothing under field/, the viewer or sharplib imports it. Raw folders are read only (symlinks live in the
# scratch folder). The page is blind (raterkit): the whole AF zone, the measured-edge overlay and the buttons; no score reaches it.
"""Builder of the spot-check-8 round (raterkit config round.toml in this folder).

Question: on the frames behind the 296 round-2 tiles (egc-fb/tiles_ranks.csv: the 77 FB tiles = grass or twigs over a flat
background that the detectors call sharp and the user graded soft, plus 219 other tiles), which of the proposed Fusion form
merged9 (merged8 plus RAW Edge Width x_E with its own noise interaction, spike form F1) and the shipped merged8 follows a blind
re-grade of the whole AF zone? About 30 disagreement frames and 4 controls, hidden strata (the round-2 pick and the FB flag
among them). The frames were shown in earlier rounds: the round config sets exclusion = allow.

Stages (output in $MAGPIE_SCRATCH/spot8, work2/ holds the tables; af_field output in work2/af, run by run_af2.sh on links2):

  read   RAW Edge Width readings (spike code, eagle's constants unchanged) of every frame that merged8 scores with the RAW gate
         on and a single AF zone of at least BOX_MIN px -> work2/ew.csv
  pick   merged8 and merged9 on the SAME corrected runtime inputs, ranking and selection -> work2/cand.csv (all), work2/picks.csv,
         work2/pick.txt. --drop file,file leaves out frames that the contact-sheet review rejected; the next candidates refill.
  build  measured-edge overlays, raterkit items.build (exclusion allow), README of the round -> the round folder

merged8 p is the runtime mg_p of the new af_field run (detector off, cpp backend, the sharplib build of round 6): it is asserted
equal to merged.score of the exact runtime inputs (cppmodel.lib_level, diffraction.tile75, rawgate.stored) to 1e-9 for every
scored frame, and equal to the corrected refit of the merged8 form (T4.fit_fus on the 854 set's corrected inputs, c1_repro.py)
within REFIT_TOL. merged9 is the form F1 of c5_tiles.py fitted the same way (corrected inputs of the 854 set, ISO >= 1600 rows,
x_E with the EB prior of eb.pkl); its weights are compared with notes/2026-10-10-fusion-calibration-spike.md section 5.

Usage: spot8.py <stage> [--jobs N] [--n-dis N] [--drop FILE,FILE]. Run through the spike python (py.sh in the scratch folder).
"""

import argparse
import csv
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
for p in (
    os.path.join(RN, 'edgewidth'),
    os.path.join(RN, 'rater6'),
    os.path.join(RN, 'rater5'),
    RN,
):
    sys.path.insert(0, p)
sys.path.insert(0, os.path.join(RN, '..', 'rater'))

SCRATCH = os.environ.get('MAGPIE_SCRATCH', '.')
OUT = os.path.join(SCRATCH, 'spot8')
WORK = os.path.join(OUT, 'work2')
LINKS = os.path.join(OUT, 'links2')
AFD = os.path.join(WORK, 'af')
EWD = os.path.join(SCRATCH, 'edgewidth')
TILES = os.path.join(SCRATCH, 'egc-fb', 'tiles_ranks.csv')
RAWS = os.environ.get('MAGPIE_RAWS', '')

BOX_MIN = 96  # smallest side of the AF zone (embedded-JPEG px)
ZONE_MAX = 600  # longest side of the AF zone (embedded-JPEG px); a larger zone is left out
GAP_S = (
    3.0  # frames of one folder closer in time than this belong to one burst (the bootstrap unit and the per-burst cap)
)
REFIT_TOL = 1e-6  # merged8 corrected refit against the runtime p
CUTS = (0.78, 0.31, 0.14)  # sharp, likely, unsure (merged.LEVELS)
FLIP_W = 0.15  # rank score = |p9 - p8| + FLIP_W when the two sit on different levels and |p9 - p8| >= FLIP_MIN_DP
FLIP_MIN_DP = 0.05  # a level flip over a hair (the p values straddle a cut) does not count
MIN_SC = 0.05  # a disagreement item has a rank score of at least this
N_DIS = 30  # items that are not controls
FB_MAX = 20  # at most this many of them are FB frames (the largest rank scores first)
CAP = 2  # items per burst
N_CTL = 4  # controls: both forms agree
AGREE_DP = 0.10  # control: |p9 - p8| below this and the same level
SEED = 20261016  # control shuffle seed
LEVELS = ['soft', 'unsure', 'likely', 'sharp']


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return float('nan')


def read_csv(path):
    with open(path, newline='') as f:
        return list(csv.DictReader(f))


def level_of(p):
    """level index 3 sharp, 2 likely, 1 unsure, 0 soft of a merged p at the shipped cuts"""
    return int(p >= CUTS[2]) + int(p >= CUTS[1]) + int(p >= CUTS[0])


def key(o):
    return '%s/%s' % (o['dir'], o['file'])


# ---- frames --------------------------------------------------------------------------------------------------------
def load_frames():
    """frames of the new af_field run (links2) -> list of dicts: identity, AF zone, orientation, Ln, merged8 p and its exact inputs
    (as field/rawgate.score_frames builds them; mg_p is reproduced to 1e-9 per frame, asserted), the round-2 tile (old pick, FB
    flag, ISO of the tile row) and a burst id by time gap"""
    import pandas as pd
    import build_rater5 as B

    from field import cppmodel, diffraction, merged, rawgate

    tiles = {}
    for r in read_csv(TILES):
        p = r['rel'].split('/')
        tiles[('_'.join(p[:2]) if p[0] == 'park1' else p[0], p[-1])] = r
    f = pd.read_csv(os.path.join(AFD, 'frames.csv'), low_memory=False)
    out = []
    for r in f.to_dict('records'):
        r = {k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in r.items()}
        t = tiles.get((r['dir'], r['file']))
        if t is None:
            continue
        o = dict(dir=r['dir'], file=r['file'], use=os.path.realpath(os.path.join(LINKS, r['dir'], r['file'])), datetime=r['time'],
                 iso=float(r['iso']), box=B.single_box(r), ori=str(r.get('Orientation') or ''), gate=r.get('raw_gate') == 'on',
                 fa_sn=num(r.get('fa_sn')), mg_p=num(r.get('mg_p')), old_pick=t['pick'], fb=int(t['fb']), tile=t['box'])  # fmt: skip
        o['ln'] = merged.noise_term({'fa_sn': o['fa_sn']})
        o['ln'] = float('nan') if o['ln'] is None else o['ln']
        o['scored'] = (r.get('mg_model') or '') == 'main' and math.isfinite(o['mg_p'])
        o['X4'] = [float('nan')] * 4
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
        out.append(o)

    # bursts: one folder, time-ordered, a gap of more than GAP_S starts a new burst
    def secs(s):
        h = s.split(' ')[1]
        return int(h[0:2]) * 3600 + int(h[3:5]) * 60 + float(h[6:11])

    for d in sorted({o['dir'] for o in out}):
        fr = sorted([o for o in out if o['dir'] == d], key=lambda o: (o['datetime'][:10], secs(o['datetime'])))
        b, last = 0, None
        for o in fr:
            t = (o['datetime'][:10], secs(o['datetime']))
            if last is not None and (t[0] != last[0] or t[1] - last[1] > GAP_S):
                b += 1
            o['burst'] = '%s-b%02d' % (d, b)
            last = t
    return out


def candidates(frames):
    """frames scored by merged8 with all four inputs, RAW gate on, one AF zone of BOX_MIN..ZONE_MAX px"""
    out = []
    for o in frames:
        if not (
            o['scored'] and all(np.isfinite(o['X4'])) and o['gate'] and o['box'] is not None and math.isfinite(o['ln'])
        ):
            continue
        b = o['box']
        w, h = b[2] - b[0], b[3] - b[1]
        if min(w, h) < BOX_MIN or max(w, h) > ZONE_MAX:
            continue
        out.append(o)
    return out


# ---- stage read ----------------------------------------------------------------------------------------------------
def ew_job(j):
    """(key, link, box) -> dict of the reading (extract.zone_row of the spike)"""
    import extract as X
    import rawdetail_v2 as R

    k, path, box = j
    try:
        return dict(key=k, **X.zone_row(R.prepare(path, box), box))
    except Exception as e:  # noqa
        return dict(key=k, err=repr(e))


def stage_read(a):
    t0 = time.time()
    cand = candidates(load_frames())
    jobs = [(key(o), os.path.join(LINKS, o['dir'], o['file']), tuple(o['box'])) for o in cand]
    print('frames with a zone to read: %d' % len(jobs), flush=True)
    rows = []
    with Pool(a.jobs) as P:
        for k, r in enumerate(P.imap(ew_job, jobs, chunksize=2)):
            if 'err' in r:
                print('FAIL', r, flush=True)
            else:
                rows.append(r)
            if k % 50 == 0:
                print('ew', k, len(jobs), '%.0f s' % (time.time() - t0), flush=True)
    cols = []
    for r in rows:
        cols += [k for k in r if k not in cols]
    with open(os.path.join(WORK, 'ew.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(rows)
    print('done', len(rows), 'readings %.0f s' % (time.time() - t0))


# ---- stage pick ----------------------------------------------------------------------------------------------------
def fit_forms():
    """merged8 form (M8r) and merged9 form (F1) fitted on the 854 set's CORRECTED inputs (S['Xn']), lambda 5, ISO >= 1600 rows
    (c1_repro.py, c5_tiles.py) -> (f8, f9, mu0, tau0, S)"""
    import common as C
    import t4_fusion as T4

    S = C.load_set()
    eb = pickle.load(open(os.path.join(EWD, 'eb.pkl'), 'rb'))
    mu0, tau0 = eb['mu0'], eb['tau0']
    E = C.join_ew(S, C.read_ew('854'))
    x = C.xe(E['y'], E['se'], mu0, tau0)
    fr = S['iso'] >= 1600
    none = np.zeros((S['n'], 0))
    f8 = T4.fit_fus(S['Xn'], none, S['sn'], S['iso'], S['y_a'], fr)
    f9 = T4.fit_fus(np.hstack([S['Xn'], x[:, None]]), none, S['sn'], S['iso'], S['y_a'], fr)
    return f8, f9, mu0, tau0, int(fr.sum())


NOTE_W9 = [
    +0.244,
    +0.119,
    +1.106,
    +1.118,
    +0.241,
    +0.376,
    -0.828,
    -0.379,
    +0.577,
    +0.519,
    +0.117,
    +0.197,
]  # notes section 5


def sig(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def stage_pick(a):
    import common as C
    from field import merged

    f8, f9, mu0, tau0, nfit = fit_forms()
    w9 = np.array(f9.w)
    msg = ['F1 (merged9) weights on %d rows: %s' % (nfit, ' '.join('%+.3f' % w for w in w9)),
           'max |w - note| %.4f (note section 5, 3 decimals)' % np.max(np.abs(np.round(w9, 3) - np.array(NOTE_W9)))]  # fmt: skip
    frames = load_frames()
    chk = [o for o in frames if o['scored'] and all(np.isfinite(o['X4']))]
    d0 = max(abs(merged.score(dict(fa_p=o['X4'][0], fa_tile75=o['X4'][1], lum_r2post=o['X4'][2], lum_z2_log10=o['X4'][3],
                                   fa_sn=o['fa_sn'])) - o['mg_p']) for o in chk)  # fmt: skip
    assert d0 < 1e-9, ('merged8 runtime p differs from mg_p', d0)
    X = np.array([o['X4'] for o in chk])
    sn = np.array([o['fa_sn'] for o in chk])
    d1 = float(np.max(np.abs(sig(f8.logit(X, sn)) - np.array([o['mg_p'] for o in chk]))))
    assert d1 < REFIT_TOL, ('merged8 corrected refit does not reproduce mg_p', d1)
    msg.append(
        'mg_p assertion: %d scored frames, max |merged.score(runtime inputs) - mg_p| = %.2e (< 1e-9)' % (len(chk), d0)
    )
    msg.append('corrected merged8 refit (M8r) against mg_p: max |p - mg_p| = %.2e (tolerance %.0e)' % (d1, REFIT_TOL))
    cand = candidates(frames)
    ew = {r['key']: r for r in read_csv(os.path.join(WORK, 'ew.csv'))}
    drop = {s for s in a.drop.split(',') if s}
    rows = []
    for o in cand:
        e = ew.get(key(o))
        if e is None:
            continue
        y, se = num(e['y']), num(e['se'])
        o['state'], o['y'], o['se'], o['share'] = e['state'], y, se, num(e['share'])
        o['x_E'] = float(C.xe(np.array([y]), np.array([se]), mu0, tau0)[0])
        o['p8'] = float(o['mg_p'])
        o['p9'] = float(sig(f9.logit(np.hstack([np.array([o['X4']]), [[o['x_E']]]]), np.array([o['fa_sn']])))[0])
        o['s_hat'] = 2.0**y if math.isfinite(y) else float('nan')
        o['l8'], o['l9'], o['dp'] = level_of(o['p8']), level_of(o['p9']), o['p9'] - o['p8']
        o['sc'] = abs(o['dp']) + FLIP_W * (o['l8'] != o['l9'] and abs(o['dp']) >= FLIP_MIN_DP)
        rows.append(o)
    # only frames with a reading (state edge or texture: a finite y and confirmed core pixels for the overlay) carry an x_E as the fit
    # rows do; the states none and lowsnr have no reading
    rows = [o for o in rows if o['state'] in ('edge', 'texture') and math.isfinite(o['y']) and math.isfinite(o['x_E'])]
    msg.append('candidates (scored, gate on, zone %d..%d px) %d; with a reading (edge or texture) %d (FB %d); dropped by review %d' % (
        BOX_MIN, ZONE_MAX, len(cand), len(rows), sum(o['fb'] for o in rows), len(drop)))  # fmt: skip
    msg.append('FB frames: scored %d, in the candidates %d' % (
        sum(o['fb'] and o['scored'] for o in frames), sum(o['fb'] for o in cand)))  # fmt: skip
    rows = [o for o in rows if o['file'] not in drop]
    rng = np.random.default_rng(SEED)
    used, chosen, taken = {}, [], set()

    def take(lst, st, n):
        got = 0
        for o in lst:
            if got >= n:
                break
            if id(o) in taken or used.get(o['burst'], 0) >= CAP:
                continue
            used[o['burst']] = used.get(o['burst'], 0) + 1
            taken.add(id(o))
            chosen.append((o, st))
            got += 1
        return got

    def order(l):  # the largest rank score first; ISO >= 1600 before lower ISO
        return sorted(l, key=lambda o: (o['iso'] < 1600, -o['sc']))

    # FB frames first (the round-2 grass-over-sky tiles), the largest rank score first, at most FB_MAX of the N_DIS: the two forms
    # agree on most of them, so the rest of the items go to frames where they disagree
    fb = sorted([o for o in rows if o['fb']], key=lambda o: -o['sc'])
    nf = 0
    for o in fb:
        if nf >= min(FB_MAX, a.n_dis):
            break
        if o['sc'] >= MIN_SC:
            nf += take([o], 'p9_higher' if o['dp'] > 0 else 'p9_lower', 1)
        elif sum(1 for x, _ in chosen if x['fb']) < FB_MAX:
            nf += take([o], 'agree_fb', 1)
    dis = [o for o in rows if o['sc'] >= MIN_SC and not o['fb']]
    up, dn = order([o for o in dis if o['dp'] > 0]), order([o for o in dis if o['dp'] < 0])
    # alternate the directions one by one
    while len(chosen) < a.n_dis:
        n0 = len(chosen)
        nu = sum(s == 'p9_higher' for _, s in chosen)
        nd = sum(s == 'p9_lower' for _, s in chosen)
        if nu <= nd:
            take(up, 'p9_higher', 1) or take(dn, 'p9_lower', 1)
        else:
            take(dn, 'p9_lower', 1) or take(up, 'p9_higher', 1)
        if len(chosen) == n0:
            break
    ctl_all = [o for o in rows if o['l8'] == o['l9'] and abs(o['dp']) < AGREE_DP]
    shuf = lambda l: [l[j] for j in rng.permutation(len(l))]  # noqa: E731
    fbc = [o for o in ctl_all if o['fb']]
    take(shuf([o for o in fbc if o['l8'] >= 2]), 'control', N_CTL // 2)
    take(shuf([o for o in fbc if o['l8'] < 2]), 'control', N_CTL // 2)
    n_ctl = sum(s == 'control' for _, s in chosen)
    if n_ctl < N_CTL:
        take(shuf([o for o in ctl_all if not o['fb']]), 'control', N_CTL - n_ctl)
    msg.append('controls available (same level, |dp| < %.2f): FB %d, all %d' % (AGREE_DP, len(fbc), len(ctl_all)))
    cols = ['stratum', 'dir', 'file', 'datetime', 'burst', 'iso', 'band', 'ln', 'box', 'ori', 'use', 'p8', 'p9', 'l8', 'l9', 'x_E',
            's_hat', 'se', 'state', 'share', 'fb', 'old_pick']  # fmt: skip
    from raterkit import analysis as A

    def rowof(o, st):
        return [st, o['dir'], o['file'], o['datetime'], o['burst'], int(o['iso']), A.iso_band(o['iso']), '%.4f' % o['ln'],
                ','.join(str(v) for v in o['box']), o['ori'], o['use'], '%.5f' % o['p8'], '%.5f' % o['p9'], LEVELS[o['l8']],
                LEVELS[o['l9']], '%.4f' % o['x_E'], '%.4f' % o['s_hat'], '%.4f' % o['se'], o['state'], '%.4f' % o['share'],
                o['fb'], o['old_pick']]  # fmt: skip

    with open(os.path.join(WORK, 'picks.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(cols)
        for o, st in chosen:
            w.writerow(rowof(o, st))
    with open(os.path.join(WORK, 'cand.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(cols)
        for o in sorted(rows, key=lambda o: -o['sc']):
            w.writerow(rowof(o, ''))
    ch = [o for o, _ in chosen]
    dd = [(o, s) for o, s in chosen if s in ('p9_higher', 'p9_lower')]
    msg.append('picked %d (disagree %d, FB agree %d, control %d); direction: p9 higher %d, p9 lower %d; FB frames %d of %d; level flips among disagree %d' % (
        len(ch), len(dd), sum(s == 'agree_fb' for _, s in chosen), sum(s == 'control' for _, s in chosen), sum(s == 'p9_higher' for _, s in dd), sum(s == 'p9_lower' for _, s in dd),
        sum(o['fb'] for o in ch), len(ch), sum(o['l8'] != o['l9'] for o, _ in dd)))  # fmt: skip
    for nm, fn in (('ISO', lambda o: int(o['iso'])), ('folder', lambda o: o['dir']), ('burst', lambda o: o['burst'])):
        c = {}
        for o in ch:
            c[fn(o)] = c.get(fn(o), 0) + 1
        msg.append(
            '%s: %s'
            % (
                nm,
                dict(sorted(c.items())) if nm != 'burst' else '%d bursts, max %d per burst' % (len(c), max(c.values())),
            )
        )
    msg.append(
        '|dp| of the disagree items: min %.3f, median %.3f, max %.3f'
        % tuple(np.quantile([abs(o['dp']) for o, _ in dd], [0, 0.5, 1]))
    )
    open(os.path.join(WORK, 'pick.txt'), 'w').write('\n'.join(msg) + '\n')
    print('\n'.join(msg))


# ---- stage build ---------------------------------------------------------------------------------------------------
CORE_RGBA = (255, 0, 200, 110)  # overlay colour of the core pixels (magenta, semi-transparent), as round 7


def overlay_zone(path, box):
    """RGBA array of the zone's size: the confirmed core of the RAW Edge Width mask (what the reading measures), one 2 x 2 sensor
    px block per core pixel in embedded-JPEG px (the geometry of round 7's overlay_job)"""
    import extract as X
    import ew
    import rawdetail_v2 as R
    from field import rawfeat_cpp

    b = R.prepare(path, box)
    planes, off, a, bd, wmb, _ = X.planes_of(b, box)
    r = ew.reading(planes, a, bd, off=off, excl=ew.sat_mask(planes, wmb, a, bd), keep=True)
    core = r['core']
    (sx0, sy0, _, _), _ = rawfeat_cpp.box_window(box, b['crop'][0], b['crop'][1], b['sensor'][0], b['sensor'][1])
    offs = rawfeat_cpp.plane_offsets(b['ph'], (sx0, sy0))
    q = ew.NAMES.index('G1')
    x0, y0, x1, y1 = box
    canvas = np.zeros((y1 - y0, x1 - x0, 4), np.uint8)
    ii, jj = np.nonzero(core)
    jx = sx0 + offs[q][1] + 2 * jj - b['crop'][0] - x0  # JPEG px of the 2 x 2 block, relative to the zone
    jy = sy0 + offs[q][0] + 2 * ii - b['crop'][1] - y0
    for dy in (0, 1):
        for dx in (0, 1):
            xx, yy = jx + dx, jy + dy
            ok = (xx >= 0) & (xx < x1 - x0) & (yy >= 0) & (yy < y1 - y0)
            canvas[yy[ok], xx[ok]] = CORE_RGBA
    return canvas, int(core.sum())


def _ov(j):
    k, path, box = j
    return k, overlay_zone(path, box)


README = """spot8 round (blind re-grade of the AF zone of the round-2 grass-over-sky frames)

Frames: the frames behind the 296 round-2 tiles (egc-fb/tiles_ranks.csv). Most were shown in earlier rounds, so the config sets
exclusion = allow: this round deliberately re-grades them. strata.csv (private) holds the round-2 pick (old_pick) and the FB flag
(fb = the round-2 FB tile set) next to p8 (merged8), p9 (merged9) and their levels. The page shows the whole AF zone (fit view) with
the measured edges highlighted; the old round-2 tile is not shown.
"""


def stage_build(a):
    from raterkit import config, items

    cfg = config.load(os.path.join(HERE, 'round.toml'))
    P = read_csv(os.path.join(WORK, 'picks.csv'))
    jobs = [
        (
            '%s/%s' % (r['dir'], r['file']),
            os.path.join(LINKS, r['dir'], r['file']),
            tuple(int(v) for v in r['box'].split(',')),
        )
        for r in P
    ]
    with get_context('spawn').Pool(min(a.jobs, 6)) as Pl:
        ov = dict(Pl.map(_ov, jobs, chunksize=2))
    rows = []
    for r, j in zip(P, jobs):
        img, ncore = ov[j[0]]
        assert ncore > 0, ('no core pixels for an edge item', j[0])
        st = {
            k: r[k]
            for k in (
                'stratum',
                'dir',
                'iso',
                'band',
                'ln',
                'p8',
                'p9',
                'l8',
                'l9',
                'x_E',
                's_hat',
                'se',
                'state',
                'share',
                'fb',
                'old_pick',
            )
        }
        st['folder'] = st.pop('dir')
        st['level_m8'], st['level_m9'] = st.pop('l8'), st.pop('l9')
        rows.append(dict(source=j[1], file=r['file'], datetime=r['datetime'], burst=r['burst'], box=r['box'], orientation=r['ori'],
                         strata=st, highlight=img))  # fmt: skip
    items.build(rows, cfg, force=True)
    open(os.path.join(cfg['dir'], 'README.md'), 'w').write(README)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=('read', 'pick', 'build'))
    ap.add_argument('--jobs', type=int, default=12)
    ap.add_argument('--n-dis', type=int, default=N_DIS)
    ap.add_argument('--drop', default='')
    a = ap.parse_args()
    {'read': stage_read, 'pick': stage_pick, 'build': stage_build}[a.stage](a)


if __name__ == '__main__':
    main()
