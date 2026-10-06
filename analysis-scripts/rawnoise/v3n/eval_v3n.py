# THROWAWAY spike code (RAW v3n, 2026-10-06). Not runtime. numpy only.
"""Evaluation of the v3n variants (n0-n4) on the 854 graded frames and the round-2 tiles. Labels are the user's own HUMAN
grades and picks (none are agent labels).

854 (feat854_v3n.csv joined to the study rows by path; rows as v3lib.load854):
  univariate AUC of each variant's posterior (higher = sharper, direction fixed), pooled and per ISO band, burst bootstrap CI,
  paired difference against v1 (the stored lum_r2post) on the same rows; and the same scores inside the Fusion Score form
  (the five JPEG inputs + posterior + z2 log10, with the Ln interactions, LOBO ridge lambda 5). Targets: a (sharp vs rest), b
  (sharp or slight vs soft or very soft). All numbers are for target a; b is printed after.
Tiles (tiles_v3n.csv joined to tiles_feat.csv by rel; 296 picks: 1 J 160, 2 v1 49, 3 v2 87):
  every reading's rank is its score's percentile within the ISO band of the common reference tiles (ref_v3n.csv, 256 px grid
  tiles of frames outside the 854 and the round-2 picks), verdict sharp >= 0.67, soft <= 0.33, else mid (mid counts wrong).
  J-picked tiles: share of the tiles where the variant's verdict equals J's (J verdict sharp or soft); v1/v2-picked tiles:
  share where the variant's verdict equals the picked reading's verdict (v1: the merged4 RAW proxy, v2: r2post_v2).
  FB: the 77 flat-background border tiles (pick 1, J tile rank >= 0.67, v1 and v2 tile ranks < 0.3 as step2b): the user took
  J there, so a sharp verdict agrees with the pick. The tile label (the picked reading's own rank) is not used as an outcome.
Choice rule (magpie): among n1-n4 the highest J-picked accuracy whose pooled 854 paired difference against v1 has CI lower
bound > -0.02 and point estimate >= -0.01; tie-break on FB. Usage: eval_v3n.py [resamples]. Writes $V3N_OUT/eval_v3n.md, .json"""

import csv
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'v3'))
sys.path.insert(0, os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(HERE, '..', '..', '..'))
import v3lib as L  # noqa: E402

OUT = os.environ.get('V3N_OUT', os.path.join(L.RN, 'v3n'))
NB = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
VARS = tuple(os.environ.get('V3N_VARS', 'n0,n1,n2,n3,n4').split(','))  # V3N_VARS=n4: only that variant
LAM = 5.0
LINES = []


def say(s=''):
    LINES.append(s)
    print(s, flush=True)


def table(path, key):
    return {r[key]: r for r in csv.DictReader(open(path))}


def lobo_m4(X, Ln, y, groups, rows):
    """Fusion Score form, as step3.lobo_m4"""
    oof = np.full(len(y), np.nan)
    for g in np.unique(groups[rows]):
        te = rows & (groups == g)
        tr = rows & ~te
        a, b = L.zs(X[tr], X[te])
        A = np.hstack([a, a * Ln[tr][:, None], Ln[tr][:, None]])
        B = np.hstack([b, b * Ln[te][:, None], Ln[te][:, None]])
        w = L.fit(A, y[tr], LAM)
        oof[te] = w[0] + B @ w[1:]
    return oof


def verdict(r):
    """1 sharp, 0 soft, -1 mid (nan counts as mid)"""
    r = np.asarray(r, float)
    return np.where(r >= 0.67, 1, np.where(r <= 0.33, 0, -1))


def boot_mean(v, mask, RS):
    """mean of v over the mask rows with burst bootstrap CI -> (mean, lo, hi, n)"""
    obs = float(np.mean(v[mask]))
    bs = [float(np.mean(v[i[mask[i]]])) for i in RS if mask[i].any()]
    lo, hi = L.pct(bs)
    return obs, lo, hi, int(mask.sum())


def boot_diff(v, w, mask, RS):
    """paired difference mean(v) - mean(w) over the mask rows with burst bootstrap CI"""
    obs = float(np.mean(v[mask]) - np.mean(w[mask]))
    bs = [float(np.mean(v[i[mask[i]]]) - np.mean(w[i[mask[i]]])) for i in RS if mask[i].any()]
    lo, hi = L.pct(bs)
    return obs, lo, hi


