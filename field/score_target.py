# SPDX-License-Identifier: GPL-3.0-or-later
"""The shared scoring of a target: score_target(fr, rgd, uw, frame_cols, burst_cols) turns the rows of one target (the AF box
target, field/af_target.py, or the Subject target, field/subject_target.py) into the frames, bursts and explain dicts the viewer
serves. It runs the whole chain, algorithms (rawgate.score_frames, merged12 per burst group), Burst Registration terms
(regdetail.apply), the model levels (rescore, source_levels), caps and verdicts (B.verdicts), burst summaries and the rank in
burst, and it knows nothing about which kind of target the rows are: a row is a frame measured on its box, the camera's AF box or
the Subject zone, and the module never reads where the box came from. The two target modules build the rows and own their data
files (the Burst Registration cache); neither imports the other and this module imports neither.

The table fr is the folder's rows after burst.analyse, one row per scored frame, with the target's box in the single-box columns
(af_mode 'single' for a frame that has a target; rows with another af_mode are unrated: why in mg_why). rgd: the target's
Burst Registration entries dict key_of(path) -> entry (regdetail.apply). uw: the user's fusion weights or None. frame_cols and
burst_cols: the columns of the served frame and burst dicts (af_viewer.FRAME_COLS, BURST_COLS)."""

import math

import numpy as np
import pandas as pd

from field import burst as B
from field import boxbackend, cppmodel, cr3compat, diffraction, focus_abs, precap, rawgate, regdetail

LEVEL_KEYS = cppmodel.LEVEL_KEYS
SOURCES = focus_abs.SOURCES
SRC_COLS = {s: list(focus_abs.src_cols(s).values()) + list(focus_abs.sm_cols(s).values()) for s in SOURCES}


def jsonable(v):
    if isinstance(v, np.ndarray):
        return v.round(1).tolist()
    if isinstance(v, (np.floating, float)):
        return None if not math.isfinite(float(v)) else float(v)
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, np.bool_):
        return bool(v)
    return v


def clean(d):
    return {k: jsonable(v) for k, v in d.items()}


def rescore(df):
    """p_sharp and level from the stored features with the current coefficients: focus_abs for python / numpy
    rows, field/cppmodel.py for cpp rows (box_backend)"""
    for c in (
        'fa_tile75',
        'fa_tiles',
        'fa_hf',
        'fa_sn',
        'fa_ob',
        'fa_obn',
        'fa_s_bb',
        'fa_s_bbn',
        'fa_s_cov',
        'fa_s_ob25',
        'fa_s_bf25',
        'fa_s_conf',
    ):
        if c not in df:
            df[c] = np.nan
    num = lambda c: pd.to_numeric(df[c], errors='coerce')
    pb = [
        focus_abs.classify(t, n, h, i, ob, 0 if np.isnan(obn) else obn, sbb, sbn, scov, sob, sbf, sc)
        if m == 'single' and np.isfinite(h if h is not None else np.nan)
        else (np.nan, 'nodata')
        for t, n, h, i, ob, obn, sbb, sbn, scov, sob, sbf, sc, m in zip(
            num('fa_tile75'),
            num('fa_tiles'),
            num('fa_hf'),
            num('fa_sn'),
            num('fa_ob'),
            num('fa_obn'),
            num('fa_s_bb'),
            num('fa_s_bbn'),
            num('fa_s_cov'),
            num('fa_s_ob25'),
            num('fa_s_bf25'),
            num('fa_s_conf'),
            df.af_mode,
        )
    ]
    if 'box_backend' in df:  # cpp rows: their own model (field/cppmodel.py) on the lib_* features
        cpp = ((df['box_backend'] == 'cpp') & (df.af_mode == 'single')).to_numpy()
        if cpp.any():
            # the aperture columns give the AF box's widths their Diffraction Correction (cppmodel.classify_row)
            cols = [
                c
                for c in df.columns
                if c.startswith((cppmodel.PREFIX, cppmodel.RAW_PREFIX, 'fa_', 'mg_'))
                or c == 'iso'
                or c in diffraction.INPUTS
            ]
            for i, r in zip(np.nonzero(cpp)[0], df.loc[cpp, cols].to_dict('records')):
                pb[i] = boxbackend.rescore_row(dict(r, box_backend='cpp'))
    for i in np.nonzero(B.unrated(df))[
        0
    ]:  # Empty Target: a frame with no detail in its target has no box-only score either
        pb[i] = (np.nan, 'nodata')
    df['fa_p'] = [p for p, _ in pb]
    df['fa_level'] = [b for _, b in pb]
    source_levels(df, pb)


