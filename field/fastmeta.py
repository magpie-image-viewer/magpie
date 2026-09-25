"""Direct CR3 maker-note reader: the tags of field/meta.py without exiftool.

meta.ExifTool.meta() writes the CR3 header to a temporary file and asks a persistent exiftool
for about 45 tags; that costs 55-100 ms per frame, more than all of the focus measurement.
This module parses the same header bytes (af_bird.read_cr3) with struct: the CMT1 (IFD0),
CMT2 (Exif IFD) and CMT3 (Canon maker notes) TIFF blocks of the CR3's Canon uuid box, and the
Canon binary sub-directories that hold the tags (CameraSettings 0x0001, ShotInfo 0x0004,
AFInfo2 0x0026 / AFInfo3 0x003c, FileInfo 0x0093, Processing 0x00a0, LightingOpt 0x4018,
AFConfig 0x4028, RawBurstInfo 0x403f, LevelInfo 0x4059, the raw tag 0x4058, LensModel 0x0095).

meta(head) returns a dict with the same keys and values as meta.ExifTool.meta() (exiftool -j
with meta.exif_args(): numeric tags as ValueConv numbers, the others as exiftool's PrintConv
text, numbers where exiftool's JSON writes numbers). The conversions and lookup tables follow
ExifTool 13.55 (field/fastmeta_tables.py). Where this reader is unsure (a raw value that is not
in a lookup table, a missing or malformed block) it raises Unsupported, and the caller falls
back to exiftool: get(et, name, head) does that. Checked against exiftool on every frame of
the r52 test set (analysis-scripts/pyopt/check_fastmeta.py).
"""
import struct
from .fastmeta_tables import T


class Unsupported(Exception):
    pass


_TSIZE = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4}


def _ifd(buf, off, bo):
    """entries of one TIFF IFD at off (relative to buf = the TIFF block): {tag: (type, count, value bytes)}"""
    n = struct.unpack_from(bo + 'H', buf, off)[0]
    out = {}
    for i in range(n):
        tag, typ, cnt = struct.unpack_from(bo + 'HHI', buf, off + 2 + 12 * i)
        size = _TSIZE.get(typ, 1) * cnt
        if size <= 4:
            v = buf[off + 10 + 12 * i: off + 10 + 12 * i + size]
        else:
            p = struct.unpack_from(bo + 'I', buf, off + 10 + 12 * i)[0]
            v = buf[p:p + size]
            if len(v) != size:
                raise Unsupported(f'tag {tag:#x} out of range')
        out[tag] = (typ, cnt, v)
    return out


def _tiff(head, name):
    i = head.find(name)
    if i < 4:
        raise Unsupported(f'no {name!r} box')
    size = struct.unpack_from('>I', head, i - 4)[0]
    buf = head[i + 4:i - 4 + size]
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


