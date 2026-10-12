# PROTOTYPE, not runtime code. eagle, 2026-10-12. numpy only. HUMAN grades (854 set, 835 rows; near-miss set, user_grade).
"""Burst 46 follow-up: Fusion Score weight candidates and sensor-anchored levels, on the user's grades.

Data
  854 set: m1_models.load() (grades ord 0 very soft .. 3 sharp, target y_a sharp vs rest), RAW Box shrink inputs rb1 of
           f854.csv (eagle-refit, as merged11 was fitted), Frame Noise RAW Detail, x_E, the Airy sigma s_airy_px (sensor px).
           Grades are rating scale v1 (names only, no px scale shown).
  near-miss: af_field.py of main (merged11 runtime, portable crxfast) on the rate-viewer links (af_nm/frames.csv), grades
           testsets.near_miss() user_grade (scale v2: blur disc px at 100 %, with the Airy disc in quadrature), main set of
           the 2026-10-12 protocol (bursts with user_excluded out, park1-b206 out, motion / nosubject / ungraded dropped).

Weight candidates (merged11 form, L2 lambda 5, ISO >= 1600 fit rows, LOBO on the 854 set; the final all-row fit is applied
unchanged to the near-miss set):
  base      merged11 refit (reproduces z854 'new')
  nonoise   no noise main effect (w_noise = 0): the intercept no longer rises with the RAW noise
  detail    base constants with the Detail group x2 and the Edges group x0.5 in the two noisiest bands (user balance +1)

Sensor-anchored levels ("Blur Estimate"): an ordered logit of the grade on the Fusion logit with the grade limits fixed in
log2 px: P(blur <= t) = sigmoid((t - mu) / s), mu = a - b * logit, t_k = log2 sqrt(L_k^2 + airy^2), L = (1.5, 3, 6) px,
airy = 4 sigma_airy (the Blur Scale's disc convention). Fitted on one set and applied to the other. The level of a frame is
the largest grade whose limit holds with probability >= q: sharp if P(blur <= t1) >= q, else likely if P(blur <= t2) >= q,
else unsure if P(blur <= t3) >= q, else soft. q 0.5 = the median blur estimate 2^mu against the limits.

Usage: py.sh 2026-10-12-b46-strictness.py F854.csv AF_NM_DIR OUT.json"""

import csv
import importlib.util
import json
import math
import os
import sys

import numpy as np

import m1_models as M1
import qlib as Q
import t4_fusion as T4
import v3lib as L
from field import merged, rawgate

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('srf', os.path.join(HERE, '2026-10-12-shrink-refit-fit.py'))
SRF = importlib.util.module_from_spec(spec)
spec.loader.exec_module(SRF)
sys.path.insert(0, os.path.join(HERE, '..', '..', '..', 'analysis-scripts', 'fieldlib'))
import testsets  # noqa: E402

LIM = (1.5, 3.0, 6.0)
CUTS = merged.LEVELS  # sharp, likely, unsure
NAMES = [t[0] for t in merged.MAIN['terms']]


# ---- fitting ----------------------------------------------------------------------------------------------------------
def fit_main(X, sn, iso, y, tr, drop_noise=False):
    """the merged11 form on rows tr -> MAIN dict. drop_noise: no Ln main effect"""
    f = T4.Fus.__new__(T4.Fus)
    f.y_tr = y[tr]
    T4.Fus.__init__(f, X, np.zeros((len(X), 0)), sn, iso, tr)
    if drop_noise:
        A = f.design(X[tr], sn[tr])[:, :-1]
        w = L.fit(A, y[tr], T4.LAM_R)
        w = np.concatenate([w, [0.0]])
    else:
        w = f.w
    k = f.k
    terms = tuple(
        (NAMES[j], float(w[1 + j]), float(w[1 + k + j]), float(f.med[j]), float(f.mu[j]), float(f.sd[j]))
        for j in range(k)
    )
    return dict(bias=float(w[0]), w_noise=float(w[-1]), s0=f.s0, lo=float(f.lo), hi=float(f.hi), terms=terms)


