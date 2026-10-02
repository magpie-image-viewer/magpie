#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare Servo AF settings on bird-sim2.html stills (af_bird.py output), per takeoff, with bootstrap CIs.

usage: python3 core/af_sim2.py DIR/bird_frames.csv [MORE.csv ...] [--from R52_0001] [--to R52_9999]

Erratic mode (types wander / zigzag / stop-go / dart / hover), per series:
  on bird      share of flight stills (whole bird on screen) with the AF box on the bird
  first loss   ms after takeoff of the first still with the box off the bird (4000 = never)
  frozen       share of takeoffs where the box froze, and when
  box lag      median ms the box trails the head (not frozen)
  in focus     share of flight stills with the head inside the depth of field
               (all stills, and only those with the box on the bird)
  depth lag    median focus error along the direction of travel in depth, in DOF/2 units,
               while the box is on the bird: - = focus trails the bird, + = focus ahead
  reversals    turns in depth (the bird switches between approaching and receding by at
               least 1 DOF): in focus 0-150 / 150-300 / 300-500 ms after the turn, and ms
               until focus stays on the bird (box on the bird; 600 = not before the next
               turn or 600 ms)
  hover        in focus while the bird is stopped or hovering in the air
Hold mode (AF 'saturation'), per series and hold time (s perched before takeoff):
  perched      in focus and box on bird in the last 500 ms before takeoff (pre-capture stills)
  first loss, box lag 100-200 ms, in focus 0-300 ms, first soft (ms) after takeoff
