#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# THROWAWAY spike (flat-detail, 2026-09-30): prototype code, not part of the runtime.
"""Frame list for featpass.py: the rated frames of the study table and the frames of folders.

usage: mklist.py --out list.csv [--table merged_v2.csv] [--folder SET=DIR ...]
  --table   study table (column path): set 'rated'
  --folder  SET=DIR: every .CR3 / .ORF of DIR (not recursive), sorted; set SET
The raw files are not opened.
"""

import argparse
import csv
import os


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--table')
    ap.add_argument('--folder', action='append', default=[])
    a = ap.parse_args()
    rows = []
    if a.table:
        rows += [('rated', r['path']) for r in csv.DictReader(open(a.table))]
    for spec in a.folder:
        s, d = spec.split('=', 1)
        rows += [(s, os.path.join(d, f)) for f in sorted(os.listdir(d)) if f.upper().endswith(('.CR3', '.ORF'))]
    with open(a.out, 'w', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(['set', 'path'])
        w.writerows(rows)
    print(len(rows), 'frames ->', a.out)


if __name__ == '__main__':
    main()
