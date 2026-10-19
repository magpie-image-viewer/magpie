#!/usr/bin/env python3
# PROTOTYPE, not runtime code
"""RAW Detail history: re-cut of the owner's pair picks by set, ISO band and pair kind (eagle, 2026-10-19).

Reads a COPY of a validate.py score cache (scores.json, per-frame lum_r2post / lum_z2_log10 / logit_crop / fa_p from
the 2026-10-18 run, cache key ps3|t22|merged12b|g15|rgd7) and COPIES of the picks files; uses validate.py's own read
rules (read_picks, pair_table, agree_vec, boot). Labels: the owner's pair picks (human). Nothing here is an agent label.

Questions:
  1. Where in ISO does RAW Detail agree with the owner (finer bands than validate.py: <800, 800-1599, 1600-3200,
     4000-5000, >=6400)?
  2. Is the normal-ISO weakness of lum_r2post a property of the reading or of the pair kind: classic full-sweep stack
     pairs (kind 'full', far-defocused frames included) against gap pairs (near focus)?
  3. Is lum_r2post monotone in defocus on the stacks? Per stack, frames ordered by the Fusion logit on the crop
     (93 % agreement on C, used only as an ordering proxy, not as ground truth), median r2post by rank.

usage: taskset -c 0-1 python <this> --scores <scratch>/scores.json --picks <scratch>/picks --repo <magpie checkout>
"""

import argparse
import os
import sys

import numpy as np


def load_validate(repo):
    sys.path.insert(0, os.path.join(repo, 'analysis-scripts', 'pairval'))
    sys.path.insert(0, repo)
    import validate  # noqa: E402

    return validate


ISO_BINS = (
    ('<800', 0, 800),
    ('800-1599', 800, 1600),
    ('1600-3200', 1600, 3201),
    ('4000-5000', 3201, 6400),
    ('>=6400', 6400, 10**9),
)
COLS = ('lum_r2post', 'lum_z2_log10', 'fa_p', 'logit_crop')


def agree_row(V, recs, rng, draws=2000):
    if not recs:
        return None
    bu = {b: i for i, b in enumerate(sorted({r['burst'] for r in recs}))}
    bi = np.array([bu[r['burst']] for r in recs])
    cells = []
    for c in COLS:
        v = V.agree_vec(recs, c)
        m = ~np.isnan(v)
        a = V.boot(bi[m], v[m], np.ones(m.sum()), draws, rng) if m.sum() else None
        cells.append('-' if a is None else f'{100 * a[0]:.1f} [{100 * a[1]:.1f}, {100 * a[2]:.1f}] (n {a[3]})')
    return f'{len(recs)} / {len(bu)}', cells


