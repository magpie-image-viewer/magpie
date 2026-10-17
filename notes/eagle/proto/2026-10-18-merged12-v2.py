#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-18). merged12 v2: stage B with the direct terms at their burst median.
"""Why: the runtime orders the frames of a burst by u_hat (stage B). In v1, u_hat carried the frame's own z_fa_p,
z_fa_tile75, z_x_E and les, fitted for the absolute level on 283 set-R frames; within a burst those direct terms work
against the pair-fitted C and scramble the order (coder, owner's picks: H 69.5 against stage A 93.2). v2 (lead decision,
option 1): each direct term enters u_hat at its BURST MEDIAN, so inside a burst u_hat differs only through C and Ln, and the
burst keeps an absolute level from its median edge readings.

  u_hat(f) = b0 + bL Ln(f) + bC C(f) + sum_k bk med_burst(d_k),  d = (z_fa_p, z_fa_tile75, z_x_E, les)
  med_burst(d_k): median over the burst's frames WITH A RAW READING (rb_sn present); les over the frames that have one
  (es_n50 > 0), 0 when none has; z_k always exists (MAIN median fill, clip +-6).
  p = sigmoid(k (log2 3 - u_hat)), k = pi / (sqrt 3 s), s = rms of the leave-one-burst-out residuals.

Labels: HUMAN only (the owner's pair picks of H, C, P, R; the pair-fit u of the R frames from those picks and the anchor
pairs; the near-miss grades N as a check). Env REFIT_SCRATCH. Writes merged12_coef_v2.json, merged12_levels_v2.json."""

import csv
import importlib.util
import json
import math
import os
from collections import Counter, defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


A = _load('pilot', '2026-10-18-refit-pilot.py')
M12 = _load('m12', '2026-10-18-merged12-fit.py')
L4 = _load('lv4', '2026-10-18-levels4.py')
S = A.S
PHI = M12.PHI
CO1 = json.load(open(os.path.join(S, 'merged12_coef.json')))
W1 = np.array([CO1['w_stageA'][n] for n in PHI])
CB1 = np.array(CO1['stageB_coef'])
DIRECT = ('z_fa_p', 'z_fa_tile75', 'z_x_E', 'les')
LOG2_3 = math.log2(3.0)
D_B = (0.25, 0.75, 1.5)  # option B relative bands, log2 px over the burst best
CAPS_B = (1.5, 3.0, 6.0)  # option B absolute caps, px, combined with the frame's airy by hypot
# variant switch: env M12V2_DROP = comma list of direct terms whose burst median is left out of stage B (coefficient 0)
DROP = tuple(x for x in os.environ.get('M12V2_DROP', '').split(',') if x)
SUFFIX = os.environ.get('M12V2_SUFFIX', '')


# ---------------------------------------------------------------------------------------------------------------------
# per-burst quantities
# ---------------------------------------------------------------------------------------------------------------------
def has_raw(f):
    return A.num(f.get('rb_sn')) is not None


def direct_vec(ff):
    """the per-frame direct terms (les None kept as None)"""
    return [ff['z_fa_p'], ff['z_fa_tile75'], ff['z_x_E'], ff['les']]


def burst_tables(frames):
    """phi matrix (NaN where a burst-relative reading is missing), Ln, per-frame direct terms, burst-median direct terms"""
    P = np.array([M12.phi(f) for f in frames])
    FF = [A.frame_feats(f) for f in frames]
    Ln = np.array([ff['Ln'] for ff in FF])
    Dv = [direct_vec(ff) for ff in FF]
    ok = [i for i, f in enumerate(frames) if has_raw(f)]
    med = []
    for k in range(4):
        vals = [Dv[i][k] for i in ok if Dv[i][k] is not None]
        med.append(float(np.median(vals)) if vals else 0.0)
    Dfr = np.array([[0.0 if x is None else x for x in d] for d in Dv])  # v1 convention: missing les -> 0
    return dict(P=P, Ln=Ln, Dfr=Dfr, Dmed=np.array(med), raw=np.array([has_raw(f) for f in frames]))


def centred_from(P, w):
    if not len(P):
        return np.zeros(0)
    med = np.nanmedian(P, 0)
    D = np.nan_to_num(np.where(np.isfinite(P), P - med, 0.0))
    return D @ w


def design(T, C, mode):
    """stage-B design rows for every frame of one burst: [1, Ln, C, 4 direct terms]; mode 'frame' (v1) or 'median' (v2)"""
    n = len(C)
    Dd = T['Dfr'] if mode == 'frame' else np.tile(T['Dmed'], (n, 1))
    if mode == 'median' and DROP:
        Dd = Dd.copy()
        for k in DROP:
            Dd[:, DIRECT.index(k)] = 0.0  # a zero column: least squares (min norm) gives it coefficient 0
    return np.column_stack([np.ones(n), T['Ln'], C, Dd])


