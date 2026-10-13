# PROTOTYPE, not runtime code. eagle 2026-10-12. numpy only. Metrics of 2026-10-12-raw-signal-run.py output.
"""Labels:
  854       the user's own grades (HUMAN), 835 usable rows, 47 bursts; bootstrap over bursts (qlib, seed 20261006).
  nearmiss  park30sep bursts 23, 34, 45 (named by the user as AF-pulsing / near-miss bursts); the grades used here are
            AGENT labels (eagle's visual check of 100 % JPEG crops), not human: soft 0910 0951 0968 0969 0970 1086;
            slight 0909 0966 0967; the rest sharp.
  testsets  no labels: noise-band behaviour only.
Usage: py.sh 2026-10-12-raw-signal-eval.py <854|nearmiss|testsets> rows.csv
"""

import csv
import json
import math
import os
import sys

import numpy as np

KINDS = ('GRB', 'GRBa', 'GG', 'ALL6', 'ALL6a', 'GRBd', 'GRBad', 'GGd', 'ALL6d', 'ALL6ad')
EWS = ('G', 'Gc', '4P', '4Pc', 'Gd')
BOXES = ('prune', 'full', 'shrink', 'shrinkh')
BOX_KEYS = (
    'es_c50',
    'es_n50',
    'ob_q25',
    'ob_med',
    'ob_n',
    'tiles_c',
    'hf_n',
    'tx_ok',
    'p_tex',
    'es_q75',
    'noise_sigma',
    'tiles',
)
NM_SOFT = {'0910', '0951', '0968', '0969', '0970', '1086'}
NM_SLIGHT = {'0909', '0966', '0967'}


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return float('nan')


def load(path):
    rows = [r for r in csv.DictReader(open(path)) if not r.get('err')]
    return rows


def raw_detail(r, kind, a, shift=0.0):
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        'rs', os.path.join(os.path.dirname(os.path.abspath(__file__)), '2026-10-12-raw-signal.py')
    )
    RS = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(RS)
    base = kind.rstrip('d') if kind.endswith('d') else kind
    coef = dict(
        GRB=dict(G1R=1, G1B=1, G2R=1, G2B=1), GG=dict(G1G2=1), ALL6=dict(G1G2=2, RB=2, G1R=1, G1B=1, G2R=1, G2B=1)
    )
    c = coef[base.rstrip('a')] if base not in coef else coef[base]
    sums = dict(mean=json.loads(r['mean']), w2=num(r['w2']), n_B2=num(r['n_B2']), n_REF=num(r['n_REF']))
    sums[kind] = (num(r[f'{kind}_S_B2']), num(r[f'{kind}_S_REF']), c)
    return RS.features_from_sums(sums, kind, a, json.loads(r['obv']), shift)


_RS = None


def rs():
    global _RS
    if _RS is None:
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            'rs', os.path.join(os.path.dirname(os.path.abspath(__file__)), '2026-10-12-raw-signal.py')
        )
        _RS = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_RS)
    return _RS


COEF = dict(GRB=dict(G1R=1, G1B=1, G2R=1, G2B=1), GG=dict(G1G2=1), ALL6=dict(G1G2=2, RB=2, G1R=1, G1B=1, G2R=1, G2B=1))


def detail(r, kind, a, shift=0.0):
    base = kind.replace('d', '').replace('a', '') if kind != 'GRBa' else 'GRB'
    base = {'GRB': 'GRB', 'GG': 'GG', 'ALL6': 'ALL6', 'GRBa': 'GRB', 'ALL6a': 'ALL6'}.get(base, base)
    sums = dict(mean=json.loads(r['mean']), w2=num(r['w2']), n_B2=num(r['n_B2']), n_REF=num(r['n_REF']))
    sums[kind] = (num(r[f'{kind}_S_B2']), num(r[f'{kind}_S_REF']), COEF[base])
    return rs().features_from_sums(sums, kind, a, json.loads(r['obv']), shift)


def box_rows(rows, mode):
    out = {}
    for r in rows:
        if num(r.get(f'{mode}_rc')) != 0:
            continue
        d = {k: r[f'{mode}_{k}'] for k in BOX_KEYS}
        d['rc'] = 0
        out[r['path']] = d
    return out


