#!/usr/bin/env python3
"""Browser CR3 viewer with the Canon AF overlay (FastStone-style).

    python3 af_viewer.py ROOT [ROOT ...] [--port 8052] [--host 0.0.0.0] [-j N]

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

The server binds to 0.0.0.0 by default, which makes the files under the roots
readable from the whole LAN. Use --host 127.0.0.1 to keep it local.
"""
import argparse, csv, glob, hashlib, io, json, math, os, socket, struct, sys, threading, time, traceback, warnings
from collections import OrderedDict
from concurrent.futures import ProcessPoolExecutor
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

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
    for c in ('fa_tile75', 'fa_tiles', 'fa_hf', 'fa_ob', 'fa_obn', 'fa_s_bb', 'fa_s_bbn', 'fa_s_cov'):
        if c not in df:
            df[c] = np.nan
    iso = pd.to_numeric(df.get('iso'), errors='coerce')
    num = lambda c: pd.to_numeric(df[c], errors='coerce')
    pb = [focus_abs.classify(t, n, h, i, ob, 0 if np.isnan(obn) else obn, sbb, sbn, scov)
          if m == 'single' and np.isfinite(h if h is not None else np.nan) else (np.nan, 'nodata')
          for t, n, h, i, ob, obn, sbb, sbn, scov, m in zip(
              num('fa_tile75'), num('fa_tiles'), num('fa_hf'), iso, num('fa_ob'), num('fa_obn'),
              num('fa_s_bb'), num('fa_s_bbn'), num('fa_s_cov'), df.af_mode)]
    df['fa_p'] = [p for p, _ in pb]
    df['fa_band'] = [b for _, b in pb]


class Ratings:
    """the user's per-frame ratings from the viewer: append-only CSV, last row per path wins"""

    def __init__(self, path):
        self.path, self.lock, self.cur = path, threading.Lock(), {}
        if os.path.exists(path):
            with open(path, newline='') as f:
                rd = csv.DictReader(f)
                rows = list(rd)
            for r in rows:
                self.cur[r['path']] = r
            if rd.fieldnames != RATE_COLS:          # columns added since the file was started: rewrite with the new header
                with open(path, 'w', newline='') as f:
                    w = csv.DictWriter(f, fieldnames=RATE_COLS, extrasaction='ignore', restval='')
                    w.writeheader()
                    w.writerows(rows)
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
                w = csv.DictWriter(f, fieldnames=RATE_COLS)
                if new:
                    w.writeheader()
                w.writerow(row)
            self.cur[path] = {k: str(v) for k, v in row.items()}
        return row


def read_head(path):
    """CR3 header bytes up to mdat (the part af_bird.read_cr3 returns as head), without the full JPEG"""
    fd = os.open(path, os.O_RDONLY)
    try:
        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_RANDOM)
        head = os.pread(fd, 768 * 1024, 0)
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
                head += os.pread(fd, pos + 64 * 1024 - len(head), len(head))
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


    def do_POST(self):
        try:
            if urlparse(self.path).path != '/api/rate':
                return self.send(404, 'not found', 'text/plain')
            n = int(self.headers.get('Content-Length') or 0)
            if n > 4096:
                return self.send(413, 'too large', 'text/plain')
            q = json.loads(self.rfile.read(n) or b'{}')
            p = STORE.allowed(q.get('p'))
            rating = q.get('rating') or ''
            if not p or (rating and rating not in RATINGS):
                return self.json(dict(error='bad path or rating'), 400)
            st = STORE.folders.get(os.path.dirname(p))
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
    global STORE, RATES
    warnings.filterwarnings('ignore', category=RuntimeWarning)
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('roots', nargs='+', help='folders to browse (read-only)')
    ap.add_argument('--host', default='0.0.0.0', help='bind address (default %(default)s = whole LAN)')
    ap.add_argument('--port', type=int, default=8052)
    ap.add_argument('--ratings', default=RATINGS_PATH, help='CSV the user\'s frame ratings are appended to (default %(default)s)')
    ap.add_argument('-j', type=int, default=max(1, (os.cpu_count() or 2) - 2), help='analysis worker processes')
    a = ap.parse_args()
    for r in a.roots:
        if not os.path.isdir(r):
            sys.exit(f'not a folder: {r}')
    STORE = Store(a.roots, a.j)
    RATES = Ratings(os.path.abspath(a.ratings))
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
