# PROTOTYPE, not runtime code (eagle 2026-10-25, signal gate)
"""Why RAW Edge Width pins at 0.40 px and stays 'edge' on featureless defocus, and why RAW Detail rebounds.

For named frames of one card stack, decode the analysis window exactly as rawgate.features does (rawgate._noise_read on the
frame-0 AF box), then replay field/rawedge.read_numpy step by step and print the internals:
  mask   threshold t, aligned / opposed counts, core share, state
  energy the three band energies E_f, E_m, E_c (cross-gradient G1 x G2 sums over the band) and their noise-only SD
         (derived below), L1, L2, s, jackknife se, and how many leave-one-out solves hit the table floor
RAW Detail: lum_features z_B2, and the same cross spectrum with the fx = 0 / fy = 0 lines left out (pattern noise test).

Noise-only SD of a band energy E_s = sum_{px in band} (g1y h2y + g1x h2x) at scale s: zero mean under independent plane noise
(green-pair rule), SD by simulation on the frame's own noise line over the same band (energy_null_sd).

usage: .venv/bin/python notes/eagle/proto/2026-10-25-sg-diag.py SCORE_JSON frame_idx[,frame_idx...]"""

import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))

from field import pairscore, rawedge, rawfeat, rawgate  # noqa: E402


def load_window(path, box):
    """(planes dict, G1-grid offsets, a, obv dict, black, white, mosaic window, phase, origin) of the frame's box window"""
    row = pairscore.frame_row(path)[0]
    rd = rawgate._noise_read(path, row, window=box)
    inf, est, obv, win = rd['inf'], rd['est'], rd['obv'], rd['win']
    sx0, sy0 = rd['window'][:2]
    planes, off = rawedge.planes_of(win, inf['ph'], (sx0, sy0), inf['black'])
    return dict(
        planes=planes,
        off=off,
        a=float(est['a']),
        obv=list(obv),
        black=list(inf['black']),
        white=float(inf['white']),
        win=win,
        ph=inf['ph'],
        origin=(sx0, sy0),
        iso=row.get('iso'),
    )


def energy_null_sd(planes, off, band, a, bd, n_sim=12, seed=0):
    """noise-only SD of the three band energies, by simulation: G1 and G2 replaced by independent Gaussian noise of variance
    a m + b (m: the plane's own local mean, smooth()), run through the same cross_energy_maps and band. Exact in distribution
    for independent white plane noise with the frame's noise line; no scene."""
    rng = np.random.default_rng(seed)
    sd1 = np.sqrt(a * np.maximum(rawedge.smooth(planes['G1'], 'G1', off=off), 0) + bd['G1'])
    sd2 = np.sqrt(a * np.maximum(rawedge.smooth(planes['G2'], 'G2', off=off), 0) + bd['G2'])
    E = []
    for _ in range(n_sim):
        P = {'G1': sd1 * rng.standard_normal(sd1.shape), 'G2': sd2 * rng.standard_normal(sd2.shape)}
        maps = rawedge.cross_energy_maps(P, off, band, None)
        E.append([float(m[band].sum()) for m in maps])
    return np.std(np.array(E), axis=0, ddof=1)


def replay_edge(F):
    planes, off, a = F['planes'], F['off'], F['a']
    bd = {nm: float(F['obv'][q]) for q, nm in enumerate(rawedge.NAMES)}
    wmb = {nm: F['white'] - float(F['black'][q]) for q, nm in enumerate(rawedge.NAMES)}
    excl = rawedge.sat_mask(planes, wmb, a, bd)
    mk = rawedge.edge_mask(planes, a, bd, off, excl, None)
    out = dict(
        state=mk['state'],
        t=mk['t'],
        n_core=mk['n_core'],
        n_op=mk['n_op'],
        share=round(mk['share'], 5),
        zone=mk['zone_px'],
    )
    if mk['state'] == 'none':
        return out
    maps = rawedge.cross_energy_maps(planes, off, mk['band'], mk['grad'])
    B = rawedge.band_sums(maps, mk['band'])
    E = B.sum(axis=0)
    nb = int(mk['band'].sum())
    sd = list(energy_null_sd(planes, off, mk['band'], a, bd))
    out.update(
        band_px=nb, blocks=B.shape[0], E=[float(x) for x in E], E_sd=sd, zE=[float(e / s) for e, s in zip(E, sd)]
    )
    r = rawedge.solve(E)
    if r is None:
        out['solve'] = 'lowsnr'
        return out
    y, p = r
    L1 = math.log(E[0] / E[1])
    loo = [rawedge.solve(E - B[k]) for k in range(B.shape[0])]
    floor = sum(1 for q in loo if q is not None and abs(2 ** q[0] - rawedge.S_GRID[0]) < 1e-9)
    bad = sum(1 for q in loo if q is None)
    est = rawedge.estimate_from_blocks(B)
    out.update(L1=L1, L2=math.log(E[1] / E[2]), p=p, s=2**y, se=est[1] if est else None, loo_floor=floor, loo_none=bad)
    return out


