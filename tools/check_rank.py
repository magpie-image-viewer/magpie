#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check of Rank mode (field/pairs.py: davidson, eig_pairs, fit_bt_vec, Burst.rank_*, Manager._fill_rank), numpy only, no raw file needed.

usage: python3 tools/check_rank.py

Checked: fit_bt_vec equals fit_bt to 1e-12 on 20 random burst graphs with ties; eig_pairs at m 0.5, s 1.2, nu 1 equals a
400k-draw Monte Carlo within 2e-3; a scripted owner (Davidson nu 0.6, no lapse, strengths drawn from a normal) ranks bursts of 3,
8 and 20 frames (three seeds each, and a longer series for the mean): no pair is asked twice, every frame is in a pair after n - 1
answers, the answers stop at or below the cap, and the mean answers are within 15 % of the design note's table (3: 2.7, 4: 4.9,
8: 16.1, 12: 32.1, 20: 76.5); the same path and the same next pair after a reopen (Manager._replay) and after an undo and the same
answer again; listed pairs ("ask") come first, in order, are asked even when implied and are not asked again when a rejudge row
answers them; rerate is refused for a pre-registered set and the review offers only the sort basis 'you'; the review's tied
groups and its extra pairs (at most two per marked frame, all involving it). Exit status 1 on a failure. The scripted owner is
synthetic: no real rating is read."""

import math
import os
import shutil
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from field import pairs  # noqa: E402

FAIL = []
TABLE = {3: 2.7, 4: 4.9, 8: 16.1, 12: 32.1, 20: 76.5}  # mean answers of Rank mode in the design note's simulation
NU_OWNER = 0.6  # the scripted owner's tie parameter
SPREAD = 1.5  # sd of the scripted owner's strengths


def check(ok, what):
    print(('ok   ' if ok else 'FAIL ') + what)
    if not ok:
        FAIL.append(what)


pairs.Manager._timed_render = staticmethod(lambda b, i, j, rep: (b'', 0.0))  # no picture is needed


def make(m, key, n, ask=None, prereg=False, rank=True):
    """a ready burst of n frames registered in the manager, in Rank mode (rank) or as a plain re-judge burst, with the
    listed pairs (ask: index pairs) and the pre-registered flag, its queue filled and the picks of the file replayed"""
    b = pairs.Burst(key, key, [f'f{i:02d}.CR3' for i in range(n)])
    b.ok = [True] * n
    b.mach = [None] * n
    b.reg = [(0, 0)] * (n + len(b.ladder))
    b.items = list(b.names) + [f'anchor:{d:g}' for d in b.ladder]
    b.crop, b.part = '0,0,480', 'head'
    b.prereg = prereg
    b.gap_on = True
    if rank:
        b.gap_mode = pairs.RANK_MODE
    if ask:
        b.ask = list(ask)
        if not rank:
            b.gap_mode, b.gap_cap = pairs.GAP_ASK, len(ask)
    m._replay(b)
    b.state = 'ready'
    m.bursts[key] = b
    m.by_sid[b.sid] = b
    with b.lock:
        m._fill(b)
    return b


def owner(truth, rng, i, j):
    """the scripted owner's answer to the pair (i left, j right): 'L', 'T' or 'R' by the Davidson model"""
    pi, pt, pj = (float(x) for x in pairs.davidson(truth[i] - truth[j], NU_OWNER))
    return 'LTR'[rng.choice(3, p=[pi, pt, pj])]


def run(m, b, truth, rng, limit=10000):
    """answer the pending pairs to the end -> list of (i, j, role) asked"""
    asked = []
    while b.pending is not None and len(asked) < limit:
        p = b.pending
        asked.append((p['i'], p['j'], (p.get('gap') or {}).get('role')))
        r = m.pick(b.sid, p['token'], owner(truth, rng, p['i'], p['j']))
        assert 'error' not in r, r
    return asked


