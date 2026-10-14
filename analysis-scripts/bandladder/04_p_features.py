# THROWAWAY analysis code (Band Ladder runtime wiring, 2026-10-14). Not runtime. numpy only.
"""Band Ladder features of the registered crops of set P (the 353 registered frames of the Registered Green Detail fit;
HUMAN Pair Rating picks live in r1-weights/frames_u.csv) through the runtime path (field.regdetail.region_gd, which stores
the same bl features the Burst Registration pass stores). Crop origins: rgd-spec/golden_P.csv. Noise line: the af_field row
(raw_a_used, raw_bg) of r1-weights/af/frames.csv, the one the viewer uses. Writes $MAGPIE_DATA/_scratch/sparrow-bl/P_bl.csv
(item, frame, gd_z, bl_E0..4, bl_mloc, bl_m). Run from the worktree after sourcing agent-env.sh:
  python analysis-scripts/bandladder/04_p_features.py [workers]
"""

import csv
import importlib.util
import os
import sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
DATA = os.environ['MAGPIE_DATA']
SCR = os.path.join(DATA, '_scratch')
from field import rawcrop, regdetail  # noqa: E402


def one(t):
    path, x0, y0, a, b = t
    try:
        rawcrop.THREADS = 1
        inf = rawcrop.info(path, measure=True)
        g = regdetail.region_gd(path, inf, (a, b), x0, y0)
        return g
    except Exception as e:  # noqa: BLE001
        sys.stderr.write('FAIL %s %r\n' % (path, e))
        return None


def main():
    nw = int(sys.argv[1]) if len(sys.argv) > 1 else 6
    spec = importlib.util.spec_from_file_location('nn_eval', os.path.join(REPO, 'analysis-scripts', 'nn', 'eval.py'))
    ev = importlib.util.module_from_spec(spec)
    sys.modules['nn_eval'] = ev
    spec.loader.exec_module(ev)
    af = {(r['dir'], r['file']): r for r in csv.DictReader(open(os.path.join(SCR, 'r1-weights', 'af', 'frames.csv')))}
    reg = {(r['item'], r['frame']): r for r in csv.DictReader(open(os.path.join(SCR, 's1-term', 'reg_P.csv')))}
    gold = list(csv.DictReader(open(os.path.join(SCR, 'rgd-spec', 'golden_P.csv'))))
    tasks, keys = [], []
    for g in gold:
        if g['ok'] != '1' or not g['x0']:
            continue
        r = reg[(g['item'], g['frame'])]
        p = ev.frame_paths(os.environ['MAGPIE_RAWS'], r['path'])
        a = af.get((os.path.basename(os.path.dirname(r['path'])), os.path.basename(r['path']))) or {}
        try:
            ab = (float(a['raw_a_used']), float(a['raw_bg']))
        except (KeyError, ValueError):
            continue
        tasks.append((p, int(g['x0']), int(g['y0']), ab[0], ab[1]))
        keys.append((g['item'], g['frame'], g['gd_z'], ab))
    print('frames', len(tasks), flush=True)
    os.makedirs(os.path.join(SCR, 'sparrow-bl'), exist_ok=True)
    with Pool(nw) as pool, open(os.path.join(SCR, 'sparrow-bl', 'P_bl.csv'), 'w', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(['item', 'frame', 'gd_golden', 'gd_z', 'a', 'b'] + ['E%d' % k for k in range(5)] + ['mloc', 'm'])
        for (it, fr, gg, ab), g in zip(keys, pool.imap(one, tasks, chunksize=2)):
            if not g or 'bl' not in g:
                continue
            w.writerow([it, fr, gg, g.get('gd_z', ''), ab[0], ab[1], *g['bl']['E'], g['bl']['mloc'], g['bl']['m']])
    print('done')


if __name__ == '__main__':
    main()
