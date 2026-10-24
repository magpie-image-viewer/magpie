"""THROWAWAY prototype code (research spike, branch sparrow-fallback-recal): the one-shot fallback on the owner-graded test frames.

One-shot fallback = the stage-B u_hat of the frame ALONE (merged.explain: a burst of one, no burst medians, C = 0) for frames without
an in-focus edge proof; the edge path and the rank are unchanged (level only). Owner grades are human grades, read only.
Table A: main = the frame's level over its REAL burst on the whole card (cardshift.json from eagle's stored features), new = alone.
Table B: the frames of the three test-folder copies (bursts reduced to the picked frames; main = burst_explain over the test folder's
copies of the burst), new = alone. A graded frame found in no card row is listed.
usage: python evalone.py cardshift.json"""

import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import testload as T  # noqa: E402

from field import merged  # noqa: E402

LV = merged.LEVELS


def table(rows, title, own_of):
    """rows: dicts with own (grade dict), lv_b, lv_a; prints exact / within one / sharp->soft / slight->sharp / soft->sharp"""
    own = np.array([own_of(r) for r in rows])
    print(
        f'{title}: n={len(rows)} (owner sharp {int((own == 0).sum())}, slight {int((own == 1).sum())}, soft/vsoft {int((own >= 2).sum())})'
    )
    print(
        '  %-5s %6s %9s %15s %14s %14s' % ('', 'exact', 'within 1', 'sharp->soft/vs', 'slight->sharp', 'soft/vs->sharp')
    )
    for tag, key in (('main', 'lv_b'), ('new', 'lv_a')):
        lv = np.array([r[key] for r in rows])
        print(
            '  %-5s %6d %9d %15d %14d %14d'
            % (
                tag,
                (lv == own).sum(),
                (abs(lv - own) <= 1).sum(),
                ((own == 0) & (lv >= 2)).sum(),
                ((own == 1) & (lv == 0)).sum(),
                ((own >= 2) & (lv == 0)).sum(),
            )
        )


def groups(rows, own_of, title):
    graded = [r for r in rows if r['own'] and 'nosubject' not in r['own']['tags']]
    non = [r for r in graded if 'motion' not in r['own']['tags']]
    mot = [r for r in graded if 'motion' in r['own']['tags']]
    print(f'--- {title}: graded {len(graded)} (non-motion {len(non)}, motion-tagged {len(mot)})')
    for name, sel in (
        ('all non-motion', non),
        ('fallback path', [r for r in non if not r['edge']]),
        ('edge path', [r for r in non if r['edge']]),
        ('motion-tagged (out of scope)', mot),
        ('motion-tagged, fallback path', [r for r in mot if not r['edge']]),
    ):
        if sel:
            table(sel, name, own_of)
    return graded


def main():
    og = T.owner_grades()
    own_of = lambda r: T.OWN[r['own']['grade']]  # noqa: E731
    cs = json.load(open(sys.argv[1]))
    # Table A
    byname = {}
    for x in cs.values():
        byname.setdefault(x['name'], []).append(x)
    rowsA, missing = [], []
    for k, o in og.items():
        folder, name = k.split('/')
        cand = byname.get(name, [])
        if folder in ('101EOSR5', '102EOSR5'):
            cand = [x for x in cand if x['id'].startswith(folder[:3] + '/')]
        else:  # the eye-box copies: the name repeats between cards; take the card row with the same AF box
            tr = {r['key']: r for r in T.load()}.get(k)
            cand = [x for x in cand if tr and x['af_boxes'] == tr['extra'].get('af_boxes')]
        if len(cand) == 1:
            x = dict(cand[0])
            x['own'] = o
            x['key'] = k
            rowsA.append(x)
        else:
            missing.append((k, len(cand)))
    print('graded frames', len(og), 'matched to a card row', len(rowsA), 'unmatched', len(missing), missing[:6])
    groups(rowsA, own_of, 'Table A: real bursts of the card')
    print('fallback-path graded frames, real burst vs alone:')
    for r in sorted([r for r in rowsA if not r['edge']], key=lambda r: r['key']):
        print(
            f"  {r['key']:34s} owner={r['own']['grade']:7s} tags={r['own']['tags']:8s} burst n={r['n_burst']:3d} S {r['S_b']:5.1f} -> {r['S_a']:5.1f}  {LV[r['lv_b']]:8s} -> {LV[r['lv_a']]}"
        )
    # Table B: test-folder copies
    rowsB = []
    for r in T.load():
        if not r['rated']:
            continue
        e = merged.explain(r['feats'])
        lvi = lambda n: LV.index(n) if n in LV else LV.index(n.replace('very soft', 'verysoft'))  # noqa: E731
        rowsB.append(
            dict(
                key=r['key'],
                own=r['own'],
                edge=r['has_edge'],
                S_b=r['score'],
                S_a=e['score'],
                lv_b=lvi(r['level']),
                lv_a=lvi(e['level']),
            )
        )
    groups(rowsB, own_of, 'Table B: test-folder copies')
    print('fallback-path graded frames, test-folder burst vs alone:')
    for r in sorted([r for r in rowsB if not r['edge'] and r['own']], key=lambda r: r['key']):
        print(
            f"  {r['key']:34s} owner={r['own']['grade']:7s} S {r['S_b']:5.1f} -> {r['S_a']:5.1f}  {LV[r['lv_b']]:8s} -> {LV[r['lv_a']]}"
        )


if __name__ == '__main__':
    main()
