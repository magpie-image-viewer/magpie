#!/usr/bin/env python3
"""Checks of the per-source models in field/cppmodel.py (Subject mode, Task 9 of
notes/superpowers/plans/2026-09-26-subject-mode.md).

    python3 analysis-scripts/viewer/cppmodel_src_test.py [--csv $S/features.csv]

1. classify_row(r) and classify_row(r, 'yolo') equal the shipped classify_row (field/cppmodel.py of git HEAD~ or
   --ref REV) on every frame of the Subject-mode features CSV: the YOLO AF-box band is unchanged.
2. classify_row(r, src) for Camera / Hybrid equals the shipped rule fed with that source's columns and
   P_COEF_SRC[src] (focus_abs.p_bird with coef); without the source's columns it is the box-only band.
3. classify_subject: nodata when the source was not computed, nosubject with confidence 0 or no subject box,
   noedge without a qualifying tile or with every tile rejected, else the logistic with SUBJECT_COEF on the all-tiles
   features after occluder rejection (recomputed here in float64).
4. bands(r) returns the nine BAND_KEYS; SOURCES equals focus_abs.SOURCES; src_row maps focus_abs.src_cols.
Exit status 1 when a check fails.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, importlib.util, math, os, subprocess, sys, tempfile

import numpy as np
import pandas as pd

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
sys.path.insert(0, ROOT)
from field import cppmodel, focus_abs  # noqa: E402

S = f'{PATHS.DATA}/subject_mode'
fails = []


def check(ok, what):
    print(('ok   ' if ok else 'FAIL ') + what)
    if not ok:
        fails.append(what)


def same(a, b):
    return (a[1] == b[1]) and ((a[0] != a[0] and b[0] != b[0]) or a[0] == b[0])


def shipped(rev):
    """field/cppmodel.py of git revision rev, imported as a separate module"""
    src = subprocess.run(
        ['git', '-C', ROOT, 'show', f'{rev}:field/cppmodel.py'], capture_output=True, text=True, check=True
    ).stdout
    f = tempfile.NamedTemporaryFile('w', suffix='.py', delete=False)
    f.write(src)
    f.close()
    spec = importlib.util.spec_from_file_location('cppmodel_shipped', f.name)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    os.unlink(f.name)
    return m


def check_combine():
    """the AF+Subject case table (cppmodel.combine) on synthetic inputs: box band, subject band, box on / off
    the subject (cs_cov), with and without a part verdict"""
    S_, L, U, F = (0.9, 'sharp'), (0.6, 'likely'), (0.3, 'unsure'), (0.1, 'soft')
    on, off = {'cs_cov': 0.6}, {'cs_cov': 0.05}
    none_part = lambda r: None
    cases = [  # (box, subject, row, part verdict, expected band, expected case[, AF-box mode band])
        (S_, S_, on, None, 'sharp', 'agree'),
        (S_, L, off, None, 'likely', 'agree'),
        (F, U, on, None, 'soft', 'agree'),
        (U, U, on, None, 'unsure', 'agree'),
        (F, S_, off, None, 'sharp', 'lag'),
        (F, S_, on, None, 'unsure', 'onsub'),
        (F, S_, on, ('eye', 0.1, 'soft'), 'soft', 'part.eye'),
        (S_, F, on, ('head', 0.85, 'sharp'), 'sharp', 'part.head'),
        (S_, F, off, None, 'wrongpart', 'offsub'),
        (S_, F, on, None, 'likely', 'onsub'),
        (S_, (math.nan, 'nosubject'), on, None, 'sharp', 'nosub'),
        (F, (math.nan, 'noedge'), on, None, 'soft', 'nosub'),
        ((math.nan, 'noedge'), L, on, None, 'likely', 'nobox'),
        ((math.nan, 'nodata'), (math.nan, 'nosubject'), on, None, 'nodata', 'none'),
        (F, S_, {'cs_off': 1.2}, None, 'sharp', 'lag'),
        (F, S_, {}, None, 'unsure', 'onsub'),
        (F, S_, on, None, 'likely', 'onsub', L),
        (S_, F, on, None, 'wrongpart', 'onsub', (0.2, 'wrongpart')),
        (F, S_, on, ('eye', 0.9, 'sharp'), 'sharp', 'part.eye', F),
        (F, S_, off, None, 'sharp', 'lag', F),
    ]
    bad = []
    saved = list(cppmodel._parts)
    try:
        for box, sub, r, pv, eb, ec, *full in cases:
            cppmodel._parts[:] = [lambda _r, pv=pv: pv]
            p, b, c = cppmodel.combine(r, box, sub, 'camera', *full)
            if (b, c) != (eb, ec) or (
                b in cppmodel._BAND_P and not (math.isfinite(p) and cppmodel.subject_band(p) == b)
            ):
                bad.append((box[1], sub[1], r, pv, b, c, p))
    finally:
        cppmodel._parts[:] = saved
    check(not bad, f'combine follows the AF+Subject case table {bad[:2]}')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--csv', default=f'{S}/features.csv')
    ap.add_argument('--ref', default='main', help='git revision with the shipped cppmodel.py (default %(default)s)')
    a = ap.parse_args()
    old = shipped(a.ref)
    d = pd.read_csv(a.csv, keep_default_na=False, na_values=['', 'nan', 'NaN'])
    rows = d.to_dict('records')
    check(cppmodel.SOURCES == focus_abs.SOURCES, 'cppmodel.SOURCES == focus_abs.SOURCES')
    check(
        set(cppmodel.BAND_KEYS) == {f'{m}.{s}' for m in ('box', 'sub', 'mix') for s in focus_abs.SOURCES},
        'BAND_KEYS are the nine mode.source keys',
    )
    bad_y = [
        r['id']
        for r in rows
        if not (
            same(cppmodel.classify_row(r), old.classify_row(r))
            and same(cppmodel.classify_row(r, 'yolo'), old.classify_row(r))
        )
    ]
    check(not bad_y, f'YOLO AF-box band unchanged against {a.ref} on {len(rows)} frames {bad_y[:3]}')
    bad_s, n_diff = [], 0
    for src in ('camera', 'hybrid'):
        cols = focus_abs.src_cols(src)
        coef = cppmodel.P_COEF_SRC.get(src)
        for r in rows:
            v = dict(r)
            for k, c in cols.items():
                v[k] = r.get(c)
            p0, P0 = focus_abs.P_COEF, focus_abs.P_COEF
            if coef:
                focus_abs.P_COEF = coef
            try:
                want = old.classify_row(v)
            finally:
                focus_abs.P_COEF = P0
            got = cppmodel.classify_row(r, src)
            if not same(got, want):
                bad_s.append((src, r['id']))
            n_diff += got[1] != cppmodel.classify_row(r)[1]
        blank = {k: v for k, v in rows[0].items() if not any(k == c for c in cols.values())}
        check(
            same(cppmodel.classify_row(blank, src), cppmodel.box_band(blank))
            or cppmodel.classify_row(blank, src)[1] == 'unsure',
            f'{src}: without its columns the AF-box band is the box-only band',
        )
    check(not bad_s, f'Camera / Hybrid AF-box band = shipped rule on their columns with P_COEF_SRC {bad_s[:3]}')
    print(f'     Camera / Hybrid AF-box band differs from the YOLO band on {n_diff} source-frames')
    bad_sub, counts = [], {}
    sv = '_' + cppmodel.SUBJECT_VARIANT  # the Subject model's features: all tiles after rejection
    check(cppmodel.SUBJECT_VARIANT == 'all', "the Subject model rates all tiles (SUBJECT_VARIANT 'all')")
    for src in focus_abs.SOURCES:
        p = focus_abs.SRC_PREFIX[src]
        k = cppmodel.SUBJECT_COEF.get(src)
        for r in rows:
            got = cppmodel.classify_subject(r, src)
            counts[(src, got[1])] = counts.get((src, got[1]), 0) + 1
            conf = r.get(p[0] + 'conf')
            conf = float(conf) if conf is not None and conf == conf else math.nan
            if not math.isfinite(conf):
                want = 'nodata'
            elif conf <= 0 or not r.get(p[2]):
                want = 'nosubject'
            elif not (r.get(p[3] + 'tiles_q') or 0) > 0 or not all(
                r.get(p[3] + x) == r.get(p[3] + x) and r.get(p[3] + x) is not None
                for x in ('es_c50' + sv, 'es_n50' + sv)
            ):
                want = 'noedge'
            elif k is None:
                want = 'nodata'
            else:
                c, n, ob = (float(r[p[3] + x]) for x in ('es_c50' + sv, 'es_n50' + sv, 'ob_q25' + sv))
                z = k['b0'] + k['b_c'] * c + k['b_n'] * n + (k['b_ob'] * ob if ob == ob else k['b_miss'])
                pp = 1 / (1 + math.exp(-z))
                want = 'sharp' if pp >= 0.8 else 'likely' if pp >= 0.5 else 'unsure' if pp >= 0.2 else 'soft'
                if abs(pp - got[0]) > 1e-12:
                    want = 'p differs'
            if got[1] != want:
                bad_sub.append((src, r['id'], got, want))
            if got != cppmodel.classify_subject(dict(r), src):
                bad_sub.append((src, r['id'], 'not deterministic'))
        r0 = dict(rows[0], **{p[0] + 'conf': 0.0})
        check(cppmodel.classify_subject(r0, src)[1] == 'nosubject', f'{src}: confidence 0 gives nosubject')
        r1 = {k2: v for k2, v in rows[0].items() if not k2.startswith(p[0]) and k2 != p[2]}
        if src == 'yolo':
            r1 = {k2: v for k2, v in r1.items() if not k2.startswith('fa_sm_')}
        check(cppmodel.classify_subject(r1, src)[1] == 'nodata', f'{src}: source not computed gives nodata')
    check(not bad_sub, f'classify_subject follows its rules and the logistic {bad_sub[:3]}')
    print('     Subject-mode bands: ' + ', '.join(f'{s}/{b} {n}' for (s, b), n in sorted(counts.items())))
    b = cppmodel.bands(rows[0])
    check(tuple(b) == cppmodel.BAND_KEYS or set(b) == set(cppmodel.BAND_KEYS), 'bands(r) has the nine keys')
    check_combine()
    v = cppmodel.src_row(rows[0], 'camera')
    check(
        all(
            v[k] == rows[0].get(c) or (v[k] != v[k] and rows[0].get(c) != rows[0].get(c))
            for k, c in focus_abs.src_cols('camera').items()
        ),
        'src_row maps focus_abs.src_cols',
    )
    print('FAILED: ' + '; '.join(map(str, fails)) if fails else 'all passed')
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
