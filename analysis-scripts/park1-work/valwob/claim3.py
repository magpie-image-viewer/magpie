"""Claim 3: head<->body box flicker. af_box_rel distribution, switch rate, chance coincidence of episodes with switches
and with head reversals (random windows of the same length), lens/EXIF response to the box-depth jump at a switch."""

import sys

sys.path.insert(0, '.')
from vlib import *
from episodes import BINS

S = pd.read_pickle('S.pkl')
E = pd.read_pickle('ep.pkl')
FL = pd.read_pickle('fl.pkl')
F2 = FL[FL.batch.isin(SIM2)].copy()
on = F2[F2.on]
h_, e_ = np.histogram(on.af_box_rel.dropna(), bins=np.arange(0, 3.01, 0.1))
print('(3a) af_box_rel (box size / body height), box-on bird-sim2 flight stills; histogram 0.1 bins from 0:')
print('   ' + ' '.join(f'{e_[i]:.1f}:{h_[i]}' for i in range(len(h_)) if h_[i]))
print(
    '   share within 0.7-0.9 (near the 0.8 threshold):',
    round(((on.af_box_rel >= 0.7) & (on.af_box_rel < 0.9)).mean(), 3),
)
# box sizes in px: are there two discrete box sizes?
bw = on.af_boxes.str.split(',', expand=True).astype(float)
on = on.assign(bwpx=np.maximum(bw[2] - bw[0], bw[3] - bw[1]))
print(
    '   box size px quantiles',
    on.bwpx.quantile([0.05, 0.25, 0.5, 0.75, 0.95]).round(0).to_dict(),
    '; bird_px median',
    on.bird_px.median(),
)
# switch flags per consecutive box-on pair (flight sequence index j)
sw = []
for tk, h in F2.groupby('tk'):
    o = h.on.values
    rel = h.af_box_rel.values
    zb = h.z_box_mm.values
    zh = h.z_head_mm.values
    s = np.zeros(len(h), bool)
    for k in range(1, len(h)):
        if (
            o[k]
            and o[k - 1]
            and np.isfinite(rel[k])
            and np.isfinite(rel[k - 1])
            and (rel[k] < 0.8) != (rel[k - 1] < 0.8)
        ):
            s[k] = True
    sw.append(pd.Series(s, index=h.index))
F2['sw'] = pd.concat(sw)
pairs_on = sum(((h.on.values[1:]) & (h.on.values[:-1])).sum() for _, h in F2.groupby('tk'))
print(
    f'(3b) switches {F2.sw.sum()} of {pairs_on} box-on pairs = {F2.sw.sum() / pairs_on:.3f}; per box-on s {F2.sw.sum() / (F2.on.sum() / 30):.2f}'
)
# relative box change magnitude at switches: how far does af_box_rel move?
d_rel = []
for tk, h in F2.groupby('tk'):
    r = h.af_box_rel.values
    s = h.sw.values
    d_rel += [abs(r[k] - r[k - 1]) for k in range(1, len(h)) if s[k]]
print('   |d af_box_rel| at switches quantiles', np.quantile(d_rel, [0.1, 0.25, 0.5, 0.75]).round(2))

# chance coincidence: for each episode, random windows of the same length (stills a..c) in the same takeoff's box-on flight
print(
    '\n(3c) episode coincides with a switch (any switch at stills a..c+1) / starts <= 400 ms after a head reversal: observed vs same-length random windows in the same takeoffs'
)
rng = np.random.default_rng(8)
E2 = E[E.batch.isin(SIM2)]
byt = {tk: h.reset_index(drop=True) for tk, h in F2.groupby('tk')}
res = []
for r in E2.itertuples():
    h = byt[r.tk]
    L = r.c - r.a
    lo_, hi_ = (r.a, r.c + 1) if r.kind == 'F1' else (r.a - 2, r.c + 2)
    obs = h.sw.values[max(0, lo_) : min(len(h), hi_ + 1)].any()
    obs_rev = h.after_rev.values[r.a]
    cand = [a for a in range(len(h) - L) if h.on.values[a : a + L + 1].mean() >= 0.75]
    if not cand:
        continue
    pick = rng.choice(cand, 200)
    off = (lo_ - r.a, hi_ - r.a)
    nul = np.mean([h.sw.values[max(0, a + off[0]) : min(len(h), a + off[1] + 1)].any() for a in pick])
    nul_rev = np.mean([h.after_rev.values[a] for a in pick])
    res.append(dict(kind=r.kind, obs=obs, nul=nul, obs_rev=obs_rev, nul_rev=nul_rev, tk=r.tk))
