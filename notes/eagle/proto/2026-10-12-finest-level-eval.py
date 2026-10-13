# PROTOTYPE, not runtime code. eagle 2026-10-12. Metrics of 2026-10-12-finest-level-run.py.
"""854: HUMAN grades (qlib protocol, bootstrap over bursts). Readings higher = sharper.
Fusion: merged10 form LOBO, (i) box inputs (fa_p, tile75) replaced by two finest-level readings, (ii) one reading added as
a sixth input to the shipped inputs, (iii) added to the shrink-box inputs (rs_854.csv of the first run).
nearmiss16: MODEL labels (af_field.py runtime level of each frame: sharp 3, likely 2, unsure 1, soft and below 0; JPEG-based,
so the JPEG-derived box readings are favoured by construction) for all 16 bursts, and AGENT labels (eagle's own eye on
100 % JPEG crops) for 5 bursts.
Usage: py.sh 2026-10-12-finest-level-eval.py <854|nearmiss16> fl.csv [rs_854.csv]"""

import csv
import importlib.util
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
FEATS = (
    'a_q75',
    'a_q75_z2',
    'c_auto_q75',
    'c_auto_tot',
    'c_auto_all',
    'b0_q75',
    'b0_tot',
    'b0_all',
    'b1_q75',
    'b1_q90',
    'b1_tot',
    'b1_all',
    'b1_q75_z2',
    'x0z_tot',
    'z0_all',
    'z0_q75',
)
EYE = {  # AGENT labels, eagle visual check: soft 0, slight 1, everything else in these bursts sharp 2
    'park30sep-b23': ({'0910'}, {'0909'}),
    'park30sep-b34': ({'0951', '0968', '0969', '0970'}, {'0966', '0967'}),
    'park30sep-b45': ({'1086'}, set()),
    'park30sep-b35': ({'0986', '0993', '0994', '0995'}, {'0985', '0987', '0988', '0989'}),
    'park1-b226': ({'1040', '1041', '1042', '1043', '1044'}, {'1039'}),
}
MODEL = {'sharp': 3, 'likely': 2, 'unsure': 1}


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return float('nan')


def load(p):
    return [r for r in csv.DictReader(open(p)) if not r.get('err')]


def fill(v):
    v = np.asarray(v, float)
    return np.where(np.isfinite(v), v, np.nanmin(v) - 1 if np.isfinite(v).any() else -1)


def eval_854(path, rs_path):
    import p1_fit as P1
    import qlib as Q

    ev = importlib.util.spec_from_file_location('ev', os.path.join(HERE, '2026-10-12-raw-signal-eval.py'))
    EV = importlib.util.module_from_spec(ev)
    ev.loader.exec_module(EV)
    d = Q.data()
    S, Xp, sgp = d['S'], d['Xp'], d['sgp']
    rows = {r['path']: r for r in load(path)}
    n = len(S['path'])
    have = np.array([p in rows for p in S['path']])
    F = {k: np.array([num(rows[p]['fl_' + k]) if p in rows else np.nan for p in S['path']]) for k in FEATS}
    nt = np.array([num(rows[p]['fl_n_tiles']) if p in rows else np.nan for p in S['path']])
    print(
        f'854 rows {have.sum()} of {n} (HUMAN grades); frames with no selected tile (z1 >= 4): {int(np.sum(nt[have] == 0))}'
    )
    for k in ('q_HL', 'q_HH'):
        q = np.array([num(rows[p][k]) for p in S['path'] if p in rows])
        print(f'  C-RAW step {k}: median {np.median(q):.0f}, share with no comb {np.mean(q == 0):.2f}')
    ms = {k: np.array([num(r[k]) for r in rows.values()]) for k in ('ms_full', 'ms_pruned', 'ms_feat')}
    print(
        '  decode box window, numpy-side timing (crxfast 8 threads): full %.1f ms, pruned %.1f ms; features %.1f ms (medians)'
        % tuple(np.median(v) for v in ms.values())
    )
    iso = S['iso']
    bands = {'all': have, 'ISO 1600-5000': have & (iso >= 1600) & (iso < 6400), 'ISO >= 6400': have & (iso >= 6400)}
    uni = {
        'fa_p shipped (pruned box)': fill(Xp[:, 0]),
        'tile75 shipped': fill(Xp[:, 1]),
        'r2post shipped': fill(Xp[:, 2]),
    }
    uni.update({k: fill(v) for k, v in F.items()})
    for name, mk in bands.items():
        res = Q.evaluate(uni, S, [], mask=mk)
        Q.show(res, ['fa_p shipped (pruned box)', 'r2post shipped'], f'univariate, {name}')
    # Fusion
    shr = None
    if rs_path:
        rr = {r['path']: r for r in EV.load(rs_path)}
        fap, t75, sg = P1.corrected(S['D'], EV.box_rows(rr.values(), 'shrink'), 1.0)
        shr = (fap, t75, np.where(np.isfinite(sg), sg, np.nanmedian(sg)))
    models = {'M10 shipped': Q.lobo(S, Xp, sgp)}
    for a, b in (('b1_q75', 'a_q75'), ('b1_q75', 'b1_tot'), ('a_q75', 'c_auto_q75'), ('b1_q75_z2', 'a_q75_z2')):
        X = Xp.copy()
        X[:, 0], X[:, 1] = F[a], F[b]
        models[f'M10 box -> {a}, {b}'] = Q.lobo(S, X, sgp)
    for a in ('b1_q75', 'a_q75', 'b1_all', 'c_auto_q75', 'b1_q75_z2'):
        X = np.hstack([Xp, F[a][:, None]])
        models[f'M10 + {a}'] = Q.lobo(S, X, sgp, cols=(0, 1, 2, 3, 4, 5))
    if shr is not None:
        Xs = Xp.copy()
        Xs[:, 0], Xs[:, 1] = shr[0], shr[1]
        models['M10 shrink box'] = Q.lobo(S, Xs, shr[2])
        for a in ('b1_q75', 'a_q75'):
            X = np.hstack([Xs, F[a][:, None]])
            models[f'M10 shrink box + {a}'] = Q.lobo(S, X, shr[2], cols=(0, 1, 2, 3, 4, 5))
    for name, mk in bands.items():
        Q.show(Q.evaluate(models, S, [], mask=mk), ['M10 shipped'], f'Fusion merged10 form LOBO, {name}')


