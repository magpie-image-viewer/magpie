# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared code of the Magpie Focus Dataset scripts (focusdb; eagle 2026-10-22, research code, not imported by the runtime).

The focusdb is a static-subject set of focus bursts, one set per measured-noise band, built by scripts in stages that each
cache their output and can be re-run: a stage redoes a burst only when its method version or the burst's files change.
Design and decisions: notes/eagle/2026-10-22-focusdb.md.

Units: sensor px (photosite pitch), plane px (one green-plane sample = 2 sensor px), frequencies in cycles per SENSOR px
(green Nyquist 0.25). sn_ref: Reference-Exposure Noise (field/rawgate.sn_ref_of), 8-bit tone units.

Every verdict these scripts write is an AGENT label (a screen), never a human rating.
"""

import csv
import hashlib
import json
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(HERE))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

# ------------------------------------------------------------------------------------------------------------- versions
INV_V = 'i1'  # stage 1 metadata row (fields read per file)
GROUP_V = 'g2'  # burst grouping: field/burst.group per camera body (g1: per camera folder)
NOISE_V = 'n1'  # stage 1 noise reading of a burst (framenoise.measure_file on one frame)
BAND_V = 'b1'  # band rule (cuts are recomputed from the noise distribution at every run; the rule is versioned)
MEAS_V = 'm3'  # stage 2 per-burst measurement (registration and every per-frame reading)
STATIC_V = 's2'  # stage 2 verdict rule (thresholds on the cached measurement: a change redoes no decode)
PROFILE_V = 'p7'  # stage 3 focus-profile rule (thresholds on the cached measurement)
ASM_V = 'a3'  # stage 4 manifest and folder layout (a2: owner overrides, subject-ROI classes; a3: owner read methods, include)
REREAD_V = 'rr1'  # stage 7 owner read points (roi-shift, roi-point-auto)
SROI_V = 'sr1'  # stage 6 subject-ROI rescreen (mask movement and the profile inside the subject mask)
PAIRSET_V = 'ps2'  # stage 8 Pair Rating set (pair choice, crop pins, labels; ps2: dense top group, anchored soft chain)

NOT_OWNER = ('review/r52-samples/downloads',)  # third-party sample files: not the owner's shooting
SKIP_DIRS = ('$RECYCLE.BIN', 'System Volume Information', 'CANONMSC', 'MISC', 'XFVC', 'CRM')


def default_out():
    """<magpie-data>/focusdb: MAGPIE_FOCUSDB, else the magpie-data folder next to the main checkout"""
    if os.environ.get('MAGPIE_FOCUSDB'):
        return os.environ['MAGPIE_FOCUSDB']
    base = REPO.rstrip('/').split('/.claude/')[0]
    return os.path.join(os.path.dirname(base), 'magpie-data', 'focusdb')


def log(out, stage, msg):
    """one line to stdout and to <out>/logs/<stage>.log"""
    os.makedirs(os.path.join(out, 'logs'), exist_ok=True)
    line = f'{time.strftime("%Y-%m-%d %H:%M:%S")} {msg}'
    print(line, flush=True)
    with open(os.path.join(out, 'logs', f'{stage}.log'), 'a', encoding='utf-8') as f:
        f.write(line + '\n')


def jdump(obj, path):
    """atomic JSON write"""
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, indent=1, default=_np_default)
    os.replace(tmp, path)


def _np_default(o):
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    raise TypeError(type(o))


def jload(path, default=None):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def fsig(path):
    """file signature (size, mtime s) or None when the file is not reachable"""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return [st.st_size, int(st.st_mtime)]


def burst_sig(paths):
    """short hash of a burst's frame list (names only: a burst keeps its signature when its files move to another root)"""
    return hashlib.sha1('|'.join(os.path.basename(p) for p in paths).encode()).hexdigest()[:12]


def write_csv(path, rows, cols=None):
    cols = cols or (list(rows[0].keys()) if rows else [])
    tmp = path + '.tmp'
    with open(tmp, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction='ignore')
        w.writeheader()
        for r in rows:
            w.writerow(r)
    os.replace(tmp, path)


