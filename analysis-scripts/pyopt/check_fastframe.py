"""Check field/fastframe.analyse against field/frame.analyse, row by row, on a frame list.

usage: check_fastframe.py MANIFEST.csv|LIST.txt [--n N] [-j 4]
Both run box-only (MAGPIE_SUBJECT=0, as the viewer's first pass). Every key of the two rows is
compared: numbers must be identical except the stated tolerances (box_lapn / ring_lapn 1e-6
relative, fa_sn / fa_hf / fa_ob / fa_p 1e-12 relative, gdesc / bdesc 1.0 grey level absolute).
"""

import argparse, csv, math, os, sys
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
os.environ['MAGPIE_SUBJECT'] = '0'
TOL_REL = {'box_lapn': 1e-6, 'ring_lapn': 1e-6, 'fa_sn': 1e-12, 'fa_hf': 1e-12, 'fa_ob': 1e-12, 'fa_p': 1e-12}
TOL_ABS = {'gdesc': 1.0, 'bdesc': 1.0}


def _pair(p):
    os.environ['MAGPIE_SUBJECT'] = '0'
    from field import frame, fastframe

    try:
        a = frame.analyse(p)
        b = fastframe.analyse(p)
    except Exception as e:
        return p, None, None, f'{type(e).__name__}: {e}'
    return p, a, b, None


def _same(k, x, y):
    """-> (ok, deviation)"""
    if isinstance(x, list) or isinstance(y, list):
        if not (isinstance(x, list) and isinstance(y, list)) or len(x) != len(y):
            return False, float('inf')
        d = max((abs(u - v) for u, v in zip(x, y) if not (math.isnan(u) and math.isnan(v))), default=0.0)
        return d <= TOL_ABS.get(k, 0.0), d
    if isinstance(x, float) and isinstance(y, float):
        if math.isnan(x) and math.isnan(y):
            return True, 0.0
        if x == y:
            return True, 0.0
        d = abs(x - y) / max(abs(x), abs(y), 1e-300)
        return d <= TOL_REL.get(k, 0.0), d
    return x == y, (0.0 if x == y else float('inf'))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('frames')
    ap.add_argument('--n', type=int, default=0)
    ap.add_argument('-j', type=int, default=4)
    a = ap.parse_args()
    if a.frames.endswith('.csv'):
        paths = [r['path'] for r in csv.DictReader(open(a.frames))]
    else:
        paths = [l.strip() for l in open(a.frames) if l.strip()]
    if a.n:
        paths = paths[: a.n]
    stats, errors, keydiff = {}, [], 0
    with ProcessPoolExecutor(a.j) as ex:
        for p, x, y, err in ex.map(_pair, paths, chunksize=4):
            if err:
                errors.append((p, err))
                continue
            if set(x) != set(y):
                keydiff += 1
                print('key sets differ', p, set(x) ^ set(y))
            for k in x:
                ok, d = _same(k, x.get(k), y.get(k))
                s = stats.setdefault(k, [0, 0, 0.0])
                s[0] += 1
                s[1] += ok
                if d != float('inf'):
                    s[2] = max(s[2], d)
                if not ok and s[0] - s[1] <= 3:
                    print(
                        'MISMATCH',
                        k,
                        os.path.basename(p),
                        *((f'max dev {d:.3g}',) if isinstance(x.get(k), list) else (x.get(k), y.get(k))),
                    )
    print(f'{len(paths)} frames, {len(errors)} errors, {keydiff} rows with different key sets')
    for p, e in errors[:10]:
        print('  error', p, e)
    bad = 0
    for k, (n, ok, d) in stats.items():
        if ok < n or d:
            print(f'  {k:22s} within tolerance {ok}/{n}  max deviation {d:.3g}')
        bad += n - ok
    print('all other keys identical' if not bad else f'{bad} values outside tolerance')


if __name__ == '__main__':
    main()
