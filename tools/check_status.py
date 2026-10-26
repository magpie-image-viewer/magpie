#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check that docs/STATUS.md describes the code it ships with.

usage: python tools/check_status.py [--tree DIR]

FAIL (exit 1) when a value in the STATUS.md version table differs from the constant in the code (the table's module column names the
file; a code value may carry a tag after the documented one, for example merged32+v3:..., c27+shrink tags). WARN (exit 0) when commits
touched the runtime (af_viewer.py, af_field.py, field/, viewer/) after STATUS.md last changed, or when the Fusion Score row of
docs/viewer/ALGORITHMS.md names another merged MODEL_V. Run by the magpie-change and checkpoint skills; the runtime never imports it."""

import argparse
import importlib
import os
import re
import subprocess
import sys

ATTR = {  # the constant label of the table -> the attribute name in its module
    'CACHE_V': 'CACHE_V',
    'GATE_V': 'GATE_V',
    'SM_V': 'SM_V',
    'RGD_V': 'RGD_V',
    'BL_V': 'BL_V',
    'SCORE_V': 'SCORE_V',
    'VERSION': 'VERSION',
    'MODEL_V': 'MODEL_V',
}


def table(text):
    """[(label, value, module path)] of the rows of the '## Version constants' table"""
    m = re.search(r'^## Version constants\n(.*?)(?=^## )', text, re.S | re.M)
    if not m:
        raise SystemExit('FAIL: docs/STATUS.md has no "## Version constants" section')
    rows = []
    for ln in m.group(1).splitlines():
        c = [x.strip() for x in ln.strip().strip('|').split('|')]
        if len(c) == 3 and c[2].startswith('`') and c[1].startswith('`'):
            rows.append((c[0], c[1].strip('`'), c[2].strip('`')))
    return rows


def code_value(tree, label, module):
    """the constant's value as the module computes it (imported from tree)"""
    name = re.findall(r'([A-Z][A-Z_]+)', label) or [label]
    attr = ATTR.get(name[-1], name[-1])
    mod = module[:-3].replace('/', '.')
    if tree not in sys.path:
        sys.path.insert(0, tree)
    return str(getattr(importlib.import_module(mod), attr))


def git(tree, *args):
    return subprocess.run(['git', '-C', tree, *args], capture_output=True, text=True, timeout=30).stdout.strip()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--tree', default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    a = ap.parse_args()
    tree = os.path.abspath(a.tree)
    text = open(os.path.join(tree, 'docs', 'STATUS.md')).read()
    fails, warns = [], []
    rows = table(text)
    if not rows:
        fails.append('the version table has no rows')
    for label, doc, module in rows:
        try:
            v = code_value(tree, label, module)
        except Exception as e:  # noqa: BLE001
            fails.append(f'{label} ({module}): cannot read it: {e}')
            continue
        if not (
            v.startswith(doc) and (len(v) == len(doc) or not v[len(doc)].isalnum())
        ):  # an exact match, or doc plus a tag
            fails.append(f'{label} ({module}): STATUS.md says {doc}, the code says {v}')
    last = git(tree, 'log', '-1', '--format=%H', '--', 'docs/STATUS.md')
    if last:
        n = git(tree, 'rev-list', '--count', f'{last}..HEAD', '--', 'af_viewer.py', 'af_field.py', 'field', 'viewer')
        if n and int(n):
            warns.append(
                f'{n} commit(s) touched the runtime after STATUS.md last changed ({last[:8]}): check it still describes main'
            )
    merged = next((d for lb, d, m in rows if m == 'field/merged.py'), None)
    alg = open(os.path.join(tree, 'docs', 'viewer', 'ALGORITHMS.md')).read()
    row = next((ln for ln in alg.splitlines() if ln.startswith('| Fusion Score |')), '')
    named = re.findall(r'`MODEL_V` `(merged\w+)`', row)
    if merged and named and named[0] != merged:
        warns.append(f'ALGORITHMS.md Fusion Score row names MODEL_V {named[0]}, STATUS.md {merged}')
    for w in warns:
        print('WARN:', w)
    for f in fails:
        print('FAIL:', f)
    if fails:
        sys.exit(1)
    print(f'OK: {len(rows)} version constants in docs/STATUS.md match the code')


if __name__ == '__main__':
    main()
