"""THROWAWAY prototype code (research spike, branch sparrow-fallback-recal): the one-shot fallback on viewer-pass features.

The records of the af_field first passes (fit_* folders: whole camera folders; test_* folders: the owner-graded test copies) carry
the features the viewer scores with, RAW Detail (lum_z2_log10) included. For every burst (folder + burst id of the records) the
frame's level in its burst (merged.burst_explain over the burst) is set against its level alone (merged.explain: a burst of one,
C = 0, u_hat from the frame's own readings); the edge path is burst-independent by construction, so the table is on the frames
without an in-focus edge proof (has_edge False in the records). A second block removes RAW Detail from the features of both arms
(lum_z2_log10 and lum_r2post None), to show what the reading alone moves. Level only: rank and u_hat are not touched.
Recomputed from the records at the commit under test; the records come from a fresh af_field pass (collect.py).
usage: python viewerpass.py   (MAGPIE_FALLBACK_WORK: folder with the fit_* and test_* output folders)"""

import glob
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import envpaths  # noqa: E402

from field import merged  # noqa: E402

LV = merged.LEVELS  # sharp, likely, soft, verysoft
PCT = (0, 5, 25, 50, 75, 95, 100)


def lvi(name):
    """level index of a level name ('very soft' and 'verysoft' both read as 3)"""
    return LV.index(name.replace('very soft', 'verysoft'))


def score_set(recs, strip):
    """per record the (S, level index) over its real burst and alone. recs: the records of one folder; strip: drop RAW Detail from
    the features of both arms. -> dict key -> (S_burst, lv_burst, S_alone, lv_alone)"""
    out = {}
    bursts = {}
    for r in recs:
        bursts.setdefault(r['extra'].get('burst'), []).append(r)
    for g in bursts.values():
        fs = []
        for r in g:
            f = dict(r['feats'])
            if strip:
                f['lum_z2_log10'] = f['lum_r2post'] = None
            fs.append(f)
        for r, f, eb in zip(g, fs, merged.burst_explain(fs)):
            ea = merged.explain(f)
            out[r['key']] = (eb['score'], lvi(eb['level']), ea['score'], lvi(ea['level']))
    return out


def shares(lv):
    """percent of each level over the level indexes lv"""
    lv = np.asarray(lv)
    return ' '.join('%s %5.1f' % (n[:6], 100.0 * (lv == i).mean()) for i, n in enumerate(LV)) if len(lv) else '-'


def report(title, rows):
    """rows: per fallback frame (S_b, lv_b, S_a, lv_a)"""
    a = np.array(rows, float).reshape(-1, 4)
    n = len(a)
    print(f'  {title}: fallback frames {n}')
    if not n:
        return
    d = a[:, 2] - a[:, 0]
    better, worse = int((a[:, 3] < a[:, 1]).sum()), int((a[:, 3] > a[:, 1]).sum())
    print(
        f'    level changes {better + worse} of {n} (alone better {better}, alone worse {worse}, same {n - better - worse})'
    )
    print(
        '    S alone - burst percentiles %s: %s'
        % ('/'.join(map(str, PCT)), ' / '.join('%+.2f' % v for v in np.percentile(d, PCT)))
    )
    print('    shares in burst: %s' % shares(a[:, 1]))
    print('    shares alone   : %s' % shares(a[:, 3]))


def main():
    work = envpaths.work()
    dirs = sorted(glob.glob(os.path.join(work, 'fit_*')) + glob.glob(os.path.join(work, 'test_*')))
    sets = {}
    for d in dirs:
        p = os.path.join(d, 'records.json')
        if not os.path.exists(p):
            print('skipped (no records.json):', os.path.basename(d))
            continue
        recs = [r for r in json.load(open(p)) if r.get('feats')]
        sets[os.path.basename(d)] = recs
    for strip in (False, True):
        print('=== RAW Detail %s' % ('REMOVED from both arms' if strip else 'kept (viewer-pass features)'))
        pooled = {'fit_*': [], 'test_*': []}
        for name, recs in sets.items():
            sc = score_set(recs, strip)
            fb = [r for r in recs if not r['has_edge']]
            rows = [sc[r['key']] for r in fb]
            ed = [sc[r['key']] for r in recs if r['has_edge']]
            drift = sum(1 for r in recs if abs(sc[r['key']][0] - r['score']) > 0.05) if not strip else 0
            dfb = (
                sum(1 for r in fb if abs(sc[r['key']][0] - r['score']) > 0.05 or lvi(r['level']) != sc[r['key']][1])
                if not strip
                else 0
            )
            z2 = sum(1 for r in fb if r['feats'].get('lum_z2_log10') is not None)
            n_one = sum(
                1 for r in recs if sum(1 for q in recs if q['extra'].get('burst') == r['extra'].get('burst')) == 1
            )
            print(
                f'{name}: frames {len(recs)}, edge path {len(ed)}, fallback {len(fb)} (with RAW Detail {z2}), alone-burst frames {n_one}'
                + (
                    ''
                    if strip
                    else f', burst S differing from records.json {drift} (fallback frames, S or level {dfb})'
                )
            )
            if ed:
                e = np.array(ed, float)
                print(
                    f'  edge path: S changes {int((abs(e[:, 2] - e[:, 0]) > 1e-9).sum())}, level changes {int((e[:, 3] != e[:, 1]).sum())}'
                )
            report('fallback', rows)
            pooled['test_*' if name.startswith('test_') else 'fit_*'].extend(rows)
        for k, rows in pooled.items():
            print(f'POOLED {k}')
            report('fallback', rows)
        allr = [x for recs in sets.values() for r in recs for x in (score_set([r], strip)[r['key']],)]  # noqa: F841


if __name__ == '__main__':
    main()
