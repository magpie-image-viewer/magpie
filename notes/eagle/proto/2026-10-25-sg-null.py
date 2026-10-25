# PROTOTYPE, not runtime code (eagle 2026-10-25, signal gate)
"""Null distributions for the signal gate, and the mechanism of the RAW Edge Width floor pin, on synthetic mosaics.

Part A, null of the gate statistics under pure Poisson-Gaussian noise (no scene):
  z_f   the fine-band G1 x G2 detection SNR of field/emptytarget.py (the stored tdf is log10 max(z_f, 0.3)), derived null SD
        kappa sigma^2 sqrt(nb) / N (Tukey 0.25 window); expected N(0, 1)
  z_B2  the RAW Detail detection statistic of field/rawfeat.py (lum_z2_log10 = log10 max(z_B2, 0.3)), G x RB cross spectrum over
        0.15-0.25 cycles per sensor px with a Hann window; its stated SD ignores the window's bin correlation, so the expected
        null SD is about kappa_Hann = 1.944, not 1
Part B, RAW Edge Width on a smooth low-contrast scene (deep defocus: Gaussian blur of sd 12 sensor px of a random texture) with
  noise, and on pure noise: the reading (s, se, state) with the shipped pipeline, and with the core DETECTED on an independent
  noise realisation of the same scene (oracle split): if the pin at 0.40 px disappears with independent detection, its cause is
  the selection of noise by the mask (both planes' noise gradients pushed over the threshold, aligned), which makes the
  fine-scale cross energy positive.

Mosaic model: grey scene S (DN above black, sensor px), every photosite S + N(0, a S + b), black 512, RGGB phase, white 16383.
usage: .venv/bin/python notes/eagle/proto/2026-10-25-sg-null.py [n_null]"""

import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))

from field import emptytarget, rawedge, rawfeat  # noqa: E402

PH = np.array([[0, 1], [1, 2]])  # RGGB: R at (0, 0), G1 on the red row
BLACK = 512.0
WHITE = 16383.0


def blur(img, sd):
    """Gaussian blur of a 2-D image by FFT (periodic), sd in px"""
    H, W = img.shape
    fy = np.fft.fftfreq(H)[:, None]
    fx = np.fft.fftfreq(W)[None, :]
    return np.real(np.fft.ifft2(np.fft.fft2(img) * np.exp(-2 * (math.pi * sd) ** 2 * (fx**2 + fy**2))))


def mosaic(scene, a, b, rng):
    """uint16-like float mosaic: scene + Poisson-Gaussian noise + black"""
    var = a * np.maximum(scene, 0) + b
    return BLACK + scene + np.sqrt(var) * rng.standard_normal(scene.shape)


def null_part(n, side, a, b, m, rng):
    zf, zb = [], []
    for _ in range(n):
        win = mosaic(np.full((side, side), m), a, b, rng)
        td = emptytarget.measure(win, PH, (0, 0), [BLACK] * 4)
        sigma2 = a * td['m'] + b
        sd = td['kappa'] * sigma2 * math.sqrt(td['nb'][2]) / td['N']
        zf.append(td['S'][2] / sd)
        lum = rawfeat.lum_features(win, PH, [BLACK] * 4, [b] * 4, a, origin=(0, 0))
        zb.append(lum['z_B2'])
    return np.array(zf), np.array(zb)


def edge_read(win_detect, win_measure, a, b):
    """RAW Edge Width with the mask from win_detect and the energies from win_measure (identical windows: the shipped reading)"""
    pd, off = rawedge.planes_of(win_detect, PH, (0, 0), [BLACK] * 4)
    pm, _ = rawedge.planes_of(win_measure, PH, (0, 0), [BLACK] * 4)
    bd = {nm: b for nm in rawedge.NAMES}
    wmb = {nm: WHITE - BLACK for nm in rawedge.NAMES}
    excl = rawedge.sat_mask(pd, wmb, a, bd)
    mk = rawedge.edge_mask(pd, a, bd, off, excl)
    if mk['state'] == 'none':
        return dict(state='none')
    B = rawedge.band_sums(rawedge.cross_energy_maps(pm, off, mk['band'], None), mk['band'])
    if B.shape[0] < rawedge.MIN_BLOCKS:
        return dict(state='none')
    est = rawedge.estimate_from_blocks(B)
    if est is None:
        return dict(state='lowsnr', core=mk['n_core'])
    E = B.sum(0)
    return dict(
        state=mk['state'],
        core=mk['n_core'],
        n_op=mk['n_op'],
        s=round(2 ** est[0], 3),
        se=round(est[1], 3),
        L1=round(math.log(E[0] / E[1]), 3),
    )


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    rng = np.random.default_rng(7)
    print('Part A: null of the gate statistics (pure noise, m 1000 DN above black)')
    for side, a, b in ((256, 1.0, 9.0), (256, 8.0, 60.0), (512, 3.0, 25.0)):
        zf, zb = null_part(n if side == 256 else n // 4, side, a, b, 1000.0, rng)
        print(
            f'  side {side} a {a} b {b}: z_f mean {zf.mean():+.3f} sd {zf.std(ddof=1):.3f} P(z_f >= 3) {np.mean(zf >= 3):.4f} max {zf.max():.2f} | '
            f'z_B2 mean {zb.mean():+.3f} sd {zb.std(ddof=1):.3f} P(z_B2 >= 3) {np.mean(zb >= 3):.3f} P(z_B2/1.944 >= 3) {np.mean(zb / 1.944 >= 3):.4f}'
        )

    print(
        'Part B: RAW Edge Width on deep-defocus scenes (blur sd 12 sensor px), 512 px windows, ISO-800-like noise a 1.5 b 12'
    )
    a, b, m = 1.5, 12.0, 1500.0
    for contrast in (0.0, 0.02, 0.05, 0.10):
        res_same, res_split, zfs = [], [], []
        for k in range(6):
            tex = blur(rng.standard_normal((512, 512)), 12.0)
            tex /= tex.std()
            scene = m * (1 + contrast * tex)
            w1 = mosaic(scene, a, b, rng)
            w2 = mosaic(scene, a, b, rng)  # an independent noise realisation of the same scene (oracle split)
            res_same.append(edge_read(w1, w1, a, b))
            res_split.append(edge_read(w2, w1, a, b))
            td = emptytarget.measure(w1, PH, (0, 0), [BLACK] * 4)
            sd = td['kappa'] * (a * td['m'] + b) * math.sqrt(td['nb'][2]) / td['N']
            zfs.append(round(td['S'][2] / sd, 2))
        print(f'  contrast {contrast:.2f} (rms modulation of the blurred texture) fine-band z_f {zfs}')
        print('    shipped (detect = measure):', [(r['state'], r.get('s'), r.get('se')) for r in res_same])
        print('    independent detection     :', [(r['state'], r.get('s'), r.get('se')) for r in res_split])


if __name__ == '__main__':
    main()
