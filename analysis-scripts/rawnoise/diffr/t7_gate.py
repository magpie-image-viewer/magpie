# THROWAWAY spike code (diffraction T7, Noise Gate trigger, 2026-10-07). Not runtime. numpy only.
"""T7 of the diffraction plan: a second Noise Gate trigger from the diffraction loss of the JPEG detail SNR.

Question. The gate (field/rawgate.py, GATE_V g5) turns the RAW features on when the JPEG noise fa_sn reaches the
threshold T (2.3 for the park1 shoot: ratio 1, ANCHOR_T). Diffraction scales the band energy behind the JPEG detail SNR
hf_snr by <D^2>_DoG (dog_mean_sq below: the diffraction MTF^2 over the G0.5 - G1 band of the library's hf_snr),
so the same SNR could be reached by more noise. Forms (a gated-off frame is shown with J5, a gated-on frame with the
merged Fusion model, both frozen, both on the Diffraction-Corrected inputs of the runtime = the 'abs-frozen' variant of T4):
  A  sn_eff = fa_sn / sqrt(<D^2>_DoG) >= T      (noise sigma that gives the same band SNR)
  B  sn_eff = fa_sn / <D^2>_DoG >= T
  C  the g5 rule, or (N_eff >= 10 and ISO >= 3200)   (the plan's plain rule)
  g5 fa_sn >= T (the baseline). A frame without aperture terms keeps the g5 rule in every form.
Reports (burst bootstrap 2000 resamples, seed of v3lib): frames that switch to RAW, AUC of the shown reading and paired
differences against g5, pooled / ISO band / N band / the cell N>=10 and ISO >= 3200, purity and reach at the shown reading
>= 0.9 for N>=10. Labels: the user's HUMAN grades, the copy 2026-10-07 where it has a grade for the frame (rerates), the
grade of merged_v2.csv otherwise. Output: $DIFFR_OUT/t7_gate.md. Usage: t7_gate.py"""

import csv
import os
import time

import numpy as np

import dlib as DL
import v3lib as L
from t2_jpeg import weights
from t4_fusion import abs_inputs, level_stats

from field import diffraction

say = DL.say
T = 2.3  # ANCHOR_T; the park1 setting has ratio 1 (calibration gives 2.3)
LABELS = os.path.join(L.RN, 'labels', 'ratings_user_2026-10-07.csv')
FORMS = ['g5', 'A', 'B', 'C']
LEVEL = 0.9


def dog_mean_sq(n_eff, pitch_um):
    """<D^2>_DoG: mean of the polychromatic diffraction MTF^2 over the band of the library's JPEG detail SNR (hf_snr,
    sharplib kernels_impl.inl): the difference of Gaussians G0.5 - G1 of the full-size luminance, weighted by its power
    response |H|^2 and the ring circumference (flat scene spectrum), 0 to 0.5 cycles per sensor px"""
    f = np.linspace(1e-4, 0.5, 501)
    w = (np.exp(-2 * np.pi**2 * 0.25 * f * f) - np.exp(-2 * np.pi**2 * f * f)) ** 2 * f
    return float(np.sum(diffraction.mtf_poly(f, n_eff, pitch_um) ** 2 * w) / np.sum(w))


def regrade(D):
    """y_a from the label copy where it has a grade for the path, else the stored grade -> (y, rows changed, rows from the copy)"""
    lab = {}
    for r in csv.DictReader(open(LABELS)):
        if r['grade']:
            lab[r['path']] = r['grade']
    g = np.array([lab.get(p, d) for p, d in zip(D['path'], D['grade'])])
    changed = int((g != D['grade']).sum())
    return (g == 'sharp').astype(float), changed, int(sum(p in lab for p in D['path']))


