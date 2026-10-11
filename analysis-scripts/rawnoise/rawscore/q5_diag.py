# THROWAWAY (merged10-fix, 2026-10-11). Not runtime. HUMAN grades. Within-burst binary pair accuracy of each single input
# (JPEG box / pruned RAW box / full RAW box versions of fa_p and fa_tile75, the RAW inputs, the noise sigmas), over all bursts and
# over the bursts that lose pairs (q2.txt), plus the within-burst spread of each input (median over bursts of the IQR / global sd).
import numpy as np
import qlib as Q

d = Q.data()
S = d['S']
grp = S['grp']
lost = [
    '100EOSR5/81',
    '100EOSR5/69',
    '100EOSR5/79',
    '100EOSR5/106',
    '100EOSR5/65',
    '100EOSR5/78',
    '100EOSR5/73',
    '100EOSR5/77',
    '100EOSR5/66',
]
mlost = (
    np.array(
        [
            any(
                grp[i].endswith(b.split('/')[-1]) and grp[i] == g
                for g in [x for x in np.unique(grp) if x.endswith('/' + b.split('/')[-1]) or x == b]
            )
            for i in range(len(grp))
        ]
    )
    if False
    else np.isin(grp, [g for g in np.unique(grp) if any(g == b or g.endswith('/' + b.split('/')[-1]) for b in lost)])
)
print('lost bursts matched', len(np.unique(grp[mlost])), np.unique(grp[mlost])[:3])
F = {
    'fa_p JPEG': d['Xj'][:, 0],
    'fa_p RAW pruned': d['Xp'][:, 0],
    'tile75 JPEG': d['Xj'][:, 1],
    'tile75 RAW pruned': d['Xp'][:, 1],
    'lum_r2post': d['Xj'][:, 2],
    'lum_z2_log10': d['Xj'][:, 3],
    'x_E': d['Xj'][:, 4],
}
if 'Xf' in d:
    F['fa_p RAW full'] = d['Xf'][:, 0]
    F['tile75 RAW full'] = d['Xf'][:, 2 - 2 + 1]
F['-fa_sn (JPEG noise)'] = -S['sn']
F['-RAW sigma pruned'] = -d['sgp']
if 'sgf' in d:
    F['-RAW sigma full'] = -d['sgf']
Z = np.load(Q.OUT + '/p1_fit.npz')
F['merged10 logit'] = Z['RN_PDM']
F['merged9n logit'] = Z['SHIP']
print(
    f'{"input":24s} all-bursts pair acc | lost bursts pair acc | within-burst spread (median over bursts of sd / global sd)'
)
for k, v in F.items():
    v = np.where(np.isfinite(v), v, np.nanmedian(v))
    # break the 'no feature' ties: median fill makes ties, which score 0.5
    _, T = Q.burst_table(v, S)
    ub = np.unique(grp)
    ml = np.isin(ub, np.unique(grp[mlost]))
    sp = np.median([v[grp == b].std() for b in ub]) / (v.std() + 1e-12)
    print(f'{k:24s} {T[:, 0].sum() / T[:, 1].sum():.3f} | {T[ml, 0].sum() / T[ml, 1].sum():.3f} | {sp:.2f}')
print('Spearman between within-burst-centred inputs (pruned RAW vs JPEG fa_p), median over bursts:')
for a, b in (
    ('fa_p JPEG', 'fa_p RAW pruned'),
    ('tile75 JPEG', 'tile75 RAW pruned'),
    ('fa_p RAW full', 'fa_p RAW pruned'),
    ('-fa_sn (JPEG noise)', '-RAW sigma pruned'),
):
    if a in F and b in F:
        r = []
        for g in np.unique(grp):
            m = grp == g
            x, y = F[a][m], F[b][m]
            ok = np.isfinite(x) & np.isfinite(y)
            if ok.sum() > 6 and x[ok].std() > 0 and y[ok].std() > 0:
                r.append(np.corrcoef(np.argsort(np.argsort(x[ok])), np.argsort(np.argsort(y[ok])))[0, 1])
        print(f'  {a} vs {b}: median {np.median(r):.2f}')
