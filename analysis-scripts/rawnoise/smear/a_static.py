# THROWAWAY spike code (Smear Ellipse evaluation, 2026-10-11). Step 1: static null on stack0929.
import os, pickle, collections
import numpy as np

S = os.environ['SMEAR']
res = pickle.load(open(S + '/res_stack.pkl', 'rb'))
ok = [r for r in res if 'err' not in r]
print(
    'stack0929 frames read',
    len(ok),
    'errors',
    len(res) - len(ok),
    collections.Counter(r['err'][:40] for r in res if 'err' in r),
)
st = collections.Counter(r['state'] for r in ok)
print('states', dict(st))
idf = [r for r in ok if r['state'] == 'ok']
z = np.array([r['z_R'] for r in idf])
print(
    'identified (state ok)',
    len(idf),
    ' z_R quantiles 50/75/90/95/99',
    np.percentile(z, [50, 75, 90, 95, 99]).round(2),
    'max',
    z.max().round(2),
)
iso = np.array([r['iso'] for r in idf])
ex = np.array([r['exp_s'] for r in idf])
ws = np.array([r['win'][0] * r['win'][1] for r in idf])
print(
    'window half px',
    np.median([r['win'] for r in idf], axis=0),
    ' core share median',
    np.median([r['core_share'] for r in idf]).round(3),
)


def rate(m, zz, den=None):
    n = (m).sum()
    return (m & (z >= zz)).sum() / max(n, 1), int(n)


print('false motion share (z_R >= z), of identified frames / of all read frames:')
for zz in (2.5, 3, 3.5, 4, 5, 6, 8):
    r_all, n = rate(np.ones(len(z), bool), zz)
    print(
        f'  z {zz}: {r_all:.3f} ({(z >= zz).sum()}/{n}); of all {len(ok)} read: {(z >= zz).sum() / len(ok):.3f};  ISO1600 {rate(iso == 1600, zz)[0]:.3f} n{(iso == 1600).sum()}  ISO12800 {rate(iso == 12800, zz)[0]:.3f} n{(iso == 12800).sum()}'
    )
print('by exposure at z 3 / 5:')
for e in sorted(set(ex)):
    m = ex == e
    print(
        f'  exp 1/{1 / e:.0f}: n {m.sum()} false z>=3 {(m & (z >= 3)).sum() / m.sum():.3f}  z>=5 {(m & (z >= 5)).sum() / m.sum():.3f}  L_db median {np.median([r["L_db"] for r, mm in zip(idf, m) if mm]):.1f}'
    )
zs = np.arange(2.0, 8.01, 0.25)
f = [(zz, (z >= zz).mean()) for zz in zs]
print(
    'smallest z with rate <= 2 %:',
    next((zz for zz, v in f if v <= 0.02), None),
    ' <= 5 %:',
    next((zz for zz, v in f if v <= 0.05), None),
)
