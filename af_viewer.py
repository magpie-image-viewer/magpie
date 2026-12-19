#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Browser CR3 viewer with the Canon AF overlay.

    python3 af_viewer.py [ROOT ...] [--port 8052] [--host 0.0.0.0] [-j N]
                         [--box-backend auto|cpp] [--detector on|off] [--det-mode fast|exact]

Serves a static page plus a small JSON API on the given host/port and prints
the URL to open. Only CR3 / JPG files under the given roots are served; raw
files are only read, never written or renamed. With no ROOT the viewer browses the folders picked
recently (saved in config.json), and with none of those the page asks for a folder: its "Open folder…"
button asks the server for a folder dialog (zenity / kdialog, the macOS or Windows folder picker, else
tkinter) and adds the chosen folder as a root. Picking works only for a browser on the same computer
(loopback). A folder inside a root adds no second root, and a new root replaces the roots inside it. The
folder tree is scanned breadth-first under a budget, so a large tree answers quickly; deeper folders load
when they are expanded (GET /api/tree?d=DIR).

Per folder, every file goes through the box features (field/boxbackend.py: the C++ sharpness library
libsharp, required, through fastframe.analyse; AF boxes, in-focus points, focus distance, settings, edge
sharpness in the box)
in a process pool, then field/burst.analyse groups the frames into bursts and scores them
(es_rel, verdict, frozen box, head/body, focus-distance lag). Results are
cached: all field/*/cache.json files are read as seeds (same key format as
af_field.py, read-only), new rows go to field/_viewer/cache.json.

The focus rating is the level of field/focus_abs.py (sharp / likely / unsure /
noedge, and wrongpart = missed focus target: sharp detail in the box but
the subject's outline is soft): an absolute, noise-robust score of the tracked
subject in the AF box, fitted on the user's own blind ratings of park1 frames, with no
burst reference. Cached rows are rescored from their stored features (fa_tile75,
fa_tiles, fa_hf, fa_ob, fa_obn, iso; for rows of the cpp backend the library's lib_* features and
field/cppmodel.py) on every folder load, so a refit of the coefficients only needs a restart. The old burst-relative es_rel is still computed and shown in
the AF panel for comparison.

Feedback: the user rates frames in the viewer on rating scale v2 (field/blurscale.py): keys 1-3 grade
the defocus blur at 100 % (Sharp <= 1.5 px, Slight 1.5-3, Soft > 3 px blur disc; older rows may hold Very soft, > 6 px, and still load), keys
5-7 toggle the situation tags motion / wrong part in focus / no subject, which combine with the grade
(the grade then describes the motion blur, the part that is in focus, or whatever is in focus; an optional
focus point marks that part in image pixels). POST /api/rate appends one row per
rating to --ratings (default field/_viewer/ratings_user.csv, last row per file wins, an empty rating
clears) with a snapshot of the frame's features and level, whether the scores were visible when rating,
and what the blur-scale panel showed (limits, reference, focus miss per grade; scale = v2, older rows are
v1); GET /api/ratings?d=DIR returns the folder's current ratings. The page shows its rating tools only with the
Rating tools setting on (GET/POST /api/ratetools, config.json rating_tools; without a saved choice on when the
ratings file holds a rating). GET /api/scale serves the panel (the
reference swatches and the focus miss of each grade for the current frame).
analysis-scripts/focus_abs/refit.py reads the ratings file.

Culling: key C opens a dialog with the folders copied into most recently (saved in
field/_viewer/config.json), where C or Enter copies the current frame into the chosen one or into a new folder
anywhere (a browsed folder too); C C within half a second copies into the last used folder without the
dialog. Only copies: never a move, never an overwrite (a different file of the same name: the page offers a
numbered name, NAME (1).EXT); every attempt is appended to field/_viewer/culls.csv.

With ROOT given, the server binds to 0.0.0.0 by default, which makes the files under the roots
readable from the whole LAN; use --host 127.0.0.1 to keep it local. Without ROOT (folders are picked in the
page) it binds to 127.0.0.1 unless --host says otherwise.
"""

import argparse, base64, copy, csv, glob, hashlib, io, json, math, os, signal, socket, stat, sys, threading, time, traceback, warnings
from collections import OrderedDict, deque
from concurrent.futures import BrokenExecutor, CancelledError, ProcessPoolExecutor, ThreadPoolExecutor
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, quote
import re, shutil, subprocess, tempfile, zlib
from pathlib import Path

# numpy's BLAS (OpenBLAS / MKL) starts one busy-waiting thread per core in every process. The only BLAS
# call on the per-frame path, the small mask product in field/subject.py, gains nothing from them, and in
# a process pool they oversubscribe the CPU (about 2 s of CPU per frame). One thread gives the same results.
for _v in ('OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ.setdefault(_v, '1')
# OpenMP (LibRaw in rawpy: the CR3 decode when crxfast is missing, the ORF demosaic) starts one thread per core in
# each pool worker, so the pool ran up to cores x cores threads. The worker processes (this file imported as
# __mp_main__ by the forkserver or by spawn, before any OpenMP library loads) get one thread, like BLAS above; this
# process keeps its own default for the decodes it runs itself. Same results; on 300 R5 II frames without crxfast
# (-j 14) it saves about 15 % of the CPU time at the same wall time. OMP_NUM_THREADS set by the user wins.
if __name__ == '__mp_main__':
    os.environ.setdefault('OMP_NUM_THREADS', '1')

import numpy as np
import pandas as pd
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:  # a bad MAGPIE_LEVEL / MAGPIE_LEVEL_PARTS is a configuration error: one clean line, exit 1, no traceback
    from field import levelv3  # noqa: E402,F401
except ValueError as _e:
    sys.exit(1 if print(_e, file=sys.stderr) is None else 1)
import af_field  # noqa: E402
from field import (
    boxbackend,
    burst as B,
    cachematch,
    cppmodel,
    cr3,
    cr3compat,
    det_backend,
    diffraction,
    engines,
    focus_abs,
    frame,
    optics,
    orf,
    tjdec,
)  # noqa: E402
from field import blurmeter, blurscale  # noqa: E402
from field import fastframe  # noqa: E402
from field import cpus, denoise, framenoise, libheat, librows, libview, precap, rawcrop, rawgate, rawrender, readout  # noqa: E402
from field import stackmap  # noqa: E402
from field import parts, roi, subject, subject_cpu  # noqa: E402
from field import bandladder, merged, regdetail  # noqa: E402
from field import debugpack, drivespeed, pairscore, sessionlog  # noqa: E402
from field import trackjob  # noqa: E402
from field import ratings_db  # noqa: E402
from field import fastmeta, meta  # noqa: E402
from field import filetypes  # noqa: E402
from field import pairs  # noqa: E402
from field import paths as mounts  # noqa: E402  (camera mount check)
from field import viewer_registry  # noqa: E402
from field import workload  # noqa: E402  (the runtime worker count: Settings > Performance, /api/workers)
from field import af_target, subject_target  # noqa: E402  (the two targets: parallel, never import each other)
from field import afring  # noqa: E402
from field.score_target import jsonable, rescore, score_target  # noqa: E402  (the shared scoring of a target)

OWNER = [viewer_registry.OWNER_DEFAULT]  # --owner of this process (one-element list: set in main)
# this process's start token (in /api/status and /api/folder): rev numbering starts again after a restart, so a page
# that sees another token loads the folder anew
BOOT = '%x' % int(time.time() * 1000)

EXT = filetypes.SUPPORTED_RAW + filetypes.JPEG
CACHE_DIR_DEFAULT = os.path.join(HERE, 'field', '_viewer')  # the owner's state folder; a test viewer never reads it
CACHE_DIR = CACHE_DIR_DEFAULT
CACHE_PATH = os.path.join(CACHE_DIR, 'cache.json')
STATIC = os.path.join(HERE, 'viewer')
DESC_KEYS = ('gdesc', 'bdesc')
RATINGS_PATH = os.path.join(CACHE_DIR, 'ratings_user.csv')
RATINGS_PATH_DEFAULT = RATINGS_PATH
RATINGS = (
    blurscale.LABELS
)  # scale v2 `rating` values; v1 (rows without scale) had sharp, slight, soft, motion, nobird, wrongpart
RATE_COLS = [
    't',
    'path',
    'dir',
    'file',
    'rating',
    'shown',
    'band',
    'fa_p',
    'fa_tile75',
    'fa_tiles',
    'fa_hf',
    'fa_sn',
    'fa_ob',
    'fa_obn',
    'iso',
    'box_kind',
    'af_boxes',
    'es',
    'es_rel',
    'verdict',
    'burst',
    'model',
]

FRAME_COLS = [
    'file',
    'burst',
    'i',
    't_ms',
    'dt_ms',
    'time',
    'af_mode',
    'af_boxes',
    'zone_box',
    'zone_src',
    'roi_src',
    'roi_mask',
    'roi_poly',
    'zone_why',
    'zone_hold',
    'cam_box',
    'focus_pts',
    'af_in_focus',
    'box_kind',
    'box_kind_s',
    'box_size',
    'box_size_img',
    'kind_flip',
    'jump',
    'frozen',
    'box_same',
    'box_run',
    'box_speed',
    'out_change',
    'fd_mm',
    'fd_src',
    'fd_img',
    'fd_lo',
    'fd_hi',
    'dof_mm',
    'mag',
    'coc_mm',
    'sensor_mm',
    'sensor_diag',
    'fd_rev',
    'fd_vel',
    'floor',
    'es',
    'ring_es',
    'es_ref',
    'ref_scope',
    'es_rel',
    'bg_ratio',
    'ring_rel',
    'bg_rel',
    'box_mb',
    'mb_ex',
    'smear_px',
    'verdict',
    'level',
    'fa_p',
    'fa_tile75',
    'fa_tiles',
    'fa_hf',
    'fa_sn',
    'fa_ob',
    'fa_obn',
    'img_w',
    'img_h',
    'fl',
    'fnum',
    'exp_s',
    'iso',
    'roll',
    'pitch',
    'ev',
    'setting',
    'servo',
    'LensModel',
    'Model',
    'FocusMode',
    'ShutterMode',
    'SubjectSwitching',
    'AIServoFirstImage',
    'AIServoSecondImage',
    'ActionPriority',
    'InitialAFPointInServo',
    'ImageStabilization',
    'Orientation',
    'PictureStyle',
    'Sharpness',
    'HighISONoiseReduction',
    'ServoAFCharacteristics',
    'CaseAutoSetting',
    'AFTrackingSensitivity',
    'AFAccelDecelTracking',
    'AFAreaMode',
    'SubjectToDetect',
    'EyeDetection',
    'WholeAreaTracking',
    'ContinuousDrive',
    'expcomp',
    'CanonExposureMode',
    'MeteringMode',
    'WhiteBalance',
    'Quality',
    'mg_p',
    'mg_rank',
    'mg_p_lvl',
    'mg_e',
    'mg_uabs',
    'mg_model',
    'mg_why',
    'mg_level',
    'mg_cap',
    'tg_state',
    'tg_l',
    'tg_u',
    'mg_airy',
    'mg_box_src',
    'mg_tile75',
    'rb_noise_sigma',
    'rb_sn_ref',
    'raw_gate',
    'raw_why',
    'raw_a_used',
    'raw_step',
    'raw_ew_x',
    'raw_ew_state',
    'raw_ew_s',
    'raw_ew_se',
    'raw_ew_core',
    'raw_ew_share',
    'diff',
    'diff_neff',
    'diff_sa',
    'diff_dr2',
]  # merged model (field/rawgate.py score_frames; rb_sn_ref: the Reference-Exposure Noise the Ln input reads; mg_p: the absolute score S / 100 (merged13), mg_p_lvl the chance of the Sharp level, mg_rank the competition rank of mg_p in the burst (none without a score), mg_uabs the frame's own blur estimate in log2 sensor px, mg_e its log2 distance over the system limit, mg_level its four-level verdict, mg_cap why the level is capped at likely, tg_state / tg_l / tg_u the Empty Target state and bounds (field/emptytarget.py), mg_airy the diffraction disc in px); rb_noise_sigma: the RAW noise of the scored box (Noise Ceiling); raw_ew_*: RAW Edge Width (field/rawedge.py); the last four: Diffraction Correction (field/diffraction.py)
FRAME_COLS += [
    c for c in fastmeta.KEYS if c not in FRAME_COLS
]  # R5 Mark II maker-note tags (field/fastmeta.py KEYS), empty elsewhere
FRAME_COLS += ['shot_gap']  # shots missing before the frame (burst.group); NaN without BurstShotNumber
SUBJ_COLS = ['subj_box', *focus_abs.SUBJECT_KEYS]  # subject context (field/subject.py), NaN without the detector
RATE_COLS += SUBJ_COLS
FRAME_COLS += SUBJ_COLS + [
    's_mode',
    'box_backend',
    'af_note',
]  # s_mode: detector mode of the subject features (the detector mode of the subject NN);
# box_backend: field/boxbackend.py backend of the box features
# box feature columns that burst.analyse / rescore read and a frame without an AF box does not have: added (empty)
# only when no frame of the folder has them
NOBOX_COLS = dict(
    mbox='',
    **{
        k: np.nan
        for k in (
            'box_es25',
            'box_es40',
            'box_es60',
            'ring_es25',
            'ring_es40',
            'ring_es60',
            'box_mb',
            'box_lapn',
            'ring_lapn',
        )
    },
)
# the library features the AF panel shows for cpp rows (field/cppmodel.py; NaN on rows of other backends)
LIB_COLS = [
    cppmodel.PREFIX + k
    for k in ('es_c50', 'es_n50', 'tiles_c', 'tiles_total', 'ob_med', 'ob_q25', 'ob_n', 'noise_ref', 'tx_ok', 'p_tex')
]
FRAME_COLS += LIB_COLS
# Blur Meter columns of the first pass (field/blurmeter.py row_cols; NaN / empty on frames without an AF box)
BLUR_COLS = [
    'blur_px',
    'blur_dir',
    'blur_lvl',
    'blur_la',
    'blur_lc',
    'blur_tiles',
    'blur_max',
    'blur_region',
    'blur_meas',
    'blur_cap',
]
FRAME_COLS += BLUR_COLS
# subject source (YOLO11m-seg mask of the selected subject; the burst tracker fills it, never the first pass): the
# columns the page reads (subject box, confidence, box offset, sharpest zone, qualifying tiles) and the three
# levels (cppmodel.LEVEL_KEYS). Frame rows of the first pass carry NaN in all of them.
SOURCES = focus_abs.SOURCES
SRC_COLS = {s: list(focus_abs.src_cols(s).values()) + list(focus_abs.sm_cols(s).values()) for s in SOURCES}
SRC_NAME = {'yolo': 'YOLO'}
PAGE_SRC_COLS = []
for _s in SOURCES:
    _c, _m = focus_abs.src_cols(_s), focus_abs.sm_cols(_s)
    PAGE_SRC_COLS += [
        _c['subj_box'],
        _c['fa_s_conf'],
        _c['fa_s_off'],
        _c['fa_s_iou'],
        _m['sm_zone'],
        _m['sm_tiles_q'],
        _m['sm_rej'],
        _m['sm_tiles_rej'],
        _m['sm_tiles_meas'],
    ]
PAGE_SRC_COLS = [c for c in dict.fromkeys(PAGE_SRC_COLS) if c not in FRAME_COLS]
FRAME_COLS += PAGE_SRC_COLS
# Burst Registration (field/regdetail.py): the Green Detail z of the frame, its burst-relative term x_rel, whether it was
# registered ('' pending), whether it is the burst's reference, why not, and mg_p / mg_rank before the term; Burst Octaves
# (field/bandladder.py): bl_x, its burst-relative bl_rel and the bounded term bl_term
FRAME_COLS += [
    c
    for c in (
        'gd_z',
        'gd_rel',
        'rgd_ok',
        'rgd_ref',
        'rgd_why',
        'mg_p_base',
        'bl_x',
        'bl_rel',
        'bl_term',
    )
    if c not in FRAME_COLS
]


def set_occ_reject(on):
    """switch the Subject mode's occluder tile rejection (subject_cpu.REJECT) in this process; the burst
    tracker's subject measurement carries it in its version"""
    subject_cpu.REJECT = bool(on)


def set_blur_meter(on):
    """switch the Motion measurements (the Blur Meter, field/blurmeter.py) in this process: off skips the rating in
    the first pass, the burst tracker's measurement and GET /api/blur (blurmeter.ENABLED, and the blur argument of the
    first pass workers)"""
    blurmeter.ENABLED = bool(on)


LEVEL_KEYS = cppmodel.LEVEL_KEYS
# ratings snapshot: the active mode and source, the three levels, and the Subject-mode features (appended last)
RATE_SRC_COLS = list(focus_abs.sm_cols('yolo').values())


RATE_COLS_SUBJECT = ['mode', 'source'] + [f'{x}_{k}' for k in LEVEL_KEYS for x in ('band', 'p')] + RATE_SRC_COLS
BURST_COLS = [
    'burst',
    'first_file',
    'last_file',
    'start',
    'n',
    'dur_ms',
    'shot_first',
    'shot_last',
    'shot_missing',
    'fps',
    'servo',
    'case',
    'ts',
    'ad',
    'area',
    'subject',
    'eye',
    'drive',
    'shutter',
    'lens',
    'fl',
    'fnum',
    'exp_s',
    'iso',
    'floor',
    'es_ref',
    'ref_scope',
    'single',
    'head_share',
    'sharp',
    'sharp_of_tracked',
    'level_sharp',
    'level_likely',
    'level_unsure',
    'level_soft',
    'level_verysoft',
    'level_wrong',
    'lost',
    'first_lost_ms',
    'first_drop_ms',
    'frozen',
    'first_frozen_ms',
    'jumps',
    'kind_flips',
    'kind_flips_per_s',
    'fd_start_m',
    'fd_end_m',
    'fd_slope_mm_s',
    'fd_rev',
    'dof_mm',
    'smear_med_px',
    'mb_med',
    'ref_vs_folder',
    'ref_low',
]

# culling (instant "C C" copy): copies of loaded frames into folders picked in the C dialog
CONFIG_PATH = os.path.join(CACHE_DIR, 'config.json')
CULLS_PATH = os.path.join(CACHE_DIR, 'culls.csv')
CULL_COLS = [
    'time',
    'path',
    'dest',
    'status',
    'name',
    'size',
    'mtime',
]  # name: the copy's file name in dest (empty: the source's)
CULL_MARGIN = 256 * 1024 * 1024  # free space kept on the destination drive after a copy
CULL_RECENT = 20  # copy folders kept in the C dialog's list (config.json cull_recent)
CULL_BATCH_MAX = 5000  # files in one bulk copy (POST /api/cull/batch)
CULL_BATCH_ERRORS = 50  # error lines kept per bulk copy
CULL_BATCHES = 16  # bulk copies kept for status
MARK_KEYS = ('pick', 'reject', 'hero')  # the flags of a mark (marks.json)

TRACKED_PATH = os.path.join(CACHE_DIR, 'tracked.json')  # burst tracks applied to their bursts (POST /api/track)
MANCHORS_PATH = os.path.join(CACHE_DIR, 'motion_anchors.json')  # the user's motion anchors (POST /api/motion/anchor)
MARKS_PATH = os.path.join(CACHE_DIR, 'marks.json')  # the user's picks, rejects and heroes (POST /api/marks)
SCORE_EVERY = 2.0  # s between burst re-scorings of a folder while its frames change (at most)
SCORE_FIRST = 0.3  # s: the least gap between two re-scorings; while a folder loads the gap is 3 x the last scoring time
SAVE_EVERY = 60.0  # s between cache saves during a long box-only pass
# s of Settings > Performance > Find best worker count (Measure); MAGPIE_MEASURE_S shortens it for tools/check_workers.py
MEASURE_BUDGET = float(os.environ.get('MAGPIE_MEASURE_S') or 60.0)
DET_WARM_WAIT = 600.0  # s the detector warm-up waits for the analysis to end before it gives up (_det_warm)

# rating scale v2: what the blur-scale panel showed with each rating (field/blurscale.py snapshot), appended
# after the older columns so an existing ratings file only gets a longer header line
SCALE_COLS = [
    'scale',
    'bs_limits',
    'bs_sharp_eff',
    'bs_airy_px',
    'bs_pitch_um',
    'bs_pitch_src',
    'bs_fl',
    'bs_fnum',
    'bs_fd_m',
    'bs_fd_src',
    'bs_ref',
    'miss_sharp_front_mm',
    'miss_sharp_back_mm',
    'miss_slight_front_mm',
    'miss_slight_back_mm',
    'miss_soft_front_mm',
    'miss_soft_back_mm',
]
RATE_COLS += ['box_backend'] + SCALE_COLS
# combined ratings (blurscale.RATING_COLS): grade, tags (semicolon-joined, blurscale.TAGS order) and the optional
# focus point in image pixels; appended last, so a file from before only gets a longer header line again
RATE_COLS += list(blurscale.RATING_COLS)
# Subject mode: appended after those, so an existing file again only gets a longer header line
RATE_COLS += [c for c in RATE_COLS_SUBJECT if c not in RATE_COLS]
# the column weights_set (the id of the user's fusion weight set, retired 2026-10-26) is no longer written; an existing
# file keeps it in its header (Ratings.__init__ keeps the file's own columns first) and old rows read as before
# 'auto' when the page's rating mode was Auto (the mode column then holds the source that frame showed, box or sub), else empty;
# appended last, so an existing file only gets a longer header line
RATE_COLS += ['rmode']
# size and mtime: file identity (stat st_size, st_mtime) to verify that a rated frame matches the file now at that path
# (camera cards reuse filenames); appended last, so an existing file only gets a longer header line
RATE_COLS += ['size', 'mtime']


def set_state_dir(d):
    """put the viewer's own files (cache, config, culls, default ratings) in folder d"""
    global CACHE_DIR, CACHE_PATH, RATINGS_PATH, CONFIG_PATH, CULLS_PATH, TRACKED_PATH, MANCHORS_PATH, MARKS_PATH
    CACHE_DIR = os.path.abspath(d)
    CACHE_PATH = os.path.join(CACHE_DIR, 'cache.json')
    RATINGS_PATH = os.path.join(CACHE_DIR, 'ratings_user.csv')
    CONFIG_PATH = os.path.join(CACHE_DIR, 'config.json')
    CULLS_PATH = os.path.join(CACHE_DIR, 'culls.csv')
    TRACKED_PATH = os.path.join(CACHE_DIR, 'tracked.json')
    MANCHORS_PATH = os.path.join(CACHE_DIR, 'motion_anchors.json')
    MARKS_PATH = os.path.join(CACHE_DIR, 'marks.json')


def sig(p):
    return f'{af_field.CACHE_V}:{os.path.abspath(p)}:{os.path.getsize(p)}:{int(os.path.getmtime(p))}'


def afring_sig(p):
    st = os.stat(p)
    return (p, st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def sig_safe(p):
    """sig(p), or for a file that cannot be stat'ed (a dangling link, a file that vanished since the listing) a
    signature that names the failure, so that the folder still lists it and its row says what is wrong"""
    try:
        return sig(p)
    except OSError as e:
        return f'{af_field.CACHE_V}:{os.path.abspath(p)}:{type(e).__name__}'


def file_ver(p):
    """a short signature of a file's size and exact mtime ('' when it cannot be read)"""
    try:
        st = os.stat(p)
    except OSError:
        return ''
    return hashlib.sha1(f'{st.st_size}:{st.st_mtime_ns}'.encode()).hexdigest()[:10]


def compact(r):
    """descriptor lists as float32 arrays: a quarter of the memory, same numbers for burst.py"""
    for k in DESC_KEYS:
        if isinstance(r.get(k), list):
            r[k] = np.asarray(r[k], np.float32)
    return r


def jsonable_tree(v):
    """a copy of v that json.dumps(allow_nan=False) takes (jsonable at every level: numpy values as Python ones, NaN as None)"""
    if isinstance(v, dict):
        return {str(k): jsonable_tree(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [jsonable_tree(x) for x in v]
    return jsonable(v)


def fnum(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return math.nan


class Ratings:
    """the user's per-frame ratings from the viewer: append-only CSV, last row per path wins.

    Existing rows are never rewritten or reordered. When RATE_COLS has columns the file lacks, only the header
    line is replaced (the missing columns are appended at its end, through a temporary file), and only with the
    first new rating, so starting the viewer leaves the file alone; the older rows keep their bytes and simply
    have fewer fields, which csv.DictReader and pandas read as empty.

    Beside the file lives a SQLite mirror (field/ratings_db.py, ratings_user.sqlite): every append goes into it in
    one transaction and into the file with the same bytes, so the join of its records is always the file. The
    first start backs the file up and imports it with a byte-exact check; a mismatch, a corrupt or a locked database
    leaves the file as the only store (self.db is None). MAGPIE_RATINGS_DB=0 turns the mirror off. use_db False does
    the same for one instance."""

    def __init__(self, path, use_db=True):
        self.path, self.lock, self.cur, self.cols, self.extend = path, threading.Lock(), {}, RATE_COLS, False
        self.db = None
        if use_db and os.environ.get('MAGPIE_RATINGS_DB', '1') != '0':
            self.db = ratings_db.attach(path)
        if os.path.exists(path):
            with open(path, newline='') as f:
                rd = csv.DictReader(f)
                rows = list(rd)
                have = list(rd.fieldnames or [])  # read while open: an empty file has no header line to cache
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
        first, rest = (data, b'') if i < 0 else (data[: i + 1], data[i + 1 :])
        tmp = self.path + '.tmp'
        with open(tmp, 'wb') as f:
            f.write(ratings_db.extended_header(first, cols))
            f.write(rest)
        os.replace(tmp, self.path)

    def _drop_db(self, why):
        """leave the mirror: the file stays the only store; the next start catches the database up or rebuilds it"""
        print(f'ratings: WARNING: SQLite mirror switched off for this run: {why}', file=sys.stderr)
        self.db.close()
        self.db = None

    @staticmethod
    def rate_same(p, r):
        """whether rating row r belongs to the file now at path p:
        same size and mtime (with FAT timezone tolerance). For legacy rows without
        recorded size/mtime:
        - if the file's mtime is newer than the rating timestamp r['t'], it is another image.
        - if the file is on removable media / camera cards (/run/media/*, /media/*, /mnt/*),
          an unrecorded legacy row cannot be verified and is rejected (matching culling).
        """
        try:
            s = os.stat(p)
        except OSError:
            return False
        sz = r.get('size')
        mt = r.get('mtime')
        if sz and str(sz).isdigit():
            rec_sz = int(sz)
            if s.st_size != rec_sz:
                return False
            if mt:
                try:
                    rec_mt = float(mt)
                    dt = abs(s.st_mtime - rec_mt)
                    if dt <= 2 or (dt <= 50400 and (dt % 3600 <= 2 or (3600 - (dt % 3600)) <= 2)):
                        return True
                    return False
                except ValueError:
                    pass
            return True

        norm_p = os.path.normpath(p)
        if norm_p.startswith(('/run/media/', '/media/', '/mnt/')):
            return False

        t_str = r.get('t')
        if t_str:
            try:
                t_rate = time.mktime(time.strptime(t_str, '%Y-%m-%d %H:%M:%S'))
                if s.st_mtime > t_rate + 2:
                    return False
            except (ValueError, TypeError, OverflowError):
                pass
        return True

    @staticmethod
    def public(r):
        """the page's view of a row: the label, and for scale v2 the grade, tags and focus point (rows from before
        combined ratings get them from the label, blurscale.row_rating)"""
        g, tags, fp = blurscale.row_rating(r)
        return dict(
            rating=r['rating'],
            grade=g,
            tags=list(tags),
            focus=list(fp) if fp else None,
            t=r['t'],
            shown=r['shown'],
            scale=r.get('scale') or 'v1',
        )

    def folder(self, d):
        nd = os.path.normpath(d)
        with self.lock:
            return {
                os.path.basename(p): self.public(r)
                for p, r in self.cur.items()
                if os.path.normpath(os.path.dirname(p)) == nd and r.get('rating') and self.rate_same(p, r)
            }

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
        focus ((x, y) image pixels or None). No grade and no tag is a clear: every rating column empty."""
        fr = fr or {}
        tags = tuple(tags or ())
        rating = blurscale.rating_label(grade, tags)
        try:
            st = os.stat(path)
            sz_val = str(st.st_size)
            mt_val = f'{st.st_mtime:.6f}'
        except OSError:
            sz_val = ''
            mt_val = ''
        own = (
            't',
            'path',
            'dir',
            'file',
            'size',
            'mtime',
            'rating',
            'shown',
            'model',
        ) + blurscale.RATING_COLS
        row = dict(
            t=time.strftime('%Y-%m-%d %H:%M:%S'),
            path=path,
            dir=os.path.basename(os.path.dirname(path)),
            file=os.path.basename(path),
            size=sz_val,
            mtime=mt_val,
            rating=rating,
            shown=int(bool(shown)),
            model=focus_abs.MODEL_V,
            grade=grade if rating else '',
            tags=';'.join(tags) if rating else '',
            focus_x=int(round(focus[0])) if rating and focus else '',
            focus_y=int(round(focus[1])) if rating and focus else '',
            **{k: '' if fr.get(k) is None else fr.get(k) for k in RATE_COLS if k not in own and k not in SCALE_COLS},
        )
        row.update({k: v for k, v in (extra or {}).items() if k in SCALE_COLS})
        row['scale'] = blurscale.SCALE_V
        with self.lock:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            new = not os.path.exists(self.path) or os.path.getsize(self.path) == 0
            hdr = io.StringIO()
            body = io.StringIO()
            w = csv.DictWriter(hdr, fieldnames=self.cols, restval='')
            if new:
                w.writeheader()
            w = csv.DictWriter(body, fieldnames=self.cols, restval='')
            w.writerow(row)
            hdr_text, row_text = hdr.getvalue(), body.getvalue()
            db = self.db
            if db and (os.path.getsize(self.path) if not new else 0) != db.size():
                self._drop_db('the file and the database differ in size (the file changed under the viewer)')
                db = None
            if db:
                try:
                    db.begin()
                    db.stage(
                        new,
                        self.cols if self.extend else None,
                        hdr_text.encode(ratings_db.ENC),
                        row_text.encode(ratings_db.ENC),
                    )
                except Exception as e:
                    db.rollback()
                    self._drop_db(f'staging failed: {e}')
                    db = None
            try:
                if self.extend and not new:
                    self._extend_header(self.cols)
                self.extend = False
                with open(self.path, 'a+b') as fb:  # a file whose last line lacks its newline gets one first
                    if not new:
                        fb.seek(-1, 2)
                        if fb.read(1) != b'\n':
                            fb.write(b'\r\n')
                with open(self.path, 'a', newline='') as f:
                    f.write(hdr_text + row_text)
                    if db:  # the file is on disk before the database commit says it is
                        f.flush()
                        os.fsync(f.fileno())
            except BaseException:
                if db:
                    db.rollback()
                raise
            if db:
                try:
                    db.commit()
                    db.refresh()
                except Exception as e:
                    db.rollback()
                    self._drop_db(f'commit failed: {e}')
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
        if (
            not isinstance(fp, (list, tuple))
            or len(fp) != 2
            or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in fp)
        ):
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
    if out.get('level') is not None:
        out['band'] = out['level']  # the ratings file keeps its column name band
    for k in RATE_SRC_COLS:
        if k not in out and row is not None:
            v = row.get(k)
            out[k] = v if isinstance(v, str) or v is None else jsonable(v)
    for k, v in (fr.get('levels') or {}).items():
        if k in LEVEL_KEYS and isinstance(v, list) and len(v) >= 2:
            out['p_' + k], out['band_' + k] = v[0], v[1]
    m, src = q.get('mode'), q.get('source')
    out['mode'] = m if m in ('box', 'sub', 'mix') else ''
    out['rmode'] = 'auto' if q.get('rmode') == 'auto' else ''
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
        self.refs = LRU(24)  # (ref key, size) -> padded linear crop or pattern
        self.pngs = LRU(400)  # (ref key, size, blur, target sig) -> PNG bytes
        self.models = LRU(64)  # frame sig -> blurscale.frame_noise() model or None
        self.whites = LRU(16)  # (frame sig, size) -> white noise of the frame's grain
        self.pitches = {}  # path -> (pitch um, source)

    def settings(self):
        c = load_config()
        pat = c.get('blur_pattern') if c.get('blur_pattern') in blurscale.PATTERN_NAMES else 'star'
        ov = c.get('blur_ref') if isinstance(c.get('blur_ref'), dict) else {}
        return dict(
            limits=blurscale.limits(c),
            source='pattern' if c.get('blur_source') == 'pattern' else 'auto',
            pattern=pat,
            override=ov,
            noise='clean' if c.get('blur_noise') == 'clean' else 'matched',
        )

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
        """-> (pixel pitch in um of the opened image, source text); NaN when the file carries no sensor size:
        the row's sensor diagonal (Olympus maker note, or the EXIF focal-plane resolution of a Canon file), else the
        same tags read from the file, over the image diagonal. No table by camera model"""
        if path in self.pitches:
            return self.pitches[path]
        w, h = fr.get('img_w') or 0, fr.get('img_h') or 0
        diag = optics.sensor(fr)[0]
        head = jpg = None
        try:
            if diag is None and orf.is_orf(path):
                diag = float(orf.read(path).get('FocalPlaneDiagonal') or 0) or None
            elif diag is None and path.lower().endswith('.cr3'):
                head = read_head(path)
            elif diag is None:
                with open(path, 'rb') as f:
                    jpg = f.read()
            if diag is None:
                diag = optics.sensor_diag_of(head, jpg, w, h)
        except Exception:
            diag = None
        pitch = optics.pitch_from_diag(diag, w, h) if diag else math.nan
        v = (
            (pitch, f'sensor diagonal {diag:.3f} mm from the file tags over {w} x {h} px')
            if math.isfinite(pitch)
            else (math.nan, 'unknown (no sensor size in the file)')
        )
        self.pitches[path] = v
        return v

    def choose(self, d, st, name, blind, cfg):
        """-> the reference for frame `name` of folder d: dict(kind='crop', path, file, why) or dict(kind='pattern',
        pattern, why). Order: patterns chosen in the settings; the user's choice for the frame's burst; the
        subject selected with T in the frame's burst (subject_ref: its sharpest frame, cropped on its mask); else a
        frame rated Sharp or in level sharp, from the frame's own burst when it has one (so the reference follows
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
        sr = self.subject_ref(d, fmap, name, blind)
        if sr:
            return sr
        cur = fmap.get(name) or {}
        nd = os.path.normpath(d)
        with RATES.lock:
            # rated Sharp with no situation tag (a Sharp wrong-part rating describes a part outside the AF box);
            # v1 rows have no tags, their 'sharp' counts as before
            rated = {
                os.path.basename(p)
                for p, r in RATES.cur.items()
                if os.path.normpath(os.path.dirname(p)) == nd
                and r.get('rating') == 'sharp'
                and ((r.get('scale') or 'v1') == 'v1' or blurscale.focus_pass(r))
                and RATES.rate_same(p, r)
            }
        fl0 = fnum(cur.get('fl'))
        best, bkey = None, None
        for f in st.get('frames') or []:
            fn = f.get('file')
            rs = fn in rated
            if not usable(f) or not (rs or f.get('level') == 'sharp') or (blind and fn == name):
                continue
            fl = fnum(f.get('fl'))
            sim = bool(
                math.isfinite(fl0) and fl0 > 0 and math.isfinite(fl) and fl > 0 and abs(math.log(fl / fl0)) < 0.2
            )
            p = fnum(f.get('fa_p'))
            key = (f.get('burst') == cur.get('burst'), rs, sim, p if math.isfinite(p) else 0)
            if bkey is None or key > bkey:
                best, bkey = f, key
        if best is None:
            return dict(pat, why='no frame in this folder is rated Sharp or in level sharp yet')
        why = (
            (
                'rated Sharp by you'
                if bkey[1]
                else 'in level sharp'
                if blind
                else f"sharpest in level sharp (p {bkey[3]:.2f})"
            )
            + (', this burst' if bkey[0] else ', another burst (none in this one)')
            + (', similar focal length' if bkey[2] else '')
        )
        return dict(kind='crop', path=os.path.join(d, best['file']), file=best['file'], why=why)

    @staticmethod
    def subject_ref(d, fmap, name, blind):
        """the reference from the subject selected in the burst of frame `name` (tracked.json), or None: the
        selection's frame with the highest Subject Score p in level sharp or likely (sharp first), cropped on the
        sharpest part of the subject (its mask, else its tracked box). In blind mode never the frame being rated"""
        b = (fmap.get(name) or {}).get('burst')
        if b is None:
            return None
        with TRACKED_LOCK:
            ov = tracked_folder(tracked_load(), d).get(str(b))
        best, bkey = None, None
        for fn, e in ((ov or {}).get('frames') or {}).items():
            f = fmap.get(fn)
            if not f or f.get('error') or e[5] is None or e[1] not in ('sharp', 'likely') or (blind and fn == name):
                continue
            p = fnum(e[0])
            key = (e[1] == 'sharp', p if math.isfinite(p) else 0)
            if bkey is None or key > bkey:
                best, bkey = fn, key
        if best is None:
            return None
        why = (
            'the selected subject'
            + ('' if blind else f", its sharpest frame (p {bkey[1]:.2f})")
            + ', '
            + (
                'its sharpest part'
                if (_ent_subj(ov['frames'][best]).get('mask'))
                else 'the most detailed part of its box'
            )
        )
        return dict(kind='crop', subject=True, path=os.path.join(d, best), file=best, why=why)

    def ref_key(self, ref):
        return (
            'pattern:' + ref['pattern']
            if ref['kind'] == 'pattern'
            else 'subject:' + ref['path']
            if ref.get('subject')
            else ref['path']
        )

    def info(self, path, blind, size):
        """the panel's JSON for frame path"""
        d, name = os.path.dirname(path), os.path.basename(path)
        st = STORE.loaded(d)
        fr = (st.get('fmap') or {}).get(name) or {}
        cfg = self.settings()
        lim = cfg['limits']
        pitch, psrc = self.pitch(path, fr)
        op = blurscale.optics(fr, lim, pitch)
        sd, ssrc = optics.sensor(fr)
        coc = optics.coc_mm(sd)
        ref = self.choose(d, st, name, blind, cfg)
        key = self.ref_key(ref)
        nz = cfg['noise'] == 'matched'
        tag = hashlib.sha1(
            f"{key}:{self.crop_tag(key) if ref['kind'] == 'crop' else ''}:{sig(path) if nz else ''}".encode()
        ).hexdigest()[:12]
        tq = f"&n={quote(path)}" if nz else ''
        reps = blurscale.rep_sizes(lim)
        num = lambda v: (
            None
            if v is None or (isinstance(v, float) and math.isnan(v))
            else ('inf' if v == math.inf else round(float(v), 3))
        )
        grades = [
            dict(
                key=k,
                name=n,
                lo=lo,
                hi=None if hi == math.inf else hi,
                rep=round(r, 3),
                swatch=f"/api/scale/swatch?ref={quote(key)}&s={size}&d={r:.3f}{tq}&k={tag}",
            )
            for (k, n), (lo, hi), r in zip(blurscale.GRADES, blurscale.grade_ranges(lim), reps)
        ]
        if ref['kind'] == 'pattern':
            ref['name'] = blurscale.PATTERN_NAMES[ref['pattern']]
        elif blind and not ref['why'].startswith(('your', 'rated')):
            ref = dict(ref, file=None, path=None)  # rating blind: do not name a frame by its level
        return dict(
            scale=blurscale.SCALE_V,
            limits=list(lim),
            grades=grades,
            size=size,
            categories=[dict(key=k, name=n) for k, n in blurscale.CATEGORIES],
            pitch_um=num(pitch),
            pitch_src=psrc,
            optics=dict(
                fl=num(op['fl']),
                fnum=num(op['fnum']),
                fd_m=num(op['fd_mm'] / 1000),
                fd_src=op['fd_src'],
                airy_px=num(op['airy_px']),
                diffraction=op['diffraction'],
                sharp_eff=num(op['eff_px'][0]),
                eff_px=[num(x) for x in op['eff_px']],
                miss=[[num(a), num(b)] for a, b in op['miss']] if op['miss'] else None,
                reason=op['reason'],
                mag=None if op['mag'] is None else round(op['mag'], 4),
                mag_src=op['mag_src'],
                n_eff=num(op['n_eff']),
                sensor_diag_mm=None if sd is None else round(sd, 3),
                sensor_src=ssrc,
                coc_mm=None if coc is None else round(coc, 5),
                dof_mm=num(optics.dof_mm(op['fnum'], coc, op['mag'])),
            ),
            ref=ref,
            source=cfg['source'],
            pattern=cfg['pattern'],
            noise=cfg['noise'],
            patterns=[list(p) for p in blurscale.PATTERNS],
            override=(lambda o: o and os.path.basename(o))(
                self.pin_for(cfg['override'], d, st.get('fmap') or {}, name)
            ),
        )

    def record(self, path, fr, blind):
        """ratings CSV columns (SCALE_COLS) of what the panel shows for frame path"""
        d, name = os.path.dirname(path), os.path.basename(path)
        st = STORE.folders.get(d) or {}
        fr = fr or {}
        cfg = self.settings()
        pitch, psrc = self.pitch(path, fr)
        op = blurscale.optics(fr, cfg['limits'], pitch)
        ref = self.choose(d, st, name, blind, cfg)
        rs = (
            'pattern:' + ref['pattern']
            if ref['kind'] == 'pattern'
            else ('subject:' if ref.get('subject') else 'crop:') + ref['file']
        )
        return blurscale.snapshot(cfg['limits'], pitch, psrc, op, rs)

    def noise_model(self, path):
        """blurscale.frame_noise() of frame path around its AF box (None when it cannot be measured)"""

        def make():
            d, name = os.path.dirname(path), os.path.basename(path)
            fr = (STORE.loaded(d).get('fmap') or {}).get(name) or {}
            dec = (lambda j, r: tjdec.decode(j, r, 1, gray=False)) if tjdec.available else None
            sn = fnum(fr.get('fa_sn'))
            try:
                return blurscale.frame_noise(
                    full_bytes(path),
                    parse_box(fr.get('af_boxes')),
                    fr.get('Orientation'),
                    dec,
                    sn if math.isfinite(sn) and sn > 0 else None,
                )
            except Exception as e:
                print(f'[scale] noise model of {name} failed: {e}', flush=True)
                return None

        return self.models.get(sig(path), make)

    @staticmethod
    def crop_tag(key):
        """cache tag of a crop reference key: the file's signature, and for a subject reference its selection"""
        if not key.startswith('subject:'):
            return sig(key)
        ent, _ = selected_frame(key[8:])
        return f"{sig(key[8:])}|sel|{ent and ent[5]}|{hashlib.sha1(((_ent_subj(ent) if ent else {}).get('mask') or '').encode()).hexdigest()[:12]}"

    def swatch(self, key, size, dia, target=None):
        """one swatch PNG of reference key (pattern:NAME, subject:PATH or a frame path); target: the frame on
        screen, whose noise the swatch gets (None: clean)"""

        def make_ref():
            if key.startswith('pattern:'):
                return blurscale.pattern(key[8:], size)
            path = key[8:] if key.startswith('subject:') else key
            d, name = os.path.dirname(path), os.path.basename(path)
            fr = (STORE.loaded(d).get('fmap') or {}).get(name) or {}
            if fr.get('error'):
                raise LookupError(f'{name} was not analysed: it cannot be the blur reference')
            mask = None
            if key.startswith('subject:'):
                ent, _ = selected_frame(path)
                if not ent:
                    raise LookupError(f'{name} has no selected subject')
                boxes = tuple(ent[5])
                mask = subject_cpu.unpack_mask(_ent_subj(ent).get('mask'))
            else:
                boxes = parse_box(fr.get('af_boxes'))
            if not boxes:
                raise LookupError(f'{name} has no AF box')
            dec = (lambda j, r: tjdec.decode(j, r, 1, gray=False)) if tjdec.available else None
            return blurscale.crop_reference(full_bytes(path), boxes, size, fr.get('Orientation'), dec, mask)

        tag = key if key.startswith('pattern:') else self.crop_tag(key)
        lin = self.refs.get((tag, size), make_ref)
        ts = sig(target) if target else ''

        def make_png():
            mt = self.noise_model(target) if target else None
            if mt is None:
                return blurscale.swatch_png(lin, dia, size)
            white = self.whites.get(
                (ts, size), lambda: blurscale.white_noise(size, int(hashlib.sha1(ts.encode()).hexdigest()[:8], 16))
            )
            mr = (
                None if key.startswith('pattern:') else self.noise_model(key[8:] if key.startswith('subject:') else key)
            )
            return blurscale.swatch_png(lin, dia, size, dict(white=white, target=mt, ref=mr))

        return self.pngs.get((tag, size, round(dia, 3), ts), make_png)


def parse_box(s):
    """first box of an af_boxes string 'x0,y0,x1,y1;...' as floats, or None (also for a box with no area)"""
    try:
        v = [float(x) for x in str(s).split(';')[0].split(',')]
        return v if len(v) == 4 and v[2] > v[0] and v[3] > v[1] else None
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


def auto_seed_setting():
    """the Subject mode setting 'AutoSubject' (config.json auto_seed, default off): on, the Subject mode selects a subject
    in every burst by itself (detector on a seed frame, then the track); off, a subject is selected only with T. The
    page runs the queue (index.html asKick); the server only keeps the choice"""
    v = load_config().get('auto_seed')
    return v if isinstance(v, bool) else False


def update_config(**kw):
    """read config.json, set the given keys, write it back (one writer at a time)"""
    with CONFIG_LOCK:
        c = load_config()
        c.update(kw)
        save_config(c)


RECENT_ROOTS = 4  # folders picked with "Open folder…" that are reopened at the next start


def recent_roots():
    """the saved list `roots_recent` of config.json as a list of strings (empty when missing or damaged)"""
    v = load_config().get('roots_recent')
    return [r for r in v if isinstance(r, str)] if isinstance(v, list) else []


REMOVED_RECENT = OrderedDict()  # path -> (index, path that followed it) of folders taken out of the recent list one by one; only these can be put back
REMOVED_RECENT_MAX = 20  # entries kept in REMOVED_RECENT (the oldest drop out)
RECENT_HARD_MAX = 12  # the recent list never grows past this when entries are put back (it is trimmed to RECENT_ROOTS at the next folder open)


def recent_list(local=True):
    """the recent folders for the explorer, newest first: [{path, name, parent, exists, open}]. exists: the folder is there
    now (false for an unmounted drive); open: it is one of the roots browsed now. Empty for a browser on another computer
    (the paths name this computer's folders)."""
    if not local:
        return []
    roots = set(STORE.roots)
    out = []
    for p in recent_roots():
        q = p.rstrip('/\\') or p
        out.append(
            dict(
                path=p,
                name=os.path.basename(q) or q,
                parent=os.path.dirname(q),
                exists=bool(os.path.isabs(p) and os.path.isdir(p)),
                open=p in roots,
            )
        )
    return out


def recent_remove(path):
    """take one folder out of `roots_recent` (one config write under CONFIG_LOCK); the folder, the open roots and every
    file stay as they are. -> (index it had, the path that followed it or None) or None when it is not in the list. The
    entry is remembered in REMOVED_RECENT so recent_restore can put it back."""
    with CONFIG_LOCK:
        c = load_config()
        old = (
            [r for r in c.get('roots_recent', []) if isinstance(r, str)]
            if isinstance(c.get('roots_recent'), list)
            else []
        )
        if path not in old:
            return None
        i = old.index(path)
        nxt = old[i + 1] if i + 1 < len(old) else None
        c['roots_recent'] = old[:i] + old[i + 1 :]
        save_config(c)
        REMOVED_RECENT.pop(path, None)
        REMOVED_RECENT[path] = (i, nxt)
        while len(REMOVED_RECENT) > REMOVED_RECENT_MAX:
            REMOVED_RECENT.popitem(last=False)
    return i, nxt


def recent_restore(path, index=None, before=None):
    """put a folder removed by recent_remove back into `roots_recent` (one config write under CONFIG_LOCK): just before
    `before` when that folder is still in the list, else at `index` (clamped), else at the position remembered at the
    removal. Entries opened since stay; none is dropped. -> 'restored', 'present' (it is in the list already) or None
    (it was not removed by this viewer). The folder is not opened and need not exist (an unmounted drive)."""
    with CONFIG_LOCK:
        if path not in REMOVED_RECENT:
            return None
        c = load_config()
        old = (
            [r for r in c.get('roots_recent', []) if isinstance(r, str)]
            if isinstance(c.get('roots_recent'), list)
            else []
        )
        if path in old:
            REMOVED_RECENT.pop(path, None)
            return 'present'
        i0, nxt = REMOVED_RECENT[path]
        if isinstance(before, str) and before in old:
            i = old.index(before)
        elif isinstance(index, int):
            i = min(max(index, 0), len(old))
        elif nxt in old:
            i = old.index(nxt)
        else:
            i = min(i0, len(old))
        c['roots_recent'] = (old[:i] + [path] + old[i:])[:RECENT_HARD_MAX]
        save_config(c)
        REMOVED_RECENT.pop(path, None)
    return 'restored'


PICK_LOCK = threading.Lock()  # one folder dialog at a time
PICK_TITLE = 'Open folder (Magpie viewer)'


def _pick_run(cmd, env=None):
    """-> (exit code, stdout as a path string) of one dialog program; None when it cannot run"""
    try:
        p = subprocess.run(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=1800, env=env
        )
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
        tries.append(
            [
                'osascript',
                '-e',
                'on run argv',
                '-e',
                f'POSIX path of (choose folder with prompt "{PICK_TITLE}" default location (POSIX file (item 1 of argv)))',
                '-e',
                'end run',
                start,
            ]
        )
    elif os.name == 'nt':
        ps = (
            '[Console]::OutputEncoding = [Text.Encoding]::UTF8; Add-Type -AssemblyName System.Windows.Forms; '
            '$o = New-Object System.Windows.Forms.Form -Property @{TopMost = $true}; '
            '$d = New-Object System.Windows.Forms.FolderBrowserDialog; '
            f"$d.Description = '{PICK_TITLE}'; $d.SelectedPath = $env:MAGPIE_PICK_START; "
            "if ($d.ShowDialog($o) -eq 'OK') { $d.SelectedPath } else { exit 1 }"
        )
        tries.append((['powershell', '-NoProfile', '-STA', '-Command', ps], dict(os.environ, MAGPIE_PICK_START=start)))
    elif os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'):
        tries.append(
            [
                'zenity',
                '--file-selection',
                '--directory',
                f'--title={PICK_TITLE}',
                '--filename=' + os.path.join(start, ''),
            ]
        )
        tries.append(['kdialog', '--getexistingdirectory', start, '--title', PICK_TITLE])
    else:
        return None  # no desktop session: Tk cannot open a window either
    # the fallback on every platform: Tk's folder dialog (Python's tkinter) in a child process
    tries.append(
        [
            sys.executable,
            '-c',
            'import sys, tkinter, tkinter.filedialog as fd\n'
            'r = tkinter.Tk(); r.withdraw(); r.attributes("-topmost", True)\n'
            'print(fd.askdirectory(initialdir=sys.argv[1], title=sys.argv[2], mustexist=True) or "")\n'
            'sys.exit(3)',
            start,
            PICK_TITLE,
        ]
    )
    for t in tries:
        cmd, env = t if isinstance(t, tuple) else (t, None)
        if not shutil.which(cmd[0]) and not os.path.isabs(cmd[0]):
            continue
        r = _pick_run(cmd, env)
        if r is None:
            continue
        code, out = r
        if cmd[0] == sys.executable:  # the Tk child exits 3 after printing; anything else failed
            if code == 3:
                return out
            continue
        if code == 0 and out:
            return out
        if code == 1:  # zenity, kdialog, osascript and the PowerShell dialog: cancelled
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
    def __init__(self, code, msg, suggest=None):
        super().__init__(msg)
        self.code, self.suggest = code, suggest  # suggest: a free file name for a name clash (409)


def inside(p, root):
    """p lies inside root or is root (both already resolved)"""
    p, root = os.path.normcase(str(p)), os.path.normcase(str(root))
    return p == root or p.startswith(root.rstrip(os.sep) + os.sep)


class Cull:
    """Direct transactional culling: copies (never moves) loaded frames into folders the user picks.

    The C dialog lists the folders copied into most recently (config.json `cull_recent`, newest first). A new
    folder can be anywhere outside the browsed roots, but only its last component is ever created, inside a
    parent folder that already exists, so an unmounted drive cannot silently turn into a folder on the system
    disk. Files are never overwritten and the source files are only read. Every copy attempt is appended to
    culls.csv (time, path, dest, status)."""

    def __init__(self, csv_path, src_roots, recent=None, legacy_root=None):
        self.csv_path, self.lock = csv_path, threading.Lock()
        self.batches, self.batch_seq = {}, 0  # bulk copies by id (batch_start)
        self.src_roots = [os.path.realpath(r) for r in src_roots]
        self.by_path = {}  # source path -> {dest folder: time} (copied or already there)
        self.names = {}  # (source path, dest folder) -> the copy's file name, when it is not the source's
        self.meta = {}  # (source path, dest folder) -> (size, mtime)
        self.used = {}  # dest folder -> time of the last copy into it
        if os.path.exists(csv_path):
            with open(csv_path, newline='') as f:
                # a culls.csv started before the name column has the name of later rows in the rest fields
                for r in csv.DictReader(f, restkey='_rest'):
                    if r.get('status') in ('copied', 'already'):
                        p = r['path']
                        dest = r['dest']
                        t_str = r['time']
                        self.by_path.setdefault(p, {})[dest] = t_str
                        self.used[dest] = t_str
                        nm = r.get('name') or (r.get('_rest') or [''])[0]
                        if nm and nm != os.path.basename(p):
                            self.names[(p, dest)] = nm
                        else:
                            self.names.pop((p, dest), None)
                        sz = r.get('size')
                        mt = r.get('mtime')
                        if not sz and r.get('_rest') and len(r['_rest']) >= 1:
                            sz = r['_rest'][0]
                            if len(r['_rest']) >= 2:
                                mt = r['_rest'][1]
                        if sz and str(sz).isdigit():
                            try:
                                self.meta[(p, dest)] = (int(sz), float(mt) if mt else None)
                            except ValueError:
                                pass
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
        if mounts.camera_mount(rp):
            return 'a camera mount (PTP/MTP) cannot take copies'
        return ''

    def last(self):
        """the folder of the latest copy that is still in the list, or None (every copy moves its folder first)"""
        return next((p for p in self.recent if p in self.used), None)

    def folders(self):
        out = []
        for p in self.recent:
            f = dict(
                path=p,
                name=os.path.basename(p.rstrip('/\\')) or p,
                parent=os.path.dirname(p.rstrip('/\\')),
                exists=os.path.isdir(p),
                n=0,
                free=None,
                used=self.used.get(p, ''),
                blocked='',
            )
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
                raise CullError(
                    400,
                    'type a full path, or one plain folder name (no / \\ : * ? " < > |, '
                    'no leading dot) to put it next to the selected folder',
                )
        if not os.path.isdir(p):
            if not new:
                raise CullError(404, f'folder not found: {p} (drive not mounted?)')
            parent, name = os.path.split(p)
            if safe_name(name) != name:
                raise CullError(400, f'bad folder name {name!r} (no / \\ : * ? " < > |, no leading dot)')
            if not os.path.isdir(parent):
                raise CullError(
                    404,
                    f'parent folder not found: {parent} (drive not mounted?); only the last '
                    'folder of the path is created',
                )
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
        self.recent = [p] + [x for x in self.recent if x != p][: CULL_RECENT - 1]
        update_config(cull_recent=self.recent)

    def forget(self, dest):
        with self.lock:
            if dest not in self.recent:
                raise CullError(404, 'that folder is not in the copy list')
            self.recent = [x for x in self.recent if x != dest]
            update_config(cull_recent=self.recent)
        return self.folders()

    def copy(self, src, dest, new=False, near=None, last=False, rename=False):
        with self.lock:
            if last:
                dest = self.last()
                if not dest:
                    raise CullError(412, 'no folder has been copied into yet')
            dd = self.dest_dir(dest, new, near)
            out = self.copy_into(src, dd, rename)
            self.remember(str(dd))
            return out

    @staticmethod
    def same_file(s, t):
        """whether stat results s and t are one image: the same size and time (with FAT timezone tolerance)"""
        if t.st_size != s.st_size:
            return False
        dt = abs(t.st_mtime - s.st_mtime)
        if dt <= 2:
            return True
        if dt <= 50400 and (dt % 3600 <= 2 or (3600 - (dt % 3600)) <= 2):
            return True
        return False

    def free_name(self, src, dd, s):
        """-> (name, 'already' or None) for a copy of src (stat s) into folder dd under a numbered name: the first
        NAME (n).EXT that is free, or one that already holds the same file"""
        stem, ext = os.path.splitext(os.path.basename(src))
        for n in range(1, 10000):
            nm = f'{stem} ({n}){ext}'
            t = dd / nm
            if not os.path.lexists(t):
                return nm, None
            try:
                if self.same_file(s, os.stat(t)):
                    return nm, 'already'
            except OSError:
                pass
        raise CullError(409, f'no free name for {os.path.basename(src)} in {dd.name}')

    def copy_into(self, src, dd, rename=False):
        """copy file src into folder dd (resolved, already checked by dest_dir; lock held) -> the reply dict, or
        CullError: a file of that name there is 'already' when it has the same size and time; a different file of that
        name is never overwritten: 409 with a suggested free name NAME (n).EXT, or, with rename, the copy goes to that
        name. Every attempt is appended to culls.csv"""
        s = os.stat(src)
        name = os.path.basename(src)
        status = None
        if os.path.lexists(dd / name):
            try:
                t = os.stat(dd / name)
            except OSError:
                t = None
            if t and self.same_file(s, t):
                status = 'already'
            else:
                alt, st = self.free_name(src, dd, s)
                if not rename and st != 'already':  # a numbered copy of this very file is there already
                    self.log(src, dd, 'error: a different file of that name exists')
                    raise CullError(409, f'a different file named {name} is already in {dd.name}', alt)
                name, status = alt, st
        target = dd / name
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
        self.log(src, dd, status, name, s.st_size, s.st_mtime)
        self.by_path.setdefault(src, {})[str(dd)] = time.strftime('%Y-%m-%d %H:%M:%S')
        self.used[str(dd)] = self.by_path[src][str(dd)]
        self.meta[(src, str(dd))] = (s.st_size, s.st_mtime)
        if name != os.path.basename(src):
            self.names[(src, str(dd))] = name
        else:
            self.names.pop((src, str(dd)), None)
        return dict(status=status, file=name, dest=dd.name, dest_path=str(dd), size=s.st_size)

    def batch_start(self, files, bad, dest, rename=False):
        """bulk copy: files (absolute paths of loaded frames) into folder dest (a folder of the list, else an
        absolute path or one level of a new folder, as Cull.dest_dir with new) on a background thread; bad: the
        paths already refused (counted as failed). The destination is checked here, so a refusal raises CullError
        before anything starts -> {id, n}"""
        with self.lock:
            dd = self.dest_dir(dest, new=dest not in self.recent)
            self.batch_seq += 1
            bid = f'{int(time.time())}-{self.batch_seq}'
            b = dict(
                id=bid,
                n=len(files) + len(bad),
                done=len(bad),
                copied=0,
                skipped=0,
                conflict=0,
                conflicts=[],  # the source paths of the conflicts, for a second batch with rename
                renamed=0,
                failed=len(bad),
                running=True,
                errors=list(bad[:CULL_BATCH_ERRORS]),
                cancel=False,
            )
            self.batches[bid] = b
            while len(self.batches) > CULL_BATCHES:  # the oldest finished batches go first
                old = next((k for k, v in self.batches.items() if not v['running']), None)
                if old is None:
                    break
                del self.batches[old]
        threading.Thread(target=self.batch_run, args=(b, files, dd, rename), name='cull-batch', daemon=True).start()
        return dict(id=bid, n=b['n'])

    def batch_run(self, b, files, dd, rename=False):
        """the batch thread: one file at a time under the lock, so a single copy and the batch never interleave"""
        try:
            for src in files:
                if b['cancel']:
                    break
                try:
                    with self.lock:
                        r = self.copy_into(src, dd, rename)
                    b['copied' if r['status'] == 'copied' else 'skipped'] += 1
                    b['renamed'] += r['status'] == 'copied' and r['file'] != os.path.basename(src)
                except CullError as e:
                    # a different file of that name: a conflict, never overwritten, named in errors; no room or another
                    # error: failed
                    b['conflict' if e.code == 409 else 'failed'] += 1
                    if e.code == 409:
                        b['conflicts'].append(src)
                    if len(b['errors']) < CULL_BATCH_ERRORS:
                        b['errors'].append(f'{os.path.basename(src)}: {e}')
                except OSError as e:
                    b['failed'] += 1
                    if len(b['errors']) < CULL_BATCH_ERRORS:
                        b['errors'].append(f'{os.path.basename(src)}: {type(e).__name__}: {e}')
                b['done'] += 1
            with self.lock:
                if b['copied'] or b['skipped'] or b['conflict']:
                    self.remember(str(dd))
        finally:
            b['running'] = False

    def batch_status(self, bid):
        """-> the batch's counters {id, n, done, copied, skipped (the same file is there already), conflict (a different
        file of that name is there, not overwritten), failed, running, errors}, or None (unknown id)"""
        b = self.batches.get(bid) if isinstance(bid, str) else None
        return None if b is None else {k: (list(v) if k == 'errors' else v) for k, v in b.items() if k != 'cancel'}

    def batch_cancel(self, bid):
        """stop batch bid after the file being copied -> its status, or None (unknown id)"""
        b = self.batches.get(bid) if isinstance(bid, str) else None
        if b is None:
            return None
        b['cancel'] = True
        return self.batch_status(bid)

    def log(self, src, dd, status, name='', size=None, mtime=None):
        os.makedirs(os.path.dirname(self.csv_path), exist_ok=True)
        new = not os.path.exists(self.csv_path)
        with open(self.csv_path, 'a', newline='') as f:
            w = csv.writer(f)
            if new:
                w.writerow(CULL_COLS)
            row = [
                time.strftime('%Y-%m-%d %H:%M:%S'),
                src,
                str(dd),
                status,
                '' if name == os.path.basename(src) else name,
            ]
            if size is not None:
                row.append(str(size))
                row.append(f'{mtime:.6f}' if mtime is not None else '')
            w.writerow(row)

    def culls(self, d=None):
        """-> {file name: [dest folder names]} for folder d (or {path: [...]} for all). culls.csv names paths only, so
        for folder d a copy counts only while it matches the file now at that path (copy_same): another card with the
        same file names shows no copy marks"""
        with self.lock:
            out = {}
            for p, dests in self.by_path.items():
                if d is None or os.path.normpath(os.path.dirname(p)) == os.path.normpath(d):
                    ds = [x for x in dests if d is None or self.copy_same(p, x, self.names.get((p, x)))]
                    if ds:
                        out[os.path.basename(p) if d else p] = sorted(os.path.basename(x) for x in ds)
            return out

    def copy_same(self, src, dest, name=None):
        """whether folder dest holds a copy of the file now at src: a file of that name (name: the numbered name it
        was copied as) with the same size and time (as copy_into's 'already'). A dest folder that cannot be reached (an
        unplugged drive) keeps the copy only if the source file matches the recorded size/mtime"""
        try:
            s = os.stat(src)
        except OSError:
            return False
        rec = self.meta.get((src, dest))
        if rec:
            rec_sz, rec_mt = rec
            if s.st_size != rec_sz:
                return False
            if rec_mt is not None:
                dt = abs(s.st_mtime - rec_mt)
                if dt > 2 and not (dt <= 50400 and (dt % 3600 <= 2 or (3600 - (dt % 3600)) <= 2)):
                    return False
        if not os.path.isdir(dest):
            return bool(rec)
        try:
            t = os.stat(os.path.join(dest, name or os.path.basename(src)))
        except OSError:
            return False
        return self.same_file(s, t)


read_head = cr3.read_head  # CR3 header bytes up to mdat, without the full JPEG


# the EXIF readout fields of a frame (viewer/index.html, key E) that older cache rows (before f7 + expcomp) lack:
# GET /api/exif?p=FILE reads them from the CR3 header (field/fastmeta, under a millisecond) or through exiftool
# for a JPEG; the page asks once per frame and only when the frame's row does not carry them
EXIF_KEYS = {
    'expcomp': 'ExposureCompensation',
    'CanonExposureMode': 'CanonExposureMode',
    'MeteringMode': 'MeteringMode',
    'WhiteBalance': 'WhiteBalance',
    'Quality': 'Quality',
    'time': 'SubSecDateTimeOriginal',
    'fl': 'FocalLength',
    'fnum': 'FNumber',
    'exp_s': 'ExposureTime',
    'iso': 'ISO',
    'LensModel': 'LensModel',
    'Model': 'Model',
    'ShutterMode': 'ShutterMode',
    'ContinuousDrive': 'ContinuousDrive',
    'ImageStabilization': 'ImageStabilization',
    'PictureStyle': 'PictureStyle',
    'HighISONoiseReduction': 'HighISONoiseReduction',
    **{k: k for k in fastmeta.KEYS},
}


def exif_fields(path):
    """the EXIF_KEYS of one frame as the frame rows name them (missing tags left out)"""
    from field import fastmeta, meta

    if path.lower().endswith(('.jpg', '.jpeg')):
        if frame._ET is None:
            frame._ET = meta.ExifTool()  # OSError without exiftool: the handler answers 422
        e = frame._ET.meta_file(path)
    elif orf.is_orf(path):
        e = orf.read(path)
    else:
        head = cr3.read_head(path)
        e, _ = fastmeta.get(None, os.path.basename(path), head, extra=True, path=path)
    return {k: e[t] for k, t in EXIF_KEYS.items() if e.get(t) is not None}


def readout_class(path):
    """Sensor depth and its provenance, display only; never used by noise or scores."""
    try:
        return readout.inspect(path).as_dict()
    except (rawcrop.Unavailable, fastmeta.Unsupported, OSError, ValueError, subprocess.SubprocessError) as e:
        reason = f'Sensor readout unavailable: {e}'
        print(f'{os.path.basename(path)}: {reason}', file=sys.stderr)
        return readout.Result(None, 'error', reason).as_dict()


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
    if orf.is_orf(path):
        return shrink(orf.preview_jpeg(path), 1620)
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


def jpeg_upright_tag(jpg):
    """the JPEG bytes with the EXIF Orientation tag set to 1 (no change when the tag is absent or already 1).
    The page decodes the image with createImageBitmap(..., imageOrientation: 'none') and rotates it itself from
    the frame row's Orientation (the maker-note or EXIF value), but Chrome applies the EXIF tag anyway: a camera
    JPEG shot in portrait (tag 6 or 8) came out already rotated and was then rotated and stretched a second time.
    The tag is one byte pair inside the APP1 segment, so the pixels are not recompressed. Input: JPEG bytes.
    Returns: bytes of the same length."""
    if jpg[:2] != b'\xff\xd8':
        return jpg
    i, n = 2, len(jpg)
    while i + 4 <= n and jpg[i] == 0xFF:
        m = jpg[i + 1]
        if m == 0xDA or m == 0xD9:  # scan data or end: no EXIF after this
            break
        ln = int.from_bytes(jpg[i + 2 : i + 4], 'big')
        if m == 0xE1 and jpg[i + 4 : i + 10] == b'Exif\0\0':
            t = i + 10  # the TIFF header
            bo = 'little' if jpg[t : t + 2] == b'II' else 'big' if jpg[t : t + 2] == b'MM' else None
            if bo is None:
                return jpg
            ifd = t + int.from_bytes(jpg[t + 4 : t + 8], bo)
            if ifd + 2 > n:
                return jpg
            for k in range(int.from_bytes(jpg[ifd : ifd + 2], bo)):
                e = ifd + 2 + 12 * k
                if e + 12 <= n and int.from_bytes(jpg[e : e + 2], bo) == 0x0112:
                    if int.from_bytes(jpg[e + 8 : e + 10], bo) == 1:
                        return jpg
                    out = bytearray(jpg)
                    out[e + 8 : e + 10] = (1).to_bytes(2, bo)
                    return bytes(out)
            return jpg
        i += 2 + ln
    return jpg


def full_bytes(path):
    """the full-size JPEG of a frame (the CR3's embedded one, an ORF's analysed image, else the JPEG file itself),
    with its EXIF Orientation tag reset (jpeg_upright_tag): the page turns the pixels by the frame row's Orientation"""
    if path.lower().endswith('.cr3'):
        try:
            return jpeg_upright_tag(cr3.read_cr3(path)[1])
        except ValueError:  # no full-size JPEG (HDR PQ): the preview, as /api/prvw serves it
            return preview_bytes(path)
    if orf.is_orf(path):  # the image the analysis measures (developed RAW, or the preview)
        return jpeg_upright_tag(orf.image_jpeg(path))
    return jpeg_upright_tag(open(path, 'rb').read())


def raw_full(path, view_pass=False, tone='exp', ev=0.0):
    """(JPEG bytes, reason) of the experimental RAW view of a frame (rawrender.full_jpeg, the full decode;
    view_pass: with the view pass, field/viewpass.py; tone: 'exp' Exposure Tone or 'std' Matched Tone;
    ev: physical exposure compensation in stops).
    A file that cannot be rendered gives the display JPEG and the reason (str of rawcrop.Unavailable), sent to the
    page as X-Raw-Fallback; the reason is '' when the RAW view was made."""
    try:
        return rawrender.full_jpeg(path, False, view_pass, tone, ev=ev), ''
    except rawcrop.Unavailable as e:
        why = ' '.join(str(e).split()).encode('ascii', 'replace').decode()[:200]  # one header line, ASCII
        return display_bytes(path), why or 'RAW unavailable'


def raw_full_rgba(path, view_pass=False, tone='exp', ev=0.0):
    """(RGBA bytes, width, height) of the RAW view of a frame, for GET /api/full?fmt=rgba (the same render as raw_full,
    uncompressed, with an opaque alpha channel so the page builds an ImageData from it without a conversion loop), or
    None when the frame has no RAW view (rawcrop.Unavailable: the caller then serves raw_full's JPEG fallback)"""
    try:
        rgb = rawrender.render(os.fspath(path), False, view_pass, tone, ev=ev)
    except rawcrop.Unavailable:
        return None
    h, w = rgb.shape[:2]
    out = np.empty((h, w, 4), np.uint8)
    n = max(
        1, min(16, os.cpu_count() or 1)
    )  # row slabs copied in parallel: the strided copy of 134 MB is slow on one thread

    def fill(i):
        sl = slice(i * h // n, (i + 1) * h // n)
        out[sl, :, :3] = rgb[sl]
        out[sl, :, 3] = 255

    with ThreadPoolExecutor(n) as ex:
        list(ex.map(fill, range(n)))
    return out.reshape(-1).data, w, h


def display_bytes(path):
    """the JPEG the viewer shows at every zoom: an ORF's embedded camera JPEG (the develop is for the analysis
    only, so the tone never jumps when the zoom swaps images), anything else as full_bytes"""
    if orf.is_orf(path):
        return jpeg_upright_tag(orf.preview_jpeg(path))
    return full_bytes(path)


IMAGE_V = 'img5'  # img5: Dual-illuminant color matrix (warm WB green removal) & exposure compensation (ev); img4: Exposure Tone; img3: full JPEGs upright-tagged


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

    def clear(self):
        with self.lock:
            self.d.clear()

    def peek(self, k):
        """the value of k (now the most recent), or None; adds nothing"""
        with self.lock:
            if k not in self.d:
                return None
            self.d.move_to_end(k)
            return self.d[k]

    def put(self, k, v):
        with self.lock:
            self.d[k] = v
            self.d.move_to_end(k)
            while len(self.d) > self.n:
                self.d.popitem(last=False)


class LRUOnce(LRU):
    """an LRU whose get computes a missing key once: a second request for a key that is being computed waits for the
    first one and takes its result (a failed computation is retried by the waiter). hits and misses count the gets
    that found the value (or waited for it) and those that ran make()"""

    def __init__(self, n):
        super().__init__(n)
        self.busy, self.hits, self.misses = {}, 0, 0

    def get(self, k, make):
        while True:
            with self.lock:
                if k in self.d:
                    self.d.move_to_end(k)
                    self.hits += 1
                    return self.d[k]
                ev = self.busy.get(k)
                if ev is None:
                    ev = self.busy[k] = threading.Event()
                    self.misses += 1
                    break
            ev.wait()
        try:
            v = make()
        except BaseException:
            with self.lock:
                self.busy.pop(k, None)
            ev.set()
            raise
        with self.lock:
            self.d[k] = v
            while len(self.d) > self.n:
                self.d.popitem(last=False)
            self.busy.pop(k, None)
        ev.set()
        return v


DiskMonitor = drivespeed.DiskMonitor  # the drive read rates and the slow-drive verdict (field/drivespeed.py)


class Store:
    """cache of frame.analyse rows + per-folder burst analysis.

    A folder is analysed in one pass: the box-only analysis (about 40 ms per frame on 14 workers) streams, the
    frames analysed so far are re-scored (every SCORE_FIRST to SCORE_EVERY s, longer for a big folder) and reach the page as deltas (rev). There is no
    subject stage in it: the subject networks run only when the user selects a subject in a burst (POST
    /api/track), for that burst's frames alone (track_burst)."""

    def __init__(self, roots, jobs, det_mode='exact', box=None, det_off='', nn_on=True, forced='', jobs_forced=False):
        # lexical (abspath) roots: the cache keys use abspath, and symlinks placed inside a root are followed
        self.roots = list(dict.fromkeys(os.path.abspath(r) for r in roots))
        self._workers_init(jobs, jobs_forced)  # self.jobs: the pool size; the runtime worker count (Settings)
        self.lock = threading.RLock()
        self.cache = {}
        self.index = cachematch.Index()  # name + size + mtime index of every cached row, moved folders reuse rows
        self.own = {}  # rows computed by the viewer (saved to CACHE_PATH)
        self.rgd = {}  # regdetail.key_of(path) = (folder path, file) -> Burst Registration entry dict(ok, gd_z, ref, why), field/regdetail.py (filled by pass 2)
        self.rgd_sj = {}  # the same for the Subject target's frames (their zone's registrations, field/subject_target.py; filled by its pass)
        self.folders = {}  # dir -> state dict
        self.rgd_gate = (
            threading.Lock()
        )  # orders st['rgd_want'] (the Library View asked) against the folder pass's skip (want_rgd)
        self.pool = None
        self.save_lock = threading.Lock()
        self.det_mode = det_mode
        self.det_off = det_off  # why the subject networks cannot run ('' when they can): 'disabled'
        # (--detector off, MAGPIE_DETECTOR=off, MAGPIE_SUBJECT=0), 'unavailable'
        # (no onnxruntime / ncnn or no model file), 'nn' (the Neural networks
        # setting is off: switchable)
        # the Neural networks setting (config.json neural_networks, POST /api/nn); forced: why the networks are
        # off whatever the setting says (--detector off, MAGPIE_DETECTOR=off, MAGPIE_SUBJECT=0), '' when it is not
        self.nn_on, self.nn_forced = bool(nn_on), forced if det_off == 'disabled' else ''
        self.eng_forced = {}  # settings an environment variable forces: id -> 'NAME=value' (main)
        self.box = box or boxbackend.require()  # the box backend (boxbackend.resolve's dict)
        self.refreshing = set()  # sigs being re-analysed with the active box backend
        self.closing = False  # set at exit
        self.tree_index = None
        self.preparation = dict(state='idle', folders=0, total=0, done=0, skipped=0, errors=[])
        self.prepare_cancel = threading.Event()
        self.det_warmed = False  # the detector warm-up has started (_det_warm), at most once
        self.disk_monitor = DiskMonitor()
        # occluder tile rejection in the Subject mode: experimental, so off until switched on in the settings page
        # (config.json occluder_reject, POST /api/occluder)
        set_occ_reject(bool(load_config().get('occluder_reject', False)))
        # Motion measurements (Blur Meter): experimental, off until switched on in the settings page (config.json blur_meter,
        # POST /api/blurmeter)
        set_blur_meter(bool(load_config().get('blur_meter', False)))
        t0 = time.time()
        cache, own, nseeds, self.index = self._seed_rows(self.roots)
        self.cache.update(cache)
        self.own.update(own)
        print(
            f'cache: {len(self.cache)} rows under the roots from {nseeds} files ({time.time() - t0:.1f} s)',
            file=sys.stderr,
        )
        threading.Thread(target=self._score_loop, daemon=True).start()
        threading.Thread(target=self._warm_pool, daemon=True).start()

    @property
    def nn_hide(self):
        """the subject networks cannot be used: turned off (--detector off, the setting) or not installed"""
        return bool(self.det_off) or not self.nn_on

    def nn_loaded(self):
        """this process holds a subject-network session (field/subject)"""
        sub = sys.modules.get('field.subject')
        return bool(sub is not None and (sub._sess is not None or sub._sess1 is not None))

    def nn_state(self):
        """the Neural networks setting for /api/folder and /api/status: on (in effect), setting (the saved
        switch), forced (why the networks are off whatever the setting, '' when switchable), state (det_off),
        loaded (nn_loaded)"""
        return dict(
            on=not self.nn_hide, setting=self.nn_on, forced=self.nn_forced, state=self.det_off, loaded=self.nn_loaded()
        )

    @staticmethod
    def free_session():
        """drop this process's subject-network session (field/subject), and the shared GPU session if one runs"""
        dbk, sub = sys.modules.get('field.det_backend'), sys.modules.get('field.subject')
        if dbk is not None:
            dbk.stop_serving()
        if sub is not None:
            sub._sess = sub._sess1 = None
            sub.drop_parallel()
            sub._failed = False
            sub._info.clear()
        import gc

        gc.collect()

    def set_nn(self, on):
        """switch the Neural networks setting (kept in config.json). Off: the session is freed and the subject
        selection (T) works with the Template Tracker and a box only. On: nothing is opened until the next
        subject selection needs a network. --detector off / MAGPIE_DETECTOR=off / MAGPIE_SUBJECT=0 win: the switch is
        then only saved. -> error text or ''"""
        on = bool(on)
        with self.lock:
            self.nn_on = on
            update_config(neural_networks=on)
            if self.det_off == 'disabled':
                return ''
            if not on:
                self.free_session()
            elif self.det_off == 'unavailable':
                self.det_off = '' if subject.installed() else 'unavailable'
        return ''

    # ---- model and backend selections (Settings dropdowns, field/engines.py) ----
    def eng_ctx(self):
        """what engines.catalog needs from this viewer"""
        from field import track

        nn = self.nn_on and not self.nn_forced
        ok = track.trackers(nn)
        why = {}
        if 'combined' not in ok:
            why['combined'] = 'the neural networks are off' if not nn else 'the sharpness library is not available'
        if 'classic' not in ok:
            why['classic'] = 'the sharpness library is not available'
        inert = {}
        off = {'nn': 'the neural networks are off', 'disabled': 'the detector is turned off'}.get(self.det_off)
        if off:
            for k in engines.DET_RESTART:
                inert[k] = off
        return dict(
            forced=self.eng_forced,
            values=dict(det_mode=self.det_mode),
            inert=inert,
            box=self.box,
            trackers=ok,
            tracker_why=why,
            nn_on=nn,
        )

    def engines_state(self):
        return dict(
            engines=engines.catalog(load_config(), self.eng_ctx()),
            det=dict(mode=self.det_mode, backend=str(subject._info.get('providers', [''])[0]), state=self.det_off),
            box=dict(name=self.box['name'], requested=self.box['requested'], reason=self.box['reason']),
        )

    def set_engine(self, sid, value):
        """apply a model or backend selection and keep it in config.json -> (error text or '', HTTP status).
        Detector mode / backend / model / provider / threads: the session is freed, the next subject selection
        opens it again with the new choice; the subject version carries the model file, so a track made with the
        old one is out of date and found again, never mixed."""
        if sid not in engines.SPEC or engines.SPEC[sid][engines.WHERE] != 'server':
            return 'unknown selection', 400
        if self.eng_forced.get(sid) or engines.env_forced(sid):
            return (
                f'{sid} is forced by {self.eng_forced.get(sid) or engines.env_forced(sid)}, which wins over the setting',
                409,
            )
        if not isinstance(value, str):
            return 'value must be a string', 400
        err = engines.check(sid, value, self.eng_ctx())
        if err:
            return err, 409
        with self.lock:
            update_config(**{engines.SPEC[sid][engines.CFG]: value})
            engines.apply_env(load_config())
            if sid == 'det_mode':
                self.det_mode = value
                os.environ['MAGPIE_DET_MODE'] = value  # read by field/subject and det_backend (and the GPU child)
            print(f'settings: {sid} = {value}', file=sys.stderr)
            if sid in engines.DET_RESTART or sid == 'det_mode':
                self.free_session()
        return '', 200

    def _seed_rows(self, roots):
        """-> (compacted rows, the viewer's own full rows, number of seed files, name index of all current rows)
        of the cached rows under roots; the index also holds the rows of other folders (cachematch)"""
        seeds = sorted(glob.glob(os.path.join(HERE, 'field', '*', 'cache.json')))
        if CACHE_DIR != CACHE_DIR_DEFAULT:  # --state-dir given: the owner's field/_viewer is private, never a seed
            seeds = [s for s in seeds if os.path.dirname(os.path.abspath(s)) != CACHE_DIR_DEFAULT]
        if CACHE_PATH not in seeds and os.path.isfile(CACHE_PATH):
            seeds.insert(0, CACHE_PATH)  # --state-dir outside field/: the viewer's own rows first
        pre = tuple(f'{af_field.CACHE_V}:{root}' for root in roots)
        cache, own, index, cur = {}, {}, cachematch.Index(), af_field.CACHE_V + ':'
        for s in seeds:
            try:
                c = json.load(open(s))
            except (OSError, ValueError) as e:
                print(f'skip seed {s}: {e}', file=sys.stderr)
                continue
            for k, r in c.items():
                cachematch.upgrade_row(r)  # a cache of the former key names still loads
                if k.startswith(pre):
                    cache[k] = compact(r)
                    if s == CACHE_PATH:
                        own[k] = r
                if k.startswith(cur) and isinstance(r, dict):
                    index.add(k, r)
        if os.environ.get('MAGPIE_DEBUG_SEEDS'):
            print('seeds: ' + ' '.join(seeds), file=sys.stderr)
        return cache, own, len(seeds), index

    def add_root(self, path):
        """browse one more folder (put first); loads its cached rows; -> its abspath.
        A folder inside a root is browsed already and adds nothing; roots inside the new folder are dropped
        (it covers them)."""
        ap = os.path.abspath(path)
        if mounts.camera_mount(ap):
            raise ValueError(mounts.CAMERA_MOUNT_MSG)
        if any(inside(ap, r) for r in self.roots):
            return ap
        with self.lock:
            known = set(self.cache)
        cache, own, _, index = self._seed_rows([ap])
        cache = {k: r for k, r in cache.items() if k not in known}  # rows of a folder inside an old root
        with self.lock:
            for k, r in cache.items():
                self.cache.setdefault(k, r)
            for k, r in own.items():
                self.own.setdefault(k, r)
            self.roots = [ap] + [r for r in self.roots if not inside(r, ap)]
            self.index = index
        print(f'root added: {ap} ({len(cache)} cached rows)', file=sys.stderr)
        return ap

    def first_frames(self, top):
        """-> the shallowest folder at or under top that holds supported RAWs (breadth-first, under the tree budget),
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
        if mounts.camera_mount(ap):
            return None
        if want_dir:
            return ap if os.path.isdir(ap) else None
        return ap if ap.lower().endswith(EXT) and os.path.isfile(ap) else None

    @staticmethod
    def _scan(d):
        """-> (sorted subfolder paths, supported RAW count) of one folder; dot entries and symlinked folders are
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
        return [os.path.join(d, x) for x in sorted(subs, key=lambda x: (x.lower(), x))], sum(
            n.lower().endswith(filetypes.SUPPORTED_RAW) for n in files
        )

    def scan_tree(self, refresh=False):
        """Start or reuse an asynchronous RAW-folder index. Only headers of directories are read; neither files
        nor symlinked directories are traversed. A new root invalidates the snapshot; partial results include only
        branches already proven to contain RAWs, so large trees stay responsive without showing empty folders."""
        with self.lock:
            roots = tuple(self.roots)
            ix = self.tree_index
            if ix and ix['roots'] == roots and (ix['state'] == 'running' or not refresh):
                return ix
            ix = dict(roots=roots, rows={}, state='running', scanned=0, errors=[])

        def run():
            try:
                todo, seen = deque(roots), set()
                while todo and not self.closing:
                    d = todo.popleft()
                    if d in seen:
                        continue
                    seen.add(d)
                    subs, names = [], []
                    try:
                        with os.scandir(d) as entries:
                            for e in entries:
                                if e.name.startswith('.'):
                                    continue
                                if e.is_dir(follow_symlinks=False):
                                    subs.append(e.path)
                                elif e.name.lower().endswith(filetypes.RAW) and e.is_file():
                                    names.append(e.name)
                        row = dict(raw=len(names), n=sum(n.lower().endswith(filetypes.SUPPORTED_RAW) for n in names))
                    except OSError as err:
                        msg = f'{d}: {err}'
                        print(f'folder scan: {msg}', file=sys.stderr)
                        with self.lock:
                            ix['errors'].append(msg)
                        continue
                    with self.lock:
                        ix['rows'][d] = row
                        ix['scanned'] += 1
                    todo.extend(sorted(subs, key=lambda p: (p.lower(), p)))
                with self.lock:
                    ix['state'] = 'cancelled' if self.closing else 'done'
            except Exception as err:
                traceback.print_exc()
                with self.lock:
                    ix['state'] = 'error'
                    ix['errors'].append(str(err))

        with self.lock:
            current = self.tree_index
            if current and current['roots'] == roots and current['state'] == 'running':
                return current
            ix['thread'] = threading.Thread(target=run, daemon=True)
            self.tree_index = ix
            ix['thread'].start()
        return ix

    def tree(self, top=None, want=None):
        """RAW-containing folders and their ancestors, in depth-first display order. n counts decodable RAWs;
        raw counts every recognized RAW format, including discovery-only ones. An index is reused until Refresh."""
        ix = self.scan_tree()
        ix['thread'].join(TREE_SECONDS)
        with self.lock:
            found = {d: dict(r) for d, r in ix['rows'].items() if r['raw']}
        out = []
        for t in [top] if top else ix['roots']:
            rows = {}
            for d, r in found.items():
                if not inside(d, t):
                    continue
                p = d
                while True:
                    dest = rows.setdefault(p, dict(n=0, raw=0, sub=0, raw_sub=0, more=False))
                    dest['sub'] += r['n']
                    dest['raw_sub'] += r['raw']
                    if p == d:
                        dest.update(n=r['n'], raw=r['raw'])
                    if p == t:
                        break
                    p = os.path.dirname(p)
            for d in sorted(
                rows, key=lambda p: tuple((s.lower(), s) for s in os.path.relpath(p, t).split(os.sep)) if p != t else ()
            ):
                rel = os.path.relpath(d, t)
                out.append(
                    dict(
                        rows[d],
                        path=d,
                        name=d if d == t else os.path.basename(d),
                        depth=0 if d == t else len(rel.split(os.sep)),
                    )
                )
        return out

    # ---- analysis ----
    def folder(self, d, background=False):
        with self.lock:
            st = self.folders.get(d)
            paths = [os.path.join(d, f) for f in frame_files(d, os.listdir(d))]
            if not background:
                self.open_dir = d
            if st and st['state'] == 'running':
                return st
            if st and st['state'] == 'done' and st['paths'] == paths and st['sigs'] == self.sigs(paths):
                return st  # else: files added, removed or changed on disk, rebuild
            m = self.meas
            if not background and m is not None and m.st == 'running' and d != self.meas_dir:
                m.stop()  # another folder starts its pass: Measure stops and the analysis resumes
            st = dict(
                state='running',
                paths=paths,
                sigs=None,
                sigs_now=[],
                done=0,
                total=len(paths),
                t0=time.time(),
                fps_samples=deque(maxlen=30),
                frames=[],
                bursts=[],
                fmap={},
                frev={},
                rev=0,
                forder=[],
                orev=0,
                mgx={},
                sj={},  # the Subject target's scored set (Store.sj_set)
                err=None,
                analysed=0,
                dirty=False,
                t_score=0.0,
                score_lock=threading.Lock(),
                box=dict(state='waiting', done=0, total=0),
                rgd=dict(state='waiting', done=0, total=0),
            )
            self.folders[d] = st
        st['thread'] = threading.Thread(target=self._run, args=(d, st), daemon=True)
        st['thread'].start()
        return st

    def prepare_state(self):
        """Snapshot of the all-roots job; errors remain available until the next run."""
        with self.lock:
            return copy.deepcopy(self.preparation)

    def prepare_roots(self, cancel=False):
        """Queue all RAW-containing folders once, analyse them sequentially using the normal pool, then save
        their thumbnails and previews in viewer state. Unsupported RAWs are counted, never fed to a decoder.
        Cancellation stops queueing new work; an already-running normal folder analysis is left intact."""
        with self.lock:
            if cancel:
                self.prepare_cancel.set()
                return self.prepare_state()
            if self.preparation['state'] in ('scanning', 'running'):
                return self.prepare_state()
            self.prepare_cancel = threading.Event()
            stop = self.prepare_cancel
            job = dict(state='scanning', folders=0, total=0, done=0, skipped=0, errors=[], current='')
            self.preparation = job
            ix = self.scan_tree(refresh=True)

        def update(**values):
            with self.lock:
                job.update(values)

        def fail(message):
            print(f'prepare roots: {message}', file=sys.stderr)
            with self.lock:
                job['errors'].append(message)

        def cancelled():
            return stop.is_set() or self.closing

        def run():
            try:
                while ix['thread'].is_alive():
                    if cancelled():
                        return
                    ix['thread'].join(0.2)
                with self.lock:
                    rows = dict(ix['rows'])
                    scan_errors = list(ix['errors'])
                for message in scan_errors:
                    fail(message)
                dirs = sorted(d for d, r in rows.items() if r['n'])
                update(state='running', total=len(dirs), skipped=sum(r['raw'] - r['n'] for r in rows.values()))
                for d in dirs:
                    if cancelled():
                        return
                    update(current=d)
                    st = self.folder(d, background=True)
                    while st['state'] == 'running':
                        if cancelled():
                            return
                        time.sleep(0.2)
                    if st.get('err'):
                        fail(f'{d}: {st["err"]}')
                    for p in st['paths']:
                        if cancelled():
                            return
                        try:
                            if not os.path.isfile(p):
                                raise ValueError('not a regular file')
                            for kind in ('thumb', 'prvw'):
                                if cancelled():
                                    return
                                prepared_image(p, kind, save=True, cancel=stop)
                            update(done=job['done'] + 1)
                        except (OSError, ValueError, RuntimeError) as err:
                            fail(f'{p}: {err}')
                    update(folders=job['folders'] + 1)
            except Exception as err:
                traceback.print_exc()
                fail(str(err))
            finally:
                update(state='cancelled' if cancelled() else 'error' if job['errors'] else 'done', current='')

        threading.Thread(target=run, daemon=True).start()
        return self.prepare_state()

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
        """the cache signatures of paths (sig_safe: a file that cannot be read gets a signature of its own, so one bad
        file never fails the folder)"""
        return [sig_safe(p) for p in paths]

    def _adopt_moved(self, d, st, sigs):
        """rows cached under another folder (the folder moved, or the disk is mounted elsewhere) for the frames of
        this folder that have none: same name, size and time; the row is stored under the new key"""
        n, t0 = 0, time.time()
        with self.lock:
            for s in sigs:
                if s in self.cache:
                    continue
                r = self.index.adopt(s)
                if r is not None:
                    r = compact(r)
                    self.cache[s] = r
                    self.own[s] = r
                    n += 1
        if n:
            st['reused'] = n
            print(
                f"{d}: {n} cached rows reused from another folder ({(time.time() - t0) * 1e3:.0f} ms)", file=sys.stderr
            )
            self.save()

    def _backfill(self, d, st):
        """pass A1: rows cached before the R5 Mark II tags existed (same CACHE_V) lack the fastmeta.KEYS columns, so
        the shot counter never reaches burst grouping. For each cached CR3 row of this folder with a key absent
        (not a value None), read the metadata head only (fastmeta.get, extra=True: header plus one ~17 KB read of the
        CTMD CameraInfo of an R5 Mark II) and add the values; a body without the tags gets None, so the row
        is not read again. The row goes to the viewer's own cache like a new row; the folder is re-scored
        (bursts regroup by the shot counter) while the rows arrive."""
        from field import fastmeta

        with self.lock:
            todo = [
                (p, s)
                for p, s in zip(st['paths'], st['sigs_now'])
                if p.lower().endswith('.cr3')
                and isinstance(self.cache.get(s), dict)
                and fastmeta.lacks_extra(self.cache[s])
            ]
        if not todo:
            return
        t0, t_save, n = time.time(), time.time(), 0

        with ThreadPoolExecutor(min(4, self.jobs)) as ex:
            for (p, s), x in zip(todo, ex.map(fastmeta.extra_values, [p for p, _ in todo])):
                if self.closing or st.get('cancel'):
                    break
                if x is None:
                    continue
                with self.lock:
                    r = self.cache.get(s)
                    if r is None:
                        continue
                    r.update(x)
                    self.own[s] = r
                n += 1
                st['dirty'] = True
                if time.time() - t_save > SAVE_EVERY:
                    self.save()
                    t_save = time.time()
        if n:
            self.save()
            ms = (time.time() - t0) * 1e3 / n
            print(f'{d}: {n} cached rows got the R5 Mark II tags ({ms:.1f} ms per frame)', file=sys.stderr)

    def _blur_fill(self, d, st):
        """lazy pass of the Motion switch: while it is on, the cached rows of this folder that the first pass left
        without the Blur Meter (blur_skip: it ran while the switch was off) get the blur_* columns. Each frame is
        decoded again at its AF box crop (fastframe.blur_row, the rating the first pass would have made) on a few
        threads; the rows go to the viewer's own cache and the folder is re-scored while they arrive. st['blurfill']
        holds done / total for the page's activity line. One pass per folder at a time; it stops when the switch goes
        off again."""
        if not blurmeter.ENABLED or st.get('blurfill_run'):
            return
        with self.lock:
            todo = [
                (p, s)
                for p, s in zip(st['paths'], st.get('sigs_now') or [])
                if isinstance(self.cache.get(s), dict) and self.cache[s].get('blur_skip')
            ]
        if not todo:
            return
        st['blurfill_run'] = True
        st['blurfill'] = dict(done=0, total=len(todo))
        t0, t_save = time.time(), time.time()
        try:
            with ThreadPoolExecutor(min(4, self.jobs)) as ex:
                futs = [ex.submit(fastframe.blur_row, p) for p, _ in todo]
                for (p, s), f in zip(todo, futs):
                    if self.closing or st.get('cancel') or not blurmeter.ENABLED:
                        for g in futs:
                            g.cancel()
                        break
                    try:
                        x = f.result()
                    except Exception:
                        x = None  # a frame that cannot be rated stays without a reading and is not tried again
                    with self.lock:
                        r = self.cache.get(s)
                        if r is not None:
                            if x:
                                r.update(x)
                            r.pop('blur_skip', None)
                            self.own[s] = r
                    st['blurfill']['done'] += 1
                    st['dirty'] = True
                    if time.time() - t_save > SAVE_EVERY:
                        self.save()
                        t_save = time.time()
            self.save()
            print(
                f"{d}: {st['blurfill']['done']} frames got the Blur Meter ({(time.time() - t0) * 1e3 / max(1, st['blurfill']['done']):.0f} ms per frame)",
                file=sys.stderr,
            )
        except Exception:
            traceback.print_exc()
        finally:
            st['blurfill'] = None
            st['blurfill_run'] = False
            st['dirty'] = True

    def close(self):
        """stop every pass and free the worker processes at exit: mark the store closing, flag each folder's pass
        cancelled, shut the box pool down without its queued frames and end its workers (SIGTERM, then SIGKILL after
        0.5 s: a worker in a long frame would keep the exit waiting), end the shared GPU session child. Nothing
        waits for a pass thread (they are daemons). Safe to call twice"""
        self.closing = True
        m = self.meas
        if m is not None:
            m.stop()
        with self.lock:
            for st in self.folders.values():
                st['cancel'] = True
            pool, self.pool = self.pool, None
        if pool is not None:
            try:
                procs = pool.close()  # waits for an executor being made, so an exit during the warm-up ends its workers
            except Exception:
                procs = []
            af_field.end_processes(procs)
        dbk = sys.modules.get('field.det_backend')
        if dbk is not None:
            try:
                dbk.stop_serving()
            except Exception:
                pass

    def _box_pool(self):
        """the box pool, made when there is none or the one there broke (a worker died: every later submit raises).
        It is a workload.ElasticPool of self.jobs workers: the worker count of Settings > Performance grows it at once
        (a shard of the missing workers) and shrinks it at the next idle point (no frame queued or running), so its
        users keep the same object. Its shards share one af_field.Tracker, magpie_tracker (which frame each worker is
        on), with a slot for every usable CPU"""
        with self.lock:
            if self.pool is not None and getattr(self.pool, '_broken', False):
                old, self.pool = self.pool, None
                self._end_pool(old)
            if self.pool is None:
                self.pool = workload.ElasticPool(
                    self._make_pool, self.jobs, self._end_pool, lambda: af_field.Tracker(self.wk_usable + 4)
                )
            else:
                self.pool.settle()
            return self.pool

    def _make_pool(self, n, tracker=None, wait=False):
        """a ProcessPoolExecutor of n box workers with its tracker (tracker, shared by the shards of the ElasticPool,
        else a new one); the workers are warmed (af_field.warm) in the background, or before returning when wait
        (Measure)"""
        tr = tracker if tracker is not None else af_field.Tracker(n + 4)
        ex = ProcessPoolExecutor(
            n, initializer=af_field.init_tracked, initargs=(tr, af_field._init_box, None, self.box['name'])
        )
        ex.magpie_tracker = tr
        fs = [ex.submit(af_field.warm) for _ in range(n)]
        if wait:
            for f in fs:
                f.result(timeout=300)
        return ex

    # Analysis workers (Settings > Performance; GET / POST /api/workers): the runtime worker count n, the experimental
    # Auto mode and Measure. n caps the frames in flight of the first pass at once (cap(), read by af_field.first_pass
    # before every submit) and sets the pool size (ElasticPool: grown at once, shrunk at an idle point). Kept in
    # <state dir>/workers.json; -j on the command line forces it (the rows are then disabled). No reading depends on it
    def _workers_init(self, jobs, forced):
        self.wk_usable = cpus.usable()
        self.wk_default = max(1, self.wk_usable - 2)
        self.wk_forced = '-j' if forced else None
        self.wk_n, self.wk_auto, self.wk_last = int(jobs), False, None
        if not forced:
            c = self._workers_load()
            if isinstance(c.get('n'), int) and not isinstance(c.get('n'), bool):
                self.wk_n = max(1, min(self.wk_usable, c['n']))
            self.wk_auto = c.get('auto') is True
            self.wk_last = c.get('measure') if isinstance(c.get('measure'), dict) else None
        self.autocap = workload.AutoCap(self.wk_default)
        self.paused = False  # Measure holds the first passes (cap() 0)
        self.meas = None  # the running or last workload.MeasureRun
        self.meas_dir = None
        self.open_dir = None  # the folder the page opened last (Measure's default)
        self.jobs = self.wk_default if self.wk_auto else self.wk_n

    @staticmethod
    def _workers_path():
        return os.path.join(CACHE_DIR, 'workers.json')

    def _workers_load(self):
        try:
            with open(self._workers_path()) as f:
                c = json.load(f)
            return c if isinstance(c, dict) else {}
        except (OSError, ValueError):
            return {}

    def _workers_save(self):
        if self.wk_forced:
            return
        os.makedirs(CACHE_DIR, exist_ok=True)
        p = self._workers_path()
        tmp = p + '.tmp'
        with open(tmp, 'w') as f:
            json.dump(dict(n=self.wk_n, auto=self.wk_auto, measure=self.wk_last), f, indent=1)
        os.replace(tmp, p)

    def cap(self):
        """frames of a first pass in flight at once now: 0 while Measure runs, Auto's cap, else n"""
        if self.paused:
            return 0
        return self.autocap.cap if self.wk_auto else self.wk_n

    def _on_cpu(self, cpu_s):
        if self.wk_auto and not self.paused:
            self.autocap.feed(cpu_s)

    def _resize(self):
        self.jobs = self.wk_default if self.wk_auto else self.wk_n
        pool = self.pool
        if pool is not None:
            pool.resize(self.jobs)

    def workers_state(self):
        pool = self.pool
        tr = getattr(pool, 'magpie_tracker', None) if pool is not None else None
        m = self.meas
        ms = m.state() if m is not None else dict(state='idle', trying=None, elapsed=0, budget=MEASURE_BUDGET)
        if ms['state'] != 'running':
            ms['result'] = self.wk_last
        return dict(
            n=self.wk_n,
            active=self.cap(),
            pool=pool.processes() if pool is not None else 0,
            busy=len(tr.busy()) if tr is not None else 0,
            size=self.jobs,
            usable=self.wk_usable,
            default=self.wk_default,
            forced=self.wk_forced,
            mb_per_worker=workload.MB_PER_WORKER,
            auto=dict(on=self.wk_auto, **self.autocap.state()),
            measure=ms,
        )

    def set_workers(self, q):
        """POST /api/workers: {n} | {auto: bool} | {measure: 'start' | 'stop', d} | {use: n} -> (error, HTTP code)"""
        if self.wk_forced:
            return 'the worker count is set by -j on the command line, which wins over this setting', 409
        running = self.meas is not None and self.meas.st == 'running'
        if 'measure' in q:
            if q['measure'] == 'stop':
                if running:
                    self.meas.stop()
                return None, 200
            if q['measure'] != 'start':
                return "measure must be 'start' or 'stop'", 400
            if running:
                return 'Measure is running already', 409
            return self._measure_start(q.get('d'))
        if running:
            return 'Measure is running: stop it first', 409
        if 'auto' in q:
            if not isinstance(q['auto'], bool):
                return 'auto must be true or false', 400
            if q['auto'] and not self.wk_auto:
                self.autocap.start()
            self.wk_auto = q['auto']
        elif 'n' in q or 'use' in q:
            v = q.get('n', q.get('use'))
            if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= self.wk_usable:
                return f'n must be a whole number from 1 to {self.wk_usable}', 400
            self.wk_n = v
            if 'use' in q:
                self.wk_auto = False
        else:
            return 'one of n, auto, measure or use is required', 400
        self._resize()
        self._workers_save()
        workload.log(f'n {self.wk_n}, auto {self.wk_auto}, pool size {self.jobs}')
        return None, 200

    def _measure_start(self, d):
        d = d if d and d in self.folders else self.open_dir
        st = self.folders.get(d) if d else None
        paths = [p for p in (st or {}).get('paths') or [] if p.lower().endswith('.cr3')]
        if not paths:
            return 'Measure needs an open folder with CR3 frames', 409
        smp = workload.sample(paths)
        cands = workload.candidates(self.wk_usable, self.wk_default, self.wk_n)

        def run(pool, todo, j, over):
            try:
                yield from af_field.first_pass(pool, cr3compat.work, todo, d, j, cancelled=over, blur=blurmeter.ENABLED)
            except CancelledError:
                return

        def done(rec):
            if rec is not None:
                self.wk_last = rec
                try:
                    self._workers_save()
                except OSError:
                    traceback.print_exc()
            self.paused = False
            if not self.closing:
                threading.Thread(target=self._warm_pool, daemon=True).start()  # the box pool back, warmed

        self.meas = m = workload.MeasureRun(
            smp,
            cands,
            lambda j: self._make_pool(j, wait=True),
            run,
            self._end_pool,
            budget=MEASURE_BUDGET,
            done=done,
        )
        self.meas_dir = d
        self.paused = True
        workload.log(f'measure: {len(smp)} frames of {d}, counts {cands}; folder analysis paused')

        def main():
            # the frames in flight finish first (at most a few seconds); then the box pool's workers are ended, so
            # that the candidates have the CPUs and the memory (the next submit after Measure makes it again)
            t_end = time.monotonic() + 15
            while self.pool is not None and self.pool.busy() and time.monotonic() < t_end and not m.stop_ev.is_set():
                time.sleep(0.1)
            if self.pool is not None:
                self.pool.retire()
            m.run()

        threading.Thread(target=main, daemon=True).start()
        return None, 200

    @staticmethod
    def _end_pool(pool):
        """drop a broken or replaced pool: shut it down without its queued tasks and end what is left of its workers"""
        procs = list((getattr(pool, '_processes', None) or {}).values())  # private, so guarded
        try:
            pool.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
        af_field.end_processes(procs)

    def _renew_pool(self, old):
        """first_pass's renew: a new box pool in place of the broken one (see _box_pool)"""
        with self.lock:
            if self.pool is old:
                self.pool = None
        self._end_pool(old)  # its workers may still be alive (a hung one was killed on purpose)
        return self._box_pool()

    def _warm_pool(self):
        """start the box pool's workers at startup, each with its imports done (af_field.warm), so that the first
        folder opened does not wait for them. Only the processes: no frame is read"""
        try:
            pool = self._box_pool()
            for f in [pool.submit(af_field.warm) for _ in range(self.jobs)]:
                f.result()
        except Exception:
            pass  # a shut-down pool (exit, cache reset): the next use makes a new one

    def _layout(self, d, st, sigs):
        """the burst layout of the folder from the file headers alone, before the first pass: one light row per file (the
        cached row's own tags, else crxfast's metadata read of the header, about 0.3 ms), one burst.group call. Publishes
        pending frames (file, burst, i, t_ms, dt_ms, time, n, pending = 1) and pending burst summaries, so that the page
        shows every burst at once while the readings are still being measured. A file the header read cannot place (a JPG
        or ORF without a cached row, a CR3 whose header does not read) is laid out as an untimed single at the end, so one
        such file no longer hides the folder's bursts until the first pass ends. Returns False, leaving the folder to the
        old progressive scoring, when the folder holds no CR3 at all. The caller sets st['layout'] before the call (the
        score loop then starts no scoring); the publish waits for a scoring already running, so it cannot overwrite the
        layout with the cached rows alone"""
        t0 = time.perf_counter()
        keys = ('file', 'dir', 'time', 'setting', 'Orientation', *fastmeta.KEYS)
        if not any(p.lower().endswith('.cr3') for p in st['paths']):
            return False
        rows = []
        for p, s in zip(st['paths'], sigs):
            r = self.cache.get(s)
            if not p.lower().endswith('.cr3'):
                if r is None or 'error' in r:
                    r = dict(file=os.path.basename(p), dir=os.path.basename(d))  # untimed: a single at the end
            elif r is None or 'error' in r or fastmeta.lacks_extra(r) or not r.get('time'):
                try:
                    if not stat.S_ISREG(os.stat(p).st_mode):  # a pipe or device would block in open() for ever
                        raise OSError('not a regular file')
                    e, _ = fastmeta.get(None, os.path.basename(p), cr3.read_head(p), extra=True, path=p)
                except fastmeta.CrxfastMissing:
                    raise
                except Exception:
                    e = {}  # an unreadable header: an untimed single; its error row comes from the first pass
                r = dict(
                    file=os.path.basename(p),
                    dir=os.path.basename(d),
                    time=e.get('SubSecDateTimeOriginal'),
                    setting=meta.settings_key(e),
                    Orientation=e.get('Orientation'),
                    **{k: e.get(k) for k in fastmeta.KEYS},
                )
            rows.append({k: r.get(k) for k in keys})
        g = B.group(pd.DataFrame(rows))
        frames, bursts = [], []
        for b, gb in g.groupby('burst', sort=True):
            n = len(gb)
            for r in gb.itertuples():
                frames.append(
                    dict(
                        file=r.file,
                        burst=int(b),
                        i=int(r.i),
                        t_ms=None if r.t_ms != r.t_ms else float(r.t_ms),
                        dt_ms=None if r.dt_ms != r.dt_ms else float(r.dt_ms),
                        time=r.time,
                        Orientation=getattr(r, 'Orientation', None),  # the page turns the preview by it
                        n=n,
                        pending=1,
                    )
                )
            bursts.append(
                dict(
                    burst=int(b),
                    first_file=gb.file.iloc[0],
                    last_file=gb.file.iloc[-1],
                    start=gb.time.iloc[0],
                    n=n,
                    dur_ms=float(gb.t_ms.max()) if gb.t_ms.max() == gb.t_ms.max() else None,
                    pending=1,
                )
            )
        fmap = {f['file']: f for f in frames}
        with st['score_lock'], self.lock:  # after a scoring of the cached rows that began before st['layout'] was set
            rev = st['rev'] + 1
            for n in fmap:
                st['frev'][n] = rev
            st['forder'], st['orev'] = [f['file'] for f in frames], rev
            st['frames'], st['bursts'], st['fmap'], st['rev'] = frames, bursts, fmap, rev
            st['layout'] = True
        sessionlog.trace(
            'layout', files=len(frames), bursts=len(bursts), dur_ms=round(1e3 * (time.perf_counter() - t0), 1)
        )
        return True

    def _run(self, d, st):
        """box-only analysis of the uncached files in name order; the score loop publishes the frames analysed so far"""
        try:
            sigs = self.sigs(st['paths'])
            st['sigs_now'] = sigs
            self._adopt_moved(d, st, sigs)
            # uncached files, and cached CR3 error rows from before cr3compat (no 'note'): those are re-read once
            todo = [
                (p, s)
                for p, s in zip(st['paths'], sigs)
                if s not in self.cache
                or ('error' in self.cache[s] and 'note' not in self.cache[s] and p.lower().endswith('.cr3'))
                or self.cache[s].get('retry')  # a timed-out read is tried again
            ]
            # set before 'done' counts the cached rows: the score loop must not publish them alone while the header scan
            # runs (the page then showed part of the folder scored and the rest as a count, and the layout replaced it)
            st['layout'] = bool(todo)
            st['done'] = len(st['paths']) - len(todo)
            st['dirty'] = True
            if todo:
                st['phase'] = 'layout'
                laid = False
                try:
                    laid = self._layout(d, st, sigs)
                except fastmeta.CrxfastMissing:
                    st['layout'] = False
                    raise
                except Exception:
                    traceback.print_exc()  # no layout: the progressive scoring shows the frames
                if not laid:
                    st['layout'] = False
                st['phase'] = ''
                if st.get('cancel'):
                    raise CancelledError
                pool, t_save = self._box_pool(), time.time()
                sessionlog.trace('pass1_start', dir=os.path.basename(d), files=len(st['paths']), todo=len(todo))
                if self.wk_auto:
                    self.autocap.start()
                rows = af_field.first_pass(
                    pool,
                    cr3compat.work,
                    [p for p, _ in todo],
                    d,
                    self.cap,  # the runtime worker count (Settings > Performance), read before every submit
                    cancelled=lambda: st.get('cancel'),  # reset_focus: the rows and this state are dropped
                    blur=blurmeter.ENABLED,
                    renew=self._renew_pool,  # a worker that dies or hangs costs one error row, not the folder
                    on_cpu=self._on_cpu,  # Auto's signal: worker CPU s per frame (never stored)
                )
                for k, r in rows:
                    p, s = todo[k]
                    with self.lock:
                        r = compact(r)
                        self.cache[s] = r
                        self.own[s] = r
                        self.index.add(s, r)  # a copy of this frame under another folder reuses the row
                    st['done'] += 1
                    st['analysed'] += 1
                    if st['analysed'] in (1, 10) or st['analysed'] % 25 == 0 or st['done'] == len(st['paths']):
                        sessionlog.trace(
                            'pass1_rows', done=st['done'], total=len(st['paths']), s=round(time.time() - st['t0'], 3)
                        )
                    st['dirty'] = True
                    if 'fps_samples' in st:
                        st['fps_samples'].append((time.monotonic(), st['done']))
                    if time.time() - t_save > SAVE_EVERY:
                        self.save()
                        t_save = time.time()
                st['phase'] = ''
                self.save()
                if self.pool is not None:
                    self.pool.settle()  # an idle point: a changed worker count takes its pool size here
            sessionlog.trace(
                'pass1_done', dir=os.path.basename(d), analysed=st['analysed'], s=round(time.time() - st['t0'], 3)
            )
            self._rgd_load(d, st)  # the registrations of an earlier run: scored in at once, nothing decoded
            st['layout'] = False  # the scored frames replace the pending ones
            self._score(st)
            stale = self._stale(st)
            st['box'] = dict(state='running' if stale else 'done', done=0, total=len(stale))
            st['sigs'] = sigs
            st['state'] = 'done'
            st['secs'] = round(time.time() - st['t0'], 1)
            print(
                f"{d}: {len(sigs)} files, {st['analysed']} analysed, {sum('error' in f for f in st['frames'])} "
                f"errors, {st['secs']} s",
                file=sys.stderr,
            )
        except Exception as e:
            if st.get('cancel'):
                st['state'] = 'cancelled'
                return
            traceback.print_exc()
            st['state'], st['err'] = 'error', f'{type(e).__name__}: {e}'
            return
        try:
            self._backfill(d, st)
        except Exception:
            traceback.print_exc()
        self._blur_fill(d, st)
        self._refresh(d, st, stale)
        try:
            self._rgd_pass(d, st)
        except Exception:
            traceback.print_exc()
            st['rgd']['state'] = 'error'  # the page stops waiting for it
            if st.get('rgd_sj'):
                st['rgd_sj']['state'] = 'error'
        self._det_warm()

    def _analysis_idle(self):
        """no folder is in its first pass, a box pass or the Burst Registration pass"""
        with self.lock:
            sts = list(self.folders.values())
        return all(
            st['state'] != 'running'
            and (st.get('box') or {}).get('state') != 'running'
            and self.rgd_status(st).get('state') not in ('waiting', 'running')
            for st in sts
        )

    def _det_warm(self):
        """once per process, after a folder's analysis is done: open the subject detector in a background thread (the
        child process, the model, the first inference), so that the first subject selection does not wait for it. Not
        when the networks are off or missing, or MAGPIE_DET_WARM=0. It waits until no analysis runs; it never blocks
        a request, and its output is dropped (subject.warm)"""
        if os.environ.get('MAGPIE_DET_WARM', '1') == '0' or self.closing or self.nn_hide or self.nn_loaded():
            return
        with self.lock:
            if self.det_warmed:
                return
            self.det_warmed = True

        def run():
            t_end = time.time() + DET_WARM_WAIT
            while not self._analysis_idle():
                if self.closing or time.time() > t_end:
                    self.det_warmed = False  # the next finished folder tries again
                    return
                time.sleep(0.5)
            if self.closing or self.nn_hide or self.nn_loaded():
                return
            t0 = time.time()
            try:
                ok = subject.warm()
            except Exception as e:
                print(f'subject networks: warm-up failed ({type(e).__name__}: {e})', file=sys.stderr)
                return
            if ok:
                print(f'subject networks: warmed up ({time.time() - t0:.1f} s)', file=sys.stderr)

        threading.Thread(target=run, daemon=True, name='det-warm').start()

    # ---- pass 2: Burst Registration (field/regdetail.py), after the first pass and the box passes ----
    def _rgd_cache(self, d, kind=af_target.KIND):
        """the folder's burst cache of one target: the AF pass's regdetail-<hash of the folder path>.json (af_target.rgd_path) or
        the subject pass's regdetail-sj-<hash>.json (subject_target.rgd_path) in the state folder, so that pruning by one
        folder's files never drops another folder's bursts and neither pass can write the other's file"""
        mod = af_target if kind == af_target.KIND else subject_target
        return regdetail.Cache(mod.rgd_path(CACHE_DIR, d))

    def _rgd_migrate(self, d):
        """one-time migration of a folder's burst cache from the single mixed file to one file per target: when the subject
        pass's file does not exist, the bursts of the AF pass's file that were registered on a zone (the reference signature
        carries '#<zone box>') are written to it. The AF file is only read here; the AF pass drops the zone bursts from it at
        its next prune. The tracked.json selections are not touched"""
        sj_path = subject_target.rgd_path(CACHE_DIR, d)
        if os.path.exists(sj_path):
            return
        old = self._rgd_cache(d, af_target.KIND)
        if not old.load():
            return
        zb = {ref: b for ref, b in old.bursts.items() if '#' in ref}
        if not zb:
            return
        new = self._rgd_cache(d, subject_target.KIND)
        new.bursts = zb
        new.dirty = True
        new.save()

    def _rgd_load(self, d, st):
        """read the folder's AF burst cache, drop what the folder no longer holds, put the registrations into self.rgd (the
        next scoring applies them). Nothing is decoded; a missing file or MAGPIE_RGD=0 does nothing, and so does a folder no Library View
        has asked about (the burst advisories are shown only there: st['rgd_want'], want_rgd). The subject pass reads its own file when it runs"""
        with self.rgd_gate:
            run = 'off' if not regdetail.enabled() else 'waiting' if st.get('rgd_want') else 'idle'
            st['rgd'] = dict(state=run, done=0, total=0)
            st['rgd_sj'] = dict(state=run, done=0, total=0)
        if not regdetail.enabled():
            if regdetail.why_off() != 'MAGPIE_RGD=0':
                print(f'{d}: Burst Registration is off: {regdetail.why_off()}', file=sys.stderr)
            return
        if run == 'idle':
            return  # no Library View has asked for the burst advisories of this folder: nothing is read or registered (want_rgd)
        try:
            sigs = [regdetail.file_sig(p) for p in st['paths']]
        except OSError:
            return
        self._rgd_migrate(d)
        cache = self._rgd_cache(d, af_target.KIND)
        if not cache.load():
            return
        cache.prune(set(sigs))
        with self.lock:  # the keys are those of the scored rows (their path), which a moved folder keeps from before
            keys = {
                regdetail.key_of(self.cache[s]['path']): g
                for s, g in zip(st['sigs_now'], sigs)
                if s in self.cache and 'path' in self.cache[s]
            }
        self.rgd.update(cache.registrations(keys))
        st['rgd_cache'] = cache

    def _rgd_publish(self, st, rg):
        """the pass's registrations are in self.rgd or self.rgd_sj: score the folder now (waits for a score run in flight, which may
        have read the older registrations) so the rev that carries them is published, and only then mark the pass
        done. /api/status never shows rgd done at a rev that lacks the registration; the page's rev check stays as is"""
        st['dirty'] = True
        try:
            self._score(st)
        except Exception:
            traceback.print_exc()
        rg['state'] = 'done'

    @staticmethod
    def rgd_status(st):
        """what /api/status shows as the folder's Burst Registration: the AF pass's state and counts, then, while the subject pass is
        waiting or running, its state and the sum of both counts; dict(state, done, total)"""
        a, s = st.get('rgd'), st.get('rgd_sj')
        if not a:
            return dict(state='off', done=0, total=0)
        if not s or a.get('state') in ('waiting', 'running') or s.get('state') not in ('waiting', 'running'):
            return dict(a)
        return dict(state=s['state'], done=a['done'] + s['done'], total=a['total'] + s['total'])

    def want_rgd(self, d):
        """the Library View asks for the burst advisories (Green Detail, Burst Octaves) of folder d: Burst Registration, the pooled noise and
        the burst-relative readings are computed only then, never when a frame is opened. Sets st['rgd_want']; a folder whose first pass is
        still running picks it up at its own pass 2, a folder that skipped pass 2 (state 'idle') runs it now on a thread (the cache of an
        earlier run is read first and costs nothing)"""
        st = self.folders.get(d)
        if not st or not regdetail.enabled():
            return
        with self.rgd_gate:
            st['rgd_want'] = True
            go = (st.get('rgd') or {}).get('state') == 'idle'
            if go:
                st['rgd'] = dict(state='waiting', done=0, total=0)
                st['rgd_sj'] = dict(state='waiting', done=0, total=0)
        if go:
            threading.Thread(target=self._rgd_start, args=(d, st), daemon=True).start()

    def _rgd_start(self, d, st):
        try:
            self._rgd_load(d, st)
            self._rgd_pass(d, st)
        except Exception:
            traceback.print_exc()
            st['rgd']['state'] = 'error'

    def _rgd_pass(self, d, st):
        """pass 2 of the folder: the AF target's Burst Registration (_rgd_pass_once with af_target) and, at the same time on
        the same pool, the subject target's (_rgd_pass_sj, its own thread, cache file and results). The AF pass never reads the selections; a selection change runs only the subject pass (zones_changed)"""
        err = []

        def sj():
            try:
                self._rgd_pass_sj(d, st)
            except Exception as e:
                traceback.print_exc()
                err.append(e)

        # the Subject pass runs beside the AF pass on the same pool, its own files
        th = threading.Thread(target=sj, daemon=True)
        th.start()
        try:
            self._rgd_pass_once(d, st, af_target.KIND)
            if st.get('dirty'):
                self._score(st)  # a pass that registered nothing (off, no rows): the table still has to be published
        finally:
            th.join()
        if err:
            raise err[0]

    def _rgd_pass_sj(self, d, st):
        """the subject target's pass, repeated while the applied selections change under it (zones_changed bumps st['zgen']): the zone
        generation st['zdone'] is the one a pass that started on the current zones has finished and the scored subject table has
        been published for; zone_merged and the Library View rows treat the zones as out of date until then. See _rgd_pass_once"""
        while True:
            zg = st.get('zgen', 0)
            self._rgd_pass_once(d, st, subject_target.KIND)
            if st.get('zgen', 0) != zg and not self.closing and not st.get('cancel'):
                continue  # the zones changed while it ran: it read the old ones
            if st.get('dirty'):
                self._score(
                    st
                )  # a pass that registered nothing (off, no selection): the table still has to read the new zones
            st['zdone'] = st.get('zgen', 0)
            return

    def _target_rows(self, kind, fr):
        """the table of one target from the folder's analysed rows fr (burst.analyse): the AF target's (af_target.rows, in place)
        or the Subject target's (subject_target.rows, a copy of the frames that have a selection); the selections are read from
        tracked.json once"""
        if kind == af_target.KIND:
            return af_target.rows(fr)
        with TRACKED_LOCK:
            tracked = tracked_load()
        # the overlays are placed on the rows being scored: the folder's stored table (st['fmap']) is empty at the first pass
        # after a start, and a selection placed on it would be dropped, leaving the folder without Subject readings. A stored
        # row with the same burst and time is kept (af_join reads the AF box's level and p from it); else burst and time only
        fm = {}
        for p, b, t in zip(fr['path'], fr['burst'], fr['time'] if 'time' in fr else [''] * len(fr)):
            d, n = os.path.dirname(str(p)), os.path.basename(str(p))
            old = ((STORE.folders.get(d) or {}).get('fmap') or {}).get(n)
            if old and old.get('burst') == int(b) and frame_id(old) == frame_id(dict(time=t)):
                fm.setdefault(d, {})[n] = old
            else:
                fm.setdefault(d, {})[n] = dict(burst=int(b), time=t)
        return subject_target.rows(fr, lambda d: tracked_folder(tracked, d, fm.get(d, {})))

    def _rgd_pass_once(self, d, st, kind=af_target.KIND):
        """pass 2 of one target: Burst Registration of the target's bursts on the box pool, after the first pass, the backfill, the
        blur fill and the re-analysis (the boxes and the base mg_p that picks each burst's reference are final). The scored
        table is rebuilt from the cached rows (the page's frames carry no box centre or noise line); a burst that the cache
        holds complete costs nothing, a grown burst registers only its new frames, a removed reference plans the burst
        again (regdetail.pass_jobs). Each finished burst goes into the target's registrations (self.rgd for the AF target, self.rgd_sj
        for the Subject target) and marks the folder for re-scoring, so mg_p, the levels and the rank move while the pass runs; the
        cache is saved every SAVE_EVERY s and at the end. The pass reads and writes only its own target's cache file.
        st['rgd'] (AF) or st['rgd_sj'] (Subject) = dict(state, done, total) in bursts is what /api/status shows (rgd_status);
        MAGPIE_RGD=0 skips the pass"""
        sk = 'rgd' if kind == af_target.KIND else 'rgd_sj'
        rgd = self.rgd if kind == af_target.KIND else self.rgd_sj
        mod = af_target if kind == af_target.KIND else subject_target
        if not regdetail.enabled() or self.closing or st.get('cancel'):
            st[sk]['state'] = 'off' if not regdetail.enabled() else 'cancelled'
            return
        with self.rgd_gate:
            if not st.get(
                'rgd_want'
            ):  # the burst advisories are for the Library View: opening a frame registers nothing
                st[sk] = dict(state='idle', done=0, total=0)
                return
            rg = st[sk] = dict(state='running', done=0, total=0)
        try:
            sigs = [regdetail.file_sig(p) for p in st['paths']]
        except OSError:
            rg['state'] = 'done'
            return
        with self.lock:
            rows = [dict(self.cache[s]) for s in st['sigs_now'] if s in self.cache]
        rows = [r for r in rows if 'error' not in r]
        if not rows:
            rg['state'] = 'done'
            return
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            df = pd.DataFrame(rows)
            for c, v in NOBOX_COLS.items():
                if c not in df.columns:
                    df[c] = v
            fr = self._target_rows(kind, B.analyse(df))
            if not len(
                fr
            ):  # no frame has this target: nothing to register, and no registration of an earlier one stays
                gone = bool(rgd)
                rgd.clear()
                if gone:
                    self._rgd_publish(st, rg)
                rg['state'] = 'done'
                return
            rawgate.score_frames(fr)  # the base mg_p, no burst term: it picks the references
        sig_of = {os.path.abspath(p): g for p, g in zip(st['paths'], sigs)}
        fsigs = [sig_of.get(os.path.abspath(p)) for p in fr['path']]
        keep = [i for i, g in enumerate(fsigs) if g is not None]
        fr, fsigs = fr.iloc[keep].reset_index(drop=True), [fsigs[i] for i in keep]
        fsigs = mod.sigs(
            fr, fsigs
        )  # the Subject target's frames register on the zone's crop: the signature names the zone
        cache = st.pop('rgd_cache', None) if kind == af_target.KIND else None
        if cache is None:
            cache = self._rgd_cache(d, kind)
            cache.load()
        cache.prune((set(sigs) | set(fsigs)) if kind == af_target.KIND else set(fsigs))
        jobs = regdetail.pass_jobs(fr, cache, fsigs)
        keys = {regdetail.key_of(p): g for p, g in zip(fr['path'], fsigs)}
        if kind != af_target.KIND:
            now = set(keys)
            for k in [
                k for k in rgd if k not in now
            ]:  # a frame whose selection is gone has no registration of the zone
                rgd.pop(k, None)
            have = cache.registrations(keys)
            for k in now:  # a registration of another zone of the frame is not this one's: until its own is read, none
                if k not in have:
                    rgd.pop(k, None)
        rg['total'] = len(jobs)
        if not jobs:
            on = ((fr['af_mode'] == 'single') | (fr['zone_box'] != '')).to_numpy()
            rg['done'] = rg['total'] = int(len(np.unique(rawgate.burst_keys(fr)[on])))  # all from the cache
            cache.save()
            reg = cache.registrations(keys)
            rgd.update(regdetail.settle(fr, keys, reg, jobs))
            rgd.update(reg)
            self._rgd_publish(st, rg)
            return
        n = sum(len(j['todo']) + (j['ref'] is None) for j in jobs)
        print(f'{d}: registering {len(jobs)} bursts ({n} tasks, {kind})', file=sys.stderr)
        t0 = t_save = time.time()
        pool = self._box_pool()
        try:
            for j in regdetail.run_pass(
                pool, jobs, cache, self.jobs + 2, cancelled=lambda: self.closing or st.get('cancel')
            ):
                rg['done'] += 1
                rgd.update(cache.registrations(keys))
                st['dirty'] = True
                if time.time() - t_save > SAVE_EVERY:
                    cache.save()
                    t_save = time.time()
        except CancelledError:
            cache.save()
            rg['state'] = 'cancelled'
            return
        except Exception:
            cache.save()
            rg['state'] = 'error'
            raise
        cache.prune((set(sigs) | set(fsigs)) if kind == af_target.KIND else set(fsigs))
        cache.save()
        reg = cache.registrations(keys)
        rgd.update(regdetail.settle(fr, keys, reg, jobs))  # frames of bursts with no reference: ok 0 and a why
        rgd.update(reg)
        self._rgd_publish(st, rg)
        bad = [j for j in jobs if j['plan'] and 'error' in j['plan']]
        for j in bad[:5]:
            print(f"error: burst {j['burst']}: {j['plan']['error']}", file=sys.stderr)
        print(f'{d}: Burst Registration {len(jobs)} bursts ({kind}) in {time.time() - t0:.1f} s', file=sys.stderr)

    # ---- re-analyse cached rows of a removed box backend or an older library model in the background ----
    def _stale(self, st):
        """(path, sig) of the folder's cached rows that the box features do not accept (boxbackend.compatible:
        rows of the removed python / numpy backends, an older library model), in name order, leaving out rows
        already being re-analysed"""
        with self.lock:
            return [
                (p, s)
                for p, s in zip(st['paths'], st['sigs_now'])
                if s in self.cache and s not in self.refreshing and not boxbackend.compatible(self.cache[s])
            ]

    def _refresh(self, d, st, todo):
        """pass A2: re-analyse the stale rows with the active box backend. Until its new row arrives, a frame
        keeps its old row (shown as before)."""
        if not todo:
            return
        box = st['box']
        with self.lock:
            self.refreshing.update(s for _, s in todo)
        t0, t_save = time.time(), time.time()
        print(f"{d}: re-analysing {len(todo)} cached frames with the {self.box['name']} box features", file=sys.stderr)
        try:
            pool = self._box_pool()
            for (p, s), r in zip(
                todo,
                pool.map(
                    cr3compat.work,
                    [p for p, _ in todo],
                    [True] * len(todo),
                    [blurmeter.ENABLED] * len(todo),
                    chunksize=2,
                ),
            ):
                if self.closing or st.get('cancel'):
                    break
                with self.lock:
                    self.refreshing.discard(s)
                    if 'error' not in r:
                        r = compact(r)
                        self.cache[s] = r
                        self.own[s] = r
                box['done'] += 1
                st['dirty'] = True
                if time.time() - t_save > SAVE_EVERY:
                    self.save()
                    t_save = time.time()
            self.save()
            print(
                f"{d}: {box['done']} frames re-analysed with the {self.box['name']} box features in "
                f"{time.time() - t0:.1f} s",
                file=sys.stderr,
            )
        except Exception:
            traceback.print_exc()
        finally:
            with self.lock:
                self.refreshing.difference_update(s for _, s in todo)
            box['state'] = 'done'
            st['dirty'] = True

    def zones_changed(self, d):
        """the applied selections of folder d changed (tracked_save): the Subject Fusion zones that frames are scored
        on (subject_target.rows) may differ, so the folder is scored again and, once the folder's own passes are over, Burst Registration
        runs again on the zones (a burst already registered on the same zones is read from its cache and costs nothing)"""
        st = self.folders.get(d)
        if not st or not st.get('fmap'):
            return
        st['dirty'] = True
        st['zgen'] = (
            st.get('zgen', 0) + 1
        )  # the zones the table was scored on are out of date until a pass that started after this ends
        if st.get('state') != 'done' or self.rgd_status(st).get('state') in ('running', 'waiting'):
            return  # the folder's first pass reads the zones when it gets to Burst Registration (_rgd_pass runs again if it began before)
        threading.Thread(target=self._rgd_again, args=(d, st), daemon=True).start()

    def _rgd_again(self, d, st):
        try:
            self._rgd_pass_sj(d, st)
        except Exception:
            traceback.print_exc()
            st['rgd_sj']['state'] = 'error'

    def _score(self, st):
        """burst analysis of the folder's rows so far; frames whose output changed get the new rev"""
        t0 = time.time()
        with st['score_lock']:
            st['dirty'] = False
            with self.lock:  # copies: the detector pass updates rows meanwhile
                rows = [dict(self.cache[s]) for s in st['sigs_now'] if s in self.cache]
            good = [r for r in rows if 'error' not in r]
            errs = {r['file']: r for r in rows if 'error' in r}
            t_sc = time.perf_counter()
            frames, bursts, mgx, sj = self.score(good, errs)
            sessionlog.trace(
                'score', rows=len(rows), bursts=len(bursts), dur_ms=round(1e3 * (time.perf_counter() - t_sc), 1)
            )
            sj = self.sj_set(sj)
            for f in (
                frames
            ):  # the Subject target's reading of the frame, beside the AF target's (the AF row is never replaced)
                f['sj'] = sj['view'].get(f['file'])
            fmap = {f['file']: f for f in frames}
            with self.lock:
                rev = st['rev'] + 1
                old = st['fmap']
                changed = [n for n, f in fmap.items() if old.get(n) != f]
                for n in changed:
                    st['frev'][n] = rev
                forder = [f['file'] for f in frames]
                if forder != st['forder']:  # frames added or regrouped: the page needs the new order
                    st['forder'], st['orev'] = forder, rev
                    changed = changed or forder
                if changed or bursts != st['bursts']:
                    st['rev'] = rev
                st['frames'], st['bursts'], st['fmap'], st['mgx'] = frames, bursts, fmap, mgx
                st['sj'] = sj
            log_roi(rev, old, fmap, changed)
            st['t_score'] = time.time()
            st['score_secs'] = st['t_score'] - t0

    SJ_KEYS = (
        'mg_p',
        'level',
        'fa_p',
        'rank',
        'n_ranked',
        'n',
        'mg_model',
        'mg_why',
        'zone_box',
        'zone_src',
        'roi_src',
        'roi_mask',
        'roi_poly',
        'cam_box',
        'rgd_ok',
        'rgd_ref',
        'rgd_why',
        'gd_z',
        'gd_rel',
        'bl_x',
        'bl_rel',
        'bl_term',
        'levels',
        'mg_cap',
        'mg_level',
        'mg_p_base',
        'precap',
        'mg_airy',
        'mg_box_src',
        'mg_tile75',
        'mg_p_lvl',
        'mg_e',
        'mg_uabs',
        'raw_gate',
        'raw_why',
        'fa_tile75',
        *BLUR_COLS,
    )  # the columns of a frame's Subject reading (the frame's 'sj' dict): the same names as the AF row (level, p, rank, n, why, caps,
    # Burst Registration terms, Blur Meter), so that the page reads either target with one function; BLUR_COLS here are the zone's

    @classmethod
    def sj_set(cls, sj):
        """the Subject target's scored set (score's sj, or None) as dict(fmap {file: row}, mgx {file: explain dict}, bursts, view
        {file: the frame's 'sj' dict, the columns SJ_KEYS of its row}); empty maps when no frame has a selection"""
        if not sj:
            return dict(fmap={}, mgx={}, bursts=[], view={})
        fmap = {f['file']: f for f in sj['frames']}
        return dict(
            fmap=fmap,
            mgx=sj['mgx'],
            bursts=sj['bursts'],
            view={n: {k: f.get(k) for k in cls.SJ_KEYS} for n, f in fmap.items()},
        )

    def _score_loop(self):
        """re-score folders whose rows changed. Scoring is Python work under the GIL (about 2.5 s for 3,500
        frames), so while a folder is loading, which the page waits on, only running folders are scored"""
        while True:
            time.sleep(0.25)
            sts = list(self.folders.values())
            loading = any(st['state'] == 'running' for st in sts)
            pool = self.pool
            if pool is not None and not loading:
                pool.settle()  # a worker count changed between passes takes its pool size when the pool is idle
            for st in sts:
                running = st['state'] == 'running'
                if (
                    st['dirty']
                    and st['sigs_now']
                    and st['done'] > 0  # rows to show: an empty first scoring would only delay the first real one
                    and time.time() - st['t_score'] >= min(SCORE_EVERY, max(SCORE_FIRST, 3 * st.get('score_secs', 0)))
                    and not (running and st.get('layout'))  # the layout stands until the first pass is done
                    and (running or not loading)
                    and not st['score_lock'].locked()
                ):
                    try:
                        self._score(st)
                    except Exception:
                        traceback.print_exc()

    def set_occ(self, on):
        """switch the experimental occluder tile rejection on or off (kept in config.json): it is part of the
        subject measurement (track_burst), whose version carries it, so a track made before is found again"""
        set_occ_reject(on)
        update_config(occluder_reject=subject_cpu.REJECT)

    def set_blur(self, on):
        """switch the Motion measurements (Blur Meter) on or off (kept in config.json). On: every open folder starts the
        lazy fill of its rows that lack the readings (_blur_fill), the shown folder first because the page opened it last
        is not known here, so all of them, one thread each. Off: the running fill stops and nothing is rated any more"""
        set_blur_meter(on)
        update_config(blur_meter=blurmeter.ENABLED)
        if blurmeter.ENABLED:
            for d, st in list(self.folders.items()):
                if st.get('state') == 'done':
                    threading.Thread(target=self._blur_fill, args=(d, st), daemon=True).start()

    def score(self, rows, errs):
        """score the folder's rows for both targets -> (frames, bursts, mgx, sj). The AF target (af_target.rows) rates every frame
        on its camera AF box; the Subject target (subject_target.rows) the frames that have a selection, on their zone; each goes
        through the same score_target with its own Burst Registration entries (self.rgd, self.rgd_sj) and the two tables share only
        the decoded rows and the burst partition (burst.analyse, run once). frames, bursts, mgx: the AF target's, as before; sj:
        dict(frames, bursts, mgx) of the Subject target, or None when no frame has one"""
        if not rows:
            return self.merge_errors([], errs), [], {}, None
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            df = pd.DataFrame(rows)
            for c, v in NOBOX_COLS.items():  # a folder where no frame has an AF box (manual focus, bodies
                if c not in df.columns:  # that record no AF area) lacks the box feature columns
                    df[c] = v
            fr0 = B.analyse(df)
            fs = self._target_rows(subject_target.KIND, fr0)  # a copy: the AF table below changes fr0
            frames, bursts, mgx = score_target(self._target_rows(af_target.KIND, fr0), self.rgd, FRAME_COLS, BURST_COLS)
            sj = None
            if len(fs):
                sj = dict(
                    zip(
                        ('frames', 'bursts', 'mgx'),
                        score_target(fs, self.rgd_sj, FRAME_COLS, BURST_COLS),
                    )
                )
        return self.merge_errors(frames, errs), bursts, mgx, sj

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

    def save(self):
        with self.save_lock:
            os.makedirs(CACHE_DIR, exist_ok=True)
            with self.lock:
                out = {k: {kk: jsonable(vv) for kk, vv in r.items()} for k, r in self.own.items()}
            tmp = CACHE_PATH + '.tmp'
            with open(tmp, 'w') as f:
                json.dump(out, f)
            os.replace(tmp, CACHE_PATH)

    def reset_focus(self, restart=None, wait=60.0):
        """drop every analysed row (the memory copy and cache.json) and analyse the loaded folders again: the
        first pass of each starts over, the page sees it in the activity area. A pass or a box re-analysis that is
        running is cancelled first: its state is flagged (its loop stops at the next frame), the worker pool is
        shut down without the queued frames, and the threads are joined for up to `wait` s before anything is
        cleared, so no late row lands in the emptied cache. restart: the folder to analyse again (None: every
        folder that was loaded; a folder not restarted is analysed when it is opened next) -> the folders dropped"""
        with self.lock:
            sts = list(self.folders.items())
            for _, st in sts:
                st['cancel'] = True
            pool, self.pool = self.pool, None
        if pool is not None:
            pool.shutdown(wait=False, cancel_futures=True)
        t_end = time.time() + wait
        for _, st in sts:
            th = st.get('thread')
            if th is not None and th.is_alive():
                th.join(max(0.0, t_end - time.time()))
            while (
                (st.get('box') or {}).get('state') == 'running' and st['state'] != 'cancelled' and time.time() < t_end
            ):
                time.sleep(0.05)  # a box re-analysis on another thread stops at its next frame
        with self.save_lock:
            with self.lock:
                self.cache.clear()
                self.own.clear()
                self.index = cachematch.Index()
                self.refreshing.clear()
                self.folders.clear()
                pool, self.pool = self.pool, None
            if pool is not None:
                pool.shutdown(wait=False, cancel_futures=True)
            for f in (CACHE_PATH, CACHE_PATH + '.tmp'):
                try:
                    os.remove(f)
                except OSError:
                    pass
        for d, _ in sts:
            if restart in (None, d) and os.path.isdir(d):
                self.folder(d)
        return [d for d, _ in sts]

    def cache_rows(self):
        """-> (rows in memory, rows the viewer computed itself (cache.json))"""
        with self.lock:
            return len(self.cache), len(self.own)


def frame_files(d, names):
    """CR3s, plus JPGs that have no CR3 of the same name (as af_field.find). Every such name is listed, whatever it
    is (a dangling link, a pipe, a folder): the first pass gives it an error row (af_field._work), it never fails the folder"""
    names = [n for n in names if n.lower().endswith(EXT) and not n.startswith('.')]
    raws = {os.path.splitext(n)[0] for n in names if n.lower().endswith(filetypes.SUPPORTED_RAW)}
    return sorted(n for n in names if n.lower().endswith(filetypes.SUPPORTED_RAW) or os.path.splitext(n)[0] not in raws)


STORE = None
RATES = None
PAIRS = None  # pairs.Manager: Pair Rating's bursts and picks.csv (GET/POST /api/pair/*, page /pairs.html)
CULL = None


SCALE = BlurScale()
TREE_DIRS = 3000  # first-folder lookup: maximum directories scanned
TREE_SECONDS = 0.8  # first-folder lookup and initial tree-index wait, seconds
THUMBS = LRU(6000)
PRVWS = LRUOnce(300)  # the previews of GET /api/prvw: a prefetch and the request after it share one compute
PREPARED_LOCK = threading.Lock()
PREPARED_GENERATION = [0]  # reset invalidates disk writes whose decode was already in flight


def prepared_image(path, kind, save=False, cancel=None):
    """Image bytes from the persistent preparation cache, else the normal decoder. Only Prepare all writes
    these files; ordinary browsing reuses them without filling the disk. Keys include source signature and
    IMAGE_V. A source change cannot reuse another image. Atomic writes live under --state-dir, never the roots."""
    key = hashlib.sha256((sig(path) + IMAGE_V + kind).encode()).hexdigest() + '.jpg'
    folder = os.path.join(CACHE_DIR, 'previews')
    dst = os.path.join(folder, key)
    generation = PREPARED_GENERATION[0]
    try:
        with open(dst, 'rb') as f:
            return f.read()
    except FileNotFoundError:
        pass
    body = thumb_bytes(path) if kind == 'thumb' else preview_bytes(path)
    if save:
        with PREPARED_LOCK:
            if generation != PREPARED_GENERATION[0] or (cancel is not None and cancel.is_set()):
                return body
            os.makedirs(folder, exist_ok=True)
            tmp = None
            try:
                with tempfile.NamedTemporaryFile(dir=folder, delete=False) as f:
                    tmp = f.name
                    f.write(body)
                os.replace(tmp, dst)
            finally:
                if tmp and os.path.exists(tmp):
                    os.unlink(tmp)
    return body


# the r values of GET /api/full: the RAW view, and the RAW view + view pass
RAW_VIEWS = ('raw', 'rawv')
RAWFULLS = LRUOnce(
    4
)  # the RAW-view JPEGs sent by GET /api/full?r=raw|rawv, keyed (sig, r, tone): (bytes, fallback reason or ''); rendering has its own lock (rawrender.RENDER_LOCK)
RAWPIX = LRUOnce(
    2
)  # the uncompressed RAW views sent by GET /api/full?r=raw|rawv&fmt=rgba, keyed (sig, r, tone): (RGBA bytes, width, height) or None when the frame has no RAW view (about 179 MB each for 45 MP, so two); its own lock like RAWFULLS, rendering shares rawrender.RENDER_LOCK
FULLS = LRUOnce(
    6
)  # the full-size JPEGs sent by GET /api/full (about 10 MB each): a zoom-in, a prefetch and a repeat reuse one read_cr3
EXIFS = LRU(2000)  # EXIF readout fields of frames whose cache rows predate them (GET /api/exif)
READOUTS = LRUOnce(2000)  # versioned sensor-depth evidence of opened frames (GET /api/exif?ro=1)
AFRINGS = LRUOnce(128)  # display-only camera AF history, keyed by file signature
LIBVIEW = libview.Cache()  # library-view results of the last few frames (GET /api/libview)
ATLAS = libview.Cache(
    libview.ATLAS_N, libview.ATLAS_BYTES, lambda v: len(v[0])
)  # rendered library-view atlases: (PNG bytes, why the denoised panel is missing or None) (GET /api/libview/atlas)
BLURS = LRU(32)  # Blur Meter tiles of the last frames (GET /api/blur; display only)
# one Blur Meter tile computation at a time (GET /api/blur): it never takes more than one core from the images
BLUR_LOCK = threading.Lock()
DEBUG_LOCK = threading.Lock()  # one debug package at a time (GET /api/debug/package)
# image requests (thumb, prvw, full) being served; a blur computation waits for them (BLUR_YIELD_S at most)
IMG_ACTIVE = [0]
IMG_ACTIVE_LOCK = threading.Lock()
BLUR_YIELD_S = 1.5  # the longest a blur computation waits for the running image requests to finish
ANCHORED = {}  # Registered follow: subject-anchored registrations (GET /api/lineup anchor=subj), key -> dict(state, rows, done, total); display only, in memory
ANCHORED_MAX = 24  # kept registrations (oldest dropped)
FOCUSMAPS = LRU(16)  # whole-frame focus maps of the last frames (GET /api/focusmap; display only)
MOTIONS = LRU(6)  # Pan Diff windows of the last bursts (GET /api/motion; display only; also stored under motion/)
SJ_REAL = frozenset(
    ('sharp', 'likely', 'soft', 'verysoft', 'unsure', 'noedge', 'overnoise', 'wrongpart')
)  # the levels of a measured Subject reading; Auto shows the Subject only on these (lost, nodata, nosubject are not readings), page: SJ_REAL
MOTION_WBSEED = os.environ.get('MAGPIE_MOTION_WBSEED', '1') != '0'  # 0: no Motion Seed, the library's automatic seed
MOTION_SEEDED = LRU(24)  # Motion Seed answers (targets, info) of windows: (frame keys, seed key)
MOTION_ANCHORED = LRU(24)  # Detector Anchor answers (targets, info) of windows: (frame keys, seed key, chain hash)
MOTION_JOBS = {}  # windows being tracked: (frame keys, seed key) -> {done, total, error}
MOTION_JOBS_LOCK = threading.Lock()
STACKS = LRU(8)  # Stack Map summaries of the last bursts (GET /api/focusmap on a no-AF frame; display only)
STACKMAPS = LRU(128)  # the per-frame focus maps a Stack Map is made of
TRACKS = LRU(8)  # burst subject tracks and their measurements (POST /api/track; display only)
# one frame's track measurement by everything it depends on (track_burst's frame_key): AutoSubject measures its seed
# frame for the page at once, and the burst track that follows finds that frame here instead of measuring it again
FRAME_MEAS = LRU(64)
TRACK_LOCK = threading.Lock()  # one track at a time (the detector session and the CPU are shared)
TRACKED_LOCK = threading.Lock()  # tracked.json: the applied tracks
MANCHORS_LOCK = threading.Lock()  # motion_anchors.json: the user's motion anchors
MARKS_LOCK = threading.Lock()  # marks.json: the user's picks, rejects and heroes
SUBJ_LEVELS = ('sharp', 'likely', 'unsure')  # the Subject Score levels that replace the box level
# threads measuring a track's frames: 4 was the fastest and least energy per frame of 1-12 on 8 cores at 15 W
TRACK_MEASURE_JOBS = max(1, min(4, cpus.usable()))
# frames measured at once when the analysis pool does the CPU work (the threads then mostly wait for the workers): of 4, 8 and 12
# on a 16-thread host, 8 gave the shortest track with a fast tracker (4 gave no gain over the threads: too few jobs in flight)
TRACK_POOL_FRAMES = max(TRACK_MEASURE_JOBS, min(8, cpus.usable()))
TRACK_POOL_OFF_S = 60.0  # s the burst tracker leaves the analysis pool alone after a pool failure
_track_pool_off = [0.0]  # time.monotonic() until which track_pool() gives None


def track_pool():
    """the analysis pool (the Store's worker processes) for the burst tracker's CPU work (trackjob), or None: threads then
    do it. None while a failure of the pool is recent (track_pool_failed), when the viewer is shutting down, and
    with MAGPIE_TRACK_POOL=0"""
    st = STORE
    if st is None or st.closing or time.monotonic() < _track_pool_off[0]:
        return None
    if os.environ.get('MAGPIE_TRACK_POOL', '1').strip().lower() in ('0', 'off', 'no', 'false'):
        return None
    try:
        return st._box_pool()
    except Exception:
        return None


def track_pool_failed(e):
    """a worker job failed with e: when the pool itself is the cause (a worker died, the pool was shut down), leave the pool
    alone for TRACK_POOL_OFF_S seconds; the viewer makes a new pool by itself when it next needs one"""
    if isinstance(e, (BrokenExecutor, CancelledError)) or 'shutdown' in str(e):
        _track_pool_off[0] = time.monotonic() + TRACK_POOL_OFF_S


MOTION_DECODE_JOBS = max(1, min(4, cpus.usable() // 2))  # threads decoding a Pan Diff window's frames
TRACKED_JOBS = {}  # (folder, stored key) -> 'queued' | 'running' | 'failed: why' (tracked_remeasure)
RAWFEAT = libview.Cache(64)  # the merged score's RAW features of the last frames (dict, or dict(error=why))


def track_nn():
    """the Neural networks setting as the burst tracker reads it: on unless the viewer hides the networks
    (read defensively: a store without the setting counts as on)"""
    return not bool(getattr(STORE, 'nn_hide', False))


def track_iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - ix
    return ix / u if u > 0 else 0.0


def crawl_pack(mask, box):
    """the Crawl Tracker's mask (CR_M x CR_M bool over box, full-res px) as the string subject_cpu.mask_outline reads:
    'x0,y0,x1,y1,gw,gh,<base64 of zlib-compressed packbits>' with one cell per mask cell. '' without a mask or an
    empty one"""
    if mask is None or box is None:
        return ''
    g = np.asarray(mask, bool)
    if g.ndim != 2 or not g.any():
        return ''
    b = base64.b64encode(zlib.compress(np.packbits(g.ravel()).tobytes(), 9)).decode('ascii')
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    return f'{x0},{y0},{x1},{y1},{g.shape[1]},{g.shape[0]},{b}'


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
    """the tracker a track request runs: want ('combined', 'classic', 'landmark', 'pdiff', 'anchor', 'crawl') when it can run here, else the
    default: combined with the neural networks on, classic with them off -> (tracker, note or '')"""
    ok = track.trackers(nn)
    dflt = 'combined' if nn else 'classic'
    if not want:
        return dflt, ''
    if want in ok:
        return want, ''
    why = (
        'the neural networks are off'
        if want == 'combined'
        else 'the library has no sharp_crawl_at'
        if want == 'crawl'
        else 'the library has no sharp_patch_step'
        if want == 'landmark'
        else 'Pan Diff cannot run here'
        if want == 'pdiff'
        else 'the library has no sharp_ptrack_open (the Point Runner)'
        if want == 'anchor'
        else 'unknown tracker'
    )
    return dflt, f'{want} cannot run ({why}): {dflt} ran instead'


def _ent_subj(e):
    """the subject slot of a stored selection entry: {} for entries written before the slot existed (8 elements);
    the key sband of older entries is read as slevel"""
    s = (e[8] if len(e) > 8 else None) or {}
    if 'sband' in s and 'slevel' not in s:  # an entry written before the band became the level
        s = dict(s, slevel=s['sband'])
    return s


def tracked_load():
    """tracked.json: {folder: {burst (str): applied track}}; a missing or broken file is empty"""
    try:
        with open(TRACKED_PATH, encoding='utf-8') as f:
            t = json.load(f)
        return t if isinstance(t, dict) else {}
    except (OSError, ValueError):
        return {}


def tracked_stamp():
    """the version of a selection's measurement: the tracker module, the mask network, the Subject-mode features,
    the library model, the box p of focus_abs (the Subject Score's p_leg), the merged model, the box backend in use and the Subject Score's
    coefficients and thresholds. An applied selection (tracked.json) whose stamp differs is re-measured from its
    stored boxes (tracked_remeasure), so a change of any of them needs no hand-made bump for the selections"""
    try:
        from field import merged, track

        mods = (track.VERSION, merged.MODEL_V)
    except Exception as e:  # a broken module must not take the viewer down
        mods = (f'{type(e).__name__}', '')
    coef = json.dumps(
        [cppmodel.SUBJECT_COEF, cppmodel.SUBJECT_VARIANT, cppmodel.T_SHARP, cppmodel.T_LIKELY],
        sort_keys=True,
    )
    return '|'.join(
        (
            mods[0],
            subject.version(),
            subject_cpu.sm_version(),
            cppmodel.MODEL_V,
            mods[1],
            rawgate.GATE_V,
            focus_abs.MODEL_V,
            str(STORE.box.get('name')),
            hashlib.sha1(coef.encode()).hexdigest()[:8],
        )
    )


def frame_id(f):
    """a frame's identity next to its file name: the capture time (SubSecDateTimeOriginal, 10 ms steps). Canon's
    file counter wraps at 9999, and a card can be re-imported, so a file name alone can name another image later"""
    return str((f or {}).get('time') or '')


def file_id(d, name, fmap=None):
    """frame_id of the file `name` now in folder d, read from the file's header (the EXIF readout, cached by size and
    mtime like GET /api/exif), else from its analysed row; '' when neither is known. The header comes first: the
    folder's rows describe the files of the last scan, so right after another card with the same file names is
    inserted they still name the old images"""
    p = os.path.join(d, name)
    try:
        fid = str(EXIFS.get(sig(p), lambda: exif_fields(p)).get('time') or '')
    except Exception:
        fid = ''
    if fid:
        return fid
    if fmap is None:
        fmap = (STORE.folders.get(d) or {}).get('fmap') or {}
    return frame_id(fmap.get(name))


def af_join(e, row):
    """the frame entry e of a stored selection ([p, level, rank, n, how, box, af_level, af_p, subject]) with its af_level and af_p read
    from the frame's row of the AF target's set (row: its fmap row), the clean value of the camera AF box. An entry written before the
    target split holds the Subject zone's value there for a frame scored on the zone; this joins the current one on every load, so
    nothing is measured again and track.VERSION stays. A shorter entry is returned as stored. Returns a new list (e is not changed)"""
    if len(e) < 8:
        return e
    p = row.get('mg_p')
    p = float(p) if isinstance(p, (int, float)) and math.isfinite(p) else None
    return list(e[:6]) + [row.get('level'), p] + list(e[8:])


def tracked_folder(t, d, fmap=None):
    """the applied selections of folder d (from tracked_load() t) on the folder's current bursts ->
    {burst (str): overlay}. Burst numbers are positions in capture order and shift when files are added or
    removed, so each stored overlay is placed by its frames: a frame counts when a file of that name is in the
    folder with the capture time stored for it (ids; an overlay from before ids is matched by name alone), and
    the overlay goes to the burst most of those frames are in. Frames that do not match are left out, and the
    overlay is then marked stale; two overlays on one burst: the newer wins. Each overlay also gets key (its key in
    the file) and stale (its frames changed, or it was measured with another tracked_stamp()). fmap: {file: row with burst, time,
    mg_p, level} of the frames to place the overlays on; by default the folder's scored table (st['fmap']), which is empty until
    the first scoring pass has stored it, so the scoring pass itself passes the rows it is scoring"""
    fmap = fmap if fmap is not None else (STORE.folders.get(d) or {}).get('fmap') or {}
    stamp = tracked_stamp()
    out = {}
    for k, ov in ((t.get(d) or {}) if isinstance(t.get(d), dict) else {}).items():
        if not isinstance(ov, dict) or not isinstance(ov.get('frames'), dict):
            continue
        ids = ov.get('ids') or {}
        fr = {n: e for n, e in ov['frames'].items() if n in fmap and (n not in ids or frame_id(fmap[n]) == ids[n])}
        cnt = {}
        for n in fr:
            b = fmap[n].get('burst')
            if b is not None:
                cnt[b] = cnt.get(b, 0) + 1
        if not cnt:
            continue
        b = max(cnt, key=lambda x: (cnt[x], -x))
        fr = {n: af_join(e, fmap[n]) for n, e in fr.items() if fmap[n].get('burst') == b}
        o = dict(ov, burst=b, frames=fr, key=k, stale=len(fr) != len(ov['frames']) or ov.get('stamp') != stamp)
        prev = out.get(str(b))
        if prev is None or str(o.get('time') or '') > str(prev.get('time') or ''):
            out[str(b)] = o
    return out


def tracked_put(t, d, cur):
    """write the selections cur ({burst (str): overlay}, tracked_folder's form) back as folder d's entry of t,
    keyed by the current burst numbers; entries tracked_folder could not place are dropped"""
    keep = {b: {k: v for k, v in ov.items() if k not in ('key', 'stale')} for b, ov in cur.items()}
    if keep:
        t[d] = keep
    else:
        t.pop(d, None)


def tracked_remeasure(d, key):
    """measure again the stored selection `key` of folder d from its stored boxes (TRACKED_JOBS worker): every
    frame's box through track_burst without tracking, then a new overlay (tracked_overlay) that keeps the seed,
    the tracker and the time of the selection. It is written only when the stored selection is still the same one"""
    try:
        from field import track

        st = STORE.folders.get(d) or {}
        fmap = st.get('fmap') or {}
        with TRACKED_LOCK:
            cur = tracked_folder(tracked_load(), d)
        ov = next((o for o in cur.values() if o['key'] == key), None)
        if ov is None:
            TRACKED_JOBS.pop((d, key), None)
            return
        names = [n for n in ov['frames']]
        nn = bool(
            ov['nn'] if 'nn' in ov else any(_ent_subj(e).get('mask') for e in ov['frames'].values() if e[5] is not None)
        )
        if nn and not track_nn():
            TRACKED_JOBS[(d, key)] = 'failed: the selection used the neural networks, which are off now'
            return
        paths = [os.path.join(d, n) for n in names]
        res = [dict(box=e[5], how=e[4], cls=_ent_subj(e).get('cls')) for e in ov['frames'].values()]
        seed = ov.get('seed_file')
        seed_i = names.index(seed) if seed in names else 0
        old_tk = ov.get('tracker')
        old_tk = (
            old_tk if old_tk in track.TRACKERS else None
        )  # a tracker that is gone (the removed Point Tracker): the default
        tk = ('remeasure', tuple(sig(x) for x in paths), tuple(tuple(r['box'] or ()) for r in res), nn, tracked_stamp())
        with TRACK_LOCK:
            out = track_burst(
                track,
                tk,
                paths,
                names,
                seed_i,
                ov.get('seed') or [0, 0, 0, 0],
                nn,
                fmap,
                old_tk,
                res=res,
                user=not ov.get('auto'),
            )
        out.update(file=seed or out.get('file'), seed=ov.get('seed'), tracker=out.get('tracker') or old_tk)
        new = tracked_overlay(out, ov['burst'], fmap)
        new.update(time=ov.get('time'), auto=ov.get('auto'), remeasured=time.strftime('%Y-%m-%d %H:%M:%S'))
        with TRACKED_LOCK:
            t = tracked_load()
            now = tracked_folder(t, d)
            b = str(ov['burst'])
            if b in now and now[b]['key'] == key and now[b].get('time') == ov.get('time'):
                now[b] = new
                tracked_put(t, d, now)
                tracked_save(t)
        TRACKED_JOBS.pop((d, key), None)
    except Exception as e:
        traceback.print_exc()
        TRACKED_JOBS[(d, key)] = f'failed: {type(e).__name__}: {e}'


def roi_record(f, tgt):
    """the session log's view of frame row f's target tgt ('box': the AF box row, 'sub': the Subject row in f['sj'], None when
    the frame has none): the ROI source ('af box', 'mask', 'tracked box' or 'none'), its rectangle 'x0,y0,x1,y1', the gates and
    caps in force (Empty Target, the RAW gate, the level cap, the withheld reason) and the level and p of the reading"""
    r = f if tgt == 'box' else f.get('sj')
    if not r:
        return None
    if tgt == 'box':
        one = f.get('af_mode') == 'single'
        src, rect = ('af box', f.get('af_boxes')) if one else ('none', '')
    else:
        src = roi.KIND_NAME.get(r.get('zone_src'), 'none').lower()
        rect = r.get('zone_box') or ''
    gates = []  # the gates in force: Empty Target, a RAW gate that is off or failed, the level cap's text
    if r.get('tg_state'):
        gates.append('Empty Target: ' + str(r['tg_state']))
    if r.get('raw_gate') in ('off', 'fail'):
        gates.append(f"RAW gate {r['raw_gate']}: {r.get('raw_why') or ''}")
    if isinstance(r.get('mg_cap'), str) and r['mg_cap']:
        gates.append('cap: ' + r['mg_cap'])
    p = r.get('mg_p')
    return dict(
        frame=f.get('file'),
        target=tgt,
        roi=src,
        rect=rect if isinstance(rect, str) else '',
        gates=gates,
        level=r.get('level'),
        p=round(float(p), 3) if isinstance(p, (int, float)) and p == p else None,
        why=(r.get('mg_why') or r.get('zone_why') or '') if not rect else '',
    )


def roi_cause(old, new):
    """why a frame's reading of one target changed between two scorings: 'pass1' (no earlier reading), or the names of what
    moved (selection: the rectangle or source, registration: the Burst Registration state, gate, rescore: the burst's score
    or level moved without one of those, e.g. a frame added to the burst or the weights). A heuristic from the two rows"""
    if not old:
        return 'pass1'
    why = []
    if (old.get('rect'), old.get('roi')) != (new.get('rect'), new.get('roi')):
        why.append('selection')
    if old.get('gates') != new.get('gates'):
        why.append('gate')
    if old.get('level') != new.get('level') or old.get('p') != new.get('p'):
        why.append('rescore')
    return '+'.join(why) or 'other'


def log_roi(rev, old, fmap, changed):
    """session log: one 'roi' record per changed frame and target whose ROI, gates or reading differ from the previous
    scoring (old, fmap: {file: row} before and after; changed: the frames whose row changed), with the revision. Never raises"""
    try:
        rows = []
        for n in changed:
            f = fmap.get(n)
            if not f:
                continue
            for tgt in ('box', 'sub'):
                new = roi_record(f, tgt)
                prev = roi_record(old[n], tgt) if n in old else None
                if new is not None and new != prev:
                    rows.append(dict(new, rev=rev, cause=roi_cause(prev, new)))
        if rows:
            sessionlog.events('roi', rows)
    except Exception:  # noqa: BLE001 - the log never breaks scoring
        pass


RATE_MODE = dict(
    mode='auto'
)  # the page's rating mode, 'box' (AF box target), 'sub' (Subject target) or 'auto' (per frame): POST /api/ratemode. Information
# only: both readings are measured whatever the mode, and a request that needs a target names it (target_of)


def tracked_queue(d, cur):
    """queue the re-measurement of folder d's stale selections (cur: tracked_folder's reply) on one background
    thread; a selection that failed is not retried until the server restarts; the rating mode does not pause it (both readings
    are kept current whatever the page rates) -> True while any of d's are queued or running"""
    for ov in cur.values():
        k = (d, ov['key'])
        if ov.get('stale') and k not in TRACKED_JOBS:
            TRACKED_JOBS[k] = 'queued'
            threading.Thread(target=_tracked_job, args=(d, ov['key']), daemon=True).start()
    return any(k[0] == d and v in ('queued', 'running') for k, v in list(TRACKED_JOBS.items()))


_TRACKED_RUN = threading.Lock()
TRACKED_PEAK = {}  # folder -> most stale selections queued at once, for the page's "n of N" progress


def _tracked_job(d, key):
    with _TRACKED_RUN:  # one re-measurement at a time
        if TRACKED_JOBS.get((d, key)) == 'queued':
            TRACKED_JOBS[(d, key)] = 'running'
            tracked_remeasure(d, key)


def manchors_load():
    """motion_anchors.json: {folder: [{file, id (the frame's capture id), box (full px), kind 'point' | 'box'}]},
    the user's Pan Diff anchors (POST /api/motion/anchor), one per frame; a missing or broken file is empty"""
    try:
        with open(MANCHORS_PATH, encoding='utf-8') as f:
            t = json.load(f)
        return t if isinstance(t, dict) else {}
    except (OSError, ValueError):
        return {}


def manchors_save(t):
    """write motion_anchors.json atomically (a temporary file, then a rename)"""
    os.makedirs(CACHE_DIR, exist_ok=True)
    tmp = MANCHORS_PATH + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(t, f, indent=1)
    os.replace(tmp, MANCHORS_PATH)


def marks_load():
    """marks.json: {folder: {file name: {pick, reject, hero (0 or 1), id}}}, the user's picks, rejects and heroes (POST
    /api/marks); id is the frame's capture time (frame_id), so a mark follows the image and not just the name: Canon's
    file counter wraps and a card can be re-imported. An entry without id (written before ids) is read as before and
    gets its id when marks_of finds the frame; a missing or broken file is empty"""
    try:
        with open(MARKS_PATH, encoding='utf-8') as f:
            t = json.load(f)
        return t if isinstance(t, dict) else {}
    except (OSError, ValueError):
        return {}


def marks_save(t):
    """write marks.json atomically (a temporary file, then a rename)"""
    os.makedirs(CACHE_DIR, exist_ok=True)
    tmp = MARKS_PATH + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(t, f, indent=1)
    os.replace(tmp, MARKS_PATH)


def marks_of(d):
    """-> {file name: {pick, reject, hero}} the marks of folder d that still belong to their frame: an entry whose
    stored capture id differs from the id of the frame of that name now in the folder is another image (the file
    counter wrapped, or the card was re-imported) and is left out, but stays in marks.json. An entry without id
    (written before ids) is migrated: when the frame is known its id is stored, else the entry is kept as it is. The
    id is not part of the answer"""
    fmap = (STORE.folders.get(d) or {}).get('fmap') or {}
    out, dirty = {}, False
    with MARKS_LOCK:
        t = marks_load()
        ents = t.get(d) if isinstance(t.get(d), dict) else {}
        for nm, m in ents.items():
            if not isinstance(m, dict):
                continue
            fid = file_id(d, nm, fmap)
            if m.get('id') and fid and m['id'] != fid:
                continue
            if not m.get('id') and fid:
                m['id'] = fid
                dirty = True
            out[nm] = {k: m.get(k, 0) for k in MARK_KEYS}
        if dirty:
            t[d] = ents
            marks_save(t)
    return out


def manchors_of(d, fmap, names):
    """-> [(index in names, [x0, y0, x1, y1])] the user's anchors of folder d on the frames `names` (a window of one
    burst), in frame order; an entry counts when its file is in the folder with the capture id stored for it"""
    norm_d = os.path.normpath(d)
    is_removable = norm_d.startswith(('/run/media/', '/media/', '/mnt/'))
    with MANCHORS_LOCK:
        ents = manchors_load().get(d) or []
    at = {e['file']: e for e in ents if isinstance(e, dict) and e.get('file') and e.get('box')}
    out = []
    for k, nm in enumerate(names):
        e = at.get(nm)
        if e and nm in fmap and ((not is_removable and not e.get('id')) or frame_id(fmap[nm]) == e['id']):
            out.append((k, [float(v) for v in e['box']]))
    return out


def tracked_save(t):
    os.makedirs(CACHE_DIR, exist_ok=True)
    tmp = TRACKED_PATH + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(t, f, indent=1)
    os.replace(tmp, TRACKED_PATH)
    for d in (
        list(STORE.folders) if STORE is not None else ()
    ):  # the zones that multi-point frames are scored on may have changed
        STORE.zones_changed(d)


# ---- Settings, Caches: what the viewer keeps, how big it is, and a reset per section (GET /api/caches,
# POST /api/caches/reset). Never touched: the ratings file, culls.csv, config.json and the browser's settings ----
CACHES_LOCK = threading.Lock()  # one reset at a time


def _clear_lru(c):
    """empty an LRU or libview.Cache (both keep their entries in .d under .lock)"""
    with c.lock:
        c.d.clear()


def _file_bytes(p):
    try:
        return os.path.getsize(p)
    except OSError:
        return None


def _state_rel(p):
    """p relative to the state folder when it lies inside, else as it is"""
    try:
        rel = os.path.relpath(p, CACHE_DIR)
    except ValueError:
        return p
    return p if rel.startswith('..') else rel


def tracked_counts():
    """-> (selections in tracked.json, of them picked by AutoSubject (ov['auto'], set by POST /api/track auto:true))"""
    n = auto = 0
    for bursts in tracked_load().values():
        for ov in bursts.values() if isinstance(bursts, dict) else ():
            if isinstance(ov, dict):
                n += 1
                auto += bool(ov.get('auto'))
    return n, auto


def caches_info():
    """the Caches section of the settings page: one dict per section (id, name, what, where, entries, bytes, buttons)"""
    rows, own = STORE.cache_rows()
    cb = _file_bytes(CACHE_PATH)
    nt, na = tracked_counts()
    tb = _file_bytes(TRACKED_PATH)
    mem = lambda *c: sum(len(x.d) for x in c)
    prepared = list(Path(CACHE_DIR, 'previews').glob('*.jpg'))
    return [
        dict(
            id='focus',
            name='Focus results',
            what='The analysis of every frame (AF box measurement, Detail Contrast features, metadata). Reset: the rows are '
            'dropped and the first pass of the open folders runs again',
            where=f'{_state_rel(CACHE_PATH)} and memory',
            entries=f'{rows} rows in memory, {own} saved',
            bytes=cb,
            buttons=[
                dict(
                    id='focus',
                    label='Reset',
                    tip='Drop the analysed rows and analyse the open folders again',
                    confirm='Reset focus results?\n\nEvery analysed frame is dropped (memory and cache.json) and the '
                    'open folders are analysed again from the start. A pass that runs now is cancelled.',
                )
            ],
        ),
        dict(
            id='previews',
            name='Previews',
            what='Thumbnails, preview images and EXIF readouts; Prepare all roots saves thumbnails and previews on disk for later browsing and restarts',
            where='previews/ and memory',
            entries=f'{len(prepared)} saved images; {len(THUMBS.d)} thumbnails, {len(PRVWS.d)} previews, {len(FULLS.d)} full images ({FULLS.hits} reused), {len(EXIFS.d)} EXIF',
            bytes=sum(_file_bytes(str(p)) or 0 for p in prepared),
            buttons=[
                dict(id='previews', label='Reset', tip='Drop the thumbnails, previews and EXIF readouts', confirm='')
            ],
        ),
        dict(
            id='views',
            name='Image views',
            what='Inspector, focus map and RAW feature results of the last frames',
            where='memory',
            entries=f'{mem(LIBVIEW, ATLAS, FOCUSMAPS, RAWFEAT)} in memory',
            bytes=None,
            buttons=[dict(id='views', label='Reset', tip='Drop the image view results', confirm='')],
        ),
        dict(
            id='tracks',
            name='Subject tracks',
            what='Selected subjects per burst (T and AutoSubject) with their measurements. Reset: AutoSubject runs again on the '
            'bursts it had filled',
            where=f'{_state_rel(TRACKED_PATH)} and memory',
            entries=f'{nt} selections ({na} AutoSubject, {nt - na} by hand), {len(TRACKS.d)} in memory',
            bytes=tb,
            buttons=[
                dict(
                    id='tracks_auto',
                    label='Automatic tracks',
                    tip='Drop the selections AutoSubject made; your own T selections stay',
                    confirm=f'Remove the {na} selections made by AutoSubject?\n\nYour own T selections stay. AutoSubject '
                    'selects the subject of those bursts again.',
                ),
                dict(
                    id='tracks_all',
                    label='All tracks',
                    tip='Drop every selection, also the ones you made with T',
                    confirm=f'Remove all {nt} subject selections?\n\nAll tracks also removes your manual T '
                    'selections. They cannot be brought back.',
                ),
            ],
        ),
    ]


def caches_reset(what, d=None):
    """reset one Caches section (ids of caches_info's buttons, or 'all': every section but never the ratings, culls or
    config) -> a short summary line. d: the folder the page shows, analysed again first"""
    if what == 'all':
        return '; '.join(caches_reset(w, d) for w in ('views', 'previews', 'tracks_all', 'focus'))
    if what == 'focus':
        n = STORE.reset_focus(d)
        return f'focus results dropped, {len(n)} folder(s) analysed again' if n else 'focus results dropped'
    if what == 'previews':
        STORE.prepare_roots(cancel=True)
        with PREPARED_LOCK:
            PREPARED_GENERATION[0] += 1
            folder = os.path.join(CACHE_DIR, 'previews')
            if os.path.isdir(folder):
                shutil.rmtree(folder)
        for c in (THUMBS, PRVWS, FULLS, EXIFS, READOUTS, AFRINGS, RAWPIX):
            _clear_lru(c)
        return 'previews dropped'
    if what == 'views':
        for c in (LIBVIEW, ATLAS, FOCUSMAPS, RAWFEAT, MOTIONS):
            _clear_lru(c)
        return 'image views dropped'
    if what in ('tracks_auto', 'tracks_all'):
        auto = what == 'tracks_auto'
        gone = set()
        with TRACKED_LOCK:  # a remeasure job writes only under it, and only a selection still stored
            t = tracked_load()
            keep = {}
            for fd, bursts in t.items():
                kept = {}
                for k, ov in bursts.items() if isinstance(bursts, dict) else ():
                    if auto and not (isinstance(ov, dict) and ov.get('auto')):
                        kept[k] = ov
                    else:
                        gone.add((fd, k))
                if kept:
                    keep[fd] = kept
            if keep:
                tracked_save(keep)
            else:
                try:
                    os.remove(TRACKED_PATH)
                except OSError:
                    pass
        _clear_lru(TRACKS)
        _clear_lru(FRAME_MEAS)
        for k in list(TRACKED_JOBS):
            if k in gone or not auto:
                TRACKED_JOBS.pop(k, None)
        return f'{len(gone)} subject selections removed'
    raise KeyError(what)


def mask_cover(mask, box, k, af, scale=4):
    """share of the AF box af [x0, y0, x1, y1] (image px) that the detection's instance mask covers -> 0..1.
    mask: bool array of subject.detect, covering the detection's box at detector-input resolution; box: the
    detection's box in decoded px (its origin gives the mask's origin); k: decoded px -> input px; scale: image px per
    decoded px. AF box points outside the mask's box count as not covered"""
    ox, oy = int(max(0, math.floor(box[0] * k))), int(max(0, math.floor(box[1] * k)))
    s = scale / k  # image px per mask px
    xs = np.linspace(af[0], af[2], 48)
    ys = np.linspace(af[1], af[3], 48)
    j = np.floor(xs / s).astype(int) - ox
    i = np.floor(ys / s).astype(int) - oy
    jv, iv = (j >= 0) & (j < mask.shape[1]), (i >= 0) & (i < mask.shape[0])
    hit = mask[np.clip(i, 0, mask.shape[0] - 1)[:, None], np.clip(j, 0, mask.shape[1] - 1)[None, :]]
    return float((hit & iv[:, None] & jv[None, :]).mean())


def track_candidates(p, nn, af=None, motion_blobs=False):
    """the subject candidates on frame p for seeding the burst tracker: with the neural networks on and a model
    installed, the detector's whole-frame detections of a 1/4-scale decode (the T press, or AutoSubject), else none
    -> ([{id, src, box (image px), conf, cls [, cover]}], error text or ''). With the AF box af and a segmentation
    model, cover is the share of the AF box covered by the candidate's instance mask (mask_cover; the mask itself
    is never kept). motion_blobs (the experimental Motion overlay is on; the T press only, never AutoSubject): the
    Pan Diff blobs of the burst join the candidates as src 'motion'"""
    cands = []

    def add(src, box, conf=None, cls='', cover=None):
        if not box or any(track_iou(c['box'], box) > 0.7 for c in cands):
            return
        cands.append(
            dict(
                id=len(cands) + 1,
                src=src,
                box=[int(round(v)) for v in box],
                conf=None if conf is None or not math.isfinite(float(conf)) else round(float(conf), 3),
                cls=cls,
            )
        )
        if cover is not None:
            cands[-1]['cover'] = round(cover, 3)

    err = ''
    if nn:
        try:
            if subject.available():
                rgb = tjdec.decode(full_bytes(p), None, scale=4, gray=False)
                with TRACK_LOCK:
                    dets = subject.detect(rgb, 1280)
                for d in dets:
                    cover = (
                        mask_cover(d['mask'], d['box'], d['mask_k'], af)
                        if af is not None and d.get('mask') is not None
                        else None
                    )
                    add('detector', [v * 4 for v in d['box']], d['conf'], subject.COCO[d['cls']], cover)
        except Exception as e:  # the user can still drag a box
            err = f'detector: {type(e).__name__}: {e}'

    # Motion blob candidates from Pan Diff (field/motion.py), experimental: only when asked for
    try:
        from field import motion

        if motion_blobs and motion.available()['ok']:
            d, name = os.path.dirname(p), os.path.basename(p)
            st = (STORE.loaded(d) if STORE else {}) or {}
            fmap = st.get('fmap') or {}
            me = fmap.get(name)
            if me and me.get('burst') is not None:
                rows = sorted(
                    (f for f in fmap.values() if f.get('burst') == me['burst']), key=lambda f: f.get('i') or 0
                )
                files = [f['file'] for f in rows]
            else:
                ext = os.path.splitext(name)[1].lower()
                all_files = sorted(
                    f for f in os.listdir(d) if f.lower().endswith(ext) and os.path.isfile(os.path.join(d, f))
                )  # regular files only: a pipe or a broken link named like a frame must not be opened here
                if name in all_files:
                    ni = all_files.index(name)
                    files = all_files[max(0, ni - 16) : min(len(all_files), ni + 17)]
                else:
                    files = []
            if len(files) >= 2 and name in files:
                (s0, s1), _ = motion.window(files.index(name), len(files))
                paths = [os.path.join(d, f) for f in files[s0:s1]]
                keys = tuple(motion.file_key(x) for x in paths)
                seeds = H.motion_seeds(d, fmap, files[s0]) if fmap else []
                sk = motion.seeds_key(seeds)
                r = MOTIONS.d.get((keys, sk)) or motion.stored(CACHE_DIR, list(keys), sk)
                if r is None:
                    greys = []
                    for path in paths:
                        raw_b = full_bytes(path)
                        g = motion.grey_of(path, lambda: raw_b)
                        greys.append(g[0])
                    w, h = greys[0].shape[1] * motion.QS, greys[0].shape[0] * motion.QS
                    r = motion.track(greys, w, h, seeds=[])
                    motion.store(CACHE_DIR, list(keys), r, sk)
                    MOTIONS.put((keys, sk), r)
                idx = files[s0:s1].index(name)
                blobs = [b for b in (r.get('blobs') or []) if b[0] == idx and b[6] >= 20 and b[7] >= 0.65]
                blobs.sort(key=lambda b: b[6], reverse=True)
                for b in blobs:
                    cover = None
                    if af is not None:
                        bx = [b[2], b[3], b[4], b[5]]
                        a = (af[2] - af[0]) * (af[3] - af[1])
                        ix = max(0.0, min(af[2], bx[2]) - max(af[0], bx[0])) * max(
                            0.0, min(af[3], bx[3]) - max(af[1], bx[1])
                        )
                        cover = (ix / a) if a > 0 else None
                    add('motion', [b[2], b[3], b[4], b[5]], b[7], f'Motion #{b[1]}', cover)
    except Exception:
        pass

    return cands, err


def autoseed_pick(cands, af=None):
    """AutoSubject's pick among the candidates -> the most confident candidate with how 'confidence' (ties: the
    lower id), or None when there are none. The AF box is not an input (the Subject target never uses it): af is
    accepted and ignored"""
    if not cands:
        return None
    c = max(cands, key=lambda c: (c.get('conf') or 0.0, -c['id']))
    return dict(c, how='confidence')


def autoseed_order(n, start=0, share=0.3):
    """AutoSubject's seed frames for a burst of n frames, in the order to try them -> list of frame indices. The
    first is start (the AF-box frame, the first frame by default); the rest are spread evenly through the burst.
    The list holds max(1, ceil(share * n)) frames, so AutoSubject stops after that share of the burst at most"""
    if n <= 0:
        return []
    start = min(max(int(start), 0), n - 1)
    k = min(n, max(1, math.ceil(share * n - 1e-9)))
    out = [start]
    if k > 1:
        for i in range(k):
            j = round(i * (n - 1) / (k - 1))
            if len(out) < k and j not in out:
                out.append(j)
        for j in range(n):  # rounding collisions: fill from the front
            if len(out) >= k:
                break
            if j not in out:
                out.append(j)
    return out


def tracked_overlay(out, burst, fmap):
    """the level overlay of a track reply (track_burst) for its burst: every frame's P(sharp) and level of the
    tracked box, ranked within the burst as the AF-box levels are ('wrongpart' below every other frame); a frame
    without a tracked box (subject out of frame or lost) gets level 'nosubject' and no rank. The stored rows and
    caches are not touched: the page shows the overlay in place of the burst's levels until it is undone.
    ids: every frame's identity (frame_id, from fmap) for tracked_folder; stamp: tracked_stamp()"""
    fr = out.get('frames') or []
    hold = lambda f: (
        out.get('tracker') == 'anchor' and f.get('how') == 'coast'
    )  # owner option C (2026-10-28): an Anchor Tracker coast frame is unsure and out of the rank
    key = lambda f: f['p'] - (f.get('level') == 'wrongpart')
    ok = [
        f
        for f in fr
        if f.get('box') is not None and not hold(f) and isinstance(f.get('p'), (int, float)) and math.isfinite(f['p'])
    ]
    order = sorted(ok, key=key, reverse=True)
    rank = {f['file']: i + 1 for i, f in enumerate(order)}
    frames, cnt = {}, dict(sharp=0, likely=0, soft=0, verysoft=0, wrong=0)
    for f in fr:
        if f.get('box') is None:
            b, p = 'nosubject', None
        elif hold(f):
            b, p = 'unsure', None
        else:
            p = f.get('p')
            b = f.get('level') or 'nodata'
        subj = (
            None
            if f.get('box') is None
            else dict(
                src=f.get('src') or 'box',
                mask=f.get('subj_mask') or '',
                cmask=f.get('crawl_mask') or '',
                box=f.get('subj_box'),
                conf=f.get('subj_conf'),
                cls=f.get('subj_cls'),
                how_p=f.get('how_p'),
                sp=None if hold(f) else f.get('sub_p'),
                slevel='unsure' if hold(f) else f.get('sub_level'),
                fusion=f.get('fusion'),
                box_row=f.get('box_row'),
                parts=f.get('parts'),
                part=f.get('part'),
                blur=f.get('blur'),
                blur_zone=f.get('blur_zone'),
            )
        )
        frames[f['file']] = [
            p,
            b,
            rank.get(f['file']),
            len(ok),
            f.get('how'),
            f.get('box'),
            f.get('af_level'),
            f.get('af_p'),
            subj,
        ]
        cnt['sharp'] += b == 'sharp'
        cnt['likely'] += b == 'likely'
        cnt['soft'] += b == 'soft'
        cnt['verysoft'] += b == 'verysoft'
        cnt['wrong'] += b == 'wrongpart'
    return dict(
        burst=burst,
        tracker=out.get('tracker'),
        version=out.get('version'),
        subject_v=subject.version(),
        stamp=tracked_stamp(),
        nn=bool(out.get('nn')),
        seed_file=out.get('file'),
        seed=out.get('seed'),
        time=time.strftime('%Y-%m-%d %H:%M:%S'),
        frames=frames,
        roi_why=(out.get('roi') or {}).get('why') or ''
        if not (out.get('roi') or {}).get('kind')
        else '',  # the burst has no Subject target: why (the page shows it, not 'not ready')
        ids={n: frame_id(fmap.get(n)) for n in frames},
        best=order[0]['file'] if order else None,
        **cnt,
    )


def zone_merged(d, ov):
    """the selection ov (tracked_folder's overlay of folder d) with the Subject Fusion score of the whole zone burst, for display. The
    stored overlay holds each frame's zone measured alone (track.measure_zone: a burst of one, no Green Detail, no Burst Octaves, no
    burst-centred term); the Subject target's scored set holds the same zones as one burst (subject_target.rows, Burst Registration on the zone crops,
    rawgate.score_frames: the full merged12 score with the burst terms). Once every zone frame of the burst has its registration
    entry, each frame's p, level, rank and the fusion dict take the folder's values (fa_sm_mg_p, fa_sm_level, fa_sm_lone_p the zone scored alone, fa_sm_burst the zone burst's counts); the frames the subject is not in stay
    out of it (nosubject, as stored). Nothing stored is changed: the copy is returned. Until then, or when the folder does not hold
    the zones (scored before the selection was applied), ov is returned as stored; the copy then carries zone_pending True while the
    folder's scoring or Burst Registration is still to reach the zones, so that /api/tracked asks the page to look again.
    Returns ov or its copy"""
    st = STORE.folders.get(d) or {}
    sjs = st.get('sj') or {}  # the Subject target's scored set (the AF set holds no zone row)
    fmap, mgx = sjs.get('fmap') or {}, sjs.get('mgx') or {}
    ents = ov.get('frames') or {}
    want = [
        n
        for n, e in ents.items()
        if e[5] is not None and len(e) > 8 and e[8] and (e[8].get('fusion') or {}).get('fa_sm_row')
    ]  # the frames subject_target.rows can score on a zone
    if not want or ov.get('stale'):
        return ov
    stale = st.get('zdone', 0) < st.get('zgen', 0)  # the selections changed after the table was scored on its zones
    busy = stale or bool(st.get('dirty')) or Store.rgd_status(st).get('state') in ('running', 'waiting')
    on = [n for n in want if (fmap.get(n) or {}).get('zone_box')]
    peers = [f for f in fmap.values() if f.get('burst') == ov.get('burst') and f.get('zone_box')]
    open_ = (
        stale
        or len(on) < len(want)
        or (
            regdetail.enabled()
            and st.get(
                'rgd_want'
            )  # without a Library View asking, nothing registers and the zones are scored as they are
            and any(not isinstance(f.get('rgd_ok'), (int, float)) or not math.isfinite(f['rgd_ok']) for f in peers)
        )
        or any(n not in mgx for n in on)
    )  # every zone frame needs its registration verdict (0 or 1) in the table, and the table must be of the current zones
    if open_:
        return dict(ov, zone_pending=busy) if busy else ov
    fin = lambda v: isinstance(v, (int, float)) and math.isfinite(v)
    sc = {n: fmap[n].get('mg_p') for n in on}
    ok = [n for n in on if fin(sc[n])]
    # the order is the shown score S: competition rank (1, 1, 3), equal S share a rank, no tiebreak (the same rule as rawgate.score_frames)
    order = sorted(ok, key=lambda n: sc[n], reverse=True)
    rank = {n: 1 + sum(1 for q in ok if sc[q] > sc[n]) for n in ok}
    nreg = sum(1 for n in on if fmap[n].get('rgd_ok') == 1 and fin(fmap[n].get('gd_z')))
    frames, cnt = {}, dict(sharp=0, likely=0, soft=0, verysoft=0, wrong=0)
    for n, e in ents.items():
        if n in sc and fin(sc[n]):
            e = list(e)
            sj = dict(e[8])
            fu = dict(sj.get('fusion') or {})
            fu.update(
                fa_sm_lone_p=fu.get('fa_sm_mg_p'),
                fa_sm_mg_p=sc[n],
                fa_sm_level=fmap[n].get('level'),
                fa_sm_burst=dict(n=len(on), reg=nreg, left_out=len(ents) - len(on)),
            )
            sj['fusion'] = fu
            e[0], e[1], e[2], e[3], e[8] = sc[n], fmap[n].get('level') or 'nodata', rank.get(n), len(ok), sj
        frames[n] = e
        b = e[1]
        cnt['sharp'] += b == 'sharp'
        cnt['likely'] += b == 'likely'
        cnt['soft'] += b == 'soft'
        cnt['verysoft'] += b == 'verysoft'
        cnt['wrong'] += b == 'wrongpart'
    return dict(
        ov,
        frames=frames,
        best=order[0] if order else ov.get('best'),
        zone_burst=nreg
        >= regdetail.MIN_REG,  # false: the zone burst is scored but not registered, no burst term reads it
        zone_burst_reg=nreg,
        **cnt,
    )


def zone_head(fusion, zoned):
    """the Library View header's note on the zone burst (' · burst of N frames, K without the subject left out'), or ''. fusion:
    the frame's fusion dict (zone_merged adds fa_sm_burst); zoned: the rows read the zone burst's score"""
    zb = (fusion or {}).get('fa_sm_burst') if zoned else None
    if not zb:
        return ''
    head = (
        f", burst of {zb['n']} frames"
        if zb.get('reg', zb['n']) >= regdetail.MIN_REG
        else f", {zb.get('reg', 0)} of {zb['n']} frames registered: scored without the burst terms"
    )
    return head + (f", {zb['left_out']} without the subject left out" if zb.get('left_out') else '')


def selected_frame(p, auto=True, tracked=None):
    """(the frame's entry of its burst's applied subject selection [p, level, rank, n, how, box, af_level, af_p,
    subject], the whole overlay) or (None, None): the burst has none, or the subject is out of this frame or lost.
    auto=False: an automatic selection (AutoSubject) counts as none, for the AF box mode, where only a selection
    made with T replaces the AF box. tracked: the already loaded tracked.json (tracked_load()) of a caller that
    asks for many frames, so that the file is read once; None reads it"""
    d, name = os.path.dirname(p), os.path.basename(p)
    b = ((STORE.folders.get(d) or {}).get('fmap') or {}).get(name, {}).get('burst')
    if b is None:
        return None, None
    if tracked is None:
        with TRACKED_LOCK:
            tracked = tracked_load()
    ov = tracked_folder(tracked, d).get(str(b))
    if ov and (auto or not ov.get('auto')):
        ov = zone_merged(d, ov)  # the zone burst's score, once Burst Registration has reached the zones
    ent = ov and (auto or not ov.get('auto')) and (ov.get('frames') or {}).get(name)
    return (ent, ov) if ent and ent[5] is not None else (None, None)


def target_of(q, default='af'):
    """the reading target a request names -> 'af' (the camera AF box's reading) or 'sj' (the Subject's). q: the query dict. An explicit
    target=af|sj wins; else the page's rating mode names it: mode=box|af is the AF box, mode=subject|afsub the Subject (rmode=box|sub
    likewise); anything else (no mode, centre) is `default`. The Auto rating mode is resolved per frame by the page, which sends the
    box or subject it resolved, never 'auto'. Every reader of a per-frame reading takes the target this way, so that
    neither reading is taken by accident"""
    t = q.get('target')
    if t in (af_target.KIND, subject_target.KIND):
        return t
    m = q.get('mode') or q.get('rmode')
    if m in ('box', 'af'):
        return af_target.KIND
    if m in ('subject', 'afsub', 'sub'):
        return subject_target.KIND
    return default


def libview_basis(p, target):
    """what the Library View's Algorithms panel (GET /api/libview/rows, /api/libview/heat) scores for frame p of target ('sj' with a
    selected subject; 'af': the AF box) -> dict(basis, sel, box, fusion, why, subj_box). basis: 'af'
    (the frame's AF box: no selection, or the AF target), 'fusion' (the selected subject's Subject Fusion zone has Fusion inputs:
    box is that zone, rounded to image px, and fusion its fa_sm_ columns), 'subject_score' (the zone has none: the Subject Score
    stands; box is the subject's mask box) or 'box' (the subject has no mask: the tracked box's own p stands; box is the tracked
    box). sel: the frame's selection entry (selected_frame) or None. why: for the last two, why the score rows are off. subj_box:
    the selected subject's tracked box (the areas of the display maps), rounded, or None"""
    out = dict(basis='af', sel=None, box=None, fusion=None, why=None, subj_box=None)
    if target != subject_target.KIND:
        return out
    sel, _ = selected_frame(p)
    if not sel:
        return out
    sj = sel[8] if len(sel) > 8 and sel[8] else {}
    fu = sj.get('fusion') or {}
    rnd = lambda b: tuple(int(round(v)) for v in b)
    out.update(sel=sel, subj_box=rnd(sel[5]))
    zp, zb = fu.get('fa_sm_mg_p'), parse_box(fu.get('fa_sm_zone') or '')
    if isinstance(zp, (int, float)) and math.isfinite(zp) and zb:
        out.update(basis='fusion', box=rnd(zb), fusion=fu)
    elif sj.get('src') == 'mask':
        out.update(
            basis='subject_score',
            box=rnd(sj.get('sbox') or sel[5]),
            fusion=fu,
            why=(fu.get('fa_sm_mg_why') or 'the subject mask has no Fusion inputs') + ' · Subject Score stands',
        )
    elif sj.get('box_row') or not fu:
        brow = sj.get('box_row') or {}
        out.update(
            basis='box',
            box=rnd(sel[5]),
            fusion=brow,
            why='',
        )
    else:
        out.update(
            basis='box',
            box=rnd(sel[5]),
            why='the subject has no mask: the tracked box was scored as a box, no row numbers are kept',
        )
    return out


def track_detect(jpg, W, H, box, cls=None):
    """the detector half of track_subject: the network's mask on a tight crop around box (subject.segment_box) -> seg, None when no mask
    is found. The camera's AF box is no input (no anchor: the mask nearest the tracked box's overlap). The Part Stage does not run
    here: the Subject ROI is the subject mask. Everything that needs the detector session runs here, in the viewer process"""
    seg = None
    if subject.available():  # the measuring threads share the session; subject._infer runs one model call at a time
        seg = subject.segment_box(jpg, box, W, H, cls)
    if seg is None or seg.get('mask') is None:
        return None
    return seg


def track_subject(jpg, W, H, box, iso, cls=None, frame_row=None):
    """the subject inside a tracked box, measured as the Subject mode does: the network's mask on a tight crop
    around box (subject.segment_box), the Subject-mode features on it (frame.subject_sources) and their
    Subject Score (cppmodel.classify_subject) -> dict(src, p, level, mask, sbox, conf). src: 'mask' (a mask was
    found and gave a level), 'box' (no mask found, or the mask's level is not a Subject level: the frame keeps the box
    measurement, p and level None). A detector mask is kept whenever one exists. cls: the selected subject's COCO
    class (None: unknown), passed to subject.segment_box; the reply carries the class of the detection used and the geometry of the
    Subject ROI (trackjob.subject_cpu: geom). No AF anchor reaches the Subject path.
    frame_row: the frame's row, whose aperture and sensor columns (diffraction.INPUTS) give the Subject Score
    its Diffraction Correction (None: not corrected). The detector half is track_detect, the rest is
    trackjob.subject_cpu (which a pool worker can run)"""
    seg = track_detect(jpg, W, H, box, cls)
    if seg is None:
        return dict(src='box')
    ins = {k: frame_row.get(k) for k in diffraction.INPUTS} if frame_row else {}
    return trackjob.subject_cpu(jpg, box, seg, W, H, iso, ins, SUBJ_LEVELS)


ROI_MEAS = LRU(
    256
)  # the Fusion Score of a frame's Subject ROI (track_roi): key (file signature, kind, box, mask hash, stored inputs, stamp) -> track.measure_zone's dict; display only


def roi_name(kind):
    """the page's wording of a Subject ROI kind (field/roi.py KIND_NAME): 'Subject mask'"""
    return roi.KIND_NAME.get(kind, 'Subject mask')


def track_roi(names, paths, fmap, res, meas, stamp, read, ex, user=False):
    """the second stage of a tracked burst: whether the burst has a Subject target, and each frame's Subject ROI measured (field/roi.py).
    names, paths: the burst's frames; fmap: name -> the frame's row; res: the track's per-frame results (box, how); meas: frame -> (stored
    inputs, the frame's measurement with its 'subj' dict: mask, geom, wh); stamp: tracked_stamp() and the nn flag; read(i): (jpeg bytes, W,
    H); ex: a ThreadPoolExecutor the measurements run on. The subject frames are those with a detector mask. The burst has a target when
    the ROI (the dilated subject mask) passes its geometry on ROI_GEOM_SHARE of them and gives readable readings on max(READ_MIN,
    READ_SHARE) of them; a frame without a passing ROI is unrated. user: the selection is the user's own box (T), not an automatic
    pick: when the detector gives the burst no Subject target (no mask in any frame, or a mask whose geometry or reading fails), the
    user's box is the target: every tracked frame's own box is its ROI (kind 'box', the whole rectangle), rated by the same pipeline
    and gated by the same readable count. -> dict(kind ('subject', 'box', or None: no Subject target), why, n (subject
    frames), geom {kind: frames passing}, read {kind: readable frames}, frames {i: the ROI's fa_sm_ dict, with fa_sm_roi_kind and
    fa_sm_roi_src}); nothing is stored"""
    from field import roi

    n = len(paths)
    sj = {i: ((meas.get(i) or (None, {}))[1] or {}).get('subj') or {} for i in range(n)}
    sub = [i for i in range(n) if sj[i].get('mask')]
    out = dict(kind=None, why='', n=len(sub), geom={}, read={}, frames={})
    pool = track_pool()
    flags = trackjob.job_flags()

    def one(i, r):  # the ROI r of frame i measured
        key = (
            sig(paths[i]),
            r['kind'],
            tuple(r['box']),
            hashlib.md5(np.packbits(r['mask'][4]).tobytes()).hexdigest(),
            meas[i][0],
            stamp,
        )
        hit = ROI_MEAS.peek(key)
        if hit is None:
            fr = fmap.get(names[i]) or {}
            jpg = read(i)[0]
            hit = None
            if pool is not None:
                try:
                    hit = pool.submit(trackjob.roi_job, paths[i], jpg, fr, r, 'own', flags).result()
                except Exception as e:  # not the frame's own error: it is measured in this thread below
                    track_pool_failed(e)
            if hit is None:
                hit = trackjob.roi_job(paths[i], jpg, fr, r, 'own')
            ROI_MEAS.put(key, copy.deepcopy(hit))
        return copy.deepcopy(hit)

    def by_box(why):
        """the user's box as the target: every tracked frame's box is its ROI -> out, with why the detector gave no target. A box under
        32 px a side (the measurement's floor) gives its frame no ROI"""
        rois = {}
        for i, r in enumerate(res):
            b = r.get('box')
            if b is None:
                continue
            W, H = read(i)[1:]
            x0, y0 = max(0, int(round(b[0]))), max(0, int(round(b[1])))
            x1, y1 = min(int(W), int(round(b[2]))), min(int(H), int(round(b[3])))
            if x1 - x0 >= 32 and y1 - y0 >= 32:
                rois[i] = dict(
                    kind='box',
                    box=[x0, y0, x1, y1],
                    mask=(x0, y0, x1, y1, np.ones((y1 - y0, x1 - x0), bool)),
                    area=(x1 - x0) * (y1 - y0),
                )
        out.update(n=len(rois), geom={'box': len(rois)}, read={})
        if not rois:
            out['why'] = why + '; the tracked box is under 32 px a side or out of frame'
            return out
        fus = {i: f.result() for i, f in [(i, ex.submit(one, i, r)) for i, r in rois.items()]}
        ok = sum(1 for v in fus.values() if roi.readable(v))
        out['read']['box'] = ok
        if ok < roi.need_read(len(rois)):
            out['why'] = why + '; the box has no usable reading on this burst'
            return out
        out.update(kind='box', frames=fus, why='')
        return out

    miss = (
        (
            'no subject mask was found in any frame of the burst'
            if stamp[1]
            else 'the neural networks are off: no subject mask'
        )
        if not sub
        else ''
    )  # stamp[1]: masks can be found at all
    own = {}
    for i in sub:
        if not any((sj[i].get('geom') or {}).values()):
            continue
        W, H = sj[i].get('wh') or (0, 0)
        r = roi.candidates(subject_cpu.unpack_mask(sj[i]['mask']), W, H)['subject']
        if r is not None:
            own[i] = r
    if sub:
        out['geom']['subject'] = len(own)
    if sub and len(own) < roi.need_geom(len(sub)):
        miss = 'the subject mask has no usable geometry on this burst'
    if miss:
        if user:
            return by_box(miss)
        out['why'] = miss
        return out
    fus = {i: f.result() for i, f in [(i, ex.submit(one, i, r)) for i, r in own.items()]}
    ok = sum(1 for v in fus.values() if roi.readable(v))
    out['read']['subject'] = ok
    if ok < roi.need_read(len(sub)):
        if user:
            return by_box('the subject mask has no usable reading on this burst')
        out['why'] = 'the subject mask has no usable reading on this burst'
        return out
    out.update(kind='subject', frames=fus)
    return out


def track_burst(track, key, paths, names, seed_i, box, nn, fmap, tracker=None, res=None, merge=False, user=False):
    """POST /api/track's work: track.track over the burst's frames, then track.measure on every tracked box;
    -> the JSON reply (per frame: the tracked box and how it was found, its sharpness, the stored AF-box
    result, and how much of the AF box lies on the tracked subject). The track and each frame's measurement
    are kept in TRACKS under key; a measurement is redone when the frame's stored inputs to it (ISO, model)
    change, and the stored AF-box result is read from fmap on every call, so a
    track asked for before the analysis passes finish does not keep their early values. Call under
    TRACK_LOCK (the entry's measurements are filled in place). res: the frames' boxes already known ([{box, how}],
    a stored selection measured again), in place of the track. merge: Seed Merge (track.track; AutoSubject's picks only). user: the
    selection is the user's own box (T), not AutoSubject's: where the detector finds no Subject target the box is the target (track_roi)."""
    t0 = time.perf_counter()
    if nn and len(paths) > 1:
        subject.prepare_parallel()  # a second GPU session for the measuring threads (GPU backend only)

    def read(i):  # read on use: a burst's JPEGs are not all held in memory
        j = full_bytes(paths[i])
        W, H, _ = tjdec.header(j)
        return j, W, H

    stamp = (tracked_stamp(), bool(nn) and subject.available())  # and whether masks can be found at all

    def frame_key(i, bx, cls_):
        """-> (mk, key): frame i's stored inputs to its measurement (the TRACKS entry's check), and the FRAME_MEAS
        key of its measurement on box bx with class cls_ (None when the file cannot be read)"""
        fr = fmap.get(names[i]) or {}
        mk = tuple(str(fr.get(k)) for k in track.ROW_KEYS)
        try:
            fk = (sig(paths[i]), tuple(float(v) for v in bx), cls_, mk, stamp)
        except (OSError, TypeError, ValueError):
            fk = None
        return mk, fk

    def subj(jpg, W, H, fr, box_i, cls_):  # track_subject; its errors leave the box measurement standing
        try:
            return track_subject(jpg, W, H, box_i, float(fr.get('iso') or math.nan), cls_, fr)
        except Exception as e:
            return dict(src='box', why=f'{type(e).__name__}: {e}')

    def meas_pool(pool, i, box_i, cls_):
        """meas on the analysis pool's worker processes: the viewer's thread reads the JPEG and runs the detector (the
        mask and the Part Stage, one session in this process); the box measurement and the subject's CPU half (Subject
        mode features, Subject Score, ROI geometry) run in workers, off the GIL. -> the frame's measurement. Any
        failure of the pool (a worker died, the pool was shut down) raises: the caller measures the frame in threads"""
        fr = fmap.get(names[i]) or {}
        jpg, W, H = read(i)
        flags = trackjob.job_flags()
        fm = pool.submit(trackjob.measure_box, paths[i], jpg, fr, box_i, flags)  # next to the detector
        fs = None
        if nn:
            iso = float(fr.get('iso') or math.nan)
            seg = track_detect(jpg, W, H, box_i, cls_)
            if seg is not None:
                ins = {k: fr.get(k) for k in diffraction.INPUTS}
                fs = pool.submit(trackjob.subject_cpu, jpg, box_i, seg, W, H, iso, ins, SUBJ_LEVELS, flags)
        m, br = fm.result()
        if nn and 'error' not in m:
            m['subj'] = fs.result() if fs is not None else dict(src='box')
        if br and 'error' not in m:
            m['box_row'] = track.json_row(br)
        return m

    def meas(i, box_i, cls_):  # frame i's measurement on box_i; errors become the frame's error
        fr = fmap.get(names[i]) or {}
        pool = track_pool()
        if pool is not None:
            try:
                return meas_pool(pool, i, box_i, cls_)
            except Exception as e:  # not the frame's own error: the same frame is measured in threads below
                track_pool_failed(e)
        try:
            jpg, W, H = read(i)
            br = {}  # Target ROI: every tracked frame preserves its measured box_row
            if nn and len(paths) == 1 and TRACK_MEASURE_JOBS > 1:
                # one frame (AutoSubject's seed frame) has the pool to itself: the box measurement runs on a
                # second thread next to the subject's (they are independent; the subject's is dropped when
                # the box measurement fails, as if it never ran)
                fm = ex.submit(track.measure, paths[i], jpg, fr, box_i, br)
                sj = subj(jpg, W, H, fr, box_i, cls_)
                m = fm.result()
            else:
                m = track.measure(paths[i], jpg, fr, box_i, br)
                sj = subj(jpg, W, H, fr, box_i, cls_) if nn and 'error' not in m else None
            if nn and 'error' not in m:
                m['subj'] = sj
            if br and 'error' not in m:
                m['box_row'] = track.json_row(br)
            return m
        except Exception as e:
            return dict(error=f'{type(e).__name__}: {e}')

    def meas_bg(i, box_i, cls_):  # a measurement during the track: its model calls give way to the tracker's
        with subject.background():
            return meas(i, box_i, cls_)

    # The frames are independent: measured on a few threads. A frame's measurement needs only its box and the
    # subject's class, so while the tracker runs each frame is measured as soon as the tracker places it
    # (track.track's on_frame), with the class the final result is expected to have: the seed row's class, else
    # (the seed matched no detection) the first class any row shows, the rows before it waiting for it. A frame
    # whose final box or class differs (Seed Merge replaced it, or the guess was wrong) is measured again below.
    # The results are the same as measuring after the track: only the measurements overlap the tracker's work.
    # The measurements slow the tracker (it takes about 4 s longer) but the whole request is faster, and fewer
    # speculative threads gave less overlap and a slower request.
    ex = ThreadPoolExecutor(
        TRACK_POOL_FRAMES if track_pool() is not None else TRACK_MEASURE_JOBS, thread_name_prefix='track-measure'
    )
    spec = {}  # frame -> (FRAME_MEAS key, future) of the measurements started during the track
    guess = []  # [the expected final class]; empty until known
    waiting = []  # (frame, box) of rows placed before the class is known

    def speculate(i, bx):
        _, fk = frame_key(i, bx, guess[0])
        if fk is not None and i not in spec and FRAME_MEAS.peek(fk) is None:  # (AutoSubject measured the seed frame)
            spec[i] = (fk, ex.submit(meas_bg, i, bx, guess[0]))

    def on_frame(i, r):
        if not guess and (r.get('cls') is not None or (not nn and i == seed_i)):
            guess.append(r.get('cls'))
        if r.get('box') is None:
            return
        if not guess:
            waiting.append((i, r['box']))
            return
        for j, bx in waiting:
            speculate(j, bx)
        waiting.clear()
        speculate(i, r['box'])

    def run():
        r = res
        if r is None:
            r = track.track(
                read, len(paths), seed_i, box, nn=nn, tracker=tracker, merge=merge, on_frame=on_frame, names=names
            )
        return dict(res=r, meas={}, ms=1e3 * (time.perf_counter() - t0))

    try:
        ent = TRACKS.get(key, run)
        t1 = time.perf_counter()
        scls = next(
            (c for c in [ent['res'][seed_i].get('cls')] + [r.get('cls') for r in ent['res']] if c is not None), None
        )
        todo = {}  # frame -> (its stored inputs, FRAME_MEAS key, future) of the frames measured anew
        for i, r in enumerate(ent['res']):
            if r['box'] is None:
                continue
            mk, fk = frame_key(i, r['box'], scls)
            got = ent['meas'].get(i)
            if got is not None and got[0] == mk:
                continue
            sp = spec.pop(i, None)
            if sp is not None and fk is not None and sp[0] == fk:
                todo[i] = (mk, None, sp[1])
                continue
            if sp is not None:
                sp[1].cancel()
            hit = FRAME_MEAS.peek(fk) if fk is not None else None
            if hit is not None:
                ent['meas'][i] = (mk, copy.deepcopy(hit))
                continue
            todo[i] = (mk, fk, ex.submit(meas, i, r['box'], scls))
        for i, (mk, fk, f) in todo.items():
            m = f.result()
            ent['meas'][i] = (mk, m)
            if fk is not None and 'error' not in m:
                FRAME_MEAS.put(fk, copy.deepcopy(m))
    finally:
        ex.shutdown(wait=True, cancel_futures=True)
    t1b = time.perf_counter()
    rx = ThreadPoolExecutor(
        TRACK_POOL_FRAMES if track_pool() is not None else TRACK_MEASURE_JOBS, thread_name_prefix='track-roi'
    )
    try:  # stage two: the burst's Subject ROI kind and each frame's ROI measurement (no detector, no mask: only the user's own box can be the target)
        rr = (
            track_roi(names, paths, fmap, ent['res'], ent['meas'], stamp, read, rx, user)
            if nn or user
            else dict(kind=None, why='the neural networks are off: no subject mask', n=0, geom={}, read={}, frames={})
        )
    finally:
        rx.shutdown(wait=True, cancel_futures=True)
    t1c = time.perf_counter()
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
        sj = m.get('subj') or {}
        onmask = sj.get('src') == 'mask'
        fu = rr['frames'].get(i) or {}  # the burst's Subject ROI of this frame (None: it has no Subject target)
        zp = fu.get('fa_sm_mg_p')
        zfu = isinstance(zp, (int, float)) and math.isfinite(zp)  # the zone's Fusion Score is the headline
        zblur = fu.get('fa_sm_blur')  # the Blur Meter of the ROI the Subject target rates, else of the tracked box
        rd = dict(
            file=n,
            box=r['box'],
            how=r['how'],
            ncc=r.get('ncc'),
            conf=r.get('conf'),
            p=zp if zfu else sj['p'] if onmask else m.get('p'),
            level=(fu.get('fa_sm_level') or 'unsure') if zfu else sj['level'] if onmask else m.get('level'),
            src=sj['src'] if onmask else 'box',
            box_p=m.get('p'),
            box_level=m.get('level'),
            sub_p=sj.get('p') if onmask else None,
            sub_level=sj.get('level') if onmask else None,
            fusion=fu or None,
            box_row=m.get('box_row'),
            parts=sj.get('parts') if onmask else None,
            part=sj.get('part') if onmask else None,
            roi_kind=fu.get('fa_sm_roi_kind') or None,
            roi_src=fu.get('fa_sm_roi_src') or None,
            blur=zblur or m.get('blur'),
            blur_zone=roi_name(fu.get('fa_sm_roi_kind')) if zblur else 'tracked box',
            how_p='fusion' if zfu else 'subject' if onmask else 'box',
            subj_mask=sj.get('mask'),
            crawl_mask=crawl_pack(r.get('mask'), r.get('crawl_box')) if tracker == 'crawl' else '',
            subj_box=sj.get('sbox'),
            subj_conf=sj.get('conf'),
            subj_cls=sj.get('cls'),
            lib_p=m.get('lib_p'),
            lib_level=m.get('lib_level'),
            model=m.get('model'),
            error=m.get('error'),
            af_box=af,
            af_p=fr.get('mg_p'),
            af_level=fr.get('level'),
            af_on_subject=ov,
            iou_af=None if ov is None else track_iou(af, r['box']),
        )
        if r.get('user_box') is not None:
            rd['user_box'] = r['user_box']
        rows.append(rd)
    return track_clean(
        dict(
            file=names[seed_i],
            seed=[int(round(v)) for v in box],
            nn=nn,
            tracker=tracker or ('combined' if nn else 'classic'),
            version=track.version(),
            frames=rows,
            ms=dict(track=ent['ms'], measure=1e3 * (t1b - t1), roi=1e3 * (t1c - t1b), n=len(paths)),
            roi=dict(kind=rr['kind'], why=rr['why'], n=rr['n'], geom=rr['geom'], read=rr['read']),
        )
    )


PAIR_SET_ENV = (
    'MAGPIE_PAIR_SET'  # JSON file of bursts for Pair Rating: noise_bands.json's near_miss, or {"bursts": [...]}
)
PAIR_LOCAL_ENV = (
    'MAGPIE_PAIR_LOCAL'  # folder of local Pair Rating exports (field.pairs.save_local) and their index.json
)


def pair_set():
    """the burst list Pair Rating offers besides the loaded folders: the file named by MAGPIE_PAIR_SET (default
    <repo>/analysis-scripts/testsets/noise_bands.json when it exists), read as data (never imported): either
    {"near_miss": {"bursts": [...]}} or {"bursts": [...]}; each burst is {id, iso?, frames: [{path, es_rel?}]} with
    paths relative to MAGPIE_RAWS or absolute. The file may carry a top-level "gap": {"top", "cap", "mode", "cap_a"} (pairs.gap_config:
    the Gap Pairs or Rank mode settings of the whole set) and a top-level "prereg" block (its presence only marks the set pre-registered). A burst may carry "ask" (a re-judge item, pair_item_ask: frame-name pairs asked once
    each, with "crop" and "part" of the first judgement to cut the same crop again). -> list of dict(id, files, ref, iso, gap, ask, pin)"""
    p = os.environ.get(PAIR_SET_ENV, '').strip()
    if not p and os.environ.get(PAIR_LOCAL_ENV, '').strip():
        return []  # a local export is rated alone: no probing of the default set's (possibly unmounted) paths
    p = p or os.path.join(HERE, 'analysis-scripts', 'testsets', 'noise_bands.json')
    try:
        with open(p, encoding='utf-8') as f:
            j = json.load(f)
    except (OSError, ValueError):
        return []
    bl = (j.get('near_miss') or j).get('bursts') if isinstance(j, dict) else None
    from field import paths as fpaths

    root = str(fpaths.raws() or '')
    gcfg = dict(j.get('gap')) if isinstance(j, dict) and isinstance(j.get('gap'), dict) else {}
    if isinstance(j, dict) and j.get('prereg'):
        gcfg['prereg'] = True  # a pre-registered set: no rerate, the review sorts by the owner's order only
    gap = pairs.gap_config(gcfg)
    out = []
    for b in bl or []:
        try:
            fs = [x['path'] if os.path.isabs(x['path']) else os.path.join(root, x['path']) for x in b['frames']]
            es = [x.get('es_rel') or 0 for x in b['frames']]
            out.append(
                dict(
                    id=str(b['id']),
                    files=fs,
                    ref=int(max(range(len(fs)), key=lambda i: es[i])),
                    iso=b.get('iso'),
                    gap=gap,
                    **pair_item_ask(b, [os.path.basename(x) for x in fs]),
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    return [b for b in out if all(os.path.isfile(x) for x in b['files'])]


def pair_item_ask(b, names):
    """the re-judge keys of a pair set item b (names: its frames' file names): {"ask": [[name, name], ...]} the pairs to ask
    (every name must be a frame of the item, else ValueError), and with them {"crop": "x,y,size", "part": part} the pinned crop of
    the owner's first judgement (both keys of the item, optional; the crop is on the reference frame, multiples of 4).
    -> dict(ask, pin), ask None and pin None when the item has no ask"""
    ask = b.get('ask')
    if not ask:
        return dict(ask=None, pin=None)
    ask = [(str(x), str(y)) for x, y in ask]
    if any(x not in names or y not in names for x, y in ask):
        raise ValueError('an ask pair names a frame the item does not have')
    pin = None
    if b.get('crop'):
        x, y, size = (int(v) for v in str(b['crop']).split(','))
        pin = dict(crop=f'{x},{y},{size}', part=str(b.get('part') or ''))
    return dict(ask=ask, pin=pin)


def pair_local():
    """the bursts of the local export named by MAGPIE_PAIR_LOCAL: its index.json, {"bursts": [{id, key, n, iso?, dir}]}
    (key: the key picks.csv files the burst under, made from the original RAW files; dir: the burst's folder inside the
    export, with burst.npz). Read as data; a burst whose burst.npz is missing is left out. No RAW file is touched.
    -> list of dict(id, key, n, iso, dir)"""
    root = os.environ.get(PAIR_LOCAL_ENV, '').strip()
    if not root:
        return []
    try:
        with open(os.path.join(root, 'index.json'), encoding='utf-8') as f:
            bl = json.load(f).get('bursts') or []
    except (OSError, ValueError, AttributeError):
        return []
    out = []
    for b in bl:
        try:
            d = os.path.join(root, str(b['dir']))
            if os.path.isfile(os.path.join(d, pairs.LOCAL_FILE)):
                out.append(dict(id=str(b['id']), key=str(b['key']), n=int(b['n']), iso=b.get('iso'), dir=d))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def pair_key(files):
    """the key picks.csv files a burst under: the first frame's folder and file name (symbolic links resolved) and the
    frame count -> str"""
    real = os.path.realpath(files[0])
    return f'{os.path.basename(os.path.dirname(real))}/{os.path.basename(real)}+{len(files)}'


PAIR_PART_V = 'pp2'  # version of the stored Pair Rating parts: bump when the choice of the boxes changes; pp2: no AF anchor in the subject pick or the Part Stage
_PAIR_PARTS = {}  # 'path|size|mtime|version' -> dict(name -> box or None); the store is <state>/pair_parts.json
_PAIR_PARTS_LOCK = threading.Lock()


def _pair_parts_file():
    return os.path.join(CACHE_DIR, 'pair_parts.json')


def _pair_parts_load():
    if _PAIR_PARTS:
        return
    try:
        with open(_pair_parts_file(), encoding='utf-8') as f:
            _PAIR_PARTS.update(json.load(f))
    except (OSError, ValueError):
        pass


def pair_cands(path):
    """the parts of one frame Pair Rating can centre its crop on, computed once and stored: the first call for a file reads
    the frame, runs the subject network and the Part Stage's models, and writes the result to <state>/pair_parts.json (key:
    path, size, modification time, PAIR_PART_V and whether the subject network is installed); every later call, in any viewer run on that state folder, returns the
    stored boxes, so an item always uses the same part, whether or not the networks are loaded at that moment. The AF box is
    read from the file's maker notes, never from the viewer's own frame row, so the folder and the set routes agree.
    -> dict(head, eye, zone, af): each a box (x0, y0, x1, y1) in JPEG px of the frame, or None when not found (no AF box:
    all None). head, eye: the Part Stage's, on the subject the network finds around the AF box (whether or not the Detailed
    switch is on); zone: the subject's library zone (no AF anchor: pp2); af: the AF box. When the subject network is installed but does not
    open, or a model run fails, this raises: nothing is stored and no weaker part stands in (a viewer without any network
    installed gives the AF box, and that is stored too)."""
    from field import meta as fmeta

    st = os.stat(path)
    key = f'{os.path.realpath(path)}|{st.st_size}|{int(st.st_mtime)}|{PAIR_PART_V}|{int(bool(subject.installed()))}'
    with _PAIR_PARTS_LOCK:
        _pair_parts_load()
        got = _PAIR_PARTS.get(key)
    if got is not None:
        return {k: (tuple(v) if v else None) for k, v in got.items()}
    jpg = full_bytes(path)
    W, H, _ = tjdec.header(jpg)
    e, _h, _j = fastframe._meta(path, os.path.basename(path), False)
    boxes = fmeta.af_boxes(e, W, H)
    mode, use, mbox = fastframe._use_box(boxes, frame._in_focus_points(e), W, H)
    fr = dict(
        af_mode=mode,
        af_boxes=';'.join('%d,%d,%d,%d' % tuple(map(round, b)) for b in use) if mode == 'single' else '',
        mbox=','.join(str(round(v)) for v in mbox) if mbox else '',
        iso=e.get('ISO'),
    )
    box = parse_box(fr.get('af_boxes') or '') if fr.get('af_mode') == 'single' else parse_box(fr.get('mbox') or '')
    out = dict(head=None, eye=None, zone=None, af=tuple(box) if box is not None else None)
    if box is not None and subject.installed():
        if not subject.available():  # opens the network now, or says it cannot
            raise RuntimeError('the subject network is installed but does not open')
        seg = subject.segment_box(jpg, box, W, H, None)
        if seg is not None and seg.get('mask') is not None:
            if parts.available() and seg.get('cls') is not None:
                pr = parts.run(jpg, W, H, seg['box'], seg['cls'], seg['mask'])
                for nm, z in parts.zones(pr):
                    if nm in ('eye', 'head'):
                        out[nm] = tuple(z)
            cols = frame.subject_sources(jpg, box, seg, W, H, float(fr.get('iso') or math.nan))
            z = parse_box(cols.get('fa_sm_zone') or '')
            if z is not None and z[2] - z[0] >= 32:
                out['zone'] = tuple(z)
    with _PAIR_PARTS_LOCK:
        _PAIR_PARTS[key] = {k: (list(v) if v else None) for k, v in out.items()}
        tmp = _pair_parts_file() + '.new'
        os.makedirs(os.path.dirname(tmp), exist_ok=True)
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(_PAIR_PARTS, f)
        os.replace(tmp, _pair_parts_file())
    return out


class H(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *a):
        pass

    def send(self, code, body, ctype, cache=None, etag=None, headers=None):
        self._slog_code = code  # for the session log (_logged); a 5xx sent inside an except block keeps its traceback
        if code >= 500 and sys.exc_info()[0] is not None:
            self._slog_tb = traceback.format_exc()
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        if cache:
            self.send_header('Cache-Control', cache)
        if etag:
            self.send_header('ETag', etag)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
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

    def _logged(self, fn):
        """run the request handler fn and give its outcome to the session log (failures and slow requests only)"""
        t0 = time.perf_counter()
        self._slog_code, self._slog_tb = None, None
        try:
            return fn()
        finally:
            sessionlog.http_done(
                self.command, self.path, self._slog_code, 1e3 * (time.perf_counter() - t0), self._slog_tb
            )

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        return self._logged(self._do_GET)

    def do_POST(self):
        return self._logged(self._do_POST)

    # GET endpoints that decode a frame in this process (the pool-less, on-demand ones): they run native decoders
    # (libjpeg, crxfast, LibRaw), so a frame whose analysis failed is refused here, with the row's own note, and
    # never reaches them. The cheap image endpoints (thumb, prvw, full) stay open for a damaged frame with a
    # readable preview (a failure there is a 4xx, see the except below) except the RAW views (r=raw*).
    FRAME_GATED = (
        '/api/libview',
        '/api/libview/img',
        '/api/libview/atlas',
        '/api/debug/package',
        '/api/subject',
        '/api/focusmap',
        '/api/blur',
        '/api/motion',
    )

    def bad_frame_reply(self, u, q):
        """True when this GET names a frame that cannot be read or analysed and the reply (a 4xx with a short
        message) has been sent: a name that is under a root but is not a regular file (a broken link, a pipe, a
        folder) for any frame endpoint, and a frame with an error row for the endpoints of FRAME_GATED and the
        RAW views of /api/full. False for everything else (the endpoint runs as usual)"""
        raw_view = u.path == '/api/full' and q.get('r') in RAW_VIEWS
        if u.path not in self.FRAME_GATED and u.path not in (
            '/api/thumb',
            '/api/prvw',
            '/api/full',
            '/api/exif',
            '/api/afring',
        ):
            return False
        p = q.get('p') or q.get('path')
        if not p or '\0' in p or not os.path.isabs(p):
            return False
        ap = os.path.abspath(p)
        if not ap.lower().endswith(EXT) or not any(
            ap == r or ap.startswith(r.rstrip(os.sep) + os.sep) for r in STORE.roots
        ):
            return False
        if not os.path.isfile(ap):  # allowed() would answer 'not under a root': say what is really wrong
            if os.path.islink(ap) and not os.path.exists(ap):
                self.send(422, 'unreadable file: broken link, the file it points to is missing', 'text/plain')
            elif os.path.lexists(ap):
                self.send(422, 'unreadable file: not a regular file (a folder, pipe or device)', 'text/plain')
            else:
                self.send(404, 'unreadable file: it does not exist any more', 'text/plain')
            return True
        if u.path in self.FRAME_GATED or raw_view:
            row = STORE.cache.get(sig_safe(ap))
            if row is not None and row.get('error'):
                self.send(422, row.get('note') or row['error'], 'text/plain')
                return True
        return False

    def _do_GET(self):
        try:
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            if self.bad_frame_reply(u, q):
                return None
            if u.path in ('/', '/index.html'):
                return self.send(
                    200,
                    open(os.path.join(STATIC, 'index.html'), 'rb').read().replace(b'__IMAGE_V__', IMAGE_V.encode()),
                    'text/html; charset=utf-8',
                    'no-cache',
                )
            if u.path == '/log.html':  # the Session log page (opened from the Settings)
                return self.send(
                    200, open(os.path.join(STATIC, 'log.html'), 'rb').read(), 'text/html; charset=utf-8', 'no-cache'
                )
            if u.path == '/api/sessionlogs':  # the session files of this viewer's logs folder, newest first
                return self.json(
                    dict(
                        files=sessionlog.files(),
                        current=os.path.basename(sessionlog.path()),
                        trace=sessionlog.trace_on(),
                    )
                )
            if (
                u.path == '/api/sessionlog'
            ):  # ?file=NAME&since=N&limit=M: the records of one session file from line N on
                try:
                    since = int(q.get('since') or 0)
                    limit = int(q['limit']) if q.get('limit') not in (None, '') else None
                except ValueError:
                    return self.json(dict(error='since and limit must be whole numbers'), 400)
                r = sessionlog.read(q.get('file') or os.path.basename(sessionlog.path()), since, limit)
                return self.json(r) if r is not None else self.json(dict(error='no such session file'), 404)
            if u.path == '/pairs.html':  # Pair Rating (proposed): the pairwise sharpness comparison page
                return self.send(
                    200, open(os.path.join(STATIC, 'pairs.html'), 'rb').read(), 'text/html; charset=utf-8', 'no-cache'
                )
            if u.path.startswith('/api/pair/'):
                return self.get_pair(u.path[len('/api/pair/') :], q)
            if u.path.startswith('/icons/'):
                # only files that sit directly in viewer/icons/ (the name may not contain a path separator)
                name = u.path[len('/icons/') :]
                fp = os.path.join(STATIC, 'icons', name)
                if (
                    not name
                    or '/' in name
                    or '\\' in name
                    or name.startswith('.')
                    or not name.endswith('.png')
                    or not os.path.isfile(fp)
                ):
                    return self.send(404, b'not found', 'text/plain')
                return self.send(200, open(fp, 'rb').read(), 'image/png', 'public, max-age=86400')
            if u.path == '/api/tree':
                top = want = None
                if q.get('d'):
                    top = STORE.allowed(q['d'], want_dir=True)
                    if not top:
                        return self.json(dict(error='not under a root'), 403)
                if q.get('open'):
                    want = STORE.allowed(q['open'], want_dir=True)
                STORE.scan_tree(refresh=q.get('refresh') == '1')
                dirs = STORE.tree(top, want)
                with STORE.lock:
                    ix = STORE.tree_index
                    scan = dict(state=ix['state'], scanned=ix['scanned'], errors=list(ix['errors']))
                return self.json(
                    dict(
                        roots=STORE.roots,
                        top=top,
                        dirs=dirs,
                        scan=scan,
                        pick=self.local(),
                        recent=len(recent_roots()),
                        recent_list=recent_list(self.local()),
                    )
                )
            if u.path == '/api/root/prepare':
                return self.json(STORE.prepare_state())
            if u.path == '/api/engines':
                return self.json(dict(STORE.engines_state(), owner=OWNER[0]))
            if u.path == '/api/workers':
                return self.json(STORE.workers_state())
            if u.path in ('/api/folder', '/api/status'):
                d = STORE.allowed(q.get('d'), want_dir=True)
                if not d:
                    return self.json(dict(error='not under a root'), 403)
                st = STORE.folder(d) if u.path == '/api/folder' else STORE.folders.get(d) or STORE.folder(d)
                bx = STORE.box
                out = dict(
                    dir=d,
                    state=st['state'],
                    done=st['done'],
                    total=st['total'],
                    err=st['err'],
                    rev=st['rev'],
                    boot=BOOT,
                    det=dict(mode=STORE.det_mode, reason=STORE.det_off),
                    box=dict(st['box'], backend=bx['name'], requested=bx['requested'], reason=bx['reason']),
                )
                out['occ'] = dict(on=subject_cpu.REJECT)
                out['rgd'] = Store.rgd_status(st)  # pass 2, in bursts (the AF target's, then the subject target's)
                bf = st.get('blurfill')
                out['bmeter'] = dict(
                    on=blurmeter.ENABLED, fill=(bf['total'] - bf['done']) if bf else 0, total=bf['total'] if bf else 0
                )
                out['wrongpart'] = bool(cppmodel.WRONGPART)  # the automatic wrong part sharp level (MAGPIE_WRONGPART=1)
                out['levels'] = list(
                    merged.LEVELS
                )  # the four levels of the Fusion Score, best first (unsure: errored, no score)
                out['bands'] = list(merged.BANDS)  # the fixed score cuts Sharp / Probably sharp / Soft (merged.BANDS)
                out['noise_max'] = merged.noise_max()  # the Noise Ceiling (fa_sn)
                out['phase'] = st.get('phase') or ''
                if any(orf.is_orf(p) for p in st['paths']):
                    out['orf'] = dict(
                        source=orf.source_used(),
                        note=orf.source_note(),
                        tip=orf.source_note()
                        or f'ORF: display: camera JPEG; analysis: {orf.source_used() == "raw" and "developed RAW" or "camera preview JPEG"} (MAGPIE_ORF_SOURCE).',
                    )
                out['nn'] = STORE.nn_state()
                fps = 0.0
                if st.get('state') == 'running':
                    samples = st.get('fps_samples')
                    now = time.monotonic()
                    if samples and len(samples) >= 2:
                        t_old, n_old = samples[0]
                        dt = now - t_old
                        if dt > 0.1:
                            fps = round((st['done'] - n_old) / dt, 1)
                    elif st.get('t0'):
                        dt = time.time() - st['t0']
                        if dt > 0.1:
                            fps = round(st.get('analysed', 0) / dt, 1)
                elif st.get('state') == 'done' and st.get('secs') and st.get('analysed'):
                    fps = round(st['analysed'] / max(0.1, st['secs']), 1)

                out['fps'] = fps
                reading = (
                    out['state'] == 'running'
                    or out['box']['state'] == 'running'
                    or out['rgd']['state'] == 'running'
                    or out['bmeter']['fill'] > 0
                )
                dk = STORE.disk_monitor.sample(d, active=reading)
                out.update(dk)
                if dk['drive_slow'] and STORE.disk_monitor.first_slow(d):
                    print(
                        f'drive: {d} on {dk["drive"]} reads slower than USB 2: {dk["busy_mb_s"]} MB/s while busy'
                        f' ({round(100 * (dk["util"] or 0))} % busy; limit {dk["drive_min"]:g} MB/s)',
                        file=sys.stderr,
                    )
                if u.path == '/api/folder':
                    # the frames analysed so far; with since=R only those whose output changed after rev R
                    since = q.get('since')
                    with STORE.lock:
                        if since is not None and since.isdigit():
                            frames = [
                                st['fmap'][n] for n, r in st['frev'].items() if r > int(since) and n in st['fmap']
                            ]
                            if st['orev'] > int(since):
                                out['order'] = st['forder']
                        else:
                            since = None
                            frames = list(st['frames'])
                        if since is None:
                            # a short signature of every file (size and exact mtime) that the page puts into its image
                            # URLs: another card with the same file names gets new URLs, not the browser's cached images
                            out['fv'] = {os.path.basename(p): file_ver(p) for p in st['paths']}
                        out.update(
                            files=[os.path.basename(p) for p in st['paths']],
                            frames=frames,
                            bursts=st['bursts'],
                            sj_bursts=(st.get('sj') or {}).get('bursts')
                            or [],  # the Subject target's burst summaries (same shape)
                            rev=st['rev'],
                            delta=since is not None,
                        )
                return self.json(out)
            if u.path.startswith('/api/scale'):
                return self.get_scale(u.path, q)
            if u.path in ('/api/libview', '/api/libview/img', '/api/libview/atlas'):
                return self.get_libview(u.path, q)
            if u.path == '/api/libview/rows':
                return self.get_libview_rows(q)
            if u.path == '/api/libview/heat':
                return self.get_libview_heat(q)
            if u.path == '/api/debug/package':
                return self.get_debug_package(q)
            if u.path == '/api/subject':
                return self.get_subject(q)
            if u.path == '/api/focusmap':
                return self.get_focusmap(q)
            if u.path == '/api/lineup':
                return self.get_lineup(q)
            if u.path == '/api/blur':
                return self.get_blur(q)
            if u.path == '/api/motion':
                return self.get_motion(q)
            if u.path == '/api/trackcands':
                return self.get_trackcands(q)
            if u.path == '/api/tracked':
                d = STORE.allowed(q.get('d'), want_dir=True)
                if not d:
                    return self.json(dict(error='not under a root'), 403)
                st = STORE.folders.get(d) or STORE.folder(d)
                with TRACKED_LOCK:
                    t = tracked_load()
                    cur = tracked_folder(t, d)
                cur = {b: zone_merged(d, ov) for b, ov in cur.items()}  # the zone burst's Fusion Score, once registered
                # while the folder loads, its bursts may still change: the page asks again (pending)
                busy = (tracked_queue(d, cur) if st['state'] == 'done' else bool(t.get(d))) or any(
                    ov.get('zone_pending') for ov in cur.values()
                )
                fail = {
                    ov['burst']: v
                    for ov in cur.values()
                    for (fd, k), v in list(TRACKED_JOBS.items())
                    if fd == d and k == ov['key'] and v.startswith('failed')
                }
                left = sum(1 for k, v in list(TRACKED_JOBS.items()) if k[0] == d and v in ('queued', 'running'))
                TRACKED_PEAK[d] = max(left, TRACKED_PEAK.get(d, 0)) if left else 0  # the queue's size at its largest
                return self.json(
                    dict(dir=d, bursts=cur, pending=busy, failed=fail, left=left, of=max(left, TRACKED_PEAK.get(d, 0)))
                )
            if u.path == '/api/caches':
                return self.json(dict(state=CACHE_DIR, sections=caches_info()))
            if u.path == '/api/ratetools':
                return self.json(RATES.tools())
            if u.path == '/api/autoseedset':
                return self.json(dict(on=auto_seed_setting()))
            if u.path == '/api/blurmeter':
                return self.json(dict(on=blurmeter.ENABLED))
            if u.path == '/api/marks':
                return self.get_marks(q)
            if u.path == '/api/ratings':
                d = STORE.allowed(q.get('d'), want_dir=True)
                if not d:
                    return self.json(dict(error='not under a root'), 403)
                return self.json(RATES.folder(d))
            if u.path == '/api/cull/batch/status':
                return self.get_cull_batch_status(q)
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
                e = EXIFS.get(sig(p), lambda: exif_fields(p))
                if q.get('ro'):  # ro=1: add derived sensor depth and its evidence for the open frame
                    ro = READOUTS.get((sig(p), readout.VERSION), lambda: readout_class(p))
                    e = dict(e, SensorReadout=ro)
                return self.json(e)
            if u.path == '/api/afring':
                p = STORE.allowed(q.get('p'))
                if not p:
                    return self.json(dict(error='not under a root'), 403)
                if not p.lower().endswith('.cr3'):
                    return self.json(
                        dict(kind='no_history', error='AF ring history is available only for CR3 files.'), 200
                    )
                try:
                    signature = afring_sig(p)

                    def load_ring():
                        data = afring.read(p)
                        if afring_sig(p) != signature:
                            raise afring.RingError('changed', 'File changed while reading AF history; retry.')
                        return data

                    data = AFRINGS.get(signature, load_ring)
                    if afring_sig(p) != signature:
                        raise afring.RingError('changed', 'File changed while reading AF history; retry.')
                    return self.json(dict(kind='ok', history=data))
                except afring.RingError as e:
                    return self.json(dict(kind=e.kind, error=str(e)), 409 if e.kind == 'changed' else 200)
                except OSError:
                    return self.json(dict(kind='error', error='AF ring file could not be read.'), 200)
            if u.path in ('/api/thumb', '/api/prvw', '/api/full'):
                with IMG_ACTIVE_LOCK:
                    IMG_ACTIVE[0] += 1
                try:
                    p = STORE.allowed(q.get('p'))
                    if not p:
                        return self.send(403, 'not under a root', 'text/plain')
                    s = sig(p)
                    # stable across restarts
                    raw = q.get('r') if u.path == '/api/full' and q.get('r') in RAW_VIEWS else None
                    # fmt=rgba: the RAW view as uncompressed pixels, for a browser on this computer only (179 MB per frame)
                    want_px = bool(raw) and q.get('fmt') == 'rgba'
                    # the RAW view's tone: Exposure Tone unless tone=std asks for the older Matched Tone
                    tone = q.get('tone') if q.get('tone') in rawrender.TONES else 'exp'
                    ev_str = q.get('ev')
                    try:
                        ev = float(ev_str) if ev_str else 0.0
                    except (ValueError, TypeError):
                        ev = 0.0
                    px = want_px and self.local()
                    etag = (
                        '"%s"'
                        % hashlib.sha1(
                            (
                                s
                                + u.path
                                + IMAGE_V
                                + (raw and raw + tone + (ev_str or '') or '')
                                + ('rgba' if px else '')
                            ).encode()
                        ).hexdigest()[:16]
                    )
                    if etag in (self.headers.get('If-None-Match') or ''):
                        self.send_response(304)
                        self.send_header('ETag', etag)
                        self.send_header('Cache-Control', 'private, max-age=86400')
                        return self.end_headers()
                    t_img, miss = time.perf_counter(), []
                    if u.path == '/api/thumb':
                        body = THUMBS.get(s, lambda: miss.append(1) or prepared_image(p, 'thumb'))
                        sessionlog.trace(
                            'img',
                            ep='thumb',
                            file=os.path.basename(p),
                            miss=bool(miss),
                            kb=len(body or b'') // 1024,
                            dur_ms=round(1e3 * (time.perf_counter() - t_img), 1),
                        )
                    elif u.path == '/api/prvw':
                        body = PRVWS.get(s, lambda: miss.append(1) or prepared_image(p, 'prvw'))
                        sessionlog.trace(
                            'img',
                            ep='prvw',
                            file=os.path.basename(p),
                            miss=bool(miss),
                            kb=len(body or b'') // 1024,
                            dur_ms=round(1e3 * (time.perf_counter() - t_img), 1),
                        )
                    elif px and (
                        pix := RAWPIX.get((s, raw, tone, ev), lambda: raw_full_rgba(p, raw == 'rawv', tone, ev=ev))
                    ):
                        data, w, h = pix  # no-store: the browser must not keep 179 MB in its disk cache
                        return self.send(
                            200,
                            data,
                            'application/octet-stream',
                            'no-store',
                            etag,
                            headers={'X-Pixel-Format': 'rgba', 'X-Image-Width': str(w), 'X-Image-Height': str(h)},
                        )
                    elif raw:  # the experimental RAW view: (JPEG bytes, why it is the camera JPEG instead or '')
                        body, why = RAWFULLS.get((s, raw, tone, ev), lambda: raw_full(p, raw == 'rawv', tone, ev=ev))
                        if why:  # a fallback is not cached by the browser: the page reads the header on each load
                            return self.send(200, body, 'image/jpeg', 'no-store', None, headers={'X-Raw-Fallback': why})
                        if want_px and not px:  # a client on another computer never gets the pixels: the JPEG, and why
                            fb = {'X-Fmt-Fallback': 'uncompressed pixels are for this computer only'}
                            return self.send(200, body, 'image/jpeg', 'no-store', etag, headers=fb)
                    else:
                        body = FULLS.get(s, lambda: display_bytes(p))
                    return self.send(200, body, 'image/jpeg', 'private, max-age=86400', etag)
                finally:
                    with IMG_ACTIVE_LOCK:
                        IMG_ACTIVE[0] -= 1
            self.send(404, 'not found', 'text/plain')
        except (BrokenPipeError, ConnectionResetError):
            pass
        except (OSError, ValueError) as e:
            # a file that cannot be read or parsed is the file's fault, not the viewer's: a 4xx with a short message
            # (permission denied, gone, not a CR3, damaged data), no traceback
            code = 403 if isinstance(e, PermissionError) else 404 if isinstance(e, FileNotFoundError) else 422
            msg = af_field.plain_error(e) if isinstance(e, OSError) else f'damaged file: {e}'
            print(f'{self.path}: {type(e).__name__}: {e} (answered {code})', file=sys.stderr)
            try:
                self.send(code, msg, 'text/plain')
            except Exception:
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

    def _do_POST(self):
        try:
            err = self.cross_site()
            if err:
                return self.json(dict(error=err), 403)
            if urlparse(self.path).path.startswith('/api/pair/'):
                return self.post_pair(urlparse(self.path).path[len('/api/pair/') :])
            if urlparse(self.path).path in ('/api/cull', '/api/cull/pick', '/api/cull/forget'):
                return self.post_cull(urlparse(self.path).path)
            if urlparse(self.path).path in ('/api/cull/batch', '/api/cull/batch/cancel'):
                return self.post_cull_batch(urlparse(self.path).path)
            if urlparse(self.path).path in (
                '/api/root/pick',
                '/api/root/add',
                '/api/root/forget',
                '/api/root/recent/remove',
                '/api/root/recent/restore',
                '/api/root/prepare',
                '/api/root/prepare/cancel',
            ):
                return self.post_root(urlparse(self.path).path)
            if urlparse(self.path).path == '/api/sessionlog':  # the page's own log records, batched: {events: [...]}
                n = self.clen(2_000_000)
                if n is None:
                    return
                try:
                    q = json.loads(self.rfile.read(n) or b'{}')
                except ValueError:
                    return self.json(dict(error='bad JSON'), 400)
                return self.json(dict(ok=True, n=sessionlog.client(q.get('events') if isinstance(q, dict) else None)))
            if urlparse(self.path).path == '/api/occluder':
                return self.post_occluder()
            if urlparse(self.path).path == '/api/blurmeter':
                return self.post_blurmeter()
            if urlparse(self.path).path == '/api/nn':
                return self.post_nn()
            if urlparse(self.path).path == '/api/engine':
                return self.post_engine()
            if urlparse(self.path).path == '/api/workers':
                return self.post_workers()
            if urlparse(self.path).path == '/api/ratetools':
                return self.post_ratetools()
            if urlparse(self.path).path == '/api/ratemode':
                return self.post_ratemode()
            if urlparse(self.path).path == '/api/autoseedset':
                return self.post_autoseedset()
            if urlparse(self.path).path == '/api/caches/reset':
                return self.post_caches_reset()
            if urlparse(self.path).path == '/api/track':
                return self.post_track()
            if urlparse(self.path).path == '/api/marks':
                return self.post_marks()
            if urlparse(self.path).path == '/api/motion/anchor':
                return self.post_motion_anchor()
            if urlparse(self.path).path == '/api/autoseed':
                return self.post_autoseed()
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
            row = RATES.add(
                p,
                *rt,
                q.get('shown'),
                rate_snapshot(fr, STORE.cache.get(sig(p)), q),
                SCALE.record(p, fr, not q.get('shown')),
            )
            return self.json(
                dict(
                    ok=True,
                    file=os.path.basename(p),
                    rating=row['rating'],
                    grade=row['grade'],
                    tags=[t for t in row['tags'].split(';') if t],
                    focus=[int(row['focus_x']), int(row['focus_y'])] if row['focus_x'] != '' else None,
                )
            )
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            traceback.print_exc()
            try:
                self.json(dict(error=f'{type(e).__name__}: {e}'), 500)
            except Exception:
                pass

    def get_subject(self, q):
        """GET /api/subject?p=FILE: the Subject target's geometry in the frame (the burst's applied track, tracked.json):
        sources.yolo = {box, conf, outline, src, p, level}: the subject's box in image pixels, the mask network's
        confidence, its mask outline (segments [x0, y0, x1, y1] in image pixels along the packed mask's cell
        edges), src ('mask' or 'box'), and the frame's P(sharp) and level from
        the selection. sources is {} when the burst has no selection or the subject is out of this frame. The rating mode does not
        matter here (a mode=box query is ignored): the page decides whether and how to draw the subject (S key; gray when the AF box
        is the rating target)"""
        p = STORE.allowed(q.get('p'))
        if not p:
            return self.json(dict(error='not under a root'), 403)
        sel = selected_frame(p)[0]
        if not sel:
            return self.json(dict(file=os.path.basename(p), sources={}))
        sj = _ent_subj(sel)
        box = sj.get('box') or sel[5]
        try:
            outline = subject_cpu.mask_outline(sj.get('mask') or '')
        except Exception:
            outline = []
        try:  # the Crawl Tracker's own mask (a crawl track only): the page draws it as the tracker's outline
            crawl_outline = subject_cpu.mask_outline(sj.get('cmask') or '')
        except Exception:
            crawl_outline = []
        return self.json(
            dict(
                file=os.path.basename(p),
                sources={
                    'yolo': dict(
                        box=box,
                        conf=sj.get('conf'),
                        outline=outline,
                        crawl_outline=crawl_outline,
                        src=sj.get('src'),
                        p=sel[0],
                        level=sel[1],
                    )
                },
            )
        )

    def get_blur(self, q):
        """GET /api/blur?p=FILE[&src=af|subject]: the Blur Meter of one frame with its tiles, for the page's Motion overlay
        (field/fastframe.blur_detail: the crop and box of the default pass, rated again with every tile kept). The
        tiles are rects in full-resolution image pixels with the status, the motion length and the direction of
        each. src=af (default): the AF box, as the default pass. src=subject: the subject of the frame, the burst's
        applied selection (tracked.json: its mask, else its box; label 'subject (tracked)'), else the frame's own
        detector subject box (the cached subj_box; label 'subject (detector box)'); with neither the answer is
        rated false, subject_none true, and no AF box stands in for it. The answer carries region_label, the name of
        the rated region. Display only: computed on demand from the file (read only), kept in a small in-memory
        LRU (keyed by the file and the region), never written to a row"""
        p = STORE.allowed(q.get('p'))
        if not p:
            return self.json(dict(error='not under a root'), 403)
        if not blurmeter.ENABLED:
            return self.json(dict(error='Motion measurements are off (Settings, Experimental)'), 409)
        want = 'subject' if q.get('src') == 'subject' else 'af'
        region, label = None, 'AF box'
        if want == 'subject':
            sel, _ = selected_frame(p, True)
            if sel:
                sj = _ent_subj(sel)
                region = dict(box=sj.get('box') or sel[5], mask=sj.get('mask') or '')
                label = 'subject (tracked)'
            else:
                r = STORE.cache.get(sig(p)) or {}
                for part in str(r.get(focus_abs.src_cols('yolo')['subj_box']) or '').split(';'):
                    bx = parse_box(part)
                    if bx and bx[2] > bx[0] and bx[3] > bx[1]:
                        region, label = dict(box=bx, mask=''), 'subject (detector box)'
                        break
            if region is None:
                return self.json(
                    dict(
                        rated=False,
                        subject_none=True,
                        region_label='subject',
                        why='no subject in this frame (none tracked, none found by the detector)',
                        file=os.path.basename(p),
                    )
                )
        key = (sig(p), want, json.dumps(region, sort_keys=True) if region else '')

        def make():
            # one blur at a time, and it yields to the image requests running now (the page's frame switch), up to BLUR_YIELD_S
            with BLUR_LOCK:
                t_end = time.monotonic() + BLUR_YIELD_S
                while IMG_ACTIVE[0] and time.monotonic() < t_end:
                    time.sleep(0.01)
                if self.client_gone():
                    raise ConnectionAbortedError('client left before the blur started')
                return dict(fastframe.blur_detail(p, region), region_label=label)

        try:
            d = BLURS.get(key, make)
        except ConnectionAbortedError:
            return
        except Exception as e:
            return self.json(dict(error=f'blur tiles failed ({type(e).__name__}: {e})'), 500)

        def clean(v):
            if isinstance(v, float):
                return v if math.isfinite(v) else None
            if isinstance(v, dict):
                return {k: clean(x) for k, x in v.items()}
            if isinstance(v, (list, tuple)):
                return [clean(x) for x in v]
            return v

        return self.json(dict(clean(d), file=os.path.basename(p), cap_px=clean(d.get('blur_cap'))))

    def client_gone(self):
        """-> True when the client closed its end of the connection (the page aborted the request); a read of the
        socket that would block means it is still open. Used to skip a blur nobody waits for"""
        try:
            self.connection.setblocking(False)
            try:
                return self.connection.recv(1, socket.MSG_PEEK) == b''
            finally:
                self.connection.setblocking(True)
        except (BlockingIOError, InterruptedError):
            return False
        except OSError:
            return True

    def get_focusmap(self, q):
        """GET /api/focusmap?p=FILE[&chunk=PX]: the whole-frame focus map of one frame (field/focusmap.py): the
        library p of every chunk of the full-size JPEG, and the summary against the AF box and the subject
        boxes. Display only: computed on demand, kept in a small in-memory LRU, never written to a row"""
        p = STORE.allowed(q.get('p'))
        if not p:
            return self.json(dict(error='not under a root'), 403)
        try:
            from field import focusmap
        except Exception as e:  # a broken module must not take the viewer down
            return self.json(dict(error=f'focus map unavailable ({type(e).__name__}: {e})'), 503)
        r = STORE.cache.get(sig(p)) or {}
        try:
            chunk = int(q.get('chunk') or stackmap.chunk_for(r.get('img_w')))
        except ValueError:
            chunk = stackmap.chunk_for(r.get('img_w'))
        chunk = min(2048, max(stackmap.MIN_CHUNK, chunk))
        iso = fnum(r.get('iso'))
        iso = (
            iso if math.isfinite(iso) else None
        )  # in the key: a map made before the frame's row existed (no ISO) is redone
        try:
            fm = FOCUSMAPS.get((sig(p), chunk, iso), lambda: focusmap.compute(full_bytes(p), iso, chunk))
        except Exception as e:
            return self.json(dict(error=f'focus map failed ({type(e).__name__}: {e})'), 500)
        af = parse_box(r.get('mbox') or '') or parse_box(r.get('af_boxes') or '')
        subs = {x: parse_box(r.get(focus_abs.src_cols(x)['subj_box']) or '') for x in SOURCES}
        out = focusmap.as_json(fm, focusmap.features(fm, af, {x: b for x, b in subs.items() if b}))
        out.update(
            file=os.path.basename(p), af=af, subjects={x: b for x, b in subs.items() if b}, sharp_p=focusmap.SHARP_P
        )
        if r.get('af_mode') == 'none':  # no AF box (manual focus): the Stack Map of the frame's burst
            try:
                out['stack'] = self.stack_of(p, chunk)
            except Exception as e:
                out['stack'] = dict(error=f'{type(e).__name__}: {e}')
        return self.json(out)

    def get_lineup(self, q):
        """GET /api/lineup?d=FOLDER&file=NAME[&anchor=subj&c=FILE:CX:CY|...]: the registered crops of the burst that holds frame
        NAME, for the page's Registered follow (display only). Returns dict(state, why, crop (side of the registered crop,
        sensor px), ref (file of the reference or None), anchor ('af' or 'subj'), prog ([done, total] frames while a subject
        registration runs, else None), frames): state is 'ok' (some frame is registered), 'pending' (the pass has not reached
        the burst), 'off' (MAGPIE_RGD=0 or the library lacks the exports; why says which) or 'none' (the frame has no burst
        mate). frames: one dict per frame of the burst in capture (file) order with file, state ('registered', 'unregistered',
        'pending', 'off'), why, ref, x0, y0 (the registered crop's origin, sensor px), ix0, iy0 (the same in image px, the
        page's frame), dx, dy (the shift of that crop against the reference's, sensor px), ncc, score, mg_p, level, gd_z,
        bl_x, bl_rel, bl_term (Burst Octaves, null when none),
        x_rel (regdetail.describe) and orient. The crops are those of the scoring
        registration (anchor 'af': the reference's single AF box). With anchor=subj and c (the subject box centres of the
        burst's frames in image px, FILE:CX:CY joined by |) and a subject centre for the scoring reference, the burst is
        registered again with the reference crop centred on that subject (regdetail.register_anchored, once per burst and
        anchor, kept in memory in ANCHORED, never in the scoring cache): the answer is the AF-box crops with prog set until it
        is done, then the subject-anchored ones with anchor 'subj'. mg_p, level and x_rel always come from the scoring"""
        d = STORE.allowed(q.get('d'), want_dir=True)
        name = q.get('file') or ''
        if not d:
            return self.json(dict(error='not under a root'), 403)
        STORE.want_rgd(d)  # Follow: Registered needs the registrations: asking for them starts the pass
        st = STORE.folders.get(d)
        with STORE.lock:
            fmap = dict(st['fmap']) if st and st.get('fmap') else {}
            names = [os.path.basename(p) for p in st['paths']] if st else []
            reg = dict(STORE.rgd)
        me = fmap.get(name)
        if me is None:
            if name in names:  # in the listing, not scored yet: the first pass has not reached it
                return self.json(
                    dict(
                        state='pending',
                        why='the first pass has not reached this frame',
                        crop=regdetail.CROP,
                        ref=None,
                        anchor='af',
                        prog=None,
                        frames=[],
                    )
                )
            return self.json(dict(error='no such frame'), 404)
        b = me.get('burst')
        mates = [n for n in names if n in fmap and b is not None and fmap[n].get('burst') == b]
        out = dict(state='none', why='', crop=regdetail.CROP, ref=None, anchor='af', prog=None, frames=[])
        if not regdetail.enabled():
            return self.json(dict(out, state='off', why=regdetail.why_off() or 'switched off (MAGPIE_RGD=0)'))
        if len(mates) < 2:
            return self.json(dict(out, why='a single frame, no burst'))
        rows = []
        for n in mates:
            r = fmap[n]
            e = reg.get(regdetail.key_of(os.path.join(d, n))) or {}
            ds = regdetail.describe(r)

            def num(v):
                try:
                    v = float(v)
                except (TypeError, ValueError):
                    return None
                return v if math.isfinite(v) else None

            rows.append(
                dict(
                    file=n,
                    state=ds['state'],
                    why=ds['why'],
                    ref=bool(ds['ref']),
                    x0=e.get('x0') if ds['state'] == 'registered' else None,
                    y0=e.get('y0') if ds['state'] == 'registered' else None,
                    ncc=num(e.get('ncc')),
                    score=num(e.get('score')),
                    mg_p=num(r.get('mg_p')),
                    level=r.get('level'),
                    gd_z=ds['gd_z'],
                    bl_x=num(r.get('bl_x')),
                    bl_rel=num(r.get('bl_rel')),
                    bl_term=num(r.get('bl_term')),
                    x_rel=ds['x_rel'],
                    orient=r.get('Orientation') or '',
                )
            )
        ref = next((r for r in rows if r['ref'] and r['x0'] is not None), None)
        if ref is None:
            pend = [r for r in rows if r['state'] == 'pending']
            why = 'registration pending' if pend else next((r['why'] for r in rows if r['why']), 'no reference')
            return self.json(dict(out, state='pending' if pend else 'none', why=why, frames=rows))
        out.update(state='ok', ref=ref['file'], frames=rows)
        cs = self.lineup_centres(q.get('c'))
        if q.get('anchor') == 'subj' and ref['file'] in cs:
            sub = self.lineup_anchored(d, st, rows, ref['file'], cs, fmap)
            if sub and sub['state'] == 'running':
                out['prog'] = [sub['done'], sub['total']]
            elif sub and sub['state'] == 'done':
                by = {r['file']: r for r in sub['rows']}
                for r in rows:
                    o = by.get(r['file'])
                    if o:
                        r.update(o)
                out.update(anchor='subj', ref=sub['ref'])
            elif sub:
                out['why'] = sub['why']
        ref = next((r for r in rows if r['file'] == out['ref']), ref)
        for r in rows:
            r['dx'] = r['x0'] - ref['x0'] if r['x0'] is not None else None
            r['dy'] = r['y0'] - ref['y0'] if r['x0'] is not None else None
            cl, ct = self.crop_offset(os.path.join(d, r['file']))
            r['ix0'] = r['x0'] - cl if r['x0'] is not None and cl is not None else None
            r['iy0'] = r['y0'] - ct if r['x0'] is not None and cl is not None else None
        return self.json(out)

    @staticmethod
    def crop_offset(path):
        """(left, top) of the CR3's JPEG-sized crop on the sensor, so that image px + this = sensor px; (None, None) when
        the file cannot be read"""
        try:
            c = rawcrop.info(path, measure=False)['crop']
            return int(c[0]), int(c[1])
        except Exception:  # noqa: BLE001 - a bad file has no crop: the page shows it unregistered
            return None, None

    @staticmethod
    def lineup_centres(s):
        """the c parameter of GET /api/lineup, 'FILE:CX:CY|FILE:CX:CY|...' -> dict file -> (cx, cy) (finite floats only)"""
        out = {}
        for part in str(s or '').split('|'):
            try:
                f, x, y = part.rsplit(':', 2)
                x, y = float(x), float(y)
            except ValueError:
                continue
            if f and math.isfinite(x) and math.isfinite(y):
                out[f] = (x, y)
        return out

    def lineup_anchored(self, d, st, rows, ref_file, cs, fmap):
        """the subject-anchored registration of the burst whose lineup rows are rows (get_lineup): started in a thread on the
        box pool when ANCHORED has none for this (folder, frames, reference anchor rounded to 16 px), else its state. cs: the
        subject centres in image px; a frame without one is anchored on its single AF box. Returns dict(state 'running' |
        'done' | 'error', done, total, why, ref (file), rows (dicts file, state, why, ref, x0, y0, ncc, score))"""
        names = [r['file'] for r in rows]
        try:
            sigs = [regdetail.file_sig(os.path.join(d, n)) for n in names]
        except OSError:
            return None
        cache = STORE._rgd_cache(d)
        cache.load()
        ent = {sg: e for b in cache.bursts.values() for sg, e in b.get('frames', {}).items()}
        specs, kept = [], []
        for n, sg in zip(names, sigs):
            r, e = fmap[n], ent.get(sg)
            if r.get('af_mode') != 'single' or e is None:
                continue
            a, bb = e.get('a'), e.get('b')
            ok_ab = bool(
                a is not None
                and bb is not None
                and math.isfinite(a)
                and math.isfinite(bb)
                and a >= 0
                and a * 1000 + bb > 0
            )
            c = cs.get(n)
            if c is None:
                bx = parse_box(r.get('af_boxes'))
                c = ((bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2) if bx else None
            p = r.get('mg_p_base', r.get('mg_p'))  # the reference is the frame with the highest shown score
            p = float(p) if p is not None and math.isfinite(float(p)) else math.nan
            specs.append((os.path.join(d, n), (float(a or 0), float(bb or 0)), c, p, ok_ab))
            kept.append(n)
        rc = cs[ref_file]
        key = (d, tuple(sigs), round(rc[0] / 16), round(rc[1] / 16))
        with STORE.lock:
            sub = ANCHORED.get(key)
            if sub is None:
                sub = ANCHORED[key] = dict(state='running', done=0, total=len(specs), why='', ref=None, rows=[])
                while len(ANCHORED) > ANCHORED_MAX:
                    ANCHORED.pop(next(iter(ANCHORED)))
                threading.Thread(target=self._lineup_anchor_run, args=(sub, specs, kept), daemon=True).start()
            return dict(sub)

    def _lineup_anchor_run(self, sub, specs, kept):
        """thread body of lineup_anchored: register the burst on the subject and store the rows in sub"""

        def prog(done, total):
            sub['done'], sub['total'] = done, total

        try:
            res = regdetail.register_anchored(STORE._box_pool(), specs, prog)
            if 'error' in res:
                sub.update(state='error', why='subject registration: ' + res['error'])
                return
            rows = []
            for k, (n, e) in enumerate(zip(kept, res['entries'])):
                ok = bool(e.get('ok'))
                rows.append(
                    dict(
                        file=n,
                        state='registered' if ok else 'unregistered',
                        why='' if ok else str(e.get('why') or 'not registered'),
                        ref=k == res['ref'],
                        x0=e.get('x0') if ok else None,
                        y0=e.get('y0') if ok else None,
                        ncc=e.get('ncc') if math.isfinite(e.get('ncc') or math.nan) else None,
                        score=e.get('score') if math.isfinite(e.get('score') or math.nan) else None,
                    )
                )
            sub.update(rows=rows, ref=kept[res['ref']], state='done')
        except Exception as e:  # noqa: BLE001 - the page keeps the AF-box crops and says why
            sub.update(state='error', why=f'subject registration: {type(e).__name__}: {e}')

    @staticmethod
    def motion_seeds(d, fmap, name):
        """the seed boxes (full px, up to motion.MAX_SEEDS) of the Pan Diff target tracks of a window whose first frame
        is `name` in folder d, from what the viewer already has cached, never from a new detection run: the subject
        selected in the frame's burst (T or AutoSubject, tracked.json), else the boxes of the frame's own subject
        column (the subject stage of the AF-box mode; a ';'-joined list when the cache holds several). [] when there
        is none: the library then picks its own seed (motion.track)"""
        sel, _ = selected_frame(os.path.join(d, name), True)
        if sel:
            return [[float(v) for v in (_ent_subj(sel).get('box') or sel[5])]]
        out = []
        for part in str((fmap.get(name) or {}).get('subj_box') or '').split(';'):
            b = parse_box(part)
            if b and b[2] > b[0] and b[3] > b[1]:
                out.append(b)
        return out[:4]

    def get_motion(self, q):
        """GET /api/motion?info=1: whether the Pan Diff tracker can run here (field/motion.py available(): ok and why
        not). GET /api/motion?p=FILE: the Pan Diff result of the burst that holds frame FILE (under a root). A burst of
        up to motion.WHOLE frames is tracked whole, a longer one in aligned blocks with context (motion.window), so a
        walk through a long burst reuses the stored block. The answer is the window result of motion.track (seed
        'subject' | 'auto' | 'none', seeds, steps with the pan, blobs, targets, maps, ms) plus files (the window's file
        names in order), start (index of its first frame in the burst), core (the frames it answers for) and state
        'ready'. The target is seeded from the cached subject of the window's first frame (motion_seeds), else by the
        Motion Seed (motion_seeded; seed 'motion', wbseed {track, frame, ms}), else by the library's automatic seed.
        A window that is not stored is computed by a background thread and the answer is
        state 'run' with done / total frames until it is ready (the page polls and shows the progress in the activity
        area); an error answers state 'error' with the text. Display only: nothing feeds a focus value, a level or the
        burst tracker. Stored under motion/ in the state folder (MOTION_V and the seed boxes in the key)"""
        try:
            from field import motion
        except Exception as e:  # a broken module must not take the viewer down
            return self.json(dict(error=f'motion unavailable ({type(e).__name__}: {e})'), 503)
        if q.get('info'):
            return self.json(dict(motion.available(), v=motion.MOTION_V))
        p = STORE.allowed(q.get('p'))
        if not p:
            return self.json(dict(error='not under a root'), 403)
        av = motion.available()
        if not av['ok']:
            return self.json(dict(state='error', error=av['why']))
        d, name = os.path.dirname(p), os.path.basename(p)
        fmap = STORE.loaded(d).get('fmap') or {}
        me = fmap.get(name)
        if not me or me.get('burst') is None:
            return self.json(dict(state='error', error='the frame is not in a scored burst yet'))
        rows = sorted((f for f in fmap.values() if f.get('burst') == me['burst']), key=lambda f: f.get('i') or 0)
        files = [f['file'] for f in rows]
        if len(files) < 2:
            return self.json(dict(state='error', error='a burst of one frame has no motion'))
        (s0, s1), core = motion.window(files.index(name), len(files))
        paths = [os.path.join(d, f) for f in files[s0:s1]]
        try:
            keys = tuple(motion.file_key(x) for x in paths)
        except OSError as e:
            return self.json(dict(state='error', error=f'cannot read the frames ({e})'))
        seeds = self.motion_seeds(d, fmap, files[s0])
        sk = motion.seeds_key(seeds)
        meta = dict(files=files[s0:s1], start=s0, core=list(core), burst_n=len(files))
        r = MOTIONS.d.get((keys, sk)) or motion.stored(CACHE_DIR, list(keys), sk)
        if r is not None:
            return self.json(
                dict(self.motion_anchored(motion, r, d, fmap, files[s0:s1], keys, sk), **meta, state='ready')
            )
        with MOTION_JOBS_LOCK:
            job = MOTION_JOBS.get((keys, sk))
            if job is not None and job['error'] is not None:  # a failed run is told once, then forgotten
                del MOTION_JOBS[(keys, sk)]
                return self.json(dict(meta, state='error', error=job['error']))
            r = MOTIONS.d.get((keys, sk))
            if r is not None:  # finished between the first look and the lock
                return self.json(
                    dict(self.motion_anchored(motion, r, d, fmap, files[s0:s1], keys, sk), **meta, state='ready')
                )
            if job is None:
                job = MOTION_JOBS[(keys, sk)] = dict(done=0, total=2 * len(paths), error=None)
                threading.Thread(
                    target=self.motion_run, args=(motion, job, keys, paths, seeds), daemon=True, name='motion-pdiff'
                ).start()
        return self.json(dict(meta, state='run', done=job['done'], total=job['total']))

    @staticmethod
    def motion_anchored(motion, r, d, fmap, names, keys, sk):
        """the window result r with its target replaced by the anchored one (motion.anchor): the user's anchors
        (manchors_of, motion_anchors.json) and the Detector Anchor chain from the per-frame subject boxes the viewer
        already has (motion_cands). -> r unchanged when there is no anchor (no user anchor, and the detector anchor
        off or no chain found); else a copy with targets = [the anchored target], seed 'user' | 'detector' and anchor =
        {source 'user' | 'selection' | 'subject', chain, motion, held, lost: frame counts, user: the window frame
        indices of the user's anchors, ms}. Memoised on the window, the seeds, the chain boxes and the user's anchors,
        so a walk through the burst computes it once and a changed anchor recomputes only its window. Without any of
        them the Motion Seed (motion_seeded) applies unless the window was seeded from a selection or subject box"""
        user = manchors_of(d, fmap, names)
        cands, src = H.motion_cands(d, fmap, names) if motion.anchor_on() else ([], '')
        if not user and not any(cands):
            return H.motion_seeded(motion, r, keys, sk)
        key = (keys, sk, hash(repr((cands, user))))
        hit = MOTION_ANCHORED.d.get(key)
        if hit is None:
            t0 = time.perf_counter()
            a = motion.anchor(r, cands, user)
            ms = round(1e3 * (time.perf_counter() - t0), 1)
            hit = (None,) if a is None else (a['targets'], dict(a['anchor'], source='user' if user else src, ms=ms))
            with MOTION_ANCHORED.lock:
                MOTION_ANCHORED.d[key] = hit
                while len(MOTION_ANCHORED.d) > MOTION_ANCHORED.n:
                    MOTION_ANCHORED.d.popitem(last=False)
        if hit[0] is None:
            return H.motion_seeded(motion, r, keys, sk)
        return dict(r, targets=hit[0], seed='user' if user else 'detector', anchor=hit[1])

    @staticmethod
    def motion_seeded(motion, r, keys, sk):
        """the window result r with its target replaced by the Motion Seed (motion.motion_seed) -> r unchanged when the
        switch MAGPIE_MOTION_WBSEED is 0, when the window was seeded from a selection or subject box (seed 'subject') or
        when it has no blob track; else a copy with targets = [the Motion Seed target], seed 'motion' and wbseed =
        {track, frame, ms}. Memoised on the window and the seeds"""
        if not MOTION_WBSEED or r.get('seed') == 'subject':
            return r
        key = (keys, sk)
        hit = MOTION_SEEDED.d.get(key)
        if hit is None:
            a = motion.motion_seed(r)
            hit = (None,) if a is None else (a['targets'], a['info'])
            with MOTION_SEEDED.lock:
                MOTION_SEEDED.d[key] = hit
                while len(MOTION_SEEDED.d) > MOTION_SEEDED.n:
                    MOTION_SEEDED.d.popitem(last=False)
        if hit[0] is None:
            return r
        return dict(r, targets=hit[0], seed='motion', wbseed=hit[1])

    @staticmethod
    def motion_cands(d, fmap, names):
        """-> (cands, source): per frame of names [] or [[x0, y0, x1, y1]] in full px, the viewer's own subject box:
        the selection of the frame's burst (T or AutoSubject, tracked.json), else the first valid box of the frame's
        subj_box column; never a new detection run. source: 'selection' | 'subject' | ''"""
        cands, src = [], ''
        with TRACKED_LOCK:
            tracked = tracked_load()  # once for all frames of the window
        for nm in names:
            sel, _ = selected_frame(os.path.join(d, nm), True, tracked)
            b = [float(v) for v in (_ent_subj(sel).get('box') or sel[5])] if sel else None
            if b is not None:
                src = 'selection'
            else:
                for part in str((fmap.get(nm) or {}).get('subj_box') or '').split(';'):
                    c = parse_box(part)
                    if c and c[2] > c[0] and c[3] > c[1]:
                        b = [float(v) for v in c]
                        src = src or 'subject'
                        break
            cands.append([b] if b else [])
        return cands, src

    @staticmethod
    def motion_run(motion, job, keys, paths, seeds):
        """thread of get_motion: decode the window's frames (the grey cache), track them from the seed boxes, store and
        keep the result"""
        sk = motion.seeds_key(seeds)
        key = (keys, sk)
        # the JPEG decodes (turbojpeg through ctypes, which lets go of the GIL) run on a few threads: about 60 ms a
        # frame, most of a cold window's time; the greys come back in frame order, so the track is the same
        ex = ThreadPoolExecutor(min(MOTION_DECODE_JOBS, len(paths)), thread_name_prefix='motion-grey')
        try:
            greys = []
            w = h = 0
            decoded = ex.map(lambda k: motion.grey_of(keys[k], lambda: full_bytes(paths[k])), range(len(paths)))
            for k, (g, w, h) in enumerate(decoded):
                greys.append(g)
                job['done'] = k + 1
            ex.shutdown()
            r = motion.track(greys, w, h, seeds, progress=lambda k: job.update(done=len(paths) + k))
            motion.store(CACHE_DIR, list(keys), r, sk)
            with MOTIONS.lock:
                MOTIONS.d[key] = r
                while len(MOTIONS.d) > MOTIONS.n:
                    MOTIONS.d.popitem(last=False)
            with MOTION_JOBS_LOCK:
                MOTION_JOBS.pop(key, None)
        except Exception as e:
            job['error'] = f'{type(e).__name__}: {e}'
        finally:
            ex.shutdown(wait=False, cancel_futures=True)  # after an error: drop the decodes not started

    def stack_of(self, p, chunk):
        """the Stack Map (field/stackmap.py) of the burst that holds frame p, reduced to what the page draws for that
        frame: its shot and depth index, the shift to the neighbouring shots against the depth of field, the chunks
        where this shot is the sharpest of the stack, and the stack totals. None when the burst has one shot"""
        from field import focusmap

        d, name = os.path.dirname(p), os.path.basename(p)
        fmap = STORE.loaded(d).get('fmap') or {}
        me = fmap.get(name)
        if not me:
            return None
        rows = sorted((f for f in fmap.values() if f.get('burst') == me.get('burst')), key=lambda f: f.get('i') or 0)
        maps = []
        for f in rows:
            fp = os.path.join(d, f['file'])
            iso = fnum(f.get('iso'))
            iso = iso if math.isfinite(iso) else None
            try:
                maps.append(STACKMAPS.get((sig(fp), chunk, iso), lambda: focusmap.compute(full_bytes(fp), iso, chunk)))
            except Exception:
                maps.append(None)
        key = tuple(sig(os.path.join(d, f['file'])) for f in rows) + (chunk,)
        sm = STACKS.get(key, lambda: stackmap.summary(rows, maps))
        if not sm or len(sm['shots']) < 2:
            return None
        idx = rows.index(me)
        k = next((s['k'] for s in sm['shots'] if idx in s['frames']), None)
        if k is None:
            return None
        num = lambda v: None if v is None or not math.isfinite(v) else round(float(v), 4)
        cnum = lambda v: 'inf' if v == math.inf else num(v)  # coverage inf (zero step) is not unknown (null)
        sh = sm['shots']
        st = sm['steps']
        ev = sm['evidence']
        return dict(
            k=k,
            n=len(sh),
            fd=num(sh[k]['fd']),
            s_obj=num(sh[k]['s_obj']),
            m=num(sh[k]['m']),
            dof=num(sh[k]['dof']),
            prev=None if k == 0 else {x: cnum(st[k - 1][x]) for x in ('step', 'coverage', 'gap')},
            next=None if k == len(st) else {x: cnum(st[k][x]) for x in ('step', 'coverage', 'gap')},
            here=[int(b == k) for b in ev['best']],
            sharp_shot=ev['sharp'][k],
            chunks=len(ev['best']),
            covered=num(ev['covered']),
            depth=ev['best'],
            fit={x: num(v) for x, v in sm['fit'].items()},
            agree={x: num(v) if isinstance(v, float) else v for x, v in sm['agree'].items()},
        )

    def get_trackcands(self, q):
        """GET /api/trackcands?p=FILE: numbered subject candidates on one frame, for seeding the burst tracker
        (the page draws them; a click on one starts POST /api/track with its box). Candidates: with the
        neural networks on and a model installed, the detector's whole-frame detections of a 1/4-scale decode, run
        here at the T press and nowhere else; otherwise none (the user drags a box). With motion=1 (the page sends it
        while the experimental Motion overlay is on) the burst's Pan Diff blobs are candidates too. Boxes in image
        pixels. Display only: nothing is stored"""
        p = STORE.allowed(q.get('p'))
        if not p:
            return self.json(dict(error='not under a root'), 403)
        nn = track_nn()
        cands, err = track_candidates(p, nn, motion_blobs=q.get('motion') == '1')
        return self.json(
            dict(file=os.path.basename(p), nn=nn, mask=bool(nn and subject.available()), candidates=cands, error=err)
        )

    def post_autoseed(self):
        """POST /api/autoseed {p}: seed a subject selection for the burst of frame p without a click (the page's
        Subject mode; AutoSubject in docs/viewer/ALGORITHMS.md). Seed frame: p when it has a single AF box, else the
        burst's first frame with one, else the burst's first frame; when that frame has no candidates, further
        frames spread evenly through the burst are tried (autoseed_order), at most ceil(30%) of the burst, and the
        first frame with candidates is the seed (file). Candidates: the detector's whole-frame
        detections (as GET /api/trackcands); the pick is the most confident one (autoseed_pick; the AF box is not an input).
        The picked box is detected and measured on the seed frame alone (track_burst on one frame,
        the same measurement the burst track gives that frame) so the page can show it at once; the page then
        POSTs /api/track with the box and auto=true for the burst. No candidates (neural networks off, no
        detection): pick is null and nothing is stored. With box [x0, y0, x1, y1] (the user's own selection, T)
        there is no detection: frame p is the seed and the pick is that box, measured the same way, so the page
        shows the seed frame's measurement before the burst track (POST /api/track) replaces it
        -> {file, burst, af_box, candidates, tried, budget, pick: {id, box, how} | null, seed: the frame's row of track_burst | null,
        nn, error}"""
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
        d, name = os.path.dirname(p), os.path.basename(p)
        st = STORE.loaded(d) or {}
        fmap = st.get('fmap') or {}
        fr = fmap.get(name) or {}
        b = fr.get('burst')
        if b is None:
            return self.json(dict(error='the frame has no burst yet'), 409)
        burst = [f for f in (st.get('frames') or []) if f.get('burst') == b]
        single = lambda f: f.get('af_mode') == 'single' and parse_box(f.get('af_boxes')) is not None
        first = fr if single(fr) else next((f for f in burst if single(f)), burst[0] if burst else fr)
        mine = q.get('box') is not None
        if mine:  # the user's own box (T): measured on frame p, no detection
            try:
                ubox = [float(v) for v in q['box']]
                if len(ubox) != 4 or not all(math.isfinite(v) for v in ubox):
                    raise ValueError
            except (TypeError, ValueError):
                return self.json(dict(error='box must be [x0, y0, x1, y1]'), 400)
            ubox = [min(ubox[0], ubox[2]), min(ubox[1], ubox[3]), max(ubox[0], ubox[2]), max(ubox[1], ubox[3])]
            seeds = [fr]
        else:  # the AF-box frame first, then frames spread through the burst
            names = [f.get('file') for f in burst] or [name]
            at = names.index(first.get('file')) if first.get('file') in names else 0
            seeds = [(burst or [fr])[i] for i in autoseed_order(len(names), at)]
        nn = track_nn()
        out = dict(
            file=seeds[0].get('file') or name,
            burst=b,
            af_box=None,
            nn=nn,
            candidates=[],
            pick=None,
            seed=None,
            error='',
            tried=0,
            budget=len(seeds),
        )
        pick, sp, sname, seed = None, None, None, seeds[0]
        for seed in seeds:
            sname = seed.get('file') or name
            sp = os.path.join(d, sname)
            af = parse_box(seed.get('mbox') or '') or parse_box(seed.get('af_boxes') or '')
            out.update(file=sname, af_box=af, tried=out['tried'] + 1)
            if mine:
                pick = dict(id=None, box=ubox, how='selected by hand')
                break
            cands, err = track_candidates(sp, nn)
            out.update(candidates=cands, error=err)
            pick = autoseed_pick(cands, None)
            if pick is not None or err or not nn:  # found, or the detector cannot run: more frames would fail alike
                break
        if pick is None:
            return self.json(out)
        out['pick'] = pick
        try:
            from field import track

            if not track.available():
                raise RuntimeError(f'tracker unavailable ({track.status()})')
            box = pick['box']
            key = ('autoseed', sig(sp), tuple(box), nn, track.version(), subject.version(), cppmodel.MODEL_V)
            with TRACK_LOCK:
                r = track_burst(
                    track,
                    key,
                    [sp],
                    [sname],
                    0,
                    box,
                    nn,
                    fmap,
                    'classic',
                    res=[
                        dict(
                            box=[float(v) for v in box],
                            how='seed',
                            cls=subject.COCO.index(pick['cls']) if pick.get('cls') in subject.COCO else None,
                        )
                    ],
                    user=mine,
                )
            out['seed'] = r['frames'][0]  # keeps subj_mask: the page draws the mask at once
        except Exception as e:  # the burst track still runs from the pick
            traceback.print_exc()
            out['error'] = (out['error'] + '; ' if out['error'] else '') + f'seed measure: {type(e).__name__}: {e}'
        return self.json(out)

    def post_track(self):
        """POST /api/track {p, box: [x0, y0, x1, y1] image px, tracker, auto}: follow the subject in box on frame p
        through the frame's burst, forward and backward (field/track.py; tracker 'combined': YOLO association
        with the classic NCC fallback, 'classic': NCC alone, 'crawl': the Crawl Tracker; default combined with
        neural networks on, classic with them off), and measure the sharpness of the tracked box on every frame
        (track.measure: the library's box p and the merged P(sharp) with its level), next to the stored AF-box
        result. auto (true from AutoSubject) marks the stored selection as picked automatically and, for the combined
        tracker, turns on Seed Merge (a second track from the burst's far end, merged per frame; track._merge_ends). Display only: kept in a small in-memory LRU, never written to a row, a level or a cache.
        With the neural networks on, every tracked box also gets the subject network's mask on a tight crop and the
        Subject-mode measurement (track_subject): the zone of Subject Tiles is scored with the Fusion Score (Subject
        Fusion, track.measure_zone) and the frame's p, level and rank are then the zone's, the Subject Score staying
        beside them; where the zone has no Fusion inputs the Subject Score's p and level stand, and without a mask
        they stay the tracked box's. The track's level overlay (tracked_overlay) is then kept for the burst
        in tracked.json, replacing any earlier one, and the reply adds applied. The page shows the burst's levels,
        P(sharp), Burst Ranking and library view from the tracked subject, marked as tracked, until POST
        /api/track/undo. The measurement is not stored in any row or cache"""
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
        except Exception as e:  # a broken module must not take the viewer down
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
        merge = bool(q.get('auto')) and tracker == 'combined'  # Seed Merge: AutoSubject's picks only
        key = (
            tuple(sig(x) for x in paths),
            tuple(int(round(v)) for v in box),
            nn,
            tracker,
            track.version(),
            subject.version(),
            cppmodel.MODEL_V,
            merge,
        )
        try:
            with TRACK_LOCK:
                out = track_burst(
                    track,
                    key,
                    paths,
                    names,
                    names.index(name),
                    box,
                    nn,
                    fmap,
                    tracker,
                    merge=merge,
                    user=not q.get('auto'),
                )
        except track.TrackError as e:
            return self.json(dict(error=str(e)), 422)
        except track.Unavailable as e:
            return self.json(dict(error=f'tracker unavailable ({e})'), 503)
        except Exception as e:
            traceback.print_exc()
            return self.json(dict(error=f'tracking failed ({type(e).__name__}: {e})'), 500)
        out['burst'] = b
        out['trackers'] = track.trackers(nn)
        if note:
            out['note'] = note
        if b is None:
            return self.json(dict(error='the frame has no burst yet'), 409)
        ov = tracked_overlay(out, b, fmap)
        if q.get('auto'):
            ov['auto'] = True  # picked by AutoSubject, not by the user
        with TRACKED_LOCK:
            t = tracked_load()
            cur = tracked_folder(t, d)
            cur[str(b)] = ov
            tracked_put(t, d, cur)
            tracked_save(t)
        out['applied'] = ov
        for f in out['frames']:  # the reply's frames keep their masks in the overlay only
            f.pop('subj_mask', None)
            f.pop('crawl_mask', None)
        return self.json(out)

    def post_caches_reset(self):
        """POST /api/caches/reset {id, d}: reset one section of GET /api/caches (focus, previews, views, tracks_auto,
        tracks_all) or all of them; d is the folder the page shows (analysed again by the focus reset)
        -> {ok, msg, sections}. 409 when another reset runs"""
        n = self.clen(4096)
        if n is None:
            return
        try:
            q = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self.json(dict(error='bad JSON'), 400)
        if not isinstance(q, dict):
            return self.json(dict(error='bad JSON'), 400)
        d = STORE.allowed(q.get('d'), want_dir=True) if q.get('d') else None
        if not CACHES_LOCK.acquire(blocking=False):
            return self.json(dict(error='another cache reset is running'), 409)
        try:
            try:
                msg = caches_reset(str(q.get('id')), d)
            except KeyError:
                return self.json(dict(error='unknown cache section'), 400)
            print(f'caches reset {q.get("id")}: {msg}', file=sys.stderr)
            return self.json(dict(ok=True, msg=msg, sections=caches_info()))
        finally:
            CACHES_LOCK.release()

    def get_marks(self, q):
        """GET /api/marks?d=FOLDER: the user's marks of the folder -> {marks: {file name: {pick, reject, hero}}}"""
        d = STORE.allowed(q.get('d'), want_dir=True)
        if not d:
            return self.json(dict(error='not under a root'), 403)
        return self.json(dict(marks=marks_of(d)))

    def post_marks(self):
        """POST /api/marks {d, name, pick?, reject?, hero?}: merge the given flags (0 or 1) into the file's mark in
        marks.json (the state folder) -> {ok, name, mark}. Pick and reject are exclusive: setting one to 1 clears the
        other; a mark with all three at 0 is dropped. The mark stores the frame's capture id (frame_id) next to its
        flags; a stored mark of that name with another id is another image and is replaced. One hero per burst is the
        page's rule"""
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
        name = q.get('name')
        if (
            not isinstance(name, str)
            or not name
            or '\0' in name
            or os.path.basename(name) != name
            or name in ('.', '..')
        ):
            return self.json(dict(error='name must be a file name'), 400)
        new = {}
        for k in MARK_KEYS:
            if k in q:
                if q[k] not in (0, 1, True, False):
                    return self.json(dict(error=f'{k} must be 0 or 1'), 400)
                new[k] = int(q[k])
        if not new:
            return self.json(dict(error='nothing to do'), 400)
        with MARKS_LOCK:
            t = marks_load()
            ents = t.get(d) if isinstance(t.get(d), dict) else {}
            cur = ents.get(name) if isinstance(ents.get(name), dict) else {}
            fid = file_id(d, name)
            if cur.get('id') and fid and cur['id'] != fid:
                cur = {}  # the file name now holds another image
            mark = {k: int(bool(cur.get(k))) for k in MARK_KEYS}
            mark.update(new)
            if new.get('pick') and 'reject' not in new:
                mark['reject'] = 0
            if new.get('reject') and 'pick' not in new:
                mark['pick'] = 0
            if mark['pick'] and mark['reject']:
                return self.json(dict(error='pick and reject are exclusive'), 400)
            if any(mark.values()):
                ents[name] = dict(mark, id=fid or cur['id']) if (fid or cur.get('id')) else mark
            else:
                ents.pop(name, None)
            if ents:
                t[d] = ents
            else:
                t.pop(d, None)
            marks_save(t)
        return self.json(dict(ok=True, name=name, mark=mark))

    def post_motion_anchor(self):
        """POST /api/motion/anchor {p, box | point | clear | clear_all}: the User Anchor of the Pan Diff target track
        (motion_anchors.json in the state folder, one per frame). box: [x0, y0, x1, y1] in full px, stored as given.
        point: [x, y] in full px, snapped to the Pan Diff blob of frame p that contains it (the smallest), else to the
        frame's subj_box under it, else a box of 1/12 of the frame width centred on it; the window result of frame p
        must be ready (the overlay open) for a point. clear: drop the anchor of frame p; clear_all: drop all anchors of
        p's burst. -> {ok, box, kind, snap 'blob' | 'subject' | 'default' | 'box', n (anchors left in the burst)}"""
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
        d, name = os.path.dirname(p), os.path.basename(p)
        fmap = STORE.loaded(d).get('fmap') or {}
        me = fmap.get(name)
        if not me or me.get('burst') is None:
            return self.json(dict(error='the frame is not in a scored burst yet'), 400)
        rows = sorted((f for f in fmap.values() if f.get('burst') == me['burst']), key=lambda f: f.get('i') or 0)
        files = [f['file'] for f in rows]
        box, snap = None, 'box'
        if q.get('box') is not None:
            try:
                box = [float(v) for v in q['box']]
            except (TypeError, ValueError):
                box = None
            if box is None or len(box) != 4 or not all(np.isfinite(box)) or box[2] - box[0] < 4 or box[3] - box[1] < 4:
                return self.json(dict(error='bad box'), 400)
        elif q.get('point') is not None:
            try:
                x, y = (float(v) for v in q['point'])
            except (TypeError, ValueError):
                return self.json(dict(error='bad point'), 400)
            try:
                from field import motion
            except Exception as e:
                return self.json(dict(error=f'motion unavailable ({type(e).__name__}: {e})'), 503)
            (s0, s1), _ = motion.window(files.index(name), len(files))
            try:
                keys = tuple(motion.file_key(os.path.join(d, f)) for f in files[s0:s1])
            except OSError as e:
                return self.json(dict(error=f'cannot read the frames ({e})'), 400)
            sk = motion.seeds_key(self.motion_seeds(d, fmap, files[s0]))
            r = MOTIONS.d.get((keys, sk)) or motion.stored(CACHE_DIR, list(keys), sk)
            if r is None:
                return self.json(dict(error='open the Pan Diff overlay first (n), then place the anchor'), 409)
            k = files.index(name) - s0
            snap, hit = 'default', None
            for b in r['blobs']:  # the smallest blob of this frame that holds the point
                if b[0] == k and b[2] <= x <= b[4] and b[3] <= y <= b[5]:
                    if hit is None or b[6] < hit[6]:
                        hit = b
            if hit is not None:
                box, snap = [float(hit[2]), float(hit[3]), float(hit[4]), float(hit[5])], 'blob'
            else:
                for part in str(me.get('subj_box') or '').split(';'):
                    c = parse_box(part)
                    if c and c[0] <= x <= c[2] and c[1] <= y <= c[3]:
                        box, snap = [float(v) for v in c], 'subject'
                        break
            if box is None:
                s = r['w'] / 12.0
                box = [x - s / 2, y - s / 2, x + s / 2, y + s / 2]
        elif not (q.get('clear') or q.get('clear_all')):
            return self.json(dict(error='nothing to do'), 400)
        with MANCHORS_LOCK:
            t = manchors_load()
            cur = [e for e in (t.get(d) or []) if isinstance(e, dict)]
            gone = set(files) if q.get('clear_all') else {name}
            cur = [e for e in cur if e.get('file') not in gone]
            if box is not None:
                cur.append(
                    dict(
                        file=name,
                        id=frame_id(me),
                        box=[round(v, 1) for v in box],
                        kind='point' if q.get('point') is not None else 'box',
                    )
                )
            if cur:
                t[d] = cur
            else:
                t.pop(d, None)
            manchors_save(t)
        left = sum(1 for e in cur if e.get('file') in set(files))
        return self.json(
            dict(ok=True, box=box, kind='point' if q.get('point') is not None else 'box', snap=snap, n=left)
        )

    def post_track_undo(self):
        """POST /api/track/undo {d, burst}: drop the track applied to burst of folder d (tracked.json); the page
        shows the burst's own levels again -> {ok, dir, burst, undone}"""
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
            cur = tracked_folder(t, d)
            got = cur.pop(b, None) is not None
            if got:
                tracked_put(t, d, cur)
                tracked_save(t)
        return self.json(dict(ok=True, dir=d, burst=b, undone=got))

    def send_atlas(self, ck, make, p, raw, dn):
        """answer GET /api/libview/atlas: the atlas PNG of the frame's result under key ck (built by make) from the ATLAS
        cache, rendered in one pass on a miss (the analysis of the frame is not touched on a hit); raw, dn: the RAW
        decode asked and the denoised panel asked for its cell"""

        def render():
            res, _ = LIBVIEW.get(ck, make)
            lay = libview.atlas_layout(res)
            if lay is None:
                raise libview.Unavailable('the crop is too large for one atlas')
            g = why = None
            if dn and raw:
                try:
                    g = denoise.render_grey(res, p)
                except denoise.Unavailable as e:
                    why = f'denoised panel: {e}'
            return libview.render_atlas(res, lay, g), why

        try:
            (png, why), _ = ATLAS.get(ck + ('|dn' if dn else ''), render)
        except libview.Unavailable as e:
            return self.send(404, str(e), 'text/plain')
        return self.send(
            200, png, 'image/png', 'private, max-age=3600', headers={'X-Denoise-Why': why} if why else None
        )

    def get_libview(self, path, q):
        """GET /api/libview?p=FILE&blind=0|1[&mode=subject|afsub&src=SOURCE]: what the C++ sharpness library
        sees in the frame's AF box (a multi-point frame: its in-focus points' bounding box), in Subject mode on
        source SOURCE's subject mask, or in AF+Subject mode on the part of that mask near the AF box (JSON; the
        layers by URL). When the asked mode has nothing to show, the next one that has is used, and the reply
        says so: mode (the one shown), asked, fallback {to, why}. Subject (mode=subject|afsub, a frame on the subject): no
        fallback, the reply is empty with a reason when there is no subject reading. AF box: then the subject; last, the
        square at the image centre (mode centre), so the AF box view is never empty while the library can run.
        The RAW is measured by default (the Scoring Tone grey of the RAW Box, rawcrop.box_grey, no JPEG pixel); dec=jpeg
        asks for the embedded JPEG's crop instead (no page button does). A file that is not a CR3 is always read as its
        JPEG (the reply's dec is then jpeg); when a CR3's RAW cannot be decoded (no rawpy) the reply says so instead of
        falling back.
        Every reply with a view (scores shown) carries merged: the headline score, the merged model's P(sharp) of
        the frame's AF box (the RAW Box features, field/merged.py; the JPEG-only J5 without a RAW
        reading, with merged.why), the same in both decodes; merged_why says why it is None. score stays the
        library's own p on the decode shown.
        GET /api/libview/img?p=FILE&l=LAYER&k=KEY[&mode=subject|afsub&src=SOURCE][&sel=1][&dec=raw]: one layer as PNG of
        exactly that mode (the reply's URLs name the mode shown) (field/libview.py). With dec=raw, l=denoise is the
        display-only denoised RAW panel of the same region (field/denoise.py); the JSON reply then carries
        denoise: {label} with its URL in urls, or {why} when the library has no denoiser.
        GET /api/libview/atlas?p=FILE&k=KEY[&mode=subject|afsub&src=SOURCE][&sel=1][&dec=raw][&dn=1]: every layer of the frame
        in one PNG (RGBA, lossless: the crop opaque, the overlays with their alpha), rendered in one pass and kept in
        the ATLAS cache; the JSON reply's atlas {url, w, h, rects} gives each layer's cell [x, y, w, h] (no atlas key
        when the crop is too large for one image: the page then fetches urls). dn=1 fills the denoised panel's cell
        (dec=raw); X-Denoise-Why then names why it stays clear."""
        t0 = time.perf_counter()
        p = STORE.allowed(q.get('p'))
        if not p:
            return self.json(dict(error='not under a root'), 403)
        if q.get('dec') != 'jpeg' and p.lower().endswith('.cr3'):
            q = dict(q, dec='raw')  # the RAW is the default decode (the scoring decode)
        else:
            q = dict(q, dec='jpeg')  # a file without a CR3 RAW is read as its JPEG
        asked = q.get('mode') if q.get('mode') in ('subject', 'afsub', 'centre') else 'box'
        src = 'yolo' if asked in ('subject', 'afsub') else None
        s = sig(p)
        # AF box and centre: no selection counts, except on the layer and atlas URLs of a reply that used the selection
        # (sel=1): a box-only selection (no mask) is shown in mode box, and its URLs must resolve the same selection
        sel, sov = selected_frame(p) if asked not in ('box', 'centre') or q.get('sel') == '1' else (None, None)
        # the layer URLs name the selected subject's box too: a box-only selection (no mask) is drawn in mode box,
        # and the browser would otherwise keep showing the AF box's cached layers under the same URL
        key = libview.key_of(s + ('|sel|%s' % (sel[5],) if sel else ''))
        if path == '/api/libview/atlas' and q.get('k') != key:
            return self.send(404, 'the file or the selected subject changed; reload the view', 'text/plain')
        if path == '/api/libview/img':
            if q.get('l') not in libview.LAYERS + (('denoise',) if q.get('dec') == 'raw' else ()):
                return self.send(400, 'unknown layer', 'text/plain')
            if q.get('k') != key:
                return self.send(404, 'the file or the selected subject changed; reload the view', 'text/plain')
        row = STORE.cache.get(s)
        backend = (row or {}).get('box_backend') or ('numpy' if row else STORE.box['name'])
        if path == '/api/libview' and q.get('blind') == '1':
            # the layers and features hint at the level, so the view stays closed while scores are hidden
            return self.json(
                dict(unavailable='hidden while scores are hidden (blind rating)', blind=True, backend=backend)
            )
        if row is None or 'error' in row:
            msg = 'not analysed yet' if row is None else 'the analysis could not read this frame'
            return self.json(dict(unavailable=msg, backend=backend, retry=row is None))
        raw = p if q.get('dec') == 'raw' else None
        sj = _ent_subj(sel) if sel else {}
        if sel:
            # a selected subject: the view shows its measurement (the mask, or the tracked box when the network
            # gave none) in place of the AF box's; the merged AF-box headline gives way to the Subject Score
            tb = tuple(int(round(v)) for v in sel[5])
            row = dict(
                row, af_mode='single', af_boxes='%d,%d,%d,%d' % tb, masks={'yolo': sj['mask']} if sj.get('mask') else {}
            )
            if path == '/api/libview':
                asked = 'subject' if sj.get('mask') else 'box'
            src = 'yolo' if asked in ('subject', 'afsub') else None
        if raw:
            ok, why = rawcrop.available()
            why = (
                'RAW decode: this file is not a CR3'
                if not p.lower().endswith('.cr3')
                else None
                if ok
                else 'RAW decode: ' + why
            )
            if why:
                if path != '/api/libview':
                    return self.send(404, why, 'text/plain')
                mg, mg_why = self.merged_of(p, s, row)  # the headline does not need the RAW view
                return self.json(dict(unavailable=why, backend=backend, dec='raw', merged=mg, merged_why=mg_why))
        mk = libview.key_of((row.get('masks') or {}).get(src, '')) if src else ''
        make = {
            'box': lambda: libview.analyse(row, full_bytes(p), raw=raw, path=p),  # one cache entry per frame, mode,
            'subject': lambda: libview.analyse_subject(row, full_bytes(p), src, raw=raw, path=p),  # mask and decode
            'afsub': lambda: libview.analyse_subject(row, full_bytes(p), src, afsub=True, raw=raw, path=p),
            'centre': lambda: libview.analyse(row, full_bytes(p), centre=True, raw=raw, path=p),
        }
        # a Subject frame never falls back to the AF box or the frame centre
        on_subject = target_of(q) == subject_target.KIND
        if path != '/api/libview' or asked == 'centre':
            chain = [asked]  # the layers of the mode the JSON reply named, never a fallback
        elif asked == 'box':
            chain = ['box', 'subject'] if src else ['box']
        elif asked == 'subject':
            # the Subject reading stops at the subject: no AF box, no image centre (empty with a reason)
            chain = ['subject']
        else:
            chain = ['afsub']
        if path == '/api/libview' and asked != 'centre' and not on_subject:
            chain.append('centre')  # last: the image centre, so the AF box view is never empty

        def lk(m):
            """the LIBVIEW / ATLAS key of mode m's result for this frame, mask and decode"""
            ck = (
                (s + ('|sel|' + row['af_boxes'] if sel else ''))
                if m == 'box'
                else f'{s}|centre'
                if m == 'centre'
                else f'{s}|{m}|{src}|{mk}'
            )
            return ck + ('|raw' if raw else '') + ('' if subject_cpu.REJECT else '|norej')

        if path == '/api/libview/atlas':
            return self.send_atlas(lk(asked), make[asked], p, raw, q.get('dn') == '1')
        res = first = None
        for m in chain:
            try:
                res, cached = LIBVIEW.get(lk(m), make[m])
                break
            except libview.Unavailable as e:
                first = first or e
        if res is None:
            if path == '/api/libview/img':
                return self.send(404, str(first), 'text/plain')
            return self.json(
                dict(
                    unavailable=('no subject reading: ' if on_subject else '') + str(first),
                    backend=backend,
                    asked=asked,
                    library=libview.library_status()[0],
                )
            )
        if path == '/api/libview/img':
            if q['l'] == 'denoise':
                try:
                    return self.send(200, denoise.render(res, p), 'image/png', 'private, max-age=3600')
                except denoise.Unavailable as e:
                    return self.send(404, f'denoised panel: {e}', 'text/plain')
            return self.send(200, libview.render_layer(res, q['l']), 'image/png', 'private, max-age=3600')
        out = libview.info(res, q.get('blind') == '1')
        if sel:
            out['merged'], out['merged_why'] = (
                None,
                (
                    'the selected subject has its own Fusion Score on its subject mask (Subject Fusion)'
                    if sj.get('how_p') == 'fusion'
                    else 'the selected subject has its own Subject Score'
                ),
            )
            out['selected'] = dict(
                p=sel[0],
                level=sel[1],
                rank=sel[2],
                n=sel[3],
                src=sj.get('src'),
                tracker=sov.get('tracker'),
                seed_file=sov.get('seed_file'),
                box=sel[5],
                how_p=sj.get('how_p'),
                sp=sj.get('sp'),
                slevel=sj.get('slevel'),
                fusion=sj.get('fusion'),
                parts=sj.get('parts'),
                part=sj.get('part'),
            )
        elif not out.get('blind'):
            out['merged'], out['merged_why'] = self.merged_of(p, s, row)
        atlas = libview.atlas_layout(res)
        ms = '' if m == 'box' else '&mode=centre' if m == 'centre' else f'&mode={m}&src={src}'
        ms += '&sel=1' if sel else ''  # the layer and atlas URLs resolve the same selection (also in mode box)
        ms += '&dec=raw' if raw else ''
        out.update(
            file=os.path.basename(p),
            key=key,
            backend=backend,
            cached=cached,
            asked=asked,
            urls={n: f'/api/libview/img?p={quote(p)}&l={n}&k={key}{ms}' for n in out['layers']},
            atlas=atlas,
            mode=m,
            src=src if m in ('subject', 'afsub') else None,
        )
        if raw and not out.get('blind'):
            if denoise.available():
                out['urls']['denoise'] = f'/api/libview/img?p={quote(p)}&l=denoise&k={key}{ms}'
                out['denoise'] = dict(label=denoise.LABEL, ms=res.get('denoise_ms'))
            else:
                out['denoise'] = dict(label=denoise.LABEL, why=denoise.reason)
        if atlas:
            atlas['url'] = f'/api/libview/atlas?p={quote(p)}&k={key}{ms}'
        else:
            out.pop('atlas')
        if m != asked:
            out['fallback'] = dict(to=m, why=str(first))
        out['ms'] = dict(out['ms'], server=round(1e3 * (time.perf_counter() - t0), 1))
        return self.json(out)

    def debug_capture(self, fn, q):
        """the object a libview reader (get_libview_rows, get_libview_heat) would send as JSON, taken from the same function
        with the same query q, without sending it: fn is run with a stand-in for self that keeps json() instead of writing"""

        class Cap:
            def __init__(cap, h):
                cap.h, cap.out = h, None

            def json(cap, obj, code=200):
                cap.out = jsonable_tree(obj)

            def __getattr__(cap, k):
                return getattr(cap.h, k)

        c = Cap(self)
        fn(c, q)
        return c.out

    def debug_gather(self, p, q):
        """everything the debug package of frame p holds that only the viewer knows (field/debugpack.py builds the zip from it) ->
        dict of the arguments of debugpack.build: fr, row, subject, geom, tags, mode, src, readings, burst, settings, jpg,
        orientation, gaps0. The readings are taken from the Store caches and from the same functions the page's endpoints
        call (get_libview_rows, get_libview_heat, merged_of, regdetail.describe), with the page's own query; None for a
        frame that is not analysed yet"""
        s = sig(p)
        row = STORE.cache.get(s)
        d, name = os.path.dirname(p), os.path.basename(p)
        st = STORE.folders.get(d) or {}
        fr = (st.get('fmap') or {}).get(name)
        if row is None or 'error' in row or not fr:
            return None
        gaps = []
        mode = q.get('mode')
        qq = {k: v for k, v in q.items() if k in ('mode', 'src')}
        qq['p'] = p
        geom = dict(img=None, crop=None, sensor=None)
        if p.lower().endswith('.cr3'):
            try:
                inf = rawcrop.info(p, measure=False)
                c = inf['crop']
                geom = dict(img=(int(c[2]), int(c[3])), crop=tuple(int(v) for v in c[:4]), sensor=tuple(inf['sensor']))
            except Exception as e:  # noqa: BLE001
                gaps.append(f'target.crop: RAW geometry unreadable ({type(e).__name__}: {e})')
        tags = {}
        try:
            if p.lower().endswith('.cr3'):
                tags, _ = fastmeta.get(None, name, cr3.read_head(p), extra=True, path=p)
            else:
                gaps.append('readings.af_meta: not a CR3, no maker-note tags')
        except Exception as e:  # noqa: BLE001
            gaps.append(f'readings.af_meta: maker notes unreadable ({type(e).__name__}: {e})')
        lb = libview_basis(p, target_of(q))
        subject = None
        if lb['sel']:
            sel = lb['sel']
            sj = _ent_subj(sel)
            subject = dict(
                box=list(sel[5]),
                mask=sj.get('mask') or None,
                conf=sj.get('conf'),
                cls=sj.get('cls'),
                how=sel[4],
                basis=lb['basis'],
                zone_box=list(lb['box']) if lb['basis'] == 'fusion' and lb['box'] else None,
                why=lb['why'],
                tracker=None,
            )
            _, ov = selected_frame(p)
            if ov:
                subject['tracker'] = ov.get('tracker')
        readings = dict(
            query=qq,
            frame_row=fr,
            frame_row_sj=((st.get('sj') or {}).get('fmap') or {}).get(
                name
            ),  # the Subject target's row of the frame (None: no selection)
            cache_row={k: v for k, v in row.items() if not (isinstance(v, (str, list, dict)) and len(str(v)) > 4000)},
        )
        try:
            readings['rows'] = self.debug_capture(type(self).get_libview_rows, qq)
            if lb['sel']:  # the AF box's rows too: the subject rows replace them in the page
                readings['rows_af_box'] = self.debug_capture(type(self).get_libview_rows, dict(qq, mode='af'))
            elif (
                target_of(q) == af_target.KIND and selected_frame(p)[0]
            ):  # and the Subject's when the page shows the AF box
                readings['rows_subject'] = self.debug_capture(
                    type(self).get_libview_rows, dict(qq, mode='subject', target=subject_target.KIND)
                )
        except Exception as e:  # noqa: BLE001
            gaps.append(f'readings.rows: {type(e).__name__}: {e}')
        heat = {}
        for rid in ('afbox', 'edgewidth', 'rawnoise', 'greendetail', 'bandladder'):
            try:
                heat[rid] = self.debug_capture(type(self).get_libview_heat, dict(qq, path=p, row=rid))
            except Exception as e:  # noqa: BLE001
                heat[rid] = dict(ok=False, why=f'{type(e).__name__}: {e}')
        readings['heat'] = heat
        try:
            m, why = self.merged_of(p, s, row)
            readings['merged'] = dict(view=m, why=why)
        except Exception as e:  # noqa: BLE001
            readings['merged'] = dict(view=None, why=f'{type(e).__name__}: {e}')
        readings['score'] = {
            k: fr.get(k)
            for k in (
                'level',
                'mg_p',
                'mg_p_base',
                'mg_model',
                'mg_why',
                'mg_p_lvl',
                'mg_e',
                'mg_uabs',
                'mg_level',
                'mg_cap',
                'mg_airy',
                'rank',
                'n_ranked',
                'af_mode',
                'box_kind',
            )
        }
        readings['framenoise'] = dict(a=fr.get('raw_a_used'), b=row.get('raw_bg'), step=fr.get('raw_step'))
        readings['regdetail'] = dict(describe=regdetail.describe(fr), entry=STORE.rgd.get(regdetail.key_of(p)))
        sn = row.get('rb_sn_ref', fr.get('rb_sn_ref'))
        readings['noise_ceiling'] = dict(
            sn_ref=sn,
            rb_sn=row.get('rb_noise_sigma', fr.get('rb_noise_sigma')),
            ceiling=merged.noise_max(),
            over=bool(merged.over_noise(dict(sn_ref=sn))),
            why=merged.OVERNOISE_WHY,
        )
        readings['af_meta'] = debugpack.tags_clean(tags)
        readings['selected_subject'] = None if not lb['sel'] else dict(subject, entry=list(lb['sel']))
        bkeys = (
            'file level mg_p mg_p_base mg_model mg_why mg_uabs mg_e mg_p_lvl mg_level mg_cap rank n_ranked rgd_ok rgd_ref rgd_why gd_z gd_rel bl_x bl_rel bl_term '
            'raw_a_used raw_step raw_ew_x rb_noise_sigma rb_sn_ref iso af_mode box_kind burst i t_ms'
        ).split()
        peers = sorted(
            (f for f in (st.get('fmap') or {}).values() if f.get('burst') == fr.get('burst')),
            key=lambda f: (f.get('i') if isinstance(f.get('i'), (int, float)) else 0, f.get('file') or ''),
        )
        burst = dict(
            burst=fr.get('burst'),
            this=name,
            frames=[{k: f.get(k) for k in bkeys} for f in peers],
            summary=[
                b
                for b in (st.get('bursts') or [])
                if isinstance(b, dict) and b.get('burst', b.get('id')) == fr.get('burst')
            ],
        )
        try:
            box = boxbackend.describe(STORE.box)
        except Exception:  # noqa: BLE001
            box = str(STORE.box)
        settings = dict(
            config=debugpack.clean_settings(load_config()),
            det_mode=STORE.det_mode,
            box_backend=box,
            subject_reject=subject_cpu.REJECT,
            blur_meter=blurmeter.ENABLED,
            wrongpart=cppmodel.WRONGPART,
            auto_seed=auto_seed_setting(),
            tracked_stamp=tracked_stamp(),
            crxfast_shrink=bool(rawcrop._crx.get('shrink')),
            view=dict(mode=mode, src=q.get('src')),
        )
        jpg = FULLS.get(s, lambda: display_bytes(p))
        return dict(
            fr=fr,
            row=row,
            subject=subject,
            geom=geom,
            tags=tags,
            mode=mode,
            src=q.get('src'),
            readings=readings,
            burst=burst,
            settings=settings,
            jpg=jpg,
            orientation=fr.get('Orientation'),
            gaps0=gaps,
        )

    def get_debug_package(self, q):
        """GET /api/debug/package?p=FILE[&mode=subject|afsub&src=SOURCE]: the debug package of one frame (field/debugpack.py, format
        magpie-debug/1): a zip with the frame's readings, its target, the CR3 byte for byte and images, so that an agent can replay
        the frame offline. The page's frame key (p, mode, src) is the query of /api/libview/rows. Built into <state-dir>/debug (the
        newest debugpack.KEEP packages are kept), sent as application/zip with Content-Disposition attachment and the headers
        X-Debug-Name, X-Debug-Ms and X-Debug-Gaps (the number of entries in the manifest's gaps). 403 for a blind query (blind=1: the
        package holds the scores), 404 for a frame that is not analysed yet"""
        p = STORE.allowed(q.get('p') or q.get('path'))
        if not p:
            return self.json(dict(error='not under a root'), 403)
        if q.get('blind') == '1':
            return self.json(dict(error='hidden in blind mode'), 403)
        g = self.debug_gather(p, q)
        if g is None:
            return self.json(dict(error='the frame is not analysed yet', retry=True), 404)
        with DEBUG_LOCK:  # one package at a time: each reads a whole CR3
            r = debugpack.build(
                p,
                os.path.join(CACHE_DIR, 'debug'),
                repo=HERE,
                extra_modules=dict(af_viewer=sys.modules[__name__]),
                session_log=sessionlog.path(),
                **g,
            )
        self.send_response(200)
        self.send_header('Content-Type', 'application/zip')
        self.send_header('Content-Length', str(r['size']))
        self.send_header('Content-Disposition', f'attachment; filename="{r["name"]}"')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Debug-Name', r['name'])
        self.send_header('X-Debug-Ms', str(r['ms']['total']))
        self.send_header('X-Debug-Gaps', str(len(r['gaps'])))
        self.end_headers()
        if self.command != 'HEAD':
            with open(r['path'], 'rb') as f:
                while True:
                    b = f.read(1 << 20)
                    if not b:
                        break
                    self.wfile.write(b)

    def get_libview_heat(self, q):
        """GET /api/libview/heat?path=FILE&row=ROWID[&mode=subject|afsub][&blind=1]: the measurement map behind one row of the Library View's algorithm
        panel (field/libheat.py; display only, no version bump, no score or cache changes). The page asks for it the moment a row is
        selected (there is no Heat switch) and never keeps it across a reload. row is a row id of /api/libview/rows
        (afbox, edgewidth, rawnoise, greendetail, bandladder). JSON: ok, and with ok true id, kind ('tiles',
        'dots', 'flat', 'delta', 'outline'), the map in image px of the embedded JPEG (unrotated, the frame of the row areas), info and
        ms; with ok false why (a row without heat, 'export missing' when the sharplib build lacks the heat exports, 'hidden' in
        blind mode, or the reading's reason). p= is accepted as path=. With a selected subject (mode=subject|afsub) the maps read the
        Subject Fusion zone in place of the AF box (the same box as the rows of GET /api/libview/rows); Green Detail and Burst Octaves
        have none there ('registration reads the AF box'), and a subject without Fusion inputs has none; with mode=subject and no selected subject on the frame the reply is ok false (the Subject target never reads the AF box). Replies are kept in memory per frame and row"""
        p = STORE.allowed(q.get('path') or q.get('p'))
        if not p:
            return self.json(dict(error='not under a root'), 403)
        if q.get('lv') == '1':
            STORE.want_rgd(os.path.dirname(p))  # the Library View is up: its burst advisories get computed
        if q.get('blind') == '1':
            return self.json(dict(ok=False, why='hidden'))
        rid = q.get('row') or ''
        s = sig(p)
        row = STORE.cache.get(s)
        if row is None or 'error' in row:
            return self.json(
                dict(ok=False, why='not analysed yet' if row is None else 'the analysis could not read this frame')
            )
        lb = libview_basis(p, target_of(q))
        if not lb['sel'] and target_of(q) == subject_target.KIND:  # parallel targets: no AF box map under the Subject
            return self.json(
                dict(ok=False, why='no subject selected on this frame: the Subject target has no map here')
            )
        if lb['sel'] and lb['basis'] != 'fusion':
            return self.json(
                dict(
                    ok=False,
                    why=lb['why']
                    or 'the tracked box has no subject mask: the map needs the Subject Fusion zone, and the rows here stand on the tracked box',
                )
            )
        st = STORE.folders.get(os.path.dirname(p)) or {}
        fmap, rgd_all = st.get('fmap') or {}, STORE.rgd
        if lb['sel'] and ((st.get('sj') or {}).get('fmap') or {}).get(os.path.basename(p)):
            fmap, rgd_all = (
                st['sj']['fmap'],
                STORE.rgd_sj,
            )  # the selected subject's zone is the Subject target's row and burst
        fr = fmap.get(os.path.basename(p)) or {}
        reg = ref = bl = None
        a_used = fr.get('raw_a_used')
        ab = regdetail.own_line(
            p, a_used if a_used is not None else math.nan, row.get('raw_bg') or fr.get('raw_bg') or math.nan
        )  # the frame's noise line, as the registration pass read it; a missing value is measured from the file
        if rid in ('greendetail', 'bandladder'):
            rgd = dict(rgd_all)
            reg = rgd.get(regdetail.key_of(p))
            if rid == 'greendetail':
                for name, f in fmap.items():
                    if f.get('burst') == fr.get('burst'):
                        q_ = os.path.join(os.path.dirname(p), name)
                        e = rgd.get(regdetail.key_of(q_))
                        if e and e.get('ref') == 1:  # the burst's reference
                            rr = STORE.cache.get(sig(q_)) or {}
                            ref_a = f.get('raw_a_used')
                            ref_ab = regdetail.own_line(
                                q_,
                                ref_a if ref_a is not None else math.nan,
                                rr.get('raw_bg') or f.get('raw_bg') or math.nan,
                            )
                            ref = dict(path=q_, entry=e, ab=ref_ab)
                            break
            if rid == 'bandladder' and reg and reg.get('ok') and reg.get('bl_e') and reg.get('bl_m') is not None:
                bl = self._bl_peers(
                    p, fmap, rgd, fr
                )  # the burst's stored per-tile readings, for the tiles' burst medians
        r = {**fr, **row, 'raw_a_used': fr.get('raw_a_used'), 'raw_step': fr.get('raw_step')}
        key = s + ('|' + str(reg.get('x0')) if reg else '')
        if bl:
            key += '|bl%d|%s' % (len(bl['E']), hash(bl['E'].tobytes()))
        if lb['sel']:  # the selected subject's Subject Fusion zone stands in for the AF box
            zk = '%d,%d,%d,%d' % lb['box']
            r, key = {**r, 'af_boxes': zk, 'af_mode': 'single'}, key + '|zone|' + zk
        out = libheat.build(rid, key, p, r, ab, reg, ref, bl)
        if not out.get('ok') and not out.get('why'):  # the page prints why: never an empty one
            out = dict(out, why='the reading gave no map for this row on this frame')
        return self.json(out)

    def _bl_peers(self, p, fmap, rgd, fr):
        """the Burst Octaves inputs of the burst of frame p for the heat's tile medians: dict(E, mloc, m, ab) of the burst's registered
        frames with stored per-tile readings ((n, tiles, 5) / (n, tiles)) and the burst's pooled noise line (bandladder.pool_noise over
        the burst's frames, Empty Target frames left out, as regdetail.apply pools it); None with fewer than bandladder.MIN_BURST
        frames or no noise line. fmap: the folder's frame map of the target, rgd: its Burst Registration entries, fr: the frame's map entry"""
        d = os.path.dirname(p)
        names = [n for n, f in fmap.items() if f.get('burst') == fr.get('burst')]
        ents, lines = [], []
        for n in names:
            q_ = os.path.join(d, n)
            f = fmap[n]
            e = rgd.get(regdetail.key_of(q_))
            if e and e.get('ok') and e.get('bl_e') and e.get('bl_m') is not None:
                ents.append(e)
            if not (f.get('tg_state') or ''):
                rr = STORE.cache.get(sig(q_)) or {}
                a_ = f.get('raw_a_used')
                lines.append(
                    regdetail.own_line(
                        q_, a_ if a_ is not None else math.nan, rr.get('raw_bg') or f.get('raw_bg') or math.nan
                    )
                )
        ab = bandladder.pool_noise(np.array([v[0] for v in lines]), np.array([v[1] for v in lines])) if lines else None
        if ab is None or len(ents) < bandladder.MIN_BURST:
            return None
        return dict(
            E=np.array([e['bl_e'] for e in ents], float),
            mloc=np.array([e['bl_mloc'] for e in ents], float),
            m=np.array([e['bl_m'] for e in ents], float),
            ab=ab,
        )

    def get_libview_rows(self, q):
        """GET /api/libview/rows?p=FILE[&mode=subject|afsub&src=SOURCE][&blind=1][&bm=0]: the Library View's algorithm panel of one
        frame (field/librows.py; display only, no version bump). JSON: model (merged.MODEL_V), p (the score S / 100 of the frame alone; J5: its logistic p), level, noise
        {ln, sn_ref}, blur {u_abs, u_lim, e, airy, level, capped} (the blur estimate and the limit in log2 sensor px behind the score; None for J5), scorer ('main' / 'J5' / None), status {detector, motion, model} (each {short, detail}, the footer of the page's
        Library numbers block), img [W, H], crop_left, crop_top, coords, and rows: one per algorithm with id, name, group ('term',
        'rule', 'map'), weight_why (the advisory note of an advisory row), value, value_txt, z, state ('ok', 'off', 'fired', 'pass'), why, area ({kind: 'rect', x,
        y, w, h} in image px of the embedded JPEG, unrotated, the frame of af_boxes and of the /api/libview region; or None) and
        layer (the /api/libview/img layer id of a map row, else None). Term rows carry no weight and no contribution (the score is the frame's own level v3 reading; the burst order is S), off rows last. With a
        selected subject (mode=subject|afsub) the reply's mode is 'subject' and basis and header say which box it scores: 'fusion' (the
        Subject Fusion zone: the score rows, rules, p and level are the zone's, as the overlay's Subject Fusion p; the burst terms
        read the AF box and are off; the display-map numbers are those of the subject's own Library View result, on the maps' areas, the subject's box; with the Subject target and no selected subject they are off, with that reason), 'subject_score' (the zone has no
        Fusion inputs: the score rows are off, p and level are the Subject Score's) or 'box' (no subject mask: the tracked box's own
        p). Without a selected subject basis is 'af'. blind=1 withholds p, level, value, value_txt and z; names, ids, areas and rule states stay.
        bm=0: the page's Motion measurements are off (the status footer shows the always-on smear detector instead). The Fusion Score of the frame's own AF box
        reads the same rows as /api/libview's merged block; nothing is analysed here, so the reply is cheap"""
        p = STORE.allowed(q.get('p'))
        if not p:
            return self.json(dict(error='not under a root'), 403)
        if q.get('lv') == '1':
            STORE.want_rgd(os.path.dirname(p))  # the Library View is up: its burst advisories get computed
        s = sig(p)
        row = STORE.cache.get(s)
        if row is None or 'error' in row:
            return self.json(
                dict(
                    unavailable='not analysed yet' if row is None else 'the analysis could not read this frame',
                    retry=row is None,
                )
            )
        st = STORE.folders.get(os.path.dirname(p)) or {}
        fr = (st.get('fmap') or {}).get(os.path.basename(p))
        if not fr:
            return self.json(dict(unavailable='the frame is not scored yet', retry=True))
        if st.get('zdone', 0) < st.get(
            'zgen', 0
        ):  # the selections changed: the table is of the old zones until it is scored again
            return self.json(dict(unavailable='the subject masks are being scored again', retry=True))
        geom = dict(img=None, crop=None, sensor=None)
        if p.lower().endswith('.cr3'):
            try:
                inf = rawcrop.info(p, measure=False)
                c = inf['crop']
                geom = dict(img=(int(c[2]), int(c[3])), crop=tuple(int(v) for v in c[:4]), sensor=tuple(inf['sensor']))
            except Exception:  # noqa: BLE001 - no crop: the areas are the boxes without the RAW windows
                pass
        lb = libview_basis(p, target_of(q))
        sel, box, basis = lb['sel'], lb['box'], lb['basis']
        if box is None and target_of(q) == subject_target.KIND:
            box = ()  # a Subject frame draws no AF box areas: no subject, no areas
        scored, scored_why, zone, burst_why, maps_why, fr_in = True, None, None, None, None, fr
        sjs = st.get('sj') or {}
        sfr = (sjs.get('fmap') or {}).get(
            os.path.basename(p)
        )  # the frame's row of the Subject target's scored set, or None
        ex_arg = None if sel else (st.get('mgx') or {}).get(os.path.basename(p))
        if (
            not sel and target_of(q) == subject_target.KIND
        ):  # parallel targets: the Subject has no number where it has no subject
            maps_why = 'no subject selected on this frame: the display maps have no number for the Subject'
            scored, scored_why = False, 'no subject selected on this frame: the Subject target has no number here'
        if sel:
            if basis in ('fusion', 'box') and lb.get('box'):
                zone = lb['fusion']
                ex_z = (sjs.get('mgx') or {}).get(os.path.basename(p)) if sfr else None
                if ex_z is not None and ((sel[8] or {}).get('fusion') or {}).get('fa_sm_burst'):
                    # the zone burst is scored (zone_merged): the frame's own merged12 explain dict, with the burst terms
                    ex_arg = ex_z
                    fr_in = dict(sfr, af_mode='single', level=sel[1])
                    if (
                        basis == 'box'
                    ):  # a tracked box stands in for the zone: its inputs are the scored row's, as the model read them
                        zf = rawgate.merged_inputs(sfr)[0]
                        zone = dict(
                            fa_sm_fa_p=zf['fa_p'],
                            fa_sm_fa_tile75=zf['fa_tile75'],
                            fa_sm_sn_ref=zf['sn_ref'],
                            fa_sm_x_E=zf['x_E'],
                            fa_sm_es_n50=zf['es_n50'],
                            fa_sm_airy=zf['airy'],
                            fa_sm_box_src=zf.get('box_src'),
                            fa_sm_tdm=zf.get('tdm'),
                            fa_sm_tdf=zf.get('tdf'),
                            fa_sm_mg_why=sfr.get('mg_why') or '',
                        )
                else:
                    burst_why = 'the zone is scored on its own: ' + (
                        'Burst Registration has not reached the zones of this burst yet'
                        if basis == 'fusion' and not sfr
                        else 'the burst terms need the zone burst, which is not scored for this frame'
                    )
                    p_val = zone.get('fa_sm_mg_p') if basis == 'fusion' else (zone.get('mg_p') or sel[0])
                    fr_in = dict(
                        fr,
                        af_mode='single',
                        mg_p=p_val,
                        mg_model=zone.get('fa_sm_mg_model') or zone.get('mg_model') or 'main',
                        mg_why=zone.get('fa_sm_mg_why') or zone.get('mg_why') or '',
                        level=sel[1],
                    )
                if isinstance(zone.get('fa_sm_blur'), dict):
                    fr_in.update(zone['fa_sm_blur'])
            else:
                scored, scored_why = False, lb['why']
        cutoff = None  # the Spectral Cutoff row reads the active target's own reading: None = the AF box's analysis row
        if target_of(q) == subject_target.KIND:
            if not sel:
                cutoff = (None, scored_why)
            else:
                sfu = ((sel[8] or {}).get('fusion') or {}) if len(sel) > 8 else {}
                zrow = sfu.get('fa_sm_row') or (lb['fusion'] if basis == 'box' else None) or {}
                cutoff = (zrow.get('raw_cx'), None)
        rawf, why = self.rawf_of(p, s, row, fr)
        zoned = bool(zone is not None and ex_arg is not None and fr_in.get('zone_box'))  # scored in the zone burst
        reg = dict(STORE.rgd_sj if zoned else STORE.rgd).get(regdetail.key_of(p))
        peers = [
            f
            for f in ((sjs.get('fmap') if zoned else st.get('fmap')) or {}).values()
            if f.get('burst') == fr.get('burst')
        ]  # the frame's burst in its target's scored set (a zone frame's: the frames with a zone)

        def fin(v):
            try:
                return math.isfinite(float(v))
            except (TypeError, ValueError):
                return False

        burst = dict(
            n=len(peers),
            reg=sum(1 for f in peers if f.get('rgd_ok') == 1 and fin(f.get('gd_z'))),
            pending=any(
                (f.get('af_mode') == 'single' or f.get('zone_box')) and not fin(f.get('rgd_ok')) for f in peers
            ),
        )  # what regdetail.apply needs for a burst term: complete (no pending frame) and MIN_REG registered frames with a reading
        out = librows.build(
            fr_in,
            row,
            rawf,
            zone.get('fa_sm_mg_why') if zone else why,
            geom,
            reg,
            bm=q.get('bm') != '0',
            blind=q.get('blind') == '1',
            box=box,
            scored=scored,
            scored_why=scored_why,
            burst=burst if 'rgd_ok' in fr else None,
            maps=self.map_numbers(p, s, row, fr, sel),
            zone=zone,
            burst_why=burst_why,
            maps_why=maps_why,
            map_box=lb['subj_box'],
            ex=ex_arg if scored else None,
            cutoff=cutoff,
        )
        if sel and basis != 'fusion' and q.get('blind') != '1':  # the Subject Score (or the tracked box's p) stands
            out.update(p=sel[0], level=sel[1])
            out['status']['model'] = dict(
                short='Subject Score' if basis == 'subject_score' else 'tracked box',
                detail=('Subject Score of the subject mask (' + lb['why'] + ')')
                if basis == 'subject_score'
                else (('the tracked box\'s own p (' + lb['why'] + ')') if lb['why'] else 'the tracked box\'s own p'),
            )
        if not scored and not sel and q.get('blind') != '1':  # the Subject target without a subject: no AF box number
            out.update(p=None, level=None, logit=None, bias=None)
        out.update(
            file=os.path.basename(p),
            mode='subject' if sel else 'box',
            basis=basis,
            header=dict(
                af='Subject: no reading on this frame' if target_of(q) == subject_target.KIND else 'AF box',
                fusion='Subject mask (Subject Fusion)'
                + zone_head((sel[8] or {}).get('fusion') if sel else None, zoned),
                subject_score='Subject mask box (Subject Score)',
                box='Tracked box (no subject mask)',
            )[basis],
        )
        return self.json(libview.clean(out))

    @staticmethod
    def map_numbers(p, s, row, fr, sel=None):
        """the numbers of the display-map rows of GET /api/libview/rows, from what is already computed (nothing is analysed here):
        band hf_n, tex tx, grain noise_sigma, tiles es_c50, edges es_n50, and points ob_med are the features the Library
        View cards show, from the frame's cached Library View result (a CR3 is measured on its RAW by default: the key libview's
        lk() builds); alias (the share of tiles drawn) from the same result once its Alias Map was made. A missing number
        is left out (the row then says to open the layer). sel: the frame's selected subject (selected_frame) or None. The numbers are
        those of the active target's own Library View result, one code for both: the AF box's result, or the subject's (its mask's
        result, else the tracked box's, under the keys af_viewer's libview handler builds); a subject has no stored-row fallback
        (the row and the frame hold the AF box's numbers)"""
        out = {}
        _num = librows._num
        tail = ('|raw' if p.lower().endswith('.cr3') else '') + ('' if subject_cpu.REJECT else '|norej')
        if sel:
            mask = _ent_subj(sel).get('mask')
            keys = [f'{s}|{m}|yolo|{libview.key_of(mask)}{tail}' for m in ('subject', 'afsub')] if mask else []
            keys.append(f"{s}|sel|{'%d,%d,%d,%d' % tuple(int(round(v)) for v in sel[5])}{tail}")
        else:
            keys = [s + tail]
        res = None
        with LIBVIEW.lock:
            for key in keys:
                res = LIBVIEW.d.get(key)
                if res:
                    break
        if res:
            feat = res.get('feat') or {}
            for rid, k in (
                ('band', 'hf_n'),
                ('tex', 'tx'),
                ('grain', 'noise_sigma'),
                ('tiles', 'es_c50'),
                ('edges', 'es_n50'),
                ('points', 'ob_med'),
            ):
                v = feat.get(k)
                if v is None and k == 'noise_sigma':
                    v = (res.get('dbg') or {}).get('noise_sigma')
                if isinstance(v, (int, float)) and math.isfinite(v):
                    out[rid] = v
            if sel and res.get(
                'subject'
            ):  # the mask call gives no hf_n, tx or ob_med: the viewer's estimate over the mask
                for rid, k in (('band', 'hf_n'), ('tex', 'tx'), ('points', 'ob_med')):
                    v = feat.get(k)
                    if v is None:
                        v = libview.subject_numbers(res).get(k)
                    if isinstance(v, (int, float)) and math.isfinite(v):
                        out[rid] = v
            al = res.get('alias')
            if al:
                out['alias'] = al['share']

        if sel:  # the stored row and frame read the AF box
            return out
        # Fallbacks from stored analysis row and frame when res was evicted or pending:
        if 'tiles' not in out:
            v = _num(row.get('lib_es_c50') if row else None) or _num(fr.get('fa_tile75') if fr else None)
            if v is not None:
                out['tiles'] = v
        if 'edges' not in out:
            v = _num(row.get('lib_es_n50') if row else None)
            if v is not None:
                out['edges'] = v
        if 'points' not in out:
            v = _num(row.get('lib_ob_med') if row else None) or _num(fr.get('fa_ob') if fr else None)
            if v is not None:
                out['points'] = v

        return out

    @staticmethod
    def rawf_of(p, s, row, fr):
        """(the RAW features of the frame, or None; why none): the ones the analysis pass stored (field/rawgate.py), else computed
        once per frame and kept in RAWFEAT. fr: the scored frame (it carries the Frame Noise chain's a); row: its stored row"""
        # the scored frame carries the Frame Noise chain's a (raw_a_used, raw_step); the stored row its own estimate
        rawf, why = rawgate.stored({**fr, **row, 'raw_a_used': fr.get('raw_a_used'), 'raw_step': fr.get('raw_step')})
        if not (rawf or why):
            # a row the analysis pass has no RAW step for (another box backend): computed once and cached per frame
            def make():
                f, w = libview.raw_for_view(p, row)
                return f if f else dict(error=w)

            got, _ = RAWFEAT.get(s, make)
            rawf, why = (None, got['error']) if 'error' in got else (got, None)
        return rawf, why

    def merged_of(self, p, s, row):
        """(the library view's headline score, field/libview.merged_view, or None; why it is None): the merged
        model's P(sharp) of the frame's AF box from its scored row (the JPEG features and the burst focus score)
        and the RAW features the analysis pass stored (field/rawgate.py), else computed once per frame and cached; the same in both decode modes and, for cpp rows, equal to the stored mg_p"""
        st = STORE.folders.get(os.path.dirname(p)) or {}
        fr = (st.get('fmap') or {}).get(os.path.basename(p))
        if not fr:
            return None, 'the frame is not scored yet'
        if fr.get('tg_state') and fr.get('mg_why'):  # Empty Target: the frame is unrated, with its own reason
            return None, fr['mg_why']
        if fr.get('af_mode') != 'single' and not fr.get('zone_box'):
            why = 'the merged model scores the AF box of single-box frames or the target zone'
            return None, fr.get('mg_why') or why

        rawf, why = self.rawf_of(p, s, row, fr)
        # the frame's explain dict from its burst's scoring (the Registered Green Detail and Burst Octaves terms in), so the headline is mg_p
        ex = (st.get('mgx') or {}).get(os.path.basename(p)) if not fr.get('zone_box') else None
        m = libview.merged_view(fr, row, rawf, why, ex)
        if m:
            m['rgd'], m['p_base'] = regdetail.describe(fr), librows._num(fr.get('mg_p_base'))
        return (
            (libview.clean(m), None)
            if m
            else (
                None,
                'the frame has no box reading in its AF box',
            )
        )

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
        elif not STORE.allowed(ref[8:] if ref.startswith('subject:') else ref):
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
            body = SCALE.swatch(
                ref
                if ref.startswith('pattern:')
                else 'subject:' + STORE.allowed(ref[8:])
                if ref.startswith('subject:')
                else STORE.allowed(ref),
                size,
                dia,
                tgt,
            )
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
            if (
                not d
                or (q.get('p') and (not p or os.path.dirname(p) != d))
                or (not p and (not cur or os.path.dirname(cur) != d))
            ):
                return self.json(dict(error='bad folder or frame'), 400)
            ov = dict(SCALE.settings()['override'])
            fmap = STORE.loaded(d).get('fmap') or {}
            old = SCALE.pin_for(ov, d, fmap, os.path.basename(p or cur))  # this burst's earlier choice goes
            pins = [x for x in SCALE.pins(ov, d) if x != old and x != p] + ([p] if p else [])
            if pins:
                ov[d] = pins
            else:
                ov.pop(d, None)
            SCALE.save(blur_ref=ov)
            return self.json(dict(ok=True, ref=os.path.basename(p) if p else None))
        if path == '/api/scale/config':
            src, pat, nz = q.get('source'), q.get('pattern'), q.get('noise')
            if (
                src not in (None, 'auto', 'pattern')
                or (pat is not None and pat not in blurscale.PATTERN_NAMES)
                or nz not in (None, 'matched', 'clean')
            ):
                return self.json(dict(error='bad source, pattern or noise'), 400)
            kw = {}
            if src:
                kw['blur_source'] = src
            if pat:
                kw['blur_pattern'] = pat
            if nz:
                kw['blur_noise'] = nz
            SCALE.save(**kw)
            return self.json(
                dict(ok=True, **{k: v for k, v in SCALE.settings().items() if k in ('source', 'pattern', 'noise')})
            )
        return self.send(404, 'not found', 'text/plain')

    def get_pair(self, what, q):
        """GET /api/pair/<what> (Pair Rating): preview?k (the blind frame list of a burst before its first pair), sets (the bursts that can be opened: near-miss set with ratable = false for a burst marked not ratable, loaded folders),
        status?k=ID (with gap: the state of the Gap Pairs scores and counts), gapresults (the agreement of the Gap Pairs picks with the model), next?k=ID (the pending pair: token only, no frame identity), img?t=TOKEN (the two crops side by side,
        lossless PNG; header X-Render-Ms), strip?k=ID[&names=1] (per frame the fit's sharpness and the viewer's mg_p, bl_rel, gd_rel when the folder is loaded, else null), thumb?k=ID&f=FRAMEID[&w=PX] (the frame's crop as a PNG, 160 px wide, or w px, 32 to the crop side), verdictorder?k=ID&by=bl|fu (the whole burst in Burst Octaves's or the Fusion Score's order, for the verdict step; an error for a Rank burst or while the scores are not ready), review?k=ID[&by=you|bl|fu] (a finished burst: the frames in the order of the sort basis, per frame the file name, the ranks under your fit, Burst Octaves and the Fusion Score, the two scores and the blur in px), fit?k=ID[&names=1][&format=csv] (per frame px with a 95 % band; the frames have
        opaque ids, the file names come with names=1 and in the CSV only). ID is the opaque id open returned: no reply to
        the rating page holds a file name"""
        if what == 'sets':
            fol = []
            with STORE.lock:
                for d, st in STORE.folders.items():
                    bl = st.get('bursts') or []
                    if bl:
                        fol.append(
                            dict(
                                dir=d,
                                name=os.path.basename(d),
                                bursts=[dict(burst=b['burst'], n=b['n']) for b in bl],
                            )
                        )
            ps = [dict(id=b['id'], n=len(b['files']), iso=b.get('iso'), key=pair_key(b['files'])) for b in pair_set()]
            ps += [dict(id=b['id'], n=b['n'], iso=b.get('iso'), key=b['key']) for b in pair_local()]
            return self.json(
                dict(
                    near_miss=[
                        dict(
                            id=b['id'],
                            n=b['n'],
                            iso=b.get('iso'),
                            picks=PAIRS.judged(b['key']),
                            ratable=not PAIRS.unratable(b['key']),
                            verdict=PAIRS.verdict_choice(b['key']),
                        )
                        for b in ps
                    ],
                    folders=fol,
                    pipeline=pairs.VERSION,
                    cs=pairs.CS,
                )
            )
        if what == 'status':
            return self.json(PAIRS.status(q.get('k', '')))
        if (
            what == 'gapresults'
        ):  # Gap Pairs: the agreement of the user's picks with the model, per burst, overall, by gap band
            lab = {pair_key(b['files']): b['id'] for b in pair_set()}
            lab.update({b['key']: b['id'] for b in pair_local()})
            return self.json(
                dict(PAIRS.gap_results(lab), verdicts=PAIRS.verdict_summary(lab))
            )  # the verdicts apart from the pair statistics
        if what == 'verdictorder':  # the whole order of a burst under a model, for the verdict step: ?k=ID&by=bl|fu
            r = PAIRS.verdict_order(q.get('k', ''), q.get('by', ''))
            return self.json(r, 400 if 'error' in r else 200)
        if what == 'next':
            r = PAIRS.next(q.get('k', ''))
            return self.json(r, 404 if 'error' in r else 200)
        if what == 'img':
            try:
                got = PAIRS.image(q.get('t', ''))
            except Exception as e:
                return self.json(dict(error=f'{type(e).__name__}: {e}'), 500)
            if got is None:
                return self.send(404, b'stale', 'text/plain')
            png, ms = got
            return self.send(200, png, 'image/png', 'no-store', headers={'X-Render-Ms': '%.0f' % ms})
        if (
            what == 'review'
        ):  # the end-of-burst review of a finished burst: the frames in the order of by (you, bl, fu) with ranks, scores and blur
            r = PAIRS.review(q.get('k', ''), q.get('by', 'you'))
            return self.json(r, 404 if 'error' in r else 200)
        if what == 'strip':  # the frames with the fit and the viewer's own scores (display only)
            r = PAIRS.strip(q.get('k', ''), q.get('names') == '1')
            if 'error' in r:
                return self.json(r, 404)
            gap_on = r.pop('gap', False)
            rows = {}
            for f in r['frames']:  # the scores of a frame come from the folder data when its folder is loaded
                d = os.path.dirname(f['path'])
                if d not in rows:
                    with STORE.lock:
                        rows[d] = dict((STORE.folders.get(d) or {}).get('fmap') or {})
                row = rows[d].get(os.path.basename(f.pop('path'))) or {}
                for c in ('mg_p', 'bl_rel', 'gd_rel'):
                    try:
                        v = float(row.get(c))
                    except (TypeError, ValueError):
                        v = None
                    v = v if v is not None and math.isfinite(v) else None
                    if v is not None or not gap_on:  # during gap rating a missing score has no key
                        f[c] = v
                # gd_rel is 0.0 for a frame Green Detail did not measure (regdetail.apply): a placeholder, not a reading.
                # A reading needs rgd_ok 1 (registered) and a finite gd_z; otherwise null
                try:
                    gz = float(row.get('gd_z'))
                except (TypeError, ValueError):
                    gz = None
                if str(row.get('rgd_ok')) not in ('1', '1.0') or gz is None or not math.isfinite(gz):
                    if gap_on:
                        f.pop('gd_rel', None)
                    else:
                        f['gd_rel'] = None
            return self.json(r)
        if (
            what == 'preview'
        ):  # the blind preview of a burst before its first pair: frame ids and file names in shot order, no score
            r = PAIRS.preview(q.get('k', ''))
            return self.json(r, 404 if 'error' in r else 200)
        if what == 'thumb':
            try:
                w = min(pairs.CS, max(32, int(q.get('w', 160))))
            except ValueError:
                w = 160
            got = PAIRS.thumb(q.get('k', ''), q.get('f', ''), w)
            if got is None:
                return self.send(404, b'none', 'text/plain')
            png, real = got
            # the frame ids are random per burst: a real thumb never changes; a placeholder may (the frame gets registered)
            return self.send(200, png, 'image/png', 'private, max-age=3600' if real else 'no-store')
        if what == 'fit':
            if q.get('format') == 'csv':
                t = PAIRS.fit_csv(q.get('k', ''))
                if t is None:
                    return self.json(dict(error='burst not ready'), 404)
                return self.send(
                    200,
                    t,
                    'text/csv; charset=utf-8',
                    'no-store',
                    headers={'Content-Disposition': 'attachment; filename="pair-fit.csv"'},
                )
            r = PAIRS.fit(q.get('k', ''), q.get('names') == '1')
            return self.json(r, 404 if 'error' in r else 200)
        return self.json(dict(error='unknown'), 404)

    def post_pair(self, what):
        """POST /api/pair/<what> (Pair Rating): open {src: 'set', id} or {src: 'folder', d, burst} (starts the burst's
        preparation in the background -> {k (an opaque id), ...status}), pick {k, t, side: L|R|T, ms}, undo {k}, gap {k, on} (Gap Pairs on or off), skipframe {k, f: frame id, on} (take a frame out of the burst in the review, or back), rereview {k} (ask the pairs the gap rules want among the frames left), review {k, how: ok|skip|flag, flagged: [frame ids]} (the end-of-burst review: a review row; flag queues the extra pairs next to the marked frames), rerate {k} (restart the burst, its picks superseded), verdict {k, choice: bl|fu|neither, order: [frame ids, sharpest first, the whole burst], moved: [frame ids placed by hand]} (the owner's verdict of the whole order: one row in verdicts.csv, the burst counts as finished and asks no pair; with bl or fu the order is that model's order except for the moved frames), skipburst {k} (the preview: skip the whole burst before its first pair, marked not ratable with the note 'preview'), motion {k, t, side: L|R} (mark the frame on that side of the pending pair as motion, or take the mark off), skip {k} and go {k} (after a failed calibration: mark the burst
        not ratable, or rate it anyway)"""
        n = self.clen(16384)
        if n is None:
            return
        try:
            q = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self.json(dict(error='bad JSON'), 400)
        if not isinstance(q, dict):
            return self.json(dict(error='bad JSON'), 400)
        if what == 'pick':
            r = PAIRS.pick(
                str(q.get('k')),
                str(q.get('t')),
                str(q.get('side')),
                q.get('ms') if isinstance(q.get('ms'), (int, float)) else 0,
            )
            return self.json(r, 400 if 'error' in r else 200)
        if what == 'gap':  # Gap Pairs on or off for the burst: {k, on}
            r = PAIRS.set_gap(str(q.get('k')), bool(q.get('on')))
            return self.json(r, 400 if 'error' in r else 200)
        if what == 'review':  # close the review of a burst: {k, how: ok|skip|flag, flagged: [frame ids], by: you|bl|fu}
            fl = q.get('flagged')
            r = PAIRS.review_done(
                str(q.get('k')),
                str(q.get('how')),
                [str(x) for x in fl] if isinstance(fl, list) else [],
                str(q.get('by', 'you')),
            )
            return self.json(r, 400 if 'error' in r else 200)
        if (
            what == 'verdict'
        ):  # settle a burst with a verdict: {k, choice: bl|fu|neither, order: [frame ids, sharpest first], moved: [frame ids]}
            od, mv = q.get('order'), q.get('moved')
            r = PAIRS.verdict_done(
                str(q.get('k')),
                str(q.get('choice')),
                [str(x) for x in od] if isinstance(od, list) else [],
                [str(x) for x in mv] if isinstance(mv, list) else [],
            )
            return self.json(r, 400 if 'error' in r else 200)
        if what == 'skipframe':  # take a frame out of the burst (or back in) in the review: {k, f: frame id, on}
            r = PAIRS.skip_frame(str(q.get('k')), str(q.get('f')), bool(q.get('on')))
            return self.json(r, 400 if 'error' in r else 200)
        if what == 'rereview':  # ask the pairs the gap rules want among the frames left after skips: {k}
            r = PAIRS.rereview(str(q.get('k')))
            return self.json(r, 400 if 'error' in r else 200)
        if what == 'undo':
            r = PAIRS.undo(str(q.get('k')))
            return self.json(r, 400 if 'error' in r else 200)
        if what == 'rerate':  # restart the burst: its picks stay in picks.csv as superseded rows
            r = PAIRS.rerate(str(q.get('k')))
            return self.json(r, 400 if 'error' in r else 200)
        if what == 'motion':  # mark (or unmark) the frame on one side of the pending pair as motion blur
            r = PAIRS.motion(str(q.get('k')), str(q.get('t')), str(q.get('side')))
            return self.json(r, 400 if 'error' in r else 200)
        if what == 'skipburst':  # skip the whole burst in the preview, before its first pair: {k}
            r = PAIRS.skip_burst(str(q.get('k')))
            return self.json(r, 400 if 'error' in r else 200)
        if what in ('skip', 'go'):  # after a failed calibration: skip the burst (not ratable) or rate it anyway
            r = PAIRS.skip(str(q.get('k'))) if what == 'skip' else PAIRS.go_on(str(q.get('k')))
            return self.json(r, 400 if 'error' in r else 200)
        if what != 'open':
            return self.json(dict(error='unknown'), 404)
        if q.get('src') == 'set':
            loc = next((x for x in pair_local() if x['id'] == q.get('id')), None)
            if loc is not None:  # a local export: the pictures are stored, no RAW file is needed
                try:
                    b = PAIRS.open_local(loc['key'], loc['id'], loc['dir'])
                except (OSError, ValueError, KeyError) as e:
                    return self.json(dict(error=f'local export: {e}'), 500)
                return self.json(dict(k=b.sid, **PAIRS.status(b.sid)))
            b = next((x for x in pair_set() if x['id'] == q.get('id')), None)
            if b is None:
                return self.json(dict(error='unknown burst'), 404)
            files, ref, label, gap, ask, pin = b['files'], b['ref'], b['id'], b['gap'], b['ask'], b['pin']
        else:
            gap = ask = pin = None
            d = STORE.allowed(q.get('d'), want_dir=True)
            st = STORE.folders.get(d) if d else None
            if not st or not st.get('fmap'):
                return self.json(dict(error='the folder is not loaded'), 404)
            with STORE.lock:
                fmap, order = dict(st['fmap']), list(st['forder'])
                bm = {b['burst']: b for b in st.get('bursts') or []}
            names = [x for x in order if x in fmap and str(fmap[x].get('burst')) == str(q.get('burst'))]
            if not names:
                return self.json(dict(error='unknown burst'), 404)
            files = [os.path.join(d, x) for x in names]
            best = (bm.get(int(q.get('burst'))) or {}).get('best') if str(q.get('burst')).isdigit() else None
            ref = names.index(best) if best in names else len(names) // 2
            label = f'{os.path.basename(d)} burst {q.get("burst")}'
        if len(files) < 2:
            return self.json(dict(error='a burst of one frame has nothing to compare'), 400)
        key = pair_key(files)
        b = PAIRS.open(key, label, files, ref, pair_cands, gap, ask, pin)
        return self.json(dict(k=b.sid, **PAIRS.status(b.sid)))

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

    def post_ratemode(self):
        """POST /api/ratemode {mode: 'box' | 'sub' | 'auto'}: tell the server which target the page rates ('auto': the Subject
        reading of a frame that has one, else the AF box). Nothing is paused or changed by it: both readings are measured
        whatever the mode (AutoSubject, the burst track and the re-measurement of stale selections run in every mode), so no value
        jumps on a switch. The mode is kept for information; a request that needs a target names it itself. -> {mode}"""
        n = self.clen(4096)
        if n is None:
            return
        try:
            q = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self.json(dict(error='bad JSON'), 400)
        m = q.get('mode') if isinstance(q, dict) else None
        if m not in ('box', 'sub', 'auto'):
            return self.json(dict(error="mode must be 'box', 'sub' or 'auto'"), 400)
        sessionlog.event('ratemode', mode=m, prev=RATE_MODE['mode'])
        RATE_MODE['mode'] = m
        return self.json(dict(mode=m))

    def post_autoseedset(self):
        """POST /api/autoseedset {on}: switch AutoSubject (the Subject mode selecting a subject in every burst by itself) on or
        off (config.json auto_seed). The page starts or cancels its queue; nothing cached changes"""
        n = self.clen(4096)
        if n is None:
            return
        try:
            q = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self.json(dict(error='bad JSON'), 400)
        if not isinstance(q, dict) or not isinstance(q.get('on'), bool):
            return self.json(dict(error='on must be true or false'), 400)
        update_config(auto_seed=q['on'])
        return self.json(dict(ok=True, on=auto_seed_setting()))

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

    def post_blurmeter(self):
        """POST /api/blurmeter {on}: switch the experimental Motion measurements (the Blur Meter) on or off"""
        n = self.clen(4096)
        if n is None:
            return
        try:
            q = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self.json(dict(error='bad JSON'), 400)
        if not isinstance(q, dict) or not isinstance(q.get('on'), bool):
            return self.json(dict(error='on must be true or false'), 400)
        STORE.set_blur(q['on'])
        return self.json(dict(ok=True, on=blurmeter.ENABLED))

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

    def post_workers(self):
        """POST /api/workers {n} | {auto} | {measure: 'start' | 'stop', d} | {use}: the analysis worker count of
        Settings > Performance (Store.set_workers); 409 when -j forces it, when Measure is running or has no folder"""
        n = self.clen(4096)
        if n is None:
            return
        try:
            q = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self.json(dict(error='bad JSON'), 400)
        if not isinstance(q, dict):
            return self.json(dict(error='a JSON object is required'), 400)
        err, code = STORE.set_workers(q)
        if err:
            return self.json(dict(error=err, **STORE.workers_state()), code)
        return self.json(dict(ok=True, **STORE.workers_state()))

    def post_nn(self):
        """POST /api/nn {on}: switch the Neural networks setting on or off (Store.set_nn); 409 when the detector
        is turned off by --detector off / MAGPIE_DETECTOR=off / MAGPIE_SUBJECT=0 (the setting is saved all the same)"""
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
            return self.json(
                dict(
                    error=f'the detector is turned off ({STORE.nn_forced}), which wins over the setting',
                    **STORE.nn_state(),
                ),
                409,
            )
        return self.json(dict(ok=True, **STORE.nn_state()))

    def local(self):
        """the request comes from this computer (a loopback address)"""
        a = self.client_address[0]
        return a == '::1' or a.startswith('127.') or a.startswith('::ffff:127.')

    def post_root(self, path):
        """POST /api/root/pick {}: show the folder dialog on this computer and browse the chosen folder;
        POST /api/root/add {root}: browse a folder typed by hand (when no dialog program works);
        POST /api/root/recent/remove {path}: take one folder out of the recent list, -> {ok, removed, index, before, recent,
        recent_list}; nothing is opened or closed and no file is touched (404 when it is not in the list);
        POST /api/root/recent/restore {path, index?, before?}: put a folder removed that way back where it was, -> {ok,
        restored, recent, recent_list} (404 for one not removed by this viewer; never opens it);
        POST /api/root/forget {}: empty the saved recent folders (config.json roots_recent), -> {ok, cleared}; the folders
        open now stay open until the viewer stops.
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
        if path in ('/api/root/prepare', '/api/root/prepare/cancel'):
            return self.json(dict(ok=True, **STORE.prepare_roots(cancel=path.endswith('/cancel'))))
        if path in ('/api/root/recent/remove', '/api/root/recent/restore'):
            p = q.get('path')
            if not isinstance(p, str) or not p or len(p) > 4096 or '\0' in p:
                return self.json(dict(error='path must be a folder path'), 400)
            if path.endswith('/remove'):
                r = recent_remove(p)
                if r is None:
                    return self.json(dict(error='not in the recent folders', recent=len(recent_roots())), 404)
                return self.json(
                    dict(
                        ok=True,
                        removed=p,
                        index=r[0],
                        before=r[1],
                        recent=len(recent_roots()),
                        recent_list=recent_list(),
                    )
                )
            ix, bf = q.get('index'), q.get('before')
            if ix is not None and (isinstance(ix, bool) or not isinstance(ix, int) or not 0 <= ix <= 1000):
                return self.json(dict(error='index must be a whole number from 0 to 1000'), 400)
            if bf is not None and (not isinstance(bf, str) or len(bf) > 4096):
                return self.json(dict(error='before must be a folder path'), 400)
            r = recent_restore(p, ix, bf)
            if r is None:
                return self.json(
                    dict(
                        error='that folder was not removed from the recent folders by this viewer',
                        recent=len(recent_roots()),
                    ),
                    404,
                )
            return self.json(
                dict(ok=True, restored=r == 'restored', recent=len(recent_roots()), recent_list=recent_list())
            )
        if path == '/api/root/forget':
            n_old = len(recent_roots())
            update_config(roots_recent=[])
            return self.json(dict(ok=True, cleared=n_old))
        if path == '/api/root/pick':
            if not PICK_LOCK.acquire(blocking=False):
                return self.json(dict(error='a folder dialog is already open'), 409)
            try:
                start = q.get('start') if isinstance(q.get('start'), str) else None
                p = pick_folder(STORE.allowed(start, want_dir=True) or (STORE.roots or [os.path.expanduser('~')])[0])
            finally:
                PICK_LOCK.release()
            if p is None:
                return self.json(
                    dict(
                        error='no folder dialog on this computer (install zenity or kdialog, '
                        'or Python\'s tkinter); type the path instead'
                    ),
                    501,
                )
            if not p:
                return self.json(dict(ok=False, cancelled=True))
        else:
            p = q.get('root')
        if not isinstance(p, str) or not p or '\0' in p:
            return self.json(dict(error='no folder given'), 400)
        p = os.path.expanduser(p.strip())
        if not os.path.isabs(p):
            return self.json(dict(error='the folder must be an absolute path'), 400)
        if mounts.camera_mount(p):
            return self.json(dict(error=mounts.CAMERA_MOUNT_MSG), 400)
        if not os.path.isdir(p):
            return self.json(dict(error=f'not a folder: {p}'), 404)
        rp = os.path.realpath(p)
        with CULL.lock:
            if rp not in CULL.src_roots:
                CULL.src_roots.append(rp)
        ap = STORE.add_root(p)
        with CONFIG_LOCK:
            c = load_config()
            old = c.get('roots_recent') if isinstance(c.get('roots_recent'), list) else []
            c['roots_recent'] = [ap] + [r for r in old if r != ap][: RECENT_ROOTS - 1]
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
                    return self.json(
                        dict(error='new copy folders can be chosen only from a browser on the viewer\'s computer'), 403
                    )
            if path == '/api/cull/pick':
                if not PICK_LOCK.acquire(blocking=False):
                    return self.json(dict(error='a folder dialog is already open'), 409)
                try:
                    start = q.get('start') if isinstance(q.get('start'), str) and os.path.isabs(q['start']) else None
                    p = pick_folder(start or os.path.dirname(CULL.last() or '') or None)
                finally:
                    PICK_LOCK.release()
                if p is None:
                    return self.json(
                        dict(
                            error='no folder dialog on this computer (install zenity or kdialog, '
                            'or Python\'s tkinter); type the path instead'
                        ),
                        501,
                    )
                return self.json(dict(ok=bool(p), cancelled=not p, path=p or None))
            src = q.get('path')
            ap = (
                os.path.abspath(src)
                if isinstance(src, str) and src and '\0' not in src and os.path.isabs(src)
                else None
            )
            d = STORE.allowed(os.path.dirname(ap), want_dir=True) if ap else None
            st = STORE.loaded(d) if d else None
            # only a frame of a folder the viewer has loaded, matched exactly against its file list
            if not st or ap not in st['paths']:
                return self.json(dict(error='path is not a frame of a loaded folder'), 403)
            near = q.get('near') if isinstance(q.get('near'), str) else None
            return self.json(
                dict(
                    CULL.copy(ap, q.get('dest'), bool(q.get('new')), near, bool(q.get('last')), bool(q.get('rename'))),
                    ok=True,
                )
            )
        except CullError as e:
            return self.json(dict(error=str(e), suggest=e.suggest) if e.suggest else dict(error=str(e)), e.code)
        except OSError as e:
            traceback.print_exc()
            return self.json(dict(error=f'{type(e).__name__}: {e}'), 500)

    def get_cull_batch_status(self, q):
        """GET /api/cull/batch/status?id=...: the progress of a bulk copy -> {id, n, done, copied, skipped, conflict,
        failed, running, errors}"""
        st = CULL.batch_status(q.get('id'))
        if st is None:
            return self.json(dict(error='no such batch'), 404)
        return self.json(st)

    def post_cull_batch(self, path):
        """POST /api/cull/batch {files: [paths], dest}: copy the frames of loaded folders into folder dest on a
        background thread (the rules of Cull.copy: copy only, never overwrite, one new folder level; rename: a name
        clash goes in under a numbered name) -> {id, n}; POST /api/cull/batch/cancel {id}: stop after the file being copied"""
        n = self.clen(4 * 1024 * 1024)
        if n is None:
            return
        try:
            q = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self.json(dict(error='bad JSON'), 400)
        if not isinstance(q, dict):
            return self.json(dict(error='bad JSON'), 400)
        try:
            if path == '/api/cull/batch/cancel':
                st = CULL.batch_cancel(q.get('id'))
                if st is None:
                    return self.json(dict(error='no such batch'), 404)
                return self.json(st)
            files, dest = q.get('files'), q.get('dest')
            if not isinstance(files, list) or not files or len(files) > CULL_BATCH_MAX:
                return self.json(dict(error=f'files must be a list of 1 to {CULL_BATCH_MAX} paths'), 400)
            if not isinstance(dest, str) or not dest.strip() or '\0' in dest:
                return self.json(dict(error='no folder given'), 400)
            if dest not in CULL.recent and not self.local():
                # a folder outside the list can be anywhere on this computer: only its own browser may name one
                return self.json(
                    dict(error='new copy folders can be chosen only from a browser on the viewer\'s computer'), 403
                )
            good, bad = [], []
            for src in files:
                ap = (
                    os.path.abspath(src)
                    if isinstance(src, str) and src and '\0' not in src and os.path.isabs(src)
                    else None
                )
                d = STORE.allowed(os.path.dirname(ap), want_dir=True) if ap else None
                st = STORE.loaded(d) if d else None
                if st and ap in st['paths']:  # only a frame of a folder the viewer has loaded
                    good.append(ap)
                else:
                    bad.append(f'{src if isinstance(src, str) else "?"}: not a frame of a loaded folder')
            if not good:
                return self.json(dict(error='no file is a frame of a loaded folder'), 403)
            return self.json(CULL.batch_start(good, bad, dest, bool(q.get('rename'))))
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


def main():
    global STORE, RATES, CULL, PAIRS
    warnings.filterwarnings('ignore', category=RuntimeWarning)
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument(
        'roots',
        nargs='*',
        help='folders to browse (read-only); default: the last '
        f'{RECENT_ROOTS} folders opened with "Open folder…" (the page asks for one when there are none)',
    )
    ap.add_argument('--host', help='bind address (default 0.0.0.0 = whole LAN when ROOT is given, else 127.0.0.1)')
    ap.add_argument('--port', type=int, default=8052)
    ap.add_argument(
        '--ratings',
        default=RATINGS_PATH_DEFAULT,
        help='CSV the user\'s frame ratings are appended to (default %(default)s)',
    )
    ap.add_argument(
        '-j',
        type=int,
        default=None,
        help='analysis worker processes (default: the Settings choice in <state-dir>/workers.json, else usable CPUs - 2); '
        'given, it wins over the setting',
    )
    ap.add_argument(
        '--det-mode',
        choices=af_field.DET_MODES,
        help="subject detector: 'exact' (fp32) or 'fast' "
        "(ncnn fp16 on the GPU, else the INT8 model on the CPU); saved in config.json, "
        "default fast (env MAGPIE_DET_MODE overrides the saved value)",
    )
    ap.add_argument(
        '--box-backend',
        help='box features: auto or cpp (the C++ sharpness library, required); python and numpy were removed '
        'and mean cpp with a warning; env MAGPIE_BOX_BACKEND',
    )
    ap.add_argument(
        '--detector',
        choices=af_field.DETECTOR,
        help='subject networks: on (default, when ncnn or onnxruntime and the model are there) or off '
        '(the subject selection T then tracks with the Template Tracker and a box only); env '
        'MAGPIE_DETECTOR, MAGPIE_SUBJECT=0 also turns it off',
    )
    ap.add_argument(
        '--state-dir',
        default=CACHE_DIR,
        help='folder for the viewer\'s cache, config, culls, tracks '
        'and ratings (default %(default)s); tests use a scratch folder',
    )
    ap.add_argument(
        '--owner',
        default=viewer_registry.default_owner(),
        help='who started this viewer: user (default, env MAGPIE_VIEWER_OWNER), agent or agent:<session>; '
        'recorded in the registry so tools/viewers.py can stop only an owner\'s viewers',
    )
    a = ap.parse_args()
    for r in a.roots:
        if mounts.camera_mount(r):
            sys.exit(f'error: {r}: {mounts.CAMERA_MOUNT_MSG}')
        if not os.path.isdir(r):
            sys.exit(f'not a folder: {r}')
    if os.path.abspath(a.state_dir) != os.path.abspath(CACHE_DIR):
        set_state_dir(os.path.abspath(a.state_dir))
        if a.ratings == RATINGS_PATH_DEFAULT:
            a.ratings = RATINGS_PATH
    os.environ.setdefault('MAGPIE_ORF_CACHE', os.path.join(CACHE_DIR, 'orf'))  # developed ORF images (field/orf.py)
    cfg = load_config()
    sessionlog.start(
        CACHE_DIR,
        args=dict(
            roots=a.roots, host=a.host, port=a.port, j=a.j, owner=a.owner, detector=a.detector, det_mode=a.det_mode
        ),
        versions=dict(
            CACHE_V=af_field.CACHE_V,
            MODEL_V=merged.MODEL_V,
            SCORE_V=pairscore.SCORE_V,
            GATE_V=rawgate.GATE_V,
            SM_V=subject_cpu.SM_V,
        ),
    )
    if orf.source_note():
        print(orf.source_note(), flush=True)
    roots = list(a.roots)
    if not roots:
        # the folders picked recently; one that is gone (an unmounted drive) is dropped; with none left, the
        # page asks for a folder
        rec = cfg.get('roots_recent') if isinstance(cfg.get('roots_recent'), list) else []
        dropped = [r for r in rec if isinstance(r, str) and mounts.camera_mount(r)]
        for r in dropped:
            print(f'recent folder dropped, it is a camera mount (PTP/MTP): {r}', flush=True)
        if dropped:
            rec = [r for r in rec if r not in dropped]
            update_config(roots_recent=rec)
        roots = [r for r in rec[:RECENT_ROOTS] if isinstance(r, str) and os.path.isabs(r) and os.path.isdir(r)]
        if a.host is None:
            a.host = '127.0.0.1'  # folders picked in the page are not served to the LAN by default
    roots = list(dict.fromkeys(os.path.abspath(r) for r in roots))
    roots = [r for r in roots if not any(s != r and inside(r, s) for s in roots)]  # no root inside another
    if a.host is None:
        a.host = '0.0.0.0'
    mode = a.det_mode or os.environ.get('MAGPIE_DET_MODE') or cfg.get('det_mode') or 'fast'
    forced = {
        k: f'{v}={os.environ[v]}'
        for k, v, cli in (('det_mode', 'MAGPIE_DET_MODE', a.det_mode),)
        if os.environ.get(v) and not cli
    }  # the environment wins over the saved setting (not over the CLI)
    if mode not in af_field.DET_MODES:
        sys.exit(f'unknown detector mode {mode!r} (one of {", ".join(af_field.DET_MODES)})')
    if a.det_mode and cfg.get('det_mode') != a.det_mode:
        cfg = dict(cfg, det_mode=a.det_mode)
        save_config(cfg)
    box = boxbackend.require(a.box_backend, cfg.get('box_backend'))  # exits when libsharp is missing
    fastmeta.require()  # exits when crxfast (the CR3 metadata reader and decoder) is missing
    if 'box_backend' in cfg:  # the setting is gone (a saved python / numpy warned above and meant cpp)
        cfg = {k: v for k, v in cfg.items() if k != 'box_backend'}
        save_config(cfg)
    try:
        det_on, det_why = af_field.detector_setting(a.detector)
    except ValueError as e:
        sys.exit(str(e))
    print(boxbackend.describe(box), file=sys.stderr)
    if framenoise.available():
        print(f'frame noise: {framenoise.SYM} found (per-frame RAW noise slope)', file=sys.stderr)
    else:
        print(f'frame noise: RAW readings off ({framenoise.reason})', file=sys.stderr)
    # the detector mode reaches field/subject and field/det_backend (fp16 / INT8 in fast mode) through the
    # environment, also in the GPU session's child process (det_backend.serve_in_process)
    os.environ['MAGPIE_DET_MODE'] = mode
    engines.apply_env(load_config())  # detector model, backend, provider and thread settings (field/engines.py)
    det_off = ''
    nn_on = cfg.get('neural_networks', True) is not False  # the Neural networks setting, default on
    if not det_on:
        os.environ['MAGPIE_SUBJECT'] = '0'
        det_off = 'disabled'
        print(f'subject networks: off ({det_why}): T tracks with the Template Tracker and a box', file=sys.stderr)
    elif not nn_on:
        print(
            'subject networks: off (Neural networks off in the settings): T tracks with the Template Tracker and a box',
            file=sys.stderr,
        )
    elif not subject.installed():
        det_off = 'unavailable'
        print(
            'subject networks: no onnxruntime / ncnn or no model file in this Python (see docs/getting-started/'
            'INSTALL.md): T tracks with the Template Tracker and a box',
            file=sys.stderr,
        )
    else:
        print(f'subject networks: on demand ({mode}), opened at the first subject selection', file=sys.stderr)
    # the ncnn binding holds the GIL during inference: the GPU session runs in a child process, so this process's
    # HTTP and measuring threads keep running while a frame is on the GPU (field/det_backend.serve_in_process)
    det_backend.serve_child = True
    PAIRS = pairs.Manager(CACHE_DIR)
    STORE = Store(
        roots,
        a.j if a.j is not None else max(1, cpus.usable() - 2),
        mode,
        box,
        det_off,
        nn_on,
        det_why if not det_on else '',
        jobs_forced=a.j is not None,
    )
    STORE.eng_forced = forced
    RATES = Ratings(os.path.abspath(a.ratings))
    cfg = load_config()
    CULL = Cull(
        CULLS_PATH,
        STORE.roots,
        cfg.get('cull_recent') if isinstance(cfg.get('cull_recent'), list) else None,
        cfg.get('cull_root'),
    )
    last = CULL.last()
    print(
        f"copy folders (C): {len(CULL.recent)} in the list, last used: {last or 'none yet'}"
        f"{'  (NOT FOUND: drive not mounted?)' if last and not os.path.isdir(last) else ''}",
        file=sys.stderr,
    )
    srv = ThreadingHTTPServer((a.host, a.port), H)
    srv.daemon_threads = True
    OWNER[0] = a.owner
    viewer_registry.register(a.port, a.host, a.owner, a.state_dir, STORE.roots)
    host = lan_ip() if a.host in ('0.0.0.0', '') else a.host
    print(
        f'Magpie: http://{host}:{a.port}/   (owner: {a.owner}; roots: {", ".join(STORE.roots) or "none yet, pick one in the page"})',
        file=sys.stderr,
    )
    if a.host in ('0.0.0.0', ''):
        print('note: bound to all interfaces, the files under the roots are readable from the LAN', file=sys.stderr)

    stopping = []

    def on_stop(signum, _frame):
        """SIGINT, SIGTERM (Windows: SIGBREAK) stop the viewer: the first leaves serve_forever by an exception
        raised in the main thread; the second exits at once, without cleanup"""
        if stopping:
            os._exit(130)
        stopping.append(signum)
        raise KeyboardInterrupt

    # set explicitly: a viewer started from a background job of a non-interactive shell inherits SIGINT as
    # ignored, and Python then leaves it ignored (kill -INT did nothing)
    for name in ('SIGINT', 'SIGTERM', 'SIGBREAK'):
        if hasattr(signal, name):
            try:
                signal.signal(getattr(signal, name), on_stop)
            except (OSError, ValueError):
                pass
    try:
        srv.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        # backstop: a non-daemon thread (an executor of a running job) or a slow interpreter teardown (the GPU
        # libraries) must not hold the exit for long
        killer = threading.Timer(3.0, os._exit, (1,))
        killer.daemon = True
        killer.start()
        print('stopping', file=sys.stderr, flush=True)
        sessionlog.event('stop')
        try:
            STORE.close()
            srv.server_close()
        finally:
            import atexit

            atexit._run_exitfuncs()  # the registry file, the exiftool children, the det socket folder
            sys.stderr.flush()
            os._exit(0 if stopping else 1)  # an error out of serve_forever still exits 1


if __name__ == '__main__':
    main()
