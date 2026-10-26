#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Frames (skill magpie-harness): find, describe and group CR3 frames with the runtime's own metadata readers (crxfast maker notes, no
exiftool, no image decode).

  mh_frames.py exif TARGET... [--json OUT] [--cols ...]   one row per frame: time, ISO, shutter, f-number, focal length, lens, body,
                                                          focus distance (mm, raw tag), AF mode, AF box (JPEG px and sensor px), crop origin
  mh_frames.py tags FILE [--grep TEXT]                    every maker-note / EXIF field the reader returns for one frame
  mh_frames.py bursts TARGET... [--gap S]                 bursts as the viewer groups them (field/burst.group) with a per-burst summary
  mh_frames.py stacks FOLDER... --out DIR [args]          through-focus stack finder (analysis-scripts/stacks/find_stacks.py of the tree)
  mh_frames.py find NAME --root DIR [--root DIR] [--sha]  one file by name under scoped roots; missing or ambiguous is an error
  mh_frames.py preset NAME [--json OUT]                   the targets of a preset (see mh_score.py)

TARGET as in mh_score.py: FILE.CR3[@box], FOLDER, preset:NAME, list:FILE.json. Units: fd_mm in mm (maker-note tag 0x4058; it lags the
image by about 2.5 frames in a burst: field/burst.FD_LAG), boxes x0,y0,x1,y1. Raws are read only."""

import argparse
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _mh  # noqa: E402

COLS = (
    'file',
    'time',
    'iso',
    'shutter',
    'fnum',
    'fl',
    'lens',
    'model',
    'fd_mm',
    'af_mode',
    'box_jpeg',
    'focus_mode',
    'BurstShotNumber',
)


def meta_row(t):
    """one frame's metadata row (analysis-scripts/focusdb/fdlib.read_meta: the runtime readers) plus the AF box in JPEG px and the
    crop origin; dict(error=...) on an unreadable file"""
    sys.path.insert(0, os.path.join(os.environ['MH_TREE'], 'analysis-scripts', 'focusdb'))
    import fdlib

    from field import rawcrop

    r = fdlib.read_meta(t['path'])
    r['id'] = t['id']
    ex = r.get('exp')
    r['shutter'] = None if not ex else (f'1/{round(1 / ex)}' if ex < 1 else f'{ex:g}s')
    if 'error' not in r:
        try:
            cl, ct = (int(v) for v in rawcrop.info(t['path'], measure=False)['crop'][:2])
            r['crop_origin'] = [cl, ct]
            b = r.get('box')
            r['box_sensor'] = b
            r['box_jpeg'] = (
                None
                if b is None
                else [round(b[0] - cl, 1), round(b[1] - ct, 1), round(b[2] - cl, 1), round(b[3] - ct, 1)]
            )
            r['dir'] = os.path.basename(os.path.dirname(t['path']))
        except Exception as ex:  # noqa: BLE001
            r['error'] = f'crop origin: {ex}'
    return r


def rows_of(a):
    tree = _mh.use_tree(a.tree)
    return _mh.pmap(meta_row, _mh.targets(a.targets, tree), a.procs, tree)


def cmd_exif(a):
    rows = rows_of(a)
    if a.json:
        _mh.write_json(a.json, rows)
    print(_mh.table(rows, a.cols or COLS, 2))
    bad = [r for r in rows if r.get('error')]
    for r in bad:
        print(f'ERROR {r["path"]}: {r["error"]}')
    return 0


def cmd_tags(a):
    _mh.use_tree(a.tree)
    from field import fastmeta

    e = fastmeta.meta(b'', extra=True, path=os.path.abspath(a.file))
    for k in sorted(e):
        if not a.grep or a.grep.lower() in k.lower() or a.grep.lower() in str(e[k]).lower():
            print(f'{k:32s} {str(e[k])[:200]}')
    return 0


def cmd_bursts(a):
    import pandas as pd

    rows = [r for r in rows_of(a) if not r.get('error')]
    from field import burst

    df = burst.group(pd.DataFrame(rows), gap=a.gap)
    out = []
    for b, g in df.groupby('burst', sort=True):
        fd = g['fd_mm'].dropna()
        out.append(
            dict(
                burst=int(b),
                n=len(g),
                first=g['file'].iloc[0],
                last=g['file'].iloc[-1],
                dir=g['dir'].iloc[0],
                iso='/'.join(str(int(x)) for x in sorted(set(g['iso'].dropna()))),
                fnum=g['fnum'].iloc[0],
                exp=g['exp'].iloc[0],
                af=','.join(sorted(set(g['af_mode'].dropna()))),
                fd_span_mm=None if fd.empty else float(fd.max() - fd.min()),
                secs=float((g['ts'].max() - g['ts'].min())) if 'ts' in g else None,
            )
        )
    print(_mh.table(out, list(out[0].keys()) if out else ['burst'], 2))
    if a.json:
        _mh.write_json(
            a.json, dict(bursts=out, frames=df.drop(columns=[c for c in ('ts',) if c in df]).to_dict('records'))
        )
    return 0


def cmd_stacks(a):
    tree = _mh.use_tree(a.tree)
    cmd = [
        sys.executable,
        os.path.join(tree, 'analysis-scripts', 'stacks', 'find_stacks.py'),
        *a.roots,
        '--out',
        a.out,
        *a.extra,
    ]
    return subprocess.run(cmd, cwd=tree, timeout=7200).returncode


def cmd_find(a):
    p = _mh.resolve(a.name, a.root)
    print(p, os.path.getsize(p), _mh.sha256(p) if a.sha else '')
    return 0


def cmd_preset(a):
    tree = _mh.use_tree(a.tree)
    ts = _mh.targets([f'preset:{a.name}'], tree)
    if a.json:
        _mh.write_json(a.json, ts)
    for t in ts:
        print(t['path'], t.get('box') or '', t.get('id'))
    print(f'{len(ts)} targets', file=sys.stderr)
    return 0


def main():
    _mh.load_env()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--tree')
    ap.add_argument('--procs', type=int)
    sp = ap.add_subparsers(dest='cmd', required=True)
    s = sp.add_parser('exif')
    s.add_argument('targets', nargs='+')
    s.add_argument('--json')
    s.add_argument('--cols', nargs='+')
    s = sp.add_parser('tags')
    s.add_argument('file')
    s.add_argument('--grep')
    s = sp.add_parser('bursts')
    s.add_argument('targets', nargs='+')
    s.add_argument('--gap', type=float, default=0.3)
    s.add_argument('--json')
    s = sp.add_parser('stacks')
    s.add_argument('roots', nargs='+')
    s.add_argument('--out', required=True)
    s.add_argument('extra', nargs=argparse.REMAINDER, help='more find_stacks.py arguments after --')
    s = sp.add_parser('find')
    s.add_argument('name')
    s.add_argument('--root', action='append', required=True)
    s.add_argument('--sha', action='store_true')
    s = sp.add_parser('preset')
    s.add_argument('name')
    s.add_argument('--json')
    a = ap.parse_args()
    fn = dict(exif=cmd_exif, tags=cmd_tags, bursts=cmd_bursts, stacks=cmd_stacks, find=cmd_find, preset=cmd_preset)[
        a.cmd
    ]
    sys.exit(fn(a))


if __name__ == '__main__':
    main()
