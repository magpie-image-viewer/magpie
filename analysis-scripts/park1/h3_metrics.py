"""H3 (exploratory): lens hunting on dark vs light birds, with the AF box on the bird.
Inputs: h2_frames[_any].pkl / h2_bursts[_any].csv (h2_metrics.py: lag-2 lens trace fd2, DOF, eligible frames = single
head (or any) box, no jump, not frozen; P = still box), park/h3/species.csv (by-eye tone labels), park/h3/exif_h3.tsv
(MeasuredEV, BaseISO...), park/h3/frame_lum.csv (whole-frame grey mean from af_field's preview grid).
Per burst (bursts with >= 0.2 s of P steps):
  rev05      reversals >= 0.5 DOF per P-second (h2 rule); rev10 the same at 1.0 DOF; zz025 zig-zags >= 0.25 DOF
  travel     sum |d fd2| / DOF per P-second
  range_dof  max over still-box stretches (>= 4 frames) of (max - min fd2) / DOF  ('pull'); pull2 = range_dof >= 2
  toggle     over all eligible frames in stretches of >= 6 frames: best 2-means split of fd2; sep = |m1 - m2| / DOF,
             Ashman D = sqrt(2)|m1 - m2| / sqrt(s1^2 + s2^2), switches = changes of cluster label in time order;
             toggle = sep >= 1 and D >= 2 and switches >= 2 (lens visits one distance, leaves, and comes back)
  rho_bg     Spearman(fd2, bg_ratio = ring es / box es) over eligible frames (bursts with lens range >= 1 DOF only):
             > 0 = the surroundings get sharper relative to the box when the lens goes farther (back-focus on the
             background), < 0 = when it comes nearer (foreground); rho_es = Spearman(fd2, box es)
  covariates box_mean / box_std (grey, 0-255, in the box), box_rel = box_mean / frame mean grey, MeasuredEV, ISO,
             exposure time, lens distance, DOF, head-box size, AF area
Contrasts: dark - light (and jay, bw - light), pooled rates; CIs by cluster bootstrap over runs (4000); p by permutation
of tone labels within run (only runs holding both tones inform it) and within distance band.
Poisson regression (IRLS, offset log P-time) of reversal counts on tone + one covariate at a time; CIs by run bootstrap.
Usage: python3 h3_metrics.py [any] [nowatoff] > h3_metrics[_any][_nowatoff].txt  (needs h2_metrics.py [any] h3 first)"""

import sys, numpy as np, pandas as pd
from load import P, load

ANY = 'any' in sys.argv[1:]
SUF = ('_any' if ANY else '') + '_h3'  # h2_metrics.py [any] h3 outputs: include the WAT-off jay bursts B190/B191
NOJ = 'nowatoff' in sys.argv[1:]  # sensitivity: drop B190/B191
OUTS = SUF + ('_nowatoff' if NOJ else '')
rng = np.random.default_rng(5)
NB = 4000
fr = pd.read_pickle(P + f'an/h2_frames{SUF}.pkl')
bu = pd.read_csv(P + f'an/h2_bursts{SUF}.csv')
sp = pd.read_csv(P + 'h3/species.csv')
ex = pd.read_csv(
    P + 'h3/exif_h3.tsv',
    sep='\t',
    header=None,
    dtype=str,
    names=[
        'dir',
        'file',
        'lensdrive',
        'autoiso',
        'baseiso',
        'mev',
        'mev2',
        'expcomp',
        'cameraiso',
        'metering',
        'targetexp',
        'expmode',
        'assist',
        'eye',
        'subj',
    ],
)
ex['dir'] = ex.dir.str.replace('./', '', regex=False)
for c in ('mev', 'mev2', 'baseiso'):
    ex[c] = pd.to_numeric(ex[c], errors='coerce')
lum = pd.read_csv(P + 'h3/frame_lum.csv')
full = load(keep=(190, 191))
full = full.merge(ex[['dir', 'file', 'mev', 'baseiso', 'expmode']], on=['dir', 'file'], how='left').merge(
    lum, on=['dir', 'file'], how='left'
)
full['box_rel'] = full.box_mean / full.frame_mean
fr = fr.merge(
    full[['dir', 'file', 'bg_ratio', 'ring_es', 'box_mean', 'box_std', 'box_rel', 'mev', 'iso', 'exp_s', 'AFAreaMode']],
    on=['dir', 'file'],
    how='left',
)


