# PROTOTYPE, not runtime code. eagle probe 2026-10-07 (minutes, not a ranking study).
#
# Two questions on a few mixed bursts of the 854 set (the user's own HUMAN grades, target a = sharp vs rest):
#
#  C. Detection: how many edge pieces does the Edge Spread detector (es.detect_pieces, matched oriented filters, z = response
#     / its noise sd) find on the real G1 plane, against the same detector on a synthetic null plane that has the frame's
#     own noise model (Gaussian, var = a * m + b with m the smoothed G1 signal) and no structure? The null count per zone is
#     the false-alarm count; a threshold on the piece mean z that keeps the null count below 0.1 per zone is an a-contrario
#     ("number of false alarms") threshold calibrated by simulation instead of by a binomial orientation count.
#
#  B. Measurement: on the pieces detected on G1, fit the other green plane G2 (independent noise) with
#     (set DET_ONLY=1 to run part C only)
#     M0  the Edge Spread model: base + amplitude * erf (or Gaussian line), band +-12 sensor px across the edge;
#     M1  the Gemini report's VARPRO model: base + slope * u + amplitude * erf (or line), same band;
#     M2  the same slope model on the edge core only, band +-5 sensor px.
#     Per piece (12 x 12 half px tiles, the report's L 8-16): sigma (sensor px), sd(log2 sigma), reduced chi2, t (|amp| /
#     se). Per frame: three pools over pieces with t >= 6 on the fit plane. Within-burst pair accuracy against the grades.
#
# Units: sigma and bands in SENSOR px; planes in half-res px; DN black subtracted. Raws are opened read only.
# Usage: python 2026-10-07-probe-edge-models.py <out.csv> [workers<=8]; env as the es spike (see probe-modal-pool.py).
import csv
import os
import sys
import time
from multiprocessing import Pool

import numpy as np

BURSTS = ('100EOSR5/1', '100EOSR5/6', '100EOSR5/2', '100EOSR5/19', '100EOSR5/77')
U0_COARSE = np.arange(-3.0, 3.0001, 0.25)
U0_FINE = np.arange(-0.2, 0.2001, 0.05)


def fit_grid(d, y, w, model, U, S, slope):
    """weighted least squares at every grid point (U[k], S[k]); linear parameters solved in closed form (variable
    projection). Columns: shape, 1 (and d when slope). Returns chi2, amplitude, se(amplitude), each shaped like U."""
    import es as ES

    t = (d[None, :] - U.reshape(-1, 1)) / S.reshape(-1, 1)
    sh = ES.Phi(t) if model == 'edge' else np.exp(-0.5 * t * t)
    yc = y - (w * y).sum() / w.sum()  # the base absorbs the shift; better conditioning
    cols = [sh, np.ones_like(sh)] + ([np.broadcast_to(d, sh.shape)] if slope else [])
    p = len(cols)
    M = np.empty((sh.shape[0], p, p))
    b = np.empty((sh.shape[0], p))
    for i in range(p):
        b[:, i] = (cols[i] * (w * yc)).sum(1)
        for j in range(i, p):
            M[:, i, j] = M[:, j, i] = (cols[i] * cols[j] * w).sum(1)
    M += 1e-9 * np.eye(p) * M[:, :1, :1].clip(1e-12)
    beta = np.linalg.solve(M, b[..., None])[..., 0]
    chi2 = (w * yc * yc).sum() - (beta * b).sum(1)
    e0 = np.zeros((sh.shape[0], p, 1))
    e0[:, 0, 0] = 1.0
    var_amp = np.linalg.solve(M, e0)[:, 0, 0]
    se = np.sqrt(np.maximum(var_amp, 1e-300))
    return chi2.reshape(U.shape), beta[:, 0].reshape(U.shape), se.reshape(U.shape)


def profile(d, y, w, model, slope):
    """profile chi2 over SIG_GRID (min over u0) and the amplitude t at each sigma"""
    import es as ES

    Uc, Sc = np.meshgrid(U0_COARSE, ES.SIG_GRID, indexing='ij')
    c2 = fit_grid(d, y, w, model, Uc, Sc, slope)[0]
    ub = U0_COARSE[np.argmin(c2, 0)]
    Uf = ub[None, :] + U0_FINE[:, None]
    Sf = np.broadcast_to(ES.SIG_GRID[None, :], Uf.shape)
    c2f, amp, se = fit_grid(d, y, w, model, Uf, Sf, slope)
    k = np.argmin(c2f, 0)
    cols = np.arange(len(ES.SIG_GRID))
    return c2f[k, cols], np.abs(amp[k, cols] / se[k, cols])


