# THROWAWAY research code (spot check 8: merged9 against merged8 on thin subjects over a flat background, 2026-10-10). Not
# runtime code: nothing under field/, the viewer or sharplib imports it. Raw folders are read only (symlinks live in the
# scratch folder). The page is blind (raterkit): the crop, the measured-edge overlay and the buttons; no score reaches it.
"""Builder of the spot-check-8 round (raterkit config round.toml in this folder).

Question: where the proposed Fusion form merged9 (merged8 plus RAW Edge Width x_E with its own noise interaction, spike form F1)
and the shipped merged8 disagree most on thin subjects over a flat background (grass, twigs over sky), which one follows the
user's grade? About 30 frames, blind, hidden strata.

Stages (output in $MAGPIE_SCRATCH/spot8, work/ holds the intermediate tables):

  flat   pool of the round-6 af_ungated run (home folders): candidates = scored by merged8, ISO >= 1600, a single AF box of at
         least 96 px, RAW gate on, never shown or graded (the exclusion registry). Flat share of each zone from the embedded
         JPEG -> work/flat.csv
  read   RAW Edge Width readings (spike code, eagle's constants unchanged) of the candidates with flat share >= FLAT_MIN that
         the round-7 readings (rater7/work/ew7.csv) do not have -> work/ew8.csv
  pick   merged8 and merged9 on the SAME corrected runtime inputs, selection -> work/picks.csv, work/pick.txt
  build  measured-edge overlays, symbolic links, raterkit items.build -> the round folder (items.json, img/, strata.csv)

merged8 p is the runtime mg_p: it is asserted equal to merged.score of the exact runtime inputs (cppmodel.lib_level,
diffraction.tile75, rawgate.stored) to 1e-9 for every scored frame of the pool, and equal to the corrected refit of the merged8
form (T4.fit_fus on the 854 set's corrected inputs, c1_repro.py) within REFIT_TOL. merged9 is the form F1 of c5_tiles.py fitted
the same way (corrected inputs of the 854 set, ISO >= 1600 rows, x_E with the EB prior of eb.pkl); its weights are compared with
the numbers of notes/2026-10-10-fusion-calibration-spike.md section 5.

Usage: spot8.py <stage> [--jobs N]. Run through the spike python (py.sh in the scratch folder, PYTHONPATH of edgewidth/, calib/,
rater7/ and the raterkit folder).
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
for p in (
    os.path.join(RN, 'edgewidth'),
    os.path.join(RN, 'rater6'),
    os.path.join(RN, 'rater5'),
    os.path.join(RN, 'rater7'),
    RN,
):
    sys.path.insert(0, p)
sys.path.insert(0, os.path.join(RN, '..', 'rater'))

SCRATCH = os.environ.get('MAGPIE_SCRATCH', '.')
OUT = os.path.join(SCRATCH, 'spot8')
WORK = os.path.join(OUT, 'work')
EWD = os.path.join(SCRATCH, 'edgewidth')
EW7 = os.path.join(SCRATCH, 'rater7', 'work', 'ew7.csv')

ISO_MIN = 1600  # candidates: the fit rows' ISO range
BOX_MIN = 96  # smallest side of the AF zone (px)
POOL_G = 8  # the zone's luminance is averaged over POOL_G x POOL_G px before the gradient (noise suppression)
BLOCK = 2  # a block is BLOCK x BLOCK pooled px (16 x 16 JPEG px)
FLAT_G = 5.0  # a block is flat when its mean |dx| + |dy| of the pooled luminance is below this (grey levels of 0..255); chosen from the distribution of the pool before any p was scored: at 8 px pooling the noise floor of the zones is 2 to 4
FLAT_MIN = 0.4  # large flat area: at least this share of the zone's blocks is flat
THIN_SHARE = 0.5  # RAW Edge Width state edge with a core share at most this (eagle's 'thin structure'; as round 7)
REFIT_TOL = 1e-6  # merged8 corrected refit against the runtime p
CUTS = (0.78, 0.31, 0.14)  # sharp, likely, unsure (merged.LEVELS)
FLIP_W = 0.15  # rank score = |p9 - p8| + FLIP_W when the two sit on different levels and |p9 - p8| >= FLIP_MIN_DP
FLIP_MIN_DP = 0.05  # a level flip over a hair (the p values straddle a cut) does not count
N_DIS = 28  # disagreement items (half per direction when both exist)
CAP = 2  # items per burst
N_CTL = 4  # controls: both forms agree, two sharp and two soft
AGREE_DP = 0.10  # control: |p9 - p8| below this and the same level
SEED = 20261016  # selection and shuffle seed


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


LEVELS = ['soft', 'unsure', 'likely', 'sharp']


# ---- pool ----------------------------------------------------------------------------------------------------------
def load_pool():
    """round-7 load_pool (runtime inputs of merged8, mg_p reproduced to 1e-9 per frame, asserted there), cached"""
    cache = os.path.join(WORK, 'pool.pkl')
    if os.path.isfile(cache):
        return pickle.load(open(cache, 'rb'))
    import build_rater7 as B7

    pool = B7.load_pool()
    pickle.dump(pool, open(cache, 'wb'))
    return pool


def candidates():
    """pool frames never shown or graded (registry), scored by merged8 with all four inputs, ISO >= ISO_MIN, single box"""
    from raterkit import exclude

    reg = exclude.Registry()
    pool = load_pool()
    out = []
    for o in pool:
        if not (
            o['scored'] and all(np.isfinite(o['X4'])) and o['gate'] and o['box'] is not None and o['iso'] >= ISO_MIN
        ):
            continue
        if not math.isfinite(o['ln']) or not reg.is_new((o['file'], o['datetime'])):
            continue
        b = o['box']
        if min(b[2] - b[0], b[3] - b[1]) < BOX_MIN:
            continue
        out.append(o)
    return pool, out


def key(o):
    return '%s/%s' % (o['tag'], o['file'])


# ---- stage flat ----------------------------------------------------------------------------------------------------
def flat_job(j):
    """(key, path, box) -> dict(key, flat, nb, g50): flat share of the zone blocks (see FLAT_G)"""
    from PIL import Image

    from field import cr3

    k, path, box = j
    try:
        _, jpg = cr3.read_cr3(path)
        a = np.asarray(Image.open(io.BytesIO(jpg)).crop(tuple(box)).convert('L'), float)
        h, w = (a.shape[0] // POOL_G) * POOL_G, (a.shape[1] // POOL_G) * POOL_G
        P = a[:h, :w].reshape(h // POOL_G, POOL_G, w // POOL_G, POOL_G).mean((1, 3))
        g = np.abs(P[:-1, 1:] - P[:-1, :-1]) + np.abs(P[1:, :-1] - P[:-1, :-1])
        hb, wb = g.shape[0] // BLOCK, g.shape[1] // BLOCK
        gb = g[: hb * BLOCK, : wb * BLOCK].reshape(hb, BLOCK, wb, BLOCK).mean((1, 3))
        return dict(
            key=k,
            flat=float((gb < FLAT_G).mean()),
            nb=int(gb.size),
            g50=float(np.median(gb)),
            g10=float(np.quantile(gb, 0.1)),
            f3=float((gb < 3).mean()),
            f4=float((gb < 4).mean()),
            f5=float((gb < 5).mean()),
        )
    except Exception as e:  # noqa
        return dict(key=k, err=repr(e))


def link(o):
    """symbolic link of the raw in the scratch folder (never inside the raws)"""
    d = os.path.join(OUT, 'links', o['tag'])
    os.makedirs(d, exist_ok=True)
    lp = os.path.join(d, o['file'])
    if not os.path.lexists(lp):
        os.symlink(o['use'], lp)
    return lp


def stage_flat(a):
    os.makedirs(WORK, exist_ok=True)
    t0 = time.time()
    pool, cand = candidates()
    print('pool %d, candidates %d (%.0f s)' % (len(pool), len(cand), time.time() - t0), flush=True)
    jobs = [(key(o), o['use'], tuple(o['box'])) for o in cand]
    rows = []
    with Pool(a.jobs) as P:
        for k, r in enumerate(P.imap(flat_job, jobs, chunksize=4)):
            if 'err' in r:
                print('FAIL', r, flush=True)
            else:
                rows.append(r)
            if k % 500 == 0:
                print('flat', k, len(jobs), '%.0f s' % (time.time() - t0), flush=True)
    with open(os.path.join(WORK, 'flat.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, ['key', 'flat', 'nb', 'g50', 'g10', 'f3', 'f4', 'f5'])
        w.writeheader()
        w.writerows(rows)
    fl = np.array([r['flat'] for r in rows])
    print('flat share quantiles 10/25/50/75/90: %s; >= %.1f: %d of %d' % (
        np.round(np.quantile(fl, [.1, .25, .5, .75, .9]), 3), FLAT_MIN, int((fl >= FLAT_MIN).sum()), len(fl)))  # fmt: skip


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


def flat_table():
    return {r['key']: num(r['flat']) for r in read_csv(os.path.join(WORK, 'flat.csv'))}


def stage_read(a):
    t0 = time.time()
    _, cand = candidates()
    fl = flat_table()
    have = {r['key'] for r in read_csv(EW7)}
    jobs = [(key(o), link(o), tuple(o['box'])) for o in cand if fl.get(key(o), 0) >= FLAT_MIN and key(o) not in have]
    print('flat candidates %d, readings in round 7 %d, readings to run %d' % (
        sum(fl.get(key(o), 0) >= FLAT_MIN for o in cand), sum(key(o) in have for o in cand), len(jobs)), flush=True)  # fmt: skip
    rows = []
    with Pool(a.jobs) as P:
        for k, r in enumerate(P.imap(ew_job, jobs, chunksize=2)):
            if 'err' in r:
                print('FAIL', r, flush=True)
            else:
                rows.append(r)
            if k % 100 == 0:
                print('ew', k, len(jobs), '%.0f s' % (time.time() - t0), flush=True)
    cols = []
    for r in rows:
        cols += [k for k in r if k not in cols]
    with open(os.path.join(WORK, 'ew8.csv'), 'w', newline='') as f:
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
    print('F1 (merged9) weights on %d rows: %s' % (nfit, ' '.join('%+.3f' % w for w in w9)))
    print('max |w - note| %.4f (note section 5, 3 decimals)' % np.max(np.abs(np.round(w9, 3) - np.array(NOTE_W9))))
    pool, cand = candidates()
    fl = flat_table()
    ew = {r['key']: r for r in read_csv(EW7)}
    ew.update({r['key']: r for r in read_csv(os.path.join(WORK, 'ew8.csv'))})
    # the mg_p assertion over every scored frame of the pool (not only the candidates)
    chk = [o for o in pool if o['scored'] and all(np.isfinite(o['X4']))]
    d0 = max(abs(merged.score(dict(fa_p=o['X4'][0], fa_tile75=o['X4'][1], lum_r2post=o['X4'][2], lum_z2_log10=o['X4'][3],
                                   fa_sn=o['fa_sn'])) - o['mg_p']) for o in chk)  # fmt: skip
    assert d0 < 1e-9, ('merged8 runtime p differs from mg_p', d0)
    X = np.array([o['X4'] for o in chk])
    sn = np.array([o['fa_sn'] for o in chk])
    d1 = float(np.max(np.abs(sig(f8.logit(X, sn)) - np.array([o['mg_p'] for o in chk]))))
    msg = ['mg_p assertion: %d scored frames of the pool, max |merged.score(runtime inputs) - mg_p| = %.2e (< 1e-9)' % (len(chk), d0),
           'corrected merged8 refit (M8r) against mg_p: max |p - mg_p| = %.2e (tolerance %.0e)' % (d1, REFIT_TOL)]  # fmt: skip
    assert d1 < REFIT_TOL, ('merged8 corrected refit does not reproduce mg_p', d1)
    rows = []
    for o in cand:
        e = ew.get(key(o))
        if e is None:
            continue
        y, se = num(e['y']), num(e['se'])
        o['state'], o['y'], o['se'], o['share'] = e['state'], y, se, num(e['share'])
        o['flat'] = fl[key(o)]
        o['x_E'] = float(C.xe(np.array([y]), np.array([se]), mu0, tau0)[0])
        X4 = np.array([o['X4']])
        o['p8'] = float(o['mg_p'])
        o['p9'] = float(sig(f9.logit(np.hstack([X4, [[o['x_E']]]]), np.array([o['fa_sn']])))[0])
        o['s_hat'] = 2.0**y if math.isfinite(y) else float('nan')
        rows.append(o)
    # the group, defined before the scores are looked at: RAW Edge Width state edge, core share <= THIN_SHARE, flat share >= FLAT_MIN
    grp = [o for o in rows if o['state'] == 'edge' and o['share'] <= THIN_SHARE and o['flat'] >= FLAT_MIN]
    for o in grp:
        o['l8'], o['l9'] = level_of(o['p8']), level_of(o['p9'])
        o['dp'] = o['p9'] - o['p8']
        o['sc'] = abs(o['dp']) + FLIP_W * (o['l8'] != o['l9'] and abs(o['dp']) >= FLIP_MIN_DP)
    msg.append('candidates %d; with a reading %d; flat >= %.1f: %d; group (edge, share <= %.1f, flat >= %.1f): %d' % (
        len(cand), len(rows), FLAT_MIN, sum(o['flat'] >= FLAT_MIN for o in rows), THIN_SHARE, FLAT_MIN, len(grp)))  # fmt: skip
    msg.append('group: p9 higher %d, p9 lower %d, level flips %d, |dp| >= 0.25: %d; bursts %d' % (
        sum(o['dp'] > 0 for o in grp), sum(o['dp'] < 0 for o in grp), sum(o['l8'] != o['l9'] for o in grp),
        sum(abs(o['dp']) >= 0.25 for o in grp), len({o['tag'] for o in grp})))  # fmt: skip
    rng = np.random.default_rng(SEED)
    used, chosen, taken = {}, [], set()

    def take(lst, st, n):
        got = 0
        for o in lst:
            if got >= n:
                break
            if id(o) in taken or used.get(o['tag'], 0) >= CAP:
                continue
            used[o['tag']] = used.get(o['tag'], 0) + 1
            taken.add(id(o))
            chosen.append((o, st))
            got += 1
        return got

    up = sorted([o for o in grp if o['dp'] > 0], key=lambda o: -o['sc'])
    dn = sorted([o for o in grp if o['dp'] < 0], key=lambda o: -o['sc'])
    h = N_DIS // 2
    nu, nd = take(up, 'p9_higher', h), take(dn, 'p9_lower', h)
    if nu + nd < N_DIS:  # one direction is short: fill from the other
        rest = sorted([o for o in grp if o['dp'] != 0], key=lambda o: -o['sc'])
        take(rest, 'p9_higher' if nu < h else 'p9_lower', N_DIS - nu - nd)
    # controls: state edge, both forms agree (same level, |dp| < AGREE_DP), two sharp and two soft by level, flat zones first
    for o in rows:
        o.setdefault('l8', level_of(o['p8']))
        o.setdefault('l9', level_of(o['p9']))
        o.setdefault('dp', o['p9'] - o['p8'])
    ctl_all = [o for o in rows if o['state'] == 'edge' and o['l8'] == o['l9'] and abs(o['dp']) < AGREE_DP]
    shuf = lambda l: [l[j] for j in rng.permutation(len(l))]  # noqa: E731
    for lv, n in ((3, N_CTL // 2), (0, N_CTL // 2)):
        c = [o for o in ctl_all if o['l8'] == lv and o['flat'] >= FLAT_MIN] or [o for o in ctl_all if o['l8'] == lv]
        take(shuf(c), 'control', n)
    msg.append('controls available (state edge, same level, |dp| < %.2f): sharp %d, soft %d' % (
        AGREE_DP, sum(o['l8'] == 3 for o in ctl_all), sum(o['l8'] == 0 for o in ctl_all)))  # fmt: skip
    cols = ['stratum', 'tag', 'file', 'datetime', 'burst', 'folder', 'iso', 'band', 'ln', 'box', 'ori', 'use', 'p8', 'p9', 'l8', 'l9',
            'x_E', 's_hat', 'se', 'state', 'share', 'flat']  # fmt: skip
    with open(os.path.join(WORK, 'picks.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(cols)
        for o, st in chosen:
            w.writerow([st, o['tag'], o['file'], o['datetime'], o['burst'], os.path.basename(os.path.dirname(o['use'])), int(o['iso']), o['band'],
                        '%.4f' % o['ln'], ','.join(str(v) for v in o['box']), o['ori'], o['use'], '%.5f' % o['p8'], '%.5f' % o['p9'],
                        LEVELS[o['l8']], LEVELS[o['l9']], '%.4f' % o['x_E'], '%.4f' % o['s_hat'], '%.4f' % o['se'], o['state'],
                        '%.4f' % o['share'], '%.4f' % o['flat']])  # fmt: skip
    ch = [o for o, _ in chosen]
    msg.append('picked %d (disagree %d, control %d); direction: p9 higher %d, p9 lower %d (controls excluded)' % (
        len(ch), sum(s != 'control' for _, s in chosen), sum(s == 'control' for _, s in chosen),
        sum(s == 'p9_higher' for _, s in chosen), sum(s == 'p9_lower' for _, s in chosen)))  # fmt: skip
    msg.append(
        'level flips among the disagree items: %d' % sum(o['l8'] != o['l9'] for o, s in chosen if s != 'control')
    )
    for nm, fn in (('ISO', lambda o: int(o['iso'])), ('folder', lambda o: os.path.basename(os.path.dirname(o['use']))),
                   ('bursts', lambda o: o['tag'])):  # fmt: skip
        c = {}
        for o in ch:
            c[fn(o)] = c.get(fn(o), 0) + 1
        msg.append(
            '%s: %s'
            % (
                nm,
                dict(sorted(c.items()))
                if nm != 'bursts'
                else '%d bursts, max %d per burst' % (len(c), max(c.values())),
            )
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


def stage_build(a):
    from raterkit import config, items

    cfg = config.load(os.path.join(HERE, 'round.toml'))
    P = read_csv(os.path.join(WORK, 'picks.csv'))
    jobs = []
    for r in P:
        lp = os.path.join(OUT, 'links', r['tag'], r['file'])
        os.makedirs(os.path.dirname(lp), exist_ok=True)
        if not os.path.lexists(lp):
            os.symlink(r['use'], lp)
        jobs.append(('%s/%s' % (r['tag'], r['file']), lp, tuple(int(v) for v in r['box'].split(','))))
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
                'tag',
                'folder',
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
                'flat',
            )
        }
        st['level_m8'], st['level_m9'] = st.pop('l8'), st.pop('l9')
        rows.append(dict(source=j[1], file=r['file'], datetime=r['datetime'], burst=r['tag'], box=r['box'], orientation=r['ori'],
                         strata=st, highlight=img))  # fmt: skip
    items.build(rows, cfg, force=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=('flat', 'read', 'pick', 'build'))
    ap.add_argument('--jobs', type=int, default=12)
    a = ap.parse_args()
    {'flat': stage_flat, 'read': stage_read, 'pick': stage_pick, 'build': stage_build}[a.stage](a)


if __name__ == '__main__':
    main()