def scripted(tmp):
    """test 3: the scripted owner on 3, 8 and 20 frames"""
    rows = []
    for n in (3, 8, 20):
        counts, twice, covered, over = [], 0, True, 0
        for seed in range(3):
            m = pairs.Manager(tempfile.mkdtemp(dir=tmp))
            b = make(m, f'sc{n}_{seed}', n)
            rng = np.random.default_rng(seed)
            truth = rng.normal(0, SPREAD, n)
            asked, seen_pair = [], set()
            while b.pending is not None:
                p = b.pending
                k = (min(p['i'], p['j']), max(p['i'], p['j']))
                twice += k in seen_pair
                seen_pair.add(k)
                asked.append(k)
                if len(asked) == n - 1:
                    covered &= {x for pr in asked for x in pr} == set(range(n))
                m.pick(b.sid, p['token'], owner(truth, rng, p['i'], p['j']))
            counts.append(len(asked))
            over += len(asked) > b.rank_cap()
            covered &= len(asked) >= n - 1
        rows.append((n, counts, twice, covered, over))
        check(twice == 0, f'n={n}: no pair asked twice (3 seeds)')
        check(covered, f'n={n}: every frame is in a pair after n - 1 answers (3 seeds)')
        check(
            over == 0, f'n={n}: the answers stop at or below the cap {max(n, math.ceil(n * math.log2(n)))} ({counts})'
        )
    # the mean over a longer series (3 seeds are too few for a mean of 2 or 3 answers)
    for n, reps in ((3, 60), (4, 40), (8, 40), (12, 12), (20, 8)):
        res = []
        for seed in range(100, 100 + reps):
            m = pairs.Manager(tempfile.mkdtemp(dir=tmp))
            b = make(m, f'mn{n}_{seed}', n)
            rng = np.random.default_rng(seed)
            res.append(len(run(m, b, rng.normal(0, SPREAD, n), rng)))
        mean = float(np.mean(res))
        check(
            abs(mean - TABLE[n]) <= 0.15 * TABLE[n],
            f'n={n}: mean answers {mean:.1f} over {reps} bursts, table {TABLE[n]} (within 15 %)',
        )


def math_checks():
    """tests 1 and 2: the vectorised fit and the information gain"""
    rng = np.random.default_rng(5)
    worst = 0.0
    for k in range(20):
        n = int(rng.integers(3, 14))
        truth = rng.normal(0, 2, n)
        comps = []
        for _ in range(int(rng.integers(n - 1, 4 * n))):
            i, j = rng.choice(n, 2, replace=False)
            pi, pt, pj = (float(x) for x in pairs.davidson(truth[i] - truth[j], 0.6))
            comps.append((int(i), int(j), (1.0, 0.5, 0.0)[rng.choice(3, p=[pi, pt, pj])]))
        for nu in (0.6, 1.0):
            t1, c1 = pairs.fit_bt(n, comps, nu=nu)
            t2, c2 = pairs.fit_bt_vec(n, comps, nu=nu)
            worst = max(worst, float(np.abs(t1 - t2).max()), float(np.abs(c1 - c2).max()))
    check(worst < 1e-12, f'fit_bt_vec equals fit_bt on 20 random graphs with ties (max abs difference {worst:.2e})')
    m_, s_ = 0.5, 1.2
    dd = np.random.default_rng(1).normal(m_, s_, 400000)
    pi, pt, pj = pairs.davidson(dd, 1.0)
    P = np.stack([pi, pt, pj], -1)
    pb = P.mean(0)
    mc = -np.sum(pb * np.log(pb)) + np.mean(np.sum(P * np.log(P), -1))
    q = float(pairs.eig_pairs(np.array([m_, 0.0]), np.array([[s_**2, 0.0], [0.0, 1e-12]]), 1.0)[0, 1])
    check(abs(q - mc) < 2e-3, f'eig_pairs {q:.5f} against a 400k-draw Monte Carlo {mc:.5f} (m 0.5, s 1.2, nu 1)')
    t = np.array([3.0, 0.0, -3.0])
    E = pairs.eig_pairs(t, np.eye(3) * 0.01, 0.6)
    check(
        np.allclose(E, E.T) and E[0, 2] < E[0, 1] and np.diag(E).max() == 0,
        'eig_pairs: symmetric, 0 on the diagonal, small for a far pair',
    )


