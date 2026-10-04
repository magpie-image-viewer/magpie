# SPDX-License-Identifier: GPL-3.0-or-later
"""Direct CR3 maker-note reader: the tags of field/meta.py without exiftool.

meta.ExifTool.meta() writes the CR3 header to a temporary file and asks a persistent exiftool
for about 45 tags; that costs 55-100 ms per frame, more than all of the focus measurement.
This module parses the same header bytes (cr3.read_cr3) with struct: the CMT1 (IFD0),
CMT2 (Exif IFD) and CMT3 (Canon maker notes) TIFF blocks of the CR3's Canon uuid box, and the
Canon binary sub-directories that hold the tags (CameraSettings 0x0001, ShotInfo 0x0004,
AFInfo2 0x0026 / AFInfo3 0x003c, FileInfo 0x0093, Processing 0x00a0, LightingOpt 0x4018,
LogInfo 0x4026, AFConfig 0x4028, RawBurstInfo 0x403f, LevelInfo 0x4059, the raw tag 0x4058,
LensModel 0x0095).

meta(head) returns a dict with the same keys and values as meta.ExifTool.meta() (exiftool -j
with meta.exif_args(): numeric tags as ValueConv numbers, the others as exiftool's PrintConv
text, numbers where exiftool's JSON writes numbers). The conversions, conditions, directory
validation (Canon::Validate: the first word of a binary directory is its size, else exiftool
skips the directory) and tag priorities follow ExifTool 13.59 (field/fastmeta_tables.py).
Where this reader is unsure (a raw value that is not in a lookup table, a missing or malformed
block, a tag source this reader does not model) it raises Unsupported, and the caller falls
back to exiftool: get(et, name, head) does that. Checked against exiftool on every frame of
the R5 II test set (analysis-scripts/pyopt/check_fastmeta.py) and on CR3 samples of 30 Canon
bodies from 2018 to 2025 (analysis-scripts/cr3compat/check_samples.py, docs/CR3-COMPATIBILITY.md).

meta(head, strict=False) is the partial reader for a machine without exiftool: a raw value
missing from a table becomes exiftool's own "Unknown (N)" text, and a frame without AF
information returns the other tags (no ValidAFPoints, so the frame has no AF box). get() uses
it, with source 'fast-partial', only when exiftool cannot be started.
"""

import os, re, struct
from .fastmeta_tables import T
from . import r5m2tags


class Unsupported(Exception):
    pass


_TSIZE = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4}
_HEX = {'PictureStyle', 'AFTrackingSensitivity', 'AFAccelDecelTracking'}  # exiftool PrintHex tags
_XMP_UUID = bytes.fromhex('be7acfcb97a942e89c71999491e3afac')
# XMP namespaces whose tags share names with the tags read here (Orientation, FNumber, LensModel,
# Sharpness ...): exiftool would merge them, this reader does not
_XMP_NS = re.compile(rb'xmlns:(tiff|exif|exifEX|aux)=')


def _ifd(buf, off, bo):
    """entries of one TIFF IFD at off (relative to buf = the TIFF block): {tag: (type, count, value bytes)}"""
    n = struct.unpack_from(bo + 'H', buf, off)[0]
    out = {}
    for i in range(n):
        tag, typ, cnt = struct.unpack_from(bo + 'HHI', buf, off + 2 + 12 * i)
        size = _TSIZE.get(typ, 1) * cnt
        if size <= 4:
            v = buf[off + 10 + 12 * i : off + 10 + 12 * i + size]
        else:
            p = struct.unpack_from(bo + 'I', buf, off + 10 + 12 * i)[0]
            v = buf[p : p + size]
            if len(v) != size:
                raise Unsupported(f'tag {tag:#x} out of range')
        out[tag] = (typ, cnt, v)
    return out


def _tiff(head, name):
    i = head.find(name)
    if i < 4:
        raise Unsupported(f'no {name!r} box')
    size = struct.unpack_from('>I', head, i - 4)[0]
    if size < 16 or i - 4 + size > len(head):
        raise Unsupported(f'{name!r} box size {size} out of range')
    buf = head[i + 4 : i - 4 + size]
    bo = {b'II': '<', b'MM': '>'}.get(bytes(buf[:2]))
    if bo is None:
        raise Unsupported(f'{name!r} is not TIFF')
    return buf, bo, _ifd(buf, struct.unpack_from(bo + 'I', buf, 4)[0], bo)


def _ascii(e):
    return e[2].split(b'\0', 1)[0].decode('utf-8', 'replace').strip()


def _rational(e, bo, signed=False):
    n, d = struct.unpack_from(bo + ('ii' if signed else 'II'), e[2], 0)
    return n / d if d else float('nan')


