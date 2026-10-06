# THROWAWAY spike code (RAW scorer v3, 2026-10-06). Not runtime: nothing under field/, the viewer or sharplib imports it.
# Numpy only.
"""Every intermediate of RAW v1 and RAW v2, plus the new v3 window columns, as one flat dict per window.

v1_components   re-runs the numpy reference of field/rawfeat.lum_features keeping every step (the shipped C++ twin
                gives the same outputs; the check in check_components.py compares them).
v2_components   re-runs the spectrum, band and fit steps of rawdetail_v2.compute keeping every step, and summarises the
                T64 tiles (compute's `_tile` arrays).
content_classes share of 32-px plane cells by content: edge, texture, bokeh (smooth defocus), featureless.
window_features signal level, flatness, edge measure and content classes of v3feat.
all_columns     all of the above for one prepared bundle.

Column names carry the prefix of the source: v1_* from field/rawfeat.py, v2_* from rawdetail_v2.py, the rest from
v3feat.py (sig_*, flat*, ed_*, cls_*).
"""

import math

import numpy as np

import v3feat as V

M1_REF, M1_B2 = (
    (3, 4, 5, 6),
    tuple(range(11, 19)),
)  # documented bands of rawdetail_v2 (fine bin k covers 0.0125 * (k + 1) to 0.0125 * (k + 2))
EDGE_CELL_MIN = 12  # ridge pixels a 32-px cell needs to count as an edge cell (a line across the cell is about 32)


def content_classes(fl, ed):
    """share of the 32-px plane cells by content: edge (>= EDGE_CELL_MIN edge ridge pixels), else texture (common G1 / G2 high-band
    energy), else bokeh (mid-band energy only: smooth defocus), else featureless (flat in both bands) -> dict cls_*"""
    z, zm, ridge = fl['_z'], fl['_zm'], ed.get('_ridge')
    ny, nx = z.shape
    c = V.CELL
    if ridge is None:
        rc = np.zeros((ny, nx))
    else:
        rc = ridge[: ny * c, : nx * c].reshape(ny, c, nx, c).sum((1, 3))
    edge = rc >= EDGE_CELL_MIN
    tex = ~edge & (z >= V.FLAT_Z)
    bok = ~edge & ~tex & (zm >= V.FLAT_Z)
    fl0 = ~edge & ~tex & ~bok
    return dict(cls_edge=float(edge.mean()), cls_texture=float(tex.mean()), cls_bokeh=float(bok.mean()), cls_featureless=float(fl0.mean()))  # fmt: skip


def window_features(win, ph, origin, black, obv, a_frame, a_pool, want_edges=False):
    """the new columns of one window: signal level (with the frame gain), flatness, the edge measure (with the pooled
    gain a_pool, as v2 does) and the content classes -> flat dict"""
    import rawdetail_v2 as R

    offs = R.plane_offsets(ph, origin)
    pl, _ = R.split(win, offs, black)
    g1, g2 = pl[1], pl[2]
    out = {}
    out.update(V.signal_level(g1, g2, a_frame))
    fl = V.flatness(g1, g2, want_z=True)
    a_use = a_pool if a_pool and np.isfinite(a_pool) else a_frame
    ed = V.edge_measure(g1, g2, a_use, obv[1], obv[2], want_edges=want_edges, want_mask=True)
    out.update({k: v for k, v in fl.items() if not k.startswith('_')})
    out.update({k: v for k, v in ed.items() if not k.startswith('_')})
    if fl.get('flat_cells'):
        out.update(content_classes(fl, ed))
    return out


def _q(x, qs=(25, 50, 75)):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if len(x) == 0:
        return [float('nan')] * len(qs)
    return [float(np.percentile(x, q)) for q in qs]


