# research spike, throwaway (Edge Spread, 2026-10-07). Not runtime. numpy only.
"""Evaluation of the Edge Spread readings on the graded frames, the round-3 picks and the round-2 tiles. Labels are the user's own
HUMAN grades and picks (none are agent labels). Scores are higher = sharper; nodetail and lowsnr (no sigma) count as the worst.

Readings: es (G1/G2 split fit), es_rgb (G+R+B fit), each in three forms: raw (-log2 sigma), _dn (-log2(s / s_floor), s_floor =
sqrt(s0^2 + s_airy^2)) and _ex (-log2 sqrt(max(s^2 - s_airy^2, EPS)), EPS = 0.01 px^2). s_airy = 0.42 * 0.55 um * N / pitch_um
(N = EXIF FNumber, pitch from the file). s0 per body = 10th percentile of the es sigma over that body's detail zones at N <= 5.6
(all computed zones, label free; es and es_rgb each have their own). v1_dn: v1 posterior with the fine / reference band ratio r2
corrected for the Airy loss, r2c = r2 + 4 pi^2 s_airy^2 (f_fine^2 - f_ref^2) log10(e), band centres 0.20 and 0.075 cycles per
sensor px (rawfeat.B2 / REF), then the same posterior (prior -1.5, var 0.25). Existing scores (v1, n4 fixed, JPEG fa_p,
fa_tile75, v2) come from the existing tables.

Usage: eval_es.py [resamples]. Reads $ES_OUT/*_es.csv; writes $ES_OUT/eval_es.md and $ES_OUT/eval_es.json"""

import csv
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (
    HERE,
    os.path.join(HERE, '..', 'v3n'),
    os.path.join(HERE, '..', 'v3'),
    os.path.join(HERE, '..'),
    os.path.join(HERE, '..', '..', '..'),
):
    sys.path.insert(0, p)
import eval_v3n as E  # noqa: E402
import v3lib as L  # noqa: E402

RN = L.RN
OUT = os.environ.get('ES_OUT', os.path.join(RN, 'es'))
V3N = os.environ.get('V3N_OUT', os.path.join(RN, 'v3n'))
V3NF = os.environ.get('V3N_FIX_OUT', os.path.join(RN, 'v3n_n4fix'))
EDGE = os.environ.get('EDGE_OUT', os.path.join(RN, 'edge'))
R3 = os.environ.get('R3_DIR', os.path.join(RN, 'rater3'))
NB = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
E.NB = NB
say = E.say
EPS = 0.01  # px^2 floor of s^2 - s_airy^2 in the _ex form
LAMBDA_UM = 0.55  # um, the Airy wavelength of blurscale
AIRY_K = 0.42  # Gaussian sigma of the Airy disc = 0.42 lambda N
F_FINE, F_REF = (
    0.20,
    0.075,
)  # cycles per sensor px, centres of the v1 fine band (0.15-0.25) and reference band (0.05-0.10)
PRIOR_R, PRIOR_VAR, Z_FLOOR = -1.5, 0.25, 0.3  # field.rawfeat
READ_ES = ('es', 'es_dn', 'es_ex', 'es_rgb', 'es_rgb_dn', 'es_rgb_ex')
READ_G = (
    'es',
    'es_dn',
    'es_ex',
)  # es_rgb was run on the 854 frames and the round-3 items only, not on the reference tiles: no ranks for it
FIX = '2026-10-07T01:47:39'  # n4 fix went live (local time), as picks3.py
BAND3 = {'<1600': 'lt1600', '1600-5000': '1600-5000', '>=6400': 'ge6400'}
FBANDS = [('N<=5.6', lambda n: n <= 5.6), ('5.6<N<10', lambda n: (n > 5.6) & (n < 10)), ('N>=10', lambda n: n >= 10)]


def csvrows(path):
    return list(csv.DictReader(open(path)))


def col(rows, k):
    return np.array([L.fnum(r.get(k)) for r in rows])


def airy_px(fnum, pitch):
    """s_airy in sensor px (0 when N or pitch is missing)"""
    s = AIRY_K * LAMBDA_UM * fnum / pitch
    return np.where(np.isfinite(s), s, 0.0)


