# SPDX-License-Identifier: GPL-3.0-or-later
"""Olympus ORF files: metadata, AF box and the image the analysis measures.

The runtime analyses the full-size JPEG of a frame. A CR3 carries one; an ORF does not. So this module
gives the pipeline an equivalent:

  read(path)      EXIF-like dict with the keys the pipeline reads from a CR3 (Model, LensModel, FocalLength,
                  FNumber, ISO, ExposureTime, SubSecDateTimeOriginal, FocusMode, Orientation, ValidAFPoints
                  and the AF* keys of Canon rows) plus the Olympus keys (FocalPlaneDiagonal, FocusStep*,
                  FocusDistance in mm, DriveMode shot number, FocusBracketStepSize, AFAreas, ...). Read-only,
                  stdlib only, about 1 ms per file. The file is opened 'rb' and never written.
  image_jpeg(path)  JPEG bytes of the image to measure, see below.

Image source (MAGPIE_ORF_SOURCE):
  raw      (default) the RAW is developed with rawpy (optional; LibRaw) into the full sensor crop
           (the maker notes' crop size, else the raw size of the file) and encoded as a JPEG (quality 93, 4:4:4) so that every
           consumer of the "full-size JPEG" (tjdec crops, focusmap, libview, the page) runs unchanged.
           Develop rule, fixed and deterministic: camera white balance, sRGB output, 8 bit, gamma
           2.222/4.5 (sRGB), no auto brightness (bright 1.0), demosaic AHD, no denoise, no extra
           sharpening, LibRaw default highlight clipping, no rotation (Orientation stays a tag).
           Tone: the RAW is developed in 16-bit linear light, box-downscaled to the size of the embedded preview
           (decoded at 1/8) and, per colour channel, a monotone lookup linear -> preview value is fitted from the
           pixel pairs (median of the preview per log-spaced bin of develop value, running max, 0 stays 0, held
           above the top bin) and applied to every pixel. So the develop shows the camera's own exposure, contrast
           curve and colour rendering, and stays sharp (a pointwise map, no filter). Read from the file only;
           without a preview, or when its aspect (w/h) differs from the develop's by more than 1 % (16:9, 1:1 or
           3:2 aspect setting: the pixels would not align), the plain 8-bit LibRaw develop (gamma 2.222/4.5) is used. DEV_V orfdev3.
           Without rawpy this falls back to 'preview' (source_used() says so; the viewer logs it).
  preview  the camera JPEG embedded in the maker notes: cheap, but it is the camera's processed picture at a
           lower linear resolution than the RAW (0.69 on the E-M5 Mark II).

The developed JPEG is kept in the folder MAGPIE_ORF_CACHE (the viewer sets it to <state>/orf) so that no
frame is developed twice across processes; without it a small in-process cache holds the last frames.
DEV_V is part of the cache key: change it when the develop rule changes.

Autofocus (camera used AF, FocusProcess 'AF Used'): AFPointSelected (fractions of the image) is the AF
point the camera chose and gives the box centre. AFAreas (Olympus stores up to 64 areas as four bytes
x0 y0 x1 y1, 0..255 of the image) can be one fixed centre box whatever the point is (E-M5 Mark II, C-AF), so it
gives only the box size. Box size, in order: the rectangle of AFPointSelected when its two pairs differ; else
the AFAreas: kept as they are when the point lies inside one of them, otherwise the first area's size centred
on the point and clamped to the image; else AF_BOX_FRAC. Without AFPointSelected the AFAreas are the boxes.
Manual focus, or no area and no point: no box (the viewer says 'manual focus').
"""

import hashlib, io, os, struct, threading
import numpy as np
from collections import OrderedDict

