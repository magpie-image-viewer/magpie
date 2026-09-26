# SPDX-License-Identifier: GPL-3.0-or-later
"""CR3 container reader of the viewer runtime (af_viewer.py, af_field.py, field/).

The viewer and field tools do not import the research toolchain in core/. This module holds their CR3
reading: read_cr3 and _pread were copied from core/af_bird.py (which keeps its own copy, unchanged), and
read_head from af_viewer.py.

CR3 is ISO BMFF: ftyp, moov (the Canon uuid box with the CMT1-CMT4 TIFF blocks and THMB, then one trak per
stored image), the XMP and PRVW uuid boxes, mdat.
"""
import os, struct


class Unsupported(ValueError):
    """a CR3 whose layout this reader does not handle (message: why, for the page)"""


HEVC_MSG = 'HDR PQ CR3: the embedded images are HEVC, there is no full-size JPEG'


def _pread(fd, n, off):
    """os.pread where it exists (Linux, macOS); lseek + read on Windows, which has no pread"""
    if hasattr(os, 'pread'):
        return os.pread(fd, n, off)
    os.lseek(fd, off, os.SEEK_SET)
    out = b''
    while len(out) < n:
        chunk = os.read(fd, n - len(out))
        if not chunk:
            break
        out += chunk
    return out


def read_cr3(path):
    """-> (header bytes up to and including the mdat box header, full-size JPEG bytes).
    CR3 is ISO-BMFF; the first 'trak' of 'moov' holds the full-size JPEG (what
    exiftool calls JpgFromRaw) as a single sample: offset from co64/stco, size
    from stsz. All maker notes are in 'moov' / the uuid boxes before 'mdat', so
    exiftool on the header alone gives the same tags. POSIX_FADV_RANDOM stops the
    kernel reading ahead the whole 25 MB file (only ~4 MB are needed).
    Raises Unsupported (a ValueError) for an HDR PQ CR3, whose first track is HEVC,
    and for a header without the boxes the JPEG is found from; ValueError when the
    JPEG itself is missing or damaged."""
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_BINARY', 0))   # O_BINARY: Windows only
    try:
        if hasattr(os, 'posix_fadvise'):
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_RANDOM)
        head = _pread(fd, 512 * 1024, 0)
        pos, mdat, moov = 0, None, None
        while pos + 8 <= len(head):
            size, typ = struct.unpack_from('>I4s', head, pos)
            hl = 8
            if size == 1:
                size, hl = struct.unpack_from('>Q', head, pos + 8)[0], 16
            if typ == b'moov':
                moov = (pos + hl, pos + size)
            if typ == b'mdat':
                mdat = pos + hl
                break
            if size < 8:
                break
            pos += size
            if pos + 16 > len(head):
                head += _pread(fd, pos + 64 * 1024 - len(head), len(head))
        if mdat is None or moov is None:
            raise ValueError(f'{path}: no moov/mdat')
        head = head[:mdat]

        def kids(a, b):
            while a + 8 <= b:
                size, typ = struct.unpack_from('>I4s', head, a)
                hl = 8
                if size == 1:
                    size, hl = struct.unpack_from('>Q', head, a + 8)[0], 16
                if size < hl:                   # size 0 (to the end) or corrupt: stop, never loop
                    return
                yield typ, a + hl, a + size
                a += size

        def child(a, b, name):
            return next(((x, y) for t, x, y in kids(a, b) if t == name), None)

        def need(span, *names):
            for n in names:
                span = child(*span, n) if span else None
            if span is None:
                raise Unsupported(f'{path}: no {"/".join(n.decode() for n in names)} box in the first track')
            return span
        try:
            trak = need(moov, b'trak')
            stbl = need(trak, b'mdia', b'minf', b'stbl')
            stsd = need(stbl, b'stsd')
            ent = head[stsd[0]:stsd[1]]
            if b'HEVC' in ent or b'hvcC' in ent:
                raise Unsupported(f'{path}: {HEVC_MSG}')
            sz = need(stbl, b'stsz')
            size = struct.unpack_from('>I', head, sz[0] + 4)[0] or struct.unpack_from('>I', head, sz[0] + 12)[0]
            co = child(*stbl, b'co64')
            if co:
                off = struct.unpack_from('>Q', head, co[0] + 8)[0]
            else:
                off = struct.unpack_from('>I', head, need(stbl, b'stco')[0] + 8)[0]
        except struct.error as e:
            raise Unsupported(f'{path}: truncated track header ({e})') from None
        jpg = _pread(fd, size, off)
        if len(jpg) != size or jpg[:2] != b'\xff\xd8':
            raise ValueError(f'{path}: bad embedded JPEG')
        return head, jpg
    finally:
        os.close(fd)


def read_head(path):
    """CR3 header bytes up to mdat (the part read_cr3 returns as head), without the full JPEG"""
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_BINARY', 0))   # O_BINARY: Windows only
    try:
        if hasattr(os, 'posix_fadvise'):                          # not on Windows
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_RANDOM)
        head = _pread(fd, 768 * 1024, 0)                  # lseek + read where os.pread is missing
        pos = 0
        while pos + 16 <= len(head):
            size, typ = struct.unpack_from('>I4s', head, pos)
            if size == 1:
                size = struct.unpack_from('>Q', head, pos + 8)[0]
            if typ == b'mdat':
                return head[:pos]
            if size < 8:
                break
            pos += size
            if pos + 16 > len(head):
                head += _pread(fd, pos + 64 * 1024 - len(head), len(head))
        return head
    finally:
        os.close(fd)
