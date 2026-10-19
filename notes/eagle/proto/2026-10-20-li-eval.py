#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Low-ISO INTERIM test (not the pre-registered test of 5au).
"""Pass 2 of notes/eagle/2026-10-20-lowiso-interim.md: held-out pair agreement of the pre-registered arms on V plus the pairs
made from the owner's frame grades (2026-10-20-li-pairs.py), with the 5ar / 5at harness unchanged.

Harness (2026-10-20-oj-eval.py on 2026-10-19-m14-eval.py): term set T8+td, 1/sqrt(pairs per burst) row weights, stage A and
stage B refit leaving one scene out on H, C, P, R; V1 / V2 scored with the all-rows fit. An arm replaces fa_p, fa_tile75 and
es_n50 below EXIF ISO `cut` (1600 as pre-registered), read against J5's mu / sd as merged14 reads the JPEG box.

Grade pairs (sets G, N, W): most graded bursts share frames with a fit-set burst (a fit scene). A graded burst is scored with
a fit that leaves out every fit scene whose frames fall in the graded burst's frame-number range (same shoot), so that no
frame of the burst, and no frame of the same physical burst, is in the fit; a graded burst with no such R scene is scored
with the all-rows fit (as V).

Arms: J (camera JPEG box, merged14), S (shipped RAW Box, 'shrink' at every ISO), A = E (Exposure Tone), B = E_jx2 (+ JPEG XL
d 2), C = E_pj50 (+ IJG q 50 on the camera grid). With --cut 3201 the same arms are applied up to ISO 3200 and refit (the
switch-point check, section 4 of the note; not pre-registered).

Labels: the owner's pair picks and frame grades (HUMAN); the stage-B target is the R pair-fit u (HUMAN-derived).
usage: li-eval.py --scores merged.json --pairs pairs.csv --rows graded_rows.json --picks-dir DIR --live DIR --frames-u F
       --rate-set F --out OUT.md [--cut 1600]"""

import argparse
import copy
import csv
import importlib.util
import json
import os
import re
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
os.environ.setdefault('MAGPIE_REPO', REPO)
os.environ.setdefault('M14_WEIGHT', 'sqrt')
sys.path.insert(0, REPO)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


EE = _load('eteval', os.path.join(HERE, '2026-10-20-et-eval.py'))
E, L = EE.E, EE.L
NAMES = EE.NAMES
ARMS = ('J', 'S', 'E', 'E_jx2', 'E_pj50')
LABEL = dict(
    J='J (JPEG box)', S='S (RAW Box)', E='A (Exposure Tone)', E_jx2='B (E + JPEG XL d2)', E_pj50='C (E + JPEG q50)'
)


def num(name):
    """R52_1234.CR3 -> 1234"""
    m = re.search(r'(\d{4})\.CR3$', name)
    return int(m.group(1)) if m else None


def family(s, sname=None):
    """the shoot of a path or of a burst-key folder: one camera numbering per shoot (file names repeat across shoots)"""
    for f in ('park30sep', 'cam0929-card1', 'park1', '2026-October-14-highiso', '2026-October-13-14', '2026-raws'):
        if f in s:
            return f
    if '2026-October-16-card' in s or '/card-1' in s:
        return 'card'
    if s.startswith(('100EOSR5', '101EOSR5')):  # a burst-key folder: set R names park1, sets C and P the 10-16 card
        return 'park1' if sname == 'R' else 'card'
    return 'other'


def arm_data(D, name):
    """a copy of D whose frames carry arm `name`'s readings in the JPEG slot (None where the arm has none)"""
    D2 = copy.copy(D)
    D2.cache = copy.deepcopy(D.cache)
    for e in D2.cache.values():
        for fr in e['frames']:
            if not fr:
                continue
            v = (fr.get('arms') or {}).get(name)
            fr['jpg'] = None if v is None else dict(fa_p=v[0], fa_tile75=v[1], es_n50=v[2])
    return D2