def determinism(tmp):
    """test 4: the same path and the same next pair after a reopen and after an undo"""
    n = 9
    d = tempfile.mkdtemp(dir=tmp)
    m = pairs.Manager(d)
    b = make(m, 'det', n)
    m2 = pairs.Manager(tempfile.mkdtemp(dir=tmp))
    b2 = make(m2, 'det', n)
    check(
        b.rank_cover() == b2.rank_cover() and len(b.rank_cover()) == n - 1,
        'the path is the same in another session (seeded from the burst key)',
    )
    other = make(pairs.Manager(tempfile.mkdtemp(dir=tmp)), 'det-other', n)
    check(other.rank_cover() != b.rank_cover(), 'another burst key gives another path')
    rng = np.random.default_rng(3)
    truth = rng.normal(0, SPREAD, n)
    seen = []
    ok_reopen = ok_undo = True
    for step in range(25):
        if b.pending is None:
            break
        p = b.pending
        pair = (p['i'], p['j'])
        seen.append(frozenset(pair))
        side = owner(truth, rng, *pair)
        if step % 4 == 3:  # an undo of the answer after it, then the same answer again: the same next pair
            m.pick(b.sid, p['token'], side)
            nxt = b.pending and frozenset((b.pending['i'], b.pending['j']))
            m.undo(b.sid)
            ok_undo &= frozenset((b.pending['i'], b.pending['j'])) == frozenset(pair)
            m.pick(b.sid, b.pending['token'], side)
            ok_undo &= (b.pending is None and nxt is None) or frozenset((b.pending['i'], b.pending['j'])) == nxt
        else:
            m.pick(b.sid, p['token'], side)
        if step % 5 == 2 and b.pending is not None:  # a reopen in the same folder: the same pair is shown
            mr = pairs.Manager(d)
            br = make(mr, 'det', n)
            ok_reopen &= frozenset((br.pending['i'], br.pending['j'])) == frozenset((b.pending['i'], b.pending['j']))
            ok_reopen &= len(br.comps) == len(b.comps) and [c[:3] for c in br.comps] == [c[:3] for c in b.comps]
    check(ok_reopen, 'a reopen (_replay) shows the same next pair and the same answers')
    check(ok_undo, 'an undo shows the undone pair again and the same answer leads to the same next pair')
    # at most one information-gain pair ahead of the shown pair
    b3 = make(pairs.Manager(tempfile.mkdtemp(dir=tmp)), 'det3', 12)
    check(
        len(b3.queue) == pairs.QUEUE and all(p['gap']['role'] == pairs.RANK_COVER for p in b3.queue),
        'the queue holds path pairs at first',
    )
    eig_ahead = 0
    m3 = pairs.Manager(tempfile.mkdtemp(dir=tmp))
    b3 = make(m3, 'det4', 12)
    truth = np.random.default_rng(8).normal(0, SPREAD, 12)
    rng = np.random.default_rng(9)
    while b3.pending is not None:
        eig_ahead = max(eig_ahead, sum(1 for p in b3.queue[1:] if p['gap']['role'] == pairs.RANK_EIG))
        p = b3.pending
        m3.pick(b3.sid, p['token'], owner(truth, rng, p['i'], p['j']))
    check(eig_ahead <= 1, f'at most one information-gain pair is queued after the shown pair ({eig_ahead})')
    rows = m3.rows
    check(
        {r['mode'] for r in rows if r['pick'] in 'LRT'} == {'rank'}
        and {r['note'] for r in rows if r['pick'] in 'LRT'} <= {'cover', 'eig'}
        and all(r['bl_a'] == '' and r['fu_a'] == '' for r in rows if r['pick'] in 'LRT'),
        'the rows carry mode rank, the role cover or eig in the note and blank score columns',
    )
    check(all(r['pipeline'] == 'pr8-png' for r in rows), 'the rows carry pipeline pr8-png')