def monotone_check(cache, sets, rng):
    """per C / H stack: frames ordered by logit_crop (descending); r2post and z2 relative to the stack's best frame by rank
    position (0 = best, then 1-2, 3-5, 6+); median over stacks"""
    rows = {}
    for k, e in cache.items():
        s = k.split('|')[0]
        if s not in sets:
            continue
        fr = e['frames']
        lg = np.array([np.nan if f.get('logit_crop') is None else f['logit_crop'] for f in fr], float)
        r2 = np.array([np.nan if f.get('lum_r2post') is None else f['lum_r2post'] for f in fr], float)
        z2 = np.array([np.nan if f.get('lum_z2_log10') is None else f['lum_z2_log10'] for f in fr], float)
        ok = ~np.isnan(lg) & ~np.isnan(r2)
        if ok.sum() < 6:
            continue
        o = np.argsort(-lg[ok])
        r2s, z2s = r2[ok][o], z2[ok][o]
        band = 'lowISO' if e['iso'] < 1600 else ('midISO' if e['iso'] < 6400 else 'highISO')
        for name, lo, hi in (
            ('best', 0, 1),
            ('rank 1-2', 1, 3),
            ('rank 3-5', 3, 6),
            ('rank 6-11', 6, 12),
            ('rank 12+', 12, 999),
        ):
            if lo >= len(r2s):
                continue
            rows.setdefault((s, band, name), []).append(
                (np.nanmedian(r2s[lo:hi]) - r2s[0], np.nanmedian(z2s[lo:hi]) - z2s[0])
            )
    out = [
        '### r2post and z2 against the stack best (by logit_crop rank), median over stacks',
        '',
        '| set | ISO | rank group | stacks | median d r2post | median d z2 |',
        '|---|---|---|---|---|---|',
    ]
    for (s, band, name), v in sorted(rows.items()):
        v = np.array(v)
        out.append(
            f'| {s} | {band} | {name} | {len(v)} | {np.nanmedian(v[:, 0]):+.3f} | {np.nanmedian(v[:, 1]):+.3f} |'
        )
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scores', required=True)
    ap.add_argument('--picks', required=True)
    ap.add_argument('--repo', required=True)
    a = ap.parse_args()
    V = load_validate(a.repo)
    import json

    with open(a.scores, encoding='utf-8') as f:
        cache = json.load(f)
    names = {'H': 'H.csv', 'C': 'C.csv', 'P': 'P.csv', 'V1': 'V1.csv', 'V2': 'V2.csv', 'R': 'R5.csv'}
    sets = {s: V.read_picks(os.path.join(a.picks, p), s) for s, p in names.items()}
    recs = V.pair_table(sets, cache)
    rng = np.random.default_rng(1)
    md = [
        f'{len(recs)} decided pairs (owner picks, human). R is listed apart: its 101EOSR5 / 100EOSR5 keys may resolve to '
        'frames of another card (KNOWLEDGE 5ah).',
        '',
    ]
    groups = [
        ('C (card stacks, all C-RAW)', lambda r: r['set'] == 'C'),
        ('C, classic full-sweep rows', lambda r: r['set'] == 'C' and r['kind'] == 'full'),
        ('C, gap rows (near focus)', lambda r: r['set'] == 'C' and r['kind'] != 'full'),
        ('P + V1 + V2 (field bursts)', lambda r: r['set'] in ('P', 'V1', 'V2')),
        ('H (high-ISO stacks, lossless RAW)', lambda r: r['set'] == 'H'),
        ('R (suspect file resolution)', lambda r: r['set'] == 'R'),
    ]
    for title, sel in groups:
        g = [r for r in recs if sel(r)]
        md += [
            f'### {title}',
            '',
            '| ISO | pairs / bursts | ' + ' | '.join(COLS) + ' |',
            '|---|---|' + '---|' * len(COLS),
        ]
        for bname, lo, hi in ISO_BINS + (('all', 0, 10**9),):
            gg = [r for r in g if lo <= r['iso'] < hi]
            row = agree_row(V, gg, rng)
            if row:
                md.append(f'| {bname} | {row[0]} | ' + ' | '.join(row[1]) + ' |')
        md.append('')
    md += monotone_check(cache, ('C', 'H'), rng)
    print('\n'.join(md))


if __name__ == '__main__' and not os.environ.get('ADDON'):
    main()


