#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Edge / texture push-pull: what the class map changes, label free.
"""Descriptive statistics of pass 2 (2026-10-20-pp-readings.py) on the judged crops and on the camera AF boxes, no labels:
  - class shares of the target (tiles inside the zone), median and 90th percentile, per set and ISO band
  - how far the class-masked readings move from the shipped ones on the same frame: |x_Ee - x_E|, |x_PP - x_E| (log2 sensor px),
    les_foc - les_full (ln es_n50), t75_foc - t75_full, and the share of frames moved by more than 0.3 log2 (x) / 0.1 (ln)
  - the in-burst spread of each reading (median over bursts of the sd across frames), the scale a pair difference lives on
  - parity: x_E of the whole window against the cached x_E; t75_full against the scored es_q75 of the same call

usage: pp-compose.py --scores scores.json --pp pp.json [--label NAME]"""

import argparse
import json
import math

import numpy as np


def f(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return math.nan
    return v if math.isfinite(v) else math.nan


def band(iso):
    if iso is None or iso < 0:
        return '?'
    return '<1600' if iso < 1600 else '1600-5000' if iso < 6400 else '>=6400'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scores', required=True)
    ap.add_argument('--pp', required=True)
    ap.add_argument('--label', default='')
    a = ap.parse_args()
    cache, pp = json.load(open(a.scores)), json.load(open(a.pp))
    rows = []
    spread = {k: [] for k in ('x_E', 'xEe', 'xPP', 'les_full', 'les_foc', 't75_full', 't75_foc')}
    for ck, e in cache.items():
        burst = {k: [] for k in spread}
        for fr, r in zip(e['frames'], pp.get(ck) or []):
            if not r or 'error' in r or fr.get('raw') is None:
                continue
            n_in = sum(r['n_' + c] for c in ('flat', 'defocus', 'coarse', 'edge', 'texture', 'sat'))
            if not n_in:
                continue
            xe = f(fr['raw'].get('x_E'))
            row = dict(
                set=ck.split('|')[0][0], iso=e.get('iso') or -1, n=n_in,
                **{c: r['n_' + c] / n_in for c in ('flat', 'defocus', 'coarse', 'edge', 'texture')},
                x_E=xe, x_whole=f(r.get('x_E_whole')), xEe=f(r.get('xEe')), xPP=f(r.get('xPP')), aE=f(r.get('aE')),
                les_full=math.log(f(r.get('n50_full'))) if f(r.get('n50_full')) > 0 else math.nan,
                les_foc=math.log(f(r.get('n50_foc'))) if f(r.get('n50_foc')) > 0 else math.nan,
                t75_full=f(r.get('t75_full')), t75_foc=f(r.get('t75_foc')), t75_scored=f(r.get('t75_scored')),
                state=r.get('pp_state'),
            )  # fmt: skip
            rows.append(row)
            for k in burst:
                burst[k].append(row[k])
        for k, v in burst.items():
            v = np.array(v, float)
            v = v[np.isfinite(v)]
            if len(v) >= 3:
                spread[k].append(float(np.std(v)))
    print(f'## {a.label}: {len(rows)} frames')
    print('\nclass shares of the target tiles (median / p90):')
    print('| group | frames | flat | defocus | coarse | edge | texture |')
    print('|---|---|---|---|---|---|---|')
    groups = [('all', lambda r: True)] + [(s, lambda r, s=s: r['set'] == s) for s in 'HCPRV']
    groups += [(f'ISO {b}', lambda r, b=b: band(r['iso']) == b) for b in ('<1600', '1600-5000', '>=6400')]
    for g, fn in groups:
        sel = [r for r in rows if fn(r)]
        if not sel:
            continue
        cells = []
        for c in ('flat', 'defocus', 'coarse', 'edge', 'texture'):
            v = np.array([r[c] for r in sel])
            cells.append(f'{np.median(v):.2f} / {np.percentile(v, 90):.2f}')
        print(f'| {g} | {len(sel)} | ' + ' | '.join(cells) + ' |')
    print('\nchange against the shipped reading on the same frame (median |d|, share |d| > threshold, n):')
    for lab, k0, k1, thr in (
        ('x_Ee - x_E (log2)', 'x_E', 'xEe', 0.3),
        ('x_PP - x_E (log2)', 'x_E', 'xPP', 0.3),
        ('les_foc - les_full (ln)', 'les_full', 'les_foc', 0.1),
        ('t75_foc - t75_full', 't75_full', 't75_foc', 0.02),
    ):
        d = np.array([r[k1] - r[k0] for r in rows], float)
        d = d[np.isfinite(d)]
        if len(d):
            print(f'- {lab}: median |d| {np.median(np.abs(d)):.3f}, |d| > {thr}: {100 * np.mean(np.abs(d) > thr):.1f} %, '
                  f'median d {np.median(d):+.3f}, n {len(d)}')  # fmt: skip
    print('\nin-burst spread (median over bursts of the sd across frames):')
    for k, v in spread.items():
        if v:
            print(f'- {k}: {np.median(v):.3f} ({len(v)} bursts)')
    d = np.array(
        [abs(r['x_whole'] - r['x_E']) for r in rows if math.isfinite(r['x_E']) and math.isfinite(r['x_whole'])]
    )
    t = np.array(
        [
            abs(r['t75_full'] - r['t75_scored'])
            for r in rows
            if math.isfinite(r['t75_full']) and math.isfinite(r['t75_scored'])
        ]
    )
    print(f'\nparity: max |x_E whole - cached x_E| {d.max() if len(d) else math.nan:.2e} ({len(d)} frames); '
          f'max |t75_full - scored es_q75| {t.max() if len(t) else math.nan:.2e} ({len(t)} frames)')  # fmt: skip
    st = {}
    for r in rows:
        st[r['state']] = st.get(r['state'], 0) + 1
    print('push-pull states:', st)


if __name__ == '__main__':
    main()
