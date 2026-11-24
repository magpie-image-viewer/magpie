# SPDX-License-Identifier: GPL-3.0-or-later
"""On-demand, display-only binding for crxfast's optional AF history export."""

import ctypes as C
import json
import math
import os

from field import imgapi, rawcrop

MAX_JSON = 65536  # bytes, including the terminating NUL
MAX_RECORDS = 32
CROP_FIELDS = {'margins', 'aspect_code', 'cropped_width', 'cropped_height', 'cropped_left', 'cropped_top'}
CRXFAST_AF_GEOMETRY_UNAVAILABLE = 4
TARGET_NAMES = {1: 'None', 2: 'Head', 3: 'Body', 4: 'Face', 5: 'Eye'}
RECORD_FIELDS = {'age_ms', 'area', 'raw', 'target', 'target_code'}  # every crxfast build of the export
FOCUS_LAYOUTS = ('168', 'r7')  # layouts whose records carry the AF focus distance step (focus_mm, newer crxfast builds)
META_PARTIAL = 0x1  # CRXFAST_META_PARTIAL: a value missing from a table reads as "Unknown (N)" instead of failing


def _focus_mode(lib, name):
    """The FocusMode text of the CR3 (crxfast's metadata reader, the same one the frame rows use), or None when the
    library has no reader or the file's metadata cannot be read: the caller then reads the ring as before."""
    fn = getattr(lib, 'crxfast_read_meta_path', None)
    if fn is None:
        return None
    try:
        fn.argtypes = [C.c_char_p, C.c_int32, C.c_char_p, C.c_int32, C.POINTER(C.c_int32)]
        fn.restype = C.c_int32
        size = C.c_int32()
        buf = C.create_string_buffer(MAX_JSON * 4)
        if fn(name, META_PARTIAL, buf, len(buf), C.byref(size)) != 0:
            return None
        mode = json.loads(buf.value.decode('utf-8')).get('FocusMode')
    except (OSError, ValueError, TypeError, AttributeError, UnicodeError, C.ArgumentError):
        return None
    return mode if isinstance(mode, str) else None


class RingError(Exception):
    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


def _integer(x):
    return type(x) is int


def _check_metadata_status(status):
    if status == 1:
        raise RingError('no_history', 'No AF ring history, or this camera is unsupported.')
    if status == 3:
        raise RingError('invalid', 'AF ring metadata is malformed.')
    if status == CRXFAST_AF_GEOMETRY_UNAVAILABLE:
        raise RingError('geometry_unavailable', 'AF image dimensions unavailable or conflicting; cannot draw ring.')


