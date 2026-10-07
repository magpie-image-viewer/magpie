# PROTOTYPE, not runtime code. eagle probe 2026-10-07 (minutes, a handful of bursts; not a ranking study).
#
# "Edge Gated Cross" (proposed name, research only): the v1-style band-energy ratio, but measured
#   (1) as a G1 x G2 cross product, so the independent noise of the two green planes cancels in expectation, and
#   (2) only on the pixels near detected edges (a dilated edge mask), so flat sky and smooth bokeh do not dilute it.
# This is the Gemini report's "edge-gated spectral cross-power R_edge" (report p18) made concrete, and the "texture mask
# for the spectral ratio" of our parked JPEG-guided plan, with the mask taken from the RAW instead of the JPEG.
#
# Observation model (half-res planes, DN above black): G1(x) = s(x) + n1(x), G2(x) = s(x + delta) + n2(x), with
# delta = the sub-pixel offset of the G2 samples (half a half-res px in row and column, sign from the CFA phase), n1, n2
# independent, zero mean, var a m + b.  Shift G2 by -delta with a Fourier phase ramp (exact for band-limited s; the
# shifted noise stays independent of n1).  For a band-pass filter B: E[B G1(x) * B G2s(x)] = (B s)(x)^2, noise-free.
#   S_band(mask) = sum over x in mask of B G1(x) * B G2s(x);   reading r = log10(S_B2 / S_REF)  (higher = sharper)
# Bands as v1 (field/rawfeat.py): REF 0.05-0.10, B2 0.15-0.25 cycles per half-res px (radial annuli in the FFT).
#
# Masks: 'zone' (every zone pixel, a v2-like reading), 'g1' (pieces detected on G1 by es.detect_pieces with piece mean
# z >= 5, dilated by 3 half px; detection noise is shared with the G1 factor, a small selection bias), 'rb' (detected on
# (R + B) / 2, independent of both green planes: no selection bias).  Z >= 5 is the a-contrario threshold calibrated
# on a homogeneous-noise null (2026-10-07 probe: 0.02-0.08 false pieces per zone).
#
# Labels: the user's own HUMAN grades (854 table), target a = sharp vs rest; reported as within-burst pair accuracy.
# Usage: python 2026-10-07-probe-edge-gated-cross.py <out.csv> [workers<=8]; env as probe-edge-models.py.
import csv
import os
import sys
from multiprocessing import Pool

import numpy as np

BURSTS = ('100EOSR5/1', '100EOSR5/6', '100EOSR5/2', '100EOSR5/19', '100EOSR5/77')
REF = (0.05, 0.10)  # cycles per half-res px
B2 = (0.15, 0.25)
Z_PIECE_ACONTRARIO = 5.0
DILATE = 3  # half-res px


def fourier_shift(P, dr, dc, pad=16):
    """P sampled at (i + dr, j + dc) by a Fourier phase ramp, reflect padding against wrap-around"""
    Q = np.pad(P, pad, mode='reflect')
    F = np.fft.fft2(Q)
    kr = np.fft.fftfreq(Q.shape[0])[:, None]
    kc = np.fft.fftfreq(Q.shape[1])[None, :]
    out = np.real(np.fft.ifft2(F * np.exp(2j * np.pi * (kr * dr + kc * dc))))
    return out[pad:-pad, pad:-pad]


def band(P, lo, hi):
    """band-pass image of P: radial annulus lo <= |f| < hi (cycles per px) in the FFT, mean removed"""
    F = np.fft.fft2(P - P.mean())
    fr = np.fft.fftfreq(P.shape[0])[:, None]
    fc = np.fft.fftfreq(P.shape[1])[None, :]
    rad = np.sqrt(fr * fr + fc * fc)
    return np.real(np.fft.ifft2(F * ((rad >= lo) & (rad < hi))))


def dilate(mask, r):
    out = mask.copy()
    for di in range(-r, r + 1):
        for dj in range(-r, r + 1):
            if di * di + dj * dj <= r * r:
                out |= np.roll(np.roll(mask, di, 0), dj, 1)
    return out


