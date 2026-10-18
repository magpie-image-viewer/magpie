#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-18). The noise input on the AF box, where the box moves between frames.
"""usage: blackstrip-afbox-eval.py AFBOX_JSON PAIRS_JSON PICKS_DIR OUT_MD

The pair crops of validate.py are fixed, registered 480 px crops, so their Ln hardly moves inside a burst (median sd 0.001 to
0.056). The runtime scores the camera's AF box, which changes place and size from frame to frame: there Ln moves (burst
R52_9494..9510: 2 stops). This scores every R, C and P frame on its AF box (merged12b inputs from track.measure, no Green Detail
or Band Ladder: those are crop terms) in its burst, per noise input, and reads the owner's pair picks (HUMAN; judged on the
crop, so a pair agrees when the AF-box score orders the two frames as the owner did). Paired against V0 on the same pairs, burst
bootstrap. Also: the within-burst Ln spread on the AF boxes and its correlation with the owner-relevant order."""

import importlib.util
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('bse', os.path.join(HERE, '2026-10-18-blackstrip-eval.py'))
E = importlib.util.module_from_spec(spec)
sys.argv_saved = sys.argv
spec.loader.exec_module(E)
V, merged = E.V, E.merged


def main():
    afbox_json, pairs_json, picks_dir, out_md = sys.argv[1:5]
    af = json.load(open(afbox_json))
    meas = json.load(open(pairs_json))
    f_ref, K = E.calib([m for b in meas.values() for m in b.values()])
    sets = {s: V.read_picks(os.path.join(picks_dir, s, 'picks.csv'), s) for s in ('C', 'P', 'R')}
    arms = {}
    spread = {v: {} for v in E.VARIANTS[:5]}
    for v in E.VARIANTS:
        sc = {}
        for ck, fr in af.items():
            names = list(fr)
            fe = [
                dict((k, fr[n].get(k)) for k in ('fa_p', 'fa_tile75', 'rb_sn', 'es_n50', 'x_E', 'airy')) for n in names
            ]
            ms = [fr[n].get('bs') for n in names]
            vals = E.variant_values(fe, ms, v, f_ref, K)
            fv = [dict(f, rb_sn=x) for f, x in zip(fe, vals)]
            u, _X = E.uhat_burst(fv, E.SHIP_B)
            sc[ck] = {n: (None if x is None else -x) for n, x in zip(names, u)}
            if v in spread:
                L = [merged.noise_term(f) for f in fv]
                L = [x for x in L if x is not None]
                if len(L) >= 3:
                    spread[v].setdefault(ck.split('|')[0], []).append(float(np.std(L)))
        arms[v] = sc
    recs = []
    for sname, groups in sets.items():
        for (key, crop), g in groups.items():
            ck = f'{sname}|{key}|{crop}'
            if ck not in af:
                continue
            for a, b, pick, kind in g['rows'].values():
                if pick == 'T':
                    continue
                s = {v: (arms[v][ck].get(a), arms[v][ck].get(b)) for v in E.VARIANTS}
                iso = next((af[ck][n]['bs'].get('iso') for n in af[ck] if 'iso' in af[ck][n].get('bs', {})), None)
                recs.append(dict(set=sname, burst=ck, iso=iso, pick=1 if pick == 'L' else -1, s=s))
    V.COLS = tuple((v, v) for v in E.VARIANTS)
    rng = np.random.default_rng(1)

    def table(rs, title):
        bu = {b: i for i, b in enumerate(sorted({r['burst'] for r in rs}))}
        bi = np.array([bu[r['burst']] for r in rs])
        ref = V.agree_vec(rs, 'V0 rb_sn')
        out = [
            f'### {title}: {len(rs)} decided pairs, {len(bu)} bursts',
            '',
            '| input (AF box, no refit) | agreement % [95 % CI] | paired vs V0 |',
            '|---|---|---|',
        ]
        for c in E.VARIANTS:
            v = V.agree_vec(rs, c)
            m = ~np.isnan(v)
            a = V.boot(bi[m], v[m], np.ones(m.sum()), 2000, rng)
            both = m & ~np.isnan(ref)
            d = V.boot(bi[both], v[both] - ref[both], np.ones(both.sum()), 2000, rng) if both.sum() else None
            out.append(f'| {c} | {V.fmt(a)} | {V.fmt_d(d)} |')
        return out + ['']

    md = [
        '# Noise input on the AF box (eagle prototype 2026-10-18)',
        '',
        '## Within-burst sd of Ln on the AF box (median over bursts)',
        '',
    ]
    md += ['| input | C | P | R | R bursts with sd > 0.25 |', '|---|---|---|---|---|']
    for v in spread:
        cells = [f"{np.median(spread[v].get(s, [math.nan])):.3f}" for s in ('C', 'P', 'R')]
        n25 = sum(x > 0.25 for x in spread[v].get('R', []))
        md.append(f'| {v} | ' + ' | '.join(cells) + f" | {n25} of {len(spread[v].get('R', []))} |")
    md += ['', '## Pair agreement on the AF box (owner picks, HUMAN)', '']
    for s in ('C', 'P', 'R'):
        md += table([r for r in recs if r['set'] == s], f'set {s}')
    for bn, lo, hi in V.BANDS:
        rs = [r for r in recs if r['iso'] is not None and lo <= r['iso'] < hi]
        if rs:
            md += table(rs, f'C+P+R, ISO {bn}')
    md += table(recs, 'C+P+R')
    # the bursts where Ln moves most on the AF box: agreement V0 vs V3 / V4 there
    big = {ck for ck, fr in af.items() if ck.startswith('R|')}
    sds = {}
    for ck in big:
        L = [merged.noise_term(dict(rb_sn=fr['rb_sn'])) for fr in af[ck].values() if fr.get('rb_sn')]
        L = [x for x in L if x is not None]
        if len(L) >= 3:
            sds[ck] = float(np.std(L))
    mov = {ck for ck, x in sds.items() if x > 0.25}
    md += table([r for r in recs if r['burst'] in mov], f'R bursts whose AF-box Ln sd > 0.25 ({len(mov)})')
    with open(out_md, 'w') as f:
        f.write('\n'.join(md))
    print('\n'.join(md))


if __name__ == '__main__':
    main()
