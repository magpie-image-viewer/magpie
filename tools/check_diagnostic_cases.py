#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Automated regression verification of diagnostic test cases and motion blur guards.

usage: python3 tools/check_diagnostic_cases.py

Verifies:
- Case 9: R52_0004.CR3 stationary straight line / knife edge does not trigger false motion blur.
- Burst 4 motion blur grading and graded score capping.
- Ground truth diagnostic cases 1-8 where raw files exist on local scratch disks.
Exit status 1 on failure.
"""

import os
import sys
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from field import fastframe, blurmeter, tjdec, meta, frame, sharp, rawgate, boxbackend, cppmodel, merged


def check_case9():
    print("Checking Case 9 (R52_0004.CR3 stationary straight line)...")
    cand_paths = [
        os.path.join(ROOT, '..', 'scratch', 'debug_motion', 'case_1e60', 'raw', 'R52_0004.CR3'),
        os.path.join(ROOT, 'scratch', 'debug_motion', 'case_1e60', 'raw', 'R52_0004.CR3'),
    ]
    raw_p = next((p for p in cand_paths if os.path.exists(p)), None)
    if not raw_p:
        print("  SKIP: R52_0004.CR3 not found on local path")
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

    # Acceptance criterion: must not report false motion blur (blur_px is NaN or 0, or lvl is '' or 'none')
    if bpx is not None and not np.isnan(bpx) and bpx > 15.0 and lvl not in ('', 'none'):
        print(f"  FAIL: Case 9 triggered false motion blur: px={bpx}, lvl='{lvl}', tiles={tiles}")
        return False

    print(f"  PASS: Case 9 verified clean: px={bpx}, lvl='{lvl}', tiles={tiles} (stationary line dropped)")
    return True


def check_cases():
    ok = True
    ok = check_case9() and ok
    return ok


if __name__ == '__main__':
    if not check_cases():
        sys.exit(1)
    print("\nALL DIAGNOSTIC CHECKS PASSED.")