# ------------------------------------------------------------------ 854 (human grades) ------------------------------
def eval_854(path):
    import common as C
    import p1_fit as P1
    import qlib as Q
    from field import framenoise

    d = Q.data()
    S, Xp, sgp = d['S'], d['Xp'], d['sgp']
    D = S['D']
    rows = {r['path']: r for r in load(path)}
    n = len(S['path'])
    have = np.array([p in rows for p in S['path']])
    print(f'854: rows with a reading {have.sum()} of {n} (HUMAN grades)')
    # a_used as the shipped chain (common.load_set)
    import pickle

    fr = {
        o['path']: o for o in pickle.load(open(os.path.join(C.NOISE_OUT, 'refit_frames.pkl'), 'rb')) if 'err' not in o
    }
    recs = []
    for i, p in enumerate(S['path']):
        f = fr[p]
        recs.append(dict(dict(f['noise']), iso=float(S['iso'][i]), model=f['model'], shutter=f['shutter']))
        recs[-1].setdefault('contam', 1.0)
    a_used = np.full(n, np.nan)
    folders = np.array([os.path.dirname(p) for p in S['path']])
    for fo in np.unique(folders):
        ix = np.where(folders == fo)[0]
        a_u, _ = framenoise.resolve([recs[i] for i in ix])
        a_used[ix] = a_u
    shift = np.asarray(D['delta_r2'], float)
    feats = {}
    for k in KINDS:
        r2 = np.full(n, np.nan)
        z2 = np.full(n, np.nan)
        for i, p in enumerate(S['path']):
            if p in rows and np.isfinite(a_used[i]):
                f = detail(rows[p], k, a_used[i], shift[i])
                r2[i], z2[i] = f['r2post'], f['z2log']
        feats[k] = (r2, z2)
    print(
        'parity GRB r2post vs shipped: max |diff| %.2e, corr %.5f'
        % (
            np.nanmax(np.abs(feats['GRB'][0] - Xp[:, 2])),
            np.corrcoef(
                *[v[np.isfinite(feats['GRB'][0]) & np.isfinite(Xp[:, 2])] for v in (feats['GRB'][0], Xp[:, 2])]
            )[0, 1],
        )
    )
    # x_E variants
    xe = {}
    for k in EWS:
        y = np.array([num(rows[p][f'ew{k}_y']) if p in rows else np.nan for p in S['path']])
        se = np.array([num(rows[p][f'ew{k}_se']) if p in rows else np.nan for p in S['path']])
        ok = np.isfinite(y) & np.isfinite(se)
        mu0 = float(np.median(y[ok]))
        tau0 = float(np.sqrt(max(np.var(y[ok]) - np.mean(se[ok] ** 2), 0.05)))
        xe[k] = C.xe(y, se, mu0, tau0)
        fl = ok & (y <= math.log2(0.4) + 1e-6)
        print(
            f'x_E {k:4s}: prior mu0 {mu0:+.3f} tau0 {tau0:.3f}; finite {ok.sum()}, at/below table floor {fl.sum()}; median se {np.median(se[ok]):.3f}'
        )
    print('parity x_E G vs shipped: corr %.4f' % np.corrcoef(xe['G'][have], Xp[have, 4])[0, 1])
    # box variants
    box = {}
    for m in BOX_MODES_EVAL:
        fap, t75, sg = P1.corrected(D, box_rows(rows.values(), m), 1.0)
        box[m] = (fap, t75, np.where(np.isfinite(sg), sg, np.nanmedian(sg)))
    print('parity prune fa_p vs shipped RAW box: max |diff| %.2e' % np.nanmax(np.abs(box['prune'][0] - Xp[:, 0])))
    for m in BOX_MODES_EVAL:
        print(
            f'box {m:8s}: no tile {int(np.sum(~np.isfinite(box[m][1]) & have))}, median RAW sigma {np.nanmedian(box[m][2]):.2f}'
        )

    iso = S['iso']
    bands = {'all': have, 'ISO 1600-5000': have & (iso >= 1600) & (iso < 6400), 'ISO >= 6400': have & (iso >= 6400)}
    # univariate readings
    uni = {}
    for k in KINDS:
        uni[f'r2post_{k}'] = feats[k][0]
    for k in EWS:
        uni[f'x_E_{k}'] = xe[k]
    for m in BOX_MODES_EVAL:
        uni[f'fa_p_{m}'] = np.where(np.isfinite(box[m][0]), box[m][0], -1)
        uni[f't75_{m}'] = np.where(np.isfinite(box[m][1]), box[m][1], -1)
    for name, mk in bands.items():
        sub = {k: v for k, v in uni.items()}
        sub = {k: np.where(np.isfinite(v), v, np.nanmin(v) - 1) for k, v in sub.items()}
        res = Q.evaluate(sub, S, [], mask=mk)
        Q.show(
            {k: res[k] for k in res if k.startswith('r2post')}, ['r2post_GRB'], f'univariate RAW Detail r2post, {name}'
        )
        Q.show({k: res[k] for k in res if k.startswith('x_E')}, ['x_E_G'], f'univariate x_E, {name}')
        Q.show(
            {k: res[k] for k in res if k.startswith(('fa_p', 't75'))},
            ['fa_p_prune', 't75_prune'],
            f'univariate box, {name}',
        )
    # Fusion (merged10 form), LOBO
    models = {'M10 shipped inputs': Q.lobo(S, Xp, sgp)}
    for k in ('GRBa', 'GG', 'ALL6', 'GRBd', 'ALL6a'):
        X = Xp.copy()
        X[:, 2], X[:, 3] = feats[k]
        X[~have, 2:4] = Xp[~have, 2:4]
        models[f'M10 detail={k}'] = Q.lobo(S, X, sgp)
    for k in ('Gc', '4P', '4Pc', 'Gd'):
        X = Xp.copy()
        X[:, 4] = np.where(have, xe[k], Xp[:, 4])
        models[f'M10 x_E={k}'] = Q.lobo(S, X, sgp)
    for m in ('full', 'shrink', 'shrinkh'):
        X = Xp.copy()
        X[:, 0] = np.where(have, box[m][0], Xp[:, 0])
        X[:, 1] = np.where(have, box[m][1], Xp[:, 1])
        sn = np.where(have, box[m][2], sgp)
        models[f'M10 box={m}'] = Q.lobo(S, X, sn)
    X = Xp.copy()
    X[:, 2], X[:, 3] = feats['ALL6']
    X[:, 4] = np.where(have, xe['4Pc'], Xp[:, 4])
    X[~have, 2:4] = Xp[~have, 2:4]
    models['M10 ALL6 + 4Pc'] = Q.lobo(S, X, sgp)
    for name, mk in bands.items():
        res = Q.evaluate(models, S, [], mask=mk)
        Q.show(res, ['M10 shipped inputs'], f'Fusion merged10 form LOBO, {name}')


