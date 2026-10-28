# SPDX-License-Identifier: GPL-3.0-or-later
"""CR3 maker-note reader: the tags of field/meta.py without exiftool, from the crxfast library.

meta.ExifTool.meta() writes the CR3 header to a temporary file and asks a persistent exiftool for about 45 tags;
that costs 55-100 ms per frame, more than all of the focus measurement. The C++ reader of crxfast
(crxfast_read_meta_buf and crxfast_read_meta_path, include/crxfast/meta.h) parses the same header bytes
(cr3.read_cr3) in about 0.1 ms: the CMT1 (IFD0), CMT2 (Exif IFD) and CMT3 (Canon maker notes) TIFF blocks of the
CR3's Canon uuid box and the Canon binary sub-directories that hold the tags. This module is only the ctypes
binding; the parser, the tables (generated from ExifTool 13.59 by crxfast/tools/gen_meta_tables.pl) and the
conversions live in crxfast. crxfast is required: there is no Python parser (require() exits at startup with the
build commands when the library or its metadata exports are missing).

meta(head) returns a dict with the same keys and values as meta.ExifTool.meta() (exiftool -j with
meta.exif_args(): numeric tags as ValueConv numbers, the others as exiftool's PrintConv text, numbers where
exiftool's JSON writes numbers). Where the reader is unsure (a raw value that is not in a lookup table, a missing or
malformed block, a tag source it does not model) it raises Unsupported, and the caller falls back to exiftool:
get(et, name, head) does that. Checked against the former Python parser on 9,381 frames and against exiftool
(analysis-scripts/pyopt/check_crxmeta.py, docs/CR3-COMPATIBILITY.md).

meta(head, strict=False) is the partial reader for a machine without exiftool: a raw value missing from a table
becomes exiftool's own "Unknown (N)" text, and a frame without AF information returns the other tags (no
ValidAFPoints, so the frame has no AF box). get() uses it, with source 'fast-partial', only when exiftool cannot be
started. meta(head, extra=True) also returns the second-tier keys (KEYS below and the keys listed in
crxfast/meta.h: lens limits, focus bracketing, RawBitDepth, focal-plane resolution, the body and lens serial numbers, the
body firmware, Canon_0x0099_010c).
"""

import ctypes as C
import json
import os

IC_E_FORMAT, IC_E_SMALL, IC_E_IO = -5, -3, -4  # imgcore ic_status codes
META_UNSUPPORTED = 2  # CRXFAST_META_UNSUPPORTED: the reader is unsure, ask exiftool
PARTIAL, MORE = 0x1, 0x2  # CRXFAST_META_PARTIAL, CRXFAST_META_MORE
EXPORTS = ('crxfast_read_meta_buf', 'crxfast_read_meta_path')  # what a crxfast build needs for this module
BUILD_HELP = (
    'crxfast (repository crxfast, ABI 2, with the metadata reader crxfast_read_meta_buf) is required. Build it next '
    'to this repository:\n'
    '  cmake -S ../crxfast -B ../crxfast/build -DCMAKE_BUILD_TYPE=Release\n'
    '  cmake --build ../crxfast/build --config Release\n'
    'or run launch.py, which builds it. To keep the library elsewhere, set MAGPIE_CANON_CRXFAST to its build folder '
    'or the library file (MAGPIE_CANON_CRXFAST=0 is not supported). See docs/getting-started/INSTALL.md.'
)

# R5 Mark II and RF maker-note tags that stock exiftool lacks (the exiftool fork branch canon-r5m2-makernotes) and that
# become row columns; the 13 before RawBitDepth need the CTMD read of an R5 Mark II (the file path)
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
    'RawBitDepth',  # bits per sample of the coded RAW (CMP1 box); any CRX body
    'SerialNumber',  # body serial (Exif BodySerialNumber); any body. Shown in the AF panel only, never in a Debug package
    'LensSerialNumber',  # lens serial (Exif); '0000000000' when the lens reports none. As SerialNumber
    'CanonFirmwareVersion',  # body firmware text ("Firmware Version 1.3.2", Canon maker notes 0x0007); any body
)


class Unsupported(Exception):
    pass


class CrxfastMissing(RuntimeError):
    """crxfast is missing, has the wrong ABI or lacks the metadata exports; str() says why and how to build it"""


def _lib():
    """the loaded crxfast library with the metadata exports typed; raises CrxfastMissing"""
    from . import rawcrop

    lib = rawcrop._crxfast()
    if lib is None:
        raise CrxfastMissing(f'{rawcrop._crx["why"]}\n{BUILD_HELP}')
    if not getattr(lib, '_meta_typed', False):
        for name in EXPORTS:
            if not hasattr(lib, name):
                raise CrxfastMissing(
                    f'the crxfast library {rawcrop._crx["path"]} has no {name}; rebuild it\n{BUILD_HELP}'
                )
        out = [C.c_int32, C.c_char_p, C.c_int32, C.POINTER(C.c_int32)]
        lib.crxfast_read_meta_buf.argtypes = [C.c_char_p, C.c_size_t] + out
        lib.crxfast_read_meta_buf.restype = C.c_int
        lib.crxfast_read_meta_path.argtypes = [C.c_char_p] + out
        lib.crxfast_read_meta_path.restype = C.c_int
        lib._meta_typed = True
    return lib


