"""Small extra checks for the report.
(1) batch7 perched wobble takeoffs and TS+2 perched jitter (twigs?)  (2) MDE (80 % power, two-sided 5 %) of the within-batch
wobble contrasts, from the bootstrap CI width  (3) fast jitter in DOF/2 units per batch (distance scaling across sessions)
(4) EXIF-vs-strip agreement after lag alignment  (5) O5 and wobble-confirmed rates by A/D in batch14 / batch13
python3 extras.py > extras.txt"""

from lib import *

T = pd.read_pickle(f'{W}/wob_af_tk.pkl')
Wr = pd.read_pickle(f'{W}/wobrates_af.pkl').reset_index()
S = pd.read_pickle(f'{W}/stills.pkl')
print('(1) batch7 perched: takeoffs with >= 2 perched reversals >= 10 mm')
p = T[(T.batch == 'batch7') & (T.p_rev >= 2)]
print(
    p[['tk', 'file0', 'tsens', 'ad', 'p_n', 'p_sd', 'p_maxstep', 'p_rev', 'p_exif_rev', 'p_exif_nchg']].to_string(
        index=False
    )
)
b7 = S[(S.batch == 'batch7') & (S.phase == 'perch')]
print(
    '   batch7 perched stills: occl > 0 share by TS/AD:',
    b7.groupby(['tsens', 'ad']).occl.apply(lambda x: round((x > 0).mean(), 3)).to_dict(),
    '; perched box on share:',
    b7.groupby(['tsens', 'ad']).on.mean().round(2).to_dict(),
)
print(
    '   batch7 perched SD by setting (median, n):',
    T[(T.batch == 'batch7') & T.p_sd.notna()]
    .groupby(['tsens', 'ad'])
    .p_sd.agg(['median', 'size'])
    .round(1)
    .to_dict('index'),
)
print('\n(2) MDE ~ 2.8 x SE, SE from the 95 % bootstrap CI width / 3.92 (wobrates_af_contrasts.csv)')
C = pd.read_csv(f'{W}/wobrates_af_contrasts.csv')
C['mde'] = 2.8 * (C.hi - C.lo) / 3.92
for (b, c), g in C.groupby(['batch', 'contrast'], sort=False):
    g = g.set_index('metric')
    print(
        f'   {b:7} {c:28} '
        + '; '.join(
            f'{m} {g.loc[m, "diff"]:+.2f} (MDE {g.loc[m, "mde"]:.2f}, base {g.loc[m, "A"]:.2f})'
            for m in ('hf', 'any_f1', 'f1_rate', 'any_f2', 'exrev', 'p_sd')
            if m in g.index and np.isfinite(g.loc[m, 'mde'])
        )
    )
print('\n(3) per-takeoff fast jitter hf (mm) and hf / (DOF/2), batch medians')
Wr['hf_dof'] = Wr.hf / (Wr.dof / 2)
print(
    Wr.groupby('batch')
    .agg(zh=('zh', 'median'), dof=('dof', 'median'), hf=('hf', 'median'), hf_dof=('hf_dof', 'median'), n=('tk', 'size'))
    .round(2)
    .to_string()
)
print('\n(4) EXIF bin vs strip-predicted bin after lag alignment (flight + perched, strip ok)')
LAG = dict(batch7=-1, batch10=-2, batch11=-2, batch12=-2, batch13=-2, batch14=-2, batch15=0)
for b, g in S.groupby('batch'):
    d = []
    for tk, h in g.groupby('tk'):
        fb = h.fd_bin.shift(LAG[b])
        pb = np.where(h.focus_state == 'ok', h.fd_pred_bin, np.nan)
        d += list((fb - pb).values)
    d = np.array(d, float)
    d = d[np.isfinite(d)]
    print(
        f'   {b}: same bin {np.mean(d == 0):.3f}, off by 1 {np.mean(np.abs(d) == 1):.3f}, off by >= 2 {np.mean(np.abs(d) >= 2):.4f} (n {len(d)})'
    )
print('\n(5) takeoff rates by setting')
O = pd.read_pickle(f'{W}/outliers_af_tk.pkl')
for b in ('batch13', 'batch14', 'batch15'):
    col = 'tsens' if b == 'batch15' else 'ad'
    for c in ('o5_run', 'wob_conf', 'wob_any', 'o2_any', 'o4_any'):
        g = O[O.batch == b].groupby(col)[c]
        k = g.sum().astype(int)
        n = g.size()
        vals = list(k.index)
        pr = ''
        if len(vals) >= 2:
            a, z = vals[0], vals[-1]
            pr = f'Fisher {a:+d} vs {z:+d} p {fisher_p(k[a], n[a] - k[a], k[z], n[z] - k[z]):.3f}'
        print(f'   {b} {c:9} ' + ', '.join(f'{col} {v:+d}: {k[v]}/{n[v]}' for v in vals) + '  ' + pr)
