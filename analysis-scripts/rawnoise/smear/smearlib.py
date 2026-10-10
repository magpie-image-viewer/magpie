# THROWAWAY spike code (Smear Ellipse evaluation, 2026-10-11). Not runtime. numpy only.
"""Loads eagle's Smear Ellipse prototype and speeds up two helpers without changing their result (square dilation
without wrap, per-block per-bin sums by bincount); adds the coverage rule (>= 4 bins spanning >= 3 of the 4 45-degree
sectors), a cached calibration table, and a per-frame reader of the AF window through the runtime's RAW path (read only).
Prototype constants stay eagle's. Deviation list is in the note."""

import importlib.util
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.insert(0, REPO)
SCR = os.environ['SMEAR']
PROTO = os.path.join(REPO, 'notes', 'eagle', 'proto', '2026-10-11-smear-ellipse.py')
spec = importlib.util.spec_from_file_location('se', PROTO)
se = importlib.util.module_from_spec(spec)
spec.loader.exec_module(se)

PAD = 32  # half px mirror padding (periodic FFT filters); MARGIN grows by it so padded pixels never enter the band
se.MARGIN = 16 + PAD


def fast_dilate(mask, r):
    """square dilation by r, no wrap: running window sums along both axes"""
    out = mask.astype(np.int32)
    for ax in (0, 1):
        c = np.cumsum(out, axis=ax)
        n = out.shape[ax]
        pad = [(0, 0), (0, 0)]
        pad[ax] = (r + 1, r)
        cp = np.pad(c, pad, mode='edge')
        # window sum over [i - r, i + r]
        sl = [slice(None), slice(None)]
        sl_hi, sl_lo = list(sl), list(sl)
        sl_hi[ax] = slice(2 * r + 1, 2 * r + 1 + n)
        sl_lo[ax] = slice(0, n)
        out = (cp[tuple(sl_hi)] - cp[tuple(sl_lo)] > 0).astype(np.int32)
    return out.astype(bool)


