# THROWAWAY research code (spot check 9, RAW rescue for JPEG-noedge face frames, 2026-10-11). Not runtime code: nothing under
# field/, the viewer or sharplib imports it. The card is read only (symlinks live in the scratch folder). The page is blind
# (raterkit): the whole AF zone, the RAW Edge Width core overlay and the buttons; no score reaches it.
"""Builder of the spot-check-9 round (raterkit config round.toml in this folder).

Question: for frames where the JPEG finds no edge (level noedge, fa_tile75 NaN) but the RAW Edge Width has a reading (state
edge), is a RAW rescue (the Fusion form F1 without fa_tile75, eagle's design note section c4, as build_rater7.py fits it on the
854 set: ISO >= 1600 rows, human grades, x_E with the EB prior of eb.pkl) right where it calls the frame sharp or likely? Round 7
rejected the rescue for birds against defocused backgrounds; people and faces may behave differently. About 20 noedge frames of
the 2026-10-10 card (Eye AF on people) spread over the rescue p and the ISO, and 4 controls (noedge, RAW Edge Width state none).

Inputs (all read from scratch, no card I/O for the selection): the viewer rows of every fourth frame of the card
(noedge/frames4.pkl, folder4.json made by the investigation notes/2026-10-11-noedge-bursts.md) joined to its viewer cache
(noedge/state4/cache.json, which holds raw_sums). The card is read only for the crops and the overlays of the picked frames.

Stages (output in $MAGPIE_SCRATCH/spot9, tables in work/):

  pick   rescue model fit, the rescue p of every noedge frame with a reading, ranking and selection -> work/cand.csv (all),
         work/picks.csv, work/pick.txt
  build  symlinks of the picked frames, overlays, raterkit items.build -> the round folder

Rescue model: F1 without fa_tile75 (columns fa_p, lum_r2post, lum_z2_log10, x_E plus the noise interaction), the form of
build_rater7.py fit_models (keep = [0, 2, 3]). The median-filled variant of the investigation (merged9 main model with the JPEG
inputs at their medians) is NOT used. Check: merged9 (main model, x_E as the fifth input) of the runtime inputs of the scored frames reproduces mg_p to 1e-9.

Usage: spot9.py <stage> [--jobs N] [--n N] [--drop FILE,FILE]. Run through py.sh of the scratch folder.
"""

import argparse
import csv
import json
import math
import os
import pickle
import sys
from multiprocessing import get_context

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
RN = os.path.join(HERE, '..')
for p in (os.path.join(RN, 'edgewidth'), os.path.join(RN, 'rater6'), os.path.join(RN, 'rater5'), RN):
    sys.path.insert(0, p)
sys.path.insert(0, os.path.join(RN, '..', 'rater'))

SCRATCH = os.environ.get('MAGPIE_SCRATCH', '.')
OUT = os.path.join(SCRATCH, 'spot9')
WORK = os.path.join(OUT, 'work')
LINKS = os.path.join(OUT, 'links')
NOE = os.path.join(SCRATCH, 'noedge')
EWD = os.path.join(SCRATCH, 'edgewidth')

BOX_MIN = 96  # smallest side of the AF zone (embedded-JPEG px)
ZONE_MAX = 600  # longest side of the AF zone; a larger zone is left out
L_R = 0.47  # eagle design C4: rescue noise floor (Ln)
SE_R = 0.35  # eagle design C4: largest standard error of the log2 edge width for a rescue
CUTS = (0.78, 0.31, 0.14)  # sharp, likely, unsure (merged.LEVELS)
LEVELS = ('soft', 'unsure', 'likely', 'sharp')
QUOTA = dict(
    sharp=6, likely=4, unsure=4, soft=6
)  # items per rescue level (20); leftovers refill from the nearest level
N_CTL = 4
CAP = 2  # frames per burst, all strata
SEED = 20261018


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return float('nan')