def fnum(v, default=math.nan):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    return x


# ------------------------------------------------------------------------------------------------------------- metadata
def walk_cr3(root):
    """CR3 paths below root, sorted; symlinked folders are not followed (MAGPIE_RAWS holds root-level aliases)"""
    out = []
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS)
        out += [os.path.join(d, f) for f in sorted(files) if f.lower().endswith('.cr3')]
    return out


def canon_dir(path):
    """the camera folder of a frame, the same for every copy of one card folder ('card-101EOSR5' -> '101EOSR5')"""
    d = os.path.basename(os.path.dirname(path))
    return d.removeprefix('card-')


def pitch_um(e):
    try:
        x = float(e['FocalPlaneXResolution'])
        unit = {2: 25.4, 3: 10.0, 4: 1.0}[int(e['FocalPlaneResolutionUnit'])]
    except (KeyError, TypeError, ValueError):
        return None
    return unit / x * 1000.0 if x > 0 else None


def read_meta(path):
    """one frame row from the maker notes (crxfast metadata reader, no image decode): EXIF, fd_mm, the single AF box in
    sensor px (None for multi-point or no AF data), the crop origin. dict, with 'error' on failure"""
    from field import fastmeta, frame, meta, rawcrop

    row = dict(path=path, file=os.path.basename(path), sig=fsig(path))
    try:
        e = fastmeta.meta(b'', extra=True, path=path)
        fd, src = meta.focus_mm(e)
        W, H = e.get('AFImageWidth'), e.get('AFImageHeight')
        boxes = meta.af_boxes(e)
        mode, use = meta.af_mode_use(boxes, frame._in_focus_points(e), W, H)
        inf = rawcrop.info(path, measure=False)
        cl, ct = int(inf['crop'][0]), int(inf['crop'][1])
        box = None
        if mode == 'single' and use:
            x0, y0, x1, y1 = use[0]
            box = [round(x0 + cl, 1), round(y0 + ct, 1), round(x1 + cl, 1), round(y1 + ct, 1)]  # sensor px
        row.update(
            time=e.get('SubSecDateTimeOriginal') or e.get('DateTimeOriginal'),
            BurstShotNumber=e.get('BurstShotNumber'),
            PowerOnTime=e.get('PowerOnTime'),
            setting=meta.settings_key(e),
            iso=e.get('ISO'),
            exp=e.get('ExposureTime'),
            fl=e.get('FocalLength'),
            fnum=e.get('FNumber'),
            pitch_um=pitch_um(e),
            lens=e.get('RFLensType') or e.get('LensModel'),
            model=e.get('Model'),
            quality=e.get('Quality'),
            focus_mode=e.get('FocusMode'),
            bracket=e.get('FocusBracketing'),
            fd_mm=fd if math.isfinite(fd) else None,
            fd_src=src,
            af_mode=mode,
            box=box,
            nbits=inf.get('nbits'),
        )
    except Exception as ex:  # unreadable or unsupported file: kept as an error row, never fatal
        row['error'] = repr(ex)[:160]
    return row


# ---------------------------------------------------------------------------------------------------------------- noise
def noise_reading(path):
    """the Frame Noise estimate of one frame of a burst (framenoise.measure_file: a 1024-row band, Dark Strip b) plus
    the levels sn_ref needs. dict(a, a_se, n_bins, contam, b_g, full, line_ok) or dict(error)"""
    from field import framenoise, rawcrop

    try:
        inf = rawcrop.info(path)
        est = framenoise.measure_file(path, inf)
        full = float(inf['white']) - float(inf['black'][1])
        r = {k: fnum(est.get(k)) for k in ('a', 'a_se', 'n_bins', 'contam', 'b_g')}
        r.update(full=full, line_ok=bool(framenoise.line_ok(est)))
        return r
    except Exception as ex:
        return dict(error=repr(ex)[:160])


def sn_ref(a, b_g, full):
    from field import rawgate

    return rawgate.sn_ref_of(a, b_g, full)


