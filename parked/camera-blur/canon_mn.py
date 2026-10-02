# SPDX-License-Identifier: GPL-3.0-or-later
"""Minimal reader for the top-level Canon maker note IFD of an R5 II JPEG or CR3.

Used to look at the in-camera "Blur/Out-of-Focus image detection" result, which exists only in
the JPEG (tags 0x405e and 0x405f, not decoded by ExifTool 13.55). See README.md in this folder.

    python3 canon_mn.py R52_7700.JPG R52_7700.CR3     # list tag id:type:count per file
    python3 canon_mn.py --blur *.JPG                  # print 0x405e / 0x405f per JPEG

Read-only: files are opened for reading only.
"""

import struct
import sys

SZ = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4}


def ifd(buf, base, off, bo):
    """Entries of one IFD as {tag: (type, count, raw bytes)}; offsets are relative to base."""
    n = struct.unpack(bo + 'H', buf[base + off : base + off + 2])[0]
    out = {}
    for i in range(n):
        e = base + off + 2 + 12 * i
        tag, typ, cnt = struct.unpack(bo + 'HHI', buf[e : e + 8])
        ln = SZ.get(typ, 1) * cnt
        if ln <= 4:
            d = buf[e + 8 : e + 8 + ln]
        else:
            vo = struct.unpack(bo + 'I', buf[e + 8 : e + 12])[0]
            d = buf[base + vo : base + vo + ln]
        out[tag] = (typ, cnt, bytes(d))
    return out


def tiff(buf, base):
    bo = '<' if buf[base : base + 2] == b'II' else '>'
    return bo, struct.unpack(bo + 'I', buf[base + 4 : base + 8])[0]


def jpg_mn(path):
    """Canon maker note IFD of a camera JPEG (APP1 Exif, ExifIFD tag 0x927c)."""
    with open(path, 'rb') as f:
        b = f.read(1 << 20)
    i = b.find(b'Exif\0\0') + 6
    bo, o = tiff(b, i)
    d0 = ifd(b, i, o, bo)
    ex = struct.unpack(bo + 'I', d0[0x8769][2])[0]
    n = struct.unpack(bo + 'H', b[i + ex : i + ex + 2])[0]
    for k in range(n):
        e = i + ex + 2 + 12 * k
        if struct.unpack(bo + 'H', b[e : e + 2])[0] == 0x927C:
            mo = struct.unpack(bo + 'I', b[e + 8 : e + 12])[0]
            return ifd(b, i, mo, bo)
    return {}


def cr3_mn(path):
    """Canon maker note IFD of a CR3 (the CMT3 box is a TIFF holding it)."""
    with open(path, 'rb') as f:
        b = f.read(1 << 20)
    i = b.find(b'CMT3') + 4
    bo, o = tiff(b, i)
    return ifd(b, i, o, bo)


def blur(path):
    """(0x405e as 15 int32, 0x405f as 13 int16) of a JPEG, or None when absent."""
    m = jpg_mn(path)
    if 0x405E not in m or 0x405F not in m:
        return None
    return struct.unpack('<15i', m[0x405E][2]), struct.unpack('<13h', m[0x405F][2])


if __name__ == '__main__':
    args = sys.argv[1:]
    if args and args[0] == '--blur':
        for p in args[1:]:
            r = blur(p)
            print(p, 'none' if r is None else ' '.join(map(str, r[0])) + ' | ' + ' '.join(map(str, r[1])))
    else:
        for p in args:
            m = jpg_mn(p) if p.upper().endswith('JPG') else cr3_mn(p)
            print(p, len(m), ' '.join('%04x:%d:%d' % (k, v[0], v[1]) for k, v in sorted(m.items())))