def logit_np(M, X, sn, detail_boost=False):
    """merged.logit in numpy for constants M; detail_boost: user balance +1 in the two noisiest bands (linear between the
    band centres as merged.balance_at), Detail x 2^b, Edges x 2^-b"""
    ln = np.clip(np.log2(np.maximum(sn, 1e-6) / M['s0']), M['lo'], M['hi'])
    s = M['bias'] + M['w_noise'] * ln
    if detail_boost:
        c = [M['lo'] + (M['hi'] - M['lo']) * (k + 0.5) / 4 for k in range(4)]
        b = np.interp(ln, c, [0.0, 0.0, 1.0, 1.0])
    for j, (k, w, wl, med, mu, sd) in enumerate(M['terms']):
        x = np.where(np.isfinite(X[:, j]), X[:, j], med)
        z = np.clip((x - mu) / sd, -6, 6)
        fac = 1.0
        if detail_boost:
            fac = 2.0 ** (b if merged.GROUP[k] == 'detail' else -b)
        s = s + (w + wl * ln) * fac * z
    return s


def lobo(X, sn, S, drop_noise=False, detail_boost=False):
    out = np.full(len(X), np.nan)
    fr = S['iso'] >= 1600
    for g in np.unique(S['grp']):
        te = S['grp'] == g
        M = fit_main(X, sn, S['iso'], S['y_a'], fr & ~te, drop_noise)
        out[te] = logit_np(M, X[te], sn[te], detail_boost)
    return out


# ---- ordered logit on known px limits ---------------------------------------------------------------------------------
def sig(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -40, 40)))


def thresholds(airy_disc):
    """per-frame log2 limits (n x 3): the Blur Scale's effective limits sqrt(L^2 + airy^2); airy NaN -> plain limits"""
    a = np.where(np.isfinite(airy_disc), airy_disc, 0.0)
    return np.log2(np.sqrt(np.array(LIM)[None, :] ** 2 + a[:, None] ** 2))


def nll(par, z, T, g):
    """g: 3 sharp, 2 slight, 1 soft, 0 very soft (soft and very soft may be merged by the caller). mu = a - b z"""
    a, b, ls = par
    s = math.exp(ls)
    mu = a - b * z
    F = sig((T - mu[:, None]) / s)  # P(blur <= t_k), k = sharp, slight, soft limit
    F = np.hstack([np.zeros((len(z), 1)), F, np.ones((len(z), 1))])  # P(<= -inf), ..., P(<= inf)
    # grade 3 (sharp): blur <= t1 -> F[:,1] - F[:,0]; grade 2: F[:,2] - F[:,1]; grade 1: F[:,3] - F[:,2]; grade 0: 1 - F[:,3]
    idx = 3 - g
    p = F[np.arange(len(z)), idx + 1] - F[np.arange(len(z)), idx]
    return -np.sum(np.log(np.maximum(p, 1e-12)))


def nelder_mead(f, x0, step=0.3, it=3000, tol=1e-10):
    n = len(x0)
    P = [np.array(x0, float)] + [np.array(x0, float) + step * np.eye(n)[i] for i in range(n)]
    V = [f(p) for p in P]
    for _ in range(it):
        o = np.argsort(V)
        P, V = [P[i] for i in o], [V[i] for i in o]
        if abs(V[-1] - V[0]) < tol:
            break
        c = np.mean(P[:-1], 0)
        xr = c + (c - P[-1])
        fr = f(xr)
        if fr < V[0]:
            xe = c + 2 * (c - P[-1])
            fe = f(xe)
            P[-1], V[-1] = (xe, fe) if fe < fr else (xr, fr)
        elif fr < V[-2]:
            P[-1], V[-1] = xr, fr
        else:
            xc = c + 0.5 * (P[-1] - c)
            fc = f(xc)
            if fc < V[-1]:
                P[-1], V[-1] = xc, fc
            else:
                P = [P[0]] + [P[0] + 0.5 * (p - P[0]) for p in P[1:]]
                V = [V[0]] + [f(p) for p in P[1:]]
    return P[int(np.argmin(V))]