def uhat_burst(T, w, cB, mode):
    C = centred_from(T['P'], w)
    return design(T, C, mode) @ cB


# ---------------------------------------------------------------------------------------------------------------------
# data
# ---------------------------------------------------------------------------------------------------------------------
def load_cache():
    cache = {}
    for f in ('val/scores.json', 'valR/scores.json'):
        cache.update(json.load(open(os.path.join(S, f))))
    return cache


def load_pairs(cache):
    """as pilot.load(), plus the burst key and the two frame indices"""
    recs = []
    for sname in ('H', 'C', 'P', 'R'):
        path = os.path.join(S, sname, 'picks.csv')
        if not os.path.isfile(path):
            continue
        for j in A.replay(path, sname):
            if A.excluded(sname, j['key']):
                continue
            ck = f"{sname}|{j['key']}|{j['crop']}"
            e = cache.get(ck)
            if not e:
                continue
            idx = {n: i for i, n in enumerate(e['names'])}
            if j['a'] not in idx or j['b'] not in idx:
                continue
            sc, tag = A.scene_of(sname, j['key'])
            sens = A.R_SENS.get(j['key'].split('+')[0].replace('.CR3', ''), '') if sname == 'R' else ''
            recs.append(
                dict(
                    set=sname,
                    kind=j['kind'],
                    key=j['key'],
                    scene=sc,
                    tag=tag,
                    sens=sens,
                    iso=e['iso'],
                    y=None if j['pick'] == 'T' else (1 if j['pick'] == 'L' else 0),
                    fa=e['frames'][idx[j['a']]],
                    fb=e['frames'][idx[j['b']]],
                    ck=ck,
                    ia=idx[j['a']],
                    ib=idx[j['b']],
                )
            )
    return recs


def stageB_rows(cache):
    fu = {
        r['frame']: (float(r['u_log2']), float(r['se_log2']), int(r['item']), float(r['airy_px']))
        for r in csv.DictReader(open(os.path.join(os.path.dirname(S), 'r1-weights', 'frames_u.csv')))
    }
    rows = []
    for ck, e in cache.items():
        if not ck.startswith('R|'):
            continue
        for i, (n, f) in enumerate(zip(e['names'], e['frames'])):
            if n not in fu or fu[n][1] >= 1.0 or not has_raw(f):
                continue
            rows.append(
                dict(
                    ck=ck,
                    i=i,
                    name=n,
                    u=fu[n][0],
                    burst=fu[n][2],
                    ship=f.get('logit_crop'),
                    p_ship=f.get('p_crop'),
                    folder=ck.split('|')[1].split('/')[0],
                    iso=e['iso'] or 0,
                    noedge=A.num(f.get('fa_tile75')) is None,
                    rb_sn=f['rb_sn'],
                )
            )
    return rows, fu


def spearman(a, b):
    return M12.spearman(a, b)


def lstsq(X, y):
    return np.linalg.lstsq(X, y, rcond=None)[0]