def v1_post(r2, zB, zR, sa):
    """v1 posterior with the r2 Airy correction (sa = 0: the stored lum_r2post)"""
    corr = 4 * np.pi**2 * sa**2 * (F_FINE**2 - F_REF**2) * np.log10(np.e)
    v = (1 / np.maximum(zB, Z_FLOOR) ** 2 + 1 / np.maximum(zR, Z_FLOOR) ** 2) / np.log(10) ** 2
    rhat = np.where(np.isfinite(r2), r2 + corr, -3.0)
    return (rhat / v + PRIOR_R / PRIOR_VAR) / (1 / v + 1 / PRIOR_VAR)


def pack(rows):
    """feature rows -> dict of arrays"""
    T = dict(n=len(rows), rows=rows)
    for k in (
        'fnum',
        'pitch_um',
        'iso_es',
        'es_ms',
        'rgb_ms',
        'ms_prep',
        'ms_v1',
        'ms_total',
        'es_sigma',
        'rgb_sigma',
        'v1_r2',
        'v1_z_B2',
        'v1_z_REF',
        'v1_lum_r2post',
        'zone_w',
        'zone_h',
    ):
        T[k] = col(rows, k)
    T['model'] = np.array([r['model'] for r in rows])
    T['es_state'] = np.array([r['es_state'] for r in rows])
    T['rgb_state'] = np.array([r.get('rgb_state') or 'none' for r in rows])  # 'none': es_rgb not computed for this set
    return T


def s0_table(tabs):
    """s0 per body and fit: 10th percentile of sigma over detail zones with N <= 5.6, all tables pooled"""
    out = {}
    for pre in ('es', 'rgb'):
        for model in sorted(set(m for T in tabs for m in T['model'])):
            v = np.concatenate(
                [
                    T[pre + '_sigma'][(T['model'] == model) & (T[pre + '_state'] == 'detail') & (T['fnum'] <= 5.6)]
                    for T in tabs
                ]
            )
            out[(pre, model)] = (float(np.percentile(v, 10)) if len(v) else float('nan'), len(v))
    return out


def readings(T, s0):
    """score arrays (nan = no reading) of every es form and v1_dn for a packed table"""
    sa = airy_px(T['fnum'], T['pitch_um'])
    R_ = {}
    for pre, name in (('es', 'es'), ('rgb', 'es_rgb')):
        sig = np.where(T[pre + '_state'] == 'detail', T[pre + '_sigma'], np.nan)
        s0v = np.array([s0[(pre, m)][0] for m in T['model']])
        l2 = np.log2(sig)
        R_[name] = -l2
        R_[name + '_dn'] = -(l2 - 0.5 * np.log2(s0v**2 + sa**2))
        R_[name + '_ex'] = -0.5 * np.log2(np.maximum(sig**2 - sa**2, EPS))
    R_['v1_dn'] = v1_post(T['v1_r2'], T['v1_z_B2'], T['v1_z_REF'], sa)
    R_['v1_chk'] = v1_post(T['v1_r2'], T['v1_z_B2'], T['v1_z_REF'], 0.0)
    return R_


def worst(x, fill=None):
    x = np.asarray(x, float)
    return np.where(np.isfinite(x), x, (np.nanmin(x) - 1.0) if fill is None else fill)


def cell(st, n, ref='v1'):
    obs, cis, df = st
    return L.f3(obs[n], *cis[n]) + ('' if (n == ref or (n, ref) not in df) else ' / ' + L.f3(*df[(n, ref)]))


