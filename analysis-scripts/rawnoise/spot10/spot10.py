# THROWAWAY research code (spot check 10, within-burst ranking by the RAW reading at very high noise, 2026-10-11). Not runtime
# code: nothing under field/, the viewer or sharplib imports it. The card is read only (symlinks live in the scratch folder).
# The page is blind (raterkit): the whole AF zone, an optional RAW Edge Width core overlay (off by default) and the buttons.
"""Builder of the spot-check-10 round (raterkit config round.toml in this folder).

Question: at very high noise (JPEG noise fa_sn >= 6, ISO 16000 to 25600) the Fusion Score has no human labels. Do the RAW readings
(lum_r2post, a RAW-only p, x_E) rank the frames of one short burst the way the user does? About 30 frames in 7-8 runs of 3-5
consecutive frames of the 2026-10-10 card (Eye AF on people), each run mixing frames the RAW reading ranks high and low.

Inputs: a scratch viewer run over the unseen frames of the card bursts of 3-5 frames at ISO >= 16000 (scratch spot10/links, state
in spot10/state, rows in spot10/frames.pkl made from /api/folder, stored RAW sums in state/cache.json). Burst ids are those of
field/burst.group on the whole folder (noedge/meta_g.pkl). The card is read only for the crops and the overlays of the picked frames.

Stages (output in $MAGPIE_SCRATCH/spot10, tables in work/):

  pick   RAW-only fit (R3 = lum_r2post, lum_z2_log10, x_E, merged form, ISO >= 1600 rows of the 854 set, human grades), p of every
         usable frame, runs of 3-5 consecutive frames, selection -> work/cand_runs.csv, work/picks.csv, work/pick.txt
  build  overlays, raterkit items.build -> the round folder

Usage: spot10.py <stage> [--jobs N]. Run through py.sh of the scratch folder.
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
OUT = os.path.join(SCRATCH, 'spot10')
WORK = os.path.join(OUT, 'work')
LINKS = os.path.join(OUT, 'links')
NOE = os.path.join(SCRATCH, 'noedge')
EWD = os.path.join(SCRATCH, 'edgewidth')

SN_MIN = 6.0  # JPEG noise a frame needs (fa_sn)
BOX_MIN = 96  # smallest side of the AF zone (embedded-JPEG px)
ZONE_MAX = 800  # longest side of the AF zone; a larger zone is left out
RUN_MIN, RUN_MAX = 3, 5  # frames of a run (consecutive file numbers)
N_RUNS = 7  # runs picked
SCENE_GAP_S = 120.0  # time gap that starts a new scene
SCENE_CAP = 2  # runs per scene
CUTS = (0.78, 0.31, 0.14)  # sharp, likely, unsure (merged.LEVELS)
SEED = 20261019


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return float('nan')


def sig(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def secs(t):
    """seconds of a 'YYYY:MM:DD HH:MM:SS.ss+TZ' time stamp (relative scale only)"""
    d, h = t.split(' ')
    h = h[:8]
    y, mo, da = (int(v) for v in d.split(':'))
    hh, mm, ss = (int(v) for v in h.split(':'))
    return ((y * 12 + mo) * 31 + da) * 86400.0 + hh * 3600 + mm * 60 + ss


def fit_r3():
    """RAW-only model R3 (lum_r2post, lum_z2_log10, x_E; merged form, lambda 5, ISO >= 1600 rows of the 854 set, human four-grade
    labels, target sharp), as rawonly/m1_models.py -> (fit, n rows)"""
    import common as C
    import t4_fusion as T4

    S = C.load_set()
    rows = C.read_ew('854')
    E = C.join_ew(S, rows)
    mu0, tau0 = C.eb_prior(rows)
    xe = C.xe(E['y'], E['se'], mu0, tau0)
    X = np.hstack([S['Xn'], xe[:, None]])  # fa_p, fa_tile75, r2post, z2, x_E
    fr = S['iso'] >= 1600
    m = T4.fit_fus(X[:, [2, 3, 4]], np.zeros((len(X), 0)), S['sn'], S['iso'], S['y_a'], fr)
    return m, int(fr.sum())


def load_rows():
    """viewer rows of the scratch run (frames.pkl, state/cache.json holds the stored RAW sums) -> list of dicts with the identity,
    the AF zone, the AF facts, the readings (lum_r2post, lum_z2_log10, x_E, library p fa_p) and the merged p mg_p"""
    import pandas as pd

    from field import cppmodel, rawgate

    f = pd.read_pickle(os.path.join(OUT, 'frames.pkl'))
    mg = pd.read_pickle(os.path.join(NOE, 'meta_g.pkl')).set_index('file')['burst'].to_dict()
    cache = json.load(open(os.path.join(OUT, 'state', 'cache.json')))
    byfile = {v['file']: v for v in cache.values()}
    out = []
    for r in f.to_dict('records'):
        r = {k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in r.items()}
        c = byfile.get(r['file'])
        if c is None:
            continue
        row = dict(c)
        row.update({k: v for k, v in r.items() if v is not None or k not in row})
        row['dir'] = 'links'
        o = dict(file=r['file'], datetime=r['time'], fburst=int(mg[r['file']]), num=int(r['file'][4:8]), iso=float(r['iso']),
                 level=str(r['level']), gate=r.get('raw_gate') == 'on', state=r.get('raw_ew_state') or '', se=num(r.get('raw_ew_se')),
                 s_hat=num(r.get('raw_ew_s')), core=num(r.get('raw_ew_core')), share=num(r.get('raw_ew_share')),
                 fa_sn=num(r.get('fa_sn')), tile75=num(r.get('fa_tile75')), tiles=num(r.get('fa_tiles')), mg_p=num(r.get('mg_p')),
                 target=str(r.get('AFTrackingTarget')), parts=str(r.get('AFDetectedParts')), ori=str(r.get('Orientation') or ''),
                 box_size=num(r.get('box_size')))  # fmt: skip
        try:
            b = [int(v) for v in str(r['af_boxes']).split(';')[0].split(',')]
        except ValueError:
            b = []
        o['box'] = tuple(b) if r['af_mode'] == 'single' and len(b) == 4 else None
        o['lib_p'], o['r2'], o['z2'], o['x_E'] = float('nan'), float('nan'), float('nan'), float('nan')
        if o['gate']:
            rawf, _ = rawgate.stored(row)
            if rawf:
                o['lib_p'] = float(cppmodel.lib_level(row)[0])
                o['r2'] = float(rawf['lum_r2post'])
                o['z2'] = float(rawf['lum_z2_log10'])
                o['x_E'] = float(rawf['x_E']) if rawf.get('x_E') is not None else float('nan')
        out.append(o)
    return out


def zone_ok(o):
    b = o['box']
    return b is not None and BOX_MIN <= min(b[2] - b[0], b[3] - b[1]) and max(b[2] - b[0], b[3] - b[1]) <= ZONE_MAX


def usable(o):
    return o['fa_sn'] >= SN_MIN and zone_ok(o) and all(np.isfinite([o['r2'], o['z2'], o['x_E']]))


def find_runs(rows):
    """runs of RUN_MIN..RUN_MAX consecutive file numbers of one folder burst, all usable: a sequence of up to RUN_MAX frames is one
    run, a longer one gives the window of RUN_MAX frames with the widest r2post spread"""
    by = {}
    for o in rows:
        if usable(o):
            by.setdefault(o['fburst'], []).append(o)
    runs = []
    for b, fr in by.items():
        fr.sort(key=lambda o: o['num'])
        seq = [[fr[0]]]
        for o in fr[1:]:
            if o['num'] == seq[-1][-1]['num'] + 1:
                seq[-1].append(o)
            else:
                seq.append([o])
        for s in seq:
            if len(s) < RUN_MIN:
                continue
            if len(s) <= RUN_MAX:
                runs.append(s)
            else:
                w = [s[i : i + RUN_MAX] for i in range(len(s) - RUN_MAX + 1)]
                runs.append(max(w, key=lambda x: np.ptp([o['r2'] for o in x])))
    return runs


def stage_pick(a):
    os.makedirs(WORK, exist_ok=True)
    rows = load_rows()
    m, nfit = fit_r3()
    for o in rows:
        o['p_R3'] = float('nan')
        if all(np.isfinite([o['r2'], o['z2'], o['x_E']])):
            o['p_R3'] = float(sig(m.logit(np.array([[o['r2'], o['z2'], o['x_E']]]), np.array([o['fa_sn']])))[0])
        o['eye'] = int(o['target'] in ('Eye', 'Face') or 'Eye' in o['parts'] or 'Face' in o['parts'])
        o['band'] = 'ge6400' if o['iso'] >= 6400 else '1600-5000' if o['iso'] >= 1600 else 'lt1600'
    msg = ['RAW-only R3 fitted on %d rows of the 854 set (ISO >= 1600); weights %s' % (nfit, ' '.join('%+.3f' % w for w in np.array(m.w))),
           'viewer rows %d; fa_sn >= %.0f %d; usable (zone %d..%d px, finite RAW readings) %d' % (
               len(rows), SN_MIN, sum(o['fa_sn'] >= SN_MIN for o in rows), BOX_MIN, ZONE_MAX, sum(usable(o) for o in rows))]  # fmt: skip
    runs = find_runs(rows)
    # scene = folder bursts joined while the gap to the previous run is below SCENE_GAP_S
    runs.sort(key=lambda s: secs(s[0]['datetime']))
    scene, last = [], None
    for s in runs:
        t = secs(s[0]['datetime'])
        if last is None or t - last > SCENE_GAP_S:
            scene.append(len(scene))
        else:
            scene.append(scene[-1])
        last = secs(s[-1]['datetime'])
    cand = []
    for i, (s, sc) in enumerate(zip(runs, scene)):
        r2 = [o['r2'] for o in s]
        p3 = [o['p_R3'] for o in s]
        lv = [o['level'] for o in s]
        cand.append(dict(i=i, run=s, scene=sc, n=len(s), spread_r2=float(np.ptp(r2)), spread_p3=float(np.ptp(p3)),
                         eye=sum(o['eye'] for o in s) / len(s), noedge=sum(l == 'noedge' for l in lv), scored=sum(l != 'noedge' for l in lv),
                         iso=float(np.median([o['iso'] for o in s]))))  # fmt: skip
    msg.append(
        'runs of %d-%d consecutive frames, all usable: %d in %d scenes' % (RUN_MIN, RUN_MAX, len(cand), len(set(scene)))
    )
    # score: a mix of high and low RAW readings (p_R3 spread), eye or face AF, both noedge and scored frames
    for c in cand:
        c['score'] = (
            c['spread_p3'] + 0.5 * c['spread_r2'] + 0.3 * c['eye'] + 0.2 * (c['noedge'] > 0 and c['scored'] > 0)
        )
    cand.sort(key=lambda c: -c['score'])
    chosen, per_scene, total = [], {}, 0
    for c in cand:
        if len(chosen) >= N_RUNS or per_scene.get(c['scene'], 0) >= SCENE_CAP:
            continue
        if c['eye'] < 0.5:
            continue
        chosen.append(c)
        per_scene[c['scene']] = per_scene.get(c['scene'], 0) + 1
    for c in cand:  # fill with non-eye runs if the eye or face runs fall short
        if len(chosen) >= N_RUNS:
            break
        if c not in chosen and per_scene.get(c['scene'], 0) < SCENE_CAP:
            chosen.append(c)
            per_scene[c['scene']] = per_scene.get(c['scene'], 0) + 1
    chosen.sort(key=lambda c: c['i'])
    cols = ['run', 'pos', 'file', 'datetime', 'fburst', 'scene', 'iso', 'band', 'fa_sn', 'box', 'ori', 'level', 'mg_p', 'lum_r2post',
            'lum_z2_log10', 'x_E', 'state', 'se', 's_hat', 'core', 'share', 'p_R3', 'lib_p', 'fa_tiles', 'box_size', 'eye', 'target', 'parts']  # fmt: skip

    def f4(v):
        return '%.5g' % v if isinstance(v, float) and math.isfinite(v) else ''

    with open(os.path.join(WORK, 'picks.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(cols)
        for k, c in enumerate(chosen):
            for j, o in enumerate(c['run']):
                w.writerow(['r%d' % (k + 1), j + 1, o['file'], o['datetime'], o['fburst'], c['scene'], int(o['iso']), o['band'], f4(o['fa_sn']),
                            ','.join(str(v) for v in o['box']), o['ori'], o['level'], f4(o['mg_p']), f4(o['r2']), f4(o['z2']), f4(o['x_E']),
                            o['state'], f4(o['se']), f4(o['s_hat']), f4(o['core']), f4(o['share']), f4(o['p_R3']), f4(o['lib_p']),
                            f4(o['tiles']), f4(o['box_size']), o['eye'], o['target'], o['parts']])  # fmt: skip
    with open(os.path.join(WORK, 'cand_runs.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(
            [
                'first',
                'last',
                'n',
                'scene',
                'iso',
                'eye',
                'noedge',
                'scored',
                'spread_p3',
                'spread_r2',
                'score',
                'picked',
            ]
        )
        for c in sorted(cand, key=lambda c: -c['score']):
            w.writerow([c['run'][0]['file'], c['run'][-1]['file'], c['n'], c['scene'], int(c['iso']), '%.2f' % c['eye'], c['noedge'],
                        c['scored'], '%.3f' % c['spread_p3'], '%.3f' % c['spread_r2'], '%.3f' % c['score'], int(c in chosen)])  # fmt: skip
    for k, c in enumerate(chosen):
        msg.append('run r%d: %s..%s n %d scene %d ISO %d eye %.2f noedge %d scored %d spread p_R3 %.2f r2post %.2f; levels %s' % (
            k + 1, c['run'][0]['file'], c['run'][-1]['file'], c['n'], c['scene'], c['iso'], c['eye'], c['noedge'], c['scored'], c['spread_p3'],
            c['spread_r2'], ' '.join(o['level'] for o in c['run'])))  # fmt: skip
    msg.append('items %d' % sum(c['n'] for c in chosen))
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


README = """spot10 round (blind within-burst ranking check at very high noise)