def fast_block_bin_sums(G1, G2, band, phi):
    """S[block, bin, scale]: the same sums as the prototype, by bincount. Only blocks that hold band pixels."""
    energies = []
    for sig in se.SCALES:
        g1y, g1x = se.gradients(G1, sig, (0, 0))
        g2y, g2x = se.gradients(G2, sig, se.G2_SHIFT)
        energies.append(g1y * g2y + g1x * g2x)
    bins = np.minimum((phi / math.pi * se.K_BINS).astype(int), se.K_BINS - 1)
    H, W = band.shape
    nbc = (W + se.BLOCK - 1) // se.BLOCK
    ii, jj = np.nonzero(band)
    blk = (ii // se.BLOCK) * nbc + (jj // se.BLOCK)
    ub, binv = np.unique(blk, return_inverse=True)
    idx = binv * se.K_BINS + bins[ii, jj]
    S = np.zeros((len(ub), se.K_BINS, len(se.SCALES)))
    for j, e in enumerate(energies):
        S[:, :, j] = np.bincount(idx, weights=e[ii, jj], minlength=len(ub) * se.K_BINS).reshape(len(ub), se.K_BINS)
    return S


se.dilate = fast_dilate
se.block_bin_sums = fast_block_bin_sums

TABLE = os.path.join(SCR, 'table.npy')


def init():
    """build or load the calibration table (the prototype's own pipeline)"""
    if os.path.exists(TABLE):
        T = np.load(TABLE)
        se._MODEL_SHAPE = np.stack(
            [np.interp(np.log(se.S_GRID), np.log(se.S_TABLE), T[:, j]) for j in range(len(se.SCALES))], axis=1
        )
    else:
        T = se._build_table()
        np.save(TABLE, T)
        se._MODEL_SHAPE = None
        se.model_shape.__globals__['_MODEL_SHAPE'] = None
        se.model_shape()


def sectors_ok(s2, var):
    """coverage rule: at least 4 valid bins spanning at least 3 of the 4 45-degree sectors"""
    ok = np.isfinite(s2) & np.isfinite(var)
    if ok.sum() < 4:
        return False
    sec = np.nonzero(ok)[0] // 2  # 8 bins of 22.5 deg -> 4 sectors of 45 deg
    return len(set(sec.tolist())) >= 3


def reading(G1, G2, a, b, shift):
    """eagle's smear_ellipse on mirror-padded planes plus the coverage rule; dict or None"""
    se.G2_SHIFT = shift
    G1p, G2p = (np.pad(P, PAD, mode='reflect') for P in (G1, G2))
    core, band = se.edge_band(G1p, G2p, a, b)
    if core.sum() < 20:
        return None
    phi = se.normal_angle(G1p, G2p)
    S = se.block_bin_sums(G1p, G2p, band, phi)
    s2, var = se.per_bin_widths(S)
    pooled = se.width_from_energies(S.sum(axis=(0, 1)))
    cover = sectors_ok(s2, var)
    el = se.fit_ellipse(s2, var)
    if el is None:
        return dict(
            state='unidentified',
            n_core=int(core.sum()),
            n_bins=int(np.isfinite(s2).sum()),
            s2=s2,
            var=var,
            s_pooled=(pooled if pooled is not None else float('nan')),
            core_share=float(core.sum()) / core.size,
        )
    R = el['R']
    R_db = math.sqrt(max(R**2 - el['se_R'] ** 2, 0.0))
    return dict(
        state='ok' if cover else 'unidentified', L=math.sqrt(24 * R), L_db=math.sqrt(24 * R_db),
        u=math.degrees(0.5 * math.atan2(el['c'], el['b'])) % 180, s_minor=math.sqrt(max(el['m'] - R, 0.0)),
        s_major=math.sqrt(max(el['m'] + R, 0.0)), s_pooled=(pooled if pooled is not None else float('nan')),
        z_R=R / max(el['se_R'], 1e-9), se_R=el['se_R'], n_core=int(core.sum()), n_bins=el['n_bins'], s2=s2, var=var,
        core_share=float(core.sum()) / core.size,
    )  # fmt: skip


def read_frame(path, row):
    """RAW window (read only) -> prototype planes; returns (G1, G2, a, b, shift, exif dict, ms_decode)"""
    from field import rawedge, rawgate

    t0 = time.perf_counter()
    rd = rawgate._noise_read(path, row)
    ms = (time.perf_counter() - t0) * 1000
    inf, est, obv, win = rd['inf'], rd['est'], rd['obv'], rd['win']
    sx0, sy0, _, _ = rd['window']
    planes, off = rawedge.planes_of(win, inf['ph'], (sx0, sy0), inf['black'])
    shift = (off['G2'][0] - off['G1'][0], off['G2'][1] - off['G1'][1])
    b = 0.5 * (float(obv['G1']) + float(obv['G2'])) if isinstance(obv, dict) else float(np.mean(obv[1:3]))
    return planes['G1'], planes['G2'], float(est['a']), b, shift, ms


def refit(s2, var, drop_ends=False):
    """offline refit of the ellipse from stored per-bin s^2 and variances (the same fit and Rician correction as the
    prototype). drop_ends: bins whose width sits at an end of the calibration table (0.3 or 16 sensor px: unresolved,
    reported as 'at least' by eagle section 5 step 10) are left out, then the coverage rule applies.
    -> dict(L_db, z_R, u, s_minor, s_major, n_bins) or None (not identified)"""
    s2 = np.array(s2, float)
    var = np.array(var, float)
    if drop_ends:
        bad = (s2 <= se.S_TABLE[0] ** 2 * 1.001) | (s2 >= se.S_TABLE[-1] ** 2 * 0.999)
        s2[bad] = np.nan
        var[bad] = np.nan
    if not sectors_ok(s2, var):
        return None
    el = se.fit_ellipse(s2, var)
    if el is None:
        return None
    R = el['R']
    R_db = math.sqrt(max(R**2 - el['se_R'] ** 2, 0.0))
    return dict(
        L_db=math.sqrt(24 * R_db), L=math.sqrt(24 * R), z_R=R / max(el['se_R'], 1e-9),
        u=math.degrees(0.5 * math.atan2(el['c'], el['b'])) % 180, s_minor=math.sqrt(max(el['m'] - R, 0.0)),
        s_major=math.sqrt(max(el['m'] + R, 0.0)), n_bins=el['n_bins'],
    )  # fmt: skip
