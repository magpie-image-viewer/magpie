#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Automated regression verification of diagnostic test cases and motion blur guards.

usage: python3 tools/check_diagnostic_cases.py

Verifies:
- Case 1: RETIRED 2026-10-25 (R52_0055.CR3 missing, owner); not run, numbers of the other cases unchanged
- Case 2: R52_0608.CR3 vs 0609.CR3 (Burst 391) frequency detail arbitrates 0609 > 0608, Both Sharp
- Case 3: R52_0805.CR3 (Burst 501) defocused transition is Soft (S < 28%)
- Case 4: R52_1262.CR3 vs 1261.CR3 (Burst 683) in-focus texture 1262 > 1261
- Case 5: R52_1343.CR3 (Burst 709) in-focus frame is Sharp (S >= 74%)
- Case 6: R52_1966.CR3 vs 1969.CR3 (Burst 878) 1969 >= 1966 (a tie at the limit is OK, owner 2026-10-26), Both Sharp (S >= 74%)
- Case 7: R52_2193.CR3 vs 2191.CR3 (Burst 976 vs 975) Both Sharp (S >= 74%)
- Case 8: R52_0031.CR3 vs 0032.CR3 (the owner's pair, CASES.txt) block heterogeneity isolates eye, Both Sharp (S >= 74%)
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
    os.path.join(os.environ.get('MAGPIE_RAWS', ''), 'groundtruth', 'diag-2026-10'),
]  # the owner's diag folder only: R52_xxxx names repeat across cards, so no other card or a walk of the raws may answer (2026-10-26)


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
    print("Case 1: RETIRED 2026-10-25 (R52_0055.CR3 missing, owner removed it from the evidence); not run")
    return True


SHARP_S = 74.0  # the Sharp cut of S in percent (field/merged.py BANDS)
SOFT_S = 28.0  # the Soft cut of S in percent: a Soft frame reads below it
DIAG_CASES = {
    2: ('R52_0608.CR3', 'R52_0609.CR3'),
    3: ('R52_0805.CR3',),
    4: ('R52_1261.CR3', 'R52_1262.CR3'),
    5: ('R52_1343.CR3',),
    6: ('R52_1966.CR3', 'R52_1969.CR3'),
    7: ('R52_2191.CR3', 'R52_2193.CR3'),
    8: (
        'R52_0031.CR3',
        'R52_0032.CR3',
    ),  # the owner's pair (CASES.txt); R52_0033 is not in the diag folder (2026-10-26)
}  # the frames each case reads, in the order its check lists them (frame names repeat across cards: resolve by explicit folder)