DEV_V = 'orfdev3'
JPEG_Q = 93
ORIENT = {
    1: 'Horizontal (normal)',
    2: 'Mirror horizontal',
    3: 'Rotate 180',
    4: 'Mirror vertical',
    5: 'Mirror horizontal and rotate 270 CW',
    6: 'Rotate 90 CW',
    7: 'Mirror horizontal and rotate 90 CW',
    8: 'Rotate 270 CW',
}
FOCUS_MODE = {
    0: 'Single AF',
    1: 'Sequential shooting AF',
    2: 'Continuous AF',
    3: 'Multi AF',
    4: 'Face Detect',
    10: 'MF',
}
DRIVE = {
    0: 'Single Shot',
    1: 'Continuous Shooting',
    2: 'Exposure Bracketing',
    3: 'White Balance Bracketing',
    4: 'Exposure+WB Bracketing',
    5: 'Focus Bracketing',
}
AF_BOX_FRAC = 0.06  # last fallback only: box side as a fraction of the image height, when the file has an AFPointSelected but no size (no rectangle in it, no AFAreas)
_TSIZE = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4}
_FMT = {1: 'B', 3: 'H', 4: 'I', 6: 'b', 7: 'B', 8: 'h', 9: 'i', 11: 'f', 12: 'd', 13: 'I'}
HEAD_MAX = 1 << 20


class NotOrf(ValueError):
    pass


def is_orf(path):
    return str(path).lower().endswith('.orf')


class _Tiff:
    """random-access TIFF directory reader over an open file (little or big endian)"""

    def __init__(self, f, size):
        self.f, self.size = f, size
        h = self._at(0, 8)
        if h[:2] == b'II':
            self.bo = '<'
        elif h[:2] == b'MM':
            self.bo = '>'
        else:
            raise NotOrf('not a TIFF file')
        if h[2:4] not in (b'RO', b'RS', b'OR', b'SR', b'*\0', b'\0*'):
            raise NotOrf('not an ORF (magic %r)' % (h[2:4],))
        self.first = struct.unpack(self.bo + 'I', h[4:8])[0]

    def _at(self, off, n):
        self.f.seek(off)
        return self.f.read(n)

    def ifd(self, off, base=0):
        """{tag: (type, count, raw bytes)} of the directory at file offset off; value offsets are base + value"""
        n = struct.unpack(self.bo + 'H', self._at(off, 2))[0]
        if not 0 < n < 512:
            raise NotOrf('bad directory at %d' % off)
        ent = self._at(off + 2, 12 * n)
        out = {}
        for i in range(n):
            tag, typ, cnt = struct.unpack_from(self.bo + 'HHI', ent, 12 * i)
            size = _TSIZE.get(typ, 1) * cnt
            if size <= 4:
                v = ent[12 * i + 8 : 12 * i + 8 + size]
            else:
                p = struct.unpack_from(self.bo + 'I', ent, 12 * i + 8)[0] + base
                if p + size > self.size:
                    continue
                v = self._at(p, size) if size <= HEAD_MAX else b''  # the maker note can hold the preview
            out[tag] = (typ, cnt, v)
        return out

    def vals(self, ent):
        typ, cnt, v = ent
        if typ == 2:
            return v.split(b'\0', 1)[0].decode('latin-1').strip()
        if typ in (5, 10):
            fmt = 'I' if typ == 5 else 'i'
            w = struct.unpack(self.bo + fmt * (2 * cnt), v)
            return [(w[2 * i] / w[2 * i + 1]) if w[2 * i + 1] else float('nan') for i in range(cnt)]
        if typ in _FMT:
            return list(struct.unpack(self.bo + _FMT[typ] * cnt, v))
        return v


def _one(vals):
    return vals[0] if isinstance(vals, list) and vals else vals


def _fmt_time(s):
    return s.replace('-', ':') if s else None


