# SPDX-License-Identifier: GPL-3.0-or-later
"""Canon EOS R5 Mark II maker-note tags that ExifTool's stock tables do not decode, read without exiftool.

The tags follow the exiftool fork branch canon-r5m2-makernotes (Canon.pm: CameraInfoR5m2, AFTrackingR5m2, FileInfo
16 / 26 / 87 / 88, CameraSettings 69, LensInfo 6 / 9 / 12). Two sources:

  - the CMT3 maker notes in the CR3 header (cheap, parsed by field/fastmeta.py already): maker_note_tags(), called
    by fastmeta.meta(head, extra=True);
  - the CameraInfo block (maker-note tag 0x000d, 4608 bytes) of the timed-metadata track (CTMD) of the CR3. It is
    not in the header: the first CTMD sample sits in mdat, near the end of the file, as a list of records (12-byte
    little-endian header: u32 size, u16 type, 6 bytes), and record type 8 holds a little-endian TIFF maker-note IFD.
    camera_info(path, head) finds the sample from the header's moov box and reads only ~12 KB of the sample plus
    the 4608 CameraInfo bytes (the sample is ~120 KB); camera_info_tags() decodes them. Only a file whose Model
    ends in R5m2 is read.

Values are the ones exiftool -j reports: enum tags as PrintConv text ('Unknown (N)' for a raw value missing from
a table), numeric tags as the ValueConv number, PowerOnTime as exiftool's local-time text. A tag that exiftool
leaves out (RawConv returning undef: zero PowerOnTime and file numbers) is left out here.
Checked against the fork by analysis-scripts/pyopt/check_r5m2_tags.py (notes/r5m2-maker-note-tags.md).
"""

import os, re, struct, time

R5M2 = re.compile(r'\bEOS R5m2$')
RMOUNT = re.compile(r'\bEOS R(P|\d+)?(m\d)?\b')  # exiftool's condition of FileInfo Extender

# the keys this module adds to a metadata dict (and the frame rows carry them as columns)
KEYS = (
    'Extender',
    'ExitPupilCode',
    'CameraTemperature2',
    'CameraTemperature3',
    'BlackoutFreeShooting',
    'LensFocusDriveCount',
    'LensDriveCount2',
    'LensInitializationCount',
    'PowerOnTime',
    'PowerOnFileNumber',
    'WakeFileNumber',
    'FormatFileNumber',
    'PowerOnDirectoryNumber',
    'BurstShotNumber',
    'ImageStabilizationMode',
    'AFSamplingRate',
    'AFDetectedSubject',
    'AFTrackingTarget',
    'AFDetectedParts',
    'AFTrackingArea',
    'AFEyeUsed',
)
CTMD_KEYS = KEYS[8:]  # the keys that need the CTMD read

_EXTENDER = {-1: 'None', 5: 'Extender RF1.4x', 6: 'Extender RF2x'}
_BLACKOUT = {0: 'On', 1: 'Off'}
_ISMODE = {-1: 'n/a', 0: 'Mode 1', 1: 'Mode 2', 2: 'Mode 3'}
_SUBJECT = {
    0: 'n/a',
    1: 'None',
    2: 'None',
    3: 'None',
    4: 'None',
    5: 'Person',
    6: 'Animal (cat)',
    7: 'Animal (dog or bird)',
    8: 'Animal (horse)',
    9: 'Vehicle',
}
_TARGET = {0: 'n/a', 1: 'None', 2: 'Head', 3: 'Body', 4: 'Face', 5: 'Eye'}
_PARTS = ('Head', 'Body', 'Face', 'Eye', 'Both Eyes')  # AFDetectedParts BITMASK, bit 0 first
_EYE = {0: 'n/a', 1: 'Left', 2: 'Right', 3: 'Unresolved'}
_LENS_TYPE_MACRO = 124  # FileInfo 16 is the macro magnification, not ExitPupilCode, for this LensType


def _look(table, v):
    return table.get(v, f'Unknown ({v})')


def is_r5m2(model):
    return bool(R5M2.search(model or ''))


def maker_note_tags(model, cs, fi, lens_info):
    """the CMT3-sourced tags of an R5 Mark II (and Extender of any RF-mount body) as a dict.
    model: the IFD0 Model text; cs: CameraSettings as signed 16-bit words (None when absent); fi: FileInfo as
    signed 16-bit words (None when absent); lens_info: the raw LensInfo (0x4019) bytes or None.
    Index conventions are exiftool's: a FileInfo / CameraSettings index is a word index, LensInfo's a byte index."""
    out = {}
    r5 = is_r5m2(model)
    if fi is not None:
        if r5 and len(fi) > 16 and not (cs is not None and len(cs) > 22 and cs[22] == _LENS_TYPE_MACRO):
            out['ExitPupilCode'] = fi[16]
        if len(fi) > 26 and RMOUNT.search(model or ''):
            out['Extender'] = _look(_EXTENDER, fi[26])
        if r5:
            for i, k in ((87, 'CameraTemperature2'), (88, 'CameraTemperature3')):
                if len(fi) > i:
                    out[k] = fi[i] - 128
    if r5 and cs is not None and len(cs) > 69:
        out['BlackoutFreeShooting'] = _look(_BLACKOUT, cs[69])
    if r5 and lens_info is not None:
        for i, k in ((6, 'LensFocusDriveCount'), (9, 'LensDriveCount2'), (12, 'LensInitializationCount')):
            if len(lens_info) >= i + 3:
                out[k] = int.from_bytes(lens_info[i : i + 3], 'big')
    return out


