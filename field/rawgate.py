# SPDX-License-Identifier: GPL-3.0-or-later
"""Noise gate and analysis-pass step of the merged model's RAW features (field/merged.py).

The merged model adds two RAW features (lum_r2post, lum_z2_log10, field/rawfeat_cpp.py) to the JPEG features of
the AF box. They cost a RAW decode of the box rows (about 80 ms on one core of a Zen 5 with r52-crxfast), and
they only help where the embedded JPEG is noisy: in clean frames the JPEG already shows the fine detail and the
merged model scores the same as the JPEG-only model J5. The gate decides per frame, before any RAW decode,
whether to compute them.

Gate score. Per camera model (EXIF Model), CAMERAS gives the score and its threshold:

  fa_sn     the noise sigma of the AF box in the embedded JPEG (8-bit units), measured by the C++ library in
            the JPEG pass (cppmodel.legacy_fa: lib_noise_sigma). It costs nothing extra and sees what matters:
            the noise the JPEG features have to read through, whatever ISO, exposure, subject brightness or
            in-camera noise reduction produced it.
  iso_eq    the ISO speed scaled to the photosite size of the reference body (REF_PITCH_UM, the R5 Mark II):
            ISO x (REF_PITCH_UM / pitch)^2, pitch = sensor width / JPEG width. Per-photosite shot noise at a
            given exposure scales with 1 / pitch, so equal iso_eq means roughly equal RAW noise per photosite.
            This is the rule for cameras without their own entry (DEFAULT) and for rows without fa_sn.

RAW features are computed when the score reaches the threshold and the ISO is at least merged.ISO_MIN_RAW
(the merged model's support: the labelled set holds no soft frame below ISO 1600, so its ISO interaction is
untested there).

Calibration (R5 Mark II, 854 human-labelled frames in 47 bursts of one body; leave-one-burst-out logits of the
merged model and of J5, paired burst-bootstrap CIs; docs/viewer/FOCUS-MODEL.md, "Merged model: noise gate").
The merged model's gain over J5 grows with fa_sn: about 0 below fa_sn 2.4 (-0.002 [-0.021, +0.020] on the 200
lowest), +0.047 [+0.007, +0.103] on fa_sn 2.6-3.2, +0.1 to +0.25 above 3.4. fa_sn >= 2.3 (and ISO >= 1600)
scores the same as the ISO >= 1600 rule (pooled AUC 0.910 against 0.910, difference -0.0003 [-0.0040, +0.0029])
with RAW features on 0.90 of the labelled frames instead of 0.94, and on 0.72 of the 3,261 single-box frames of
the whole park1 shoot instead of 0.91. From 2.5 up the loss becomes significant (-0.0039 [-0.0082, -0.0007]).

Other cameras. The labels come from one R5 Mark II body; fa_sn depends on a camera's JPEG engine, so its
threshold does not carry over, and NOISE_A (field/rawfeat.py), the optical-black columns (OB_COLS) and the
model's coefficients are R5 Mark II calibrations too. An unknown camera gets DEFAULT (iso_eq >= 1600) and the
RAW step checks that the optical-black strip lies in the sensor's left margin. To calibrate a body: rate a few
hundred of its frames (sharp and soft, in bursts, across ISO including below 1600) and measure its a(ISO) noise
table from the same files; then add its CAMERAS entry.

GATE_V is stored in every row the step ran on; a change of CAMERAS, DEFAULT or the rules bumps it and
af_field.CACHE_V, since rows gated off carry no RAW features to fall back on.
"""
import math, os, time

GATE_V = 'g1'
REF_PITCH_UM = 36.0 * 1000 / 8192       # R5 Mark II: 36 mm sensor width, 8192 px JPEG
CAMERAS = {
    'Canon EOS R5m2': dict(score='fa_sn', min=2.3),
}
DEFAULT = dict(score='iso_eq', min=1600.0)
RAW_COLS = ('lum_r2post', 'lum_z2_log10', 'raw_gate', 'raw_why', 'raw_dec', 'raw_ms', 'raw_gv')
WORKER_THREADS = max(1, int(os.environ.get('R52_RAW_THREADS', '1') or 1))   # crxfast threads per pool worker


class Unavailable(Exception):
    """the RAW features cannot be computed for this frame (the message says why)"""


