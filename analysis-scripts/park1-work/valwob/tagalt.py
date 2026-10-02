"""Phase-free test: does the float tag itself alternate (frame-rate zig-zag) during F1 episodes? For each F1 episode
(stills a..c), take the raw float tag over the stills a+2 .. c+3 (the tag window that covers the image window at lag
2-3) and count alternating tag steps (consecutive steps of opposite sign, both >= 3 mm). Compare with same-length
windows elsewhere in box-on flight (no episode within +-6) and with perched windows. Also the F1 gain of the float at
integer lags with the strip steps (parity)."""

import sys

sys.path.insert(0, '.')
from vlib import *

S = pd.read_pickle('S_tag.pkl')
E = pd.read_pickle('ep.pkl')
FL = pd.read_pickle('fl.pkl')
seqs = {tk: h.reset_index(drop=True) for tk, h in S.groupby('tk', sort=False)}
fidx = {tk: flight_keep(h[h.fly]).index.values for tk, h in seqs.items()}


def nalt(y, thr=3.0):
    d = np.diff(y)
    d = d[np.isfinite(d)]
    return sum((d[i] * d[i + 1] < 0) and abs(d[i]) >= thr and abs(d[i + 1]) >= thr for i in range(len(d) - 1))


rows = []
E1 = E[(E.kind == 'F1') & E.batch.isin(SIM2)]
epwin = {}
for r in E1.itertuples():
    idx = fidx[r.tk]
    i0, i1 = idx[r.a], idx[r.c]
    h = seqs[r.tk]
    y = h.fdf.values[i0 + 2 : i1 + 4]
    rows.append(dict(kind='F1 episode', tk=r.tk, n=len(y), alt=nalt(y), alt_strip=nalt(h.zf.values[i0 : i1 + 1], 10)))
for r in E[E.batch.isin(SIM2)].itertuples():
    idx = fidx[r.tk]
    epwin.setdefault(r.tk, []).append((idx[r.a] - 6, idx[r.c] + 6))
rng = np.random.default_rng(4)
for tk, idx in fidx.items():
    if not tk.split(':')[0] in SIM2:
        continue
    h = seqs[tk]
    on = h.on.values
    for s in range(0, len(idx) - 6, 4):
        i0 = idx[s]
        i1 = idx[s + 3]
        if not on[i0 : i1 + 1].all() or any(a <= i1 and i0 <= b for a, b in epwin.get(tk, [])):
            continue
        y = h.fdf.values[i0 + 2 : i1 + 4]
        rows.append(
            dict(kind='flight, no episode', tk=tk, n=len(y), alt=nalt(y), alt_strip=nalt(h.zf.values[i0 : i1 + 1], 10))
        )
    P = h.index[h.perch.values]
    if len(P) >= 6:
        y = h.fdf.values[P[:6]]
        rows.append(dict(kind='perched (6 stills)', tk=tk, n=6, alt=nalt(y), alt_strip=np.nan))
D = pd.DataFrame(rows)
print('alternating float-tag steps (both >= 3 mm) per window of ~6 tag values:')
print(
    D.groupby('kind')
    .agg(
        windows=('alt', 'size'),
        mean_alt=('alt', 'mean'),
        any_alt=('alt', lambda x: (x > 0).mean()),
        two_plus=('alt', lambda x: (x >= 2).mean()),
    )
    .round(3)
    .to_string()
)
for k in ('F1 episode', 'flight, no episode'):
    g = D[D.kind == k]
    m, lo, hi = boot_tk(g, lambda d: (d.alt >= 2).mean(), n=500)
    print(f'   {k}: share with >= 2 tag alternations {m:.3f} [{lo:.3f}, {hi:.3f}]')

# amplitude: float tag (raw, window a+2..c+3) median |step| vs strip median |step| inside each F1 episode
amp = []
for r in E1.itertuples():
    idx = fidx[r.tk]
    i0, i1 = idx[r.a], idx[r.c]
    h = seqs[r.tk]
    ts = np.abs(np.diff(h.fdf.values[i0 + 2 : i1 + 4]))
    ss = np.abs(np.diff(h.zf.values[i0 : i1 + 1]))
    amp.append(dict(tk=r.tk, tag=np.nanmedian(ts), strip=np.nanmedian(ss), ratio=np.nanmedian(ts) / np.nanmedian(ss)))
A = pd.DataFrame(amp)
print(
    f'\nF1 episodes: median |step| float tag {A.tag.median():.1f} mm vs strip {A.strip.median():.1f} mm; per-episode ratio median {A.ratio.median():.2f} (IQR {A.ratio.quantile(0.25):.2f}-{A.ratio.quantile(0.75):.2f})'
)
st = []
for tk, idx in fidx.items():
    if not tk.split(':')[0] in SIM2:
        continue
    h = seqs[tk]
    for k in range(1, len(idx)):
        i0, i1 = idx[k - 1], idx[k]
        if i1 + 3 >= len(h) or not (h.on[i0] and h.on[i1]):
            continue
        dz = h.zf[i1] - h.zf[i0]
        if np.isfinite(dz) and 10 <= abs(dz) < 30:
            st.append(abs(h.fdf[i1 + 2] - h.fdf[i0 + 2]) / abs(dz))
print(f'all box-on flight strip steps of 10-30 mm: float |step| (lag 2) / strip |step| median {np.nanmedian(st):.2f}')
