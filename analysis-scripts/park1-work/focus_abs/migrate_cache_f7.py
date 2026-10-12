#!/usr/bin/env python3
"""Move the frame caches from CACHE_V f6 (or f5) to f7 without re-decoding the CR3s.

f7 rows (from an earlier run without --csv) are updated in place from the CSV.

f7 rows are f6 rows plus the fa4 bird boundary edge fit (fa_s_bf25, fa_s_bfn;
focus_abs.boundary_fit). It needs the bird's mask, which the cache does not keep, so
the values come from a subject_park1.py run with the fa4 code (--csv, e.g.
park1_subject_f7.csv; rows keyed by full path, park1 only). Frames found there take
all their subject features from it (same detector, same functions). Frames not found
keep their f6 subject features with fa_s_bf25 NaN: focus_abs.classify then uses the
fallback bird model on fa_s_bb (leave-one-burst-out accuracy 0.820 against 0.839 with
the edge fit, analysis-scripts/focus_abs/refit.py). Without --csv every row migrates
that way at once. f5 rows (no subject features yet) not found in the CSV get the
"detector not run" features (focus_abs.subject_empty(ran=False)), as
migrate_cache_f6.py does. fa_p and fa_band are recomputed with the current
classify; rows of frames where the detector did not run keep the box-only band.
A copy of each cache goes to the SSD first (never overwritten).

    python3 migrate_cache_f7.py [--csv park1_subject_f7.csv] [CACHE_JSON ...]

Default caches: field/park1/cache.json (af_field) and field/_viewer/cache.json (the
viewer's own rows). Stop the viewer first; it rewrites field/_viewer/cache.json.
Runs under the system Python (no onnxruntime needed). MAGPIE_REPO: the checkout whose
field/ code to use (default <repo>; it must have CACHE_V f7).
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
RAW = f'{PATHS.RAWS}/shoots/park1'
NAN = float('nan')
INT_KEYS = ('fa_s_tiles', 'fa_s_obn', 'fa_s_bbn', 'fa_z_tiles', 'fa_s_mask', 'fa_s_bfn')


def num(v, default=NAN):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return v if np.isfinite(v) else default


def load_csv(path, raw=RAW):
    """subject rows keyed by full path (a 'path' column, else RAW/dir/file: subject_park1.py is park1 only)"""
    if not path:
        return pd.DataFrame()
    s = pd.read_csv(path, dtype={'subj_box': str, 'error': str}, keep_default_na=True)
    if 'fa_s_bf25' not in s:
        sys.exit(f'{path} has no fa_s_bf25: made before fa4, rerun subject_park1.py with --out park1_subject_f7.csv')
    if 'error' in s:
        s = s[s.error.isna() | (s.error == '')]
    if 'path' not in s:
        s['path'] = raw.rstrip('/') + '/' + s.dir + '/' + s.file
    return s.drop_duplicates('path', keep='last').set_index('path')


def subject_row(f):
    d = focus_abs.subject_empty(ran=True)
    for k in focus_abs.SUBJECT_KEYS:
        d[k] = int(num(f[k], 0)) if k in INT_KEYS else num(f[k])
    d['subj_box'] = f.subj_box if isinstance(f.subj_box, str) else ''
    return d


def migrate(cache, sub, backup_dir, tag):
    backup = os.path.join(backup_dir, f'{tag}_cache_pre_f7.json')
    if not os.path.exists(backup):
        shutil.copy2(cache, backup)
        print(f'backup: {backup}')
    c = json.load(open(cache))
    out, n_new, n_keep, before, after = {}, 0, 0, {}, {}
    for k, r in c.items():
        v, rest = k.split(':', 1)
        if v not in ('f5', 'f6', 'f7'):  # f7: rows migrated earlier without --csv get the CSV's features now
            out[k] = r
            continue
        path = rest.rsplit(':', 2)[0]
        if 'error' not in r:
            if r.get('af_mode') == 'single' and len(sub) and path in sub.index:
                r.update(subject_row(sub.loc[path]))
                n_new += 1
            elif v == 'f5':
                r.update(focus_abs.subject_empty(ran=False))
                n_keep += 1
            else:
                r.setdefault('fa_s_bf25', NAN)
                r.setdefault('fa_s_bfn', 0)
                n_keep += 1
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
                    r.get('fa_s_ob25'),
                    r.get('fa_s_bf25'),
                    r.get('fa_s_conf'),
                )
                r.update(fa_p=p, fa_band=band)
                after[band] = after.get(band, 0) + 1
        out['f7:' + rest] = r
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
    print(
        f'{cache}: {len(out)} rows, {n_new} with fa4 subject features from the CSV, '
        f'{n_keep} keep their f6 features (fa_s_bf25 NaN: fallback model)'
    )
    print('  bands before:', dict(sorted(before.items(), key=lambda x: str(x[0]))))
    print('  bands f7:', dict(sorted(after.items(), key=lambda x: str(x[0]))))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('caches', nargs='*', default=CACHES)
    ap.add_argument('--csv', help='subject_park1.py output made with the fa4 code (has fa_s_bf25)')
    ap.add_argument('--backup-dir', default=BACKUP_DIR)
    ap.add_argument('--raw', default=RAW, help='root the CSV rows (dir/file) are under, as in subject_park1.py --raw')
    a = ap.parse_args()
    assert af_field.CACHE_V == 'f7', f'{REPO} has CACHE_V {af_field.CACHE_V}; set MAGPIE_REPO to a checkout with f7'
    sub = load_csv(a.csv, a.raw)
    print(f'{len(sub)} subject rows from {a.csv}' if a.csv else 'no --csv: fa_s_bf25 stays NaN (fallback model)')
    for cache in a.caches:
        if not os.path.exists(cache):
            print(f'{cache}: missing, skipped')
            continue
        tag = os.path.basename(os.path.dirname(os.path.abspath(cache))).lstrip('_')
        migrate(cache, sub, a.backup_dir, tag)


if __name__ == '__main__':
    main()