def fit_blur(z, T, g):
    par = nelder_mead(lambda p: nll(p, z, T, g), [1.5, 0.3, -0.5])
    return dict(a=float(par[0]), b=float(par[1]), s=float(math.exp(par[2])))


def blur_levels(B, z, T, q):
    """level 3 sharp .. 0 soft from the Blur Estimate: largest grade whose limit holds with probability >= q"""
    mu = B['a'] - B['b'] * z
    F = sig((T - mu[:, None]) / B['s'])
    return np.where(F[:, 0] >= q, 3, np.where(F[:, 1] >= q, 2, np.where(F[:, 2] >= q, 1, 0)))


def p_levels(z, cuts=CUTS):
    p = sig(z)
    return (p >= cuts[2]).astype(int) + (p >= cuts[1]) + (p >= cuts[0])


# ---- metrics ---------------------------------------------------------------------------------------------------------
def ba(lv, g):
    return float(np.mean([(lv[g == k] == k).mean() for k in range(4) if (g == k).any()]))


def lvl_report(lv, g, iso, bands, tag):
    out = dict(
        tag=tag,
        n=int(len(g)),
        ba=ba(lv, g),
        exact=float((lv == g).mean()),
        counts=np.bincount(lv, minlength=4).tolist(),
    )
    sh = lv == 3
    out['sharp_level_n'] = int(sh.sum())
    out['sharp_level_graded_not_sharp'] = int((sh & (g < 3)).sum())
    out['likely_level_graded_soft_or_worse'] = int(((lv == 2) & (g <= 1)).sum())
    out['sharp_purity'] = float((g[sh] == 3).mean()) if sh.any() else math.nan
    out['sharp_reach'] = float((lv[g == 3] == 3).mean()) if (g == 3).any() else math.nan
    out['bands'] = {}
    for bn, lo, hi in bands:
        m = (iso >= lo) & (iso < hi)
        if m.any():
            out['bands'][bn] = dict(
                n=int(m.sum()),
                ba=ba(lv[m], g[m]),
                exact=float((lv[m] == g[m]).mean()),
                sharp_level_graded_not_sharp=int((m & sh & (g < 3)).sum()),
                sharp_level_n=int((m & sh).sum()),
            )
    return out


def moved(lv_new, lv_old, g, iso, bands):
    d = dict(
        down=int((lv_new < lv_old).sum()),
        up=int((lv_new > lv_old).sum()),
        down_graded_sharp=int(((lv_new < lv_old) & (g == 3)).sum()),
        down_graded_not_sharp=int(((lv_new < lv_old) & (g < 3)).sum()),
    )
    d['bands'] = {
        bn: dict(
            down=int(((lv_new < lv_old) & (iso >= lo) & (iso < hi)).sum()),
            up=int(((lv_new > lv_old) & (iso >= lo) & (iso < hi)).sum()),
        )
        for bn, lo, hi in bands
    }
    return d


def pairs(score, g, grp):
    """within-burst binary (sharp vs rest) pair accuracy, ties 0.5"""
    c = n = 0.0
    for b in np.unique(grp):
        m = grp == b
        s, gg = score[m], g[m]
        hi = (gg[:, None] == 3) & (gg[None, :] < 3)
        D = s[:, None] - s[None, :]
        c += (np.where(D > 0, 1.0, np.where(D == 0, 0.5, 0.0)) * hi).sum()
        n += hi.sum()
    return c / max(n, 1), int(n)


