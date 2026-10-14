# PROTOTYPE, not runtime code.
"""Aperture ring vs aperture tags (session 3 lit set, lossless, ISO 6400): per-frame code-histogram comb fundamental
(reads the digital f-number gain g directly, see 2026-10-15-aperture-ab-comb.py) against every aperture-like tag.

Usage: python 2026-10-15-aperture-ring.py <cr3 folder> <scratch dir>
Reads <scratch>/aperture-tags-3.csv (exiftool -G1 -n -csv) and <scratch>/aperture-ab3/dark.csv; writes
<scratch>/aperture-ring-comb.csv.
"""

import os, sys

import numpy as np
import pandas as pd

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
sys.path.insert(0, REPO)


def comb_peak(codes, fmin=0.02, nfft=1 << 15):
    c = codes.astype(np.int64).ravel()
    lo, hi = np.percentile(c, [1, 99]).astype(int)
    h = np.bincount(c[(c >= lo) & (c < hi)] - lo, minlength=hi - lo).astype(float)
    s = np.convolve(h, np.ones(15) / 15, mode='same')
    ok = s > 50
    e = np.where(ok, h / np.where(ok, s, 1) - 1, 0)[8:-8]
    e = (e - e.mean()) * np.hanning(len(e))
    P = np.abs(np.fft.rfft(e, nfft)) ** 2
    f = np.fft.rfftfreq(nfft)
    band = f > fmin
    k = int(np.argmax(np.where(band, P, 0)))
    # refine by parabolic interpolation
    if 0 < k < len(P) - 1:
        y0, y1, y2 = np.log(P[k - 1 : k + 2] + 1e-30)
        k = k + 0.5 * (y0 - y2) / (y0 - 2 * y1 + y2)
    return float(k / nfft), float(P[int(round(k))] / np.median(P[band]))


def main():
    from field import rawcrop, rawfeat

    folder, sd = sys.argv[1], sys.argv[2]
    t = pd.read_csv(os.path.join(sd, 'aperture-tags-3.csv')).rename(columns={'System:FileName': 'file'})
    rows = []
    for _, r in t.iterrows():
        p = os.path.join(folder, r.file)
        inf = rawcrop.info(p)
        cl, ct, cw, ch = inf['crop']
        m = rawcrop.sensor(p, cl & ~1, ct & ~1, (cl + cw) & ~1, (ct + ch) & ~1)
        o = rawfeat.plane_offsets(inf['ph'], (cl & ~1, ct & ~1))
        g = np.concatenate([m[o[1][0] :: 2, o[1][1] :: 2].ravel(), m[o[2][0] :: 2, o[2][1] :: 2].ravel()])
        pk, snr = comb_peak(g)
        ar = [float(v) for v in str(r['CanonCustom:ApertureRange']).split()]
        rows.append(
            dict(
                file=r.file,
                iso=r['ExifIFD:ISO'],
                t=r['ExifIFD:ExposureTime'],
                exif_f=r['ExifIFD:FNumber'],
                av_exif_apv=2 * np.log2(r['ExifIFD:ApertureValue']),
                av_canon_f=2 * np.log2(r['Canon:FNumber']),
                av_target=2 * np.log2(r['Canon:TargetAperture']),
                ring=ar[2],
                av_ring=2 * np.log2(ar[2]),
                peak=pk,
                snr=snr,
            )
        )
    d = pd.DataFrame(rows)
    d.to_csv(os.path.join(sd, 'aperture-ring-comb.csv'), index=False)
    pd.set_option('display.width', 220)
    print(d.round(4).to_string(index=False))


if __name__ == '__main__':
    main()
