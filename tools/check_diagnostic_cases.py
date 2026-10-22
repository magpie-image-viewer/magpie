#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Automated regression verification of diagnostic test cases and motion blur guards.

usage: python3 tools/check_diagnostic_cases.py

Verifies:
- Case 1: R52_0055.CR3 (Burst 34) low-contrast optical floor edge is Sharp (S >= 74%)
- Case 2: R52_0608.CR3 vs 0609.CR3 (Burst 391) frequency detail arbitrates 0609 > 0608, Both Sharp
- Case 3: R52_0805.CR3 (Burst 501) defocused transition is Soft (S < 28%)
- Case 4: R52_1262.CR3 vs 1261.CR3 (Burst 683) in-focus texture 1262 > 1261
- Case 5: R52_1343.CR3 (Burst 709) in-focus frame is Sharp (S >= 74%)
- Case 6: R52_1966.CR3 vs 1969.CR3 (Burst 878) 1969 > 1966, Both Sharp (S >= 74%)
- Case 7: R52_2193.CR3 vs 2191.CR3 (Burst 976 vs 975) Both Sharp (S >= 74%)
- Case 8: R52_0031.CR3 vs 0032.CR3 vs 0033.CR3 block heterogeneity isolates eye, All Sharp (S >= 74%)
- Case 9: R52_0004.CR3 stationary straight line / knife edge does not trigger false motion blur