def read(path):
    """EXIF-like dict of one ORF (module docstring); raises NotOrf / OSError"""
    with open(path, 'rb') as f:
        f.seek(0, 2)
        size = f.tell()
        t = _Tiff(f, size)
        ifd0 = t.ifd(t.first)
        e = {}
        g = lambda d, k: t.vals(d[k]) if k in d else None
        e['Make'] = g(ifd0, 0x010F)
        e['Model'] = g(ifd0, 0x0110)
        o = _one(g(ifd0, 0x0112))
        e['Orientation'] = ORIENT.get(o, 'Horizontal (normal)')
        e['RawImageWidth'], e['RawImageHeight'] = _one(g(ifd0, 0x0100)), _one(g(ifd0, 0x0101))
        exif = t.ifd(_one(g(ifd0, 0x8769))) if 0x8769 in ifd0 else {}
        x = _one(g(exif, 0x829A))
        e['ExposureTime'] = x
        e['FNumber'] = _one(g(exif, 0x829D))
        e['ISO'] = _one(g(exif, 0x8827))
        e['ExposureCompensation'] = _one(g(exif, 0x9204))
        e['FocalLength'] = _one(g(exif, 0x920A))
        e['LensModel'] = g(exif, 0xA434)
        dt = g(exif, 0x9003)
        e['DateTimeOriginal'] = dt
        sub = g(exif, 0x9291)
        e['SubSecDateTimeOriginal'] = dt if not sub else '%s.%s' % (dt, str(sub).strip())
        if 0x927C not in exif:
            return e
        # maker note: 'OLYMPUS\0II\3\0' + IFD, offsets relative to the start of the maker note
        mpos, _ = _raw_entry(t, _one(g(ifd0, 0x8769)), 0x927C)
        head = t._at(mpos, 12)
        if not head.startswith(b'OLYMPUS'):
            raise NotOrf('no Olympus maker note')
        mt = _Tiff.__new__(_Tiff)
        mt.f, mt.size, mt.bo = f, size, '<' if head[8:10] == b'II' else '>'
        mif = mt.ifd(mpos + 12, base=mpos)
        sub_ifd = lambda tag: mt.ifd(mpos + _one(mt.vals(mif[tag])), base=mpos) if tag in mif else {}
        eq, cs, fi, ip = sub_ifd(0x2010), sub_ifd(0x2020), sub_ifd(0x2050), sub_ifd(0x2040)
        for tag, key in ((0x612, 'CropLeft'), (0x613, 'CropTop'), (0x614, 'CropWidth'), (0x615, 'CropHeight')):
            if tag in ip:
                e[key] = int(_one(mt.vals(ip[tag])))
        if not e['LensModel']:
            e['LensModel'] = mt.vals(eq[0x203]) if 0x203 in eq else None
        e['CameraType'] = mt.vals(eq[0x100]) if 0x100 in eq else None
        if 0x103 in eq:
            e['FocalPlaneDiagonal'] = _one(mt.vals(eq[0x103]))
        if 0x101 in cs and 0x102 in cs:
            e['PreviewImageStart'] = mpos + _one(mt.vals(cs[0x101]))  # relative to the maker note
            e['PreviewImageLength'] = _one(mt.vals(cs[0x102]))
        fm = mt.vals(cs[0x301]) if 0x301 in cs else []
        e['FocusMode'] = FOCUS_MODE.get(fm[0], 'Unknown (%s)' % fm[0]) if fm else None
        fp = mt.vals(cs[0x302]) if 0x302 in cs else []
        af_used = bool(fp and fp[0] == 1)
        e['FocusProcess'] = 'AF Used' if af_used else 'AF Not Used'
        areas = [v for v in (mt.vals(cs[0x304]) if 0x304 in cs else []) if v]
        sel = mt.vals(cs[0x305]) if 0x305 in cs else []
        e['AFAreas'] = areas
        e['AFPointSelected'] = [v for v in sel[1:]] if len(sel) >= 5 and sel[1] == sel[1] else None
        if 0x308 in cs:
            e['FocusBracketStepSize'] = _one(mt.vals(cs[0x308]))
        dm = mt.vals(cs[0x600]) if 0x600 in cs else []
        if dm:
            e['DriveMode'] = DRIVE.get(dm[0], 'Drive %s' % dm[0])
            if len(dm) > 1 and dm[1]:
                e['DriveShot'] = int(dm[1])
        if 0x301 in fi:
            e['FocusStepCount'] = _one(mt.vals(fi[0x301]))
        if 0x303 in fi:
            e['FocusStepInfinity'] = _one(mt.vals(fi[0x303]))
        if 0x304 in fi:
            e['FocusStepNear'] = _one(mt.vals(fi[0x304]))
        if 0x305 in fi and len(fi[0x305][2]) >= 8:
            v = struct.unpack(mt.bo + 'I', fi[0x305][2][:4])[0]  # numerator of the rational: millimetres
            if v not in (0, 0xFFFFFFFF):
                e['FocusDistanceMM'] = float(v)
        _af_keys(e, af_used, path)
    return e