# ---------------------------------------------------------------------------------------------------------------------
def main():
    cache = load_cache()
    TB = {ck: burst_tables(e['frames']) for ck, e in cache.items()}
    recs = load_pairs(cache)
    dec = [r for r in recs if r['y'] is not None]
    rows, fu = stageB_rows(cache)
    u = np.array([r['u'] for r in rows])
    bu = np.array([r['burst'] for r in rows])
    print(f'pairs decided {len(dec)}; stage-B rows {len(rows)} in {len(set(bu))} bursts')

    w = A.full_fit(dec, PHI, 1.0)
    print(f'stage A full-fit weights equal v1: max |dw| {np.max(np.abs(w - W1)):.2e}')

    # ---- stage B, v1 (per-frame direct) and v2 (burst-median direct), all-data and LOBO
    def stage_b_X(wv, mode, rws=rows):
        Cs = {ck: centred_from(TB[ck]['P'], wv) for ck in {r['ck'] for r in rws}}
        return np.array([design(TB[r['ck']], Cs[r['ck']], mode)[r['i']] for r in rws])

    res = {}
    for lab, mode in (('v1 per-frame direct', 'frame'), ('v2 burst-median direct', 'median')):
        X = stage_b_X(w, mode)
        cB = lstsq(X, u)
        uh = np.zeros(len(u))
        for b in np.unique(bu):
            tr, te = bu != b, bu == b
            uh[te] = X[te] @ lstsq(X[tr], u[tr])
        s = float(np.sqrt(np.mean((uh - u) ** 2)))
        res[lab] = dict(cB=cB, uh=uh, s=s, k=math.pi / (math.sqrt(3) * s), mode=mode)
    # shipped reference (V0): u on [1, logit_crop, Ln]
    X0 = np.array([[1.0, r['ship'] or 0.0, A.frame_feats(cache[r['ck']]['frames'][r['i']])['Ln']] for r in rows])
    uh0 = np.zeros(len(u))
    for b in np.unique(bu):
        tr, te = bu != b, bu == b
        uh0[te] = X0[te] @ lstsq(X0[tr], u[tr])
    rng = np.random.default_rng(11)
    ub = np.unique(bu)
    idx = [np.concatenate([np.where(bu == b)[0] for b in rng.choice(ub, len(ub))]) for _ in range(1000)]
    print('\n## stage B (u, log2 sensor px; LOBO over 37 bursts)')
    names_b = ['b0', 'Ln', 'C', 'z_fa_p', 'z_fa_tile75', 'z_x_E', 'les']
    for lab, R in res.items():
        rho = spearman(R['uh'], u)
        rr = [spearman(R['uh'][i], u[i]) for i in idx]
        d0 = [spearman(R['uh'][i], u[i]) - spearman(uh0[i], u[i]) for i in idx]
        d1 = [spearman(R['uh'][i], u[i]) - spearman(res['v1 per-frame direct']['uh'][i], u[i]) for i in idx]
        print(
            f'  {lab}: coef '
            + ', '.join(f'{n} {c:+.6f}' for n, c in zip(names_b, R['cB']))
            + f'\n     s {R["s"]:.4f}, k {R["k"]:.4f}; Spearman {rho:.3f} [{np.percentile(rr, 2.5):.3f}, {np.percentile(rr, 97.5):.3f}]'
            f'; vs shipped {rho - spearman(uh0, u):+.3f} [{np.percentile(d0, 2.5):+.3f}, {np.percentile(d0, 97.5):+.3f}]'
            f'; vs v1 {rho - spearman(res["v1 per-frame direct"]["uh"], u):+.3f} [{np.percentile(d1, 2.5):+.3f}, {np.percentile(d1, 97.5):+.3f}]'
        )
    print(f'  shipped V0: Spearman {spearman(uh0, u):.3f}')
    # within-burst-only and between-burst Spearman (diagnostic): demeaned by burst
    for lab, R in res.items():
        wi = []
        for b in ub:
            m = bu == b
            if m.sum() >= 3:
                wi.append(spearman(R['uh'][m], u[m]))
        mb = [(np.mean(R['uh'][bu == b]), np.mean(u[bu == b])) for b in ub]
        print(
            f'  {lab}: mean within-burst Spearman {np.mean(wi):.3f} ({len(wi)} bursts >= 3 rows); burst-mean Spearman '
            f'{spearman(np.array([x for x, _ in mb]), np.array([y for _, y in mb])):.3f}'
        )

    # ---- N grades (human), LOBO p
    N = {}
    for r in csv.DictReader(open(os.path.join(os.path.dirname(S), 'nn-design', 'tables', 'N.csv'))):
        N[(r['path'].split('/')[-2], r['path'].split('/')[-1])] = r['grade']
    gi = [i for i, r in enumerate(rows) if (r['folder'], r['name']) in N]
    gs = np.array([N[(rows[i]['folder'], rows[i]['name'])] == 'sharp' for i in gi])

    def auc(sc):
        pos, neg = sc[gs], sc[~gs]
        return float(np.mean([(a > b) + 0.5 * (a == b) for a in pos for b in neg]))

    pc = np.array([r['p_ship'] or 0 for r in rows])
    print(f'\n## N grades on {len(gi)} stage-B frames ({gs.sum()} sharp), AUC sharp vs slight/soft')
    for lab, R in res.items():
        print(f'  {lab}: {auc(-R["uh"][gi]):.3f}')
    print(f'  shipped p_crop: {auc(pc[gi]):.3f}')

    # ---- pair agreement
    G = dict(A.groups(dec))
    for sn in ('H', 'C', 'P', 'R'):
        G['set ' + sn] = np.array([r['set'] == sn for r in dec])
    order = [
        'all',
        'set H',
        'set C',
        'set P',
        'set R',
        'C-full',
        'C+P sharp',
        'ISO <1600',
        'ISO 1600-5000',
        'ISO >=6400',
    ]
    ref = A.agree(dec, A.col_diff(dec, 'logit_crop'))

    def dvals(wv, cB, mode, cks=None):
        UH = {}
        out = np.full(len(dec), np.nan)
        for i, r in enumerate(dec):
            if cks is not None and r['ck'] not in cks:
                continue
            if r['ck'] not in UH:
                UH[r['ck']] = uhat_burst(TB[r['ck']], wv, cB, mode)
            uu = UH[r['ck']]
            out[i] = uu[r['ib']] - uu[r['ia']]  # > 0: a sharper (smaller u)
        return out

    def table(title, dv, extra=None):
        v = A.agree(dec, dv)
        print(f'\n## {title}')
        for g in order:
            m = G[g]
            rs = A.sub(dec, m)
            line = f'  {g:14s} {A.fmt(A.boot(rs, v[m]))}  vs shipped {A.fmt(A.boot(rs, v[m], ref[m]), sign=True)}'
            if extra is not None:
                line += f'  vs stage A {A.fmt(A.boot(rs, v[m], extra[m]), sign=True)}'
            print(line)
        return v

    print(
        '\n# pair agreement, owner picks (human); a pair agrees when the frame the owner picked has the smaller u_hat'
    )
    vA_full = A.agree(dec, A.diff_matrix(dec, PHI) @ w)
    table('full-fit, v1 u_hat (per-frame direct): the runtime today', dvals(w, CB1, 'frame'), vA_full)
    cB2 = res['v2 burst-median direct']['cB']
    table('full-fit, v2 u_hat (burst-median direct), all-data stage B v2', dvals(w, cB2, 'median'), vA_full)
    # coder's check: v2 ordering with the v1 stage-B coefficients
    table('full-fit, v1 stage-B coefficients with burst-median direct terms (coder parity)', dvals(w, CB1, 'median'))

    # LOSO: stage A refit without the scene; stage B refit on the R rows outside the scene, C from the LOSO weights
    Xd = A.diff_matrix(dec, PHI)
    y = np.array([r['y'] for r in dec], float)
    sc = np.array([r['scene'] for r in dec])
    ck_scene = {}
    for r in dec:
        ck_scene.setdefault(r['ck'], r['scene'])
    row_scene = np.array([ck_scene.get(r['ck'], 'R-none:' + r['ck']) for r in rows])
    dA = np.zeros(len(dec))
    dB = np.full(len(dec), np.nan)
    for s_ in np.unique(sc):
        tr, te = sc != s_, sc == s_
        sd = Xd[tr].std(0) + 1e-9
        ws = A.fit_pairwise(Xd[tr] / sd, y[tr], 1.0) / sd
        dA[te] = Xd[te] @ ws
        keep = row_scene != s_
        Xs = stage_b_X(ws, 'median', [r for r, k in zip(rows, keep) if k])
        cBs = lstsq(Xs, u[keep])
        cks = {r['ck'] for r, t in zip(dec, te) if t}
        dd = dvals(ws, cBs, 'median', cks)
        dB[te] = dd[te]
    vA = A.agree(dec, dA)
    table('LOSO stage A (C alone), for reference', dA)
    table(
        'LOSO, v2 runtime ordering (u_hat with burst-median direct terms; stage A and B refit per held-out scene)',
        dB,
        vA,
    )

    # ---- levels, option B
    L4.L_CAPS = CAPS_B
    R2 = res['v2 burst-median direct']
    print(
        f'\n## levels, option B: d {D_B} log2 px, caps {CAPS_B} px with hypot(L, airy); cap at likely: no edge or rb_sn > {L4.SN_MAX}'
    )

    def burst_levels(frames, airys, wv, cB, mode, d):
        T = burst_tables(frames)
        uh = uhat_burst(T, wv, cB, mode)
        ok = [x for x, rw in zip(uh, T['raw']) if rw]
        out = []
        if not ok:
            return [(f.get('iso'), 'withheld') for f in frames], uh
        best = min(ok)
        for f, x, ai, rw in zip(frames, uh, airys, T['raw']):
            if not rw:
                out.append((f.get('iso'), 'withheld'))
                continue
            capped = A.num(f.get('fa_tile75')) is None or (A.num(f.get('rb_sn')) or 0) > L4.SN_MAX
            out.append((f.get('iso'), L4.level_of(x - best, x, ai, d, capped)))
        return out, uh

    vr = {
        rel: dict(r, fa_p=r.get('lib_p'))
        for rel, r in json.load(open(os.path.join(S, 'valset', 'afbox3.json'))).items()
        if 'err' not in r
    }
    vb = defaultdict(list)
    for rel in sorted(vr):
        vb[os.path.dirname(rel)].append(vr[rel])
    val = [(fr, [L4.airy_px(f.get('fnum'), L4.pitch_of(f)) for f in fr]) for fr in vb.values()]
    item_airy = {}
    for n, v in fu.items():
        item_airy.setdefault(v[2], v[3])
    rb = []
    for ck, e in cache.items():
        if not ck.startswith('R|'):
            continue
        ai = [fu[n][3] if n in fu else None for n in e['names']]
        a0 = next((x for x in ai if x is not None), 2.0)
        rb.append((ck, e, [a0 if x is None else x for x in ai]))

    def report(lab, wv, cB, mode, d):
        lv = []
        for fr, ai in val:
            lv += burst_levels(fr, ai, wv, cB, mode, d)[0]
        lvR, lvmap, uhR = [], {}, {}
        for ck, e, ai in rb:
            l, uh = burst_levels(e['frames'], ai, wv, cB, mode, d)
            lvR += l
            for i, (_, x) in enumerate(l):
                lvmap[(ck, i)] = x
        print(f'  {lab}, d {tuple(round(x, 2) for x in d)}:')
        print(
            f'     validation AF box ({len(lv)}): sharp / likely / soft / very soft / withheld % {L4.fmt(L4.shares([l for _, l in lv]))}'
        )
        for bn, lo, hi in A.BANDS:
            sb = [l for iso, l in lv if iso is not None and lo <= iso < hi]
            print(f'        ISO {bn} ({len(sb)}): {L4.fmt(L4.shares(sb))}')
        print(f'     R judged crop ({len(lvR)}): {L4.fmt(L4.shares([l for _, l in lvR]))}')
        ls = np.array([lvmap[(r['ck'], r['i'])] for r in rows])
        sharp = u < LOG2_3
        cs = ls == 0
        bp = [sharp[i][cs[i]].mean() if cs[i].any() else np.nan for i in idx]
        print(
            f'     R stage-B rows ({len(rows)}): called sharp {cs.sum()}, purity D < 3 px {sharp[cs].mean():.3f} '
            f'[{np.nanpercentile(bp, 2.5):.3f}, {np.nanpercentile(bp, 97.5):.3f}], reach {cs[sharp].mean():.3f}; '
            f'sharp+likely purity {sharp[ls <= 1].mean():.3f}, reach {(ls <= 1)[sharp].mean():.3f}'
        )
        return lv

    report('v1 (per-frame direct, v1 coefficients)', w, CB1, 'frame', D_B)
    report('v2 (burst-median direct, v2 coefficients)', w, cB2, 'median', D_B)
    # does the v2 within-burst spread differ from v1? (scale of du)
    sp1, sp2 = [], []
    for fr, ai in val:
        T = burst_tables(fr)
        for cB, mode, acc in ((CB1, 'frame', sp1), (cB2, 'median', sp2)):
            uh = uhat_burst(T, w, cB, mode)[T['raw']]
            if len(uh) > 1:
                acc.append(np.percentile(uh, 90) - uh.min())
    print(
        f'  validation bursts: median of (p90 - min) of u_hat, v1 {np.median(sp1):.3f}, v2 {np.median(sp2):.3f} log2 px'
    )
    for d in ((0.25, 0.75, 1.5), (0.2, 0.6, 1.2), (0.3, 0.9, 1.8), (0.15, 0.5, 1.0)):
        report('v2 band check', w, cB2, 'median', d)

    out = dict(
        change='v2: stage B direct terms (z_fa_p, z_fa_tile75, z_x_E, les) enter u_hat at their burst median over the '
        'frames with a RAW reading (les over frames with es_n50 > 0, else 0); within a burst u_hat differs only through Ln '
        'and C (lead decision 2026-10-18, option 1)',
        w_stageA=dict(zip(PHI, map(float, w))),
        stageB_design='v2 [1, Ln, C, med_burst z_fa_p, med_burst z_fa_tile75, med_burst z_x_E, med_burst les]',
        stageB_terms=names_b,
        stageB_coef=list(map(float, cB2)),
        stageB_dropped=list(DROP),
        k=R2['k'],
        s=R2['s'],
    )
    json.dump(out, open(os.path.join(S, f'merged12_coef_v2{SUFFIX}.json'), 'w'), indent=1)
    json.dump(
        dict(
            change='v2: option B (owner choice) on the v2 u_hat; bands unchanged from option B',
            d=list(D_B),
            caps_px=list(CAPS_B),
            airy_um_per_N=0.958,
            sn_max=L4.SN_MAX,
        ),
        open(os.path.join(S, f'merged12_levels_v2{SUFFIX}.json'), 'w'),
    )
    print('\nwritten merged12_coef_v2.json, merged12_levels_v2.json')


if __name__ == '__main__':
    main()
