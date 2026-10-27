#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-27). Own Render spike, pass 2: owner pair agreement per grey, noise-binned.
"""Reads frames.json of 2026-10-27-or-extract.py and the owner's pick copies (HUMAN labels), and reports per grey (arm):

  A. Box Edges alone: per decided pair, 1 when the frame with the higher Diffraction-Corrected two-pass Box Edges is the frame the
     owner picked, 0 when not, 0.5 when equal or when either frame has no reading (the level could not order them on it).
  B. The shown score S of level v3 with fa_tile75 (and box_src) replaced by the arm, everything else the runtime's own inputs of
     the crop (merged.burst_explain, one-shot); a frame with no S (no edge, Empty Target) is a 0.5 tie.

Pre-registered (before the full run was read; note section 3): primary = A, Ea - J on pairs with sn_ref < 1.70; Own Render replaces
the JPEG box when the burst-bootstrap 95 % lower bound > -3 points and the point >= -1. Above 1.70: Ea replaces the Scoring Tone
when the pooled point >= 0 and no noise bin has its 95 % upper bound below 0. Bins by measured Exposure Noise (pair mean
sn_ref), not ISO. Bootstrap unit: the burst (2000 draws, seed 1); scene clustering is coarser than burst only for C, H stacks.

usage: 2026-10-27-or-eval.py --frames frames.json --out report.md"""

import argparse
import json
import math
import os
import sys

import numpy as np

REPO = os.environ.get('MAGPIE_REPO_CODE') or os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
DATA = os.environ.get('MAGPIE_DATA') or os.path.join(os.path.dirname(REPO), 'magpie-data')
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))
HERE = os.path.dirname(os.path.abspath(__file__))

import importlib.util  # noqa: E402

spec = importlib.util.spec_from_file_location('orx', os.path.join(HERE, '2026-10-27-or-extract.py'))
X = importlib.util.module_from_spec(spec)
spec.loader.exec_module(X)

ARMS_A = ('J', 'S', 'O', 'O0', 'Hc', 'E', 'Ea', 'Ea0', 'Ea2', 'S2')
BINS = (('<1.25', 0, 1.25), ('1.25-1.70', 1.25, 1.70), ('1.70-3', 1.70, 3.0), ('3-6', 3.0, 6.0), ('>=6', 6.0, 1e9))
GROUPS = (('<1.70', 0, 1.70), ('>=1.70', 1.70, 1e9), ('all', 0, 1e9))


def arm_v(f, a):
    d = f.get('arm_' + a) or {}
    v = d.get('v')
    return v if v is not None and v == v and v > 0 else None


def s_of(frames_by_burst, arm_fn):
    """S per frame (key burst|name) when fa_tile75 / box_src come from arm_fn(frame) -> (value or None, box_src)"""
    from field import merged

    out = {}
    for b, fs in frames_by_burst.items():
        idx, inp = [], []
        for f in fs:
            if not f.get('feats') or f.get('tg_state'):
                continue
            v, src = arm_fn(f)
            d = dict(f['feats'], fa_tile75=v, box_src=src, gd_z=None, bl_rel=None)
            idx.append(f)
            inp.append(d)
        if not inp:
            continue
        for f, e in zip(idx, merged.burst_explain(inp)):
            s = e.get('score')
            out[f'{b}|{f["name"]}'] = s if s is not None and s == s else None
    return out


def pairs(frames):
    import validate as V

    fmap = {f'{f["burst"]}|{f["name"]}': f for f in frames}
    recs = []
    for s in X.SETS:
        path, _rk = X.SETS[s]
        groups = V.read_picks(path, s if s in ('C', 'P', 'R') else '')
        for (key, crop), g in groups.items():
            b = f'{s}|{key}|{crop}'
            for a, bb, pick, kind in g['rows'].values():
                if pick == 'T':
                    continue
                fa, fb = fmap.get(f'{b}|{a}'), fmap.get(f'{b}|{bb}')
                if not fa or not fb or not fa.get('feats') or not fb.get('feats'):
                    continue
                sn = [f['feats'].get('sn_ref') for f in (fa, fb)]
                if None in sn:
                    continue
                recs.append(
                    dict(set=s, burst=b, a=fa, b=fb, pick=1 if pick == 'L' else -1, sn=float(np.mean(sn)), kind=kind)
                )
    return recs


def agree(va, vb, pick):
    if va is None or vb is None or va == vb:
        return 0.5
    return 1.0 if (va > vb) == (pick > 0) else 0.0


def boot(bi, x, draws=2000, seed=1):
    """mean of x with a burst bootstrap 95 % CI"""
    rng = np.random.default_rng(seed)
    B = int(bi.max()) + 1
    n = np.bincount(bi, minlength=B).astype(float)
    k = np.bincount(bi, weights=x, minlength=B)
    ix = rng.integers(0, B, size=(draws, B))
    ns, ks = n[ix].sum(1), k[ix].sum(1)
    ok = ns > 0
    lo, hi = np.percentile(ks[ok] / ns[ok], [2.5, 97.5])
    return 100 * k.sum() / n.sum(), 100 * lo, 100 * hi


