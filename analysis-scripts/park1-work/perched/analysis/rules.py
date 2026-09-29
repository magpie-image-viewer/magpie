"""Perched baseline (FIELD-PARK1-PERCHED.md §6.2): rules taken from the rater notes, fixed BEFORE any outcome is
computed by group (setting, tone, clutter, distance, box state). Reads only the rating files (no key).

1. Target-ambiguous bursts (sensitivity S-amb).
   Screen: every pass-A / pass-B row whose reason is which_bird / other_bird, or whose note matches SCREEN (a second
   bird, 'which', 'taken as', 'target', 'ring', ...). Each screened burst is then classified by hand with this rule:
     flagged  = a rater could not tell which bird is the ringed target, or picked one of several similar birds
                ('which_bird', "can't tell which", 'taken as', 'left crow'), or raters took different birds, or another
                bird overlaps the target (in front of it, landing on it, merged with it), so the rated head may not be
                the target's;
     not flag = another bird is present but identified as not the target and not overlapping it (e.g. a jackdaw at
                the right, a second pigeon's head with the target located elsewhere in the panel).
   The coordinator's list from the raters' reports (UXJHE, VNNRU, LLRWR, ENKQC) is checked against the result.
2. Heads seen from behind that were judged (sensitivity S-fb): judged (sharp/soft) rows whose note says so.
     FB1 (strict)  : 'from behind', 'rear view', 'rear three-quarter', '3/4 rear', 'back to camera', 'above-behind';
     FB2 (broad)   : FB1 + head turned / facing / angled away, 'no eye', 'eye not visible' (any judged head without
                     a visible eye or facing away).
   In S-fb these rows become cant_judge (from_behind).
Outputs (ID-level, so kept in analysis_keyed/, not in the repo): rules.txt (stdout; IDs and notes, no settings, no
burst numbers), rules_flags.csv (id, image, pass, rater, flags).
Usage: python3 rules.py > ../analysis_keyed/rules.txt
"""
import os as _os, sys as _sys
_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import json, re, time
import pandas as pd

P2 = f'{PATHS.RAWS}/park1-work/park_blind2/'
OUT = f'{PATHS.RAWS}/park1-work/perched/analysis_keyed/'   # ID-level output: never copied to the repo
SCREEN = re.compile(r'which|taken as|second|other bird|another bird|two |left crow|right crow|rook in front|merged|'
                    r'landing|jackdaw|ringed|\bring\b|target|pigeon.s head|several|flock|birds', re.I)
FB1 = re.compile(r'from behind|rear view|rear three-quarter|3/4 rear|back to camera|above-behind', re.I)
FB2 = re.compile(FB1.pattern + r'|turned away|facing away|angled away|tilted up away|away and down|no eye|'
                 r'eye not visible|eye barely visible', re.I)
# hand classification of the screened bursts (rule 1), made at the first run (2026-09-25 00:07:27) and kept, with the
# quoted notes, in analysis_keyed/rules_ids.json: the per-ID reasons name species and calibration status, so they stay
# out of the repo (they would narrow blind IDs to bursts). The flagged IDs are UXJHE, VNNRU, LLRWR, ENKQC.
_ids = json.load(open(OUT + 'rules_ids.json'))
AMBIG, NOT_AMBIG = _ids['AMBIG'], _ids['NOT_AMBIG']


def read():
    R = []
    for p, pat in (('A', 'perched_ratings_Q{}.csv'), ('B', 'passB_ratings_Q{}.csv')):
        for k in range(1, 5):
            q = pd.read_csv(P2 + pat.format(k), dtype=str).fillna('')
            q['ps'] = p
            R.append(q)
    return pd.concat(R, ignore_index=True)


def main():
    print('rules.py run at', time.strftime('%Y-%m-%d %H:%M:%S %Z'), '(before any outcome by group)')
    R = read()
    hit = R[R.notes.str.contains(SCREEN) | R.reason.isin(['which_bird', 'other_bird'])]
    print(f'\n1. target ambiguity: screen hits {len(hit)} rows in {hit.id.nunique()} bursts')
    for i, g in hit.groupby('id'):
        tag = 'FLAG' if i in AMBIG else ('no  ' if i in NOT_AMBIG else '????')
        print(f'  {tag} {i}: ' + ' || '.join(f'{r.ps}{r.rater} img {r.image} {r.rating}/{r.reason}: {r.notes}'
                                              for r in g.itertuples()))
    unclassified = set(hit.id) - set(AMBIG) - set(NOT_AMBIG)
    assert not unclassified, unclassified
    print('  flagged:', sorted(AMBIG))
    for i, why in AMBIG.items():
        print(f'    {i}: {why}')
    print('  coordinator list (UXJHE, VNNRU, LLRWR, ENKQC) == flagged:', set(AMBIG) == {'UXJHE', 'VNNRU', 'LLRWR', 'ENKQC'})
    J = R[R.rating.isin(['sharp', 'soft'])]
    R['fb1'] = R.rating.isin(['sharp', 'soft']) & R.notes.str.contains(FB1)
    R['fb2'] = R.rating.isin(['sharp', 'soft']) & R.notes.str.contains(FB2)
    R['ambig'] = R.id.isin(AMBIG)
    print(f'\n2. judged heads seen from behind (pass A + B): FB1 {int(R.fb1.sum())} rows, FB2 {int(R.fb2.sum())} rows '
          f'of {len(J)} judged')
    t = R[R.rating.isin(['sharp', 'soft'])].groupby(['ps', 'rater']).agg(judged=('id', 'size'), fb1=('fb1', 'sum'),
                                                                             fb2=('fb2', 'sum'))
    print(t.to_string())
    print('  cant_judge / from_behind per rater (pass A):',
          R[(R.ps == 'A') & (R.reason == 'from_behind')].groupby('rater').size().to_dict())
    print('\n  FB1 rows:')
    for r in R[R.fb1].itertuples():
        print(f'    {r.ps}{r.rater} {r.id} {r.image} {r.rating}: {r.notes}')
    print('  FB2 rows not in FB1:')
    for r in R[R.fb2 & ~R.fb1].itertuples():
        print(f'    {r.ps}{r.rater} {r.id} {r.image} {r.rating}: {r.notes}')
    R[['id', 'image', 'ps', 'rater', 'rating', 'ambig', 'fb1', 'fb2']].to_csv(OUT + 'rules_flags.csv', index=False)


if __name__ == '__main__':
    main()