# ---------------------------------------------------------------------------------------------------------- spectra
NB, FMAX, ZMIN, K0, TAPER = (
    40,
    0.25,
    3.0,
    2,
    0.25,
)  # cut_i constants (notes/eagle/2026-10-20-cutoff-integration-review.md)
N_SECT = 8  # orientation sectors of the half plane (22.5 deg each), by the direction of the frequency vector
SECT_BANDS = (
    (0.02, 0.05),
    (0.05, 0.09),
    (0.09, 0.14),
    (0.14, 0.22),
)  # radial bands of the sector readings, cycles per sensor px
DETAIL_BAND = (0.04, 0.16)  # band of the detail power reading, cycles per sensor px


def _tukey(n, alpha=TAPER):
    x = np.linspace(0, 1, n)
    t = np.ones(n)
    lo, hi = x < alpha / 2, x > 1 - alpha / 2
    t[lo] = 0.5 * (1 + np.cos(2 * np.pi / alpha * (x[lo] - alpha / 2)))
    t[hi] = 0.5 * (1 + np.cos(2 * np.pi / alpha * (x[hi] - 1 + alpha / 2)))
    return t


def _detrend(g, weight=None):
    """subtract the least-squares plane a + b y + c x (DN), weighted by weight (same shape) when given"""
    h, w = g.shape
    yy, xx = np.mgrid[0:h, 0:w]
    A = np.column_stack([np.ones(h * w), yy.ravel(), xx.ravel()])
    if weight is None:
        coef = np.linalg.lstsq(A, g.ravel().astype(float), rcond=None)[0]
    else:
        sw = np.sqrt(np.maximum(weight.ravel(), 0.0))
        coef = np.linalg.lstsq(A * sw[:, None], g.ravel().astype(float) * sw, rcond=None)[0]
    return g - (A @ coef).reshape(h, w)


def box_blur(a, r):
    """mean over a (2 r + 1)^2 square, edges by reflection; three passes approximate a Gaussian of sigma ~ r"""
    a = np.asarray(a, float)
    for axis in (0, 1):
        p = np.pad(a, [(r, r) if k == axis else (0, 0) for k in range(2)], mode='reflect')
        c = np.cumsum(p, axis=axis)
        c = np.concatenate([np.zeros_like(np.take(c, [0], axis=axis)), c], axis=axis)
        n = a.shape[axis]
        a = (np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), axis=axis) - np.take(c, np.arange(n), axis=axis)) / (
            2 * r + 1
        )
    return a


