# THROWAWAY spike code (RAW edge width, 2026-10-07). Not runtime. numpy only.
"""Evaluation of the rawedge variants on the 854 graded frames and the round-2 tiles, protocol of eval_v3n.py. Labels are the
user's own HUMAN grades and picks (none are agent labels). Scores are higher = sharper; nodetail (NaN) counts as worst.

Variants: e0, e1 (fa_tile75 of the RAW grey, plain and Bayer-denoised), e0p, e1p (their library p), e2k4 / e2k6 / e2k8 (minus
the median edge sigma, gate k), e2q6 (25th percentile), e3 (Defocus Map median), e3q (25th percentile).
854: univariate AUC pooled and per ISO band, paired difference vs v1 (lum_r2post), burst bootstrap; Fusion form = the merged5
terms (fa_p, fa_tile75, RAW reading, lum_z2_log10, Ln interactions, LOBO ridge lambda 5) with the reading replaced, vs the same
form with lum_r2post. Tiles: ranks within the ISO band of the common reference tiles; J-picked accuracy, v1/v2-picked agreement,
FB counts. Decision rule: paired AUC diff vs v1 point >= -0.005 and CI lower > -0.02, and J-picked accuracy >= 0.65.
Usage: eval_edge.py [resamples]. Writes $EDGE_OUT/eval_edge.md"""

import csv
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

OUT = os.environ.get('EDGE_OUT', os.path.join(L.RN, 'edge'))
V3N = os.environ.get('V3N_OUT', os.path.join(L.RN, 'v3n'))
NB = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
E.NB = NB
SC = {
    'e0': 'e0_t75', 'e0p': 'e0_p', 'e1': 'e1_t75', 'e1p': 'e1_p',
    'e2k4': 'e2k4_med', 'e2k6': 'e2k6_med', 'e2k8': 'e2k8_med', 'e2q6': 'e2k6_q25',
    'e3': 'e3_med', 'e3q': 'e3_q25',
}  # fmt: skip
VARS = tuple(SC)
say = E.say


def worst(x, fill):
    return np.where(np.isfinite(x), x, fill)


def part854():
    D = L.load854()
    F = E.table(os.path.join(OUT, 'feat854_edge.csv'), 'path')
    have = np.array([p in F for p in D['path']])
    say(f'## 854 graded frames: {int(have.sum())} of {D["n"]} rows have edge features')
    say()
    for k in list(D):
        if isinstance(D[k], np.ndarray) and len(D[k]) == len(have):
            D[k] = D[k][have]
    D['n'] = int(have.sum())
    g = lambda k: np.array([L.fnum(F[p].get(k)) for p in D['path']])
    raw = {v: g(c) for v, c in SC.items()}
    say(
        'Rows with a finite reading (nodetail share = the rest): '
        + ', '.join(f'{v} {int(np.isfinite(x).sum())}' for v, x in raw.items())
    )
    say()
    n2 = {k: g(k) for k in ('e2k4_n', 'e2k6_n', 'e2k8_n', 'e3_n', 'e3_clip')}
    say(
        f'e3: median cells {np.nanmedian(n2["e3_n"]):.0f}, rows with 0 cells {int((n2["e3_n"] == 0).sum())}, clip share median {np.nanmedian(n2["e3_clip"]):.4f}, max {np.nanmax(n2["e3_clip"]):.4f}'
    )
    say(
        f'e2 gate 6: median accepted {np.nanmedian(n2["e2k6_n"]):.0f}, rows with 0 accepted {int((n2["e2k6_n"] == 0).sum())}'
    )
    say()
    S = {'v1': D['lum_r2post'], 'v2': D['r2post_v2'], 'J5': D['j5_tot']}
    for v, x in raw.items():
        S[v] = worst(x, np.nanmin(x) - 1.0)
    from field import merged

    s0, lo, hi = merged.MAIN['s0'], merged.MAIN['lo'], merged.MAIN['hi']
    Ln = np.clip(np.log2(np.maximum(D['fa_sn'], 1e-6) / s0), lo, hi)
    Ln = np.where(np.isfinite(Ln), Ln, 0.0)
    allm = np.ones(D['n'], bool)
    names = ['v1', 'v2', 'J5'] + list(VARS)
    res = {}
    for tg in ('y_a', 'y_b'):
        y = D[tg]
        RS = L.resamples(D['group'], NB)
        F4 = {}
        for nm in ['v1'] + list(VARS):
            X = np.stack([D['fa_p'], D['fa_tile75'], S[nm], D['lum_z2_log10']], 1)
            F4[nm] = E.lobo_m4(X, Ln, y, D['group'], allm)
        F4['JPEGonly'] = E.lobo_m4(np.stack([D['fa_p'], D['fa_tile75'], D['lum_z2_log10']], 1), Ln, y, D['group'], allm)
        masks = [('pooled', allm)] + [(n, f(D['iso'])) for n, f in L.BANDS]
        for form, SS, nms in (
            ('univariate', S, names),
            ('Fusion form (merged5 terms)', F4, ['v1', 'JPEGonly'] + list(VARS)),
        ):
            pairs = [(n, 'v1') for n in nms if n != 'v1']
            say(f'### target {tg[-1]}, {form}: AUC [95 % CI, burst bootstrap {NB}] and paired difference vs v1')
            say()
            say('| score | ' + ' | '.join(f'{m} AUC | {m} - v1' for m, _ in masks) + ' |')
            say('|' + '---|' * (1 + 2 * len(masks)))
            st = [L.cond_stats(SS, y, mk, RS, nms, pairs) for _, mk in masks]
            for n in nms:
                cells = []
                for obs, cis, df in st:
                    cells.append(L.f3(obs[n], *cis[n]))
                    cells.append('(v1)' if n == 'v1' else L.f3(*df[(n, 'v1')]))
                say(f'| {n} | ' + ' | '.join(cells) + ' |')
            say()
            say(
                'Rows: '
                + ', '.join(
                    f'{m} {int(mk.sum())} (pos {int((y[mk] == 1).sum())}, neg {int((y[mk] == 0).sum())})'
                    for m, mk in masks
                )
            )
            say()
            if tg == 'y_a':
                res[form] = {n: dict(auc=st[0][0][n], diff=st[0][2].get((n, 'v1'))) for n in nms}
    return res


