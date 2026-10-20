#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-22). The pre-registered analysis of the low-ISO pair set, run once.
"""The low-ISO RAW-path pair set lowiso-raw-2026-10-20 (tranches 1 + 2, Rank mode): census, the pre-registered primary and
secondary estimators, kill / replace rules 1-4, and a labelled exploratory add-on on Green Detail and Burst Octaves.

Registration: notes/eagle/2026-10-20-lowiso-pairset.md section 4 (arms J, S, A = E, B = E_jx2, C = E_pj50; primary = the
Horvitz-Thompson ratio over the first answer of each LISTED field pair, cannot-tell dropped, inclusion probabilities from the
selection table; burst bootstrap 2000 draws; rules 1-4; replace needs the Bonferroni 98.3 % lower bound above -3) and its
Amendment 1 (notes/eagle/2026-10-21-pair-ranking-design.md section 6: full-order secondary, analysis-scripts/pairval/fullorder.py).

Harness: the 5ar / 5at harness unchanged (2026-10-20-et-eval.py on 2026-10-19-m14-eval.py: term set T8+td, 1/sqrt(pairs per
burst) row weights, stage A pairwise ridge logistic and stage B least squares; LOSO on H, C, P, R for rules 1-2; the all-rows fit
scores the new set). The fit-set cache is the 5ax / 5az cache (J, S, E box inputs); the B and C arm readings of the fit-set frames
below ISO 1600 were rescored with 2026-10-20-li-score.py (build_lowiso_set.score_job) and merged by burst key and frame name.
The set's own frames come from the builder's score caches (t1, t2) with every arm per frame. Read rules of picks.csv:
field/pairs.py in_force (undo, skip / unskip, rerate; marks, motion, review rows are no judgements), rows of the item's burst key,
crop and part only.

Labels: the owner's picks (HUMAN). Arm orders, Green Detail, Burst Octaves, the frozen J gap: machine output (no label). The R
pair-fit u used by stage B is HUMAN-derived (fit-set picks).

usage: lr-eval.py --work DIR (holds in/, fitarms/, gdbo/, pp/ as prepared in the note's rerun section) --out OUT.md"""

import argparse
import copy
import csv
import importlib.util
import json
import math
import os
import sys
import zlib

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
os.environ.setdefault('MAGPIE_REPO', REPO)
os.environ.setdefault('M14_WEIGHT', 'sqrt')
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))
PROTO = os.path.join(REPO, 'notes', 'eagle', 'proto')


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


EE = _load('eteval', os.path.join(PROTO, '2026-10-20-et-eval.py'))
E, L = EE.E, EE.L
NAMES = EE.NAMES
import fullorder as FO  # noqa: E402

from field import pairs  # noqa: E402

ARMS = ('J', 'S', 'E', 'E_jx2', 'E_pj50')
CAND = ('E', 'E_jx2', 'E_pj50')
LAB = dict(J='J (JPEG box)', S='S (RAW Box)', E='A = E', E_jx2='B = E_jx2', E_pj50='C = E_pj50')
DRAWS = 2000
CUT = 1600


# --------------------------------------------------------------------------------------------------------------- harness
def merge_arms(cache, lo):
    """the B / C (and J, S, E for the check) readings of the rescored low-ISO fit-set frames, into the fit-set cache frames as
    fr['arms'], matched by burst key and frame name; -> (frames matched, J readings equal to the cache's jpg)"""
    n = same = 0
    for ck, e in lo.items():
        tgt = cache.get(ck)
        if not tgt:
            continue
        pos = {nm: k for k, nm in enumerate(tgt['names'])}
        for nm, fr in zip(e['names'], e['frames']):
            if nm not in pos or not fr or not tgt['frames'][pos[nm]]:
                continue
            f0 = tgt['frames'][pos[nm]]
            f0['arms'] = fr.get('arms')
            n += 1
            j = (fr.get('arms') or {}).get('J')
            if j and f0.get('jpg') and [j[0], j[2]] == [f0['jpg'].get('fa_p'), f0['jpg'].get('es_n50')]:
                same += 1
    return n, same


def arm_data(D, name):
    """a copy of Data D whose frames carry arm `name` in the JPEG slot: J the cache's jpg, E the cache's etone (as 5ar), B and C
    the rescored arms (None where the arm has none, then the frame drops out of that arm's low-ISO bursts)"""
    D2 = copy.copy(D)
    D2.cache = copy.deepcopy(D.cache)
    for e in D2.cache.values():
        for fr in e['frames']:
            if not fr:
                continue
            if name == 'J':
                continue
            if name == 'E':
                fr['jpg'] = fr.get('etone')
                continue
            v = (fr.get('arms') or {}).get(name)
            fr['jpg'] = None if v is None else dict(fa_p=v[0], fa_tile75=v[1], es_n50=v[2])
    return D2