def cross_readings(g1, g2, d12, weight=None):
    """G1 x G2 readings of one registered crop (the green-pair rule: the cross spectrum carries the signal only, its noise
    term has zero mean; the imaginary part of a fixed scene's cross spectrum estimates the noise of the real part, so no
    noise model is needed).

    g1, g2: green planes (DN above black, same shape); d12 = (dy, dx) of G2 against G1 in plane px (G2 is moved onto the G1
    positions by a Fourier phase shift).
    Returns dict:
      cut      f_cut_i (cycles per sensor px), the cross-spectrum cutoff of 5ay (z >= 3 run from bin 2, linear crossing;
               0.25 = pinned at the green Nyquist)
      det, det_v   sum of Re X and of Im^2 X over DETAIL_BAND (detail power and its noise variance)
      sect_s, sect_v  [len(SECT_BANDS)][N_SECT] sums of Re X and Im^2 X per radial band and orientation sector
    weight: an optional window (same shape, 0..1, feathered) multiplied into the Tukey window (the subject-mask reading)
    """
    h, w = g1.shape
    win = np.outer(_tukey(h), _tukey(w))
    if weight is not None:  # a feathered subject mask (s6): the window and the plane fit follow it
        win = win * weight
    F1 = np.fft.fft2(_detrend(g1, win if weight is not None else None) * win)
    F2 = np.fft.fft2(_detrend(g2, win if weight is not None else None) * win)
    fy = np.fft.fftfreq(h)[:, None] * np.ones((1, w))
    fx = np.fft.fftfreq(w)[None, :] * np.ones((h, 1))
    X = F1 * np.conj(F2) * np.exp(2j * np.pi * (fy * d12[0] + fx * d12[1]))
    keep = (fx > 0) & (fy != 0)  # half plane; the fy = 0 line (row pattern noise) and the fx = 0 line are left out
    f = np.hypot(fy[keep], fx[keep]) / 2.0  # cycles per sensor px
    ang = np.mod(np.arctan2(fy[keep], fx[keep]), np.pi)  # orientation of the frequency vector, 0..pi
    Xk = X[keep]
    # cutoff (cut_i)
    m = f <= FMAX
    k = np.minimum((f[m] / FMAX * NB).astype(int), NB - 1)
    S = np.bincount(k, Xk[m].real, NB)
    V = np.bincount(k, Xk[m].imag ** 2, NB)
    df = FMAX / NB
    fc = (np.arange(NB) + 0.5) * df
    z = S / np.sqrt(np.maximum(V, 1e-30))
    j = K0
    while j < NB and z[j] >= ZMIN:
        j += 1
    if j == K0:
        cut = fc[K0] / 2
    elif j == NB:
        cut = FMAX
    else:
        t = (z[j - 1] - ZMIN) / max(z[j - 1] - z[j], 1e-12)
        cut = fc[j - 1] + t * df
    # detail band power
    mb = (f >= DETAIL_BAND[0]) & (f < DETAIL_BAND[1])
    det, det_v = float(Xk[mb].real.sum()), float((Xk[mb].imag ** 2).sum())
    # sectors
    sidx = np.minimum((ang / np.pi * N_SECT).astype(int), N_SECT - 1)
    ss, sv = [], []
    for lo, hi in SECT_BANDS:
        mm = (f >= lo) & (f < hi)
        ss.append(np.bincount(sidx[mm], Xk[mm].real, N_SECT).tolist())
        sv.append(np.bincount(sidx[mm], Xk[mm].imag ** 2, N_SECT).tolist())
    return dict(cut=float(cut), det=det, det_v=det_v, sect_s=ss, sect_v=sv)


def coarse_blocks(g1, block=12):
    """block means of a green plane (block x block plane px = 2 block sensor px): the coarse content a defocus of up to a
    few blocks leaves nearly unchanged; used to see subject movement and content changes between frames"""
    h, w = g1.shape
    nh, nw = h // block, w // block
    b = g1[: nh * block, : nw * block].reshape(nh, block, nw, block).mean(axis=(1, 3))
    return b


def ncc(a, b):
    a = np.asarray(a, float).ravel()
    b = np.asarray(b, float).ravel()
    a = a - a.mean()
    b = b - b.mean()
    d = math.sqrt(float((a * a).sum() * (b * b).sum()))
    return float((a * b).sum() / d) if d > 0 else math.nan


