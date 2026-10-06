#!/usr/bin/env python3
"""Parity of the C++ metadata reader (crxfast_read_meta*) against the Python reader and against exiftool.

usage: check_crxmeta.py --lib <libcrxfast.so> [--exiftool] [--list files.txt | files or folders ...]

Needs the old Python parser (field/fastmeta.py, fastmeta_tables.py, r5m2tags.py before their removal): run it on a
checkout that still has it (the parent of the commit that removed them), passing it as --py-root. For every CR3:
  1. strict: C++ (flags 0) against fastmeta.meta(head); same keys, same values (floats exactly), or both unsupported.
  2. partial: C++ (PARTIAL) against fastmeta.meta(head, strict=False).
  3. extra: C++ (PARTIAL | MORE) against fastmeta.meta(extra=True) plus r5m2tags.tags(path, ...); every key of the
     Python result must be equal; the C++-only keys are the new ones.
  4. the buffer and path forms give the same text.
  5. with --exiftool: the new keys against `exiftool -j -n` (names and conversions of ExifTool 13.59), per body.
Timing of both readers is printed (time.perf_counter, in-process).
"""

import argparse, ctypes, json, os, subprocess, sys, time, glob, collections

ap = argparse.ArgumentParser()
ap.add_argument('--lib', required=True)
ap.add_argument('--py-root', default=os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')))
ap.add_argument('--list', default='')
ap.add_argument('--exiftool', action='store_true')
ap.add_argument('--exiftool-cmd', default='exiftool')
ap.add_argument('paths', nargs='*')
a = ap.parse_args()
sys.path.insert(0, a.py_root)
from field import cr3, fastmeta, optics, precap, r5m2tags  # noqa: E402

lib = ctypes.CDLL(os.path.abspath(a.lib))
for n, sig in (
    (
        'crxfast_read_meta_buf',
        [
            ctypes.c_char_p,
            ctypes.c_size_t,
            ctypes.c_int32,
            ctypes.c_char_p,
            ctypes.c_int32,
            ctypes.POINTER(ctypes.c_int32),
        ],
    ),
    (
        'crxfast_read_meta_path',
        [ctypes.c_char_p, ctypes.c_int32, ctypes.c_char_p, ctypes.c_int32, ctypes.POINTER(ctypes.c_int32)],
    ),
):
    getattr(lib, n).argtypes = sig
    getattr(lib, n).restype = ctypes.c_int
PARTIAL, MORE = 1, 2


def c_buf(head, flags):
    cap = 16384
    ln = ctypes.c_int32()
    buf = ctypes.create_string_buffer(cap)
    st = lib.crxfast_read_meta_buf(head, len(head), flags, buf, cap, ctypes.byref(ln))
    if st == -3:
        buf = ctypes.create_string_buffer(ln.value + 1)
        st = lib.crxfast_read_meta_buf(head, len(head), flags, buf, ln.value + 1, ctypes.byref(ln))
    return st, (buf.value if st == 0 else None)


def c_path(path, flags):
    ln = ctypes.c_int32()
    buf = ctypes.create_string_buffer(16384)
    st = lib.crxfast_read_meta_path(path.encode(), flags, buf, 16384, ctypes.byref(ln))
    if st == -3:
        buf = ctypes.create_string_buffer(ln.value + 1)
        st = lib.crxfast_read_meta_path(path.encode(), flags, buf, ln.value + 1, ctypes.byref(ln))
    return st, (buf.value if st == 0 else None)


def py_meta(head, **kw):
    try:
        return fastmeta.meta(head, **kw)
    except fastmeta.ERRORS:
        return None


def collect(args):
    out = []
    for p in args:
        if os.path.isdir(p):
            out += sorted(glob.glob(os.path.join(p, '**', '*.[cC][rR]3'), recursive=True))
        elif p:
            out.append(p)
    return out


def diff(c, p, only_py_keys=False):
    """-> list of (key, c value, py value) differing"""
    bad = []
    for k in p:
        if k not in c:
            bad.append((k, '<absent>', p[k]))
        elif c[k] != p[k] or type(c[k]) is not type(p[k]):
            bad.append((k, c[k], p[k]))
    if not only_py_keys:
        bad += [(k, c[k], '<absent>') for k in c if k not in p]
    return bad


paths = collect(a.paths)
if a.list:
    paths += [l.strip() for l in open(a.list) if l.strip()]
stats = collections.Counter()
bad_lines = []
newkeys = collections.Counter()
tc = tp = 0.0
bodies = collections.defaultdict(list)
for path in paths:
    try:
        head = cr3.read_head(path)
    except Exception as x:
        stats['unreadable'] += 1
        continue
    stats['files'] += 1
    for name, flags, kw in (('strict', 0, {}), ('partial', PARTIAL, {'strict': False})):
        t0 = time.perf_counter()
        st, txt = c_buf(head, flags)
        tc += time.perf_counter() - t0
        t0 = time.perf_counter()
        py = py_meta(head, **kw)
        tp += time.perf_counter() - t0
        if py is None:
            if st != 2:
                bad_lines.append(f'{path} {name}: python unsupported, C++ status {st}')
                stats[name + ' MISMATCH'] += 1
            else:
                stats[name + ' both unsupported'] += 1
            continue
        if st != 0:
            bad_lines.append(f'{path} {name}: C++ status {st}, python ok')
            stats[name + ' MISMATCH'] += 1
            continue
        d = diff(json.loads(txt), py)
        if d:
            bad_lines.append(f'{path} {name}: {d[:6]}')
            stats[name + ' MISMATCH'] += 1
        else:
            stats[name + ' equal'] += 1
    # extra: the partial reader with the extra keys, plus the CTMD keys of the file
    py = py_meta(head, strict=False, extra=True)
    st, txt = c_path(path, PARTIAL | MORE)
    stb, txtb = c_buf(head, PARTIAL | MORE)
    if py is None or st != 0:
        stats['extra skipped'] += 1
        continue
    py.update(r5m2tags.tags(path, head, py.get('Model')))
    c = json.loads(txt)
    d = diff(c, py, only_py_keys=True)
    if d:
        bad_lines.append(f'{path} extra: {d[:6]}')
        stats['extra MISMATCH'] += 1
    else:
        stats['extra equal'] += 1
    for k in c:
        if k not in py:
            newkeys[k] += 1
    cb = json.loads(txtb) if stb == 0 else {}
    if {k: v for k, v in c.items() if k in cb} != cb:
        bad_lines.append(f'{path}: buffer form differs from path form')
        stats['buf/path MISMATCH'] += 1
    # the two other Python readers of the header: the pre-capture records and the sensor diagonal
    if precap._custom2(head) != c.get('Canon_0x0099_010c'):
        bad_lines.append(f'{path}: Canon_0x0099_010c differs from precap._custom2')
        stats['custom2 MISMATCH'] += 1
    if 'FocalPlaneXResolution' in c:
        d2 = optics.diag_from_resolution(
            c['FocalPlaneXResolution'],
            c['FocalPlaneYResolution'],
            c.get('FocalPlaneResolutionUnit'),
            c.get('ExifImageWidth', 1),
            c.get('ExifImageHeight', 1),
        )
    else:
        d2 = None
    if optics.diag_from_head(head, 1, 1) != d2:
        bad_lines.append(f'{path}: sensor diagonal differs from optics.diag_from_head')
        stats['diag MISMATCH'] += 1
    bodies[c.get('Model', '?')].append((path, c))

print('files', stats.pop('files', 0))
for k, v in sorted(stats.items()):
    print(f'  {k}: {v}')
print('new keys (count of files):', dict(newkeys))
print(
    f'time C++ {1e3 * tc / max(1, len(paths)) / 2:.3f} ms/file/mode, python {1e3 * tp / max(1, len(paths)) / 2:.3f} ms/file/mode'
)
for l in bad_lines[:40]:
    print('MISMATCH', l)

if a.exiftool:
    NEW = {
        'LensType': 'LensType',
        'MaxFocalLength': 'MaxFocalLength',
        'MinFocalLength': 'MinFocalLength',
        'MaxAperture': 'MaxAperture',
        'MinAperture': 'MinAperture',
        'FocusBracketing': 'FocusBracketing',
        'FocusBracketingImageCount': 'FocusBracketingImageCount',
        'FocusBracketingFocusIncrement': 'FocusBracketingFocusIncrement',
        'FocalPlaneXResolution': 'FocalPlaneXResolution',
        'FocalPlaneYResolution': 'FocalPlaneYResolution',
        'FocalPlaneResolutionUnit': 'FocalPlaneResolutionUnit',
        'ExifImageWidth': 'ExifImageWidth',
        'ExifImageHeight': 'ExifImageHeight',
    }
    print('exiftool comparison of the new keys (exiftool -j -n), per body')
    for model, items in sorted(bodies.items()):
        cnt = collections.Counter()
        ex = []
        for path, c in items[:25]:
            r = subprocess.run(
                a.exiftool_cmd.split() + ['-j', '-n', '-api', 'LargeFileSupport=1', path],
                capture_output=True,
                text=True,
            )
            try:
                e = json.loads(r.stdout)[0]
            except Exception:
                cnt['exiftool failed'] += 1
                continue
            for k, ek in NEW.items():
                if k in c:
                    ev = e.get(ek)
                    if k == 'FocusBracketing' and ev in (0, 1):  # -n gives the raw offOn number
                        ev = ('Off', 'On')[ev]
                    if ev is None:
                        cnt[k + ' only C++'] += 1
                    elif (
                        isinstance(ev, (int, float))
                        and isinstance(c[k], (int, float))
                        and abs(ev - c[k]) <= 1e-6 * max(1, abs(ev))
                    ):
                        cnt[k + ' ok'] += 1
                    elif ev == c[k] or str(ev) == str(c[k]):
                        cnt[k + ' ok'] += 1
                    else:
                        cnt[k + ' DIFF'] += 1
                        ex.append((os.path.basename(path), k, c[k], ev))
                elif ek in e:
                    cnt[k + ' only exiftool'] += 1
        print(' ', model, dict(cnt))
        for t in ex[:6]:
            print('    ', t)
sys.exit(1 if bad_lines else 0)