BOX_MODES_EVAL = ('prune', 'full', 'shrink', 'shrinkh')


# ------------------------------------------------------------------ near-miss (agent labels) ---------------------------
def eval_nearmiss(path):
    rows = load(path)
    tag = np.array([r['tag'] for r in rows])
    fid = [os.path.basename(r['path'])[4:8] for r in rows]
    g = np.array([0 if f in NM_SOFT else 1 if f in NM_SLIGHT else 2 for f in fid])
    a = np.array([num(r['a']) for r in rows])
    sc = {}
    for k in KINDS:
        sc[f'r2post_{k}'] = np.array([detail(r, k, num(r['a']))['r2post'] for r in rows])
    for k in EWS:
        y = np.array([num(r[f'ew{k}_y']) for r in rows])
        se = np.array([num(r[f'ew{k}_se']) for r in rows])
        sc[f'x_E_{k}'] = -np.where(np.isfinite(y), (y / se**2 + 0.365 / 0.609**2) / (1 / se**2 + 1 / 0.609**2), 0.365)
    for m in BOX_MODES_EVAL:
        from field import cppmodel

        v = []
        for r in rows:
            row = {'rb_' + k: num(r[f'{m}_{k}']) for k in BOX_KEYS}
            v.append(cppmodel.classify(row, prefix='rb_')[0] if num(r.get(f'{m}_rc')) == 0 else np.nan)
        sc[f'fa_p_{m}'] = np.array(v)
        sc[f't75_{m}'] = np.array([num(r[f'{m}_es_q75']) for r in rows])
    print(
        'near-miss bursts (AGENT labels: eagle visual check): frames',
        len(rows),
        'soft',
        (g == 0).sum(),
        'slight',
        (g == 1).sum(),
        'sharp',
        (g == 2).sum(),
    )
    print(
        'pair accuracy within each burst: pairs (sharp > soft) | (any higher grade > lower) ; ties 0.5; NaN ranks lowest'
    )
    for k, v in sc.items():
        v = np.where(np.isfinite(v), v, -1e9)
        c1 = n1 = c2 = n2 = 0.0
        for b in np.unique(tag):
            m = tag == b
            vv, gg = v[m], g[m]
            Dv = vv[:, None] - vv[None, :]
            R = np.where(Dv > 0, 1.0, np.where(Dv == 0, 0.5, 0.0))
            hi = gg[:, None] > gg[None, :]
            bh = hi & (gg[:, None] == 2) & (gg[None, :] == 0)
            c1 += R[bh].sum()
            n1 += bh.sum()
            c2 += R[hi].sum()
            n2 += hi.sum()
        print(f'  {k:16s} sharp>soft {c1 / max(n1, 1):.3f} ({int(n1)})   ordinal {c2 / max(n2, 1):.3f} ({int(n2)})')


