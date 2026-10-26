# PROTOTYPE, not runtime code. eagle 2026-10-26: where does the RAW Edge Width step table stop resolving?
"""RAW Edge Width (field/rawedge.py) turns L1 = ln(E_f / E_m), the ratio of the G1 x G2 cross-gradient energies at the scales
SF 0.6 and SM 1.5 half px, into the optical sigma s of a step through a table of noise-free synthetic steps (S_GRID / CAL_L1,
smallest s 0.40 sensor px). The table's s is the OPTICAL sigma: the synthetic step already carries the pixel aperture as a
Gaussian of variance 1/12 sensor px^2 (analysis-scripts/rawnoise/edgewidth/ew.py step_scene), so s = 0 is a step blurred by
the pixel box alone.

This prototype answers three questions on synthetic data, with the runtime's own filters (imported read only from field.rawedge):

  T1  noise-free L1(s) for s = 0 .. 1.2 sensor px: the median over many edge angles and sub-pixel offsets (the table) and the
      spread over the geometry (what one edge of unknown angle and phase can resolve). The continuous-model prediction
      L1_c(s) = 0.5 ln((s_h^2 + SM^2) / (s_h^2 + SF^2)), s_h^2 = (s^2 + 1/12) / 4 (half px^2) is printed beside it.
  T2  the resolution floor of a frame-level reading: a scene of many edges at random angles, Poisson-Gaussian noise at a
      chosen contrast-to-noise, read by the runtime mask + band sums; L1 and its block jackknife se. The floor s_min of a
      reading is the s at which the table's L1 is 2 se below L1(0): below it the data cannot tell s from 0.
  T3  the blank-frame pin: white noise and row-correlated (shared) noise frames, to check the extension does not turn
      noise into a small width. (Real pins need shared or structured noise: KNOWLEDGE 5bx.)

Units: s in sensor px (optical sigma, pixel aperture excluded); half px = one Bayer-plane sample; DN above black.
numpy only. Run: .venv/bin/python notes/eagle/proto/2026-10-26-ew-floor.py [T1|T2|T3|all]
"""

import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..'))
from field import rawedge as RE  # noqa: E402  (read only: the runtime's kernels, mask and band sums)

SF, SM, SC = RE.SCALES
PIX_VAR = 1.0 / 12.0  # pixel aperture (100 % fill box) variance, sensor px^2


# ---------------------------------------------------------------------------------------------------------------------
# synthetic scenes (sensor coordinates), as ew.py renders them, with a numpy erf
def erf(x):
    """erf (Abramowitz-Stegun 7.1.26, |error| < 1.5e-7), vectorised"""
    x = np.asarray(x, float)
    s = np.sign(x)
    a = np.abs(x)
    t = 1.0 / (1.0 + 0.3275911 * a)
    y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * np.exp(
        -a * a
    )
    return s * y


def phi(x):
    return 0.5 * (1.0 + erf(np.asarray(x) / math.sqrt(2.0)))


def render_planes(n, scene, a, b, rng, gains=None):
    """the four Bayer planes (n x n samples each, RGGB, G1 at sensor (2i, 2j+1), G2 at (2i+1, 2j)) of scene(y, x) with
    Gaussian noise of variance a m + b (a = 0, b tiny: noise-free)"""
    gains = gains or {'R': 0.6, 'G1': 1.0, 'G2': 1.0, 'B': 0.45}
    i, j = np.mgrid[0:n, 0:n].astype(float)
    out = {}
    for name, (dy, dx) in {'R': (0, 0), 'G1': (0, 1), 'G2': (1, 0), 'B': (1, 1)}.items():
        m = gains[name] * scene(2 * i + dy, 2 * j + dx)
        out[name] = m + rng.standard_normal(m.shape) * np.sqrt(a * np.maximum(m, 0) + b)
    return out


def step_scene(s, theta, base, contrast, centre):
    """a straight Gaussian step of optical sigma s (sensor px) through centre at normal angle theta; pixel aperture folded
    in as a Gaussian of variance 1/12 (the same convention as the step table)"""
    se = math.sqrt(s * s + PIX_VAR)
    c, sn = math.cos(theta), math.sin(theta)
    return lambda y, x: base + contrast * phi(((x - centre[1]) * c + (y - centre[0]) * sn) / se)


