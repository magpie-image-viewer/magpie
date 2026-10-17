# PROTOTYPE, not runtime code.
# Second check of the Pair Rating judgements (the user's own picks, HUMAN): pr5-png against pr3/pr4 (ties, repeats),
# calibration per burst, anchor monotonicity, judgements per frame, per-burst px with bootstrap bands and convergence,
# agreement with the earlier human grades (noise_bands.json near_miss user_grade), pooled discrimination step, pace.
#
# Inputs (read only): <magpie-data>/_scratch/pair-check/picks-2.csv (copied by the user), pair-sets/rate-2026-10.json,
# analysis-scripts/testsets/noise_bands.json.
# Usage: .venv/bin/python notes/eagle/proto/2026-10-13-pair-check-2.py <magpie-data dir>
#
# Model: Davidson Bradley-Terry (field/pairs.py fit_bt, the runtime's own fit). Anchors of a group sit at
# t = c0 - c1 log2 hypot(D, D0_group); the group's base frame at t = c0 - c1 log2 D0_group. Groups: 'cur' = pr5-png
# anchors (rebuilt on the pr5 base, gain, shaped noise), 'old' = pr3/pr4 anchors (another base, white top-up). The base of
# a group is the frame whose 'reg' field is 0,0 in that group's rows (the reference of the registration).
# Units: D = disc diameter, sensor px; u = log2 D; t = logits; W75 = ln 3 / c1 (log2 units).
import csv
import math
import os
import sys
from collections import Counter, defaultdict

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, REPO)
from field import pairs  # noqa: E402

DATA = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(REPO), 'magpie-data')
OUT = {'L': 1.0, 'R': 0.0, 'T': 0.5}


def load(path):
    """replay picks.csv: drop pr2-png; an undo drops the last kept pick of its burst"""
    kept = defaultdict(list)
    excl = Counter()
    for r in csv.DictReader(open(path)):
        if r['pick'] in pairs.MARKS or r['pick'] == 'review':  # review rows are no judgement
            excl['marks'] += 1
            continue
        if r['pipeline'] == 'pr2-png':
            excl['pr2'] += 1
            continue
        if r['pick'] == 'undo':
            if kept[r['burst']]:
                kept[r['burst']].pop()
            excl['undo rows'] += 1
            excl['undone picks'] += 1
            continue
        kept[r['burst']].append(r)
    return kept, excl


def group(r):
    return 'cur' if r['pipeline'] == 'pr5-png' else 'old'


def item_key(name, r):
    return f'{name}@{group(r)}' if name.startswith('anchor:') else name


def burst_items(rs):
    frames = sorted({x for r in rs for x in (r['a'], r['b']) if not x.startswith('anchor:')})
    anchors = sorted(
        {item_key(x, r) for r in rs for x in (r['a'], r['b']) if x.startswith('anchor:')},
        key=lambda k: (k.split('@')[1], float(k[7:].split('@')[0])),
    )
    items = frames + anchors
    idx = {x: k for k, x in enumerate(items)}
    comps = [(idx[item_key(r['a'], r)], idx[item_key(r['b'], r)], OUT[r['pick']]) for r in rs]
    # base per group: the frame registered at 0,0 (reg 'a/b', a for item a)
    base = {}
    for r in rs:
        ra, rb = r['reg'].split('/')
        for name, rg in ((r['a'], ra), (r['b'], rb)):
            if not name.startswith('anchor:') and rg == '0,0':
                base.setdefault(group(r), Counter())[name] += 1
    base = {g: idx[c.most_common(1)[0][0]] for g, c in base.items()}
    # pr5: the anchor base is not the registration reference (base chosen by the machine reading); it is the frame of
    # the calibration pairs, the first pr5 judgements against anchor 4.2 / 6
    cal = Counter()
    for r in [r for r in rs if group(r) == 'cur'][:6]:
        if {r['a'], r['b']} & {'anchor:4.2', 'anchor:6'}:
            cal.update(x for x in (r['a'], r['b']) if not x.startswith('anchor:'))
    if cal:
        base['cur'] = idx[cal.most_common(1)[0][0]]
    return frames, items, idx, comps, base


