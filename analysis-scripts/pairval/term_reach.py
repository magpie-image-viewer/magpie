#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-10-18 -- the reach of every Algorithms term row: the 1st and 99th percentile of the row's contribution to the
Fusion logit over a reference corpus. The numbers are pasted into field/librows.py (REACH, REACH_V); the runtime never imports this.

Two pools, pooled per row (a row's contrib is the sum of its inputs' terms at the frame's own Ln, as librows._term_row computes it;
RAW Noise is the noise term):
  viewer: the frames of the 40 validation bursts (--viewer URL of a scratch viewer that has the validation folders as a root,
          --validation DIR with main/iso-*/ and controls/). Each frame's rows are read from GET /api/libview/rows (the AF box, the
          burst terms as the viewer scores them), only the rows whose state is not 'off'.
  pairs:  the frames of the pair-set bursts that validate.py scored (--scores validate-out/scores.json). Their inputs are the pair
          crop's (480 px, registered); merged.burst_explain runs over the burst's frames named in the picks, and the same sums are
          taken. A burst-centred row (Green Detail, Band Ladder) is skipped for a frame with no reading, as the viewer's rows do.
Prints the table (n, p01, p99 per row per pool and pooled), MAX = the largest |bound| rounded up to 0.5, and the REACH lines.

usage: python analysis-scripts/pairval/term_reach.py --viewer http://127.0.0.1:8101 --validation DIR --scores scores.json [--out pools.json]
       (a later run: --load pools.json --scores scores.json)

Prototype code, throwaway in the sense of the project's research-tool rule."""

import argparse
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

ROWS = (
    'afbox',
    'edgewidth',
    'edgesteep',
    'detailsnr',
    'rawnoise',
)  # merged14: Green Detail and Burst Octaves are advisories, not in the score
TERM_OF = {  # row id -> the burst_explain terms it sums
    'afbox': ('fa_p', 'fa_tile75'),
    'edgewidth': ('x_E',),
    'edgesteep': ('les',),
    'detailsnr': ('tdf', 'tdm'),
}
BURST_ROWS = ()  # merged14 has no burst-centred row in the bars (a missing reading adds 0 and stays in the pool)


def get(url, tries=1):
    for _ in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return json.load(r)
        except Exception:
            time.sleep(1)
    return {}


def viewer_pool(base, val):
    """{row: [contrib]} of every frame of the validation folders, from the viewer's rows endpoint"""
    out = {r: [] for r in ROWS}
    dirs = []
    for sub in ('main/iso-lt1600', 'main/iso-1600-5000', 'main/iso-ge6400', 'controls'):
        top = os.path.join(val, sub)
        dirs += [os.path.join(top, d) for d in sorted(os.listdir(top))]
    for d in dirs:
        q = urllib.parse.quote(d)
        t0 = time.time()
        while time.time() - t0 < 900:  # every wait has a timeout
            st = get(f'{base}/api/status?d={q}')
            rg = st.get('rgd') or {}
            if st.get('state') == 'done' and (not rg or rg.get('state') in (None, 'done', 'idle')):
                break
            time.sleep(2)
        n = 0
        for f in sorted(os.listdir(d)):
            if not f.lower().endswith('.cr3'):
                continue
            j = get(f'{base}/api/libview/rows?p={urllib.parse.quote(os.path.join(d, f))}&blind=0')
            for r in j.get('rows', []):
                if r['group'] == 'term' and r['id'] in out and r['state'] != 'off' and r.get('contrib') is not None:
                    out[r['id']].append(float(r['contrib']))
                    n += 1
        print('viewer', os.path.basename(d), n, 'row values', flush=True)
    return out


def pairs_pool(scores):
    """{row: [contrib]} of the pair-set frames, merged.burst_explain over each scored burst"""
    from field import merged

    out = {r: [] for r in ROWS}
    with open(scores, encoding='utf-8') as f:
        cache = json.load(f)
    for ck, b in cache.items():
        feats = []
        for fr in b['frames']:
            if fr.get('sn_ref') is None or fr.get('fa_p') is None and fr.get('fa_tile75') is None:
                continue
            feats.append(
                dict(
                    fa_p=fr.get('fa_p'),
                    fa_tile75=fr.get('fa_tile75'),
                    x_E=fr.get('x_E'),
                    sn_ref=fr.get('sn_ref'),
                    es_n50=fr.get('es_n50'),
                    tdm=fr.get('tdm'),
                    tdf=fr.get('tdf'),
                    box_src=fr.get('box_src'),
                    airy=0.0,
                )
            )
        if not feats:
            continue
        for e in merged.burst_explain(feats):
            if e is None or e['model'] != 'main':
                continue
            t = {x['name']: x for x in e['terms']}
            for rid, names in TERM_OF.items():
                ts = [t[n] for n in names]
                if rid in BURST_ROWS and all(x['missing'] for x in ts):
                    continue
                out[rid].append(sum(x['term'] for x in ts))
            out['rawnoise'].append(e['noise']['term'])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--viewer')
    ap.add_argument('--validation')
    ap.add_argument('--scores')
    ap.add_argument('--out', help='json of the pooled values (a scratch folder)')
    ap.add_argument(
        '--load', help='a saved --out json: its viewer pool is used instead of --viewer (the walk takes long)'
    )
    a = ap.parse_args()
    pools = {}
    if a.load:
        with open(a.load, encoding='utf-8') as f:
            pools['viewer'] = json.load(f)['viewer']
    elif a.viewer:
        pools['viewer'] = viewer_pool(a.viewer.rstrip('/'), a.validation)
    if a.scores:
        pools['pairs'] = pairs_pool(a.scores)
    pools['pooled'] = {r: sum((p[r] for p in pools.values()), []) for r in ROWS}
    if a.out:
        with open(a.out, 'w', encoding='utf-8') as f:
            json.dump(pools, f)
    print(f'{"row":12s}' + ''.join(f'  {k:>7s}: n, p01, p99    ' for k in pools))
    reach = {}
    for r in ROWS:
        line = f'{r:12s}'
        for k, p in pools.items():
            v = np.array(p[r], float)
            v = v[np.isfinite(v)]
            if len(v):
                lo, hi = np.percentile(v, [1, 99])
                line += f'  {len(v):6d} {lo:+7.2f} {hi:+7.2f}   '
                if k == 'pooled':
                    reach[r] = (round(float(lo), 2), round(float(hi), 2))
            else:
                line += '       -                  '
        print(line)
    mx = math.ceil(max(max(abs(lo), abs(hi)) for lo, hi in reach.values()) * 2) / 2
    print('REACH = {')
    for r, (lo, hi) in reach.items():
        print(f"    '{r}': ({lo}, {hi}),")
    print('}')
    print('REACH_MAX =', mx)


if __name__ == '__main__':
    main()