def many_steps_scene(s, n_sensor, k, base, contrast, rng):
    """k straight steps at random angles and positions (a polygon-like mosaic): the sum of step responses, each one
    contrast / k. A frame of edges at all orientations and phases, as a real target has"""
    se = math.sqrt(s * s + PIX_VAR)
    pars = [
        (rng.uniform(0, math.pi), rng.uniform(0.2, 0.8) * n_sensor, rng.uniform(0.2, 0.8) * n_sensor) for _ in range(k)
    ]

    def f(y, x):
        v = np.full(np.broadcast(y, x).shape, float(base))
        for th, cy, cx in pars:
            v = v + contrast * phi(((x - cx) * math.cos(th) + (y - cy) * math.sin(th)) / se)
        return v

    return f


# ---------------------------------------------------------------------------------------------------------------------
# readings
def noise_free_band(P):
    """the calibration's band: px within BAND of where |grad G1| >= 0.3 of its max, 8 px margin (ew.noise_free_band)"""
    gy, gx, _ = RE.gradient(P['G1'], 'G1', RE.SD)
    mag = np.hypot(gy, gx)
    band = RE.dilate(mag >= 0.3 * mag.max(), RE.BAND)
    band[:8, :] = band[-8:, :] = False
    band[:, :8] = band[:, -8:] = False
    return band


def l1_noise_free(s, theta, centre, n=64):
    P = render_planes(n, step_scene(s, theta, 1000.0, 600.0, centre), 0.0, 1e-6, np.random.default_rng(0))
    E = RE.band_sums(RE.cross_energy_maps(P), noise_free_band(P)).sum(axis=0)
    return math.log(E[0] / E[1]), math.log(E[1] / E[2])


def l1_continuous(s):
    """continuous Gaussian model: E(sigma) ~ (s_h^2 + sigma^2)^(-1/2) for a step, s_h^2 = (s^2 + 1/12) / 4 half px^2"""
    sh2 = (s * s + PIX_VAR) / 4.0
    return 0.5 * math.log((sh2 + SM**2) / (sh2 + SF**2))


def read_frame(P, a, b_read):
    """the runtime reading up to the energies (rawedge.edge_mask + band sums), returning the unclipped L1, its block
    jackknife se, the state and the core count. b_read: read variance per plane (same for all)"""
    bd = {nm: b_read for nm in RE.NAMES}
    mk = RE.edge_mask(P, a, bd)
    if mk['state'] == 'none':
        return dict(state='none', core=mk['n_core'])
    B = RE.band_sums(RE.cross_energy_maps(P, band=mk['band'], grad=mk['grad']), mk['band'])
    if B.shape[0] < RE.MIN_BLOCKS:
        return dict(state='none', core=mk['n_core'])
    return dict(state=mk['state'], core=mk['n_core'], **l1_jackknife(B))


def l1_jackknife(B):
    """unclipped L1 = ln(E_f / E_m), L2, and the block jackknife se of L1 from the per-block sums B (n_blocks x 3)"""
    E = B.sum(axis=0)
    if not (E[0] > 0 and E[1] > 0 and E[2] > 0):
        return dict(L1=None, L2=None, se_L1=None, nb=B.shape[0])
    L1 = math.log(E[0] / E[1])
    nb = B.shape[0]
    loo = []
    for k in range(nb):
        e = E - B[k]
        loo.append(math.log(e[0] / e[1]) if e[0] > 0 and e[1] > 0 else L1)
    loo = np.array(loo)
    se = math.sqrt((nb - 1) / nb * np.sum((loo - loo.mean()) ** 2))
    return dict(L1=L1, L2=math.log(E[1] / E[2]), se_L1=se, nb=nb)


# ---------------------------------------------------------------------------------------------------------------------
# an extended step table (noise-free, many geometries, median), and the censoring floor of a reading
S_EXT = np.array([0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.75, 0.9, 1.1, 1.35, 1.65, 2.0, 2.5, 3.0, 4.0, 5.0, 6.5, 8.0])