def listed(tmp):
    """test 5: listed pairs first, in order, not asked again, even when implied; rerate and review of a pre-registered set"""
    n = 7
    ask = [(0, 1), (1, 2), (0, 2), (3, 4)]
    truth = np.array([3.0, 2.0, 1.0, 0.0, -1.0, -2.0, -3.0])
    d = tempfile.mkdtemp(dir=tmp)
    # an earlier re-judge session answered the first listed pair (a rejudge row)
    m0 = pairs.Manager(d)
    b0 = make(m0, 'ls', n, ask=ask, rank=False)
    p = b0.pending
    m0.pick(b0.sid, p['token'], 'L' if p['i'] < p['j'] else 'R')
    check(
        m0.rows[-1]['mode'] == 'rejudge' and m0.rows[-1]['note'] == 'rejudge',
        'a plain re-judge burst writes mode rejudge, note rejudge',
    )
    m = pairs.Manager(d)
    b = make(m, 'ls', n, ask=ask, prereg=True)
    got = []
    while b.pending is not None and len(got) < 40:
        p = b.pending
        got.append((frozenset((p['i'], p['j'])), p['gap']['role']))
        m.pick(b.sid, p['token'], 'L' if truth[p['i']] > truth[p['j']] else 'R')
    lst = [g for g in got if g[1] == 'rejudge']
    check(
        [x[0] for x in lst] == [frozenset(a) for a in ask[1:]],
        f'listed pairs come first, in order; the answered one is skipped ({[sorted(x[0]) for x in lst]})',
    )
    check(
        [g[1] for g in got[: len(lst)]] == ['rejudge'] * len(lst),
        'the listed pairs come before any path or information-gain pair',
    )
    check(frozenset((0, 2)) in [x[0] for x in lst], 'a listed pair is asked although the answers imply it')
    pa = [g[0] for g in got]
    check(len(pa) == len(set(pa)), 'no pair asked twice')
    check(got[len(lst)][1] == 'cover', 'the path follows the listed pairs')
    st = m.status(b.sid)
    check(
        st['prereg'] is True and st['rank']['listed'] == [4, 4] and st['rank']['done'],
        f'status: prereg, listed 4 of 4, done ({st["rank"]})',
    )
    n_rows = len(m.rows)
    r = m.rerate(b.sid)
    check(
        'error' in r and len(m.rows) == n_rows and len(b.comps) > 0,
        'rerate is refused for a pre-registered set (no row, answers kept)',
    )
    check(
        'error' in m.review(b.sid, 'bl') and 'error' in m.review(b.sid, 'fu'),
        'the review refuses the sort bases bl and fu',
    )
    r = m.review(b.sid, 'you')
    check('error' not in r and r['prereg'] and r['rank'], 'the review offers by=you')
    order = [b.names.index(f['name']) for f in r['frames']]
    check(order == [0, 1, 2, 3, 4, 5, 6], f'the review order is the owner\'s order ({order})')
    check(all('tie' in f for f in r['frames']), 'every frame of the review carries its tie group')
    # an unregistered pre-registered set without prereg may rerate
    m2 = pairs.Manager(tempfile.mkdtemp(dir=tmp))
    b2 = make(m2, 'ls2', 4)
    p = b2.pending
    m2.pick(b2.sid, p['token'], 'L')
    check('error' not in m2.rerate(b2.sid) and not b2.comps, 'a set without prereg may rerate')
    check(m.set_gap(b.sid, False).get('error') is not None, 'Gap Pairs cannot be switched in Rank mode')


def review_checks(tmp):
    """tied groups in the review and the extra pairs of a flagged frame"""
    n = 6
    truth = np.array([2.0, 2.0, 0.0, 0.0, -3.0, -3.5])  # two close pairs the owner cannot separate
    m = pairs.Manager(tempfile.mkdtemp(dir=tmp))
    b = make(m, 'rv', n)
    while b.pending is not None:
        p = b.pending
        m.pick(
            b.sid,
            p['token'],
            'T'
            if abs(truth[p['i']] - truth[p['j']]) < 1e-9 or {p['i'], p['j']} in ({0, 1}, {2, 3})
            else ('L' if truth[p['i']] > truth[p['j']] else 'R'),
        )
    r = m.review(b.sid, 'you')
    ties = {b.names.index(f['name']): f['tie'] for f in r['frames']}
    check(
        ties[0] is not None
        and ties[0] == ties[1]
        and ties[2] is not None
        and ties[2] == ties[3]
        and ties[0] != ties[2],
        f'tied frames share a group ({ties})',
    )
    check(ties[4] is None or ties[4] != ties[0], 'a frame far from the others stands alone')
    # the extra pairs of a marked frame: bursts of 12 answered by the noisy owner, some leave pairs the answers do not settle
    got = []
    for seed in range(6):
        m = pairs.Manager(tempfile.mkdtemp(dir=tmp))
        b = make(m, f'rx{seed}', 12)
        rng = np.random.default_rng(seed)
        run(m, b, rng.normal(0, SPREAD, 12), rng)
        r = m.review(b.sid, 'you')
        fid = r['frames'][6]['id']
        f = b.fid.index(fid)
        out = m.review_done(b.sid, 'flag', [fid], 'you')
        ex = []
        while b.pending is not None:
            p = b.pending
            ex.append((p['i'], p['j'], p['gap']['role']))
            m.pick(b.sid, p['token'], 'L')
        got.append(
            (len(ex), all(x[2] == 'review' and f in x[:2] for x in ex), len({frozenset(x[:2]) for x in ex}) == len(ex))
        )
        del out
    check(
        all(g[0] <= pairs.RANK_REVIEW_PAIRS and g[1] and g[2] for g in got),
        f'the review asks at most two pairs, all involving the marked frame, none twice ({[g[0] for g in got]} for 6 bursts)',
    )
    check(any(g[0] > 0 for g in got), 'a marked frame the answers leave unsettled gets extra pairs')