def main():
    t_start = time.time()
    D = DL.load()
    y, changed, in_copy = regrade(D)
    n, iso, grp, sn = D['fnum'], D['iso'], D['group'], D['fa_sn']
    n_eff, pitch = D['n_eff'], D['pitch_um']
    N = len(y)
    d2 = DL.per_unique(dog_mean_sq, n_eff, pitch)
    has = np.isfinite(d2)
    A = abs_inputs(D)
    z2 = D['lum_z2_log10']
    j5 = DL.j5_logit(A['fa_p'], A['tile75'])
    fus = DL.fusion_logit(A['fa_p'], A['tile75'], A['r2post'], z2, sn)
    gate = {'g5': sn >= T}
    with np.errstate(invalid='ignore', divide='ignore'):
        gate['A'] = np.where(has, sn / np.sqrt(d2), sn) >= T
        gate['B'] = np.where(has, sn / d2, sn) >= T
    gate['C'] = gate['g5'] | (has & (n_eff >= 10) & (iso >= 3200))
    shown = {k: DL.sigmoid(np.where(g, fus, j5)) for k, g in gate.items()}
    p_jpeg, p_raw = DL.sigmoid(j5), DL.sigmoid(fus)
    RS = L.resamples(grp, DL.NB)
    W = weights(RS, N)
    sharp, soft = y == 1, y == 0

    say(f'# T7: Noise Gate diffraction trigger, {DL.NB} burst resamples, seed {L.SEED}')
    say()
    say(
        f'Frames {N} (graded sharp {int(y.sum())}, not sharp {int((1 - y).sum())}), bursts {len(np.unique(grp))}. '
        f'Labels: user HUMAN grades; the copy has a grade for {in_copy} of the frames, {changed} differ from the stored grade '
        f'(rerates); the other {N - in_copy} keep the stored grade (lsrc v1). Threshold T = {T}.'
    )
    say(
        f'Rows without finite RAW features in the table: lum_r2post {int((~np.isfinite(D["lum_r2post"])).sum())}, '
        f'lum_z2_log10 {int((~np.isfinite(z2)).sum())}; rows without aperture terms (g5 rule kept): {int((~has).sum())}. '
        f'Setting of the rows (style / sharpness / NR): '
        + '; '.join(
            f'{a} / {b} / {c}: {int(((D["style"] == a) & (D["sharpness"] == b) & (D["nr"] == c)).sum())}'
            for a, b, c in sorted(set(zip(D['style'], D['sharpness'], D['nr'])))
        )
    )
    say(
        f'Shown reading: Fusion (frozen merged5, abs-corrected inputs) when the gate is on, J5 (frozen, abs-corrected) when off.'
    )
    say(
        '<D^2>_DoG (flat scene spectrum, G0.5 - G1) median per N: '
        + ', '.join(f'f/{u:g} {np.median(d2[(n == u) & has]):.3f}' for u in np.unique(n))
    )
    say('fa_sn median per N: ' + ', '.join(f'f/{u:g} {np.median(sn[n == u]):.2f}' for u in np.unique(n)) + f' (T {T})')
    say(
        f'fa_sn minimum in the cell N>=10 & ISO>=3200: {sn[(n >= 10 - 1e-6) & (iso >= 3200)].min():.2f}; '
        f'rows below T in N>=10: {int(((n >= 10 - 1e-6) & (sn < T)).sum())}'
    )
    say()

    # ---- masks -------------------------------------------------------------------------------------------------------
    nb = dict(DL.N_BANDS)
    cell = (n >= 10 - 1e-6) & (iso >= 3200)
    masks = [('pooled', np.ones(N, bool))]
    masks += [(lab, ifn(iso)) for lab, ifn in DL.ISO_BANDS]
    masks += [(lab, f(n)) for lab, f in DL.N_BANDS]
    masks += [('N>=10 & ISO>=3200', cell)]
    masks += [(lab, mk) for lab, mk in DL.cells(n, iso) if lab.startswith('N>=10')]

    # ---- switches ----------------------------------------------------------------------------------------------------
    say('## Frames that switch to RAW (gate off under g5, on under the form) / frames in the set / gated on under g5')
    say()
    say(
        '| set | rows | g5 on | '
        + ' | '.join(f'{k} switch' for k in FORMS[1:])
        + ' | '
        + ' | '.join(f'{k} on' for k in FORMS[1:])
        + ' |'
    )
    say('|' + '---|' * (3 + 2 * (len(FORMS) - 1)))
    for lab, mk in masks:
        sw = [int((mk & gate[k] & ~gate['g5']).sum()) for k in FORMS[1:]]
        on = [int((mk & gate[k]).sum()) for k in FORMS[1:]]
        say(
            f'| {lab} | {int(mk.sum())} | {int((mk & gate["g5"]).sum())} | '
            + ' | '.join(map(str, sw))
            + ' | '
            + ' | '.join(map(str, on))
            + ' |'
        )
    say()
    say(
        'Switched frames graded sharp / not sharp, per form (all rows): '
        + '; '.join(
            f'{k}: {int((gate[k] & ~gate["g5"] & sharp).sum())} / {int((gate[k] & ~gate["g5"] & soft).sum())}'
            for k in FORMS[1:]
        )
    )
    say(
        f'Of the switched frames in the cell N>=10 & ISO>=3200 ({int(cell.sum())} rows, sharp {int((cell & sharp).sum())}), '
        'RAW reading better than the J5 one (graded sharp: higher p; not sharp: lower p): '
        + '; '.join(
            f'{k}: sharp {int((cell & gate[k] & ~gate["g5"] & sharp & (p_raw > p_jpeg)).sum())}/{int((cell & gate[k] & ~gate["g5"] & sharp).sum())}'
            f', not sharp {int((cell & gate[k] & ~gate["g5"] & soft & (p_raw < p_jpeg)).sum())}/{int((cell & gate[k] & ~gate["g5"] & soft).sum())}'
            for k in FORMS[1:]
        )
    )
    say()

    # ---- AUC ---------------------------------------------------------------------------------------------------------
    pairs = [(k, 'g5') for k in FORMS[1:]]
    t0 = time.time()
    st = {lab: L.cond_stats(shown, y, mk, RS, FORMS, pairs) for lab, mk in masks}
    st_pure = L.cond_stats(
        {'J5': p_jpeg, 'Fusion': p_raw, **shown}, y, np.ones(N, bool), RS, ['J5', 'Fusion', 'g5'], [('Fusion', 'J5')]
    )
    say(f'AUC bootstrap: {time.time() - t0:.1f} s')
    say()
    say('## AUC of the shown reading: value [CI]; rows (graded sharp / not sharp, bursts)')
    say()
    say('| set | rows | ' + ' | '.join(FORMS) + ' |')
    say('|' + '---|' * (2 + len(FORMS)))
    for lab, mk in masks:
        obs, cis, _ = st[lab]
        say(
            f'| {lab} | {int(mk.sum())} ({int((y[mk] == 1).sum())}/{int((y[mk] == 0).sum())}, {DL.bursts(grp, mk)}) | '
            + ' | '.join(L.f3(obs[k], *cis[k]) for k in FORMS)
            + ' |'
        )
    say()
    say('## AUC paired difference against g5 (same rows, burst bootstrap CI)')
    say()
    say('| set | ' + ' | '.join(FORMS[1:]) + ' |')
    say('|' + '---|' * len(FORMS))
    for lab, mk in masks:
        _, _, df = st[lab]
        say(f'| {lab} | ' + ' | '.join(DL.fmt(*df[(k, 'g5')], sign=True) for k in FORMS[1:]) + ' |')
    say()
    o = st_pure[0]
    say(
        f'Reference, pooled: AUC of J5 alone {o["J5"]:.3f}, of Fusion alone {o["Fusion"]:.3f} (paired Fusion - J5 {DL.fmt(*st_pure[2][("Fusion", "J5")], sign=True)}).'
    )
    say()

    # ---- purity and reach ----------------------------------------------------------------------------------------------
    lv = {k: shown[k] >= LEVEL for k in FORMS}
    rows = [
        ('N>=10 (all ISO)', nb['N>=10'](n)),
        ('N>=10 & ISO>=3200', cell),
        ('pooled', np.ones(N, bool)),
    ]
    for kind, ix in (('Reach: share of graded-sharp frames', 0), ('Purity: share graded not sharp among frames', 1)):
        say(f'## {kind} at shown reading >= {LEVEL} (value [CI] (n); change against g5 in the second line)')
        say()
        say('| set | ' + ' | '.join(FORMS) + ' |')
        say('|' + '---|' * (1 + len(FORMS)))
        for lab, mk in rows:
            base = level_stats(W, mk, lv['g5'], sharp, soft)[ix]
            cells = []
            for k in FORMS:
                ov, dv, c = level_stats(W, mk, lv[k], sharp, soft)[ix]
                s = f'{DL.fmt(ov, *DL.ci(dv), d=2)} (n {c})'
                if k != 'g5':
                    s += f'; {DL.fmt(ov - base[0], *DL.ci(dv - base[1]), d=2, sign=True)}'
                cells.append(s)
            say(f'| {lab} | ' + ' | '.join(cells) + ' |')
        say()

    # ---- pick rule ---------------------------------------------------------------------------------------------------
    say('## Pick rule: the largest paired gain in N>=10 whose pooled paired difference has CI lower bound >= -0.005')
    say()
    best = None
    for k in FORMS[1:]:
        g10 = st['N>=10'][2][(k, 'g5')]
        gcell = st['N>=10 & ISO>=3200'][2][(k, 'g5')]
        gp = st['pooled'][2][(k, 'g5')]
        ok = np.isfinite(gp[1]) and gp[1] >= -0.005
        say(
            f'- {k}: N>=10 {DL.fmt(*g10, sign=True)}; cell N>=10 & ISO>=3200 {DL.fmt(*gcell, sign=True)}; '
            f'pooled {DL.fmt(*gp, sign=True)}; pooled lower bound >= -0.005: {"yes" if ok else "NO"}; '
            f'N>=10 gain > 0: {"yes" if g10[0] > 0 else "no"}'
        )
        if ok and g10[0] > 0 and (best is None or g10[0] > best[1]):
            best = (k, g10[0])
    say()
    say(f'Picked: {best[0] if best else "none (nothing gains)"}')
    say(f'Total {time.time() - t_start:.0f} s')
    DL.save('t7_gate.md')


if __name__ == '__main__':
    main()