def spearman(a, b):
    m = np.isfinite(a) & np.isfinite(b)
    if m.sum() < 6:
        return np.nan
    ra, rb = pd.Series(a[m]).rank().values, pd.Series(b[m]).rank().values
    return float(np.corrcoef(ra, rb)[0, 1]) if ra.std() > 0 and rb.std() > 0 else np.nan


def two_means(x):
    xs = np.sort(x)
    best = (-1, None)
    for k in range(2, len(xs) - 1):
        a, b = xs[:k], xs[k:]
        bv = len(a) * len(b) * (a.mean() - b.mean()) ** 2
        if bv > best[0]:
            best = (bv, (xs[k - 1] + xs[k]) / 2)
    return best[1]


rows = []
for B, g in fr.groupby('B'):
    e = g[g.elig].sort_values('j')
    row = dict(B=B)
    # still-box stretch ranges
    ok = (e.step_ok & e.stepP).values
    ranges, cur = [], []
    for k in range(len(e)):
        if ok[k] and cur:
            cur.append(k)
        else:
            if len(cur) >= 4:
                ranges.append(cur)
            cur = [k]
    if len(cur) >= 4:
        ranges.append(cur)
    rd = [(e.fd2.values[c].max() - e.fd2.values[c].min()) / np.median(e.dof2.values[c]) for c in ranges]
    row['range_dof'] = max(rd) if rd else np.nan
    # toggle: all eligible frames in E-runs of >= 6
    big = e.groupby('erun').filter(lambda v: len(v) >= 6)
    row['tog_n'] = len(big)
    if len(big) >= 6:
        x = big.fd2.values
        dof = np.median(big.dof2.values)
        thr = two_means(x)
        lab = x > thr
        m1, m2 = x[~lab], x[lab]
        s = np.sqrt((m1.var() + m2.var()) / 2) if len(m1) > 1 and len(m2) > 1 else np.nan
        row['sep'] = abs(m2.mean() - m1.mean()) / dof
        row['ashD'] = (
            np.sqrt(2) * abs(m2.mean() - m1.mean()) / np.sqrt(m1.var() + m2.var())
            if (m1.var() + m2.var()) > 0
            else np.inf
        )
        row['switches'] = int(
            sum(
                big.groupby('erun').apply(
                    lambda v: int((np.diff((v.fd2.values > thr).astype(int)) != 0).sum()), include_groups=False
                )
            )
        )
        row['toggle'] = int(row['sep'] >= 1 and row['ashD'] >= 2 and row['switches'] >= 2)
        rngdof = (x.max() - x.min()) / dof
        row['lens_range_all'] = rngdof
        if rngdof >= 1:
            row['rho_bg'] = spearman(big.fd2.values, big.bg_ratio.values)
            row['rho_es'] = spearman(big.fd2.values, big.es.values)
    e2 = e if len(e) else g
    for c in ('box_mean', 'box_std', 'box_rel', 'mev', 'iso', 'exp_s'):
        row[c] = pd.to_numeric(e2[c], errors='coerce').median()
    rows.append(row)
m = pd.DataFrame(rows)
b = bu.merge(m, on='B', how='left').merge(sp[['B', 'species', 'tone', 'flight_sky', 'watoff']], on='B')
if NOJ:
    b = b[b.watoff == 0]
