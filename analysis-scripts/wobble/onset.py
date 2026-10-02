"""(a) Limit-cycle check: is the screen plane in focus at the AF box, with the pixel grid (moire source) strongest, at the ONSET
still of a wobble episode? Onset = first still of the episode window; paired with that still's matched controls.
(b) Glare/IPS glow corrected for vignetting: barcode-band black/white ratio at the head column, by head-position tercile.
(c) Photographic cost: share of episode stills with |focus error| > DOF/2 vs their controls.
python3 onset.py > onset.txt"""

from lib import *
from statfun import boot_cl, sign_p

D = pd.read_pickle(f'{W}/imgan_D.pkl')
SMP = pd.read_csv(f'{W}/sample.csv')
E = pd.read_pickle(f'{W}/wob_af_ep.pkl')
ctl = SMP[SMP.why == 'ctl'][['batch', 'file', 'match']].merge(D, on=['batch', 'file'])
rows = []
for r in E.itertuples():
    f0 = r.files.split(';')[0]
    ep = D[(D.batch == r.batch) & (D.file == f0)]
    cc = ctl[(ctl.batch == r.batch) & (ctl.match == f0)]
    if ep.empty or cc.empty:
        continue
    rows.append(
        dict(
            tk=r.tk,
            kind=r.kind,
            exif=r.exif,
            grid=ep.grid_box.iloc[0] - cc.grid_box.mean(),
            chroma=ep.afbox_chroma_hf.iloc[0] - cc.afbox_chroma_hf.mean(),
            absdef=abs(ep.def_box.iloc[0]) - cc.def_box.abs().mean(),
            grid_ep=ep.grid_box.iloc[0],
            grid_c=cc.grid_box.mean(),
        )
    )
O = pd.DataFrame(rows)
print('(a) onset still minus matched controls (mean [95% CI over takeoffs], sign p)')
for kind, q in (
    ('all', O),
    ('F1', O[O.kind == 'F1']),
    ('F2', O[O.kind == 'F2']),
    ('EXIF-confirmed', O[O.exif == 'CONFIRMED']),
):
    for m in ('grid', 'chroma', 'absdef'):
        mu, lo, hi, n, nc = boot_cl(q[m], q.tk)
        print(
            f'   {kind:15} {m:7} {mu:+.4f} [{lo:+.4f}, {hi:+.4f}] n {n} episodes / {nc} takeoffs, sign p {sign_p(q[m]):.3f}'
        )
print('   median grid amplitude at onset vs controls:', round(O.grid_ep.median(), 4), round(O.grid_c.median(), 4))
# (b) vignetting-corrected black/white ratio at the head column
D['bw'] = D.band_h_p5 / D.band_h_p95
q = D[D.on & (D.phase == 'fly') & D.batch.isin(['batch10', 'batch11', 'batch12', 'batch13', 'batch14'])].copy()
q['ut'] = q.groupby('batch').focus_u.transform(lambda x: pd.qcut(x, 3, labels=['far', 'mid', 'near']))
print(
    '\n(b) barcode-band black/white ratio (x1000) at the head column by strip-u tercile (vignetting cancels); IPS glow/glare would raise it'
)
print((1000 * q.groupby(['batch', 'ut'], observed=True).bw.median().unstack()).round(1).to_string())
epf = {(r.batch, f) for r in E.itertuples() for f in r.files.split(';')}
q['ep'] = [(b, f) in epf for b, f in zip(q.batch, q.file)]
print(
    '   episode stills vs other sampled box-on flight stills, median black/white x1000:',
    (1000 * q.groupby('ep').bw.median()).round(2).to_dict(),
)
# (c) cost
S = pd.read_pickle(f'{W}/stills.pkl')
S['soft'] = S.focus_err_dof.abs() > 1
epS = S[[(b, f) in epf for b, f in zip(S.batch, S.file)]]
ctlS = S.merge(SMP[SMP.why == 'ctl'][['batch', 'file']], on=['batch', 'file'])
print(
    '\n(c) share of stills outside the depth of field (|err| > DOF/2): episode stills',
    round(epS.soft.mean(), 3),
    f'(n {len(epS)}),',
    'matched controls',
    round(ctlS.soft.mean(), 3),
    f'(n {len(ctlS)}); median |err| mm',
    round(epS.focus_err_mm.abs().median(), 1),
    'vs',
    round(ctlS.focus_err_mm.abs().median(), 1),
)
for k in ('F1', 'F2'):
    ff = {(r.batch, f) for r in E[E.kind == k].itertuples() for f in r.files.split(';')}
    s = S[[(b, f) in ff for b, f in zip(S.batch, S.file)]]
    print(f'   {k}: soft share {s.soft.mean():.3f}, median |err| {s.focus_err_mm.abs().median():.1f} mm, n {len(s)}')
