# THROWAWAY spike code (RAW Edge Width, proposed; 2026-10-10). Not runtime. numpy only.
"""Adoption rule and kill criteria of the RAW Edge Width spike, applied mechanically to the outputs of analyze854.py and
analyze_tiles.py. Prints each condition with its numbers and PASS or FAIL. No verdict: the orchestrator decides.

Adoption (all four): F1 minus M0 paired AUC at ISO >= 6400 has point >= -0.005 and CI lower >= -0.02; the same difference
pooled has point >= -0.005; the FB sharp share of E minus Ru has CI lower > 0 on the common reference; the D4 tile AUC of
x_E is >= 0.85.
Kill (any one): univariate pooled AUC < 0.80 and ISO >= 6400 AUC < 0.75; F1 minus M0 at ISO >= 6400 point < -0.01 with the
CI excluding 0; the FB sharp share of E not above Ru (CI includes 0) on both references and the D4 tile AUC < 0.80.
The F1 minus M0 conditions are given on the 785 merged7 rows (primary) and on all 835.

Usage: checklist.py   Needs $EW_OUT/analyze854.json and analyze_tiles.json. Output $EW_OUT/checklist.txt."""

import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.environ.get('EW_OUT', os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'edgewidth'))
LINES = []


def say(s):
    print(s)
    LINES.append(s)


def t3(v):
    return f'{v[0]:+.3f} [{v[1]:+.3f}, {v[2]:+.3f}]'


def pf(b):
    return 'PASS' if b else 'FAIL'


def main():
    a = json.load(open(os.path.join(OUT, 'analyze854.json')))
    t = json.load(open(os.path.join(OUT, 'analyze_tiles.json')))
    adopt, kill = [], []
    say('# RAW Edge Width spike: adoption rule and kill criteria (mechanical; no verdict)\n')
    say('## adoption')
    for tag in ('785 (ISO >= 1600)', '835 (all)'):
        hi = a['d5'][f'{tag} ISO >=6400']['F1-M0']
        po = a['d5'][f'{tag} pooled']['F1-M0']
        c1 = hi[0] >= -0.005 and hi[1] >= -0.02
        c2 = po[0] >= -0.005
        say(f'- A1 [{tag}] F1 - M0 at ISO >= 6400: {t3(hi)}; need point >= -0.005 and CI lower >= -0.02: {pf(c1)}')
        say(f'- A2 [{tag}] F1 - M0 pooled: {t3(po)}; need point >= -0.005: {pf(c2)}')
        if tag.startswith('785'):
            adopt += [c1, c2]
    fbd = t['common']['diff']['Ru']['fb']
    c3 = fbd[1] > 0
    say(f'- A3 FB sharp share, E - Ru, common reference: {t3(fbd)}; need CI lower > 0: {pf(c3)}')
    fbd2 = t['detail']['diff']['Ru']['fb']
    say(f'  (info) detail-only reference: {t3(fbd2)}')
    auc = t['common']['auc']['xE']
    c4 = auc[0] >= 0.85
    say(
        f'- A4 D4 tile AUC of x_E (common reference): {auc[0]:.3f} [{auc[1]:.3f}, {auc[2]:.3f}]; need >= 0.85: {pf(c4)}'
    )
    adopt += [c3, c4]
    say(f'adoption, all four conditions on the 785 rows: {pf(all(adopt))}\n')
    say('## kill criteria (any one met = kill criterion met)')
    pooled = a['auc_a']['854 pooled']['xE_eb']
    hi = a['auc_a']['854 ISO >=6400']['xE_eb']
    k1 = pooled[0] < 0.80 and hi[0] < 0.75
    say(
        f'- K1 univariate x_E AUC pooled {pooled[0]:.3f} [{pooled[1]:.3f}, {pooled[2]:.3f}], ISO >= 6400 {hi[0]:.3f} [{hi[1]:.3f}, {hi[2]:.3f}]; met if pooled < 0.80 and ISO >= 6400 < 0.75: {"MET" if k1 else "not met"}'
    )
    for tag in ('785 (ISO >= 1600)', '835 (all)'):
        h = a['d5'][f'{tag} ISO >=6400']['F1-M0']
        k2 = h[0] < -0.01 and h[2] < 0
        say(
            f'- K2 [{tag}] F1 - M0 at ISO >= 6400: {t3(h)}; met if point < -0.01 and CI excludes 0: {"MET" if k2 else "not met"}'
        )
        if tag.startswith('785'):
            kill.append(k2)
    kill.append(k1)
    both = True
    for ref in ('common', 'detail'):
        d = t[ref]['diff']['Ru']['fb']
        notabove = d[1] <= 0
        both &= notabove
        say(f'- K3 [{ref} reference] FB sharp share E - Ru {t3(d)}: CI includes 0 or below: {notabove}')
    k3 = both and auc[0] < 0.80
    say(
        f'- K3 met if both references include 0 and tile AUC < 0.80 (tile AUC {auc[0]:.3f}): {"MET" if k3 else "not met"}'
    )
    kill.append(k3)
    say(f'kill, any criterion met: {"MET" if any(kill) else "not met"}')
    open(os.path.join(OUT, 'checklist.txt'), 'w').write('\n'.join(LINES) + '\n')


if __name__ == '__main__':
    main()
