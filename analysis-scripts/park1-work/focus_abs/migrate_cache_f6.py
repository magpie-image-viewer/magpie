#!/usr/bin/env python3
"""Move the frame caches from CACHE_V f5 to f6 without re-decoding the CR3s.

f6 rows are f5 rows plus the subject-context features (subj_box, fa_s_*, fa_z_*;
field/subject.py + focus_abs.measure_subject) that subject_park1.py computed with the
same functions (park1_subject.csv). fa_p and fa_band are recomputed with the current
focus_abs.classify, which now uses the bird's boundary blur. Rows without a subject
row in the CSV (other folders, multi-box frames, CSV errors) are kept with the
"detector not run" features (focus_abs.subject_empty(ran=False)): their band stays the
box-only band. A copy of each f5 file goes to the SSD first (never overwritten).

    python3 migrate_cache_f6.py [--csv park1_subject.csv] [CACHE_JSON ...]

Default caches: field/park1/cache.json (af_field) and field/_viewer/cache.json (the
viewer's own rows). Stop the viewer first; it rewrites field/_viewer/cache.json.
Runs under the system Python (no onnxruntime needed). MAGPIE_REPO: the checkout whose
field/ code to use (default <repo>; it must have CACHE_V f6).
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, json, os, shutil, sys
import numpy as np, pandas as pd

REPO = os.environ.get('MAGPIE_REPO', PATHS.REPO)
sys.path.insert(0, REPO)
import af_field  # noqa: E402
from field import focus_abs  # noqa: E402

CACHES = [os.path.join(REPO, 'field', 'park1', 'cache.json'), os.path.join(REPO, 'field', '_viewer', 'cache.json')]
BACKUP_DIR = f'{PATHS.DATA}/cache_backup'
CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'park1_subject.csv')
RAW = f'{PATHS.RAWS}/shoots/park1'
NAN = float('nan')


def num(v, default=NAN):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return v if np.isfinite(v) else default


def load_csv(path):
    s = pd.read_csv(path, dtype={'subj_box': str, 'error': str}, keep_default_na=True)
    s = s[s.error.isna() | (s.error == '')]
    s['path'] = RAW + '/' + s.dir + '/' + s.file
    s = s.drop_duplicates('path', keep='last').set_index('path')
    return s


def subject_row(f):
    """one CSV row as the feature dict frame.subject_features returns"""
    d = focus_abs.subject_empty(ran=True)
    for k in focus_abs.SUBJECT_KEYS:
        d[k] = num(f[k])
    for k in ('fa_s_tiles', 'fa_s_obn', 'fa_s_bbn', 'fa_z_tiles', 'fa_s_mask'):
        d[k] = int(num(f[k], 0))
    d['subj_box'] = f.subj_box if isinstance(f.subj_box, str) else ''
    return d


def migrate(cache, sub, backup_dir, tag):
    backup = os.path.join(backup_dir, f'{tag}_cache_f5.json')
    if not os.path.exists(backup):
        shutil.copy2(cache, backup)
        print(f'backup: {backup}')
    c = json.load(open(cache))
    out, n_sub, n_empty, before, after = {}, 0, 0, {}, {}
    for k, r in c.items():
        v, rest = k.split(':', 1)
        if v != 'f5':
            out[k] = r
            continue
        path = rest.rsplit(':', 2)[0]
        if 'error' not in r:
            if r.get('af_mode') == 'single' and path in sub.index:
                r.update(subject_row(sub.loc[path]))
                n_sub += 1
            else:
                r.update(focus_abs.subject_empty(ran=False))
                n_empty += 1
            if r.get('af_mode') == 'single' and r.get('fa_hf') is not None:
                before[r.get('fa_band')] = before.get(r.get('fa_band'), 0) + 1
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
                )
                r.update(fa_p=p, fa_band=band)
                after[band] = after.get(band, 0) + 1
        out['f6:' + rest] = r
    tmp = cache + '.tmp'
    with open(tmp, 'w') as fh:
        json.dump(
            {
                k: {kk: (None if isinstance(vv, float) and not np.isfinite(vv) else vv) for kk, vv in r.items()}
                for k, r in out.items()
            },
            fh,
        )
    os.replace(tmp, cache)
    print(f'{cache}: {len(out)} rows, {n_sub} with subject features, {n_empty} marked "detector not run"')
    print('  bands f5:', dict(sorted(before.items())))
    print('  bands f6:', dict(sorted(after.items())))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('caches', nargs='*', default=CACHES)
    ap.add_argument('--csv', default=CSV)
    ap.add_argument('--backup-dir', default=BACKUP_DIR)
    a = ap.parse_args()
    assert af_field.CACHE_V == 'f6', f'{REPO} has CACHE_V {af_field.CACHE_V}; set MAGPIE_REPO to a checkout with f6'
    sub = load_csv(a.csv)
    print(f'{len(sub)} subject rows from {a.csv}')
    for cache in a.caches:
        if not os.path.exists(cache):
            print(f'{cache}: missing, skipped')
            continue
        tag = os.path.basename(os.path.dirname(os.path.abspath(cache))).lstrip('_')
        migrate(cache, sub, a.backup_dir, tag)


if __name__ == '__main__':
    main()
