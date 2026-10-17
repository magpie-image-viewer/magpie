#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-18). The merged12 fit: pair stage (ranking) and stage B (absolute level).
"""merged12 = one logistic score per frame, two stages, HUMAN labels only (the owner's pair picks; the pair-fit blur u of each
frame from those picks and the anchor pairs; the near-miss grades N as a check). Env REFIT_SCRATCH: the refit scratch folder.

Per-frame features (f): z_k = merged.MAIN standardisation of fa_p, fa_tile75, x_E (median fill for a missing value, clip
+-6); Ln = merged.noise_term (log2(rb_sn / s0) clipped to [lo, hi]); xrel = ln(max(gd_z, 0) + 0.1); bl = bl_rel / 5 (no clip,
no gate); les = ln(es_n50). RAW Detail (lum_r2post, lum_z2_log10) is not used (2026-10-18 lum study: no variant earns a place).

Stage A (ranking, pairs): P(a sharper than b) = sigmoid(w . (phi(a) - phi(b))), phi = the 11 terms
  z_fa_p, z_fa_tile75, z_x_E, Ln z_fa_p, Ln z_fa_tile75, Ln z_x_E, xrel, bl, Ln bl, les, Ln les
  (a missing xrel / bl / les gives a 0 difference); ridge lam 1 on the differences standardised by their sd; all decided pairs
  of H, C, P, R. The burst-centred term of a frame is C = w . (phi(f) - median over the burst's frames of phi), a missing
  burst-relative reading contributing 0.
Stage B (level, px): u = log2 D (sensor px) of each R frame with se < 1 (R1 pair fit, frames_u.csv) regressed on
  [1, Ln, C, absolute terms] (variants below), leave one burst out; the residual sd s gives k = pi / (sqrt 3 s); the score is
  logit12 = k (log2 L1 - u_hat), L1 = 3 px (the owner's sharp / slight line), so p = P(D < 3 px) under a logistic error.
  The sharp and likely cuts are then chosen on the LOBO p for sharp-level purity 0.90 and P(D < 3) = 0.5."""

import csv
import importlib.util
import json
import math
import os
from collections import Counter

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


A = _load('pilot', '2026-10-18-refit-pilot.py')
merged = A.merged
PHI = [
    'z_fa_p',
    'z_fa_tile75',
    'z_x_E',
    'Lx_z_fa_p',
    'Lx_z_fa_tile75',
    'Lx_z_x_E',
    'xrel',
    'bl',
    'Lx_bl',
    'les',
    'Lx_les',
]
REL = ('xrel', 'bl', 'les')


def phi(f):
    """per-frame term vector; NaN where a burst-relative reading is missing"""
    ff = A.frame_feats(f)
    out = []
    for n in PHI:
        base = n[3:] if n.startswith('Lx_') else n
        if base in REL and ff.get(base) is None:
            out.append(np.nan)
        else:
            out.append(A.fval(ff, n))
    return np.array(out)


def centred(frames, w):
    """C per frame of one burst: w . (phi - burst median phi), NaN entries contributing 0"""
    P = np.array([phi(f) for f in frames])
    med = np.nanmedian(np.where(np.isfinite(P), P, np.nan), 0) if len(P) else np.zeros(len(PHI))
    D = np.where(np.isfinite(P), P - med, 0.0)
    D = np.nan_to_num(D)
    return D @ w


def spearman(a, b):
    ra, rb = np.argsort(np.argsort(a)), np.argsort(np.argsort(b))
    return float(np.corrcoef(ra, rb)[0, 1])