def harness(work, say):
    """per arm: held-out verdicts on the fit-set pick pairs (LOSO, rules 1-2) and the all-rows fit (w, b) -> (D, vv, fits)"""
    pp = os.path.join(work, 'pp')
    a = argparse.Namespace(
        scores=os.path.join(pp, 'scores.json'),
        prune=None,
        picks_dir=os.path.join(pp, 'picks'),
        live=os.path.join(pp, 'live'),
        frames_u=os.path.join(pp, 'frames_u.csv'),
        rate_set=os.path.join(pp, 'rate-2026-10.json'),
        ugeo=None,
    )
    D = E.Data(a)
    lo = json.load(open(os.path.join(work, 'fitarms', 'scores_lo.json')))
    n, same = merge_arms(D.cache, lo)
    say(
        f'- fit-set harness: {len(D.recs)} decided pick pairs (H, C, P, R, V1, V2), {len(D.cache)} bursts; rescored low-ISO frames merged {n}, J reading identical to the cache on {same}'
    )
    rule = E.src_rule(CUT, 'jpg')
    specs = {'S': (D, lambda iso: 'shrink')}
    for k in ARMS:
        if k != 'S':
            specs[k] = (arm_data(D, k), rule)
    vv, fits = {}, {}
    for k, (Dx, r) in specs.items():
        U, _S, FIT, _W = E.Arm(Dx, NAMES, r).loso()
        vv[k] = E.verdicts(D.recs, U)
        fits[k] = (FIT[0], FIT[1], r)
    return D, vv, fits


# --------------------------------------------------------------------------------------------------------------- the set
def pair_key(paths):
    real = os.path.realpath(paths[0])
    return f'{os.path.basename(os.path.dirname(real))}/{os.path.basename(real)}+{len(paths)}'


def load_set(work):
    inn = os.path.join(work, 'in')
    items = json.load(open(os.path.join(inn, 'lowiso-raw-2026-10-20-t2r.json')))['bursts']
    sel = {}
    for r in csv.DictReader(open(os.path.join(inn, 'lowiso-raw-2026-10-20-t2.selection.csv'), newline='')):
        sel.setdefault(r['item'], {})[frozenset((r['a'], r['b']))] = r
    caches = [json.load(open(os.path.join(inn, f))) for f in ('t1_scores.json', 't2_scores.json')]
    by_paths = {}
    for c in caches:
        for e in c.values():
            by_paths[tuple(os.path.realpath(p) for p in e['paths'])] = e
    rows = list(csv.DictReader(open(os.path.join(inn, 'picks.csv'), newline='', encoding='utf-8')))
    gdbo = {}
    for f in ('gdbo_0.json', 'gdbo_1.json'):
        p = os.path.join(work, 'gdbo', f)
        if os.path.isfile(p):
            gdbo.update(json.load(open(p)))
    out = []
    for it in items:
        paths = [f['path'] for f in it['frames']]
        names = [os.path.basename(p) for p in paths]
        key = pair_key(paths)
        e = by_paths[tuple(os.path.realpath(p) for p in paths)]
        rk = [r for r in rows if r['burst'] == key]
        out.append(
            dict(it=it, names=names, key=key, cache=e, rows=rk, sel=sel.get(it['id'], {}), gdbo=gdbo.get(it['id']))
        )
    return out, rows


def item_state(x):
    """the census and the answers of one item from its picks rows (field/pairs.py read rules)"""
    it, names, rows = x['it'], x['names'], x['rows']
    good = [r for r in rows if r.get('crop', '') in ('', it['crop']) and r.get('part', '') in ('', it['part'])]
    wrong = [r for r in rows if r['pick'] in ('L', 'R', 'T') and r not in good]
    gone, motion = {}, {}
    for r in good:
        if r['pick'] in (pairs.SKIP, pairs.UNSKIP) and r['a'] in names:
            gone[r['a']] = r['pick'] == pairs.SKIP
        if r['pick'] == pairs.MOTION and r['a'] in names:
            motion[r['a']] = r.get('note') == 'motion'
    live = [r for r in pairs.in_force(good) if r['pick'] in ('L', 'R', 'T') and r['a'] in names and r['b'] in names]
    n_ans_rows = sum(r['pick'] in ('L', 'R', 'T') for r in good)
    listed = [frozenset(p) for p in it['ask']]
    first = {}
    for r in live:
        k = frozenset((r['a'], r['b']))
        if k in listed and k not in first:
            first[k] = r
    skipped = {n for n, v in gone.items() if v}
    # the Rank stop, recomputed as Burst.rank_done (usable = not skipped; the set's frames are the registered ones)
    idx = {n: k for k, n in enumerate(names)}
    use = [k for k in range(len(names)) if names[k] not in skipped]
    comps = [
        (idx[r['a']], idx[r['b']], {'L': 1.0, 'R': 0.0, 'T': 0.5}[r['pick']])
        for r in live
        if r['a'] not in skipped and r['b'] not in skipped
    ]
    pn = {}
    for i, j, _o in comps:
        pn[(min(i, j), max(i, j))] = pn.get((min(i, j), max(i, j)), 0) + 1
    t, cov = pairs.fit_bt_vec(len(names), comps, nu=pairs.RANK_NU)
    P = pairs.p_order(t, cov)
    stop = True
    if len(use) >= 2:
        listed_left = any(
            not pn.get((min(idx[a], idx[b]), max(idx[a], idx[b])), 0)
            for a, b in (tuple(p) for p in it['ask'])
            if a not in skipped and b not in skipped
        )
        perm = np.random.default_rng(zlib.crc32((x['key'] + ':rank').encode())).permutation(len(names))
        ids = [int(k) for k in perm if names[int(k)] not in skipped]
        inn = {k for i, j, _o in comps for k in (i, j)}
        cover_todo = [
            (i, j)
            for i, j in zip(ids[:-1], ids[1:])
            if not pn.get((min(i, j), max(i, j)), 0)
            and not (i in inn and j in inn and max(P[i, j], P[j, i]) >= pairs.P_IMPLY)
        ]
        n = len(use)
        cap = max(n, int(math.ceil(n * math.log2(max(n, 2)))))
        n_rank = sum(1 for r in live if r.get('note') in (pairs.RANK_COVER, pairs.RANK_EIG))
        o = sorted(use, key=lambda k: (-t[k], k))
        settled = all(
            P[o[k], o[k + 1]] >= pairs.P_RESOLVED or pn.get((min(o[k], o[k + 1]), max(o[k], o[k + 1])), 0)
            for k in range(len(o) - 1)
        )
        if listed_left or cover_todo:
            stop = False
        elif n_rank >= cap or settled:
            stop = True
        else:
            Eg = pairs.eig_pairs(t, cov)
            c = [
                Eg[i, j]
                for a_, i in enumerate(use)
                for j in use[a_ + 1 :]
                if not pn.get((i, j), 0) and max(P[i, j], P[j, i]) < pairs.P_IMPLY
            ]
            stop = not c or max(c) < pairs.EIG_MIN
    rev = [r for r in good if r['pick'] == pairs.REVIEW]
    return dict(
        live=live,
        first=first,
        listed=listed,
        skipped=skipped,
        motion={n for n, v in motion.items() if v},
        preview_skips=sum(1 for r in good if r['pick'] == pairs.SKIP and r.get('note') == pairs.PREVIEW),
        undo=sum(1 for r in good if r['pick'] == 'undo'),
        n_ans_rows=n_ans_rows,
        wrong_crop=len(wrong),
        unratable=any(r['pick'] == 'unratable' for r in rows),
        stopped=stop,
        reviewed=bool(rev),
        comps=comps,
        P=P,
    )