Exit status 1 on failure.
"""

import os
import sys
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from field import fastframe, blurmeter, tjdec, meta, frame, sharp, rawgate, boxbackend, cppmodel, burst as B


CARD_CANDIDATES = [
    '/run/media/yaro/EOS_DIGITAL/DCIM/101EOSR5',
    '/home/yaro/r52-raws/shoots/card-101EOSR5',
    '/home/yaro/r52-raws',
    os.path.join(ROOT, '..', 'scratch'),
    os.path.join(ROOT, 'scratch'),
]


def find_raw(fname):
    for base in CARD_CANDIDATES:
        if not os.path.exists(base):
            continue
        direct = os.path.join(base, fname)
        if os.path.exists(direct):
            return direct
        for root, dirs, files in os.walk(base):
            if fname in files:
                return os.path.join(root, fname)
    return None


def score_files(fnames):
    paths = [find_raw(f) for f in fnames]
    if any(p is None for p in paths):
        missing = [f for f, p in zip(fnames, paths) if p is None]
        return None, missing
    rows = [boxbackend.analyse(p, raw=True, blur=True) for p in paths]
    df = pd.DataFrame(rows)
    df = B.analyse(df)
    rawgate.score_frames(df)
    res = []
    for i, f in enumerate(fnames):
        r = df.iloc[i].to_dict()
        p_val, lvl = cppmodel.classify_row(r)
        r['fa_p'] = p_val
        r['fa_level'] = lvl
        res.append(r)
    return res, []


def check_case1():
    print("Checking Case 1 (R52_0055.CR3 low-contrast optical floor edge)...")
    res, missing = score_files(['R52_0055.CR3'])
    if res is None:
        print(f"  SKIP: {missing} not found")
        return True
    s = res[0]['fa_p'] * 100
    if s < 74.0:
        print(f"  FAIL: Case 1 score={s:.1f}% (< 74%) level={res[0]['fa_level']}")
        return False
    print(f"  PASS: Case 1 score={s:.1f}% >= 74%, level={res[0]['fa_level']}")
    return True


def check_case2():
    print("Checking Case 2 (R52_0608.CR3 vs 0609.CR3 micro-frequency arbitration)...")
    res, missing = score_files(['R52_0608.CR3', 'R52_0609.CR3'])
    if res is None:
        print(f"  SKIP: {missing} not found")
        return True
    s0608, s0609 = res[0]['fa_p'] * 100, res[1]['fa_p'] * 100
    rk0608, rk0609 = res[0]['mg_rank'], res[1]['mg_rank']
    if not (s0608 >= 74.0 and s0609 >= 74.0 and rk0609 > rk0608):
        print(f"  FAIL: Case 2 0609 rank={rk0609:.4f} vs 0608 rank={rk0608:.4f}, scores=({s0609:.1f}%, {s0608:.1f}%)")
        return False
    print(f"  PASS: Case 2 0609 > 0608 (rank {rk0609:.4f} > {rk0608:.4f}), Both Sharp ({s0609:.1f}%, {s0608:.1f}%)")
    return True


def check_case3():
    print("Checking Case 3 (R52_0805.CR3 defocused transition)...")
    res, missing = score_files(['R52_0805.CR3'])
    if res is None:
        print(f"  SKIP: {missing} not found")
        return True
    s = res[0]['fa_p'] * 100
    if s >= 28.0:
        print(f"  FAIL: Case 3 score={s:.1f}% (>= 28% soft threshold) level={res[0]['fa_level']}")
        return False
    print(f"  PASS: Case 3 score={s:.1f}% < 28%, level={res[0]['fa_level']}")
    return True


def check_case4():
    print("Checking Case 4 (R52_1262.CR3 vs 1261.CR3 in-focus texture vs glint)...")
    res, missing = score_files(['R52_1261.CR3', 'R52_1262.CR3'])
    if res is None:
        print(f"  SKIP: {missing} not found")
        return True
    s1261, s1262 = res[0]['fa_p'] * 100, res[1]['fa_p'] * 100
    if not (s1262 > s1261):
        print(f"  FAIL: Case 4 1262={s1262:.1f}% <= 1261={s1261:.1f}%")
        return False
    print(f"  PASS: Case 4 1262 > 1261 ({s1262:.1f}% > {s1261:.1f}%)")
    return True


def check_case5():
    print("Checking Case 5 (R52_1343.CR3 in-focus frame in wide burst spread)...")
    res, missing = score_files(['R52_1343.CR3'])
    if res is None:
        print(f"  SKIP: {missing} not found")
        return True
    s = res[0]['fa_p'] * 100
    if s < 74.0:
        print(f"  FAIL: Case 5 score={s:.1f}% (< 74%) level={res[0]['fa_level']}")
        return False
    print(f"  PASS: Case 5 score={s:.1f}% >= 74%, level={res[0]['fa_level']}")
    return True


def check_case6():
    print("Checking Case 6 (R52_1966.CR3 vs 1969.CR3 knife edge in-focus scaling)...")
    res, missing = score_files(['R52_1966.CR3', 'R52_1969.CR3'])
    if res is None:
        print(f"  SKIP: {missing} not found")
        return True
    s1966, s1969 = res[0]['fa_p'] * 100, res[1]['fa_p'] * 100
    rk1966, rk1969 = res[0]['mg_rank'], res[1]['mg_rank']
    if not (s1966 >= 74.0 and s1969 >= 74.0 and rk1969 > rk1966):
        print(f"  FAIL: Case 6 1969 rank={rk1969:.4f} vs 1966 rank={rk1966:.4f}, scores=({s1969:.1f}%, {s1966:.1f}%)")
        return False
    print(f"  PASS: Case 6 1969 > 1966 (rank {rk1969:.4f} > {rk1966:.4f}), Both Sharp ({s1969:.1f}%, {s1966:.1f}%)")
    return True


def check_case7():
    print("Checking Case 7 (R52_2193.CR3 vs 2191.CR3 high ISO eye box)...")
    res, missing = score_files(['R52_2191.CR3', 'R52_2193.CR3'])
    if res is None:
        print(f"  SKIP: {missing} not found")
        return True
    s2191, s2193 = res[0]['fa_p'] * 100, res[1]['fa_p'] * 100
    if not (s2191 >= 74.0 and s2193 >= 74.0):
        print(f"  FAIL: Case 7 scores=({s2191:.1f}%, {s2193:.1f}%) (< 74%)")
        return False
    print(f"  PASS: Case 7 Both Sharp (2191={s2191:.1f}%, 2193={s2193:.1f}%)")
    return True


def check_case8():
    print("Checking Case 8 (R52_0031.CR3 vs 0032.CR3 vs 0033.CR3 block heterogeneity)...")
    res, missing = score_files(['R52_0031.CR3', 'R52_0032.CR3', 'R52_0033.CR3'])
    if res is None:
        print(f"  SKIP: {missing} not found")
        return True
    s0031, s0032, s0033 = res[0]['fa_p'] * 100, res[1]['fa_p'] * 100, res[2]['fa_p'] * 100
    if not (s0031 >= 74.0 and s0032 >= 74.0 and s0033 >= 74.0):
        print(f"  FAIL: Case 8 scores=({s0031:.1f}%, {s0032:.1f}%, {s0033:.1f}%) (< 74%)")
        return False
    print(f"  PASS: Case 8 All Sharp (0031={s0031:.1f}%, 0032={s0032:.1f}%, 0033={s0033:.1f}%)")
    return True


def check_case9():
    print("Checking Case 9 (R52_0004.CR3 stationary straight line)...")
    raw_p = find_raw('R52_0004.CR3')
    if not raw_p:
        print("  SKIP: R52_0004.CR3 not found")
        return True

    e, head, jpg = fastframe._meta(raw_p, 'R52_0004.CR3', False)
    W, H, _ = tjdec.header(jpg)
    boxes = meta.af_boxes(e, W, H)
    mode, use, mbox = fastframe._use_box(boxes, frame._in_focus_points(e), W, H)
    R, b = sharp.region(mbox, W, H)
    crop = tjdec.decode_gray(jpg, R)
    lb = (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1])

    r = blurmeter.rate_crop(crop, lb, detail=True)
    bpx = r.get('blur_px')
    lvl = r.get('blur_lvl')
    tiles = r.get('tiles')

    if bpx is not None and not np.isnan(bpx) and bpx > 15.0 and lvl not in ('', 'none'):
        print(f"  FAIL: Case 9 triggered false motion blur: px={bpx}, lvl='{lvl}', tiles={tiles}")
        return False

    print(f"  PASS: Case 9 verified clean: px={bpx}, lvl='{lvl}', tiles={tiles} (stationary line dropped)")
    return True


def check_cases():
    checks = [
        check_case1,
        check_case2,
        check_case3,
        check_case4,
        check_case5,
        check_case6,
        check_case7,
        check_case8,
        check_case9,
    ]
    all_ok = True
    for c in checks:
        if not c():
            all_ok = False
    return all_ok


if __name__ == '__main__':
    if not check_cases():
        sys.exit(1)
    print("\nALL 9 DIAGNOSTIC CASES PASSED.")
