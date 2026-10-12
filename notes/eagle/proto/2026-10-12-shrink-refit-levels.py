# PROTOTYPE, not runtime code. eagle, 2026-10-12. No labels (level distribution only).
"""RAW Box shrink refit, step 3c: how many frames of a whole shoot change level when the RAW Box shrink and the refit MAIN
ship. Input: an af_field.py output folder made by the shrink-box branch with the shrink OFF (= main's runtime: cache.json and
frames.csv). For every single-box CR3 row the RAW readings are computed again with the shrink ON by the runtime
(rawgate.features, rawcrop.BOX_SHRINK 1), and the frames are rescored by af_field.rescore_merged (rawgate.score_frames, then
cppmodel.classify_row and burst.verdicts), once as stored with the shipped MAIN (check: reproduces frames.csv) and once with the
shrink rb_* columns and the refit MAIN ('new' of main_fits.json).
Usage: py.sh this.py AF_OUT main_fits.json [-j N]   writes AF_OUT/rb_shrink.csv (cache) and prints the level table."""

import csv
import importlib.util
import json
import math
import os
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

KEYS = None


def _init():
    from field import cppbox, rawcrop

    rawcrop.THREADS = 1
    rawcrop.BOX_SHRINK = 1.0
    cppbox.load()


def one(row):
    from field import rawgate

    out = dict(dir=row['dir'], file=row['file'], err='')
    try:
        f = rawgate.features(row['path'], row, threads=1)
    except Exception as e:  # noqa: BLE001
        out['err'] = f'{type(e).__name__}: {e}'
        return out
    for k, v in f['rb'].items():
        out[k] = v
    out['a_own'] = f['noise']['a']
    return out


def load_af(af_dir):
    spec = importlib.util.spec_from_file_location('afmod', os.path.join(os.environ['WT'], 'af_field.py'))
    A = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(A)
    return A


def main():
    af_dir, fits = sys.argv[1], sys.argv[2]
    j = int(sys.argv[sys.argv.index('-j') + 1]) if '-j' in sys.argv else 10
    from field import burst as B, merged, rawgate

    cache = json.load(open(os.path.join(af_dir, 'cache.json')))
    rows = [
        r
        for r in cache.values()
        if 'error' not in r and r.get('af_mode') == 'single' and str(r.get('path', '')).upper().endswith('.CR3')
    ]
    dst = os.path.join(af_dir, 'rb_shrink.csv')
    if not os.path.exists(dst):
        todo = [
            dict(
                path=r['path'],
                dir=r['dir'],
                file=r['file'],
                iso=r.get('iso'),
                af_mode=r['af_mode'],
                af_boxes=r.get('af_boxes'),
            )
            for r in rows
        ]
        print(f'{len(todo)} single-box CR3 rows, {j} workers', flush=True)
        res = []
        with ProcessPoolExecutor(j, initializer=_init) as ex:
            for i, r in enumerate(ex.map(one, todo, chunksize=4), 1):
                res.append(r)
                if i % 500 == 0:
                    print(f'  {i}/{len(todo)}', flush=True)
        keys = []
        for r in res:
            keys += [k for k in r if k not in keys]
        with open(dst, 'w', newline='') as fh:
            w = csv.DictWriter(fh, keys)
            w.writeheader()
            w.writerows(res)
    sh = {(r['dir'], r['file']): r for r in csv.DictReader(open(dst))}
    A = load_af(af_dir)
    fr0 = pd.read_csv(os.path.join(af_dir, 'frames.csv'), low_memory=False)
    stored_level = fr0['fa_level'].copy()
    old = A.rescore_merged(fr0.copy())
    print(
        f'check: rescore of frames.csv with the shipped MAIN reproduces fa_level on {(old["fa_level"].astype(str) == stored_level.astype(str)).mean():.4f} of {len(fr0)} rows'
    )
    fr1 = fr0.copy()
    n_sw, n_err, n_same = 0, 0, 0
    rbcols = [c for c in fr1.columns if c.startswith('rb_')]
    for i, (d, f) in enumerate(zip(fr1['dir'], fr1['file'])):
        r = sh.get((str(d), str(f)))
        if r is None:
            continue
        if r['err']:
            n_err += 1
            continue
        same = True
        for c in rbcols:
            if c in r and r[c] != '':
                v = float(r[c])
                o = fr1.at[i, c]
                if not (v == o or (math.isnan(v) and isinstance(o, float) and math.isnan(o))):
                    same = False
                fr1.at[i, c] = v
        n_sw += 1
        n_same += same
    print(
        f'RAW Box replaced on {n_sw} rows ({n_err} errors); rows where the shrink changed nothing (no own noise slope or no shrink): {n_same}'
    )
    F = json.load(open(fits))
    M = dict(F['new'], terms=tuple(tuple(t) for t in F['new']['terms']))
    keep = merged.MAIN
    merged.MAIN = M
    try:
        new = A.rescore_merged(fr1)
    finally:
        merged.MAIN = keep
    a, b = old['fa_level'].astype(str), new['fa_level'].astype(str)
    ch = a != b
    print(f'\n{af_dir}: {len(a)} frames; level changes {int(ch.sum())} ({ch.mean():.3f})')
    order = ['sharp', 'likely', 'unsure', 'soft', 'noedge', 'overnoise', 'nodata', 'wrongpart']
    print('level counts old:', dict(Counter(a)))
    print('level counts new:', dict(Counter(b)))
    print('transitions:')
    for (x, y), v in sorted(Counter(zip(a[ch], b[ch])).items(), key=lambda t: -t[1]):
        print(f'  {x} -> {y}: {v}')
    rk = {k: i for i, k in enumerate(['soft', 'unsure', 'likely', 'sharp'])}
    up = sum(1 for x, y in zip(a[ch], b[ch]) if x in rk and y in rk and rk[y] > rk[x])
    dn = sum(1 for x, y in zip(a[ch], b[ch]) if x in rk and y in rk and rk[y] < rk[x])
    print(f'  up {up}, down {dn}, into/out of withheld levels {int(ch.sum()) - up - dn}')
    iso = pd.to_numeric(old['iso'], errors='coerce').to_numpy()
    for bn, lo, hi in (('ISO < 1600', 0, 1600), ('ISO 1600-5000', 1600, 6400), ('ISO >= 6400', 6400, 1e9)):
        m = (iso >= lo) & (iso < hi)
        print(f'  {bn}: {int(m.sum())} frames, {int((ch & m).sum())} change')
    for c in ('verdict',):
        if c in old and c in new:
            print(f'  burst verdict column {c}: {int((old[c].astype(str) != new[c].astype(str)).sum())} change')
    sn0 = pd.to_numeric(old['rb_noise_sigma'], errors='coerce')
    sn1 = pd.to_numeric(new['rb_noise_sigma'], errors='coerce')
    nm0 = keep['s0'] * 2 ** keep['hi']
    nm1 = M['s0'] * 2 ** M['hi']
    print(
        f'  over the Noise Ceiling: old {int((sn0 > nm0).sum())} (> {nm0:.2f}), new {int((sn1 > nm1).sum())} (> {nm1:.2f})'
    )
    out = pd.DataFrame(
        dict(
            dir=old['dir'],
            file=old['file'],
            iso=old['iso'],
            level_old=a,
            level_new=b,
            p_old=old.get('mg_p'),
            p_new=new.get('mg_p'),
        )
    )
    out.to_csv(os.path.join(af_dir, 'level_shift.csv'), index=False)


if __name__ == '__main__':
    main()
