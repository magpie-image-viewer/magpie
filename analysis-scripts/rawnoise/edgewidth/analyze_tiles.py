# THROWAWAY spike code (RAW Edge Width, proposed; 2026-10-10). Not runtime. numpy only.
"""D4 of the RAW Edge Width spike: the round-2 tiles (the user's HUMAN picks) under the egc-fb protocol (eval_egc.py: the 296
tiles, the 2010-tile common reference ranked within the ISO band, verdict sharp >= 0.67, soft <= 0.33, else mid = wrong;
FB = J-picked, tile_rank_j >= 0.67, tile_rank_v1 < 0.3, tile_rank_v2 < 0.3 -> 77 tiles), with the RAW Edge Width reading x_E
(EB prior of the 854 set) as one more reading next to Ru (ungated RAW Detail Fusion v1 form) and the stored J / v1s / v2.
Also: the direct tile AUC of x_E against the picked-reading label (sharp or soft verdict of the reading the user picked; mid
dropped) and the FB median s_hat against the user-sharp and user-soft tiles. Reference variants: common (all 2010 tiles) and
detail-only (the reference tiles RAW v2 calls detail).

Usage: analyze_tiles.py   Needs ew_tiles.csv, ew_ref.csv, eb.pkl (analyze854.py), the egc-fb outputs egc_tiles / egc_ref.
Output: $EW_OUT/analyze_tiles.txt and analyze_tiles.json."""

import json
import os
import pickle
import sys

import numpy as np

sys.argv = ['x', '2000']  # eval_egc reads the number of resamples from argv
import common as C  # noqa: E402
import eval_egc as EG  # noqa: E402
import ew  # noqa: E402
import v3lib as L  # noqa: E402

OUT = C.OUT
LINES = []
RES = {}


def say(s=''):
    print(s, flush=True)
    LINES.append(str(s))


def f3(o, lo, hi, d=3):
    return 'n/a' if not np.isfinite(o) else f'{o:.{d}f} [{lo:.{d}f}, {hi:.{d}f}]'


def fd(t, d=3):
    return f'{t[0]:+.{d}f} [{t[1]:+.{d}f}, {t[2]:+.{d}f}]'