# ---- the CTMD CameraInfo block ----


def _pread(fd, n, off):
    if hasattr(os, 'pread'):
        return os.pread(fd, n, off)
    os.lseek(fd, off, os.SEEK_SET)  # Windows has no pread
    return os.read(fd, n)


def _ctmd_sample(head):
    """(file offset, size) of the first sample of the CTMD track, from the CR3 header bytes; None when absent.
    The sample table boxes are siblings of stsd, so the walk starts at the stsd box whose entry is CTMD."""
    i = head.find(b'CTMD')
    if i < 20 or head[i - 16 : i - 12] != b'stsd':
        return None
    pos, end = i - 20, len(head)
    size = off = None
    while pos + 8 <= end:
        bs, typ = struct.unpack_from('>I4s', head, pos)
        if bs < 8:
            break
        if typ == b'stsz':
            size = struct.unpack_from('>I', head, pos + 12)[0] or struct.unpack_from('>I', head, pos + 20)[0]
        elif typ == b'co64':
            off = struct.unpack_from('>Q', head, pos + 16)[0]
            break
        elif typ == b'stco':
            off = struct.unpack_from('>I', head, pos + 16)[0]
            break
        pos += bs
    return (off, size) if off is not None and size else None


def camera_info(path, head):
    """the 4608-byte CameraInfo block of the R5 Mark II CTMD sample of a CR3, and the TIFF byte order ('<' or
    '>'): (bytes, order), or None when the file has no CTMD track / the block is not where expected.
    Reads the first 12 KB of the sample (the record list up to the maker-note record's IFD) and the block."""
    span = _ctmd_sample(head)
    if span is None:
        return None
    off, size = span
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
    try:
        if hasattr(os, 'posix_fadvise'):
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_RANDOM)
        d = _pread(fd, min(size, 12288), off)

        def get(a, n):  # n bytes at sample offset a: from the first read, else a second read
            return d[a : a + n] if a + n <= len(d) else _pread(fd, n, off + a)

        pos = 0
        while pos + 12 <= len(d):
            rs, rt = struct.unpack_from('<IH', d, pos)
            if rs < 12 or pos + rs > size:
                return None
            if rt == 8:
                break
            pos += rs
        else:
            return None
        t = pos + 20  # the TIFF header follows 8 more bytes after the record header
        hd = get(t, 8)
        bo = {b'II': '<', b'MM': '>'}.get(hd[:2])
        if bo is None:
            return None
        ifd = t + struct.unpack_from(bo + 'I', hd, 4)[0]
        n = struct.unpack_from(bo + 'H', get(ifd, 2), 0)[0]
        ent = get(ifd + 2, 12 * n)
        for k in range(min(n, len(ent) // 12)):
            tag, typ, cnt, val = struct.unpack_from(bo + 'HHII', ent, 12 * k)
            if tag == 0x000D:
                if typ != 7 or cnt < 0x1123 or cnt > 65536 or t + val + cnt > pos + rs:
                    return None
                ci = get(t + val, cnt)
                return (ci, bo) if len(ci) == cnt else None
        return None
    finally:
        os.close(fd)


def camera_info_tags(ci, bo):
    """the CameraInfoR5m2 and AFTrackingR5m2 tags of a CameraInfo block (camera_info) as a dict"""
    out = {}
    u16 = lambda a: struct.unpack_from(bo + 'H', ci, a)[0]
    if len(ci) >= 0x084B + 4:
        v = struct.unpack_from(bo + 'I', ci, 0x084B)[0]
        if v:
            out['PowerOnTime'] = time.strftime('%Y:%m:%d %H:%M:%S', time.gmtime(v))
    if len(ci) >= 0x086B:
        for a, k in ((0x0861, 'FormatFileNumber'), (0x0865, 'PowerOnFileNumber'), (0x0869, 'WakeFileNumber')):
            if u16(a):
                out[k] = u16(a)
        out['PowerOnDirectoryNumber'] = u16(0x0867)
    if len(ci) >= 0x0F74:
        out['BurstShotNumber'] = struct.unpack_from('>I', ci, 0x0F70)[0]
    if len(ci) > 0x1122:
        v = ci[0x1122]
        out['ImageStabilizationMode'] = _look(_ISMODE, v - 256 if v > 127 else v)
    r = ci[2 : 2 + 168]  # the most recent AF tracking record
    if len(r) == 168 and r[:2] == b'\x15\0' and r[0x57] == 0 and r[0x78] == 0:
        out['AFSamplingRate'] = r[0x1A]
        out['AFDetectedSubject'] = _look(_SUBJECT, r[0x8B])
        out['AFTrackingTarget'] = _look(_TARGET, r[0x8F] & 0x0F)
        bits = (struct.unpack_from(bo + 'H', r, 0x92)[0] & 0x7C) >> 2
        out['AFDetectedParts'] = ', '.join(p for j, p in enumerate(_PARTS) if bits & (1 << j)) or '(none)'
        out['AFTrackingArea'] = ' '.join(map(str, struct.unpack_from(bo + 'HHHH', r, 0x94)))
        out['AFEyeUsed'] = _look(_EYE, r[0x9D] & 0x03)
    return out


def tags(path, head, model):
    """the CTMD-sourced tags of a CR3 as a dict ({} for a body other than the R5 Mark II or an unreadable block)"""
    if not is_r5m2(model):
        return {}
    try:
        got = camera_info(path, head)
    except (OSError, struct.error):
        return {}
    return camera_info_tags(*got) if got else {}