def v1_components(win, ph, black, obv, iso, origin, a_scale=1.0):
    """every intermediate of field/rawfeat.lum_features -> dict with the prefix v1_: per radial bin (10 bins of
    0.025 cyc/px) the cross sum x and cell count n, plane means and variances, the noise per plane (a(ISO) m +
    variance) x w24, the cross variance per cell vpb, band sums and sd, z, r2 before the shrink, the shrink pieces
    (data variance, data weight), the posterior"""
    from field import rawfeat as RF

    img = np.asarray(win)
    H, W = img.shape
    H -= H % 2
    W -= W % 2
    img = img[:H, :W]
    offs = RF.plane_offsets(ph, origin)
    blk = np.broadcast_to(np.asarray(black, np.float32), (4,))
    win_ = np.outer(np.hanning(H), np.hanning(W)).astype(np.float32)
    w24 = float((win_**2).sum()) / 4
    g = np.zeros((H, W), np.float32)
    rb = np.zeros((H, W), np.float32)
    means = []
    for k, (r, c) in enumerate(offs):
        p = img[r::2, c::2].astype(np.float32) - blk[k]
        m = float(p.mean())
        means.append(m)
        (g if k in (1, 2) else rb)[r::2, c::2] = p - m
    Fg = np.fft.rfft2(g * win_)
    Frb = np.fft.rfft2(rb * win_)
    idx, wt, sel = RF._bins(H, W)
    cross = (Fg.real * Frb.real + Fg.imag * Frb.imag)[sel]
    nb = len(RF.EDGES) - 1
    x = np.bincount(idx, weights=cross * wt, minlength=nb)
    n = np.bincount(idx, weights=wt, minlength=nb)
    a = RF.noise_a(iso, a_scale)
    nR, nG1, nG2, nB = ((a * max(m, 0.0) + v) * w24 for m, v in zip(means, obv))
    vpb = (nG1 + nG2) * (nR + nB)
    ref, b2 = list(RF.REF), list(RF.B2)
    s2, sr = float(x[b2].sum()), float(x[ref].sum())
    sdb2, sdref = math.sqrt(max(vpb * n[b2].sum(), 1e-9)), math.sqrt(max(vpb * n[ref].sum(), 1e-9))
    z2, zr = s2 / sdb2, sr / sdref
    r2 = float(np.log10(max(s2, 1e-3 * abs(sr)) / sr)) if sr > 0 else float('nan')
    v = (1 / max(z2, RF.Z_FLOOR) ** 2 + 1 / max(zr, RF.Z_FLOOR) ** 2) / np.log(10) ** 2
    rhat = r2 if np.isfinite(r2) else -3.0
    wd = (1 / v) / (1 / v + 1 / RF.PRIOR_VAR)
    post = float((rhat / v + RF.PRIOR_R / RF.PRIOR_VAR) / (1 / v + 1 / RF.PRIOR_VAR))
    o = dict(
        v1_H=H, v1_W=W, v1_a_iso=a, v1_w24=w24, v1_mean_R=means[0], v1_mean_G1=means[1], v1_mean_G2=means[2], v1_mean_B=means[3],
        v1_var_R=float(obv[0]), v1_var_G1=float(obv[1]), v1_var_G2=float(obv[2]), v1_var_B=float(obv[3]),
        v1_noise_R=nR, v1_noise_G1=nG1, v1_noise_G2=nG2, v1_noise_B=nB, v1_vpb=vpb,
        v1_S_REF=sr, v1_S_B2=s2, v1_sd_REF=sdref, v1_sd_B2=sdb2, v1_z_REF=zr, v1_z_B2=z2,
        v1_r2_raw=r2, v1_r2_hat=rhat, v1_var_r2=float(v), v1_w_data=float(wd), v1_prior=RF.PRIOR_R, v1_prior_var=RF.PRIOR_VAR,
        v1_post=post, v1_z2_log10=float(np.log10(max(z2, RF.Z_FLOOR))),
    )  # fmt: skip
    for k in range(nb):
        o[f'v1_bin{k}_x'] = float(x[k])
        o[f'v1_bin{k}_n'] = float(n[k])
    return o


def v2m1_columns(sx, n, n2, var0):
    """M1 variant of the v2 bands: the ones the rawdetail_v2 comments document (REF 0.05-0.10 = fine bins 3-6, B2 0.15-0.25 =
    bins 11-18); the shipped constants sit one fine bin higher. Same shrink and state rule, separate columns, v2 unchanged.
    Inputs are the per-bin cross sums, cell counts and per-cell noise variance of v2_components -> dict v2m1_*"""
    import rawdetail_v2 as R

    sR1, zR1, _ = R.zband(sx, n, n2, var0, M1_REF, R.HANN['ref'])
    sB1, zB1, _ = R.zband(sx, n, n2, var0, M1_B2, R.HANN['b2'])
    r21 = float(np.log10(max(sB1, 1e-3 * abs(sR1)) / sR1)) if sR1 > 0 else float('nan')
    v1m = (1 / max(zB1, R.Z_FLOOR) ** 2 + 1 / max(zR1, R.Z_FLOOR) ** 2) / np.log(10) ** 2
    if zR1 < R.Z_DET:
        post1 = R.PRIOR_R
    else:
        rh1 = r21 if np.isfinite(r21) else -3.0
        post1 = float((rh1 / v1m + R.PRIOR_R / R.PRIOR_VAR) / (1 / v1m + 1 / R.PRIOR_VAR))
    state = 'nodetail' if zR1 < R.Z_DET else ('detail' if zB1 >= R.Z_DET else 'lowsnr')
    return dict(v2m1_z_REF=zR1, v2m1_z_B2=zB1, v2m1_r2_raw=r21, v2m1_post=post1, v2m1_state=state)