def table(s_grid, n_geo=48, seed=7):
    """median and spread of noise-free L1 per s over n_geo random angles and sub-pixel offsets"""
    rng = np.random.default_rng(seed)
    rows = []
    for s in s_grid:
        v = []
        for _ in range(n_geo):
            th = rng.uniform(0, math.pi)
            c = (64 + rng.uniform(-1, 1), 64 + rng.uniform(-1, 1))
            v.append(l1_noise_free(float(s), th, c)[0])
        v = np.array(v)
        rows.append(
            (
                float(s),
                float(np.median(v)),
                float(v.mean()),
                float(v.std()),
                float(np.quantile(v, 0.1)),
                float(np.quantile(v, 0.9)),
            )
        )
    return rows


def s_of_L1(L1, s_grid, l1_grid):
    """table inversion (log-s interpolation, clipped at both ends); returns (s, censored) where censored = the reading is
    at or past the sharp end of the table"""
    order = np.argsort(l1_grid)
    lg, ls = np.asarray(l1_grid)[order], np.log(np.maximum(np.asarray(s_grid)[order], 1e-3))
    censored = L1 >= lg[-1]
    x = min(max(L1, lg[0]), lg[-1])
    return float(np.exp(np.interp(x, lg, ls))), bool(censored)


def floor_of(se_L1, s_grid, l1_grid, k=2.0):
    """the censoring floor of a reading with jackknife se se_L1: the smallest s whose table L1 lies k se below the L1 of the
    sharpest table step. A reading sharper than that floor cannot be told from the sharpest step: 's <= floor'"""
    top = max(l1_grid)
    for s, l in sorted(zip(s_grid, l1_grid)):
        if top - l >= k * se_L1:
            return float(s)
    return float(max(s_grid))


# ---------------------------------------------------------------------------------------------------------------------
def t1():
    print('T1 noise-free L1(s): median / mean / sd / q10 / q90 over 48 geometries; runtime table; continuous model')
    rows = table([0.0, 0.1, 0.2, 0.3, 0.4, 0.45, 0.5, 0.55, 0.6, 0.7, 0.75, 0.9, 1.1, 1.35])
    cal = dict(zip(RE.S_GRID.tolist(), RE.CAL_L1.tolist()))
    print(f'{"s":>5} {"med":>7} {"mean":>7} {"sd":>6} {"q10":>7} {"q90":>7} {"CAL_L1":>7} {"cont":>7}')
    for s, med, mean, sd, q10, q90 in rows:
        c = cal.get(s)
        print(
            f'{s:5.2f} {med:7.4f} {mean:7.4f} {sd:6.4f} {q10:7.4f} {q90:7.4f} {"" if c is None else f"{c:7.4f}":>7} {l1_continuous(s):7.4f}'
        )
    return rows


def t2(cnr_list=(4.0, 12.0, 40.0), s_list=(0.0, 0.2, 0.4, 0.5, 0.6, 0.9), reps=12, n=96):
    """frame-level readings: one straight step at a random angle and phase across the window, Poisson-Gaussian noise.
    cnr = step contrast / noise sd at the base level"""
    print('T2 frame readings (one step, n = 96 half px), unclipped L1 and jackknife se; table pin L1 =', RE.CAL_L1[0])
    rng = np.random.default_rng(3)
    a, b = 2.0, 40.0  # DN per DN, DN^2 (about ISO 800 on the R5 Mark II)
    base = 1000.0
    sd_n = math.sqrt(a * base + b)
    out = []
    for cnr in cnr_list:
        for s in s_list:
            L, se, pin = [], [], 0
            for _ in range(reps):
                c0 = (n + rng.uniform(-1, 1), n + rng.uniform(-1, 1))
                sc = step_scene(s, rng.uniform(0, math.pi), base, cnr * sd_n, c0)
                r = read_frame(render_planes(n, sc, a, b, rng), a, b)
                if r.get('L1') is None:
                    continue
                L.append(r['L1'])
                se.append(r['se_L1'])
                pin += r['L1'] >= RE.CAL_L1[0]
            if L:
                print(
                    f'  cnr {cnr:5.1f} s {s:4.2f}: L1 {np.mean(L):.4f} (sd over reps {np.std(L):.4f}), jackknife se {np.median(se):.4f}, at/over pin {pin}/{len(L)}'
                )
                out.append((cnr, s, float(np.mean(L)), float(np.std(L)), float(np.median(se)), pin, len(L)))
    return out