Series are the Servo settings plus 'mirrored' for flipped pages. Series means average
over takeoffs; the types are listed separately so a lopsided mix can be spotted.
"""

import argparse, collections, csv
import numpy as np

TYPES = {11: 'wander', 12: 'zigzag', 13: 'stop-go', 14: 'dart', 15: 'hover', 16: 'straight'}


def f(r, k):
    v = r.get(k)
    return float(v) if v not in (None, '') else None


def on(r):
    return (f(r, 'af_overlap') or 0) >= 0.25


def infocus(r):
    e = f(r, 'focus_err_dof')
    return None if e is None else abs(e) <= 1


def series(r):
    s = r['setting'].split(' | ')[0]
    return s + (' mirrored' if r.get('mirror') == '1' else '')


def boot(vals, n=4000, seed=1):
    v = np.array([x for x in vals if x is not None and not np.isnan(x)], float)
    if len(v) < 2:
        return np.nan, np.nan, np.nan
    rng = np.random.default_rng(seed)
    m = [rng.choice(v, len(v)).mean() for _ in range(n)]
    return v.mean(), np.percentile(m, 2.5), np.percentile(m, 97.5)


def mean(v):
    v = [x for x in v if x is not None]
    return float(np.mean(v)) if v else None


def reversals(seq, dof):
    """Times (ms) where the head's distance turns round by at least one depth of field
    (hysteresis on the extremes), with the new direction (+1 = now receding)."""
    t = np.array([int(r['t_ms']) for r in seq], float)
    z = np.array([f(r, 'z_head_mm') for r in seq], float)
    out, ext, d = [], 0, 0
    for i in range(1, len(z)):
        if d == 0:
            if abs(z[i] - z[0]) >= dof:
                d, ext = (1 if z[i] > z[0] else -1), i
        elif d * (z[i] - z[ext]) > 0:
            ext = i
        elif d * (z[ext] - z[i]) >= dof:
            out.append((t[ext], -d))
            d, ext = -d, i
    return out


def takeoff_stats(seq):
    t = lambda r: int(r['t_ms'])
    fl = [r for r in seq if t(r) >= 0 and r.get('bird_in') == '1']
    x = dict(sc=int(seq[0]['scen']), n=len(fl))
    x['on'] = mean([on(r) for r in fl])
    x['first'] = next((t(r) for r in fl if not on(r)), 4000)
    x['frz'] = next((t(r) for r in fl if r.get('af_frozen') == '1'), None)
    lags = [f(r, 'af_lag_ms') for r in fl if t(r) >= 100 and f(r, 'af_lag_ms') is not None]
    x['lag'] = float(np.median(lags)) if lags else None
    fz = [r for r in fl if infocus(r) is not None]
    x['if_all'] = mean([infocus(r) for r in fz])
    x['if_on'] = mean([infocus(r) for r in fz if on(r) and r.get('af_frozen') != '1'])
    x['if_hover'] = mean([infocus(r) for r in fz if r.get('hover') == '1'])
    # depth lag along the direction of travel (box on the bird, not frozen)
    zs = [r for r in fl if f(r, 'z_head_mm') is not None]
    dl = []
    for i in range(1, len(zs) - 1):
        r = zs[i]
        if not on(r) or r.get('af_frozen') == '1' or f(r, 'focus_err_dof') is None:
            continue
        dz = f(zs[i + 1], 'z_head_mm') - f(zs[i - 1], 'z_head_mm')
        dt = (t(zs[i + 1]) - t(zs[i - 1])) / 1000
        if dt > 0 and abs(dz / dt) > 50:  # moving in depth faster than 50 mm/s
            dl.append(np.sign(dz) * f(r, 'focus_err_dof'))
    x['dlag'] = float(np.median(dl)) if dl else None
    # reversals in depth
    dof = np.median([f(r, 'dof_mm') for r in fz if f(r, 'dof_mm')] or [np.nan])
    win = {k: [] for k in ('r0', 'r1', 'r2')}
    rec = []
    if zs and not np.isnan(dof):
        revs = [tr for tr, _ in reversals(zs, dof)]
        for j, tr in enumerate(revs):
            for k, (lo, hi) in zip(('r0', 'r1', 'r2'), ((0, 150), (150, 300), (300, 500))):
                win[k] += [infocus(r) for r in fz if lo <= t(r) - tr < hi and on(r)]
            # settled: ms from the turn until focus stays on the bird (up to the next turn or 600 ms)
            end = min(tr + 600, revs[j + 1] if j + 1 < len(revs) else tr + 600)
            after = [r for r in fz if tr <= t(r) < end and on(r) and r.get('af_frozen') != '1']
            if len(after) >= 3:
                outs = [t(r) for r in after if not infocus(r)]
                rec.append(600 if outs and outs[-1] == t(after[-1]) else (outs[-1] - tr + 33 if outs else 0))
    x.update({k: mean(v) for k, v in win.items()})
    x['rec'] = float(np.median(rec)) if rec else None
    x['nrev'] = len(rec)
    # hold mode
    pre = [r for r in seq if -500 <= t(r) < 0 and r.get('bird_in') == '1']
    x['held'] = max((int(r['held_s']) for r in seq if r.get('held_s') not in (None, '')), default=None)
    x['pre_on'] = mean([on(r) for r in pre])
    x['pre_if'] = mean([infocus(r) for r in pre if infocus(r) is not None])
    lg = [f(r, 'af_lag_ms') for r in fl if 100 <= t(r) < 200 and f(r, 'af_lag_ms') is not None]
    x['lag12'] = float(np.median(lg)) if lg else None
    x['if03'] = mean([infocus(r) for r in fz if t(r) < 300])
    x['soft'] = next((t(r) for r in fz if not infocus(r)), 4000)
    return x


def fmt(v, pct=False, w=6):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return '-'.rjust(w)
    return (f'{v:.0%}' if pct else f'{v:.0f}').rjust(w)


def ci(vals, pct=False):
    m, lo, hi = boot(vals)
    if np.isnan(m):
        return fmt(None, w=16)
    return (f'{m:.0%} [{lo:.0%}-{hi:.0%}]' if pct else f'{m:.0f} [{lo:.0f}-{hi:.0f}]').rjust(16)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('csv', nargs='+')
    ap.add_argument('--from', dest='first')
    ap.add_argument('--to', dest='last')
    a = ap.parse_args()
    rows = [
        dict(r, _src=p)
        for p in a.csv
        for r in csv.DictReader(open(p, encoding='utf-8'))
        if r.get('status') == 'ok' and r.get('code_fmt') == '5'
    ]
    stem = lambda r: r['file'].split('.')[0]
    rows = [r for r in rows if (not a.first or stem(r) >= a.first) and (not a.last or stem(r) <= a.last)]
    if not rows:
        raise SystemExit('no bird-sim2 stills (code_fmt 5)')
    tks = collections.defaultdict(list)
    for r in rows:
        tks[(series(r), r['_src'], r['takeoff'], r.get('hold_mode'))].append(r)
    stats = collections.defaultdict(list)
    for (s, _, _, hm), seq in tks.items():
        seq.sort(key=lambda r: int(r['t_ms']))
        stats[(hm, s)].append(takeoff_stats(seq))

    er = {s: v for (hm, s), v in stats.items() if hm == '0'}
    if er:
        print('ERRATIC FLIGHT (per takeoff means, 95% bootstrap)')
        print(
            f"{'series':34} {'n':>3} {'types':>16} {'box on bird':>16} {'first loss ms':>16} {'frozen':>7} {'at ms':>6} {'box lag':>7}"
        )
        for s in sorted(er):
            v = er[s]
            ty = collections.Counter(TYPES.get(x['sc'], x['sc'])[0] for x in v)
            fz = [x['frz'] for x in v if x['frz'] is not None]
            print(
                f"{s:34} {len(v):3d} {' '.join(f'{k}{n}' for k, n in sorted(ty.items())):>16} {ci([x['on'] for x in v], True)} "
                f"{ci([x['first'] for x in v])} {len(fz) / len(v):7.0%} {fmt(np.median(fz) if fz else None)} "
                f"{fmt(np.median([x['lag'] for x in v if x['lag'] is not None] or [np.nan]), w=7)}"
            )
        print(
            f"\n{'focus':34} {'in focus, all':>16} {'box on bird':>16} {'depth lag':>9} {'rev':>4} "
            f"{'0-150':>6} {'150-300':>7} {'300-500':>7} {'back ms':>7} {'hover':>6}"
        )
        for s in sorted(er):
            v = er[s]
            dl = [x['dlag'] for x in v if x['dlag'] is not None]
            print(
                f"{s:34} {ci([x['if_all'] for x in v], True)} {ci([x['if_on'] for x in v], True)} "
                f"{(f'{np.median(dl):+.2f}' if dl else '-'):>9} {sum(x['nrev'] for x in v):4d} "
                f"{fmt(mean([x['r0'] for x in v]), True)} {fmt(mean([x['r1'] for x in v]), True, 7)} "
                f"{fmt(mean([x['r2'] for x in v]), True, 7)} "
                f"{fmt(np.median([x['rec'] for x in v if x['rec'] is not None] or [np.nan]), w=7)} "
                f"{fmt(mean([x['if_hover'] for x in v]), True)}"
            )
        print('\nin focus (box on bird) by flight type')
        tys = sorted({x['sc'] for v in er.values() for x in v})
        print(f"{'':34} " + ' '.join(f'{TYPES.get(t, t):>9}' for t in tys))
        for s in sorted(er):
            print(f"{s:34} " + ' '.join(fmt(mean([x['if_on'] for x in er[s] if x['sc'] == t]), True, 9) for t in tys))

    ho = {s: v for (hm, s), v in stats.items() if hm == '1'}
    if ho:
        print('\nHOLD MODE (s perched before takeoff)')
        print(
            f"{'series':34} {'held s':>6} {'n':>3} {'perched: on bird':>16} {'in focus':>9} {'first loss ms':>16} "
            f"{'lag 100-200':>11} {'in focus 0-300':>16} {'first soft ms':>16}"
        )
        for s in sorted(ho):
            groups = collections.defaultdict(list)
            for x in ho[s]:
                groups[5 * round((x['held'] or 0) / 5)].append(x)
            for h in sorted(groups):
                v = groups[h]
                print(
                    f"{s:34} {h:6d} {len(v):3d} {fmt(mean([x['pre_on'] for x in v]), True, 16)} "
                    f"{fmt(mean([x['pre_if'] for x in v]), True, 9)} {ci([x['first'] for x in v])} "
                    f"{fmt(np.median([x['lag12'] for x in v if x['lag12'] is not None] or [np.nan]), w=11)} "
                    f"{ci([x['if03'] for x in v], True)} {ci([x['soft'] for x in v])}"
                )


if __name__ == '__main__':
    main()
