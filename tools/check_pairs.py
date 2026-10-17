#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check of Pair Rating's fit (field/pairs.py), numpy only, no raw file needed.

usage: python3 tools/check_pairs.py

A simulated observer (logistic psychometric function in log2 D, 75 % correct at a step of W log2 units, ties near 50 %)
judges the pairs the adaptive pairing picks, for a 20-frame burst with true D from 1.6 to 7 px and the six anchors. The
fit must put the frames back on the px scale: the median error of log2 D and the rank correlation are checked against
limits (W 0.35, 300 judgements: error below 0.35 log2 units, rho above 0.88), and the Davidson fit is checked on
a hand case (a clear win gives t_i > t_j). Also the a trous shrink on pure noise (it must remove most of the variance)
and the equalisation (both crops end with the noisier one's variance). The registration (match_part) on synthetic
scenes: a template cut from a noisy scene is found at the shifted place in a noisier copy (position exact, score over
SCORE_MIN even where the plain correlation is lower), and a different scene is refused. Exit status 1 on a failure.
"""

import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from field import pairs  # noqa: E402


TRUE_D0 = [1.0]


def simulate(n_judgements, W, seed, n_frames=20):
    rng = np.random.default_rng(seed)
    true = np.log2(rng.uniform(1.6, 7.0, n_frames))
    b = pairs.Burst('sim', 'sim', [f'f{i}' for i in range(n_frames)])
    b.set_ladder(pairs.ANCHOR_D_HIGH)
    b.items = list(b.names) + [f'anchor:{d:g}' for d in b.ladder]
    b.ok = [True] * n_frames
    b.mach = [None] * n_frames
    b.ref = int(np.argmin(true))
    TRUE_D0[0] = float(2 ** true[b.ref])  # the base: the sharpest frame
    b.override = True
    logD = np.concatenate(
        [true, np.log2(np.hypot(b.ladder, 2 ** true[b.ref]))]
    )  # an anchor adds its disc to the base's own
    beta = math.log(3) / W
    for _ in range(n_judgements):
        pr = b.next_pair(rng)
        if pr is None:
            break
        i, j = pr
        if rng.random() < 0.5:
            i, j = j, i
        p = 1 / (1 + math.exp(-beta * (logD[j] - logD[i])))
        o = 0.5 if abs(p - 0.5) < 0.1 and rng.random() < 0.3 else (1.0 if rng.random() < p else 0.0)
        b.comps.append((i, j, o, i))
        k = (min(i, j), max(i, j))
        b.pair_n[k] = b.pair_n.get(k, 0) + 1
    sol = b.solve()
    if not sol['ok_scale']:
        return None
    est = sol['u']
    rho = np.corrcoef(np.argsort(np.argsort(est)), np.argsort(np.argsort(true)))[0, 1]
    cover = float(np.mean(np.abs(est - true) <= 1.96 * sol['se']))
    return float(np.median(np.abs(est - true))), float(rho), cover, len(b.comps)


def check_registration():
    """match_part on synthetic G1 planes -> number of failed checks"""
    bad = 0
    rng = np.random.default_rng(3)
    H = pairs.SEARCH // 2 - 1
    t = pairs.TMPL // 2

    def scene(seed):
        r = np.random.default_rng(seed)
        z = pairs.lowpass(r.standard_normal((H + 80, H + 80)), 5.0)
        return 800.0 + 70.0 * z / z.std()

    def noisy(x, a, b, r):
        return x + np.sqrt(a * x + b) * r.standard_normal(x.shape)

    S = scene(1)
    iy, ix = 37, 52  # where the template lies in the search plane
    for name, (a, b), (a2, b2) in (
        ('same noise', (0.5, 4.0), (0.5, 4.0)),
        ('very noisy frame', (0.5, 4.0), (60.0, 400.0)),
    ):
        T = noisy(S[60 : 60 + t, 60 : 60 + t], a, b, rng)
        B = noisy(S[60 - iy : 60 - iy + H, 60 - ix : 60 - ix + H], a2, b2, rng)
        m = pairs.match_part(T, B, (a, b), (a2, b2))
        ok = (
            (m['iy'], m['ix']) == (iy, ix)
            and not m['edge']
            and m['score'] >= pairs.SCORE_MIN
            and m['ncc'] >= pairs.NCC_MIN
        )
        print(
            f"registration, {name}: found ({m['iy']}, {m['ix']}) of ({iy}, {ix}), ncc {m['ncc']:.2f}, ceil {m['ceil']:.2f}, score {m['score']:.2f}"
        )
        bad += not ok
    T = noisy(S[60 : 60 + t, 60 : 60 + t], 0.5, 4.0, rng)
    B = noisy(scene(2)[:H, :H], 0.5, 4.0, rng)
    m = pairs.match_part(T, B, (0.5, 4.0), (0.5, 4.0))
    print(f"registration, other scene: ncc {m['ncc']:.2f}, score {m['score']:.2f} (must stay under {pairs.SCORE_MIN})")
    bad += not (m['score'] < pairs.SCORE_MIN)
    return bad


def check_pacing():
    """the pr5 rules: the ladder by ISO, the anchors' noise, the pair limits, the stops, the calibration, the gate, the gain"""
    bad = 0
    ok = pairs.anchor_ladder(1600) == pairs.ANCHOR_D and pairs.anchor_ladder(3200) == (1.5, 2.1, 3.0, 4.2, 6.0, 8.5)
    print('ladder: ISO 1600 old, ISO 3200 from 1.5 to 8.5 px:', ok)
    bad += not ok
    ok = pairs.MAX_PAIR == 1 and pairs.REPEAT_SHARE == 0.05 and pairs.GAP_MIN == 0.3
    ok = (
        ok
        and pairs.SE_STOP == 0.4
        and pairs.NU == 1.0
        and pairs.PRIOR_SD == 5.0
        and pairs.VERSION == 'pr7-png'
        and pairs.STOP_P == 0.9
        and pairs.BUDGET == 10
        and pairs.STREAK_STOP == 10
    )
    print('pacing constants:', ok)
    bad += not ok
    # the anchors' noise: a blurred flat plane with the top-up has the noise level of the plane
    r = np.random.default_rng(3)
    a, b = 0.5, 4.0
    P = 500.0 + np.sqrt(a * 500 + b) * r.standard_normal((256, 256))
    worst = 0.0
    for D in pairs.ANCHOR_D_HIGH:
        Q = pairs.anchor_plane(P, D, a, b, r)
        worst = max(worst, abs(Q[16:-16, 16:-16].var() / P[16:-16, 16:-16].var() - 1))
    print(f'anchor noise: worst variance error over the ladder {worst:.3f} (must stay under 0.15)')
    bad += not (worst < 0.15)
    # the pair limits: a burst with every frame at one strength draws no pair once every frame has K_MIN judgements
    r = np.random.default_rng(4)
    n = 6
    bu = pairs.Burst('t', 't', [f'f{i}' for i in range(n)])
    bu.set_ladder(pairs.ANCHOR_D_HIGH)
    bu.items = list(bu.names) + [f'anchor:{d:g}' for d in bu.ladder]
    bu.ok, bu.mach, bu.ref, bu.override = [True] * n, [None] * n, 0, True
    seen = {}
    for _ in range(400):
        pr = bu.next_pair(r)
        if pr is None:
            break
        i, j = pr
        k = (min(i, j), max(i, j))
        seen[k] = seen.get(k, 0) + 1
        bu.comps.append((i, j, 0.5, i))
        bu.pair_n[k] = seen[k]
    mx = max(seen.values()) if seen else 0
    rep = sum(v - 1 for v in seen.values()) / max(sum(seen.values()), 1)
    print(
        f'pairs: {sum(seen.values())} judgements, most per pair {mx} (limit {pairs.REPEAT_MAX}), repeat share {rep:.2f}'
    )
    bad += not (mx <= pairs.REPEAT_MAX and rep < 0.12)
    # the burst stop: the streak ends the burst
    bu.streak = pairs.STREAK_STOP
    ok = bu.burst_done()
    bu.streak = 0
    print('burst stops after', pairs.STREAK_STOP, 'judgements that change no grade:', ok)
    bad += not ok
    # the calibration: the base wins 3 of 4 against the anchors, or the burst is offered for skipping
    for wins, want in ((4, 'pass'), (3, 'pass'), (2, 'fail')):
        c = pairs.Burst('c', 'c', ['a', 'b'])
        c.set_ladder(pairs.ANCHOR_D_HIGH)
        c.ref = 0
        ids = [c.nf + c.ladder.index(d) for d in pairs.CALIB_D for _ in range(pairs.CALIB_REP)]
        c.comps = [(0, j, 1.0 if k < wins else 0.0, 0) for k, j in enumerate(ids)]
        got = c.calib_state()
        print(f'calibration, base wins {wins} of 4: {got}')
        bad += got != want
    c.override = False
    ok = c.burst_done()
    c.skipped = True
    ok = ok and c.calib_state() == 'skipped'
    print('failed calibration stops the burst until the user goes on:', ok)
    bad += not ok
    # the gate: a textured window has detail bins, noise alone does not
    r = np.random.default_rng(5)
    n0 = 320
    tex = r.standard_normal((n0, n0))
    k = np.ones(3) / 3
    tex = np.apply_along_axis(lambda v: np.convolve(v, k, 'same'), 0, tex)
    base = 200.0 + 30.0 * tex
    g1, g2 = base + 3 * r.standard_normal(base.shape), base + 3 * r.standard_normal(base.shape)
    n1, n2 = (200.0 + 3 * r.standard_normal(base.shape) for _ in range(2))
    bt, bn = pairs.content_bins(g1, g2, (0, 0)), pairs.content_bins(n1, n2, (0, 0))
    print(f'content gate: textured {bt} bins, noise only {bn} bins (need at least {pairs.GATE_BINS} / under)')
    bad += not (bt >= pairs.GATE_BINS and bn < pairs.GATE_BINS)
    # the exposure gain: the 90th percentile of a dark crop goes to the target; a bright crop keeps gain 1
    from field import rawrender

    r = np.random.default_rng(6)
    dark = (0.01 + 0.02 * r.random((3, 64, 64))).astype(np.float32)
    bright = (0.6 + 0.3 * r.random((3, 64, 64))).astype(np.float32)
    bg = pairs.Burst('g', 'g', ['a'])
    gd, gb = bg.exposure_gain(dark), bg.exposure_gain(bright)
    y = np.tensordot(np.array([0.2126, 0.7152, 0.0722], np.float32), np.minimum(dark * gd, 1.0), axes=1)
    shown = rawrender.lut()[int(np.rint(np.percentile(y, pairs.EXPO_P) * (rawrender.LUT_N - 1)))] / 255.0
    print(f'exposure gain: dark {gd:.2f} (P90 shown at {shown:.2f}, target {pairs.EXPO_TARGET}), bright {gb:.2f}')
    bad += not (abs(shown - pairs.EXPO_TARGET) < 0.05 and gb == 1.0 and gd > 1.0)
    return bad


def check_motion():
    """the motion mark: a row 'motion' (frame in column a, note 'motion' / 'clear'), toggled by the same call, no judgement,
    no anchor, replayed from picks.csv, flagged in the fit and the CSV (focus_gt 0), the stop decision uses STOP_LIMITS"""
    import csv
    import tempfile

    bad = 0
    with tempfile.TemporaryDirectory() as d:
        m = pairs.Manager(d)
        b = pairs.Burst('k', 'k', ['f0', 'f1', 'f2'])
        b.set_ladder(pairs.ANCHOR_D)
        b.items = list(b.names) + [f'anchor:{x:g}' for x in b.ladder]
        b.ok, b.mach, b.state = [True] * 3, [None] * 3, 'ready'
        m.bursts['k'], m.by_sid[b.sid] = b, b
        b.queue = [dict(token='tok', i=1, j=3, rep=0, fut=None)]  # frame f1 on the left, an anchor on the right
        r1 = m.motion(b.sid, 'tok', 'L')
        r2 = m.motion(b.sid, 'tok', 'R')
        r3 = m.motion(b.sid, 'bad', 'L')
        ok = r1.get('marked') is True and 'error' in r2 and 'error' in r3 and b.motion == {1} and not b.comps
        rows = list(csv.DictReader(open(m.path)))
        ok = (
            ok
            and len(rows) == 1
            and rows[0]['pick'] == 'motion'
            and rows[0]['a'] == 'f1'
            and rows[0]['note'] == 'motion'
        )
        ok = ok and m.judged('k') == 0 and b.pending is not None
        f = m.fit(b.sid, names=True)
        ok = ok and [x['motion'] for x in f['frames']] == [False, True, False]
        txt = m.fit_csv(b.sid)
        hdr = txt.splitlines()[0].split(',')
        ok = ok and 'motion' in hdr and 'focus_gt' in hdr
        print('motion mark: row, anchor refused, no judgement, table flag:', ok)
        bad += not ok
        m2 = pairs.Manager(d)  # a new viewer reads the file; the burst replays the mark
        b2 = pairs.Burst('k', 'k', ['f0', 'f1', 'f2'])
        b2.items = list(b2.names)
        m2._replay(b2)
        ok = b2.motion == {1}
        r4 = m.motion(b.sid, 'tok', 'L')  # the same call again takes the mark off
        m3 = pairs.Manager(d)
        b3 = pairs.Burst('k', 'k', ['f0', 'f1', 'f2'])
        b3.items = list(b3.names)
        m3._replay(b3)
        ok = ok and r4.get('marked') is False and b.motion == set() and b3.motion == set()
        print('motion mark: replay and undo of the mark:', ok)
        bad += not ok
    ok = pairs.STOP_LIMITS == pairs.LIMITS and pairs.MOTION == 'motion' and 'pr5-png' in pairs.TRUSTED
    print('stop limits, old picks kept (pr5-png trusted):', ok)
    return bad + (not ok)


def main():
    bad = 0
    t, cov = pairs.fit_bt(2, [(0, 1, 1.0)] * 3)
    print('hand case: t', np.round(t, 3))
    bad += not (t[0] > t[1])
    res = [simulate(300, 0.35, s) for s in range(10)]
    res = [r for r in res if r]
    err, rho, cover = (np.median([r[k] for r in res]) for k in (0, 1, 2))
    print(
        f'W 0.35, 300 judgements, {len(res)} runs: median |err log2 D| {err:.3f} (x{2**err:.2f}), rank rho {rho:.3f}, 95 % band covers {cover:.2f}, judgements used {np.median([r[3] for r in res]):.0f}'
    )
    bad += not (err < 0.35 and rho > 0.88)
    rng = np.random.default_rng(0)
    z = rng.standard_normal((200, 200)) * 10.0
    s = pairs.wiener_shrink(z, 0.0, 100.0)
    print('shrink on pure noise: sd out/in %.3f' % (s[8:-8, 8:-8].std() / z[8:-8, 8:-8].std()))
    bad += not (s[8:-8, 8:-8].std() < 0.6 * z[8:-8, 8:-8].std())
    r2 = np.random.default_rng(1)
    xa = 500.0 + np.sqrt(0.5 * 500 + 4.0) * r2.standard_normal((300, 300))
    xb = 500.0 + np.sqrt(2.0 * 500 + 30.0) * r2.standard_normal((300, 300))
    a = pairs.equalise_to(xa, (0.5, 4.0), 500.0, (2.0, 30.0), r2)
    b = pairs.equalise_to(xb, (2.0, 30.0), 500.0, (2.0, 30.0), r2)
    ab = (2.0, 30.0)
    va, vb = a.var(), b.var()
    print(
        f'equalise: var A {va:.0f}, var B {vb:.0f} (A started at {0.5 * 500 + 4:.0f}, target {ab[0] * 500 + ab[1]:.0f})'
    )
    bad += not (abs(va - vb) < 0.1 * vb)
    bad += check_registration()
    bad += check_pacing()
    bad += check_motion()
    print('FAIL' if bad else 'OK')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