def replay_review(tmp):
    """a finished burst, its review with a marked frame and the extra pairs: after every step a reopen (Manager._replay) gives
    the live state back (the pair shown, the progress, done, the extra pairs still to ask)"""
    bad, steps, extras = [], 0, 0
    for seed in range(8):
        d = tempfile.mkdtemp(dir=tmp)
        m = pairs.Manager(d)
        b = make(m, f'rr{seed}', 8)
        rng = np.random.default_rng(seed)
        truth = rng.normal(0, SPREAD, 8)
        run(m, b, truth, rng)

        def state(x):
            return (
                x.pending and frozenset((x.pending['i'], x.pending['j'])),
                x.rank_view(),
                x.reviewed,
                frozenset(frozenset(e) for e in (x.rev_extra or ())),
            )

        def same(label):
            nonlocal steps
            br = make(pairs.Manager(d), f'rr{seed}', 8)
            steps += 1
            if state(br) != state(b):
                bad.append((seed, label, state(b), state(br)))

        same('done')
        fid = m.review(b.sid, 'you')['frames'][3]['id']
        m.review_done(b.sid, 'flag', [fid], 'you')
        same('after the mark')
        while b.pending is not None:
            p = b.pending
            extras += 1
            m.pick(b.sid, p['token'], owner(truth, rng, p['i'], p['j']))
            same('after an extra pair')
        if extras:
            m.undo(b.sid)
            same('after an undo of an extra pair')
    check(
        not bad,
        f'a reopen after the review, its mark and its extra pairs gives the live state ({steps} states; {bad[:1]})',
    )
    check(extras > 0, f'the replay check had extra pairs to replay ({extras})')


def cover_skip(tmp):
    """a path pair the listed answers already imply is not asked, and every frame is still in an asked pair: six frames, the set
    lists five of the six pairs among four of them (all but one pair of the path), the owner is sure, so the sixth is implied"""
    skipped = covered = tried = 0
    for seed in range(60):
        n = 6
        key = f'cs{seed}'
        path = make(pairs.Manager(tempfile.mkdtemp(dir=tmp)), key, n).rank_cover()
        four = next(((a, b) for a, b in path if a < 4 and b < 4), None)  # a path pair inside frames 0-3
        if four is None:
            continue
        tried += 1
        top, bot = four
        mid = [k for k in range(4) if k not in four]
        truth = np.array([0.0] * n)
        truth[top], truth[mid[0]], truth[mid[1]], truth[bot] = 6.0, 2.0, -2.0, -6.0
        truth[4], truth[5] = -9.0, -12.0
        ask = [(x, y) for x in range(4) for y in range(x + 1, 4) if {x, y} != set(four)]
        m = pairs.Manager(tempfile.mkdtemp(dir=tmp))
        b = make(m, key, n, ask=ask)
        asked = run(m, b, truth, np.random.default_rng(seed))
        inn = {k for a in asked for k in a[:2]}
        skipped += frozenset(four) not in {frozenset(a[:2]) for a in asked}
        covered += inn == set(range(n))
    check(tried > 5 and skipped > 0, f'a path pair implied by the answers is left out ({skipped} of {tried} bursts)')
    check(covered == tried, f'every frame is in an asked pair when a path pair is left out ({covered} of {tried})')


def config_checks():
    c = pairs.gap_config(dict(mode='rank', cap_a=1.5, prereg=True))
    check(
        c['mode'] == 'rank' and c['cap_a'] == 1.5 and c['prereg'] is True,
        'gap_config accepts mode rank, cap_a and prereg',
    )
    c = pairs.gap_config(None)
    check(
        c['mode'] == pairs.GAP_MODE and c['prereg'] is False and c['cap_a'] == pairs.RANK_CAP_A, 'gap_config defaults'
    )


def main():
    tmp = tempfile.mkdtemp(dir=os.environ.get('MAGPIE_SCRATCH') or None)
    try:
        math_checks()
        config_checks()
        scripted(tmp)
        determinism(tmp)
        listed(tmp)
        review_checks(tmp)
        replay_review(tmp)
        cover_skip(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print('FAILED: %d' % len(FAIL) if FAIL else 'all checks passed')
    sys.exit(1 if FAIL else 0)


if __name__ == '__main__':
    main()
