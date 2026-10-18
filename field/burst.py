# SPDX-License-Identifier: GPL-3.0-or-later
"""Burst grouping, AF-box behaviour, focus normalisation and per-frame verdicts.

Bursts: frames sorted by capture time (SubSecDateTimeOriginal, 10 ms steps);
a new burst starts after a gap > `gap` s (default 0.3 s; 30 fps = 33 ms), in a
new folder, or when the drive / Servo settings change. Frames that carry the
R5 Mark II in-camera shot counter (BurstShotNumber: 1 for a single shot and
the first frame of a continuous burst, then +1 per frame; a deleted frame
leaves a gap) are grouped by it instead: a new burst starts where the number
does not increase, where PowerOnTime changes, or after a gap > BSN_GAP s
(frames deleted in between must not join two bursts minutes apart); a
settings change does not cut such a pair. Pairs of frames without the number
use the time gap. No R5 II tag marks pre-capture
frames, so they cannot be flagged; t_ms counts from the first frame of the
burst.

Box behaviour (single box = subject tracked):
  box_kind  'head' for a square box (Canon's eye/head box; on the screen 100 %
            of head boxes and 1-3 % of body boxes are square), else 'body'.
            'lost' = multi-point frame (no subject: all 1053 points listed).
  jump      box centre moved > 1 box size since the previous frame (<= 0.1 s).
  kind_flip head<->body change since the previous tracked frame; box_kind_s =
            majority over KIND_WIN frames. Flicker is normal in flight (on the
            screen 4-8 flips/s): report the rate, don't count each flip.
  frozen    box coordinates identical for >= 3 frames (box_run >= FREEZE_RUN)
            while > FREEZE_OUT of the frame outside the box (32 x 22 preview
            grid, grey change > 6 levels since the box stopped) changed:
            something moves elsewhere while the box stays put - the camera has
            left the box where it last had the subject. A still scene under a
            still box is not frozen. On the screen, frozen boxes sit on static
            background after the bird left, so the content under the box does
            NOT change (content_corr / content_mad are kept for inspection only).
            A whole-frame change (panning) also passes this test - check the
            contact sheet.

Focus:
  es        edge steepness in the box (sharp.py) at the burst's contrast floor.
  es_rel    es / the burst's reference: the 75th percentile of es over its
            single-box frames (head and body boxes together: their in-focus es
            is the same on the screen, and a per-kind reference is biased
            because body boxes mostly appear in flight, when focus is worse).
            Bursts with < MIN_REF tracked frames (selected keepers, not whole
            bursts) use the 75th percentile of the folder's frames with the
            same lens + extender, f-number, picture style and sharpening
            (ref_scope 'optics'), else same style ('style'), else the folder
            ('folder'), each only with >= MIN_GROUP frames
            (ref_scope = 'folder'): that assumes similar subjects and light
            across the folder and is much weaker than a burst reference.
  ring_rel  ring es / the ring's median over the burst's sharp frames (needs
            >= 3 sharp frames in the burst, else NaN).
  bg_ratio  ring es / box es: > 1 = the surroundings are sharper than the box.
            In a single frame this mostly reflects content (hair around a face,
            a patterned face around a dark eye, silhouette edges), so it is
            only interpreted relative to the burst: bg_rel = bg_ratio / its
            median over the burst's sharp frames.
  smear_px  predicted motion smear = box speed in the image x exposure time.
  mb        direction imbalance of edge widths; mb_ex = mb - burst median of
            the sharp frames (content anisotropy cancels).
  fd_mm     lens focus distance as recorded (0x4058). fd_img = the value that
            belongs to the image: the tags lag the image by FD_LAG stills
            (2.5 = midway between 2 and 3, for CR3 and in-camera JPG alike;
            measured against the dot strip on the screen raws at 30 fps), so
            fd_img is fd_mm FD_LAG frames later in the burst, interpolated
            (NaN for the last frames of a burst).
  dof_mm    2 N c (1 + m) / m^2 at the focus distance fd_img (fd_mm where fd_img is NaN); m = the magnification
            of field/optics.py (2 N c s^2 / f^2 far from the subject); c = 0.03 mm scaled by the sensor
            diagonal over the full-frame diagonal.
  fd_rev    1 at a reversal of the focus-distance direction with swings of
            >= REV_DOF depth of field on both sides (hunting / back-and-forth).

Verdict per frame: lost / nodata (no measurable edges) / sharp (es_rel >= SHARP) / motion (mb_ex >= MB_EX;
smear_px is reported but not used) / bg (bg_rel >= BG and ring_rel >= 1: the
ring kept its sharpness while the box went soft; bursts only) / soft.
Thresholds were set on the screen raws with ground truth (AF-FIELD-TOOLS.md).

level per frame: the focus rating of the scoring model (sharp / likely / soft / verysoft / unsure,
merged12 of field/merged.py; unsure = errored; the box level of the older rows, nodata, reads as before),
relative to the burst's best frame and to the diffraction floor; 'lost' for multi-point frames, 'nodata' for rows
without fa_* features (older caches). The viewer shows the level; the es_rel
verdict above is kept for the screen analyses.
"""

