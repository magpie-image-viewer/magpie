#!/usr/bin/env python3
"""Compare detector modes on the test selection: band changes against a reference run and
accuracy on the user's rated frames.

    python3 analysis-scripts/viewer/compare_det_modes.py --cache BOX_CACHE --map testsel_map.csv \
        REF.csv OTHER.csv [OTHER.csv ...]

BOX_CACHE is the box-only frame cache of the selection (af_field.py with MAGPIE_SUBJECT=0); each CSV is
a subject_park1.py run over the same selection (--raw testsel --cache BOX_CACHE). Bands come from
focus_abs.classify on the box features plus each run's subject features, as migrate_cache_f7.py does.
Accuracy: pass (sharp or likely) against the user's rating sharp, on the rated frames in the map.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, json, os, sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'park1-work', 'focus_abs'))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from field import focus_abs  # noqa: E402
from migrate_cache_f7 import load_csv, num, subject_row  # noqa: E402

PASS = ('sharp', 'likely')


def bands(rows, sub):
    out = {}
    for path, r in rows.items():
        r = dict(r)
        if path in sub.index:
            r.update(subject_row(sub.loc[path]))
        p, band = focus_abs.classify(
            num(r.get('fa_tile75')),
            int(r.get('fa_tiles') or 0),
            num(r.get('fa_hf')),
            num(r.get('iso')),
            num(r.get('fa_ob')),
            int(r.get('fa_obn') or 0),
            r.get('fa_s_bb'),
            r.get('fa_s_bbn', 0),
            r.get('fa_s_cov'),
            r.get('fa_s_ob25'),
            r.get('fa_s_bf25'),
            r.get('fa_s_conf'),
        )
        out[path] = (p, band, num(r.get('fa_s_conf')))
    return pd.DataFrame.from_dict(out, orient='index', columns=['p', 'band', 'conf'])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--cache', required=True)
    ap.add_argument('--map', required=True)
    ap.add_argument(
        '--raw',
        default=f'{PATHS.DATA}/testsel',
        help='the selection folder the runs were made on (--raw of subject_park1.py)',
    )
    ap.add_argument('runs', nargs='+')
    a = ap.parse_args()
    c = json.load(open(a.cache))
    rows = {
        k.split(':', 1)[1].rsplit(':', 2)[0]: r
        for k, r in c.items()
        if not r.get('error') and r.get('af_mode') == 'single' and r.get('fa_hf') is not None
    }
    m = pd.read_csv(a.map, dtype={'rating': str}).set_index('link')
    rating = m.rating.reindex(list(rows)).fillna('')
    rated = rating != ''
    truth = rating == 'sharp'
    res = {}
    for run in a.runs:
        res[run] = bands(rows, load_csv(run, a.raw))
    ref = res[a.runs[0]]
    print(f'{len(rows)} single-box frames, {rated.sum()} rated ({truth.sum()} sharp); reference {a.runs[0]}')
    print(
        f'{"run":28s} {"band chg":>8s} {"pass chg":>8s} {"det chg":>7s} {"|dp| med":>8s} {"|dp| max":>8s} '
        f'{"acc rated":>9s} {"chg rated":>9s}'
    )
    for run in a.runs:
        b = res[run]
        chg = b.band != ref.band
        pchg = b.band.isin(PASS) != ref.band.isin(PASS)
        det = (b.conf > 0) != (ref.conf > 0)
        dp = (b.p - ref.p).abs()
        acc = (b.band.isin(PASS)[rated] == truth[rated]).mean()
        print(
            f'{os.path.basename(run):28s} {chg.sum():8d} {pchg.sum():8d} {det.sum():7d} {dp.median():8.4f} '
            f'{dp.max():8.3f} {acc:9.3f} {chg[rated].sum():9d}'
        )
        if run != a.runs[0] and chg.any():
            t = pd.crosstab(ref.band[chg], b.band[chg], rownames=['ref'], colnames=['run'])
            print('   ' + t.to_string().replace('\n', '\n   '))


if __name__ == '__main__':
    main()