b['iso'] = pd.to_numeric(b.iso, errors='coerce')
b['exp_ms'] = 1000 * pd.to_numeric(b.exp_s, errors='coerce')
b['eye'] = (b.head_px <= 250).astype(int)
b.to_csv(P + f'h3/h3_bursts{OUTS}.csv', index=False)
u = b[(b.P_time >= 0.2) & (b.tone != 'none')].copy()
u['pull2'] = (u.range_dof >= 2).astype(float)
u['anyrev'] = (u['P_rev0.5'] > 0).astype(float)
print(
    f'variant: {"any single box" if ANY else "head/eye box"}; WAT-off jay bursts B190/B191 {"EXCLUDED" if NOJ else "included"}; bursts with >= 0.2 s P-time: {len(u)} '
    f'(of {len(b)}); LensDriveWhenAFImpossible values in all 7389 files: {ex.lensdrive.value_counts().to_dict()}; '
    f'ExposureCompensation {ex.expcomp.value_counts().to_dict()}; mode {ex.expmode.value_counts().to_dict()}'
)
q = lambda v: f'{np.nanmedian(v):.3g} [{np.nanquantile(v, 0.25):.3g}-{np.nanquantile(v, 0.75):.3g}]'
print('\n== per tone (bursts entering): covariates median [IQR]')
print(
    u.groupby('tone')
    .agg(
        bursts=('B', 'size'),
        runs=('run', 'nunique'),
        P_time=('P_time', 'sum'),
        fd_m=('fd_m', q),
        dof_mm=('dof_mm', q),
        head_px=('head_px', q),
        box_mean=('box_mean', q),
        box_std=('box_std', q),
        box_rel=('box_rel', q),
        MeasuredEV=('mev', q),
        ISO=('iso', q),
        exp_ms=('exp_ms', q),
    )
    .to_string()
)
print('\n== per tone: hunting (pooled rates per P-second; shares per burst)')
RATES = {'rev05': 'P_rev0.5', 'rev10': 'P_rev1.0', 'zz025': 'P_zz0.25', 'travel': 'P_travel'}
SH = {'pull2': 'pull2', 'toggle': 'toggle', 'anyrev': 'anyrev'}


def stat(d, key):
    if key in RATES:
        return d[RATES[key]].sum() / d.P_time.sum() if d.P_time.sum() > 0 else np.nan
    return np.nanmean(d[key].values) if len(d) else np.nan


tab = []
for t, d in u.groupby('tone'):
    r = dict(tone=t, bursts=len(d))
    for k in list(RATES) + list(SH):
        r[k] = stat(d, k)
    r['range_med'] = np.nanmedian(d.range_dof)
    r['amp05_med'] = np.nanmedian(d['P_amp0.5'])
    r['rho_bg_med'] = np.nanmedian(d.rho_bg)
    r['n_rho'] = int(d.rho_bg.notna().sum())
    tab.append(r)
print(pd.DataFrame(tab).round(3).to_string(index=False))


def contrast(A, Bn, key, d):
    """B - A: cluster bootstrap over runs; permutation of tone within run and within distance band"""
    d = d[d.tone.isin([A, Bn])]
    obs = stat(d[d.tone == Bn], key) - stat(d[d.tone == A], key)
    runs = d.run.unique()
    grp = {r: d[d.run == r] for r in runs}
    bs = []
    for _ in range(NB):
        s = pd.concat([grp[r] for r in rng.choice(runs, len(runs))])
        bs.append(stat(s[s.tone == Bn], key) - stat(s[s.tone == A], key))
    bs = np.array(bs)
    out = {}
    for name, strat in (
        ('run', d.run.values),
        ('band', pd.cut(d.fd_m, [0, 8, 12, 16, 25, 40, 1e4]).astype(str).values),
    ):
        lab0 = d.tone.values
        cnt = 0
        for _ in range(3000):
            lab = lab0.copy()
            for k in np.unique(strat):
                mm = strat == k
                lab[mm] = rng.permutation(lab[mm])
            s = stat(d[lab == Bn], key) - stat(d[lab == A], key)
            cnt += abs(s) >= abs(obs) - 1e-12
        out[name] = (cnt + 1) / 3001
    inf = sum(1 for r in runs if set(grp[r].tone) >= {A, Bn})
    return obs, np.nanquantile(bs, 0.025), np.nanquantile(bs, 0.975), 2.8 * np.nanstd(bs), out, inf