def _raw_entry(t, exif_off, tag):
    """(file offset, byte count) of a value stored outside its directory entry"""
    n = struct.unpack(t.bo + 'H', t._at(exif_off, 2))[0]
    ent = t._at(exif_off + 2, 12 * n)
    for i in range(n):
        tg, typ, cnt = struct.unpack_from(t.bo + 'HHI', ent, 12 * i)
        if tg == tag:
            return struct.unpack_from(t.bo + 'I', ent, 12 * i + 8)[0], _TSIZE.get(typ, 1) * cnt
    raise NotOrf('tag %#x missing' % tag)


def _preview_size(path, e):
    """(width, height) from the start-of-frame marker of the embedded preview JPEG, or None"""
    start, n = e.get('PreviewImageStart'), e.get('PreviewImageLength')
    if not start or not n or not path:
        return None
    try:
        with open(path, 'rb') as f:
            f.seek(start)
            b = f.read(min(int(n), 65536))
    except OSError:
        return None
    i = 2
    while b[:2] == b'\xff\xd8' and i + 9 <= len(b):
        if b[i] != 0xFF:
            return None
        m = b[i + 1]
        if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack('>HH', b[i + 5 : i + 9])
            return (w, h) if w and h else None
        i += 2 + struct.unpack('>H', b[i + 2 : i + 4])[0]
    return None


def crop_size(e, path=None):
    """(width, height) of the picture the camera keeps: the crop of the maker notes, else the raw size of the
    file, else the size of the embedded preview (read from `path`); None when the file gives none of them"""
    w, h = e.get('CropWidth') or e.get('RawImageWidth'), e.get('CropHeight') or e.get('RawImageHeight')
    if w and h:
        return int(w), int(h)
    return _preview_size(path, e)


def _areas_frac(e):
    out = []
    for v in e.get('AFAreas') or []:
        x0, y0, x1, y1 = struct.unpack('4B', struct.pack('>I', int(v)))
        if x1 > x0 and y1 > y0:
            out.append((x0 / 255.0, y0 / 255.0, x1 / 255.0, y1 / 255.0))
    return out


def _boxes_frac(e, af_used, size):
    """AF boxes as fractions (x0, y0, x1, y1) of the image; [] for manual focus.
    AFPointSelected, when valid, is the box centre; the size comes from the file: its own rectangle (two
    differing pairs), else the AFAreas (kept when the point is inside one; else the first area's size, centred
    on the point and clamped to the image), else AF_BOX_FRAC. Without the point the AFAreas are the boxes."""
    if not af_used:
        return []
    areas = _areas_frac(e)
    sel = e.get('AFPointSelected')
    if not sel or len(sel) < 2 or not (0 <= sel[0] <= 1 and 0 <= sel[1] <= 1):
        return areas
    px, py = sel[0], sel[1]
    if len(sel) >= 4 and sel[2] > sel[0] and sel[3] > sel[1] and 0 <= sel[2] <= 1 and 0 <= sel[3] <= 1:
        return [(sel[0], sel[1], sel[2], sel[3])]
    if areas:
        if any(x0 <= px <= x1 and y0 <= py <= y1 for x0, y0, x1, y1 in areas):
            return areas
        x0, y0, x1, y1 = areas[0]
        hw, hh = (x1 - x0) / 2, (y1 - y0) / 2
    else:
        hh = AF_BOX_FRAC / 2
        hw = hh * size[1] / float(size[0])
    cx, cy = min(max(px, hw), 1 - hw), min(max(py, hh), 1 - hh)
    return [(cx - hw, cy - hh, cx + hw, cy + hh)]


