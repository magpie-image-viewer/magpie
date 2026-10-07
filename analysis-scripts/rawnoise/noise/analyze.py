# THROWAWAY spike code (per-frame noise model validation, 2026-10-07). Not runtime. numpy only.
"""Steps 2-5: agreement with the v2 a_frame (design 3.2), the fallback chain on the 854 set, v1 and Fusion recomputed
with the per-frame a, the Fusion refits (leave-one-burst-out), AUC / purity / reach tables, kill criterion 3.5.

Inputs: $NOISE_OUT/frames854.csv (frames854.py), the 854 table of dlib.load(), labels: the user's HUMAN grades from the
label copy (t7_gate.regrade: the copy where it has a grade, else the stored grade). Offline v1: the Dark Strip variance of
each plane is recovered from the stored noise terms (noise / w24 - a_old max(mean, 0)), the cross-spectrum noise vpb is
rebuilt with the new a, the stored detection SNRs are rescaled by sqrt(vpb_old / vpb_new); r2 does not depend on a. The
posterior is rawfeat.posterior with the Diffraction Correction shift delta_r2 (as the runtime). Frozen scores use the
merged MAIN coefficients; refits are the t4_fusion form (LOBO, ISO >= 1600 fit rows, all rows scored).
Output: $NOISE_OUT/analysis.md. Usage: analyze.py"""

import csv
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'diffr'))
import chain as CH  # noqa: E402
import dlib as DL  # noqa: E402
import frames854 as F  # noqa: E402
import t7_gate as T7  # noqa: E402
import v3lib as L  # noqa: E402
from t2_jpeg import weights  # noqa: E402
from t4_fusion import abs_inputs, level_stats, lobo_fus  # noqa: E402

from field import merged, rawfeat  # noqa: E402

say = DL.say
K_REF = 2.633  # the v2 spike's a / kISO at ISO >= 500 (design 3.2)


def q(v, ps=(5, 25, 50, 75, 95)):
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    return ' / '.join(f'{np.percentile(v, p):.3f}' for p in ps) if len(v) else 'n/a'


def v1_tot(r2post, z2log, sn):
    """the RAW terms of merged.MAIN only (v1_tot of readings.v1), vectorised"""
    M = merged.MAIN
    Ln = np.clip(np.log2(np.maximum(sn, 1e-6) / M['s0']), M['lo'], M['hi'])
    s = np.zeros(len(sn))
    for (k, w, wl, med, mu, sd), x in zip(M['terms'], (None, None, r2post, z2log)):
        if x is not None:
            s = s + (w + wl * Ln) * DL.zcol(x, med, mu, sd)
    return s