def detail_lines(F):
    """lum_features z_B2 and the same G x RB cross spectrum with and without the fx = 0 / fy = 0 lines"""
    win, ph, origin = F['win'], F['ph'], F['origin']
    lum = rawfeat.lum_features(win, ph, F['black'], F['obv'], F['a'], origin=origin)
    img = np.asarray(win)
    H, W = img.shape
    H -= H % 2
    W -= W % 2
    img = img[:H, :W]
    offs = rawfeat.plane_offsets(ph, origin)
    w = np.outer(np.hanning(H), np.hanning(W))
    g = np.zeros((H, W))
    rb = np.zeros((H, W))
    for k, (r, c) in enumerate(offs):
        p = img[r::2, c::2].astype(float) - F['black'][k]
        (g if k in (1, 2) else rb)[r::2, c::2] = p - p.mean()
    Fg, Frb = np.fft.rfft2(g * w), np.fft.rfft2(rb * w)
    fy = np.fft.fftfreq(H)[:, None]
    fx = np.fft.rfftfreq(W)[None, :]
    fr = np.hypot(fx, fy)
    band = (fr >= 0.15) & (fr < 0.25) & ((np.abs(fx) + np.abs(fy)) < 0.5)
    axis = (np.abs(fx) < 1.5 / W) | (np.abs(fy) < 1.5 / H)  # the fx = 0 and fy = 0 lines (+- one bin of window leakage)
    cr = (Fg.real * Frb.real + Fg.imag * Frb.imag) * np.where(fx == 0, 1.0, 2.0)
    return dict(
        z_B2=lum['z_B2'],
        lum_z2_log10=lum['lum_z2_log10'],
        S_B2=float(cr[band].sum()),
        S_B2_axis=float(cr[band & axis].sum()),
        S_B2_off=float(cr[band & ~axis].sum()),
        share_axis_bins=float((band & axis).sum() / band.sum()),
    )


def main():
    d = json.load(open(sys.argv[1]))
    idx = [int(v) for v in sys.argv[2].split(',')]
    box = d['box']
    for f in d['frames']:
        if f['i'] not in idx:
            continue
        F = load_window(f['path'], box)
        e = replay_edge(F)
        L = detail_lines(F)
        st = f['feats']
        print(
            f"frame {f['i']} {f['name']} iso {F['iso']} stored ew_s {st.get('ew_s')} se {st.get('ew_se')} {st.get('ew_state')} "
            f"lum_z2 {st.get('lum_z2_log10'):.2f} tdf {f['pair'].get('tdf')}"
        )
        print(
            '  edge  ',
            {
                k: (round(v, 4) if isinstance(v, float) else ([round(x, 2) for x in v] if isinstance(v, list) else v))
                for k, v in e.items()
            },
        )
        print('  detail', {k: round(v, 4) for k, v in L.items()})


if __name__ == '__main__':
    main()


def replay_split(F):
    """mechanism test on a real frame: (a) energies over the core px only vs the band less the core; (b) the mask detected on
    the R and B planes (noise independent of G1 and G2) and the energies from G1 x G2 over that band: no noise selection in
    the energies. Returns both"""
    planes, off, a = F['planes'], F['off'], F['a']
    bd = {nm: float(F['obv'][q]) for q, nm in enumerate(rawedge.NAMES)}
    wmb = {nm: F['white'] - float(F['black'][q]) for q, nm in enumerate(rawedge.NAMES)}
    excl = rawedge.sat_mask(planes, wmb, a, bd)
    mk = rawedge.edge_mask(planes, a, bd, off, excl, None)
    out = {}
    if mk['state'] != 'none':
        maps = rawedge.cross_energy_maps(planes, off, mk['band'], mk['grad'])
        core, rest = mk['core'], mk['band'] & ~mk['core']
        Ec = [float(m[core].sum()) for m in maps]
        Er = [float(m[rest].sum()) for m in maps]
        sdc = energy_null_sd(planes, off, core, a, bd, n_sim=8)
        sdr = energy_null_sd(planes, off, rest, a, bd, n_sim=8)
        out['core_E_z'] = [round(e / s, 1) for e, s in zip(Ec, sdc)]
        out['core_L1'] = round(math.log(Ec[0] / Ec[1]), 3) if Ec[0] > 0 and Ec[1] > 0 else None
        out['rest_E_z'] = [round(e / s, 1) for e, s in zip(Er, sdr)]
        out['rest_L1'] = round(math.log(Er[0] / Er[1]), 3) if Er[0] > 0 and Er[1] > 0 else None
    # (b) detection on R / B
    det = {'G1': planes['R'], 'G2': planes['B']}
    offd = dict(off)
    offd['G1'], offd['G2'] = off['R'], off['B']
    bdd = dict(bd)
    bdd['G1'], bdd['G2'] = bd['R'], bd['B']
    mk2 = rawedge.edge_mask(det, a, bdd, offd, excl, None)
    out['rb_state'] = mk2['state']
    out['rb_core'] = mk2['n_core']
    if mk2['state'] != 'none':
        B = rawedge.band_sums(rawedge.cross_energy_maps(planes, off, mk2['band'], None), mk2['band'])
        est = rawedge.estimate_from_blocks(B) if B.shape[0] >= rawedge.MIN_BLOCKS else None
        E = B.sum(0)
        sd = energy_null_sd(planes, off, mk2['band'], a, bd, n_sim=8)
        out['rb_E_z'] = [round(e / s, 1) for e, s in zip(E, sd)]
        out['rb_s'] = None if est is None else (round(2 ** est[0], 3), round(est[1], 3))
    return out


if __name__ == '__main__' and os.environ.get('SG_SPLIT'):
    d = json.load(open(sys.argv[1]))
    for f in d['frames']:
        if f['i'] in [int(v) for v in sys.argv[2].split(',')]:
            print('split', f['i'], replay_split(load_window(f['path'], d['box'])))
