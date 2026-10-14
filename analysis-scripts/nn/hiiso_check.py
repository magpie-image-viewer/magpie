# THROWAWAY (nn run 2 eval): pair accuracy of the NN nets and of the current score mg_p on the HUMAN high-ISO picks (6 stacks: tiny).
"""Usage: python analysis-scripts/nn/hiiso_check.py <model.onnx> [<model.onnx> ...]   (env MAGPIE_DATA, MAGPIE_RAWS)

Pairs, picks and replay come from analysis-scripts/hiiso-picks/hiiso_picks.py (human picks, ties skipped); mg_p and the AF box
centre come from _scratch/card-1014*/field-out/frames.csv. Each net reads a square region of 288 and of 480 sensor px at the AF box
centre of its own frame (no registration across frames), frame score = -mean of eval.score_region. Bootstrap: 2000 draws over
the 6 stacks, paired differences net - mg_p on the same draws."""

import importlib.util
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
DATA = os.environ['MAGPIE_DATA']
os.environ['MAGPIE_DATA'] = DATA
sys.path.insert(0, REPO)
sys.path.insert(0, HERE)
import eval as E  # noqa: E402

sp = importlib.util.spec_from_file_location(
    'hp', os.path.join(REPO, 'analysis-scripts', 'hiiso-picks', 'hiiso_picks.py')
)
hp = importlib.util.module_from_spec(sp)
sp.loader.exec_module(hp)
hp.print = lambda *a, **k: None


def main():
    scr = os.path.join(DATA, '_scratch')
    stacks = hp.load_set()
    kept, _ = hp.replay()
    recs, _, _ = hp.pair_table(stacks, kept)
    fr = pd.concat(
        [
            pd.read_csv(os.path.join(scr, 'card-' + c, 'field-out', 'frames.csv'), low_memory=False)
            for c in ('1014', '1014b')
        ]
    )
    fr['stem'] = fr['file'].str.replace(r'\.CR3$', '', regex=True)
    fr = fr.drop_duplicates('stem').set_index('stem')
    paths = {}
    for b in json.load(open(hp.SET))['bursts']:
        for f in b['frames']:
            paths[hp.stem(f['path'])] = f['path']
    names = sorted({n for s in stacks for n in s['names']})
    from field import rawcrop

    sid = np.array([r['stack'] for r in recs])
    ok = np.array([r['o'] != 0.5 for r in recs])
    print(f'stacks {len(stacks)}, frames {len(names)}, pairs {len(recs)}, non-tie pairs {int(ok.sum())}')

    def pacc(sc):
        v = []
        for r in recs:
            d = sc[r['a']] - sc[r['b']]
            v.append(0.5 if d == 0 or not np.isfinite(d) else float((d > 0) == (r['o'] == 1.0)))
        return np.array(v)

    mg = {n: float(fr.loc[n, 'mg_p']) if n in fr.index else np.nan for n in names}
    ref = pacc({n: (-1e9 if not np.isfinite(v) else v) for n, v in mg.items()})
    ids = np.unique(sid[ok])
    rng = np.random.default_rng(1)
    dr = rng.integers(0, len(ids), (2000, len(ids)))
    cnt = np.array([(ok & (sid == i)).sum() for i in ids])

    def ci(v):
        sm = np.array([v[ok & (sid == i)].sum() for i in ids])
        b = sm[dr].sum(1) / cnt[dr].sum(1)
        return np.percentile(b, [2.5, 97.5])

    c = ci(ref)
    nmg = sum(np.isfinite(list(mg.values())))
    print(
        f'current score mg_p: pacc {ref[ok].mean():.3f} [{c[0]:.3f}, {c[1]:.3f}] n {int(ok.sum())} pairs, '
        f'{len(ids)} stacks, frames with mg_p {nmg}/{len(names)}'
    )
    for onnx in sys.argv[1:]:
        for side in (288, 480):
            tasks = []
            for n in names:
                p = paths[n]
                cl, ct, _w, _h = rawcrop.info(p)['crop']
                tasks.append(
                    {
                        'onnx': onnx,
                        'path': p,
                        'x0': cl + float(fr.loc[n, 'box_cx']) - side / 2,
                        'y0': ct + float(fr.loc[n, 'box_cy']) - side / 2,
                        'side': side,
                    }
                )
            res = E.run_jobs(tasks, 8)
            errs = sum('err' in q for q in res)
            sc = {n: (-q['mean'] if 'mean' in q else -1e9) for n, q in zip(names, res)}
            v = pacc(sc)
            c1, c2 = ci(v), ci(v - ref)
            print(
                f'{os.path.basename(os.path.dirname(onnx))} side {side}: pacc {v[ok].mean():.3f} [{c1[0]:.3f}, {c1[1]:.3f}]'
                f'  net - mg_p {(v - ref)[ok].mean():+.3f} [{c2[0]:+.3f}, {c2[1]:+.3f}]'
                f'  n {int(ok.sum())} pairs, {len(ids)} stacks, read errors {errs}'
            )


if __name__ == '__main__':
    main()
