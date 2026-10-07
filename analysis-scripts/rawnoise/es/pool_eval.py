# research spike, throwaway (Edge Spread typical edge, 2026-10-07). Not runtime. Reads scratch CSVs only.
"""Offline poolings of the per-contour Edge Spread dump (dump_contours.py) and their evaluation on the 854 graded set (the
user's own human grades; no agent labels), the Fusion add-on, the within-burst test, the flagged soft frames, the fresh ratings
copy and the round-4 picks. Writes the report text to stdout (redirect it) and a JSON to $ES_OUT/pool_eval.json.

Poolings of log2 sigma over the contours of a zone (weights w = 1 / max(sd_log2, 0.03)^2 unless stated):
  med    weighted median
  trim   weighted trimmed mean, the sharpest and the bluntest 20 % of the weight dropped
  cmed   weighted median with weight t (contrast / noise, the significance of the contour; the dump keeps no amplitude)
  best30 / best10 / best50   weighted median of the sharpest 30 % / 10 % / 50 % of the contours (at least one)
Scopes: det = valid contours of zones in detail state (the spike-1 coverage), val = valid contours of any zone, sig = every
contour with t >= T_CONTRAST that is not on the sigma floor (no chi2 or sd gate), with the minimum counts n >= 3 and n >= 8.
Norm: raw, or ex = per-contour diffraction correction field.diffraction.width_fix with sa = 0.42 * 0.55 um * N / pitch.

Usage: pool_eval.py [NB] ; env ES_OUT (default $MAGPIE_SCRATCH/rawnoise/es2)."""

import csv
import json
import os
import sys
import time

NB = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
sys.argv = ['x', str(NB)]
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np  # noqa: E402

import eval_es as X  # noqa: E402

L, E = X.L, X.E
import es as ES  # noqa: E402

SCR = os.environ.get('MAGPIE_SCRATCH', '.')
OUT = os.environ.get('ES_OUT', os.path.join(SCR, 'rawnoise', 'es2'))
RN = X.RN
FRESH = os.path.join(RN, 'labels', 'ratings_user_2026-10-07.csv')
PICKS = os.path.join(RN, 'rater4', 'picks_final_2026-10-07.csv')
ITEMS = os.path.join(RN, 'rater4', 'items.json')
FLAG = ['R52_7996', 'R52_7997', 'R52_7998', 'R52_8053', 'R52_8054']
say = print
POOLS = ['med', 'trim', 'cmed', 'best30', 'best10', 'best50']
SCOPES = [('det', 1), ('val', 3), ('val', 8), ('sig', 3), ('sig', 8)]
t_ = ES.T_CONTRAST


def pool(x, w, t, kind):
    """pooled log2 sigma of one zone from contour log2 sigma x, weights w, significance t"""
    o = np.argsort(x)
    x, w, t = x[o], w[o], t[o]
    if kind == 'med':
        return ES.weighted_quantile(x, w, 0.5)
    if kind == 'cmed':
        return ES.weighted_quantile(x, t, 0.5)
    if kind == 'trim':
        cw = (np.cumsum(w) - 0.5 * w) / w.sum()
        k = (cw >= 0.2) & (cw <= 0.8)
        if not k.any():
            k[:] = True
        return float(np.average(x[k], weights=w[k]))
    f = {'best30': 0.3, 'best10': 0.1, 'best50': 0.5}[kind]
    k = max(1, int(np.ceil(f * len(x))))
    return ES.weighted_quantile(x[:k], w[:k], 0.5)


def load_contours(path, key):
    """dump rows -> {key value: {fit: dict of arrays}}"""
    by = {}
    for r in csv.DictReader(open(path)):
        by.setdefault((r[key], r['fit']), []).append(r)
    out = {}
    for (k, fit), rs in by.items():
        out.setdefault(k, {})[fit] = {
            c: np.array(
                [{'True': 1.0, 'False': 0.0}.get(r[c]) if r[c] in ('True', 'False') else float(r[c]) for r in rs]
            )
            for c in ('sigma', 'sd_log2', 't', 'floor', 'valid')
        }
    return out