def t3(reps=8, n=128):
    """blank frames: white noise, and noise shared by G1 and G2 (row pattern + a common component)"""
    print('T3 blank frames')
    rng = np.random.default_rng(5)
    a, b = 8.0, 200.0
    base = 800.0
    for kind in ('white', 'shared'):
        st, L = [], []
        for _ in range(reps):
            P = render_planes(n, lambda y, x: np.full(np.broadcast(y, x).shape, base), a, b, rng)
            if kind == 'shared':
                # a component common to both green planes at the same G1-grid index (shared pattern / compression error):
                # G1 x G2 cannot cancel it; amplitude 0.5 of the noise sd, blurred 0.7 half px
                c = rng.standard_normal((n, n))
                f = np.fft.fftfreq(n)
                c = np.real(
                    np.fft.ifft2(np.fft.fft2(c) * np.exp(-2 * math.pi**2 * 0.49 * (f[:, None] ** 2 + f[None, :] ** 2)))
                )
                c *= 0.5 * math.sqrt(a * base + b) / c.std()
                P['G1'] = P['G1'] + c
                P['G2'] = P['G2'] + c
            r = read_frame(P, a, b)
            st.append(r['state'])
            if r.get('L1') is not None:
                L.append(r['L1'])
        print(f'  {kind}: states {dict((x, st.count(x)) for x in set(st))}, L1 {np.round(L, 3).tolist()}')


if __name__ == '__main__':
    what = sys.argv[1] if len(sys.argv) > 1 else 'all'
    if what in ('T1', 'all'):
        t1()
    if what in ('T2', 'all'):
        t2()
    if what in ('T3', 'all'):
        t3()


def t1b(n_geo=200):
    """the step envelope: the largest L1 any noise-free straight step gives, over n_geo angles and phases, for s <= 0.6. A frame
    whose L1 lies above it (plus its noise) is not a step of any width: out of the table's model, not 'sharper than 0.40'"""
    print(f'T1b step envelope over {n_geo} geometries: s, median, q95, q99, max of noise-free L1; median L2')
    rng = np.random.default_rng(11)
    for s in (0.0, 0.2, 0.4, 0.6):
        v, w = [], []
        for _ in range(n_geo):
            l1, l2 = l1_noise_free(s, rng.uniform(0, math.pi), (64 + rng.uniform(-1, 1), 64 + rng.uniform(-1, 1)))
            v.append(l1)
            w.append(l2)
        v = np.array(v)
        print(
            f'  s {s:.1f}: {np.median(v):.4f} {np.quantile(v, 0.95):.4f} {np.quantile(v, 0.99):.4f} {v.max():.4f}  L2 {np.median(w):.4f}'
        )


if __name__ == '__main__' and len(sys.argv) > 1 and sys.argv[1] == 'T1b':
    t1b()


def line_plus_step_scene(s, theta, base, contrast, centre, amp, width=0.6, gap=6.0):
    """a step plus a thin parallel line (an eyelash or hair beside an edge) gap sensor px away, amp in units of the step contrast"""
    se = math.sqrt(s * s + PIX_VAR)
    c, sn = math.cos(theta), math.sin(theta)

    def f(y, x):
        d = (x - centre[1]) * c + (y - centre[0]) * sn
        line = phi((d - gap + width / 2) / se) - phi((d - gap - width / 2) / se)
        return base + contrast * (phi(d / se) + amp * line)

    return f