# ---- 854 ----------------------------------------------------------------------------------------------------------
def part854(s0, out):
    D = L.load854()
    rows = {r['path']: r for r in csvrows(os.path.join(OUT, 'feat854_es.csv'))}
    n4 = {r['path']: r for r in csvrows(os.path.join(V3NF, 'feat854_v3n.csv'))}
    have = np.array([p in rows and p in n4 for p in D['path']])
    for k in list(D):
        if isinstance(D[k], np.ndarray) and len(D[k]) == len(have):
            D[k] = D[k][have]
    D['n'] = int(have.sum())
    T = pack([rows[p] for p in D['path']])
    Rd = readings(T, s0)
    say(
        f'## 854 graded frames: {D["n"]} usable rows with es features (of {len(have)}); target a = sharp vs rest (human grades)'
    )
    say()
    say(
        f'Sanity: max |v1 recomputed - stored lum_r2post| = {np.nanmax(np.abs(Rd["v1_chk"] - D["lum_r2post"])):.2e}; '
        f'max |v1 recomputed - library value of this run| = {np.nanmax(np.abs(Rd["v1_chk"] - T["v1_lum_r2post"])):.2e}'
    )
    say()
    N = T['fnum']
    S = {
        'jpeg': D['fa_p'],
        'v1': D['lum_r2post'],
        'v1_dn': Rd['v1_dn'],
        'n4': col([n4[p] for p in D['path']], 'n4_post'),
    }
    cover = {}
    for k in READ_ES:
        cover[k] = np.isfinite(Rd[k])
        S[k] = worst(Rd[k])
    names = ['jpeg', 'v1', 'v1_dn', 'n4'] + list(READ_ES)
    masks = (
        [('pooled', np.ones(D['n'], bool))] + [(n, f(D['iso'])) for n, f in L.BANDS] + [(n, f(N)) for n, f in FBANDS]
    )
    masks.append(
        ('es detail rows', cover['es'])
    )  # diagnostic: rows where the main es form has a sigma (no worst-rank filling)
    y = D['y_a']
    RS = L.resamples(D['group'], NB)
    pairs = [(n, 'v1') for n in names if n != 'v1'] + [
        ('es_dn', 'es'),
        ('es_ex', 'es'),
        ('es_rgb_dn', 'es_rgb'),
        ('es_rgb_ex', 'es_rgb'),
    ]
    st = [L.cond_stats(S, y, mk, RS, names, pairs) for _, mk in masks]
    say(f'### Univariate AUC [95 % CI, burst bootstrap {NB}] and paired difference vs v1 (same rows)')
    say()
    say('| score | ' + ' | '.join(m for m, _ in masks) + ' |')
    say('|' + '---|' * (1 + len(masks)))
    for n in names:
        say(f'| {n} | ' + ' | '.join(cell(s, n) for s in st) + ' |')
    say()
    say(
        'Rows per condition: '
        + ', '.join(
            f'{m} {int(mk.sum())} (pos {int((y[mk] == 1).sum())}, neg {int((y[mk] == 0).sum())})' for m, mk in masks
        )
    )
    say()
    say(
        'Coverage (share with a detail-state sigma; the rest ranks worst): '
        + '; '.join(f'{k} ' + ', '.join(f'{m} {cover[k][mk].mean():.2f}' for m, mk in masks) for k in ('es', 'es_rgb'))
    )
    say()
    say('### H2: normalised vs raw form, paired difference of AUC on the same rows [CI] (positive = normalised better)')
    say()
    say('| pair | ' + ' | '.join(m for m, _ in masks) + ' |')
    say('|' + '---|' * (1 + len(masks)))
    for a, b in pairs[-4:]:
        say(f'| {a} - {b} | ' + ' | '.join(L.f3(*s[2][(a, b)]) for s in st) + ' |')
    say()
    out['auc'] = {m: {n: [st[i][0][n], list(st[i][1][n])] for n in names} for i, (m, _) in enumerate(masks)}
    out['h2'] = {m: {f'{a}-{b}': list(st[i][2][(a, b)]) for a, b in pairs[-4:]} for i, (m, _) in enumerate(masks)}

    # disagreement subset
    rk = lambda x: np.array([L.rank_in(x, v) for v in x])
    rkS = {n: rk(S[n]) for n in names}
    say('### JPEG vs RAW disagreement: |rank(fa_p) - rank(v1)| (ranks = percentile within these rows)')
    say()
    for thr in (0.75, 0.5):
        m = np.abs(rkS['jpeg'] - rkS['v1']) >= thr
        say(
            f'**|d| >= {thr}: {int(m.sum())} rows, sharp {int((y[m] == 1).sum())}, not sharp {int((y[m] == 0).sum())}, JPEG ranks higher in {int((rkS["jpeg"][m] > rkS["v1"][m]).sum())}**'
        )
        say()
        if m.sum() < 5 or (y[m] == 1).sum() == 0 or (y[m] == 0).sum() == 0:
            say('too few rows of one class')
            say()
            continue
        s2 = L.cond_stats(S, y, m, RS, names, [(n, 'v1') for n in names if n != 'v1'])
        say('| reading | AUC [CI] / diff vs v1 | accuracy (rank >= 0.5 = sharp) [CI] |')
        say('|---|---|---|')
        for n in names:
            acc = E.boot_mean(((rkS[n] >= 0.5) == (y == 1)).astype(float), m, RS)
            say(f'| {n} | {cell(s2, n)} | {acc[0]:.3f} [{acc[1]:.3f}, {acc[2]:.3f}] |')
        say()
    say('### Frames at N >= 10 (file, grade, JPEG rank, v1 rank, es sigma px, es_dn, state, N, ISO)')
    say()
    say('| file | grade | JPEG rank | v1 rank | es sigma | es_dn | state | N | ISO |')
    say('|---|---|---|---|---|---|---|---|---|')
    for i in np.nonzero(N >= 10)[0]:
        sg = T['es_sigma'][i] if T['es_state'][i] == 'detail' else float('nan')
        sg_s = 'nodetail' if not np.isfinite(sg) else '%.2f' % sg
        dn_s = '-' if not np.isfinite(Rd['es_dn'][i]) else '%.2f' % -Rd['es_dn'][i]
        say(
            f'| {os.path.basename(D["path"][i])} | {D["grade"][i]} | {rkS["jpeg"][i]:.2f} | {rkS["v1"][i]:.2f} | '
            f'{sg_s} | {dn_s} | {T["es_state"][i]} | {N[i]:.1f} | {int(D["iso"][i])} |'
        )
    say()

    # Fusion add-on
    from field import merged

    s0m, lo, hi = merged.MAIN['s0'], merged.MAIN['lo'], merged.MAIN['hi']
    Ln = np.clip(np.log2(np.maximum(D['fa_sn'], 1e-6) / s0m), lo, hi)
    Ln = np.where(np.isfinite(Ln), Ln, 0.0)
    allm = np.ones(D['n'], bool)
    cands = ['v1_dn'] + list(READ_ES)
    F4 = {}
    for nm in ['v1'] + cands:
        X = np.stack([D['fa_p'], D['fa_tile75'], S[nm], D['lum_z2_log10']], 1)
        F4[nm] = E.lobo_m4(X, Ln, y, D['group'], allm)
    F4['JPEGonly'] = E.lobo_m4(np.stack([D['fa_p'], D['fa_tile75'], D['lum_z2_log10']], 1), Ln, y, D['group'], allm)
    fn = ['JPEGonly', 'v1'] + cands
    fp = [(n, 'v1') for n in cands] + [(n, 'JPEGonly') for n in cands + ['v1']]
    fst = [L.cond_stats(F4, y, mk, RS, fn, fp) for _, mk in masks[:4]]
    say(
        '### Fusion add-on: merged5 terms (fa_p, fa_tile75, lum_z2_log10, Ln interactions) + candidate in the RAW slot, LOBO ridge lambda 5'
    )
    say('AUC [CI]; gain vs merged5+v1 [CI]; gain vs the JPEG-only floor [CI]')
    say()
    say('| model | ' + ' | '.join(m for m, _ in masks[:4]) + ' |')
    say('|' + '---|' * 5)
    for n in fn:
        c = []
        for s in fst:
            t = L.f3(s[0][n], *s[1][n])
            if n != 'v1' and (n, 'v1') in s[2]:
                t += ' ; vs v1 ' + L.f3(*s[2][(n, 'v1')])
            if n != 'JPEGonly':
                t += ' ; vs JPEG-only ' + L.f3(*s[2][(n, 'JPEGonly')])
            c.append(t)
        say(f'| {n} | ' + ' | '.join(c) + ' |')
    say()
    out['fusion'] = {
        m: {n: list([fst[i][0][n]]) + [list(fst[i][1][n])] for n in fn} for i, (m, _) in enumerate(masks[:4])
    }
    return D, T, Rd


