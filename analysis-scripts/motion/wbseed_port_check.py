"""THROWAWAY check (Motion Seed port, branch pdiff-wbseed): not part of any pipeline, may be deleted.

Compares the runtime Motion Seed (field/motion.py motion_seed) with the spike's B2-BT-box rows (pdiff_wbseed_spike.py:
score_tracks, the BT part of add_bg, best_of, seed_rows 'box') on the same window results: the eight sets and the
held-out bursts. Rows identical = the same box and state on every frame. Hits are scored by the spike's score_cfg
(references are detector references, not human ratings; the eye points of burst 0730 are human).

usage: python wbseed_port_check.py (env as the spike's wb.sh plus SPIKE_DIR = the spike's analysis-scripts/motion
folder; run from this repository so that its field package is imported first: both sides then run its _tracks and
_run)"""

import os
import pickle
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..'))
from field import motion as RM  # noqa: E402  (the runtime under test; imported first so the spike uses it too)

sys.path.insert(0, os.environ['SPIKE_DIR'])
import pdiff_wbseed_spike as S  # noqa: E402

E = S.E


def spike_rows(frames, r):
    """-> (rows, chosen blob id) of the spike's B2-BT-box on the window result r"""
    n, w = r['n'], r['w']
    tr, _ = S.score_tracks(r)
    for t in tr:
        bx = t['box']
        t['ashare'] = float(np.mean((bx[:, 2] - bx[:, 0]) * (bx[:, 3] - bx[:, 1])) / (w * r['h']))
    steps = S.track_steps(tr)
    S.add_bg_features(tr, steps, S.bg_tracks(steps, S.BG_R * w), 'BT', w, n)
    t = S.best_of(tr, 'B2-BT')
    return S.seed_rows(r, frames, t, 'box'), (None if t is None else t['id'])


def main():
    jobs = []
    for nm in S.SETS:
        r, frames, ref, bad, _ = S.load_set(nm)
        jobs.append((nm, frames, r, ref, bad))
    for nm, frames, _, ref in S.held_out():
        with open(os.path.join(S.WB, 'ho_%s.pkl' % nm.split()[1]), 'rb') as f:
            r, _ = pickle.load(f)
        jobs.append((nm, frames, r, ref, set()))
    tot = [0, 0, 0, 0]
    allsame = True
    for nm, frames, r, ref, bad in jobs:
        rs, tid_s = spike_rows(frames, r)
        a = RM.motion_seed(r)
        if a is None:
            rr, tid_r = {f: ([0, 0, 0, 0], 'lost') for f in frames}, None
        else:
            rr, tid_r = E.rows_of(frames, a['targets'][0]), a['info']['track']
        diff = [f for f in frames if (list(rs[f][0]), rs[f][1]) != (list(rr[f][0]), rr[f][1])]
        hs, ns, exs, _ = S.score_cfg(nm, frames, rs, ref, bad)
        hr, nr, exr, _ = S.score_cfg(nm, frames, rr, ref, bad)
        if nm not in S.SETS:
            for i, v in enumerate((hs, ns, hr, nr)):
                tot[i] += v
        allsame &= not diff and tid_s == tid_r and hs == hr and exs == exr
        print(
            '%-11s n=%2d spike %2d/%-2d%s  runtime %2d/%-2d%s  rows identical: %s  track spike %s runtime %s%s'
            % (
                nm,
                len(frames),
                hs,
                ns,
                exs,
                hr,
                nr,
                exr,
                'yes' if not diff else 'NO (first diff frame %d)' % diff[0],
                tid_s,
                tid_r,
                '' if a is None else '  seed frame %d ms %.1f' % (a['info']['frame'], a['info']['ms']),
            )
        )
    print('held-out totals spike %d/%d runtime %d/%d' % tuple(tot))
    print('ALL IDENTICAL' if allsame else 'MISMATCH')


if __name__ == '__main__':
    main()