def t4(n_geo=24):
    """content beyond the step model: a step plus a thin line. L1 above the step envelope with p clipped at 0.5 is what the
    floor frames show (L1c 0.93-1.01); the excess dies when the scene is blurred"""
    print('T4 step + thin line (width 0.6 px, gap 6 px), noise-free: median L1, L2, p, s from the runtime solve')
    rng = np.random.default_rng(13)
    for amp in (0.0, 0.3, 0.6, 1.0):
        for s in (0.5, 1.0, 1.5):
            L1s, L2s, ps, ss = [], [], [], []
            for _ in range(n_geo):
                sc = line_plus_step_scene(
                    s, rng.uniform(0, math.pi), 1000.0, 600.0, (64 + rng.uniform(-1, 1), 64 + rng.uniform(-1, 1)), amp
                )
                P = render_planes(64, sc, 0.0, 1e-6, np.random.default_rng(0))
                E = RE.band_sums(RE.cross_energy_maps(P), noise_free_band(P)).sum(axis=0)
                r = RE.solve(E)
                L1s.append(math.log(E[0] / E[1]))
                L2s.append(math.log(E[1] / E[2]))
                if r is not None:
                    ps.append(r[1])
                    ss.append(2 ** r[0])
            print(
                f'  amp {amp:.1f} s {s:.1f}: L1 {np.median(L1s):.3f} L2 {np.median(L2s):.3f} p {np.median(ps):.2f} s_read {np.median(ss):.2f} (floor share {np.mean(np.array(ss) <= 0.4001):.2f})'
            )


if __name__ == '__main__' and len(sys.argv) > 1 and sys.argv[1] == 'T4':
    t4()


def t5(n_geo=16):
    """content beyond the step model, second kind: a step plus fine texture (white-noise texture blurred by the same optics,
    rms amp x the step contrast, identical in both green planes because it is scene, not noise). Fine scene texture adds G1 x G2
    energy at SF that SM no longer passes: L1 rises past the step envelope while L2 (SM vs SC, step-dominated) keeps p near 0.5,
    so the reading lands on the 0.40 floor; blurred, the texture's SF energy dies and the reading returns to the step"""
    print('T5 step + fine scene texture, noise-free: median L1, L2, p, s_read, floor share')
    rng = np.random.default_rng(17)
    n = 64
    for amp in (0.0, 0.02, 0.05, 0.1):
        for s in (0.5, 1.0, 1.5):
            L1s, L2s, ps, ss = [], [], [], []
            for _ in range(n_geo):
                N = 2 * n
                w = rng.standard_normal((N, N))
                f = np.fft.fftfreq(N)
                se2 = s * s + PIX_VAR
                tex = np.real(
                    np.fft.ifft2(np.fft.fft2(w) * np.exp(-2 * math.pi**2 * se2 * (f[:, None] ** 2 + f[None, :] ** 2)))
                )
                tex *= amp * 600.0 / max(tex.std(), 1e-12)
                stp = step_scene(
                    s, rng.uniform(0, math.pi), 1000.0, 600.0, (n + rng.uniform(-1, 1), n + rng.uniform(-1, 1))
                )
                sc = lambda y, x, stp=stp, tex=tex: (
                    stp(y, x) + tex[np.clip(y.astype(int), 0, N - 1), np.clip(x.astype(int), 0, N - 1)]
                )
                P = render_planes(n, sc, 0.0, 1e-6, np.random.default_rng(0))
                E = RE.band_sums(RE.cross_energy_maps(P), noise_free_band(P)).sum(axis=0)
                r = RE.solve(E)
                L1s.append(math.log(E[0] / E[1]))
                L2s.append(math.log(E[1] / E[2]))
                if r is not None:
                    ps.append(r[1])
                    ss.append(2 ** r[0])
            print(
                f'  amp {amp:.2f} s {s:.1f}: L1 {np.median(L1s):.3f} L2 {np.median(L2s):.3f} p {np.median(ps):.2f} s_read {np.median(ss):.2f} (floor share {np.mean(np.array(ss) <= 0.4001):.2f})'
            )


if __name__ == '__main__' and len(sys.argv) > 1 and sys.argv[1] == 'T5':
    t5()
