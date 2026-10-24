#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research tool 2026-10-25 (one-shot refit spike) -- the arms against the owner's level grades and on whole shoots.

Records come from analysis-scripts/fallback/collect.py (an af_field first pass recomputed from the RAWs at the commit under test, the
runtime's own scored table: record['level'] is A0, in its real burst). Every other arm is arms.levels() on the record's own merged inputs.
  owner : the owner's level grades (HUMAN grades, test only, never fitted on): exact, within one, owner-sharp read soft/vsoft, owner-slight
          read sharp, split by path (edge / fallback) and by the motion tag (reported apart, out of scope); nosubject frames dropped.
  shoot : per arm, the level moves against A0 and the level shares (sharp / likely / soft / vsoft) of all rated frames.
A config is ARM or ARM:SWITCH (A1, A2, A2:fill, A1:ramp ...); A2 needs --coefs from fit_a2.py.

usage: evalarms.py owner --work DIR --groups NAME=dir1,dir2 ... --grades eyebox=PATH --grades card2=PATH --cfg A1 --cfg A2 [--coefs F]
       evalarms.py shoot --work DIR --dirs d1,d2 ... --cfg A1 --cfg A2 [--coefs F]
  --groups NAME=sub1,sub2:GRADESET  (work subfolders of records.json; GRADESET picks the ratings file; keys: folder/file, or file for
  a group flagged name-only with a trailing '!')"""

import argparse
import csv
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)
import arms  # noqa: E402

from field import merged  # noqa: E402

LV = merged.LEVELS
OWN = {
    'sharp': 0,
    'slight': 1,
    'likely': 1,
    'soft': 2,
    'vsoft': 3,
    'verysoft': 3,
}  # the owner's grades as level indexes


def grades(path):
    """{folder/file: (level index, tags)} of the last ratings row of each frame, the 'grade' column (the owner's level), and {file: same}"""
    byk, byf = {}, {}
    with open(path, newline='', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            g = (r.get('grade') or r.get('rating') or '').strip()
            if g not in OWN:
                continue
            v = (OWN[g], r.get('tags') or '')
            byk[r['path'].rstrip('/').split('/')[-2] + '/' + r['file']] = v
            byf[r['file']] = v
    return byk, byf


def load(work, sub):
    """the rated records of a work subfolder"""
    with open(os.path.join(work, sub, 'records.json'), encoding='utf-8') as f:
        return [r for r in json.load(f) if r.get('rated')]


def arm_levels(recs, cfg, coefs):
    """level indexes (-1 where the arm gives none) and S of the records under cfg 'ARM' or 'ARM:SWITCH'"""
    arm, _, sw = cfg.partition(':')
    sw = sw or None
    coef = fill = None
    if arm == 'A2':
        c = coefs[sw or 'none']
        coef, fill = np.array(c['coef']), tuple(c['fill'])
    lv = arms.levels([r['feats'] for r in recs], arm, coef, fill, sw)
    return lv['lv'], lv['S']


def owner_table(recs, own, lvs, title):
    """print the table of one record group: rows A0 and every cfg; recs with own grade (level, tags)"""
    keep = [i for i, o in enumerate(own) if o is not None and 'nosubject' not in o[1]]
    mot = [i for i in keep if 'motion' in own[i][1]]
    non = [i for i in keep if 'motion' not in own[i][1]]
    edge = np.array([r['has_edge'] for r in recs])
    print(
        f'### {title}: {len(keep)} graded frames (nosubject dropped), {len(non)} non-motion, {len(mot)} motion-tagged'
    )
    sets = (
        ('non-motion', non),
        ('  fallback path', [i for i in non if not edge[i]]),
        ('  edge path', [i for i in non if edge[i]]),
        ('motion-tagged (out of scope)', mot),
    )
    print(
        '| frames | arm | n | exact | within 1 | owner-sharp read soft/vsoft | owner-slight read sharp | owner-soft/vsoft read sharp |'
    )
    print('|---|---|---|---|---|---|---|---|')
    for name, ix in sets:
        if not ix:
            continue
        o = np.array([own[i][0] for i in ix])
        for cfg, lv in lvs.items():
            v = lv[ix]
            print(
                f'| {name} | {cfg} | {len(ix)} | {int((v == o).sum())} | {int((abs(v - o) <= 1).sum())} | {int(((o == 0) & (v >= 2)).sum())} | '
                f'{int(((o == 1) & (v == 0)).sum())} | {int(((o >= 2) & (v == 0)).sum())} |'
            )
    print()
    print('frame detail (non-motion and motion): owner | tags | path | ' + ' | '.join(lvs) + ' (level index, S)')
    return keep


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('mode', choices=('owner', 'shoot'))
    ap.add_argument('--work', required=True)
    ap.add_argument('--groups', action='append', default=[])
    ap.add_argument('--grades', action='append', default=[])
    ap.add_argument('--dirs', default='')
    ap.add_argument('--cfg', action='append', default=[])
    ap.add_argument('--coefs')
    ap.add_argument('--detail', action='store_true')
    a = ap.parse_args()
    coefs = None
    if a.coefs:
        with open(a.coefs, encoding='utf-8') as f:
            coefs = json.load(f)
    cfgs = ['A0'] + a.cfg
    if a.mode == 'owner':
        gr = {}
        for g in a.grades:
            n, p = g.split('=', 1)
            gr[n] = grades(p)
        for g in a.groups:
            name, rest = g.split('=', 1)
            subs, _, gset = rest.partition(':')
            nameonly = gset.endswith('!')
            gset = gset.rstrip('!')
            recs = [r for s in subs.split(',') for r in load(a.work, s)]
            byk, byf = gr[gset]
            own = [byf.get(r['key'].split('/')[-1]) if nameonly else byk.get(r['key']) for r in recs]
            lvs = {'A0': np.array([LV.index(r['level']) for r in recs])}
            sc = {'A0': np.array([r['score'] for r in recs])}
            for c in a.cfg:
                lvs[c], sc[c] = arm_levels(recs, c, coefs)
            keep = owner_table(recs, own, lvs, name)
            if a.detail:
                for i in sorted(keep, key=lambda i: recs[i]['key']):
                    print(
                        f'{recs[i]["key"]:40s} {LV[own[i][0]]:8s} {own[i][1]:7s} {"edge" if recs[i]["has_edge"] else "fb  "} '
                        + ' | '.join(f'{lvs[c][i]} {sc[c][i]:5.1f}' for c in lvs)
                    )
                print()
    else:
        tot = {c: np.zeros(4, int) for c in cfgs}
        mv = {c: np.zeros((4, 4), int) for c in cfgs[1:]}
        for d in a.dirs.split(','):
            recs = load(a.work, d)
            l0 = np.array([LV.index(r['level']) for r in recs])
            edge = np.array([r['has_edge'] for r in recs])
            bs = np.array([r['extra'].get('burst') if r.get('extra') else -1 for r in recs])
            print(f'{d}: {len(recs)} rated frames, {int(edge.sum())} edge path, {int((~edge).sum())} fallback path')
            tot['A0'] += np.bincount(l0, minlength=4)
            for c in a.cfg:
                lv, _ = arm_levels(recs, c, coefs)
                ok = lv >= 0
                tot[c] += np.bincount(lv[ok], minlength=4)
                for x, y in zip(l0[ok], lv[ok]):
                    mv[c][x][y] += 1
                print(
                    f'   {c}: {int((lv[ok] != l0[ok]).sum())} of {int(ok.sum())} frames change level, {int((~ok).sum())} without a value'
                )
        print('\nlevel shares (sharp / likely / soft / vsoft, % of rated frames)')
        for c, t in tot.items():
            print(f'  {c:12s} n={t.sum()}  ' + ' / '.join(f'{100 * x / t.sum():.1f}' for x in t))
        for c, m in mv.items():
            print(f'\nlevel moves A0 (rows) -> {c} (columns)')
            for i in range(4):
                print(f'  {LV[i]:8s} ' + ' '.join(f'{x:5d}' for x in m[i]))


if __name__ == '__main__':
    main()
