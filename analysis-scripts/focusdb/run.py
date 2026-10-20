#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""focusdb: run every stage in order (eagle 2026-10-22, research code). One command for a first build or a re-run:

Order: s1 inventory, s2 static, s3 profile, s6 subject-ROI rescreen, s7 reread (owner read points), s4 assemble (reads overrides.csv), s5 report,
and with --pairset s8 (the Pair Rating set of the clean pool, extends the latest earlier focusdb set).
  python analysis-scripts/focusdb/run.py [--out DIR] [--roots /path/to/ssd1,/path/to/ssd2] [--jobs 8]
                                         [--owner-set SET.json --owner-picks PICKS_COPY.csv --owner-bursts 34,55,56]
                                         [--pairset [--pairset-picks PICKS_COPY.csv] [--pairset-verdicts VERDICTS_COPY.csv]
                                          [--pairset-name STEM] [--pairset-base SET.json]]

Every stage caches per file or per burst and redoes only what its version constant or the files changed; an unreachable
root is skipped with a log line and its cached frames keep their results. Roots: MAGPIE_RAWS plus --roots (read only).
"""

import argparse
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fdlib as L


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', default=L.default_out())
    ap.add_argument('--roots', default='')
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--owner-set', default='')
    ap.add_argument('--owner-picks', default='')
    ap.add_argument('--owner-bursts', default='')
    ap.add_argument('--pairset', action='store_true', help='last stage: s8 Pair Rating set of the clean pool')
    ap.add_argument(
        '--pairset-picks', default='', help='scratch copy of the owner picks.csv (s8 reports the rated items)'
    )
    ap.add_argument('--pairset-verdicts', default='', help='scratch copy of the owner verdicts.csv (s8 --verdicts)')
    ap.add_argument('--pairset-name', default='', help='file stem of the set (s8 --name; default focusdb-<date>)')
    ap.add_argument(
        '--pairset-base', default='', help='earlier set to extend (s8 --base; default the newest focusdb set)'
    )
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    py = sys.executable
    steps = [
        ['s1_inventory.py', '--out', a.out, '--roots', a.roots, '--jobs', str(a.jobs)],
        ['s2_static.py', '--out', a.out, '--jobs', str(a.jobs)],
        ['s3_profile.py', '--out', a.out],
        ['s6_subject.py', '--out', a.out, '--jobs', str(max(1, a.jobs // 2))],
        ['s7_reread.py', '--out', a.out, '--jobs', str(max(1, a.jobs // 2))],
        ['s4_assemble.py', '--out', a.out],
        ['s5_report.py', '--out', a.out, '--owner-set', a.owner_set, '--owner-picks', a.owner_picks,
         '--owner-bursts', a.owner_bursts],
    ]  # fmt: skip
    if a.pairset:
        s8 = ['s8_pairset.py', '--out', a.out]
        for flag, v in (
            ('--picks', a.pairset_picks),
            ('--verdicts', a.pairset_verdicts),
            ('--name', a.pairset_name),
            ('--base', a.pairset_base),
        ):
            s8 += [flag, v] if v else []
        steps.append(s8)
    t0 = time.time()
    for s in steps:
        t = time.time()
        r = subprocess.run([py, '-W', 'ignore', os.path.join(HERE, s[0])] + s[1:], check=False)
        L.log(a.out, 'run', f'{s[0]} exit {r.returncode} in {time.time() - t:.0f} s')
        if r.returncode:
            sys.exit(r.returncode)
    L.log(a.out, 'run', f'all stages in {time.time() - t0:.0f} s')


if __name__ == '__main__':
    main()