# ---- round 3 ------------------------------------------------------------------------------------------------------
def rank_ref(ref_scores, x):
    """percentile rank among the reference scores (average rank of ties), as rater3/reference.py; nan -> nan"""
    if not np.isfinite(x) or len(ref_scores) < 20:
        return float('nan')
    lo, hi = np.searchsorted(ref_scores, x, 'left'), np.searchsorted(ref_scores, x, 'right')
    return float((lo + hi) / 2.0 / len(ref_scores))


def part_round3(s0, out):
    items = {it['idx']: it for it in json.load(open(os.path.join(R3, 'items.json')))['items']}
    ie = {int(r['idx']): r for r in csvrows(os.path.join(OUT, 'items_es.csv'))}
    ref = csvrows(os.path.join(OUT, 'ref3_es.csv'))
    Tr, Ti = pack(ref), pack([ie[i] for i in sorted(ie)])
    Rr, Ri = readings(Tr, s0), readings(Ti, s0)
    band_r = np.array([r['band'] for r in ref])
    idx_i = sorted(ie)
    names = list(READ_G) + ['v1_dn']
    rank = {}
    for k in names:
        rs = np.where(np.isfinite(Rr[k]), Rr[k], -1e9)  # nodetail ranks worst
        by = {b: np.sort(rs[band_r == b]) for b in set(band_r)}
        xi = np.where(np.isfinite(Ri[k]), Ri[k], -1e9)
        rank[k] = {i: rank_ref(by[BAND3.get(items[i]['band'], items[i]['band'])], xi[j]) for j, i in enumerate(idx_i)}
    say(f'## Round-3 picks (human): reference = {len(ref)} content tiles; es zones on {len(ie)} items')
    say()
    picks = csvrows(os.path.join(R3, 'picks.csv'))
    READ = ['jpeg', 'v1', 'v2', 'n1', 'n4']
    recs = []
    for r in picks:
        if r['pick'] not in READ or int(r['idx']) not in ie:
            continue
        it = items[int(r['idx'])]
        rk = {k: float(r[k + '_rank']) for k in READ}
        rk['n4'] = float(it['cards']['n4'][1])  # fixed n4 (items.json holds the fixed values)
        for k in names:
            rk[k] = rank[k][int(r['idx'])]
        recs.append(
            dict(
                idx=int(r['idx']),
                burst=it['folder'] + '/' + it['burst'],
                band=it['band'],
                pick=r['pick'],
                old=r['t'] < FIX,
                p=float(r[r['pick'] + '_rank']),
                rk=rk,
            )
        )
    n = len(recs)
    say(
        f'{n} picks with es readings; post-fix (t >= {FIX}) {sum(not x["old"] for x in recs)}; pick counts '
        + ', '.join(f'{k} {sum(x["pick"] == k for x in recs)}' for k in READ)
    )
    say()
    cols = ['jpeg', 'v1', 'n4', 'v1_dn'] + [k for k in names if k != 'v1_dn']
    burst = np.array([x['burst'] for x in recs])
    RS = L.resamples(burst, NB)
    band = np.array([x['band'] for x in recs])
    old = np.array([x['old'] for x in recs])
    P = np.array([x['p'] for x in recs])
    RK = {k: np.array([x['rk'][k] for x in recs]) for k in cols}
    agree = {k: ((RK[k] >= 0.5) == (P >= 0.5)).astype(float) for k in cols}
    strict = {k: (np.abs(RK[k] - P) <= 0.15).astype(float) for k in cols}
    subsets = [
        ('all', np.ones(n, bool)),
        ('ISO <1600', band == 'lt1600'),
        ('ISO 1600-5000', band == '1600-5000'),
        ('ISO >=6400', band == 'ge6400'),
        ('post-fix', ~old),
        ('pre-fix', old),
    ]
    out['round3'] = {}
    for rule, A in (('agreement (same side of 0.5)', agree), ('strict (|rank - picked rank| <= 0.15)', strict)):
        say(f'### {rule}: share right [CI, burst bootstrap]')
        say()
        say('| reading | ' + ' | '.join(f'{s} (n={int(m.sum())})' for s, m in subsets) + ' |')
        say('|' + '---|' * (1 + len(subsets)))
        for k in cols:
            c = []
            for s, m in subsets:
                if not m.any():
                    c.append('-')
                    continue
                v = E.boot_mean(A[k], m, RS)
                c.append(f'{v[0]:.2f} [{v[1]:.2f}, {v[2]:.2f}]')
                out['round3'].setdefault(rule[:6], {}).setdefault(k, {})[s] = v[0]
            say(f'| {k} | ' + ' | '.join(c) + ' |')
        say()
    say('### Paired counts under the agreement rule (only v1 right / only X right)')
    say()
    say('| reading | ' + ' | '.join(s for s, _ in subsets[:1] + subsets[4:5]) + ' |')
    say('|---|---|---|')
    for k in cols:
        if k == 'v1':
            continue
        c = []
        for s, m in subsets[:1] + subsets[4:5]:
            a, b = agree['v1'][m] == 1, agree[k][m] == 1
            c.append(f'{int((a & ~b).sum())} / {int((b & ~a).sum())}')
        say(f'| {k} | ' + ' | '.join(c) + ' |')
    say()
    return recs


