# PROTOTYPE, not runtime code.
"""Aperture A/B, part 3: the code-histogram comb of lossless ISO 51200 dark frames vs f-number.

A digital gain G applied to integer codes, y = round(G x), skips one output code every G / (G - 1) codes (G > 1), so
the histogram of y carries a comb at frequency (G - 1) / G cycles per code (and its aliases). The comb's frequency
therefore reads the digital part of the gain; an analog gain leaves no comb. C-RAW frames smear the comb (wavelet
quantisation), so only the lossless frames (ISO 51200, R52_7173 on) are used.

Per frame: histogram of the G1 and G2 image codes over mean +- 2.5 sd, residual e(k) = h(k) / smooth15(h)(k) - 1,
power spectrum |FFT(e)|^2 on a zero-padded grid, and the frequency of the strongest peak above 0.02 cycles per code.
Usage: python 2026-10-15-aperture-ab-comb.py <cr3 folder> <scratch dir>
"""

import os, sys

import numpy as np
import pandas as pd

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
sys.path.insert(0, REPO)


def comb_spectrum(codes, nfft=1 << 14):
    c = codes.astype(np.int64).ravel()
    mu, sd = c.mean(), c.std()
    lo, hi = int(mu - 2.5 * sd), int(mu + 2.5 * sd)
    h = np.bincount(c[(c >= lo) & (c < hi)] - lo, minlength=hi - lo).astype(float)
    s = np.convolve(h, np.ones(15) / 15, mode='same')
    e = (h / s - 1)[8:-8]
    e = (e - e.mean()) * np.hanning(len(e))
    P = np.abs(np.fft.rfft(e, nfft)) ** 2
    f = np.fft.rfftfreq(nfft)
    return f, P / len(e)


def main():
    from field import rawcrop, rawfeat

    folder, sd = sys.argv[1], sys.argv[2]
    d = pd.read_csv(os.path.join(sd, 'merged.csv'))
    sel = d[(d.ISO == 51200) & (d.Quality == 4)].sort_values('num')
    rows, spec = [], {}
    for _, r in sel.iterrows():
        p = os.path.join(folder, r.file)
        inf = rawcrop.info(p)
        cl, ct, cw, ch = inf['crop']
        m = rawcrop.sensor(p, cl & ~1, ct & ~1, (cl + cw) & ~1, (ct + ch) & ~1)
        offs = rawfeat.plane_offsets(inf['ph'], (cl & ~1, ct & ~1))
        g = np.concatenate([m[offs[1][0] :: 2, offs[1][1] :: 2].ravel(), m[offs[2][0] :: 2, offs[2][1] :: 2].ravel()])
        f, P = comb_spectrum(g)
        band = f > 0.02
        k = np.argmax(np.where(band, P, 0))
        rows.append(dict(num=r.num, f=r.FNumber, peak_freq=f[k], peak_pow=P[k], med_pow=np.median(P[band])))
        spec.setdefault(r.FNumber, []).append(P)
    out = pd.DataFrame(rows)
    out.to_csv(os.path.join(sd, 'comb51200.csv'), index=False)
    print(
        out.groupby('f')
        .agg(
            n=('num', 'size'),
            peak_freq=('peak_freq', 'median'),
            pf_min=('peak_freq', 'min'),
            pf_max=('peak_freq', 'max'),
            snr=('peak_pow', 'median'),
        )
        .to_string()
    )
    # averaged spectrum per f-number: top three peaks
    for fn, Ps in sorted(spec.items()):
        P = np.mean(Ps, 0)
        band = f > 0.02
        Pb = np.where(band, P, 0)
        idx = []
        for _ in range(3):
            k = int(np.argmax(Pb))
            idx.append(k)
            Pb[max(0, k - 20) : k + 20] = 0
        print(
            f'f/{fn:g}: peaks '
            + ', '.join(f'{f[k]:.4f} c/code (period {1 / f[k]:.2f}) x{P[k] / np.median(P[band]):.0f}' for k in idx)
        )


if __name__ == '__main__':
    main()
