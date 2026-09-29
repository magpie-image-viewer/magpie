"""Sensor- and magnification-aware optics: one place for the numbers that depend on the camera and the lens.

  sensor(fr)                     sensor diagonal (mm) and where it came from
  pitch_from_diag(diag, W, H)    pixel pitch (um) of a W x H image: diag / hypot(W, H). Holds for any crop or
                                 downscale, because the diagonal of the image area is scaled with the image
  coc_mm(diag)                   circle of confusion (mm): 0.03 mm scaled by sensor diagonal / full-frame diagonal
  magnification(fr)              m = image size / object size, with a source string, and the thin-lens object
                                 distance that belongs to it
  n_eff(N, m)                    effective f-number N (1 + m): what diffraction and exposure see
  dof_mm(N, c, m)                total depth of field 2 N c (1 + m) / m^2 (equals 2 N c s^2 / f^2 far away)

The focus-distance tag s is taken as the object distance of the thin lens, m = f / (s - f), as the viewer has
always done (the tag is measured from the focal plane; the offset is about one focal length and is not known
for telephoto lenses). That is wrong close up: a thin lens cannot focus nearer than 4 f from the sensor, and
macro lenses shorten their focal length at close focus (focus breathing), so a 60 mm macro reaches 1:1 at
0.19 m instead of 0.24 m. For lenses in LENS_SPEC the spec-sheet minimum distance (from the focal plane) and
maximum magnification therefore set an effective focal length that runs from D_min m_max / (1 + m_max)^2 at the
minimum distance to the nominal one at BLEND x D_min, and D = f_eff (1 + m)^2 / m gives m from the tag.

No magnification tag is known in the Canon or Olympus maker notes read here; fr['mag_maker'] is honoured when a
future reader fills it. Standard library only.
"""
import math

FF_DIAG = math.hypot(36.0, 24.0)
COC_FF_MM = 0.03                 # circle of confusion of a full-frame sensor
COC_SNAP = 0.01                  # a diagonal within 1 % of full frame gives exactly COC_FF_MM
SENSOR_MM = {                    # sensor width by EXIF Model (3:2), when the file has no sensor diagonal
    'Canon EOS R5m2': 36.0, 'Canon EOS R5': 36.0, 'Canon EOS R6m2': 35.9, 'Canon EOS R6': 35.9,
    'Canon EOS R3': 36.0, 'Canon EOS R1': 36.0, 'Canon EOS R8': 35.9, 'Canon EOS RP': 35.9,
    'Canon EOS R': 36.0, 'Canon EOS R7': 22.3, 'Canon EOS R10': 22.3, 'Canon EOS R50': 22.3,
    'Canon EOS R100': 22.3,
}
SENSOR_DEFAULT_MM = 36.0
ASPECT = 2.0 / 3.0               # height / width of the table sensors
BLEND = 5.0                      # the effective focal length reaches the nominal one at BLEND x minimum distance
# lens spec sheets: (substring of the lower-case LensModel, minimum focus distance from the focal plane in mm,
# maximum magnification on the sensor)
LENS_SPEC = (
    ('m.60mm f2.8 macro', 190.0, 1.0),
    ('m.30mm f3.5 macro', 95.0, 1.0),
    ('100mm f2.8 l macro', 260.0, 1.4),
    ('rf-s35mm f1.8 macro', 160.0, 1.0),
)


def _f(v):
    try:
        v = float(v)
        return v if math.isfinite(v) else math.nan
    except (TypeError, ValueError):
        return math.nan


def sensor(fr):
    """-> (diagonal in mm, source text) of the frame row's sensor"""
    d = _f((fr or {}).get('sensor_diag'))
    if d > 0:
        return d, 'FocalPlaneDiagonal of the maker note'
    model = str((fr or {}).get('Model') or '')
    w = SENSOR_MM.get(model)
    if w:
        return w * math.hypot(1.0, ASPECT), f'{w:g} mm sensor width of the {model}'
    return SENSOR_DEFAULT_MM * math.hypot(1.0, ASPECT), f'assumed {SENSOR_DEFAULT_MM:g} mm sensor width'


def pitch_from_diag(diag, w, h):
    """-> pixel pitch in um of a w x h image whose area has diagonal diag (mm), or NaN"""
    if not (diag and w and h and diag > 0):
        return math.nan
    return 1000.0 * diag / math.hypot(w, h)


def coc_mm(diag):
    """circle of confusion in mm: 0.03 for a full-frame diagonal, else scaled by the diagonal"""
    if not (diag and diag > 0):
        return COC_FF_MM
    r = diag / FF_DIAG
    return COC_FF_MM if abs(r - 1.0) <= COC_SNAP else COC_FF_MM * r


def coc_of(fr):
    return coc_mm(sensor(fr)[0])


def lens_spec(lens_model):
    s = str(lens_model or '').lower()
    for key, dmin, mmax in LENS_SPEC:
        if key in s:
            return dmin, mmax
    return None


def _m_of_d(d, f):
    """thin-lens magnification for a subject at distance d (mm, focal plane to subject) and focal length f;
    NaN below 4 f"""
    r = d / f
    if r < 4.0:
        return math.nan
    u = r - 2.0
    return (u - math.sqrt(max(u * u - 4.0, 0.0))) / 2.0


def magnification(fr):
    """-> dict(m, src, s_obj, f_eff): magnification (NaN when unknown), where it comes from, the object distance in
    mm of the thin lens with that m (f (1 + m) / m, from the principal plane; NaN when m is), the focal length
    used. Frame row keys: fl, fd_img or fd_mm (mm), LensModel, mag_maker"""
    f = _f(fr.get('fl'))
    d = _f(fr.get('fd_img'))
    if not d > 0:
        d = _f(fr.get('fd_mm'))
    out = dict(m=math.nan, src='', s_obj=math.nan, f_eff=f)
    mk = _f(fr.get('mag_maker'))
    if mk > 0:
        m, src, fe = mk, 'maker note', f
    elif not (f > 0):
        out['src'] = 'no focal length'
        return out
    elif not d > 0:
        out['src'] = 'no focus distance'
        return out
    else:
        sp = lens_spec(fr.get('LensModel'))
        m, src, fe = math.nan, '', f
        if sp and d < BLEND * sp[0]:
            dmin, mmax = sp
            f_min = dmin * mmax / (1.0 + mmax) ** 2      # effective focal length at the minimum distance
            t = min(1.0, max(0.0, (d - dmin) / ((BLEND - 1.0) * dmin)))
            fe = f_min + (f - f_min) * t
            m = _m_of_d(d, fe)
            if not math.isfinite(m) or d <= dmin:
                m = mmax
            m = min(m, mmax)
            src = f'lens spec (1:{1 / mmax:.3g} at {dmin / 1000:g} m, focus breathing)'
        if not math.isfinite(m):
            if d <= f * 1.01:
                out['src'] = 'focus distance too close to the focal length for the thin lens, lens not in the spec table'
                return out
            m = f / (d - f)                       # the tag as the object distance of the thin lens, as before
            fe = f
            src = 'thin lens from the focus distance'
            out.update(m=m, src=src, f_eff=fe, s_obj=d)
            return out
    out.update(m=m, src=src, f_eff=fe, s_obj=fe * (1.0 + m) / m)
    return out


def n_eff(n, m):
    n = _f(n)
    return n * (1.0 + m) if math.isfinite(m) else n


def dof_mm(n, c, m):
    """total depth of field in mm for f-number n, circle of confusion c (mm) and magnification m"""
    return 2.0 * n * c * (1.0 + m) / (m * m)