def fit_piece(p, F, offD, offF, a, bF, mD, band, slope):
    import es as ES

    yF, xF = ES.plane_coords(offF, F.shape)
    ny, nx = p['normal']
    py = 2.0 * p['rows'] + offD[0]
    px = 2.0 * p['cols'] + offD[1]
    cy, cx = py.mean(), px.mean()
    half = np.abs((py - cy) * (-nx) + (px - cx) * ny).max() + 2.0
    dd = (yF - cy) * ny + (xF - cx) * nx
    ss = (yF - cy) * (-nx) + (xF - cx) * ny
    sel = (np.abs(dd) <= band) & (np.abs(ss) <= half)
    if sel.sum() < 20:
        return None
    w = 1.0 / (a * np.maximum(mD[sel], 0.0) + bF)
    best = None
    for model in ('edge', 'line'):
        prof, tt = profile(dd[sel], F[sel], w, model, slope)
        if best is None or prof.min() < best[1].min():
            best = (model, prof, tt)
    model, prof, tt = best
    sigma, sd = ES.sigma_from_profile(prof)
    k = int(np.argmin(prof))
    npar = (3 if slope else 2) + 2
    chi2r = prof[k] / max(int(sel.sum()) - npar, 1)
    return dict(model=model, sigma=float(sigma), sd=float(sd), chi2r=float(chi2r), t=float(tt[k]), n=int(sel.sum()))


def job(j):
    import es as ES
    import rawdetail_v2 as R

    path, box, y, group, iso = j
    if os.environ.get('PIECE'):  # piece tile size override (half-res px), e.g. 6 for shorter, straighter pieces
        ES.PIECE = int(os.environ['PIECE'])
    try:
        t0 = time.perf_counter()
        b = R.prepare(path, box)
        offs = R.plane_offsets(b['ph'], b['origin'])
        pl, _ = R.split(b['win'], offs, b['black'])
        a = float(b.get('a_frame') or np.nan)
        if not np.isfinite(a):
            from field import rawfeat as RF

            a = float(RF.noise_a(b['iso']))
        obv = list(b['obv'])
        zone = ES.window_zone(b)
        G1, G2 = pl[1].astype(float), pl[2].astype(float)
        # C. detection on the real plane and on a null plane with the frame's own noise model
        pieces, mD = ES.detect_pieces(G1, a, obv[1], zone)
        rng = np.random.default_rng(abs(hash(path)) % (2**32))
        # null: NO structure (flat mean), but the frame's own noise variance map a * m + b (m = smoothed G1)
        # NULL_FLAT=1: homogeneous variance at the median level (isolates the detector's own false-alarm rate)
        vmap = np.median(mD) if os.environ.get('NULL_FLAT') else np.maximum(mD, 0.0)
        null = np.median(mD) + rng.standard_normal(G1.shape) * np.sqrt(a * vmap + obv[1])
        npieces_null, _ = ES.detect_pieces(null, a, obv[1], zone)
        zA = [p['zmean'] for p in pieces]
        zN = [p['zmean'] for p in npieces_null]
        zone_area = (zone[2] - zone[0]) * (zone[3] - zone[1])
        # B. three fit models on G2 for every G1 piece
        out = []
        for i, p in enumerate([] if os.environ.get('DET_ONLY') else pieces):
            r = {'path': path, 'group': group, 'y': y, 'iso': iso, 'a': a, 'piece': i, 'zmean': p['zmean']}
            for tag, band, slope in (('m0', 12.0, False), ('m1', 12.0, True), ('m2', 5.0, True)):
                f = fit_piece(p, G2, offs[1], offs[2], a, obv[2], mD, band, slope)
                if f is None:
                    continue
                for k, v in f.items():
                    r[f'{tag}_{k}'] = v
            out.append(r)
        zr = dict(path=path, group=group, y=y, iso=iso, a=a, area=zone_area, n_pieces=len(zA), n_null=len(zN),
                  zA=';'.join(f'{v:.2f}' for v in zA), zN=';'.join(f'{v:.2f}' for v in zN),
                  ms=1e3 * (time.perf_counter() - t0))  # fmt: skip
        return zr, out
    except Exception as e:  # noqa
        return path, repr(e)


def main():
    import v3lib as L

    out = sys.argv[1]
    nw = min(int(sys.argv[2]) if len(sys.argv) > 2 else 8, 8)
    os.nice(10)
    D = L.load854()
    src = {r['path']: r for r in csv.DictReader(open(os.path.join(L.RN, 'merged854', 'merged_v2.csv')))}
    jobs = []
    for i, p in enumerate(D['path']):
        if D['group'][i] in BURSTS:
            r = src[p]
            box = tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1'))
            jobs.append((p, box, int(D['y_a'][i]), D['group'][i], float(D['iso'][i])))
    print('jobs', len(jobs), flush=True)
    zrows, prows = [], []
    with Pool(nw) as pool:
        for zr, pr in pool.imap_unordered(job, jobs):
            if isinstance(pr, str):
                print('ERR', zr, pr, flush=True)
                continue
            zrows.append(zr)
            prows.extend(pr)
    for rows, suffix in ((zrows, '_zones.csv'), (prows, '_pieces.csv')):
        keys = sorted({k for r in rows for k in r})
        with open(out + suffix, 'w', newline='') as f:
            wr = csv.DictWriter(f, keys)
            wr.writeheader()
            wr.writerows(rows)
    print('done', len(zrows), 'zones', len(prows), 'pieces', flush=True)


if __name__ == '__main__':
    main()
