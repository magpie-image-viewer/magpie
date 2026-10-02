#!/usr/bin/env python3
"""Equivalence and timing check of the viewer's library view (GET /api/libview, field/libview.py).

Runs against a viewer that has analysed a folder with the cpp box backend (use a scratch --state-dir), e.g.

  MAGPIE_SHARPLIB=../sharplib/build/libsharp.so python3 af_viewer.py SCRATCH/raws --port 8099 \
      --state-dir SCRATCH/state --box-backend cpp --detector off
  SHARP_LIB=../sharplib/build/libsharp.so python3 analysis-scripts/viewer/libview_equiv.py \
      --url http://127.0.0.1:8099 --dir SCRATCH/raws/park1s

For every single-box frame of the folder it compares the features the view reports (the library's debug call
on the viewer's decode of the AF box region) with

  row   the stored row of the viewer's cpp backend (the lib_* columns of /api/folder; exact in float32),
  lib   the library's normal API on its own: python/sharplib.measure_cr3 (its own CR3 reader and JPEG decoder;
        exact, all sharp_features fields except ms),

and checks the view's p / band against the stored box-only band (field/cppmodel.box_band) and the library's.
Timing: the first request of each frame (not in the view's cache; the file is in the OS cache because the
analysis read it), the repeated request (cached), and the five PNG layers of the frame. The layers are fetched
once per frame, so their time is the encode time.

Exit status 0 when every frame agrees.
"""

import argparse, json, math, os, sys, time, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

import numpy as np

from field import cppmodel

FEAT = [c for c in cppmodel.LIB_COLS if c != 'ms']


def get(url):
    t = time.perf_counter()
    with urllib.request.urlopen(url, timeout=120) as r:
        body = r.read()
    return body, 1e3 * (time.perf_counter() - t)


def same32(a, b):
    a = float('nan') if a is None else float(a)
    b = float('nan') if b is None else float(b)
    if math.isnan(a) or math.isnan(b):
        return math.isnan(a) and math.isnan(b)
    return np.float32(a) == np.float32(b)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--url', default='http://127.0.0.1:8099')
    ap.add_argument('--dir', required=True, help='folder (under a viewer root) analysed with the cpp backend')
    ap.add_argument(
        '--sharplib',
        default=os.path.join(os.path.dirname(ROOT), 'sharplib', 'python'),
        help='folder of the library\'s sharplib.py (SHARP_LIB names the library file)',
    )
    ap.add_argument('--no-layers', action='store_true', help='skip the PNG layer timing')
    a = ap.parse_args()
    sys.path.insert(0, a.sharplib)
    import sharplib

    sharplib.load()
    q = lambda s: urllib.parse.quote(s, safe='')
    folder = json.loads(get(f'{a.url}/api/folder?d={q(a.dir)}')[0])
    frames = [f for f in folder['frames'] if f.get('af_mode') == 'single']
    print(
        f'{len(folder["frames"])} frames, {len(frames)} single-box; library {sharplib.version()} '
        f'debug {sharplib.debug_version()} ({sharplib.get_isa()})'
    )
    bad, t_first, t_again, t_layers, t_dec, t_meas, sizes = 0, [], [], [], [], [], []
    for fr in frames:
        p = os.path.join(a.dir, fr['file'])
        body, ms1 = get(f'{a.url}/api/libview?p={q(p)}')
        v = json.loads(body)
        if 'unavailable' in v:
            print(f'{fr["file"]}: unavailable: {v["unavailable"]}')
            bad += 1
            continue
        _, ms2 = get(f'{a.url}/api/libview?p={q(p)}')
        if not v['cached']:
            t_first.append(ms1)
            t_dec.append(v['ms']['decode'])
            t_meas.append(v['ms']['measure'])
        t_again.append(ms2)
        if not a.no_layers:
            t = time.perf_counter()
            n = 0
            for u in v['urls'].values():
                n += len(get(a.url + u)[0])
            t_layers.append(1e3 * (time.perf_counter() - t))
            sizes.append(n)
        f = v['features']
        errs = []
        # /api/folder carries a subset of the lib_* columns; the server compares all of them with the stored row
        d_row = [k for k in FEAT if cppmodel.PREFIX + k in fr and not same32(fr[cppmodel.PREFIX + k], f.get(k))]
        if d_row:
            errs.append(f'row differs in {d_row}')
        if v['stored'].get('compared') != len(FEAT) or v['stored'].get('differ'):
            errs.append(f'server comparison differs in {v["stored"]["differ"]}')
        lib = sharplib.measure_cr3(p, v['af_box'], fr.get('iso') or 0.0).as_dict()
        d_lib = [
            k
            for k, x in lib.items()
            if k not in ('ms', 'band_name') and not (tuple(x) == tuple(f[k]) if k == 'box' else same32(x, f[k]))
        ]
        if d_lib:
            errs.append(f'measure_cr3 differs in {d_lib}')
        pb = cppmodel.box_band(fr)
        sc = v['score']
        if sc['band'] != pb[1] or sc['band'] != lib['band_name']:
            errs.append(f'band {sc["band"]} vs stored box band {pb[1]} vs library {lib["band_name"]}')
        if not same32(sc['p'], lib['p_sharp']):
            errs.append(f'p {sc["p"]} vs library {lib["p_sharp"]}')
        if errs:
            bad += 1
            print(f'{fr["file"]}: ' + '; '.join(errs))
    pct = lambda x, k: np.percentile(x, k) if x else float('nan')
    print(f'{len(frames) - bad} of {len(frames)} frames agree (row lib_* columns, measure_cr3, band, p)')
    print(
        f'first request (not cached): median {pct(t_first, 50):.1f} ms, p90 {pct(t_first, 90):.1f}, '
        f'max {max(t_first or [float("nan")]):.1f} ({len(t_first)} frames); decode median {pct(t_dec, 50):.1f} ms, '
        f'debug measure median {pct(t_meas, 50):.1f} ms'
    )
    print(f'repeat (cached): median {pct(t_again, 50):.1f} ms, max {max(t_again or [float("nan")]):.1f}')
    if t_layers:
        print(
            f'5 PNG layers: median {pct(t_layers, 50):.1f} ms, p90 {pct(t_layers, 90):.1f}, '
            f'max {max(t_layers):.1f}; median {pct(sizes, 50) / 1e3:.0f} kB'
        )
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
