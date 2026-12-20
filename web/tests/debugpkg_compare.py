# SPDX-License-Identifier: GPL-3.0-or-later
"""web/tests/debugpkg_compare.py - the browser's Debug packages (web/tests/debugpkg_check.mjs) against native's
(GET /api/debug/package of a scratch native viewer on the same folder, saved as NATIVE/<file>.zip), key by key.

Every member but the CR3 is parsed and compared: target.json, readings/frame.json and readings/burst.json key by key
(numbers within --tol relative; the stored row, cache_row, within --row-tol on the keys both have), the CR3's bytes by
SHA-256 against both manifests, the version constants of the modules both manifests list, images/target_crop.png and
images/target_crop_display.png pixel for pixel. A difference fails unless it matches one of the NAMED differences below
(each says why); --show lists every difference with its values.

  python web/tests/debugpkg_compare.py NATIVE_DIR WEB_DIR [--tol 1e-9] [--row-tol 1e-6] [--abs 1e-12] [--show]
  (the SIMD128 engine of the site: --tol 1e-5 --abs 1e-9; the scalar engine: the defaults)
"""

import argparse
import hashlib
import io
import json
import math
import os
import re
import sys
import zipfile
from collections import Counter

import numpy as np
from PIL import Image

TWO_TILE = 'not ported: a CRX layout'  # the browser's raw_why of a two-tile CRX frame (EOS R): no RAW reading at all
NAMED = [  # (regex over the key path, regex over "native | web" or None, why the browser's value differs)
    (r'^member logs/session[.]jsonl$', None, 'Node keeps no session log (page_check checks the member in Chrome)'),
    (r'^member images/preview[.]jpg$', None, 'Node has no JPEG encoder (page_check checks the member in Chrome)'),
    (r'readings/frame[.]json[.]query[.]p$', None, 'the browser names a file by its own folder path (/<folder>/<file>)'),
    (r'([.]ms|[.]total_ms|[.]raw_ms|[.]rb_ms)$', None, 'timings'),
    (r'merged[.]view[.]u_one$', r'[|] None$', 'the pre-v3 blur needs stage B: null, and a gap in the manifest'),
    (
        r'[.]why$',
        r'Burst Registration is not available in the browser',
        'no Burst Registration in the browser (owner, 2026-12-19)',
    ),
    (r'\[id=alias\][.](why|state)$', None, 'the Alias Map is not available in the browser yet'),
    (
        r'rows[.]status[.]motion[.](detail|short)$',
        None,
        'no Blur Meter in the browser (owner, 2026-12-08): the smear detector line',
    ),
    (
        r'noise_ceiling[.]sn_ref$',
        r'^None [|]',
        (
            "native reads the stored row's rb_sn_ref first, an empty placeholder there, so native's is always null; the"
            " browser's stored row has no such key and the frame row's value is read"
        ),
    ),
    (
        r'readings/frame[.]json[.]cache_row[.]',
        r'<missing>',
        "the stored row is the browser's own (no JPEG library pass, no path)",
    ),
]
NUMS = re.compile(
    r'^-?[0-9.]+(?:e[-+]?[0-9]+)?(?:,-?[0-9.]+(?:e[-+]?[0-9]+)?)+$'
)  # a packed text of numbers (raw_cx, raw_td)


ABS = [1e-12]  # --abs: the absolute floor of the tolerance (a term near zero, a sum that cancels to rounding noise)


def close(a, b, tol):
    """numbers equal within tol relative or within the absolute floor ABS[0]"""
    return a == b or (math.isfinite(a) and math.isfinite(b) and abs(a - b) <= max(tol * max(abs(a), abs(b)), ABS[0]))


def walk(a, b, path, out, tol):
    """every key path where a and b differ -> out (path, a, b); numbers within tol relative; a key one side lacks is
    the same as null on the other (the browser leaves a key out where native writes None); a list of rows with an id
    is walked by id ([id=...])"""
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            x, y = a.get(k, '<missing>'), b.get(k, '<missing>')
            if {repr(x), repr(y)} == {"'<missing>'", 'None'}:
                continue
            if k not in a or k not in b:
                out.append((f'{path}.{k}', x, y))
            else:
                walk(x, y, f'{path}.{k}', out, tol)
        return
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append((f'{path}[len]', len(a), len(b)))
            return
        for i, (x, y) in enumerate(zip(a, b)):
            ix = x.get('id') if isinstance(x, dict) and isinstance(y, dict) and x.get('id') == y.get('id') else None
            walk(x, y, f'{path}[id={ix}]' if isinstance(ix, str) else f'{path}[{i}]', out, tol)
        return
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    if num(a) and num(b):
        if close(a, b, tol):
            return
    elif isinstance(a, str) and isinstance(b, str) and NUMS.match(a) and NUMS.match(b):
        x, y = [float(v) for v in a.split(',')], [float(v) for v in b.split(',')]
        if len(x) == len(y) and all(close(p, q, tol) for p, q in zip(x, y)):
            return
    elif a == b:
        return
    out.append((path, a, b))


