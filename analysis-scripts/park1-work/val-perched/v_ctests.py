"""C2-C5 + Holm re-derived from own E1-main p_b; settings re-read from frames.csv (maker notes)."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
from vcommon import *
import itertools

E1rows = [r for r in A if r['box'] in ('head', 'body')]
pb = burst_pb(E1rows)
ids = sorted(pb, key=lambda i: int(KB[i]['B']))
y = np.array([pb[i] for i in ids])
fd = np.array([float(KB[i]['fd_m']) for i in ids])
dof = np.array([float(KB[i]['dof_mm']) for i in ids])
tone = np.array([KB[i]['tone'] for i in ids])
clut = np.array([{'clear': 0, 'some': 1, 'dense': 2}[KB[i]['clutter']] for i in ids])
run = np.array([int(KB[i]['run']) for i in ids])
setv = np.array([KB[i]['set'] for i in ids])
blk = np.array([int(KB[i]['block']) for i in ids])
bandv = np.array([band(d) for d in fd])
rng = np.random.default_rng(99)
NP = 20000
# settings check from maker notes
fr = {(r['dir'], r['file']): r for r in rd(f'{PATHS.REPO}/field/park1/frames.csv')}
bad = 0
fdmed = defaultdict(list)
for (i, im), k in KI.items():
    f = fr[(k['dir'], k['file'])]
    ts, ad = int(float(f['AFTrackingSensitivity'])), int(float(f['AFAccelDecelTracking']))
    lab = f"TS{ts:+d} AD{ad:+d}".replace('+0', '+0')
    if lab.replace('TS+0', 'TS+0') != KB[i]['set']:
        bad += 1
    if f['WholeAreaTracking'] not in ('1', 'On', 'on', '1.0'):
        bad += 1000
    fdmed[i].append(float(f['fd_mm']) / 1000 if f['fd_mm'] else np.nan)
print('settings mismatches (TS/AD vs key; +1000 per WAT not on):', bad, ' example WAT value', f['WholeAreaTracking'])
print(
    'KB fd_m vs median of 5 sampled frames: max |log ratio|',
    np.nanmax([abs(np.log(float(KB[i]['fd_m']) / np.nanmedian(v))) for i, v in fdmed.items()]).round(3),
)
# ---- C2
m = (fd >= 8) & (fd < 40) & np.isin(tone, ['dark', 'light'])
g = (tone == 'dark').astype(int)
st = np.where(fd < 16, 0, 1)


def wdiff(yy, gg, ss, mask):
    num = den = 0
    for s_ in (0, 1):
        mm = mask & (ss == s_)
        if (gg[mm] == 1).any() and (gg[mm] == 0).any():
            w = mm.sum()
            num += w * (yy[mm & (gg == 1)].mean() - yy[mm & (gg == 0)].mean())
            den += w
    return num / den


obs2 = wdiff(y, g, st, m)
null = []
for _ in range(NP):
    gg = g.copy()
    for s_ in (0, 1):
        ix = np.where(m & (st == s_))[0]
        gg[ix] = rng.permutation(g[ix])
    null.append(wdiff(y, gg, st, m))
p2 = (np.sum(np.abs(null) >= abs(obs2) - 1e-12) + 1) / (NP + 1)
print(
    f'C2 dark-light 8-40 band-weighted {obs2:+.3f} p {p2:.3f}; n dark {((g == 1) & m).sum()} light {((g == 0) & m).sum()} runs {len(set(run[m]))}',
    {
        b_: (
            round(y[m & (st == b_) & (g == 1)].mean(), 3),
            (m & (st == b_) & (g == 1)).sum(),
            round(y[m & (st == b_) & (g == 0)].mean(), 3),
            (m & (st == b_) & (g == 0)).sum(),
        )
        for b_ in (0, 1)
    },
)


# ---- C3, C4
def sp_perm(xx, yy):
    o = spearman(xx, yy)
    nl = np.array([spearman(xx, rng.permutation(yy)) for _ in range(NP)])
    return o, (np.sum(np.abs(nl) >= abs(o) - 1e-12) + 1) / (NP + 1)


r3, p3 = sp_perm(clut, y)
r4, p4 = sp_perm(np.log(fd), y)
r4d, p4d = sp_perm(np.log(dof), y)
print(
    f'C3 rho {r3:+.3f} p {p3:.3f} | means clear/some/dense',
    [round(y[clut == c].mean(), 3) for c in (0, 1, 2)],
    [int((clut == c).sum()) for c in (0, 1, 2)],
)
print(
    f'C4 rho {r4:+.3f} p {p4:.3f}; DOF rho {r4d:+.3f} p {p4d:.3f} | bands',
    {b_: (round(y[bandv == b_].mean(), 3), int((bandv == b_).sum())) for b_ in ('<8', '8-16', '16-40', '>40')},
)
# ---- C5 run-level exact
sel = np.isin(setv, ['TS-2 AD+2', 'TS+2 AD+2'])
runs = sorted(set(run[sel]))
rm = np.array([y[sel & (run == r_)].mean() for r_ in runs])
rg = np.array([setv[run == r_][0] == 'TS+2 AD+2' for r_ in runs]).astype(int)
obs5 = rm[rg == 1].mean() - rm[rg == 0].mean()
nl = []
for c in itertools.combinations(range(len(runs)), rg.sum()):
    gg = np.zeros(len(runs), int)
    gg[list(c)] = 1
    nl.append(rm[gg == 1].mean() - rm[gg == 0].mean())
nl = np.array(nl)
p5 = np.mean(np.abs(nl) >= abs(obs5) - 1e-12)
print(
    f'C5 run-level TS+2 - TS-2: {obs5:+.4f} exact p {p5:.4f} over {len(nl)} splits; runs {rg.sum()} vs {(rg == 0).sum()}; '
    f'burst-level diff {y[sel & (setv == "TS+2 AD+2")].mean() - y[sel & (setv == "TS-2 AD+2")].mean():+.3f} n {(sel & (setv == "TS+2 AD+2")).sum()}/{(sel & (setv == "TS-2 AD+2")).sum()}'
)


# block-stratified burst permutation
def sdiff(yy, gg, ss):
    num = den = 0
    for s_ in np.unique(ss):
        mm = ss == s_
        if (gg[mm] == 1).any() and (gg[mm] == 0).any():
            w = mm.sum()
            num += w * (yy[mm & (gg == 1)].mean() - yy[mm & (gg == 0)].mean())
            den += w
    return num / den


ys, gs = y[sel], (setv[sel] == 'TS+2 AD+2').astype(int)
for nm, ss in (('block', blk[sel]), ('band', bandv[sel])):
    o = sdiff(ys, gs, ss)
    nlx = []
    for _ in range(5000):
        gg = gs.copy()
        for s_ in np.unique(ss):
            ix = np.where(ss == s_)[0]
            gg[ix] = rng.permutation(gs[ix])
        nlx.append(sdiff(ys, gg, ss))
    print(f'  C5 within {nm}: {o:+.3f} p {(np.sum(np.abs(nlx) >= abs(o) - 1e-12) + 1) / 5001:.3f}')
# ---- Holm
ps = {'C2': p2, 'C3': p3, 'C4': p4, 'C5': p5}
o = sorted(ps, key=ps.get)
adj = {}
mx = 0
for k_, name in enumerate(o):
    mx = max(mx, min(1, (4 - k_) * ps[name]))
    adj[name] = mx
print('Holm adjusted', {k: round(v, 3) for k, v in adj.items()})
