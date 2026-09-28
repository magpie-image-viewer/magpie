#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Browser CR3 viewer with the Canon AF overlay (FastStone-style).

    python3 af_viewer.py [ROOT ...] [--port 8052] [--host 0.0.0.0] [-j N]
                         [--box-backend auto|cpp|python|numpy] [--detector on|off] [--det-mode fast|exact]

Serves a static page plus a small JSON API on the given host/port and prints
the URL to open. Only CR3 / JPG files under the given roots are served; raw
files are only read, never written or renamed. With no ROOT the viewer browses the folders picked
recently (saved in config.json), and with none of those the page asks for a folder: its "Open folder…"
button asks the server for a folder dialog (zenity / kdialog, the macOS or Windows folder picker, else
tkinter) and adds the chosen folder as a root. Picking works only for a browser on the same computer
(loopback). A folder inside a root adds no second root, and a new root replaces the roots inside it. The
folder tree is scanned breadth-first under a budget, so a large tree answers quickly; deeper folders load
when they are expanded (GET /api/tree?d=DIR).

Per folder, every file goes through the box backend (field/boxbackend.py: the C++ sharpness library
libsharp through fastframe.analyse, fastframe.analyse with the compiled r52fb kernels, or the original
frame.analyse; AF boxes, in-focus points, focus distance, settings, edge sharpness in the box)
in a process pool, then field/burst.analyse groups the frames into bursts and scores them
(es_rel, verdict, frozen box, head/body, focus-distance lag). Results are
cached: all field/*/cache.json files are read as seeds (same key format as
af_field.py, read-only), new rows go to field/_viewer/cache.json.

The focus rating is the band of field/focus_abs.py (sharp / likely / unsure /
soft / noedge, and wrongpart = missed focus target: sharp detail in the box but
the subject's outline is soft): an absolute, noise-robust score of the tracked
subject in the AF box, fitted on the user's own blind ratings of park1 frames, with no
burst reference. Cached rows are rescored from their stored features (fa_tile75,
fa_tiles, fa_hf, fa_ob, fa_obn, iso; for rows of the cpp backend the library's lib_* features and
field/cppmodel.py) on every folder load, so a refit of the coefficients only needs a restart. The old burst-relative es_rel is still computed and shown in
the AF panel for comparison.

Feedback: the user rates frames in the viewer on rating scale v2 (field/blurscale.py): keys 1-4 grade
the defocus blur at 100 % (Sharp <= 1.5 px, Slight 1.5-3, Soft 3-6, Very soft > 6 px blur disc), keys
5-7 toggle the situation tags motion / wrong part in focus / no subject, which combine with the grade
(the grade then describes the motion blur, the part that is in focus, or whatever is in focus; an optional
focus point marks that part in image pixels). POST /api/rate appends one row per
rating to --ratings (default field/_viewer/ratings_user.csv, last row per file wins, an empty rating
clears) with a snapshot of the frame's features and band, whether the scores were visible when rating,
and what the blur-scale panel showed (limits, reference, focus miss per grade; scale = v2, older rows are
v1); GET /api/ratings?d=DIR returns the folder's current ratings. The page shows its rating tools only with the
Rating tools setting on (GET/POST /api/ratetools, config.json rating_tools; without a saved choice on when the
ratings file holds a rating). GET /api/scale serves the panel (the
reference swatches and the focus miss of each grade for the current frame).
analysis-scripts/focus_abs/refit.py reads the ratings file.

Culling (FastStone-style): key C opens a dialog with the folders copied into most recently (saved in
field/_viewer/config.json), where C or Enter copies the current frame into the chosen one or into a new folder
anywhere outside the browsed roots; C C within half a second copies into the last used folder without the
dialog. Only copies: never a move, never an overwrite; every attempt is appended to field/_viewer/culls.csv.

With ROOT given, the server binds to 0.0.0.0 by default, which makes the files under the roots
readable from the whole LAN; use --host 127.0.0.1 to keep it local. Without ROOT (folders are picked in the
page) it binds to 127.0.0.1 unless --host says otherwise.
"""
import argparse, base64, csv, glob, hashlib, io, json, math, os, signal, socket, struct, sys, threading, time, traceback, warnings
from collections import OrderedDict, deque
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, ThreadPoolExecutor, wait as futures_wait
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, quote
import re, shutil, subprocess
from pathlib import Path

# numpy's BLAS (OpenBLAS / MKL) starts one busy-waiting thread per core in every process. The only BLAS
# call on the per-frame path, the small mask product in field/subject.py, gains nothing from them, and in
# a process pool they oversubscribe the CPU (about 2 s of CPU per frame). One thread gives the same results.
for _v in ('OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ.setdefault(_v, '1')

import numpy as np
import pandas as pd
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import af_field                                  # noqa: E402
from field import boxbackend, burst as B, cppmodel, cr3, cr3compat, engines, focus_abs, frame, tjdec  # noqa: E402
from field import blurscale                                 # noqa: E402
from field import denoise, libview, rawcrop, rawgate        # noqa: E402
from field import lensfloor                                  # noqa: E402
from field import parts                                     # noqa: E402
from field import subject_cpu                               # noqa: E402
from field.subject_cpu import SM_KEYS                       # noqa: E402

EXT = ('.cr3', '.jpg', '.jpeg')
CACHE_DIR = os.path.join(HERE, 'field', '_viewer')
CACHE_PATH = os.path.join(CACHE_DIR, 'cache.json')
STATIC = os.path.join(HERE, 'viewer')
DESC_KEYS = ('gdesc', 'bdesc')
RATINGS_PATH = os.path.join(CACHE_DIR, 'ratings_user.csv')
RATINGS_PATH_DEFAULT = RATINGS_PATH
RATINGS = blurscale.LABELS    # scale v2 `rating` values; v1 (rows without scale) had sharp, slight, soft, motion, nobird, wrongpart
RATE_COLS = ['t', 'path', 'dir', 'file', 'rating', 'shown', 'band', 'fa_p', 'fa_tile75', 'fa_tiles', 'fa_hf', 'fa_sn',
             'fa_ob', 'fa_obn', 'iso', 'box_kind', 'af_boxes', 'es', 'es_rel', 'verdict', 'burst', 'model']

FRAME_COLS = ['file', 'burst', 'i', 't_ms', 'dt_ms', 'time', 'af_mode', 'af_boxes', 'focus_pts', 'af_in_focus',
              'box_kind', 'box_kind_s', 'box_size', 'box_size_img', 'kind_flip', 'jump', 'frozen', 'box_same',
              'box_run', 'box_speed', 'out_change', 'fd_mm', 'fd_src', 'fd_img', 'fd_lo', 'fd_hi', 'dof_mm', 'fd_rev',
              'fd_vel', 'floor', 'es', 'ring_es', 'es_ref', 'ref_scope', 'es_rel', 'bg_ratio', 'ring_rel', 'bg_rel',
              'box_mb', 'mb_ex', 'smear_px', 'verdict', 'band', 'fa_p', 'fa_tile75', 'fa_tiles', 'fa_hf', 'fa_sn', 'fa_ob', 'fa_obn', 'img_w', 'img_h', 'fl', 'fnum', 'exp_s', 'iso', 'roll',
              'pitch', 'ev', 'setting', 'servo', 'LensModel', 'Model', 'FocusMode', 'ShutterMode',
              'SubjectSwitching', 'AIServoFirstImage', 'AIServoSecondImage', 'ActionPriority',
              'InitialAFPointInServo', 'ImageStabilization', 'Orientation', 'PictureStyle', 'Sharpness',
              'HighISONoiseReduction', 'ServoAFCharacteristics', 'CaseAutoSetting', 'AFTrackingSensitivity',
              'AFAccelDecelTracking', 'AFAreaMode', 'SubjectToDetect', 'EyeDetection', 'WholeAreaTracking',
              'ContinuousDrive', 'expcomp', 'CanonExposureMode', 'MeteringMode', 'WhiteBalance', 'Quality',
              'mg_p', 'mg_model', 'mg_why', 'raw_gate', 'raw_why']   # merged model (field/rawgate.py score_frames)
SUBJ_COLS = ['subj_box', *focus_abs.SUBJECT_KEYS]   # subject context (field/subject.py), NaN without the detector
RATE_COLS += SUBJ_COLS
FRAME_COLS += SUBJ_COLS + ['s_mode', 'box_backend', 'af_note']   # s_mode: detector mode of the subject features (journal rows);
                                                      # box_backend: field/boxbackend.py backend of the box features
# box feature columns that burst.analyse / rescore read and a frame without an AF box does not have: added (empty)
# only when no frame of the folder has them
NOBOX_COLS = dict(mbox='', **{k: np.nan for k in ('box_es25', 'box_es40', 'box_es60', 'ring_es25', 'ring_es40',
                                                   'ring_es60', 'box_mb', 'box_lapn', 'ring_lapn')})
# the library features the AF panel shows for cpp rows (field/cppmodel.py; NaN on rows of other backends)
LIB_COLS = [cppmodel.PREFIX + k for k in ('es_c50', 'es_n50', 'tiles_c', 'tiles_total', 'ob_med', 'ob_q25', 'ob_n',
                                          'noise_ref', 'tx_ok', 'p_tex')]
FRAME_COLS += LIB_COLS
# subject sources (notes/superpowers/specs/2026-09-26-subject-mode-design.md): every source's AF-box-mode subject
# features and Subject-mode features (journal and cache rows), the columns the page reads per source (subject
# box, confidence, box offset, sharpest zone, qualifying tiles), and the nine bands (cppmodel.BAND_KEYS)
SOURCES = focus_abs.SOURCES
SRC_COLS = {s: list(focus_abs.src_cols(s).values()) + list(focus_abs.sm_cols(s).values())
            + (['hs_fallback', 'hs_fconf'] if s == 'hybrid' else []) for s in SOURCES}
SRC_V = frame.source_versions()
SRC_NAME = {'camera': 'Camera', 'yolo': 'YOLO', 'hybrid': 'Hybrid'}
PAGE_SRC_COLS = []
for _s in SOURCES:
    _c, _m = focus_abs.src_cols(_s), focus_abs.sm_cols(_s)
    PAGE_SRC_COLS += [_c['subj_box'], _c['fa_s_conf'], _c['fa_s_off'], _c['fa_s_iou'], _m['sm_zone'], _m['sm_tiles_q'],
                      _m['sm_rej'], _m['sm_tiles_rej'], _m['sm_tiles_meas']]
PAGE_SRC_COLS = [c for c in dict.fromkeys(PAGE_SRC_COLS) if c not in FRAME_COLS]
FRAME_COLS += PAGE_SRC_COLS
# subject parts (field/parts.py): eye, head, upper body, body of the YOLO subject, measured in the detector pass;
# 'parts' is not a subject source: its version is src_v['parts'] (frame.parts_version), pt_coco the COCO class
PT_COLS = list(parts.COLS) + ['pt_coco']
PARTS_VER = frame.parts_version()


def set_occ_reject(on):
    """switch the Subject mode's occluder tile rejection (subject_cpu.REJECT) in this process; the source and
    parts versions carry it, so the rows measured with the other setting are out of date"""
    global SRC_V, PARTS_VER
    subject_cpu.REJECT = bool(on)
    SRC_V, PARTS_VER = frame.source_versions(), frame.parts_version()


def refresh_src_v():
    """recompute the source and parts versions (they carry the detector and pose model files, field/engines.py)"""
    global SRC_V, PARTS_VER
    SRC_V, PARTS_VER = frame.source_versions(), frame.parts_version()


def set_defocus_cue(on):
    """switch the Defocus Cue of the Camera finder (subject_cpu.DEFOCUS_CUE) in this process; the source and
    parts versions carry it (camera_version), so the rows found with the other setting are out of date"""
    global SRC_V, PARTS_VER
    subject_cpu.DEFOCUS_CUE = bool(on)
    SRC_V, PARTS_VER = frame.source_versions(), frame.parts_version()


FRAME_COLS += [c for c in PT_COLS if c not in FRAME_COLS]
BAND_KEYS = cppmodel.BAND_KEYS
# ratings snapshot: the active mode and source, the nine bands, and the other sources' features (appended last)
RATE_SRC_COLS = [c for s in ('camera', 'hybrid') for c in SRC_COLS[s]] + list(focus_abs.sm_cols('yolo').values())
# the neural-network outputs of a row: the YOLO and Hybrid sources (the YOLO11-seg detector) and the subject parts
# (pose models). With the detector turned off (--detector off, R52_DETECTOR=off) or the Neural networks setting off
# they are hidden (hide_nn): the journal keeps them, but no band, view or rating snapshot uses them
NN_SOURCES = ('yolo', 'hybrid')
NN_COLS = list(dict.fromkeys(SUBJ_COLS + SRC_COLS['yolo'] + SRC_COLS['hybrid']))


def hide_nn(r):
    """blank the neural-network outputs of row r in place (NN_COLS, the parts, s_mode, and the YOLO / Hybrid /
    parts entries of sources, masks, src_v and ms; the dicts and lists are replaced, not changed) -> r"""
    for k in NN_COLS:
        r[k] = '' if k in ('subj_box', 'hs_box') or k.endswith(('sm_zone', 'sm_rej')) else np.nan
    for k in PT_COLS:
        r[k] = '' if k in parts.TEXT_COLS else np.nan
    r['s_mode'] = None
    if isinstance(r.get('sources'), list):
        r['sources'] = [x for x in r['sources'] if x not in NN_SOURCES]
    for k in ('masks', 'src_v', 'ms'):
        if isinstance(r.get(k), dict):
            r[k] = {x: v for x, v in r[k].items() if x not in NN_SOURCES + ('parts',)}
    return r


RATE_COLS_SUBJECT = ['mode', 'source'] + [f'{x}_{k}' for k in BAND_KEYS for x in ('band', 'p')] + RATE_SRC_COLS
BURST_COLS = ['burst', 'first_file', 'last_file', 'start', 'n', 'dur_ms', 'fps', 'servo', 'case', 'ts', 'ad', 'area',
              'subject', 'eye', 'drive', 'shutter', 'lens', 'fl', 'fnum', 'exp_s', 'iso', 'floor', 'es_ref',
              'ref_scope', 'single', 'head_share', 'sharp', 'sharp_of_tracked', 'band_sharp', 'band_likely', 'band_wrong', 'soft', 'motion', 'bg', 'lost',
              'first_lost_ms', 'first_drop_ms', 'frozen', 'first_frozen_ms', 'jumps', 'kind_flips',
              'kind_flips_per_s', 'fd_start_m', 'fd_end_m', 'fd_slope_mm_s', 'fd_rev', 'dof_mm', 'smear_med_px',
              'mb_med', 'ref_vs_folder', 'ref_low']

# culling (FastStone-style "C C" copy): copies of loaded frames into folders picked in the C dialog
CONFIG_PATH = os.path.join(CACHE_DIR, 'config.json')
CULLS_PATH = os.path.join(CACHE_DIR, 'culls.csv')
CULL_COLS = ['time', 'path', 'dest', 'status']
CULL_MARGIN = 256 * 1024 * 1024         # free space kept on the destination drive after a copy
CULL_RECENT = 20                        # copy folders kept in the C dialog's list (config.json cull_recent)

# background detector pass: results are appended to this journal (JSON lines, last line per cache key wins)
JOURNAL_PATH = os.path.join(CACHE_DIR, 'subject.jsonl')
TRACKED_PATH = os.path.join(CACHE_DIR, 'tracked.json')   # burst tracks applied to their bursts (POST /api/track/apply)
SCORE_EVERY = 2.0                       # s between burst re-scorings of a folder while its frames change
SCORE_DUTY = 4.0                        # during pass B, wait at least this many times the last scoring's duration
SAVE_EVERY = 60.0                       # s between cache saves during a long box-only pass

# rating scale v2: what the blur-scale panel showed with each rating (field/blurscale.py snapshot), appended
# after the older columns so an existing ratings file only gets a longer header line
SCALE_COLS = ['scale', 'bs_limits', 'bs_sharp_eff', 'bs_airy_px', 'bs_pitch_um', 'bs_pitch_src', 'bs_fl', 'bs_fnum',
              'bs_fd_m', 'bs_fd_src', 'bs_ref', 'miss_sharp_front_mm', 'miss_sharp_back_mm', 'miss_slight_front_mm',
              'miss_slight_back_mm', 'miss_soft_front_mm', 'miss_soft_back_mm']
RATE_COLS += ['box_backend'] + SCALE_COLS
# combined ratings (blurscale.RATING_COLS): grade, tags (semicolon-joined, blurscale.TAGS order) and the optional
# focus point in image pixels; appended last, so a file from before only gets a longer header line again
RATE_COLS += list(blurscale.RATING_COLS)
# Subject mode: appended after those, so an existing file again only gets a longer header line
RATE_COLS += [c for c in RATE_COLS_SUBJECT if c not in RATE_COLS]


def set_state_dir(d):
    """put the viewer's own files (cache, detector journal, config, culls, default ratings) in folder d"""
    global CACHE_DIR, CACHE_PATH, RATINGS_PATH, CONFIG_PATH, CULLS_PATH, JOURNAL_PATH, TRACKED_PATH
    CACHE_DIR = os.path.abspath(d)
    CACHE_PATH = os.path.join(CACHE_DIR, 'cache.json')
    RATINGS_PATH = os.path.join(CACHE_DIR, 'ratings_user.csv')
    CONFIG_PATH = os.path.join(CACHE_DIR, 'config.json')
    CULLS_PATH = os.path.join(CACHE_DIR, 'culls.csv')
    JOURNAL_PATH = os.path.join(CACHE_DIR, 'subject.jsonl')
    TRACKED_PATH = os.path.join(CACHE_DIR, 'tracked.json')


def sig(p):
    return f'{af_field.CACHE_V}:{os.path.abspath(p)}:{os.path.getsize(p)}:{int(os.path.getmtime(p))}'


def compact(r):
    """descriptor lists as float32 arrays: a quarter of the memory, same numbers for burst.py"""
    for k in DESC_KEYS:
        if isinstance(r.get(k), list):
            r[k] = np.asarray(r[k], np.float32)
    return r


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
    """p_sharp and band from the stored features with the current coefficients: focus_abs for python / numpy
    rows, field/cppmodel.py for cpp rows (box_backend)"""
    for c in ('fa_tile75', 'fa_tiles', 'fa_hf', 'fa_ob', 'fa_obn', 'fa_s_bb', 'fa_s_bbn', 'fa_s_cov', 'fa_s_ob25',
              'fa_s_bf25', 'fa_s_conf'):
        if c not in df:
            df[c] = np.nan
    iso = pd.to_numeric(df.get('iso'), errors='coerce')
    num = lambda c: pd.to_numeric(df[c], errors='coerce')
    pb = [focus_abs.classify(t, n, h, i, ob, 0 if np.isnan(obn) else obn, sbb, sbn, scov, sob, sbf, sc)
          if m == 'single' and np.isfinite(h if h is not None else np.nan) else (np.nan, 'nodata')
          for t, n, h, i, ob, obn, sbb, sbn, scov, sob, sbf, sc, m in zip(
              num('fa_tile75'), num('fa_tiles'), num('fa_hf'), iso, num('fa_ob'), num('fa_obn'),
              num('fa_s_bb'), num('fa_s_bbn'), num('fa_s_cov'), num('fa_s_ob25'), num('fa_s_bf25'),
              num('fa_s_conf'), df.af_mode)]
    if 'box_backend' in df:                     # cpp rows: their own model (field/cppmodel.py) on the lib_* features
        cpp = ((df['box_backend'] == 'cpp') & (df.af_mode == 'single')).to_numpy()
        if cpp.any():
            cols = [c for c in df.columns if c.startswith((cppmodel.PREFIX, 'fa_', 'mg_')) or c == 'iso']
            for i, r in zip(np.nonzero(cpp)[0], df.loc[cpp, cols].to_dict('records')):
                pb[i] = boxbackend.rescore_row(dict(r, box_backend='cpp'))
    df['fa_p'] = [p for p, _ in pb]
    df['fa_band'] = [b for _, b in pb]
    source_bands(df, pb)


def source_bands(df, pb_yolo):
    """the nine bands (cppmodel.BAND_KEYS) as columns p_<key> / b_<key>: the AF-box mode per source (YOLO: the
    band rescore just computed; Camera / Hybrid: the same rule with their own subject columns and p_bird
    coefficients, cppmodel.P_COEF_SRC), the Subject mode per source (cppmodel.classify_subject) and the
    AF+Subject mode per source (cppmodel.combine, whose case goes to c_mix.<source>). A source the row does not
    carry gets the box-only band in the AF-box and AF+Subject modes and nodata in the Subject mode; frames
    without a single AF box get nodata in all three."""
    n = len(df)
    single = (df.af_mode == 'single').to_numpy()
    cpp = ((df['box_backend'] == 'cpp').to_numpy() if 'box_backend' in df else np.zeros(n, bool)) & single
    need = [c for c in df.columns if c.startswith(cppmodel.PREFIX) or c.startswith(('fa_', 'pt_', 'mg_'))
            or c in ('iso', 'af_mode') or any(c in SRC_COLS[s] for s in SOURCES)]
    recs = df[need].to_dict('records')
    out = {k: ([math.nan] * n, ['nodata'] * n) for k in BAND_KEYS}
    out['box.yolo'] = ([p for p, _ in pb_yolo], [b for _, b in pb_yolo])
    case = {s: [''] * n for s in SOURCES}
    for i, r in enumerate(recs):
        if not single[i]:
            continue
        box = cppmodel.box_band(r) if cpp[i] else None     # the AF box alone, for the AF+Subject mode
        for src in SOURCES:
            if src != 'yolo':
                if cpp[i]:
                    pb = cppmodel.classify_row(r, src)
                else:
                    v = cppmodel.src_row(r, src)
                    num = lambda k, d=math.nan: fnum(v.get(k)) if math.isfinite(fnum(v.get(k))) else d
                    pb = focus_abs.classify(num('fa_tile75'), num('fa_tiles'), num('fa_hf'), num('iso'), num('fa_ob'),
                                            num('fa_obn', 0), num('fa_s_bb'), num('fa_s_bbn', 0), num('fa_s_cov'),
                                            num('fa_s_ob25'), num('fa_s_bf25'), num('fa_s_conf'),
                                            coef=cppmodel.P_COEF_SRC.get(src))
                out['box.' + src][0][i], out['box.' + src][1][i] = pb
            out['sub.' + src][0][i], out['sub.' + src][1][i] = cppmodel.classify_subject(r, src)
            bx = box or (out['box.' + src][0][i], out['box.' + src][1][i])
            m = cppmodel.combine(r, bx, (out['sub.' + src][0][i], out['sub.' + src][1][i]), src,
                                 (out['box.' + src][0][i], out['box.' + src][1][i]))
            out['mix.' + src][0][i], out['mix.' + src][1][i], case[src][i] = m
    for k, (P, Bd) in out.items():
        df['p_' + k] = P
        df['b_' + k] = Bd
    for src, c in case.items():
        df['c_mix.' + src] = c


def fnum(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return math.nan


def entry_sources(e):
    """subject sources a journal entry or cache row carries: its sources list; a row from before the subject
    sources (YOLO features only, no list) carries YOLO when the detector ran on it"""
    v = e.get('sources')
    if isinstance(v, list):
        return [x for x in SOURCES if x in v]
    return ['yolo'] if math.isfinite(fnum(e.get('fa_s_conf'))) else []


def merge_entry(old, e):
    """journal entry e over the earlier entry old of the same sig: later values win per key; the sources
    list, src_v and masks merge, so a Camera-only result and a later YOLO + Hybrid result add up"""
    if not old:
        return dict(e)
    so, se = entry_sources(old), entry_sources(e)
    out = dict(old)
    for k, v in e.items():
        if k in ('src_v', 'masks', 'ms') and isinstance(v, dict):
            out[k] = {**(old.get(k) if isinstance(old.get(k), dict) else {}), **v}
        elif k != 'sources':
            out[k] = v
    out['sources'] = [x for x in SOURCES if x in so or x in se]
    return out


def det_complete(r, mode, src='yolo'):
    """row r already has the features of subject source src in their current version (SRC_V: the finder,
    the detector model and the Subject-mode features), and for YOLO and Hybrid from a detector run that mode
    `mode` accepts (s_mode 'exact', or any when mode is 'fast'). Rows from before the subject sources have
    no src_v: their YOLO features lack the Subject mode, so every source counts as missing.
    src 'parts': the subject parts in their current version (PARTS_VER)."""
    if src == 'parts':
        return (r.get('src_v') or {}).get('parts') == PARTS_VER
    if (r.get('src_v') or {}).get(src) != SRC_V[src]:
        return False
    if src == 'camera':
        return True
    m = r.get('s_mode')
    return m == 'exact' or (mode == 'fast' and bool(m))


def apply_det(r, e):
    """put the subject features of journal entry e into frame row r: every source e carries (an entry from
    before the subject sources: the YOLO columns), with the masks, src_v and the detector mode"""
    srcs = entry_sources(e)
    cols = [c for x in srcs for c in SRC_COLS[x]] if isinstance(e.get('sources'), list) else SUBJ_COLS
    for k in cols:
        v = e.get(k)
        if k in ('subj_box', 'cs_box', 'hs_box') or k.endswith(('sm_zone', 'sm_rej')):
            r[k] = v if isinstance(v, str) else ''
        else:
            r[k] = np.nan if v is None or v == '' else v
    if 'mode' in e:
        r['s_mode'] = e.get('mode')
    if isinstance(e.get('sources'), list):
        r['sources'] = [x for x in SOURCES if x in srcs or x in (r.get('sources') or [])]
        r['src_v'] = {**(r.get('src_v') or {}), **(e.get('src_v') or {})}
        r['masks'] = {**(r.get('masks') or {}), **(e.get('masks') or {})}
    if 'parts' in (e.get('src_v') or {}):
        for k in PT_COLS:
            v = e.get(k)
            r[k] = (v if isinstance(v, str) else '') if k in parts.TEXT_COLS else (np.nan if v is None or v == '' else v)


class Journal:
    """detector results as append-only JSON lines (sig, mode, backend, s_model, subject features); the lines of
    a sig merge in order (merge_entry: later values win, the sources add up). The viewer applies it over the seed caches on start, so a result survives restarts and is
    never shadowed by a seed row (field/park1/cache.json sorts after field/_viewer/cache.json)."""

    def __init__(self, path):
        self.path, self.lock, self.cur, self.fh = path, threading.Lock(), {}, None
        self.bad, self.unflushed, self.t_flush = 0, 0, time.time()
        if os.path.exists(path):
            with open(path, 'rb') as f:
                for line in f:
                    try:
                        e = json.loads(line)
                    except ValueError:              # a partial last line after a crash
                        self.bad += bool(line.strip())
                        continue
                    if isinstance(e, dict) and isinstance(e.get('sig'), str):
                        self.cur[e['sig']] = merge_entry(self.cur.get(e['sig']), e)

    def add(self, e):
        line = (json.dumps(clean(e), allow_nan=False) + '\n').encode()
        with self.lock:
            if self.fh is None:
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                self.fh = open(self.path, 'a+b')
                self.fh.seek(0, 2)
                if self.fh.tell():                  # start on a fresh line after a partial one
                    self.fh.seek(-1, 2)
                    if self.fh.read(1) != b'\n':
                        self.fh.write(b'\n')
            self.fh.write(line)
            self.cur[e['sig']] = merge_entry(self.cur.get(e['sig']), e)
            self.unflushed += 1
            if self.unflushed >= 50 or time.time() - self.t_flush > 5:
                self._flush()

    def flush(self):
        with self.lock:
            self._flush()

    def _flush(self):
        if self.fh and self.unflushed:
            self.fh.flush()
        self.unflushed, self.t_flush = 0, time.time()


class Ratings:
    """the user's per-frame ratings from the viewer: append-only CSV, last row per path wins.

    Existing rows are never rewritten or reordered. When RATE_COLS has columns the file lacks, only the header
    line is replaced (the missing columns are appended at its end, through a temporary file), and only with the
    first new rating, so starting the viewer leaves the file alone; the older rows keep their bytes and simply
    have fewer fields, which csv.DictReader and pandas read as empty."""

    def __init__(self, path):
        self.path, self.lock, self.cur, self.cols, self.extend = path, threading.Lock(), {}, RATE_COLS, False
        if os.path.exists(path):
            with open(path, newline='') as f:
                rd = csv.DictReader(f)
                rows = list(rd)
                have = list(rd.fieldnames or [])     # read while open: an empty file has no header line to cache
            for r in rows:
                self.cur[r['path']] = r
            missing = [c for c in RATE_COLS if c not in have]
            self.cols = have + missing
            self.extend = bool(have and missing)
        print(f'ratings: {sum(1 for r in self.cur.values() if r["rating"])} frames rated in {path}', file=sys.stderr)

    def _extend_header(self, cols):
        with open(self.path, 'rb') as f:
            data = f.read()
        i = data.find(b'\n')
        first, rest = (data, b'') if i < 0 else (data[:i + 1], data[i + 1:])
        eol = '\r\n' if first.endswith(b'\r\n') else '\n'
        buf = io.StringIO()
        csv.writer(buf, lineterminator=eol).writerow(cols)
        tmp = self.path + '.tmp'
        with open(tmp, 'wb') as f:
            f.write(buf.getvalue().encode())
            f.write(rest)
        os.replace(tmp, self.path)

    @staticmethod
    def public(r):
        """the page's view of a row: the label, and for scale v2 the grade, tags and focus point (rows from before
        combined ratings get them from the label, blurscale.row_rating)"""
        g, tags, fp = blurscale.row_rating(r)
        return dict(rating=r['rating'], grade=g, tags=list(tags), focus=list(fp) if fp else None, t=r['t'],
                    shown=r['shown'], scale=r.get('scale') or 'v1')

    def folder(self, d):
        with self.lock:
            return {os.path.basename(p): self.public(r) for p, r in self.cur.items()
                    if os.path.dirname(p) == d and r['rating']}

    def rated(self):
        """how many frames of the ratings file hold a rating (last row per path, a cleared rating not counted)"""
        with self.lock:
            return sum(1 for r in self.cur.values() if r.get('rating'))

    def tools(self):
        """the Rating tools setting (config.json rating_tools, POST /api/ratetools): the page's grade buttons,
        rating keys, rating filters and markers. A saved choice wins; without one the tools are on when the
        ratings file already holds a rating (someone builds a labelled set here) and off for a new user.
        on: in effect, setting: the saved choice (None when there is none), rated: frames rated in the file"""
        v = load_config().get('rating_tools')
        v = v if isinstance(v, bool) else None
        n = self.rated()
        return dict(on=n > 0 if v is None else v, setting=v, rated=n)

    def add(self, path, grade, tags, focus, shown, fr, extra=None):
        """append one combined rating: grade ('' or a blurscale.GRADE_KEYS key), tags (blurscale.TAGS order),
        focus ((x, y) image pixels or None). No grade and no tag is a clear: every rating column empty"""
        fr = fr or {}
        tags = tuple(tags or ())
        rating = blurscale.rating_label(grade, tags)
        own = ('t', 'path', 'dir', 'file', 'rating', 'shown', 'model') + blurscale.RATING_COLS
        row = dict(t=time.strftime('%Y-%m-%d %H:%M:%S'), path=path, dir=os.path.basename(os.path.dirname(path)),
                   file=os.path.basename(path), rating=rating, shown=int(bool(shown)), model=focus_abs.MODEL_V,
                   grade=grade if rating else '', tags=';'.join(tags) if rating else '',
                   focus_x=int(round(focus[0])) if rating and focus else '',
                   focus_y=int(round(focus[1])) if rating and focus else '',
                   **{k: '' if fr.get(k) is None else fr.get(k) for k in RATE_COLS
                      if k not in own and k not in SCALE_COLS})
        row.update({k: v for k, v in (extra or {}).items() if k in SCALE_COLS})
        row['scale'] = blurscale.SCALE_V
        with self.lock:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            new = not os.path.exists(self.path) or os.path.getsize(self.path) == 0
            if self.extend and not new:
                self._extend_header(self.cols)
            self.extend = False
            with open(self.path, 'a+b') as fb:          # a file whose last line lacks its newline gets one first
                if not new:
                    fb.seek(-1, 2)
                    if fb.read(1) != b'\n':
                        fb.write(b'\r\n')
            with open(self.path, 'a', newline='') as f:
                w = csv.DictWriter(f, fieldnames=self.cols, restval='')
                if new:
                    w.writeheader()
                w.writerow(row)
            self.cur[path] = {k: str(v) for k, v in row.items()}
        return row


def parse_rating(q, fr=None):
    """POST /api/rate body -> (grade, tags, focus) for Ratings.add, or an error string.
    Combined form: {grade: ''|sharp|slight|soft|verysoft, tags: [motion, wrongpart, nosubject], focus: [x, y]|null}
    (focus in image pixels, inside the frame when its size is known). Single form of older pages: {rating: KEY},
    a grade or a tag. No grade and no tag clears the rating (the focus point is dropped with it)."""
    if not any(k in q for k in ('grade', 'tags', 'focus')):
        r = q.get('rating') or ''
        if not isinstance(r, str) or (r and r not in RATINGS):
            return 'unknown rating'
        return (r, (), None) if r in blurscale.GRADE_KEYS else ('', (r,) if r else (), None)
    grade = q.get('grade') or ''
    if not isinstance(grade, str) or (grade and grade not in blurscale.GRADE_KEYS):
        return 'unknown grade'
    tags = blurscale.norm_tags(q.get('tags') or [])
    if tags is None:
        return 'unknown tag'
    fp = q.get('focus')
    if fp is not None:
        if not isinstance(fp, (list, tuple)) or len(fp) != 2 or \
                not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in fp):
            return 'bad focus point'
        fr = fr or {}
        w, h = fnum(fr.get('img_w')), fnum(fr.get('img_h'))
        w, h = (w if math.isfinite(w) and w > 0 else 1e5), (h if math.isfinite(h) and h > 0 else 1e5)
        if not (0 <= fp[0] <= w and 0 <= fp[1] <= h):
            return 'focus point outside the frame'
        fp = (float(fp[0]), float(fp[1]))
    return grade, tags, fp


def rate_snapshot(fr, row, q):
    """the frame dict a rating snapshot records: the page's frame (fr), the other sources' features from the
    cache row, the nine bands (band_<key>, p_<key>) and the page's active mode and source"""
    if fr is None:
        return None
    out = dict(fr)
    for k in RATE_SRC_COLS:
        if k not in out and row is not None:
            v = row.get(k)
            out[k] = v if isinstance(v, str) or v is None else jsonable(v)
    for k, v in (fr.get('bands') or {}).items():
        if k in BAND_KEYS and isinstance(v, list) and len(v) >= 2:
            out['p_' + k], out['band_' + k] = v[0], v[1]
    m, src = q.get('mode'), q.get('source')
    out['mode'] = m if m in ('box', 'sub', 'mix') else ''
    out['source'] = src if src in SOURCES else ''
    return out


class BlurScale:
    """the blur-scale panel of rating scale v2: which reference the swatches use for a frame, the swatches
    themselves (cached per reference, size and blur), the pixel pitch per file and the focus miss of each
    grade. Settings live in config.json: blur_source ('auto' or 'pattern'), blur_pattern (a
    blurscale.PATTERNS key), blur_ref ({folder: [frame path, ...]}, the user's reference per burst: a frame is
    the reference of its own burst only; an older single path per folder counts the same way) and optionally
    blur_limits (overrides blurscale.LIMITS_PX) and blur_noise ('matched', the default, or 'clean': whether the
    swatches carry the noise of the frame on screen; display only)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.refs = LRU(24)             # (ref key, size) -> padded linear crop or pattern
        self.pngs = LRU(400)            # (ref key, size, blur, target sig) -> PNG bytes
        self.models = LRU(64)           # frame sig -> blurscale.frame_noise() model or None
        self.whites = LRU(16)           # (frame sig, size) -> white noise of the frame's grain
        self.pitches = {}               # path -> (pitch um, source)

    def settings(self):
        c = load_config()
        pat = c.get('blur_pattern') if c.get('blur_pattern') in blurscale.PATTERN_NAMES else 'star'
        ov = c.get('blur_ref') if isinstance(c.get('blur_ref'), dict) else {}
        return dict(limits=blurscale.limits(c), source='pattern' if c.get('blur_source') == 'pattern' else 'auto',
                    pattern=pat, override=ov, noise='clean' if c.get('blur_noise') == 'clean' else 'matched')

    def save(self, **kw):
        update_config(**kw)

    @staticmethod
    def pins(ov, d):
        """the reference frames you chose in folder d (a list; config.json may hold one path per folder)"""
        v = ov.get(d)
        return [v] if isinstance(v, str) else [x for x in v if isinstance(x, str)] if isinstance(v, list) else []

    def pin_for(self, ov, d, fmap, name):
        """your reference for the burst of frame `name`, or None"""
        b = (fmap.get(name) or {}).get('burst')
        for p in self.pins(ov, d):
            f = fmap.get(os.path.basename(p))
            if os.path.dirname(p) == d and f and b is not None and f.get('burst') == b:
                return p
        return None

    def pitch(self, path, fr):
        if path in self.pitches:
            return self.pitches[path]
        w = fr.get('img_w') or 0
        head = None
        try:
            if path.lower().endswith('.cr3'):
                head = read_head(path)
            else:
                ex = Image.open(path).getexif().get_ifd(0x8769)
                if ex.get(0xa20e):
                    mm = {2: 25.4, 3: 10.0, 4: 1.0}.get(ex.get(0xa210, 2))
                    exw = ex.get(0xa002) or w
                    if mm and w:
                        v = (1000 * mm / float(ex[0xa20e]) * exw / w, 'EXIF focal-plane resolution')
                        self.pitches[path] = v
                        return v
        except Exception:
            head = None
        v = blurscale.pitch_from_head(head, w or 8192, fr.get('Model'))
        self.pitches[path] = v
        return v

    def choose(self, d, st, name, blind, cfg):
        """-> the reference for frame `name` of folder d: dict(kind='crop', path, file, why) or dict(kind='pattern',
        pattern, why). Order: patterns chosen in the settings; the user's choice for the frame's burst; else a
        frame rated Sharp or in band sharp, from the frame's own burst when it has one (so the reference follows
        the burst), preferring a Sharp rating, a similar focal length (within about 20 %), then the highest
        p_sharp. In blind mode (scores hidden) the frame being rated is never its own reference."""
        pat = dict(kind='pattern', pattern=cfg['pattern'])
        if cfg['source'] == 'pattern':
            return dict(pat, why='pattern chosen in the settings')
        fmap = st.get('fmap') or {}
        usable = lambda f: f and f.get('af_mode') == 'single' and f.get('af_boxes') and not f.get('error')
        ov = self.pin_for(cfg['override'], d, fmap, name)
        if ov and usable(fmap.get(os.path.basename(ov))) and not (blind and os.path.basename(ov) == name):
            return dict(kind='crop', path=ov, file=os.path.basename(ov), why='your choice for this burst')
        cur = fmap.get(name) or {}
        with RATES.lock:
            # rated Sharp with no situation tag (a Sharp wrong-part rating describes a part outside the AF box);
            # v1 rows have no tags, their 'sharp' counts as before
            rated = {os.path.basename(p) for p, r in RATES.cur.items() if os.path.dirname(p) == d and r.get('rating') == 'sharp'
                     and ((r.get('scale') or 'v1') == 'v1' or blurscale.focus_pass(r))}
        fl0 = fnum(cur.get('fl'))
        best, bkey = None, None
        for f in st.get('frames') or []:
            fn = f.get('file')
            rs = fn in rated
            if not usable(f) or not (rs or f.get('band') == 'sharp') or (blind and fn == name):
                continue
            fl = fnum(f.get('fl'))
            sim = bool(math.isfinite(fl0) and math.isfinite(fl) and fl > 0 and abs(math.log(fl / fl0)) < 0.2)
            p = fnum(f.get('fa_p'))
            key = (f.get('burst') == cur.get('burst'), rs, sim, p if math.isfinite(p) else 0)
            if bkey is None or key > bkey:
                best, bkey = f, key
        if best is None:
            return dict(pat, why='no frame in this folder is rated Sharp or in band sharp yet')
        why = ('rated Sharp by you' if bkey[1] else 'in band sharp' if blind else f"sharpest in band sharp (p {bkey[3]:.2f})") + \
              (', this burst' if bkey[0] else ', another burst (none in this one)') + (', similar focal length' if bkey[2] else '')
        return dict(kind='crop', path=os.path.join(d, best['file']), file=best['file'], why=why)

    def ref_key(self, ref):
        return 'pattern:' + ref['pattern'] if ref['kind'] == 'pattern' else ref['path']

    def info(self, path, blind, size):
        """the panel's JSON for frame path"""
        d, name = os.path.dirname(path), os.path.basename(path)
        st = STORE.loaded(d)
        fr = (st.get('fmap') or {}).get(name) or {}
        cfg = self.settings()
        lim = cfg['limits']
        pitch, psrc = self.pitch(path, fr)
        op = blurscale.optics(fr, lim, pitch)
        ref = self.choose(d, st, name, blind, cfg)
        key = self.ref_key(ref)
        nz = cfg['noise'] == 'matched'
        tag = hashlib.sha1(f"{key}:{sig(ref['path']) if ref['kind'] == 'crop' else ''}:{sig(path) if nz else ''}".encode()).hexdigest()[:12]
        tq = f"&n={quote(path)}" if nz else ''
        reps = blurscale.rep_sizes(lim)
        num = lambda v: None if v is None or (isinstance(v, float) and math.isnan(v)) else ('inf' if v == math.inf else round(float(v), 3))
        grades = [dict(key=k, name=n, lo=lo, hi=None if hi == math.inf else hi, rep=round(r, 3),
                       swatch=f"/api/scale/swatch?ref={quote(key)}&s={size}&d={r:.3f}{tq}&k={tag}")
                  for (k, n), (lo, hi), r in zip(blurscale.GRADES, blurscale.grade_ranges(lim), reps)]
        if ref['kind'] == 'pattern':
            ref['name'] = blurscale.PATTERN_NAMES[ref['pattern']]
        elif blind and not ref['why'].startswith(('your', 'rated')):
            ref = dict(ref, file=None, path=None)   # rating blind: do not name a frame by its band
        return dict(scale=blurscale.SCALE_V, limits=list(lim), grades=grades, size=size,
                    categories=[dict(key=k, name=n) for k, n in blurscale.CATEGORIES],
                    pitch_um=round(pitch, 4), pitch_src=psrc,
                    optics=dict(fl=num(op['fl']), fnum=num(op['fnum']), fd_m=num(op['fd_mm'] / 1000), fd_src=op['fd_src'],
                                airy_px=num(op['airy_px']), diffraction=op['diffraction'], sharp_eff=num(op['eff_px'][0]),
                                miss=[[num(a), num(b)] for a, b in op['miss']] if op['miss'] else None, reason=op['reason']),
                    ref=ref, source=cfg['source'], pattern=cfg['pattern'], noise=cfg['noise'],
                    patterns=[list(p) for p in blurscale.PATTERNS],
                    override=(lambda o: o and os.path.basename(o))(self.pin_for(cfg['override'], d, st.get('fmap') or {}, name)))

    def record(self, path, fr, blind):
        """ratings CSV columns (SCALE_COLS) of what the panel shows for frame path"""
        d, name = os.path.dirname(path), os.path.basename(path)
        st = STORE.folders.get(d) or {}
        fr = fr or {}
        cfg = self.settings()
        pitch, psrc = self.pitch(path, fr)
        op = blurscale.optics(fr, cfg['limits'], pitch)
        ref = self.choose(d, st, name, blind, cfg)
        rs = 'pattern:' + ref['pattern'] if ref['kind'] == 'pattern' else 'crop:' + ref['file']
        return blurscale.snapshot(cfg['limits'], pitch, psrc, op, rs)

    def noise_model(self, path):
        """blurscale.frame_noise() of frame path around its AF box (None when it cannot be measured)"""
        def make():
            d, name = os.path.dirname(path), os.path.basename(path)
            fr = (STORE.loaded(d).get('fmap') or {}).get(name) or {}
            dec = (lambda j, r: tjdec.decode(j, r, 1, gray=False)) if tjdec.available else None
            sn = fnum(fr.get('fa_sn'))
            try:
                return blurscale.frame_noise(full_bytes(path), parse_box(fr.get('af_boxes')), fr.get('Orientation'), dec,
                                             sn if math.isfinite(sn) and sn > 0 else None)
            except Exception as e:
                print(f'[scale] noise model of {name} failed: {e}', flush=True)
                return None
        return self.models.get(sig(path), make)

    def swatch(self, key, size, dia, target=None):
        """one swatch PNG of reference key; target: the frame on screen, whose noise the swatch gets (None: clean)"""
        def make_ref():
            if key.startswith('pattern:'):
                return blurscale.pattern(key[8:], size)
            d, name = os.path.dirname(key), os.path.basename(key)
            fr = (STORE.loaded(d).get('fmap') or {}).get(name) or {}
            if fr.get('error'):
                raise LookupError(f'{name} was not analysed: it cannot be the blur reference')
            boxes = parse_box(fr.get('af_boxes'))
            if not boxes:
                raise LookupError(f'{name} has no AF box')
            dec = (lambda j, r: tjdec.decode(j, r, 1, gray=False)) if tjdec.available else None
            return blurscale.crop_reference(full_bytes(key), boxes, size, fr.get('Orientation'), dec)
        tag = key if key.startswith('pattern:') else sig(key)
        lin = self.refs.get((tag, size), make_ref)
        ts = sig(target) if target else ''

        def make_png():
            mt = self.noise_model(target) if target else None
            if mt is None:
                return blurscale.swatch_png(lin, dia, size)
            white = self.whites.get((ts, size), lambda: blurscale.white_noise(
                size, int(hashlib.sha1(ts.encode()).hexdigest()[:8], 16)))
            mr = None if key.startswith('pattern:') else self.noise_model(key)
            return blurscale.swatch_png(lin, dia, size, dict(white=white, target=mt, ref=mr))
        return self.pngs.get((tag, size, round(dia, 3), ts), make_png)


def parse_box(s):
    """first box of an af_boxes string 'x0,y0,x1,y1;...' as floats, or None"""
    try:
        v = [float(x) for x in str(s).split(';')[0].split(',')]
        return v if len(v) == 4 else None
    except ValueError:
        return None


def load_config():
    try:
        with open(CONFIG_PATH) as f:
            c = json.load(f)
        return c if isinstance(c, dict) else {}
    except (OSError, ValueError):
        return {}


def save_config(c):
    os.makedirs(CACHE_DIR, exist_ok=True)
    tmp = CONFIG_PATH + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(c, f, indent=1)
    os.replace(tmp, CONFIG_PATH)


CONFIG_LOCK = threading.Lock()


def update_config(**kw):
    """read config.json, set the given keys, write it back (one writer at a time)"""
    with CONFIG_LOCK:
        c = load_config()
        c.update(kw)
        save_config(c)


RECENT_ROOTS = 4                    # folders picked with "Open folder…" that are reopened at the next start
PICK_LOCK = threading.Lock()        # one folder dialog at a time
PICK_TITLE = 'Open folder (r52 viewer)'


def _pick_run(cmd, env=None):
    """-> (exit code, stdout as a path string) of one dialog program; None when it cannot run"""
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                           timeout=1800, env=env)
    except (OSError, subprocess.SubprocessError):
        return None
    out = p.stdout.decode('utf-8', 'replace') if os.name == 'nt' else os.fsdecode(p.stdout)
    return p.returncode, out.strip('\r\n')


def pick_folder(start):
    """show the desktop's folder dialog on this computer, starting in start;
    -> the chosen folder, '' when the dialog was cancelled, None when no dialog program works"""
    start = start if start and os.path.isdir(start) else os.path.expanduser('~')
    tries = []
    if sys.platform == 'darwin':
        tries.append(['osascript', '-e', 'on run argv', '-e',
                      f'POSIX path of (choose folder with prompt "{PICK_TITLE}" default location (POSIX file (item 1 of argv)))',
                      '-e', 'end run', start])
    elif os.name == 'nt':
        ps = ('[Console]::OutputEncoding = [Text.Encoding]::UTF8; Add-Type -AssemblyName System.Windows.Forms; '
              '$o = New-Object System.Windows.Forms.Form -Property @{TopMost = $true}; '
              '$d = New-Object System.Windows.Forms.FolderBrowserDialog; '
              f"$d.Description = '{PICK_TITLE}'; $d.SelectedPath = $env:R52_PICK_START; "
              "if ($d.ShowDialog($o) -eq 'OK') { $d.SelectedPath } else { exit 1 }")
        tries.append((['powershell', '-NoProfile', '-STA', '-Command', ps], dict(os.environ, R52_PICK_START=start)))
    elif os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'):
        tries.append(['zenity', '--file-selection', '--directory', f'--title={PICK_TITLE}',
                      '--filename=' + os.path.join(start, '')])
        tries.append(['kdialog', '--getexistingdirectory', start, '--title', PICK_TITLE])
    else:
        return None                             # no desktop session: Tk cannot open a window either
    # the fallback on every platform: Tk's folder dialog (Python's tkinter) in a child process
    tries.append([sys.executable, '-c',
                  'import sys, tkinter, tkinter.filedialog as fd\n'
                  'r = tkinter.Tk(); r.withdraw(); r.attributes("-topmost", True)\n'
                  'print(fd.askdirectory(initialdir=sys.argv[1], title=sys.argv[2], mustexist=True) or "")\n'
                  'sys.exit(3)', start, PICK_TITLE])
    for t in tries:
        cmd, env = t if isinstance(t, tuple) else (t, None)
        if not shutil.which(cmd[0]) and not os.path.isabs(cmd[0]):
            continue
        r = _pick_run(cmd, env)
        if r is None:
            continue
        code, out = r
        if cmd[0] == sys.executable:            # the Tk child exits 3 after printing; anything else failed
            if code == 3:
                return out
            continue
        if code == 0 and out:
            return out
        if code == 1:                           # zenity, kdialog, osascript and the PowerShell dialog: cancelled
            return ''
    return None


WIN_RESERVED = {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}


def safe_name(name):
    """-> the name if it is one folder-name component that is safe on Linux and Windows, else None"""
    if not isinstance(name, str):
        return None
    name = name.strip()
    if not name or len(name) > 100 or name in ('.', '..') or name.startswith('.') or name.endswith(('.', ' ')):
        return None
    if re.search(r'[\x00-\x1f<>:"/\\|?*]', name) or name.split('.')[0].upper() in WIN_RESERVED:
        return None
    return name


class CullError(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


def inside(p, root):
    """p lies inside root or is root (both already resolved)"""
    p, root = os.path.normcase(str(p)), os.path.normcase(str(root))
    return p == root or p.startswith(root.rstrip(os.sep) + os.sep)


class Cull:
    """FastStone-style culling: copies (never moves) loaded frames into folders the user picks.

    The C dialog lists the folders copied into most recently (config.json `cull_recent`, newest first). A new
    folder can be anywhere outside the browsed roots, but only its last component is ever created, inside a
    parent folder that already exists, so an unmounted drive cannot silently turn into a folder on the system
    disk. Files are never overwritten and the source files are only read. Every copy attempt is appended to
    culls.csv (time, path, dest, status)."""

    def __init__(self, csv_path, src_roots, recent=None, legacy_root=None):
        self.csv_path, self.lock = csv_path, threading.Lock()
        self.src_roots = [os.path.realpath(r) for r in src_roots]
        self.by_path = {}                   # source path -> {dest folder: time} (copied or already there)
        self.used = {}                      # dest folder -> time of the last copy into it
        if os.path.exists(csv_path):
            with open(csv_path, newline='') as f:
                for r in csv.DictReader(f):
                    if r.get('status') in ('copied', 'already'):
                        self.by_path.setdefault(r['path'], {})[r['dest']] = r['time']
                        self.used[r['dest']] = r['time']
        # the list: the saved one as it is (a folder removed from it stays removed), or, before a list was
        # ever saved, the folders from culls.csv by last use, then the subfolders of the old single cull root
        seen, out = set(), []
        for p in recent if recent is not None else sorted(self.used, key=self.used.get, reverse=True):
            if isinstance(p, str) and os.path.isabs(p) and p not in seen:
                seen.add(p), out.append(p)
        if recent is None and isinstance(legacy_root, str) and os.path.isdir(legacy_root):
            subs = [e for e in os.scandir(legacy_root) if not e.name.startswith('.') and e.is_dir()]
            for e in sorted(subs, key=lambda e: e.stat().st_mtime, reverse=True):
                rp = os.path.realpath(e.path)
                if rp not in seen:
                    seen.add(rp), out.append(rp)
        self.recent = out[:CULL_RECENT]

    def blocked(self, rp):
        """-> why folder rp (resolved) cannot take copies, or ''"""
        if any(inside(rp, r) for r in self.src_roots):
            return 'inside a folder the viewer browses (raws are read-only)'
        return ''

    def last(self):
        """the folder of the latest copy that is still in the list, or None (every copy moves its folder first)"""
        return next((p for p in self.recent if p in self.used), None)

    def folders(self):
        out = []
        for p in self.recent:
            f = dict(path=p, name=os.path.basename(p.rstrip('/\\')) or p, parent=os.path.dirname(p.rstrip('/\\')),
                     exists=os.path.isdir(p), n=0, free=None, used=self.used.get(p, ''), blocked='')
            if f['exists']:
                try:
                    f['n'] = sum(1 for x in os.scandir(p) if x.is_file())
                    f['free'] = shutil.disk_usage(p).free
                except OSError:
                    pass
                f['blocked'] = self.blocked(os.path.realpath(p))
            out.append(f)
        return dict(folders=out, last=self.last())

    def dest_dir(self, dest, new=False, near=None):
        """-> resolved Path of the folder to copy into, else CullError. Without new, dest must be a folder of
        the list. With new, dest is an absolute path (anywhere) or one plain name, which goes next to folder
        near of the list; the folder is created when missing, one level only, inside an existing parent."""
        if not isinstance(dest, str) or not dest.strip() or '\0' in dest:
            raise CullError(400, 'no folder given')
        if not new:
            if dest not in self.recent:
                raise CullError(404, 'that folder is not in the copy list')
            p = dest
        else:
            s = os.path.expanduser(dest.strip())
            if os.path.isabs(s):
                p = os.path.normpath(s)
            elif safe_name(s) == s and near in self.recent:
                p = os.path.join(os.path.dirname(near.rstrip('/\\')), s)
            elif safe_name(s) == s:
                raise CullError(400, 'type a full path: there is no folder in the list to put a new one next to')
            else:
                raise CullError(400, 'type a full path, or one plain folder name (no / \\ : * ? " < > |, '
                                     'no leading dot) to put it next to the selected folder')
        if not os.path.isdir(p):
            if not new:
                raise CullError(404, f'folder not found: {p} (drive not mounted?)')
            parent, name = os.path.split(p)
            if safe_name(name) != name:
                raise CullError(400, f'bad folder name {name!r} (no / \\ : * ? " < > |, no leading dot)')
            if not os.path.isdir(parent):
                raise CullError(404, f'parent folder not found: {parent} (drive not mounted?); only the last '
                                     'folder of the path is created')
            why = self.blocked(os.path.realpath(parent))
            if why:
                raise CullError(403, f'{p}: {why}')
            os.mkdir(os.path.join(os.path.realpath(parent), name))
        rp = Path(os.path.realpath(p))
        why = self.blocked(str(rp))
        if why:
            raise CullError(403, f'{p}: {why}')
        return rp

    def remember(self, p):
        """put folder p first in the list and save the list (lock held)"""
        self.recent = [p] + [x for x in self.recent if x != p][:CULL_RECENT - 1]
        update_config(cull_recent=self.recent)

    def forget(self, dest):
        with self.lock:
            if dest not in self.recent:
                raise CullError(404, 'that folder is not in the copy list')
            self.recent = [x for x in self.recent if x != dest]
            update_config(cull_recent=self.recent)
        return self.folders()

    def copy(self, src, dest, new=False, near=None, last=False):
        with self.lock:
            if last:
                dest = self.last()
                if not dest:
                    raise CullError(412, 'no folder has been copied into yet')
            dd = self.dest_dir(dest, new, near)
            s = os.stat(src)
            target = dd / os.path.basename(src)
            status = None
            if os.path.lexists(target):
                try:
                    t = os.stat(target)
                except OSError:
                    t = None
                if t and t.st_size == s.st_size and abs(t.st_mtime - s.st_mtime) <= 2:
                    status = 'already'
                else:
                    self.log(src, dd, 'error: a different file of that name exists')
                    raise CullError(409, f'a different file named {target.name} is already in {dd.name}')
            if status is None:
                free = shutil.disk_usage(dd).free
                if free < s.st_size + CULL_MARGIN:
                    self.log(src, dd, 'error: not enough free space')
                    raise CullError(507, f'not enough free space in {dd} ({free / 2**30:.1f} GB free)')
                # shutil.copy2 semantics (data, then mtime and mode), but the target is opened with O_EXCL so a
                # file that appears in the meantime is never overwritten; a partial copy of our own is removed
                try:
                    with open(src, 'rb') as fi, open(target, 'xb') as fo:
                        shutil.copyfileobj(fi, fo, 4 * 1024 * 1024)
                    shutil.copystat(src, target)
                except FileExistsError:
                    raise CullError(409, f'{target.name} appeared in {dd.name} during the copy')
                except BaseException:
                    try:
                        os.unlink(target)
                    except OSError:
                        pass
                    raise
                status = 'copied'
            self.log(src, dd, status)
            self.by_path.setdefault(src, {})[str(dd)] = time.strftime('%Y-%m-%d %H:%M:%S')
            self.used[str(dd)] = self.by_path[src][str(dd)]
            self.remember(str(dd))
            return dict(status=status, file=os.path.basename(src), dest=dd.name, dest_path=str(dd), size=s.st_size)

    def log(self, src, dd, status):
        os.makedirs(os.path.dirname(self.csv_path), exist_ok=True)
        new = not os.path.exists(self.csv_path)
        with open(self.csv_path, 'a', newline='') as f:
            w = csv.writer(f)
            if new:
                w.writerow(CULL_COLS)
            w.writerow([time.strftime('%Y-%m-%d %H:%M:%S'), src, str(dd), status])

    def culls(self, d=None):
        """-> {file name: [dest folder names]} for folder d (or {path: [...]} for all)"""
        with self.lock:
            out = {}
            for p, dests in self.by_path.items():
                if d is None or os.path.dirname(p) == d:
                    out[os.path.basename(p) if d else p] = sorted(os.path.basename(x) for x in dests)
            return out


read_head = cr3.read_head        # CR3 header bytes up to mdat, without the full JPEG


# the EXIF readout fields of a frame (viewer/index.html, key E) that older cache rows (before f7 + expcomp) lack:
# GET /api/exif?p=FILE reads them from the CR3 header (field/fastmeta, under a millisecond) or through exiftool
# for a JPEG; the page asks once per frame and only when the frame's row does not carry them
EXIF_KEYS = {'expcomp': 'ExposureCompensation', 'CanonExposureMode': 'CanonExposureMode', 'MeteringMode': 'MeteringMode',
             'WhiteBalance': 'WhiteBalance', 'Quality': 'Quality', 'time': 'SubSecDateTimeOriginal',
             'fl': 'FocalLength', 'fnum': 'FNumber', 'exp_s': 'ExposureTime', 'iso': 'ISO', 'LensModel': 'LensModel',
             'Model': 'Model', 'ShutterMode': 'ShutterMode', 'ContinuousDrive': 'ContinuousDrive',
             'ImageStabilization': 'ImageStabilization', 'PictureStyle': 'PictureStyle',
             'HighISONoiseReduction': 'HighISONoiseReduction'}


def exif_fields(path):
    """the EXIF_KEYS of one frame as the frame rows name them (missing tags left out)"""
    from field import fastmeta, meta
    if path.lower().endswith(('.jpg', '.jpeg')):
        if frame._ET is None:
            frame._ET = meta.ExifTool()             # OSError without exiftool: the handler answers 500
        e = frame._ET.meta_file(path)
    else:
        e, _ = fastmeta.get(None, os.path.basename(path), cr3.read_head(path))
    return {k: e[t] for k, t in EXIF_KEYS.items() if e.get(t) is not None}


def preview_bytes(path):
    """-> ~1620x1080 JPEG (CR3 PRVW box, or a reduced in-camera JPEG). A CR3 without a JPEG preview (HDR PQ:
    HEVC images) gets its HEVC preview decoded by ffmpeg when available, else a placeholder that says why"""
    if path.lower().endswith('.cr3'):
        head = read_head(path)
        p = frame._prvw(head)
        if p is not None:
            return p
        try:
            _, jpg = cr3.read_cr3(path)
        except ValueError:
            return cr3compat.image_or_placeholder(path, head)[0]
        return shrink(jpg, 1620)
    return shrink(open(path, 'rb').read(), 1620)


def shrink(jpg, w):
    im = Image.open(io.BytesIO(jpg))
    im.draft('RGB', (w, w))
    im = im.convert('RGB')
    im.thumbnail((w, w), Image.BILINEAR)
    out = io.BytesIO()
    im.save(out, 'JPEG', quality=85)
    return out.getvalue()


def thumb_bytes(path):
    prv = preview_bytes(path)
    try:
        rgb = tjdec.decode(prv, scale=4, gray=False)
        im = Image.fromarray(rgb)
    except Exception:
        im = Image.open(io.BytesIO(prv)).convert('RGB')
        im.thumbnail((405, 405))
    out = io.BytesIO()
    im.save(out, 'JPEG', quality=80)
    return out.getvalue()


def full_bytes(path):
    if path.lower().endswith('.cr3'):
        try:
            return cr3.read_cr3(path)[1]
        except ValueError:                  # no full-size JPEG (HDR PQ): the preview, as /api/prvw serves it
            return preview_bytes(path)
    return open(path, 'rb').read()


class LRU:
    def __init__(self, n):
        self.n, self.d, self.lock = n, OrderedDict(), threading.Lock()

    def get(self, k, make):
        with self.lock:
            if k in self.d:
                self.d.move_to_end(k)
                return self.d[k]
        v = make()
        with self.lock:
            self.d[k] = v
            while len(self.d) > self.n:
                self.d.popitem(last=False)
        return v


class Store:
    """cache of frame.analyse rows + per-folder burst analysis.

    A folder is analysed in two passes. Pass A (box only, about 40 ms per frame on 14 workers) streams: the
    frames analysed so far are re-scored every SCORE_EVERY s and reach the page as deltas (rev). Pass B runs the
    subject detector in the background (det_jobs workers, one shared ncnn GPU session when available), starting
    at the frame the page shows (POST /api/cursor) and moving forward; each result goes to the journal and
    upgrades that frame's band in place."""

    def __init__(self, roots, jobs, det_jobs=0, det_mode='exact', box=None, det_off='', nn_on=True, det_arg=None,
                 forced=''):
        # lexical (abspath) roots: the cache keys use abspath, and symlinks placed inside a root are followed
        self.roots = list(dict.fromkeys(os.path.abspath(r) for r in roots))
        self.jobs = jobs
        self.lock = threading.RLock()
        self.cache = {}
        self.own = {}                       # rows computed by the viewer (saved to CACHE_PATH)
        self.folders = {}                   # dir -> state dict
        self.pool = None
        self.save_lock = threading.Lock()
        self.det_jobs, self.det_mode, self.det_backend = det_jobs, det_mode, ''
        self.det_off = det_off                  # why the detector pass is off ('' when it runs): 'disabled' (--detector
                                                # off: box-only bands, stored subject features ignored), 'nojobs'
                                                # (--det-jobs 0: stored results still used), 'unavailable', 'nn'
                                                # (the Neural networks setting is off: as 'disabled', but switchable),
                                                # 'starting' (switched on, the detector is being opened)
        # the Neural networks setting (config.json neural_networks, POST /api/nn); forced: why the detector is
        # off whatever the setting says (--detector off, R52_DETECTOR=off, R52_SUBJECT=0), '' when it is not
        self.nn_on, self.det_arg, self.nn_forced = bool(nn_on), det_arg, forced if det_off == 'disabled' else ''
        self.det_gen = 0                        # bumped by every switch: detector results of an older one are dropped
        self.det_start_lock = threading.Lock()  # one detector start or stop at a time (_det_start, _det_stop)
        self.det_late = False                   # the detector was opened after the first worker pool (spawn its pool)
        self.eng_forced = {}                    # settings an environment variable forces: id -> 'NAME=value' (main)
        self.box = box or boxbackend.resolve('numpy')     # the box backend (boxbackend.resolve's dict)
        self.refreshing = set()                 # sigs being re-analysed with the active box backend
        self.det_pool, self.det_event, self.det_target, self.opened = None, threading.Event(), None, []
        self.closing = False                # set at exit: the detector loop stops submitting
        # subject sources: Camera runs on the CPU (box worker pool) whenever libsharp has the Subject-mode calls;
        # YOLO and Hybrid run in the detector pool; src_why: why a source cannot run in this viewer
        self.cam_ok = subject_cpu.available()
        self._sources_setup()
        # subject parts: in the detector pool with YOLO (or after it, from the stored YOLO result). Experimental,
        # so off until switched on in the settings page (config.json parts_experimental, POST /api/parts)
        self.parts_on = bool(load_config().get('parts_experimental', False))
        # occluder tile rejection in the Subject mode: experimental, so off until switched on in the settings page
        # (config.json occluder_reject, POST /api/occluder)
        set_occ_reject(bool(load_config().get('occluder_reject', False)))
        # Defocus Cue in the Camera finder: off unless R52_DEFOCUS_CUE=1 (subject_cpu.DEFOCUS_CUE); the settings
        # page switch (config.json defocus_cue, POST /api/defocus_cue) wins once set
        set_defocus_cue(bool(load_config().get('defocus_cue', subject_cpu.DEFOCUS_CUE)))
        self.cam_pool_jobs = 2 * jobs
        t0 = time.time()
        cache, own, nseeds = self._seed_rows(self.roots)
        self.cache.update(cache)
        self.own.update(own)
        print(f'cache: {len(self.cache)} rows under the roots from {nseeds} files '
              f'({time.time() - t0:.1f} s)', file=sys.stderr)
        self.journal = Journal(JOURNAL_PATH)
        n = self._apply_journal(self.cache)
        print(f'detector journal: {len(self.journal.cur)} results, {n} under the roots'
              f"{f', {self.journal.bad} unreadable lines skipped' if self.journal.bad else ''} ({JOURNAL_PATH})",
              file=sys.stderr)
        threading.Thread(target=self._score_loop, daemon=True).start()
        threading.Thread(target=self._det_loop, daemon=True).start()     # idle until there is work

    def _sources_setup(self):
        """src_why (why a subject source cannot run in this viewer) and the parts stage's can / why, from the
        library and the detector state (det_off, det_jobs)"""
        det_why = {'disabled': 'detector turned off (' + (self.nn_forced or '--detector off') + ')',
                   'nojobs': 'detector pass off (--det-jobs 0)',
                   'unavailable': 'no detector in this Python (start the viewer with the detector venv)',
                   'nn': 'neural networks are off (Settings)',
                   'starting': 'the detector is starting'}.get(self.det_off, '')
        why = {}
        if not self.cam_ok:
            why['camera'] = 'libsharp without the Subject-mode calls: ' + (subject_cpu.library_status() or 'not found')
        if self.det_off or not self.det_jobs:
            why['yolo'] = det_why or 'detector pass off'
        if 'yolo' in why or 'camera' in why:
            why['hybrid'] = why.get('yolo') or why['camera']
        self.src_why = why
        self.parts_can = 'yolo' not in why and parts.can_run()
        self.parts_why = ('' if self.parts_can else 'needs the YOLO detector: ' + why['yolo']
                          if 'yolo' in why else parts.why_not())

    @property
    def nn_hide(self):
        """the neural-network outputs are hidden (hide_nn): the detector is turned off or the setting is off"""
        return self.det_off == 'disabled' or not self.nn_on

    def view_row(self, r):
        """cache row r as the page, the library view and the rating snapshots may see it: a copy with the
        neural-network outputs blanked while they are hidden, else r itself"""
        if r is None or not self.nn_hide:
            return r
        return hide_nn(dict(r))

    def nn_loaded(self):
        """this viewer holds a neural-network model or a process that may hold one: the detector worker pool,
        a shared GPU session (field/det_backend), or the probe session of this process (field/subject)"""
        sub, dbk = sys.modules.get('field.subject'), sys.modules.get('field.det_backend')
        return bool(self.det_pool is not None or (dbk is not None and dbk._SERVED)
                    or (sub is not None and (sub._sess is not None or sub._sess1 is not None)))

    def dfx_state(self):
        """the Defocus Cue for the page: on (the setting), live (in use: the library has it), why (when not)"""
        from field import defocus
        live = subject_cpu.cue_live()
        return dict(on=subject_cpu.DEFOCUS_CUE, live=live, why='' if live or not subject_cpu.DEFOCUS_CUE
                    else defocus.library_status() or 'unknown')

    def nn_state(self):
        """the Neural networks setting for /api/folder and /api/status: on (in effect), setting (the saved
        switch), forced (why the detector is off whatever the setting, '' when switchable), state (det_off),
        loaded (nn_loaded)"""
        return dict(on=not self.nn_hide, setting=self.nn_on, forced=self.nn_forced, state=self.det_off,
                    loaded=self.nn_loaded())

    def set_nn(self, on):
        """switch the Neural networks setting (kept in config.json). Off: the detector pass stops at once (its
        pool is shut down and its workers ended, the shared GPU session and the probe session freed), the YOLO /
        Hybrid / parts results are hidden and every analysed folder is re-scored without them; the Camera source
        keeps running. On: the detector is opened again in the background (as at the start) and its pass resumes
        where results are missing. --detector off / R52_DETECTOR=off / R52_SUBJECT=0 win: the switch is then only
        saved. -> error text or ''"""
        on = bool(on)
        with self.lock:
            self.nn_on = on
            update_config(neural_networks=on)
            if self.det_off == 'disabled':
                return ''
            self.det_gen += 1
            gen = self.det_gen
            if not on:
                if self.det_off != 'nn':
                    self.det_off = 'nn'
                    threading.Thread(target=self._det_stop, args=(gen,), daemon=True).start()
            elif self.det_off == 'nn':
                self.det_off = 'starting'
                threading.Thread(target=self._det_start, args=(gen,), daemon=True).start()
            self._sources_changed()
        return ''

    # ---- model and backend selections (Settings dropdowns, field/engines.py) ----
    def eng_ctx(self):
        """what engines.catalog needs from this viewer"""
        from field import track
        nn = self.nn_on and not self.nn_forced
        ok = track.trackers(nn)
        why = {}
        if 'nano' not in ok:
            from field import nanotrack
            why['nano'] = 'the neural networks are off' if not nn else f'NanoTrack: {nanotrack.status()}'
        if 'combined' not in ok:
            why['combined'] = 'the neural networks are off' if not nn else 'the sharpness library is not available'
        if 'classic' not in ok:
            why['classic'] = 'the sharpness library is not available'
        inert = {}
        off = {'nn': 'the neural networks are off', 'disabled': 'the detector is turned off',
               'nojobs': 'the detector pass is off (--det-jobs 0)'}.get(self.det_off)
        if off:
            for k in engines.DET_RESTART:
                inert[k] = off
        return dict(forced=self.eng_forced, values=dict(det_mode=self.det_mode, box_backend=self.box['requested']),
                    inert=inert, box=self.box, trackers=ok, tracker_why=why, nn_on=nn,
                    xcrawl=True)                      # the page hides the parked Crawl Tracker itself

    def engines_state(self):
        return dict(engines=engines.catalog(load_config(), self.eng_ctx()), det=dict(mode=self.det_mode,
                    backend=self.det_backend, state=self.det_off), box=dict(name=self.box['name'],
                    requested=self.box['requested'], reason=self.box['reason']))

    def set_engine(self, sid, value):
        """apply a model or backend selection and keep it in config.json -> (error text or '', HTTP status).
        Detector mode / backend / model / provider / threads: the detector restarts (like the Neural networks
        switch); model files change the source and parts versions, so the results of the old model are out of
        date and found again, never mixed; mode: the rows of the other mode are re-run by the mode rules
        (det_complete). Pose models: the same for the parts. Box backend: _set_box. NanoTrack: display only."""
        if sid not in engines.SPEC or engines.SPEC[sid][engines.WHERE] != 'server':
            return 'unknown selection', 400
        if self.eng_forced.get(sid) or engines.env_forced(sid):
            return f'{sid} is forced by {self.eng_forced.get(sid) or engines.env_forced(sid)}, which wins over the setting', 409
        if not isinstance(value, str):
            return 'value must be a string', 400
        err = engines.check(sid, value, self.eng_ctx())
        if err:
            return err, 409
        if sid == 'box_backend':
            err = self._set_box(value)
            return (err, 409) if err else ('', 200)
        with self.lock:
            update_config(**{engines.SPEC[sid][engines.CFG]: value})
            if sid == 'nano_variant':
                engines.nano_apply(load_config())
                return '', 200
            engines.apply_env(load_config())
            if sid == 'det_mode':
                self.det_mode = value
            if sid in engines.PARTS_IDS:
                parts._sess.clear()
                parts._state.clear()
            refresh_src_v()
            print(f'settings: {sid} = {value}', file=sys.stderr)
            if sid in engines.DET_RESTART + engines.PARTS_IDS and self.det_off in ('', 'starting', 'unavailable'):
                self.det_gen += 1
                self.det_off = 'starting'
                threading.Thread(target=self._det_start, args=(self.det_gen,), daemon=True).start()
            self._sources_changed()
        return '', 200

    def _set_box(self, req):
        """switch the box backend at run time: the cached rows of the other family (boxbackend.compatible) are
        re-analysed in the background, folder by folder (pass A2). Not while a folder is being analysed."""
        with self.lock:
            if any(st['state'] == 'running' or (st.get('box') or {}).get('state') == 'running'
                   for st in self.folders.values()) or self.refreshing:
                return 'folders are being analysed; wait for them to finish, then switch the box backend'
            info = boxbackend.resolve(boxbackend.requested(req))
            update_config(box_backend=req)
            print(boxbackend.describe(info), file=sys.stderr)
            old, self.box = self.box, info
            if info['name'] != old['name'] and self.pool is not None:
                pool, self.pool = self.pool, None       # its workers hold the old backend
                pool.shutdown(wait=False, cancel_futures=True)
            todo = [(d, st) for d, st in self.folders.items() if st['sigs_now'] and st['state'] == 'done']
        threading.Thread(target=self._box_refresh_all, args=(todo,), daemon=True).start()
        return ''

    def _box_refresh_all(self, todo):
        for d, st in todo:
            if self.closing:
                return
            stale = self._stale(st)
            if stale:
                st['box'] = dict(state='running', done=0, total=len(stale))
                self._refresh(d, st, stale)

    def _sources_changed(self):
        """the detector state changed: new source reasons, every analysed folder's to-do lists and source states
        rebuilt (a folder still in pass A gets them at its end), and every folder re-scored"""
        with self.lock:
            self._sources_setup()
            for st in list(self.folders.values()):
                if st['sigs_now'] and st['state'] != 'running':
                    self._det_setup(st)
                else:
                    for x in SOURCES:
                        if x in self.src_why:
                            st['src'][x] = dict(state='off', done=0, total=0, err=0, reason=self.src_why[x])
                st['dirty'] = True
        self.det_event.set()

    def _det_teardown(self):
        """free every detector model this viewer holds: shut the detector pool down and end its workers (their
        frames in flight are dropped, _det_loop), stop the shared GPU session, drop this process's probe session.
        Call with det_start_lock held."""
        with self.lock:
            pool, self.det_pool, self.det_jobs = self.det_pool, None, 0
        if pool is not None:
            procs = list((getattr(pool, '_processes', None) or {}).values())
            pool.shutdown(wait=False, cancel_futures=True)
            for pr in procs:                    # do not wait for the frames they run
                try:
                    pr.terminate()
                except Exception:
                    pass
        dbk, sub = sys.modules.get('field.det_backend'), sys.modules.get('field.subject')
        if dbk is not None:
            dbk.stop_serving()
        if sub is not None:
            sub._sess = sub._sess1 = None
            sub._failed = False
            sub._info.clear()
        import gc
        gc.collect()

    def _det_stop(self, gen):
        with self.det_start_lock:
            if gen == self.det_gen:             # else a later switch took over (a start tears down first)
                self._det_teardown()
                print('detector pass: off (Neural networks switched off): models freed', file=sys.stderr)

    def _det_start(self, gen):
        """open the detector again after the Neural networks switch went on (open_detector, as at the start);
        its pool is spawned (_det_loop), so the workers see the new shared-session address"""
        with self.det_start_lock:
            if gen != self.det_gen or self.closing:
                return
            self._det_teardown()                # what an earlier on / off left behind
            engines.apply_env(load_config())    # the model and backend settings (Settings, field/engines.py)
            try:
                det_jobs, det_off = open_detector(self.det_mode, self.det_arg)
            except Exception:
                traceback.print_exc()
                det_jobs, det_off = 0, 'unavailable'
            with self.lock:
                if gen == self.det_gen:
                    refresh_src_v()             # the model files are in the source versions
                    self.det_jobs, self.det_off, self.det_late = det_jobs, det_off, True
                    self._sources_changed()
                    return
            self._det_teardown()                # switched off meanwhile

    def _seed_rows(self, roots):
        """-> (compacted rows, the viewer's own full rows, number of seed files) of the cached rows under roots"""
        seeds = sorted(glob.glob(os.path.join(HERE, 'field', '*', 'cache.json')))
        if CACHE_PATH not in seeds and os.path.isfile(CACHE_PATH):
            seeds.insert(0, CACHE_PATH)             # --state-dir outside field/: the viewer's own rows first
        pre = tuple(f'{af_field.CACHE_V}:{root}' for root in roots)
        cache, own = {}, {}
        for s in seeds:
            try:
                c = json.load(open(s))
            except (OSError, ValueError) as e:
                print(f'skip seed {s}: {e}', file=sys.stderr)
                continue
            for k, r in c.items():
                if k.startswith(pre):
                    cache[k] = compact(r)
                    if s == CACHE_PATH:
                        own[k] = r
        return cache, own, len(seeds)

    def _apply_journal(self, rows):
        """apply the journal's detector results to rows (a dict key -> row); -> number applied"""
        with self.journal.lock:                 # the detector thread adds entries
            cur = list(self.journal.cur.items())
        n = 0
        for k, e in cur:
            r = rows.get(k)
            if r is not None and 'error' not in r:
                apply_det(r, e)
                n += 1
        return n

    def add_root(self, path):
        """browse one more folder (put first); loads its cached rows and detector results; -> its abspath.
        A folder inside a root is browsed already and adds nothing; roots inside the new folder are dropped
        (it covers them)."""
        ap = os.path.abspath(path)
        if any(inside(ap, r) for r in self.roots):
            return ap
        with self.lock:
            known = set(self.cache)
        cache, own, _ = self._seed_rows([ap])
        cache = {k: r for k, r in cache.items() if k not in known}    # rows of a folder inside an old root
        self._apply_journal(cache)
        with self.lock:
            for k, r in cache.items():
                self.cache.setdefault(k, r)
            for k, r in own.items():
                self.own.setdefault(k, r)
            self.roots = [ap] + [r for r in self.roots if not inside(r, ap)]
        print(f'root added: {ap} ({len(cache)} cached rows)', file=sys.stderr)
        return ap

    def first_frames(self, top):
        """-> the shallowest folder at or under top that holds frames (breadth-first, under the tree budget),
        or None; the page opens it after "Open folder…", so picking a parent of the card folder still shows
        frames"""
        todo, seen, t0 = deque([top]), 0, time.monotonic()
        while todo and seen < TREE_DIRS and time.monotonic() - t0 < TREE_SECONDS:
            d = todo.popleft()
            subs, n = self._scan(d)
            if n:
                return d
            todo.extend(subs)
            seen += 1
        return None

    # ---- paths ----
    def allowed(self, p, want_dir=False):
        """-> normalised absolute path if p lies under a root (after collapsing '..'), else None"""
        if not p or '\0' in p or not os.path.isabs(p):
            return None
        ap = os.path.abspath(p)
        if not any(ap == r or ap.startswith(r.rstrip(os.sep) + os.sep) for r in self.roots):
            return None
        if want_dir:
            return ap if os.path.isdir(ap) else None
        return ap if ap.lower().endswith(EXT) and os.path.isfile(ap) else None

    @staticmethod
    def _scan(d):
        """-> (sorted subfolder paths, frame count) of one folder; dot entries and symlinked folders are
        skipped (as os.walk without followlinks); ([], 0) when the folder cannot be read"""
        subs, files = [], []
        try:
            with os.scandir(d) as it:
                for e in it:
                    if e.name.startswith('.'):
                        continue
                    try:
                        (subs if e.is_dir(follow_symlinks=False) else files).append(e.name)
                    except OSError:
                        pass
        except OSError:
            return [], 0
        return [os.path.join(d, x) for x in sorted(subs, key=lambda x: (x.lower(), x))], len(frame_files(d, files))

    def tree(self, top=None, want=None):
        """-> folder rows in display order (depth first), each dict(path, name, depth, n, sub, more), under
        the roots or under one folder top. Folders are scanned breadth-first until TREE_DIRS folders or
        TREE_SECONDS have gone by (a root can hold a huge tree); the folders left over are listed with
        n None and more True, and so is a scanned folder whose subfolders did not fit in TREE_ROWS: the page
        loads them when the folder is expanded. The folder want and its parents are always scanned. depth
        counts from the top the row was reached from; sub is the number of frames in the scanned subtree."""
        tops = [top] if top else list(self.roots)
        force = set()
        if want:
            p = want
            while p not in force and any(inside(p, t) for t in tops):
                force.add(p)
                p = os.path.dirname(p)
        t_end = time.monotonic() + TREE_SECONDS
        out, scanned = [], 0
        for t in tops:
            rows, order = {}, []
            q = deque([t])
            while q:
                d = q.popleft()
                order.append(d)
                if d != t and d not in force and (scanned >= TREE_DIRS or time.monotonic() > t_end):
                    rows[d] = dict(n=None, more=True)
                    continue
                subs, n = self._scan(d)
                scanned += 1
                more = False
                if len(order) + len(q) + len(subs) > TREE_ROWS and d not in force:
                    subs, more = [x for x in subs if x in force], True
                rows[d] = dict(n=n, more=more)
                q.extend(subs)
            for d in reversed(order):                   # frames in the scanned subtree, bottom up
                r = rows[d]
                r['sub'] = r.get('sub', 0) + (r['n'] or 0)
                if d != t:
                    par = rows.get(os.path.dirname(d))
                    if par is not None:
                        par['sub'] = par.get('sub', 0) + r['sub']
            def key(d):
                rel = os.path.relpath(d, t)
                return () if rel == '.' else tuple((x.lower(), x) for x in rel.split(os.sep))
            for d in sorted(order, key=key):
                k = key(d)
                out.append(dict(rows[d], path=d, name=d if not k else os.path.basename(d), depth=len(k)))
        return out

    # ---- analysis ----
    def folder(self, d):
        with self.lock:
            st = self.folders.get(d)
            paths = [os.path.join(d, f) for f in frame_files(d, os.listdir(d))]
            if st and st['state'] == 'running':
                return st
            if st and st['state'] == 'done' and st['paths'] == paths and st['sigs'] == self.sigs(paths):
                return st                           # else: files added, removed or changed on disk, rebuild
            st = dict(state='running', paths=paths, sigs=None, sigs_now=[], done=0, total=len(paths),
                      t0=time.time(), frames=[], bursts=[], fmap={}, frev={}, rev=0, forder=[], orev=0, geo={}, err=None, analysed=0,
                      dirty=False, t_score=0.0, score_lock=threading.Lock(),
                      det=dict(state='waiting' if self.det_jobs or self.cam_ok else 'off', done=0, total=0, err=0),
                      src={x: dict(state='off' if x in self.src_why else 'waiting', done=0, total=0, err=0)
                           for x in SOURCES}, todo_cam={},
                      box=dict(state='waiting', done=0, total=0),
                      order=None, todo={}, ptr=0, ptr_cam=0, cursor=(st or {}).get('cursor'), inflight=0)
            self.folders[d] = st
        threading.Thread(target=self._run, args=(d, st), daemon=True).start()
        return st

    def open(self, d):
        """the page opened folder d: it becomes the detector pass's target"""
        with self.lock:
            self.det_target = d
            if d in self.opened:
                self.opened.remove(d)
            self.opened.append(d)
        self.det_event.set()

    def set_cursor(self, d, name):
        """the page shows frame `name` of folder d: the detector pass continues from there"""
        with self.lock:
            st = self.folders.get(d)
            if st is None:
                return
            st['cursor'] = name
            if st['order']:
                try:
                    st['ptr'] = st['ptr_cam'] = st['order'].index(name)
                except ValueError:
                    pass
        self.open(d)

    def loaded(self, d, wait=20.0):
        """folder state for d, loading it first when this server has not (a page left open across a
        server restart posts ratings and culls for folders the new process never loaded); from the
        cache that takes a second or two, so wait up to `wait` s for it"""
        st = self.folders.get(d)
        if st is None or st['state'] != 'done':
            st = self.folder(d)
            t_end = time.time() + wait
            while st['state'] == 'running' and time.time() < t_end:
                time.sleep(0.1)
        return st

    def sigs(self, paths):
        try:
            return [sig(p) for p in paths]
        except OSError:
            return None

    def _box_pool(self):
        with self.lock:
            if self.pool is None:
                self.pool = ProcessPoolExecutor(self.jobs, initializer=af_field.init_no_sigint,
                                                initargs=(af_field._init_box, None, self.box['name']))
            return self.pool

    def _calibrate(self, d, st, paths):
        """Noise Anchor (field/rawgate.py calibrate) before pass A: the noise-gate threshold of each camera setting
        of the folder that has none yet; the summary goes to st['gate'] (the API) and the log"""
        st['phase'] = 'calibrating the noise gate'
        try:
            pool = self._box_pool()
            st['gate'] = rawgate.calibrate(paths, lambda f, xs: pool.map(f, xs, chunksize=4), d)
            if st['gate'] is not None:
                print(f"{d}: noise gate calibration, {st['gate']['headers']} headers, {st['gate']['measured']} "
                      f"frames measured, {st['gate']['ms'] / 1e3:.1f} s", file=sys.stderr)
            for line in rawgate.describe_calibration(st['gate']):
                print(f'  {line}', file=sys.stderr)
        except Exception as e:                      # the static rules still gate the frames
            traceback.print_exc()
            st['gate'] = dict(error=f'{type(e).__name__}: {e}')
        st['phase'] = ''

    def _run(self, d, st):
        """pass A: box-only analysis of the uncached files in name order; the score loop publishes the frames
        analysed so far, then the detector pass is set up"""
        try:
            sigs = self.sigs(st['paths'])
            if sigs is None:
                raise OSError('a file vanished while listing the folder')
            st['sigs_now'] = sigs
            # uncached files, and cached CR3 error rows from before cr3compat (no 'note'): those are re-read once
            todo = [(p, s) for p, s in zip(st['paths'], sigs)
                    if s not in self.cache or ('error' in self.cache[s] and 'note' not in self.cache[s]
                                               and p.lower().endswith('.cr3'))]
            st['done'] = len(st['paths']) - len(todo)
            st['dirty'] = True
            if todo and self.box['name'] == 'cpp':
                self._calibrate(d, st, [p for p, _ in todo])
            if todo:
                pool, t_save = self._box_pool(), time.time()
                for (p, s), r in zip(todo, pool.map(cr3compat.work, [p for p, _ in todo], chunksize=2)):
                    with self.lock:
                        r = compact(r)
                        e = self.journal.cur.get(s)
                        if e is not None and 'error' not in r:
                            apply_det(r, e)
                        self.cache[s] = r
                        self.own[s] = r
                    st['done'] += 1
                    st['analysed'] += 1
                    st['dirty'] = True
                    if time.time() - t_save > SAVE_EVERY:
                        self.save()
                        t_save = time.time()
                self.save()
            self._score(st)
            stale = self._stale(st)
            st['box'] = dict(state='running' if stale else 'done', done=0, total=len(stale))
            st['sigs'] = sigs
            st['state'] = 'done'
            st['secs'] = round(time.time() - st['t0'], 1)
            print(f"{d}: {len(sigs)} files, {st['analysed']} analysed, {sum('error' in f for f in st['frames'])} "
                  f"errors, {st['secs']} s", file=sys.stderr)
            self._det_setup(st)
        except Exception as e:
            traceback.print_exc()
            st['state'], st['err'] = 'error', f'{type(e).__name__}: {e}'
            return
        self._refresh(d, st, stale)

    # ---- box backend switch: re-analyse cached rows of another backend family in the background ----
    def _stale(self, st):
        """(path, sig) of the folder's cached rows that the active box backend does not accept
        (boxbackend.compatible), in name order, leaving out rows already being re-analysed"""
        name = self.box['name']
        with self.lock:
            return [(p, s) for p, s in zip(st['paths'], st['sigs_now'])
                    if s in self.cache and s not in self.refreshing and not boxbackend.compatible(self.cache[s], name)]

    def _refresh(self, d, st, todo):
        """pass A2: re-analyse the stale rows with the active box backend. Until its new row arrives, a frame
        keeps its old row (shown as before); the new row keeps the subject features of the old one (they come
        from the image, not from the box features) and any detector journal result."""
        if not todo:
            return
        box = st['box']
        with self.lock:
            self.refreshing.update(s for _, s in todo)
        t0, t_save = time.time(), time.time()
        print(f"{d}: re-analysing {len(todo)} cached frames with the {self.box['name']} box backend", file=sys.stderr)
        try:
            pool = self._box_pool()
            for (p, s), r in zip(todo, pool.map(cr3compat.work, [p for p, _ in todo], chunksize=2)):
                if self.closing:
                    break
                with self.lock:
                    old = self.cache.get(s)
                    self.refreshing.discard(s)
                    if 'error' not in r:
                        r = compact(r)
                        if old is not None and not math.isfinite(fnum(r.get('fa_s_conf'))):
                            for k in dict.fromkeys(SUBJ_COLS + [c for x in SOURCES for c in SRC_COLS[x]]
                                                   + PT_COLS + ['s_mode', 'sources', 'src_v', 'masks']):
                                if k in old:
                                    r[k] = old[k]
                        e = self.journal.cur.get(s)
                        if e is not None:
                            apply_det(r, e)
                        self.cache[s] = r
                        self.own[s] = r
                box['done'] += 1
                st['dirty'] = True
                if time.time() - t_save > SAVE_EVERY:
                    self.save()
                    t_save = time.time()
            self.save()
            print(f"{d}: {box['done']} frames re-analysed with the {self.box['name']} box backend in "
                  f"{time.time() - t0:.1f} s", file=sys.stderr)
        except Exception:
            traceback.print_exc()
        finally:
            with self.lock:
                self.refreshing.difference_update(s for _, s in todo)
            box['state'] = 'done'
            st['dirty'] = True

    def _score(self, st):
        """burst analysis of the folder's rows so far; frames whose output changed get the new rev"""
        t0 = time.time()
        with st['score_lock']:
            st['dirty'] = False
            with self.lock:                     # copies: the detector pass updates rows meanwhile
                rows = [dict(self.cache[s]) for s in st['sigs_now'] if s in self.cache]
            good = [r for r in rows if 'error' not in r]
            errs = {r['file']: r for r in rows if 'error' in r}
            frames, bursts, geo = self.score(good, errs)
            fmap = {f['file']: f for f in frames}
            with self.lock:
                rev = st['rev'] + 1
                old = st['fmap']
                changed = [n for n, f in fmap.items() if old.get(n) != f]
                for n in changed:
                    st['frev'][n] = rev
                forder = [f['file'] for f in frames]
                if forder != st['forder']:          # frames added or regrouped: the page needs the new order
                    st['forder'], st['orev'] = forder, rev
                    changed = changed or forder
                if changed or bursts != st['bursts']:
                    st['rev'] = rev
                st['frames'], st['bursts'], st['fmap'], st['geo'] = frames, bursts, fmap, geo
            st['t_score'] = time.time()
            st['score_secs'] = st['t_score'] - t0

    def _score_loop(self):
        """re-score folders whose rows changed. Scoring is Python work under the GIL (about 2.5 s for 3,500
        frames), so while a folder is in pass A, which the page waits on, only running folders are scored,
        and detector updates (pass B) re-score at most every SCORE_DUTY x the last scoring's duration"""
        while True:
            time.sleep(0.25)
            sts = list(self.folders.values())
            loading = any(st['state'] == 'running' for st in sts)
            for st in sts:
                running = st['state'] == 'running'
                gap = SCORE_EVERY if running else max(SCORE_EVERY, SCORE_DUTY * st.get('score_secs', 0))
                if st['dirty'] and st['sigs_now'] and time.time() - st['t_score'] >= gap \
                        and (running or not loading) and not st['score_lock'].locked():
                    try:
                        self._score(st)
                    except Exception:
                        traceback.print_exc()

    @property
    def parts_ok(self):
        """the parts stage runs and its results count: it can run here and the user switched it on"""
        return self.parts_can and self.parts_on

    def set_parts(self, on):
        """switch the experimental parts stage on or off (kept in config.json): every analysed folder gets its
        detector to-do list rebuilt and is re-scored, so the parts verdicts appear in or leave the bands"""
        self.parts_on = bool(on)
        update_config(parts_experimental=self.parts_on)
        for st in list(self.folders.values()):
            if st['sigs_now'] and st['state'] != 'running':
                self._det_setup(st)
            st['dirty'] = True

    def set_dfx(self, on):
        """switch the Defocus Cue of the Camera finder on or off (kept in config.json): the Camera and Hybrid
        sources (and YOLO while its exclusion reference is live) are out of date then, so every analysed folder
        gets its to-do lists rebuilt"""
        set_defocus_cue(on)
        update_config(defocus_cue=subject_cpu.DEFOCUS_CUE)
        for st in list(self.folders.values()):
            if st['sigs_now'] and st['state'] != 'running':
                self._det_setup(st)
            st['dirty'] = True
        self.det_event.set()

    def set_occ(self, on):
        """switch the experimental occluder tile rejection on or off (kept in config.json): the Subject-mode
        features of every source are out of date then, so every analysed folder gets its to-do lists rebuilt"""
        set_occ_reject(on)
        update_config(occluder_reject=subject_cpu.REJECT)
        for st in list(self.folders.values()):
            if st['sigs_now'] and st['state'] != 'running':
                self._det_setup(st)
            st['dirty'] = True
        self.det_event.set()

    def score(self, rows, errs):
        if not rows:
            return self.merge_errors([], errs), [], {}
        if not self.parts_ok:                   # parts off: stored part results are ignored (rows are copies),
            for r in rows:                      # so the AF+Subject band uses the AF box and the subject only
                for k in PT_COLS:
                    r[k] = '' if k in parts.TEXT_COLS else np.nan
        if self.nn_hide:                        # --detector off or Neural networks off: no YOLO / Hybrid / parts
            for r in rows:                      # (rows are copies), so the YOLO AF-box band is box only
                hide_nn(r)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            df = pd.DataFrame(rows)
            for c, v in NOBOX_COLS.items():     # a folder where no frame has an AF box (manual focus, bodies
                if c not in df.columns:         # that record no AF area) lacks the box feature columns
                    df[c] = v
            fr = B.analyse(df)
            rawgate.score_frames(fr)            # the merged p needs the burst focus score (es) of B.analyse
            rescore(fr)                         # bands from the merged p (cpp rows) or the backend's own model
            B.verdicts(fr)                      # band = fa_band
            bu = B.summarise(fr)
        for c in FRAME_COLS:                        # same keys before and after the first detector result, so
            if c not in fr.columns:                 # that result does not change every frame's output dict
                fr[c] = np.nan
        fr['af_note'] = [cr3compat.af_note(r) for r in fr[['af_mode', 'focus_pts', 'AFAreaMode', 'FocusMode',
                                                              'Model']].to_dict('records')]
        fr['n'] = fr.groupby('burst').file.transform('size')
        # best of burst = highest absolute p_sharp among the frames with a single AF box; 'wrongpart' frames
        # (crisp grass or leaf, soft bird) rank below every other frame
        ok = (fr.af_mode == 'single') & fr.fa_p.notna()
        fr['rank'] = np.nan
        key = fr.fa_p - (fr.band == 'wrongpart')
        fr.loc[ok, 'rank'] = key[ok].groupby(fr.burst[ok]).rank(ascending=False, method='first')
        fr['n_ranked'] = fr.burst.map(fr[ok].groupby('burst').size()).fillna(0)
        best = fr[fr['rank'] == 1].set_index('burst').file
        # the nine bands (source_bands): each ranked within its burst as above; frames without a single AF box are
        # lost in every band, as in B.verdicts; the page projects the active key into band / fa_p / rank
        lost = (fr.af_mode != 'single').to_numpy()
        kb, kbest, kcnt = {}, {}, {}
        for k in BAND_KEYS:
            pk = pd.to_numeric(fr['p_' + k], errors='coerce')
            bk = pd.Series(np.where(lost, 'lost', fr['b_' + k].fillna('nodata').astype(str)), index=fr.index)
            okk = (~lost) & pk.notna().to_numpy()
            rk = pd.Series(np.nan, index=fr.index)
            rk[okk] = (pk - (bk == 'wrongpart'))[okk].groupby(fr.burst[okk]).rank(ascending=False, method='first')
            nk = fr.burst.map(fr[okk].groupby('burst').size()).fillna(0)
            kb[k] = (pk.to_numpy(), bk.to_numpy(), rk.to_numpy(), nk.to_numpy())
            kbest[k] = fr[rk == 1].set_index('burst').file
            kcnt[k] = pd.DataFrame(dict(burst=fr.burst, b=bk)).groupby('burst').b.value_counts().unstack(fill_value=0)
        cmix = {s: (fr['c_mix.' + s].fillna('').astype(str).to_numpy() if 'c_mix.' + s in fr
                    else np.full(len(fr), '', object)) for s in SOURCES}
        frames = []
        for i, r in enumerate(fr[FRAME_COLS + ['n', 'rank', 'n_ranked', 'sources']].to_dict('records')
                              if 'sources' in fr else fr[FRAME_COLS + ['n', 'rank', 'n_ranked']].to_dict('records')):
            r = clean(r)
            if not isinstance(r.get('sources'), list):
                r['sources'] = []
            r['bands'] = {k: [jsonable(v[0][i]), v[1][i], jsonable(v[2][i]), int(v[3][i])] for k, v in kb.items()}
            for src in SOURCES:                 # AF+Subject: the case that decided the band (cppmodel.combine)
                r['bands']['mix.' + src].append(cmix[src][i])
            frames.append(r)
        frames = self.merge_errors(frames, errs)
        bursts = []
        for b in bu[[c for c in BURST_COLS if c in bu.columns]].to_dict('records'):
            b = clean(b)
            b['best'] = best.get(b['burst'])
            bb = {}
            for k in BAND_KEYS:
                c = kcnt[k].loc[b['burst']] if b['burst'] in kcnt[k].index else {}
                bb[k] = dict(best=kbest[k].get(b['burst']), sharp=int(c.get('sharp', 0)), likely=int(c.get('likely', 0)),
                             wrong=int(c.get('wrongpart', 0)))
            b['bands'] = bb
            bursts.append(b)
        geo = {g['file']: g for g in af_field.det_geometry(fr)} if self.det_jobs or self.cam_ok else {}
        return frames, bursts, geo

    @staticmethod
    def merge_errors(frames, errs):
        """frames plus the page dicts of the error rows (cr3compat.error_frame: file, error, note and the metadata
        that could be read), each error frame placed before the first scored frame taken after it, so a CR3 that
        cannot be analysed (HDR PQ, an unknown layout) shows in time order; error frames without a time go last"""
        import bisect
        ts = lambda f: B._ts(f.get('time'))
        # scored frames by time, with the smallest list index among the frames at or after each time
        fin = sorted((t, i) for i, t in enumerate(ts(f) for f in frames) if math.isfinite(t))
        keys = [t for t, _ in fin]
        first = [len(frames)] * (len(fin) + 1)
        for j in range(len(fin) - 1, -1, -1):
            first[j] = min(fin[j][1], first[j + 1])
        at, tail = [[] for _ in range(len(frames) + 1)], []
        for r in sorted(errs.values(), key=lambda r: (str(r.get('time') or ''), r['file'])):
            e = cr3compat.error_frame(r)
            t = ts(e)
            if math.isfinite(t):
                at[first[bisect.bisect_right(keys, t)]].append(e)
            else:
                tail.append(e)
        out = []
        for i, f in enumerate(frames):
            out += at[i]
            out.append(f)
        return out + at[len(frames)] + tail

    # ---- pass B: subject sources ----
    def _det_setup(self, st):
        """the folder's single-box frames that still need a subject source (in its current version and, for YOLO
        and Hybrid, the detector mode), in name order: todo_cam for Camera (CPU pool), todo for YOLO + Hybrid
        (detector pool); per source counters for the page"""
        det_srcs = [x for x in ('yolo', 'hybrid') if x not in self.src_why]
        with self.lock:
            order = [os.path.basename(p) for p in st['paths']]
            todo, todo_cam = {}, {}
            done = dict.fromkeys(SOURCES, 0)
            n_geo = done_parts = 0
            for name, s in zip(order, st['sigs_now']):
                g, r = st['geo'].get(name), self.cache.get(s)
                if g is None or r is None or 'error' in r:
                    continue
                n_geo += 1
                for x in SOURCES:
                    done[x] += det_complete(r, self.det_mode, x)
                if self.cam_ok and not det_complete(r, self.det_mode, 'camera'):
                    todo_cam[name] = (s, g, ('camera',))
                need = tuple(x for x in det_srcs if not det_complete(r, self.det_mode, x))
                if self.parts_ok:
                    dp = det_complete(r, self.det_mode, 'parts')
                    done_parts += dp
                    if not dp:
                        need += ('parts',)
                if need:
                    todo[name] = (s, g, need)
            st['order'], st['todo'], st['todo_cam'] = order, todo, todo_cam
            st['ptr'] = st['ptr_cam'] = order.index(st['cursor']) if st['cursor'] in order else 0
            now = time.time()
            for x in SOURCES:
                if x in self.src_why:           # --detector off / Neural networks off blank stored YOLO / Hybrid
                    ign = self.nn_hide and x != 'camera'        # results (score), so the page must grey them out
                    st['src'][x] = dict(state='off', done=0 if ign else done[x], total=n_geo, err=0,
                                        reason=self.src_why[x])
                else:
                    left = len(todo_cam) if x == 'camera' else sum(x in t[2] for t in todo.values())
                    st['src'][x] = dict(state='running' if left else 'done', done=done[x], total=done[x] + left, err=0,
                                        t0=now, n0=done[x], rate=None, eta=None)
            if self.parts_ok:
                left = sum('parts' in t[2] for t in todo.values())
                st['src']['parts'] = dict(state='running' if left else 'done', done=done_parts, total=done_parts + left,
                                          err=0, t0=now, n0=done_parts, rate=None, eta=None)
            else:                               # kept (state off) for detector jobs still in flight
                st['src']['parts'] = dict(state='off', done=0, total=0, err=0)
            st['det'] = self._det_view(st)
        self.det_event.set()

    @staticmethod
    def _det_view(st):
        """the second progress bar: the running phase (Camera first, then YOLO + Hybrid), else a summary"""
        src = st['src']
        run = [x for x in SOURCES if src[x]['state'] == 'running']
        phase = ['camera'] if 'camera' in run else [x for x in ('yolo', 'hybrid') if x in run]
        on = [x for x in SOURCES if src[x]['state'] != 'off']
        pick = phase or on
        if not pick:
            return dict(state='off', done=0, total=0, err=0, label='')
        x = pick[0]
        d = src[x]
        return dict(state='running' if phase else 'done', done=d['done'], total=d['total'],
                    err=sum(src[y]['err'] for y in pick), rate=d.get('rate'), eta=d.get('eta'),
                    label=' + '.join(SRC_NAME[y] for y in pick))

    def _det_next(self, kind):
        """-> (state, name, sig, geometry, sources) of the next frame for the Camera pass (kind 'cam') or the
        detector pass ('det'): the target folder first, from the page's current frame forward (wrapping at the
        end), then other opened folders; a folder's detector frames wait until its Camera pass is through.
        None when idle."""
        with self.lock:
            for d in [self.det_target] + [x for x in reversed(self.opened) if x != self.det_target]:
                st = self.folders.get(d)
                if not st or st['state'] != 'done' or st['order'] is None:
                    continue
                todo = st['todo_cam'] if kind == 'cam' else st['todo']
                if not todo or (kind == 'det' and st['todo_cam']):
                    continue
                order, n = st['order'], len(st['order'])
                key = 'ptr_cam' if kind == 'cam' else 'ptr'
                for k in range(n):
                    i = (st[key] + k) % n
                    if order[i] in todo:
                        s, g, srcs = todo.pop(order[i])
                        st[key] = (i + 1) % n
                        st['inflight'] += 1
                        return st, order[i], s, g, srcs
        return None

    def _with_cam_mask(self, s, g, srcs=()):
        """the detector job's geometry with the frame's current Camera mask (the YOLO / Hybrid occluder-exclusion
        reference, field/subject_cpu.source_exclusion, only while occluder rejection is on), so the detector worker need
        not run the Camera finder again; without a current Camera result the worker runs it itself. A parts job without YOLO also gets
        the stored YOLO result (yolo_prior: box, packed mask, COCO class, Subject-mode features)"""
        with self.lock:
            r = self.cache.get(s)
            if r is None or 'error' in r:
                return g
            if 'parts' in srcs and 'yolo' not in srcs:
                box = af_field.det_box(r.get('subj_box')) if isinstance(r.get('subj_box'), str) else None
                c = fnum(r.get('pt_coco'))
                sm = {k: fnum(r.get('fa_' + k)) for k in SM_KEYS}
                g = dict(g, yolo_prior=dict(box=box, mask=(r.get('masks') or {}).get('yolo', ''),
                                            cls=int(c) if math.isfinite(c) else None,
                                            sm=sm if math.isfinite(sm.get('sm_tiles_q', math.nan)) else None))
            if not subject_cpu.exclusion_live() or not det_complete(r, self.det_mode, 'camera'):
                return g                        # no exclusion without occluder rejection: no Camera mask needed
            return dict(g, cam_mask=(r.get('masks') or {}).get('camera', ''))

    def _det_loop(self):
        inflight = {}
        while not self.closing:
            try:
                # the detector's share follows the Neural networks switch (set_nn): none while it is off
                caps = dict(cam=self.cam_pool_jobs if self.cam_ok else 0, det=2 * self.det_jobs if not self.det_off else 0)
                for kind in ('cam', 'det'):
                    while sum(v[5] == kind for v in inflight.values()) < caps[kind]:
                        if kind == 'cam':
                            job = self._det_next(kind)
                            if job is None:
                                break
                            fut = self._box_pool().submit(af_field.subject_work, dict(job[3], occ_reject=subject_cpu.REJECT,
                                                                                         dfx_cue=subject_cpu.DEFOCUS_CUE),
                                                                   False, job[4])
                            gen = None
                        else:
                            with self.lock:         # set_nn / _det_teardown change the detector state under it
                                if self.det_off or not self.det_jobs:
                                    break
                                job = self._det_next(kind)
                                if job is None:
                                    break
                                if self.det_pool is None:
                                    import multiprocessing
                                    self.det_pool = ProcessPoolExecutor(
                                        self.det_jobs, mp_context=multiprocessing.get_context('spawn') if self.det_late else None,
                                        initializer=af_field.init_no_sigint, initargs=(af_field._init, None))
                                fut = self.det_pool.submit(af_field.subject_work,
                                                           dict(self._with_cam_mask(job[2], job[3], job[4]),
                                                                occ_reject=subject_cpu.REJECT,
                                                                dfx_cue=subject_cpu.DEFOCUS_CUE), True, job[4])
                                gen = self.det_gen
                        inflight[fut] = job + (kind, gen)
                if not inflight:
                    self.journal.flush()
                    self.det_event.wait()
                    self.det_event.clear()
                    continue
                done, _ = futures_wait(list(inflight), timeout=1.0, return_when=FIRST_COMPLETED)
                for fut in done:
                    st, name, s, g, srcs, kind, gen = inflight.pop(fut)
                    if kind == 'det' and gen != self.det_gen:   # the Neural networks switch moved on: drop it
                        with self.lock:                          # (the frame is in the rebuilt to-do list again)
                            st['inflight'] -= 1
                        continue
                    try:
                        res = fut.result()
                    except KeyboardInterrupt:       # Ctrl-C reached a worker before the server stopped
                        return
                    except Exception as e:          # a worker died: the pool is broken, start a new one
                        res = dict(error=type(e).__name__)
                        if kind == 'det':
                            with self.lock:
                                if gen == self.det_gen:
                                    self.det_pool = None
                        else:
                            with self.lock:
                                self.pool = None
                    self._det_merge(st, s, res, srcs)
            except Exception:
                if self.closing:
                    return
                traceback.print_exc()
                time.sleep(1)

    def _det_merge(self, st, s, res, srcs):
        with self.lock:
            st['inflight'] -= 1
            got = [x for x in (res.get('sources') or []) if x in srcs]
            if 'parts' in srcs and 'parts' in (res.get('src_v') or {}):
                got.append('parts')
            for x in srcs:
                if x not in got:
                    st['src'][x]['err'] += 1
            if got and not res.get('error'):
                r = self.cache.get(s)
                gs = [x for x in got if x in SOURCES]
                e = dict(sig=s, box_backend=boxbackend.row_backend(r) if r is not None else None,
                         t=time.strftime('%Y-%m-%d %H:%M:%S'), sources=gs,
                         src_v={x: res['src_v'][x] for x in got}, masks={x: res['masks'].get(x, '') for x in gs},
                         ms={x: res['ms'].get(x) for x in got})
                for x in gs:
                    e.update({k: res.get(k) for k in SRC_COLS[x]})
                if 'parts' in got:
                    e.update({k: res.get(k) for k in PT_COLS})
                if 'yolo' in got or 'hybrid' in got:
                    e.update(mode=self.det_mode, backend=res.get('backend', ''), s_model=res.get('s_model'))
                    self.det_backend = e['backend']
                self.journal.add(e)
                if r is not None:
                    apply_det(r, self.journal.cur[s])
                for x in got:
                    st['src'][x]['done'] += 1
                st['dirty'] = True
            now = time.time()
            for x in srcs:
                d = st['src'][x]
                el, n = now - d.get('t0', now), d['done'] + d['err'] - d.get('n0', 0)
                if el > 0 and n > 0:
                    d['rate'] = n / el
                    d['eta'] = max(0.0, (d['total'] - d['done'] - d['err']) / d['rate'])
            left = {'camera': len(st['todo_cam'])}
            for x in ('yolo', 'hybrid', 'parts'):
                left[x] = sum(x in t[2] for t in st['todo'].values())
            for x in srcs:
                d = st['src'][x]
                if d['state'] == 'running' and not left[x] and d['done'] + d['err'] >= d['total']:
                    d['state'] = 'done'
                    self.journal.flush()
                    print(f"subject source {x}: {d['done']}/{d['total']} frames, {d['err']} errors"
                          f"{f' ({self.det_mode}, {self.det_backend})' if x != 'camera' else ''}", file=sys.stderr)
            st['det'] = self._det_view(st)

    def save(self):
        with self.save_lock:
            os.makedirs(CACHE_DIR, exist_ok=True)
            with self.lock:
                out = {k: {kk: jsonable(vv) for kk, vv in r.items()} for k, r in self.own.items()}
            tmp = CACHE_PATH + '.tmp'
            with open(tmp, 'w') as f:
                json.dump(out, f)
            os.replace(tmp, CACHE_PATH)


def frame_files(d, names):
    """CR3s, plus JPGs that have no CR3 of the same name (as af_field.find)"""
    names = [n for n in names if n.lower().endswith(EXT) and not n.startswith('.')]
    cr3 = {os.path.splitext(n)[0] for n in names if n.lower().endswith('.cr3')}
    return sorted(n for n in names if n.lower().endswith('.cr3') or os.path.splitext(n)[0] not in cr3)


STORE = None
RATES = None
CULL = None
SCALE = BlurScale()
TREE_DIRS = 3000                    # folder tree: folders scanned per request,
TREE_SECONDS = 0.8                  # time spent scanning per request,
TREE_ROWS = 20000                   # rows listed per request; the rest loads when a folder is expanded
THUMBS = LRU(6000)
PRVWS = LRU(300)
EXIFS = LRU(2000)                   # EXIF readout fields of frames whose cache rows predate them (GET /api/exif)
LIBVIEW = libview.Cache()           # library-view results of the last few frames (GET /api/libview)
FOCUSMAPS = LRU(16)                 # whole-frame focus maps of the last frames (GET /api/focusmap; display only)
DEFOCUSVIEWS = LRU(12)              # Defocus map layers of the last frames (GET /api/defocus; display only), and
DV_V = 'dv2'                        # on disk under <state>/defocus_view (at most DV_FILES files, oldest removed)
DV_FILES = 64
TRACKS = LRU(8)                     # burst subject tracks and their measurements (POST /api/track; display only)
TRACK_LOCK = threading.Lock()       # one track at a time (the detector session and the CPU are shared)
TRACKED_LOCK = threading.Lock()     # tracked.json: the applied tracks
TRACK_MEASURE_JOBS = max(1, min(8, (os.cpu_count() or 2) // 2))  # threads measuring a track's frames
RAWFEAT = libview.Cache(64)         # the merged score's RAW features of the last frames (dict, or dict(error=why))



def track_nn():
    """the Neural networks setting as the burst tracker reads it: on unless the viewer hides the networks
    (read defensively: a store without the setting counts as on)"""
    return not bool(getattr(STORE, 'nn_hide', False))


def track_iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - ix
    return ix / u if u > 0 else 0.0


def track_clean(v):
    """JSON-safe copy (NaN and inf to None, numpy to Python, tuples to lists)"""
    if isinstance(v, dict):
        return {str(k): track_clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [track_clean(x) for x in v]
    if isinstance(v, (np.floating, float)):
        return None if not math.isfinite(float(v)) else round(float(v), 4)
    if isinstance(v, (np.integer, np.bool_)):
        return v.item()
    return v


def track_pick(track, want, nn):
    """the tracker a track request runs: want ('combined', 'classic', 'crawl' or 'nano') when it can run here, else the
    default: combined with the neural networks on, classic with them off -> (tracker, note or '')"""
    ok = track.trackers(nn)
    dflt = 'combined' if nn else 'classic'
    if not want:
        return dflt, ''
    if want in ok:
        return want, ''
    why = 'the neural networks are off' if want == 'combined' else 'the library has no sharp_crawl_at' \
        if want == 'crawl' else 'the neural networks are off or the NanoTrack models are missing' \
        if want == 'nano' else 'unknown tracker'
    return dflt, f'{want} cannot run ({why}): {dflt} ran instead'


def tracked_load():
    """tracked.json: {folder: {burst (str): applied track}}; a missing or broken file is empty"""
    try:
        with open(TRACKED_PATH, encoding='utf-8') as f:
            t = json.load(f)
        return t if isinstance(t, dict) else {}
    except (OSError, ValueError):
        return {}


def tracked_save(t):
    os.makedirs(CACHE_DIR, exist_ok=True)
    tmp = TRACKED_PATH + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(t, f, indent=1)
    os.replace(tmp, TRACKED_PATH)


def tracked_overlay(out, burst):
    """the band overlay of a track reply (track_burst) for its burst: every frame's P(sharp) and band of the
    tracked box, ranked within the burst as the AF-box bands are ('wrongpart' below every other frame); a frame
    without a tracked box (subject out of frame or lost) gets band 'nosubject' and no rank. The stored rows and
    caches are not touched: the page shows the overlay in place of the burst's bands until it is undone"""
    fr = out.get('frames') or []
    key = lambda f: f['p'] - (f.get('band') == 'wrongpart')
    ok = [f for f in fr if f.get('box') is not None and isinstance(f.get('p'), (int, float)) and math.isfinite(f['p'])]
    order = sorted(ok, key=key, reverse=True)
    rank = {f['file']: i + 1 for i, f in enumerate(order)}
    frames, cnt = {}, dict(sharp=0, likely=0, wrong=0)
    for f in fr:
        if f.get('box') is None:
            b, p = 'nosubject', None
        else:
            p = f.get('p')
            b = f.get('band') or 'nodata'
        frames[f['file']] = [p, b, rank.get(f['file']), len(ok), f.get('how'), f.get('box'), f.get('af_band'),
                             f.get('af_p')]
        cnt['sharp'] += b == 'sharp'
        cnt['likely'] += b == 'likely'
        cnt['wrong'] += b == 'wrongpart'
    return dict(burst=burst, tracker=out.get('tracker'), version=out.get('version'), seed_file=out.get('file'),
                seed=out.get('seed'), time=time.strftime('%Y-%m-%d %H:%M:%S'), frames=frames,
                best=order[0]['file'] if order else None, **cnt)


def track_burst(track, key, paths, names, seed_i, box, nn, fmap, tracker=None):
    """POST /api/track's work: track.track over the burst's frames, then track.measure on every tracked box;
    -> the JSON reply (per frame: the tracked box and how it was found, its sharpness, the stored AF-box
    result, and how much of the AF box lies on the tracked subject). The track and each frame's measurement
    are kept in TRACKS under key; a measurement is redone when the frame's stored inputs to it (ISO, model,
    the burst's contrast floor) change, and the stored AF-box result is read from fmap on every call, so a
    track asked for before the analysis passes finish does not keep their early values. Call under
    TRACK_LOCK (the entry's measurements are filled in place)"""
    t0 = time.perf_counter()

    def read(i):                                # read on use: a burst's JPEGs are not all held in memory
        j = full_bytes(paths[i])
        W, H, _ = tjdec.header(j)
        return j, W, H

    def run():
        res = track.track(read, len(paths), seed_i, box, nn=nn, tracker=tracker)
        return dict(res=res, meas={}, ms=1e3 * (time.perf_counter() - t0))
    ent = TRACKS.get(key, run)
    t1 = time.perf_counter()

    def meas(i):                                # one frame's measurement; errors become the frame's error
        fr = fmap.get(names[i]) or {}
        try:
            return track.measure(paths[i], read(i)[0], fr, ent['res'][i]['box'], fr.get('floor'))
        except Exception as e:
            return dict(error=f'{type(e).__name__}: {e}')
    todo = {}                                   # frame -> its measurement key, for the frames measured anew
    for i, (n, r) in enumerate(zip(names, ent['res'])):
        if r['box'] is not None:
            fr = fmap.get(n) or {}
            mk = tuple(str(fr.get(k)) for k in track.ROW_KEYS) + (str(fr.get('floor')),)
            got = ent['meas'].get(i)
            if got is None or got[0] != mk:
                todo[i] = mk
    if todo:                                    # the frames are independent: measured on a few threads
        with ThreadPoolExecutor(min(TRACK_MEASURE_JOBS, len(todo)), thread_name_prefix='track-measure') as ex:
            for i, m in zip(todo, ex.map(meas, todo)):
                ent['meas'][i] = (todo[i], m)
    rows = []
    for i, (n, r) in enumerate(zip(names, ent['res'])):
        fr = fmap.get(n) or {}
        af = parse_box(fr.get('mbox') or '') or parse_box(fr.get('af_boxes') or '')
        m = ent['meas'][i][1] if r['box'] is not None else None
        ov = None
        if af is not None and r['box'] is not None:
            a = (af[2] - af[0]) * (af[3] - af[1])
            bx = r['box']
            ix = max(0.0, min(af[2], bx[2]) - max(af[0], bx[0])) * max(0.0, min(af[3], bx[3]) - max(af[1], bx[1]))
            ov = ix / a if a > 0 else None
        m = m or {}
        rows.append(dict(file=n, box=r['box'], how=r['how'], ncc=r.get('ncc'), nano=r.get('nano'), conf=r.get('conf'),
                         p=m.get('p'), band=m.get('band'), lib_p=m.get('lib_p'), lib_band=m.get('lib_band'),
                         model=m.get('model'), error=m.get('error'), af_box=af, af_p=fr.get('mg_p'),
                         af_band=fr.get('band'), af_on_subject=ov,
                         iou_af=None if ov is None else track_iou(af, r['box'])))
    t2 = time.perf_counter()
    return track_clean(dict(file=names[seed_i], seed=[int(round(v)) for v in box], nn=nn,
                            tracker=tracker or ('combined' if nn else 'classic'), version=track.VERSION, frames=rows,
                            ms=dict(track=ent['ms'], measure=1e3 * (t2 - t1), n=len(paths))))


class H(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *a):
        pass

    def send(self, code, body, ctype, cache=None, etag=None):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        if cache:
            self.send_header('Cache-Control', cache)
        if etag:
            self.send_header('ETag', etag)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def json(self, obj, code=200):
        self.send(code, json.dumps(obj, allow_nan=False, default=jsonable), 'application/json', 'no-store')

    def clen(self, limit):
        """the request body's length from Content-Length (0 when absent), or None after answering 400 (not a
        non-negative integer: int() would raise, and rfile.read(-1) would block until the client closes) or 413
        (over limit). Both close the connection, since the unread body cannot be skipped"""
        v = (self.headers.get('Content-Length') or '0').strip()
        n = int(v) if v.isascii() and v.isdigit() else -1
        if 0 <= n <= limit:
            return n
        self.close_connection = True
        if n < 0:
            self.send(400, 'bad Content-Length', 'text/plain')
        else:
            self.send(413, 'too large', 'text/plain')
        return None

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            if u.path in ('/', '/index.html'):
                return self.send(200, open(os.path.join(STATIC, 'index.html'), 'rb').read(),
                                 'text/html; charset=utf-8', 'no-cache')
            if u.path == '/api/tree':
                top = want = None
                if q.get('d'):
                    top = STORE.allowed(q['d'], want_dir=True)
                    if not top:
                        return self.json(dict(error='not under a root'), 403)
                if q.get('open'):
                    want = STORE.allowed(q['open'], want_dir=True)
                return self.json(dict(roots=STORE.roots, top=top, dirs=STORE.tree(top, want),
                                      pick=self.local()))
            if u.path == '/api/engines':
                return self.json(STORE.engines_state())
            if u.path in ('/api/folder', '/api/status'):
                d = STORE.allowed(q.get('d'), want_dir=True)
                if not d:
                    return self.json(dict(error='not under a root'), 403)
                st = STORE.folder(d) if u.path == '/api/folder' else STORE.folders.get(d) or STORE.folder(d)
                det = {k: v for k, v in st['det'].items() if k not in ('t0', 'n0')}
                bx = STORE.box
                src = {x: {k: v for k, v in st['src'][x].items() if k not in ('t0', 'n0')} for x in SOURCES}
                for x in SOURCES:
                    if STORE.src_why.get(x):
                        src[x]['reason'] = STORE.src_why[x]
                out = dict(dir=d, state=st['state'], done=st['done'], total=st['total'], err=st['err'], rev=st['rev'],
                           det=dict(det, mode=STORE.det_mode, backend=STORE.det_backend, reason=STORE.det_off),
                           sources=src, parts=dict(on=STORE.parts_on, can=STORE.parts_can, why=STORE.parts_why),
                           box=dict(st['box'], backend=bx['name'], requested=bx['requested'], reason=bx['reason']))
                out['occ'] = dict(on=subject_cpu.REJECT)
                out['dfx'] = STORE.dfx_state()
                out['gate'] = rawgate.api_state(st.get('gate'))
                out['phase'] = st.get('phase') or ''
                out['nn'] = STORE.nn_state()
                if u.path == '/api/folder':
                    # the frames analysed so far; with since=R only those whose output changed after rev R
                    since = q.get('since')
                    with STORE.lock:
                        if since is not None and since.isdigit():
                            frames = [st['fmap'][n] for n, r in st['frev'].items() if r > int(since) and n in st['fmap']]
                            if st['orev'] > int(since):
                                out['order'] = st['forder']
                        else:
                            since = None
                            frames = list(st['frames'])
                        out.update(files=[os.path.basename(p) for p in st['paths']], frames=frames,
                                   bursts=st['bursts'], rev=st['rev'], delta=since is not None)
                    if since is None:
                        STORE.open(d)
                return self.json(out)
            if u.path.startswith('/api/scale'):
                return self.get_scale(u.path, q)
            if u.path in ('/api/libview', '/api/libview/img'):
                return self.get_libview(u.path, q)
            if u.path == '/api/subject':
                return self.get_subject(q)
            if u.path == '/api/focusmap':
                return self.get_focusmap(q)
            if u.path == '/api/defocus':
                return self.get_defocus(q)
            if u.path == '/api/trackcands':
                return self.get_trackcands(q)
            if u.path == '/api/tracked':
                d = STORE.allowed(q.get('d'), want_dir=True)
                if not d:
                    return self.json(dict(error='not under a root'), 403)
                with TRACKED_LOCK:
                    return self.json(dict(dir=d, bursts=tracked_load().get(d) or {}))
            if u.path == '/api/ratetools':
                return self.json(RATES.tools())
            if u.path == '/api/ratings':
                d = STORE.allowed(q.get('d'), want_dir=True)
                if not d:
                    return self.json(dict(error='not under a root'), 403)
                return self.json(RATES.folder(d))
            if u.path == '/api/cull/folders':
                return self.json(dict(CULL.folders(), local=self.local()))
            if u.path == '/api/culls':
                d = STORE.allowed(q.get('d'), want_dir=True) if q.get('d') else None
                if q.get('d') and not d:
                    return self.json(dict(error='not under a root'), 403)
                return self.json(dict(files=CULL.culls(d)))
            if u.path == '/api/exif':
                p = STORE.allowed(q.get('p'))
                if not p:
                    return self.json(dict(error='not under a root'), 403)
                return self.json(EXIFS.get(sig(p), lambda: exif_fields(p)))
            if u.path in ('/api/thumb', '/api/prvw', '/api/full'):
                p = STORE.allowed(q.get('p'))
                if not p:
                    return self.send(403, 'not under a root', 'text/plain')
                s = sig(p)
                etag = '"%s"' % hashlib.sha1((s + u.path).encode()).hexdigest()[:16]   # stable across restarts
                if etag in (self.headers.get('If-None-Match') or ''):
                    self.send_response(304)
                    self.send_header('ETag', etag)
                    self.send_header('Cache-Control', 'private, max-age=86400')
                    return self.end_headers()
                if u.path == '/api/thumb':
                    body = THUMBS.get(s, lambda: thumb_bytes(p))
                elif u.path == '/api/prvw':
                    body = PRVWS.get(s, lambda: preview_bytes(p))
                else:
                    body = full_bytes(p)
                return self.send(200, body, 'image/jpeg', 'private, max-age=86400', etag)
            self.send(404, 'not found', 'text/plain')
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            traceback.print_exc()
            try:
                self.send(500, f'{type(e).__name__}: {e}', 'text/plain')
            except Exception:
                pass


    def cross_site(self):
        """-> an error message when a POST did not come from this viewer's own page: a JSON Content-Type is
        required (a cross-site page cannot send one without a CORS preflight, which this server never answers),
        and an Origin header, when the browser sends one, must name this server"""
        if (self.headers.get('Content-Type') or '').split(';')[0].strip().lower() != 'application/json':
            return 'Content-Type must be application/json'
        origin = self.headers.get('Origin')
        if origin and urlparse(origin).netloc.lower() != (self.headers.get('Host') or '').lower():
            return 'cross-origin request refused'
        return None

    def do_POST(self):
        try:
            err = self.cross_site()
            if err:
                return self.json(dict(error=err), 403)
            if urlparse(self.path).path in ('/api/cull', '/api/cull/pick', '/api/cull/forget'):
                return self.post_cull(urlparse(self.path).path)
            if urlparse(self.path).path in ('/api/root/pick', '/api/root/add'):
                return self.post_root(urlparse(self.path).path)
            if urlparse(self.path).path == '/api/cursor':
                return self.post_cursor()
            if urlparse(self.path).path == '/api/parts':
                return self.post_parts()
            if urlparse(self.path).path == '/api/occluder':
                return self.post_occluder()
            if urlparse(self.path).path == '/api/defocus_cue':
                return self.post_defocus_cue()
            if urlparse(self.path).path == '/api/nn':
                return self.post_nn()
            if urlparse(self.path).path == '/api/engine':
                return self.post_engine()
            if urlparse(self.path).path == '/api/ratetools':
                return self.post_ratetools()
            if urlparse(self.path).path in ('/api/track', '/api/track/apply'):
                return self.post_track(apply=urlparse(self.path).path == '/api/track/apply')
            if urlparse(self.path).path == '/api/track/undo':
                return self.post_track_undo()
            if urlparse(self.path).path.startswith('/api/scale/'):
                return self.post_scale(urlparse(self.path).path)
            if urlparse(self.path).path != '/api/rate':
                return self.send(404, 'not found', 'text/plain')
            n = self.clen(4096)
            if n is None:
                return
            try:
                q = json.loads(self.rfile.read(n) or b'{}')
            except ValueError:
                return self.json(dict(error='bad JSON'), 400)
            if not isinstance(q, dict):
                return self.json(dict(error='bad JSON'), 400)
            p = STORE.allowed(q.get('p'))
            if not p:
                return self.json(dict(error='bad path or rating'), 400)
            st = STORE.loaded(os.path.dirname(p))
            fr = ((st or {}).get('fmap') or {}).get(os.path.basename(p))
            rt = parse_rating(q, fr)
            if isinstance(rt, str):
                return self.json(dict(error='bad path or rating: ' + rt), 400)
            row = RATES.add(p, *rt, q.get('shown'), rate_snapshot(fr, STORE.view_row(STORE.cache.get(sig(p))), q),
                            SCALE.record(p, fr, not q.get('shown')))
            return self.json(dict(ok=True, file=os.path.basename(p), rating=row['rating'], grade=row['grade'],
                                  tags=[t for t in row['tags'].split(';') if t],
                                  focus=[int(row['focus_x']), int(row['focus_y'])] if row['focus_x'] != '' else None))
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            traceback.print_exc()
            try:
                self.json(dict(error=f'{type(e).__name__}: {e}'), 500)
            except Exception:
                pass

    def get_subject(self, q):
        """GET /api/subject?p=FILE: every computed subject source of the frame: its mask outline (segments
        [x0, y0, x1, y1] in image pixels along the packed mask's cell edges), subject box, confidence, box offset
        the Subject mode's sharpest zone (x0, y0, x1, y1 in image pixels) and the tiles it rejected because
        something else crosses the subject (rej: rectangles [x0, y0, x1, y1] in image pixels; nrej / nmeas: the
        rejected and measured tile counts over the 16 grids)"""
        from field import subject_cpu
        p = STORE.allowed(q.get('p'))
        if not p:
            return self.json(dict(error='not under a root'), 403)
        r = STORE.view_row(STORE.cache.get(sig(p)))
        if r is None or 'error' in r:
            return self.json(dict(file=os.path.basename(p), sources={}))
        out, masks = {}, r.get('masks') or {}
        for x in SOURCES:
            c, m = focus_abs.src_cols(x), focus_abs.sm_cols(x)
            conf = fnum(r.get(c['fa_s_conf']))
            if not math.isfinite(conf):
                continue
            z = parse_box(r.get(m['sm_zone']) or '')
            out[x] = dict(conf=conf, box=parse_box(r.get(c['subj_box']) or ''), off=jsonable(fnum(r.get(c['fa_s_off']))),
                          zone=z, outline=subject_cpu.mask_outline(masks.get(x, '')),
                          rej=[b for b in (parse_box(v) for v in str(r.get(m['sm_rej']) or '').split(';')) if b]
                          if subject_cpu.REJECT else [],        # occluder rejection off: nothing to hatch, even on
                          nrej=jsonable(fnum(r.get(m['sm_tiles_rej']))) if subject_cpu.REJECT else 0,   # old rows
                          nmeas=jsonable(fnum(r.get(m['sm_tiles_meas']))),
                          fallback=int(fnum(r.get('hs_fallback')) == 1) if x == 'hybrid' else 0,
                          current=det_complete(r, STORE.det_mode, x))
        return self.json(dict(file=os.path.basename(p), sources=out))

    def get_focusmap(self, q):
        """GET /api/focusmap?p=FILE[&chunk=PX]: the whole-frame focus map of one frame (field/focusmap.py): the
        library p of every chunk of the full-size JPEG, and the summary against the AF box and the subject
        boxes. Display only: computed on demand, kept in a small in-memory LRU, never written to a row"""
        p = STORE.allowed(q.get('p'))
        if not p:
            return self.json(dict(error='not under a root'), 403)
        try:
            from field import focusmap
        except Exception as e:                      # a broken module must not take the viewer down
            return self.json(dict(error=f'focus map unavailable ({type(e).__name__}: {e})'), 503)
        try:
            chunk = int(q.get('chunk') or focusmap.CHUNK)
        except ValueError:
            chunk = focusmap.CHUNK
        chunk = min(2048, max(256, chunk))
        r = STORE.view_row(STORE.cache.get(sig(p))) or {}
        iso = fnum(r.get('iso'))
        iso = iso if math.isfinite(iso) else None   # in the key: a map made before the frame's row existed (no ISO) is redone
        try:
            fm = FOCUSMAPS.get((sig(p), chunk, iso), lambda: focusmap.compute(full_bytes(p), iso, chunk))
        except Exception as e:
            return self.json(dict(error=f'focus map failed ({type(e).__name__}: {e})'), 500)
        af = parse_box(r.get('mbox') or '') or parse_box(r.get('af_boxes') or '')
        subs = {x: parse_box(r.get(focus_abs.src_cols(x)['subj_box']) or '') for x in SOURCES}
        out = focusmap.as_json(fm, focusmap.features(fm, af, {x: b for x, b in subs.items() if b}))
        out.update(file=os.path.basename(p), af=af, subjects={x: b for x, b in subs.items() if b},
                   sharp_p=focusmap.SHARP_P)
        return self.json(out)

    def get_defocus(self, q):
        """GET /api/defocus?p=FILE: the Defocus map layer of one frame (field/defocusview.py): the Defocus Map of the
        AF box plus a margin as a colour PNG (data URL; clear where there is no evidence) and the sigma grid, and
        the thin-lens inputs of the mm readout with the Lens Floor of the frame's setting (field/lensfloor.py,
        calibrated from the folder on the first request of a setting). Display only: never written to a row"""
        p = STORE.allowed(q.get('p'))
        if not p:
            return self.json(dict(error='not under a root'), 403)
        try:
            from field import defocus, defocusview
        except Exception as e:                      # a broken module must not take the viewer down
            return self.json(dict(error=f'Defocus map unavailable ({type(e).__name__}: {e})'), 503)
        d, name = os.path.dirname(p), os.path.basename(p)
        st = STORE.folders.get(d) or {}
        fr = dict((st.get('fmap') or {}).get(name) or {})
        r = STORE.view_row(STORE.cache.get(sig(p))) or {}
        box = parse_box(r.get('mbox') or '') or parse_box(r.get('af_boxes') or fr.get('af_boxes') or '')
        out = dict(file=name, af=box)
        if box is None:
            return self.json(dict(out, error='no AF box in this frame'))
        try:
            lay = DEFOCUSVIEWS.get((sig(p), tuple(box)), lambda: self._defocus_layer(p, box))
        except Exception as e:
            traceback.print_exc()
            return self.json(dict(out, error=f'Defocus map failed ({type(e).__name__}: {e})'), 500)
        if 'error' in lay:
            return self.json(dict(out, **lay))
        out.update({k: v for k, v in lay.items() if k not in ('png', 'sigma')})
        out['png'] = 'data:image/png;base64,' + base64.b64encode(lay['png']).decode('ascii')
        out['sigma'] = base64.b64encode(lay['sigma']).decode('ascii')
        pitch, psrc = SCALE.pitch(p, fr or r)
        ent, why = lensfloor.lookup(fr or r)
        if ent is None and lensfloor.calib_path() is not None and fr:
            ent, why = self._lens_floor(d, st, fr)
        airy = lensfloor.airy_px(fr.get('fnum') or r.get('fnum'), pitch)
        out['floor'] = dict(key=lensfloor.key(fr or r), airy_px=jsonable(round(airy, 4)) if math.isfinite(airy) else None,
                            pitch_um=round(pitch, 4), pitch_src=psrc)
        if ent is None:
            out['floor'].update(state='none', why=why)
            out['mm'], out['mm_why'] = None, why
        else:
            out['floor'].update(state='ok', floor_px=ent['floor_px'], n=ent['n'], median_px=ent.get('median_px'),
                                folders=ent.get('folders'))
            mm, why = defocusview.mm_params(fr or r, ent['floor_px'], pitch)
            out['mm'], out['mm_why'] = mm, (None if mm else why)
            if mm and out.get('box_p50') is not None:
                out['box_mm'] = round(float(defocus.to_mm(out['box_p50'], mm['floor_px'], mm['f_mm'], mm['n'],
                                                          mm['s_mm'], mm['pitch_mm'])), 1)
        return self.json(out)

    def _defocus_layer(self, p, box):
        """the Defocus map layer of p (defocusview.compute), from <state>/defocus_view when it is there"""
        from field import defocusview
        k = hashlib.sha1(f'{DV_V}:{sig(p)}:{",".join(f"{v:.1f}" for v in box)}'.encode()).hexdigest()[:20]
        dd = os.path.join(CACHE_DIR, 'defocus_view')
        fp = os.path.join(dd, k + '.json')
        try:
            with open(fp, encoding='utf-8') as f:
                lay = json.load(f)
            lay['png'], lay['sigma'] = base64.b64decode(lay['png']), base64.b64decode(lay['sigma'])
            return lay
        except (OSError, ValueError, KeyError):
            pass
        lay = defocusview.compute(full_bytes(p), box)
        if 'error' in lay:
            return lay
        try:
            os.makedirs(dd, exist_ok=True)
            tmp = f'{fp}.tmp{os.getpid()}.{threading.get_ident()}'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(dict(lay, png=base64.b64encode(lay['png']).decode('ascii'),
                               sigma=base64.b64encode(lay['sigma']).decode('ascii')), f)
            os.replace(tmp, fp)
            fs = sorted((e.stat().st_mtime, e.path) for e in os.scandir(dd) if e.name.endswith('.json'))
            for _, x in fs[:max(0, len(fs) - DV_FILES)]:
                os.remove(x)
        except OSError:
            pass
        return lay

    def _lens_floor(self, d, st, fr):
        """calibrate the Lens Floor of fr's setting from the folder's frames that the analysis rates sharp with one
        AF box (their measured boxes) -> (entry, None) or (None, why there is no floor)"""
        from concurrent.futures import ThreadPoolExecutor
        k = lensfloor.key(fr)
        cands = []
        for f in (st.get('frames') or []):
            if f.get('band') != 'sharp' or f.get('af_mode') != 'single' or lensfloor.key(f) != k:
                continue
            pth = os.path.join(d, f['file'])
            row = STORE.cache.get(sig(pth)) or {}
            b = parse_box(row.get('mbox') or '') or parse_box(f.get('af_boxes') or '')
            if b:
                cands.append((pth, b, f.get('fnum')))
        if st.get('state') == 'running' and len(cands) < lensfloor.CAL_MIN:
            return None, 'no Lens Floor for this setting yet: the analysis pass is still running'
        with ThreadPoolExecutor(4) as ex:
            ent = lensfloor.calibrate(k, cands, ex.map, d)
        if ent is not None and ent.get('state') == 'ok':
            print(f'{d}: Lens Floor {k}: {ent["floor_px"]:.3f} px from {ent["n"]} frames (Airy '
                  f'{ent.get("airy_px")} px), {ent["ms"] / 1e3:.1f} s', file=sys.stderr)
        return lensfloor.lookup(fr)

    def get_trackcands(self, q):
        """GET /api/trackcands?p=FILE: numbered subject candidates on one frame, for seeding the burst tracker
        (the page draws them; a click on one starts POST /api/track with its box). Candidates: the frame's
        subject boxes per source (Camera always; YOLO and Hybrid only with neural networks on) and, with neural
        networks on, the whole-frame YOLO detections of a 1/4-scale decode. Boxes in image pixels. Display
        only: nothing is stored"""
        p = STORE.allowed(q.get('p'))
        if not p:
            return self.json(dict(error='not under a root'), 403)
        nn = track_nn()
        r = STORE.view_row(STORE.cache.get(sig(p))) or {}
        cands = []

        def add(src, box, conf=None, cls=''):
            if not box or any(track_iou(c['box'], box) > 0.7 for c in cands):
                return
            cands.append(dict(id=len(cands) + 1, src=src, box=[int(round(v)) for v in box],
                              conf=None if conf is None or not math.isfinite(float(conf)) else round(float(conf), 3),
                              cls=cls))
        for x in SOURCES:
            if x != 'camera' and not nn:
                continue
            add(x, parse_box(r.get(focus_abs.src_cols(x)['subj_box']) or ''), fnum(r.get(focus_abs.src_cols(x)['fa_s_conf'])))
        err = ''
        if nn:
            try:
                from field import subject
                if subject.available():
                    rgb = tjdec.decode(full_bytes(p), None, scale=4, gray=False)
                    with TRACK_LOCK:
                        dets = subject.detect(rgb, 1280)
                    for d in dets:
                        add('detector', [v * 4 for v in d['box']], d['conf'], subject.COCO[d['cls']])
            except Exception as e:                  # the stored boxes still serve as candidates
                err = f'detector: {type(e).__name__}: {e}'
        return self.json(dict(file=os.path.basename(p), nn=nn, candidates=cands, error=err))

    def post_track(self, apply=False):
        """POST /api/track {p, box: [x0, y0, x1, y1] image px, tracker}: follow the subject in box on frame p
        through the frame's burst, forward and backward (field/track.py; tracker 'combined': YOLO association
        with the classic NCC fallback, 'classic': NCC alone, 'crawl': the Crawl Tracker, 'nano': the Nano Tracker; default combined with
        neural networks on, classic with them off), and measure the sharpness of the tracked box on every frame
        (track.measure: the library's box p and the merged P(sharp) with its band), next to the stored AF-box
        result. Display only: kept in a small in-memory LRU, never written to a row, a band or a cache.
        POST /api/track/apply (same body): the same track (from the LRU when it is there), then its band overlay
        (tracked_overlay) is kept for the burst in tracked.json, replacing any earlier one; the reply adds
        applied. The page then shows the burst's bands, P(sharp) and Burst Ranking from the tracked subject,
        marked as tracked, until POST /api/track/undo"""
        n = self.clen(4096)
        if n is None:
            return
        try:
            q = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self.json(dict(error='bad JSON'), 400)
        if not isinstance(q, dict):
            return self.json(dict(error='bad JSON'), 400)
        p = STORE.allowed(q.get('p'))
        if not p:
            return self.json(dict(error='not under a root'), 403)
        try:
            box = [float(v) for v in q.get('box')]
            if len(box) != 4 or not all(math.isfinite(v) for v in box):
                raise ValueError
        except (TypeError, ValueError):
            return self.json(dict(error='box must be [x0, y0, x1, y1]'), 400)
        box = [min(box[0], box[2]), min(box[1], box[3]), max(box[0], box[2]), max(box[1], box[3])]
        if box[2] - box[0] < 32 or box[3] - box[1] < 32:
            return self.json(dict(error='the box is under 32 px a side'), 400)
        try:
            from field import track
        except Exception as e:                      # a broken module must not take the viewer down
            return self.json(dict(error=f'tracker unavailable ({type(e).__name__}: {e})'), 503)
        if not track.available():
            return self.json(dict(error=f'tracker unavailable ({track.status()})'), 503)
        d, name = os.path.dirname(p), os.path.basename(p)
        st = STORE.loaded(d) or {}
        frames = st.get('frames') or []
        fmap = st.get('fmap') or {}
        fr = fmap.get(name) or {}
        b = fr.get('burst')
        names = [f['file'] for f in frames if b is not None and f.get('burst') == b] or [name]
        if name not in names:
            names = [name]
        nn = track_nn()
        want = q.get('tracker')
        if want is not None and want not in track.TRACKERS:
            return self.json(dict(error=f'tracker must be one of {", ".join(track.TRACKERS)}'), 400)
        tracker, note = track_pick(track, want, nn)
        paths = [os.path.join(d, x) for x in names]
        key = (tuple(sig(x) for x in paths), tuple(int(round(v)) for v in box), nn, tracker, track.VERSION)
        try:
            with TRACK_LOCK:
                out = track_burst(track, key, paths, names, names.index(name), box, nn, fmap, tracker)
        except track.Unavailable as e:
            return self.json(dict(error=f'tracker unavailable ({e})'), 503)
        except Exception as e:
            traceback.print_exc()
            return self.json(dict(error=f'tracking failed ({type(e).__name__}: {e})'), 500)
        out['burst'] = b
        out['trackers'] = track.trackers(nn)
        if note:
            out['note'] = note
        if apply:
            if b is None:
                return self.json(dict(error='the frame has no burst yet'), 409)
            ov = tracked_overlay(out, b)
            with TRACKED_LOCK:
                t = tracked_load()
                t.setdefault(d, {})[str(b)] = ov
                tracked_save(t)
            out['applied'] = ov
        return self.json(out)

    def post_track_undo(self):
        """POST /api/track/undo {d, burst}: drop the track applied to burst of folder d (tracked.json); the page
        shows the burst's own bands again -> {ok, dir, burst, undone}"""
        n = self.clen(4096)
        if n is None:
            return
        try:
            q = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self.json(dict(error='bad JSON'), 400)
        if not isinstance(q, dict):
            return self.json(dict(error='bad JSON'), 400)
        d = STORE.allowed(q.get('d'), want_dir=True)
        if not d:
            return self.json(dict(error='not under a root'), 403)
        b = str(q.get('burst'))
        with TRACKED_LOCK:
            t = tracked_load()
            got = (t.get(d) or {}).pop(b, None) is not None
            if got:
                if not t.get(d):
                    t.pop(d, None)
                tracked_save(t)
        return self.json(dict(ok=True, dir=d, burst=b, undone=got))

    def get_libview(self, path, q):
        """GET /api/libview?p=FILE&blind=0|1[&mode=subject|afsub&src=SOURCE]: what the C++ sharpness library
        sees in the frame's AF box (a multi-point frame: its in-focus points' bounding box), in Subject mode on
        source SOURCE's subject mask, or in AF+Subject mode on the part of that mask near the AF box (JSON; the
        layers by URL). When the asked mode has nothing to show, the next one that has is used, and the reply
        says so: mode (the one shown), asked, fallback {to, why}. Subject: then the AF box. AF box: then the
        subject. AF+Subject: the AF box when the source found no subject, else the subject. Last, for every mode:
        the square at the image centre (mode centre), so the view is never empty while the library can run.
        dec=raw (either path): measure the RAW's grey crop instead of the embedded JPEG's (field/rawcrop.py);
        when the RAW cannot be decoded (not a CR3, no rawpy) the reply says so instead of falling back to the JPEG.
        Every reply with a view (scores shown) carries merged: the headline score, the merged model's P(sharp) of
        the frame's AF box (JPEG and RAW features, field/merged.py; the JPEG-only J5 below ISO 1600 or without a
        RAW, with merged.why), the same in both decodes; merged_why says why it is None. score stays the
        library's own p on the decode shown.
        GET /api/libview/img?p=FILE&l=LAYER&k=KEY[&mode=subject|afsub&src=SOURCE][&dec=raw]: one layer as PNG of
        exactly that mode (the reply's URLs name the mode shown) (field/libview.py). With dec=raw, l=denoise is the
        display-only denoised RAW panel of the same region (field/denoise.py); the JSON reply then carries
        denoise: {label} with its URL in urls, or {why} when the library has no denoiser."""
        t0 = time.perf_counter()
        p = STORE.allowed(q.get('p'))
        if not p:
            return self.json(dict(error='not under a root'), 403)
        asked = q.get('mode') if q.get('mode') in ('subject', 'afsub', 'centre') else 'box'
        src = q.get('src') if asked in ('subject', 'afsub') else (q.get('src') or None)
        if asked in ('subject', 'afsub') and src not in SOURCES or src is not None and src not in SOURCES:
            return self.json(dict(error='unknown source'), 400)
        if src in NN_SOURCES and STORE.nn_hide:     # YOLO / Hybrid hidden (Neural networks off, --detector off)
            if asked == 'box':
                src = None
            else:
                why = f"{SRC_NAME[src]} is not available: {STORE.src_why.get(src) or 'neural networks are off'}"
                if path == '/api/libview/img':
                    return self.send(404, why, 'text/plain')
                return self.json(dict(unavailable=why, asked=asked, backend=STORE.box['name']))
        s = sig(p)
        key = libview.key_of(s)
        if path == '/api/libview/img':
            if q.get('l') not in libview.LAYERS + (('denoise',) if q.get('dec') == 'raw' else ()):
                return self.send(400, 'unknown layer', 'text/plain')
            if q.get('k') != key:
                return self.send(404, 'the file changed; reload the view', 'text/plain')
        row = STORE.view_row(STORE.cache.get(s))
        backend = (row or {}).get('box_backend') or ('numpy' if row else STORE.box['name'])
        if path == '/api/libview' and q.get('blind') == '1':
            # the layers and features hint at the band, so the view stays closed while scores are hidden
            return self.json(dict(unavailable='hidden while scores are hidden (blind rating)', blind=True,
                                  backend=backend))
        if row is None or 'error' in row:
            msg = 'not analysed yet' if row is None else 'the analysis could not read this frame'
            return self.json(dict(unavailable=msg, backend=backend, retry=row is None))
        raw = p if q.get('dec') == 'raw' else None
        if raw:
            ok, why = rawcrop.available()
            why = ('RAW decode: this file is not a CR3' if not p.lower().endswith('.cr3')
                   else None if ok else 'RAW decode: ' + why)
            if why:
                if path == '/api/libview/img':
                    return self.send(404, why, 'text/plain')
                mg, mg_why = self.merged_of(p, s, row)      # the headline does not need the RAW view
                return self.json(dict(unavailable=why, backend=backend, dec='raw', merged=mg, merged_why=mg_why))
        mk = libview.key_of((row.get('masks') or {}).get(src, '')) if src else ''
        make = {'box': lambda: libview.analyse(row, full_bytes(p), raw=raw),   # one cache entry per frame, mode,
                'subject': lambda: libview.analyse_subject(row, full_bytes(p), src, raw=raw),   # mask and decode
                'afsub': lambda: libview.analyse_subject(row, full_bytes(p), src, afsub=True, raw=raw),
                'centre': lambda: libview.analyse(row, full_bytes(p), centre=True, raw=raw)}
        if path == '/api/libview/img' or asked == 'centre':
            chain = [asked]                 # the layers of the mode the JSON reply named, never a fallback
        elif asked == 'box':
            chain = ['box', 'subject'] if src else ['box']
        elif asked == 'subject':
            chain = ['subject', 'box']
        else:
            chain = ['afsub', 'subject', 'box'] if (row.get('masks') or {}).get(src) else ['afsub', 'box', 'subject']
        if path != '/api/libview/img' and asked != 'centre':
            chain.append('centre')          # last: the image centre, so the view is never empty
        res = first = None
        for m in chain:
            try:
                ck = s if m == 'box' else f'{s}|centre' if m == 'centre' else f'{s}|{m}|{src}|{mk}'
                res, cached = LIBVIEW.get(ck + ('|raw' if raw else '') + ('' if subject_cpu.REJECT else '|norej'), make[m])
                break
            except libview.Unavailable as e:
                first = first or e
        if res is None:
            if path == '/api/libview/img':
                return self.send(404, str(first), 'text/plain')
            return self.json(dict(unavailable=str(first), backend=backend, asked=asked,
                                  library=libview.library_status()[0]))
        if path == '/api/libview/img':
            if q['l'] == 'denoise':
                try:
                    return self.send(200, denoise.render(res, p), 'image/png', 'private, max-age=3600')
                except denoise.Unavailable as e:
                    return self.send(404, f'denoised panel: {e}', 'text/plain')
            return self.send(200, libview.render_layer(res, q['l']), 'image/png', 'private, max-age=3600')
        out = libview.info(res, q.get('blind') == '1')
        if not out.get('blind'):
            out['merged'], out['merged_why'] = self.merged_of(p, s, row)
        ms = '' if m == 'box' else '&mode=centre' if m == 'centre' else f'&mode={m}&src={src}'
        ms += '&dec=raw' if raw else ''
        out.update(file=os.path.basename(p), key=key, backend=backend, cached=cached, asked=asked,
                   urls={n: f'/api/libview/img?p={quote(p)}&l={n}&k={key}{ms}' for n in libview.LAYERS}, mode=m,
                   src=src if m in ('subject', 'afsub') else None)
        if raw and not out.get('blind'):
            if denoise.available():
                out['urls']['denoise'] = f'/api/libview/img?p={quote(p)}&l=denoise&k={key}{ms}'
                out['denoise'] = dict(label=denoise.LABEL, ms=res.get('denoise_ms'))
            else:
                out['denoise'] = dict(label=denoise.LABEL, why=denoise.reason)
        if m != asked:
            out['fallback'] = dict(to=m, why=str(first))
        out['ms'] = dict(out['ms'], server=round(1e3 * (time.perf_counter() - t0), 1))
        return self.json(out)

    def merged_of(self, p, s, row):
        """(the library view's headline score, field/libview.merged_view, or None; why it is None): the merged
        model's P(sharp) of the frame's AF box from its scored row (the JPEG features and the burst focus score)
        and the RAW features the analysis pass stored (field/rawgate.py), else computed once per frame when the
        noise gate is on and cached; the same in both decode modes and, for cpp rows, equal to the stored mg_p"""
        st = STORE.folders.get(os.path.dirname(p)) or {}
        fr = (st.get('fmap') or {}).get(os.path.basename(p))
        if not fr:
            return None, 'the frame is not scored yet'
        if fr.get('af_mode') != 'single':
            return None, 'the merged model scores the AF box of single-box frames'

        rawf, why = rawgate.stored(row)
        if not (rawf or why):
            # a row the analysis pass did not gate (another box backend): the noise gate decides, and a computed
            # set of RAW features is cached per frame
            def make():
                f, w = libview.raw_for_view(p, row)
                return f if f else dict(error=w)
            got, _ = RAWFEAT.get(s, make)
            rawf, why = (None, got['error']) if 'error' in got else (got, None)
        m = libview.merged_view(fr, row, rawf, why)
        return (libview.clean(m), None) if m else (None, 'the frame has no library p (no AF-box features)')

    def get_scale(self, path, q):
        """GET /api/scale?p=FILE&s=SIZE&blind=0|1: the blur-scale panel for a frame;
        GET /api/scale/swatch?ref=REF&s=SIZE&d=DIAMETER[&n=FILE]: one swatch PNG (REF = a frame path or
        pattern:NAME; FILE: the frame on screen, whose noise the swatch gets);
        GET /api/scale/config: the reference source, pattern and reference noise"""
        if path == '/api/scale/config':
            return self.json({k: v for k, v in SCALE.settings().items() if k in ('source', 'pattern', 'noise')})
        try:
            size = int(q.get('s') or 96)
        except ValueError:
            size = 0
        if not 32 <= size <= 256:
            return self.json(dict(error='bad size'), 400)
        if path == '/api/scale':
            p = STORE.allowed(q.get('p'))
            if not p:
                return self.json(dict(error='not under a root'), 403)
            return self.json(SCALE.info(p, q.get('blind') == '1', size))
        if path != '/api/scale/swatch':
            return self.send(404, 'not found', 'text/plain')
        ref = q.get('ref') or ''
        if ref.startswith('pattern:'):
            if ref[8:] not in blurscale.PATTERN_NAMES:
                return self.send(400, 'unknown pattern', 'text/plain')
        elif not STORE.allowed(ref):
            return self.send(403, 'not under a root', 'text/plain')
        try:
            dia = float(q.get('d'))
        except (TypeError, ValueError):
            dia = -1.0
        if not 0 <= dia <= 2 * blurscale.PAD - 4:
            return self.send(400, 'bad blur diameter', 'text/plain')
        tgt = STORE.allowed(q.get('n')) if q.get('n') else None
        if q.get('n') and not tgt:
            return self.send(403, 'not under a root', 'text/plain')
        try:
            body = SCALE.swatch(ref if ref.startswith('pattern:') else STORE.allowed(ref), size, dia, tgt)
        except LookupError as e:
            return self.send(404, str(e), 'text/plain')
        return self.send(200, body, 'image/png', 'private, max-age=3600')

    def post_scale(self, path):
        """POST /api/scale/ref {d, p, cur}: use frame p as the blur reference of its burst (p '' or null: back to
        automatic for the burst of frame cur);
        POST /api/scale/config {source: auto|pattern, pattern, noise: matched|clean}: reference source, pattern and
        reference noise (config.json)"""
        n = self.clen(4096)
        if n is None:
            return
        try:
            q = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self.json(dict(error='bad JSON'), 400)
        if not isinstance(q, dict):
            return self.json(dict(error='bad JSON'), 400)
        if path == '/api/scale/ref':
            d = STORE.allowed(q.get('d'), want_dir=True)
            p = STORE.allowed(q.get('p')) if q.get('p') else None
            cur = STORE.allowed(q.get('cur')) if q.get('cur') else None
            if not d or (q.get('p') and (not p or os.path.dirname(p) != d)) or (not p and (not cur or os.path.dirname(cur) != d)):
                return self.json(dict(error='bad folder or frame'), 400)
            ov = dict(SCALE.settings()['override'])
            fmap = STORE.loaded(d).get('fmap') or {}
            old = SCALE.pin_for(ov, d, fmap, os.path.basename(p or cur))     # this burst's earlier choice goes
            pins = [x for x in SCALE.pins(ov, d) if x != old and x != p] + ([p] if p else [])
            if pins:
                ov[d] = pins
            else:
                ov.pop(d, None)
            SCALE.save(blur_ref=ov)
            return self.json(dict(ok=True, ref=os.path.basename(p) if p else None))
        if path == '/api/scale/config':
            src, pat, nz = q.get('source'), q.get('pattern'), q.get('noise')
            if src not in (None, 'auto', 'pattern') or (pat is not None and pat not in blurscale.PATTERN_NAMES) \
                    or nz not in (None, 'matched', 'clean'):
                return self.json(dict(error='bad source, pattern or noise'), 400)
            kw = {}
            if src:
                kw['blur_source'] = src
            if pat:
                kw['blur_pattern'] = pat
            if nz:
                kw['blur_noise'] = nz
            SCALE.save(**kw)
            return self.json(dict(ok=True, **{k: v for k, v in SCALE.settings().items() if k in ('source', 'pattern', 'noise')}))
        return self.send(404, 'not found', 'text/plain')

    def post_cursor(self):
        """POST /api/cursor {d, file}: the page shows frame `file` of folder d; the detector pass continues there"""
        n = self.clen(4096)
        if n is None:
            return
        try:
            q = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self.json(dict(error='bad JSON'), 400)
        d = STORE.allowed(q.get('d'), want_dir=True) if isinstance(q, dict) else None
        if not d or not isinstance(q.get('file'), str):
            return self.json(dict(error='bad folder or file'), 400)
        STORE.set_cursor(d, os.path.basename(q['file']))
        return self.json(dict(ok=True))

    def post_parts(self):
        """POST /api/parts {on}: switch the experimental subject-parts stage on or off"""
        n = self.clen(4096)
        if n is None:
            return
        try:
            q = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self.json(dict(error='bad JSON'), 400)
        if not isinstance(q, dict) or not isinstance(q.get('on'), bool):
            return self.json(dict(error='on must be true or false'), 400)
        if q['on'] and not STORE.parts_can:
            return self.json(dict(error='subject parts cannot run in this viewer: ' + STORE.parts_why), 409)
        STORE.set_parts(q['on'])
        return self.json(dict(ok=True, on=STORE.parts_on, can=STORE.parts_can, why=STORE.parts_why))

    def post_ratetools(self):
        """POST /api/ratetools {on}: switch the Rating tools setting of the page on or off (config.json
        rating_tools). Display only: the ratings file and POST /api/rate are left as they are"""
        n = self.clen(4096)
        if n is None:
            return
        try:
            q = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self.json(dict(error='bad JSON'), 400)
        if not isinstance(q, dict) or not isinstance(q.get('on'), bool):
            return self.json(dict(error='on must be true or false'), 400)
        update_config(rating_tools=q['on'])
        return self.json(dict(ok=True, **RATES.tools()))

    def post_defocus_cue(self):
        """POST /api/defocus_cue {on}: switch the Defocus Cue of the Camera finder on or off"""
        n = self.clen(4096)
        if n is None:
            return
        try:
            q = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self.json(dict(error='bad JSON'), 400)
        if not isinstance(q, dict) or not isinstance(q.get('on'), bool):
            return self.json(dict(error='on must be true or false'), 400)
        STORE.set_dfx(q['on'])
        return self.json(dict(ok=True, **STORE.dfx_state()))

    def post_occluder(self):
        """POST /api/occluder {on}: switch the experimental occluder tile rejection of the Subject mode on or off"""
        n = self.clen(4096)
        if n is None:
            return
        try:
            q = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self.json(dict(error='bad JSON'), 400)
        if not isinstance(q, dict) or not isinstance(q.get('on'), bool):
            return self.json(dict(error='on must be true or false'), 400)
        STORE.set_occ(q['on'])
        return self.json(dict(ok=True, on=subject_cpu.REJECT))

    def post_engine(self):
        """POST /api/engine {id, value}: choose a model or backend (Store.set_engine); 409 when it cannot run here
        or an environment variable forces the setting"""
        n = self.clen(4096)
        if n is None:
            return
        try:
            q = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self.json(dict(error='bad JSON'), 400)
        if not isinstance(q, dict) or not isinstance(q.get('id'), str):
            return self.json(dict(error='id and value are required'), 400)
        err, code = STORE.set_engine(q['id'], q.get('value'))
        if err:
            return self.json(dict(error=err, **STORE.engines_state()), code)
        return self.json(dict(ok=True, **STORE.engines_state()))

    def post_nn(self):
        """POST /api/nn {on}: switch the Neural networks setting on or off (Store.set_nn); 409 when the detector
        is turned off by --detector off / R52_DETECTOR=off / R52_SUBJECT=0 (the setting is saved all the same)"""
        n = self.clen(4096)
        if n is None:
            return
        try:
            q = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self.json(dict(error='bad JSON'), 400)
        if not isinstance(q, dict) or not isinstance(q.get('on'), bool):
            return self.json(dict(error='on must be true or false'), 400)
        STORE.set_nn(q['on'])
        if q['on'] and STORE.nn_forced:
            return self.json(dict(error=f'the detector is turned off ({STORE.nn_forced}), which wins over the '
                                        'setting', **STORE.nn_state()), 409)
        return self.json(dict(ok=True, **STORE.nn_state()))

    def local(self):
        """the request comes from this computer (a loopback address)"""
        a = self.client_address[0]
        return a == '::1' or a.startswith('127.') or a.startswith('::ffff:127.')

    def post_root(self, path):
        """POST /api/root/pick {}: show the folder dialog on this computer and browse the chosen folder;
        POST /api/root/add {root}: browse a folder typed by hand (when no dialog program works).
        Only for a browser on this computer: a root makes every CR3/JPG under it readable."""
        if not self.local():
            return self.json(dict(error='folders can be opened only from a browser on the viewer\'s computer'), 403)
        n = self.clen(8192)
        if n is None:
            return
        try:
            q = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self.json(dict(error='bad JSON'), 400)
        if not isinstance(q, dict):
            return self.json(dict(error='bad JSON'), 400)
        if path == '/api/root/pick':
            if not PICK_LOCK.acquire(blocking=False):
                return self.json(dict(error='a folder dialog is already open'), 409)
            try:
                start = q.get('start') if isinstance(q.get('start'), str) else None
                p = pick_folder(STORE.allowed(start, want_dir=True) or (STORE.roots or [os.path.expanduser('~')])[0])
            finally:
                PICK_LOCK.release()
            if p is None:
                return self.json(dict(error='no folder dialog on this computer (install zenity or kdialog, '
                                            'or Python\'s tkinter); type the path instead'), 501)
            if not p:
                return self.json(dict(ok=False, cancelled=True))
        else:
            p = q.get('root')
        if not isinstance(p, str) or not p or '\0' in p:
            return self.json(dict(error='no folder given'), 400)
        p = os.path.expanduser(p.strip())
        if not os.path.isabs(p):
            return self.json(dict(error='the folder must be an absolute path'), 400)
        if not os.path.isdir(p):
            return self.json(dict(error=f'not a folder: {p}'), 404)
        rp = os.path.realpath(p)
        with CULL.lock:
            if rp not in CULL.src_roots:
                CULL.src_roots.append(rp)       # copy folders inside it are refused from now on (raws are read-only)
        ap = STORE.add_root(p)
        with CONFIG_LOCK:
            c = load_config()
            old = c.get('roots_recent') if isinstance(c.get('roots_recent'), list) else []
            c['roots_recent'] = [ap] + [r for r in old if r != ap][:RECENT_ROOTS - 1]
            save_config(c)
        return self.json(dict(ok=True, root=ap, roots=STORE.roots, open=STORE.first_frames(ap) or ap))

    def post_cull(self, path):
        """POST /api/cull {path, dest, new, near} or {path, last: true}: copy one loaded frame into a folder of the
        list, a new folder (only from this computer) or the last used folder;
        POST /api/cull/pick {start}: show the folder dialog on this computer, -> {path} (nothing is copied yet);
        POST /api/cull/forget {dest}: drop a folder from the list (the folder itself is left alone)"""
        n = self.clen(8192)
        if n is None:
            return
        try:
            q = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self.json(dict(error='bad JSON'), 400)
        if not isinstance(q, dict):
            return self.json(dict(error='bad JSON'), 400)
        try:
            if path == '/api/cull/forget':
                return self.json(dict(CULL.forget(q.get('dest')), ok=True))
            if path == '/api/cull/pick' or q.get('new'):
                # a folder outside the list can be anywhere on this computer: only its own browser may name one
                if not self.local():
                    return self.json(dict(error='new copy folders can be chosen only from a browser on the '
                                                'viewer\'s computer'), 403)
            if path == '/api/cull/pick':
                if not PICK_LOCK.acquire(blocking=False):
                    return self.json(dict(error='a folder dialog is already open'), 409)
                try:
                    start = q.get('start') if isinstance(q.get('start'), str) and os.path.isabs(q['start']) else None
                    p = pick_folder(start or os.path.dirname(CULL.last() or '') or None)
                finally:
                    PICK_LOCK.release()
                if p is None:
                    return self.json(dict(error='no folder dialog on this computer (install zenity or kdialog, '
                                                'or Python\'s tkinter); type the path instead'), 501)
                return self.json(dict(ok=bool(p), cancelled=not p, path=p or None))
            src = q.get('path')
            ap = os.path.abspath(src) if isinstance(src, str) and src and '\0' not in src and os.path.isabs(src) else None
            d = STORE.allowed(os.path.dirname(ap), want_dir=True) if ap else None
            st = STORE.loaded(d) if d else None
            # only a frame of a folder the viewer has loaded, matched exactly against its file list
            if not st or ap not in st['paths']:
                return self.json(dict(error='path is not a frame of a loaded folder'), 403)
            near = q.get('near') if isinstance(q.get('near'), str) else None
            return self.json(dict(CULL.copy(ap, q.get('dest'), bool(q.get('new')), near, bool(q.get('last'))), ok=True))
        except CullError as e:
            return self.json(dict(error=str(e)), e.code)
        except OSError as e:
            traceback.print_exc()
            return self.json(dict(error=f'{type(e).__name__}: {e}'), 500)


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('10.255.255.255', 1))
        return s.getsockname()[0]
    except OSError:
        return '127.0.0.1'
    finally:
        s.close()


def open_detector(mode, jobs=None):
    """open the subject detector for the viewer's detector pass (at the start, before the first worker pool, and
    when the Neural networks setting is switched on) -> (detector workers, det_off: '' when it runs, 'nojobs'
    with --det-jobs 0, 'unavailable' without ncnn / onnxruntime or the model). jobs: --det-jobs (None: default)"""
    if jobs == 0:
        print('detector pass: off (--det-jobs 0): stored detector results are still used', file=sys.stderr)
        return 0, 'nojobs'
    sess = af_field.det_open(mode)
    if sess is None:
        print('detector pass: off (no detector in this Python: start the viewer with the venv that has ncnn '
              'or onnxruntime, see docs/INSTALL.md)', file=sys.stderr)
        return 0, 'unavailable'
    from field import det_backend, subject
    prov = str(subject._info.get('providers', [''])[0])
    # the ncnn binding holds the GIL while it runs a frame, so the shared session lives in a child
    # process (a server thread would starve this process's HTTP and scoring threads); the probe
    # session opened here is freed for the child's VRAM; the thread server is the fallback
    shared = False
    if prov.startswith('ncnn'):
        subject._sess = subject._sess1 = sess = None
        shared = det_backend.serve_in_process() is not None
        if not shared:
            sess = subject.session()
    if not shared and sess is not None:
        shared = det_backend.serve_in_thread(sess) is not None
    det_jobs = jobs or (8 if shared else 2 if prov.startswith('ncnn') else max(1, (os.cpu_count() or 2) - 2))
    print(f"detector pass: {mode}, {prov}, {subject._info.get('model')}, {det_jobs} workers"
          f"{' (one shared GPU session)' if shared else ''}", file=sys.stderr)
    return det_jobs, ''


def main():
    global STORE, RATES, CULL
    warnings.filterwarnings('ignore', category=RuntimeWarning)
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('roots', nargs='*', help='folders to browse (read-only); default: the last '
                    f'{RECENT_ROOTS} folders opened with "Open folder…" (the page asks for one when there are none)')
    ap.add_argument('--host', help='bind address (default 0.0.0.0 = whole LAN when ROOT is given, '
                    'else 127.0.0.1)')
    ap.add_argument('--port', type=int, default=8052)
    ap.add_argument('--ratings', default=RATINGS_PATH_DEFAULT,
                    help='CSV the user\'s frame ratings are appended to (default %(default)s)')
    ap.add_argument('-j', type=int, default=max(1, (os.cpu_count() or 2) - 2), help='analysis worker processes')
    ap.add_argument('--det-mode', choices=af_field.DET_MODES,
                    help="subject detector pass: 'exact' (fp32, the same results as the backfill) or 'fast' "
                         "(ncnn fp16 on the GPU, else the INT8 model on the CPU); saved in config.json, "
                         "default fast (env R52_DET_MODE overrides the saved value)")
    ap.add_argument('--box-backend', choices=boxbackend.BACKENDS,
                    help='box features: auto (cpp when libsharp loads, else python when the compiled r52fb '
                         'library loads, else numpy), cpp (the C++ sharpness library and its contrast model), '
                         'python (fastframe + r52fb), numpy (frame.analyse, runs everywhere); saved in config.json, '
                         'default auto (env R52_BOX_BACKEND overrides the saved value)')
    ap.add_argument('--detector', choices=af_field.DETECTOR,
                    help='subject detector pass: on (default, when ncnn or onnxruntime and the model are there) or off '
                         '(box-only focus bands, for any subject); env R52_DETECTOR, R52_SUBJECT=0 also turns it off')
    ap.add_argument('--det-jobs', type=int, help='detector worker processes (default 8 with a shared ncnn GPU '
                    'session, 2 with one session per worker, CPU count - 2 on onnxruntime; 0 turns the pass off)')
    ap.add_argument('--state-dir', default=CACHE_DIR, help='folder for the viewer\'s cache, journal, config, culls '
                    'and ratings (default %(default)s); tests use a scratch folder')
    a = ap.parse_args()
    for r in a.roots:
        if not os.path.isdir(r):
            sys.exit(f'not a folder: {r}')
    if os.path.abspath(a.state_dir) != os.path.abspath(CACHE_DIR):
        set_state_dir(os.path.abspath(a.state_dir))
        if a.ratings == RATINGS_PATH_DEFAULT:
            a.ratings = RATINGS_PATH
    # the noise gate's calibration file (field/rawgate.py, Noise Anchor), inherited by the pool workers; the
    # environment variable, when set, names another file or turns the calibration off
    os.environ.setdefault(rawgate.CAL_ENV, os.path.join(CACHE_DIR, 'gate_calib.json'))
    os.environ.setdefault(lensfloor.CAL_ENV, os.path.join(CACHE_DIR, 'lens_floor.json'))   # Lens Floor
    cfg = load_config()
    roots = list(a.roots)
    if not roots:
        # the folders picked recently; one that is gone (an unmounted drive) is dropped; with none left, the
        # page asks for a folder
        rec = cfg.get('roots_recent') if isinstance(cfg.get('roots_recent'), list) else []
        roots = [r for r in rec[:RECENT_ROOTS] if isinstance(r, str) and os.path.isabs(r) and os.path.isdir(r)]
        if a.host is None:
            a.host = '127.0.0.1'                # folders picked in the page are not served to the LAN by default
    roots = list(dict.fromkeys(os.path.abspath(r) for r in roots))
    roots = [r for r in roots if not any(s != r and inside(r, s) for s in roots)]    # no root inside another
    if a.host is None:
        a.host = '0.0.0.0'
    mode = a.det_mode or os.environ.get('R52_DET_MODE') or cfg.get('det_mode') or 'fast'
    forced = {k: f'{v}={os.environ[v]}' for k, v, cli in (('det_mode', 'R52_DET_MODE', a.det_mode),
                                                         ('box_backend', 'R52_BOX_BACKEND', a.box_backend))
              if os.environ.get(v) and not cli}       # the environment wins over the saved setting (not over the CLI)
    if mode not in af_field.DET_MODES:
        sys.exit(f'unknown detector mode {mode!r} (one of {", ".join(af_field.DET_MODES)})')
    if a.det_mode and cfg.get('det_mode') != a.det_mode:
        cfg = dict(cfg, det_mode=a.det_mode)
        save_config(cfg)
    try:
        box = boxbackend.resolve(boxbackend.requested(a.box_backend, cfg.get('box_backend')))
        det_on, det_why = af_field.detector_setting(a.detector)
    except ValueError as e:
        sys.exit(str(e))
    if a.box_backend and cfg.get('box_backend') != a.box_backend:
        save_config(dict(cfg, box_backend=a.box_backend))
    print(boxbackend.describe(box), file=sys.stderr)
    engines.apply_env(load_config())            # detector / pose model and backend settings (field/engines.py)
    engines.nano_apply(load_config())
    det_jobs, det_off = 0, ''
    nn_on = cfg.get('neural_networks', True) is not False       # the Neural networks setting, default on
    if not det_on:
        os.environ['R52_SUBJECT'] = '0'
        det_off = 'disabled'
        print(f'detector pass: off ({det_why}): box-only focus bands, for any subject', file=sys.stderr)
    elif not nn_on:
        det_off = 'nn'                          # no model is opened; switching the setting on opens it then
        print('detector pass: off (Neural networks off in the settings): no model loaded; YOLO, Hybrid and the '
              'subject parts are hidden, the Camera source runs on the CPU', file=sys.stderr)
    else:
        # opened here, before the first worker pool: an ncnn session is shared with the detector workers
        det_jobs, det_off = open_detector(mode, a.det_jobs)
    STORE = Store(roots, a.j, det_jobs, mode, box, det_off, nn_on, a.det_jobs, det_why if not det_on else '')
    STORE.eng_forced = forced
    RATES = Ratings(os.path.abspath(a.ratings))
    cfg = load_config()
    CULL = Cull(CULLS_PATH, STORE.roots, cfg.get('cull_recent') if isinstance(cfg.get('cull_recent'), list) else None,
                cfg.get('cull_root'))
    last = CULL.last()
    print(f"copy folders (C): {len(CULL.recent)} in the list, last used: {last or 'none yet'}"
          f"{'  (NOT FOUND: drive not mounted?)' if last and not os.path.isdir(last) else ''}", file=sys.stderr)
    srv = ThreadingHTTPServer((a.host, a.port), H)
    srv.daemon_threads = True
    host = lan_ip() if a.host in ('0.0.0.0', '') else a.host
    print(f'AF viewer: http://{host}:{a.port}/   (roots: {", ".join(STORE.roots) or "none yet, pick one in the page"})',
          file=sys.stderr)
    if a.host in ('0.0.0.0', ''):
        print('note: bound to all interfaces, the files under the roots are readable from the LAN', file=sys.stderr)
    def on_term(*_):                                # kill PID: shut the worker pools down, flush the journal
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, on_term)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        STORE.closing = True
        STORE.det_event.set()
        if STORE.pool:
            STORE.pool.shutdown(cancel_futures=True)
        if STORE.det_pool:
            STORE.det_pool.shutdown(cancel_futures=True)
        STORE.journal.flush()


if __name__ == '__main__':
    main()
