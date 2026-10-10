# THROWAWAY spike code (RAW Edge Width, proposed; 2026-10-10). Not runtime. numpy only.
"""D7 of the RAW Edge Width spike: the round-6 picks (the user's HUMAN picks of the reading that matches what the user sees
in the zone: ungated / jpeg / gated), analyse6.py conventions. A pick gives the zone a label: sharp when the picked reading's
within-ISO-band rank is >= 0.5, else soft (skip dropped). A reading agrees when its own rank is on the same side of 0.5 as the
label; strict: also within 0.15 rank of the picked reading. Readings: the six of analyse6 (ungated, jpeg, gated 0.01 / 0.02 /
0.05, ranks against the pool of the ISO band) and the new ones: xE (RAW Edge Width, EB prior), M0u / F1u / F2u (the Fusion forms
of D5 refit on the 854 set on the stored, uncorrected inputs, scored on the items' inputs from the af_ungated frames table).
Two rank references for the Fusion forms: ...u = the LOBO values of the 854 set in the same ISO band; ...p (M0p, F1p, F2p) =
the M0u logits of the round-6 pool frames (frames table inputs) in the same band (M0p is exact in kind; F1p / F2p rank an F
logit against the M0 distribution, an approximation). x_E is ranked against the 854 set only: the pool has no zone boxes, so no
reading of the new kind exists for it (deviation). Bootstrap: bursts with their items, 2000, seed 20261006.

Usage: analyze_r6.py   Needs ew_r6.csv, eb.pkl. Output $EW_OUT/analyze_r6.txt and analyze_r6.json."""

import csv
import json
import os
import pickle
import sys

import numpy as np

import common as C
import v3lib as L

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'rater6'))
import analyse6 as A6  # noqa: E402
from items5 import pct_rank  # noqa: E402

OUT = C.OUT
R6 = os.path.join(C.SC, 'rater6')
LINES = []
RES = {}
NB = 2000


def say(s=''):
    print(s, flush=True)
    LINES.append(str(s))


def fd(t, d=3):
    return 'n/a' if not np.isfinite(t[0]) else f'{t[0]:+.{d}f} [{t[1]:+.{d}f}, {t[2]:+.{d}f}]'


def band_of(iso):
    return np.where(iso < 1600, 'lt1600', np.where(iso <= 5000, '1600-5000', 'ge6400'))