from datetime import datetime
import numpy as np
import pandas as pd
from . import fitutil

GAP = 0.3
BSN_GAP = 2.0  # s: longest step inside one burst when BurstShotNumber groups the frames
ORF_GAP = 1.5  # an ORF stamps whole seconds only (no sub-second tag): a step of 1 s is the same burst
SHARP = 0.75  # es_rel threshold (best balanced accuracy, all screen batches)
REF_Q = 0.75  # reference = 75th percentile of es over the burst's tracked frames
MB_EX, SMEAR_PX = 0.15, 6.0
BG = 1.25  # bg_rel: ring/box ratio vs the burst's sharp frames
REV_DOF, REV_NOISE = 0.5, 0.25
FREEZE_RUN, FREEZE_OUT = 2, 0.025  # box identical >= 3 frames and > 2.5 % of the frame outside it changed
FLOORS = (60, 40, 25)
COC = 0.03
FD_LAG = {
    'cr3': 2.5,
    'jpg': 2.5,
    'orf': 0.0,
}  # stills by which the focus-distance tag lags the image (fractional = interpolated; measured, AF-FIELD-TOOLS.md)
KIND_WIN = 5  # frames in the head/body smoothing window
MIN_REF = 5  # tracked frames a burst needs for its own reference
MIN_GROUP = 8  # frames a fallback group (optics / style / folder) needs


def _ts(s):
    if not isinstance(s, str):
        return np.nan
    try:
        return datetime.strptime(s[:22], '%Y:%m:%d %H:%M:%S.%f').timestamp()
    except ValueError:
        try:
            return datetime.strptime(s[:19], '%Y:%m:%d %H:%M:%S').timestamp()
        except ValueError:
            return np.nan


def _boxes(s):
    if not isinstance(s, str) or not s:
        return []
    out = []
    for b in s.split(';'):
        if not b.strip():
            continue
        try:
            v = [float(x) for x in b.split(',')]
            if len(v) == 4:
                out.append(tuple(v))
        except (ValueError, TypeError):
            continue
    return out


def shot_numbers(df):
    """the in-camera shot counter (BurstShotNumber) of the frames of df as a float Series, NaN where a frame lacks it
    (other cameras, rows of an older cache, a cleared tag); all NaN when the column is missing"""
    if 'BurstShotNumber' not in df:
        return pd.Series(np.nan, index=df.index)
    return pd.to_numeric(df.BurstShotNumber, errors='coerce')