def main():
    t_start = time.time()
    D = DL.load()
    y, changed, in_copy = T7.regrade(D)
    D['y_a'] = y
    N = len(y)
    path, iso, grp, sn, n_f = D['path'], D['iso'], D['group'], D['fa_sn'], D['fnum']
    fr = {r['path']: r for r in csv.DictReader(open(os.path.join(F.OUT, 'frames854.csv')))}
    miss = [p for p in path if p not in fr]
    fc = lambda k: np.array([L.fnum(fr[p][k]) if p in fr else np.nan for p in path])
    a_new, a_se, nbins = fc('a'), fc('a_se'), fc('n_bins')
    a_one = fc('a_one')
    f2 = {r['key']: r for r in csv.DictReader(open(os.path.join(L.RN, 'merged854', 'feat854.csv')))}
    a_v2 = np.array([L.fnum(f2[p].get('a_frame')) if p in f2 else np.nan for p in path])
    f3 = {r['path']: r for r in csv.DictReader(open(os.path.join(L.V3, 'feat854_v3.csv')))}
    g3 = lambda k: np.array([L.fnum(f3[p].get(k)) for p in path])
    a_leg = g3('v1_a_iso')
    RS = L.resamples(grp, DL.NB)
    W = weights(RS, N)
    sharp, soft = y == 1, y == 0

    say(f'# Per-frame noise model spike: validation on the 854 set, {DL.NB} burst resamples, seed {L.SEED}')
    say()
    say(
        f'Frames {N} (graded sharp {int(y.sum())}, not sharp {int((1 - y).sum())}), bursts {len(np.unique(grp))}. Labels: user '
        f'HUMAN grades; the label copy has a grade for {in_copy} frames ({changed} differ from the stored grade, rerates), '
        f'the other {N - in_copy} keep the stored grade. Estimator rows missing: {len(miss)}.'
    )
    say(
        'The estimator reads the band the RAW path reads (rawfeat.band_rows around the AF window, 640 rows or more; the '
        'prototype used 1024) with the AF window +-64 sensor px left out.'
    )
    say()

    # ---- 3.2 agreement ----------------------------------------------------------------------------------------------
    ok = np.isfinite(a_new) & np.isfinite(a_v2) & (a_v2 > 0)
    ratio = a_new / a_v2
    say('## 3.2 R5 Mark II agreement')
    say()
    say(
        f'a_new / v2 a_frame over {int(ok.sum())} frames: median {np.median(ratio[ok]):.4f}; share within +-10 %: {np.mean(np.abs(ratio[ok] - 1) <= 0.10) * 100:.1f} %; share within +-5 %: {np.mean(np.abs(ratio[ok] - 1) <= 0.05) * 100:.1f} %; p5 / p25 / p50 / p75 / p95: {q(ratio[ok])}'
    )
    say()
    say(
        'Per ISO key (frames, median a_new / a_v2, share outside +-10 %, a_new / (2.633 ISO/1000) median, NOISE_A / a_new median, one-direction a / a median, pooled a_new median):'
    )
    for k in np.unique(iso):
        m = ok & (iso == k)
        if not m.any():
            continue
        kk = a_new[m] / (K_REF * k / 1000)
        na = np.array([rawfeat.noise_a(k)]) / a_new[m]
        say(
            f'- ISO {k:.0f}: {int(m.sum())} frames; a_new/a_v2 {np.median(ratio[m]):.3f}; outside +-10 %: {np.mean(np.abs(ratio[m] - 1) > 0.10) * 100:.0f} %; '
            f'a_new/(2.633 ISO/1000) {np.median(kk):.3f}; NOISE_A/a_new {np.median(na):.3f}; a_one/a {np.nanmedian(a_one[m] / a_new[m]):.3f}; a_new {np.median(a_new[m]):.2f}'
        )
    hi5 = ok & (iso >= 500)
    kk = a_new[hi5] / (K_REF * iso[hi5] / 1000)
    say()
    say(
        f'a_new / (2.633 ISO/1000) at ISO >= 500: {int(hi5.sum())} frames, median {np.median(kk):.4f}, p5 / p25 / p50 / p75 / p95 {q(kk)}'
    )
    c1 = 0.95 <= np.median(ratio[ok]) <= 1.05
    c2 = np.mean(np.abs(ratio[ok] - 1) > 0.10) <= 0.10
    c3 = 0.93 <= np.median(kk) <= 1.07
    say(
        f'3.2 conditions: median in [0.95, 1.05] {c1}; at most 10 % outside +-10 % {c2}; k median in [0.93, 1.07] {c3} -> {"PASS" if c1 and c2 and c3 else "FAIL (stop and debug)"}'
    )
    say(
        f'Estimator fields: median se / a {np.nanmedian(a_se[ok] / a_new[ok]):.3f}; median bins {np.nanmedian(nbins):.0f}; q10 over q25 ratio against pure noise (1 = clean) median {np.nanmedian(fc("contam")):.3f}'
    )
    say()

    # ---- chain -------------------------------------------------------------------------------------------------------
    mw = np.maximum(0.5 * (g3('v1_mean_G1') + g3('v1_mean_G2')), 0.0)
    bG = 0.5 * (fc('bG1') + fc('bG2'))
    model = np.array([fr[p]['model'] if p in fr else '?' for p in path])
    shut = np.array([fr[p]['shutter'] if p in fr else '' for p in path])
    nbits = fc('nbits')
    folders = np.array([os.path.dirname(p) for p in path])

    def run_chain(shutter_in_key):
        au, st = np.full(N, np.nan), np.zeros(N, int)
        for d in np.unique(folders):
            ix = np.where(folders == d)[0]
            rows = [
                dict(
                    iso=iso[i],
                    model=model[i],
                    shutter=shut[i],
                    nbits=nbits[i],
                    a=a_new[i],
                    a_se=a_se[i],
                    n_bins=nbins[i],
                    bG=bG[i],
                    m_w=mw[i],
                )
                for i in ix
            ]
            u, s = CH.apply(rows, shutter_in_key, rawfeat.noise_a)
            au[ix], st[ix] = u, s
        return au, st

    a_used, step = run_chain(False)
    a_used_s, step_s = run_chain(True)
    say('## Fallback chain on the 854 set (per folder, as a viewer folder)')
    say()
    say('Steps: ' + ', '.join(f'step {k}: {int((step == k).sum())}' for k in range(1, 6)))
    for lo, hi, lab in (
        (0, 800, 'ISO < 800'),
        (800, 1600, '800 <= ISO < 1600'),
        (1600, 5001, '1600 - 5000'),
        (5001, 1e9, '>= 6400'),
    ):
        m = (iso >= lo) & (iso < hi)
        say(
            f'- {lab}: {int(m.sum())} frames; '
            + ', '.join(f'step {k}: {int(((step == k) & m).sum())}' for k in range(1, 6))
        )
    say(
        f'a_used / a_v2 (all rows): median {np.nanmedian(a_used / a_v2):.3f}; a_used / a_new where step 1 is 1 by construction; step 2-3 rows: a_used / a_new median {np.nanmedian((a_used / a_new)[step > 1]):.3f}'
    )
    say()
    say('### Pool key finding (shutter mode in the key)')
    say()
    say(
        f'Shutter mode values among the frames: '
        + ', '.join(f'{s or "none"}: {int((shut == s).sum())}' for s in np.unique(shut))
    )
    say(
        f'Steps with the shutter in the key: ' + ', '.join(f'step {k}: {int((step_s == k).sum())}' for k in range(1, 6))
    )
    dif = np.abs(a_used_s / a_used - 1)
    say(
        f'a_used with / without the shutter in the key: rows that differ {int((dif > 1e-9).sum())}, max |ratio - 1| {np.nanmax(dif):.4f}'
    )
    out = np.where((iso == 12800) & ok)[0]
    if len(out):
        rr = a_new[out] / a_v2[out]
        say(
            f'ISO 12800 frames: a_new / a_v2 min {rr.min():.3f}, max {rr.max():.3f}; frame with the largest |ratio - 1|: {os.path.basename(path[out[np.argmax(np.abs(rr - 1))]])} ratio {rr[np.argmax(np.abs(rr - 1))]:.3f}, shutter {shut[out[np.argmax(np.abs(rr - 1))]] or "none"}'
        )
        for s in np.unique(shut[out]):
            m = out[shut[out] == s]
            say(
                f'  ISO 12800, shutter {s or "none"}: {len(m)} frames, a_new median {np.median(a_new[m]):.2f}, a_new / (2.633 ISO/1000) {np.median(a_new[m] / (K_REF * 12.8)):.3f}'
            )
    say()

    # ---- offline v1 --------------------------------------------------------------------------------------------------
    w24 = g3('v1_w24')
    mean = {k: g3(f'v1_mean_{k}') for k in ('R', 'G1', 'G2', 'B')}
    noise = {k: g3(f'v1_noise_{k}') for k in ('R', 'G1', 'G2', 'B')}
    obv = {k: noise[k] / w24 - a_leg * np.maximum(mean[k], 0) for k in noise}

    def vpb_of(a):
        n = {k: (a * np.maximum(mean[k], 0) + obv[k]) * w24 for k in mean}
        return (n['G1'] + n['G2']) * (n['R'] + n['B'])

    vpb_leg, vpb_new = vpb_of(a_leg), vpb_of(a_used)
    say('## Offline v1 recompute')
    say()
    say(
        f'Check: rebuilt vpb with the legacy a vs stored v1_vpb: max |ratio - 1| {np.nanmax(np.abs(vpb_leg / g3("v1_vpb") - 1)):.2e}'
    )
    s = np.sqrt(vpb_leg / vpb_new)
    z_b2, z_ref, r2 = g3('v1_z_B2'), g3('v1_z_REF'), g3('v1_r2_raw')
    delta = D['delta_r2']

    def post(zb, zr, shift):
        return np.array([rawfeat.posterior(r, a, b, d) for r, a, b, d in zip(r2, zb, zr, shift)])

    r2p_leg = post(z_b2, z_ref, delta)
    r2p_new = post(z_b2 * s, z_ref * s, delta)
    z2l_leg = np.log10(np.maximum(z_b2, rawfeat.Z_FLOOR))
    z2l_new = np.log10(np.maximum(z_b2 * s, rawfeat.Z_FLOOR))
    A = abs_inputs(D)
    chk = np.nanmax(np.abs(post(z_b2, z_ref, np.zeros(N)) - D['lum_r2post']))
    say(
        f'Check: recomputed legacy lum_r2post (no shift) vs stored: max |diff| {chk:.2e}; with the Diffraction shift vs t4_fusion abs_inputs r2post: max |diff| {np.nanmax(np.abs(r2p_leg - A["r2post"])):.2e}; recomputed legacy lum_z2_log10 vs stored: max |diff| {np.nanmax(np.abs(z2l_leg - D["lum_z2_log10"])):.2e}'
    )
    say(f'z scale s = z_new / z_old = sqrt(vpb_old / vpb_new), p5 / p25 / p50 / p75 / p95 (all {q(s)}):')
    for lab, fn in DL.ISO_BANDS:
        m = fn(iso)
        say(
            f'- {lab} ({int(m.sum())}): s {q(s[m])}; a_used / NOISE_A median {np.nanmedian(a_used[m] / a_leg[m]):.3f}; r2post new - old median {np.nanmedian(r2p_new[m] - r2p_leg[m]):+.4f}; log10 z2 new - old median {np.nanmedian(z2l_new[m] - z2l_leg[m]):+.4f}'
        )
    say()

    # ---- scores ------------------------------------------------------------------------------------------------------
    fa_p, t75 = A['fa_p'], A['tile75']
    fitrows = iso >= 1600
    inp_leg = np.stack([fa_p, t75, r2p_leg, z2l_leg], 1)
    inp_new = np.stack([fa_p, t75, r2p_new, z2l_new], 1)
    none = np.zeros((N, 0))
    t0 = time.time()
    S = {}
    S['FZ'] = DL.sigmoid(DL.fusion_logit(fa_p, t75, r2p_leg, z2l_leg, sn))
    S['FZn'] = DL.sigmoid(DL.fusion_logit(fa_p, t75, r2p_new, z2l_new, sn))
    S['RL'] = DL.sigmoid(lobo_fus(inp_leg, none, sn, iso, y, grp, fitrows))
    S['RN'] = DL.sigmoid(lobo_fus(inp_new, none, sn, iso, y, grp, fitrows))
    S['V0'] = v1_tot(r2p_leg, z2l_leg, sn)
    S['Vn'] = v1_tot(r2p_new, z2l_new, sn)
    S['VRL'] = lobo_fus(np.stack([r2p_leg, z2l_leg], 1), none, sn, iso, y, grp, fitrows)
    S['VRN'] = lobo_fus(np.stack([r2p_new, z2l_new], 1), none, sn, iso, y, grp, fitrows)
    S['r2_old'], S['r2_new'], S['z2_old'], S['z2_new'] = r2p_leg, r2p_new, z2l_leg, z2l_new
    say(f'LOBO refits: {time.time() - t0:.0f} s')
    say()
    desc = {
        'FZ': 'frozen merged6, NOISE_A inputs (in-sample)',
        'FZn': 'frozen merged6, per-frame-a inputs',
        'RL': 'LOBO refit, NOISE_A inputs',
        'RN': 'LOBO refit, per-frame-a inputs',
        'V0': 'frozen v1_tot, NOISE_A',
        'Vn': 'frozen v1_tot, per-frame a',
        'VRL': 'LOBO refit v1 form, NOISE_A',
        'VRN': 'LOBO refit v1 form, per-frame a',
        'r2_old': 'lum_r2post NOISE_A',
        'r2_new': 'lum_r2post per-frame a',
        'z2_old': 'lum_z2_log10 NOISE_A',
        'z2_new': 'lum_z2_log10 per-frame a',
    }
    names = list(desc)
    pairs = [
        ('RN', 'FZ'),
        ('RN', 'RL'),
        ('FZn', 'FZ'),
        ('RL', 'FZ'),
        ('Vn', 'V0'),
        ('VRN', 'VRL'),
        ('VRN', 'V0'),
        ('r2_new', 'r2_old'),
        ('z2_new', 'z2_old'),
    ]
    strata = [('pooled', np.ones(N, bool))]
    strata += [(lab, fn(iso)) for lab, fn in DL.ISO_BANDS]
    strata += [(lab, fn(n_f)) for lab, fn in DL.N_BANDS]
    strata += DL.cells(n_f, iso)
    say('## AUC (higher = better, AUC [95 % CI] burst bootstrap, same rows within a stratum) and paired differences')
    say()
    res = {}
    for lab, mk in strata:
        obs, cis, dif = L.cond_stats(S, y, mk, RS, names, pairs)
        res[lab] = (obs, cis, dif, mk)
        say(f'### {lab}: {int(mk.sum())} frames, {int((mk & sharp).sum())} sharp, {DL.bursts(grp, mk)} bursts')
        say()
        for n_ in names:
            say(f'- {desc[n_]} [{n_}]: {L.f3(obs[n_], *cis[n_])}')
        for a, b in pairs:
            d = dif[(a, b)]
            say(f'- diff {a} - {b}: {DL.fmt(d[0], d[1], d[2], d=4, sign=True)}')
        say()

    # ---- purity and reach --------------------------------------------------------------------------------------------
    say(
        '## Purity and reach at level >= 0.9 (Fusion probability; purity = share graded not sharp among frames at the level, reach = share of graded-sharp frames at the level)'
    )
    say()
    for lab in ('pooled', 'N>=10', 'ISO <1600', 'ISO 1600-5000', 'ISO >=6400'):
        mk = res[lab][3]
        say(f'### {lab}')
        for k in ('FZ', 'FZn', 'RL', 'RN'):
            (ro, rd, rn_), (po, pd_, pn_) = level_stats(W, mk, S[k] >= 0.9, sharp, soft)
            say(
                f'- {desc[k]}: reach {DL.fmt(ro, *DL.ci(rd), d=3)} of {rn_} sharp; purity (not sharp) {DL.fmt(po, *DL.ci(pd_), d=3)} of {pn_} at level'
            )
        say()

    # ---- per-plane slopes --------------------------------------------------------------------------------------------
    gR, gB = fc('g_R'), fc('g_B')
    say('## Per-plane slopes (reported only; relative to green)')
    say()
    for lab, fn in DL.ISO_BANDS:
        m = fn(iso) & np.isfinite(gR)
        say(
            f'- {lab}: g_R median {np.nanmedian(gR[m]):.3f} (sd {np.nanstd(gR[m]):.3f}); g_B median {np.nanmedian(gB[m]):.3f} (sd {np.nanstd(gB[m]):.3f}); {int(m.sum())} frames'
        )
    say()

    # ---- kill criterion ----------------------------------------------------------------------------------------------
    say('## Kill criterion 3.5, applied literally')
    say()
    say(f'3.2: {"PASS" if c1 and c2 and c3 else "FAIL -> stop and debug"}')
    for ref in ('FZ', 'RL'):
        o, lo, hi = res['pooled'][2][('RN', ref)]
        band_up = [res[lab][2][('RN', ref)][2] for lab, _ in DL.ISO_BANDS]
        band_nm = [lab for lab, _ in DL.ISO_BANDS]
        r2d = [res[lab][2][('r2_new', 'r2_old')][0] for lab, _ in DL.ISO_BANDS]
        cond_pool = (lo >= -0.010) and (o >= -0.003)
        cond_band = all(not (u < 0) for u in band_up)  # a nan (one class only) is no violation
        cond_r2 = all(abs(d) <= 0.005 for d in r2d if np.isfinite(d))
        kill = hi < 0
        say(
            f'Fusion refit RN vs {ref} ({desc[ref]}): pooled {DL.fmt(o, lo, hi, d=4, sign=True)}; lower CI >= -0.010 and point >= -0.003: {cond_pool}'
        )
        say(
            '  ISO bands upper CI: '
            + ', '.join(f'{n_} {u:+.4f}' for n_, u in zip(band_nm, band_up))
            + f' -> none below 0: {cond_band}'
        )
        say(
            '  lum_r2post per band, AUC new - old: '
            + ', '.join(f'{n_} {d:+.4f}' for n_, d in zip(band_nm, r2d))
            + f' (nan: the band holds no not-sharp frame) -> all finite within +-0.005: {cond_r2}'
        )
        say(
            f'  -> {"KILL C1 (upper CI < 0)" if kill else ("ADOPT C1 with refit" if cond_pool and cond_band and cond_r2 else "neither adopt nor kill (an adopt condition fails, upper CI >= 0)")}'
        )
    o, lo, hi = res['pooled'][2][('VRN', 'V0')]
    say(
        f'v1 form (v1_tot) refit VRN vs frozen V0: pooled {DL.fmt(o, lo, hi, d=4, sign=True)}; VRN vs VRL: {DL.fmt(*res["pooled"][2][("VRN", "VRL")], d=4, sign=True)}'
    )
    say()
    say(f'Run time {time.time() - t_start:.0f} s')
    with open(os.path.join(F.OUT, 'analysis.md'), 'w') as f:
        f.write('\n'.join(DL.LINES) + '\n')


if __name__ == '__main__':
    main()