def anchor_pts(items, nf):
    return [(k, float(items[k][7:].split('@')[0]), items[k].endswith('@old')) for k in range(nf, len(items))]


def solve(n, nf, items, comps, base, d0_grid=pairs.D0_GRID):
    """like Burst.solve: BT, then the anchor line with D0 per group averaged over the chi-square weights. The base
    constraint is given to the group that owns it ('cur' when pr5 rows exist, else 'old')"""
    t, cov = pairs.fit_bt(n, comps)
    cnt = np.zeros(n, int)
    for i, j, _ in comps:
        cnt[i] += 1
        cnt[j] += 1
    pts = [p for p in anchor_pts(items, nf) if cnt[p[0]] > 0]
    has_cur = any(not p[2] for p in pts)
    if not has_cur:  # only old anchors: treat them as the current group (one D0), base = the old base
        pts = [(k, d, False) for k, d, _ in pts]
        b = base.get('old')
    else:
        b = base.get('cur')
    out = dict(t=t, cov=cov, c1=None, u=None, se=None, d0=None)
    if len(pts) < 3:
        return out
    fits = pairs.anchor_scale_d0(t, cov, pts, b)
    wt = np.array([f['w'] for f in fits])
    c0 = float(wt @ [f['c0'] for f in fits])
    c1 = float(wt @ [f['c1'] for f in fits])
    out.update(c0=c0, c1=c1, d0=float(np.exp(wt @ np.log([f['d0'] for f in fits]))))
    if c1 > 0.3:
        us, ses = zip(*(pairs.log2d_of(t[:nf], cov[:nf, :nf], f['c0'], f['c1'], f['cc']) for f in fits))
        us, ses = np.array(us), np.array(ses)
        u = wt @ us
        out.update(u=u, se=np.sqrt(np.maximum(wt @ (ses**2 + us**2) - u**2, 0)))
    return out


def auc(pos, neg):
    if not pos or not neg:
        return None
    s = sum((p > q) + 0.5 * (p == q) for p in pos for q in neg)
    return s / (len(pos) * len(neg))


def repeats(rs):
    """second and later judgements of the same unordered pair (same item identity)"""
    seen = defaultdict(list)
    for r in rs:
        a, b = item_key(r['a'], r), item_key(r['b'], r)
        o = OUT[r['pick']]
        if a > b:
            a, b, o = b, a, 1 - o
        seen[(a, b)].append(o)
    n2 = same = tie_pick = flip = dec = dec_same = 0
    for v in seen.values():
        for o in v[1:]:
            n2 += 1
            o0 = v[0]
            if o == o0:
                same += 1
            elif 0.5 in (o, o0):
                tie_pick += 1
            else:
                flip += 1
            if 0.5 not in (o, o0):
                dec += 1
                dec_same += o == o0
    return n2, same, tie_pick, flip, dec, dec_same