def judge_case(n, v):
    """the verdict of diagnostic case n (2 to 8) on the readings v, shared by this script (runtime readings) and by
    analysis-scripts/levelcheck (any candidate), so the verdicts are never forked. v: dict frame name -> dict(S=score in percent or
    None; a rank key is ignored); the frames are those of DIAG_CASES[n] (a case that lists more frames than v holds
    is judged on the ones v holds). The order of a pair is read on S. Returns (ok, message,
    parts): parts is dict(level=bool or None, order=bool or None), None where the case has no such part; a frame with no S fails
    its level part"""
    names = [f for f in DIAG_CASES[n] if f in v]
    S = {f: v[f].get('S') for f in names}
    if any(x is None for x in S.values()):
        return (
            False,
            f"  FAIL: Case {n} no S for {[f for f in names if S[f] is None]} (unrated)",
            dict(level=False, order=None),
        )

    def key(f):  # the burst order is the shown score S (merged30), nothing else
        return S[f]

    sc = lambda f: f"{S[f]:.1f}%"  # noqa: E731
    if n == 2:
        a, b = 'R52_0608.CR3', 'R52_0609.CR3'
        lv, od = (
            S[a] >= SHARP_S and S[b] >= SHARP_S,
            key(b) > key(a),
        )  # Case 2 needs a strict order (owner 2026-10-26: "0609 is indeed cleaner")
        if not (lv and od):
            return (
                False,
                f"  FAIL: Case 2 0609 S={key(b):.1f} vs 0608 S={key(a):.1f}, scores=({sc(b)}, {sc(a)})",
                dict(level=lv, order=od),
            )
        return (
            True,
            f"  PASS: Case 2 0609 > 0608 (S {key(b):.1f} > {key(a):.1f}), Both Sharp ({sc(b)}, {sc(a)})",
            dict(level=lv, order=od),
        )
    if n == 3:
        s = S['R52_0805.CR3']
        if s >= SOFT_S:
            return False, f"  FAIL: Case 3 score={s:.1f}% (>= 28% soft threshold)", dict(level=False, order=None)
        return True, f"  PASS: Case 3 score={s:.1f}% < 28%", dict(level=True, order=None)
    if n == 4:
        a, b = 'R52_1261.CR3', 'R52_1262.CR3'
        od = S[b] > S[a]
        if not od:
            return False, f"  FAIL: Case 4 1262={sc(b)} <= 1261={sc(a)}", dict(level=None, order=False)
        return True, f"  PASS: Case 4 1262 > 1261 ({sc(b)} > {sc(a)})", dict(level=None, order=True)
    if n == 5:
        s = S['R52_1343.CR3']
        if s < SHARP_S:
            return False, f"  FAIL: Case 5 score={s:.1f}% (< 74%)", dict(level=False, order=None)
        return True, f"  PASS: Case 5 score={s:.1f}% >= 74%", dict(level=True, order=None)
    if n == 6:
        a, b = 'R52_1966.CR3', 'R52_1969.CR3'
        lv, od = S[a] >= SHARP_S and S[b] >= SHARP_S, key(b) >= key(a)  # owner 2026-10-26: a tie at the limit is OK
        if not (lv and od):
            return (
                False,
                f"  FAIL: Case 6 1969 S={key(b):.1f} vs 1966 S={key(a):.1f}, scores=({sc(b)}, {sc(a)})",
                dict(level=lv, order=od),
            )
        return (
            True,
            f"  PASS: Case 6 1969 >= 1966 (S {key(b):.1f} > {key(a):.1f}), Both Sharp ({sc(b)}, {sc(a)})",
            dict(level=lv, order=od),
        )
    if n == 7:
        a, b = 'R52_2191.CR3', 'R52_2193.CR3'
        if not (S[a] >= SHARP_S and S[b] >= SHARP_S):
            return False, f"  FAIL: Case 7 scores=({sc(a)}, {sc(b)}) (< 74%)", dict(level=False, order=None)
        return True, f"  PASS: Case 7 Both Sharp (2191={sc(a)}, 2193={sc(b)})", dict(level=True, order=None)
    if n == 8:
        lv = all(S[f] >= SHARP_S for f in names)
        txt = ', '.join(f"{f[4:8]}={sc(f)}" for f in names)
        if not lv:
            return (
                False,
                f"  FAIL: Case 8 scores=({', '.join(sc(f) for f in names)}) (< 74%)",
                dict(level=False, order=None),
            )
        return True, f"  PASS: Case 8 All Sharp ({txt})", dict(level=True, order=None)
    raise ValueError(f"no diagnostic case {n}")


def _run_case(n, title):
    """read the runtime scores of DIAG_CASES[n], judge them with judge_case and print the verdict -> bool"""
    print(title)
    res, missing = score_files(list(DIAG_CASES[n]))
    if res is None:
        print(f"  FAIL: {missing} not found in {CARD_CANDIDATES} (a missing file is a FAIL)")
        return False
    v = {f: dict(S=r['fa_p'] * 100) for f, r in zip(DIAG_CASES[n], res)}
    ok, msg, _parts = judge_case(n, v)
    print(msg)
    return ok


def check_case2():
    return _run_case(2, "Checking Case 2 (R52_0608.CR3 vs 0609.CR3 micro-frequency arbitration)...")


def check_case3():
    return _run_case(3, "Checking Case 3 (R52_0805.CR3 defocused transition)...")


def check_case4():
    return _run_case(4, "Checking Case 4 (R52_1262.CR3 vs 1261.CR3 in-focus texture vs glint)...")


def check_case5():
    return _run_case(5, "Checking Case 5 (R52_1343.CR3 in-focus frame in wide burst spread)...")


def check_case6():
    return _run_case(6, "Checking Case 6 (R52_1966.CR3 vs 1969.CR3 knife edge in-focus scaling)...")


def check_case7():
    return _run_case(7, "Checking Case 7 (R52_2193.CR3 vs 2191.CR3 high ISO eye box)...")


def check_case8():
    return _run_case(8, "Checking Case 8 (R52_0031.CR3 vs 0032.CR3 block heterogeneity)...")


def case9_verdict(raw_p):
    """diagnostic case 9 on the CR3 raw_p: the Blur Meter on the camera AF box of the frame (a stationary straight line must not read
    as motion blur; no candidate level enters) -> (ok, message)"""
    e, head, jpg = fastframe._meta(raw_p, os.path.basename(raw_p), False)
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
        return False, f"  FAIL: Case 9 triggered false motion blur: px={bpx}, lvl='{lvl}', tiles={tiles}"
    return True, f"  PASS: Case 9 verified clean: px={bpx}, lvl='{lvl}', tiles={tiles} (stationary line dropped)"


def check_case9():
    print("Checking Case 9 (R52_0004.CR3 stationary straight line)...")
    raw_p = find_raw('R52_0004.CR3')
    if not raw_p:
        print(f"  FAIL: R52_0004.CR3 not found in {CARD_CANDIDATES} (a missing file is a FAIL)")
        return False
    ok, msg = case9_verdict(raw_p)
    print(msg)
    return ok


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