R = pd.DataFrame(res)
for k, g in R.groupby('kind'):
    print(
        f'   {k}: n {len(g)}; with switch {g.obs.sum()} ({g.obs.mean():.2f}) vs chance {g.nul.mean():.2f}; after head reversal {g.obs_rev.sum()} ({g.obs_rev.mean():.2f}) vs chance {g.nul_rev.mean():.2f}'
    )


def exc(df, a, b):
    return df[a].mean() - df[b].mean()


for k, g in R.groupby('kind'):
    for a, b in (('obs', 'nul'), ('obs_rev', 'nul_rev')):
        m, lo, hi = boot_tk(g, lambda d: exc(d, a, b), n=1000)
        print(f'      {k} {a} - chance: {m:+.2f} [{lo:+.2f}, {hi:+.2f}]')

# lens and EXIF response to the box-depth jump at switches (relative to head motion), lag -2 for EXIF
print('\n(3d) lens response to box jumps: strip step and lag-aligned EXIF step over the switch step and the next one')
S['fdb'] = np.searchsorted(BINS, S.fd_lo.values).astype(float)
rows = []
for tk, h in S[S.batch.isin(SIM2)].groupby('tk', sort=False):
    h = h.reset_index(drop=True)
    F = flight_keep(h[h.fly])
    idx = F.index.values
    o = F.on.values
    rel = F.af_box_rel.values
    zb = F.z_box_mm.values.astype(float)
    zh = F.z_head_mm.values.astype(float)
    zf = F.zf.values.astype(float)
    for k in range(1, len(F) - 1):
        if not (o[k] and o[k - 1] and o[k + 1]) or not np.isfinite(rel[k - 1 : k + 1]).all():
            continue
        s = (rel[k] < 0.8) != (rel[k - 1] < 0.8)
        dzb = zb[k] - zb[k - 1] - (zh[k] - zh[k - 1])
        dzf2 = zf[k + 1] - zf[k - 1] - (zh[k + 1] - zh[k - 1])
        i0, i2 = idx[k - 1], idx[k + 1]
        dex = (h.fdm[i2 + 2] - h.fdm[i0 + 2]) if i2 + 2 < len(h) else np.nan
        rows.append(dict(tk=tk, sw=s, dzb=dzb, dzf2=dzf2, dex=dex, dzh2=zh[k + 1] - zh[k - 1]))
D = pd.DataFrame(rows)
for nm, g in (('switch', D[D.sw & (D.dzb.abs() >= 10)]), ('non-switch |dzb|>=10', D[~D.sw & (D.dzb.abs() >= 10)])):
    m = g.dzf2.notna()
    sl = np.polyfit(g.dzb[m], g.dzf2[m], 1)[0]
    me = g.dex.notna()
    sle = np.polyfit(g.dzb[me], g.dex[me] - g.dzh2[me] * 0.8, 1)[0]
    print(
        f'   {nm:22} n {len(g)}: |dzb| median {g.dzb.abs().median():.0f} mm; strip slope over 2 steps {sl:.2f}; corr {np.corrcoef(g.dzb[m], g.dzf2[m])[0, 1]:.2f}; '
        f'EXIF slope (head-corrected) {sle:.2f}; EXIF-moved same sign as box jump {(np.sign(g.dex[me & (g.dex != 0)]) == np.sign(g.dzb[me & (g.dex != 0)])).mean():.2f} of {(me & (g.dex != 0)).sum()}'
    )
R.to_pickle('coinc.pkl')
