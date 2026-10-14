# PROTOTYPE, not runtime code. Paths point at the local scratch copies; set them for your machine.
# Scratch check (eagle 2026-10-14): spatial correlation of RAW noise on strongly defocused ladder zones.
# Inputs: Band Ladder zone caches (G1, G2 uint16 planes, 416 x 416 plane px, black 2048), labels (physical, agent-made).
# Per frame: r = G - Gauss(G, 6 plane px) on G1 and on G2 (residual = noise + negligible defocused signal).
# Reports per ISO and Quality: lag autocorrelations of r (plane px), PSD ratio (0.35-0.5 / 0.08-0.2 cycles per plane px),
# corr(r1, r2s) (G1 vs G2 noise shared?), and Vollath F4 noise bias (rho1 - rho2) * var(S).
import os
import numpy as np
import pandas as pd

S = "<MAGPIE_DATA>/_scratch"
Z = S + "/bandladder/zones/1014"


def gblur(x, s):
    n0, n1 = x.shape
    f0 = np.fft.fftfreq(n0)[:, None]
    f1 = np.fft.fftfreq(n1)[None, :]
    h = np.exp(-2 * np.pi**2 * s**2 * (f0**2 + f1**2))
    return np.fft.ifft2(np.fft.fft2(x) * h).real


def shift(x, d):
    n0, n1 = x.shape
    f0 = np.fft.fftfreq(n0)[:, None]
    f1 = np.fft.fftfreq(n1)[None, :]
    return np.fft.ifft2(np.fft.fft2(x) * np.exp(-2j * np.pi * (f0 * d[0] + f1 * d[1]))).real


def acf(r, dy, dx):
    a = r[16:-16, 16:-16]
    b = np.roll(np.roll(r, -dy, 0), -dx, 1)[16:-16, 16:-16]
    return float(np.mean(a * b) / np.mean(a * a))


def psd_ratio(r):
    p = np.abs(np.fft.fft2(r[16:-16, 16:-16])) ** 2
    n0, n1 = p.shape
    f = np.hypot(np.fft.fftfreq(n0)[:, None], np.fft.fftfreq(n1)[None, :])
    hi = p[(f > 0.35) & (f < 0.5)].mean()
    mid = p[(f > 0.08) & (f < 0.2)].mean()
    return float(hi / mid)


fr = pd.read_csv(S + "/card-1014/field-out/frames.csv", low_memory=False)
fr["stem"] = fr["file"].str.replace(".CR3", "", regex=False)
lab = pd.read_csv(S + "/card-1014/ladders/labels.csv")
lab["stem"] = lab["path"].str.extract(r"/([^/]+)\.CR3$")[0]
t = lab.merge(fr[["stem", "Quality"]], on="stem")
t = t[t.iso.isin([6400, 12800, 25600, 51200]) & (t.c_px_signed.abs() > 25)]
rows = []
for _, q in t.iterrows():
    p = os.path.join(Z, q.stem + ".npz")
    if not os.path.exists(p):
        continue
    z = np.load(p)
    g1 = z["g1"].astype(float) - float(z["black"])
    g2 = z["g2"].astype(float) - float(z["black"])
    r1 = g1 - gblur(g1, 6.0)
    r2 = g2 - gblur(g2, 6.0)
    r2s = shift(r2, z["delta"])
    s = r1 + r2s
    c12 = float(
        np.mean(r1[16:-16, 16:-16] * r2s[16:-16, 16:-16])
        / np.sqrt(np.mean(r1[16:-16, 16:-16] ** 2) * np.mean(r2s[16:-16, 16:-16] ** 2))
    )
    # raw (unshifted) neighbour correlation G1(i,j) vs G2(i,j): one sensor px diagonal apart
    c12raw = float(np.mean(r1 * r2) / np.sqrt(np.mean(r1**2) * np.mean(r2**2)))
    rows.append(
        dict(
            iso=q.iso,
            qual=q.Quality,
            c=abs(q.c_px_signed),
            m=float(g1.mean()),
            var1=float(r1[16:-16, 16:-16].var()),
            x1=acf(r1, 0, 1),
            y1=acf(r1, 1, 0),
            d1=acf(r1, 1, 1),
            x2=acf(r1, 0, 2),
            y2=acf(r1, 2, 0),
            sx1=acf(s, 0, 1),
            sx2=acf(s, 0, 2),
            sy1=acf(s, 1, 0),
            sy2=acf(s, 2, 0),
            psd=psd_ratio(r1),
            c12=c12,
            c12raw=c12raw,
        )
    )
d = pd.DataFrame(rows)
pd.set_option("display.width", 200)
print(
    d.groupby(["iso", "qual"])
    .agg(
        n=("c", "size"),
        m=("m", "median"),
        var1=("var1", "median"),
        x1=("x1", "median"),
        y1=("y1", "median"),
        d1=("d1", "median"),
        x2=("x2", "median"),
        y2=("y2", "median"),
        sx1=("sx1", "median"),
        sx2=("sx2", "median"),
        psd=("psd", "median"),
        c12=("c12", "median"),
        c12raw=("c12raw", "median"),
    )
    .round(4)
    .to_string()
)
d.to_csv(os.path.dirname(os.path.abspath(__file__)) + "/noise_acf.csv", index=False)
