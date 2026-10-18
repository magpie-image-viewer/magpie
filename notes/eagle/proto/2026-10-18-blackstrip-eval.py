#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-18). What swapping the Fusion Score's noise input Ln does on the owner's pairs.
"""usage: blackstrip-eval.py SCORES_JSON PICKS_DIR PAIRS_JSON VAL_AFBOX_JSON VAL_JSON FRAMES_U_CSV OUT_MD

Labels: the owner's pair picks (HUMAN, read with analysis-scripts/pairval/validate.py read_picks, exclusions applied); the
stage-B target u is the pair-fit blur of the R frames (field/pairs.py Bradley-Terry on the owner's picks and anchors, HUMAN
derived). No agent label.

Noise inputs (the value put in rb_sn; Ln = clip(log2(x / s0), lo, hi) as shipped):
  V0 rb_sn       the shipped input: library noise sigma of the region's RAW grey (Scoring Tone)
  V1 sn_pred     black-strip model at the region's own median signal (flat-box simulation, same units)
  V2 med rb_sn   burst median of rb_sn (one Ln per burst)
  V3 med sn_pred burst median of sn_pred
  V4 sn_ref      sensor state only: K * sqrt(a m_ref + b_G) / m_ref at m_ref = f_ref (white - black_G); f_ref the median of
                 m_G / (white - black_G) over all pair-crop frames, K the median of sn_pred / srel_G(m_G) (tone calibration)
  V5 no noise    rb_sn = s0 for every frame (Ln 0: the noise prior and the Ln interactions off)
Arms per input: 'no refit' (shipped stage A and B), 'B refit' (stage B least squares on the R frames with a pair-fit u,
se < 1: [1, Ln, C, med z_fa_tile75, med z_x_E], as merged12b; R pairs scored with the coefficients refitted without their
burst; H, C, P are outside the stage-B rows). Pair agreement per set and ISO band, burst bootstrap 2000 draws, paired against
V0 no-refit (the shipped merged12b) on the same pairs. Level shares on the validation-set AF boxes (no GD / BL there)."""

import csv
import importlib.util
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, REPO)
spec = importlib.util.spec_from_file_location(
    'validate', os.path.join(REPO, 'analysis-scripts', 'pairval', 'validate.py')
)
V = importlib.util.module_from_spec(spec)
spec.loader.exec_module(V)
from field import merged  # noqa: E402

S0 = merged.MAIN['s0']
SHIP_B = np.array([merged.STAGE_B[0], merged.STAGE_B[1], merged.STAGE_B[2], merged.STAGE_B[4], merged.STAGE_B[5]])
SHIP_K = merged.K_SLOPE
BANDS = V.BANDS
VARIANTS = ('V0 rb_sn', 'V1 sn_pred', 'V2 med rb_sn', 'V3 med sn_pred', 'V4 sn_ref', 'V5 no noise')


def feat(f):
    """merged inputs of one cached crop frame (validate cache columns)"""
    return dict(
        fa_p=f.get('fa_p'),
        fa_tile75=f.get('fa_tile75'),
        rb_sn=f.get('rb_sn'),
        es_n50=f.get('es_n50'),
        x_E=f.get('x_E'),
        gd_z=f.get('gd_z'),
        bl_rel=f.get('bl_rel'),
        airy=f.get('airy') or 0.0,
    )


def ok_num(x):
    return x is not None and isinstance(x, (int, float)) and math.isfinite(x) and x > 0


def calib(allm):
    """f_ref and K from all measured frames (dicts of the collector)"""
    fr, kk = [], []
    for m in allm:
        if 'err' in m or not ok_num(m.get('sn_pred')) or not ok_num(m.get('a')):
            continue
        mg = m['m'][1]
        full = m['white'] - m['black'][1]
        fr.append(mg / full)
        kk.append(m['sn_pred'] / (math.sqrt(m['a'] * mg + m['b'][1]) / mg))
    return float(np.median(fr)), float(np.median(kk))


def sn_ref(m, f_ref, K):
    if 'err' in m or not ok_num(m.get('a')):
        return None
    mr = f_ref * (m['white'] - m['black'][1])
    return K * math.sqrt(m['a'] * mr + m['b'][1]) / mr


