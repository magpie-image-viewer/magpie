# PROTOTYPE, not runtime code. eagle 2026-10-14, Gemini round-2 check. Paths are placeholders: set them for your machine.
# Registration on static ladder scene 2 (D5): raw NCC vs NCC on Gauss(sigma 2 plane px) planes.
# Reference: the frame with the smallest |c| of each stack. Template: central 160 x 160 plane px of G1 (black removed).
# Search +-64 plane px. True shift about 0 (tripod); report |shift| (max of |dy|, |dx|), peak NCC.
# Kill rule for Gemini's claim "raw NCC collapses at 51200": refuted if raw success (|shift| <= 2) >= 95 % at 51200.
import numpy as np, pandas as pd, glob, os

D = '<workspace>/scratch/gemini-data/D5_green_planes_scene2'
fr = pd.read_csv(D + '/frames.csv')


def gb(x, s):
    if s <= 0:
        return x
    f0 = np.fft.fftfreq(x.shape[0])[:, None]
    f1 = np.fft.fftfreq(x.shape[1])[None, :]
    return np.fft.ifft2(np.fft.fft2(x) * np.exp(-2 * np.pi**2 * s**2 * (f0**2 + f1**2))).real


def ncc(T, S, R=64):
    t = (T - T.mean()) / T.std()
    n = T.shape[0]
    c0 = (S.shape[0] - n) // 2
    best = (-2, 0, 0)
    out = np.empty((2 * R + 1, 2 * R + 1))
    for dy in range(-R, R + 1):
        for dx in range(-R, R + 1):
            w = S[c0 + dy : c0 + dy + n, c0 + dx : c0 + dx + n]
            out[dy + R, dx + R] = np.mean(t * (w - w.mean())) / (w.std() + 1e-9)
    k = np.unravel_index(np.argmax(out), out.shape)
    return k[0] - R, k[1] - R, out.max()


def ncc_fft(T, S, R=64):
    # same as ncc but fast: local mean/std by cumulative sums, correlation by FFT
    n = T.shape[0]
    c0 = (S.shape[0] - n) // 2
    S = S[c0 - R : c0 + R + n, c0 - R : c0 + R + n]
    t = (T - T.mean()) / T.std()
    F = np.fft.rfft2(S)
    G = np.fft.rfft2(t[::-1, ::-1], s=S.shape)
    corr = np.fft.irfft2(F * G, s=S.shape)[n - 1 : n - 1 + 2 * R + 1, n - 1 : n - 1 + 2 * R + 1]
    cs = np.pad(np.cumsum(np.cumsum(S, 0), 1), ((1, 0), (1, 0)))
    cq = np.pad(np.cumsum(np.cumsum(S**2, 0), 1), ((1, 0), (1, 0)))

    def box(c):
        return (
            c[n : n + 2 * R + 1, n : n + 2 * R + 1]
            - c[: 2 * R + 1, n : n + 2 * R + 1]
            - c[n : n + 2 * R + 1, : 2 * R + 1]
            + c[: 2 * R + 1, : 2 * R + 1]
        )

    s1, s2 = box(cs), box(cq)
    sd = np.sqrt(np.maximum(s2 / n**2 - (s1 / n**2) ** 2, 1e-9))
    out = corr / n**2 / sd
    k = np.unravel_index(np.argmax(out), out.shape)
    return k[0] - R, k[1] - R, out.max()


rows = []
for sid, g in fr.groupby('stack'):
    ref = g.loc[g.c_px_signed.abs().idxmin()]
    zr = np.load('%s/%s.npz' % (D, ref.stem))
    Rg = zr['g1'].astype(float) - float(zr['black'])
    for _, q in g.iterrows():
        if q.stem == ref.stem:
            continue
        z = np.load('%s/%s.npz' % (D, q.stem))
        G = z['g1'].astype(float) - float(z['black'])
        for s in (0.0, 1.0, 2.0):
            Rs, Gs = gb(Rg, s), gb(G, s)
            T = Rs[128:288, 128:288]
            dy, dx, p = ncc_fft(T, Gs)
            rows.append(
                dict(
                    stack=sid, iso=q.iso, q=q.Quality, c=abs(q.c_px_signed), sigma=s, err=max(abs(dy), abs(dx)), peak=p
                )
            )
d = pd.DataFrame(rows)
d['ok'] = d.err <= 2
d['near'] = d.c <= 25
print(
    d.groupby(['iso', 'q', 'sigma'])
    .agg(n=('ok', 'size'), ok=('ok', 'mean'), err_mean=('err', 'mean'), peak=('peak', 'median'))
    .round(3)
    .to_string()
)
print(
    d[d.near]
    .groupby(['iso', 'q', 'sigma'])
    .agg(n=('ok', 'size'), ok=('ok', 'mean'), err_mean=('err', 'mean'), peak=('peak', 'median'))
    .round(3)
    .to_string()
)