def level_of(p):
    """level index 3 sharp, 2 likely, 1 unsure, 0 soft of a p at the shipped cuts"""
    return int(p >= CUTS[2]) + int(p >= CUTS[1]) + int(p >= CUTS[0])


def sig(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def load_rows():
    """viewer rows of the 861 frames of the investigation (frames4.pkl, cache.json holds the stored RAW sums) -> list of dicts
    with the identity, the AF zone, the AF facts and the model inputs; merged8 mg_p is reproduced for the scored frames, asserted"""
    import pandas as pd

    from field import cppmodel, diffraction, merged, rawgate

    f = pd.read_pickle(os.path.join(NOE, 'frames4.pkl'))
    cache = json.load(open(os.path.join(NOE, 'state4', 'cache.json')))
    byfile = {}
    for k, v in cache.items():
        byfile[v['file']] = v
    out, chk = [], 0.0
    for r in f.to_dict('records'):
        r = {k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in r.items()}
        c = byfile.get(r['file'])
        if c is None:
            continue
        row = dict(c)
        row.update({k: v for k, v in r.items() if v is not None or k not in row})
        row['dir'] = 'links'
        o = dict(file=r['file'], datetime=r['time'], burst='b%s' % r['burst'], iso=float(r['iso']), row=row, level=str(r['level']),
                 gate=r.get('raw_gate') == 'on', state=r.get('raw_ew_state') or '', se=num(r.get('raw_ew_se')),
                 s_hat=num(r.get('raw_ew_s')), core=num(r.get('raw_ew_core')), share=num(r.get('raw_ew_share')),
                 fa_sn=num(r.get('fa_sn')), tiles=num(r.get('fa_tiles')), tile75=num(r.get('fa_tile75')), mg_p=num(r.get('mg_p')),
                 target=str(r.get('AFTrackingTarget')), parts=str(r.get('AFDetectedParts')), subject=str(r.get('AFDetectedSubject')),
                 ori=str(r.get('Orientation') or ''), box_size=num(r.get('box_size')))  # fmt: skip
        try:
            b = [int(v) for v in str(r['af_boxes']).split(';')[0].split(',')]
        except ValueError:
            b = []
        o['box'] = tuple(b) if r['af_mode'] == 'single' and len(b) == 4 else None
        o['ln'] = merged.noise_term({'fa_sn': o['fa_sn']})
        o['ln'] = float('nan') if o['ln'] is None else float(o['ln'])
        o['X'] = [float('nan')] * 4  # fa_p, tile75 (nan for noedge), lum_r2post, lum_z2_log10
        o['x_E'] = float('nan')
        if o['gate']:
            rawf, _ = rawgate.stored(row)
            if rawf:
                lp = cppmodel.lib_level(row)[0]
                o['X'] = [
                    float(lp),
                    float(diffraction.tile75(row)),
                    float(rawf['lum_r2post']),
                    float(rawf['lum_z2_log10']),
                ]
                o['x_E'] = float(rawf['x_E']) if rawf.get('x_E') is not None else float('nan')
                if (r.get('mg_model') or '') == 'main' and math.isfinite(o['mg_p']) and all(np.isfinite(o['X'])):
                    feats = dict(
                        fa_p=o['X'][0],
                        fa_tile75=o['X'][1],
                        lum_r2post=o['X'][2],
                        lum_z2_log10=o['X'][3],
                        fa_sn=o['fa_sn'],
                        x_E=o['x_E'],
                    )
                    chk = max(chk, abs(merged.score(feats) - o['mg_p']))  # fmt: skip
        out.append(o)
    assert chk < 1e-9, ('merged9 main model not reproduced from the cache rows', chk)
    return out, chk


def fit_rescue():
    """the rescue model F1 without fa_tile75 on the 854 set (ISO >= 1600 rows, human grades), x_E last -> (fit, mu0, tau0, n)"""
    import common as C
    import t4_fusion as T4

    S = C.load_set()
    eb = pickle.load(open(os.path.join(EWD, 'eb.pkl'), 'rb'))
    mu0, tau0 = eb['mu0'], eb['tau0']
    E = C.join_ew(S, C.read_ew('854'))
    x = C.xe(E['y'], E['se'], mu0, tau0)
    keep = [0, 2, 3]
    fr = S['iso'] >= 1600
    m = T4.fit_fus(np.hstack([S['Xn'][:, keep], x[:, None]]), np.zeros((S['n'], 0)), S['sn'], S['iso'], S['y_a'], fr)
    return m, mu0, tau0, int(fr.sum())


def stage_pick(a):
    os.makedirs(WORK, exist_ok=True)
    rows, chk = load_rows()
    m, mu0, tau0, nfit = fit_rescue()
    msg = ['rescue model F1 without fa_tile75 fitted on %d rows of the 854 set (ISO >= 1600); weights %s' % (nfit, ' '.join('%+.3f' % w for w in np.array(m.w))),
           'merged9 main model reproduced from the cache rows: max |merged.score - mg_p| = %.2e (< 1e-9)' % chk]  # fmt: skip
    ne = [o for o in rows if o['level'] == 'noedge' and not math.isfinite(o['tile75'])]
    msg.append('noedge frames (fa_tile75 NaN): %d of %d; gate on %d; state edge %d, none %d, other %d' % (
        len(ne), len(rows), sum(o['gate'] for o in ne), sum(o['gate'] and o['state'] == 'edge' for o in ne),
        sum(o['gate'] and o['state'] == 'none' for o in ne), sum(o['gate'] and o['state'] not in ('edge', 'none') for o in ne)))  # fmt: skip

    def zone_ok(o):
        b = o['box']
        return b is not None and BOX_MIN <= min(b[2] - b[0], b[3] - b[1]) and max(b[2] - b[0], b[3] - b[1]) <= ZONE_MAX

    cand, ctl = [], []
    for o in ne:
        if not (o['gate'] and zone_ok(o) and math.isfinite(o['ln'])):
            continue
        if o['state'] == 'edge' and all(np.isfinite([o['X'][0], o['X'][2], o['X'][3], o['x_E'], o['se']])):
            o['p_R'] = float(
                sig(m.logit(np.array([[o['X'][0], o['X'][2], o['X'][3], o['x_E']]]), np.array([o['fa_sn']])))[0]
            )
            o['l_R'] = level_of(o['p_R'])
            o['eagle'] = int(o['ln'] >= L_R and o['se'] <= SE_R)
            cand.append(o)
        elif o['state'] == 'none':
            o['p_R'], o['l_R'], o['eagle'] = float('nan'), -1, 0
            ctl.append(o)
    for o in cand + ctl:
        o['eye'] = int(o['target'] in ('Eye', 'Face') or 'Eye' in o['parts'] or 'Face' in o['parts'])
        o['band'] = 'ge6400' if o['iso'] >= 6400 else '1600-5000' if o['iso'] >= 1600 else 'lt1600'
    msg.append('candidates with a reading (edge, finite inputs, zone %d..%d px) %d; eagle rule (Ln >= %.2f, se <= %.2f) %d; eye or face AF %d; controls (state none) %d' % (
        BOX_MIN, ZONE_MAX, len(cand), L_R, SE_R, sum(o['eagle'] for o in cand), sum(o['eye'] for o in cand), len(ctl)))  # fmt: skip
    msg.append(
        'rescue level of the candidates: '
        + ', '.join('%s %d' % (LEVELS[k], sum(o['l_R'] == k for o in cand)) for k in range(4))
    )
    drop = {s for s in a.drop.split(',') if s}
    cand = [o for o in cand if o['file'] not in drop]
    ctl = [o for o in ctl if o['file'] not in drop]
    rng = np.random.default_rng(SEED)
    used, chosen, taken = {}, [], set()

    def take(o, st):
        if id(o) in taken or used.get(o['burst'], 0) >= CAP:
            return 0
        used[o['burst']] = used.get(o['burst'], 0) + 1
        taken.add(id(o))
        chosen.append((o, st))
        return 1

    def fill(pool, st, n):
        """n items from pool: eye or face AF first, then the ISO value with the fewest picks so far, then the eagle-rule frames,
        then the random order"""
        got = 0
        while got < n:
            left = [o for o in pool if id(o) not in taken and used.get(o['burst'], 0) < CAP]
            if not left:
                break
            cnt = {}
            for o, _ in chosen:
                cnt[o['iso']] = cnt.get(o['iso'], 0) + 1
            left.sort(key=lambda o: (-o['eye'], cnt.get(o['iso'], 0), -o['eagle'], rng.random()))
            got += take(left[0], st)
        return got

    want = dict(QUOTA)
    want['sharp'] = (
        min(a.n - sum(QUOTA.values()) + QUOTA['sharp'], 99) if a.n != sum(QUOTA.values()) else QUOTA['sharp']
    )
    short = 0
    for k in (3, 2, 1, 0):
        pool = [o for o in cand if o['l_R'] == k and o['iso'] >= 6400]
        got = fill(pool, 'rescue_' + LEVELS[k], want[LEVELS[k]])
        if got < want[LEVELS[k]]:  # below ISO 6400 as a second source
            got += fill([o for o in cand if o['l_R'] == k], 'rescue_' + LEVELS[k], want[LEVELS[k]] - got)
        short += want[LEVELS[k]] - got
    if short:  # refill the shortfall from the remaining candidates (nearest to a rescue-sharp / likely frame first)
        for k in (3, 2, 1, 0):
            if short <= 0:
                break
            short -= fill([o for o in cand if o['l_R'] == k], 'rescue_' + LEVELS[k], short)
    fill([o for o in ctl if o['iso'] >= 6400] or ctl, 'control', N_CTL)
    if sum(s == 'control' for _, s in chosen) < N_CTL:
        fill(ctl, 'control', N_CTL - sum(s == 'control' for _, s in chosen))
    cols = ['stratum', 'file', 'datetime', 'burst', 'iso', 'band', 'ln', 'box', 'ori', 'p_R', 'level_R', 'eagle', 'x_E', 's_hat', 'se',
            'state', 'core', 'share', 'box_size', 'eye', 'target', 'parts']  # fmt: skip

    def rowof(o, st):
        return [st, o['file'], o['datetime'], o['burst'], int(o['iso']), o['band'], '%.4f' % o['ln'], ','.join(str(v) for v in o['box']),
                o['ori'], '%.5f' % o['p_R'] if math.isfinite(o['p_R']) else '', LEVELS[o['l_R']] if o['l_R'] >= 0 else '', o['eagle'],
                '%.4f' % o['x_E'] if math.isfinite(o['x_E']) else '', '%.4f' % o['s_hat'], '%.4f' % o['se'], o['state'], '%.0f' % o['core'],
                '%.4f' % o['share'], '%.0f' % o['box_size'], o['eye'], o['target'], o['parts']]  # fmt: skip

    with open(os.path.join(WORK, 'picks.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(cols)
        for o, st in chosen:
            w.writerow(rowof(o, st))
    with open(os.path.join(WORK, 'cand.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(cols)
        for o in sorted(cand + ctl, key=lambda o: -(o['p_R'] if math.isfinite(o['p_R']) else -1)):
            w.writerow(rowof(o, ''))
    ch = [o for o, _ in chosen]
    msg.append(
        'picked %d: %s'
        % (
            len(ch),
            ', '.join('%s %d' % (s, sum(t == s for _, t in chosen)) for s in dict.fromkeys(t for _, t in chosen)),
        )
    )
    for nm, fn in (
        ('ISO', lambda o: int(o['iso'])),
        ('burst', lambda o: o['burst']),
        ('eye or face AF', lambda o: o['eye']),
        ('eagle rule', lambda o: o['eagle']),
        ('state', lambda o: o['state']),
    ):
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
    ps = [o['p_R'] for o in ch if math.isfinite(o['p_R'])]
    msg.append('rescue p of the picks: min %.3f, median %.3f, max %.3f' % tuple(np.quantile(ps, [0, 0.5, 1])))
    open(os.path.join(WORK, 'pick.txt'), 'w').write('\n'.join(msg) + '\n')
    print('\n'.join(msg))


# ---- stage build ---------------------------------------------------------------------------------------------------
CORE_RGBA = (255, 0, 200, 110)  # overlay colour of the core pixels (magenta, semi-transparent), as round 7


def overlay_zone(path, box):
    """(RGBA array of the zone's size, core pixel count): the confirmed core of the RAW Edge Width mask (what the reading
    measures), one 2 x 2 sensor px block per core pixel in embedded-JPEG px (the geometry of round 7's overlay_job)"""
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
    jx = sx0 + offs[q][1] + 2 * jj - b['crop'][0] - x0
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


README = """spot9 round (blind check of a RAW rescue for JPEG-noedge frames of people)

Frames: noedge frames (fa_tile75 NaN) of the 2026-10-10 card, Eye AF on people. strata.csv (private) holds the rescue p and level
(F1 without fa_tile75), x_E, s_hat, se, core px, the eagle rule flag and the AF facts. Controls have RAW Edge Width state none
and no overlay. The page shows the whole AF zone (fit view) with the RAW Edge Width core highlighted. Grades are the user's.
"""


def stage_build(a):
    from raterkit import config, items

    cfg = config.load(os.path.join(HERE, 'round.toml'))
    P = list(csv.DictReader(open(os.path.join(WORK, 'picks.csv'), newline='')))
    os.makedirs(LINKS, exist_ok=True)
    raws = os.environ.get('MAGPIE_NOEDGE_CARD')  # the card folder of the frames in picks.csv (read only), no default
    if not raws:
        sys.exit('set MAGPIE_NOEDGE_CARD to the card folder that holds the frames of picks.csv')
    jobs = []
    for r in P:
        link = os.path.join(LINKS, r['file'])
        if not os.path.islink(link):
            os.symlink(os.path.join(raws, r['file']), link)
        jobs.append((r['file'], link, tuple(int(v) for v in r['box'].split(','))))
    edge = [j for j, r in zip(jobs, P) if r['state'] == 'edge']
    with get_context('spawn').Pool(min(a.jobs, 6)) as Pl:
        ov = dict(Pl.map(_ov, edge, chunksize=2))
    rows = []
    for r, j in zip(P, jobs):
        hl = None
        if r['file'] in ov:
            hl, ncore = ov[r['file']]
            assert ncore > 0, ('no core pixels for an edge item', r['file'])
        st = {
            k: r[k]
            for k in (
                'stratum',
                'iso',
                'band',
                'ln',
                'p_R',
                'level_R',
                'eagle',
                'x_E',
                's_hat',
                'se',
                'state',
                'core',
                'share',
                'box_size',
                'eye',
                'target',
            )
        }
        row = dict(
            source=j[1],
            file=r['file'],
            datetime=r['datetime'],
            burst=r['burst'],
            box=r['box'],
            orientation=r['ori'],
            strata=st,
        )
        if hl is not None:
            row['highlight'] = hl
        rows.append(row)
    items.build(rows, cfg, force=True)
    open(os.path.join(cfg['dir'], 'README.md'), 'w').write(README)
    print('built %d items in %s' % (len(rows), cfg['dir']))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=('pick', 'build'))
    ap.add_argument('--jobs', type=int, default=6)
    ap.add_argument('--n', type=int, default=sum(QUOTA.values()))
    ap.add_argument('--drop', default='')
    a = ap.parse_args()
    {'pick': stage_pick, 'build': stage_build}[a.stage](a)


if __name__ == '__main__':
    main()