def meta(head):
    """the meta.exif_args() tags of a CR3 header (bytes up to mdat) as exiftool reports them"""
    head = memoryview(head).tobytes() if not isinstance(head, bytes) else head
    _, bo0, ifd0 = _tiff(head, b'CMT1')
    _, bo2, exif = _tiff(head, b'CMT2')
    mbuf, bo, mn = _tiff(head, b'CMT3')
    out = {}
    if 0x110 in ifd0:
        out['Model'] = _ascii(ifd0[0x110])
    if 0x112 in ifd0:
        out['Orientation'] = _look('Orientation', struct.unpack_from(bo0 + 'H', ifd0[0x112][2])[0])
    # Exif IFD
    if 0x829a in exif:
        out['ExposureTime'] = _num(_rational(exif[0x829a], bo2))
    if 0x829d in exif:
        out['FNumber'] = _num(_rational(exif[0x829d], bo2))
    if 0x8827 in exif:
        out['ISO'] = struct.unpack_from(bo2 + 'H', exif[0x8827][2])[0]
    if 0x9003 in exif:
        dto = _ascii(exif[0x9003])
        sub = _ascii(exif[0x9291]) if 0x9291 in exif else ''
        off = _ascii(exif[0x9011]) if 0x9011 in exif else ''
        if not dto:
            raise Unsupported('empty DateTimeOriginal')
        out['SubSecDateTimeOriginal'] = dto + ('.' + sub if sub else '') + off
    if 0xa434 in exif:
        out['LensModel'] = _ascii(exif[0xa434])
    if 0x920a in exif:
        out['FocalLength'] = _num(_rational(exif[0x920a], bo2))
    # Canon maker notes: binary sub-directories
    cs = _arr(mn[0x0001], bo, 'h') if 0x0001 in mn else None
    if cs is not None:
        if len(cs) > 5:
            out['ContinuousDrive'] = _look('ContinuousDrive', cs[5])
        if len(cs) > 7:
            out['FocusMode'] = _look('FocusMode', cs[7])
        if len(cs) > 34:
            out['ImageStabilization'] = _look('ImageStabilization', cs[34])
    if 0x0002 in mn:                               # CanonFocalLength: FocalLength = [1] / FocalUnits
        fl = _arr(mn[0x0002], bo, 'H')
        if len(fl) > 1:
            fu = cs[25] if cs is not None and len(cs) > 25 and cs[25] else 1
            out['FocalLength'] = _num(fl[1] / fu)
    si = _arr(mn[0x0004], bo, 'h') if 0x0004 in mn else None
    if si is not None:
        if len(si) > 3:
            out['MeasuredEV'] = _num(si[3] / 32 + 5)
        if len(si) > 9:
            out['SequenceNumber'] = si[9]
        siu = _arr(mn[0x0004], bo, 'H')
        if len(siu) > 20 and siu[19]:
            out['FocusDistanceUpper'] = _num(siu[19] / 100)
            out['FocusDistanceLower'] = _num(siu[20] / 100)
    for tag in (0x0026, 0x003c):                   # AFInfo2, then AFInfo3 (later one wins, as in exiftool)
        if tag not in mn:
            continue
        raw = mn[tag][2]
        if tag == 0x0026 and raw[:4] == b'\0\0\0\0':
            continue
        a = struct.unpack_from(bo + 'H' * 8, raw, 0)
        n = a[2]
        need = 16 + 8 * n + 2 * ((n + 15) // 16)
        if len(raw) < need:
            raise Unsupported('short AFInfo')
        out['AFAreaMode'] = _look('AFAreaMode', a[1])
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
    if 0x0093 in mn:                               # FileInfo
        fi = _arr(mn[0x0093], bo, 'h')
        fiu = _arr(mn[0x0093], bo, 'H')
        if len(fiu) > 21 and fiu[20]:
            out['FocusDistanceUpper'] = _num(fiu[20] / 100)
            out['FocusDistanceLower'] = _num(fiu[21] / 100)
        if len(fi) > 23:
            out['ShutterMode'] = _look('ShutterMode', fi[23])
        if len(fiu) > 61:
            out['RFLensType'] = _look('RFLensType', fiu[61])
    if 0x0095 in mn:
        out['LensModel'] = _ascii(mn[0x0095])
    if 0x00a0 in mn:                               # ProcessingInfo
        pr = _arr(mn[0x00a0], bo, 'h')
        if len(pr) > 2:
            out['Sharpness'] = pr[2]
        if len(pr) > 10:
            out['PictureStyle'] = _look('PictureStyle', pr[10])
    if 0x4018 in mn:
        lo = _arr(mn[0x4018], bo, 'i')
        if len(lo) > 5:
            out['HighISONoiseReduction'] = _look('HighISONoiseReduction', lo[5])
    if 0x4028 in mn:                               # AFConfig
        ac = _arr(mn[0x4028], bo, 'i')
        for i, k in ((2, 'AFTrackingSensitivity'), (3, 'AFAccelDecelTracking')):
            if len(ac) > i:
                out[k] = T[k].get(ac[i], ac[i])     # OTHER => the number itself
        for i, k in ((5, 'AIServoFirstImage'), (6, 'AIServoSecondImage'), (19, 'InitialAFPointInServo'),
                     (20, 'SubjectToDetect'), (21, 'SubjectSwitching'), (24, 'EyeDetection'),
                     (26, 'WholeAreaTracking'), (27, 'ServoAFCharacteristics'), (28, 'CaseAutoSetting'),
                     (29, 'ActionPriority')):
            if len(ac) > i:
                out[k] = _look(k, ac[i])
    if 0x403f in mn:
        rb = _arr(mn[0x403f], bo, 'I')
        if len(rb) > 1:
            out['RawBurstImageNum'] = rb[1]
    if 0x4058 in mn:
        out['Canon_0x4058'] = ' '.join(map(str, _arr(mn[0x4058], bo, 'I')))
    if 0x4059 in mn:                               # LevelInfo
        lv = _arr(mn[0x4059], bo, 'i')
        if len(lv) > 5:
            r, p = lv[4], lv[5]
            r = r - 3600 if r > 1800 else r
            p = p - 3600 if p > 1800 else p
            out['RollAngle'] = _num(-r / 10)
            out['PitchAngle'] = _num(p / 10)
        if len(lv) > 7:
            out['FocalLength'] = _num(lv[7] / 10)
    if 'ValidAFPoints' not in out:
        raise Unsupported('no AF info')
    return out


_ET = None


def get(et, name, head):
    """meta(head), or exiftool where meta() is unsure (et: a meta.ExifTool; when None, one per process
    is started on first need and reused); -> (dict, source) with source 'fast' or 'exiftool'"""
    global _ET
    try:
        return meta(head), 'fast'
    except (Unsupported, struct.error, KeyError, IndexError, ValueError):
        if et is None:
            if _ET is None:
                from . import meta as _m
                _ET = _m.ExifTool()
            et = _ET
        return et.meta(name, head), 'exiftool'
