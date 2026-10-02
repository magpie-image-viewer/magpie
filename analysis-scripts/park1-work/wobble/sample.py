"""Stills to measure in the image (imgmet.py):
  ep     : every still of every F1/F2 episode (af and cen estimators)
  ctl    : 2 matched controls per af-episode still: same batch, flight, box on, strip ok, not in any episode, from another
           takeoff without an episode of the same kind if possible; nearest in (z_focus/10 mm, focus_u/0.03, eye_x/400 px, eye_y/400 px)
  rnd    : per takeoff 4 random box-on flight stills + 2 random perched stills (seed 7)
  out    : O1/O5 outlier stills
python3 sample.py -> sample.csv"""

from lib import *

S = pd.read_pickle(f'{W}/stills.pkl')
rng = np.random.default_rng(7)
rows = []
epfiles = set()
for est in ('af', 'cen'):
    E = pd.read_pickle(f'{W}/wob_{est}_ep.pkl')
    for r in E.itertuples():
        for f in r.files.split(';'):
            rows.append(dict(batch=r.batch, file=f, why=f'ep_{est}_{r.kind}'))
            epfiles.add((r.batch, f))
E = pd.read_pickle(f'{W}/wob_af_ep.pkl')
eptk = set(E.tk)
pool = S[(S.phase == 'fly') & S.on & (S.focus_state == 'ok')].copy()
pool = pool[[(b, f) not in epfiles for b, f in zip(pool.batch, pool.file)]]
feat = lambda d: np.c_[d.z_focus_mm / 10, d.focus_u / 0.03, d.eye_x / 400, d.eye_y / 400]
used = set()
for r in E.itertuples():
    for f in r.files.split(';'):
        q = S[(S.batch == r.batch) & (S.file == f)]
        if q.empty or not np.isfinite(q.z_focus_mm.iloc[0]) or not np.isfinite(q.eye_x.iloc[0]):
            continue
        c = pool[(pool.batch == r.batch) & (pool.tk != r.tk)]
        c2 = c[~c.tk.isin(eptk)]
        if len(c2) > 50:
            c = c2
        d = ((feat(c) - feat(q)) ** 2).sum(1)
        for j in np.argsort(d):
            key = (r.batch, c.file.iloc[j])
            if key in used:
                continue
            used.add(key)
            rows.append(dict(batch=r.batch, file=c.file.iloc[j], why='ctl', match=f))
            if sum(1 for x in rows[-2:] if x.get('match') == f) >= 2:
                break
for tk, h in S.groupby('tk'):
    fl = h[(h.phase == 'fly') & h.on]
    pe = h[h.phase == 'perch']
    for d, k, nm in ((fl, 4, 'rnd_fly'), (pe, 2, 'rnd_perch')):
        if len(d):
            for f in rng.choice(d.file.values, min(k, len(d)), replace=False):
                rows.append(dict(batch=h.batch.iloc[0], file=f, why=nm))
X = pd.read_pickle(f'{W}/wob_af_still.pkl')
O = X[(X.kind == 'outlier') & (X.o1.fillna(False) | X.o5.fillna(False))]
for r in O.itertuples():
    rows.append(dict(batch=r.batch, file=r.file, why='out'))
D = pd.DataFrame(rows)
D.to_csv(f'{W}/sample.csv', index=False)
print(D.why.value_counts().to_string())
print('unique stills', D.drop_duplicates(['batch', 'file']).shape[0])