def table(recs, cols, ref_names, title):
    """cols: {name: per-record agreement array}; ref_names: reference columns for the paired differences"""
    lines = [f'### {title}', '']
    for gname, lo, hi in GROUPS + BINS:
        sel = [i for i, r in enumerate(recs) if lo <= r['sn'] < hi]
        if not sel:
            continue
        bur = sorted({recs[i]['burst'] for i in sel})
        bu = {b: j for j, b in enumerate(bur)}
        bi = np.array([bu[recs[i]['burst']] for i in sel])
        sets = sorted({recs[i]['set'] for i in sel})
        lines.append(f'**{gname}** ({len(sel)} pairs, {len(bur)} bursts; sets {",".join(sets)})')
        lines.append('')
        lines.append('| arm | agreement % [95 % CI] | ' + ' | '.join(f'minus {r} pts' for r in ref_names) + ' |')
        lines.append('|---|---|' + '---|' * len(ref_names))
        for c, v in cols.items():
            x = v[sel]
            a = boot(bi, x)
            ds = []
            for r in ref_names:
                if r == c:
                    ds.append('')
                    continue
                d = boot(bi, x - cols[r][sel])
                ds.append(f'{d[0]:+.1f} [{d[1]:+.1f}, {d[2]:+.1f}]')
            lines.append(f'| {c} | {a[0]:.1f} [{a[1]:.1f}, {a[2]:.1f}] | ' + ' | '.join(ds) + ' |')
        lines.append('')
    return lines


