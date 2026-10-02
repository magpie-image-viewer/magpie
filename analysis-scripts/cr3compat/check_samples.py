#!/usr/bin/env python3
"""Check the viewer runtime on CR3 samples from many Canon bodies (docs/CR3-COMPATIBILITY.md).

usage: check_samples.py [SAMPLES_DIR] [--backend auto|cpp|python|numpy] [--no-exiftool]

SAMPLES_DIR (or MAGPIE_CANON_CR3_SAMPLES when the argument is missing) holds one folder per body
with CR3 files in it. Without either the script prints why and exits 0, so it can run anywhere.

For every CR3 it checks, read-only:
  - field/cr3.read_cr3: the full-size JPEG, or Unsupported with a reason (HDR PQ: HEVC images);
  - field/fastmeta against exiftool on the same header bytes (when exiftool runs): strict mode must be
    identical or fall back (Unsupported); partial mode must never give a value exiftool does not;
  - field/cr3compat.work (the viewer's pool worker) with the box backend: an analysed row, or an error
    row with a note and the metadata; af_note for frames without an AF box;
  - the viewer's preview (JPEG, decoded HEVC preview or placeholder) decodes.
Prints one line per file and a table per body (image, metadata, AF box, focus distance). Exit status 1
when a check fails.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, glob, io, math, os, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, ROOT)


def same(a, b):
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return a == b or abs(a - b) <= 1e-9 * max(abs(a), abs(b))
    return a == b


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('samples', nargs='?', default=os.environ.get('MAGPIE_CANON_CR3_SAMPLES') or '')
    ap.add_argument('--backend', default='auto', choices=('auto', 'cpp', 'python', 'numpy'))
    ap.add_argument('--no-exiftool', action='store_true', help='skip the comparison with exiftool')
    a = ap.parse_args()
    files = [] if not a.samples else sorted(glob.glob(os.path.join(a.samples, '*', '*.[cC][rR]3')))
    if not files:
        print(
            f'no CR3 samples{" under " + a.samples if a.samples else ""}: nothing to check (set MAGPIE_CANON_CR3_SAMPLES or pass the folder)'
        )
        return 0
    os.environ.setdefault('MAGPIE_SUBJECT', '0')
    from PIL import Image
    import af_field, af_viewer
    from field import boxbackend, cr3, cr3compat, fastmeta, meta

    be = boxbackend.resolve(a.backend)
    print(boxbackend.describe(be))
    af_field._init(None, be['name'])
    et = None
    if not a.no_exiftool:
        try:
            et = meta.ExifTool()
        except OSError as e:
            print(f'exiftool not available ({e}): metadata comparison skipped')
    fails, bodies = 0, {}
    for p in files:
        body, name = os.path.basename(os.path.dirname(p)), os.path.basename(p)
        msg, bad = [], []
        head = cr3.read_head(p)
        try:
            cr3.read_cr3(p)
            img = 'JPEG'
        except cr3.Unsupported as e:
            img = 'HDR PQ (HEVC)' if 'HEVC' in str(e) else 'unsupported'
        except ValueError:
            img = 'damaged'
        if et is not None:
            e = et.meta(name, head)
            e.pop('SourceFile', None)
            try:
                f = fastmeta.meta(head)
                d = [k for k in set(e) | set(f) if not same(e.get(k), f.get(k))]
                msg.append('meta: identical' if not d else 'meta: MISMATCH ' + ','.join(sorted(d)))
                bad += ['strict fastmeta differs from exiftool'] if d else []
            except fastmeta.ERRORS as x:
                msg.append(f'meta: fallback ({x})')
            w = [k for k, v in fastmeta.meta(head, strict=False).items() if not same(e.get(k), v)]
            bad += [f'partial fastmeta wrong: {",".join(w)}'] if w else []
        r = cr3compat.work(p)
        if 'error' in r and not r.get('note'):
            bad.append('error row without a note')
        note = r.get('note') if 'error' in r else cr3compat.af_note(r)
        try:
            Image.open(io.BytesIO(af_viewer.preview_bytes(p))).load()
        except Exception as x:
            bad.append(f'preview does not decode ({x})')
        fd = r.get('fd_mm')
        fd = 'n/a' if fd is None or (isinstance(fd, float) and math.isnan(fd)) else f'{fd:.0f} mm ({r.get("fd_src")})'
        af = r.get('af_mode') or 'none'
        print(
            f'{body[:24]:24s} {name[:44]:44s} {img:14s} {"analysed" if "error" not in r else "not analysed":13s} '
            f'af={af:6s} fd={fd:22s} {"; ".join(msg)} {note or ""}' + (' FAIL: ' + '; '.join(bad) if bad else '')
        )
        fails += bool(bad)
        b = bodies.setdefault(r.get('Model') or body, dict(img=set(), meta=set(), af=set(), fd=set()))
        b['img'].add(img)
        b['meta'].add(r.get('meta_src') or ('fast' if 'error' not in r else '?'))
        b['af'].add(af if af != 'none' else (note or 'none').split(': ')[-1])
        b['fd'].add(str(r.get('fd_src') or 'none'))
    print('\n| Body | Image | AF box | Focus distance |\n|---|---|---|---|')
    for m, b in sorted(bodies.items()):
        print(f"| {m} | {', '.join(sorted(b['img']))} | {', '.join(sorted(b['af']))} | {', '.join(sorted(b['fd']))} |")
    print(f'\n{len(files)} files, {len(bodies)} bodies, {fails} with failed checks')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