def source_levels(df, pb_yolo):
    """the three levels (cppmodel.LEVEL_KEYS) as columns p_<key> / b_<key>: the AF-box mode (the level rescore just
    computed), the Subject mode (cppmodel.classify_subject) and the AF+Subject mode (cppmodel.combine, whose
    case goes to c_mix.yolo). Rows without subject columns (the first pass, a burst with no selected subject)
    get the box-only level in the AF-box and AF+Subject modes and nodata in the Subject mode; frames without a
    single AF box get nodata in all three."""
    n = len(df)
    single = (df.af_mode == 'single').to_numpy() & ~B.unrated(df)  # an Empty Target frame is lost in every level
    cpp = ((df['box_backend'] == 'cpp').to_numpy() if 'box_backend' in df else np.zeros(n, bool)) & single
    need = [
        c
        for c in df.columns
        if c.startswith((cppmodel.PREFIX, cppmodel.RAW_PREFIX))
        or c.startswith(('fa_', 'mg_'))
        or c in ('iso', 'af_mode')
        or c in diffraction.INPUTS  # the Diffraction Correction of the Subject Score's widths needs the aperture
        or c in SRC_COLS['yolo']
    ]
    recs = df[need].to_dict('records')
    out = {k: ([math.nan] * n, ['nodata'] * n) for k in LEVEL_KEYS}
    out['box.yolo'] = ([p for p, _ in pb_yolo], [b for _, b in pb_yolo])
    case = [''] * n
    for i, r in enumerate(recs):
        if not single[i]:
            continue
        box = cppmodel.box_level(r) if cpp[i] else None  # the AF box alone, for the AF+Subject mode
        out['sub.yolo'][0][i], out['sub.yolo'][1][i] = cppmodel.classify_subject(r, 'yolo')
        bx = box or (out['box.yolo'][0][i], out['box.yolo'][1][i])
        m = cppmodel.combine(
            r,
            bx,
            (out['sub.yolo'][0][i], out['sub.yolo'][1][i]),
            'yolo',
            (out['box.yolo'][0][i], out['box.yolo'][1][i]),
        )
        out['mix.yolo'][0][i], out['mix.yolo'][1][i], case[i] = m
    for k, (P, Bd) in out.items():
        df['p_' + k] = P
        df['b_' + k] = Bd
    df['c_mix.yolo'] = case