def variants():
    for fit in ('es', 'rgb'):
        for norm in ('raw', 'ex'):
            for sc, nm in SCOPES:
                for p in POOLS:
                    yield f'{fit}|{p}|{sc}{nm}|{norm}', fit, p, sc, nm, norm


def scores(keys, cons, state, sa):
    """{variant: array of -log2 pooled sigma (nan = no reading)} for the zone keys. state[(key, fit)]: zone state"""
    S = {}
    for name, fit, p, sc, nm, norm in variants():
        v = np.full(len(keys), np.nan)
        for i, k in enumerate(keys):
            c = cons.get(k, {}).get(fit)
            if c is None or len(c['sigma']) == 0:
                continue
            if sc == 'det':
                m = (c['valid'] == 1) & (state.get((k, fit)) == 'detail')
            elif sc == 'val':
                m = c['valid'] == 1
            else:
                m = (c['t'] >= t_) & (c['floor'] == 0) & np.isfinite(c['sigma']) & np.isfinite(c['sd_log2'])
            if m.sum() < nm:
                continue
            s = c['sigma'][m]
            if norm == 'ex':
                from field import diffraction as DF

                s = DF.width_fix(s, sa[i])
            x = np.log2(s)
            w = 1.0 / np.maximum(c['sd_log2'][m], 0.03) ** 2
            v[i] = -pool(x, w, c['t'][m], p)
        S[name] = v
    return S


def pairacc(S, y, group, bursts):
    """per burst: (correct pairs, pairs) of sharp-over-not-sharp pairs, ties 0.5"""
    c, n = np.zeros(len(bursts)), np.zeros(len(bursts))
    for j, g in enumerate(bursts):
        m = group == g
        a, b = S[m & (y == 1)], S[m & (y == 0)]
        if len(a) == 0 or len(b) == 0:
            continue
        d = a[:, None] - b[None, :]
        c[j] = (d > 0).sum() + 0.5 * (d == 0).sum()
        n[j] = d.size
    return c, n