def group(df, gap=GAP):
    """df sorted by capture time with burst (1-based id), i (position in the burst), t_ms and dt_ms added. A frame
    starts a new burst when its time step from the previous frame exceeds `gap` (1.5 s for ORF), or the folder or
    the drive / Servo settings change, or the power-on time changes. Where both frames carry BurstShotNumber the
    counter decides instead of the time step: a new burst when it does not increase (a single shot, or the next
    release, restarts at 1) or the step exceeds BSN_GAP s. A pair without the counter keeps the time rule."""
    df = df.copy()
    df['ts'] = df.time.map(_ts)
    df = df.sort_values(['ts', 'dir', 'file'], kind='stable').reset_index(drop=True)
    thr = np.where(df.file.str.lower().str.endswith('.orf'), max(gap, ORF_GAP), gap)
    dt = df.ts.diff()
    new = dt.fillna(np.inf) > thr
    n = shot_numbers(df)
    has = (n.notna() & n.shift().notna()).to_numpy()
    new = np.where(has, (n <= n.shift()) | (dt > BSN_GAP), new)
    if 'PowerOnTime' in df:
        p = df.PowerOnTime
        new = new | (p.notna() & p.shift().notna() & (p != p.shift())).to_numpy()
    # a new folder always starts a burst; a settings change only where the counter is missing (one release keeps its
    # settings, and a tag that flickers inside a burst, such as the whole-area tracking flag, must not cut it)
    dkey, skey = df.dir.astype(str), df.setting.astype(str)
    new = pd.Series(new, index=df.index) | (dkey != dkey.shift()) | ((skey != skey.shift()) & ~has)
    df['burst'] = new.cumsum()
    g = df.groupby('burst')
    df['i'] = g.cumcount()
    # shot_gap: positions of the in-camera counter that have no frame here between the previous frame of the burst
    # (the start of the count for its first frame) and this one; NaN without the counter
    n = shot_numbers(df)
    df['shot_gap'] = n - n.groupby(df.burst).shift().where(df.i > 0, 0) - 1
    df['t_ms'] = ((df.ts - g.ts.transform('min')) * 1000).round()
    df['dt_ms'] = (g.ts.diff() * 1000).round()
    return df


def box_geometry(df):
    cx, cy, bw, bh = [], [], [], []
    for s, m in zip(df.af_boxes, df.mbox):
        bs, bm = _boxes(s), _boxes(m)
        b = bs if len(bs) == 1 else (bm if len(bm) == 1 else bs)
        if len(b) == 1:
            x0, y0, x1, y1 = b[0]
            cx.append((x0 + x1) / 2)
            cy.append((y0 + y1) / 2)
            bw.append(x1 - x0)
            bh.append(y1 - y0)
        else:
            cx.append(np.nan)
            cy.append(np.nan)
            bw.append(np.nan)
            bh.append(np.nan)
    df['box_cx'], df['box_cy'], df['box_w'], df['box_h'] = cx, cy, bw, bh
    single = df.af_mode == 'single'
    sq = np.abs(df.box_w - df.box_h) <= 0.02 * np.maximum(df.box_w, df.box_h)
    df['box_kind'] = np.where(~single, 'lost', np.where(sq, 'head', 'body'))
    df['box_size'] = np.maximum(df.box_w, df.box_h)
    df['box_size_img'] = df.box_size / df.img_w
    # head/body flicker is normal in flight (4-8 flips/s on the screen): smoothed kind + flip marker
    df['kind_flip'] = 0
    df['box_kind_s'] = df.box_kind
    for _, g in df.groupby('burst'):
        s = g[g.af_mode == 'single']
        if len(s) < 2:
            continue
        k = (s.box_kind == 'head').astype(float)
        df.loc[s.index[1:], 'kind_flip'] = (k.values[1:] != k.values[:-1]).astype(int)
        sm = k.rolling(KIND_WIN, center=True, min_periods=1).mean()
        df.loc[s.index, 'box_kind_s'] = np.where(sm > 0.5, 'head', np.where(sm < 0.5, 'body', s.box_kind))


def box_behaviour(df):
    df['jump'] = 0
    df['frozen'] = 0
    df['box_same'] = 0
    df['box_run'] = 0
    df['box_speed'] = np.nan
    df['content_corr'] = np.nan
    df['content_mad'] = np.nan
    df['out_change'] = np.nan
    for _, g in df.groupby('burst'):
        anchor, run, prev = None, 0, None  # anchor = the frame where the box last moved
        for b in g.index:
            r = df.loc[b]
            if r.af_mode != 'single':
                anchor, run, prev = None, 0, None
                continue
            if prev is None or r.dt_ms > 100:
                anchor, run, prev = r, 0, r
                continue
            p = prev
            d = np.hypot(r.box_cx - p.box_cx, r.box_cy - p.box_cy)
            df.at[b, 'box_speed'] = d / (r.dt_ms / 1000) if r.dt_ms and r.dt_ms > 0 else np.nan
            if d > 0.5 * (r.box_size + p.box_size):
                df.at[b, 'jump'] = 1
            if r.af_boxes == p.af_boxes:
                run += 1
                df.at[b, 'box_same'] = 1
                c, mad = _content_change(anchor.get('bdesc'), r.get('bdesc'))
                df.at[b, 'content_corr'], df.at[b, 'content_mad'] = c, mad
                oc = _outside_change(anchor, r)
                df.at[b, 'out_change'] = oc
                if run >= FREEZE_RUN and np.isfinite(oc) and oc > FREEZE_OUT:
                    df.at[b, 'frozen'] = 1
            else:
                anchor, run = r, 0
            df.at[b, 'box_run'] = run
            prev = r
    return df


