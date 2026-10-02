"""Far-side excess of wobble episodes: lens or measurement, and is it just depth-of-field scaling?
(i)  EXIF class of episodes by u tercile of the strip reading
(ii) strip-independent: EXIF bin reversals (lag-aligned, a -> b -> a within <= 4 stills) per 1000 box-on flight stills by tercile
     of the HEAD's screen position (u of the head from the homography, not the strip), and the strip-predicted count
(iii) fast jitter |2nd-difference residual| of z_focus in mm and in DOF/2 units by head-position tercile
python3 position2.py > position2.txt"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, json

sys.path.insert(0, PATHS.REPO)
from core import af_bird
from lib import *

LAG = dict(batch7=-1, batch10=-2, batch11=-2, batch12=-2, batch13=-2, batch14=-2, batch15=0)
S = pd.read_pickle(f'{W}/stills.pkl')
E = pd.read_pickle(f'{W}/wob_af_ep.pkl')
B5 = ['batch10', 'batch11', 'batch12', 'batch13', 'batch14']
# head u from homography
hu = {}
for b in B5:
    cr = json.load(open(f'{R}cr3/{b}/{FN[b]}_cache.json'))
    df = S[S.batch == b].set_index('file')
    for v in cr.values():
        f = v['file']
        if f not in df.index or not np.isfinite(df.at[f, 'eye_x']):
            continue
        Hinv = np.linalg.inv(np.array(v['_H']))
        hu[(b, f)] = af_bird.apply(Hinv, [(df.at[f, 'eye_x'], df.at[f, 'eye_y'])])[0][0]
S = S[S.batch.isin(B5)].copy()
S['hu'] = [hu.get((b, f), np.nan) for b, f in zip(S.batch, S.file)]
print('(i) EXIF class of episodes by strip-u tercile (per batch terciles of box-on flight stills)')
Sf = S[(S.phase == 'fly') & S.on & (S.focus_state == 'ok')]
cut = {b: np.quantile(g.focus_u, [1 / 3, 2 / 3]) for b, g in Sf.groupby('batch')}
Eb = E[E.batch.isin(B5)].copy()
Eb['ut'] = [('far', 'mid', 'near')[int(np.searchsorted(cut[b], u))] for b, u in zip(Eb.batch, Eb.u)]
print(pd.crosstab([Eb.ut], Eb.exif).to_string())
rows = []
for tk, h in S.groupby('tk', sort=False):
    b = h.batch.iloc[0]
    L = LAG[b]
    h = h.reset_index(drop=True)
    n = len(h)
    fb = h.fd_bin.values.astype(float)
    pb = h.fd_pred_bin.values.astype(float)
    eb = np.full(n, np.nan)
    for j in range(n):
        if 0 <= j - L < n:
            eb[j] = fb[j - L]
    h['eb'] = eb
    h['pb'] = np.where(h.focus_state == 'ok', pb, np.nan)
    F = h[h.phase == 'fly']
    keep = []
    last = -1
    for idx, t in zip(F.index, F.t_ms.values):
        if t > last:
            keep.append(idx)
            last = t
    F = F.loc[keep].reset_index(drop=True)
    on = F.on.values
    z = np.where(on & (F.focus_state == 'ok'), F.z_focus_mm, np.nan)
    dof = F.dof_mm.values
    e_ = np.where(on, F.eb, np.nan)
    p_ = np.where(on, F.pb, np.nan)
    for i in range(1, len(F) - 1):
        if not on[i]:
            continue

        # reversal starting at i: bin changes at i and returns within <= 4 stills
        def rev_at(s):
            if not (np.isfinite(s[i]) and np.isfinite(s[i - 1]) and s[i] != s[i - 1]):
                return False
            for j in range(i + 1, min(len(s), i + 5)):
                if not np.isfinite(s[j]):
                    return False
                if s[j] == s[i - 1]:
                    return True
                if s[j] != s[i]:
                    return False
            return False

        r2 = z[i] - (z[i - 1] + z[i + 1]) / 2
        rows.append(
            dict(
                batch=b,
                tk=tk,
                hu=F.hu.iloc[i],
                exrev=rev_at(e_),
                prrev=rev_at(p_),
                r2=r2,
                r2d=r2 / (dof[i] / 2),
                dof=dof[i],
                zh=F.z_head_mm.iloc[i],
            )
        )
P = pd.DataFrame(rows)
P['ht'] = P.groupby('batch').hu.transform(lambda x: pd.qcut(x, 3, labels=['far', 'mid', 'near']))
g = P.groupby(['batch', 'ht'], observed=True)
print(
    '\n(ii)/(iii) by HEAD screen-position tercile (strip-independent position): EXIF bin reversals per 1000 box-on stills, strip-predicted ones,'
)
print(
    '      fast jitter = robust SD of the 2nd-difference residual of z_focus (mm and DOF/2 units), median DOF and z_head'
)
rsd = lambda x: 1.4826 * np.nanmedian(np.abs(x - np.nanmedian(x)))
print(
    pd.concat(
        [
            g.size().rename('n'),
            (1000 * g.exrev.mean()).rename('exif_rev_per_1000'),
            (1000 * g.prrev.mean()).rename('pred_rev_per_1000'),
            g.r2.agg(rsd).rename('jit_mm'),
            g.r2d.agg(rsd).rename('jit_dof'),
            g.dof.median().rename('dof'),
            g.zh.median().rename('zh'),
        ],
        axis=1,
    )
    .round(2)
    .to_string()
)
q = P.groupby('ht', observed=True)
print(
    '\npooled:',
    pd.concat(
        [
            (1000 * q.exrev.mean()).rename('exif_rev'),
            (1000 * q.prrev.mean()).rename('pred_rev'),
            q.r2.agg(rsd).rename('jit_mm'),
            q.r2d.agg(rsd).rename('jit_dof'),
        ],
        axis=1,
    )
    .round(2)
    .to_string(),
)


# bootstrap far/near ratio of EXIF reversal rate, stratified by batch
def ratio(Q):
    num = den = 0
    for b, g in Q.groupby('batch'):
        a = g[g.ht == 'far']
        c = g[g.ht == 'near']
        if len(a) and len(c):
            N = len(a) + len(c)
            num += a.exrev.sum() * len(c) / N
            den += c.exrev.sum() * len(a) / N
    return num / den if den else np.nan


rng = np.random.default_rng(8)
tks = P.tk.unique()
by = {t: x for t, x in P.groupby('tk')}
bs = [ratio(pd.concat([by[t] for t in rng.choice(tks, len(tks))])) for _ in range(500)]
print(
    f'\nEXIF-only reversal rate far/near (head position), stratified by batch: {ratio(P):.2f} [{np.nanquantile(bs, 0.025):.2f}, {np.nanquantile(bs, 0.975):.2f}]'
)


def ratio_j(Q, col):
    rr = []
    for b, g in Q.groupby('batch'):
        rr.append(rsd(g[g.ht == 'far'][col]) / rsd(g[g.ht == 'near'][col]))
    return np.mean(rr)


for col in ('r2', 'r2d'):
    bs = [ratio_j(pd.concat([by[t] for t in rng.choice(tks, len(tks))]), col) for _ in range(300)]
    print(
        f'fast jitter far/near ({"mm" if col == "r2" else "DOF/2 units"}), mean of batch ratios: {ratio_j(P, col):.2f} [{np.nanquantile(bs, 0.025):.2f}, {np.nanquantile(bs, 0.975):.2f}]'
    )