def part854():
    """854 AUC tables -> dict of the pooled univariate paired differences and the Fusion ones (target a)"""
    D = L.load854()
    F = table(os.path.join(OUT, 'feat854_v3n.csv'), 'path')
    have = np.array([p in F for p in D['path']])
    say(f'## 854 graded frames: {int(have.sum())} of {D["n"]} rows have v3n features')
    say()
    for k in list(D):
        if isinstance(D[k], np.ndarray) and len(D[k]) == len(have):
            D[k] = D[k][have]
    D['n'] = int(have.sum())
    g = lambda k: np.array([L.fnum(F[p].get(k)) for p in D['path']])
    S = {'v1': D['lum_r2post'], 'v2': D['r2post_v2'], 'J5': D['j5_tot']}
    X2 = {'v1': D['lum_z2_log10']}
    for v in VARS:
        S[v] = g(v + '_post')
        X2[v] = g(v + '_z2log')
    from field import merged

    s0, lo, hi = merged.MAIN['s0'], merged.MAIN['lo'], merged.MAIN['hi']
    Ln = np.clip(np.log2(np.maximum(D['fa_sn'], 1e-6) / s0), lo, hi)
    Ln = np.where(np.isfinite(Ln), Ln, 0.0)
    Xj = np.stack([D[k] for k in L.JPEG], 1)
    names = ['v1', 'v2', 'J5'] + list(VARS)
    res = {}
    allm = np.ones(D['n'], bool)
    for tg in ('y_a', 'y_b'):
        y = D[tg]
        RS = L.resamples(D['group'], NB)
        F4 = {}
        for nm in ['v1'] + list(VARS):
            F4[nm] = lobo_m4(np.hstack([Xj, np.stack([S[nm], X2[nm]], 1)]), Ln, y, D['group'], allm)
        masks = [('pooled', allm)] + [(n, f(D['iso'])) for n, f in L.BANDS]
        for form, SS, nms in (('univariate', S, names), ('Fusion form', F4, ['v1'] + list(VARS))):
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


def tile_scores(T, F2, Rf):
    """score arrays of the tiles and of the reference per reading: dict name -> (tile scores, reference scores)"""
    rel = T['rel']
    out = {'J': (T['j5_tot'], np.array([L.fnum(r['j5_tot']) for r in Rf])),
           'v1': (T['v1_tot'], np.array([L.fnum(r['v1_tot']) for r in Rf])),
           'v2': (T['r2post_v2'], np.array([L.fnum(r['r2post_v2']) for r in Rf]))}  # fmt: skip
    for v in VARS:
        out[v] = (
            np.array([L.fnum(F2[r].get(v + '_post')) if r in F2 else np.nan for r in rel]),
            np.array([L.fnum(r[v + '_post']) for r in Rf]),
        )
    return out


def ranks_in_band(sc, band_t, band_r):
    """tile ranks of the score arrays within the reference scores of the tile's ISO band"""
    out = {}
    for k, (x, ref) in sc.items():
        r = np.full(len(x), np.nan)
        for b in set(band_t):
            m = band_t == b
            sample = ref[band_r == b]
            r[m] = [L.rank_in(sample, v) for v in x[m]]
        out[k] = r
    return out


