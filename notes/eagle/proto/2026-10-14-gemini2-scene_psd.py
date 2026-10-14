# PROTOTYPE, not runtime code. eagle 2026-10-14, Gemini round-2 check. Paths are placeholders: set them for your machine.
# scene-matched noise shape: lag-1, diag, PSD ratio per (scene, ISO, quality), defocused |c|>25 and |c|>60
import numpy as np, pandas as pd, os

Z = '<MAGPIE_DATA>/_scratch/bandladder/zones/1014'
l = pd.read_csv('D7_ladder_stacks/ladder_frames_labels.csv')
l = l[(l.label_variant == 'A') & (l.card.astype(str) == '1014') & (l.iso >= 6400)]


def gb(x, s):
    f0 = np.fft.fftfreq(x.shape[0])[:, None]
    f1 = np.fft.fftfreq(x.shape[1])[None, :]
    return np.fft.ifft2(np.fft.fft2(x) * np.exp(-2 * np.pi**2 * s**2 * (f0**2 + f1**2))).real


f = np.fft.fftfreq(384)
R = np.hypot(f[:, None], f[None, :])
hi = (R > 0.35) & (R < 0.5)
mid = (R > 0.08) & (R < 0.2)
rows = []
for _, q in l[l.c_px_signed.abs() > 25].iterrows():
    p = os.path.join(Z, q.stem + '.npz')
    if not os.path.exists(p):
        continue
    g = np.load(p)['g1'].astype(float)
    r = (g - gb(g, 6))[16:-16, 16:-16]
    P = np.abs(np.fft.fft2(r)) ** 2
    a = lambda dy, dx: np.mean(r * np.roll(np.roll(r, -dy, 0), -dx, 1)) / np.mean(r * r)
    rows.append(
        dict(
            scene=q.scene,
            iso=q.iso,
            q=q.Quality,
            c=abs(q.c_px_signed),
            x1=a(0, 1),
            y1=a(1, 0),
            d1=a(1, 1),
            x2=a(0, 2),
            psd=P[hi].mean() / P[mid].mean(),
        )
    )
d = pd.DataFrame(rows)
print(
    d.groupby(['scene', 'iso', 'q'])
    .agg(
        n=('c', 'size'),
        x1=('x1', 'median'),
        y1=('y1', 'median'),
        d1=('d1', 'median'),
        x2=('x2', 'median'),
        psd=('psd', 'median'),
    )
    .round(4)
    .to_string()
)
dd = d[d.c > 60]
print('c>60')
print(
    dd.groupby(['scene', 'iso', 'q'])
    .agg(n=('c', 'size'), x1=('x1', 'median'), psd=('psd', 'median'))
    .round(4)
    .to_string()
)