def boot_pair_diff(sa, sb, g, grp, nb=2000, seed=20261012):
    ub = np.unique(grp)
    tabs = []
    for b in ub:
        m = grp == b
        r = []
        for s in (sa, sb):
            ss, gg = s[m], g[m]
            hi = (gg[:, None] == 3) & (gg[None, :] < 3)
            D = ss[:, None] - ss[None, :]
            r.append((np.where(D > 0, 1.0, np.where(D == 0, 0.5, 0.0)) * hi).sum())
        tabs.append((r[0], r[1], hi.sum()))
    T = np.array(tabs)
    rng = np.random.default_rng(seed)
    d = []
    for _ in range(nb):
        i = rng.integers(0, len(ub), len(ub))
        t = T[i].sum(0)
        d.append((t[0] - t[1]) / max(t[2], 1))
    t = T.sum(0)
    return (t[0] - t[1]) / max(t[2], 1), np.percentile(d, [2.5, 97.5]).tolist()


def auc(s, y):
    return float(L.auc(s, y))


# ---- near-miss --------------------------------------------------------------------------------------------------------
def near_miss(af_dir):
    import pandas as pd

    GR = {'sharp': 3, 'slight': 2, 'soft': 1, 'verysoft': 0}
    df = pd.read_csv(os.path.join(af_dir, 'frames.csv'), low_memory=False)
    rv = os.path.realpath(os.path.join(af_dir, '..', '..', 'rate-viewer', 'raws'))
    rows = {}
    for r in df.to_dict('records'):
        rows[os.path.realpath(os.path.join(rv, str(r['dir']), str(r['file'])))] = r
    # Blur Scale numbers the user saw (rating rows)
    seen = {}
    for r in csv.DictReader(open(os.path.join(rv, '..', 'ratings_rate.csv'))):
        seen[os.path.realpath(r['path'])] = r
    out = []
    for b in testsets.near_miss():
        if b['user_excluded'] or b['id'] == 'park1-b206':
            continue
        for p, g in zip(b['paths'], b['user_grade']):
            if g not in GR:
                continue
            rp = os.path.realpath(p)
            r = rows.get(rp)
            if r is None:
                continue
            feats, rawf, why = rawgate.merged_inputs(r)
            rk = feats if feats is not None else rawgate.rank_inputs(r)
            sr = seen.get(rp, {})
            out.append(
                dict(
                    path=rp,
                    burst=b['id'],
                    iso=float(r['iso']),
                    g=GR[g],
                    feats=feats,
                    rank_feats=rk,
                    withheld=feats is None,
                    airy=float(sr.get('bs_airy_px') or 'nan'),
                    sharp_eff=float(sr.get('bs_sharp_eff') or 'nan'),
                    ew_s=float(r.get('raw_ew_s', 'nan')),
                    ew_state=str(r.get('raw_ew_state')),
                    mg_p=float(r.get('mg_p', 'nan')),
                )
            )
    return out


def nm_logit(rows, M, detail_boost=False):
    old = merged.MAIN
    merged.MAIN = M
    try:
        uw = [0.0, 0.0, 1.0, 1.0] if detail_boost else None
        z = np.array([merged.logit(r['rank_feats'], uw) if r['rank_feats'] is not None else -30.0 for r in rows])
    finally:
        merged.MAIN = old
    return z


