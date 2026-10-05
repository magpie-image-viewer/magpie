# SPDX-License-Identifier: GPL-3.0-or-later
"""Lens Floor (proposed): the in-focus blur floor of the Defocus Map (field/defocus.py) per camera, lens, f-number
and JPEG processing, calibrated at run time from the opened shoot and kept in a calibration file in the viewer's
state folder, as Noise Anchor does for the noise gate (field/rawgate.py).

The floor is the blur sigma (px) that an in-focus subject still shows in the camera's JPEG. The thin-lens
conversion to a distance from the focus plane (defocus.to_mm) subtracts it. Diffraction alone gives the Airy
sigma 0.42 x 0.55 um x N / pitch, which the calibration starts from and never goes below; measured in-camera
JPEGs sit 3 to 7 times above it (notes/defocus-map-spike.md), because demosaicing, noise reduction and
sharpening set the floor.

Calibration: the frames with one AF box that the analysis rates sharp (level 'sharp', an analysis level, not a
human rating), spread over each opened folder; frames of all folders opened so far pool per setting, and each
frame is measured once, up to CAL_FRAMES per setting. Each frame gives the median cell sigma of the Defocus Map
inside its AF box, decoded at full size; the floor is the median over the frames, at least the Airy sigma. A
setting needs CAL_MIN measurable frames; until then there is no floor and no mm readout, and the reason says
so. Once set, a floor stays (delete the calibration file to measure again). There is no generic fallback: another lens or aperture gets its own
calibration or none.
"""

import json, math, os, threading, time

LAMBDA_UM = 0.55
AIRY_K = 0.42  # Airy sigma = AIRY_K x LAMBDA_UM x N / pitch
CAL_V = 'lf2'  # the calibration method; an entry of another version is measured again
# (lf2: the Airy term uses the effective f-number N (1 + m) of the measured frames)
CAL_FRAMES = 24  # frames measured per setting
CAL_MIN = 6  # fewer measured frames: no floor for the setting
CELLS_MIN = 20  # a frame counts when its AF box holds at least this many measured cells
MARGIN = 16  # decode margin around the AF box (px)
CAL_ENV = 'MAGPIE_LENS_FLOOR'  # the calibration file; '0' or 'off': no floor, no mm readout
_LOCK = threading.Lock()
_CAL = dict(path=None, mtime=None, data={})


