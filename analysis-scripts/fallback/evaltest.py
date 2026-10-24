"""THROWAWAY prototype code (research spike, branch sparrow-fallback-recal): owner-graded test frames before / after the new fallback.
Swaps only the fallback branch (no in-focus edge proof): u_abs = fit.pred of the own-frame inputs; S and level are recomputed with
merged.py's own u_limit / score_of / level_index (fbcommon.levels_of). Owner grades are human grades, read only, never fitted on.

usage: python evaltest.py FIT.json"""

import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fbcommon as FB  # noqa: E402
import fit as F  # noqa: E402
import testload as T  # noqa: E402

from field import merged  # noqa: E402

LV = merged.LEVELS


def new_u(rec, fj):
    """fallback u_one of a record from the fit json"""
    X = np.array([[np.nan if v is None else v for v in F.inputs(rec)]], float)
    X = np.where(np.isnan(X), np.array(fj['median']), X)
    return float(
        F.pred(X, np.array(fj['coef']), fj['intercept'], np.array([rec['airy']]), np.array([rec['l_lens']]))[0]
    )


def apply(recs, fj):
    """adds 'u_new', 'S_new', 'lv_new' to the rated records (edge-path records keep the runtime value)"""
    rated = [r for r in recs if r['rated']]
    u = np.array([r['u_abs'] if r['has_edge'] else new_u(r, fj) for r in rated])
    sc, lv, _ = FB.levels_of(
        u,
        [r['feats'] for r in rated],
        [r['L'] for r in rated],
        [r['airy'] for r in rated],
        [r['l_lens'] for r in rated],
    )
    for r, a, s, l in zip(rated, u, sc, lv):
        r['u_new'], r['S_new'], r['lv_new'] = float(a), float(s), int(l)
    return rated


def table(rows, title):
    """exact / within one / owner-sharp read soft+vsoft / owner-slight read sharp / owner-soft read sharp, before and after"""
    own = np.array([T.OWN[r['own']['grade']] for r in rows])
    out = []
    for tag, key in (('main', lambda r: LV.index(r['level'])), ('new', lambda r: r['lv_new'])):
        lv = np.array([key(r) for r in rows])
        out.append(
            (
                tag,
                int((lv == own).sum()),
                int((abs(lv - own) <= 1).sum()),
                int(((own == 0) & (lv >= 2)).sum()),
                int(((own == 1) & (lv == 0)).sum()),
                int((own >= 2).sum() and ((own >= 2) & (lv == 0)).sum()),
            )
        )
    print(
        f'{title}: n={len(rows)}  (owner sharp {int((own == 0).sum())}, slight {int((own == 1).sum())}, soft/vsoft {int((own >= 2).sum())})'
    )
    print(
        '  %-5s %6s %10s %16s %17s %17s'
        % ('', 'exact', 'within 1', 'sharp->soft/vs', 'slight->sharp', 'soft/vs->sharp')
    )
    for o in out:
        print('  %-5s %6d %10d %16d %17d %17d' % o)


def main():
    fj = json.load(open(sys.argv[1]))
    recs = T.load()
    rated = apply(recs, fj)
    graded = [r for r in rated if r['own'] and 'nosubject' not in r['own']['tags']]
    mot = [r for r in graded if 'motion' in r['own']['tags']]
    non = [r for r in graded if 'motion' not in r['own']['tags']]
    print(
        'test frames',
        len(recs),
        'rated',
        len(rated),
        'graded (nosubject excluded)',
        len(graded),
        'motion-tagged',
        len(mot),
    )
    for name, sel in (
        ('ALL non-motion', non),
        ('fallback path', [r for r in non if not r['has_edge']]),
        ('edge path', [r for r in non if r['has_edge']]),
        ('motion-tagged (out of scope)', mot),
    ):
        if sel:
            table(sel, name)
    print('fallback-path graded frames, before -> after (S, level):')
    for r in sorted([r for r in graded if not r['has_edge']], key=lambda r: r['key']):
        print(
            f"  {r['key']:26s} owner={r['own']['grade']:7s} tags={r['own']['tags']:8s} u_sb={r['u_abs']:5.2f} -> {r['u_new']:5.2f}  S {r['score']:5.1f} -> {r['S_new']:5.1f}  {r['level']:8s} -> {LV[r['lv_new']]}"
        )


if __name__ == '__main__':
    main()