def _af_keys(e, af_used, path=None):
    """Canon-style AF keys (centre-relative positions, +y up, in AFImageWidth x AFImageHeight) so that
    meta.af_boxes and the row builders work unchanged; the image size is crop_size. When the file gives no
    size the frame has no AF boxes and AFBoxesNote says why."""
    size = crop_size(e, path)
    if size is None:
        e['ValidAFPoints'] = e['NumAFPoints'] = 0
        e['AFAreaMode'] = None
        e['AFBoxesNote'] = 'no image size in the file (maker-note crop, raw size and preview all missing)'
        return
    W, H = size
    boxes = _boxes_frac(e, af_used, size)
    e['AFImageWidth'], e['AFImageHeight'] = W, H
    e['ValidAFPoints'] = len(boxes)
    e['NumAFPoints'] = len(boxes)
    if boxes:
        ws, hs, xs, ys = [], [], [], []
        for x0, y0, x1, y1 in boxes:
            ws.append(int(round((x1 - x0) * W)))
            hs.append(int(round((y1 - y0) * H)))
            xs.append(int(round((x0 + x1) / 2 * W - W / 2)))
            ys.append(int(round(H / 2 - (y0 + y1) / 2 * H)))
        e['AFAreaWidths'], e['AFAreaHeights'] = ' '.join(map(str, ws)), ' '.join(map(str, hs))
        e['AFAreaXPositions'], e['AFAreaYPositions'] = ' '.join(map(str, xs)), ' '.join(map(str, ys))
        e['AFPointsInFocus'] = ','.join(map(str, range(len(boxes))))
    e['AFAreaMode'] = 'Olympus AF area' if boxes else ('Off (manual focus)' if not af_used else None)


# ---- image ---------------------------------------------------------------------------------------------------

_mem = OrderedDict()
_lock = threading.Lock()
_LOGGED = set()


def rawpy_ok():
    try:
        import rawpy  # noqa: F401

        return True
    except Exception:
        return False


def source_wanted():
    v = os.environ.get('MAGPIE_ORF_SOURCE', 'raw').strip().lower()
    return 'preview' if v == 'preview' else 'raw'


def source_used():
    """'raw' or 'preview': what image_jpeg returns now (raw without rawpy falls back to preview)"""
    return 'raw' if source_wanted() == 'raw' and rawpy_ok() else 'preview'


def source_note():
    """one sentence for the log or the page about the image source, or '' when it is what was asked for"""
    if source_wanted() == 'raw' and not rawpy_ok():
        return 'ORF: rawpy is not installed, measuring the camera preview JPEG instead of the developed RAW'
    return ''


_TONE_BINS = 96  # log-spaced bins of linear develop value, per colour channel
_TONE_MIN = 3  # samples a bin needs before its median counts
_TONE_ASPECT = 0.01  # the fit needs the preview and the develop to have the same aspect within this fraction
_TONE_DIV = 8  # the preview is decoded at 1/_TONE_DIV of its size for the fit


