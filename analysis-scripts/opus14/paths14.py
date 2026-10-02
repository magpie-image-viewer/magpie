"""Check that takeoffs with the same reconstructed pathRep flew the same path: eye trajectory (image px, relative
to the perched position, in bird sizes) on a 0-1.2 s grid, RMS difference same-pathRep vs different-pathRep.
usage: python3 paths14.py"""

from lib14 import *

T, I = get()
G = np.arange(0.05, 1.2, 0.02)
tr = {}
for x in I:
    if x['qc_bad']:
        continue
    s = T[x['key']]
    pre = [r for r in s if int(r['t_ms']) < 0 and r['eye_x']]
    fly, t = prep(s, 'drop')
    fly = [(tt, r) for tt, r in zip(t, fly) if r['eye_x']]
    if not pre or len(fly) < 10:
        continue
    x0, y0, px = f(pre[-1]['eye_x']), f(pre[-1]['eye_y']), np.median([f(r['bird_px']) for r in s if r['bird_px']])
    tt = np.array([a for a, _ in fly])
    ex = (np.array([f(r['eye_x']) for _, r in fly]) - x0) / px
    ey = (np.array([f(r['eye_y']) for _, r in fly]) - y0) / px
    m = G <= tt.max()
    tr[x['tk']] = (x, np.where(m, np.interp(G, tt, ex), np.nan), np.where(m, np.interp(G, tt, ey), np.nan))
same, diff, rows = [], [], []
keys = list(tr)
for i in range(len(keys)):
    for j in range(i + 1, len(keys)):
        a, b = tr[keys[i]], tr[keys[j]]
        d = np.sqrt(np.nanmean((a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2))
        if a[0]['pathrep'] == b[0]['pathrep']:
            same.append(d)
            rows.append(
                (
                    a[0]['pathrep'],
                    a[0]['f0'],
                    a[0]['ad'],
                    a[0]['sess'],
                    b[0]['f0'],
                    b[0]['ad'],
                    b[0]['sess'],
                    round(d, 2),
                )
            )
        else:
            diff.append(d)
print('RMS eye-trajectory difference (bird sizes), 0.05-1.2 s')
print(
    'same pathRep  n=%d  median %.2f  90th %.2f  max %.2f'
    % (len(same), np.median(same), np.percentile(same, 90), max(same))
)
print(
    'diff pathRep  n=%d  median %.2f  10th %.2f  min %.2f'
    % (len(diff), np.median(diff), np.percentile(diff, 10), min(diff))
)
for r in sorted(rows):
    print(r)
# nearest-neighbour check: is every takeoff's closest other takeoff one with the same pathRep?
ok = 0
for k in keys:
    best = min(
        (np.sqrt(np.nanmean((tr[k][1] - tr[j][1]) ** 2 + (tr[k][2] - tr[j][2]) ** 2)), j) for j in keys if j != k
    )
    ok += tr[best[1]][0]['pathrep'] == tr[k][0]['pathrep']
print('nearest neighbour has the same pathRep: %d/%d' % (ok, len(keys)))