def main():
    f854, af_nm, dst = sys.argv[1], sys.argv[2], sys.argv[3]
    R = {}
    S, X, _ = M1.load()
    rows1 = SRF.rows_of(f854, 'rb1_')
    Xv, sg = SRF.inputs(S, X, rows1)
    sn = np.where(np.isfinite(sg), sg, np.nanmedian(sg))
    g, iso, grp, y = S['ord'], S['iso'], S['grp'], S['y_a']
    bands854 = (('ISO < 1600', 0, 1600), ('ISO 1600-5000', 1600, 6400), ('ISO >= 6400', 6400, 1e9))
    Z = dict(base=lobo(Xv, sn, S), nonoise=lobo(Xv, sn, S, drop_noise=True), detail=lobo(Xv, sn, S, detail_boost=True))
    zref = np.load(os.path.join(os.path.dirname(f854), 'z854.npz'))['new']
    R['check_base_vs_z854_new_maxabs'] = float(np.nanmax(np.abs(Z['base'] - zref)))
    res = Q.evaluate(Z, S, ['base'])
    R['854_eval'] = {
        k: dict(
            pooled_auc=o[0],
            binary=o[1],
            ordinal=o[2],
            top1=o[3],
            d_vs_base=[
                [o[j] - res['base'][0][j]] + np.percentile(bs[j] - res['base'][1][j], [2.5, 97.5]).tolist()
                for j in range(4)
            ],
        )
        for k, (o, bs) in res.items()
    }
    hi = iso >= 6400
    reshi = Q.evaluate(Z, S, ['base'], mask=hi)
    R['854_eval_iso6400'] = {
        k: dict(
            pooled_auc=o[0],
            binary=o[1],
            d_vs_base_binary=[o[1] - reshi['base'][0][1]]
            + np.percentile(bs[1] - reshi['base'][1][1], [2.5, 97.5]).tolist(),
            d_vs_base_auc=[o[0] - reshi['base'][0][0]]
            + np.percentile(bs[0] - reshi['base'][1][0], [2.5, 97.5]).tolist(),
        )
        for k, (o, bs) in reshi.items()
    }
    R['854_levels'] = {k: lvl_report(p_levels(z), g, iso, bands854, k) for k, z in Z.items()}
    # final fits (constants) for the near-miss set
    fr = iso >= 1600
    Mb = fit_main(Xv, sn, iso, y, fr)
    Mn = fit_main(Xv, sn, iso, y, fr, drop_noise=True)
    R['M_base'], R['M_nonoise'] = Mb, Mn
    R['M_base_vs_shipped_maxabs'] = max(
        abs(Mb['bias'] - merged.MAIN['bias']), abs(Mb['w_noise'] - merged.MAIN['w_noise'])
    )
    # near-miss
    NM = near_miss(af_nm)
    gN = np.array([r['g'] for r in NM])
    isoN = np.array([r['iso'] for r in NM])
    grpN = np.array([r['burst'] for r in NM])
    ZN = dict(base=nm_logit(NM, merged.MAIN), nonoise=nm_logit(NM, Mn), detail=nm_logit(NM, merged.MAIN, True))
    withheld = np.array([r['withheld'] for r in NM])
    bandsNM = (('ISO < 1600', 0, 1600), ('ISO 1600-8000', 1600, 9000), ('ISO >= 10000', 9000, 1e9))
    R['nm_n'] = dict(
        frames=len(NM),
        bursts=len(np.unique(grpN)),
        withheld=int(withheld.sum()),
        grades=np.bincount(gN, minlength=4).tolist(),
    )
    R['nm_eval'] = {}
    for k, z in ZN.items():
        pa, npairs = pairs(z, gN, grpN)
        d = boot_pair_diff(z, ZN['base'], gN, grpN) if k != 'base' else None
        R['nm_eval'][k] = dict(binary=pa, pairs=npairs, auc=auc(z, (gN == 3).astype(float)), d_vs_base=d)
    lvN = {k: np.where(withheld, -1, p_levels(z)) for k, z in ZN.items()}
    keep = ~withheld
    R['nm_levels'] = {k: lvl_report(lv[keep], gN[keep], isoN[keep], bandsNM, k) for k, lv in lvN.items()}
    # Blur Estimate: ordered logit with fixed px limits
    airy854 = 4.0 * S['D']['s_airy_px'] if 's_airy_px' in S['D'] else np.full(len(g), np.nan)
    airy854 = np.asarray(airy854, float)
    T854 = thresholds(airy854)
    airyN = np.array([r['airy'] for r in NM])
    TN = thresholds(airyN)
    B854 = fit_blur(Z['base'], T854, g)
    BN = fit_blur(ZN['base'][keep], TN[keep], gN[keep])
    R['blur_fit_854'], R['blur_fit_nm'] = B854, BN
    R['airy854'] = dict(
        median=float(np.nanmedian(airy854)),
        p10=float(np.nanpercentile(airy854, 10)),
        p90=float(np.nanpercentile(airy854, 90)),
    )
    R['airyNM'] = dict(
        median=float(np.nanmedian(airyN)), sharp_eff_median=float(np.nanmedian([r['sharp_eff'] for r in NM]))
    )
    lv0_854, lv0_N = p_levels(Z['base']), p_levels(ZN['base'][keep])
    R['blur_levels'] = {}
    for q in (0.5, 0.6, 0.7, 0.8):
        a = blur_levels(BN, Z['base'], T854, q)  # fitted on near-miss, applied to 854
        b = blur_levels(B854, ZN['base'][keep], TN[keep], q)  # fitted on 854, applied to near-miss
        c = blur_levels(BN, ZN['base'][keep], TN[keep], q)  # in-sample near-miss
        R['blur_levels'][str(q)] = dict(
            on854_fitNM=lvl_report(a, g, iso, bands854, 'on854'),
            on854_moved=moved(a, lv0_854, g, iso, bands854),
            onNM_fit854=lvl_report(b, gN[keep], isoN[keep], bandsNM, 'onNM'),
            onNM_moved=moved(b, lv0_N, gN[keep], isoN[keep], bandsNM),
            onNM_fitNM=lvl_report(c, gN[keep], isoN[keep], bandsNM, 'onNM_in'),
        )
    # RAW Edge Width as a direct px reading: 4 s (disc convention) against the grades
    ewN = np.array([r['ew_s'] for r in NM])
    okN = keep & np.isfinite(ewN)
    R['ew_nm'] = dict(
        n=int(okN.sum()),
        median_disc_by_grade={
            int(k): float(np.median(4 * ewN[okN & (gN == k)])) for k in range(4) if (okN & (gN == k)).any()
        },
        floor_share=float((ewN[okN] <= 0.401).mean()),
        binary_pairs=pairs(-np.where(np.isfinite(ewN), ewN, 9), gN, grpN),
    )
    ew854 = np.array([float(rows1.get(p, {}).get('ew_s', 'nan')) if False else math.nan for p in S['path']])
    fr854 = {r['path']: r for r in csv.DictReader(open(f854))}
    ew854 = np.array(
        [float(fr854[p]['ew_s']) if p in fr854 and fr854[p]['ew_s'] not in ('', 'nan') else math.nan for p in S['path']]
    )
    ok = np.isfinite(ew854)
    R['ew_854'] = dict(
        n=int(ok.sum()),
        median_disc_by_grade={
            int(k): float(np.median(4 * ew854[ok & (g == k)])) for k in range(4) if (ok & (g == k)).any()
        },
        floor_share=float((ew854[ok] <= 0.401).mean()),
        sharp_level_with_disc_above_eff=int(
            ((p_levels(Z['base']) == 3) & ok & (4 * ew854 > np.sqrt(LIM[0] ** 2 + np.nan_to_num(airy854) ** 2))).sum()
        ),
        sharp_level_n=int((p_levels(Z['base']) == 3).sum()),
    )
    # per-ISO grade mix of the 'likely' level (p 0.34-0.67) on the 854 set
    p = sig(Z['base'])
    mid = (p >= 0.34) & (p < 0.67)
    R['854_likely_mix'] = {
        bn: np.bincount(g[mid & (iso >= lo) & (iso < hi_)], minlength=4).tolist() for bn, lo, hi_ in bands854
    }
    R['nm_frames'] = [
        dict(
            path=os.path.basename(r['path']),
            burst=r['burst'],
            iso=r['iso'],
            g=r['g'],
            z=float(ZN['base'][i]),
            withheld=r['withheld'],
            ew_s=r['ew_s'],
            airy=r['airy'],
        )
        for i, r in enumerate(NM)
    ]
    np.savez(
        dst.replace('.json', '_z.npz'),
        path854=np.array(S['path']),
        **{f'z854_{k}': v for k, v in Z.items()},
        **{f'zNM_{k}': v for k, v in ZN.items()},
    )
    json.dump(R, open(dst, 'w'), indent=1, default=float)
    print(json.dumps({k: v for k, v in R.items() if k != 'nm_frames'}, indent=1, default=float))


if __name__ == '__main__':
    main()
