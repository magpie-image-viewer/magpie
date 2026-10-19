#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-10-21 -- the full-order difference, the secondary estimator of Amendment 1 to the low-ISO pre-registration
(notes/eagle/2026-10-21-pair-ranking-design.md, section 6, A2). Prototype code, throwaway in the sense of the project's
research-tool rule: it is not imported by the runtime.

For each field item that reached the Rank-mode stop it fits the Davidson posterior (field/pairs.py: RANK_NU, the prior, no lapse)
on ALL the answers of the item in force (listed, tranche-1, Rank-mode; the listed pairs keep the role rejudge in the note column of picks.csv, comps_of_rows counts them as answers). A scored pair of the selection table is DECIDED when
max(p, 1 - p) >= P_RESOLVED (0.9), labelled with the more probable side; the rest are undecided and dropped from both arms (as a
cannot-tell is). Per decided pair the arm X is right (a_X = 1) when its score orders the pair the labelled way, 0 when it orders it
the other way; a pair an arm cannot order (a_X or a_J missing) is dropped from both, so the two arms are paired on the pairs both
order. d_X = sum over decided pairs of (a_X - a_J) / number of decided pairs, every pair weight 1, pooled over items. The CI is an
item bootstrap (the unit is the item, 2000 draws by default), the percentile interval at 95 % and at 98.3 %. Also reported: the
share of the scored pairs that are decided, over all pairs and among the X-discordant pairs (both arms order the pair, X and J
disagree), and the number of items used and the number skipped because their Rank stop did not fire.