# ---- round 2 tiles ------------------------------------------------------------------------------------------------
def part_tiles(s0, out):
    T = L.loadtiles()
    tr = {r['rel']: r for r in csvrows(os.path.join(OUT, 'tiles_es.csv'))}
    Ra = {(r['rel'], r['cell']): r for r in csvrows(os.path.join(OUT, 'ref2_es.csv'))}
    Rv = csvrows(os.path.join(V3N, 'ref_v3n.csv'))
    ex = {r['rel']: r for r in csvrows(os.path.join(EDGE, 'tiles_edge.csv'))}
    exr = {(r['rel'], r['cell']): r for r in csvrows(os.path.join(EDGE, 'ref_edge.csv'))}
    Rf = [
        r for r in Rv if (r['rel'], r['cell']) in Ra and (r['rel'], r['cell']) in exr
    ]  # 3 ref cells lack an e1 row: dropped
    ht = np.array([r in tr for r in T['rel']])
    rows_t = [tr[r] for r in T['rel'] if r in tr]
    Tt, Tr = pack(rows_t), pack([Ra[(r['rel'], r['cell'])] for r in Rf])
    Rt, Rr = readings(Tt, s0), readings(Tr, s0)
    sc = {
        'J': (T['j5_tot'], np.array([L.fnum(r['j5_tot']) for r in Rf])),
        'v1': (T['v1_tot'], np.array([L.fnum(r['v1_tot']) for r in Rf])),
        'v2': (T['r2post_v2'], np.array([L.fnum(r['r2post_v2']) for r in Rf])),
    }
    e1t = np.array([L.fnum(ex[r].get('e1_t75')) if r in ex else np.nan for r in T['rel']])
    e1r = np.array([L.fnum(exr[(r['rel'], r['cell'])].get('e1_t75')) for r in Rf])
    f = np.nanmin(e1r) - 1.0
    sc['e1'] = (np.where(np.isfinite(e1t), e1t, f), np.where(np.isfinite(e1r), e1r, f))
    pos = np.nonzero(ht)[0]
    for k in ('v1_dn',) + READ_G:
        tl = np.full(T['n'], np.nan)
        tl[pos] = Rt[k]
        f = np.nanmin(Rr[k]) - 1.0
        sc[k] = (worst(tl, f), worst(Rr[k], f))
    band_t = np.array([r['isoband'] for r in T['rows']])
    band_r = np.array([r['isoband'] for r in Rf])
    rk = E.ranks_in_band(sc, band_t, band_r)
    V = {k: E.verdict(v) for k, v in rk.items()}
    pick, grp = T['pick'], T['group']
    RS = L.resamples(grp, NB)
    FB = (pick == 1) & (T['tile_rank_j'] >= 0.67) & (T['tile_rank_v1'] < 0.3) & (T['tile_rank_v2'] < 0.3)
    say(
        f'## Round-2 tiles (human picks): {T["n"]} picks; tiles with es features {int(ht.sum())}; common reference {len(Rf)} tiles, ranked within ISO band'
    )
    say()
    mj = (pick == 1) & (V['J'] != -1)
    pv = np.where(pick == 2, V['v1'], np.where(pick == 3, V['v2'], V['J']))
    m23 = ((pick == 2) | (pick == 3)) & (pv != -1)
    c = lambda a: f'{a[0]:.3f} [{a[1]:.3f}, {a[2]:.3f}] ({a[3]})'
    say(
        f'| reading | J-picked: verdict = J [CI] (n) | v1/v2-picked: verdict = picked [CI] (n) | FB sharp / soft / mid of {int(FB.sum())} |'
    )
    say('|---|---|---|---|')
    out['tiles'] = {}
    for k in ['J', 'v1', 'v2', 'e1', 'v1_dn'] + list(READ_G):
        aj = E.boot_mean((V[k] == V['J']).astype(float), mj, RS)
        a23 = E.boot_mean((V[k] == pv).astype(float), m23, RS)
        fb = [int((V[k][FB] == s).sum()) for s in (1, 0, -1)]
        say(f'| {k} | {c(aj)} | {c(a23)} | {fb[0]} / {fb[1]} / {fb[2]} |')
        out['tiles'][k] = dict(j=aj[0], picked=a23[0], fb=fb)
    say()