def _num(v):
    """a float as exiftool's JSON writes it: an integer when integral, else 15 significant digits"""
    if v == int(v) and abs(v) < 1e15:
        return int(v)
    return float('%.15g' % v)


def _arr(e, bo, fmt):
    n = len(e[2]) // struct.calcsize(fmt)
    return struct.unpack_from(bo + fmt * n, e[2], 0)


def _look(name, v):
    t = T[name]
    if v not in t:
        raise Unsupported(f'{name} = {v} not in the table')
    return t[v]


def _look_partial(name, v):
    """exiftool's PrintConv for a raw value missing from the table: "Unknown (N)" (hex for PrintHex tags)"""
    t = T[name]
    if v in t:
        return t[v]
    return f'Unknown (0x{v & 0xFFFFFFFFFFFFFFFF:x})' if name in _HEX else f'Unknown ({v})'


def _valid(mn, tag, bo):
    """Canon::Validate: the first int16u of a binary sub-directory is its size in bytes; exiftool skips the
    whole directory when it is not"""
    if tag not in mn:
        return False
    raw = mn[tag][2]
    return len(raw) >= 2 and struct.unpack_from(bo + 'H', raw, 0)[0] == len(raw)


def _sharpness(v):
    """CameraSettings Sharpness PrintConv ('$val > 0 ? "+$val" : $val'), as exiftool's JSON writes it"""
    return f'+{v}' if v > 0 else v