Input (JSON, --items): {"items": [{"id", "n" (frames), "stopped" (true when the item's Rank stop fired), "comps": [[i, j, o], ...]
(the answers in force: o = 1 i sharper, 0 j sharper, 0.5 cannot tell), "pairs": [[i, j, sx, sj], ...] (the selection table's scored
pairs: sx and sj the arms' orders, +1 i sharper, -1 j sharper, 0 not orderable)}]}. The real run happens once, after the owner has
finished the set; this file never reads a picks file. usage: python analysis-scripts/pairval/fullorder.py --items items.json
[--draws 2000] [--seed 0]; python analysis-scripts/pairval/fullorder.py --selftest runs the synthetic unit test (the picks in it are
simulated, not the owner's)"""

import argparse
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from field import pairs  # noqa: E402

ANSWER_MODES = ('rank', 'rejudge')  # mode column of a Rank-mode answer, and of a listed pair answered in a re-judge set
ANSWER_ROLES = (
    'cover',
    'eig',
    'review',
    'rejudge',
)  # note column: the path, information-gain and review pairs of Rank mode, and the listed pairs (these keep the role rejudge)
CIS = ((95.0, 2.5, 97.5), (98.3, 0.85, 99.15))  # level %, lower and upper percentile of the item bootstrap


def comps_of_rows(rows, names):
    """the answers in force of one item from its picks rows (dicts with pick, a, b, mode, note, in file order; the caller has
    selected the item's rows, this module never reads a picks file): every row of mode rank or rejudge whose note is one of
    ANSWER_ROLES counts, so the LISTED pairs (role rejudge) are answers like the path, information-gain and review pairs. An
    undo row takes the last answer back, a rerate row drops all before it, any other row (review, motion, skip) is no answer.
    names: the item's frame names in index order -> list of (i, j, o), o = 1 when a (the left crop) was the sharper one, 0 when b,
    0.5 cannot tell"""
    idx = {nm: k for k, nm in enumerate(names)}
    out = []
    for r in rows:
        if r.get('pick') == 'rerate':
            out = []
        elif r.get('pick') == 'undo':
            out = out[:-1]
        elif (
            r.get('mode') in ANSWER_MODES
            and r.get('note') in ANSWER_ROLES
            and r.get('pick') in ('L', 'R', 'T')
            and r.get('a') in idx
            and r.get('b') in idx
        ):
            out.append((idx[r['a']], idx[r['b']], {'L': 1.0, 'R': 0.0, 'T': 0.5}[r['pick']]))
    return out


def item_terms(it):
    """the pooled terms of one item -> (num, den, disc_dec, disc_all, all_n): num = sum over its decided pairs that both arms
    order of a_X - a_J, den = their count, disc_dec / disc_all = the X-discordant pairs that are decided / that there are, all_n =
    the scored pairs both arms order. it: dict(n, comps, pairs) as in the module docstring"""
    t, cov = pairs.fit_bt_vec(int(it['n']), [(int(i), int(j), float(o)) for i, j, o in it['comps']], nu=pairs.RANK_NU)
    P = pairs.p_order(t, cov)
    num = den = dd = da = an = 0
    for i, j, sx, sj in it['pairs']:
        if sx == 0 or sj == 0:
            continue
        an += 1
        p = float(P[int(i), int(j)])
        disc = sx != sj
        da += disc
        if max(p, 1 - p) < pairs.P_RESOLVED:
            continue
        lab = 1 if p > 0.5 else -1
        num += (sx == lab) - (sj == lab)
        den += 1
        dd += disc
    return num, den, dd, da, an


def fullorder(items, draws=2000, seed=0):
    """the full-order difference d_X of the items that reached the Rank stop: dict(d, ci (level -> (lo, hi), in points of
    agreement, x 100), pairs (decided), share (decided / all scored pairs both arms order), share_disc (the same among the
    X-discordant pairs), items, skipped (items whose stop did not fire), draws). Items without a decided pair add nothing; the
    bootstrap resamples the items that were used"""
    use = [it for it in items if it.get('stopped', True)]
    T = np.array([item_terms(it) for it in use], float).reshape(-1, 5)
    out = dict(items=len(use), skipped=len(items) - len(use), draws=draws)
    if not len(T) or T[:, 1].sum() == 0:
        return dict(out, d=None, ci={}, pairs=0, share=None, share_disc=None)
    rng = np.random.default_rng(seed)
    ix = rng.integers(0, len(T), size=(draws, len(T)))
    ns, ds = T[ix, 0].sum(1), T[ix, 1].sum(1)
    ok = ds > 0
    r = ns[ok] / ds[ok]
    return dict(
        out,
        d=100 * T[:, 0].sum() / T[:, 1].sum(),
        ci={lv: (100 * float(np.percentile(r, lo)), 100 * float(np.percentile(r, hi))) for lv, lo, hi in CIS},
        pairs=int(T[:, 1].sum()),
        share=float(T[:, 1].sum() / max(T[:, 4].sum(), 1)),
        share_disc=float(T[:, 2].sum() / max(T[:, 3].sum(), 1)) if T[:, 3].sum() else None,
    )


def fmt(r):
    """one line of the report"""
    if r['d'] is None:
        return f"no decided pair ({r['items']} items, {r['skipped']} skipped)"
    c = ', '.join(f'{lv:g} % [{lo:+.2f}, {hi:+.2f}]' for lv, (lo, hi) in r['ci'].items())
    sd = '-' if r['share_disc'] is None else f"{100 * r['share_disc']:.1f} %"
    return f"d_X {r['d']:+.2f} points, {c}; decided pairs {r['pairs']} ({100 * r['share']:.1f} % of scored, {sd} of the X-discordant); items {r['items']}, skipped {r['skipped']} (stop not fired); {r['draws']} item-bootstrap draws"


def synth(rng, n_items=40, nx=0.0):
    """simulated items for the self test: truth ~ N(0, 1.5), the owner a Davidson owner (nu 0.6) who answers every pair of a
    random spanning set plus extra pairs; the arm J scores truth + N(0, 0.8), the arm X scores truth + N(0, 0.8 + nx) (nx > 0 is a noisier arm X)"""
    items = []
    for k in range(n_items):
        n = int(rng.integers(5, 12))
        tr = rng.normal(0, 1.5, n)
        comps = []
        for i in range(n):
            for j in range(i + 1, n):
                if rng.random() < 0.7:
                    pi, pt, pj = (float(x) for x in pairs.davidson(tr[i] - tr[j], pairs.RANK_NU))
                    comps.append((i, j, (1.0, 0.5, 0.0)[rng.choice(3, p=[pi, pt, pj])]))
        sx = tr + rng.normal(0, 0.8 + nx, n)
        sj = tr + rng.normal(0, 0.8, n)
        pr = [
            (i, j, int(np.sign(sx[i] - sx[j])), int(np.sign(sj[i] - sj[j]))) for i in range(n) for j in range(i + 1, n)
        ]
        items.append(dict(id=f's{k}', n=n, stopped=True, comps=comps, pairs=pr))
    return items


def selftest():
    """the unit test on SYNTHETIC picks only: (1) two arms of equal noise give d_X near 0 with 0 inside the 95 % CI, (2) a noisier
    arm X (sd 2.0 against 0.8) gives d_X clearly below 0 with the CI entirely below, (3) a hand-made item: with answers that settle
    every pair the decided share is 1 and d_X is the exact count, (4) items whose stop did not fire are skipped, (5) with no
    answers no pair is decided"""
    ok = True

    def chk(c, what):
        nonlocal ok
        print(('ok   ' if c else 'FAIL ') + what)
        ok &= bool(c)

    rng = np.random.default_rng(11)
    r = fullorder(synth(rng, 60, 0.0), draws=500, seed=1)
    chk(
        r['d'] is not None and r['ci'][95.0][0] <= 0 <= r['ci'][95.0][1],
        f'equal arms: d_X {r["d"]:+.2f}, 0 inside the 95 % CI {r["ci"][95.0]}',
    )
    chk(
        r['ci'][98.3][0] <= r['ci'][95.0][0] and r['ci'][98.3][1] >= r['ci'][95.0][1],
        'the 98.3 % interval contains the 95 % one',
    )
    r = fullorder(synth(rng, 60, 1.2), draws=500, seed=1)
    chk(
        r['d'] < 0 and r['ci'][95.0][1] < 0,
        f'a noisier arm X: d_X {r["d"]:+.2f}, the 95 % CI {r["ci"][95.0]} is below 0',
    )
    chk(
        0 < r['share'] <= 1 and (r['share_disc'] is None or r['share_disc'] <= r['share'] + 1e-9),
        f'the decided share {r["share"]:.2f} and, among the X-discordant pairs, {r["share_disc"]:.2f} (discordant pairs are the close ones)',
    )
    # a chain a > b > c answered every way: P(a > c) is high, all decided; X right on all, J wrong on (a, c)
    comps = [(0, 1, 1.0)] * 5 + [(1, 2, 1.0)] * 5 + [(0, 2, 1.0)] * 5
    it = dict(id='h', n=3, stopped=True, comps=comps, pairs=[(0, 1, 1, 1), (1, 2, 1, 1), (0, 2, 1, -1)])
    num, den, dd, da, an = item_terms(it)
    chk(
        (num, den, dd, da, an) == (1, 3, 1, 1, 3),
        f'hand-made item: num, den, discordant decided, discordant, scored = {(num, den, dd, da, an)}',
    )
    chk(
        fullorder([it, dict(it, stopped=False)], draws=50)['skipped'] == 1,
        'an item whose Rank stop did not fire is skipped',
    )
    chk(item_terms(dict(id='e', n=3, comps=[], pairs=[(0, 1, 1, -1)]))[1] == 0, 'with no answer no pair is decided')
    rows = [
        dict(pick='L', a='x', b='y', mode='rejudge', note='rejudge'),  # a listed pair: an answer
        dict(pick='R', a='x', b='z', mode='rank', note='cover'),
        dict(pick='T', a='y', b='z', mode='rank', note='eig'),
        dict(pick='undo', mode='rank'),  # takes the last one back
        dict(pick='L', a='z', b='y', mode='rank', note='review'),
        dict(pick='review', a='x y z', b='', mode='review', note='ok=1;by=you'),  # no answer
        dict(pick='L', a='x', b='y', mode='gap', note='range'),  # another mode: not counted
    ]
    chk(
        comps_of_rows(rows, ['x', 'y', 'z']) == [(0, 1, 1.0), (0, 2, 0.0), (2, 1, 1.0)],
        'rejudge rows are listed answers next to cover, eig and review rows; undo and other rows are handled',
    )
    print('all checks passed' if ok else 'FAILED')
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--items')
    ap.add_argument('--draws', type=int, default=2000)
    ap.add_argument('--seed', type=int, default=0)
    ap.add_argument('--selftest', action='store_true')
    a = ap.parse_args()
    if a.selftest:
        sys.exit(0 if selftest() else 1)
    if not a.items:
        ap.error('--items or --selftest')
    with open(a.items, encoding='utf-8') as f:
        items = json.load(f)['items']
    print(fmt(fullorder(items, a.draws, a.seed)))


if __name__ == '__main__':
    main()