def variant_values(fe, ms, v, f_ref, K):
    """the rb_sn values of variant v for one burst. fe: merged inputs (rb_sn shipped), ms: collector dicts (or None)"""
    rb = [f['rb_sn'] if ok_num(f['rb_sn']) else None for f in fe]
    sp = [m.get('sn_pred') if m and ok_num(m.get('sn_pred')) else None for m in ms]
    if v == 'V0 rb_sn':
        return rb
    if v == 'V5 no noise':
        return [S0 if r is not None else None for r in rb]
    if v == 'V1 sn_pred':
        return [s if (s is not None and r is not None) else None for s, r in zip(sp, rb)]
    if v == 'V2 med rb_sn':
        x = [r for r in rb if r is not None]
        mm = float(np.median(x)) if x else None
        return [mm if r is not None else None for r in rb]
    if v == 'V3 med sn_pred':
        x = [s for s, r in zip(sp, rb) if s is not None and r is not None]
        mm = float(np.median(x)) if x else None
        return [mm if r is not None else None for r in rb]
    if v == 'V4 sn_ref':
        x = [sn_ref(m, f_ref, K) if m else None for m in ms]
        return [s if (s is not None and r is not None) else None for s, r in zip(x, rb)]
    raise ValueError(v)


def uhat_burst(fe, cB):
    """u_hat of the main-model frames of one burst with stage-B coefficients cB (b0, bLn, bC, b_zt, b_zx) and the shipped
    stage A; None for frames with no rb_sn. Also returns the design rows"""
    idx = [i for i, f in enumerate(fe) if merged.which(f) == 'main']
    out, X = [None] * len(fe), [None] * len(fe)
    if not idx:
        return out, X
    P, L, Z, les = merged.phi_matrix([fe[i] for i in idx])
    D, med = merged.centre(P)
    C = D @ merged.STAGE_A
    for k, i in enumerate(idx):
        x = np.array([1.0, L[k], C[k], med[1], med[2]])
        X[i] = x
        out[i] = float(x @ cB)
    return out, X