def item_arm_u(x, fits):
    """per arm: u_hat per frame of the item (None where the arm has no score), the all-rows fit of the harness. Frames where any
    arm lacks a box reading are left out for every arm (as the builder's common frames)"""
    frames = x['cache']['frames']
    common = [bool(fr) and all((fr.get('arms') or {}).get(a) is not None for a in ARMS) for fr in frames]
    out = {}
    for k in ARMS:
        w, b, rule = fits[k]
        src = rule(float(x['it']['iso']))
        fr2 = []
        for fr, ok in zip(frames, common):
            f = copy.copy(fr)
            if not ok:
                f['raw'] = None
            elif src == 'jpg':
                v = fr['arms'][k]
                f['jpg'] = dict(fa_p=v[0], fa_tile75=v[1], es_n50=v[2])
            fr2.append(f)
        B = L.Burst(fr2, NAMES, 'jpg' if src == 'jpg' else 'raw', E.extra_of)
        u = [None] * len(frames)
        if B.n:
            uh, _C = B.uhat(w, b)
            for j, kk in enumerate(B.idx):
                u[kk] = float(uh[j])
        out[k] = u
    return out


# --------------------------------------------------------------------------------------------------------------- estimators
def ratio_boot(per, draws=DRAWS, seed=7, levels=((95.0, 2.5, 97.5), (98.3, 0.85, 99.15))):
    """per: array (items, 2) of (num, den); the pooled ratio and percentile CIs of an item bootstrap"""
    per = np.asarray(per, float).reshape(-1, 2)
    if not len(per) or per[:, 1].sum() <= 0:
        return None
    rng = np.random.default_rng(seed)
    ix = rng.integers(0, len(per), size=(draws, len(per)))
    s = per[ix].sum(1)
    ok = s[:, 1] > 0
    r = s[ok, 0] / s[ok, 1]
    return dict(
        d=float(per[:, 0].sum() / per[:, 1].sum()),
        ci={lv: (float(np.percentile(r, lo)), float(np.percentile(r, hi))) for lv, lo, hi in levels},
        items=int((per[:, 1] > 0).sum()),
    )


def fmt_r(r, scale=100, sign=True):
    if r is None:
        return '-'
    f = (lambda v: f'{scale * v:+.1f}') if sign else (lambda v: f'{scale * v:.1f}')
    c95 = r['ci'][95.0]
    s = f'{f(r["d"])} [{f(c95[0])}, {f(c95[1])}]'
    if 98.3 in r['ci']:
        c = r['ci'][98.3]
        s += f' (98.3 %: [{f(c[0])}, {f(c[1])}])'
    return s