def part_tiles(detail_only=False):
    T = L.loadtiles()
    F2 = table(os.path.join(OUT, 'tiles_v3n.csv'), 'rel')
    Rf = list(csv.DictReader(open(os.path.join(OUT, 'ref_v3n.csv'))))
    if detail_only:
        Rf = [r for r in Rf if r['v2_state'] == 'detail']
    band_t = np.array([r['isoband'] for r in T['rows']])
    band_r = np.array([r['isoband'] for r in Rf])
    sc = tile_scores(T, F2, Rf)
    rk = ranks_in_band(sc, band_t, band_r)
    V = {k: verdict(v) for k, v in rk.items()}
    pick, grp = T['pick'], T['group']
    RS = L.resamples(grp, NB)
    FB = (pick == 1) & (T['tile_rank_j'] >= 0.67) & (T['tile_rank_v1'] < 0.3) & (T['tile_rank_v2'] < 0.3)
    say(
        (
            '## SENSITIVITY (not the protocol): reference restricted to the reference tiles RAW v2 calls detail. '
            if detail_only
            else '## '
        )
        + f'Round-2 tiles: {T["n"]} picks (J {int((pick == 1).sum())}, v1 {int((pick == 2).sum())}, v2 {int((pick == 3).sum())}), {len(np.unique(grp))} bursts; common reference {len(Rf)} tiles from {len(set(r["rel"] for r in Rf))} frames, ranked within ISO band'
    )
    say(
        f'Reference tiles per band: '
        + ', '.join(f'{b} {int((band_r == b).sum())}' for b in sorted(set(band_r)))
        + '; tiles per band: '
        + ', '.join(f'{b} {int((band_t == b).sum())}' for b in sorted(set(band_t)))
    )
    say(f'Tiles with a finite score: ' + ', '.join(f'{k} {int(np.isfinite(sc[k][0]).sum())}' for k in sc))
    say()
    mj = (pick == 1) & (V['J'] != -1)
    # verdict of the picked reading (v1 proxy, v2) for the v1/v2-picked tiles
    pv = np.where(pick == 2, V['v1'], np.where(pick == 3, V['v2'], V['J']))
    m23 = ((pick == 2) | (pick == 3)) & (pv != -1)
    m2, m3 = (pick == 2) & (pv != -1), (pick == 3) & (pv != -1)
    names = ['J', 'v1', 'v2'] + list(VARS)
    say(
        '| reading | J-picked: verdict = J [CI] (n) | v1/v2-picked: verdict = picked [CI] (n) | v1-picked | v2-picked | FB sharp / soft / mid of %d | FB sharp share [CI] |'
        % int(FB.sum())
    )
    say('|---|---|---|---|---|---|---|')
    res = {}
    for k in names:
        aj = boot_mean((V[k] == V['J']).astype(float), mj, RS)
        a23 = boot_mean((V[k] == pv).astype(float), m23, RS)
        a2 = boot_mean((V[k] == pv).astype(float), m2, RS)
        a3 = boot_mean((V[k] == pv).astype(float), m3, RS)
        fb = [int((V[k][FB] == s).sum()) for s in (1, 0, -1)]
        fbs = boot_mean((V[k] == 1).astype(float), FB, RS)
        c = lambda a: f'{a[0]:.3f} [{a[1]:.3f}, {a[2]:.3f}] ({a[3]})'
        say(
            f'| {k} | {c(aj)} | {c(a23)} | {c(a2)} | {c(a3)} | {fb[0]} / {fb[1]} / {fb[2]} | {fbs[0]:.3f} [{fbs[1]:.3f}, {fbs[2]:.3f}] |'
        )
        res[k] = dict(j_acc=aj, picked_acc=a23, v1_acc=a2, v2_acc=a3, fb=fb)
    say()
    say(
        'J-picked accuracy of J itself is 1 by construction (same verdict). Verdict agreement counts mid as wrong. A J-picked tile enters when J\'s verdict is sharp or soft.'
    )
    say()
    say('Paired differences vs n0 (v1 posterior) on the same tiles, J-picked accuracy and v1/v2-picked agreement:')
    say()
    for k in VARS[1:]:
        dj = boot_diff((V[k] == V['J']).astype(float), (V['n0'] == V['J']).astype(float), mj, RS)
        dp = boot_diff((V[k] == pv).astype(float), (V['n0'] == pv).astype(float), m23, RS)
        say(
            f'- {k} - n0: J-picked {dj[0]:+.3f} [{dj[1]:+.3f}, {dj[2]:+.3f}]; v1/v2-picked {dp[0]:+.3f} [{dp[1]:+.3f}, {dp[2]:+.3f}]'
        )
        res[k]['dj'], res[k]['dp'] = dj, dp
    say()
    # sanity: the verdict counts of each reading
    say(
        'Verdict counts over all tiles (sharp / soft / mid): '
        + '; '.join(f'{k} ' + ' / '.join(str(int((V[k] == s).sum())) for s in (1, 0, -1)) for k in names)
    )
    say()
    return res, dict(T=T, F2=F2, FB=FB, V=V, rk=rk, sc=sc)