def run(detail_only, eb):
    mu0, tau0 = eb
    EG.LINES.clear()
    res, ctx = EG.tiles_part(detail_only)
    T, FB, V, band_t, Rf = ctx['T'], ctx['FB'], ctx['V'], ctx['band_t'], ctx['Rf']
    ET = {r['rel']: r for r in C.read_ew('tiles')}
    ER = {(r['rel'], str(r['cell'])): r for r in C.read_ew('ref')}
    gt = lambda rows, k: np.array([r[k] if r is not None else np.nan for r in rows], float)
    rt = [ET.get(r) for r in T['rel']]
    rr = [ER.get((r['rel'], str(r['cell']))) for r in Rf]
    yt, st_t = gt(rt, 'y'), gt(rt, 'se')
    yr, st_r = gt(rr, 'y'), gt(rr, 'se')
    xt = C.xe(yt, st_t, mu0, tau0)
    xr = C.xe(yr, st_r, mu0, tau0)
    band_r = np.array([r['isoband'] for r in Rf])
    rk = EG.ranks({'E': (xt, xr)}, band_t, band_r)['E']
    V['E'] = EG.verdict(rk)
    have = np.isfinite(yt)
    pick, grp = T['pick'], T['group']
    RS = L.resamples(grp, EG.NB)
    mj = (pick == 1) & (V['J'] != -1)
    pv = np.where(pick == 2, V['v1s'], np.where(pick == 3, V['v2'], V['J']))
    m23 = ((pick == 2) | (pick == 3)) & (pv != -1)
    tag = 'detail-only reference' if detail_only else 'common reference'
    say(
        f'### {tag}: reference tiles {len(Rf)}, tiles with a reading {int(have.sum())} of {T["n"]}, FB {int(FB.sum())} (with a reading {int((FB & have).sum())})\n'
    )
    st = np.array([r['state'] if r is not None else 'missing' for r in rt])
    say(
        'states of the 296 tiles: '
        + ', '.join(f'{k} {int((st == k).sum())}' for k in ('none', 'texture', 'edge', 'lowsnr', 'missing'))
    )
    sr = np.array([r['state'] if r is not None else 'missing' for r in rr])
    say(
        'states of the reference tiles: '
        + ', '.join(f'{k} {int((sr == k).sum())}' for k in ('none', 'texture', 'edge', 'lowsnr', 'missing'))
    )
    say()
    c = lambda a: f'{a[0]:.3f} [{a[1]:.3f}, {a[2]:.3f}] ({a[3]})'
    say(
        '| reading | J-picked: verdict = J [CI] (n) | v1/v2-picked: verdict = picked [CI] (n) | FB sharp / soft / mid | FB sharp share [CI] |'
    )
    say('|---|---|---|---|---|')
    out = {}
    for k in ('J', 'v1s', 'v2', 'Ru', 'G0', 'E'):
        aj = EG.boot_mean((V[k] == V['J']).astype(float), mj, RS)
        a23 = EG.boot_mean((V[k] == pv).astype(float), m23, RS)
        fb = [int((V[k][FB] == s).sum()) for s in (1, 0, -1)]
        fbs = EG.boot_mean((V[k] == 1).astype(float), FB, RS)
        say(f'| {k} | {c(aj)} | {c(a23)} | {fb[0]} / {fb[1]} / {fb[2]} | {fbs[0]:.3f} [{fbs[1]:.3f}, {fbs[2]:.3f}] |')
        out[k] = dict(j_acc=aj, picked_acc=a23, fb=fb, fb_share=fbs)
    say()
    d = {}
    for k in ('Ru', 'G0'):
        dj = EG.boot_diff((V['E'] == V['J']).astype(float), (V[k] == V['J']).astype(float), mj, RS)
        dp = EG.boot_diff((V['E'] == pv).astype(float), (V[k] == pv).astype(float), m23, RS)
        df = EG.boot_diff((V['E'] == 1).astype(float), (V[k] == 1).astype(float), FB, RS)
        say(f'- E - {k} (same tiles): J-picked {fd(dj)}; v1/v2-picked {fd(dp)}; FB sharp share {fd(df)}')
        d[k] = dict(j=dj, p=dp, fb=df)
    out['diff'] = d
    say()
    # direct tile AUC against the picked-reading label
    lab = pv.astype(float)
    mk = (lab != -1) & have
    y = (lab == 1).astype(float)
    # the within-band reference ranks of x_E and of the other readings (higher = sharper)
    rkall = ctx['rk']
    sc = {'xE': rk, 'Ru': rkall['Ru'], 'J': rkall['J'], 'v1s': rkall['v1s'], 'v2': rkall['v2']}
    sc = {k: np.where(np.isfinite(v), v, np.nanmedian(v)) for k, v in sc.items()}
    say(
        f'direct tile AUC against the picked-reading label (sharp vs soft verdict of the reading the user picked, mid dropped): tiles {int(mk.sum())} (sharp {int((y[mk] == 1).sum())}, bursts {len(np.unique(grp[mk]))})'
    )
    say(
        '(the label is the verdict of J, v1 or v2, the reading the user picked; J, v1s and v2 partly define it and are not fair baselines)\n'
    )
    obs, cis, df = L.cond_stats(sc, y, mk, RS, list(sc), [('xE', 'Ru')])
    for k in sc:
        say(f'- {k}: {f3(obs[k], *cis[k])}')
    say(f'- xE - Ru: {fd(df[("xE", "Ru")])}')
    out['auc'] = {k: [obs[k], *cis[k]] for k in sc}
    out['auc']['d_Ru'] = list(df[('xE', 'Ru')])
    # restricted to the RAW-picked tiles (v1/v2-picked): the label there is the verdict of a RAW reading
    m2 = mk & ((pick == 2) | (pick == 3))
    if len(np.unique(y[m2])) == 2:
        obs, cis, df = L.cond_stats(sc, y, m2, RS, ['xE', 'Ru'], [('xE', 'Ru')])
        say(
            f'- RAW-picked tiles only ({int(m2.sum())}, sharp {int((y[m2] == 1).sum())}): xE {f3(obs["xE"], *cis["xE"])}, Ru {f3(obs["Ru"], *cis["Ru"])}, diff {fd(df[("xE", "Ru")])}'
        )
    say()
    # FB s_hat
    s_hat = 2.0**yt
    ok = have & np.isfinite(s_hat)
    groups = {
        'FB tiles': FB & ok,
        'other user-sharp (J-picked, J verdict sharp, not FB)': (pick == 1) & (V['J'] == 1) & ~FB & ok,
        'user-soft (picked reading verdict soft)': (pv == 0) & ok,
        'user-sharp (picked reading verdict sharp)': (pv == 1) & ok,
    }
    say('median s_hat (sensor px, the unshrunk reading) and median y_post by tile group:\n')
    for nm, m in groups.items():
        q = np.percentile(s_hat[m], [25, 75]) if m.any() else [np.nan] * 2
        say(
            f'- {nm}: n {int(m.sum())}, median s_hat {np.median(s_hat[m]):.2f} (q25 {q[0]:.2f}, q75 {q[1]:.2f}); median y_post {np.median(-xt[m]):.3f}'
        )
        out.setdefault('shat', {})[nm] = [int(m.sum()), float(np.median(s_hat[m]))]
    say()
    return out, ctx, rk


def main():
    os.makedirs(OUT, exist_ok=True)
    eb = pickle.load(open(os.path.join(OUT, 'eb.pkl'), 'rb'))
    eb = (eb['mu0'], eb['tau0'])
    say(
        '# RAW Edge Width spike, round-2 tiles (human picks), egc-fb protocol; bootstrap %d, seed %d\n'
        % (EG.NB, L.SEED)
    )
    say(f'EB prior from the 854 set: mu0 {eb[0]:.3f}, tau0 {eb[1]:.3f}\n')
    for det in (False, True):
        RES['detail' if det else 'common'] = run(det, eb)[0]
    open(os.path.join(OUT, 'analyze_tiles.txt'), 'w').write('\n'.join(LINES) + '\n')
    json.dump(RES, open(os.path.join(OUT, 'analyze_tiles.json'), 'w'), indent=1, default=float)


if __name__ == '__main__':
    main()