def verdict(u, a, b, pick):
    """1 when the arm orders (a, b) as the owner's strict pick (L: a sharper), 0 when the other way, None when it cannot"""
    ua, ub = u[a], u[b]
    if ua is None or ub is None or ua == ub:
        return None
    return float((ua < ub) == (pick == 'L'))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--work', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    lines = []

    def say(*x):
        t = ' '.join(str(y) for y in x)
        print(t, flush=True)
        lines.append(t)

    X, allrows = load_set(a.work)
    for x in X:
        x['st'] = item_state(x)
    keys = {x['key'] for x in X}
    say('## Census (owner picks, HUMAN)')
    orphan = [r for r in allrows if r['burst'] not in keys]
    say(
        f'- picks rows {len(allrows)}; rows of no set item {len(orphan)}; rows with another crop / part {sum(x["st"]["wrong_crop"] for x in X)}'
    )
    census(X, say)

    D, vv, fits = harness(a.work, say)
    rules12(D, vv, say)
    for x in X:
        x['u'] = item_arm_u(x, fits)
    primary(X, say)
    secondary(X, say)
    exploratory(X, say)
    with open(a.out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')


def band_of(iso):
    return '<1600' if iso < 1600 else ('1600-5000' if iso < 6400 else '>=6400')


def census(X, say):
    say(
        '\n| unit | items | frames | answer rows | undo rows | answers in force | strict L/R | ties T | tie % | motion-marked frames | skipped frames | preview skips | unratable | listed pairs | listed with a first answer | first answer strict | first answer tie | listed lost to a skip | Rank stop fired (recomputed) | review row |'
    )
    say('|' + '---|' * 20)
    groups = [
        ('all', X),
        ('field items', [x for x in X if x['it']['kind'] == 'lowiso-field']),
        ('sweep item', [x for x in X if x['it']['kind'] != 'lowiso-field']),
        ('tranche 1', [x for x in X if x['it'].get('tranche', 1) == 1]),
        ('tranche 2', [x for x in X if x['it'].get('tranche', 1) == 2]),
    ]
    for bn in ('<1600', '1600-5000', '>=6400'):
        groups.append((f'ISO {bn} (item median EXIF)', [x for x in X if band_of(float(x['it']['iso'])) == bn]))
    for g, xs in groups:
        st = [x['st'] for x in xs]
        live = [r for s in st for r in s['live']]
        nT = sum(r['pick'] == 'T' for r in live)
        nl = sum(len(s['listed']) for s in st)
        fa = [r for s in st for r in s['first'].values()]
        lost = sum(1 for x in xs for k in x['st']['listed'] if k not in x['st']['first'] and (k & x['st']['skipped']))
        say(
            f'| {g} | {len(xs)} | {sum(len(x["names"]) for x in xs)} | {sum(s["n_ans_rows"] for s in st)} | {sum(s["undo"] for s in st)} | {len(live)} | {len(live) - nT} | {nT} | {100 * nT / max(len(live), 1):.1f} | {sum(len(s["motion"]) for s in st)} | {sum(len(s["skipped"]) for s in st)} | {sum(s["preview_skips"] for s in st)} | {sum(s["unratable"] for s in st)} | {nl} | {len(fa)} | {sum(r["pick"] != "T" for r in fa)} | {sum(r["pick"] == "T" for r in fa)} | {lost} | {sum(s["stopped"] for s in st)} | {sum(s["reviewed"] for s in st)} |'
        )
    # per role
    roles = {}
    for x in X:
        for r in x['st']['live']:
            k = r.get('note') or '?'
            c = roles.setdefault(k, [0, 0])
            c[0] += 1
            c[1] += r['pick'] == 'T'
    say(
        '\n- answers in force by role: '
        + '; '.join(f'{k} {v[0]} ({100 * v[1] / max(v[0], 1):.1f} % ties)' for k, v in sorted(roles.items()))
    )
    fx = [x for x in X if x['it']['kind'] == 'lowiso-field']
    n_strict_items = sum(1 for x in fx if any(r['pick'] != 'T' for r in x['st']['first'].values()))
    say(
        f'- field items with at least one strict first answer to a listed pair (enter the primary): {n_strict_items} of {len(fx)}'
    )
    say(
        f'- field items whose Rank stop fired (recomputed as Burst.rank_done): {sum(x["st"]["stopped"] for x in fx)}; with a review row: {sum(x["st"]["reviewed"] for x in fx)}; both: {sum(x["st"]["stopped"] and x["st"]["reviewed"] for x in fx)}'
    )
    # per-item tie share distribution
    tr = [sum(r['pick'] == 'T' for r in x['st']['live']) / len(x['st']['live']) for x in fx if x['st']['live']]
    q = np.percentile(tr, [10, 25, 50, 75, 90])
    say(
        f'- per-item tie share (field items with answers, n {len(tr)}): p10 {q[0]:.2f}, p25 {q[1]:.2f}, median {q[2]:.2f}, p75 {q[3]:.2f}, p90 {q[4]:.2f}; items with every answer a tie: {sum(v == 1 for v in tr)}'
    )
    # tie share by stratum of the listed pairs
    for strat in ('random', 'disc'):
        f = [r for x in fx for k, r in x['st']['first'].items() if x['sel'].get(k, {}).get('stratum') == strat]
        say(
            f'- listed {strat} stratum: first answers {len(f)}, ties {sum(r["pick"] == "T" for r in f)} ({100 * sum(r["pick"] == "T" for r in f) / max(len(f), 1):.1f} %)'
        )
    # per-frame EXIF ISO check
    isos = [fr['exif']['iso'] for x in X for fr in x['cache']['frames'] if fr and fr.get('exif')]
    say(
        f'- per-frame EXIF ISO: min {min(isos)}, max {max(isos)}, frames >= 1600: {sum(i >= 1600 for i in isos)} of {len(isos)}'
    )


def rules12(D, vv, say):
    units = np.array([r['ck'] for r in D.recs])
    lo_fit = np.array([0 <= r['iso'] < CUT and r['set'] in E.FIT_SETS for r in D.recs])
    lo_v = np.array([0 <= r['iso'] < CUT and r['set'] in ('V1', 'V2') for r in D.recs])
    say(
        f'\n## Fit sets below ISO 1600, held out (LOSO), rules 1 and 2 (reproduction of 5ar / 5at); {int(lo_fit.sum())} decided pairs, {len(set(units[lo_fit]))} bursts'
    )
    say('| arm | agreement | minus J (rule 1) | minus S (rule 2) | V < 1600 minus J (old rule 3, for reference) |')
    say('|---|---|---|---|---|')
    for k in ARMS:
        ag = L.boot(units[lo_fit], vv[k][lo_fit])
        dj = L.boot(units[lo_fit], vv[k][lo_fit], vv['J'][lo_fit]) if k != 'J' else None
        ds = L.boot(units[lo_fit], vv[k][lo_fit], vv['S'][lo_fit]) if k != 'S' else None
        dv = L.boot(units[lo_v], vv[k][lo_v], vv['J'][lo_v]) if k != 'J' else None
        say(f'| {LAB[k]} | {L.fmt(ag)} | {L.fmt(dj, True)} | {L.fmt(ds, True)} | {L.fmt(dv, True)} |')
        if k in CAND:
            r1 = 'FAIL' if dj and (dj[2] < 0 or dj[0] < -0.015) else 'pass'
            r2 = 'FAIL' if ds and ds[0] < 0.015 else 'pass'
            RULES.setdefault(k, {}).update(r1=(r1, dj), r2=(r2, ds))


RULES = {}


def primary(X, say):
    fx = [x for x in X if x['it']['kind'] == 'lowiso-field']
    say('\n## Primary (pre-registered): HT ratio over the first answer of each listed field pair, cannot-tell dropped')
    say(
        'Owner picks HUMAN. Arms refit on H, C, P, R (all rows), this set scored with that fit; paired on the pairs both arms order; item (burst) bootstrap 2000 draws.'
    )
    say(
        '| arm | agreement (HT) | X - J (HT), 95 % and 98.3 % CI | X - S (HT) | strict listed pairs used | items | X-discordant among them |'
    )
    say('|---|---|---|---|---|---|---|')
    res = {}
    for k in ARMS:
        per_d, per_a, per_s = [], [], []
        npairs = ndisc = 0
        for x in fx:
            nd = dd = na = da = ns = ds_ = 0.0
            for kk, r in x['st']['first'].items():
                if r['pick'] == 'T':
                    continue
                s = x['sel'].get(kk)
                if s is None:
                    continue
                w = 1.0 / max(float(s['pi']), 1e-3)
                i, j = x['names'].index(r['a']), x['names'].index(r['b'])
                vx, vj, vs = (verdict(x['u'][m], i, j, r['pick']) for m in (k, 'J', 'S'))
                if vx is not None:
                    na += w * vx
                    da += w
                if vx is not None and vj is not None:
                    nd += w * (vx - vj)
                    dd += w
                    npairs += 1
                    ndisc += vx != vj
                if vx is not None and vs is not None:
                    ns += w * (vx - vs)
                    ds_ += w
            per_a.append((na, da))
            per_d.append((nd, dd))
            per_s.append((ns, ds_))
        ra, rd, rs = ratio_boot(per_a), ratio_boot(per_d), ratio_boot(per_s)
        res[k] = rd
        say(
            f'| {LAB[k]} | {fmt_r(ra, sign=False).split(" (98")[0]} | {fmt_r(rd) if k != "J" else "-"} | {fmt_r(rs).split(" (98")[0] if k != "S" else "-"} | {npairs} | {rd["items"] if rd else 0} | {ndisc if k != "J" else "-"} |'
        )
    for k in CAND:
        rd = res[k]
        RULES.setdefault(k, {})['r3'] = ('FAIL' if rd['d'] < -0.03 else 'pass', rd)
        RULES[k]['lb983'] = rd['ci'][98.3][0]
    say('\n## Rules (rule 4 cited from 5ar / 5at, the fit sets are unchanged)')
    R4 = dict(E='+0.004 pass (5ar)', E_jx2='pass (5at)', E_pj50='pass (5at)')
    for k in CAND:
        r = RULES[k]
        rep = r['r1'][0] == 'pass' and r['r2'][0] == 'pass' and r['r3'][0] == 'pass' and r['lb983'] > -0.03
        say(
            f'- {LAB[k]}: rule 1 {r["r1"][0]} ({L.fmt(r["r1"][1], True)}); rule 2 {r["r2"][0]} ({L.fmt(r["r2"][1], True)}); rule 3 {r["r3"][0]} (point {100 * r["r3"][1]["d"]:+.1f}); rule 4 {R4[k]}; 98.3 % lower bound {100 * r["lb983"]:+.1f} -> replace: {"YES" if rep else "no"}'
        )
    PRIMARY.update(res)


PRIMARY = {}


def secondary(X, say):
    fx = [x for x in X if x['it']['kind'] == 'lowiso-field']
    sw = [x for x in X if x['it']['kind'] != 'lowiso-field']
    say('\n## Secondary estimators (pre-registered)')
    say('| estimator | ' + ' | '.join(f'{LAB[k]} - J' for k in CAND + ('S',)) + ' | pairs (J vs A) |')
    say('|---|---|---|---|---|---|')

    def unweighted(xs, filt):
        row, n0 = [], 0
        for k in CAND + ('S',):
            per = []
            n = 0
            for x in xs:
                nd = dd = 0.0
                for kk, r in x['st']['first'].items():
                    if r['pick'] == 'T' or not filt(x, kk):
                        continue
                    i, j = x['names'].index(r['a']), x['names'].index(r['b'])
                    vx, vj = verdict(x['u'][k], i, j, r['pick']), verdict(x['u']['J'], i, j, r['pick'])
                    if vx is None or vj is None:
                        continue
                    nd += vx - vj
                    dd += 1
                    n += 1
                per.append((nd, dd))
            if k == 'E':
                n0 = n
            row.append(fmt_r(ratio_boot(per)).split(' (98')[0])
        return row, n0

    for name, xs, f in (
        ('unweighted, asked field pairs', fx, lambda x, kk: True),
        ('random stratum alone', fx, lambda x, kk: x['sel'].get(kk, {}).get('stratum') == 'random'),
        (
            'discordant stratum alone (not registered, for reading)',
            fx,
            lambda x, kk: x['sel'].get(kk, {}).get('stratum') == 'disc',
        ),
        ('sweep item alone (listed pairs)', sw, lambda x, kk: True),
        ('tranche 2 field items only, HT (not registered)', [x for x in fx if x['it'].get('tranche', 1) == 2], None),
    ):
        if f is None:
            row = []
            for k in CAND + ('S',):
                per = []
                for x in xs:
                    nd = dd = 0.0
                    for kk, r in x['st']['first'].items():
                        if r['pick'] == 'T' or kk not in x['sel']:
                            continue
                        w = 1.0 / max(float(x['sel'][kk]['pi']), 1e-3)
                        i, j = x['names'].index(r['a']), x['names'].index(r['b'])
                        vx, vj = verdict(x['u'][k], i, j, r['pick']), verdict(x['u']['J'], i, j, r['pick'])
                        if vx is None or vj is None:
                            continue
                        nd += w * (vx - vj)
                        dd += w
                    per.append((nd, dd))
                row.append(fmt_r(ratio_boot(per)).split(' (98')[0])
            n = '-'
        else:
            row, n = unweighted(xs, f)
        say(f'| {name} | ' + ' | '.join(row) + f' | {n} |')
    # full order (A2) with fullorder.py
    say(
        '\n### Full-order difference (Amendment 1, A2; fullorder.py): items whose Rank stop fired, Davidson fit on every answer in force'
    )
    for lab, xs in (
        ('all field items', fx),
        ('without tranche-1 items', [x for x in fx if x['it'].get('tranche', 1) == 2]),
    ):
        for k in CAND + ('S',):
            items = []
            for x in xs:
                prs = []
                u = x['u']
                for kk, s in x['sel'].items():
                    a_, b_ = s['a'], s['b']
                    if a_ in x['st']['skipped'] or b_ in x['st']['skipped']:
                        continue
                    i, j = x['names'].index(a_), x['names'].index(b_)

                    def sg(uu):
                        return 0 if uu[i] is None or uu[j] is None or uu[i] == uu[j] else (1 if uu[i] < uu[j] else -1)

                    prs.append([i, j, sg(u[k]), sg(u['J'])])
                items.append(
                    dict(
                        id=x['it']['id'],
                        n=len(x['names']),
                        stopped=x['st']['stopped'],
                        comps=[list(c) for c in x['st']['comps']],
                        pairs=prs,
                    )
                )
            r = FO.fullorder(items, DRAWS, 0)
            say(f'- {lab}, {LAB[k]} - J: ' + FO.fmt(r))
            if k in CAND and lab == 'all field items' and r['d'] is not None:
                if r['d'] < -3 and PRIMARY[k]['d'] >= -0.03:
                    say(f'  A3 FLAG: full-order point below -3 while the primary passes for {LAB[k]}')
    say(
        '- AF-box-region secondary (et-afbox style): NOT RUN in this pass (needs a rescoring of every arm on the camera AF box region); see the note, deviations.'
    )


# --------------------------------------------------------------------------------------------------------------- exploratory
def exploratory(X, say):
    """POST-HOC, EXPLORATORY: owner ties and model gaps; Green Detail (gd_z) and Burst Octaves (bl_rel) against strict answers"""
    fx = [x for x in X if x['it']['kind'] == 'lowiso-field' and x['gdbo']]
    say('\n## EXPLORATORY (post hoc; does not change the registered verdict)')
    say(
        'Owner picks HUMAN; J gap = |dC_J| of the selection table (shipped merged14 J, frozen, label free); GD / BO on the item crop as the Pair Rating page; item bootstrap.'
    )
    recs = []
    for x in fx:
        g = x['gdbo']
        gd = dict(zip(g['names'], g['gd_z']))
        bl = dict(zip(g['names'], g['bl_rel']))
        n_live = len(x['st']['live'])
        tie_share = sum(r['pick'] == 'T' for r in x['st']['live']) / max(n_live, 1)
        for r in x['st']['live']:
            kk = frozenset((r['a'], r['b']))
            s = x['sel'].get(kk)
            if s is None:
                continue
            i, j = x['names'].index(r['a']), x['names'].index(r['b'])
            sgn = 1 if r['a'] == s['a'] else -1  # dC in the selection table is a minus b of its own order
            dCJ = sgn * float(s['dC_J'])
            ga, gb, ba, bb = gd.get(r['a']), gd.get(r['b']), bl.get(r['a']), bl.get(r['b'])
            recs.append(
                dict(
                    item=x['it']['id'],
                    pick=r['pick'],
                    role=r.get('note') or '',
                    gapJ=abs(dCJ),
                    sJf=0 if dCJ == 0 else (1 if dCJ > 0 else -1),  # frozen J: +1 a sharper
                    sJ=0
                    if x['u']['J'][i] is None or x['u']['J'][j] is None
                    else int(np.sign(x['u']['J'][j] - x['u']['J'][i])),
                    sGD=0 if ga is None or gb is None else int(np.sign(ga - gb)),
                    sBO=0 if ba is None or bb is None else int(np.sign(ba - bb)),
                    gGD=None if ga is None or gb is None else abs(ga - gb),
                    gBO=None if ba is None or bb is None else abs(ba - bb),
                    tie_share=tie_share,
                    listed=kk in x['st']['listed'],
                )
            )
    items = sorted({r['item'] for r in recs})
    iid = {k: n for n, k in enumerate(items)}
    say(
        f'- answered pairs with a selection row and GD / BO: {len(recs)} in {len(items)} field items; ties {sum(r["pick"] == "T" for r in recs)}'
    )
    nGD = sum(r['sGD'] != 0 for r in recs)
    nBO = sum(r['sBO'] != 0 for r in recs)
    say(
        f'- pairs GD orders {nGD}, BO orders {nBO} (BO is burst-relative: undefined when fewer than 2 frames have its features)'
    )

    def boot_mean(vals, units, draws=DRAWS, seed=3):
        vals, units = np.asarray(vals, float), np.asarray(units)
        if not len(vals):
            return None
        u = sorted(set(units.tolist()))
        per = np.array([(vals[units == k].sum(), (units == k).sum()) for k in u], float)
        return ratio_boot(per, draws, seed, levels=((95.0, 2.5, 97.5),))

    def fm(r):
        if r is None:
            return '-'
        c = r['ci'][95.0]
        return f'{100 * r["d"]:.1f} [{100 * c[0]:.1f}, {100 * c[1]:.1f}]'

    def fmd(r):
        if r is None:
            return '-'
        c = r['ci'][95.0]
        return f'{100 * r["d"]:+.1f} [{100 * c[0]:+.1f}, {100 * c[1]:+.1f}]'

    # 1. tie rate against the gaps (tertiles of the gap over the answered pairs)
    say('\n### X1. Owner tie rate by gap tertile (EXPLORATORY)')
    say('| gap | tertile 1 (smallest) | tertile 2 | tertile 3 | tie-vs-strict AUC of the gap (small gap -> tie) |')
    say('|---|---|---|---|---|')
    for gname in ('gapJ', 'gGD', 'gBO'):
        rr = [r for r in recs if r[gname] is not None]
        g = np.array([r[gname] for r in rr])
        t = np.array([r['pick'] == 'T' for r in rr], float)
        un = np.array([r['item'] for r in rr])
        q = np.percentile(g, [100 / 3, 200 / 3])
        cells = []
        for lo, hi in ((-np.inf, q[0]), (q[0], q[1]), (q[1], np.inf)):
            m = (g > lo) & (g <= hi)
            cells.append(f'{fm(boot_mean(t[m], un[m]))} (n {int(m.sum())})')
        auc = auc_boot(-g, t, un)
        say(f'| {gname} | ' + ' | '.join(cells) + f' | {auc} |')
    # 2. agreement with strict answers by J-gap tertile and by item tie share
    strict = [r for r in recs if r['pick'] != 'T']
    say('\n### X2. Agreement with the strict answers (EXPLORATORY); right = orders the pair as the owner')
    gq = np.percentile(
        [r['gapJ'] for r in recs], [100 / 3, 200 / 3]
    )  # the J-gap tertiles of ALL answered pairs (ties in)
    ts = sorted({r['item']: r['tie_share'] for r in recs}.items())
    tq = np.percentile([v for _k, v in ts], [100 / 3, 200 / 3])
    say(
        f'J-gap tertile cuts (all answered pairs): {gq[0]:.3f}, {gq[1]:.3f}; item tie-share tertile cuts: {tq[0]:.2f}, {tq[1]:.2f}'
    )
    say('| rows | n strict | J (refit) | J (frozen merged14) | GD | BO | GD - J | BO - J |')
    say('|---|---|---|---|---|---|---|---|')
    subsets = [('all strict', lambda r: True)]
    for n_, (lo, hi) in enumerate(((-np.inf, gq[0]), (gq[0], gq[1]), (gq[1], np.inf))):
        subsets.append((f'J gap tertile {n_ + 1}', lambda r, lo=lo, hi=hi: lo < r['gapJ'] <= hi))
    for n_, (lo, hi) in enumerate(((-np.inf, tq[0]), (tq[0], tq[1]), (tq[1], np.inf))):
        subsets.append((f'item tie share tertile {n_ + 1}', lambda r, lo=lo, hi=hi: lo < r['tie_share'] <= hi))
    subsets.append(('listed pairs only', lambda r: r['listed']))
    subsets.append(('rank pairs only (cover, eig, review)', lambda r: not r['listed']))
    for name, f in subsets:
        rr = [r for r in strict if f(r)]
        un = np.array([r['item'] for r in rr])
        y = np.array([1 if r['pick'] == 'L' else -1 for r in rr])

        def agree(col):
            s = np.array([r[col] for r in rr])
            m = s != 0
            return boot_mean((s[m] == y[m]).astype(float), un[m]), m, (s == y).astype(float)

        aJ, mJ, vJ = agree('sJ')
        aJf, _m, _v = agree('sJf')
        aG, mG, vG = agree('sGD')
        aB, mB, vB = agree('sBO')
        dG = boot_mean((vG - vJ)[mG & mJ], un[mG & mJ])
        dB = boot_mean((vB - vJ)[mB & mJ], un[mB & mJ])
        say(f'| {name} | {len(rr)} | {fm(aJ)} | {fm(aJf)} | {fm(aG)} | {fm(aB)} | {fmd(dG)} | {fmd(dB)} |')
    # 3. tie-breaker rule: J unless the J gap is in the lowest tertile, then GD / BO
    say(
        '\n### X3. GD / BO as the tie-breaker of J (EXPLORATORY; rule fixed by the label-free J-gap tertile, not tuned)'
    )
    say('| rule | agreement on all strict pairs | minus J |')
    say('|---|---|---|')
    un = np.array([r['item'] for r in strict])
    y = np.array([1 if r['pick'] == 'L' else -1 for r in strict])
    sJ = np.array([r['sJ'] for r in strict])
    low = np.array([r['gapJ'] <= gq[0] for r in strict])
    base = (sJ == y).astype(float)
    m0 = sJ != 0
    say(f'| J (refit) | {fm(boot_mean(base[m0], un[m0]))} | - |')
    for col in ('sGD', 'sBO'):
        s = np.array([r[col] for r in strict])
        hyb = np.where(low & (s != 0), s, sJ)
        v = (hyb == y).astype(float)
        m = (hyb != 0) & m0
        say(
            f'| J, lowest-tertile J gap -> {col[1:]} | {fm(boot_mean(v[m], un[m]))} | {fmd(boot_mean((v - base)[m], un[m]))} |'
        )
    # 4. owner-tied pairs: does the rest of the owner's answers order them, and do GD / BO agree with that order?
    say(
        '\n### X4. Owner-tied pairs ordered by the owner\'s OTHER answers (EXPLORATORY): Davidson fit without the tie, P >= 0.9'
    )
    ties_dec = {'J': [], 'GD': [], 'BO': []}
    n_tie = n_dec = 0
    for x in fx:
        comps = x['st']['comps']
        for c_i, (i, j, o) in enumerate(comps):
            if o != 0.5:
                continue
            n_tie += 1
            rest = comps[:c_i] + comps[c_i + 1 :]
            t, cov = pairs.fit_bt_vec(len(x['names']), rest, nu=pairs.RANK_NU)
            p = float(pairs.p_order(t, cov)[i, j])
            if max(p, 1 - p) < pairs.P_RESOLVED:
                continue
            n_dec += 1
            lab = 1 if p > 0.5 else -1  # +1: frame i sharper
            g = x['gdbo']
            gd = g['gd_z']
            bl = g['bl_rel']
            uJ = x['u']['J']
            for nm, s in (
                ('J', 0 if uJ[i] is None or uJ[j] is None else int(np.sign(uJ[j] - uJ[i]))),
                ('GD', 0 if gd[i] is None or gd[j] is None else int(np.sign(gd[i] - gd[j]))),
                ('BO', 0 if bl[i] is None or bl[j] is None else int(np.sign(bl[i] - bl[j]))),
            ):
                if s:
                    ties_dec[nm].append((x['it']['id'], float(s == lab)))
    say(f'- owner ties {n_tie}; ordered at P >= 0.9 by the other answers {n_dec}')
    for nm, v in ties_dec.items():
        if v:
            say(
                f'  - {nm} agrees with that order: {fm(boot_mean([b for _a, b in v], [a for a, _b in v]))} (n {len(v)})'
            )
    # 5. sign agreement of GD / BO with J on tied vs strict pairs (does a tie mean the scorers also see little difference?)
    say(
        '\n### X5. Do the scorers see the owner\'s ties as small differences? Median |gap| on tied vs strict answered pairs (EXPLORATORY)'
    )
    for gname in ('gapJ', 'gGD', 'gBO'):
        t = [r[gname] for r in recs if r['pick'] == 'T' and r[gname] is not None]
        s = [r[gname] for r in recs if r['pick'] != 'T' and r[gname] is not None]
        say(f'- {gname}: tied median {np.median(t):.3f} (n {len(t)}), strict median {np.median(s):.3f} (n {len(s)})')


def auc_boot(score, label, units, draws=DRAWS, seed=5):
    """AUC of score for label (1 positive) with an item bootstrap 95 % CI, as text"""
    score, label, units = np.asarray(score, float), np.asarray(label, float), np.asarray(units)

    def auc(s, l):
        pos, neg = s[l == 1], s[l == 0]
        if not len(pos) or not len(neg):
            return np.nan
        allv = np.concatenate([pos, neg])
        rk = allv.argsort().argsort().astype(float) + 1
        # mid-ranks for ties
        for v in np.unique(allv):
            m = allv == v
            if m.sum() > 1:
                rk[m] = rk[m].mean()
        return (rk[: len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))

    a0 = auc(score, label)
    u = sorted(set(units.tolist()))
    groups = [np.where(units == k)[0] for k in u]
    rng = np.random.default_rng(seed)
    bs = []
    for _ in range(draws // 4):
        ix = np.concatenate([groups[k] for k in rng.integers(0, len(u), len(u))])
        bs.append(auc(score[ix], label[ix]))
    lo, hi = np.nanpercentile(bs, [2.5, 97.5])
    return f'{a0:.3f} [{lo:.3f}, {hi:.3f}]'


if __name__ == '__main__':
    main()