def main():
    os.makedirs(OUT, exist_ok=True)
    eb = pickle.load(open(os.path.join(OUT, 'eb.pkl'), 'rb'))
    mu0, tau0 = eb['mu0'], eb['tau0']
    items = A6.read_csv(os.path.join(R6, 'strata.csv'))
    pool = A6.read_csv(os.path.join(R6, 'work', 'pool.csv'))
    picks = A6.replay(os.path.join(R6, 'picks.csv'))
    ewr = {int(r['idx']): r for r in C.read_ew('r6')}
    fr = {(r['dir'], r['file']): r for r in csv.DictReader(open(os.path.join(R6, 'work', 'af_ungated', 'frames.csv')))}
    # 854 set with the stored (uncorrected) inputs: the reference of the ranks and the fit of M0u / F1u / F2u
    S = C.load_set()
    Dd = S['D']
    S['Xn'] = np.stack([Dd['fa_p'], Dd['fa_tile75'], Dd['lum_r2post'], Dd['lum_z2_log10']], 1)
    rows854 = C.read_ew('854')
    E = C.join_ew(S, rows854)
    xe854 = C.xe(E['y'], E['se'], mu0, tau0)
    fit = S['iso'] >= 1600
    lg, _ = C.lobo_models(S, xe854, fit)
    f0, f1, f2 = C.final_models(S, xe854, fit)
    ref = {'xE': xe854, 'M0u': lg['M0'], 'F1u': lg['F1'], 'F2u': lg['F2']}
    band854 = band_of(S['iso'])
    # pool reference of the Fusion rank: M0u logit of every pool frame (frames table inputs), per ISO band
    pref = {b: [] for b in ('lt1600', '1600-5000', 'ge6400')}
    for r in pool:
        f = fr.get((r['tag'], r['file']))
        if f is None or not np.isfinite(A6.num(f['fa_sn'])):
            continue
        X4 = np.array([[A6.num(f['fa_p']), A6.num(f['fa_tile75']), A6.num(f['lum_r2post']), A6.num(f['lum_z2_log10'])]])
        if np.isfinite(X4).all():
            pref[r['band']].append(float(f0.logit(X4, np.array([A6.num(f['fa_sn'])]))[0]))
    pref = {b: np.array(v) for b, v in pref.items()}
    # items
    tab = A6.rank_tables(pool)
    names_old = ['ungated', 'jpeg', 'gated0.01', 'gated0.02', 'gated0.05']
    names_new = ['xE', 'M0u', 'F1u', 'F2u', 'M0p', 'F1p', 'F2p']
    rec = []
    for o in items:
        idx = int(o['idx'])
        pk = picks.get(idx)
        if pk is None or pk == 'skip' or idx not in ewr:
            continue
        e = ewr[idx]
        f = fr.get((o['tag'], o['file']))
        if f is None:
            continue
        iso = A6.num(o['iso'])
        rv = A6.readings(o)
        rk = {
            k: pct_rank(v, tab[(o['band'], k)]) if np.isfinite(v) and len(tab.get((o['band'], k), [])) > 2 else np.nan
            for k, v in rv.items()
        }
        shown = {'ungated': 'ungated', 'jpeg': 'jpeg', 'gated': 'gated0.02'}[pk]
        if not np.isfinite(rk[shown]):
            continue
        X4 = np.array([[A6.num(f['fa_p']), A6.num(f['fa_tile75']), A6.num(f['lum_r2post']), A6.num(f['lum_z2_log10'])]])
        sn = np.array([A6.num(f['fa_sn'])])
        x = C.xe(np.array([e['y']]), np.array([e['se']]), mu0, tau0)
        X5 = np.hstack([X4, x[:, None]])
        sc = {
            'xE': float(x[0]),
            'M0u': float(f0.logit(X4, sn)[0]),
            'F1u': float(f1.logit(X5, sn)[0]),
            'F2u': float(f2.logit(X5, sn)[0]),
        }
        for k, v in sc.items():
            bm = {
                'lt1600': S['iso'] < 1600,
                '1600-5000': (S['iso'] >= 1600) & (S['iso'] <= 5000),
                'ge6400': S['iso'] >= 6400,
            }[o['band']]
            rk[k] = pct_rank(v, ref[k][bm])
        for k in (
            'M0u',
            'F1u',
            'F2u',
        ):  # the same logits ranked against the pool's M0u logits (F1u / F2u: approximation)
            rk[k[:-1] + 'p'] = pct_rank(sc[k], pref[o['band']])
        sharp = rk[shown] >= 0.5
        ag = {k: bool(np.isfinite(v) and (v >= 0.5) == sharp) for k, v in rk.items()}
        st = {k: bool(ag[k] and abs(v - rk[shown]) <= A6.STRICT) for k, v in rk.items()}
        rec.append(dict(idx=idx, band=o['band'], stratum=o['stratum'], burst=o['burst'], feat=o['feat'] == '1', state=e['state'],
                        agree=ag, strict=st, pick=pk, mg_u=A6.num(o['mg_u']), m0=sc['M0u'], ang=[e[f'ang{i}'] for i in range(18)]))  # fmt: skip
    say(
        f'# RAW Edge Width spike, round-6 picks (human); {len(rec)} scored items, {len({r["burst"] for r in rec})} bursts\n'
    )
    say(f'picks: ' + ', '.join(f'{k} {sum(r["pick"] == k for r in rec)}' for k in ('ungated', 'jpeg', 'gated')))
    say(
        'who was shown: pick counts are not accuracies. Items are not a random sample (strata selected for gated-versus-ungated'
    )
    say('disagreement or featureless frames).\n')
    c = np.corrcoef(np.array([r['mg_u'] for r in rec]), np.array([r['m0'] for r in rec]))[0, 1]
    say(
        f'check: Pearson r between the runtime ungated score mg_u and M0u (refit on the stored, uncorrected inputs) over the items: {c:.3f}'
    )
    say(
        'states of the items: '
        + ', '.join(f'{k} {sum(r["state"] == k for r in rec)}' for k in ('none', 'texture', 'edge', 'lowsnr'))
    )
    say('(the new readings use x_E = prior where the state is none or lowsnr)\n')
    sets = [
        ('pooled', lambda r: True),
        ('ISO >= 6400', lambda r: r['band'] == 'ge6400'),
        ('ISO 1600-5000', lambda r: r['band'] == '1600-5000'),
        ('ISO < 1600', lambda r: r['band'] == 'lt1600'),
        ('featureless stratum', lambda r: r['feat']),
    ]
    RES['agree'] = {}
    for nm, sel in sets:
        rr = [r for r in rec if sel(r)]
        if len(rr) < 3:
            continue
        burst = np.array([r['burst'] for r in rr])
        RS = L.resamples(burst, NB)
        say(f'## {nm}: {len(rr)} items, {len(set(burst))} bursts')
        RES['agree'][nm] = {}
        for kind in ('agree', 'strict'):
            a = {k: np.array([float(r[kind][k]) for r in rr]) for k in names_old + names_new}
            say(f'  {kind} (share of items on which the reading agrees with the label), [95 % CI] burst bootstrap')
            for k in names_old + names_new:
                bs = [a[k][i].mean() for i in RS]
                lo, hi = L.pct(bs)
                say(f'    {k:10s} {a[k].mean():.3f} [{lo:.3f}, {hi:.3f}]')
                RES['agree'][nm][f'{kind}:{k}'] = [float(a[k].mean()), lo, hi]
            for k, b in [
                ('xE', 'ungated'),
                ('F1u', 'ungated'),
                ('F2u', 'ungated'),
                ('M0u', 'ungated'),
                ('F1u', 'M0u'),
                ('F2u', 'M0u'),
                ('M0p', 'ungated'),
                ('F1p', 'ungated'),
                ('F2p', 'ungated'),
                ('F1p', 'M0p'),
                ('F2p', 'M0p'),
            ]:
                d = a[k] - a[b]
                bs = [d[i].mean() for i in RS]
                lo, hi = L.pct(bs)
                say(f'    {k} minus {b}: {fd((d.mean(), lo, hi))}')
                RES['agree'][nm][f'{kind}:{k}-{b}'] = [float(d.mean()), lo, hi]
        say()
    # D1 on the featureless stratum: orientation histogram
    say('## D1 on round 6: orientation of the core gradient axis (share of core px; uniform 0.167 per 3-bin group)\n')
    for nm, sel in (('featureless stratum', lambda r: r['feat']), ('all items', lambda r: True)):
        rr = [r for r in rec if sel(r)]
        a = np.nansum(np.array([r['ang'] for r in rr], float), 0)
        t = a.sum()
        if t > 0:
            say(
                f'- {nm} (zones {len(rr)}, core px {int(t)}): vertical-axis {a[[8, 9, 10]].sum() / t:.3f}, horizontal-axis {a[[17, 0, 1]].sum() / t:.3f}'
            )
    open(os.path.join(OUT, 'analyze_r6.txt'), 'w').write('\n'.join(LINES) + '\n')
    json.dump(RES, open(os.path.join(OUT, 'analyze_r6.json'), 'w'), indent=1, default=float)


if __name__ == '__main__':
    main()