def kill_check(ctx):
    """n0 vs n3 r2 on 5 FB tiles and 5 sharp-texture tiles (spread over their lists, no choice by value)"""
    T, F2, FB = ctx['T'], ctx['F2'], ctx['FB']
    pick = T['pick']
    tex = np.array([L.fnum(r.get('cls_texture')) > 0 for r in T['rows']])
    st = (pick == 1) & tex & (ctx['V']['J'] == 1) & (ctx['V']['v1'] == 1) & (ctx['V']['v2'] == 1)
    say('## Kill check: n0 vs n3 r2 (log10 S_B2 / S_REF) on FB tiles and on sharp-texture tiles')
    say()
    say(
        'FB tiles: the 77 flat-background border tiles. Sharp-texture tiles: J pick, cls_texture > 0 (the share of texture cells), J, v1 and v2 all rank sharp (%d tiles). Every k-th tile of each list.'
        % int(st.sum())
    )
    say()
    say('| group | tile | n0 r2 | n3 r2 | n0 post | n3 post | S_REF / sd_REF (n3 zr) | n0 verdict | n3 verdict |')
    say('|---|---|---|---|---|---|---|---|---|')
    for nm, m in (('FB', FB), ('sharp texture', st)):
        idx = np.where(m)[0]
        sel = idx[np.linspace(0, len(idx) - 1, 5).round().astype(int)] if len(idx) >= 5 else idx
        for i in sel:
            f = F2.get(T['rel'][i])
            if f is None:
                continue
            say(
                f'| {nm} | {T["file"][i]} | {L.fnum(f["n0_r2"]):.2f} | {L.fnum(f["n3_r2"]):.2f} | {L.fnum(f["n0_post"]):.2f} | {L.fnum(f["n3_post"]):.2f} | {L.fnum(f["n3_zr"]):.1f} | {"SHARP SOFT MID".split()[[1, 0, -1].index(int(ctx["V"]["n0"][i]))]} | {"SHARP SOFT MID".split()[[1, 0, -1].index(int(ctx["V"]["n3"][i]))]} |'
            )
    say()
    for nm, m in (('FB', FB), ('sharp texture', st)):
        a = np.array([L.fnum(F2[r]['n0_r2']) if r in F2 else np.nan for r in T['rel']])[m]
        b = np.array([L.fnum(F2[r]['n3_r2']) if r in F2 else np.nan for r in T['rel']])[m]
        say(
            f'{nm}: median r2 n0 {np.nanmedian(a):.2f}, n3 {np.nanmedian(b):.2f}; r2 n0 not finite on {int((~np.isfinite(a)).sum())} of {len(a)}; share of tiles with n3 r2 changed by > 0.05: {np.mean(np.abs(a - b) > 0.05):.2f}'
        )
    say()


def choose(res854, restiles):
    """the choice rule on the pooled univariate 854 paired difference (and, for the record, the Fusion one)"""
    out = {}
    for form in ('univariate', 'Fusion form'):
        ok = []
        for v in VARS[1:]:
            d = res854[form][v]['diff']
            if d is not None and d[1] > -0.02 and d[0] >= -0.01:
                ok.append(v)
        out[form] = ok
        if not ok:
            say(
                f'Choice rule, {form}: no variant of n1-n4 passes (difference CI lower bound > -0.02 and point >= -0.01).'
            )
            continue
        best = sorted(ok, key=lambda v: (-restiles[v]['j_acc'][0], -restiles[v]['fb'][0]))
        say(f'Choice rule, {form}: pass {ok}; by J-picked accuracy then FB sharp count: {best}; picked: {best[0]}')
        out[form + ' pick'] = best[0]
    return out


def main():
    say(f'# v3n evaluation ({NB} burst resamples, seed {L.SEED})')
    say()
    r854 = part854()
    rt, ctx = part_tiles()
    if 'n3' in VARS:
        kill_check(ctx)
    part_tiles(True)
    ch = choose(r854, rt)
    os.makedirs(OUT, exist_ok=True)
    open(os.path.join(OUT, 'eval_v3n.md'), 'w').write('\n'.join(LINES) + '\n')
    json.dump(
        dict(r854=r854, tiles=rt, choice=ch), open(os.path.join(OUT, 'eval_v3n.json'), 'w'), default=float, indent=1
    )


if __name__ == '__main__':
    main()
