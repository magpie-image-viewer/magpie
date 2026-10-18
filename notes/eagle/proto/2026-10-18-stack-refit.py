#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-18). Refit merged12 on the labelled focus stacks against a geometric blur target.
"""usage: stack-refit.py SCORES_JSON PAIRS_JSON GEOMETRY_JSON PICKS_DIR VAL_AFBOX VAL_RUNTIME VAL_JSON OUT_MD

Data (all copies in scratch):
  SCORES_JSON    validate.py cache: per-frame merged12b inputs on the judged 480 px crop (H, C)
  PAIRS_JSON     2026-10-18-blackstrip-collect.py pairs: the Frame Noise line of every crop frame (for Ln_ref)
  GEOMETRY_JSON  2026-10-18-stack-geometry.py: u_geo = log2 D of every stack frame (owner picks + sweep geometry, HUMAN-derived)
  PICKS_DIR      {H,C}/picks.csv, copies of the owner's picks (HUMAN), for pair agreement
  VAL_*          validation set (40 bursts): AF-box inputs (valset/afbox3.json), the runtime's burst terms gd_z / bl_rel
                 (val_runtime_v2.json), the Frame Noise lines of the AF boxes (blackstrip-collect.py val). No labels.

Models, all with u_hat in log2 sensor px and p = sigmoid(k (log2 3 - u_hat)), k = pi / (sqrt 3 s):
  M0  merged12b as shipped (rb_sn Ln)
  M1  stage B refit on the stacks, rb_sn Ln, stage A as shipped
  M2  stage B refit on the stacks, Ln_ref (Frame Noise at a reference exposure, notes/eagle/2026-10-18-rawnoise-blackstrip.md)
  M3  stage A + B refit on the stacks with Ln_ref: ridge least squares of u_geo on [1, Ln, the 11 burst-centred PHI terms,
      med z_fa_tile75, med z_x_E] (ridge lam on the standardised PHI columns only); fit rows: stacks with >= MIN_PAIRS owner pairs
  M4  M3 with rb_sn Ln (control)
  M6  merged12b with b_C from M5's within-burst calibration (shipped Ln and absolute terms)
  M5  calibration-inverse stage B with Ln_ref: C = alpha_burst + g u_geo near focus, inverted (u_hat = (C - alpha) / g);
      the noise prior b_Ln fixed at the field refit (the stacks span ISO 2000 to 51200 only)
Hold-out: leave one scene out (H 6 scenes, C 9 scene groups; refit-pilot scene_of) and leave one ISO band out. Levels: option B
with the airy floor of merged12c (level_du, branch level-airy-floor, copied here)."""

import importlib.util
import json
import math
import os
import sys
from collections import defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, REPO)


