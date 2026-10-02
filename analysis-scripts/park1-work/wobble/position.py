"""Why are wobble episodes more frequent on the far side of the screen? Per box-on flight still (bird-sim2 batches 10-14):
screen-position tercile of the strip reading (u; low u = far side), episode starts, head<->body box switches, head depth
reversals within +-200 ms, bird size (px), expected monitor-pixel pitch at the head (px; < 2 = aliased), focus error.
Then: episode-start rate by u tercile within strata of box-switch and reversal proximity (Mantel-Haenszel-style pooled
rate ratio far/near), and by pitch bin at matched u across batches. Takeoff-clustered bootstrap for the far/near ratio.
Also: perched stills (bird static, in focus on the screen plane) - moire amplitude vs lens steadiness.
python3 position.py > position.txt"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys

sys.path.insert(0, PATHS.REPO)
from lib import *

S = pd.read_pickle(f'{W}/stills.pkl')
E = pd.read_pickle(f'{W}/wob_af_ep.pkl')
BS = pd.read_pickle(f'{W}/boxswitch_af.pkl')
D = pd.read_pickle(f'{W}/imgan_D.pkl')
start = {(r.batch, r.file0) for r in E.itertuples()}
rows = []
for tk, h in S[(S.phase == 'fly') & S.batch.isin(['batch10', 'batch11', 'batch12', 'batch13', 'batch14'])].groupby(
    'tk', sort=False
):
    keep = []
    last = -1
    for idx, t in zip(h.index, h.t_ms.values):
        if t > last:
            keep.append(idx)
            last = t
    F = h.loc[keep]
    t = F.t_ms.values.astype(float)
    zh = F.z_head_mm.values.astype(float)
    # head reversals (rev.py definition)
    from wobble import head_reversals

    hr = np.array(head_reversals(t, zh))
    rel = F.af_box_rel.values
    on = F.on.values
    sw = np.r_[
        False,
        [
            (
                on[i]
                and on[i - 1]
                and np.isfinite(rel[i])
                and np.isfinite(rel[i - 1])
                and ((rel[i] < 0.8) != (rel[i - 1] < 0.8))
            )
            for i in range(1, len(F))
        ],
    ]
    swn = np.array([sw[max(0, i - 2) : i + 3].any() for i in range(len(F))])
    for i, r in enumerate(F.itertuples()):
        if not r.on or r.focus_state != 'ok':
            continue
        rows.append(
            dict(
                batch=r.batch,
                tk=tk,
                file=r.file,
                u=r.focus_u,
                start=(r.batch, r.file) in start,
                sw_near=bool(swn[i]),
                rev_near=bool(len(hr) and np.min(np.abs(hr - t[i])) <= 200),
                bird_px=r.bird_px,
                err=abs(r.focus_err_mm),
                dof=r.dof_mm,
                zh=r.z_head_mm,
            )
        )
P = pd.DataFrame(rows)
P['ut'] = P.groupby('batch').u.transform(lambda x: pd.qcut(x, 3, labels=['far', 'mid', 'near']))
pd.set_option('display.width', 220)
print('box-on, strip-ok flight stills, batches 10-14:', len(P), 'episode starts among them:', int(P.start.sum()))
print(
    '\nper batch x u tercile: stills, episode starts per 1000, box switch within +-2 stills (share), head reversal within +-200 ms (share), bird px, |err| mm'
)
g = P.groupby(['batch', 'ut'], observed=True)
print(
    pd.concat(
        [
            g.size().rename('n'),
            (1000 * g.start.mean()).rename('starts_per_1000'),
            g.sw_near.mean().rename('sw_near'),
            g.rev_near.mean().rename('rev_near'),
            g.bird_px.median().rename('bird_px'),
            g.err.median().rename('err_med'),
            g.zh.median().rename('zh'),
        ],
        axis=1,
    )
    .round(3)
    .to_string()
)
print('\nepisode-start rate per 1000 by u tercile within strata (all batches pooled, stratified by batch):')
for nm, m in (
    ('all', P.index == P.index),
    ('no box switch within +-2', ~P.sw_near),
    ('box switch within +-2', P.sw_near),
    ('no head reversal within 200 ms', ~P.rev_near),
    ('neither', ~P.sw_near & ~P.rev_near),
):
    q = P[m]
    r_ = q.groupby('ut', observed=True).start.mean() * 1000
    print(
        f'   {nm:32} far {r_.get("far", np.nan):5.1f}  mid {r_.get("mid", np.nan):5.1f}  near {r_.get("near", np.nan):5.1f}  (n {len(q)})'
    )


def mh_ratio(q):
    num = den = 0
    for b, g in q.groupby('batch'):
        a = g[g.ut == 'far']
        c = g[g.ut == 'near']
        if len(a) and len(c):
            N = len(a) + len(c)
            num += a.start.sum() * len(c) / N
            den += c.start.sum() * len(a) / N
    return num / den if den else np.nan


rng = np.random.default_rng(4)
for nm, m in (('all', P.index == P.index), ('neither switch nor reversal', ~P.sw_near & ~P.rev_near)):
    q = P[m]
    r0 = mh_ratio(q)
    tks = q.tk.unique()
    by = {t: x for t, x in q.groupby('tk')}
    bs = []
    for _ in range(1000):
        bs.append(mh_ratio(pd.concat([by[t] for t in rng.choice(tks, len(tks))])))
    print(
        f'far / near episode-start rate ratio ({nm}), stratified by batch: {r0:.2f} [{np.nanquantile(bs, 0.025):.2f}, {np.nanquantile(bs, 0.975):.2f}] (takeoff bootstrap)'
    )
# pitch at the head (image measure) for sampled stills, by tercile and batch
Dm = D[D.on & (D.phase == 'fly')].merge(P[['batch', 'file', 'ut']], on=['batch', 'file'])
print('\nexpected monitor-pixel pitch at the AF box (px) by batch x tercile (sampled stills):')
print(Dm.groupby(['batch', 'ut'], observed=True).afbox_pitch_x.median().unstack().round(2).to_string())
# perched: moire present, lens steady?
print('\n== Perched stills (bird static on the perch, pre-capture): moire amplitude at the AF box and lens steadiness')
Dp = D[D.phase == 'perch']
T = pd.read_pickle(f'{W}/wob_af_tk.pkl').set_index('tk')
for b, g in Dp.groupby('batch'):
    tt = T[T.batch == b]
    print(
        f'   {b}: perched stills measured {len(g)}; |focus err| median {g.focus_err_mm.abs().median():.1f} mm; grid_box median {g.grid_box.median():.3f} '
        f'(flight controls {D[(D.batch == b) & D.on & (D.phase == "fly")].grid_box.median():.3f}); chroma {g.afbox_chroma_hf.median():.3f}; '
        f'perched SD of z_focus median {tt.p_sd.median():.1f} mm (q90 {tt.p_sd.quantile(0.9):.1f}); takeoffs with >=2 perched reversals: {(tt.p_rev >= 2).sum()}/{tt.p_sd.notna().sum()}'
    )
# does perched lens jitter track the moire amplitude? per takeoff (perched grid mean vs perched SD), within batch
pm = Dp.groupby('tk').grid_box.mean()
J = T.join(pm.rename('pgrid'), how='inner').dropna(subset=['p_sd', 'pgrid'])
r = []
for b, g in J.groupby('batch'):
    if len(g) >= 8:
        r.append((b, len(g), np.corrcoef(g.pgrid.rank(), g.p_sd.rank())[0, 1]))
print(
    '   per-takeoff Spearman rho (perched grid amplitude vs perched z_focus SD):',
    [(b, n, round(x, 2)) for b, n, x in r],
)
P.to_pickle(f'{W}/position_P.pkl')
