"""Glare / moire image metrics (imgmet.py -> img_sample.pkl) against wobble.
A  episode stills vs matched controls (paired per episode; bootstrap over episodes clustered by takeoff; sign test)
B  moire/grid index vs defocus of the patch (fixed background row, 9 screen positions): is the pixel grid (and its alias)
   strongest where the lens focuses the screen plane? pitch < 2 px = beyond Nyquist
C  per-takeoff moire exposure (random box-on flight stills) vs wobble within batch (rank correlation, permutation p)
D  screen position: IPS glow (barcode-band black level vs u), wobble vs screen position
E  batch15 in-camera JPEG M vs CR3 embedded JPEG: grid/chroma levels, strip noise
python3 imgan.py > imgan.txt"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys

sys.path.insert(0, PATHS.REPO)
from core import af_bird
from lib import *
from imgmet import load_info

I = pd.read_pickle(f'{W}/img_sample.pkl')
SMP = pd.read_csv(f'{W}/sample.csv')
S = pd.read_pickle(f'{W}/stills.pkl')
key = ['batch', 'file']
D = I.merge(
    S[
        key
        + [
            'tk',
            'phase',
            'on',
            't_ms',
            'z_head_mm',
            'z_box_mm',
            'z_focus_mm',
            'focus_state',
            'focus_u',
            'dof_mm',
            'focus_err_mm',
            'eye_x',
            'eye_y',
            'img_w',
            'img_h',
            'fl',
            'ad',
            'tsens',
            'scen',
            'af_box_rel',
            'p_width',
        ]
    ].rename(columns={'img_w': 'img_w_csv'}),
    on=key,
    how='left',
)
D['grid_box'] = D[['afbox_grid_x', 'afbox_grid_y']].max(1)
D['grid_eye'] = D[['eye_grid_x', 'eye_grid_y']].max(1)
D['grid_bg'] = D[['bgup_grid_x', 'bgup_grid_y']].max(1)
D['def_box'] = (D.z_focus_mm - D.z_box_mm) / (D.dof_mm / 2)
D['def_head'] = (D.z_focus_mm - D.z_head_mm) / (D.dof_mm / 2)
MET = [
    'afbox_chroma_hf',
    'grid_box',
    'afbox_beat_x',
    'afbox_contrast',
    'afbox_p2',
    'grid_eye',
    'eye_chroma_hf',
    'bgup_chroma_hf',
    'grid_bg',
    'band_h_p5',
    'strip_h_p5',
    'strip_h_contrast',
]
pd.set_option('display.width', 230)
pd.set_option('display.max_columns', 40)


def boot_cl(vals, cl, n=4000, seed=5):
    vals = np.asarray(vals, float)
    cl = np.asarray(cl)
    m = np.isfinite(vals)
    vals, cl = vals[m], cl[m]
    u = np.unique(cl)
    by = {c: vals[cl == c] for c in u}
    rng = np.random.default_rng(seed)
    bs = [np.mean(np.concatenate([by[c] for c in rng.choice(u, len(u))])) for _ in range(n)]
    return vals.mean(), np.quantile(bs, 0.025), np.quantile(bs, 0.975), len(vals), len(u)


def sign_p(x):
    from math import comb

    x = np.asarray(x)
    x = x[np.isfinite(x) & (x != 0)]
    n = len(x)
    k = int((x > 0).sum())
    if n == 0:
        return np.nan
    p = sum(comb(n, i) for i in range(n + 1) if abs(i - n / 2) >= abs(k - n / 2)) / 2**n
    return min(1, p)


print('stills measured', len(I), 'by sample reason:', SMP.drop_duplicates(key).why.value_counts().to_dict())
# ---------------- A: episodes vs matched controls
print(
    '\n== A. Wobble-episode stills vs matched controls (same batch, box on, similar focus distance, strip position, image position)'
)
print(
    '   paired difference = episode mean - mean of its controls, per episode; mean [95% CI, bootstrap over takeoffs]; sign-test p'
)
for est in ('af',):
    E = pd.read_pickle(f'{W}/wob_{est}_ep.pkl')
    ctl = SMP[SMP.why == 'ctl'][['batch', 'file', 'match']].merge(D, on=key)
    for kind in ('F1', 'F2', 'F1+F2', 'EXIF-confirmed', 'strip artefact'):
        if kind == 'F1+F2':
            EE = E
        elif kind == 'EXIF-confirmed':
            EE = E[E.exif == 'CONFIRMED']
        elif kind == 'strip artefact':
            EE = E[(E.exif == 'FLAT') & E.pred_rev]
        else:
            EE = E[E.kind == kind]
        rows = []
        for r in EE.itertuples():
            fs = r.files.split(';')
            ep = D[(D.batch == r.batch) & D.file.isin(fs)]
            cc = ctl[(ctl.batch == r.batch) & ctl.match.isin(fs)]
            if ep.empty or cc.empty:
                continue
            d = {m: ep[m].mean() - cc[m].mean() for m in MET + ['def_box', 'def_head']}
            d['abs_def_box'] = ep.def_box.abs().mean() - cc.def_box.abs().mean()
            d['tk'] = r.tk
            rows.append(d)
        P = pd.DataFrame(rows)
        if P.empty:
            continue
        print(f'-- {kind}: {len(P)} episodes, {P.tk.nunique()} takeoffs')
        for m in MET + ['abs_def_box']:
            mu, lo, hi, n, nc = boot_cl(P[m], P.tk)
            base = ctl[m].median() if m in ctl else np.nan
            print(
                f'   {m:18} diff {mu:+.4f} [{lo:+.4f}, {hi:+.4f}]  (control median {base:.4f})  sign p {sign_p(P[m]):.3f}'
            )
# ---------------- A2: regression adjusting for defocus at the AF box
print(
    '\n== A2. Moire index in the AF box ~ wobble-episode membership + |defocus at box| + batch (OLS on stills in episodes and controls)'
)
epf = {(r.batch, f) for r in pd.read_pickle(f'{W}/wob_af_ep.pkl').itertuples() for f in r.files.split(';')}
Q = D[D.on & (D.phase == 'fly') & np.isfinite(D.def_box)].copy()
Q['ep'] = [(b, f) in epf for b, f in zip(Q.batch, Q.file)]
for m in ('afbox_chroma_hf', 'grid_box', 'afbox_beat_x'):
    q = Q[np.isfinite(Q[m])]
    Xd = pd.get_dummies(q.batch, drop_first=True).astype(float)
    Xd['ep'] = q.ep.astype(float)
    Xd['absdef'] = q.def_box.abs().clip(upper=6)
    Xd['c'] = 1
    y = q[m].values
    beta, *_ = np.linalg.lstsq(Xd.values, y, rcond=None)
    # cluster bootstrap over takeoffs
    rng = np.random.default_rng(9)
    tks = q.tk.unique()
    idx = {t: np.where(q.tk.values == t)[0] for t in tks}
    bs = []
    for _ in range(1000):
        ii = np.concatenate([idx[t] for t in rng.choice(tks, len(tks))])
        bb, *_ = np.linalg.lstsq(Xd.values[ii], y[ii], rcond=None)
        bs.append(bb)
    bs = np.array(bs)
    j = list(Xd.columns).index('ep')
    k = list(Xd.columns).index('absdef')
    print(
        f'   {m:16} ep coef {beta[j]:+.4f} [{np.quantile(bs[:, j], 0.025):+.4f}, {np.quantile(bs[:, j], 0.975):+.4f}]; |defocus| coef {beta[k]:+.4f} '
        f'[{np.quantile(bs[:, k], 0.025):+.4f}, {np.quantile(bs[:, k], 0.975):+.4f}] per DOF/2; mean {y.mean():.4f}; n {len(q)} stills'
    )
# ---------------- B: moire vs defocus of the patch (fixed background row)
print('\n== B. Background row (v = 0.30, u = 0.1..0.9): pixel-grid amplitude and chroma HF vs defocus of the patch')
info = load_info(list(zip(D.batch, D.file)))
rows = []
for r in D.itertuples():
    inf = info.get((r.batch, r.file))
    if inf is None or not np.isfinite(r.z_focus_mm) or not np.isfinite(r.dof_mm):
        continue
    Z, _ = af_bird.screen_depth(np.array(inf['H']), r.img_w_csv, r.img_h, float(r.fl), inf['aspect'], af_bird.SCREEN_MM)
    for j, uu in enumerate(np.linspace(0.1, 0.9, 9)):
        rows.append(
            dict(
                batch=r.batch,
                file=r.file,
                tk=r.tk,
                j=j,
                u=uu,
                z=Z(uu, 0.30),
                zf=r.z_focus_mm,
                dof=r.dof_mm,
                grid=max(getattr(r, f'row{j}_grid_x'), getattr(r, f'row{j}_grid_y')),
                chroma=getattr(r, f'row{j}_chroma_hf'),
                beat=getattr(r, f'row{j}_beat_x'),
                pitch=getattr(r, f'row{j}_pitch_x'),
                p5=getattr(r, f'row{j}_p5'),
            )
        )
B = pd.DataFrame(rows)
B['defo'] = (B.z - B.zf) / (B.dof / 2)
B['dbin'] = pd.cut(B.defo.abs(), [0, 0.5, 1, 2, 4, 8, 100], labels=['<0.5', '0.5-1', '1-2', '2-4', '4-8', '>8'])
B['pbin'] = pd.cut(B.pitch, [0, 1.6, 2.0, 2.4, 2.8, 10], labels=['<1.6', '1.6-2.0', '2.0-2.4', '2.4-2.8', '>2.8'])
print('   median grid amplitude (x1000) by |defocus| (DOF/2 units) and batch:')
print((B.groupby(['batch', 'dbin'], observed=True).grid.median().unstack() * 1000).round(1).to_string())
print('   median chroma HF (x1000) by |defocus| and batch:')
print((B.groupby(['batch', 'dbin'], observed=True).chroma.median().unstack() * 1000).round(1).to_string())
print(
    '   in-focus patches only (|defocus| < 1): grid (x1000) and chroma (x1000) by expected grid pitch in image px (< 2 = aliased):'
)
f_ = B[B.defo.abs() < 1]
print(
    pd.concat(
        [
            f_.groupby(['batch', 'pbin'], observed=True).grid.median() * 1000,
            f_.groupby(['batch', 'pbin'], observed=True).chroma.median() * 1000,
            f_.groupby(['batch', 'pbin'], observed=True).size().rename('n'),
        ],
        axis=1,
    )
    .round(1)
    .to_string()
)
# same patch position, same takeoff-batch: within-position contrast of grid between in-focus and out-of-focus stills
print(
    '   within fixed patch position: grid in focus (|def|<1) / grid defocused (|def|>4), median ratio per batch x position:'
)
rr = []
for (b, j), g in B.groupby(['batch', 'j']):
    a = g[g.defo.abs() < 1].grid.median()
    c = g[g.defo.abs() > 4].grid.median()
    if np.isfinite(a) and np.isfinite(c):
        rr.append(dict(batch=b, j=j, ratio=a / c, n_in=(g.defo.abs() < 1).sum()))
rr = pd.DataFrame(rr)
print(rr.groupby('batch').ratio.median().round(2).to_string())
# ---------------- C: per-takeoff exposure vs wobble
print(
    '\n== C. Per-takeoff moire/glare exposure (random box-on flight stills) vs wobble, within batch (Spearman rho; permutation p within batch)'
)
Wt = pd.read_pickle(f'{W}/wobrates_af.pkl').reset_index()
rnd = D[D.file.isin(SMP[SMP.why == 'rnd_fly'].file) & D.on].copy()
rnd = rnd.merge(SMP[SMP.why == 'rnd_fly'][key].drop_duplicates(), on=key)
ex = rnd.groupby('tk')[
    ['afbox_chroma_hf', 'grid_box', 'afbox_beat_x', 'band_h_p5', 'afbox_contrast', 'afbox_pitch_x']
].mean()
J = Wt.set_index('tk').join(ex, how='inner')
J = J[J.batch.isin(['batch10', 'batch11', 'batch12', 'batch13', 'batch14'])]


def rank(x):
    return pd.Series(x).rank().values


def sp_within(J, a, b, n=4000, seed=2):
    q = J[[a, b, 'batch']].dropna()
    ra = np.concatenate([rank(g[a]) - rank(g[a]).mean() for _, g in q.groupby('batch')])
    rb = np.concatenate([rank(g[b]) - rank(g[b]).mean() for _, g in q.groupby('batch')])
    r0 = np.corrcoef(ra, rb)[0, 1]
    rng = np.random.default_rng(seed)
    groups = [len(g) for _, g in q.groupby('batch')]
    cnt = 0
    for _ in range(n):
        off = 0
        pb = []
        for L in groups:
            pb.append(rng.permutation(rb[off : off + L]))
            off += L
        cnt += abs(np.corrcoef(ra, np.concatenate(pb))[0, 1]) >= abs(r0)
    return r0, (cnt + 1) / (n + 1), len(q)


for a in ('afbox_chroma_hf', 'grid_box', 'afbox_beat_x', 'band_h_p5', 'afbox_contrast', 'afbox_pitch_x'):
    for b in ('f1_rate', 'f2_rate', 'hf', 'exrev', 'sw_rate'):
        r0, p, n = sp_within(J, a, b)
        print(f'   {a:16} vs {b:8}: rho {r0:+.3f}  p {p:.3f}  n {n}')
# ---------------- D: screen position and IPS glow
print(
    '\n== D. Barcode-band black level (8-bit) across the screen, median per batch (u = 0.1 left .. 0.9 right); higher = more glow/glare'
)
bl = I.groupby('batch')[[f'band{j}_p5' for j in range(9)]].median().round(1)
bl.columns = [f'u{0.1 + 0.1 * j:.1f}' for j in range(9)]
print(bl.to_string())
print('   within-batch spread of the black level at the head column (band_h_p5): IQR per batch')
print(D.groupby('batch').band_h_p5.quantile([0.1, 0.5, 0.9]).unstack().round(1).to_string())
print(
    '\n   wobble episode rate by the bird\'s screen position (focus_u tercile of episode stills vs all box-on flight stills):'
)
E = pd.read_pickle(f'{W}/wob_af_ep.pkl')
Sf = S[(S.phase == 'fly') & S.on & (S.focus_state == 'ok')]
for b, g in Sf.groupby('batch'):
    if b in ('batch7', 'batch15'):
        continue
    q = np.quantile(g.focus_u, [1 / 3, 2 / 3])
    e = E[E.batch == b]
    ce = np.histogram(e.u, [-1, q[0], q[1], 2])[0]
    cs = np.histogram(g.focus_u, [-1, q[0], q[1], 2])[0]
    print(
        f'   {b}: episodes per 1000 box-on stills in u terciles (far-left .. near-right): '
        + ' '.join(f'{1000 * a / max(c, 1):.1f}' for a, c in zip(ce, cs))
        + f' (episodes {len(e)})'
    )
# ---------------- E: JPEG M vs CR3
print('\n== E. batch15 (in-camera JPEG M, 6000 px) vs CR3 batches: AF-box grid / chroma, expected pitch, strip noise')
print(
    D.groupby('batch')[['afbox_pitch_x', 'grid_box', 'afbox_chroma_hf', 'afbox_contrast']].median().round(3).to_string()
)
B.drop(columns=['dbin', 'pbin']).to_pickle(f'{W}/imgan_row.pkl')
D.to_pickle(f'{W}/imgan_D.pkl')
