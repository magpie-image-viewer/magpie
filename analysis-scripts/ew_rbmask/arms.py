# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research spike 2026-10-25 (sparrow, branch sparrow-ew-rbmask). Not imported by the runtime.

Reads the raw scores of run_arms.py (raw_<SET>.json, scored at this commit) and the owner's pair picks (read only), builds the
arms and writes the tables. Arms (all gated except 'ship'; the gate is the stored tdf >= log10 3, i.e. z_f >= 3):
  ship   the shipped RAW Edge Width, no gate (reference)
  A      gate only, shipped EW
  B      gate + variant x (core on R and B, fitted profile exponent p)
  C      gate + variant x5 (same core, p held at 0.5)
A gated frame has no EW reading (x_E, ew_s, ew_se None / NaN, ew_state 'none') and no lum_z2_log10 fill (eagle's spec); the arms
with suffix 'L' keep lum_z2_log10 on a gate failure. A frame whose variant finds no core (state none / lowsnr) has no reading.
Fusion arms rerun pairscore._fusion_terms on the edited merged inputs: merged27, nothing refitted. Variant 'Bz' / 'Cz': B / C with the
x_E re-standardised per set to the shipped scale (median and MAD of the frames that win at least one decided pair and lose none:
this reads the owner labels for the scaling only; MAD 0 falls back to a shift).
Tables (markdown, to <out>/arms.md and stdout): EW alone as an in-burst ranker (per arm, set, ISO band, paired differences),
Fusion Score with the arm's EW (Order Stability, per set and band), kill-rule cells, content risk.
usage: python arms.py --set H=picks.csv --set C=... --set P=... --raw DIR --out DIR"""

import argparse
import copy
import hashlib
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'pairval'))

import validate  # noqa: E402
from field import pairscore  # noqa: E402

LOG3 = math.log10(3.0)  # z_f >= 3
validate.COLS = validate.COLS + (
    ('ew_x', 'EW alone: x_E (shrunk, the Fusion input)'),
    ('ew_nls', 'EW alone: -log2 s (unshrunk)'),
)
EWCOLS = (('ew_x', 'x_E'), ('ew_nls', '-log2 s'))


def gate_ok(ft):
    """the signal gate of a frame's merged inputs: tdf >= log10 3 (a missing tdf fails)"""
    t = ft.get('tdf')
    return t is not None and not (isinstance(t, float) and math.isnan(t)) and t >= LOG3


def no_ew(ft, keep_lum):
    """in place: the frame has no EW reading (as the shipped 'none' state); lum_z2_log10 withheld unless keep_lum"""
    ft['x_E'], ft['ew_s'], ft['ew_se'], ft['ew_state'] = None, math.nan, math.nan, 'none'
    if not keep_lum:
        ft['lum_z2_log10'] = None


def build(raw, arm, keep_lum=False, xmap=None):
    """-> cache {ck: dict(iso, dtf, names, frames)} of arm `arm` ('ship', 'A', 'B', 'C'), the Fusion terms recomputed from the edited
    merged inputs. xmap(set, x): optional x_E transform of a reading (the per-set re-standardisation)"""
    cache = {}
    for ck, e in raw.items():
        sname = ck.split('|')[0]
        n = len(e['names'])
        out = copy.deepcopy(e['frames'])
        feats = copy.deepcopy(e['feats'])
        for k, ft in enumerate(feats):
            if ft is None:
                continue
            v = e['var'][k]
            if arm != 'ship':
                if not gate_ok(ft):
                    no_ew(ft, keep_lum)
                elif arm in ('B', 'C'):
                    r = None if v is None else v['x' if arm == 'B' else 'x5']
                    if r is None:
                        no_ew(ft, True)  # gate passed: lum_z2 stays
                    else:
                        ft['x_E'] = r['x_E'] if xmap is None else xmap(sname, r['x_E'])
                        ft['ew_s'], ft['ew_se'], ft['ew_state'] = r['s'], r['se'], r['state']
            s = ft.get('ew_s')
            out[k]['ew_x'] = ft.get('x_E')
            out[k]['ew_nls'] = -math.log2(s) if s is not None and math.isfinite(s) and s > 0 else None
        pairscore._fusion_terms(out, [True] * n, feats)
        cache[ck] = dict(iso=e['iso'], dtf=e.get('dtf'), names=e['names'], frames=out)
    return cache


def infocus_scale(raw, sets, armname):
    """per set (median, MAD) of x_E of the in-focus frames (win a decided pair, lose none) with a gated reading, for arm
    'A' (the shipped scale) or the arm's own -> {set: (med, mad)}"""
    res = {}
    for sname, groups in sets.items():
        xs = []
        for (key, crop), g in groups.items():
            ck = f'{sname}|{key}|{crop}'
            e = raw.get(ck)
            if not e:
                continue
            idx = {nm: i for i, nm in enumerate(e['names'])}
            win, lose = set(), set()
            for a, b, pick, _kind in g['rows'].values():
                if pick == 'T':
                    continue
                w, l = (a, b) if pick == 'L' else (b, a)
                win.add(w)
                lose.add(l)
            for nm in win - lose:
                i = idx[nm]
                ft = e['feats'][i]
                if ft is None or not gate_ok(ft):
                    continue
                if armname == 'A':
                    x = ft.get('x_E')
                else:
                    v = e['var'][i]
                    r = None if v is None else v['x' if armname == 'B' else 'x5']
                    x = None if r is None else r['x_E']
                if x is not None:
                    xs.append(x)
        xs = np.array(xs)
        res[sname] = (float(np.median(xs)), float(np.median(np.abs(xs - np.median(xs)))), len(xs)) if len(xs) else None
    return res


def make_xmap(raw, sets, armname):
    ref, own = infocus_scale(raw, sets, 'A'), infocus_scale(raw, sets, armname)
    note = {s: (ref[s], own[s]) for s in sets}

    def f(sname, x):
        if ref[sname] is None or own[sname] is None:
            return x
        mr, sr, _ = ref[sname]
        mo, so, _ = own[sname]
        return mr + (x - mo) * (sr / so if so > 0 else 1.0)

    return f, note


def ew_agree(recs, col):
    """per pair (all arms share the denominator): 1 / 0 verdict, 0.5 for a tie or a missing reading; plus the verdict mask"""
    v = np.full(len(recs), 0.5)
    dec = np.zeros(len(recs), bool)
    for i, r in enumerate(recs):
        sa, sb = r['s'][col]
        if sa is None or sb is None or sa == sb:
            continue
        v[i] = 1.0 if (sa > sb) == (r['pick'] > 0) else 0.0
        dec[i] = True
    return v, dec


def groups_of(recs):
    g = []
    for sname in sorted({r['set'] for r in recs}):
        g.append((sname, [i for i, r in enumerate(recs) if r['set'] == sname]))
        if sname == 'C':
            for kd in ('full', 'gap'):
                g.append((f'C-{kd}', [i for i, r in enumerate(recs) if r['set'] == 'C' and r['kind'] == kd]))
    g.append(('all', list(range(len(recs)))))
    return g


def cells(recs):
    """(group, band, index list) over the set / band grid"""
    out = []
    for gname, ix in groups_of(recs):
        for bn, lo, hi in (('all', 0, 10**9),) + validate.BANDS:
            jx = [i for i in ix if recs[i]['iso'] is not None and lo <= recs[i]['iso'] < hi]
            if jx:
                out.append((gname, bn, jx))
    return out


def pm(a, b=None):
    return validate.fmt_d(a) if b is None else f'{a} {b}'


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--set', action='append', required=True)
    ap.add_argument('--raw', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--draws', type=int, default=2000)
    ap.add_argument('--seed', type=int, default=1)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    sets, raw = {}, {}
    for s in a.set:
        name, path = s.split('=', 1)
        sets[name] = validate.read_picks(path, name)
        fp = os.path.join(a.raw, f'raw_{name}.json')
        r = json.load(open(fp))
        meta = json.load(open(os.path.join(a.raw, f'meta_{name}.json')))
        with open(path, 'rb') as f:
            same = hashlib.sha256(f.read()).hexdigest() == meta['sha256']
        sets[name] = {k: g for k, g in sets[name].items() if f'{name}|{k[0]}|{k[1]}' in r}
        raw.update(r)
        print(f'{name}: {len(sets[name])} bursts scored, picks file unchanged since scoring: {same}', flush=True)
    rng = np.random.default_rng(a.seed)
    md = []

    # arms
    arms = {}
    for lab, arm, keep in (
        ('ship', 'ship', False), ('A', 'A', False), ('B', 'B', False), ('C', 'C', False),
        ('AL', 'A', True), ('BL', 'B', True), ('CL', 'C', True),
    ):  # fmt: skip
        arms[lab] = build(raw, arm, keep)
    xb, nb = make_xmap(raw, sets, 'B')
    xc, nc = make_xmap(raw, sets, 'C')
    arms['Bz'] = build(raw, 'B', False, xb)
    arms['Cz'] = build(raw, 'C', False, xc)
    md += [
        '### Re-standardisation of x_E (arms Bz, Cz): per set (median, MAD, n) of in-focus frames, shipped (A) vs variant',
        '',
    ]
    for lab, note in (('B', nb), ('C', nc)):
        for s, (r, o) in note.items():
            md.append(
                f'- {lab} set {s}: shipped {r and [round(v, 3) for v in r]}, variant {o and [round(v, 3) for v in o]}'
            )
    md.append('')
    # consistency: the recomputed ship arm reproduces the stored shipped scores
    diff = 0
    tot = 0
    for ck, e in raw.items():
        for k, f in enumerate(e['frames']):
            s0, s1 = f.get('logit_crop'), arms['ship'][ck]['frames'][k].get('logit_crop')
            if s0 is None and s1 is None:
                continue
            tot += 1
            if s0 is None or s1 is None or abs(s0 - s1) > 1e-9:
                diff += 1
    md += [
        f'Check: arm ship recomputed from the stored merged inputs reproduces the stored logit_crop on {tot - diff} of {tot} frames.',
        '',
    ]
    recs = {lab: validate.pair_table(sets, c) for lab, c in arms.items()}
    base = recs['A']
    for lab in recs:  # same order and pid in every arm
        assert [r['pid'] for r in recs[lab]] == [r['pid'] for r in base]
    validate.assign_scenes(base)
    for lab in recs:
        for r, b in zip(recs[lab], base):
            r['scene'] = b['scene']
    md += [
        f'{len(base)} decided pairs (owner pair picks, human), sets '
        + ', '.join(f'{k} {sum(r["set"] == k for r in base)}' for k in sets),
        '',
    ]

    # 1(a)(i) EW alone
    md += [
        '## 1a(i) EW alone as an in-burst ranker',
        '',
        'Agreement over ALL decided pairs of the cell; a tie or a missing reading on either frame counts 0.5 (same denominator in every arm); '
        'verdict % = agreement on the pairs with a verdict only, cov = share of pairs with a verdict. diff = arm minus A, points, '
        'paired, burst-level bootstrap 95 % CI.',
        '',
    ]
    cl = cells(base)
    for col, cname in EWCOLS:
        md += [
            f'### ranking by {cname}',
            '',
            '| set | band | pairs | ship all | A all | B all | C all | A verdict (cov) | B verdict (cov) | C verdict (cov) | B-A [CI] | C-A [CI] |',
            '|---|---|---|---|---|---|---|---|---|---|---|---|',
        ]
        V = {lab: ew_agree(recs[lab], col) for lab in ('ship', 'A', 'B', 'C')}
        for gname, bn, jx in cl:
            jx = np.array(jx)
            bi = validate.unit_idx([base[i] for i in jx], 'burst')
            one = np.ones(len(jx))
            row = [gname, bn, str(len(jx))]
            for lab in ('ship', 'A', 'B', 'C'):
                row.append(validate.fmt(validate.boot(bi, V[lab][0][jx], one, a.draws, rng)))
            for lab in ('A', 'B', 'C'):
                d = V[lab][1][jx]
                if d.sum():
                    r = validate.boot(bi[d], V[lab][0][jx][d], np.ones(d.sum()), a.draws, rng)
                    row.append(
                        f'{100 * r[0]:.1f} [{100 * r[1]:.1f}, {100 * r[2]:.1f}] (n {r[3]}, cov {100 * d.mean():.0f}%)'
                    )
                else:
                    row.append('- (cov 0%)')
            for lab in ('B', 'C'):
                row.append(validate.fmt_d(validate.boot(bi, V[lab][0][jx] - V['A'][0][jx], one, a.draws, rng)))
            md.append('| ' + ' | '.join(row) + ' |')
        md.append('')

    # 1(a)(ii) Fusion Score with the arm's EW
    md += [
        '## 1a(ii) Fusion Score with the arm EW in place of x_E (merged27, nothing refitted)',
        '',
        'Baseline of each Order Stability table is the first label. Top-5 = both frames in the baseline top 5 of the burst by logit_crop.',
        '',
    ]
    for lab1, lab0 in (('A', 'ship'), ('B', 'ship'), ('C', 'ship'), ('B', 'A'), ('C', 'A'),
                       ('AL', 'ship'), ('BL', 'A'), ('CL', 'A'), ('BL', 'AL'), ('CL', 'AL'), ('Bz', 'A'), ('Cz', 'A')):  # fmt: skip
        sec = validate.compare(recs[lab1], recs[lab0], lab1, lab0, a.draws, rng)
        md += [f'### Fusion arm {lab1} against {lab0}', '', *sec, '']
    # kill-rule cells: paired diff of Fusion arms vs A in every set / band
    md += [
        '## Kill-rule cells: paired difference to A (points, burst CI), rows whose CI is entirely below 0 are flagged KILL',
        '',
        '| arm | ranking | set | band | pairs | diff [CI] | flag |',
        '|---|---|---|---|---|---|---|',
    ]
    flags = []
    for lab in ('B', 'C', 'Bz', 'Cz', 'BL', 'CL'):
        for name, col in (('p_blur3 (logit)', 'logit_crop'), ('S (ties 0.5)', 's_crop@t'), ('EW x_E alone', 'ew_x')):
            if col == 'ew_x':
                va, vb = ew_agree(recs[lab], col)[0], ew_agree(recs['A'], col)[0]
                okm = np.ones(len(base), bool)
            else:
                va, vb = validate.agree_vec(recs[lab], col), validate.agree_vec(recs['A'], col)
                okm = ~np.isnan(va) & ~np.isnan(vb)
            for gname, bn, jx in cl:
                jx = np.array([i for i in jx if okm[i]])
                if not len(jx):
                    continue
                bi = validate.unit_idx([base[i] for i in jx], 'burst')
                d = validate.boot(bi, va[jx] - vb[jx], np.ones(len(jx)), a.draws, rng)
                kill = d is not None and d[2] < 0
                if kill:
                    flags.append((lab, name, gname, bn))
                md.append(
                    f'| {lab} | {name} | {gname} | {bn} | {len(jx)} | {validate.fmt_d(d)} | {"KILL" if kill else ""} |'
                )
    md += ['', f'Kill cells (CI entirely below 0 vs A): {len(flags)}', *[f'- {f}' for f in flags], '']

    # content risk
    md += ['## Content risk: frames with a gated EW reading where variant x finds no core', '']
    for sname in sets:
        rows = []
        for ck, e in raw.items():
            if ck.split('|')[0] != sname:
                continue
            g = sets[sname][(ck.split('|')[1], ck.split('|')[2])]
            wl = {}
            for aa, bb, pick, _k in g['rows'].values():
                if pick == 'T':
                    continue
                w, l = (aa, bb) if pick == 'L' else (bb, aa)
                wl.setdefault(w, [0, 0])[0] += 1
                wl.setdefault(l, [0, 0])[1] += 1
            for k, nm in enumerate(e['names']):
                ft, v = e['feats'][k], e['var'][k]
                if ft is None or v is None or not gate_ok(ft):
                    continue
                if v['x'] is None:
                    rows.append((ck, nm, v['state_x'], ft.get('ew_state'), wl.get(nm, [0, 0])))
        nread = sum(
            1 for ck, e in raw.items() if ck.split('|')[0] == sname
            for k in range(len(e['names'])) if e['feats'][k] is not None and e['var'][k] is not None and gate_ok(e['feats'][k])
        )  # fmt: skip
        nw = sum(r[4][0] for r in rows)
        nl = sum(r[4][1] for r in rows)
        md.append(f'- set {sname}: {len(rows)} of {nread} gate-pass frames with an edge_ok crop read have no x core '
                  f'(states: {dict((s, sum(1 for r in rows if r[2] == s)) for s in {r[2] for r in rows})}); in the decided pairs these frames '
                  f'won {nw} and lost {nl} comparisons')  # fmt: skip
        with open(os.path.join(a.out, f'nocore_{sname}.json'), 'w') as f:
            json.dump(rows, f)
    md.append('')
    text = '\n'.join(md)
    with open(os.path.join(a.out, 'arms.md'), 'w', encoding='utf-8') as f:
        f.write(text)
    for lab in ('ship', 'A', 'B', 'C', 'Bz', 'Cz'):
        json.dump(arms[lab], open(os.path.join(a.out, f'arm_{lab}.json'), 'w'))
    print(text)


if __name__ == '__main__':
    main()