def main():
    t0 = time.time()
    D = L.load854()
    zr = {r['path']: r for r in X.csvrows(os.path.join(OUT, 'zones854.csv'))}
    have = np.array([p in zr for p in D['path']])
    for k in list(D):
        if isinstance(D[k], np.ndarray) and len(D[k]) == len(have):
            D[k] = D[k][have]
    D['n'] = int(have.sum())
    n = D['n']
    paths = list(D['path'])
    Z = [zr[p] for p in paths]
    fn, pit = X.col(Z, 'fnum'), X.col(Z, 'pitch_um')
    sa = X.airy_px(fn, pit)
    cons = load_contours(os.path.join(OUT, 'contours854.csv'), 'path')
    state = {}
    for p in paths:
        for fit in ('es', 'rgb'):
            state[(p, fit)] = zr[p].get(fit + '_state')
    y, grp = D['y_a'], D['group']
    say(
        f'# Edge Spread typical edge: pooled readings on the 854 graded set (user human grades), {n} rows with a dump of {len(have)}'
    )
    say()
    say(
        f'Burst bootstrap {NB}, seed 20261006; rows pos {int(y.sum())} neg {int((1 - y).sum())}; bursts {len(set(grp))}.'
    )
    say()
    tp = time.time()
    SV = scores(paths, cons, state, sa)
    t_pool = (time.time() - tp) / (n * len(SV))
    cover = {k: np.isfinite(v) for k, v in SV.items()}
    S = {k: X.worst(v) for k, v in SV.items()}
    # spike-1 zone readings, from the new dump (same measure_fold, es_ and rgb_ forms)
    for fit in ('es', 'rgb'):
        v = np.array([float(zr[p][fit + '_sigma']) if zr[p][fit + '_state'] == 'detail' else np.nan for p in paths])
        SV[f's1|{fit}_sigma'] = -np.log2(v)
        cover[f's1|{fit}_sigma'] = np.isfinite(v)
        S[f's1|{fit}_sigma'] = X.worst(-np.log2(v))
    S['v1'] = D['lum_r2post']
    cover['v1'] = np.ones(n, bool)
    RS = L.resamples(grp, NB)
    allm = np.ones(n, bool)
    names = [k for k in S if k != 'v1']
    # screening: pooled AUC for every variant
    obs, cis, df = L.cond_stats(S, y, allm, RS, ['v1'] + names, [(k, 'v1') for k in names])
    say('## Screening, pooled AUC [CI] / paired diff vs v1, coverage')
    say()
    say(
        'Ordered by the point AUC; the choice of the best variants below is made on these same labels (selection bias).'
    )
    say()
    say('| variant | AUC [CI] | diff vs v1 [CI] | coverage |')
    say('|---|---|---|---|')
    say(f'| v1 | {L.f3(obs["v1"], *cis["v1"])} | | 1.00 |')
    order = sorted(names, key=lambda k: -obs[k])
    for k in order:
        say(f'| {k} | {L.f3(obs[k], *cis[k])} | {L.f3(*df[(k, "v1")])} | {cover[k].mean():.2f} |')
    say()
    best = order[:3]
    for pre in ('es|', 'rgb|'):
        b = [k for k in order if k.startswith(pre)]
        if b and b[0] not in best:
            best.append(b[0])
    for k in ('es|med|det1|raw', 'rgb|med|det1|raw'):
        if k not in best:
            best.append(k)
    base = ['s1|es_sigma', 's1|rgb_sigma']
    show = ['v1'] + base + best
    # full table
    N = fn
    masks = [('pooled', allm)] + [(m, f(D['iso'])) for m, f in L.BANDS] + [(m, f(N)) for m, f in X.FBANDS]
    pairs = [(k, 'v1') for k in show if k != 'v1']
    st = [L.cond_stats(S, y, mk, RS, show, pairs) for _, mk in masks]
    say('## Best variants and the spike-1 readings: AUC [CI] / paired diff vs v1 [CI] by band')
    say()
    say('| score | ' + ' | '.join(m for m, _ in masks) + ' |')
    say('|' + '---|' * (1 + len(masks)))
    for k in show:
        say(f'| {k} | ' + ' | '.join(X.cell(s, k) for s in st) + ' |')
    say()
    say('Rows per condition: ' + ', '.join(f'{m} {int(mk.sum())} (pos {int((y[mk] == 1).sum())})' for m, mk in masks))
    say()
    say(
        'Coverage: '
        + '; '.join(f'{k} ' + ', '.join(f'{m} {cover[k][mk].mean():.2f}' for m, mk in masks[:4]) for k in show)
    )
    say()
    # AUC on covered rows only
    say('## AUC on the rows each variant covers (no worst-rank filling), and v1 on the same rows')
    say()
    say('| variant | rows | pos | AUC [CI] | v1 same rows | diff [CI] |')
    say('|---|---|---|---|---|---|')
    for k in show[1:]:
        mk = cover[k]
        s2 = L.cond_stats({k: SV[k], 'v1': S['v1']}, y, mk, RS, [k, 'v1'], [(k, 'v1')])
        say(
            f'| {k} | {int(mk.sum())} | {int((y[mk] == 1).sum())} | {L.f3(s2[0][k], *s2[1][k])} | {L.f3(s2[0]["v1"], *s2[1]["v1"])} | {L.f3(*s2[2][(k, "v1")])} |'
        )
    say()
    # Fusion
    from field import merged

    s0m, lo, hi = merged.MAIN['s0'], merged.MAIN['lo'], merged.MAIN['hi']
    Ln = np.clip(np.log2(np.maximum(D['fa_sn'], 1e-6) / s0m), lo, hi)
    Ln = np.where(np.isfinite(Ln), Ln, 0.0)
    F4 = {'JPEGonly': E.lobo_m4(np.stack([D['fa_p'], D['fa_tile75'], D['lum_z2_log10']], 1), Ln, y, grp, allm)}
    F4['v1'] = E.lobo_m4(np.stack([D['fa_p'], D['fa_tile75'], S['v1'], D['lum_z2_log10']], 1), Ln, y, grp, allm)
    for k in show[1:]:
        F4[k] = E.lobo_m4(np.stack([D['fa_p'], D['fa_tile75'], S[k], D['lum_z2_log10']], 1), Ln, y, grp, allm)
        F4[k + '+v1'] = E.lobo_m4(
            np.stack([D['fa_p'], D['fa_tile75'], S['v1'], D['lum_z2_log10'], S[k]], 1), Ln, y, grp, allm
        )
    fn_ = list(F4)
    fp = (
        [(k, 'v1') for k in fn_ if k not in ('v1', 'JPEGonly') and not k.endswith('+v1')]
        + [(k, 'JPEGonly') for k in fn_ if k != 'JPEGonly']
        + [(k, 'v1') for k in fn_ if k.endswith('+v1')]
    )
    fst = [L.cond_stats(F4, y, mk, RS, fn_, fp) for _, mk in masks[:4]]
    say(
        '## Fusion add-on (merged5 terms + Ln interactions, LOBO ridge as eval_es); candidate in the RAW slot, or "+v1" = candidate added next to v1'
    )
    say()
    say('AUC [CI]; gain vs the Fusion with v1 [CI] (for "+v1" rows: gain over v1 alone); gain vs JPEG-only floor [CI]')
    say()
    say('| model | ' + ' | '.join(m for m, _ in masks[:4]) + ' |')
    say('|' + '---|' * 5)
    for k in fn_:
        c = []
        for s in fst:
            t = L.f3(s[0][k], *s[1][k])
            if (k, 'v1') in s[2]:
                t += ' ; vs v1 ' + L.f3(*s[2][(k, 'v1')])
            if k != 'JPEGonly':
                t += ' ; vs JPEG-only ' + L.f3(*s[2][(k, 'JPEGonly')])
            c.append(t)
        say(f'| {k} | ' + ' | '.join(c) + ' |')
    say()
    # within-burst
    bursts = np.array(sorted(set(grp)))
    W = dict(S)
    W.update({'Fusion(v1)': F4['v1']})
    wn = ['v1', 'Fusion(v1)'] + base + best
    cb = {k: pairacc(W[k], y, grp, bursts) for k in wn}
    ok = cb['v1'][1] > 0
    nb_ = int(ok.sum())
    rng = np.random.default_rng(20261006)
    draws = [rng.integers(0, nb_, nb_) for _ in range(NB)]

    def wb(k, ref=None):
        c, m = cb[k][0][ok], cb[k][1][ok]
        o = c.sum() / m.sum()
        bs = [c[d].sum() / m[d].sum() for d in draws]
        if ref is None:
            return o, *L.pct(bs)
        c2, m2 = cb[ref][0][ok], cb[ref][1][ok]
        bd = [c[d].sum() / m[d].sum() - c2[d].sum() / m2[d].sum() for d in draws]
        return o - c2.sum() / m2.sum(), *L.pct(bd)

    say(
        f'## Within-burst pairwise accuracy (sharp frame above not-sharp frame, ties 0.5), {nb_} bursts with both classes, {int(cb["v1"][1].sum())} pairs'
    )
    say()
    say('| score | accuracy [CI] | diff vs v1 [CI] | diff vs Fusion(v1) [CI] |')
    say('|---|---|---|---|')
    for k in wn:
        a = wb(k)
        d1 = '' if k == 'v1' else L.f3(*wb(k, 'v1'))
        d2 = '' if k == 'Fusion(v1)' else L.f3(*wb(k, 'Fusion(v1)'))
        say(f'| {k} | {L.f3(*a)} | {d1} | {d2} |')
    say()
    # flagged frames
    say(
        '## Flagged soft frames (R52_7996, 7998, 8053) and neighbours: rank inside the burst (1 = sharpest) / burst size, score'
    )
    say()
    say('| frame | grade | ' + ' | '.join(['v1', 'Fusion(v1)'] + best) + ' |')
    say('|---|---|' + '---|' * (2 + len(best)))
    for fl in FLAG:
        for i in np.nonzero([os.path.basename(p).startswith(fl) for p in paths])[0]:
            m = grp == grp[i]
            c = []
            for k in ['v1', 'Fusion(v1)'] + best:
                v = W[k]
                c.append(f'{int((v[m] > v[i]).sum()) + 1}/{int(m.sum())} ({v[i]:.2f})')
            say(f'| {fl} | {D["grade"][i]} | ' + ' | '.join(c) + ' |')
    say()
    # fresh labels
    fr = {}
    for r in csv.DictReader(open(FRESH)):
        if r.get('grade'):
            fr[r['path']] = r['grade']
    have_f = np.array([p in fr for p in paths])
    yf = np.array([1.0 if fr.get(p) == 'sharp' else 0.0 for p in paths])
    chg = int((have_f & (yf != y)).sum())
    say(
        f'## Fresh ratings copy (2026-10-07), headline pooled AUC, same rows {int(have_f.sum())} of {n}; y changed on {chg} rows (sharp vs rest)'
    )
    say()
    ns = ['v1'] + base + best
    s3 = L.cond_stats(S, yf, have_f, RS, ns, [(k, 'v1') for k in ns if k != 'v1'])
    say('| score | AUC [CI] | diff vs v1 [CI] |')
    say('|---|---|---|')
    for k in ns:
        say(f'| {k} | {L.f3(s3[0][k], *s3[1][k])} | {"" if k == "v1" else L.f3(*s3[2][(k, "v1")])} |')
    say()
    say(
        f'Timing: pooling alone {1e6 * t_pool:.1f} us per zone per variant (time.perf_counter, mean over {n * len(SV)} calls). '
        f'edge_spread per zone (dump, time.perf_counter inside es.edge_spread): '
        + ', '.join(
            f'{f} mean {np.mean(X.col(Z, f + "_ms")):.0f} ms, median {np.median(X.col(Z, f + "_ms")):.0f} ms'
            for f in ('es', 'rgb')
        )
    )
    say()
    # picks
    picks(SV, S, show, best, base, paths, D, Z, RS)
    json.dump(dict(auc={k: [obs[k], list(cis[k])] for k in obs}), open(os.path.join(OUT, 'pool_eval.json'), 'w'))
    say(f'(run time {time.time() - t0:.0f} s)')


