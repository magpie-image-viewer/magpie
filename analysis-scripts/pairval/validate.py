#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-10-17 -- Pair Rating validator: how often does each per-frame algorithm score agree with the user?

Reads only the picks.csv files named on the command line (copies of the user's Pair Rating answers; never the live ratings
file), scores every frame the picks name on the SAME registered pair crop with the runtime's own functions
(field/pairscore.score_burst: the Fusion Score on the crop and on the AF box, its inputs, Green Detail, Band Ladder), and
counts per pair: the algorithm agrees when the frame it scores higher is the frame the user called sharper. A cannot-tell
answer, an anchor row (a synthetic blur) and a pair the score cannot order (a missing reading, an exact tie) are left out of
that algorithm's count. Higher is read as sharper for every column (rb_sn is the RAW noise reading, a control that should sit
near 50 %).

Per set and per ISO band (under 1600, 1600 to 6399 shown as "1600-5000", 6400 and up): pair agreement with a stack-level
bootstrap 95 % CI (the unit is the burst, 2000 draws), the paired difference to the Fusion Score on the crop (same pairs),
and for the Fusion logit on the crop the agreement against the size of its gap (quartile bands of |gap|, and the cumulative
"gap at least t" rows with the share of the pairs they keep). The user's answers are human answers; no agent labels here.

