# SPDX-License-Identifier: GPL-3.0-or-later
"""Pre-capture state and the Press Mark of a Canon CR3 (R5 Mark II): which frames of a burst were taken
before the full shutter press.

With pre-capture on, the camera buffers frames while the shutter is half pressed and writes the buffered
frames before the frames taken after the full press. No tag names the first frame after the full press.
Two values of the maker notes show it, measured on about 700 frames of three cards (notes/2026-10-04-precapture-press-mark.md):

  pc_on   Custom Functions 2 (maker-note tag 0x0099), record 0x010c, fourth value: 768 = pre-capture on,
          -3840 = off. (field/fastmeta.py does not read this tag; the page's exiftool name is
          CanonCustom_Functions2_0x010c.)
  pm_gap  Canon CameraInfo block (tag 0x000d, 4608 bytes, in the CTMD timed-metadata record of the CR3, after
          the header that field/cr3.py reads): u16 at byte 6 minus u16 at byte 4, modulo 65536 as a signed
          number. In one shutter press it stays at its first value while buffered frames are written, then
          rises (one half per frame at High and High+, one per frame at Low).

read(path, head) returns {'pc_on': 1 / 0 / nan, 'pm_gap': int / nan} from the CR3 header bytes and two small
reads of the file (no decode); annotate(fr) turns the rows of a scored folder (sorted by burst and i) into one
precap dict per row: {on, press_idx, idx_in_press, n_buffer}. The Press Mark rule is PRESS_BACK frames before the
first rise of the gap: see mark() and press_index(). Frames back from the mark: High and High+ 3, Low 1, uncertainty +-1 frame; other drive modes get no press frame.
"""

import math, os, struct

import numpy as np

PRESS_BACK = {
    8: 3,
    5: 3,
    4: 1,
}  # ContinuousDrive code -> frames between the Press Mark and the press frame (High+, High, Low)
DRIVE_NAME = {8: 'High+', 5: 'High', 4: 'Low'}  # ContinuousDrive code -> name, for the tooltip
GAP_FACTOR = 2.5  # a frame gap above this many median intervals of the burst ends a press
GAP_MIN_MS = 150  # ... and at least this long (the slowest rate, Low at 200 ms, must not split on jitter)
ON_VALUE = 768  # Functions2 0x010c value 4: pre-capture on
OFF_VALUE = 0xFFFFF100  # -3840 as an unsigned 32-bit number: pre-capture off
_CTMD_BUF = 16384  # first bytes of the CTMD sample: the record headers and the IFD of the maker-note record