def picks(SV854, S854, show, best, base, paths, D, Z, RS):
    """round-4 picks: a pick labels a zone. Readings of the other RAW cards are the cards of items.json; es variants are ranked
    inside the 854 zones of the same ISO band (a stand-in reference, there is no es dump of the round-4 reference)."""
    items = {it['idx']: it for it in json.load(open(ITEMS))['items']}
    pk = [r for r in X.csvrows(PICKS)]
    zi = {int(r['path']): r for r in X.csvrows(os.path.join(OUT, 'zonesr4.csv'))}
    keys = sorted(zi)
    sk = [str(k) for k in keys]
    state = {(str(k), fit): zi[k].get(fit + '_state') for k in keys for fit in ('es', 'rgb')}
    sa = X.airy_px(X.col([zi[k] for k in keys], 'fnum'), X.col([zi[k] for k in keys], 'pitch_um'))
    cons2 = load_contours(os.path.join(OUT, 'contoursr4.csv'), 'path')
    SI = scores(sk, cons2, state, sa)
    for fit in ('es', 'rgb'):
        v = np.array([float(zi[k][fit + '_sigma']) if zi[k][fit + '_state'] == 'detail' else np.nan for k in keys])
        SI[f's1|{fit}_sigma'] = -np.log2(v)
    # reference: the 854 zones of the band, nodetail ranks worst
    bands854 = np.array([('lt1600' if i < 1600 else '1600-5000' if i < 6400 else 'ge6400') for i in D['iso']])
    rank = {}
    for k in base + best:
        ref = np.where(np.isfinite(SV854[k]), SV854[k], -1e9)
        xi = np.where(np.isfinite(SI[k]), SI[k], -1e9)
        rank[k] = {}
        for j, key in enumerate(keys):
            b = items[key]['band']
            rank[k][key] = X.rank_ref(np.sort(ref[bands854 == b]), xi[j])
    verdict = lambda r: 'SHARP' if r >= 0.67 else 'SOFT' if r <= 0.33 else 'MID'
    rows = []
    for r in pk:
        key = int(r['idx'])
        if key not in zi:
            continue
        pick = r['pick']
        rk = {c: float(r[c + '_rank']) for c in ('v1', 'v2', 'jpeg', 'n1', 'n4')}
        pv = r[pick + '_verdict']
        pr = rk[pick]
        rows.append((key, items[key]['burst'], items[key]['band'], pv, pr, rk, {k: rank[k][key] for k in rank}))
    nrow = len(rows)
    burst = np.array([x[1] for x in rows])
    RSp = L.resamples(burst, NB)
    names = ['n4', 'v1', 'v2', 'jpeg'] + base + best
    agree, strict = {}, {}
    for k in names:
        rr = np.array([x[5][k] if k in x[5] else x[6][k] for x in rows])
        pr = np.array([x[4] for x in rows])
        vk = np.array([verdict(v) if np.isfinite(v) else 'NONE' for v in rr])
        pv = np.array([x[3] for x in rows])
        agree[k] = (vk == pv).astype(float)
        strict[k] = ((vk == pv) & (np.abs(rr - pr) <= 0.15)).astype(float)
    band = np.array([x[2] for x in rows])
    subs = [
        ('pooled', np.ones(nrow, bool)),
        ('ISO <1600', band == 'lt1600'),
        ('ISO 1600-5000', band == '1600-5000'),
        ('ISO >=6400', band == 'ge6400'),
    ]
    say(f'## Round-4 picks (the user human picks; {nrow} picked items), agreement share like rank/results_picks.md')
    say()
    say(
        'Rule: a pick labels a zone; a reading is right when its verdict (SHARP >= 0.67, SOFT <= 0.33, else MID by rank) equals the verdict of the picked reading. Strict: also |rank - picked rank| <= 0.15. n4, v1, v2, jpeg ranks are the card ranks of the picks file; es variants are ranked inside the 854 zones of the same ISO band (stand-in reference, different zone sizes). Bootstrap unit the burst.'
    )
    say()
    for nm, A in (('agreement', agree), ('strict', strict)):
        say(f'### {nm}')
        say()
        say('| reading | ' + ' | '.join(f'{s} (n={int(m.sum())})' for s, m in subs) + ' |')
        say('|' + '---|' * 5)
        for k in names:
            c = []
            for s, m in subs:
                v = E.boot_mean(A[k], m, RSp)
                c.append(f'{v[0]:.3f} [{v[1]:.3f}, {v[2]:.3f}] ({int(A[k][m].sum())}/{int(m.sum())})')
            say(f'| {k} | ' + ' | '.join(c) + ' |')
        say()
        say('Paired difference vs v1 (agreement share) [CI], pooled:')
        say()
        for k in names:
            if k == 'v1':
                continue
            d = E.boot_diff(A[k], A['v1'], subs[0][1], RSp)
            say(f'- {k} - v1: {d[0]:+.3f} [{d[1]:+.3f}, {d[2]:+.3f}]')
        say()


if __name__ == '__main__':
    main()
