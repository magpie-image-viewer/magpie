"""Does the lens-reported focus distance (EXIF, lag-aligned) follow the strip's step-to-step changes?
EXIF gain = slope of dEXIF (bin mid, mm) on dStrip (mm), steps between consecutive box-on flight stills with |dStrip| >= 10 mm.
Groups: steps inside F1 zig-zag episodes / alternating steps outside episodes (next step reverses, both >= 10) /
continuing steps (next step same sign) / all. Bootstrap over takeoffs. Baseline window concordance for reversals.
python3 exifgain.py [af|cen] > exifgain_<est>.txt"""

import sys
from lib import *

EST = sys.argv[1] if len(sys.argv) > 1 else 'af'
LAG = dict(batch7=-1, batch10=-2, batch11=-2, batch12=-2, batch13=-2, batch14=-2, batch15=0)
S = pd.read_pickle(f'{W}/stills.pkl').merge(pd.read_pickle(f'{W}/refocus.pkl'), on=['batch', 'file'], how='left')
S = S.sort_values(['batch', 'tk', 'ts', 'file']).reset_index(drop=True)
S['zf'] = S.zf_ok if EST == 'af' else np.where(S['st_' + EST] == 'ok', S['z_' + EST], np.nan)
E = pd.read_pickle(f'{W}/wob_{EST}_ep.pkl')
epfiles = {(r.batch, f) for r in E[E.kind == 'F1'].itertuples() for f in r.files.split(';')}
rows = []
for tk, h in S.groupby('tk', sort=False):
    b = h.batch.iloc[0]
    L = LAG[b]
    h = h.reset_index(drop=True)
    n = len(h)
    fm = h.fd_mid.values
    ex = np.full(n, np.nan)
    for j in range(n):
        if 0 <= j - L < n:
            ex[j] = fm[j - L]
    h['ex'] = ex
    F = h[h.phase == 'fly']
    keep = []
    last = -1
    for idx, t in zip(F.index, F.t_ms.values):
        if t > last:
            keep.append(idx)
            last = t
    F = F.loc[keep]
    z = np.where(F.on, F.zf, np.nan)
    e = F.ex.values
    fl = F.file.values
    d = np.diff(z)
    de = np.diff(e)
    for k in range(len(d)):
        if not np.isfinite(d[k]) or not np.isfinite(de[k]) or abs(d[k]) < 10:
            continue
        nxt = d[k + 1] if k + 1 < len(d) else np.nan
        prv = d[k - 1] if k > 0 else np.nan
        alt = (np.isfinite(nxt) and abs(nxt) >= 10 and np.sign(nxt) != np.sign(d[k])) or (
            np.isfinite(prv) and abs(prv) >= 10 and np.sign(prv) != np.sign(d[k])
        )
        inep = (b, fl[k]) in epfiles and (b, fl[k + 1]) in epfiles
        rows.append(dict(batch=b, tk=tk, d=d[k], de=de[k], alt=alt, inep=inep))
D = pd.DataFrame(rows)


def gain(g):
    return np.polyfit(g.d, g.de, 1)[0] if len(g) > 5 else np.nan


def boot(g, n=2000, seed=3):
    rng = np.random.default_rng(seed)
    tks = g.tk.unique()
    by = {t: x for t, x in g.groupby('tk')}
    bs = []
    for _ in range(n):
        pick = rng.choice(tks, len(tks))
        bs.append(gain(pd.concat([by[t] for t in pick])))
    return np.nanquantile(bs, [0.025, 0.975])


print(f'estimator {EST}; steps |dStrip| >= 10 mm between box-on flight stills; EXIF lag-aligned per batch')
print(
    f"{'group':34} {'steps':>6} {'tk':>4} {'gain':>6}  95% CI (takeoff bootstrap)   | reference: batch fit slope fd~zf is 0.69-0.91"
)
for nm, g in (
    ('all', D),
    ('continuing (no reversal next/prev)', D[~D.alt]),
    ('alternating, outside F1 episodes', D[D.alt & ~D.inep]),
    ('inside F1 zig-zag episodes', D[D.inep]),
):
    lo, hi = boot(g)
    print(f'{nm:34} {len(g):6d} {g.tk.nunique():4d} {gain(g):6.2f}  [{lo:.2f}, {hi:.2f}]')
print('\nby batch (all / continuing / alternating / in-episode):')
for b, g in D.groupby('batch'):
    print(
        b,
        [round(gain(x), 2) for x in (g, g[~g.alt], g[g.alt & ~g.inep], g[g.inep])],
        [len(x) for x in (g, g[~g.alt], g[g.alt & ~g.inep], g[g.inep])],
    )