def coverage(recs, arms):
    lines = [
        '### Coverage: share of pairs with a Box Edges reading on both frames, and median share of the box at 255',
        '',
    ]
    lines.append('| arm | ' + ' | '.join(g for g, _, _ in GROUPS + BINS) + ' |')
    lines.append('|---|' + '---|' * len(GROUPS + BINS))
    for a in arms:
        cells = []
        for _g, lo, hi in GROUPS + BINS:
            sel = [r for r in recs if lo <= r['sn'] < hi]
            if not sel:
                cells.append('-')
                continue
            cov = np.mean([arm_v(r['a'], a) is not None and arm_v(r['b'], a) is not None for r in sel])
            cl = [(r['a'].get('arm_' + a) or {}).get('clip') for r in sel]
            cl = [c for c in cl if c is not None]
            cells.append(f'{100 * cov:.0f}%' + (f' / {100 * np.median(cl):.1f}%' if cl else ''))
        lines.append(f'| {a} | ' + ' | '.join(cells) + ' |')
    return lines + ['']


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    frames = json.load(open(a.frames))
    recs = pairs(frames)
    out = [f'# Own Render spike: owner pair agreement ({len(recs)} decided pairs; picks HUMAN)', '']
    # A. Box Edges alone
    colsA = {c: np.array([agree(arm_v(r['a'], c), arm_v(r['b'], c), r['pick']) for r in recs]) for c in ARMS_A}
    out += coverage(recs, ARMS_A)
    out += table(
        recs, colsA, ('J', 'S'), 'A. Box Edges alone (two-pass, Diffraction-Corrected); missing or equal = 0.5'
    )
    # B. the shown S of level v3
    byb = {}
    for f in frames:
        byb.setdefault(f['burst'], []).append(f)
    arms_B = {
        'runtime (J<1.70, S>=1.70)': lambda f: (f['feats'].get('fa_tile75'), f['feats'].get('box_src')),
        'J everywhere (JPEG line)': lambda f: (arm_v(f, 'J'), 'jpeg'),
        'S everywhere': lambda f: (arm_v(f, 'S'), 'raw'),
        'Ea everywhere (RAW line)': lambda f: (arm_v(f, 'Ea'), 'raw'),
        'Ea everywhere (JPEG line)': lambda f: (arm_v(f, 'Ea'), 'jpeg'),
        'Hc everywhere': lambda f: (arm_v(f, 'Hc'), 'raw'),
        'Ea2 everywhere': lambda f: (arm_v(f, 'Ea2'), 'raw'),
    }
    colsB = {}
    for nm, fn in arms_B.items():
        S = s_of(byb, fn)
        colsB[nm] = np.array(
            [
                agree(S.get(f'{r["burst"]}|{r["a"]["name"]}'), S.get(f'{r["burst"]}|{r["b"]["name"]}'), r['pick'])
                for r in recs
            ]
        )
    out += table(
        recs,
        colsB,
        ('runtime (J<1.70, S>=1.70)', 'S everywhere'),
        'B. Shown score S of level v3 with the arm as Box Edges',
    )
    # Order Stability (docs/RULES.md layout) on the H, C, P pairs: baseline = runtime
    sub = [i for i, r in enumerate(recs) if r['set'] in ('H', 'C', 'P')]
    Sall = {nm: s_of(byb, fn) for nm, fn in arms_B.items()}
    Sall['Ea<1.70, S>=1.70'] = s_of(
        byb,
        lambda f: (arm_v(f, 'Ea'), 'raw') if (f['feats'].get('sn_ref') or 9) < 1.70 else (arm_v(f, 'S'), 'raw'),
    )
    base = Sall['runtime (J<1.70, S>=1.70)']

    def rank_in_burst(S):
        rk = {}
        for b, fs in byb.items():
            vals = {f['name']: S.get(f'{b}|{f["name"]}') for f in fs}
            for n, v in vals.items():
                rk[f'{b}|{n}'] = sum(1 for w in vals.values() if w is not None and (v is None or w > v))
        return rk

    rk0 = rank_in_burst(base)
    out += ['### Ground Truth Fusion Order Stability (H, C, P pairs of this run; baseline = runtime)', '']
    out += [
        '| Step | All Pairs Agreement | All Pairs Flips vs Baseline | Top-5 Pairs Agreement | Top-5 Flips vs Baseline |',
        '| :--- | :--- | :--- | :--- | :--- |',
    ]
    for nm, S in Sall.items():
        tot = t5 = ag = ag5 = fl = fl5 = better = worse = b5 = w5 = 0
        for i in sub:
            r = recs[i]
            ka, kb = f'{r["burst"]}|{r["a"]["name"]}', f'{r["burst"]}|{r["b"]["name"]}'
            g1 = agree(S.get(ka), S.get(kb), r['pick'])
            g0 = agree(base.get(ka), base.get(kb), r['pick'])
            o1 = (
                np.sign((S.get(ka) or -1) - (S.get(kb) or -1)) if S.get(ka) is not None and S.get(kb) is not None else 0
            )
            o0 = (
                np.sign((base.get(ka) or -1) - (base.get(kb) or -1))
                if base.get(ka) is not None and base.get(kb) is not None
                else 0
            )
            top = max(rk0[ka], rk0[kb]) < 5
            tot += 1
            ag += g1
            f = o1 != o0
            fl += f
            better += f and g1 > g0
            worse += f and g1 < g0
            if top:
                t5 += 1
                ag5 += g1
                fl5 += f
                b5 += f and g1 > g0
                w5 += f and g1 < g0
        out.append(
            f'| {nm} | {ag:.1f}/{tot} ({100 * ag / tot:.2f}%) | {fl} ({100 * fl / tot:.2f}%) (+{better}, -{worse}) | {ag5:.1f}/{t5} ({100 * ag5 / max(t5, 1):.2f}%) | {fl5} ({100 * fl5 / max(t5, 1):.2f}%) (+{b5}, -{w5}) |'
        )
    out.append('')
    # clip census
    out += ['### Frames with more than 10 % of the box at 255, by grey and noise group', '']
    for nm in ('S_chk', 'Hc', 'Ea', 'E', 'Jr'):
        cells = []
        for g, lo, hi in GROUPS:
            fs = [
                f
                for f in frames
                if f.get('feats')
                and lo <= (f['feats'].get('sn_ref') or 0) < hi
                and (f.get('arm_' + nm) or {}).get('clip') is not None
            ]
            if fs:
                cells.append(f'{g} {100 * np.mean([f["arm_" + nm]["clip"] > 0.10 for f in fs]):.1f}% of {len(fs)}')
        out.append(f'- {nm}: ' + '; '.join(cells))
    rej = [f for f in frames if f.get('feats') and (f['feats'].get('sn_ref') or 9) < 1.70]
    out.append(
        f'- JPEG box rejected (no tone range) below 1.70: {sum(1 for f in rej if f.get("jpeg_reject"))} of {len(rej)} frames'
    )
    out.append('')
    # per set, <1.70, A primary
    out.append('### A per set, sn_ref < 1.70: Ea - J and S - J')
    out.append('')
    for s in X.SETS:
        sel = [i for i, r in enumerate(recs) if r['set'] == s and r['sn'] < 1.70]
        if len(sel) < 10:
            continue
        bur = sorted({recs[i]['burst'] for i in sel})
        bu = {b: j for j, b in enumerate(bur)}
        bi = np.array([bu[recs[i]['burst']] for i in sel])
        cells = []
        for c in ('J', 'S', 'Ea', 'O'):
            cells.append(f'{c} {boot(bi, colsA[c][sel])[0]:.1f}')
        d1 = boot(bi, colsA['Ea'][sel] - colsA['J'][sel])
        d2 = boot(bi, colsA['S'][sel] - colsA['J'][sel])
        out.append(
            f'- {s}: {len(sel)} pairs / {len(bur)} bursts; {", ".join(cells)}; Ea-J {d1[0]:+.1f} [{d1[1]:+.1f}, {d1[2]:+.1f}]; S-J {d2[0]:+.1f} [{d2[1]:+.1f}, {d2[2]:+.1f}]'
        )
    out.append('')
    with open(a.out, 'w') as f:
        f.write('\n'.join(out))
    print('\n'.join(out))


if __name__ == '__main__':
    main()