for A, Bn in (('light', 'dark'), ('light', 'jay'), ('light', 'bw')):
    print(f'\n== {Bn} - {A}')
    for k in list(RATES) + list(SH):
        obs, lo, hi, mde, p, inf = contrast(A, Bn, k, u)
        print(
            f'  {k:7s} {obs:+.3f} [{lo:+.3f}, {hi:+.3f}] (run bootstrap)  MDE {mde:.2f}  p within-run {p["run"]:.3f} '
            f'({inf} runs hold both)  p within-distance-band {p["band"]:.3f}'
        )
# distance-matched: dark vs light at 6-25 m
w = u[u.fd_m.between(6, 25)]
print(f'\n== 6-25 m only: dark {int((w.tone == "dark").sum())} bursts, light {int((w.tone == "light").sum())}')
for k in ('rev05', 'travel', 'pull2', 'toggle'):
    obs, lo, hi, mde, p, inf = contrast('light', 'dark', k, w)
    print(
        f'  dark - light {k:7s} {obs:+.3f} [{lo:+.3f}, {hi:+.3f}]  p within-run {p["run"]:.3f}  p band {p["band"]:.3f}'
    )


# Poisson regression with offset
def poisson(X, y, off, it=50):
    beta = np.zeros(X.shape[1])
    for _ in range(it):
        eta = X @ beta + off
        mu = np.exp(eta)
        W = mu
        z = eta - off + (y - mu) / np.maximum(mu, 1e-9)
        A = X.T @ (W[:, None] * X) + 1e-6 * np.eye(X.shape[1])
        nb = np.linalg.solve(A, X.T @ (W * z))
        if np.max(np.abs(nb - beta)) < 1e-8:
            beta = nb
            break
        beta = nb
    return beta


yv = 'P_rev0.5'
d = u[u.tone.isin(['light', 'dark'])].copy()
d['dark'] = (d.tone == 'dark').astype(float)
d['logd'] = np.log(d.fd_m)
d['logiso'] = np.log(d.iso)
d['spot'] = (d.area == 'Spot AF').astype(float)
d['tsp'] = (d.set == 'TS+2 AD+2').astype(float)
print(
    f'\n== Poisson regression of {yv} counts (offset log P-time), dark vs light; rate ratio exp(b) [run-bootstrap 95 % CI]'
)
for cov in ([], ['logd'], ['eye'], ['logiso'], ['mev'], ['spot'], ['box_std'], ['tsp']):
    cols = ['dark'] + cov
    dd = d.dropna(subset=cols + [yv])
    X = np.c_[np.ones(len(dd)), dd[cols].values]
    y = dd[yv].values
    off = np.log(dd.P_time.values)
    beta = poisson(X, y, off)
    runs = dd.run.unique()
    bs = []
    for _ in range(1000):
        pick = rng.choice(runs, len(runs))
        s = pd.concat([dd[dd.run == r] for r in pick])
        if s.dark.nunique() < 2 or s[yv].sum() == 0:
            continue
        Xs = np.c_[np.ones(len(s)), s[cols].values]
        bs.append(poisson(Xs, s[yv].values, np.log(s.P_time.values)))
    bs = np.array(bs)
    txt = '  '.join(
        f'{c}: {np.exp(beta[i + 1]):.2f} [{np.exp(np.nanquantile(bs[:, i + 1], 0.025)):.2f}, {np.exp(np.nanquantile(bs[:, i + 1], 0.975)):.2f}]'
        for i, c in enumerate(cols)
    )
    print(f'  +{"+".join(cov) or "none":8s} n={len(dd)} events={int(y.sum())}  {txt}')
print('\n== dark / jay bursts entering, detail')
c = [
    'B',
    'species',
    'watoff',
    'run',
    'set',
    'fd_m',
    'dof_mm',
    'head_px',
    'P_time',
    'P_rev0.5',
    'P_travel',
    'range_dof',
    'sep',
    'ashD',
    'switches',
    'toggle',
    'rho_bg',
    'box_mean',
    'box_std',
    'box_rel',
    'mev',
    'iso',
    'exp_ms',
]
print(u[u.tone.isin(['dark', 'jay'])][c].round(2).to_string(index=False))
print('\n== top 15 bursts by range_dof (all tones)')
print(u.sort_values('range_dof', ascending=False)[c].head(15).round(2).to_string(index=False))