def main():
    kept, excl = load(os.path.join(DATA, '_scratch/pair-check/picks-2.csv'))
    print('excluded', dict(excl), 'kept', sum(map(len, kept.values())))
    nb = __import__('json').load(open(os.path.join(REPO, 'analysis-scripts/testsets/noise_bands.json')))
    grade = {}
    for bb in nb['near_miss']['bursts']:
        for f in bb['frames']:
            grade[os.path.basename(f['path'])] = f.get('user_grade')
    sset = __import__('json').load(open(os.path.join(DATA, 'pair-sets/rate-2026-10.json')))
    setinfo = {}
    for k, bb in enumerate(sset['bursts']):
        for f in bb['frames']:
            setinfo[os.path.basename(f['path'])] = (k + 1, bb['id'], bb['iso'], f.get('level'), f.get('es_rel'))

    # ---- ties and repeats by pipeline group --------------------------------------------------------------------------
    print('\n== ties / repeats by pipeline')
    for gname, sel in (('old pr3/pr4', lambda r: group(r) == 'old'), ('pr5', lambda r: group(r) == 'cur')):
        rs_by = {k: [r for r in v if sel(r)] for k, v in kept.items()}
        allr = [r for v in rs_by.values() for r in v]
        ff = [r for r in allr if not r['a'].startswith('anchor:') and not r['b'].startswith('anchor:')]
        fa = [r for r in allr if r not in ff]
        tie = lambda x: sum(r['pick'] == 'T' for r in x)  # noqa: E731
        rep = np.sum([repeats(v) for v in rs_by.values() if v], axis=0)
        print(
            f'{gname}: n {len(allr)} ties {tie(allr)} ({tie(allr) / max(len(allr), 1):.2f}); frame-frame {tie(ff)}/{len(ff)};'
            f' frame-anchor {tie(fa)}/{len(fa)}; repeats n2 {rep[0]} ({rep[0] / max(len(allr), 1):.2f}) same {rep[1]}'
            f' tie-vs-pick {rep[2]} flip {rep[3]} decisive same {rep[5]}/{rep[4]}'
        )
    # pr5, ties per burst
    for k, v in kept.items():
        c = [r for r in v if group(r) == 'cur']
        if c:
            print(f'  {k}: pr5 n {len(c)} ties {sum(r["pick"] == "T" for r in c) / len(c):.2f}')

    # ---- per burst ---------------------------------------------------------------------------------------------------
    print('\n== per burst')
    pooled = []
    for key, rs in kept.items():
        frames, items, idx, comps, base = burst_items(rs)
        nf, n = len(frames), len(items)
        first = setinfo.get(frames[0], ('?',) * 5)
        print(
            f'\n## {key} set#{first[0]} {first[1]} ISO {first[2]} n {len(rs)} groups {Counter(group(r) for r in rs)}'
            f' base { {g: items[b] for g, b in base.items()} }'
        )
        # calibration: the first 4 pr5 judgements of base vs anchor 4.2 / 6
        if 'cur' in base:
            b = base['cur']
            cal = [
                (i, j, o)
                for i, j, o in comps
                if b in (i, j) and {items[i], items[j]} & {'anchor:4.2@cur', 'anchor:6@cur'}
            ]
            w = sum((o == 1.0) if i == b else (o == 0.0) for i, j, o in cal[:4])
            ties = sum(o == 0.5 for *_, o in cal[:4])
            print(
                f'  calibration: base wins {w}/4 ties {ties} -> {"pass" if w >= pairs.CALIB_WINS else "FAIL"}'
                f' (all base-vs-4.2/6: {len(cal)})'
            )
        sol = solve(n, nf, items, comps, base)
        t = sol['t']
        cnt = np.zeros(n, int)
        for i, j, _ in comps:
            cnt[i] += 1
            cnt[j] += 1
        # anchor monotonicity: strengths by D per group
        for gtag in ('cur', 'old'):
            ak = [(float(items[k][7:].split('@')[0]), k) for k in range(nf, n) if items[k].endswith('@' + gtag)]
            if ak:
                ak.sort()
                ts = [t[k] for _, k in ak]
                inv = sum(ts[m + 1] > ts[m] for m in range(len(ts) - 1))
                rho = np.corrcoef(np.argsort(np.argsort([d for d, _ in ak])), np.argsort(np.argsort(ts)))[0, 1]
                print(
                    f'  anchors {gtag}: '
                    + ' '.join(f'{d:g}:{t[k]:+.1f}({cnt[k]})' for d, k in ak)
                    + f'  inversions {inv}/{len(ts) - 1} rank rho {rho:+.2f}'
                )
        print(f'  scale c1 {sol["c1"]} D0 {sol["d0"]}')
        # bootstrap over judgements
        rng = np.random.default_rng(1)
        boots = []
        for _ in range(200):
            cs = [comps[k] for k in rng.integers(0, len(comps), len(comps))]
            s = solve(n, nf, items, cs, base)
            boots.append(s['u'] if s['u'] is not None else np.full(nf, np.nan))
        boots = np.array(boots)
        valid = np.isfinite(boots[:, 0]).sum()
        half = solve(n, nf, items, comps[: len(comps) // 2], base)
        gs, us = [], []
        for k, f in enumerate(frames):
            px = 2 ** sol['u'][k] if sol['u'] is not None else float('nan')
            lo, hi = (2 ** np.nanpercentile(boots[:, k], [10, 90])) if valid > 20 else (np.nan, np.nan)
            ph = 2 ** half['u'][k] if half['u'] is not None else float('nan')
            si = setinfo.get(f, (None,) * 5)
            g = grade.get(f)
            print(
                f'  {f}{"*" if k == base.get("cur", base.get("old")) else " "} n {cnt[k]:2d} t {t[k]:+.2f} px {px:5.2f}'
                f' [{lo:4.2f}-{hi:4.2f}] half {ph:5.2f}  grade {g} level {si[3]} es_rel {si[4]}'
            )
            if g and sol['u'] is not None:
                gs.append(g)
                us.append(sol['u'][k])
        print(
            f'  bootstraps with a scale: {valid}/200; frames {nf}; judgements per frame (mean) '
            f'{np.mean(cnt[:nf]):.1f}; judgements per frame incl. anchor share: {len(comps) / nf:.1f}'
        )
        if gs:
            sh = [-u for g, u in zip(gs, us) if g == 'sharp']
            sl = [-u for g, u in zip(gs, us) if g != 'sharp']
            agree = sum((u <= math.log2(1.5)) == (g == 'sharp') for g, u in zip(gs, us))
            print(f'  vs user grade: AUC sharp>slight {auc(sh, sl)}; at 1.5 px agree {agree}/{len(gs)}')
        if sol['c1'] is not None:
            pooled.append((key, comps, nf, items, base))
        # t-based AUC too (scale-free)
        tg = [(grade.get(f), t[k]) for k, f in enumerate(frames) if grade.get(f)]
        if tg:
            print(
                f'  t AUC sharp>other {auc([x for g, x in tg if g == "sharp"], [x for g, x in tg if g != "sharp"])}'
                f'  grades {Counter(g for g, _ in tg)}'
            )
        es = [(grade.get(f), setinfo.get(f, (0,) * 5)[4]) for f in frames if grade.get(f)]
        if es:
            print(f'  es_rel AUC {auc([x for g, x in es if g == "sharp"], [x for g, x in es if g != "sharp"])}')

    # ---- pooled discrimination: profile over c1 (and nu), D0 per burst-group on a grid ----------------------------------
    print('\n== pooled discrimination step')
    d0g = np.geomspace(0.5, 6.0, 8)
    c1g = np.array([1, 1.5, 2, 2.5, 3, 3.5, 4, 5, 6, 8, 10, 12, 16, 24])
    nug = np.array([0.5, 0.75, 1.0, 1.5])

    def burst_ll(comps, nf, items, base, c1, nu):
        n = len(items)
        pts = anchor_pts(items, nf)
        has_cur = any(not p[2] for p in pts)
        grp = {k: ('cur' if (not leg) else 'old') if has_cur else 'one' for k, _, leg in pts}
        gnames = sorted(set(grp.values()))
        bbase = {'cur': base.get('cur'), 'old': base.get('old') if not has_cur else None, 'one': base.get('old')}
        best = -np.inf
        for d0s in np.array(np.meshgrid(*[d0g] * len(gnames))).reshape(len(gnames), -1).T:
            dmap = dict(zip(gnames, d0s))
            fixed = {k: -c1 * math.log2(math.hypot(d, dmap[grp[k]])) for k, d, _ in pts}
            for gname in gnames:
                if bbase.get(gname) is not None:
                    fixed[bbase[gname]] = -c1 * math.log2(dmap[gname])
            ll = fit_free(comps, n, fixed, nu)
            best = max(best, ll)
        return best

    def fit_free(comps, n, fixed, nu, iters=40):
        t = np.zeros(n)
        for k, v in fixed.items():
            t[k] = v
        free = [k for k in range(n) if k not in fixed]
        t0 = max(fixed.values())
        t[free] = t0
        I = np.array([c[0] for c in comps])
        J = np.array([c[1] for c in comps])
        O = np.array([c[2] for c in comps])
        for _ in range(iters):
            ei, ej = np.exp(t[I]), np.exp(t[J])
            s = nu * np.sqrt(ei * ej)
            den = ei + ej + s
            pi, pj, pt = ei / den, ej / den, s / den
            dli, dlj = (ei + 0.5 * s) / den, (ej + 0.5 * s) / den
            gi = np.where(O == 1, 1 - dli, np.where(O == 0, -dli, 0.5 - dli))
            gj = np.where(O == 1, -dlj, np.where(O == 0, 1 - dlj, 0.5 - dlj))
            e1, e2 = pi + 0.5 * pt, pj + 0.5 * pt
            vii, vjj, vij = pi + 0.25 * pt - e1**2, pj + 0.25 * pt - e2**2, 0.25 * pt - e1 * e2
            g = np.zeros(n)
            H = np.zeros((n, n))
            np.add.at(g, I, gi)
            np.add.at(g, J, gj)
            np.add.at(H, (I, I), -vii)
            np.add.at(H, (J, J), -vjj)
            np.add.at(H, (I, J), -vij)
            np.add.at(H, (J, I), -vij)
            g[free] -= (t[free] - t0) / 9.0
            Hf = H[np.ix_(free, free)] - np.eye(len(free)) / 9.0
            step = np.linalg.solve(Hf, -g[free])
            t[free] += np.clip(step, -3, 3)
            if np.max(np.abs(step)) < 1e-6:
                break
        ei, ej = np.exp(t[I]), np.exp(t[J])
        s = nu * np.sqrt(ei * ej)
        p = np.where(O == 1.0, ei, np.where(O == 0.0, ej, s)) / (ei + ej + s)
        return float(np.log(np.maximum(p, 1e-300)).sum())

    sets = {'pr5 bursts': [p for p in pooled if any(it.endswith('@cur') for it in p[3])], 'all': pooled}
    for name, bl in sets.items():
        L = np.zeros((len(c1g), len(nug)))
        per = np.zeros((len(bl), len(c1g)))
        for a, c1 in enumerate(c1g):
            for b, nu in enumerate(nug):
                v = [burst_ll(cm, nf, it, bs, c1, nu) for _, cm, nf, it, bs in bl]
                L[a, b] = sum(v)
                if nu == 1.0:
                    per[:, a] = v
        a, b = np.unravel_index(np.argmax(L), L.shape)
        prof = L.max(1)
        ok = c1g[prof >= prof.max() - 1.92]
        print(
            f'{name} ({len(bl)} bursts): c1 {c1g[a]} nu {nug[b]}  95% c1 {ok.min()}-{ok.max()}'
            f'  W75 {math.log(3) / c1g[a]:.2f} ({math.log(3) / ok.max():.2f}-{math.log(3) / ok.min():.2f}) log2'
        )
        print('   profile c1:', ' '.join(f'{c}:{p - prof.max():.1f}' for c, p in zip(c1g, prof)))
        for (key, *_), row in zip(bl, per):
            okb = c1g[row >= row.max() - 1.92]
            print(f'   {key}: best c1 {c1g[np.argmax(row)]} (95% {okb.min()}-{okb.max()}) at nu 1')

    # ---- pace ---------------------------------------------------------------------------------------------------------
    print('\n== pace')
    from datetime import datetime

    for gname in ('old', 'cur'):
        rs = [r for v in kept.values() for r in v if group(r) == gname and r['ms']]
        ms = np.array([float(r['ms']) for r in rs])
        print(
            f'{gname}: n {len(ms)} ms median {np.median(ms):.0f} IQR {np.percentile(ms, 25):.0f}-{np.percentile(ms, 75):.0f}'
            f' mean(clipped 20 s) {np.mean(np.minimum(ms, 20000)):.0f} share>20s {np.mean(ms > 20000):.2f}'
        )
    for key, rs in kept.items():
        ts = [datetime.fromisoformat(r['time'].replace('Z', '+00:00')) for r in rs]
        d = np.diff([x.timestamp() for x in ts])
        wall = float(np.sum(np.minimum(d, 60)))
        frames = {x for r in rs for x in (r['a'], r['b']) if not x.startswith('anchor:')}
        print(
            f'  {key}: picks {len(rs)} frames {len(frames)} wall(gaps<=60 s) {wall / 60:.1f} min,'
            f' s/pick {wall / max(len(d), 1):.1f}, picks/frame {len(rs) / len(frames):.1f}'
        )


if __name__ == '__main__':
    main()