def _outside_change(a, r, thr=6.0):
    """share of the whole-frame descriptor cells outside the box (and a one-cell
    margin) whose grey level changed by > thr since frame a"""
    A, C = a.get('gdesc'), r.get('gdesc')
    if not isinstance(A, (list, np.ndarray)) or not isinstance(C, (list, np.ndarray)) or len(A) != len(C):
        return np.nan
    gw, gh = 32, 22
    if len(A) != gw * gh:
        return np.nan
    A, C = np.asarray(A, float).reshape(gh, gw), np.asarray(C, float).reshape(gh, gw)
    boxes = _boxes(r.get('af_boxes')) or _boxes(r.get('mbox'))
    iw, ih = r.get('img_w'), r.get('img_h')
    if not boxes or not iw or not ih or not (np.isfinite(iw) and np.isfinite(ih)) or iw <= 0 or ih <= 0:
        return np.nan
    cw, ch = iw / gw, ih / gh
    m = np.ones((gh, gw), bool)
    for x0, y0, x1, y1 in boxes:
        m[max(0, int(y0 // ch) - 1) : int(y1 // ch) + 2, max(0, int(x0 // cw) - 1) : int(x1 // cw) + 2] = False
    return float((np.abs(C - A)[m] > thr).mean()) if m.any() else np.nan


def _content_change(d0, d1):
    if not isinstance(d0, (list, np.ndarray)) or not isinstance(d1, (list, np.ndarray)):
        return np.nan, np.nan
    a, b = np.asarray(d0, float), np.asarray(d1, float)
    if a.shape != b.shape or not np.isfinite(a).all() or not np.isfinite(b).all():
        return np.nan, np.nan
    mad = float(np.abs(a - b).mean())
    sa, sb = a.std(), b.std()
    if sa < 2 or sb < 2:  # flat content (sky): correlation is meaningless
        return np.nan, mad
    return float(np.corrcoef(a, b)[0, 1]), mad


def _dof_series(df, s, n, fl):
    """dof_mm per row: 2 N c (1 + m) / m^2 with the magnification m of field/optics.py and c scaled by the sensor
    diagonal (0.03 mm at full frame), both from the file's tags. Adds the columns mag, coc_mm and sensor_mm (NaN
    where unknown). Rows without a magnification (no focal length or focus distance, focus closer than 4 f) or
    without a sensor size in the file give NaN"""
    from . import optics

    nan = np.nan
    sd = df['sensor_diag'].values if 'sensor_diag' in df else [None] * len(df)
    mag, coc, dof, smm = [], [], [], []
    for i, (si, ni, fi) in enumerate(zip(np.asarray(s, float), np.asarray(n, float), np.asarray(fl, float))):
        fr = dict(fl=fi, fd_mm=si, sensor_diag=sd[i])
        m = optics.magnification(fr)['m']
        d = optics.sensor(fr)[0]
        c = optics.coc_mm(d)
        d_mm = optics.dof_mm(ni, c, m)
        mag.append(nan if m is None else m)
        coc.append(nan if c is None else c)
        smm.append(nan if d is None else d)
        dof.append(nan if d_mm is None else d_mm)
    df['mag'] = mag
    df['coc_mm'] = coc
    df['sensor_mm'] = smm
    return dof


def focus_distance(df):
    """fd_img = the focus distance that belongs to each image: the maker-note
    value recorded FD_LAG stills later in the same burst (the tags lag the image)."""
    fl = pd.to_numeric(df.fl, errors='coerce')
    n = pd.to_numeric(df.fnum, errors='coerce')
    lf = df.file.str.lower()
    ftype = np.where(lf.str.endswith(('.jpg', '.jpeg')), 'jpg', np.where(lf.str.endswith('.orf'), 'orf', 'cr3'))
    df['fd_lag'] = [FD_LAG[t] for t in ftype]
    df['fd_img'] = np.nan
    for lag in np.unique(df.fd_lag):
        m = df.fd_lag == lag
        lo, f = int(np.floor(lag)), lag - np.floor(lag)
        a = df[m].groupby('burst').fd_mm.shift(-lo)
        df.loc[m, 'fd_img'] = a if f == 0 else (1 - f) * a + f * df[m].groupby('burst').fd_mm.shift(-lo - 1)
    s = df.fd_img.fillna(df.fd_mm)  # last frames of a burst / single frames: the recorded value
    df['dof_mm'] = _dof_series(df, s, n, fl)
    df['fd_rev'] = 0
    df['fd_vel'] = np.nan
    for _, g in df.groupby('burst'):
        g = g[np.isfinite(g.fd_img)]
        if len(g) < 3:
            continue
        t = g.ts.values
        v = np.gradient(g.fd_img.values, t) if len(np.unique(t)) == len(t) else np.full(len(g), np.nan)
        df.loc[g.index, 'fd_vel'] = v
        # turning points of the focus distance with significant swings
        x, dof = g.fd_img.values, np.nanmedian(g.dof_mm.values)
        ext = [0]  # indices of alternating extrema
        direction = 0
        for k in range(1, len(x)):
            step = x[k] - x[ext[-1]]
            if direction == 0:
                if abs(step) >= REV_NOISE * dof:
                    direction = np.sign(step)
                    ext.append(k)
                continue
            if np.sign(x[k] - x[ext[-1]]) == direction:
                ext[-1] = k  # still moving the same way: extend the swing
            elif abs(x[k] - x[ext[-1]]) >= REV_NOISE * dof:
                direction = -direction
                ext.append(k)
        # a reversal = an interior extremum with swings >= REV_DOF DOF on both sides
        for j in range(1, len(ext) - 1):
            if abs(x[ext[j]] - x[ext[j - 1]]) >= REV_DOF * dof and abs(x[ext[j + 1]] - x[ext[j]]) >= REV_DOF * dof:
                df.at[g.index[ext[j]], 'fd_rev'] = 1


def focus_scores(df):
    df['floor'] = np.nan
    df['es'] = np.nan
    df['ring_es'] = np.nan
    for bid, g in df.groupby('burst'):
        m = g[g.af_mode == 'single']
        if not len(m):
            m = g
        for f in FLOORS:
            if np.isfinite(m[f'box_es{f}']).mean() >= 0.7:
                break
        df.loc[g.index, 'floor'] = f
        df.loc[g.index, 'es'] = g[f'box_es{f}']
        df.loc[g.index, 'ring_es'] = g[f'ring_es{f}']
    df['es_ref'] = np.nan
    df['ref_scope'] = ''
    # fallback for short bursts (selected keepers): the 75th percentile over the folder's tracked frames
    # with the same optics and JPEG rendering (lens + extender, f-number, picture style, sharpening),
    # else the same rendering, else the whole folder - whichever first has >= MIN_GROUP frames
    fn = pd.to_numeric(df.fnum, errors='coerce')
    df['_optics'] = df.get('RFLensType', df.get('LensModel')).astype(str) + ' f/' + fn.round(1).astype(str)
    df['_style'] = (
        df.get('PictureStyle', pd.Series('', index=df.index)).astype(str)
        + ' '
        + df.get('Sharpness', pd.Series('', index=df.index)).astype(str)
    )
    tracked = df[(df.af_mode == 'single') & np.isfinite(df.es)]
    levels = [('optics', ['dir', '_optics', '_style']), ('style', ['dir', '_style']), ('folder', ['dir'])]
    refs = {name: (keys, tracked.groupby(keys).es.agg(['size', lambda v: v.quantile(REF_Q)])) for name, keys in levels}
    for bid, g in df.groupby('burst'):
        s = g[(g.af_mode == 'single') & np.isfinite(g.es)]
        if len(s) >= MIN_REF:
            df.loc[g.index, 'es_ref'], df.loc[g.index, 'ref_scope'] = s.es.quantile(REF_Q), 'burst'
            continue
        for i in g.index:
            for name, (keys, tab) in refs.items():
                k = tuple(df.at[i, c] for c in keys)
                k = k[0] if len(k) == 1 else k
                if k in tab.index and tab.loc[k, 'size'] >= MIN_GROUP:
                    df.at[i, 'es_ref'], df.at[i, 'ref_scope'] = tab.loc[k].iloc[1], name
                    break
    df.drop(columns=['_optics', '_style'], inplace=True)
    df['es_rel'] = df.es / df.es_ref
    df['bg_ratio'] = df.ring_es / df.es
    df['ring_rel'] = np.nan
    df['bg_rel'] = np.nan
    df['mb_ex'] = np.nan
    for bid, g in df.groupby('burst'):
        sharp = g[(g.es_rel >= SHARP) & (g.af_mode == 'single')]
        if len(sharp) >= 3:  # ring / ratio references need >= 3 sharp frames of the burst
            df.loc[g.index, 'ring_rel'] = g.ring_es / sharp.ring_es.median()
            df.loc[g.index, 'bg_rel'] = g.bg_ratio / sharp.bg_ratio.median()
        mb0 = sharp.box_mb.median() if len(sharp) >= 3 else g.box_mb.median()
        df.loc[g.index, 'mb_ex'] = g.box_mb - mb0
    df['smear_px'] = df.box_speed * pd.to_numeric(df.exp_s, errors='coerce')


def unrated(df):
    """boolean array: the frames the Empty Target rule left unrated (tg_state 'empty' or 'noisy', written by rawgate.score_frames)"""
    if 'tg_state' not in df:
        return np.zeros(len(df), bool)
    return (df['tg_state'].fillna('').astype(str) != '').to_numpy()


def lost(df):
    """boolean array: the frames with no target to rate, a multi-point frame with no selection (af_mode not 'single') or a target
    with no detail (unrated)"""
    return (df.af_mode != 'single').to_numpy() | unrated(df)


def verdicts(df):
    v = np.full(len(df), 'soft', dtype=object)
    lost_ = lost(df)
    sharp = (df.es_rel >= SHARP).values
    motion = (df.mb_ex >= MB_EX).values  # smear_px alone fires on the screen (stepped display), so image evidence only
    bg = ((df.bg_rel >= BG) & (df.ring_rel >= 1.0)).values  # NaN (no burst reference) -> False
    na = ~np.isfinite(df.es_rel.values)
    v[bg] = 'bg'
    v[motion] = 'motion'
    v[sharp] = 'sharp'
    v[na] = 'nodata'
    v[lost_] = 'lost'
    df['verdict'] = v
    b = df['fa_level'].fillna('nodata').astype(str) if 'fa_level' in df else pd.Series('nodata', index=df.index)
    df['level'] = np.where(lost_, 'lost', b.replace({'': 'nodata'}))


def _numeric_box_cols(df):
    """the box feature columns and the focus distance fd_mm as float. A row loaded from a cache file holds null
    for NaN (the viewer saves NaN that way; a fresh row holds NaN), so a column where every frame lacks the value
    (no focus distance tag, no AF box) is object dtype (all None) and np.isfinite raises on it."""
    for c in df.columns:
        if (
            c.startswith(('box_es', 'ring_es'))
            and c != 'box_es_dirs'
            or c in ('box_mb', 'box_lapn', 'ring_lapn', 'fd_mm')
        ):
            df[c] = pd.to_numeric(df[c], errors='coerce')


def analyse(df, gap=GAP):
    _numeric_box_cols(df)
    df = group(df, gap)
    box_geometry(df)
    box_behaviour(df)
    focus_distance(df)
    focus_scores(df)
    verdicts(df)
    return df


def _first(g, mask, after=None):
    t = g.t_ms[mask]
    return float(t.iloc[0]) if len(t) else np.nan


def shot_span(g):
    """(first, last, missing) in-camera shot numbers of the frames g of one burst: the lowest and highest
    BurstShotNumber, and how many positions up to the highest have no frame here (deleted frames, or frames of
    the burst that are not in the folder; a burst that starts above 1 counts those before it). NaN each unless
    every frame carries the number."""
    n = shot_numbers(g)
    if not len(n) or not n.notna().all():
        return np.nan, np.nan, np.nan
    return float(n.min()), float(n.max()), float(n.max() - len(n))


def summarise(df):
    out = []
    for bid, g in df.groupby('burst'):
        s = g[g.af_mode == 'single']
        # first drop: first frame from which two frames in a row are neither sharp nor likely (lost counts as neither);
        # the level, not the old es_rel verdict (user decision 2026-10-15)
        ns = (~g.level.isin(('sharp', 'likely'))).values
        k = next((i for i in range(len(ns) - 1) if ns[i] and ns[i + 1]), None)
        fd = g.fd_img.fillna(g.fd_mm)
        fd = fd[np.isfinite(fd)]
        slope = fitutil.slope(g.ts[fd.index] - g.ts.iloc[0], fd) if len(fd) >= 3 else np.nan
        r0 = g.iloc[0]
        out.append(
            dict(
                burst=bid,
                dir=r0.dir,
                first_file=r0.file,
                last_file=g.file.iloc[-1],
                start=r0.time,
                n=len(g),
                dur_ms=g.t_ms.iloc[-1],
                **dict(zip(('shot_first', 'shot_last', 'shot_missing'), shot_span(g))),
                fps=(len(g) - 1) / max(g.t_ms.iloc[-1] / 1000, 1e-3),
                servo=r0.servo,
                case=r0.ServoAFCharacteristics,
                ts=r0.AFTrackingSensitivity,
                ad=r0.AFAccelDecelTracking,
                area=r0.AFAreaMode,
                subject=r0.SubjectToDetect,
                eye=r0.EyeDetection,
                drive=r0.ContinuousDrive,
                shutter=r0.ShutterMode,
                lens=r0.LensModel,
                fl=r0.fl,
                fnum=r0.fnum,
                exp_s=r0.exp_s,
                iso=r0.iso,
                floor=r0.floor,
                es_ref=float(r0.es_ref),
                ref_scope=r0.ref_scope,
                single=float((g.af_mode == 'single').mean()),
                head_share=float((s.box_kind == 'head').mean()) if len(s) else np.nan,
                # the shares count the frame level (sharp, likely, soft, verysoft, unsure, wrongpart), as each frame
                # shows it; the old es_rel verdict stays a per-frame column only
                sharp=float((g.level == 'sharp').mean()),
                sharp_of_tracked=float((s.level == 'sharp').mean()) if len(s) else np.nan,
                level_sharp=int((s.level == 'sharp').sum()),
                level_likely=int((s.level == 'likely').sum()),
                level_unsure=int((s.level == 'unsure').sum()),
                level_soft=int((s.level == 'soft').sum()),
                level_verysoft=int((s.level == 'verysoft').sum()),
                level_wrong=int((s.level == 'wrongpart').sum()),
                lost=int((g.level == 'lost').sum()),
                first_lost_ms=_first(g, g.level == 'lost'),
                first_drop_ms=float(g.t_ms.iloc[k]) if k is not None else np.nan,
                frozen=int(g.frozen.sum()),
                first_frozen_ms=_first(g, g.frozen == 1),
                jumps=int(g.jump.sum()),
                kind_flips=int(g.kind_flip.sum()),
                kind_flips_per_s=float(g.kind_flip.sum() / max(g.t_ms.iloc[-1] / 1000, 1e-3)) if len(g) > 1 else np.nan,
                fd_start_m=float(fd.iloc[0] / 1000) if len(fd) else np.nan,
                fd_end_m=float(fd.iloc[-1] / 1000) if len(fd) else np.nan,
                fd_slope_mm_s=slope,
                fd_rev=int(g.fd_rev.sum()),
                dof_mm=float(g.dof_mm.median()),
                smear_med_px=float(g.smear_px.median()),
                mb_med=float(g.box_mb.median()),
            )
        )
    out = pd.DataFrame(out)
    if len(out):
        # a burst whose own reference is much softer than the folder's typical burst may be soft throughout
        med = out[out.ref_scope == 'burst'].groupby('dir').es_ref.median()
        out['ref_vs_folder'] = out.es_ref / out.dir.map(med)
        out['ref_low'] = (out.ref_vs_folder < 0.8).astype(int)
    return out
