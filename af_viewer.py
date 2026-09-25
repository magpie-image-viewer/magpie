#!/usr/bin/env python3
"""Browser CR3 viewer with the Canon AF overlay (FastStone-style).

    python3 af_viewer.py ROOT [ROOT ...] [--port 8052] [--host 0.0.0.0] [-j N] [--cull-root DIR]

Serves a static page plus a small JSON API on the given host/port and prints
the URL to open. Only CR3 / JPG files under the given roots are served; raw
files are only read, never written or renamed.

Per folder, every file goes through field/frame.analyse (AF boxes, in-focus
points, focus distance, settings, edge sharpness in the box) in a process
pool, then field/burst.analyse groups the frames into bursts and scores them
(es_rel, verdict, frozen box, head/body, focus-distance lag). Results are
cached: all field/*/cache.json files are read as seeds (same key format as
af_field.py, read-only), new rows go to field/_viewer/cache.json.

The focus rating is the band of field/focus_abs.py (sharp / likely / unsure /
soft / noedge, and wrongpart = missed focus target: sharp detail in the box but
the bird's outline is soft): an absolute, noise-robust score of the tracked bird
in the AF box, fitted on the user's own blind ratings of park1 frames, with no
burst reference. Cached rows are rescored from their stored features (fa_tile75,
fa_tiles, fa_hf, fa_ob, fa_obn, iso) on every folder load, so a refit of the
coefficients only needs a restart. The old burst-relative es_rel is still computed and shown in
the AF panel for comparison.

Feedback: the user rates frames in the viewer (keys 1-6: sharp / slightly soft /
soft / motion blur / no bird / wrong part sharp). POST /api/rate appends one row per rating to
--ratings (default field/_viewer/ratings_user.csv, last row per file wins, an
empty rating clears) with a snapshot of the frame's features and band and
whether the scores were visible when rating; GET /api/ratings?d=DIR returns the
folder's current ratings. analysis-scripts/focus_abs/refit.py reads that file.

Culling (FastStone-style): key C opens a folder dialog, a second C copies the current frame into the chosen
subfolder of the cull root (--cull-root, saved in field/_viewer/config.json). Only copies: never a move, never an
overwrite; every attempt is appended to field/_viewer/culls.csv.

The server binds to 0.0.0.0 by default, which makes the files under the roots
readable from the whole LAN. Use --host 127.0.0.1 to keep it local.
"""
import argparse, csv, glob, hashlib, io, json, math, os, socket, struct, sys, threading, time, traceback, warnings
from collections import OrderedDict
from concurrent.futures import ProcessPoolExecutor
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
import re, shutil
from pathlib import Path, PureWindowsPath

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
from core import af_bird                                   # noqa: E402
import af_field                                  # noqa: E402
from field import burst as B, focus_abs, frame, tjdec       # noqa: E402

EXT = ('.cr3', '.jpg', '.jpeg')
CACHE_DIR = os.path.join(HERE, 'field', '_viewer')
CACHE_PATH = os.path.join(CACHE_DIR, 'cache.json')
STATIC = os.path.join(HERE, 'viewer')
DESC_KEYS = ('gdesc', 'bdesc')
RATINGS_PATH = os.path.join(CACHE_DIR, 'ratings_user.csv')
RATINGS = ('sharp', 'slight', 'soft', 'motion', 'nobird', 'wrongpart')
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
              'ContinuousDrive']
SUBJ_COLS = ['subj_box', *focus_abs.SUBJECT_KEYS]   # subject context (field/subject.py), NaN without the detector
RATE_COLS += SUBJ_COLS
FRAME_COLS += SUBJ_COLS
BURST_COLS = ['burst', 'first_file', 'last_file', 'start', 'n', 'dur_ms', 'fps', 'servo', 'case', 'ts', 'ad', 'area',
              'subject', 'eye', 'drive', 'shutter', 'lens', 'fl', 'fnum', 'exp_s', 'iso', 'floor', 'es_ref',
              'ref_scope', 'single', 'head_share', 'sharp', 'sharp_of_tracked', 'band_sharp', 'band_likely', 'band_wrong', 'soft', 'motion', 'bg', 'lost',
              'first_lost_ms', 'first_drop_ms', 'frozen', 'first_frozen_ms', 'jumps', 'kind_flips',
              'kind_flips_per_s', 'fd_start_m', 'fd_end_m', 'fd_slope_mm_s', 'fd_rev', 'dof_mm', 'smear_med_px',
              'mb_med', 'ref_vs_folder', 'ref_low']

