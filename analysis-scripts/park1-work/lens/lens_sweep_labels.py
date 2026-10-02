"""Search-sweep check (coordinator item c): full-frame follow-up (lens/sweep_B*_E*.jpg from lens_sweepcheck.py) of the
perched exc1 episodes >= 3 DOF whose 1200 px context showed nothing sharp, labelled by the analyst (not blind), plus a
scan of the lens extremes in every perched phase (NT, JAY, TO pre): the largest |o| per phase, and any lens frame
< 3 m or > 150 m (lens end stops / far limit would show there in a search).
Labels (full frame): what is sharp at the PEAK frame outside the crop.
Usage: python3 lens_sweep_labels.py > sweep.txt"""

import numpy as np, pandas as pd
from lens_load import OUT

L = [
    dict(
        E='E16',
        B=17,
        file='100EOSR5/R52_6837.CR3',
        lens_m=9.98,
        peak=-11.5,
        full_frame='FG: the grass band in the lower half of the frame (~10 m) is sharp, bird at 13.6 m soft',
        sweep=0,
    ),
    dict(
        E='E35',
        B=50,
        file='100EOSR5/R52_7527.CR3',
        lens_m=7.38,
        peak=-5.8,
        full_frame='FG: grass in front of / below the bird sharp, bird soft',
        sweep=0,
    ),
    dict(
        E='E45',
        B=126,
        file='100EOSR5/R52_9589.CR3',
        lens_m=11.79,
        peak=-3.8,
        full_frame='FG: the path and leaves in front of the pigeon and the grass verge (lower left) sharp; at REF 14.33 m the path behind is sharper',
        sweep=0,
    ),
    dict(
        E='E32',
        B=34,
        file='100EOSR5/R52_7207.CR3',
        lens_m=9.34,
        peak=-3.1,
        full_frame='FG: grass in the lower half sharp; the wagtail had walked (higher in frame = farther) and is soft',
        sweep=0,
    ),
]
x = pd.DataFrame(L)
x.to_csv(OUT + 'sweep_labels.csv', index=False)
print('== full-frame check of the >= 3 DOF perched excursions with nothing sharp in the crop')
print(x.to_string(index=False))
ev = pd.read_csv(OUT + 'eyecheck_eval.csv')
s0 = ev[ev.stratum == 'S0'].copy()
s0['obj'] = s0.other.where(~s0.E.isin(x.E), 'FG')
print(
    '\nS0 census (12 perched exc1 episodes >= 3 DOF) after the full-frame check: verdict',
    s0.verdict.value_counts().to_dict(),
    '; sharp object at the peak',
    s0.obj.value_counts().to_dict(),
    '; search sweeps 0',
)
fr = pd.read_pickle(OUT + 'frames_lens.pkl')
per = fr[(fr.cls.isin(['NT', 'JAY']) | ((fr.cls == 'TO') & (fr.phase == 'pre'))) & fr.o.notna()]
m = per.groupby('B').agg(
    cls=('cls', 'first'),
    omax=('o', lambda v: v.iloc[np.argmax(np.abs(v.values))]),
    ref_m=('ref', lambda v: v.iloc[0] / 1000),
    fdmin=('fd2', 'min'),
    fdmax=('fd2', 'max'),
    n=('o', 'size'),
)
print(
    f'\n== perched phases {len(m)}: |o|max >= 3: {int((m.omax.abs() >= 3).sum())}, >= 5: {int((m.omax.abs() >= 5).sum())}, >= 10: {int((m.omax.abs() >= 10).sum())}'
)
print(
    f'   lens frames < 3 m: {int((per.fd2 < 3000).sum())}; > 150 m: {int((per.fd2 > 150000).sum())}; min / ref ratio min {np.min(m.fdmin / 1000 / m.ref_m):.2f}, max / ref max {np.max(m.fdmax / 1000 / m.ref_m):.2f}'
)
print(m[m.omax.abs() >= 3].round(2).to_string())
allf = fr[fr.fd2.notna()]
print(
    f'\nall sets: lens frames < 3 m {int((allf.fd2 < 3000).sum())}, > 150 m {int((allf.fd2 > 150000).sum())}; overall min {allf.fd2.min() / 1000:.2f} m, max {allf.fd2.max() / 1000:.1f} m'
)