def part_tiles():
    T = L.loadtiles()
    F2 = E.table(os.path.join(OUT, 'tiles_edge.csv'), 'rel')
    Rv = list(csv.DictReader(open(os.path.join(V3N, 'ref_v3n.csv'))))
    Re = {(r['rel'], r['cell']): r for r in csv.DictReader(open(os.path.join(OUT, 'ref_edge.csv')))}
    Rf = [r for r in Rv if (r['rel'], r['cell']) in Re]
    fill = {}
    sc = {
        'J': (T['j5_tot'], np.array([L.fnum(r['j5_tot']) for r in Rf])),
        'v1': (T['v1_tot'], np.array([L.fnum(r['v1_tot']) for r in Rf])),
        'v2': (T['r2post_v2'], np.array([L.fnum(r['r2post_v2']) for r in Rf])),
    }
    for v, c in SC.items():
        ref = np.array([L.fnum(Re[(r['rel'], r['cell'])].get(c)) for r in Rf])
        tl = np.array([L.fnum(F2[r].get(c)) if r in F2 else np.nan for r in T['rel']])
        f = np.nanmin(ref) - 1.0
        sc[v] = (worst(tl, f), worst(ref, f))
    band_t = np.array([r['isoband'] for r in T['rows']])
    band_r = np.array([r['isoband'] for r in Rf])
    rk = E.ranks_in_band(sc, band_t, band_r)
    V = {k: E.verdict(v) for k, v in rk.items()}
    pick, grp = T['pick'], T['group']
    RS = L.resamples(grp, NB)
    FB = (pick == 1) & (T['tile_rank_j'] >= 0.67) & (T['tile_rank_v1'] < 0.3) & (T['tile_rank_v2'] < 0.3)
    say(
        f'## Round-2 tiles: {T["n"]} picks (J {int((pick == 1).sum())}, v1 {int((pick == 2).sum())}, v2 {int((pick == 3).sum())}); common reference {len(Rf)} tiles, ranked within ISO band'
    )
    say(
        f'Tiles with a finite raw reading: '
        + ', '.join(
            f'{v} {int(np.isfinite(np.array([L.fnum(F2[r].get(c)) if r in F2 else np.nan for r in T["rel"]])).sum())}'
            for v, c in SC.items()
        )
    )
    say()
    mj = (pick == 1) & (V['J'] != -1)
    pv = np.where(pick == 2, V['v1'], np.where(pick == 3, V['v2'], V['J']))
    m23 = ((pick == 2) | (pick == 3)) & (pv != -1)
    names = ['J', 'v1', 'v2'] + list(VARS)
    say(
        '| reading | J-picked: verdict = J [CI] (n) | v1/v2-picked: verdict = picked [CI] (n) | FB sharp / soft / mid of %d |'
        % int(FB.sum())
    )
    say('|---|---|---|---|')
    res = {}
    c = lambda a: f'{a[0]:.3f} [{a[1]:.3f}, {a[2]:.3f}] ({a[3]})'
    for k in names:
        aj = E.boot_mean((V[k] == V['J']).astype(float), mj, RS)
        a23 = E.boot_mean((V[k] == pv).astype(float), m23, RS)
        fb = [int((V[k][FB] == s).sum()) for s in (1, 0, -1)]
        say(f'| {k} | {c(aj)} | {c(a23)} | {fb[0]} / {fb[1]} / {fb[2]} |')
        res[k] = dict(j_acc=aj, picked_acc=a23, fb=fb)
    say()
    say(
        'Verdict counts over all tiles (sharp / soft / mid): '
        + '; '.join(f'{k} ' + ' / '.join(str(int((V[k] == s).sum())) for s in (1, 0, -1)) for k in names)
    )
    say()
    return res


def main():
    say(f'# rawedge evaluation ({NB} burst resamples, seed {L.SEED})')
    say()
    r854 = part854()
    rt = part_tiles()
    say('## Decision rule (diff vs v1 point >= -0.005, CI lower > -0.02; J-picked accuracy >= 0.65)')
    say()
    for v in VARS:
        for form in r854:
            d = r854[form][v]['diff']
            ok1 = d is not None and d[0] >= -0.005 and d[1] > -0.02
            say(
                f'- {v}, {form}: diff {d[0]:+.3f} [{d[1]:+.3f}, {d[2]:+.3f}] -> {"pass" if ok1 else "fail"}; J-picked {rt[v]["j_acc"][0]:.3f} -> {"pass" if rt[v]["j_acc"][0] >= 0.65 else "fail"}'
            )
    os.makedirs(OUT, exist_ok=True)
    open(os.path.join(OUT, 'eval_edge.md'), 'w').write('\n'.join(E.LINES) + '\n')


if __name__ == '__main__':
    main()
