#!/usr/bin/env python3
"""Where the crop decode time goes: TurboJPEG grey decode of the embedded JPEG for several regions.

usage: decode_bench.py MANIFEST.csv [--n N] [--rep K]

Per frame (minimum over K repeats): the current region (sharp.region: box + ring margin), the box
+ 32 px (what focus_abs reads and the C++ library decodes), the same-size region moved to the top of
the image (rows above a region are only entropy-decoded), the whole image at 1/8 scale (entropy
decode + DC only) and at full size (grey).
"""

import argparse, os, sys, time
import numpy as np, pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, ROOT)
from core import af_bird  # noqa: E402
from field import sharp, tjdec  # noqa: E402


def best(f, k):
    t = []
    for _ in range(k):
        t0 = time.perf_counter()
        f()
        t.append(time.perf_counter() - t0)
    return 1000 * min(t)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('manifest')
    ap.add_argument('--n', type=int, default=60)
    ap.add_argument('--rep', type=int, default=3)
    a = ap.parse_args()
    d = pd.read_csv(a.manifest)
    d = d[d.af_box.notna()]
    d = d.iloc[np.linspace(0, len(d) - 1, a.n).astype(int)]
    rows = []
    for p, ab in zip(d.path, d.af_box):
        _, jpg = af_bird.read_cr3(p)
        W, H, ss = tjdec.header(jpg)
        b = tuple(float(v) for v in ab.split(','))
        b = (max(0, b[0]), max(0, b[1]), min(W, b[2]), min(H, b[3]))
        R, bb = sharp.region(b, W, H)
        B32 = (
            int(max(0, bb[0] - 32)),
            int(max(0, bb[1] - 32)),
            int(min(W, np.ceil(bb[2] + 32))),
            int(min(H, np.ceil(bb[3] + 32))),
        )
        top = (R[0], 0, R[2], R[3] - R[1])
        r = dict(
            path=p,
            ss=ss,
            jpg_mb=len(jpg) / 1e6,
            R_y1=R[3],
            R_px=(R[2] - R[0]) * (R[3] - R[1]),
            B32_y1=B32[3],
            cur=best(lambda: tjdec.decode_gray(jpg, R), a.rep),
            box32=best(lambda: tjdec.decode_gray(jpg, B32), a.rep),
            top=best(lambda: tjdec.decode_gray(jpg, top), a.rep),
            full_s8=best(lambda: tjdec.decode_gray(jpg, None, 8), a.rep),
            full=best(lambda: tjdec.decode_gray(jpg), 1),
        )
        rows.append(r)
    df = pd.DataFrame(rows)
    print(
        f'{len(df)} frames; subsamp {df.ss.value_counts().to_dict()}; JPEG {df.jpg_mb.mean():.2f} MB; '
        f'region {df.R_px.mean() / 1e6:.3f} Mpx; region bottom row mean {df.R_y1.mean():.0f}, box+32 bottom {df.B32_y1.mean():.0f}'
    )
    for c in ('cur', 'box32', 'top', 'full_s8', 'full'):
        print(f'{c:8s} mean {df[c].mean():6.2f} ms  median {df[c].median():6.2f}')
    fit = np.polyfit(df.R_y1 / 5464, df.cur, 1)
    print(f'cur ~ {fit[1]:.2f} + {fit[0]:.2f} * (bottom row / image height) ms')


if __name__ == '__main__':
    main()
