"""Sensor- and magnification-aware optics: one place for the numbers that depend on the camera and the lens.
Everything is read from the file's own tags. No table is keyed by camera or lens model. What the file does not
say stays unknown (None or NaN), and the callers then leave the dependent measure out.

  sensor_diag_of(head, jpg, w, h)   sensor diagonal (mm) of a file: Canon ExifIFD FocalPlaneXResolution /
                                    FocalPlaneYResolution (with FocalPlaneResolutionUnit) times the image size those
                                    resolutions refer to (ExifIFD image width and height); None when a tag is missing
  sensor(fr)                        sensor diagonal (mm) of a frame row and where it came from: the row's sensor_diag
                                    (the Olympus maker note FocalPlaneDiagonal, or the Canon value above), else None
  pitch_from_diag(diag, W, H)       pixel pitch (um) of a W x H image: diag / hypot(W, H). Holds for any crop or
                                    downscale, because the diagonal of the image area is scaled with the image
  coc_mm(diag)                      circle of confusion (mm): 0.03 mm scaled by sensor diagonal / full-frame diagonal;
                                    None when the diagonal is unknown
  magnification(fr)                 thin-lens m = f / (s - f) from the focal length f and the focus distance s, only
                                    when s >= 4 f; otherwise m is None and the reason is given
  n_eff(N, m)                       effective f-number N (1 + m): what diffraction and exposure see; None without m
  dof_mm(N, c, m)                   total depth of field 2 N c (1 + m) / m^2; None when N, c or m is unknown

The focus-distance tag s is taken as the object distance of the thin lens, as the viewer has always done (the tag
is measured from the focal plane; the offset is about one focal length and is not known for telephoto lenses).
A thin lens cannot focus nearer than 4 f from the sensor, so a distance below 4 f gives no magnification. No lens
data sheet is used: macro lenses that shorten their focal length at close focus (focus breathing) are not modelled.
No magnification tag is known in the Canon or Olympus maker notes read here.
Standard library only.
"""
import math
import struct

FF_DIAG = math.hypot(36.0, 24.0)
COC_FF_MM = 0.03                 # circle of confusion of a full-frame sensor
COC_SNAP = 0.01                  # a diagonal within 1 % of full frame gives exactly COC_FF_MM
UNIT_MM = {2: 25.4, 3: 10.0, 4: 1.0}     # EXIF FocalPlaneResolutionUnit: inch, centimetre, millimetre
SRC_TAGS = 'sensor size tags of the file (maker note FocalPlaneDiagonal or EXIF focal-plane resolution)'


def _f(v):
    try:
        v = float(v)
        return v if math.isfinite(v) else math.nan
    except (TypeError, ValueError):
        return math.nan


def diag_from_resolution(xres, yres, unit, w, h):
    """sensor diagonal in mm from FocalPlaneX/YResolution (pixels per unit), the unit tag (2 inch, 3 cm, 4 mm; 2 when
    the tag is absent) and the width and height in pixels those resolutions refer to; None when one is missing"""
    xres, yres, w, h = _f(xres), _f(yres), _f(w), _f(h)
    mm = UNIT_MM.get(2 if unit is None else int(unit))
    if not (mm and xres > 0 and yres > 0 and w > 0 and h > 0):
        return None
    return math.hypot(w * mm / xres, h * mm / yres)


def _rat(buf, bo):
    n, d = struct.unpack_from(bo + 'II', buf, 0)
    return n / d if d else math.nan


def _int(entry, bo):
    typ, _, v = entry
    return struct.unpack_from(bo + ('H' if typ == 3 else 'I'), v, 0)[0]


def diag_from_head(head, w=None, h=None):
    """sensor diagonal (mm) from the Exif IFD (CMT2 box) of a CR3 header; w, h: image size used when the IFD has none"""
    if not head:
        return None
    try:
        from . import fastmeta
        _, bo, ex = fastmeta._tiff(head, b'CMT2')
        if 0xa20e not in ex or 0xa20f not in ex:
            return None
        unit = struct.unpack_from(bo + 'H', ex[0xa210][2], 0)[0] if 0xa210 in ex else None
        ew = _int(ex[0xa002], bo) if 0xa002 in ex else w
        eh = _int(ex[0xa003], bo) if 0xa003 in ex else h
        return diag_from_resolution(_rat(ex[0xa20e][2], bo), _rat(ex[0xa20f][2], bo), unit, ew, eh)
    except Exception:
        return None


def diag_from_jpeg(jpg, w=None, h=None):
    """sensor diagonal (mm) from the Exif IFD of JPEG bytes"""
    try:
        import io
        from PIL import Image
        ex = Image.open(io.BytesIO(jpg)).getexif().get_ifd(0x8769)
        if not (ex.get(0xa20e) and ex.get(0xa20f)):
            return None
        return diag_from_resolution(float(ex[0xa20e]), float(ex[0xa20f]), ex.get(0xa210), ex.get(0xa002) or w, ex.get(0xa003) or h)
    except Exception:
        return None


def sensor_diag_of(head=None, jpg=None, w=None, h=None):
    """the sensor diagonal (mm) a CR3 header or a JPEG carries in its focal-plane resolution tags, or None"""
    d = diag_from_head(head, w, h) if head else None
    if d is None and jpg:
        d = diag_from_jpeg(jpg, w, h)
    return d


def sensor(fr):
    """-> (diagonal in mm or None, source text) of the frame row's sensor"""
    d = _f((fr or {}).get('sensor_diag'))
    if d > 0:
        return d, SRC_TAGS
    return None, 'no sensor size in the file'


def pitch_from_diag(diag, w, h):
    """-> pixel pitch in um of a w x h image whose area has diagonal diag (mm), or NaN"""
    if not (diag and w and h and diag > 0):
        return math.nan
    return 1000.0 * diag / math.hypot(w, h)


def coc_mm(diag):
    """circle of confusion in mm: 0.03 for a full-frame diagonal, else scaled by the diagonal; None when unknown"""
    if not (diag and diag > 0):
        return None
    r = diag / FF_DIAG
    return COC_FF_MM if abs(r - 1.0) <= COC_SNAP else COC_FF_MM * r


def coc_of(fr):
    return coc_mm(sensor(fr)[0])


def magnification(fr):
    """-> dict(m, src, s_obj, f_eff): thin-lens magnification f / (s - f) (None when unknown), what it comes from or
    why it is unknown, the object distance in mm (the focus-distance tag), the focal length. Frame row keys: fl,
    fd_img or fd_mm (mm)"""
    f = _f(fr.get('fl'))
    d = _f(fr.get('fd_img'))
    if not d > 0:
        d = _f(fr.get('fd_mm'))
    out = dict(m=None, src='', s_obj=math.nan, f_eff=f)
    if not f > 0:
        out['src'] = 'unknown (no focal length)'
    elif not d > 0:
        out['src'] = 'unknown (no focus distance)'
    elif d < 4.0 * f:
        out['src'] = 'unknown (closer than thin-lens limit)'
    else:
        out.update(m=f / (d - f), src='thin lens from the focus distance', s_obj=d)
    return out


def n_eff(n, m):
    """effective f-number N (1 + m); None when m is unknown (no diffraction floor then)"""
    n = _f(n)
    return n * (1.0 + m) if m is not None and math.isfinite(n) else None


def dof_mm(n, c, m):
    """total depth of field in mm for f-number n, circle of confusion c (mm) and magnification m; None when unknown"""
    n = _f(n)
    if m is None or c is None or not (m > 0 and n > 0):
        return None
    return 2.0 * n * c * (1.0 + m) / (m * m)
