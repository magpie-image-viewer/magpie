# THROWAWAY: Noise Anchor (CAL_V na2) acceptance numbers from the csv files measure.py wrote.
# park1: repeated 24-frame draws (single-box frames with srel in range, upper half of the ISOs as calibrate_plan picks)
# -> new ratio/threshold vs old (ISO curve), gate decisions of the 854 labelled frames at both thresholds.
# bodies: per setting, old ratio (ISO >= 1600 frames) vs new ratio (srel in range, and all frames).
# Usage: check.py <park1.csv> <bodies.csv>
import csv, math, os, random, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
from field import rawgate as rg


def load(p):
    out = []
    for r in csv.DictReader(open(p)):
        v = [float(r[k]) for k in ('iso', 'fa_sn', 'srel')]
        out.append((r['path'], r['key'], *v))
    return out


def old(frames):
    f = [(i, s) for _, _, i, s, _ in frames if i >= 1600 and math.isfinite(s) and s > 0]
    if not f:
        return None
    lr = sorted(math.log(s) - (0.7733 + 0.3821 * math.log(i / 1600)) for i, s in f)
    n = len(lr)
    med = lr[n // 2] if n % 2 else 0.5 * (lr[n // 2 - 1] + lr[n // 2])
    r = math.exp(med)
    return r, rg.ANCHOR_T * min(1.0, max(0.4, r)), len(f)


def new(frames, in_range=True):
    f = [(r, s) for _, _, _, s, r in frames if math.isfinite(s) and math.isfinite(r) and s > 0 and r > 0]
    if in_range:
        f = [x for x in f if rg.SREL_MIN <= x[0] <= rg.SREL_MAX]
    if not f:
        return None
    r, t = rg.ratio_threshold([x[0] for x in f], [x[1] for x in f])
    return r, t, len(f)


if __name__ == '__main__':
    pk = load(sys.argv[1])
    rng = random.Random(1)
    print(
        'park1: %d frames, %d with srel, %d in srel range'
        % (len(pk), sum(math.isfinite(x[4]) for x in pk), len(new(pk) and [1] * new(pk)[2]))
    )
    print('all 854 frames: old ratio/t/n', old(pk), ' new ratio/t/n', new(pk))
    good = [x for x in pk if math.isfinite(x[4]) and rg.SREL_MIN <= x[4] <= rg.SREL_MAX and x[3] > 0]
    ts, rs = [], []
    for _ in range(2000):
        d = rng.sample(good, 24)
        r, t, _ = new(d)
        rs.append(r), ts.append(t)
    ts.sort(), rs.sort()
    print(
        '2000 draws of 24 (in range): ratio min/median/max %.3f %.3f %.3f ; t min/median/max %.3f %.3f %.3f ; share t == 2.30: %.3f'
        % (rs[0], rs[1000], rs[-1], ts[0], ts[1000], ts[-1], sum(t == 2.3 for t in ts) / len(ts))
    )
    # the same draws the way calibrate_plan picks them: upper half of the ISOs, spread
    up = sorted(good, key=lambda x: x[2])
    up = up[len(up) // 2 :]
    ts2 = []
    for _ in range(2000):
        d = rng.sample(up, 24)
        ts2.append(new(d)[1])
    print(
        '2000 draws of 24 from the upper half of the ISOs: share t == 2.30: %.3f, min t %.3f'
        % (sum(t == 2.3 for t in ts2) / len(ts2), min(ts2))
    )
    od = old(pk)[1]
    for lab, t in (('old t', od), ('new t median', ts[1000]), ('new t min', ts[0])):
        n_chg = sum((x[3] >= t) != (x[3] >= od) for x in pk if math.isfinite(x[3]))
        print('gate decisions changed vs old t %.3f when t = %.3f (%s): %d of %d' % (od, t, lab, n_chg, len(pk)))
    print(
        '\nbodies (old: ISO >= 1600 frames, new: srel in [%.4f, %.3f]; n frames; all = no range filter)'
        % (rg.SREL_MIN, rg.SREL_MAX)
    )
    bd = load(sys.argv[2])
    for k in sorted({x[1] for x in bd}):
        fr = [x for x in bd if x[1] == k]
        print(k, '| old', old(fr), '| new', new(fr), '| new all', new(fr, False))
