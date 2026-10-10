# THROWAWAY research code (zone-reach spike, 2026-10-11). Not runtime code.
"""T0: calibrate Q_STOP, the information at which Zone Reach stops growing, on synthetic straight steps.

A straight Gaussian-blurred step (blur s sensor px) on the G1 / G2 planes with Poisson-Gaussian noise (a, b of the R5 Mark II
at ISO 6400 as the prototype: a = 2.633 * ISO / 1000, b = 1970 DN^2), contrast C / sigma_n in 2..8, edge length 64..256 half px
(the zone is a strip of that length along the edge). On each: the confirmed core of the zone (zr_core.edge_in), its information
Q (sum of the coarse z1 * z2), and the RAW Edge Width reading of the band (se of log2 s). The curve is the median se by Q bin;
Q_STOP is the Q at which the median se crosses 0.30 (log-log line through the binned medians). Usage: t0_qstop.py [reps]"""

import math
import os
import sys

import numpy as np

import zr_core as Z

OUT = os.environ['ZR_OUT']
A, B = 2.633 * 6.4, 1970.0  # ISO 6400
M_DARK = 300.0
N = 360  # half px, square window
THETA = math.radians(23.0)  # edge direction from the row axis (not aligned with the grid)


def planes_step(c_over_sn, s_sensor, rng):
    """(planes, noise dict) of a step of contrast C = c_over_sn * sigma_n(at the bright side midpoint)"""
    C = 0.0
    for _ in range(20):  # sigma_n depends on the mean level: iterate
        sn = math.sqrt(A * (M_DARK + C / 2) + B)
        C = c_over_sn * sn
    sh = s_sensor / 2.0  # half px
    n = np.array([math.sin(THETA), -math.cos(THETA)])  # normal (row, col)
    out = {}
    for nm in ('R', 'G1', 'G2', 'B'):
        oy, ox = Z.RE.OFFSET[nm]
        yy, xx = np.mgrid[0:N, 0:N]
        d = n[0] * (yy + oy - N / 2) + n[1] * (xx + ox - N / 2)
        clean = M_DARK + C * 0.5 * (1.0 + np.vectorize(math.erf)(d / (sh * math.sqrt(2))))
        e = rng.poisson(np.maximum(clean, 0) / A)
        out[nm] = e * A + rng.normal(0, math.sqrt(B), clean.shape)
    return out


def one(c, L, s, rng):
    planes = planes_step(c, s, rng)
    bd = {nm: B for nm in Z.RE.NAMES}
    X = 2.0 * np.arange(N)
    P = Z.prep_planes(planes, Z.RE.OFFSET, A, bd, np.zeros((N, N), bool), X, X.copy())
    yy, xx = np.mgrid[0:N, 0:N]
    t = (yy - N / 2) * (-math.cos(THETA)) + (xx - N / 2) * (-math.sin(THETA))  # along the edge
    d = (yy - N / 2) * math.sin(THETA) + (xx - N / 2) * (-math.cos(THETA))  # normal
    zone = (abs(t) <= L / 2) & (abs(d) <= 60)
    mk = Z.edge_in(P, zone)
    rd = Z.read_band(P, mk['band']) if mk['state'] == 'edge' else None
    return mk, rd


if __name__ == '__main__':
    reps = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    rng = np.random.default_rng(20261011)
    rows = []
    for c in (2, 3, 4, 5, 6, 8):
        for L in (64, 96, 128, 192, 256):
            for s in (1.0, 1.6, 2.5):
                for _ in range(reps):
                    mk, rd = one(c, L, s, rng)
                    rows.append(
                        (
                            c,
                            L,
                            s,
                            mk['state'],
                            mk['n_core'],
                            mk['q'],
                            np.nan if rd is None else rd['se'],
                            np.nan if rd is None else rd['y'],
                            mk['n_op'],
                        )
                    )
    R = np.array([(r[0], r[1], r[2], r[4], r[5], r[6], r[7]) for r in rows], float)
    st = np.array([r[3] for r in rows])
    ok = np.isfinite(R[:, 5]) & (R[:, 4] > 0)
    q, se = R[ok, 4], R[ok, 5]
    lines = ['T0 synthetic steps: %d runs (%d conditions x %d reps), state edge with a reading %d, state none %d, texture %d, no reading %d' % (
        len(rows), len(rows) // reps, reps, ok.sum(), (st == 'none').sum(), (st == 'texture').sum(), (~ok).sum())]  # fmt: skip
    edges = np.exp(np.linspace(math.log(max(q.min(), 1.0)), math.log(q.max()), 11))
    lines.append('curve: median se of log2 s by Q bin (Q = sum of coarse z1 z2 over the core)')
    mids, meds = [], []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (q >= lo) & (q < hi + (1e-9 if hi == edges[-1] else 0))
        if m.sum() >= 3:
            mids.append(math.sqrt(lo * hi))
            meds.append(float(np.median(se[m])))
            lines.append(
                '  Q %8.0f .. %8.0f   n %3d   median se %.3f   q10-q90 %.3f - %.3f'
                % (lo, hi, m.sum(), meds[-1], *np.quantile(se[m], [0.1, 0.9]))
            )
    beta, alpha = np.polyfit(np.log(q), np.log(se), 1)
    q_fit = math.exp((math.log(0.30) - alpha) / beta)
    lines.append('log-log fit over all runs: log se = %.3f + %.3f log Q;  Q at se 0.30: %.0f' % (alpha, beta, q_fit))
    mm, md = np.array(mids), np.array(meds)
    q_bin = float('nan')
    for i in range(len(md) - 1):
        if md[i] >= 0.30 >= md[i + 1]:
            f = (math.log(0.30) - math.log(md[i])) / (math.log(md[i + 1]) - math.log(md[i]))
            q_bin = math.exp(math.log(mm[i]) + f * (math.log(mm[i + 1]) - math.log(mm[i])))
    lines.append('binned-median crossing of 0.30: Q %.0f' % q_bin)
    # median se of the runs with Q near each candidate, by blur and by length
    for nm, col, vals in (('blur s (sensor px)', 2, (1.0, 1.6, 2.5)), ('length (half px)', 1, (64, 128, 256))):
        for v in vals:
            m = ok.copy()
            m[ok] = R[ok, col] == v
            if m.sum() > 5:
                b2, a2 = np.polyfit(np.log(R[m, 4]), np.log(R[m, 5]), 1)
                lines.append(
                    '  %s %s: n %d, Q at se 0.30 from its own fit %.0f'
                    % (nm, v, m.sum(), math.exp((math.log(0.30) - a2) / b2))
                )
    near = ok & (R[:, 4] >= 0.8 * q_fit) & (R[:, 4] <= 1.25 * q_fit)
    lines.append(
        'runs with Q within -20 %% / +25 %% of the fit value: n %d, median se %.3f'
        % (near.sum(), float(np.median(R[near, 5])) if near.sum() else float('nan'))
    )
    txt = '\n'.join(lines)
    print(txt)
    open(os.path.join(OUT, 't0_qstop.txt'), 'w').write(txt + '\n')
    np.save(os.path.join(OUT, 't0_runs.npy'), R)