def _custom2(head):
    """values of record 0x010c of Custom Functions 2 in the CMT3 block of head, or None"""
    from . import fastmeta as fm

    try:
        _, bo, mn = fm._tiff(head, b'CMT3')
    except fm.ERRORS:
        return None
    e = mn.get(0x0099)
    if not e or bo != '<' or len(e[2]) < 8:
        return None
    w = struct.unpack_from('<%dI' % (len(e[2]) // 4), e[2])
    p, n = 2, w[1]  # w[0] = size in bytes, w[1] = number of groups; a group = id, size in bytes, record count
    for _ in range(min(n, 16)):
        if p + 3 > len(w):
            return None
        cnt = w[p + 2]
        p += 3
        for _ in range(min(cnt, 256)):
            if p + 2 > len(w):
                return None
            tag, k = w[p], w[p + 1]
            if tag == 0x010C:
                return list(w[p + 2 : p + 2 + k])
            p += 2 + k
    return None


def _ctmd(head):
    """(file offset, size) of the first sample of the CTMD (timed metadata) track in the moov box of head, or None"""
    a = 0
    while a + 8 <= len(head):
        size, typ = struct.unpack_from('>I4s', head, a)
        if size < 8:
            return None
        if typ == b'moov':
            return _ctmd_in(head, a + 8, a + size)
        a += size
    return None


def _boxes(head, a, b):
    while a + 8 <= b:
        size, typ = struct.unpack_from('>I4s', head, a)
        if size < 8:
            return
        yield typ, a + 8, a + size
        a += size


def _ctmd_in(head, a, b):
    for typ, x, y in _boxes(head, a, b):
        if typ != b'trak':
            continue
        stbl = None
        for t1, x1, y1 in _boxes(head, x, y):
            for t2, x2, y2 in _boxes(head, x1, y1) if t1 == b'mdia' else ():
                for t3, x3, y3 in _boxes(head, x2, y2) if t2 == b'minf' else ():
                    if t3 == b'stbl':
                        stbl = (x3, y3)
        if not stbl:
            continue
        kids = {t: (x1, y1) for t, x1, y1 in _boxes(head, *stbl)}
        if b'CTMD' not in head[slice(*kids[b'stsd'])] if b'stsd' in kids else True:
            continue
        if b'stsz' not in kids or not (b'co64' in kids or b'stco' in kids):
            return None
        sz = kids[b'stsz'][0]
        size = struct.unpack_from('>I', head, sz + 4)[0] or struct.unpack_from('>I', head, sz + 12)[0]
        if b'co64' in kids:
            off = struct.unpack_from('>Q', head, kids[b'co64'][0] + 8)[0]
        else:
            off = struct.unpack_from('>I', head, kids[b'stco'][0] + 8)[0]
        return off, size
    return None


def _gap(path, head):
    """the press marker counter gap of the CameraInfo block of the CTMD sample, or None"""
    loc = _ctmd(head)
    if not loc:
        return None
    off, size = loc
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
    try:
        buf = os.pread(fd, min(size, _CTMD_BUF), off) if hasattr(os, 'pread') else None
        if buf is None:
            os.lseek(fd, off, 0)
            buf = os.read(fd, min(size, _CTMD_BUF))

        def rd(a, n):  # n bytes at sample offset a
            if a + n <= len(buf):
                return buf[a : a + n]
            if hasattr(os, 'pread'):
                return os.pread(fd, n, off + a)
            os.lseek(fd, off + a, 0)
            return os.read(fd, n)

        pos = 0
        for _ in range(40):
            if pos + 12 > size:
                return None
            rsize, rtype = struct.unpack('<IH', rd(pos, 6))
            if rsize < 12:
                return None
            t = pos + 20  # after the 12-byte record header and the 8 bytes before the TIFF header
            if rtype >= 7 and rsize > 28 and rd(t, 4) == b'II*\0':
                ifd = struct.unpack('<I', rd(t + 4, 4))[0]
                n = struct.unpack('<H', rd(t + ifd, 2))[0]
                ents = rd(t + ifd + 2, 12 * min(n, 512))
                for i in range(len(ents) // 12):
                    tag, ty, cnt, v = struct.unpack_from('<HHII', ents, 12 * i)
                    if tag == 0x000D and ty == 7 and cnt >= 8:
                        a, b = struct.unpack('<HH', rd(t + v + 4, 4))
                        return ((b - a + 32768) & 0xFFFF) - 32768
            pos += rsize
    except (struct.error, OSError):
        return None
    finally:
        os.close(fd)
    return None


def read(path, head):
    """{'pc_on': 1 (pre-capture on) / 0 (off) / nan (unknown), 'pm_gap': the press marker counter gap (int) / nan}
    of the CR3 at path; head = its header bytes (cr3.read_cr3). Never raises: a file this reader does not
    understand gives NaN for both."""
    out = dict(pc_on=np.nan, pm_gap=np.nan)
    try:
        v = _custom2(head)
        if v and len(v) > 3:
            if v[3] == ON_VALUE:
                out['pc_on'] = 1
            elif v[3] == OFF_VALUE:
                out['pc_on'] = 0
        g = _gap(path, head)
        if g is not None:
            out['pm_gap'] = g
    except (struct.error, OSError, ValueError):
        pass
    return out


def mark(gaps):
    """index of the first frame of a press whose gap is above the gap of frame 0 and stays above it to the end of
    the press, or None (gaps: the pm_gap of each frame of one press in order; NaN counts as missing, no mark)"""
    g = np.asarray(gaps, float)
    if len(g) < 2 or not np.isfinite(g).all():
        return None
    above = g > g[0]
    if not above[-1]:
        return None
    # first index i >= 1 with above[j] for every j >= i: one past the last index that is not above
    bad = np.flatnonzero(~above[1:]) + 1
    i = int(bad[-1]) + 1 if len(bad) else 1
    return i if i < len(g) else None


def press_index(mk, drive):
    """press frame index in the press from the mark index mk and the ContinuousDrive code (frames before it
    were written from the buffer), or None for a drive mode the Press Mark was not measured for"""
    back = PRESS_BACK.get(drive)
    return None if back is None else max(0, int(mk) - back)


def split(ts, drive=None, pc=None):
    """press numbers (0, 1, ...) of the frames of one burst in time order: a new press starts where the gap to
    the previous frame is above GAP_FACTOR times the burst's median interval (and GAP_MIN_MS), or the drive or
    pc_on value changes (ts in seconds, drive and pc: per-frame sequences or None)"""
    ts = np.asarray(ts, float)
    n = len(ts)
    if n == 0:
        return np.zeros(0, int)
    dt = np.diff(ts) * 1000.0
    med = float(np.median(dt)) if len(dt) else 0.0
    new = dt > max(GAP_FACTOR * med, GAP_MIN_MS)
    for seq in (drive, pc):
        if seq is not None:
            s = np.asarray(seq, object)
            new |= s[1:] != s[:-1]
    return np.concatenate([[0], np.cumsum(new)]).astype(int)


def annotate(fr):
    """one precap entry per row of fr (a scored folder frame table with burst, i, ts, pc_on, pm_gap and
    ContinuousDrive, rows in burst and capture order): None for a frame without pre-capture data or with
    pre-capture off, else {on: True, press_idx: index of the press frame inside its press or None (no mark
    found: the press ended in the buffer or was too short), idx_in_press: this frame's index in its press,
    n_buffer: frames of this press before the press frame (0 when press_idx is None), press: press number in
    the burst, drive: the ContinuousDrive text}"""
    n = len(fr)
    out = [None] * n
    if n == 0 or 'pc_on' not in fr or 'pm_gap' not in fr:
        return out
    on = fr['pc_on'].to_numpy(float)
    gap = fr['pm_gap'].to_numpy(float)
    ts = fr['ts'].to_numpy(float) if 'ts' in fr else np.full(n, np.nan)
    drive = fr['ContinuousDrive'].to_numpy(object) if 'ContinuousDrive' in fr else np.full(n, None, object)
    bursts = fr['burst'].to_numpy()
    start = 0
    while start < n:
        end = start
        while end < n and bursts[end] == bursts[start]:
            end += 1
        sl = slice(start, end)
        if np.isfinite(ts[sl]).all():
            pn = split(ts[sl], drive[sl], on[sl])
        else:
            pn = np.zeros(end - start, int)
        for p in np.unique(pn):
            idx = np.flatnonzero(pn == p) + start
            if not (on[idx] == 1).all():
                continue
            code = _drive_code(drive[idx[0]])
            mk = mark(gap[idx]) if np.isfinite(gap[idx]).all() else None
            pi = press_index(mk, code) if mk is not None else None
            for k, j in enumerate(idx):
                out[j] = dict(
                    on=True,
                    press_idx=pi,
                    idx_in_press=k,
                    n_buffer=pi if pi is not None else 0,
                    press=int(p),
                    drive=None
                    if drive[j] is None or (isinstance(drive[j], float) and math.isnan(drive[j]))
                    else str(drive[j]),
                )
        start = end
    return out


def _drive_code(text):
    """ContinuousDrive text as the fast reader gives it -> exiftool -n code (8 High+, 5 High, 4 Low), else None"""
    if not isinstance(text, str):
        return None
    t = text.lower()
    if 'high+' in t:
        return 8
    if 'high' in t:
        return 5
    if 'low' in t:
        return 4
    return None