def main():
    scores_json, picks_dir, pairs_json, val_afbox, val_json, fu_csv, out_md = sys.argv[1:8]
    cache = json.load(open(scores_json))
    meas = json.load(open(pairs_json))
    allm = [m for b in meas.values() for m in b.values()]
    f_ref, K = calib(allm)
    sets = {s: V.read_picks(os.path.join(picks_dir, s, 'picks.csv'), s) for s in ('H', 'C', 'P', 'R')}
    md = [
        '# Black-strip Ln on the owner pairs (eagle prototype 2026-10-18)',
        '',
        f'calibration: f_ref {f_ref:.5f} of (white - black), K {K:.2f}',
        '',
    ]

    # burst feature lists per variant
    bursts = {}
    for ck, e in cache.items():
        if ck not in meas:
            continue
        fe = [feat(f) for f in e['frames']]
        ms = [meas[ck].get(n) for n in e['names']]
        bursts[ck] = (e, fe, ms)

    # reproduction check: V0 with shipped coefficients against the cached logit_crop
    dev = []
    for ck, (e, fe, ms) in bursts.items():
        res = merged.burst_explain(fe)
        for f, r in zip(e['frames'], res):
            if r and f.get('logit_crop') is not None and r.get('logit') is not None:
                dev.append(abs(r['logit'] - f['logit_crop']))
    md += [
        f'reproduction of the cached logit_crop by merged.burst_explain: max |d| {max(dev):.2e} over {len(dev)} frames',
        '',
    ]

    # stage-B rows: R frames with a pair-fit u (se < 1)
    fu = {r['frame']: (float(r['u_log2']), float(r['se_log2']), int(r['item'])) for r in csv.DictReader(open(fu_csv))}

    def feats_v(ck, v):
        e, fe, ms = bursts[ck]
        vals = variant_values(fe, ms, v, f_ref, K)
        return [dict(f, rb_sn=x) for f, x in zip(fe, vals)]

    coefs = {}
    lobo = {}
    for v in VARIANTS:
        rows = []
        for ck in bursts:
            if not ck.startswith('R|'):
                continue
            e = bursts[ck][0]
            fv = feats_v(ck, v)
            _u, X = uhat_burst(fv, SHIP_B)
            for i, n in enumerate(e['names']):
                if n in fu and fu[n][1] < 1.0 and X[i] is not None:
                    rows.append((ck, X[i], fu[n][0]))
        Xm = np.array([r[1] for r in rows])
        u = np.array([r[2] for r in rows])
        bk = np.array([r[0] for r in rows])
        cB = np.linalg.lstsq(Xm, u, rcond=None)[0]
        uh = np.zeros(len(u))
        lob = {}
        for b in np.unique(bk):
            tr = bk != b
            c = np.linalg.lstsq(Xm[tr], u[tr], rcond=None)[0]
            lob[b] = c
            uh[bk == b] = Xm[bk == b] @ c
        s = float(np.sqrt(np.mean((uh - u) ** 2)))
        ship_uh = Xm @ SHIP_B
        coefs[v] = dict(cB=cB, s=s, k=math.pi / (math.sqrt(3) * s), n=len(u))
        lobo[v] = lob

        def sp(a, b):
            ra, rb_ = np.argsort(np.argsort(a)), np.argsort(np.argsort(b))
            return float(np.corrcoef(ra, rb_)[0, 1])

        coefs[v].update(spear_lobo=sp(uh, u), spear_ship=sp(ship_uh, u))
    md += ['## Stage B refit per input (R frames with a pair-fit u, se < 1; u HUMAN-derived)', '']
    md += [
        '| input | rows | b0 | b_Ln | b_C | b_zt | b_zx | s (LOBO) | k | Spearman LOBO | Spearman, shipped coef |',
        '|---|---|---|---|---|---|---|---|---|---|---|',
    ]
    for v in VARIANTS:
        c = coefs[v]
        md.append(
            f"| {v} | {c['n']} | "
            + ' | '.join(f'{x:+.4f}' for x in c['cB'])
            + f" | {c['s']:.4f} | {c['k']:.3f} | {c['spear_lobo']:.3f} | {c['spear_ship']:.3f} |"
        )
    md.append('')

    # per-frame scores per arm
    def arm_scores(v, refit):
        sc = {}
        for ck in bursts:
            fv = feats_v(ck, v)
            if refit:
                cB = lobo[v].get(ck, coefs[v]['cB'])
            else:
                cB = SHIP_B
            u, _X = uhat_burst(fv, cB)
            sc[ck] = [None if x is None else -x for x in u]  # higher = sharper
        return sc

    arms = [(f'{v} no refit', arm_scores(v, False)) for v in VARIANTS] + [
        (f'{v} B refit', arm_scores(v, True)) for v in VARIANTS
    ]
    # check: V0 no refit equals the cached ordering
    recs = []
    for sname, groups in sets.items():
        for (key, crop), g in groups.items():
            ck = f'{sname}|{key}|{crop}'
            if ck not in bursts:
                continue
            e = bursts[ck][0]
            idx = {n: i for i, n in enumerate(e['names'])}
            for a, b, pick, kind in g['rows'].values():
                if pick == 'T' or a not in idx or b not in idx:
                    continue
                s = {
                    'cached logit_crop': (e['frames'][idx[a]].get('logit_crop'), e['frames'][idx[b]].get('logit_crop'))
                }
                for lab, sc in arms:
                    s[lab] = (sc[ck][idx[a]], sc[ck][idx[b]])
                recs.append(dict(set=sname, burst=ck, iso=e['iso'], pick=1 if pick == 'L' else -1, s=s))
    V.COLS = tuple((lab, lab) for lab in ['cached logit_crop'] + [a for a, _ in arms])
    rng = np.random.default_rng(1)

    def table(rs, title):
        bu = {b: i for i, b in enumerate(sorted({r['burst'] for r in rs}))}
        bi = np.array([bu[r['burst']] for r in rs])
        ref = V.agree_vec(rs, 'V0 rb_sn no refit')
        out = [
            f'### {title}: {len(rs)} decided pairs, {len(bu)} bursts',
            '',
            '| arm | agreement % [95 % CI] | paired vs merged12b |',
            '|---|---|---|',
        ]
        for c, _l in V.COLS:
            v = V.agree_vec(rs, c)
            m = ~np.isnan(v)
            a = V.boot(bi[m], v[m], np.ones(m.sum()), 2000, rng)
            both = m & ~np.isnan(ref)
            d = V.boot(bi[both], v[both] - ref[both], np.ones(both.sum()), 2000, rng) if both.sum() else None
            out.append(f'| {c} | {V.fmt(a)} | {V.fmt_d(d)} |')
        return out + ['']

    md += ['## Pair agreement (owner picks, HUMAN)', '']
    for sname in ('H', 'C', 'P', 'R'):
        rs = [r for r in recs if r['set'] == sname]
        md += table(rs, f'set {sname}')
    for bn, lo, hi in BANDS:
        rs = [r for r in recs if r['iso'] is not None and lo <= r['iso'] < hi]
        md += table(rs, f'all sets, ISO {bn}')
    md += table(recs, 'all sets')

    # within-burst Ln spread per input
    md += ['## Within-burst spread of Ln (sd over the frames of a burst, median over bursts) per set', '']
    md += ['| input | H | C | P | R |', '|---|---|---|---|---|']
    for v in VARIANTS[:5]:
        cells = []
        for sname in ('H', 'C', 'P', 'R'):
            sds = []
            for ck in bursts:
                if not ck.startswith(sname + '|'):
                    continue
                L = [merged.noise_term(f) for f in feats_v(ck, v)]
                L = [x for x in L if x is not None]
                if len(L) >= 3:
                    sds.append(float(np.std(L)))
            cells.append(f'{np.median(sds):.3f}' if sds else '-')
        md.append(f'| {v} | ' + ' | '.join(cells) + ' |')
    md.append('')

    # validation-set level shares (AF box, no GD / BL)
    vr = json.load(open(val_afbox))
    vm = json.load(open(val_json))
    vb = {}
    for rel in sorted(vr):
        if 'err' in vr[rel]:
            continue
        vb.setdefault(os.path.dirname(rel), []).append(rel)
    md += ['## Level shares, validation-set AF boxes (no labels; option B levels)', '']
    md += [
        '| arm | frames | sharp % | likely % | soft % | very soft % | capped by SN_MAX |',
        '|---|---|---|---|---|---|---|',
    ]
    for v in VARIANTS:
        for refit in (False, True):
            cB = coefs[v]['cB'] if refit else SHIP_B
            k = coefs[v]['k'] if refit else SHIP_K
            cnt = np.zeros(4)
            band_cnt = {bn: np.zeros(4) for bn, _l, _h in BANDS}
            ncap = 0
            for b, rels in vb.items():
                fe = []
                for rel in rels:
                    r = vr[rel]
                    fe.append(
                        dict(
                            fa_p=r.get('lib_p'),
                            fa_tile75=r.get('fa_tile75'),
                            rb_sn=r.get('rb_sn'),
                            es_n50=r.get('es_n50'),
                            x_E=r.get('x_E'),
                            airy=merged.airy_px(r.get('fnum'), r.get('sensor_diag'), r.get('img_w'), r.get('img_h')),
                        )
                    )
                ms = [vm.get(rel) for rel in rels]
                vals = variant_values(fe, ms, v, f_ref, K)
                fv = [dict(f, rb_sn=x) for f, x in zip(fe, vals)]
                u, _X = uhat_burst(fv, cB)
                mi = [i for i, x in enumerate(u) if x is not None]
                if not mi:
                    continue
                uu = np.array([u[i] for i in mi])
                airy = np.array([fv[i]['airy'] for i in mi])
                capped = np.array([bool(merged.cap_why(fv[i])) for i in mi])
                ncap += int(sum(merged.over_noise(fv[i]) for i in mi))
                lv = merged.level_index(uu, airy, capped)
                for i, l in zip(mi, lv):
                    cnt[l] += 1
                    iso = vr[rels[i]].get('iso') or 0
                    for bn, lo, hi in BANDS:
                        if lo <= iso < hi:
                            band_cnt[bn][l] += 1
            n = cnt.sum()
            md.append(
                f"| {v} {'B refit' if refit else 'no refit'} | {int(n)} | "
                + ' | '.join(f'{100 * c / n:.1f}' for c in cnt)
                + f' | {ncap} |'
            )
            for bn, _l, _h in BANDS:
                c = band_cnt[bn]
                if c.sum():
                    md.append(
                        f"| &nbsp; ISO {bn} | {int(c.sum())} | "
                        + ' | '.join(f'{100 * x / c.sum():.1f}' for x in c)
                        + ' | |'
                    )
    md.append('')
    with open(out_md, 'w') as f:
        f.write('\n'.join(md))
    print('\n'.join(md))


if __name__ == '__main__':
    main()