def _mod(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


E = _mod('bse', '2026-10-18-blackstrip-eval.py')
A = _mod('pilot', '2026-10-18-refit-pilot.py')
V, merged = E.V, E.merged
PHI = merged.PHI
LAM = float(os.environ.get('STACK_LAM', '3'))
UCAP = float(
    os.environ.get('STACK_UCAP', '3.0')
)  # the fit target is min(u_geo, UCAP): beyond 8 px every reading saturates and every level is very soft
MIN_PAIRS = int(
    os.environ.get('STACK_MIN_PAIRS', '20')
)  # a stack's geometric target enters the fit only with this many owner pairs
SHIP_K = merged.K_SLOPE
D_B, CAPS_B = merged.LEVEL_SETS['B']['d'], merged.LEVEL_SETS['B']['caps']


def level_du(uhat, airy):
    """merged12c (branch level-airy-floor, field/merged.py level_du): du of the diffraction-floored blur"""
    uhat, airy = np.asarray(uhat, float), np.asarray(airy, float)
    uf = np.maximum(uhat, np.log2(np.where(airy > 0, airy, np.nan)))
    uf = np.where(np.isfinite(uf), uf, uhat)
    return uf - uf.min()


BANDS_S = (
    0.5,
    1.25,
    2.0,
)  # stack-calibrated relative bands (log2 px of the physical blur): the owner's levels on stack 9641-9670


def levels(uhat, airy, capped, floor=False, d=None):
    """option B levels (d: other relative bands); floor True: merged12c's airy floor (rejected by the owner, shown for reference)"""
    uhat, airy = np.asarray(uhat, float), np.asarray(airy, float)
    du = level_du(uhat, airy) if floor else uhat - uhat.min()
    rel = sum((du > x).astype(int) for x in (d or D_B))
    ab = sum((2.0**uhat > np.hypot(c, airy)).astype(int) for c in CAPS_B)
    return np.where(capped, np.maximum(np.maximum(rel, ab), 1), np.maximum(rel, ab))


class Ln_ref:
    """Ln from the Frame Noise reference noise sn_ref, origin chosen so that its median over the fit frames equals the median
    of the shipped Ln there (the stage-A interaction weights keep their scale); lo / hi = p2 / p98 over the fit frames"""

    def __init__(self, f_ref, K, sn, ln_ship):
        self.f_ref, self.K = f_ref, K
        x = np.log2(np.array(sn))
        self.off = float(np.median(x) - np.median(ln_ship))
        self.lo, self.hi = (float(v) for v in np.percentile(x - self.off, [2, 98]))

    def __call__(self, sn):
        return None if sn is None else min(self.hi, max(self.lo, math.log2(sn) - self.off))


def burst_design(fe, Ls):
    """per frame [1, Ln, PHI centred (11), med z_tile75, med z_x_E] and C (shipped stage A) for the main-model frames of one burst.
    fe: merged inputs; Ls: per frame Ln (or None: the frame has no RAW reading) -> (rows dict i -> x (16,), C dict)"""
    idx = [i for i, L in enumerate(Ls) if L is not None]
    if not idx:
        return {}, {}
    # merged.phi_matrix with our own Ln: compute the inputs, replace L
    ins = [merged._inputs(fe[i]) for i in idx]
    L = np.array([Ls[i] for i in idx], float)
    Z = np.array([x[1] for x in ins], float).reshape(-1, 3)
    xr, bl, les = (np.array([x[k] for x in ins], float) for k in (2, 3, 4))
    P = np.column_stack(
        [Z[:, 0], Z[:, 1], Z[:, 2], L * Z[:, 0], L * Z[:, 1], L * Z[:, 2], xr, bl, L * bl, les, L * les]
    )
    D, med = merged.centre(P)
    rows, C = {}, {}
    for k, i in enumerate(idx):
        rows[i] = np.concatenate([[1.0, L[k]], D[k], [med[1], med[2]]])
        C[i] = float(D[k] @ merged.STAGE_A)
    return rows, C


def ridge(X, y, lam, pen):
    """least squares with ridge lam on the columns pen (standardised by their sd)"""
    sd = X.std(0) + 1e-9
    Xs = X.copy()
    Xs[:, pen] = X[:, pen] / sd[pen]
    R = np.zeros(X.shape[1])
    R[pen] = lam
    w = np.linalg.solve(Xs.T @ Xs + np.diag(R), Xs.T @ y)
    w[pen] = w[pen] / sd[pen]
    return w


def spearman(a, b):
    ra, rb = np.argsort(np.argsort(a)), np.argsort(np.argsort(b))
    return float(np.corrcoef(ra, rb)[0, 1])


def main():
    scores_json, pairs_json, geo_json, picks_dir, val_afbox, val_runtime, val_json, out_md = sys.argv[1:9]
    cache = json.load(open(scores_json))
    meas = json.load(open(pairs_json))
    geo = json.load(open(geo_json))
    f_ref, K = E.calib([m for b in meas.values() for m in b.values()])

    # frames of the stacks
    F = []  # dict(ck, i, name, set, scene, iso, u, airy, fe, sn_ref, ln_ship)
    for ck, g in geo.items():
        e = cache[ck]
        s, key, crop = ck.split('|')
        scene = A.scene_of(s, key)[0]
        for i, (n, f) in enumerate(zip(e['names'], e['frames'])):
            m = meas.get(ck, {}).get(n) or {}
            F.append(
                dict(
                    ck=ck,
                    i=i,
                    name=n,
                    set=s,
                    scene=scene,
                    iso=e['iso'],
                    u=g['u'].get(n),
                    airy=g['airy'].get(n, 0.0),
                    fe=E.feat(f),
                    sn_ref=E.sn_ref(m, f_ref, K) if m else None,
                    ln_ship=merged.noise_term(E.feat(f)),
                )
            )
    ok = [f for f in F if f['sn_ref'] and f['ln_ship'] is not None]
    lref = Ln_ref(f_ref, K, [f['sn_ref'] for f in ok], [f['ln_ship'] for f in ok])
    bursts = defaultdict(list)
    for f in F:
        bursts[f['ck']].append(f)
    for ck, fs in bursts.items():
        fs.sort(key=lambda f: f['i'])
        for kind in ('ship', 'ref'):
            Ls = [
                f['ln_ship'] if kind == 'ship' else (lref(f['sn_ref']) if f['ln_ship'] is not None else None)
                for f in fs
            ]
            rows, C = burst_design([f['fe'] for f in fs], Ls)
            for k, f in enumerate(fs):
                f['x_' + kind] = rows.get(k)
                f['C_' + kind] = C.get(k)

    md = [
        '# merged12 refit on the labelled focus stacks (eagle prototype 2026-10-18)',
        '',
        f'Ln_ref: log2(sn_ref) - {lref.off:.3f}, clip [{lref.lo:.3f}, {lref.hi:.3f}] (sn_ref: f_ref {f_ref:.5f}, K {K:.2f}). '
        f'Ridge lam {LAM} (M3, M4).',
        '',
    ]

    # design per model: (feature vector of a frame) and which columns are fitted
    def xvec(f, model):
        if model in ('M0', 'M1', 'M4', 'M6'):
            x = f['x_ship']
            c = f['C_ship']
        else:
            x = f['x_ref']
            c = f['C_ref']
        if x is None:
            return None
        if model in ('M0', 'M1', 'M2', 'M5', 'M6'):
            return np.array([1.0, x[1], c, x[13], x[14]])  # stage B design
        return x  # M3 / M4: 16 columns

    SHIP = np.array([merged.STAGE_B[0], merged.STAGE_B[1], merged.STAGE_B[2], merged.STAGE_B[4], merged.STAGE_B[5]])
    models = ('M0', 'M1', 'M2', 'M3', 'M4', 'M5', 'M6')

    def fit(model, rows):
        X = np.array([xvec(f, model) for f in rows])
        y = np.array([min(f['u'], UCAP) for f in rows])
        if model == 'M0':
            return SHIP
        if model in ('M1', 'M2'):
            return np.linalg.lstsq(X, y, rcond=None)[0]
        if model == 'M6':
            # merged12b with only the within-burst scale b_C taken from the stacks (M5's calibration slope 1 / g, on the
            # shipped Ln): the absolute part (b0, b_Ln, the burst-median terms) stays the field fit
            w = SHIP.copy()
            w[2] = fit('M5', rows)[2]
            return w
        if model == 'M5':
            # calibration, then inversion (the geometric u is the accurate variable, C the noisy reading of it):
            # 1. C_i = alpha_burst + g u_i on the frames in the decision range (u_geo <= UCAP + 0.5), burst fixed effects
            # 2. alpha_burst = a0 - g bLn Ln_burst with bLn fixed at the field refit (0.457, R frames, rawnoise note
            #    section 4): the stacks span ISO 2000 to 51200 only, so they cannot fit the noise prior
            # 3. u_hat = (C - alpha) / g = -a0 / g + bLn Ln + C / g: a stage-B row [b0, bLn, bC, 0, 0]
            B_LN = 0.457
            near = [k for k, f in enumerate(rows) if f['u'] <= UCAP + 0.5]
            cks = sorted({rows[k]['ck'] for k in near})
            ci = {c: j for j, c in enumerate(cks)}
            D = np.zeros((len(near), len(cks) + 1))
            yy = np.zeros(len(near))
            for r_, k in enumerate(near):
                D[r_, ci[rows[k]['ck']]] = 1.0
                D[r_, -1] = rows[k]['u']
                yy[r_] = X[k, 2]
            th = np.linalg.lstsq(D, yy, rcond=None)[0]
            g = th[-1]
            Ln_b = {c: np.mean([X[k, 1] for k in near if rows[k]['ck'] == c]) for c in cks}
            a0 = float(np.mean([th[ci[c]] + g * B_LN * Ln_b[c] for c in cks]))
            return np.array([-a0 / g, B_LN, 1.0 / g, 0.0, 0.0])
        return ridge(X, y, LAM, list(range(2, 13)))

    lab = [
        f
        for f in F
        if f['u'] is not None
        and geo[f['ck']]['n_pairs'] >= MIN_PAIRS
        and xvec(f, 'M2') is not None
        and xvec(f, 'M0') is not None
    ]
    md.append(
        f'Fit frames (geometric target and a RAW reading): {len(lab)} in {len({f["ck"] for f in lab})} stacks, '
        f'{len({f["scene"] for f in lab})} scenes.'
    )
    md.append('')

    # held-out predictions
    def heldout(group_of):
        pred = {m: {} for m in models}
        groups = sorted({group_of(f) for f in lab})
        for g in groups:
            tr = [f for f in lab if group_of(f) != g]
            for m in models:
                w = fit(m, tr)
                for f in F:
                    if group_of(f) == g:
                        x = xvec(f, m)
                        if x is not None:
                            pred[m][(f['ck'], f['i'])] = float(x @ w)
        return pred

    loso = heldout(lambda f: f['scene'])

    def band(iso):
        return next(b for b, lo, hi in V.BANDS if lo <= (iso or 0) < hi)

    lobo = heldout(lambda f: band(f['iso']))
    full = {m: fit(m, lab) for m in models}

    md += ['## Coefficients, all stacks', '']
    md += ['| model | coefficients |', '|---|---|']
    names_b = ['b0', 'b_Ln', 'b_C', 'b_zt', 'b_zx']
    names_ab = ['b0', 'b_Ln'] + list(PHI) + ['b_zt', 'b_zx']
    for m in models:
        nm = names_b if m in ('M0', 'M1', 'M2', 'M5', 'M6') else names_ab
        md.append(f'| {m} | ' + ', '.join(f'{n} {v:+.3f}' for n, v in zip(nm, full[m])) + ' |')
    md.append('')

    # error of u_hat against u_geo, held out
    for title, pred in (('leave one scene out', loso), ('leave one ISO band out', lobo)):
        md += [
            f'## u_hat against the geometric blur, {title} (frames with u_geo <= {UCAP}, fit target min(u_geo, {UCAP}))',
            '',
        ]
        md += [
            '| model | set | frames | rmse log2 | bias | Spearman | within-stack Spearman (median) | s -> k |',
            '|---|---|---|---|---|---|---|---|',
        ]
        for m in models:
            for s in ('H', 'C', 'all'):
                fr = [f for f in lab if (s == 'all' or f['set'] == s) and (f['ck'], f['i']) in pred[m]]
                if not fr:
                    continue
                fr = [f for f in fr if f['u'] <= UCAP]  # the decision range: geometric blur up to 2^UCAP px
                uh = np.array([pred[m][(f['ck'], f['i'])] for f in fr])
                u = np.array([f['u'] for f in fr])
                r = uh - u
                wi = []
                for ck in {f['ck'] for f in fr}:
                    sel = [j for j, f in enumerate(fr) if f['ck'] == ck]
                    if len(sel) >= 4:
                        wi.append(spearman(uh[sel], u[sel]))
                srms = float(np.sqrt(np.mean(r**2)))
                md.append(
                    f'| {m} | {s} | {len(fr)} | {srms:.3f} | {np.mean(r):+.3f} | {spearman(uh, u):.3f} | {np.median(wi):.3f} | '
                    f'{math.pi / (math.sqrt(3) * srms):.3f} |'
                )
        md.append('')

    # pair agreement (owner picks), held-out scores, paired against M0
    sets = {s: V.read_picks(os.path.join(picks_dir, s, 'picks.csv'), s) for s in ('H', 'C')}
    byname = {(f['ck'], f['name']): f for f in F}
    for title, pred in (('leave one scene out', loso), ('leave one ISO band out', lobo)):
        recs = []
        for s, groups in sets.items():
            for (key, crop), g in groups.items():
                ck = f'{s}|{key}|{crop}'
                if ck not in geo:
                    continue
                for a, b, pick, kind in g['rows'].values():
                    if pick == 'T' or (ck, a) not in byname or (ck, b) not in byname:
                        continue
                    fa, fb = byname[(ck, a)], byname[(ck, b)]
                    sc = {}
                    for m in models:
                        ua, ub = pred[m].get((ck, fa['i'])), pred[m].get((ck, fb['i']))
                        sc[m] = (None if ua is None else -ua, None if ub is None else -ub)
                    sc['u_geo'] = (None if fa['u'] is None else -fa['u'], None if fb['u'] is None else -fb['u'])
                    recs.append(dict(set=s, burst=ck, iso=cache[ck]['iso'], pick=1 if pick == 'L' else -1, s=sc))
        V.COLS = tuple((c, c) for c in models + ('u_geo',))
        rng = np.random.default_rng(1)
        md += [f'## Pair agreement (owner picks, HUMAN), {title}; u_geo is the target itself (in-sample)', '']

        def table(rs, t):
            bu = {b: i for i, b in enumerate(sorted({r['burst'] for r in rs}))}
            bi = np.array([bu[r['burst']] for r in rs])
            ref = V.agree_vec(rs, 'M0')
            out = [
                f'### {t}: {len(rs)} pairs, {len(bu)} stacks',
                '',
                '| model | agreement % | paired vs M0 |',
                '|---|---|---|',
            ]
            for c, _l in V.COLS:
                v = V.agree_vec(rs, c)
                mm = ~np.isnan(v)
                a_ = V.boot(bi[mm], v[mm], np.ones(mm.sum()), 2000, rng)
                both = mm & ~np.isnan(ref)
                d = V.boot(bi[both], v[both] - ref[both], np.ones(both.sum()), 2000, rng) if both.sum() else None
                out.append(f'| {c} | {V.fmt(a_)} | {V.fmt_d(d)} |')
            return out + ['']

        for s in ('H', 'C'):
            md += table([r for r in recs if r['set'] == s], f'set {s}')
        for bn, lo, hi in V.BANDS:
            rs = [r for r in recs if lo <= (r['iso'] or 0) < hi]
            if rs:
                md += table(rs, f'H+C, ISO {bn}')
        md += table(recs, 'H+C')

    # level shares and level agreement with the geometric level on the stacks (LOSO u_hat)
    for lvname, lvkw in (
        ('option B, no floor', {}),
        ('option B with the airy floor (merged12c)', dict(floor=True)),
        ('stack bands 0.5 / 1.25 / 2.0, no floor', dict(d=BANDS_S)),
    ):
        md += [
            f'## Levels on the stacks ({lvname}), leave one scene out; the geometric level (same rule on u_geo) only on the fit stacks',
            '',
        ]
        md += [
            '| model | sharp % | likely % | soft % | very soft % | exact with geometric level % | within one % |',
            '|---|---|---|---|---|---|---|',
        ]
        geo_lv = {}
        for ck, fs in bursts.items():
            fl = [f for f in fs if f['u'] is not None]
            if not fl or geo[ck]['n_pairs'] < MIN_PAIRS:
                continue
            lv = levels(
                np.array([f['u'] for f in fl]), np.array([f['airy'] for f in fl]), np.zeros(len(fl), bool), **lvkw
            )
            for f, l in zip(fl, lv):
                geo_lv[(ck, f['i'])] = int(l)
        for m in list(models) + ['u_geo']:
            cnt, ex, w1, n = np.zeros(4), 0, 0, 0
            for ck, fs in bursts.items():
                if m == 'u_geo':
                    fl = [f for f in fs if f['u'] is not None]
                    uh = np.array([f['u'] for f in fl])
                else:
                    fl = [f for f in fs if (ck, f['i']) in loso[m]]
                    uh = np.array([loso[m][(ck, f['i'])] for f in fl])
                if not fl:
                    continue
                capped = np.array([bool(merged.cap_why(f['fe'])) for f in fl])
                lv = levels(uh, np.array([f['airy'] for f in fl]), capped, **lvkw)
                for f, l in zip(fl, lv):
                    cnt[l] += 1
                    g = geo_lv.get((ck, f['i']))
                    if g is not None:
                        n += 1
                        ex += int(l == g)
                        w1 += int(abs(l - g) <= 1)
            md.append(
                f'| {m} | '
                + ' | '.join(f'{100 * c / cnt.sum():.1f}' for c in cnt)
                + f' | {100 * ex / max(n, 1):.1f} | {100 * w1 / max(n, 1):.1f} |'
            )
        md.append('')

    # validation set: AF-box inputs + the runtime's burst terms; full-fit weights
    vr = json.load(open(val_afbox))
    vrt = json.load(open(val_runtime))
    vm = json.load(open(val_json))
    burst_terms = {}
    for d, b in vrt.items():
        rel_dir = os.path.basename(d).replace('__', '/')
        for fr in b['frames']:
            burst_terms[f"{rel_dir}/{fr['file']}"] = (fr.get('gd_z'), fr.get('bl_rel'), fr.get('mg_uhat'))
    vb = defaultdict(list)
    for rel in sorted(vr):
        if 'err' not in vr[rel]:
            vb[os.path.dirname(rel)].append(rel)
    md += [
        '## Level shares on the 40 validation bursts (AF box + the runtime burst terms; no labels; full-fit weights)',
        '',
    ]
    md += [
        '| model | frames | sharp % | likely % | soft % | very soft % | ISO >= 6400 sharp / likely / soft / very soft |',
        '|---|---|---|---|---|---|---|',
    ]
    chk = []
    LVV = (('B', {}), ('B+floor', dict(floor=True)), ('stack bands', dict(d=BANDS_S)))
    for m in models:
        cntv = {k: (np.zeros(4), np.zeros(4)) for k, _ in LVV}
        for b, rels in vb.items():
            fs = []
            for rel in rels:
                r = vr[rel]
                gd, blr, uh_rt = burst_terms.get(rel, (None, None, None))
                fe = dict(
                    fa_p=r.get('lib_p'),
                    fa_tile75=r.get('fa_tile75'),
                    rb_sn=r.get('rb_sn'),
                    es_n50=r.get('es_n50'),
                    x_E=r.get('x_E'),
                    gd_z=gd,
                    bl_rel=blr,
                )
                mm = vm.get(rel) or {}
                fs.append(
                    dict(
                        fe=fe,
                        iso=r.get('iso'),
                        airy=merged.airy_px(r.get('fnum'), r.get('sensor_diag'), r.get('img_w'), r.get('img_h')),
                        ln_ship=merged.noise_term(fe),
                        sn_ref=E.sn_ref(mm, f_ref, K) if mm and 'err' not in mm else None,
                        uh_rt=uh_rt,
                    )
                )
            kind = 'ship' if m in ('M0', 'M1', 'M4', 'M6') else 'ref'
            Ls = [
                f['ln_ship']
                if kind == 'ship'
                else (lref(f['sn_ref']) if f['ln_ship'] is not None and f['sn_ref'] else None)
                for f in fs
            ]
            rows, C = burst_design([f['fe'] for f in fs], Ls)
            idx = sorted(rows)
            if not idx:
                continue
            X = []
            for i in idx:
                x = rows[i]
                X.append(np.array([1.0, x[1], C[i], x[13], x[14]]) if m in ('M0', 'M1', 'M2', 'M5', 'M6') else x)
            uh = np.array(X) @ full[m]
            if m == 'M0':
                chk += [abs(u - fs[i]['uh_rt']) for u, i in zip(uh, idx) if fs[i]['uh_rt'] is not None]
            capped = np.array([bool(merged.cap_why(fs[i]['fe'])) for i in idx])
            for k, kw in LVV:
                cnt, hb = cntv[k]
                lv = levels(uh, np.array([fs[i]['airy'] for i in idx]), capped, **kw)
                for i, l in zip(idx, lv):
                    cnt[l] += 1
                    if (fs[i]['iso'] or 0) >= 6400:
                        hb[l] += 1
        for k, _kw in LVV:
            cnt, hb = cntv[k]
            md.append(
                f'| {m} {k} | {int(cnt.sum())} | '
                + ' | '.join(f'{100 * c / cnt.sum():.1f}' for c in cnt)
                + ' | '
                + ' / '.join(f'{100 * c / max(hb.sum(), 1):.1f}' for c in hb)
                + ' |'
            )
    md += [
        '',
        f'M0 reproduction of the runtime u_hat on the validation set: median |d| {np.median(chk):.3f}, p90 {np.percentile(chk, 90):.3f} log2 ({len(chk)} frames)',
        '',
    ]

    # the owner's level labels on stack 9641-9670 (HUMAN, 2026-10-18): 9655, 9656 sharp; 9654 likely; 9653, 9657, 9658 and beyond
    # soft or worse. Per model: held-out (LOSO) u_hat, du, levels, the shipped p and a p tied to the level rule
    def uh_full(fs, m, w, drop_burst=False):
        kind = 'ship' if m in ('M0', 'M1', 'M4', 'M6') else 'ref'
        fe = [dict(f['fe'], gd_z=None, bl_rel=None) if drop_burst else f['fe'] for f in fs]
        Ls = [
            f['ln_ship']
            if kind == 'ship'
            else (lref(f['sn_ref']) if f['ln_ship'] is not None and f['sn_ref'] else None)
            for f in fs
        ]
        rows, C = burst_design(fe, Ls)
        out = {}
        for i, x in rows.items():
            xx = np.array([1.0, x[1], C[i], x[13], x[14]]) if m in ('M0', 'M1', 'M2', 'M5', 'M6') else x
            out[i] = float(xx @ w)
        return out

    owner = {
        'R52_9655.CR3': 0,
        'R52_9656.CR3': 0,
        'R52_9654.CR3': 1,
        'R52_9653.CR3': 2,
        'R52_9657.CR3': 2,
        'R52_9658.CR3': 2,
    }
    ck9 = next((ck for ck in bursts if 'R52_9650' in ck), None)
    if ck9:
        fs = bursts[ck9]
        md += [
            '## Stack 9641-9670 (window 9650-9661): the owner\'s levels (HUMAN) against each model',
            '',
            'p_ship = sigmoid(k (log2 3 - u_hat)); p_lvl = sigmoid(k min(d1 - du, log2 hypot(L1, airy) - u_hat)) with option B d1 0.25, L1 1.5 px (the p of the sharp level); k = merged12b K_SLOPE.',
            '',
        ]
        md += [
            '| model | frame | owner | px (2^u_hat) | du | level B | level stack bands | p_ship | p_lvl |',
            '|---|---|---|---|---|---|---|---|---|',
        ]
        LV = ('sharp', 'likely', 'soft', 'verysoft')
        for m in list(models) + ['u_geo']:
            fl = [f for f in fs if (m == 'u_geo' and f['u'] is not None) or (m != 'u_geo' and (ck9, f['i']) in loso[m])]
            uh = np.array([f['u'] if m == 'u_geo' else loso[m][(ck9, f['i'])] for f in fl])
            ai = np.array([f['airy'] for f in fl])
            cp = np.zeros(len(fl), bool) if m == 'u_geo' else np.array([bool(merged.cap_why(f['fe'])) for f in fl])
            lb, ls = levels(uh, ai, cp), levels(uh, ai, cp, d=BANDS_S)
            du = uh - uh.min()
            for f, u_, d_, a_, b_, c_ in zip(fl, uh, du, ai, lb, ls):
                if f['name'] not in owner:
                    continue
                ps = 1 / (1 + math.exp(-SHIP_K * (math.log2(3) - u_)))
                pl = 1 / (1 + math.exp(-SHIP_K * min(D_B[0] - d_, math.log2(math.hypot(CAPS_B[0], a_)) - u_)))
                md.append(
                    f"| {m} | {f['name'][:8]} | {LV[owner[f['name']]]} | {2**u_:.2f} | {d_:.2f} | {LV[b_]} | {LV[c_]} | {ps:.3f} | {pl:.3f} |"
                )
        md.append('')

    # how much the burst terms (Green Detail, Band Ladder) move the logit: with them against without (as before registration)
    md += [
        '## Burst terms swing (stack frames): |logit with GD + BL - logit without| (full-fit weights, k = K_SLOPE)',
        '',
    ]
    md += ['| model | median | p90 | max | frame 9653 with / without (logit) |', '|---|---|---|---|---|']
    for m in ('M0', 'M3', 'M5', 'M6'):
        dd, f9 = [], ''
        for ck, fs in bursts.items():
            a_ = uh_full(fs, m, full[m])
            b_ = uh_full(fs, m, full[m], drop_burst=True)
            for i in a_:
                if i in b_:
                    dd.append(abs(SHIP_K * (a_[i] - b_[i])))
                    if ck == ck9 and fs[i]['name'] == 'R52_9653.CR3':
                        f9 = f'{SHIP_K * (math.log2(3) - a_[i]):+.2f} / {SHIP_K * (math.log2(3) - b_[i]):+.2f}'
        md.append(f'| {m} | {np.median(dd):.2f} | {np.percentile(dd, 90):.2f} | {max(dd):.2f} | {f9} |')
    md.append('')

    # the fitted floor per stack against the predicted system floor
    md += [
        '## Floor per stack: fitted D0 = hypot(airy, F) against the predicted system floor',
        '',
        'airy here is merged.AIRY_UM: the equal-disc diameter 0.958 um x N / pitch (about 4.15 x the Gaussian sigma 0.42 lambda N, lambda 0.55 um, of field/diffraction.py). Predicted floor = hypot(airy, pixel aperture 1.20 px equal-disc (box sigma 1 / sqrt 12 px x 4.15)); the low-pass filter and the lens are not included (no source). The anchor px scale (pairs.py disc diameter) is the scale of D0.',
        '',
    ]
    md += [
        '| stack | set | ISO | N airy px | fitted F | fitted D0 | predicted floor | owner pairs |',
        '|---|---|---|---|---|---|---|---|',
    ]
    for ck, g in geo.items():
        ai = float(np.median(list(g['airy'].values()) or [0.0]))
        D0 = math.hypot(ai, g['F'])
        md.append(
            f"| {ck.split('|')[1]} | {g['set']} | {cache[ck]['iso']} | {ai:.2f} | {g['F']:.2f} | {D0:.2f} | {math.hypot(ai, 1.20):.2f} | {g['n_pairs']} |"
        )
    md.append('')

    with open(out_md, 'w') as f:
        f.write('\n'.join(md))
    print('\n'.join(md))


if __name__ == '__main__':
    main()