def score_target(fr, rgd, uw, frame_cols, burst_cols):
    """score the rows of one target -> (frames, bursts, mgx). fr: the target's table after burst.analyse (changed in place: the
    scored columns are added); rgd: its Burst Registration entries; uw: the user's fusion balance or None; frame_cols,
    burst_cols: the columns of the served dicts. frames: one dict per row (the frame columns plus n, rank, n_ranked, the
    nine levels as levels {key: [p, level, rank, n]} with the AF+Subject case appended to the mix keys, precap); bursts: the
    burst summary dicts with the best frame of each level key; mgx: file -> the frame's merged.burst_explain dict. The rank is the
    competition rank (1, 1, 3) of the shown score fa_p (S / 100 for a merged frame) in the burst among the rows that have a single box and a
    score: equal scores share a rank, nothing else breaks a tie, a frame without a score has no rank. Empty-table callers do not call this."""
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        rawgate.score_frames(fr, uw)  # the merged p needs the burst focus score (es) of B.analyse
        regdetail.apply(fr, rgd, uw)  # the registered readings enter the Stage A terms
        rescore(fr)  # levels from the merged p (cpp rows) or the backend's own model
        B.verdicts(fr)  # level = fa_level
        bu = B.summarise(fr)
        mgx = dict(zip(fr['file'], fr['mg_ex'])) if 'mg_ex' in fr else {}  # the explain dict of each scored frame
    miss = [c for c in frame_cols if c not in fr.columns]  # same keys before and after the first detector
    fr = pd.concat([fr, pd.DataFrame(np.nan, index=fr.index, columns=miss)], axis=1).copy()  # result, so that
    # result does not change every frame's output dict; one concat plus a copy keeps the frame unfragmented
    fr['af_note'] = [
        cr3compat.af_note(r)
        for r in fr[['af_mode', 'focus_pts', 'AFAreaMode', 'FocusMode', 'Model']].to_dict('records')
    ]
    fr['n'] = fr.groupby('burst').file.transform('size')
    # best of burst = the highest shown score among the frames with a single AF box (equal scores share rank 1); the rank is the
    # shown score fa_p (S / 100 of a merged frame, the backend's own p of a frame without a RAW reading) and nothing else
    ok = (fr.af_mode == 'single') & fr.fa_p.notna() & ~B.unrated(fr)  # an Empty Target frame is not ranked
    fr['rank'] = np.nan
    gk = pd.Series(rawgate.burst_keys(fr), index=fr.index)  # the burst of the table (one target's frames)
    fr.loc[ok, 'rank'] = fr.fa_p[ok].groupby(gk[ok]).rank(ascending=False, method='min')
    fr['n_ranked'] = gk.map(gk[ok].value_counts()).fillna(0)
    best = (
        fr[fr['rank'] == 1].groupby('burst').file.first()
    )  # equal scores share rank 1: the first of them in file order
    # the nine levels (source_levels): each ranked by its own score within its burst as above; frames without a single AF box are
    # lost in every level, as in B.verdicts; the page projects the active key into level / fa_p / rank
    lost = B.lost(fr)
    kb, kbest, kcnt = {}, {}, {}
    for k in LEVEL_KEYS:
        pk = pd.to_numeric(fr['p_' + k], errors='coerce')
        bk = pd.Series(np.where(lost, 'lost', fr['b_' + k].fillna('nodata').astype(str)), index=fr.index)
        okk = (~lost) & pk.notna().to_numpy()
        rk = pd.Series(np.nan, index=fr.index)
        rk[okk] = pk[okk].groupby(fr.burst[okk]).rank(ascending=False, method='min')
        nk = fr.burst.map(fr[okk].groupby('burst').size()).fillna(0)
        kb[k] = (pk.to_numpy(), bk.to_numpy(), rk.to_numpy(), nk.to_numpy())
        kbest[k] = fr[rk == 1].groupby('burst').file.first()
        kcnt[k] = pd.DataFrame(dict(burst=fr.burst, b=bk)).groupby('burst').b.value_counts().unstack(fill_value=0)
    cmix = {
        s: (fr['c_mix.' + s].fillna('').astype(str).to_numpy() if 'c_mix.' + s in fr else np.full(len(fr), '', object))
        for s in SOURCES
    }
    pcs = precap.annotate(fr)  # pre-capture state and press frame of each CR3 frame (field/precap.py)
    frames = []
    for i, r in enumerate(
        fr[frame_cols + ['n', 'rank', 'n_ranked', 'sources']].to_dict('records')
        if 'sources' in fr
        else fr[frame_cols + ['n', 'rank', 'n_ranked']].to_dict('records')
    ):
        r = clean(r)
        if not isinstance(r.get('sources'), list):
            r['sources'] = []
        r['levels'] = {k: [jsonable(v[0][i]), v[1][i], jsonable(v[2][i]), int(v[3][i])] for k, v in kb.items()}
        r['precap'] = pcs[i]
        for src in SOURCES:  # AF+Subject: the case that decided the level (cppmodel.combine)
            r['levels']['mix.' + src].append(cmix[src][i])
        frames.append(r)
    bursts = []
    for b in bu[[c for c in burst_cols if c in bu.columns]].to_dict('records'):
        b = clean(b)
        b['best'] = best.get(b['burst'])
        bb = {}
        for k in LEVEL_KEYS:
            c = kcnt[k].loc[b['burst']] if b['burst'] in kcnt[k].index else {}
            bb[k] = dict(
                best=kbest[k].get(b['burst']),
                sharp=int(c.get('sharp', 0)),
                likely=int(c.get('likely', 0)),
                soft=int(c.get('soft', 0)),
                verysoft=int(c.get('verysoft', 0)),
                wrong=int(c.get('wrongpart', 0)),
            )
        b['levels'] = bb
        bursts.append(b)
    return frames, bursts, mgx