def add_graded(D, pairs_csv, rows_json):
    """the grade pairs as records (set G / N / W, unit = the physical burst) and, per graded cache key, the fit scenes to
    leave out (fit scenes of the same shoot whose frame numbers fall in the graded burst's range)"""
    rows = json.load(open(rows_json))
    span = {}  # (set, burst) -> (family, lo, hi) over every graded frame of the burst, local or not
    for src in [k for k in ('G', 'N', 'W') if k in rows]:
        for r in rows[src]:
            k = (src, r['burst'])
            n = num(r['path'])
            f, lo, hi = span.get(k, (family(r['path']), n, n))
            span[k] = (f, min(lo, n), max(hi, n))
    r_scene = {}  # fit-set cache key -> (shoot, frame numbers)
    for ck, e in D.cache.items():
        sname = ck.split('|')[0]
        if sname in E.FIT_SETS:
            key = ck.split('|')[1]
            r_scene[ck] = (family(key.split('/')[0], sname), {num(n) for n in e['names']})
    excl, burst_of = {}, {}
    for r in csv.DictReader(open(pairs_csv)):
        ck = f'{r["set"]}|graded/{r["item"]}+0|{r["crop"]}'
        e = D.cache.get(ck)
        if not e:
            continue
        burst = r['item'].split('-', 1)[1].rsplit('-w', 1)[0]
        bk = (r['set'], [b for (s, b) in span if s == r['set'] and b.replace('/', '_') == burst][0])
        burst_of[ck] = f'{bk[0]}|{bk[1]}'
        f, lo, hi = span[bk]
        excl[ck] = sorted(
            {D.scene_ck[rk] for rk, (rf, ns) in r_scene.items() if rf == f and any(lo <= x <= hi for x in ns if x)}
        )
        idx = {n: i for i, n in enumerate(e['names'])}
        D.recs.append(
            dict(
                set=r['set'],
                ck=ck,
                a=idx[r['a']],
                b=idx[r['b']],
                y=int(r['y']),
                iso=float(e['iso']),
                scene=burst_of[ck],
                kind='grade',
                gap=int(r['gap']),
            )
        )
    return excl, burst_of


def held_out_graded(arm, D, U, excl):
    """replace U of the graded keys that overlap fit scenes by the fit that leaves those scenes out"""
    fit_recs = [r for r in D.recs if r['set'] in E.FIT_SETS]
    fit_cks = [ck for ck in D.cache if ck.split('|')[0] in E.FIT_SETS]
    by = {}
    for ck, sc in excl.items():
        if sc:
            by.setdefault(tuple(sc), []).append(ck)
    for sc, cks in by.items():
        s = set(sc)
        w, b, _ = arm.fit([r for r in fit_recs if r['scene'] not in s], [c for c in fit_cks if D.scene_ck[c] not in s])
        U.update(arm.uhat_all(w, b, cks))
    return len(by)


