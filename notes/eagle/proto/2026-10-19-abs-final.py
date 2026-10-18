# PROTOTYPE, not runtime code (eagle 2026-10-19). Paths: MAGPIE_SCRATCH holds eagle-roi/ (this run) and eagle-plevel/ (validate.py score
# cache hcp_scores.json and the stack geometry ugeo.json of 2026-10-18); MAGPIE_REPO is the magpie checkout or worktree.
import os as _os

# cross-stack agreement vs u_geo (HUMAN-derived), beta slope CI.
import json, math, sys
import numpy as np, pandas as pd

S = _os.environ['MAGPIE_SCRATCH'] + '/eagle-roi/ana/'
rng = np.random.default_rng(23)
DPIX = 0.9
M = pd.concat([pd.read_csv(S + f'{n}_us.csv').assign(set=n) for n in ('park1', 'park30sep')])
M['lim'] = np.log2(np.hypot(DPIX, M.airy))
# beta: slope of the best-of-burst (u1s - lim) on Ln, burst bootstrap
b = (
    M.groupby(['set', 'burst'])
    .apply(lambda x: pd.Series(dict(ln=x.ln.median(), best=(x.u1s - x.lim).min())), include_groups=False)
    .reset_index()
)


def slope(d):
    A = np.column_stack([np.ones(len(d)), d.ln])
    return np.linalg.lstsq(A, d.best, rcond=None)[0][1]


bs = [slope(b.iloc[rng.integers(0, len(b), len(b))]) for _ in range(1000)]
print(
    f'beta (best-of-burst slope on Ln, {len(b)} bursts): {slope(b):.3f} [{np.percentile(bs, 2.5):.3f}, {np.percentile(bs, 97.5):.3f}]'
)
BETA = round(slope(b), 2)
M['e0'] = M.u1s - M.lim - BETA * M.ln
c = np.percentile(M.e0, [5, 20, 55])
E0 = c[0] - (-math.log2(0.9))
print('A cuts e0', c.round(3), 'E0', round(E0, 3))
BANDS = (90, 60, 40)


def level(e):  # e = e0 - E0
    s = 100 * 2.0 ** (-np.maximum(0, e))
    return s, np.select([s >= BANDS[0], s >= BANDS[1], s >= BANDS[2]], [0, 1, 2], 3)


def load(n):
    o = pd.read_csv(S + f'{n}_us.csv')
    o['e0'] = o.u1s - np.log2(np.hypot(DPIX, o.airy)) - BETA * o.ln
    return o


for lab, D in (
    ('park1', M[M.set == 'park1']),
    ('park30sep', M[M.set == 'park30sep']),
    ('validation', load('val')),
    ('body samples', load('body')),
):
    s, lv = level(D.e0.values - E0)
    sh = np.bincount(lv, minlength=4) / len(D) * 100
    bb = pd.Series(lv).groupby(D.burst.values).min()
    old = D.level.value_counts(normalize=True) * 100
    print(
        f'{lab:12s} n {len(D):5d} new {sh.round(1)} | shipped {[round(old.get(k, 0), 1) for k in ("sharp", "likely", "soft", "verysoft")]} | bursts with a Sharp frame {100 * (bb == 0).mean():.0f} % of {len(bb)} | S median {np.median(s):.0f}'
    )
for bn, lo, hi in (('<1600', 0, 1600), ('1600-6399', 1600, 6400), ('>=6400', 6400, 1e9)):
    D = M[(M.iso >= lo) & (M.iso < hi)]
    s, lv = level(D.e0.values - E0)
    print(f'   main ISO {bn:10s} n {len(D):5d} {(np.bincount(lv, minlength=4) / len(D) * 100).round(1)}')
for m_, D in pd.concat([load('body'), load('val')]).groupby('Model'):
    s, lv = level(D.e0.values - E0)
    print(
        f'   body {m_:16s} n {len(D):3d} levels {np.bincount(lv, minlength=4)} S {np.round(s).astype(int).tolist()[:8]}'
    )
N = pd.read_csv(S + 'N_us.csv')
N['e0'] = N.u1s - np.log2(np.hypot(DPIX, N.airy)) - BETA * N.ln
for g in ('sharp', 'slight', 'soft'):
    D = N[N.grade == g]
    s, lv = level(D.e0.values - E0)
    print(
        f'   N {g:6s} n {len(D):3d} -> levels % {(np.bincount(lv, minlength=4) / len(D) * 100).round(0)}  S median {np.median(s):.0f}'
    )
json.dump(dict(BETA=BETA, E0=E0, DPIX=DPIX, BANDS=BANDS), open(S + 'final_constants.json', 'w'))
# stacks (crop scores): cross-stack and the owner's level words (b118 stack, R52_9650+12)
rows = json.load(open('anch_rows.json'))
st = sorted({r['ck'] for r in rows})
si = {s_: i for i, s_ in enumerate(st)}
Sx = np.array([si[r['ck']] for r in rows])
U = np.array([r['ug'] for r in rows])
I, J = np.triu_indices(len(rows), 1)
k = (Sx[I] != Sx[J]) & (np.abs(U[I] - U[J]) >= 0.5)
I, J = I[k], J[k]
sI = U[I] < U[J]


def ag(x, w):
    d = x[I] - x[J]
    ww = w[Sx[I]] * w[Sx[J]] * (d != 0)
    return 100 * (ww * ((d > 0) == sI)).sum() / ww.sum()


x = -np.array([r['u1s'] - math.log2(math.hypot(DPIX, r['airy'])) - BETA * r['ln'] for r in rows])
ref = np.array([r['pl'] for r in rows])
W = [np.bincount(rng.integers(0, len(st), len(st)), minlength=len(st)).astype(float) for _ in range(2000)]
B = np.array([(ag(x, w), ag(x, w) - ag(ref, w)) for w in W])
print(
    f'cross-stack -e: {ag(x, np.ones(len(st))):.1f} [{np.percentile(B[:, 0], 2.5):.1f}, {np.percentile(B[:, 0], 97.5):.1f}], vs p_lvl (c43ddaa {ag(ref, np.ones(len(st))):.1f}) {ag(x, np.ones(len(st))) - ag(ref, np.ones(len(st))):+.1f} [{np.percentile(B[:, 1], 2.5):+.1f}, {np.percentile(B[:, 1], 97.5):+.1f}], {len(st)} stacks, {len(I)} pairs'
)
s, lv = level(-x - E0)
for ck in st:
    rr = [(r, s[i], lv[i]) for i, r in enumerate(rows) if r['ck'] == ck]
    best = min(rr, key=lambda t: t[0]['ug'])
    print(
        f'   {ck.split("|")[1][:34]:34s} F {best[0]["F"]:5.2f} ugeo_best {2 ** best[0]["ug"]:5.2f} px: S {best[1]:5.1f} level {["sharp", "likely", "soft", "vsoft"][best[2]]}; stack levels {np.bincount([t[2] for t in rr], minlength=4)}'
    )