def _f(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return math.nan
    return v


def _s(v):
    if v is None or (isinstance(v, float) and not math.isfinite(v)):
        return ''
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def key(row):
    """the setting a floor belongs to: camera model, lens, f-number, picture style and its sharpness strength"""
    n = _f(row.get('fnum', row.get('FNumber')))
    fn = f'f/{n:.1f}' if math.isfinite(n) and n > 0 else 'f/?'
    return (
        f"{_s(row.get('Model')) or 'unknown camera'} / {_s(row.get('LensModel')) or 'unknown lens'} / {fn} / "
        f"{_s(row.get('PictureStyle')) or '?'} / sharpness {_s(row.get('Sharpness')) or '?'}"
    )


def airy_px(neff, pitch_um):
    """the diffraction-only floor: the Airy sigma in px for the effective f-number neff = optics.n_eff(N, m)
    (None when the magnification m is unknown: no Airy term then). NaN without a positive neff or pitch."""
    neff, pitch_um = _f(neff), _f(pitch_um)
    if not (neff > 0 and pitch_um > 0):
        return math.nan
    return AIRY_K * LAMBDA_UM * neff / pitch_um


def calib_path():
    p = os.environ.get(CAL_ENV, '')
    return None if p.strip().lower() in ('', '0', 'off', 'no', 'false') else p


def _load():
    p = calib_path()
    if p is None:
        _CAL.update(path=None, mtime=None, data={})
        return {}
    try:
        mt = os.stat(p).st_mtime_ns
    except OSError:
        _CAL.update(path=p, mtime=None, data={})
        return {}
    if _CAL['path'] != p or _CAL['mtime'] != mt:
        try:
            with open(p, encoding='utf-8') as f:
                d = json.load(f)
            d = d.get('keys', {}) if isinstance(d, dict) else {}
        except (OSError, ValueError):
            d = {}
        _CAL.update(path=p, mtime=mt, data=d)
    return _CAL['data']


def forget():
    """delete the calibration file and this process's copy of it: the next folder pass calibrates again"""
    p = calib_path()
    if p is not None:
        with _LOCK:
            try:
                os.remove(p)
            except OSError:
                pass
    _CAL.update(path=None, mtime=None, data={})


def lookup(row):
    """(entry, None) with the calibrated floor of the row's setting, or (None, why there is none)"""
    if calib_path() is None:
        return None, f'Lens Floor off ({CAL_ENV})'
    k = key(row)
    c = _load().get(k)
    if c is None:
        return None, 'no Lens Floor for this setting yet'
    if c.get('v') != CAL_V:
        return None, 'outdated Lens Floor entry'
    if c.get('state') != 'ok':
        return None, f'no Lens Floor for this setting: {c.get("why")}'
    return dict(c, key=k), None


def measure(path, box):
    """one calibration frame: (median cell sigma in px inside box, measured cells, pixel pitch um) from the
    full-size JPEG of path; sigma NaN when it cannot be measured. box: (x0, y0, x1, y1) in image px"""
    try:
        import numpy as np
        from field import cr3, defocus, tjdec

        diag = None
        if str(path).lower().endswith('.cr3'):
            head, jpg = cr3.read_cr3(path)
        elif str(path).lower().endswith('.orf'):
            from field import orf

            e = orf.read(path)
            head, jpg, diag = None, orf.image_jpeg(path, e), e.get('FocalPlaneDiagonal')
        else:
            head, jpg = None, open(path, 'rb').read()
        W, H, _ = tjdec.header(jpg)
        from field import optics

        if not diag:  # Canon: the EXIF focal-plane resolution of the CR3 header or the JPEG
            diag = optics.sensor_diag_of(head, None if head else jpg, W, H)
        pitch = optics.pitch_from_diag(float(diag), W, H) if diag else math.nan
        x0, y0, x1, y1 = (int(round(v)) for v in box)
        R = (max(0, x0 - MARGIN), max(0, y0 - MARGIN), min(W, x1 + MARGIN), min(H, y1 + MARGIN))
        if R[2] - R[0] < 32 or R[3] - R[1] < 32:
            return math.nan, 0, pitch
        r = defocus.defocus_map(tjdec.decode_gray(jpg, R))
        if r is None:
            return math.nan, 0, pitch
        sig = r[0]
        st = defocus.STEP
        v = sig[
            max(0, (y0 - R[1]) // st) : max(0, (y1 - R[1]) // st), max(0, (x0 - R[0]) // st) : max(0, (x1 - R[0]) // st)
        ]
        v = v[np.isfinite(v) & (v > 0)]
        if v.size < CELLS_MIN:
            return math.nan, int(v.size), pitch
        return float(np.median(v)), int(v.size), pitch
    except Exception:
        return math.nan, 0, math.nan


def frame_id(path):
    """a frame's identity in the calibration file: its name, size and time, not its folder (the same raw reached
    through another folder or a link counts once)"""
    import hashlib

    try:
        st = os.stat(path)
        t = f'{os.path.basename(str(path))}:{st.st_size}:{int(st.st_mtime)}'
    except OSError:
        t = os.path.basename(str(path))
    return hashlib.sha1(t.encode()).hexdigest()[:16]


def _spread(items, n):
    if n <= 0:
        return []
    if len(items) <= n:
        return list(items)
    return [items[int((i + 0.5) * len(items) / n)] for i in range(n)]


def _median(v):
    v = sorted(v)
    return v[len(v) // 2] if len(v) % 2 else 0.5 * (v[len(v) // 2 - 1] + v[len(v) // 2])


def calibrate(k, cands, mapper=map, folder=''):
    """calibrate setting k from cands, the opened folder's frames of that setting that the analysis rates sharp
    with one AF box: [(path, box, fnum, m)] in name order (m: the frame's magnification or None). Frames of every folder opened so far pool into the
    setting's samples (each frame measured once) until CAL_MIN of them are measurable; then the floor is set and
    kept (it must not move under a shown map). At most CAL_FRAMES frames are measured per setting.
    -> the entry (dict); None when the calibration is off"""
    p = calib_path()
    if p is None:
        return None
    with _LOCK:
        try:
            with open(p, encoding='utf-8') as f:
                doc = json.load(f)
        except (OSError, ValueError):
            doc = {}
        have = doc.get('keys', {}) if isinstance(doc, dict) else {}
        c = have.get(k)
        if c and c.get('v') != CAL_V:
            c = None
        if c and c.get('state') == 'ok':
            return c
        samples = dict((c or {}).get('samples') or {})
        neffs = dict((c or {}).get('neffs') or {})  # effective f-number of the frames whose m is known
        folders = list((c or {}).get('folders') or [])
        new = [(x, frame_id(x[0])) for x in cands]
        new = [(x, i) for x, i in new if i not in samples]
        done = sum(1 for v in samples.values() if v is not None)
        pick = _spread(new, CAL_FRAMES - done)
        if c and not pick:
            return c
        t0 = time.perf_counter()
        res = list(mapper(lambda x: measure(x[0][0], x[0][1]), pick))
        pitch = math.nan
        from field import optics

        for (x, i), (s, _, pt) in zip(pick, res):
            samples[i] = round(s, 4) if math.isfinite(s) and s > 0 else None
            ne = optics.n_eff(x[2], x[3] if len(x) > 3 else None)
            if samples[i] is not None and ne is not None and math.isfinite(ne) and ne > 0:
                neffs[i] = round(ne, 4)
            if samples[i] is not None and math.isfinite(pt) and pt > 0:
                pitch = pt
        fb = os.path.basename(str(folder))
        if fb and pick and fb not in folders:
            folders.append(fb)
        ok = [v for v in samples.values() if v is not None]
        fnum = next((x[0][2] for x in pick), None) if pick else (c or {}).get('fnum')
        if not math.isfinite(pitch):
            pitch = _f((c or {}).get('pitch_um'))
        ent = dict(
            v=CAL_V,
            n=len(ok),
            tried=len(samples),
            folders=folders,
            fnum=fnum,
            pitch_um=None if not math.isfinite(pitch) else round(pitch, 4),
            samples=samples,
            neffs=neffs,
            date=time.strftime('%Y-%m-%d %H:%M:%S'),
            ms=round(1e3 * (time.perf_counter() - t0), 1),
        )
        if len(ok) < CAL_MIN:
            ent.update(
                state='failed',
                why=f'{len(ok)} measurable in-focus frames so far ({len(samples)} measured of '
                f'those the analysis rates sharp with one AF box, in the folders opened), '
                f'{CAL_MIN} needed',
            )
        else:
            ss = sorted(ok)
            med = _median(ss)
            ne = [v for i, v in neffs.items() if samples.get(i) is not None]
            airy = airy_px(_median(ne), pitch) if ne else math.nan  # no magnification known: no Airy term
            fl = max(med, airy) if math.isfinite(airy) else med
            ent.update(
                state='ok',
                floor_px=round(fl, 4),
                median_px=round(med, 4),
                airy_px=None if not math.isfinite(airy) else round(airy, 4),
                q25=round(ss[len(ss) // 4], 4),
                q75=round(ss[(3 * len(ss)) // 4], 4),
            )
        have[k] = ent
        tmp = f'{p}.tmp{os.getpid()}'
        try:
            os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(
                    dict(
                        method='Lens Floor (field/lensfloor.py calibrate)',
                        airy_k=AIRY_K,
                        lambda_um=LAMBDA_UM,
                        keys=have,
                    ),
                    f,
                    indent=1,
                )
            os.replace(tmp, p)
        except OSError:
            try:
                os.remove(tmp)
            except OSError:
                pass
        return ent