def _validate(d):
    """Return a strictly whitelisted history, rejecting invalid or unexpected decoder output."""
    if not isinstance(d, dict) or set(d) != {'af_width', 'af_height', 'source', 'layout', 'crop', 'records'}:
        raise ValueError('invalid history object')
    w, h, source, layout, crop, records = (
        d[k] for k in ('af_width', 'af_height', 'source', 'layout', 'crop', 'records')
    )
    if not (_integer(w) and _integer(h) and 0 < w <= 65535 and 0 < h <= 65535):
        raise ValueError('invalid AF image dimensions')
    if source not in ('cmt3', 'ctmd') or not isinstance(records, list) or not 1 <= len(records) <= MAX_RECORDS:
        raise ValueError('invalid source or records')
    if (
        layout not in ('168', '112', '128r3', '128r56', '64', 'r7')
        or not isinstance(crop, dict)
        or set(crop) != CROP_FIELDS
    ):
        raise ValueError('invalid layout or crop object')
    margins = crop['margins']
    if margins is not None and (
        not isinstance(margins, list) or len(margins) != 4 or not all(_integer(v) and 0 <= v <= 65535 for v in margins)
    ):
        raise ValueError('invalid crop margins')
    if not all(v is None or (_integer(v) and 0 <= v <= 0xFFFFFFFF) for k, v in crop.items() if k != 'margins'):
        raise ValueError('invalid crop metadata')
    out, previous = [], -1
    for r in records:
        # focus_mm: newer crxfast builds only; an older build's record without it reads as null
        if not isinstance(r, dict) or set(r) not in (RECORD_FIELDS, RECORD_FIELDS | {'focus_mm'}):
            raise ValueError('invalid record')
        age, area, raw, target, code = (r[k] for k in ('age_ms', 'area', 'raw', 'target', 'target_code'))
        focus = r.get('focus_mm')
        if (
            type(age) not in (int, float)
            or age > 2**53 - 1
            or (isinstance(age, float) and not math.isfinite(age))
            or age < 0
            or age < previous
        ):
            raise ValueError('invalid age')
        if not out and age != 0:
            raise ValueError('newest record is not age zero')
        previous = age
        if area is not None:
            if not isinstance(area, dict) or set(area) != {'cx', 'cy', 'w', 'h'}:
                raise ValueError('invalid area')
            if not all(_integer(v) and 0 <= v < 8192 for v in area.values()) or area['w'] == 0 or area['h'] == 0:
                raise ValueError('invalid area coordinates')
        if raw is not None:
            if not isinstance(raw, dict) or set(raw) != {'x', 'y'}:
                raise ValueError('invalid raw centre')
            if not all(_integer(v) and -32768 <= v <= 32767 for v in raw.values()):
                raise ValueError('invalid raw coordinates')
        if target is not None and target not in ('None', 'Head', 'Body', 'Face', 'Eye'):
            raise ValueError('invalid target')
        if code is not None and (not _integer(code) or not 0 <= code <= 255):
            raise ValueError('invalid target code')
        if target != TARGET_NAMES.get(code):
            raise ValueError('target name does not match code')
        # the AF focus distance step: mm, 'inf', or null (none yet, or a layout without the field)
        if focus is not None and focus != 'inf' and not (_integer(focus) and 0 < focus <= 65535):
            raise ValueError('invalid focus distance')
        if focus is not None and layout not in FOCUS_LAYOUTS:
            raise ValueError('focus distance on a layout without the field')
        if area is None and raw is None and layout != 'r7':
            raise ValueError('record has no geometry')
        # r7 (crxfast, unvalidated): area and raw like the R3 family (raw only for 64-byte records), no target; an
        # older crxfast build lists the sample times alone, so a ring of records without geometry is accepted whole.
        # 112 (crxfast, unvalidated: the second R5 Mark II ring): the tracked area only, every record has one
        if (
            (layout == '64' and area is not None)
            or (layout in ('64', '128r56', 'r7', '112') and (target is not None or code is not None))
            or (layout in ('128r56', '112') and raw is not None)
            or (layout == '112' and area is None)
        ):
            raise ValueError('record is inconsistent with layout')
        out.append(dict(age_ms=age, area=area, raw=raw, target=target, target_code=code, focus_mm=focus))
    if 0 < sum(r['area'] is None and r['raw'] is None for r in out) < len(out):
        raise ValueError('record has no geometry')
    return dict(af_width=w, af_height=h, source=source, layout=layout, crop=crop, records=out)


def read(path):
    """Read the ring from one CR3; absence, bad data and library errors are distinct."""
    lib = rawcrop._crxfast()
    fn = getattr(lib, 'crxfast_af_history_path', None) if lib else None
    if fn is None:
        raise RingError('library_unavailable', 'AF ring requires a newer crxfast library.')
    name = os.fsencode(path)
    mode = _focus_mode(lib, name)
    if mode is not None and mode.startswith('Manual Focus'):
        # owner, 2026-11-24: Manual Focus frames do not draw the AF ring (the AF point barely moves there)
        raise RingError('no_history', 'Manual focus: no AF position to draw.')
    fn.argtypes = [C.c_char_p, C.POINTER(C.c_char), C.c_int32, C.POINTER(C.c_int32)]
    fn.restype = C.c_int32
    size = C.c_int32()
    status = fn(name, None, 0, C.byref(size))
    _check_metadata_status(status)
    if status != imgapi.IC_E_SMALL:
        raise RingError('error', 'AF ring read failed (status %d).' % status)
    if not 0 < size.value < MAX_JSON:
        raise RingError('invalid', 'Invalid AF ring length.')
    cap = size.value + 1
    buf = C.create_string_buffer(cap)
    C.memset(buf, 0x7F, cap)
    status = fn(name, buf, cap, C.byref(size))
    _check_metadata_status(status)
    if status != imgapi.IC_OK:
        raise RingError('error', 'AF ring read failed (status %d).' % status)
    if size.value != cap - 1 or buf.raw[size.value] != 0 or b'\0' in buf.raw[: size.value]:
        raise RingError('invalid', 'Truncated AF ring data.')
    try:
        history = _validate(json.loads(buf.raw[: size.value].decode('utf-8')))
    except (UnicodeError, ValueError, TypeError, RecursionError):
        raise RingError('invalid', 'Invalid AF ring data.') from None
    if history['layout'] == 'r7' and not any(r['area'] or r['raw'] for r in history['records']):
        # an older crxfast build decodes the R7 ring as sample times alone: nothing to draw
        raise RingError(
            'no_history', 'This crxfast build reads only AF sample times from this camera (no AF position to draw).'
        )
    return history
