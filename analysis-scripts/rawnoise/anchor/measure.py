# THROWAWAY: Noise Anchor (CAL_V na2) check. Measures (key, ISO, fa_sn, srel, seconds) of single frames with
# rawgate.cal_measure in a process pool. Frames without AF boxes (the cross-body samples) get a central box of 600x600.
# Usage: measure.py <out.csv> <jobs> (--csv <merged.csv> | <folder> ...)   -- read only on every input
import csv, glob, math, os, sys, time
from multiprocessing import Pool

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
from field import meta, rawgate

_orig = meta.af_boxes


def _central(e, img_w=None, img_h=None):
    b = _orig(e, img_w, img_h)
    if b or not img_w:
        return b
    cx, cy = img_w / 2, img_h / 2
    return [(cx - 300, cy - 300, cx + 300, cy + 300)]


meta.af_boxes = _central


def one(path):
    t = time.perf_counter()
    r = rawgate.cal_measure(path)
    h = rawgate.cal_head(path)
    return (path, h[1]) + tuple(r[1:]) + (time.perf_counter() - t,)


if __name__ == '__main__':
    out, jobs = sys.argv[1], int(sys.argv[2])
    if sys.argv[3] == '--csv':
        paths = [r['path'] for r in csv.DictReader(open(sys.argv[4]))]
    else:
        paths = sorted(p for d in sys.argv[3:] for p in glob.glob(os.path.join(d, '*.[cC][rR]3')))
    with Pool(jobs) as p:
        rows = p.map(one, paths, chunksize=1)
    with open(out, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['path', 'key', 'iso', 'fa_sn', 'srel', 'sec'])
        w.writerows(rows)
    print(
        len(rows),
        'frames;',
        sum(1 for r in rows if math.isfinite(r[4])),
        'with srel;',
        f'median {sorted(r[5] for r in rows)[len(rows) // 2]:.3f} s/frame',
    )