def main():
    S = A.S
    recs, _ = A.load()
    dec = [r for r in recs if r['y'] is not None]
    w = A.full_fit(dec, PHI, 1.0)
    print(
        '## stage A weights (raw units, all decided pairs, lam 1): '
        + ', '.join(f'{n} {x:+.6f}' for n, x in zip(PHI, w))
    )
    dl = A.loso(dec, PHI, 1.0)
    G = dict(A.groups(dec))
    ref = A.agree(dec, A.col_diff(dec, 'logit_crop'))
    v = A.agree(dec, dl)
    for g in ('all', 'H', 'C-full', 'C+P sharp', 'R', 'ISO <1600', 'ISO 1600-5000', 'ISO >=6400'):
        m = G[g]
        rs = A.sub(dec, m)
        print(f'  {g:14s} {A.fmt(A.boot(rs, v[m]))}  diff vs shipped {A.fmt(A.boot(rs, v[m], ref[m]), sign=True)}')
    # pairs with a no-edge frame (fa_tile75 missing): can merged12 order them (the No-Edge Rule withholds them today)?
    ne = np.array([A.num(r['fa'].get('fa_tile75')) is None or A.num(r['fb'].get('fa_tile75')) is None for r in dec])
    rs = A.sub(dec, ne)
    print(
        f'  pairs with a no-edge frame: {ne.sum()}; merged12 {A.fmt(A.boot(rs, v[ne]))}, BL '
        f'{A.fmt(A.boot(rs, A.agree(dec, A.col_diff(dec, "bl_rel"))[ne]))}, shipped {A.fmt(A.boot(rs, ref[ne]))}'
    )

    # stage B rows: R frames with a pair-fit u
    fu = {
        r['frame']: (float(r['u_log2']), float(r['se_log2']), int(r['item']))
        for r in csv.DictReader(open(os.path.join(os.path.dirname(S), 'r1-weights', 'frames_u.csv')))
    }
    cache = json.load(open(os.path.join(S, 'valR', 'scores.json')))
    rows = []
    for ck, e in cache.items():
        C = centred(e['frames'], w)
        okb = [f for f in e['frames'] if A.num(f.get('logit_base')) is not None]
        medb = float(np.median([f['logit_base'] - sum_lum(f) for f in okb])) if okb else 0.0
        for n, f, c in zip(e['names'], e['frames'], C):
            if n not in fu or fu[n][1] >= 1.0 or A.num(f.get('rb_sn')) is None:
                continue
            ff = A.frame_feats(f)
            rows.append(
                dict(
                    name=n,
                    u=fu[n][0],
                    burst=fu[n][2],
                    Ln=ff['Ln'],
                    C=c,
                    ship=f.get('logit_crop'),
                    p_ship=f.get('p_crop'),
                    medb=medb,
                    noedge=A.num(f.get('fa_tile75')) is None,
                    za=[ff['z_fa_p'], ff['z_fa_tile75'], ff['z_x_E'], ff['les'] or 0.0],
                    rb_sn=f['rb_sn'],
                    folder=ck.split('|')[1].split('/')[0],
                    iso=e['iso'] or 0,
                )
            )
    u = np.array([r['u'] for r in rows])
    bu = np.array([r['burst'] for r in rows])
    print(
        f'\n## stage B: {len(rows)} R frames with u (se < 1 log2), {len(set(bu))} bursts; rb_sn range '
        f'{min(r["rb_sn"] for r in rows):.2f}..{max(r["rb_sn"] for r in rows):.2f}, p98 {np.percentile([r["rb_sn"] for r in rows], 98):.2f}'
    )
    designs = {
        'V0 shipped logit_crop + Ln (reference)': lambda r: [r['ship'] or 0.0, r['Ln']],
        'V1 Ln + C': lambda r: [r['Ln'], r['C']],
        'V2 Ln + C + absolute z_fa_p, z_fa_tile75, z_x_E, les': lambda r: [r['Ln'], r['C']] + r['za'],
        'V3 Ln + C + burst median of the shipped base without lum': lambda r: [r['Ln'], r['C'], r['medb']],
    }
    uh_all, coef_all = {}, {}
    for lab, fn in designs.items():
        X = np.array([[1.0] + fn(r) for r in rows])
        uh = np.zeros(len(u))
        for b in np.unique(bu):
            tr, te = bu != b, bu == b
            c = np.linalg.lstsq(X[tr], u[tr], rcond=None)[0]
            uh[te] = X[te] @ c
        uh_all[lab] = uh
        coef_all[lab] = np.linalg.lstsq(X, u, rcond=None)[0]
    rng = np.random.default_rng(11)
    ub = np.unique(bu)
    idx = [np.concatenate([np.where(bu == b)[0] for b in rng.choice(ub, len(ub))]) for _ in range(1000)]
    ref_uh = uh_all['V0 shipped logit_crop + Ln (reference)']
    for lab, uh in uh_all.items():
        rho = spearman(uh, u)
        rr = [spearman(uh[i], u[i]) for i in idx]
        dd = [spearman(uh[i], u[i]) - spearman(ref_uh[i], u[i]) for i in idx]
        print(
            f'  {lab}: LOBO Spearman {rho:.3f} [{np.percentile(rr, 2.5):.3f}, {np.percentile(rr, 97.5):.3f}], vs V0 '
            f'{rho - spearman(ref_uh, u):+.3f} [{np.percentile(dd, 2.5):+.3f}, {np.percentile(dd, 97.5):+.3f}], rmse '
            f'{np.sqrt(np.mean((uh - u) ** 2)):.3f}; all-data coefficients '
            + ', '.join(f'{x:+.4f}' for x in coef_all[lab])
        )

    # levels from the chosen design
    pick = 'V2 Ln + C + absolute z_fa_p, z_fa_tile75, z_x_E, les'
    uh = uh_all[pick]
    s = float(np.sqrt(np.mean((uh - u) ** 2)))
    k = math.pi / (math.sqrt(3) * s)
    lg = k * (math.log2(3.0) - uh)
    p = 1 / (1 + np.exp(-lg))
    sharp = u < math.log2(3.0)
    print(f'\n## levels of {pick}: k = pi / (sqrt 3 x {s:.3f}) = {k:.4f}; logit12 = k (log2 3 - u_hat)')

    def lvl(pp, c1, c2):
        call = pp >= c1
        lik = (pp >= c2) & ~call
        return call, lik

    for c1, c2 in ((0.82, 0.45), (0.75, 0.45), (0.70, 0.45), (0.65, 0.45), (0.60, 0.45)):
        call, lik = lvl(p, c1, c2)
        bp = [sharp[i][call[i]].mean() if call[i].any() else np.nan for i in idx]
        print(
            f'  cuts {c1}/{c2}: sharp {call.sum()} frames, purity (D < 3) {sharp[call].mean():.3f} '
            f'[{np.nanpercentile(bp, 2.5):.3f}, {np.nanpercentile(bp, 97.5):.3f}], reach {call[sharp].mean():.3f}; '
            f'likely {lik.sum()} (D < 3 among them {sharp[lik].mean() if lik.any() else float("nan"):.3f}); unsure {(~call & ~lik).sum()}'
        )
    pc = np.array([r['p_ship'] or 0 for r in rows])
    isos = np.array([r['iso'] for r in rows])
    for bn, lo, hi in A.BANDS:
        m = (isos >= lo) & (isos < hi)
        if m.any():
            c1 = p[m] >= 0.82
            print(
                f'  ISO {bn}: {m.sum()} frames, owner px D < 3: {sharp[m].mean():.3f}; merged12 sharp / likely / unsure '
                f'{c1.mean():.3f} / {((p[m] >= 0.45) & ~c1).mean():.3f} / {(p[m] < 0.45).mean():.3f}, purity '
                f'{sharp[m][c1].mean() if c1.any() else float("nan"):.3f}; shipped p_crop sharp / likely / unsure '
                f'{(pc[m] >= 0.82).mean():.3f} / {((pc[m] >= 0.45) & (pc[m] < 0.82)).mean():.3f} / {(pc[m] < 0.45).mean():.3f}'
            )
    call = pc >= 0.82
    print(
        f'  shipped p_crop >= 0.82 on the same frames: {call.sum()}, purity {sharp[call].mean():.3f}, reach {call[sharp].mean():.3f}'
    )
    ne = np.array([r['noedge'] for r in rows])
    print(f'  no-edge frames among them: {ne.sum()}')

    # N check (near-miss grades, human), frames that are in the stage-B table
    N = {}
    for r in csv.DictReader(open(os.path.join(os.path.dirname(S), 'nn-design', 'tables', 'N.csv'))):
        N[(r['path'].split('/')[-2], r['path'].split('/')[-1])] = r['grade']
    gi = [i for i, r in enumerate(rows) if (r['folder'], r['name']) in N]
    if gi:
        gs = np.array([N[(rows[i]['folder'], rows[i]['name'])] == 'sharp' for i in gi])
        for lab, sc in (('merged12 p', p[gi]), ('shipped p_crop', pc[gi])):
            pos, neg = sc[gs], sc[~gs]
            auc = (
                np.mean([(a > b) + 0.5 * (a == b) for a in pos for b in neg]) if len(pos) and len(neg) else float('nan')
            )
            print(
                f'  N grades on {len(gi)} stage-B frames ({gs.sum()} sharp): AUC sharp vs slight/soft, {lab} {auc:.3f}'
            )

    # validation-set level shares under merged12 (AF box; no Green Detail / Band Ladder there, their terms 0)
    cB = coef_all[pick]
    vp = os.path.join(S, 'valset', 'afbox2.json')
    if os.path.isfile(vp):
        vr = {rel: dict(r, fa_p=r.get('lib_p')) for rel, r in json.load(open(vp)).items() if 'err' not in r}
        bursts = {}
        for rel in vr:
            bursts.setdefault(os.path.dirname(rel), []).append(rel)
        lev = {}
        for b, rels in bursts.items():
            fr = [vr[r] for r in rels]
            C = centred(fr, w)
            for rel, f, c in zip(rels, fr, C):
                if A.num(f.get('rb_sn')) is None:
                    lev[rel] = (f.get('iso'), 'withheld')
                    continue
                ff = A.frame_feats(f)
                x = np.array([1.0, ff['Ln'], c, ff['z_fa_p'], ff['z_fa_tile75'], ff['z_x_E'], ff['les'] or 0.0])
                pp = 1 / (1 + math.exp(-k * (math.log2(3.0) - x @ cB)))
                lev[rel] = (f.get('iso'), 'sharp' if pp >= 0.82 else ('likely' if pp >= 0.45 else 'unsure'))
        print(
            '\n## validation set (697 frames, AF box, no GD / BL terms), merged12 level shares sharp / likely / unsure / withheld %'
        )
        for bn, lo, hi in (('all', 0, 10**9),) + A.BANDS:
            ls = [l for iso, l in lev.values() if iso is not None and lo <= iso < hi]
            c = Counter(ls)
            print(
                f'  ISO {bn} ({len(ls)}): '
                + ' / '.join(f'{100 * c[x] / max(len(ls), 1):.1f}' for x in ('sharp', 'likely', 'unsure', 'withheld'))
            )
    json.dump(
        dict(w_stageA=dict(zip(PHI, map(float, w))), stageB_design=pick, stageB_coef=list(map(float, cB)), k=k, s=s),
        open(os.path.join(S, 'merged12_coef.json'), 'w'),
        indent=1,
    )
    print('\ncoefficients written to', os.path.join(S, 'merged12_coef.json'))


def sum_lum(f):
    L = merged.noise_term({'rb_sn': f.get('rb_sn')})
    if L is None:
        return 0.0
    return sum(
        (w + wl * L) * merged._z(f.get(k), med, mu, sd)
        for k, w, wl, med, mu, sd in merged.MAIN['terms']
        if k in ('lum_r2post', 'lum_z2_log10')
    )


if __name__ == '__main__':
    main()