def _f(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return math.nan
    return v


def iso_eq(row):
    """ISO speed of the row scaled to the reference photosite size (NaN without ISO)"""
    iso = _f(row.get('iso'))
    if not math.isfinite(iso):
        return math.nan
    from field.blurscale import SENSOR_MM, SENSOR_DEFAULT_MM
    w = _f(row.get('img_w'))
    mm = SENSOR_MM.get(str(row.get('Model') or ''), SENSOR_DEFAULT_MM)
    pitch = 1000 * mm / w if math.isfinite(w) and w > 0 else REF_PITCH_UM
    return iso * (REF_PITCH_UM / pitch) ** 2


def rule(model):
    """(rule dict, name) for an EXIF Model"""
    r = CAMERAS.get(str(model or ''))
    return (r, str(model)) if r else (DEFAULT, 'default')


def gate(row):
    """(on, why) for a row: on when the merged model's RAW features should be computed; why explains"""
    from field import merged
    iso = _f(row.get('iso'))
    if not math.isfinite(iso):
        return False, 'the ISO is unknown'
    if iso < merged.ISO_MIN_RAW:
        return False, f'ISO {iso:.0f} is below {merged.ISO_MIN_RAW}, where the labelled set holds no soft frames'
    r, name = rule(row.get('Model'))
    score = r['score']
    v = _f(row.get('fa_sn')) if score == 'fa_sn' else math.nan
    if score == 'fa_sn' and not math.isfinite(v):
        r, score = DEFAULT, 'iso_eq'            # no JPEG noise measurement: the ISO rule
    if score == 'iso_eq':
        v = iso_eq(row)
    if not math.isfinite(v):
        return False, 'no noise score'
    what = 'JPEG noise' if score == 'fa_sn' else 'photosite-equivalent ISO'
    rule_of = f'the {name} rule' if name != 'default' else 'the default rule for cameras without calibration'
    vs = f'{v:.0f}' if score == 'iso_eq' else f'{v:.3f}'
    if v >= r['min']:
        return True, f'{what} {vs} >= {r["min"]:g} ({rule_of})'
    return False, f'{what} {vs} is below {r["min"]:g} ({rule_of}): the JPEG is clean enough, the RAW adds nothing'


def _box(row):
    try:
        b = [int(v) for v in str(row.get('af_boxes') or '').split(';')[0].split(',')]
    except ValueError:
        b = []
    if row.get('af_mode') != 'single' or len(b) != 4:
        raise Unavailable('the frame has no single AF box')
    if b[2] <= b[0] or b[3] <= b[1]:
        raise Unavailable('the camera recorded no AF area on this frame')
    return tuple(b)


def features(path, row, threads=0):
    """the two RAW features of the frame's AF box: dict(lum_r2post, lum_z2_log10, backend, decoder, window, ms);
    raise Unavailable(why). One decode covers the analysis window and the optical-black strip (the same rows).
    threads: rawfeat_cpp threads (0: the library default)"""
    from field import rawcrop, rawfeat_cpp
    box = _box(row)
    if not str(path).lower().endswith('.cr3'):
        raise Unavailable('the file is not a CR3')
    ok, why = rawcrop.available()
    if not ok:
        raise Unavailable(why)
    t0 = time.perf_counter()
    try:
        inf = rawcrop.info(path)
        W, H = inf['sensor']
        o0, o1 = rawfeat_cpp.OB_COLS
        if not (0 <= o0 < o1 <= inf['ob'][1]):     # inside the left margin (rawcrop: margin - 4)
            raise Unavailable(f'the optical-black columns {o0}-{o1} do not lie in this sensor\'s left margin')
        (sx0, sy0, sx1, sy1), (oy0, oy1) = rawfeat_cpp.box_window(box, inf['crop'][0], inf['crop'][1], W, H)
        if sx1 - sx0 < 2 or sy1 - sy0 < 2:
            raise Unavailable('the AF box lies outside the sensor crop')
        X0, X1 = min(sx0, o0), max(sx1, o1)
        m = rawcrop.sensor(path, X0, oy0, X1, oy1)
    except rawcrop.Unavailable as e:
        raise Unavailable(str(e))
    t1 = time.perf_counter()
    win = m[sy0 - oy0:sy1 - oy0, sx0 - X0:sx1 - X0]
    ob = m[:, o0 - X0:o1 - X0]
    obv = rawfeat_cpp.ob_variances(ob, inf['ph'], (o0, oy0))
    f = rawfeat_cpp.lum_features(win, inf['ph'], inf['black'], obv, row.get('iso'), origin=(sx0, sy0),
                                 threads=threads)
    t2 = time.perf_counter()
    num = lambda v: float(v) if v is not None and math.isfinite(float(v)) else math.nan
    return dict(lum_r2post=num(f['lum_r2post']), lum_z2_log10=num(f['lum_z2_log10']), backend=rawfeat_cpp.backend(),
                decoder=inf['backend'], window=[sx0, sy0, sx1, sy1],
                ms=dict(decode=1e3 * (t1 - t0), features=1e3 * (t2 - t1)))


def worker_init():
    """pool worker: WORKER_THREADS crxfast threads per window decode (the pool already fills the cores)"""
    from field import rawcrop
    rawcrop.THREADS = WORKER_THREADS


def add_to_row(path, row):
    """the analysis-pass step for a cpp row of a single-box frame: the gate and, when it is on, the RAW
    features, as row columns RAW_COLS (raw_gate 'on' / 'off' / 'fail'; raw_why the reason; lum_* NaN unless
    computed). The frame's open RAW handle is dropped afterwards (one frame per call)."""
    nan = math.nan
    out = dict(lum_r2post=nan, lum_z2_log10=nan, raw_dec='', raw_ms=nan, raw_gv=GATE_V)
    on, why = gate(row)
    if not on:
        out.update(raw_gate='off', raw_why=why)
    else:
        t0 = time.perf_counter()
        try:
            f = features(path, row, threads=1)
            out.update(lum_r2post=f['lum_r2post'], lum_z2_log10=f['lum_z2_log10'], raw_dec=f['decoder'],
                       raw_gate='on', raw_why=why)
        except Unavailable as e:
            out.update(raw_gate='fail', raw_why=f'no RAW features: {e}')
        except Exception as e:                  # a decoder or library error must not lose the row
            out.update(raw_gate='fail', raw_why=f'no RAW features: {type(e).__name__}: {e}')
        out['raw_ms'] = 1e3 * (time.perf_counter() - t0)
        try:
            from field import rawcrop
            with rawcrop._lock:
                rawcrop._frames.clear()
        except Exception:
            pass
    row.update(out)
    return row


def stored(row):
    """the RAW features stored in a row by add_to_row: (features dict or None, why or None); (None, None) when
    the row has no gate result (a row from another backend, or not a single-box frame)"""
    g = row.get('raw_gate')
    if g not in ('on', 'off', 'fail'):
        return None, None
    if g == 'on':
        return dict(lum_r2post=row.get('lum_r2post'), lum_z2_log10=row.get('lum_z2_log10'),
                    decoder=row.get('raw_dec'), ms=row.get('raw_ms'), why=row.get('raw_why'), stored=True), None
    return None, row.get('raw_why') or 'no RAW features'


def score_frames(df):
    """the merged model's P(sharp) for the frames of a scored table (after burst.analyse: es is known), as
    columns mg_p, mg_model ('main' / 'J5' / ''), mg_why (why J5, or why no merged p). Only cpp rows of
    single-box frames get one (fa_p is the library's box-only p, cppmodel.lib_band); the other rows keep the
    backend's own model (mg_p NaN, with mg_why saying why)."""
    import numpy as np
    from field import cppmodel, merged
    n = len(df)
    P, MOD, WHY = np.full(n, np.nan), np.full(n, '', object), np.full(n, '', object)
    cpp = (df['box_backend'] == 'cpp').to_numpy() if 'box_backend' in df else np.zeros(n, bool)
    single = (df['af_mode'] == 'single').to_numpy() if 'af_mode' in df else np.zeros(n, bool)
    cols = [c for c in df.columns if c.startswith(cppmodel.PREFIX) or c in merged.JPEG or c in RAW_COLS
            or c in ('iso', 'es')]
    recs = df[cols].to_dict('records')
    for i in range(n):
        if not single[i]:
            WHY[i] = 'the merged model scores the AF box of single-box frames'
            continue
        if not cpp[i]:
            WHY[i] = 'the merged model needs the C++ library\'s box features (cpp box backend)'
            continue
        r = recs[i]
        lp = cppmodel.lib_band(r)[0]
        if not math.isfinite(_f(lp)):
            WHY[i] = 'no library p (no crisp edge in the AF box)'
            continue
        feats = {k: r.get(k) for k in merged.JPEG}
        feats['fa_p'] = lp
        rawf, why = stored(r)
        if rawf is None and why is None:
            why = 'the row was analysed before the RAW step (clear the cache to analyse the folder again)'
        if rawf:
            feats.update({k: rawf[k] for k in merged.RAW})
        m = merged.explain(feats, r.get('iso'))
        P[i], MOD[i] = m['p'], m['model']
        if m['model'] == 'J5':
            WHY[i] = merged.why_j5(r.get('iso'), rawf, why)
    df['mg_p'], df['mg_model'], df['mg_why'] = P, MOD, WHY
    return df