def pairs(score, burst, grade):
    v = fill(score)
    c1 = n1 = c2 = n2 = 0.0
    for b in np.unique(burst):
        m = burst == b
        vv, gg = v[m], grade[m]
        ok = gg >= 0
        vv, gg = vv[ok], gg[ok]
        D = vv[:, None] - vv[None, :]
        R = np.where(D > 0, 1.0, np.where(D == 0, 0.5, 0.0))
        hi = gg[:, None] > gg[None, :]
        bh = hi & (gg[:, None] == gg.max()) & (gg[None, :] == 0)
        c1 += R[bh].sum()
        n1 += bh.sum()
        c2 += R[hi].sum()
        n2 += hi.sum()
    return c1 / max(n1, 1), int(n1), c2 / max(n2, 1), int(n2)


def eval_nearmiss(path):
    from field import cppmodel

    rows = load(path)
    burst = np.array([r['tag'].split('|')[0] for r in rows])
    tag = [r['tag'].split('|')[1] for r in rows]
    fid = [os.path.basename(r['path'])[4:8] for r in rows]
    gm = np.array([MODEL.get(t, 0) for t in tag])
    ge = np.array(
        [(0 if f in EYE[b][0] else 1 if f in EYE[b][1] else 2) if b in EYE else -1 for b, f in zip(burst, fid)]
    )
    sc = {k: np.array([num(r['fl_' + k]) for r in rows]) for k in FEATS}
    for m in ('prune', 'shrink'):
        v = []
        for r in rows:
            row = {
                'rb_' + k: num(r.get(f'{m}_{k}'))
                for k in ('es_c50', 'es_n50', 'ob_q25', 'ob_med', 'ob_n', 'tiles_c', 'hf_n', 'tx_ok', 'p_tex')
            }
            v.append(cppmodel.classify(row, prefix='rb_')[0] if num(r.get(f'{m}_rc')) == 0 else np.nan)
        sc[f'box fa_p {m}'] = np.array(v)
        sc[f'box tile75 {m}'] = np.array([num(r.get(f'{m}_es_q75')) for r in rows])
    sc['RAW Detail r2post'] = np.array([num(r['GRB_r2post']) for r in rows])
    print(f'near-miss set: {len(rows)} frames, {len(np.unique(burst))} bursts')
    print(
        'MODEL labels (runtime level, JPEG-based: not human, not agent): sharp>soft pairs and ordinal pairs over 16 bursts'
    )
    print('AGENT labels (eagle own eye, 5 bursts): same')
    for k, v in sc.items():
        a = pairs(v, burst, gm)
        e = pairs(v[ge >= 0], burst[ge >= 0], ge[ge >= 0])
        print(
            f'  {k:20s} model: {a[0]:.3f} ({a[1]}) ord {a[2]:.3f} ({a[3]}) | own eye: {e[0]:.3f} ({e[1]}) ord {e[2]:.3f} ({e[3]})'
        )


if __name__ == '__main__':
    if sys.argv[1] == '854':
        eval_854(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
    else:
        eval_nearmiss(sys.argv[2])
