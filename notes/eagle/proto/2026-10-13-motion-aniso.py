# PROTOTYPE, not runtime code.
# Directional G1 x G2 cross power on the Pair Rating crop of one burst: does a frame lose detail in one direction only
# (motion blur) or in all directions (defocus)?
#
# Observation model: G1 and G2 green planes (half px), noise independent, so the real part of F1 conj(F2 shifted) carries
# scene power x |H|^2 only. Motion blur of length L along angle phi multiplies the scene power by sinc^2(pi L f.u_phi):
# frequencies parallel to the motion fall, those perpendicular stay. A disc defocus falls in every direction.
# Reading per frame k: sector power S_k(theta) in the band 0.03-0.15 cycles per sensor px (8 sectors over 180 deg),
# divided by the burst's base frame: r_k(theta) = S_k / S_base. Anisotropy A_k = max log2 r - min log2 r (stops);
# the direction of the smallest r is the motion direction (frequency direction = motion direction).
# Caveat: pose and scene change between frames also change the sector powers; compare A of the sharp frames (the
# baseline spread) with A of the suspects.
# Inputs: picks-2.csv (crop and registration of each frame), RAW files read only. Units: sensor px, cycles per sensor px.
import csv
import math
import os
import sys

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, REPO)
from field import rawcrop  # noqa: E402

PICKS, KEY, FOLDER, BASE = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
N = 384  # window side, sensor px (192 half px per plane)


def planes(path, cx, cy):
    """G1, G2 of an even-aligned window centred on the sensor point (cx, cy); checks the CFA phase from the file"""
    inf = rawcrop.info(path, measure=False)
    ph = inf['ph']
    assert ph[0, 1] == 1 and ph[1, 0] == 1, ph  # G at (even y, odd x) and (odd y, even x)
    x0, y0 = int(cx - N / 2) & ~1, int(cy - N / 2) & ~1
    w = rawcrop.sensor(path, x0, y0, x0 + N, y0 + N).astype(float) - inf['black'][1]
    return w[0::2, 1::2], w[1::2, 0::2]


def cross2d(G1, G2, off2):
    n = G1.shape[0]
    h = np.hanning(n)
    w = h[:, None] * h[None, :]
    F1 = np.fft.fft2((G1 - G1.mean()) * w)
    F2 = np.fft.fft2((G2 - G2.mean()) * w)
    fy = np.fft.fftfreq(n)[:, None]
    fx = np.fft.fftfreq(n)[None, :]
    F2 = F2 * np.exp(2j * math.pi * (fy * off2[0] + fx * off2[1]))
    return np.real(F1 * np.conj(F2)), fy / 2.0, fx / 2.0  # frequencies in cycles per sensor px


def sectors(C, fy, fx, lo=0.03, hi=0.15, ns=8):
    r = np.hypot(fy, fx)
    ang = np.degrees(np.arctan2(fy, fx)) % 180.0
    out = []
    for k in range(ns):
        m = (r >= lo) & (r < hi) & (ang >= k * 180 / ns) & (ang < (k + 1) * 180 / ns)
        out.append(C[m].mean())
    return np.array(out)


def main():
    rows = [r for r in csv.DictReader(open(PICKS)) if r['burst'] == KEY and r['pipeline'] == 'pr5-png' and r['crop']]
    x0, y0, cs = (int(v) for v in rows[0]['crop'].split(','))
    reg = {}
    for r in rows:
        ra, rb = r['reg'].split('/')
        for nm, s in ((r['a'], ra), (r['b'], rb)):
            if not nm.startswith('anchor'):
                reg[nm] = tuple(int(v) for v in s.split(','))
    S = {}
    for nm in sorted(reg):
        p = os.path.join(FOLDER, nm)
        dy, dx = reg[nm]
        cx, cy = x0 + cs / 2 + 2 * dx, y0 + cs / 2 + 2 * dy  # crop: sensor px; reg: half px
        G1, G2 = planes(p, cx, cy)
        # off2 sign: checked on the data (the right sign gives the larger positive high-band cross power)
        good, fy, fx = cross2d(G1, G2, (-0.5, 0.5))
        bad, _, _ = cross2d(G1, G2, (0.5, -0.5))
        C = good
        hb = np.hypot(fy, fx) > 0.15
        S[nm] = sectors(C, fy, fx, float(os.environ.get('LO', 0.03)), float(os.environ.get('HI', 0.15)))
        print(
            f'{nm}: shift check (high band, right/wrong sign) {good[hb].mean():.3g} / {bad[hb].mean():.3g};'
            f' band power {S[nm].mean():.3g}'
        )
    base = S[BASE]
    print('sectors (deg, frequency direction):', ' '.join(f'{k * 22.5:.0f}' for k in range(8)))
    for nm, s in S.items():
        lr = np.log2(np.maximum(s, 1e-9) / np.maximum(base, 1e-9))
        print(
            f'{nm}: log2 r '
            + ' '.join(f'{v:+.2f}' for v in lr)
            + f'   mean {lr.mean():+.2f} aniso {lr.max() - lr.min():.2f} min at {np.argmin(lr) * 22.5:.0f} deg'
        )


if __name__ == '__main__':
    main()