def pattern(path):
    return re.sub(r'\[\d+\]', '[]', path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('native')
    ap.add_argument('web')
    ap.add_argument('--tol', type=float, default=1e-9, help='relative tolerance of numbers')
    ap.add_argument('--row-tol', type=float, default=1e-6, help='relative tolerance of the stored row (cache_row)')
    ap.add_argument('--abs', type=float, default=1e-12, help='absolute floor of the tolerance (SIMD128 engine: 1e-9)')
    ap.add_argument('--show', action='store_true')
    a = ap.parse_args()
    ABS[0] = a.abs
    names = sorted(n[:-4] for n in os.listdir(a.native) if n.endswith('.zip'))
    bad, named, allp, crops = 0, Counter(), Counter(), 0
    for n in names:
        wp = os.path.join(a.web, n + '.zip')
        if not os.path.exists(wp):
            print(f'FAIL {n}: no browser package')
            bad += 1
            continue
        zn, zw = zipfile.ZipFile(os.path.join(a.native, n + '.zip')), zipfile.ZipFile(wp)
        mn, mw = set(zn.namelist()), set(zw.namelist())
        diffs = [(f'member {m}', m in mn, m in mw) for m in sorted(mn ^ mw)]
        js = lambda z, m: json.loads(z.read(m)) if m in z.namelist() else None
        fn_, fw_ = js(zn, 'readings/frame.json'), js(zw, 'readings/frame.json')
        cn, cw = fn_.pop('cache_row', {}), fw_.pop('cache_row', {})
        walk(js(zn, 'target.json'), js(zw, 'target.json'), 'target.json', diffs, a.tol)
        walk(fn_, fw_, 'readings/frame.json', diffs, a.tol)
        walk(cn, cw, 'readings/frame.json.cache_row', diffs, max(a.tol, a.row_tol))
        walk(js(zn, 'readings/burst.json'), js(zw, 'readings/burst.json'), 'readings/burst.json', diffs, a.tol)
        man_n, man_w = js(zn, 'manifest.json'), js(zw, 'manifest.json')
        walk(man_n['source'], man_w['source'], 'manifest.source', diffs, a.tol)
        raw = 'raw/' + n
        sha = hashlib.sha256(zw.read(raw)).hexdigest() if raw in mw else None
        if sha != man_w['source']['sha256'] or sha != man_n['source']['sha256']:
            diffs.append(('raw sha256', man_n['source']['sha256'], sha))
        vn, vw = man_n.get('versions') or {}, man_w.get('versions') or {}
        for mod in sorted(vn):  # every module native lists (the browser may list more: its build scans every module)
            walk(vn[mod], vw.get(mod, '<missing>'), f'manifest.versions.{mod}', diffs, 0)
        for m in ('images/target_crop.png', 'images/target_crop_display.png'):
            if m in mn and m in mw:
                crops += 1
                pn = np.asarray(Image.open(io.BytesIO(zn.read(m))))
                pw = np.asarray(Image.open(io.BytesIO(zw.read(m))))
                if pn.shape != pw.shape or pn.dtype != pw.dtype:
                    diffs.append((m + ' shape', (pn.shape, str(pn.dtype)), (pw.shape, str(pw.dtype))))
                elif not np.array_equal(pn, pw):
                    d = np.abs(pn.astype(np.int64) - pw.astype(np.int64))
                    diffs.append((m + ' pixels', f'max {int(d.max())}', f'{int((d > 0).sum())} of {d.size} px'))
        fails = []
        two = TWO_TILE in str((fw_.get('frame_row') or {}).get('raw_why') or '')
        for p, x, y in diffs:
            allp[pattern(p)] += 1
            why = next((w for r, v, w in NAMED if re.search(r, p) and (v is None or re.search(v, f'{x} | {y}'))), None)
            if not why and two and p.startswith(('readings/', 'member images/target_crop')):
                why = 'a two-tile CRX frame (EOS R): not ported (owner, 2026-12-19), so no RAW reading'
            if why:
                named[why] += 1
            else:
                fails.append((p, x, y))
            if a.show:
                print(f'   {n} {p}: native {str(x)[:160]!s} | web {str(y)[:160]!s}')
        print(
            f'{"FAIL" if fails else "ok  "} {n}: {len(diffs)} differences, {len(fails)} not named'
            + (': ' + '; '.join(f'{p} ({str(x)[:60]} | {str(y)[:60]})' for p, x, y in fails[:6]) if fails else '')
        )
        bad += bool(fails)
    print('difference patterns:')
    for p, c in allp.most_common():
        print(f'  {c:4d}  {p}')
    for w, c in named.items():
        print(f'  named ({c}): {w}')
    print(f'{len(names) - bad}/{len(names)} packages agree, {crops} target crops compared pixel for pixel')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