def _preview_small(path):
    """the embedded preview decoded at 1/_TONE_DIV as sRGB uint8 (h, w, 3), or None without a usable one"""
    try:
        from PIL import Image

        im = Image.open(io.BytesIO(preview_jpeg(path)))
        im.draft('RGB', (im.width // _TONE_DIV, im.height // _TONE_DIV))
        return np.asarray(im.convert('RGB'))
    except Exception:
        return None


def _box_down(a16, w, h):
    """uint16 (H, W, 3) -> float32 (h, w, 3), area average"""
    from PIL import Image

    out = np.empty((h, w, 3), 'float32')
    for c in range(3):
        out[..., c] = np.asarray(Image.fromarray(a16[..., c]).resize((w, h), Image.BOX))
    return out


def _tone_lut(x, y):
    """monotone uint16 -> uint8 lookup from paired samples: x linear develop values (float, 0..65535),
    y the camera preview's values at the same pixels. Median per log-spaced bin, running max for monotony,
    0 stays 0, held above the top populated bin."""
    lx = np.log1p(x.ravel())
    edges = np.linspace(0.0, np.log(65536.0), _TONE_BINS + 1)
    idx = np.clip(np.searchsorted(edges, lx, side='right') - 1, 0, _TONE_BINS - 1)
    hist = np.bincount(idx * 256 + y.ravel().astype('intp'), minlength=_TONE_BINS * 256).reshape(_TONE_BINS, 256)
    cnt = hist.sum(1)
    mx = np.bincount(idx, weights=lx, minlength=_TONE_BINS)
    med = (np.cumsum(hist, 1) * 2 >= cnt[:, None]).argmax(1)
    ok = cnt >= _TONE_MIN
    xs = np.concatenate([[0.0], mx[ok] / cnt[ok]])
    ys = np.maximum.accumulate(np.concatenate([[0.0], med[ok].astype('float64')]))
    lut = np.interp(np.log1p(np.arange(65536, dtype='float64')), xs, ys)
    return np.clip(np.rint(lut), 0, 255).astype('uint8')


def _tone_map(lin16, pv):
    """linear uint16 develop -> uint8 whose tone follows the camera preview pv (uint8, small), per channel"""
    h, w = pv.shape[:2]
    d = _box_down(lin16, w, h)
    out = np.empty(lin16.shape, 'uint8')
    for c in range(3):
        out[..., c] = _tone_lut(d[..., c], pv[..., c])[lin16[..., c]]
    return out


def develop(path):
    """the RAW of an ORF developed to an RGB uint8 array at the crop size (module docstring: the rule)"""
    import rawpy

    with rawpy.imread(str(path)) as r:
        z = r.sizes
        pv = _preview_small(path)
        cw, ch = (z.crop_width, z.crop_height) if z.crop_width and z.crop_height else (z.width, z.height)
        if pv is not None and abs((pv.shape[1] / pv.shape[0]) / (cw / ch) - 1.0) > _TONE_ASPECT:
            pv = None  # another aspect setting: the preview does not cover the develop's frame, no fit
        kw = dict(
            use_camera_wb=True,
            no_auto_bright=True,
            bright=1.0,
            output_color=rawpy.ColorSpace.sRGB,
            demosaic_algorithm=rawpy.DemosaicAlgorithm.AHD,
            user_flip=0,
            half_size=False,
            fbdd_noise_reduction=rawpy.FBDDNoiseReductionMode.Off,
        )
        if pv is None:
            rgb = r.postprocess(output_bps=8, gamma=(2.222, 4.5), **kw)
        else:
            rgb = r.postprocess(output_bps=16, gamma=(1, 1), **kw)
        if (z.crop_width, z.crop_height) != (rgb.shape[1], rgb.shape[0]) and z.crop_width and z.crop_height:
            x, y = z.crop_left_margin, z.crop_top_margin
            rgb = rgb[y : y + z.crop_height, x : x + z.crop_width]
        if pv is not None:
            rgb = _tone_map(rgb, pv)
        return rgb


def preview_jpeg(path, e=None):
    e = e or read(path)
    a, n = e.get('PreviewImageStart'), e.get('PreviewImageLength')
    if not a or not n:
        raise ValueError('no preview JPEG in the ORF maker notes')
    with open(path, 'rb') as f:
        f.seek(int(a))
        b = f.read(int(n))
    if b[:2] != b'\xff\xd8':
        raise ValueError('bad embedded preview JPEG')
    return b


def _key(path, src):
    st = os.stat(path)
    # file name, size and time, not the folder: an ORF that moved (or a disk mounted elsewhere) keeps its JPEG
    return hashlib.sha1(
        ('%s|%d|%d|%s|%s' % (os.path.basename(path), st.st_size, int(st.st_mtime), src, DEV_V)).encode()
    ).hexdigest()


def image_jpeg(path, e=None):
    """JPEG bytes of the image the analysis measures (module docstring); cached"""
    src = source_used()
    if src == 'preview':
        return preview_jpeg(path, e)
    key = _key(path, src)
    with _lock:
        if key in _mem:
            _mem.move_to_end(key)
            return _mem[key]
    cdir = os.environ.get('MAGPIE_ORF_CACHE', '').strip()
    fp = os.path.join(cdir, key + '.jpg') if cdir else None
    b = None
    if fp and os.path.isfile(fp):
        try:
            with open(fp, 'rb') as f:
                b = f.read()
        except OSError:
            b = None
    if not b:
        from PIL import Image

        out = io.BytesIO()
        Image.fromarray(develop(path)).save(out, 'JPEG', quality=JPEG_Q, subsampling=0)
        b = out.getvalue()
        if fp:
            try:
                os.makedirs(cdir, exist_ok=True)
                tmp = '%s.tmp%d' % (fp, os.getpid())
                with open(tmp, 'wb') as f:
                    f.write(b)
                os.replace(tmp, fp)
            except OSError:
                pass
    with _lock:
        _mem[key] = b
        while len(_mem) > 4:
            _mem.popitem(last=False)
    return b