def jpeg_detail(path, x0, y0, side, crop):
    """camera-JPEG detail of the sensor square [x0, x0 + side)^2: log10 of the top-2 % mean squared Laplacian of the
    embedded full-size JPEG grey (the in-camera pipeline: demosaic, NR, sharpening; independent of the RAW readings).
    crop: rawcrop.info crop (JPEG px = sensor px - crop origin, no warp; 5aq)"""
    from field import cr3, tjdec

    _h, jpg = cr3.read_cr3(path)
    jx, jy = int(x0 - crop[0]), int(y0 - crop[1])
    g = np.asarray(tjdec.decode_gray(jpg, (jx, jy, jx + side, jy + side)), np.float64)
    if g.size < 64:
        return math.nan
    lap = g[1:-1, :-2] + g[1:-1, 2:] + g[:-2, 1:-1] + g[2:, 1:-1] - 4 * g[1:-1, 1:-1]
    e = np.sort((lap * lap).ravel())
    return float(np.log10(max(e[-max(1, e.size // 50) :].mean(), 1e-9)))


# ------------------------------------------------------------------------------------------------------------ overrides
OVERRIDE_COLS = ('burst_or_frame', 'action', 'note', 'params')
OVERRIDE_ACTIONS = {
    'exclude': 'move every clean / clean-subject sub-burst holding the burst or frame to owner-excluded',
    'include': 'force the burst into the clean pool: every profile rule still runs; a failing one is recorded and the burst '
    'becomes owner-included, flagged "owner-forced, profile fails"',
    'force-split': 'split front / back by fd_mm even when the fd trace is not near-monotone',
    'subject-roi': 'read the sharpness inside the subject mask (stage 6) instead of the camera AF box',
    'roi-shift': 'read the sharpness on the AF crop moved by params dy=..;dx=.. (fractions of the AF box height / width, '
    'positive down / right; several values, e.g. dy=0.5,1.0, are all tried and reported)',
    'roi-point-auto': 'read the sharpness at the point of the AF neighbourhood (inside the subject when stage 6 found one) whose '
    'local reading changes most through the burst (stage 7)',
    'confirm': 'the owner confirms the current class (label human, class kept)',
    'hold': 'no action yet (recorded only)',
}
READ_ORDER = ('roi-point-auto', 'roi-shift', 'subject-roi')  # which read method wins when a burst has several


def read_overrides(out):
    """the owner's hand-edited <out>/overrides.csv (HUMAN decisions; created with its header when missing, never rewritten
    by a script) -> list of dict(burst_or_frame, action, note, params, line). Blank lines and lines whose first field starts
    with '#' are skipped; the params column is optional. An unknown action is kept as written (stage 4 reports it)."""
    p = os.path.join(out, 'overrides.csv')
    if not os.path.isfile(p):
        with open(p, 'w', newline='', encoding='utf-8') as f:
            csv.writer(f).writerow(OVERRIDE_COLS)
        return []
    rows = []
    with open(p, newline='', encoding='utf-8') as f:
        for k, r in enumerate(csv.DictReader(f), 2):
            t = (r.get('burst_or_frame') or '').strip()
            if not t or t.startswith('#'):
                continue
            rows.append(dict(burst_or_frame=t, action=(r.get('action') or '').strip().lower(),
                             note=(r.get('note') or '').strip(), params=(r.get('params') or '').strip(), line=k))  # fmt: skip
    return rows


def parse_params(s):
    """'dy=0.5,1.0;dx=0' -> {'dy': [0.5, 1.0], 'dx': [0.0]}"""
    out = {}
    for part in (s or '').replace(' ', '').split(';'):
        if '=' in part:
            k, v = part.split('=', 1)
            try:
                out[k.lower()] = [float(x) for x in v.split(',') if x]
            except ValueError:
                pass
    return out


def owner_plan(out, frames):
    """the owner's overrides per burst -> {burst_id: {action: [row, ...]}} (frame tokens resolved to their bursts; a frame of
    one sub-burst only is kept in row['frames'] for exclude)"""
    plan = {}
    for o in read_overrides(out):
        ids, fset = resolve_token(o['burst_or_frame'], frames)
        for b in ids:
            plan.setdefault(b, {}).setdefault(o['action'], []).append(dict(o, frames=fset))
    return plan


def resolve_token(tok, frames):
    """the bursts an override token names -> (set of burst_ids, set of (burst_id, file) or None for a whole burst).
    tok: a burst id, a sub-burst id (<burst_id>__front / __back / __sroi...), or a frame name ('R52_4335', 'R52_4335.CR3',
    '<folder>/R52_4335.CR3'). frames: frames.csv as a DataFrame. A frame name that repeats across shoots names every match
    (the report lists them)."""
    ids = set(frames.burst_id)
    base = tok.split('__front')[0].split('__back')[0].split('__sroi')[0].split('__motion')[0]
    if base in ids:
        return {base}, None
    folder, name = (tok.rsplit('/', 1) + [''])[:2] if '/' in tok else ('', tok)
    if not name.lower().endswith('.cr3'):
        name += '.CR3'
    m = frames[frames.file.str.lower() == name.lower()]
    if folder:
        m = m[m.burst_id.str.startswith(canon_dir(folder + '/x') + '__') | m.path.str.contains('/' + folder + '/')]
    return set(m.burst_id), {(b, f) for b, f in zip(m.burst_id, m.file)}