def require():
    """exit the process with the build commands when crxfast or its metadata exports are not available (program start)"""
    import sys

    try:
        _lib()
    except CrxfastMissing as e:
        sys.exit(f'error: {e}')


def _call(fn, first, flags):
    """one export call with the buffer retried once at the size it asks for; -> the parsed JSON dict"""
    cap = 8192
    ln = C.c_int32()
    for _ in range(2):
        buf = C.create_string_buffer(cap)
        st = fn(*first, flags, buf, cap, C.byref(ln))
        if st != IC_E_SMALL:
            break
        cap = ln.value + 1
    if st == 0:
        return json.loads(buf.value)
    why = (_lib().crxfast_last_error() or b'').decode(errors='replace')
    if st in (META_UNSUPPORTED, IC_E_FORMAT):
        raise Unsupported(why)
    if st == IC_E_IO:
        raise OSError(why or 'crxfast could not read the file')
    raise RuntimeError(f'crxfast metadata status {st}: {why}')


def meta(head, strict=True, extra=False, path=None):
    """the meta.exif_args() tags of a CR3 header (bytes up to mdat) as exiftool reports them.
    strict=False: the partial reader (module docstring), for use without exiftool only.
    extra=True: also the second-tier keys (module docstring); with path (the CR3 file) and an R5 Mark II also the
    CTMD CameraInfo keys, from one more read of ~17 KB near the end of the file. Raises Unsupported."""
    lib = _lib()
    flags = (0 if strict else PARTIAL) | (MORE if extra else 0)
    if extra and path is not None:
        try:
            return _call(lib.crxfast_read_meta_path, (os.fsencode(path),), flags)
        except OSError:  # the file cannot be read again: the header the caller holds, without the CTMD keys
            pass
    head = bytes(head)
    return _call(lib.crxfast_read_meta_buf, (head, len(head)), flags)


_ET = None
_ET_ERROR = None  # why exiftool could not be started in this process (None: not tried or running)
ERRORS = (Unsupported,)


def exiftool_error():
    """the reason exiftool is unavailable in this process, or None"""
    return _ET_ERROR


def get(et, name, head, extra=False, path=None):
    """meta(head), or exiftool where meta() is unsure (et: a meta.ExifTool; when None, one per process
    is started on first need and reused); -> (dict, source) with source 'fast' or 'exiftool'.
    When exiftool cannot be started (not installed), the partial reader: source 'fast-partial'.
    extra=True adds the second-tier keys (also when exiftool answered, from the partial reader), and, when path (the
    CR3 file) is given and the body is an R5 Mark II, the CTMD CameraInfo ones."""
    global _ET, _ET_ERROR
    try:
        return meta(head, extra=extra, path=path), 'fast'
    except ERRORS:
        pass
    if et is None and _ET_ERROR is None:
        if _ET is None:
            from . import meta as _m

            try:
                _ET = _m.ExifTool()
            except OSError as x:
                _ET_ERROR = f'exiftool could not be started ({x})'
        et = _ET
    if et is not None:
        try:
            e = et.meta(name, head)
        except (OSError, RuntimeError) as x:  # exiftool died or its pipe broke
            if et is _ET:
                _ET, _ET_ERROR = None, f'exiftool failed ({x})'
            else:
                raise
        else:
            if extra:
                add_extra(e, head, path)
            return e, 'exiftool'
    return meta(head, strict=False, extra=extra, path=path), 'fast-partial'


def lacks_extra(row):
    """True when a cached CR3 frame row has none of the KEYS columns yet (key absent; a value None counts as
    present): the row was cached before those tags existed"""
    return 'error' not in row and any(k not in row for k in KEYS)


def extra_values(path):
    """-> {key: value or None} for every KEYS of the CR3 at path, from the metadata head only (header plus, on an R5
    Mark II, one ~17 KB read of the CTMD CameraInfo; about 2 ms), or None when the head cannot be read.
    Backfills rows cached before the tags existed (af_viewer.Store._backfill, af_field.py)."""
    from . import cr3

    try:
        e, _ = get(None, os.path.basename(path), cr3.read_head(path), extra=True, path=path)
    except CrxfastMissing:
        raise
    except Exception:
        return None
    return {k: e.get(k) for k in KEYS}


def add_extra(e, head, path=None):
    """add the KEYS tags to a metadata dict e that exiftool produced (exiftool's stock tables lack them): the CMT3 ones
    from the header, and the CTMD CameraInfo ones when path is given"""
    try:
        x = meta(head, strict=False, extra=True, path=path)
    except ERRORS:
        return
    e.update({k: x[k] for k in KEYS if k in x})