# culling (FastStone-style "C C" copy): copies of loaded frames into subfolders of the cull root
CONFIG_PATH = os.path.join(CACHE_DIR, 'config.json')
CULLS_PATH = os.path.join(CACHE_DIR, 'culls.csv')
CULL_COLS = ['time', 'path', 'dest', 'status']
CULL_MARGIN = 256 * 1024 * 1024         # free space kept on the destination drive after a copy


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
    """p_sharp and band from the stored focus_abs features with the current coefficients"""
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
    df['fa_p'] = [p for p, _ in pb]
    df['fa_band'] = [b for _, b in pb]


class Ratings:
    """the user's per-frame ratings from the viewer: append-only CSV, last row per path wins"""

    def __init__(self, path):
        self.path, self.lock, self.cur, self.cols = path, threading.Lock(), {}, RATE_COLS
        if os.path.exists(path):
            with open(path, newline='') as f:
                rd = csv.DictReader(f)
                rows = list(rd)
            for r in rows:
                self.cur[r['path']] = r
            if rd.fieldnames != RATE_COLS:          # columns added since the file was started: rewrite with the new header
                # columns no longer in RATE_COLS are kept at the end (never drop rated data), and the rewrite goes
                # through a temporary file so a crash cannot leave a half-written ratings file
                extra = [c for c in rd.fieldnames or [] if c not in RATE_COLS]
                self.cols = RATE_COLS + extra
                tmp = path + '.tmp'
                with open(tmp, 'w', newline='') as f:
                    w = csv.DictWriter(f, fieldnames=self.cols, restval='')
                    w.writeheader()
                    w.writerows(rows)
                os.replace(tmp, path)
        print(f'ratings: {sum(1 for r in self.cur.values() if r["rating"])} frames rated in {path}', file=sys.stderr)

    def folder(self, d):
        with self.lock:
            return {os.path.basename(p): dict(rating=r['rating'], t=r['t'], shown=r['shown'])
                    for p, r in self.cur.items() if os.path.dirname(p) == d and r['rating']}

    def add(self, path, rating, shown, fr):
        fr = fr or {}
        row = dict(t=time.strftime('%Y-%m-%d %H:%M:%S'), path=path, dir=os.path.basename(os.path.dirname(path)),
                   file=os.path.basename(path), rating=rating, shown=int(bool(shown)), model=focus_abs.MODEL_V,
                   **{k: '' if fr.get(k) is None else fr.get(k) for k in RATE_COLS
                      if k not in ('t', 'path', 'dir', 'file', 'rating', 'shown', 'model')})
        with self.lock:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            new = not os.path.exists(self.path)
            with open(self.path, 'a', newline='') as f:
                w = csv.DictWriter(f, fieldnames=self.cols, restval='')
                if new:
                    w.writeheader()
                w.writerow(row)
            self.cur[path] = {k: str(v) for k, v in row.items()}
        return row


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
    """FastStone-style culling: copies (never moves) loaded frames into subfolders of the cull root.

    The cull root must exist (it is never created, so an unmounted drive cannot silently turn into a folder on
    the system disk); only single-component subfolders are created inside it. Files are never overwritten and
    the source files are only read. Every copy attempt is appended to culls.csv (time, path, dest, status)."""

    def __init__(self, root, csv_path, src_roots):
        self.root = Path(root) if root else None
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

    def check_root(self, p):
        """-> resolved Path of a usable cull root, else CullError"""
        if not p or '\0' in str(p) or not Path(p).is_absolute():
            raise CullError(400, 'the cull root must be an absolute path')
        rp = Path(os.path.realpath(p))
        if not rp.is_dir():
            raise CullError(404, f'cull root not found: {p} (drive not mounted?)')
        if any(inside(rp, r) for r in self.src_roots):
            raise CullError(403, 'the cull root must not lie inside a folder the viewer browses (raws are read-only)')
        return rp

    def info(self):
        out = dict(root=str(self.root) if self.root else None, exists=False, free=None)
        if self.root and self.root.is_dir():
            out.update(exists=True, free=shutil.disk_usage(self.root).free)
        return out

    def set_root(self, p):
        with self.lock:
            if self.root:
                raise CullError(409, 'a cull root is already set; restart the server with --cull-root to change it')
            self.root = self.check_root(p)
            c = load_config()
            c['cull_root'] = str(self.root)
            save_config(c)
        return self.info()

    def folders(self):
        if not self.root:
            raise CullError(503, 'no cull root set')
        root = self.check_root(self.root)
        subs = []
        for e in os.scandir(root):
            if e.name.startswith('.') or not e.is_dir():
                continue
            rp = os.path.realpath(e.path)
            if not inside(rp, root) or rp == str(root):
                continue
            n = sum(1 for x in os.scandir(e.path) if x.is_file())
            subs.append(dict(name=e.name, n=n, used=self.used.get(rp, ''), mtime=e.stat().st_mtime))
        # most recently used by the viewer first (culls.csv), then the others by modification time
        subs.sort(key=lambda s: (s['used'], s['mtime']), reverse=True)
        last = next((s['name'] for s in subs if s['used']), None)
        return dict(self.info(), folders=subs, last=last)

    def dest_dir(self, dest, new):
        root = self.check_root(self.root) if self.root else None
        if root is None:
            raise CullError(503, 'no cull root set')
        if new and isinstance(dest, str) and dest and safe_name(dest) != dest:
            raise CullError(400, 'new folder name must be one plain name (no / \\ : * ? " < > |, no leading dot)')
        if not isinstance(dest, str) or not dest or '\0' in dest or Path(dest).is_absolute() \
                or PureWindowsPath(dest).is_absolute() or PureWindowsPath(dest).drive:
            raise CullError(400, 'dest must be a folder name inside the cull root')
        if new:
            if safe_name(dest) != dest:
                raise CullError(400, 'new folder name must be one plain name (no / \\ : * ? " < > |, no leading dot)')
        elif dest in ('.', '..') or '/' in dest or '\\' in dest:
            raise CullError(400, 'dest must be a folder name inside the cull root')
        d = root / dest
        rp = Path(os.path.realpath(d))
        if not inside(rp, root) or rp == root:
            raise CullError(403, 'dest resolves outside the cull root')
        if any(inside(rp, r) for r in self.src_roots):
            raise CullError(403, 'dest lies inside a folder the viewer browses (raws are read-only)')
        if not rp.is_dir():
            if not new:
                raise CullError(404, f'no folder {dest} in the cull root')
            d.mkdir()                       # one level only; the root itself must already exist
            rp = Path(os.path.realpath(d))
        return rp

    def copy(self, src, dest, new):
        with self.lock:
            dd = self.dest_dir(dest, new)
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


