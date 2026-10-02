#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare Servo AF settings from af_bird.py output, per takeoff, with bootstrap CIs.

usage: python3 core/af_compare.py PREFIX_frames.csv [MORE_frames.csv ...] [--from R52_4860] [--to R52_6525] [--scene3] [--depth] [--twig-occl 0.4]

Per takeoff:
  first loss  ms after takeoff of the first still (whole bird on screen) with
              < 25% of the AF box on the bird (600 if it never happened)
  lag         median ms the box trails the head, 100-200 and 200-300 ms windows
              (frozen boxes excluded)
  frozen      box stopped moving where the camera lost the bird, and when
  speed       on-screen speed setting, fitted from the flight path
  bird2       box on the second bird at any time after takeoff (and while the
              main bird is still on screen)
  depth pages (turned monitor) also:
  first soft  ms after takeoff of the first still with the bird's head outside
              the depth of field (600 if never)
  in focus    share of stills 0-300 ms with the head within the depth of field
  focus lag   median ms the focus distance trails the bird, 100-300 ms
  twigs (when on): per crossing that starts with the box on the bird, share of
              stills with the box on the bird while it is behind a twig (--twig-occl), box on
              the bird at the first clear still, and if not, ms until it is back (600 = never)
Series means balance the five takeoff types (mean of per-type means).
--scene3 keeps only stills of the flat 3-row scene, --depth only the turned-monitor scene.
"""

import argparse, collections, csv
import numpy as np


def f(r, k):
    v = r.get(k)
    return float(v) if v not in (None, '') else None


def takeoffs(rows, twig_thr=0.0):
    tks = collections.defaultdict(list)
    for r in rows:
        tks[(r['setting'].split(' | ')[0], r['_src'], r['takeoff'])].append(r)
    out = []
    for (s, _, _), seq in tks.items():
        seq.sort(key=lambda r: int(r['t_ms']))
        t = lambda r: int(r['t_ms'])
        first = next(
            (t(r) for r in seq if t(r) >= 0 and r.get('bird_in') == '1' and (f(r, 'af_overlap') or 0) < 0.25), 600
        )
        off_main = lambda r: (f(r, 'af_overlap2') or 0) >= 0.25 and (f(r, 'af_overlap') or 0) < 0.25
        lag = lambda lo, hi: [f(r, 'af_lag_ms') for r in seq if lo <= t(r) < hi and f(r, 'af_lag_ms') is not None]
        l1, l2 = lag(100, 200), lag(200, 300)
        out.append(
            dict(
                s=s,
                sc=int(seq[0]['scen']),
                first=first,
                lag12=np.median(l1) if l1 else np.nan,
                lag23=np.median(l2) if l2 else np.nan,
                b2=any(t(r) >= 0 and off_main(r) for r in seq),
                b2in=any(t(r) >= 0 and r.get('bird_in') == '1' and off_main(r) for r in seq),
                pre=bool(any(t(r) < 0 for r in seq)),
                frz=next((t(r) for r in seq if r.get('af_frozen') == '1'), 600),
                speed=max((f(r, 'speed') or 0) for r in seq),
            )
        )
        fz = [r for r in seq if f(r, 'focus_err_dof') is not None and r.get('bird_in') == '1']
        infoc = [abs(f(r, 'focus_err_dof')) <= 1 for r in fz if 0 <= t(r) < 300]
        fl = [f(r, 'focus_lag_ms') for r in seq if 100 <= t(r) < 300 and f(r, 'focus_lag_ms') is not None]
        out[-1].update(
            depth=bool(fz),
            soft=next((t(r) for r in fz if t(r) >= 0 and abs(f(r, 'focus_err_dof')) > 1), 600),
            infocus=np.mean(infoc) if infoc else np.nan,
            flag=np.median(fl) if fl else np.nan,
        )
        out[-1].update(twig_crossings(seq, twig_thr))
    return out


def twig_crossings(seq, thr=0.0):
    # twig crossings (runs of stills with more than thr of the bird behind a twig) that start with the box on the bird:
    # kept = box on the bird at the first clear still after the twig; back = ms from clearing to box on bird
    on = lambda r: (f(r, 'af_overlap') or 0) >= 0.25
    occ = lambda r: (f(r, 'occl') or 0) > thr
    t = lambda r: int(r['t_ms'])
    seq = [r for r in seq if t(r) >= 0 and r.get('bird_in') == '1']
    n = kept = 0
    back = []
    during = []
    i = 0
    while i < len(seq):
        if not occ(seq[i]):
            i += 1
            continue
        j = i
        while j < len(seq) and occ(seq[j]):
            j += 1
        if i > 0 and on(seq[i - 1]) and j < len(seq):
            n += 1
            during += [on(r) for r in seq[i:j]]
            kept += on(seq[j])
            if not on(seq[j]):  # lost to the twig: ms until the box is back on the bird (600 = never)
                back.append(next((t(r) - t(seq[j]) for r in seq[j:] if on(r)), 600))
        i = j
    return dict(tw_n=n, tw_kept=kept, tw_during=during, tw_back=back)


def balanced(tk, key, rng=None):
    per = collections.defaultdict(list)
    for x in tk:
        if not np.isnan(x[key]):
            per[x['sc']].append(x[key])
    return np.mean([np.mean(v) for v in per.values()]) if per else np.nan


def boot(tk, key, n=3000, seed=1):
    # resample whole takeoffs (not within type: with 1-2 per type that has no spread)
    rng = np.random.default_rng(seed)
    ms = [balanced(list(rng.choice(tk, len(tk))), key) for _ in range(n)]
    return np.nanpercentile(ms, 2.5), np.nanpercentile(ms, 97.5)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('csv', nargs='+')
    ap.add_argument('--from', dest='first')
    ap.add_argument('--to', dest='last')
    ap.add_argument('--scene3', action='store_true')
    ap.add_argument('--depth', action='store_true')
    ap.add_argument(
        '--twig-occl',
        type=float,
        default=0.0,
        help='share of the bird hidden that counts as behind a twig (0 = any; 0.4 for the old flat layout, whose twigs cover the path)',
    )
    a = ap.parse_args()
    rows = [
        dict(r, _src=p) for p in a.csv for r in csv.DictReader(open(p, encoding='utf-8')) if r.get('status') == 'ok'
    ]
    stem = lambda r: r['file'].split('.')[0]
    rows = [r for r in rows if (not a.first or stem(r) >= a.first) and (not a.last or stem(r) <= a.last)]
    if a.scene3:
        rows = [r for r in rows if r.get('code_fmt') == '3']
    if a.depth:
        rows = [r for r in rows if r.get('code_fmt') == '4']
    tk = takeoffs(rows, a.twig_occl)
    print(
        f"{'series':28} {'n':>3} {'first loss ms [95%]':>22} {'lag 100-200':>11} {'lag 200-300':>11} {'bird2':>9} {'in frame':>9}"
        f" {'frozen':>7} {'at ms':>6} {'speed':>6}"
    )
    for s in sorted({x['s'] for x in tk}, key=lambda s: -balanced([x for x in tk if x['s'] == s], 'first')):
        v = [x for x in tk if x['s'] == s]
        lo, hi = boot(v, 'first')
        print(
            f"{s:28} {len(v):3d} {balanced(v, 'first'):8.0f} [{lo:4.0f}-{hi:4.0f}]    {balanced(v, 'lag12'):11.0f} "
            f"{balanced(v, 'lag23'):11.0f} {sum(x['b2'] for x in v):4d} {sum(x['b2'] for x in v) / len(v):4.0%} "
            f"{sum(x['b2in'] for x in v):4d}  {np.mean([x['frz'] < 600 for x in v]):6.0%} "
            f"{np.median([x['frz'] for x in v if x['frz'] < 600] or [np.nan]):6.0f} "
            f"{np.median([x['speed'] for x in v if x['speed']] or [np.nan]):6.2f}"
        )
    dp = [x for x in tk if x['depth']]
    if dp:
        print(
            f"\n{'focus (turned monitor)':28} {'n':>3} {'first soft ms [95%]':>22} {'in focus 0-300':>14} {'focus lag':>9}"
        )
        for s in sorted({x['s'] for x in dp}, key=lambda s: -balanced([x for x in dp if x['s'] == s], 'soft')):
            v = [x for x in dp if x['s'] == s]
            lo, hi = boot(v, 'soft')
            print(
                f"{s:28} {len(v):3d} {balanced(v, 'soft'):8.0f} [{lo:4.0f}-{hi:4.0f}]    {balanced(v, 'infocus'):14.0%} "
                f"{balanced(v, 'flag'):9.0f}"
            )
    tw = [x for x in tk if x['tw_n']]
    if tw:
        print(
            f"\n{'twigs':28} {'takeoffs':>8} {'crossings':>9} {'box on bird at twig':>19} {'on bird right after':>19} {'if lost, back ms':>16}"
        )
        for s in sorted({x['s'] for x in tw}):
            v = [x for x in tw if x['s'] == s]
            n = sum(x['tw_n'] for x in v)
            d = sum((x['tw_during'] for x in v), [])
            b = sum((x['tw_back'] for x in v), [])
            print(
                f"{s:28} {len(v):8d} {n:9d} {np.mean(d):19.0%} {sum(x['tw_kept'] for x in v) / n:19.0%} "
                f"{np.median(b) if b else np.nan:16.0f}"
            )


if __name__ == '__main__':
    main()