usage: python analysis-scripts/pairval/validate.py --set NAME=picks.csv [--set ...] --root DIR [--root DIR ...] --out DIR
  --root: the folders the frame names are found under (the burst key of a picks row is <folder>/<first frame>+<n>, the frame
          is <root>/<folder>/<name>; the card's DCIM folder, the SSD, the raws folder); MAGPIE_RAWS is added when set
  --out:  scratch folder: scores.json (the per-frame scores, a cache between runs), validate.md (the tables)
  --draws, --seed: bootstrap draws (default 2000) and seed

Prototype code, throwaway in the sense of the project's research-tool rule: it is not imported by the runtime."""

import argparse
import csv
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

BANDS = (('<1600', 0, 1600), ('1600-5000', 1600, 6400), ('>=6400', 6400, 10**9))  # name, lo, hi (ISO, hi exclusive)
COLS = (
    ('logit_crop', 'Fusion logit on the crop (merged12, in its burst, as the viewer)'),
    ('logit_base', 'Fusion logit on the crop alone (a burst of one: no burst centring)'),
    ('logit_af', 'Fusion logit on the AF box alone'),
    ('fa_p', 'Detail Contrast p (input)'),
    ('fa_tile75', 'fa_tile75 (input)'),
    ('es_n50', 'edge steepness es_n50 (input)'),
    ('lum_r2post', 'RAW Detail lum_r2post (input)'),
    ('lum_z2_log10', 'RAW Detail lum_z2_log10 (input)'),
    ('x_E', 'RAW Edge Width x_E (input)'),
    ('gd_z', 'Green Detail gd_z'),
    ('bl_rel', 'Band Ladder bl_rel'),
    ('rb_sn', 'RAW noise rb_sn (control)'),
)


def parse_reg(s):
    """'dy,dx/dy,dx' -> ((dy, dx), (dy, dx)) of the pair's two frames, or None"""
    try:
        a, b = s.split('/')
        return tuple(tuple(int(v) for v in x.split(',')) for x in (a, b))
    except (ValueError, AttributeError):
        return None


def read_picks(path):
    """picks.csv -> {(burst key, crop): {names: [...], reg: {name: (dy, dx)}, rows: [(a, b, pick)]}}; the last answer of a
    pair is the one kept, anchor rows are left out. A frame whose last `skip` / `unskip` row (a = the frame name) is `skip`
    was marked not comparable by the owner: every pair involving it is dropped and it is not scored"""
    out = {}
    gone = {}
    with open(path, newline='', encoding='utf-8') as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        if r['pick'] in ('skip', 'unskip'):
            gone.setdefault(r['burst'], {})[r['a']] = r['pick'] == 'skip'
    for r in rows:
        a, b, pick = r['a'], r['b'], r['pick']
        if a.startswith('anchor:') or b.startswith('anchor:') or pick not in ('L', 'R', 'T'):
            continue
        sk = gone.get(r['burst'], {})
        if sk.get(a) or sk.get(b):
            continue
        reg = parse_reg(r['reg'])
        if reg is None:
            continue
        g = out.setdefault((r['burst'], r['crop']), dict(names=[], reg={}, rows={}))
        for n, rg in zip((a, b), reg):
            if n not in g['reg']:
                g['names'].append(n)
            g['reg'][n] = rg
        g['rows'][frozenset((a, b))] = (a, b, pick)
    return out


def find(roots, key, name):
    """the file of frame `name` of the burst `key` (<folder>/<first>+<n>) under the roots, or None"""
    d = os.path.dirname(key)
    for root in roots:
        for p in (os.path.join(root, d, name), os.path.join(root, os.path.basename(d), name), os.path.join(root, name)):
            if os.path.isfile(p):
                return p
    return None


def score_all(sets, roots, cache_path):
    """the scores of every burst of every set: {set: {key|crop: dict(iso, names, frames)}}; reuses cache_path"""
    from field import pairscore

    cache = {}
    if os.path.isfile(cache_path):
        with open(cache_path, encoding='utf-8') as f:
            cache = json.load(f)
    for sname, groups in sets.items():
        for (key, crop), g in groups.items():
            ck = f'{sname}|{key}|{crop}'
            if ck in cache and cache[ck].get('v') == pairscore.version():
                continue
            names = g['names']
            paths = [find(roots, key, n) for n in names]
            if any(p is None for p in paths):
                print('missing frames, burst left out:', sname, key, [n for n, p in zip(names, paths) if p is None][:3])
                continue
            reg = [g['reg'][n] for n in names]
            res = pairscore.score_burst(paths, crop, reg, [True] * len(names))
            iso = None
            try:
                iso = pairscore.frame_row(paths[0])[0].get('iso')
            except Exception:
                pass
            cache[ck] = dict(v=pairscore.version(), iso=iso, names=names, frames=res['frames'], ms=res['ms'])
            print(f'scored {ck}: {len(names)} frames, {res["ms"]} ms, iso {iso}', flush=True)
            with open(cache_path + '.new', 'w', encoding='utf-8') as f:
                json.dump(cache, f)
            os.replace(cache_path + '.new', cache_path)
    return cache


def pair_table(sets, cache):
    """one record per decided pair: dict(set, burst, iso, pick (+1 a sharper, -1 b), s: {col: (sa, sb)})"""
    recs = []
    for sname, groups in sets.items():
        for (key, crop), g in groups.items():
            e = cache.get(f'{sname}|{key}|{crop}')
            if not e:
                continue
            idx = {n: i for i, n in enumerate(e['names'])}
            for a, b, pick in g['rows'].values():
                if pick == 'T':
                    continue
                fa, fb = e['frames'][idx[a]], e['frames'][idx[b]]
                recs.append(
                    dict(
                        set=sname,
                        burst=f'{sname}|{key}|{crop}',
                        iso=e['iso'],
                        pick=1 if pick == 'L' else -1,
                        s={c: (fa.get(c), fb.get(c)) for c, _ in COLS},
                    )
                )
    return recs


def agree_vec(recs, col):
    """per record 1.0 agree, 0.0 disagree, nan no verdict -> array"""
    v = np.full(len(recs), np.nan)
    for i, r in enumerate(recs):
        sa, sb = r['s'][col]
        if sa is None or sb is None or sa == sb:
            continue
        v[i] = 1.0 if (sa > sb) == (r['pick'] > 0) else 0.0
    return v


def boot(bursts, num, den, draws, rng):
    """bootstrap over bursts: bursts = per-record burst index (0..B-1), num and den per-record arrays (0/1 and 0/1 counted) ->
    (point, lo, hi, n pairs); the burst is the resampling unit"""
    B = int(bursts.max()) + 1 if len(bursts) else 0
    n = np.bincount(bursts, weights=den, minlength=B)
    k = np.bincount(bursts, weights=num, minlength=B)
    if den.sum() == 0:
        return None
    pt = k.sum() / n.sum()
    ix = rng.integers(0, B, size=(draws, B))
    ns, ks = n[ix].sum(1), k[ix].sum(1)
    ok = ns > 0
    q = np.percentile(ks[ok] / ns[ok], [2.5, 97.5])
    return pt, q[0], q[1], int(n.sum())


def fmt(r):
    return '-' if r is None else f'{100 * r[0]:.1f} [{100 * r[1]:.1f}, {100 * r[2]:.1f}] (n {r[3]})'


def fmt_d(r):
    return '-' if r is None else f'{100 * r[0]:+.1f} [{100 * r[1]:+.1f}, {100 * r[2]:+.1f}]'


def stats(recs, draws, rng):
    """the markdown rows of one group of records: per column agreement with CI and the paired difference to logit_crop"""
    if not recs:
        return ['(no pairs)']
    bu = {b: i for i, b in enumerate(sorted({r['burst'] for r in recs}))}
    bi = np.array([bu[r['burst']] for r in recs])
    ref = agree_vec(recs, 'logit_crop')
    lines = [
        f'{len(recs)} decided pairs, {len(bu)} bursts',
        '',
        '| score | agreement % [95 % CI] | paired diff to Fusion crop, pts |',
        '|---|---|---|',
    ]
    for c, label in COLS:
        v = agree_vec(recs, c)
        m = ~np.isnan(v)
        a = boot(bi[m], v[m], np.ones(m.sum()), draws, rng)
        d = None
        if c != 'logit_crop':
            both = m & ~np.isnan(ref)
            if both.sum():
                d = boot(bi[both], v[both] - ref[both], np.ones(both.sum()), draws, rng)  # mean of the difference
        lines.append(f'| {label} | {fmt(a)} | {"" if c == "logit_crop" else fmt_d(d)} |')
    return lines


def gap_curve(recs, draws, rng):
    """agreement of the Fusion logit on the crop against |gap|: quartile bands and cumulative thresholds -> lines"""
    ag = agree_vec(recs, 'logit_crop')
    gp = np.array(
        [
            abs(r['s']['logit_crop'][0] - r['s']['logit_crop'][1]) if ag[i] == ag[i] else np.nan
            for i, r in enumerate(recs)
        ]
    )
    m = ~np.isnan(ag)
    if m.sum() < 8:
        return ['(too few pairs)']
    bu = {b: i for i, b in enumerate(sorted({r['burst'] for r in recs}))}
    bi = np.array([bu[r['burst']] for r in recs])
    q = np.percentile(gp[m], [0, 25, 50, 75, 100])
    lines = ['| |gap| band (logit) | agreement % [95 % CI] |', '|---|---|']
    for k in range(4):
        sel = m & (gp >= q[k]) & ((gp < q[k + 1]) if k < 3 else (gp <= q[k + 1]))
        lines.append(
            f'| {q[k]:.2f} to {q[k + 1]:.2f} | {fmt(boot(bi[sel], ag[sel], np.ones(sel.sum()), draws, rng))} |'
        )
    lines += ['', '| gap at least | share of pairs kept % | agreement % [95 % CI] |', '|---|---|---|']
    for t in (0, 1, 2, 3, 4, 6, 8):
        sel = m & (gp >= t)
        if sel.sum() >= 8:
            lines.append(
                f'| {t} | {100 * sel.sum() / m.sum():.0f} | {fmt(boot(bi[sel], ag[sel], np.ones(sel.sum()), draws, rng))} |'
            )
    return lines


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--set', action='append', required=True, help='NAME=picks.csv')
    ap.add_argument('--root', action='append', default=[])
    ap.add_argument('--out', required=True)
    ap.add_argument('--draws', type=int, default=2000)
    ap.add_argument('--seed', type=int, default=1)
    a = ap.parse_args()
    roots = list(a.root) + ([os.environ['MAGPIE_RAWS']] if os.environ.get('MAGPIE_RAWS') else [])
    os.makedirs(a.out, exist_ok=True)
    sets = {}
    for s in a.set:
        name, path = s.split('=', 1)
        sets[name] = read_picks(path)
        print(f'{name}: {len(sets[name])} bursts, {sum(len(g["rows"]) for g in sets[name].values())} frame pairs')
    cache = score_all(sets, roots, os.path.join(a.out, 'scores.json'))
    recs = pair_table(sets, cache)
    rng = np.random.default_rng(a.seed)
    md = [
        '# Pair Rating validator (research tool 2026-10-17)',
        '',
        f'Human answers, {len(recs)} decided pairs; bootstrap unit: the burst, {a.draws} draws.',
        '',
    ]
    groups = [(n, [r for r in recs if r['set'] == n]) for n in sets] + [('all sets', recs)]
    for n, rs in groups:
        md += [f'## {n}', '', *stats(rs, a.draws, rng), '']
        for bn, lo, hi in BANDS:
            sub = [r for r in rs if r['iso'] is not None and lo <= r['iso'] < hi]
            if sub:
                md += [f'### {n}, ISO {bn}', '', *stats(sub, a.draws, rng), '']
        md += [f'### {n}: Fusion logit on the crop, agreement against |gap|', '', *gap_curve(rs, a.draws, rng), '']
    with open(os.path.join(a.out, 'validate.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(md))
    print('\n'.join(md))


if __name__ == '__main__':
    main()