# ---- add-on test (appended 2026-10-19): does a burst-centred RAW Detail term add to the shipped Fusion logit? ----
def addon_test(repo, scores, picks, col, draws=2000):
    """score = logit_crop + w * (x - burst median of x), x = col (missing x: the burst median, i.e. 0 contribution).
    w fitted by a one-parameter pairwise logistic (Newton, ridge 1e-3) on all OTHER bursts (leave one burst out),
    so the held-out burst's pairs never see their own labels. Sets C, P, V1, V2, H (R left out: suspect file resolution).
    Returns per ISO band: agreement of logit_crop, of the add-on score, and the paired difference with a burst bootstrap."""
    import json

    V = load_validate(repo)
    with open(scores, encoding='utf-8') as f:
        cache = json.load(f)
    names = {'H': 'H.csv', 'C': 'C.csv', 'P': 'P.csv', 'V1': 'V1.csv', 'V2': 'V2.csv'}
    sets = {s: V.read_picks(os.path.join(picks, p), s) for s, p in names.items()}
    # burst-centred value per frame
    cen = {}
    for k, e in cache.items():
        xs = np.array([np.nan if f.get(col) is None else f[col] for f in e['frames']], float)
        med = np.nanmedian(xs) if np.isfinite(xs).any() else 0.0
        cen[k] = {n: (0.0 if not np.isfinite(x) else x - med) for n, x in zip(e['names'], xs)}
    rows = []  # (burst, iso, d_logit, d_x, y)
    for sname, groups in sets.items():
        for (key, crop), g in groups.items():
            bk = f'{sname}|{key}|{crop}'
            e = cache.get(bk)
            if not e:
                continue
            idx = {n: i for i, n in enumerate(e['names'])}
            for a, b, pick, kind in g['rows'].values():
                if pick == 'T':
                    continue
                la, lb = e['frames'][idx[a]].get('logit_crop'), e['frames'][idx[b]].get('logit_crop')
                if la is None or lb is None:
                    continue
                rows.append((bk, e['iso'], la - lb, cen[bk][a] - cen[bk][b], 1.0 if pick == 'L' else 0.0))
    bursts = sorted({r[0] for r in rows})
    bi = np.array([bursts.index(r[0]) for r in rows])
    iso = np.array([r[1] for r in rows])
    dl = np.array([r[2] for r in rows])
    dx = np.array([r[3] for r in rows])
    y = np.array([r[4] for r in rows])

    def fit_w(m):
        w = 0.0
        for _ in range(30):  # Newton on the log-likelihood of y ~ sigmoid(dl + w dx)
            p = 1 / (1 + np.exp(-(dl[m] + w * dx[m])))
            g = np.sum((y[m] - p) * dx[m]) - 1e-3 * w
            h = -np.sum(p * (1 - p) * dx[m] ** 2) - 1e-3
            w -= g / h
        return w

    new = np.empty(len(rows))
    ws = []
    for b in range(len(bursts)):
        test = bi == b
        w = fit_w(~test)
        ws.append(w)
        new[test] = dl[test] + w * dx[test]
    base_ok = np.where(dl == 0, np.nan, ((dl > 0) == (y > 0)).astype(float))
    new_ok = np.where(new == 0, np.nan, ((new > 0) == (y > 0)).astype(float))
    rng = np.random.default_rng(3)
    out = [
        f'### add-on {col}: logit_crop + w (x - burst median), leave one burst out; w median {np.median(ws):+.3f} '
        f'[{np.min(ws):+.3f}, {np.max(ws):+.3f}]',
        '',
        '| ISO | pairs / bursts | logit_crop | + term | paired diff, pts |',
        '|---|---|---|---|---|',
    ]
    for name, lo, hi in (
        ('<1600', 0, 1600),
        ('1600-5000', 1600, 6400),
        ('>=6400', 6400, 10**9),
        ('<6400', 0, 6400),
        ('all', 0, 10**9),
    ):
        m = (iso >= lo) & (iso < hi) & ~np.isnan(base_ok) & ~np.isnan(new_ok)
        if not m.any():
            continue
        u = np.unique(bi[m])
        rb = np.searchsorted(u, bi[m])
        a0 = V.boot(rb, base_ok[m], np.ones(m.sum()), draws, rng)
        a1 = V.boot(rb, new_ok[m], np.ones(m.sum()), draws, rng)
        dd = V.boot(rb, new_ok[m] - base_ok[m], np.ones(m.sum()), draws, rng)
        out.append(
            f'| {name} | {m.sum()} / {len(u)} | {100 * a0[0]:.1f} | {100 * a1[0]:.1f} | '
            f'{100 * dd[0]:+.1f} [{100 * dd[1]:+.1f}, {100 * dd[2]:+.1f}] |'
        )
    return out


if __name__ == '__main__' and os.environ.get('ADDON'):
    _a = argparse.ArgumentParser()
    _a.add_argument('--scores')
    _a.add_argument('--picks')
    _a.add_argument('--repo')
    _x, _ = _a.parse_known_args()
    for _c in ('lum_z2_log10', 'lum_r2post'):
        print('\n'.join(addon_test(_x.repo, _x.scores, _x.picks, _c)))
        print()