def read_head(path):
    """CR3 header bytes up to mdat (the part af_bird.read_cr3 returns as head), without the full JPEG"""
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_BINARY', 0))   # O_BINARY: Windows only
    try:
        if hasattr(os, 'posix_fadvise'):                          # not on Windows
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_RANDOM)
        head = af_bird._pread(fd, 768 * 1024, 0)                  # lseek + read where os.pread is missing
        pos = 0
        while pos + 16 <= len(head):
            size, typ = struct.unpack_from('>I4s', head, pos)
            if size == 1:
                size = struct.unpack_from('>Q', head, pos + 8)[0]
            if typ == b'mdat':
                return head[:pos]
            if size < 8:
                break
            pos += size
            if pos + 16 > len(head):
                head += af_bird._pread(fd, pos + 64 * 1024 - len(head), len(head))
        return head
    finally:
        os.close(fd)


def preview_bytes(path):
    """-> ~1620x1080 JPEG (CR3 PRVW box, or a reduced in-camera JPEG)"""
    if path.lower().endswith('.cr3'):
        p = frame._prvw(read_head(path))
        if p is not None:
            return p
        _, jpg = af_bird.read_cr3(path)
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
        return af_bird.read_cr3(path)[1]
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
    """cache of frame.analyse rows + per-folder burst analysis"""

    def __init__(self, roots, jobs):
        # lexical (abspath) roots: the cache keys use abspath, and symlinks placed inside a root are followed
        self.roots = list(dict.fromkeys(os.path.abspath(r) for r in roots))
        self.jobs = jobs
        self.lock = threading.RLock()
        self.cache = {}
        self.own = {}                       # rows computed by the viewer (saved to CACHE_PATH)
        self.folders = {}                   # dir -> state dict
        self.pool = None
        self.save_lock = threading.Lock()
        t0 = time.time()
        seeds = sorted(glob.glob(os.path.join(HERE, 'field', '*', 'cache.json')))
        for s in seeds:
            try:
                c = json.load(open(s))
            except (OSError, ValueError) as e:
                print(f'skip seed {s}: {e}', file=sys.stderr)
                continue
            for k, r in c.items():
                if any(k.startswith(f'{af_field.CACHE_V}:{root}') for root in self.roots):
                    self.cache[k] = compact(r)
                    if s == CACHE_PATH:
                        self.own[k] = r
        print(f'cache: {len(self.cache)} rows under the roots from {len(seeds)} files '
              f'({time.time() - t0:.1f} s)', file=sys.stderr)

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

    def tree(self):
        out = []
        for root in self.roots:
            for d, subs, files in os.walk(root, followlinks=False):
                subs[:] = sorted(s for s in subs if not s.startswith('.'))
                n = len(frame_files(d, files))
                out.append(dict(path=d, rel=os.path.relpath(d, os.path.dirname(root)),
                                depth=os.path.relpath(d, root).count(os.sep) + (d != root), n=n))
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
            st = dict(state='running', paths=paths, sigs=None, done=0, total=len(paths), t0=time.time(),
                      frames=None, bursts=None, err=None, analysed=0)
            self.folders[d] = st
        threading.Thread(target=self._run, args=(d, st), daemon=True).start()
        return st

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

    def _run(self, d, st):
        try:
            sigs = self.sigs(st['paths'])
            todo = [(p, s) for p, s in zip(st['paths'], sigs) if s not in self.cache]
            st['done'] = len(st['paths']) - len(todo)
            if todo:
                with self.lock:
                    if self.pool is None:
                        self.pool = ProcessPoolExecutor(self.jobs, initializer=af_field._init, initargs=(None,))
                    pool = self.pool
                for (p, s), r in zip(todo, pool.map(af_field._work, [p for p, _ in todo], chunksize=2)):
                    with self.lock:
                        self.cache[s] = compact(r)
                        self.own[s] = r
                    st['done'] += 1
                    st['analysed'] += 1
                self.save()
            rows = [self.cache[s] for s in sigs]
            good = [r for r in rows if 'error' not in r]
            errs = {r['file']: r['error'] for r in rows if 'error' in r}
            st['frames'], st['bursts'] = self.score(good, errs)
            st['sigs'] = sigs
            st['state'] = 'done'
            st['secs'] = round(time.time() - st['t0'], 1)
            print(f"{d}: {len(rows)} files, {st['analysed']} analysed, {len(errs)} errors, {st['secs']} s",
                  file=sys.stderr)
        except Exception as e:
            traceback.print_exc()
            st['state'], st['err'] = 'error', f'{type(e).__name__}: {e}'

    def score(self, rows, errs):
        if not rows:
            return [dict(file=f, error=e) for f, e in errs.items()], []
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            df = pd.DataFrame(rows)
            rescore(df)
            fr = B.analyse(df)
            bu = B.summarise(fr)
        fr['n'] = fr.groupby('burst').file.transform('size')
        # best of burst = highest absolute p_sharp among the frames with a single AF box; 'wrongpart' frames
        # (crisp grass or leaf, soft bird) rank below every other frame
        ok = (fr.af_mode == 'single') & fr.fa_p.notna()
        fr['rank'] = np.nan
        key = fr.fa_p - (fr.band == 'wrongpart')
        fr.loc[ok, 'rank'] = key[ok].groupby(fr.burst[ok]).rank(ascending=False, method='first')
        fr['n_ranked'] = fr.burst.map(fr[ok].groupby('burst').size()).fillna(0)
        best = fr[fr['rank'] == 1].set_index('burst').file
        frames = []
        for r in fr[[c for c in FRAME_COLS if c in fr.columns] + ['n', 'rank', 'n_ranked']].to_dict('records'):
            frames.append(clean(r))
        frames += [dict(file=f, error=e) for f, e in errs.items()]
        bursts = []
        for b in bu[[c for c in BURST_COLS if c in bu.columns]].to_dict('records'):
            b = clean(b)
            b['best'] = best.get(b['burst'])
            bursts.append(b)
        return frames, bursts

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
THUMBS = LRU(6000)
PRVWS = LRU(300)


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
                return self.json(dict(roots=STORE.roots, dirs=STORE.tree()))
            if u.path in ('/api/folder', '/api/status'):
                d = STORE.allowed(q.get('d'), want_dir=True)
                if not d:
                    return self.json(dict(error='not under a root'), 403)
                st = STORE.folder(d) if u.path == '/api/folder' else STORE.folders.get(d) or STORE.folder(d)
                out = dict(dir=d, state=st['state'], done=st['done'], total=st['total'], err=st['err'],
                           files=[os.path.basename(p) for p in st['paths']])
                if u.path == '/api/folder' and st['state'] == 'done':
                    out.update(frames=st['frames'], bursts=st['bursts'])
                return self.json(out)
            if u.path == '/api/ratings':
                d = STORE.allowed(q.get('d'), want_dir=True)
                if not d:
                    return self.json(dict(error='not under a root'), 403)
                return self.json(RATES.folder(d))
            if u.path == '/api/cull/folders':
                ci = CULL.info()
                if not ci['exists']:                # not configured or not mounted: a state for the dialog to show
                    return self.json(dict(ci, folders=[], last=None))
                try:
                    return self.json(CULL.folders())
                except CullError as e:
                    return self.json(dict(ci, error=str(e), folders=[], last=None), e.code)
            if u.path == '/api/culls':
                d = STORE.allowed(q.get('d'), want_dir=True) if q.get('d') else None
                if q.get('d') and not d:
                    return self.json(dict(error='not under a root'), 403)
                return self.json(dict(CULL.info(), files=CULL.culls(d)))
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
            if urlparse(self.path).path in ('/api/cull', '/api/cull/root'):
                return self.post_cull(urlparse(self.path).path)
            if urlparse(self.path).path != '/api/rate':
                return self.send(404, 'not found', 'text/plain')
            n = int(self.headers.get('Content-Length') or 0)
            if n > 4096:
                return self.send(413, 'too large', 'text/plain')
            try:
                q = json.loads(self.rfile.read(n) or b'{}')
            except ValueError:
                return self.json(dict(error='bad JSON'), 400)
            if not isinstance(q, dict):
                return self.json(dict(error='bad JSON'), 400)
            p = STORE.allowed(q.get('p'))
            rating = q.get('rating') or ''
            if not p or (rating and rating not in RATINGS):
                return self.json(dict(error='bad path or rating'), 400)
            st = STORE.loaded(os.path.dirname(p))
            fr = next((f for f in (st or {}).get('frames') or [] if f.get('file') == os.path.basename(p)), None)
            RATES.add(p, rating, q.get('shown'), fr)
            return self.json(dict(ok=True, file=os.path.basename(p), rating=rating))
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            traceback.print_exc()
            try:
                self.json(dict(error=f'{type(e).__name__}: {e}'), 500)
            except Exception:
                pass

    def post_cull(self, path):
        """POST /api/cull {path, dest, new}: copy one loaded frame into a cull-root subfolder;
        POST /api/cull/root {root}: set the cull root once, when none is configured"""
        n = int(self.headers.get('Content-Length') or 0)
        if n > 8192:
            return self.send(413, 'too large', 'text/plain')
        try:
            q = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self.json(dict(error='bad JSON'), 400)
        if not isinstance(q, dict):
            return self.json(dict(error='bad JSON'), 400)
        try:
            if path == '/api/cull/root':
                return self.json(dict(CULL.set_root(q.get('root')), ok=True))
            src = q.get('path')
            ap = os.path.abspath(src) if isinstance(src, str) and src and '\0' not in src and os.path.isabs(src) else None
            d = STORE.allowed(os.path.dirname(ap), want_dir=True) if ap else None
            st = STORE.loaded(d) if d else None
            # only a frame of a folder the viewer has loaded, matched exactly against its file list
            if not st or ap not in st['paths']:
                return self.json(dict(error='path is not a frame of a loaded folder'), 403)
            return self.json(dict(CULL.copy(ap, q.get('dest'), bool(q.get('new'))), ok=True))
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
    global STORE, RATES, CULL
    warnings.filterwarnings('ignore', category=RuntimeWarning)
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('roots', nargs='+', help='folders to browse (read-only)')
    ap.add_argument('--host', default='0.0.0.0', help='bind address (default %(default)s = whole LAN)')
    ap.add_argument('--port', type=int, default=8052)
    ap.add_argument('--ratings', default=RATINGS_PATH, help='CSV the user\'s frame ratings are appended to (default %(default)s)')
    ap.add_argument('--cull-root', help='existing folder the C C copies go into (a subfolder is chosen or created '
                    'inside it); saved in field/_viewer/config.json, so it is needed only once')
    ap.add_argument('-j', type=int, default=max(1, (os.cpu_count() or 2) - 2), help='analysis worker processes')
    a = ap.parse_args()
    for r in a.roots:
        if not os.path.isdir(r):
            sys.exit(f'not a folder: {r}')
    STORE = Store(a.roots, a.j)
    RATES = Ratings(os.path.abspath(a.ratings))
    CULL = Cull(None, CULLS_PATH, STORE.roots)
    try:
        if a.cull_root:
            CULL.set_root(os.path.abspath(a.cull_root))
        elif load_config().get('cull_root'):
            saved = load_config()['cull_root']
            try:
                CULL.root = CULL.check_root(saved)
            except CullError as e:
                if e.code != 404:                   # a drive that is not mounted yet is fine; anything else is not
                    sys.exit(f'cull root saved in {CONFIG_PATH}: {e}')
                CULL.root = Path(saved)
    except CullError as e:
        sys.exit(f'--cull-root: {e}')
    ci = CULL.info()
    print(f"cull root: {ci['root'] or 'not set (use --cull-root PATH)'}"
          f"{'  (NOT FOUND: copies are refused until it exists)' if ci['root'] and not ci['exists'] else ''}",
          file=sys.stderr)
    srv = ThreadingHTTPServer((a.host, a.port), H)
    srv.daemon_threads = True
    host = lan_ip() if a.host in ('0.0.0.0', '') else a.host
    print(f'AF viewer: http://{host}:{a.port}/   (roots: {", ".join(STORE.roots)})', file=sys.stderr)
    if a.host in ('0.0.0.0', ''):
        print('note: bound to all interfaces, the files under the roots are readable from the LAN', file=sys.stderr)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if STORE.pool:
            STORE.pool.shutdown(cancel_futures=True)


if __name__ == '__main__':
    main()
