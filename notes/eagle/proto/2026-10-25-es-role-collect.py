"""PROTOTYPE, not runtime code. eagle 2026-10-25, Edge Steepness role: re-measure the runtime readings (stored arm) of the 29
owner-graded eye boxes (testsets/card-eyebox-2026-10-25) and the 50 diag frames (testsets/diag-2026-10) on the camera AF box, at the
main checkout (9f7478a), with the same code path as eagle-jl2 frames2 (eagle-audit/collect.py measure: pairscore._read, Frame Noise,
Detail SNR, raw_cut, the tile class map). The two-pass Box Edges arm is a separate run of analysis-scripts/boxedges_ab/probe_box.py
on the spike sharplib build. RAW folders are opened read only; nothing is written there.
Labels: eye-box grades and diag verdicts are the owner's (human), acceptance only; nothing is fitted on them.
Run: source <magpie-data>/agent-env.sh; PYTHONDONTWRITEBYTECODE=1 taskset -c 0-3 $MAGPIE_PY 2026-10-25-es-role-collect.py OUT.json"""

import json
import multiprocessing as mp
import os
import sys
import time

sys.path.insert(
    0,
    os.path.join(
        os.environ.get('MAGPIE_DATA', os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'magpie-data')),
        'eagle-audit',
    ),
)
import collect as C  # noqa: E402  (puts the main checkout on sys.path)

RAWS = os.environ['MAGPIE_RAWS']
SETS = (('eye', f'{RAWS}/testsets/card-eyebox-2026-10-25'), ('diag', f'{RAWS}/testsets/diag-2026-10'))


def jobs():
    out = []
    for kind, d in SETS:
        names = sorted(n for n in os.listdir(d) if n.upper().endswith('.CR3'))
        if not names:
            raise SystemExit(f'no frames in {d}')
        for n in names:
            out.append(dict(kind=kind, name=n, path=os.path.join(d, n), box=('af',), id=f'{kind}|{n}', thumbdir=None))
    return out


def run(job):
    try:
        return C.measure(job)
    except Exception as e:  # noqa: BLE001
        return dict(job, err=f'{type(e).__name__}: {e}')


def main():
    js = jobs()
    print('jobs', len(js), flush=True)
    t0 = time.time()
    with mp.Pool(4) as pool:
        res = list(pool.imap_unordered(run, js, chunksize=1))
    json.dump(res, open(sys.argv[1], 'w'))
    print(
        'wrote', sys.argv[1], len(res), 'errors', sum('err' in r for r in res), f'{time.time() - t0:.0f} s', flush=True
    )


if __name__ == '__main__':
    main()