Frames: runs of 3-5 consecutive frames (JPEG noise fa_sn >= 6, ISO 16000-25600) of the 2026-10-10 card, Eye or Face AF on people.
strata.csv (private) holds the run id and position, ISO, fa_sn, the current level, mg_p, lum_r2post, lum_z2_log10, x_E (state, se),
the RAW-only p (R3), the library p and the AF facts. The page shows the whole AF zone (fit view); the RAW Edge Width core overlay
is off by default (button Edge core / key h). Grades are the user's.
"""


def stage_build(a):
    from raterkit import config, items

    cfg = config.load(os.path.join(HERE, 'round.toml'))
    P = list(csv.DictReader(open(os.path.join(WORK, 'picks.csv'), newline='')))
    raws = os.environ.get('MAGPIE_NOEDGE_CARD')  # the card folder of the frames in picks.csv (read only), no default
    if not raws:
        sys.exit('set MAGPIE_NOEDGE_CARD to the card folder that holds the frames of picks.csv')
    jobs = []
    for r in P:
        link = os.path.join(LINKS, r['file'])
        assert os.path.islink(link), link
        assert os.path.realpath(link) == os.path.realpath(os.path.join(raws, r['file'])), link
        jobs.append((r['file'], link, tuple(int(v) for v in r['box'].split(','))))
    edge = [j for j, r in zip(jobs, P) if r['state'] == 'edge']
    with get_context('spawn').Pool(min(a.jobs, 6)) as Pl:
        ov = dict(Pl.map(_ov, edge, chunksize=2))
    keys = ['run', 'pos', 'iso', 'band', 'fa_sn', 'level', 'mg_p', 'lum_r2post', 'lum_z2_log10', 'x_E', 'state', 'se', 's_hat', 'core',
            'share', 'p_R3', 'lib_p', 'fa_tiles', 'box_size', 'eye', 'target', 'scene']  # fmt: skip
    rows = []
    for r, j in zip(P, jobs):
        row = dict(source=j[1], file=r['file'], datetime=r['datetime'], burst=r['run'], box=r['box'], orientation=r['ori'],
                   strata={k: r[k] for k in keys})  # fmt: skip
        if r['file'] in ov:
            hl, ncore = ov[r['file']]
            if ncore > 0:
                row['highlight'] = hl
        rows.append(row)
    items.build(rows, cfg, force=True)
    open(os.path.join(cfg['dir'], 'README.md'), 'w').write(README)
    print('built %d items in %s' % (len(rows), cfg['dir']))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=('pick', 'build'))
    ap.add_argument('--jobs', type=int, default=6)
    a = ap.parse_args()
    {'pick': stage_pick, 'build': stage_build}[a.stage](a)


if __name__ == '__main__':
    main()
