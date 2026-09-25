"""Final-pass checks for FIELD-PARK1-LENS.md: numbers quoted in the report that no other output file prints.
  1. TO pre phase duration (median / mean) and lens frames per pre phase.
  2. Box class at frame 0 of the NT bursts that start >= 1 DOF off (lens_start.py definition), and of all 24 such starts.
  3. Bursts with a focal-length change inside the burst (zooming).
  4. Aperture by focal length / extender (perched sets).
  5. LensDriveWhenAFImpossible over all files (park/h3/exif_h3.tsv).
  6. What was sharp at the peak of the 12 S0 episodes (eye check + full-frame follow-up).
  7. Top-11 bursts by number of NT frames >= 1 DOF off.
  8. Per-run exc1 rate range within each TS arm (ts_dir.txt per-run table, recomputed).
Usage: python3 lens_verify.py > verify.txt"""
import numpy as np, pandas as pd
from lens_load import OUT, SP

ph = pd.read_csv(OUT + 'phases.csv'); fr = pd.read_pickle(OUT + 'frames_lens.pkl')
st = pd.read_csv(OUT + 'start_phases.csv'); ev = pd.read_csv(OUT + 'eyecheck_eval.csv'); sw = pd.read_csv(OUT + 'sweep_labels.csv')

p = ph[(ph.cls == 'TO') & (ph.phase == 'pre') & (ph.n_fd >= 3)]
print(f'1. TO pre phases with >= 3 lens frames: {len(p)}; dur_s median {p.dur_s.median():.3f} s, mean {p.dur_s.mean():.3f} s; '
      f'lens frames median {p.n_fd.median():.0f}')

so = st[st.o0.abs() >= 1]
print(f'2. starts >= 1 DOF off: all {len(so)} -> box0 {so.box0.value_counts().to_dict()}; '
      f'NT only {int((so.grp == "NT").sum())} -> box0 {so[so.grp == "NT"].box0.value_counts().to_dict()}')
print(f'   all NT phases with a start estimate ({int((st.grp == "NT").sum())}): box0 {st[st.grp == "NT"].box0.value_counts().to_dict()}')

z = fr.groupby('B').fl.agg(['min', 'max', 'nunique'])
print(f'3. bursts with > 1 focal length: {z[z["nunique"] > 1].index.tolist()}')

per = fr[fr.phase.isin(['perch', 'pre'])]
print('4. aperture by focal length (perched + pre frames):')
print(per.assign(flb=pd.cut(per.fl, [0, 300, 400, 499, 500, 1000])).groupby(['flb', 'ext'], observed=True)
      .fnum.agg(['min', 'median', 'max', 'size']).to_string())

ex = pd.read_csv(SP + 'park/h3/exif_h3.tsv', sep='\t', header=None, dtype=str, usecols=[0, 1, 2], names=['dir', 'file', 'lensdrive'])
print(f'5. LensDriveWhenAFImpossible over {len(ex)} files: {ex.lensdrive.value_counts().to_dict()}')

s0 = ev[ev.stratum == 'S0'][['E', 'B', 'peak', 'verdict', 'other', 'note']].merge(sw[['E', 'full_frame']], on='E', how='left')
s0['sharp_at_peak'] = np.where(s0.full_frame.notna(), 'FG (full frame)', s0.other)
print('6. S0 episodes (|peak| >= 3 DOF, perched): what is sharp at the peak')
print(s0[['E', 'B', 'peak', 'verdict', 'sharp_at_peak', 'note']].to_string(index=False))

nt = fr[(fr.cls == 'NT') & fr.o.notna()]
c = nt.assign(off=nt.o.abs() >= 1).groupby('B').off.sum().sort_values(ascending=False)
print(f'7. NT frames >= 1 DOF off: {int(c.sum())}; top 11 bursts: {c.head(11).astype(int).to_dict()}; '
      f'top 10 share {c.head(10).sum() / c.sum():.2f}, top 11 share {c.head(11).sum() / c.sum():.2f}')

b = ph[ph.cls.isin(['NT', 'JAY']) & (ph.phase == 'perch') & (ph.n_fd >= 3) & ph.set.isin(['TS-2 AD+2', 'TS+2 AD+2'])]
r = b.groupby(['run', 'set']).agg(n=('n_exc1', 'sum'), t=('dur_s', 'sum')).reset_index()
r['rate'] = r.n / r.t
print('8. per-run exc1 rate by TS arm: ' + '; '.join(f'{k}: {g.rate.min():.2f}-{g.rate.max():.2f} /s ({len(g)} runs)'
                                                    for k, g in r.groupby('set')))