def main():
    ap = argparse.ArgumentParser()
    for k in ('scores', 'pairs', 'rows', 'picks-dir', 'live', 'frames-u', 'rate-set', 'out'):
        ap.add_argument('--' + k, required=True)
    ap.add_argument('--cut', type=float, default=1600)
    a = ap.parse_args()
    a.prune, a.ugeo = None, None
    lines = []

    def say(*x):
        t = ' '.join(str(y) for y in x)
        print(t, flush=True)
        lines.append(t)

    D = E.Data(a)
    n_pick = len(D.recs)
    excl, burst_of = add_graded(D, a.pairs, a.rows)
    say(
        f'pick pairs {n_pick}; grade pairs {len(D.recs) - n_pick}; per set '
        + str({s: sum(r["set"] == s for r in D.recs) for s in E.EVAL_SETS + ('G', 'N', 'W')})
    )
    say('graded keys with fit scenes left out: ' + str(sum(bool(v) for v in excl.values())) + ' of ' + str(len(excl)))
    lo = E.src_rule(a.cut, 'jpg')
    shr = lambda iso: 'shrink'  # noqa: E731
    specs = {'S': (D, shr)}
    for n in ARMS:
        if n != 'S':
            specs[n] = (arm_data(D, n), lo)
    U = {}
    for k, (Dx, rule) in specs.items():
        t0 = time.perf_counter()
        arm = E.Arm(Dx, NAMES, rule)
        U[k], _S, _F, _W = arm.loso()
        nf = held_out_graded(arm, Dx, U[k], excl)
        say(f'arm {k}: fitted, {nf} extra fits for the graded bursts ({time.perf_counter() - t0:.0f} s)')
    vv = {k: E.verdicts(D.recs, u) for k, u in U.items()}
    units = np.array([burst_of.get(r['ck'], r['ck']) for r in D.recs])
    iso = np.array([r['iso'] for r in D.recs])
    st = np.array([r['set'] for r in D.recs])
    fit = np.isin(st, E.FIT_SETS)
    V = np.isin(st, ('V1', 'V2'))
    G, N, Wd = st == 'G', st == 'N', st == 'W'
    gap2 = np.array([r.get('gap', 0) >= 2 for r in D.recs])
    bands = (
        ('< 1600', (iso >= 0) & (iso < 1600)),
        ('1600-3200', (iso >= 1600) & (iso <= 3200)),
        ('> 3200', iso > 3200),
    )
    groups = []
    for bn, bm in bands:
        groups += [
            (f'fit sets (held out), {bn}', fit & bm),
            (f'V, {bn}', V & bm),
            (f'G (854 grades), {bn}', G & bm),
            (f'N (near-miss grades), {bn}', N & bm),
            (f'W (stack level words), {bn}', Wd & bm),
            (f'G + N + W, {bn}', (G | N | Wd) & bm),
            (f'pooled V + G + N + W, {bn}', (V | G | N | Wd) & bm),
        ]
    groups.append(('G + N + W, grade gap >= 2, all ISO', (G | N | Wd) & gap2))
    res = {}
    say(f'\n### Held-out agreement (cut {a.cut:g}); paired burst bootstrap, 2000 draws; (pairs/bursts)')
    say(
        '| rows | '
        + ' | '.join(LABEL[k] for k in ARMS)
        + ' | '
        + ' | '.join(f'{LABEL[k].split()[0]} - J' for k in ARMS if k != 'J')
        + ' |'
    )
    say('|' + '---|' * (1 + 2 * len(ARMS) - 1))
    for name, m in groups:
        if not m.any():
            continue
        cells, diffs = [], []
        for k in ARMS:
            cells.append(L.fmt(L.boot(units[m], vv[k][m])))
        for k in ARMS:
            if k == 'J':
                continue
            diffs.append(L.fmt(L.boot(units[m], vv[k][m], vv['J'][m]), True))
        res[name] = dict(
            arms={k: L.boot(units[m], vv[k][m]) for k in ARMS},
            minus_J={k: L.boot(units[m], vv[k][m], vv['J'][m]) for k in ARMS if k != 'J'},
        )
        say(f'| {name} | ' + ' | '.join(cells) + ' | ' + ' | '.join(diffs) + ' |')
    # per-pair verdicts for the record (no frame names of the owner's picks beyond what the picks copies hold)
    with open(a.out + '.verdicts.csv', 'w', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(['set', 'unit', 'iso', 'gap'] + list(ARMS))
        for i, r in enumerate(D.recs):
            if r['set'] in ('G', 'N', 'W', 'V1', 'V2') or (fit[i] and iso[i] <= 3200):
                w.writerow([r['set'], units[i], r['iso'], r.get('gap', '')] + [vv[k][i] for k in ARMS])
    json.dump(res, open(a.out + '.json', 'w'), indent=1)
    with open(a.out, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