# ------------------------------------------------------------------ noise bands (no labels) ----------------------------
def eval_bands(path):
    rows = load(path)
    seen, uniq = set(), []
    for r in rows:
        rp = os.path.realpath(r['path'])
        if rp in seen:
            continue
        seen.add(rp)
        uniq.append(r)
    rows = uniq
    iso = np.array([num(r['iso']) for r in rows])
    print(f'frames {len(rows)} (unique files), ISO values {sorted(set(iso.astype(int)))}')
    for lo, hi in ((0, 1600), (1600, 5000), (5000, 9000), (9000, 1e9)):
        m = (iso >= lo) & (iso < hi)
        if not m.any():
            continue
        R = [r for r, k in zip(rows, m) if k]
        f = lambda k: np.array([num(r[k]) for r in R])
        print(f'\n## ISO {lo:.0f}-{hi:.0f}: {m.sum()} frames')
        print(
            '  Dark Strip: row-pair corr in %.3f across %.3f; b_row %.1f DN^2 of pixel var %.0f; G1-G2 diagonal corr %.4f (control %.4f), R-B %.4f'
            % (
                np.median(f('ob_row_pair_in')),
                np.median(f('ob_row_pair_across')),
                np.median(f('ob_b_row')),
                np.median(f('ob_v_pix')),
                np.median(f('ob_g1g2_near')),
                np.median(f('ob_g1g2_far')),
                np.median(f('ob_rb')),
            )
        )
        for t in ('raw', 'destriped'):
            print(
                f'  pure-noise strip z ({t}): '
                + ', '.join(
                    f'{k} B2 {np.nanmean(f(f"sn_{t}_{k}_zB2")):+.2f} REF {np.nanmean(f(f"sn_{t}_{k}_zREF")):+.2f}'
                    for k in ('GRB', 'GG', 'ALL6')
                )
            )
        ca = np.hypot(f('caR_dy'), f('caR_dx')), np.hypot(f('caB_dy'), f('caB_dx'))
        print(
            '  CA |shift| sensor px R median %.2f q90 %.2f; B median %.2f q90 %.2f'
            % (np.median(ca[0]), np.percentile(ca[0], 90), np.median(ca[1]), np.percentile(ca[1], 90))
        )
        for k in EWS:
            y, se = f(f'ew{k}_y'), f(f'ew{k}_se')
            st = [r[f'ew{k}_state'] for r in R]
            ok = np.isfinite(y)
            print(
                f'  x_E {k:4s}: reading {ok.sum()}/{len(R)}, floor {np.sum(ok & (y <= math.log2(0.4) + 1e-6))}, median se {np.nanmedian(se):.3f}, median log2 s {np.nanmedian(y):+.2f}, ms {np.nanmedian(f(f"ew{k}_ms")):.0f}'
            )
        for mm in BOX_MODES_EVAL:
            print(
                f'  box {mm:8s}: noise sigma {np.nanmedian(f(f"{mm}_noise_sigma")):.2f}, no tile {int(np.sum(~np.isfinite(f(f"{mm}_es_q75"))))}, tiles median {np.nanmedian(f(f"{mm}_tiles")):.0f}, es_q75 {np.nanmedian(f(f"{mm}_es_q75")):.3f}, ms {np.nanmedian(f(f"{mm}_ms")):.0f}'
            )


if __name__ == '__main__':
    which, path = sys.argv[1], sys.argv[2]
    dict(nearmiss=eval_nearmiss, testsets=eval_bands, bands=eval_bands).get(which, eval_854)(path)