def piece_mask(D, a, bD, zone, shape):
    import es as ES

    pieces, _ = ES.detect_pieces(D, a, bD, zone)
    m = np.zeros(shape, bool)
    for p in pieces:
        if p['zmean'] >= Z_PIECE_ACONTRARIO:
            m[p['rows'], p['cols']] = True
    return dilate(m, DILATE), int(sum(p['zmean'] >= Z_PIECE_ACONTRARIO for p in pieces))


def job(j):
    import es as ES
    import rawdetail_v2 as R

    path, box, y, group, iso = j
    try:
        b = R.prepare(path, box)
        offs = R.plane_offsets(b['ph'], b['origin'])
        pl, _ = R.split(b['win'], offs, b['black'])
        a = float(b.get('a_frame') or np.nan)
        if not np.isfinite(a):
            from field import rawfeat as RF

            a = float(RF.noise_a(b['iso']))
        obv = list(b['obv'])
        zone = ES.window_zone(b)
        Rp, G1, G2, Bp = [np.asarray(p, float) for p in pl]
        H = min(G1.shape[0], G2.shape[0])
        W = min(G1.shape[1], G2.shape[1])
        G1, G2 = G1[:H, :W], G2[:H, :W]
        dr = (offs[1][0] - offs[2][0]) / 2.0  # G2 resampled at the G1 sensor positions, in half-res px
        dc = (offs[1][1] - offs[2][1]) / 2.0
        G2s = fourier_shift(G2, dr, dc)
        bands = {k: (band(G1, *f), band(G2s, *f)) for k, f in (('REF', REF), ('B2', B2))}
        ii, jj = np.mgrid[0:H, 0:W]
        zmask = (jj >= zone[0]) & (jj < zone[2]) & (ii >= zone[1]) & (ii < zone[3])
        mg1, ng1 = piece_mask(G1, a, obv[1], zone, (H, W))
        RB = 0.5 * (Rp[:H, :W] + Bp[:H, :W])
        mrb, nrb = piece_mask(RB, a / 2.0, (obv[0] + obv[3]) / 4.0, zone, (H, W))
        out = dict(path=path, group=group, y=y, iso=iso, n_g1=ng1, n_rb=nrb)
        for name, m in (('zone', zmask), ('g1', mg1 & zmask), ('rb', mrb & zmask)):
            S = {k: float((g1b * g2b)[m].sum()) for k, (g1b, g2b) in bands.items()}
            out[f'{name}_px'] = int(m.sum())
            out[f'{name}_r'] = np.log10(S['B2'] / S['REF']) if S['REF'] > 0 and S['B2'] > 0 else np.nan
            out[f'{name}_SB2'], out[f'{name}_SREF'] = S['B2'], S['REF']
        return out
    except Exception as e:  # noqa
        return dict(path=path, err=repr(e))


def main():
    import v3lib as L

    out = sys.argv[1]
    nw = min(int(sys.argv[2]) if len(sys.argv) > 2 else 8, 8)
    os.nice(10)
    D = L.load854()
    src = {r['path']: r for r in csv.DictReader(open(os.path.join(L.RN, 'merged854', 'merged_v2.csv')))}
    bursts = os.environ.get('BURSTS')
    bursts = tuple(bursts.split(',')) if bursts else BURSTS
    jobs = []
    for i, p in enumerate(D['path']):
        if D['group'][i] in bursts or bursts == ('ALL',):
            r = src[p]
            box = tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1'))
            jobs.append((p, box, int(D['y_a'][i]), D['group'][i], float(D['iso'][i])))
    print('jobs', len(jobs), flush=True)
    with Pool(nw) as pool:
        rows = list(pool.imap_unordered(job, jobs))
    keys = sorted({k for r in rows for k in r})
    with open(out, 'w', newline='') as f:
        wr = csv.DictWriter(f, keys)
        wr.writeheader()
        wr.writerows(rows)
    print('done', len(rows), 'errors', sum('err' in r for r in rows), flush=True)


if __name__ == '__main__':
    main()