def meta(head, strict=True, extra=False):
    """the meta.exif_args() tags of a CR3 header (bytes up to mdat) as exiftool reports them.
    strict=False: the partial reader (module docstring), for use without exiftool only.
    extra=True: also the R5 Mark II / RF tags of the exiftool fork that stock exiftool lacks and that the CMT3
    maker notes hold (field/r5m2tags.py maker_note_tags: Extender, ExitPupilCode, CameraTemperature2/3,
    BlackoutFreeShooting, the lens drive counts); the keys exiftool reports are unchanged"""
    head = memoryview(head).tobytes() if not isinstance(head, bytes) else head
    look = _look if strict else _look_partial
    _, bo0, ifd0 = _tiff(head, b'CMT1')
    _, bo2, exif = _tiff(head, b'CMT2')
    mbuf, bo, mn = _tiff(head, b'CMT3')
    if strict:
        # tag sources exiftool would merge into these tags and this reader does not model
        if 0xA40A in exif:
            raise Unsupported('Exif Sharpness tag present')
        if 0x0012 in mn:
            raise Unsupported('old AFInfo 0x0012 present')
        x = head.find(_XMP_UUID)
        if x >= 0 and _XMP_NS.search(head, x, x + 65536):
            raise Unsupported('XMP with tiff/exif/aux tags')
    out = {}
    if 0x110 in ifd0:
        out['Model'] = _ascii(ifd0[0x110])
    model = out.get('Model', '')
    if 0x112 in ifd0:
        out['Orientation'] = look('Orientation', struct.unpack_from(bo0 + 'H', ifd0[0x112][2])[0])
    # Exif IFD
    if 0x829A in exif:
        out['ExposureTime'] = _num(_rational(exif[0x829A], bo2))
    if 0x829D in exif:
        out['FNumber'] = _num(_rational(exif[0x829D], bo2))
    if 0x8827 in exif:
        out['ISO'] = struct.unpack_from(bo2 + 'H', exif[0x8827][2])[0]
    if 0x9204 in exif:  # ExifIFD ExposureCompensation (signed rational, EV)
        out['ExposureCompensation'] = _num(_rational(exif[0x9204], bo2, signed=True))
    if 0x9003 in exif:
        dto = _ascii(exif[0x9003])
        sub = _ascii(exif[0x9291]) if 0x9291 in exif else ''
        off = _ascii(exif[0x9011]) if 0x9011 in exif else ''
        if dto:
            out['SubSecDateTimeOriginal'] = dto + ('.' + sub if sub else '') + off
        elif strict:
            raise Unsupported('empty DateTimeOriginal')
    if 0xA434 in exif:
        out['LensModel'] = _ascii(exif[0xA434])
    if 0x920A in exif:
        out['FocalLength'] = _num(_rational(exif[0x920A], bo2))
    # Canon maker notes: binary sub-directories, in tag order (a later priority-1 tag overrides an earlier
    # one; a Priority 0 tag is only stored when the tag is still absent)
    cs = _arr(mn[0x0001], bo, 'h') if _valid(mn, 0x0001, bo) else None
    fi = None
    if cs is not None:
        if len(cs) > 3:
            out['Quality'] = look('Quality', cs[3])
        if len(cs) > 5:
            out['ContinuousDrive'] = look('ContinuousDrive', cs[5])
        if len(cs) > 7:
            out['FocusMode'] = look('FocusMode', cs[7])
        if len(cs) > 17:
            out['MeteringMode'] = look('MeteringMode', cs[17])
        if len(cs) > 20:
            out['CanonExposureMode'] = look('CanonExposureMode', cs[20])
        if len(cs) > 15 and cs[15] != 0x7FFF:
            out['Sharpness'] = _sharpness(cs[15])
        if len(cs) > 34 and cs[34] != -1:  # RawConv: -1 = not reported
            out['ImageStabilization'] = look('ImageStabilization', cs[34])
    if 0x0002 in mn and 'FocalLength' not in out:  # CanonFocalLength [1] / FocalUnits: Priority 0, zero = undef
        fl = _arr(mn[0x0002], bo, 'H')
        if len(fl) > 1 and fl[1]:
            fu = cs[25] if cs is not None and len(cs) > 25 and cs[25] else 1
            out['FocalLength'] = _num(fl[1] / fu)
    si = _arr(mn[0x0004], bo, 'h') if _valid(mn, 0x0004, bo) else None
    if si is not None:
        if len(si) > 3:
            out['MeasuredEV'] = _num(si[3] / 32 + 5)
        if len(si) > 7:
            out['WhiteBalance'] = look('WhiteBalance', si[7])
        if len(si) > 9:
            out['SequenceNumber'] = si[9]
        siu = _arr(mn[0x0004], bo, 'H')
        if len(siu) > 20 and siu[19]:
            out['FocusDistanceUpper'] = _num(siu[19] / 100)
            out['FocusDistanceLower'] = _num(siu[20] / 100)
    for tag in (0x0026, 0x003C):  # AFInfo2, then AFInfo3 (later one wins, as in exiftool)
        if tag not in mn:
            continue
        raw = mn[tag][2]
        if tag == 0x0026 and raw[:4] == b'\0\0\0\0':
            continue
        if not _valid(mn, tag, bo):
            continue
        a = struct.unpack_from(bo + 'H' * 8, raw, 0)
        n = a[2]
        need = 16 + 8 * n + 2 * ((n + 15) // 16)
        if len(raw) < need:
            if strict:
                raise Unsupported('short AFInfo')
            continue
        out['AFAreaMode'] = look('AFAreaMode', a[1])
        out['NumAFPoints'], out['ValidAFPoints'] = a[2], a[3]
        out['AFImageWidth'], out['AFImageHeight'] = a[6], a[7]
        p = 16
        for k in ('AFAreaWidths', 'AFAreaHeights', 'AFAreaXPositions', 'AFAreaYPositions'):
            out[k] = ' '.join(map(str, struct.unpack_from(bo + 'h' * n, raw, p)))
            p += 2 * n
        bits = struct.unpack_from(bo + 'h' * ((n + 15) // 16), raw, p)
        lst = [str(16 * j + i) for j, v in enumerate(bits) for i in range(16) if v & (1 << i)]
        out['AFPointsInFocus'] = ','.join(lst) if lst else '(none)'
        if len(lst) == 1:
            out['AFPointsInFocus'] = int(lst[0])
    if _valid(mn, 0x0093, bo):  # FileInfo (FocusDistance here overrides ShotInfo's)
        fi = _arr(mn[0x0093], bo, 'h')
        fiu = _arr(mn[0x0093], bo, 'H')
        if len(fiu) > 21 and fiu[20]:
            out['FocusDistanceUpper'] = _num(fiu[20] / 100)
            out['FocusDistanceLower'] = _num(fiu[21] / 100)
        if len(fi) > 23:
            out['ShutterMode'] = look('ShutterMode', fi[23])
        if len(fiu) > 61:
            out['RFLensType'] = look('RFLensType', fiu[61])
    if 0x0095 in mn:
        out['LensModel'] = _ascii(mn[0x0095])
    if _valid(mn, 0x00A0, bo):  # ProcessingInfo
        pr = _arr(mn[0x00A0], bo, 'h')
        if len(pr) > 2 and 'Sharpness' not in out and not re.search(r'\b(20D|350D|REBEL XT|Kiss Digital N)\b', model):
            out['Sharpness'] = pr[2]  # Priority 0
        if len(pr) > 10:
            out['PictureStyle'] = look('PictureStyle', pr[10])
    if _valid(mn, 0x4018, bo):
        lo = _arr(mn[0x4018], bo, 'i')
        if len(lo) > 5:
            out['HighISONoiseReduction'] = look('HighISONoiseReduction', lo[5])
    if _valid(mn, 0x4026, bo):  # LogInfo: a PRIORITY 0 table
        lg = _arr(mn[0x4026], bo, 'i')
        if len(lg) > 6 and lg[6] != 0x7FFFFFFF and 'Sharpness' not in out:
            out['Sharpness'] = lg[6]
    if _valid(mn, 0x4028, bo):  # AFConfig
        ac = _arr(mn[0x4028], bo, 'i')
        for i, k in ((2, 'AFTrackingSensitivity'), (3, 'AFAccelDecelTracking')):
            if len(ac) > i:
                out[k] = T[k].get(ac[i], ac[i])  # OTHER => the number itself
        cond = bool(re.search(r'EOS-1D X|EOS R', model))
        for i, k in (
            (5, 'AIServoFirstImage'),
            (6, 'AIServoSecondImage'),
            (19, 'InitialAFPointInServo'),
            (20, 'SubjectToDetect'),
            (21, 'SubjectSwitching'),
            (24, 'EyeDetection'),
            (26, 'WholeAreaTracking'),
            (27, 'ServoAFCharacteristics'),
            (28, 'CaseAutoSetting'),
            (29, 'ActionPriority'),
        ):
            if i == 19 and not cond:
                continue
            if len(ac) > i:
                out[k] = look(k, ac[i])
    if _valid(mn, 0x403F, bo):
        rb = _arr(mn[0x403F], bo, 'I')
        if len(rb) > 1:
            out['RawBurstImageNum'] = rb[1]
    if 0x4058 in mn:
        out['Canon_0x4058'] = ' '.join(map(str, _arr(mn[0x4058], bo, 'I')))
    if _valid(mn, 0x4059, bo):  # LevelInfo
        lv = _arr(mn[0x4059], bo, 'i')
        if len(lv) > 5:
            r, p = lv[4], lv[5]
            r = r - 3600 if r > 1800 else r
            p = p - 3600 if p > 1800 else p
            out['RollAngle'] = _num(-r / 10)
            out['PitchAngle'] = _num(p / 10)
        if len(lv) > 7:
            out['FocalLength'] = _num(lv[7] / 10)
    if 'ValidAFPoints' not in out and strict:
        raise Unsupported('no AF info')
    if extra:
        out.update(r5m2tags.maker_note_tags(model, cs, fi, mn[0x4019][2] if 0x4019 in mn else None))
    return out


_ET = None
_ET_ERROR = None  # why exiftool could not be started in this process (None: not tried or running)
ERRORS = (Unsupported, struct.error, KeyError, IndexError, ValueError)


def exiftool_error():
    """the reason exiftool is unavailable in this process, or None"""
    return _ET_ERROR


def get(et, name, head, extra=False, path=None):
    """meta(head), or exiftool where meta() is unsure (et: a meta.ExifTool; when None, one per process
    is started on first need and reused); -> (dict, source) with source 'fast' or 'exiftool'.
    When exiftool cannot be started (not installed), the partial reader: source 'fast-partial'.
    extra=True adds the tags of field/r5m2tags.py: the CMT3 ones from the header (also when exiftool answered,
    from the partial reader), and, when path (the CR3 file) is given and the body is an R5 Mark II, the CTMD
    CameraInfo ones (one more read of ~17 KB near the end of the file)."""
    e, src = _get(et, name, head, extra)
    if extra and path is not None:
        e.update(r5m2tags.tags(path, head, e.get('Model')))
    return e, src


def lacks_extra(row):
    """True when a cached CR3 frame row has none of the r5m2tags.KEYS columns yet (key absent; a value None counts as
    present): the row was cached before those tags existed"""
    return 'error' not in row and any(k not in row for k in r5m2tags.KEYS)


def extra_values(path):
    """-> {key: value or None} for every r5m2tags.KEYS of the CR3 at path, from the metadata head only (header plus,
    on an R5 Mark II, one ~17 KB read of the CTMD CameraInfo; about 2 ms), or None when the head cannot be read.
    Backfills rows cached before the tags existed (af_viewer.Store._backfill, af_field.py)."""
    from . import cr3

    try:
        e, _ = get(None, os.path.basename(path), cr3.read_head(path), extra=True, path=path)
    except Exception:
        return None
    return {k: e.get(k) for k in r5m2tags.KEYS}


def add_extra(e, head, path=None):
    """add the tags of field/r5m2tags.py to a metadata dict e that exiftool produced (exiftool's stock tables lack
    them): the CMT3 ones from the header, and the CTMD CameraInfo ones when path is given"""
    try:
        x = meta(head, strict=False, extra=True)
        e.update({k: x[k] for k in r5m2tags.KEYS if k in x})
    except ERRORS:
        pass
    if path is not None:
        e.update(r5m2tags.tags(path, head, e.get('Model')))


def _get(et, name, head, extra):
    global _ET, _ET_ERROR
    try:
        return meta(head, extra=extra), 'fast'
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
                add_extra(e, head)
            return e, 'exiftool'
    return meta(head, strict=False, extra=extra), 'fast-partial'
