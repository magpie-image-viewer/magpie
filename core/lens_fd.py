# SPDX-License-Identifier: GPL-3.0-or-later
"""Lens-reported focus distance per still (Canon maker-note tag 0x4058), for
the lens-trace metrics of af_reversal.py.

The R5 Mark II writes an undocumented maker-note tag 0x4058 whose word 1, read
as a little-endian float32, is the lens focus distance in mm (about 1 mm steps
near 1 m; present in CR3 and in-camera JPEG). The tag describes the lens about
2.5 stills after the image was exposed (2 stills for the FocusDistanceLower /
FocusDistanceUpper bracket), so a consumer must shift it; af_reversal.py fits
the lag per batch. When the tag is missing or implausible, the midpoint of the
FocusDistanceLower/Upper bracket (5 % steps) is used and fd_src says so.

This is the same decoding as field/meta.py focus_mm(), without importing
field/ (core/ must not depend on field/ or the viewer). It writes the columns
that analysis-scripts/field/val/<batch>/frames.csv holds for these fields.

Output CSV columns
  file     file name (matches the 'file' column of af_bird.py *_frames.csv)
  time     SubSecDateTimeOriginal
  fd_mm    focus distance, mm (float32 of tag 0x4058 word 1, or the bracket midpoint)
  fd_src   '0x4058', 'bracket' or 'none'
  fd_lo, fd_hi  FocusDistanceLower / Upper, m

Usage
  python3 core/lens_fd.py DIR_OR_FILE [DIR_OR_FILE ...] --out lens_frames.csv
          [--from R52_1000] [--to R52_1999] [-j 8]

  Reads *.CR3 / *.JPG files (read-only). Requires exiftool on PATH
  (exiftool.exe on Windows). -j runs that many exiftool processes in parallel.
"""

import argparse
import concurrent.futures
import csv
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

EXTS = {'.cr3', '.jpg', '.jpeg'}
ARGS = [
    '-j',
    '-q',
    '-u',
    '-fast',
    '-charset',
    'filename=utf8',
    '-Canon_0x4058#',
    '-FocusDistanceLower#',
    '-FocusDistanceUpper#',
    '-SubSecDateTimeOriginal',
]


def f32(word):
    return struct.unpack('<f', struct.pack('<I', int(word) & 0xFFFFFFFF))[0]


def focus_mm(e):
    """(fd_mm, source): 0x4058 word 1 as float32 when it is a plausible distance,
    else the midpoint of FocusDistanceLower/Upper (m), else NaN."""
    v = e.get('Canon_0x4058')
    if isinstance(v, str):
        w = v.split()
        if len(w) >= 2:
            try:
                d = f32(w[1])
                if 50 < d < 1e6:
                    return d, '0x4058'
            except (ValueError, struct.error):
                pass
    lo, hi = e.get('FocusDistanceLower'), e.get('FocusDistanceUpper')
    try:
        lo, hi = float(lo), float(hi)
        if 0 < lo < 1000 and 0 < hi < 1000:
            return 500 * (lo + hi), 'bracket'
    except (TypeError, ValueError):
        pass
    return float('nan'), 'none'


def find(paths, lo=None, hi=None):
    out = []
    for p in map(Path, paths):
        cand = sorted(q for q in p.iterdir() if q.suffix.lower() in EXTS) if p.is_dir() else [p]
        for q in cand:
            if (lo and q.stem < lo) or (hi and q.stem > hi):
                continue
            out.append(q)
    return out


def run_chunk(files):
    """one exiftool process over a list of files, argument list passed in a UTF-8 argfile"""
    fd, argfile = tempfile.mkstemp(suffix='.args')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            fh.write('\n'.join(ARGS + [str(f) for f in files]) + '\n')
        r = subprocess.run(['exiftool', '-@', argfile], capture_output=True)
        if not r.stdout.strip():
            return []
        return json.loads(r.stdout.decode('utf-8'))
    finally:
        os.unlink(argfile)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__.split('\n\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument('paths', nargs='+', help='folders or files (*.CR3, *.JPG)')
    ap.add_argument('--out', required=True, help='output CSV')
    ap.add_argument('--from', dest='lo', help='first file stem, e.g. R52_1000')
    ap.add_argument('--to', dest='hi', help='last file stem')
    ap.add_argument('-j', type=int, default=min(8, os.cpu_count() or 1), help='parallel exiftool processes')
    a = ap.parse_args(argv)
    if not shutil.which('exiftool'):
        sys.exit('exiftool not found on PATH (on Windows: exiftool.exe, see docs/INSTALL.md)')
    files = find(a.paths, a.lo, a.hi)
    if not files:
        sys.exit('no CR3 / JPG files found')
    n = max(1, min(a.j, len(files)))
    size = -(-len(files) // (n * 4))
    chunks = [files[i : i + size] for i in range(0, len(files), size)]
    rows = []
    with concurrent.futures.ThreadPoolExecutor(n) as ex:
        for res in ex.map(run_chunk, chunks):
            for e in res:
                fdm, src = focus_mm(e)
                rows.append(
                    dict(
                        file=Path(e['SourceFile']).name,
                        time=e.get('SubSecDateTimeOriginal', ''),
                        fd_mm=fdm,
                        fd_src=src,
                        fd_lo=e.get('FocusDistanceLower', ''),
                        fd_hi=e.get('FocusDistanceUpper', ''),
                    )
                )
    rows.sort(key=lambda r: r['file'])
    with open(a.out, 'w', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, ['file', 'time', 'fd_mm', 'fd_src', 'fd_lo', 'fd_hi'])
        w.writeheader()
        w.writerows(rows)
    print(
        f'{len(rows)} of {len(files)} files -> {a.out}; sources: '
        + ', '.join(f"{s} {sum(r['fd_src'] == s for r in rows)}" for s in ('0x4058', 'bracket', 'none'))
    )


if __name__ == '__main__':
    main()