def v2m1_only(b, a, nf):
    """v2m1_* columns of the prepared window b with the pooled noise (a, nf), without the rest of v2_components"""
    import rawdetail_v2 as R

    win, ph = b['win'], b['ph']
    offs = R.plane_offsets(ph, b.get('origin', (0, 0)))
    pl, means = R.split(win, offs, b['black'])
    obv = list(b['obv'])
    a_used = a if a is not None and np.isfinite(a) else b.get('a_frame', float('nan'))
    nfv = R.noise_nf(nf if nf is not None and np.isfinite(nf) else b.get('nf_frame', float('nan')))
    sp = R.g1g2_spectrum(pl[1] - means[1], pl[2] - means[2], offs)
    sx, n, n2 = R.fine_sums(sp)
    N1 = R._nvar(a_used, means[1], obv[1]) * sp['e1'] * R._nf_of_f(R.FC, nfv)
    N2 = R._nvar(a_used, means[2], obv[2]) * sp['e2'] * R._nf_of_f(R.FC, nfv)
    return v2m1_columns(sx, n, n2, N1 * N2 / 2)


def v2_components(b, o, a, nf):
    """every intermediate of rawdetail_v2.compute for the prepared window b (win, origin, ...) and its output o ->
    dict with the prefix v2_: noise (a, nf, b1, b2, plane means), per fine bin (19 bins of 0.0125 cyc/px) the cross
    sum sx, cell counts n and n2 and the per-cell noise power of each plane N1, N2, band sums and their sd, z, r2
    before the shrink, the shrink pieces, the state and its reason, the T64 tile summaries (zt of all tiles, r2 and zt
    of the selected tiles: q25, median, q75, max, counts) and the blur-fit pieces"""
    import rawdetail_v2 as R

    win, ph = b['win'], b['ph']
    origin = b.get('origin', (0, 0))
    offs = R.plane_offsets(ph, origin)
    pl, means = R.split(win, offs, b['black'])
    obv = list(b['obv'])
    b1, b2 = obv[1], obv[2]
    a_used = a if a is not None and np.isfinite(a) else b.get('a_frame', float('nan'))
    nfv = R.noise_nf(nf if nf is not None and np.isfinite(nf) else b.get('nf_frame', float('nan')))
    g1, g2 = pl[1] - means[1], pl[2] - means[2]
    sp = R.g1g2_spectrum(g1, g2, offs)
    sx, n, n2 = R.fine_sums(sp)
    N1 = R._nvar(a_used, means[1], b1) * sp['e1'] * R._nf_of_f(R.FC, nfv)
    N2 = R._nvar(a_used, means[2], b2) * sp['e2'] * R._nf_of_f(R.FC, nfv)
    var0 = N1 * N2 / 2
    sR, zR, sdR = R.zband(sx, n, n2, var0, R.REF_BINS, R.HANN['ref'])
    sB, zB, sdB = R.zband(sx, n, n2, var0, R.B2_BINS, R.HANN['b2'])
    r2 = float(np.log10(max(sB, 1e-3 * abs(sR)) / sR)) if sR > 0 else float('nan')
    if zR < R.Z_DET:
        reason = 'z_REF < Z_DET: no detail in the reference band'
    elif zB >= R.Z_DET:
        reason = 'z_REF and z_B2 >= Z_DET'
    else:
        reason = 'z_REF ok, z_B2 < Z_DET: band 2 below the noise'
    v = (1 / max(zB, R.Z_FLOOR) ** 2 + 1 / max(zR, R.Z_FLOOR) ** 2) / np.log(10) ** 2
    rhat = r2 if np.isfinite(r2) else -3.0
    c = dict(
        v2_a_used=float(a_used), v2_nf=float(nfv), v2_b1=float(b1), v2_b2=float(b2), v2_mean_G1=means[1], v2_mean_G2=means[2],
        v2_e1=sp['e1'], v2_e2=sp['e2'], v2_S_REF=sR, v2_S_B2=sB, v2_sd_REF=sdR, v2_sd_B2=sdB, v2_z_REF=zR, v2_z_B2=zB,
        v2_r2_raw=r2, v2_r2_hat=rhat, v2_var_r2=float(v), v2_w_data=float((1 / v) / (1 / v + 1 / R.PRIOR_VAR)),
        v2_prior=R.PRIOR_R, v2_prior_var=R.PRIOR_VAR, v2_state=o['state'], v2_state_reason=reason,
        v2_post=o['r2post_v2'], v2_post_sd=o['r2post_v2_sd'], v2_r2_ub=o['r2_ub'],
    )  # fmt: skip
    c.update(v2m1_columns(sx, n, n2, var0))
    for k in range(len(sx)):
        c[f'v2_bin{k:02d}_sx'] = float(sx[k])
        c[f'v2_bin{k:02d}_n'] = float(n[k])
        c[f'v2_bin{k:02d}_n2'] = float(n2[k])
        c[f'v2_bin{k:02d}_N1'] = float(N1[k])
        c[f'v2_bin{k:02d}_N2'] = float(N2[k])
    tl = o.get('_tile')
    if tl is not None:
        zt, ch, cr = tl['zt'], tl['c_hi'], tl['c_ref']
        sel = zt > R.TILE_Z_SEL
        crs = np.maximum(cr, 1e-30)
        r2t = np.log10(np.maximum(ch, 1e-3 * crs) / crs)
        for nm, arr in (('zt_all', zt), ('r2_sel', r2t[sel]), ('zt_sel', zt[sel])):
            q = _q(arr)
            c[f'v2_tile_{nm}_q25'], c[f'v2_tile_{nm}_med'], c[f'v2_tile_{nm}_q75'] = q
            c[f'v2_tile_{nm}_max'] = float(np.max(arr)) if len(arr) else float('nan')
        c.update(
            v2_tile_n_total=int(len(zt)), v2_tile_n_sel=int(sel.sum()), v2_tile_sel_share=float(sel.mean()) if len(zt) else float('nan'),
            v2_tile_z_sel_thr=R.TILE_Z_SEL, v2_tile_sum_ref=float(cr[sel].sum()) if sel.any() else float('nan'),
            v2_tile_sum_hi=float(ch[sel].sum()) if sel.any() else float('nan'),
        )  # fmt: skip
    f_dens = np.zeros(len(R.FC))
    f_var = np.zeros(len(R.FC))
    if b.get('strip') is not None:
        sf = R.strip_floor(b['strip'], ph, b.get('strip_origin', origin), b['black'], obv)
        if sf is not None:
            scale = math.sqrt(sp['e1'] * sp['e2'])
            f_dens, f_var = sf[0] * scale, sf[1] * scale * scale
    Cb = sx / np.maximum(n, 1)
    s2m = R.sys_mtf2(R.FC, b.get('pitch_um'), b.get('fnum'))
    fit = R._fit_sigma(Cb, n, n2, R.FC, s2m, N1, N2, R.HANN['fine'] ** 2, f_dens, f_var)
    zg = list(R.Z_HI_BINS)
    c.update(
        v2_fit_sigma=fit['sigma'], v2_fit_lo=fit['lo'], v2_fit_hi=fit['hi'], v2_fit_beta=fit['beta'], v2_fit_infl=fit['infl'],
        v2_fit_at_edge=bool(fit['at_edge']), v2_fit_width=fit['hi'] - fit['lo'], v2_floor_mean_hi=float(f_dens[zg].mean()),
        v2_floor_sd_hi=float(math.sqrt(f_var[zg].sum())) / len(zg), v2_z_hi=o['raw_z_hi'], v2_sigma_state=o['raw_sigma_state'],
        v2_sigma_gate_z=R.SIGMA_GATE_Z, v2_sigma_max_width=R.SIGMA_MAX_WIDTH,
    )  # fmt: skip
    return c


def all_columns(sb, a_pool, nf_pool):
    """rawdetail_v2.compute on bundle sb with the pooled noise, then the v1 and v2 intermediates and the new window
    columns -> (flat dict of intermediates and new columns, compute output with the tile arrays)"""
    import rawdetail_v2 as R

    o = R.compute(sb, a=a_pool, nf=nf_pool)
    org = sb.get('origin', (0, 0))
    out = {}
    out.update(v1_components(sb['win'], sb['ph'], sb['black'], sb['obv'], sb['iso'], org))
    out.update(v2_components(sb, o, a_pool, nf_pool))
    out.update(window_features(sb['win'], sb['ph'], org, sb['black'], sb['obv'], sb['a_frame'], a_pool))
    return out, o