# ---- timing, s0, states ---------------------------------------------------------------------------------------------
def part_misc(tabs, s0):
    say('## s0 per body (10th percentile of sigma over detail zones at N <= 5.6; all computed zones pooled)')
    say()
    for (pre, model), (v, n) in s0.items():
        say(f'- {"es" if pre == "es" else "es_rgb"}, {model}: s0 = {v:.3f} sensor px ({n} zones)')
    say()
    say('## State counts and timing per zone (time.perf_counter, one core, nice 10, 6 to 8 workers in parallel)')
    say()
    say(
        '| zone set | zones | es detail / lowsnr / nodetail | es_rgb detail / lowsnr / nodetail | es ms mean (median, p95) | es_rgb ms mean (median) | prep ms mean | v1 ms mean |'
    )
    say('|---|---|---|---|---|---|---|---|')
    for nm, T in tabs.items():
        cs = lambda st: ' / '.join(str(int((T[st] == s).sum())) for s in ('detail', 'lowsnr', 'nodetail'))
        a, b = T['es_ms'], T['rgb_ms']
        say(
            f'| {nm} | {T["n"]} | {cs("es_state")} | {cs("rgb_state")} | {np.mean(a):.0f} ({np.median(a):.0f}, {np.percentile(a, 95):.0f}) | {np.mean(b):.0f} ({np.median(b):.0f}) | {np.mean(T["ms_prep"]):.0f} | {np.mean(T["ms_v1"]):.0f} |'
        )
    say()
    say(
        'Note: the es time is the estimator only (both folds); the RAW decode and the v1 call are not included. ms are measured while 8 processes share the machine.'
    )
    say()


def main():
    say(
        f'# Edge Spread evaluation ({NB} burst resamples, seed {L.SEED}); labels: the user\'s own human grades and picks'
    )
    say()
    names = {
        '854': 'feat854_es.csv',
        'items': 'items_es.csv',
        'ref3': 'ref3_es.csv',
        'tiles': 'tiles_es.csv',
        'ref2': 'ref2_es.csv',
    }
    tabs = {k: pack(csvrows(os.path.join(OUT, v))) for k, v in names.items() if os.path.exists(os.path.join(OUT, v))}
    s0 = s0_table(list(tabs.values()))
    out = {'s0': {f'{a}|{m}': v for (a, m), v in s0.items()}}
    part854(s0, out)
    if 'ref3' in tabs and 'items' in tabs:
        part_round3(s0, out)
    if 'ref2' in tabs and 'tiles' in tabs:
        part_tiles(s0, out)
    part_misc(tabs, s0)
    open(os.path.join(OUT, 'eval_es.md'), 'w').write('\n'.join(E.LINES) + '\n')
    json.dump(out, open(os.path.join(OUT, 'eval_es.json'), 'w'), indent=1, default=float)


if __name__ == '__main__':
    main()
