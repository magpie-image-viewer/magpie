# SPDX-License-Identifier: GPL-3.0-or-later
"""Point and box labeling tool (research, throwaway; not imported by the runtime): label up to three targets (an eye, a
head, a wing tip, a whole bird, any feature) frame by frame through a burst, each as a dot or a box. The labels are
human ground truth for a point-tracker spike and for an evaluation of the Pan Diff motion tracker, because the AF point
is an unreliable seed. The existing Pan Diff tracker (field/motion.py, as the viewer runs it for /api/motion) proposes
the targets; the user confirms, moves or replaces them.

usage: python label_points.py BURSTS_DIR OUT_CSV [--host 127.0.0.1] [--port 8108] [--cache DIR]

BURSTS_DIR holds one sub-folder per burst; each holds the burst's CR3 files (symbolic links are fine). Frames are
ordered by file name. The tool only reads the CR3 files (the embedded full-size JPEG, decoded at 1/2 scale into a
cache folder for the page, at 1/4 grey for the tracker). Reload restores all labels. The page is one inline HTML
string; the keys are listed in its help line.

Targets. Each target (1, 2, 3) is a dot or a box, fixed when it is first placed: a click places a dot, a drag draws a
box. A dot is dragged to move it; a box is dragged by its body to move it and by its corners or edges to resize it.
Panning (1:1 view) is Shift + drag or a right-button drag.

Proposals. Per burst one background thread decodes the 1/4 grey frames and runs motion.track once (no seed, the
library's automatic one; the stored result is reused on the next start), the Pan Diff window result of the whole
burst. Per target the proposals are then computed from the user's items: a box target's proposals are
motion.anchor(r, [], user), the User Anchors being the boxes the user placed or moved (src user); a dot target is
carried by the motion of a box target whose box contains the dot on the dot's nearest user frame (the dot keeps its
relative place inside that box), else by the Pan Diff track of a DOT_BOX px box centred on the dot. An occluded frame
(O) gets no proposal. The page asks for the proposals again 500 ms after every edit and shows the progress on its
status line. T hides the proposals (blind labelling).

CSV. OUT_CSV is rewritten after every change (temp file + rename) with the columns
burst,file,frame_idx,target,kind,x,y,x0,y0,x1,y1,state,src,px,py,px0,py0,px1,py1,ts.
kind is dot (x, y) or box (x0, y0, x1, y1), in full-resolution pixels of the CR3 image as stored (the embedded JPEG is
the full sensor size; no rotation by the Orientation tag is applied), floats with one decimal, clamped to the frame;
pixel i spans [i, i+1), so its centre is i + 0.5. state is vis, or occl (target occluded or out of frame; no
coordinates). src is the provenance of the row: user (placed or moved by the user on this frame), prop_ok (the
proposal was on screen and the user confirmed it: Enter confirms every target's proposal on the frame, Next or Space
the current target's), or prop (a proposal that was on screen when the user moved on, never confirmed). px, py (dot)
or px0..py1 (box) hold the raw proposal the page showed for the target on that frame when the row was first written
(empty when there was none), so the distance the user moved it can be measured; for prop and prop_ok rows the final
value is the proposal. Note that a proposal computed after the user anchored other frames of the same target is not
independent of those anchors (circularity); only src user rows are anchors. ts is the UTC time of the write. A CSV
with the old columns (burst,file,frame_idx,target,x,y,state,ts) is read as kind dot, src user and rewritten with the
new columns on the next change.
"""

import argparse
import csv
import hashlib
import json
import os
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))

import numpy as np
from PIL import Image

from field import cr3, motion, tjdec

COLUMNS = (
    'burst',
    'file',
    'frame_idx',
    'target',
    'kind',
    'x',
    'y',
    'x0',
    'y0',
    'x1',
    'y1',
    'state',
    'src',
    'px',
    'py',
    'px0',
    'py0',
    'px1',
    'py1',
    'ts',
)
NUM = ('x', 'y', 'x0', 'y0', 'x1', 'y1', 'px', 'py', 'px0', 'py0', 'px1', 'py1')  # the numeric columns
PROP_COLS = {'dot': ('px', 'py'), 'box': ('px0', 'py0', 'px1', 'py1')}  # the raw-proposal columns of a kind
MAX_TARGETS = 3  # targets per burst (keys 1, 2, 3)
PREVIEW_SCALE = 2  # the preview is the full-size JPEG decoded at 1/2 scale (4096 x 2732 for the 8192 x 5464 sensor)
PREVIEW_QUALITY = 88  # JPEG quality of the cached preview
DOT_BOX = 96.0  # full px side of the box the Pan Diff track carries a dot with (a dot without a box target to ride on)
MIN_BOX = 4.0  # full px, the smallest box side the tool stores
DECODE_JOBS = 4  # threads decoding the grey frames of a burst for the tracker


class Store:
    """The bursts folder, the label table and the preview cache. All label changes go through apply, which rewrites
    OUT_CSV atomically (temp file in the same folder + os.replace) while holding one lock."""

    def __init__(self, root, out_csv, cache):
        self.root, self.out, self.cache = root, out_csv, cache
        os.makedirs(cache, exist_ok=True)
        self.lock = threading.Lock()
        self.bursts = {}
        for name in sorted(os.listdir(root)):
            d = os.path.join(root, name)
            if os.path.isdir(d):
                files = sorted(f for f in os.listdir(d) if f.lower().endswith('.cr3'))
                if files:
                    self.bursts[name] = files
        self.labels = {}  # (burst, file, target) -> row dict (all COLUMNS, text values)
        self.sizes = {}  # (burst, file) -> (W, H) of the CR3 image, known once the preview was made
        self.keylocks = {}
        if os.path.exists(out_csv):
            with open(out_csv, newline='') as f:
                for r in csv.DictReader(f):
                    row = {c: (r.get(c) or '') for c in COLUMNS}  # an old file lacks the new columns
                    row['kind'] = row['kind'] or 'dot'
                    row['src'] = row['src'] or 'user'
                    self.labels[(row['burst'], row['file'], int(row['target']))] = row

    def path(self, burst, i):
        return os.path.join(self.root, burst, self.bursts[burst][i])

    def _key(self, p):
        st = os.stat(p)
        h = hashlib.sha1(f'{os.path.realpath(p)}|{st.st_size}|{int(st.st_mtime)}|{PREVIEW_SCALE}'.encode())
        return h.hexdigest()[:20]

    def preview(self, burst, i):
        """(path of the cached preview JPEG, (W, H) of the CR3 image); builds the cache file when missing. The
        sidecar .sz file holds the full size so a restarted tool needs no CR3 read to know it."""
        p = self.path(burst, i)
        key = self._key(p)
        jp, sz = os.path.join(self.cache, key + '.jpg'), os.path.join(self.cache, key + '.sz')
        if not (os.path.exists(jp) and os.path.exists(sz)):
            with self.lock:
                kl = self.keylocks.setdefault(key, threading.Lock())
            with kl:
                if not (os.path.exists(jp) and os.path.exists(sz)):
                    _, jpg = cr3.read_cr3(p)
                    W, H, _ = tjdec.header(jpg)
                    rgb = tjdec.decode(jpg, None, scale=PREVIEW_SCALE, gray=False)
                    tmp = jp + f'.{threading.get_ident()}.tmp'
                    Image.fromarray(rgb).save(tmp, format='JPEG', quality=PREVIEW_QUALITY)
                    with open(sz, 'w') as f:
                        f.write(f'{W} {H}')
                    os.replace(tmp, jp)
        with open(sz) as f:
            W, H = map(int, f.read().split())
        self.sizes[(burst, self.bursts[burst][i])] = (W, H)
        return jp, (W, H)

    def counts(self, burst):
        """frames of the burst that carry at least one label row (vis or occl)"""
        return len({k[1] for k in self.labels if k[0] == burst})

    def rows(self, burst):
        """the label rows of the burst for the page: frame_idx and target as ints, the numeric columns as floats (None
        when empty)"""
        with self.lock:
            snap = [r for k, r in self.labels.items() if k[0] == burst]
        out = []
        for r in snap:
            d = dict(r, frame_idx=int(r['frame_idx']), target=int(r['target']))
            for c in NUM:
                d[c] = float(r[c]) if r[c] != '' else None
            out.append(d)
        return out

    def tkind(self, burst, target, skip=None):
        """'dot' | 'box' | None: the kind of a target in a burst, that of its first vis row (not counting the row key
        skip); a target without a vis row has none and the next placement chooses it"""
        for k, r in self.labels.items():
            if k[0] == burst and k[2] == target and k != skip and r['state'] == 'vis':
                return r['kind']
        return None

    def apply(self, burst, i, ops):
        """apply a list of ops to frame i of a burst, then write the CSV once. An op is {target, state 'vis' | 'occl' |
        'clear', kind 'dot' | 'box', x, y | box [x0, y0, x1, y1] (full px), src 'user' | 'prop_ok' | 'prop', prop {x,
        y} | {box}}. A user op stores the given item; the raw proposal prop is kept from the first write of the row.
        A prop or prop_ok op stores the proposal prop itself as the item, and never replaces a user row nor a prop_ok
        row with a prop one. Raises ValueError on a bad op (nothing is written then)"""
        f = self.bursts[burst][i]
        with self.lock:
            old = dict(self.labels)
            try:
                for op in ops:
                    self._one(burst, f, i, op)
            except Exception:
                self.labels = old
                raise
            self._write()

    def _one(self, burst, f, i, op):
        t = int(op['target'])
        if not 1 <= t <= MAX_TARGETS:
            raise ValueError('bad target')
        state, src = op['state'], op.get('src') or 'user'
        key = (burst, f, t)
        if state == 'clear':
            self.labels.pop(key, None)
            return
        if state not in ('vis', 'occl') or src not in ('user', 'prop_ok', 'prop'):
            raise ValueError('bad state or src')
        old = self.labels.get(key)
        tk = self.tkind(burst, t, skip=key)
        row = {c: '' for c in COLUMNS}
        row.update(burst=burst, file=f, frame_idx=i, target=t, state=state, src=src)
        row['ts'] = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        if state == 'occl':
            if src != 'user':
                raise ValueError('occl is a user row')
            row['kind'] = tk or ''
            self.labels[key] = row
            return
        kind = op.get('kind')
        if kind not in PROP_COLS:
            raise ValueError('bad kind')
        if tk and tk != kind:
            raise ValueError(f'target {t} is a {tk} target in this burst')
        pr = op.get('prop') or {}
        if src != 'user':  # the proposal is the item
            if old and (old['src'] == 'user' or (old['src'] == 'prop_ok' and src == 'prop')):
                return
            if not pr:
                raise ValueError('a proposal row needs prop')
            op = dict(op, **pr)
        W, H = self.sizes.get((burst, f), (None, None))
        if kind == 'dot':
            x, y = float(op['x']), float(op['y'])
            if W:
                x, y = min(max(x, 0.0), W - 1.0), min(max(y, 0.0), H - 1.0)
            vals = dict(x=x, y=y)
        else:
            b = [float(v) for v in (op['box'] if 'box' in op else [op['x0'], op['y0'], op['x1'], op['y1']])]
            b = [min(b[0], b[2]), min(b[1], b[3]), max(b[0], b[2]), max(b[1], b[3])]
            if W:
                b = [
                    min(max(b[0], 0.0), W - 1.0),
                    min(max(b[1], 0.0), H - 1.0),
                    min(max(b[2], 0.0), W - 1.0),
                    min(max(b[3], 0.0), H - 1.0),
                ]
            if b[2] - b[0] < MIN_BOX or b[3] - b[1] < MIN_BOX:
                raise ValueError('box too small')
            vals = dict(zip(('x0', 'y0', 'x1', 'y1'), b))
        row['kind'] = kind
        for c, v in vals.items():
            row[c] = f'{v:.1f}'
        pcols = PROP_COLS[kind]
        if old and any(old[c] != '' for c in pcols):  # the raw proposal of the first write stays
            for c in pcols:
                row[c] = old[c]
        elif pr:
            pv = [pr['x'], pr['y']] if kind == 'dot' else list(pr['box'])
            for c, v in zip(pcols, pv):
                row[c] = f'{float(v):.1f}'
        self.labels[key] = row

    def _write(self):
        rows = sorted(self.labels.values(), key=lambda r: (r['burst'], int(r['frame_idx']), int(r['target'])))
        tmp = self.out + '.tmp'
        with open(tmp, 'w', newline='') as f:
            w = csv.DictWriter(f, COLUMNS)
            w.writeheader()
            w.writerows(rows)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.out)


class Warmer:
    """One background thread that builds the previews of the burst last opened, in frame order, so a frame
    switch finds its preview in the cache"""

    def __init__(self, store):
        self.store, self.todo, self.cv = store, [], threading.Condition()
        threading.Thread(target=self.run, daemon=True).start()

    def add(self, burst, start):
        n = len(self.store.bursts[burst])
        with self.cv:
            self.todo = [(burst, i) for i in list(range(start, n)) + list(range(start))]
            self.cv.notify()

    def run(self):
        while True:
            with self.cv:
                while not self.todo:
                    self.cv.wait()
                burst, i = self.todo.pop(0)
            try:
                self.store.preview(burst, i)
            except Exception as e:
                print(f'warm {burst}/{i}: {e}', file=sys.stderr)


def _ctr(b):
    return np.array([(b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0])


class Tracker:
    """The Pan Diff proposals. One background job per burst decodes the 1/4 grey frames (motion.grey_of) and runs
    motion.track on the whole burst (not in the viewer's windows of motion.window: a research tool with bursts of up
    to a few dozen frames; no seed, so the library picks its own and the result does not depend on the user's items;
    the residual maps are not kept). The result is stored under CACHE/motion by motion.store. The proposals of a
    target are computed from it per request (props), which takes milliseconds, and are memoised on the user's items
    of the burst."""

    def __init__(self, store, cache):
        self.store, self.cache = store, cache
        self.lock = threading.Lock()
        self.jobs = {}  # burst -> {done, total, error, r, ms}
        self.memo = {}  # (burst, target) -> (signature, answer)

    def ensure(self, burst):
        """the job of a burst; starts the background thread when there is none (a failed job is reported once and
        forgotten, so the next call retries)"""
        with self.lock:
            j = self.jobs.get(burst)
            if j is None:
                n = len(self.store.bursts[burst])
                j = self.jobs[burst] = dict(done=0, total=2 * n, error=None, r=None, ms=None)
                threading.Thread(target=self._run, args=(burst, j), daemon=True, name='pdiff').start()
            elif j['error']:
                del self.jobs[burst]
            return j

    def _run(self, burst, j):
        t0 = time.perf_counter()
        try:
            paths = [self.store.path(burst, i) for i in range(len(self.store.bursts[burst]))]
            if len(paths) < 2:
                raise ValueError('a burst of one frame has no motion')
            keys = [motion.file_key(p) for p in paths]
            r = motion.stored(self.cache, keys, ())
            if r is None:
                ex = ThreadPoolExecutor(min(DECODE_JOBS, len(paths)), thread_name_prefix='grey')
                try:
                    greys, w, h = [], 0, 0
                    jpg = lambda p: lambda: cr3.read_cr3(p)[1]  # noqa: E731
                    dec = ex.map(lambda k: motion.grey_of(keys[k], jpg(paths[k])), range(len(paths)))
                    for k, (g, w, h) in enumerate(dec):
                        greys.append(g)
                        j['done'] = k + 1
                finally:
                    ex.shutdown(wait=False, cancel_futures=True)
                r = motion.track(
                    greys, w, h, None, progress=lambda k: j.update(done=len(paths) + k), params=dict(keep_maps=0)
                )
                motion.store(self.cache, keys, r, ())
            j['r'] = r
            j['done'] = j['total']
            j['ms'] = round(1e3 * (time.perf_counter() - t0))
            print(f'pdiff {burst}: {len(paths)} frames, {j["ms"]} ms', file=sys.stderr, flush=True)
        except Exception as e:
            j['error'] = f'{type(e).__name__}: {e}'
            print(f'pdiff {burst}: {j["error"]}', file=sys.stderr, flush=True)

    def _items(self, burst):
        """({target: {frame: row}} of the user's vis rows, {target: set of occluded frames}, signature) of a burst"""
        with self.store.lock:
            rows = [r for k, r in self.store.labels.items() if k[0] == burst]
        user, occl, sig = {}, {}, []
        for r in rows:
            t, f = int(r['target']), int(r['frame_idx'])
            if r['state'] == 'occl':
                occl.setdefault(t, set()).add(f)
                sig.append((t, f, 'o'))
            elif r['src'] == 'user':
                user.setdefault(t, {})[f] = r
                sig.append((t, f, r['kind'], r['x'], r['y'], r['x0'], r['y0'], r['x1'], r['y1']))
        return user, occl, tuple(sorted(sig))

    @staticmethod
    def _boxes(r, ents):
        """per frame (box or None, state) of the User Anchor track of ents [(frame, box)]: motion.anchor with no
        detector chain; the boxes are full px ints, None where the track is lost"""
        a = motion.anchor(r, [], ents)
        tg = a['targets'][0]
        return [(None if s == 'lost' else [float(v) for v in b], s) for b, s in zip(tg['b'], tg['st'])]

    def props(self, burst, t):
        """the answer for GET /api/props: {state 'run', done, total} while the burst is tracked, {state 'error',
        error}, {state 'none'} when the target has no user item yet, else {state 'ready', props, ms}. props has one
        entry per frame: None, {k 'box', b, st} or {k 'dot', x, y, st} (st the Pan Diff state ok, held or reacq)"""
        j = self.ensure(burst)
        if j['error']:
            return dict(state='error', error=j['error'])
        if j['r'] is None:
            return dict(state='run', done=j['done'], total=j['total'])
        user, occl, sig = self._items(burst)
        hit = self.memo.get((burst, t))
        if hit and hit[0] == sig:
            return hit[1]
        t0 = time.perf_counter()
        n = len(self.store.bursts[burst])
        mine = user.get(t, {})
        if not mine:
            ans = dict(state='none')
        else:
            kind = next(iter(mine.values()))['kind']
            res = (
                self._box_props(j['r'], mine, n)
                if kind == 'box'
                else self._dot_props(j['r'], burst, mine, user, occl, sig, n)
            )
            for f in occl.get(t, ()):
                res[f] = None
            ans = dict(state='ready', props=res, ms=round(1e3 * (time.perf_counter() - t0), 1))
        self.memo[(burst, t)] = (sig, ans)
        return ans

    def _box_props(self, r, mine, n):
        ents = [(f, [float(row[c]) for c in ('x0', 'y0', 'x1', 'y1')]) for f, row in sorted(mine.items())]
        return [None if b is None else dict(k='box', b=b, st=s) for b, s in self._boxes(r, ents)]

    def _dot_props(self, r, burst, mine, user, occl, sig, n):
        """a dot rides on a box target that holds it on the dot's nearest user frame (the relative place inside the
        box), else on the Pan Diff track of a DOT_BOX box centred on it (the dot is the track's centre, moved by the
        offset the anchored box has on the user frame)"""
        ents = sorted((f, np.array([float(row['x']), float(row['y'])])) for f, row in mine.items())
        carriers = []  # (target, per-frame effective box or None): a user box, else the proposal, none when occluded
        for tb, rows in sorted(user.items()):
            if rows and next(iter(rows.values()))['kind'] == 'box':
                pb = self.props(burst, tb)['props']
                eff = [None if p is None else p['b'] for p in pb]
                for f, row in rows.items():
                    eff[f] = [float(row[c]) for c in ('x0', 'y0', 'x1', 'y1')]
                for f in occl.get(tb, ()):
                    eff[f] = None
                carriers.append(eff)
        small = None
        out = []
        for f in range(n):
            fa, pos = min(ents, key=lambda e: (abs(e[0] - f), e[0]))
            got = None
            for eff in carriers:
                ba, bf = eff[fa], eff[f]
                if ba is not None and bf is not None and ba[0] <= pos[0] <= ba[2] and ba[1] <= pos[1] <= ba[3]:
                    fx = (pos[0] - ba[0]) / max(ba[2] - ba[0], 1.0)
                    fy = (pos[1] - ba[1]) / max(ba[3] - ba[1], 1.0)
                    got = dict(k='dot', x=bf[0] + fx * (bf[2] - bf[0]), y=bf[1] + fy * (bf[3] - bf[1]), st='ok')
                    break
            if got is None:
                if small is None:
                    h = DOT_BOX / 2
                    small = self._boxes(r, [(f0, [p[0] - h, p[1] - h, p[0] + h, p[1] + h]) for f0, p in ents])
                bf, bs = small[f]
                ba = small[fa][0]
                if bf is not None and ba is not None:
                    c = _ctr(bf) + (pos - _ctr(ba))
                    got = dict(k='dot', x=float(c[0]), y=float(c[1]), st=bs)
            out.append(got)
        return out


def make_handler(store, warmer, tracker):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype, extra=()):
            self.send_response(code)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store' if ctype != 'image/jpeg' else 'max-age=3600')
            for k, v in extra:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj).encode(), 'application/json')

        def do_GET(self):
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                if u.path == '/':
                    self._send(200, PAGE.encode(), 'text/html; charset=utf-8')
                elif u.path == '/api/bursts':
                    self._json([dict(name=b, n=len(f), labelled=store.counts(b)) for b, f in store.bursts.items()])
                elif u.path == '/api/burst':
                    b = q['name']
                    rows = store.rows(b)
                    seen = {r['frame_idx'] for r in rows if r['target'] == 1}
                    first = next((i for i in range(len(store.bursts[b])) if i not in seen), 0)
                    warmer.add(b, first)
                    tracker.ensure(b)
                    self._json(dict(name=b, files=store.bursts[b], labels=rows, first=first))
                elif u.path == '/api/props':
                    b, t = q['burst'], int(q['target'])
                    if b not in store.bursts or not 1 <= t <= MAX_TARGETS:
                        raise ValueError('unknown burst or target')
                    self._json(tracker.props(b, t))
                elif u.path == '/img':
                    t0 = time.perf_counter()
                    jp, (W, H) = store.preview(q['b'], int(q['i']))
                    with open(jp, 'rb') as f:
                        body = f.read()
                    ms = f'{1000 * (time.perf_counter() - t0):.0f}'
                    self._send(200, body, 'image/jpeg', [('X-Full-Size', f'{W}x{H}'), ('X-Server-Ms', ms)])
                else:
                    self._send(404, b'not found', 'text/plain')
            except (KeyError, ValueError, IndexError) as e:
                self._json(dict(error=f'{type(e).__name__}: {e}'), 400)
            except Exception as e:
                print(f'GET {self.path}: {type(e).__name__}: {e}', file=sys.stderr)
                self._json(dict(error=f'{type(e).__name__}: {e}'), 500)

        def do_POST(self):
            if self.path != '/api/label':
                return self._send(404, b'not found', 'text/plain')
            try:
                d = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))))
                b, i = d['burst'], int(d['i'])
                if b not in store.bursts or not 0 <= i < len(store.bursts[b]):
                    raise ValueError('unknown burst or frame')
                store.apply(b, i, d['ops'])
                self._json(dict(ok=True, labelled=store.counts(b), rows=store.rows(b)))
            except (KeyError, ValueError, TypeError) as e:
                self._json(dict(error=f'{type(e).__name__}: {e}'), 400)

    return H


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Point and box labeling</title>
<style>
html,body{margin:0;height:100%;overflow:hidden;background:#111;color:#ddd;font:13px/1.3 system-ui,sans-serif}
#bar{height:33px;display:flex;align-items:center;gap:6px;padding:0 8px;background:#222;border-bottom:1px solid #000;white-space:nowrap;overflow:hidden}
#help{height:22px;line-height:22px;padding:0 8px;background:#1a1a1a;color:#aaa;white-space:nowrap;overflow:hidden;font-size:12px}
#stage{position:absolute;left:0;right:0;top:56px;bottom:0}
canvas{position:absolute;left:0;top:0}
button{background:#333;color:#ddd;border:1px solid #555;border-radius:3px;padding:3px 8px;cursor:pointer;font:inherit}
button:hover{background:#444}
button.on{outline:2px solid #fff}
#status{margin-left:auto;color:#ccc;overflow:hidden;text-overflow:ellipsis}
#list{padding:16px;max-width:760px}
#list .b{display:flex;gap:12px;align-items:center;padding:6px 10px;margin:4px 0;background:#222;border-radius:4px;cursor:pointer}
#list .b:hover{background:#2c2c2c}
#list .bar{flex:0 0 160px;height:8px;background:#444;border-radius:4px;overflow:hidden}
#list .bar i{display:block;height:100%;background:#4a4}
#loupe{position:absolute;width:200px;height:200px;border:2px solid #fff;pointer-events:none;display:none;background:#000}
#ref{position:absolute;left:8px;top:auto;bottom:8px;width:160px;height:160px;border:2px solid #888;background:#000;display:none}
#refl{position:absolute;left:8px;bottom:172px;font-size:11px;color:#ccc;display:none}
</style></head><body>
<div id="bar"></div><div id="help"></div><div id="stage"></div>
<script>
const COL=['#ff4a4a','#33d6ff','#ffd21f'];
const $=s=>document.querySelector(s);
const bar=$('#bar'),help=$('#help'),stage=$('#stage');
let B=null,files=[],labels={},cur=0,target=1,stride=1,fitMode=true,view={ox:0,oy:0,s:1},mouse=null,zoomL=3,cache=new Map(),pending=new Map(),act=null,statusMsg='';
let props=[null,null,null,null],pst=[null,{},{},{},{}],propsOn=true,ptimer=[0,0,0,0],pseq=[0,0,0,0],editT0=0,postSeq=0,postApplied=0;
window.__propTimes=[];
const HELP='Click = dot, drag = box (set when the target is first placed) | drag an item to move it, box corners/edges to resize | Right/Space next (confirms the target) | Enter confirm all shown and next | Left prev | O occluded | Backspace clear | 1/2/3 target | T proposals on/off | Home/End | Z fit/1:1 | S stride | L loupe | Shift+drag pans | Esc list';
function el(tag,props,kids){const e=document.createElement(tag);Object.assign(e,props||{});(kids||[]).forEach(k=>e.append(k));return e}
async function showList(){
  B=null;stage.innerHTML='';bar.innerHTML='';help.textContent='Pick a burst to label.';
  const bs=await (await fetch('/api/bursts')).json();
  const list=el('div',{id:'list'});
  bs.forEach(b=>{const row=el('div',{className:'b',title:'Open burst '+b.name},[el('b',{textContent:b.name,style:'flex:1'}),el('span',{textContent:b.labelled+' / '+b.n+' frames labelled'}),el('div',{className:'bar'},[el('i',{style:'width:'+(100*b.labelled/b.n)+'%'})])]);row.onclick=()=>openBurst(b.name);list.append(row)});
  stage.append(list);
}
function setRows(rows){labels={};rows.forEach(r=>labels[r.frame_idx+'|'+r.target]=r)}
async function openBurst(name){
  const d=await (await fetch('/api/burst?name='+encodeURIComponent(name))).json();
  B=name;files=d.files;setRows(d.labels);
  cache.forEach(v=>v.bmp&&v.bmp.close());cache.clear();pending.clear();
  props=[null,null,null,null];pst=[null,{},{},{},{}];act=null;
  cur=d.first;target=1;fitMode=true;mouse=null;
  stage.innerHTML='';
  cv=el('canvas');stage.append(cv);ctx=cv.getContext('2d');
  loupe=el('canvas',{id:'loupe',width:200,height:200});stage.append(loupe);lctx=loupe.getContext('2d');
  refc=el('canvas',{id:'ref',width:160,height:160});refl=el('div',{id:'refl'});stage.append(refc,refl);rctx=refc.getContext('2d');
  help.textContent=HELP;buildBar();attach();resize();go(cur);
  for(let t=1;t<=3;t++)askProps(t,0);
}
let cv,ctx,loupe,lctx,refc,rctx,refl;
function btn(txt,tip,fn,id){const b=el('button',{textContent:txt,title:tip,id:id||''});b.onclick=e=>{e.target.blur();fn()};return b}
let sEl;
function buildBar(){
  bar.innerHTML='';
  bar.append(btn('Bursts','Back to the burst list (Esc)',showList));
  bar.append(btn('Prev','Previous frame (Left)',()=>go(cur-stride)),btn('Next','Next frame; confirms the current target\'s proposal (Right, Space)',()=>advance(false)),btn('Confirm','Confirm every proposal shown on this frame and go to the next frame (Enter)',()=>advance(true)),btn('First','First frame (Home)',()=>go(0)),btn('Last','Last frame (End)',()=>go(files.length-1)));
  for(let t=1;t<=3;t++){const b=btn('Target '+t,'Select target '+t+' ('+t+')',()=>{target=t;go(cur,true)},'t'+t);b.style.borderColor=COL[t-1];bar.append(b)}
  bar.append(btn('Occluded','Mark target occluded or out of frame on this frame (O)',occl),btn('Clear','Clear this target on this frame, back to its proposal (Backspace)',clearPt));
  bar.append(btn('Proposals on','Show or hide the Pan Diff proposals, hidden = blind labelling (T)',toggleProps,'pbtn'));
  bar.append(btn('Fit / 1:1','Toggle fit and 1:1 sensor pixels around the last item (Z)',()=>{fitMode=!fitMode;layout();draw()}),btn('Stride 1','Next/Prev step: 1, 2, 3 frames (S)',cycleStride,'sbtn'),btn('Loupe 3x','Loupe zoom 2x, 3x, 4x (L)',()=>{zoomL=zoomL%3+2;draw()},'lbtn'));
  sEl=el('span',{id:'status'});bar.append(sEl);
}
function cycleStride(){stride=stride%3+1;draw()}
function toggleProps(){propsOn=!propsOn;draw()}
function lab(f,t){return labels[f+'|'+t]}
function nlabelled(){const s=new Set();Object.values(labels).forEach(r=>s.add(r.frame_idx));return s.size}
function tkind(t){for(const r of Object.values(labels))if(r.target===t&&r.state==='vis')return r.kind;return null}
function rowItem(r){return r.kind==='box'?{kind:'box',box:[r.x0,r.y0,r.x1,r.y1]}:{kind:'dot',x:r.x,y:r.y}}
function propItem(p){return p.k==='box'?{kind:'box',box:p.b.slice()}:{kind:'dot',x:p.x,y:p.y}}
function itemOf(f,t){ // what the page shows for a target on a frame: {occl}, a user or confirmed item (solid), a proposal (dashed), or null
  const r=lab(f,t);
  if(r&&r.state==='occl')return {occl:true};
  if(r&&r.state==='vis'&&r.src!=='prop')return Object.assign(rowItem(r),{src:r.src,solid:true});
  const p=propsOn&&props[t]?props[t][f]:null;
  if(p)return Object.assign(propItem(p),{src:'proposal',solid:false,st:p.st});
  if(r&&r.state==='vis'&&propsOn)return Object.assign(rowItem(r),{src:'prop',solid:false});
  return null;
}
function ctrOf(it){return it.kind==='box'?[(it.box[0]+it.box[2])/2,(it.box[1]+it.box[3])/2]:[it.x,it.y]}
function load(i){
  if(i<0||i>=files.length)return Promise.resolve(null);
  if(cache.has(i))return Promise.resolve(cache.get(i));
  if(pending.has(i))return pending.get(i);
  const p=fetch('/img?b='+encodeURIComponent(B)+'&i='+i).then(async r=>{
    const [fw,fh]=r.headers.get('X-Full-Size').split('x').map(Number);
    const bmp=await createImageBitmap(await r.blob());
    const e={bmp,fw,fh,pw:bmp.width,ph:bmp.height,fit:null};await makeFit(e);cache.set(i,e);pending.delete(i);
    while(cache.size>12){const k=cache.keys().next().value;if(Math.abs(k-cur)<4)break;const o=cache.get(k);o.bmp.close();if(o.fit)o.fit.bmp.close();cache.delete(k)}
    return e}).catch(e=>{pending.delete(i);return null});
  pending.set(i,p);return p;
}
function fitScale(e){return 0.98*Math.min(stage.clientWidth/e.pw,stage.clientHeight/e.ph)}
async function makeFit(e){ // a bitmap pre-scaled to the fit size, so a frame switch draws without resampling 11 Mpx
  const w=Math.round(e.pw*fitScale(e)),h=Math.round(e.ph*fitScale(e));
  if(e.fit&&e.fit.w===w)return;if(e.fit)e.fit.bmp.close();
  e.fit={w,h,bmp:await createImageBitmap(e.bmp,{resizeWidth:w,resizeHeight:h,resizeQuality:'high'})};
}
function prefetch(from){const dir=from>=cur?1:-1;for(let k=1;k<=3;k++)load(from+dir*k*stride)}
async function go(i,keep){
  i=Math.max(0,Math.min(files.length-1,i));const t0=performance.now();
  const wasCached=cache.has(i);cur=i;act=null;
  const e=await load(i);if(e)await makeFit(e);if(cur!==i)return;
  layout();draw();
  requestAnimationFrame(()=>{window.__lastSwitchMs=performance.now()-t0;window.__lastWarm=wasCached;window.__switches=(window.__switches||[]).concat([[Math.round(performance.now()-t0),wasCached]])});
  prefetch(i);
}
function lastItem(){ // newest shown item of the target at or before cur, else the nearest after
  for(let f=cur;f>=0;f--){const it=itemOf(f,target);if(it&&!it.occl)return it}
  for(let f=cur+1;f<files.length;f++){const it=itemOf(f,target);if(it&&!it.occl)return it}return null}
function resize(){
  const w=stage.clientWidth,h=stage.clientHeight,d=window.devicePixelRatio||1;
  cv.width=w*d;cv.height=h*d;cv.style.width=w+'px';cv.style.height=h+'px';layout();draw();
  const e=cache.get(cur);cache.forEach(x=>{if(x!==e)x.fit=null});if(e)makeFit(e).then(draw);
}
function layout(){
  const e=cache.get(cur);if(!e)return;const w=stage.clientWidth,h=stage.clientHeight;
  if(fitMode){const s=fitScale(e);view={s,ox:(w-e.pw*s)/2,oy:(h-e.ph*s)/2};return}
  const s=e.fw/e.pw; // preview px -> css px so one css px = one sensor pixel
  const lp=lastItem();const c=lp?ctrOf(lp):[e.fw/2,e.fh/2];const cx=c[0]/e.fw*e.pw,cy=c[1]/e.fh*e.ph;
  view={s,ox:w/2-cx*s,oy:h/2-cy*s};
}
function sh(){const e=cache.get(cur);return e?e.pw/e.fw*view.s:1}
function f2c(x,y){const k=sh();return [view.ox+x*k,view.oy+y*k]}
function c2f(mx,my){const k=sh();return [(mx-view.ox)/k,(my-view.oy)/k]}
function marker(c,x,y,col,alpha,solid,label){
  c.save();c.globalAlpha=alpha;c.strokeStyle=col;c.lineWidth=2;if(!solid)c.setLineDash([5,4]);c.beginPath();c.arc(x,y,9,0,7);c.stroke();c.setLineDash([]);
  c.beginPath();c.moveTo(x-15,y);c.lineTo(x-4,y);c.moveTo(x+4,y);c.lineTo(x+15,y);c.moveTo(x,y-15);c.lineTo(x,y-4);c.moveTo(x,y+4);c.lineTo(x,y+15);c.stroke();
  if(solid){c.fillStyle=col;c.beginPath();c.arc(x,y,2.5,0,7);c.fill()}
  if(label){c.fillStyle=col;c.font='bold 13px sans-serif';c.fillText(label,x+12,y-10)}
  c.restore();
}
function boxMark(c,b,col,alpha,solid,label,handles){
  const [x0,y0]=f2c(b[0],b[1]),[x1,y1]=f2c(b[2],b[3]);
  c.save();c.globalAlpha=alpha;c.strokeStyle=col;c.lineWidth=2;if(!solid)c.setLineDash([7,5]);c.strokeRect(x0,y0,x1-x0,y1-y0);c.setLineDash([]);
  if(label){c.fillStyle=col;c.font='bold 13px sans-serif';c.fillText(label,x0+4,y0-5)}
  if(handles){c.fillStyle=col;[[x0,y0],[x1,y0],[x0,y1],[x1,y1]].forEach(p=>c.fillRect(p[0]-3,p[1]-3,6,6))}
  c.restore();
}
function mark(it,t,alpha,label,handles){
  if(it.kind==='box')boxMark(ctx,it.box,COL[t-1],alpha,it.solid!==false,label,handles);
  else{const [x,y]=f2c(it.x,it.y);marker(ctx,x,y,COL[t-1],alpha,it.solid!==false,label)}
}
function srcName(it){return !it?'not set':it.occl?'occluded':it.src==='user'?'user':it.src==='prop_ok'?'confirmed':it.src==='prop'?'proposal (saved)':'proposal'+(it.st&&it.st!=='ok'?' ('+it.st+')':'')}
function propStatus(){
  if(!propsOn)return 'proposals off';
  const s=pst[target];if(!s||!s.state)return 'proposals: waiting';
  if(s.state==='run')return 'proposals: tracking '+s.done+'/'+s.total;
  if(s.state==='none')return 'proposals: none yet (place the target)';
  if(s.state==='error')return 'proposals: '+s.error;
  return 'proposals: ready'+(s.waiting?' (updating)':'');
}
function draw(){
  if(!B||!ctx)return;const e=cache.get(cur),d=window.devicePixelRatio||1,w=stage.clientWidth,h=stage.clientHeight;
  ctx.setTransform(d,0,0,d,0,0);ctx.clearRect(0,0,w,h);
  if(e){
    if(fitMode&&e.fit&&e.fit.w===Math.round(e.pw*view.s))ctx.drawImage(e.fit.bmp,view.ox,view.oy);
    else{ctx.imageSmoothingQuality='high';ctx.drawImage(e.bmp,view.ox,view.oy,e.pw*view.s,e.ph*view.s)}
  }
  let occ=[];
  for(let t=1;t<=3;t++){
    let it=itemOf(cur,t);
    if(t===target&&act&&act.val)it=Object.assign({},act.val,{solid:true,src:'user'});
    if(t===target&&(!it||it.src==='proposal'||it.occl)){ // faint: the previous shown item of this target
      for(let f=cur-1;f>=0;f--){const p=itemOf(f,t);if(p&&!p.occl){mark(Object.assign({},p,{solid:false}),t,0.35,'prev '+(cur-f===1?'':'-'+(cur-f)),false);break}}
    }
    if(it&&it.occl)occ.push(t);
    else if(it)mark(it,t,t===target?1:0.75,String(t),t===target);
  }
  ctx.font='bold 15px sans-serif';let y=22;
  occ.forEach(t=>{ctx.fillStyle=COL[t-1];ctx.fillText('target '+t+': occluded / out of frame',12,y);y+=20});
  const it=itemOf(cur,target),tk=tkind(target);
  sEl.textContent=B+'  frame '+(cur+1)+'/'+files.length+'  '+files[cur].replace(/^\d+_/,'')+'  | labelled '+nlabelled()+'/'+files.length+'  | target '+target+(tk?' ('+tk+')':'')+': '+srcName(it)+'  | '+propStatus()+'  '+statusMsg;
  $('#sbtn').textContent='Stride '+stride;$('#lbtn').textContent='Loupe '+zoomL+'x';$('#pbtn').textContent='Proposals '+(propsOn?'on':'off');
  for(let t=1;t<=3;t++)$('#t'+t).className=t===target?'on':'';
  $('#t'+target).style.background=COL[target-1]+'55';[1,2,3].filter(t=>t!==target).forEach(t=>$('#t'+t).style.background='');
  drawLoupe();drawRef();
}
function drawLoupe(){
  const e=cache.get(cur);
  if(!mouse||!e||act){loupe.style.display='none';return}
  const [ix,iy]=[(mouse.x-view.ox)/view.s,(mouse.y-view.oy)/view.s];if(ix<0||iy<0||ix>=e.pw||iy>=e.ph){loupe.style.display='none';return}
  loupe.style.display='block';
  const srcHalf=100/zoomL; // preview px shown each side: the loupe is 200 css px at zoomL css px per preview px
  lctx.imageSmoothingEnabled=true;lctx.clearRect(0,0,200,200);
  lctx.drawImage(e.bmp,ix-srcHalf,iy-srcHalf,2*srcHalf,2*srcHalf,0,0,200,200);
  lctx.strokeStyle=COL[target-1];lctx.lineWidth=1;lctx.beginPath();lctx.moveTo(100,0);lctx.lineTo(100,92);lctx.moveTo(100,108);lctx.lineTo(100,200);lctx.moveTo(0,100);lctx.lineTo(92,100);lctx.moveTo(108,100);lctx.lineTo(200,100);lctx.stroke();
  const w=stage.clientWidth,h=stage.clientHeight;
  let lx=mouse.x+30,ly=mouse.y+30;if(lx+204>w)lx=mouse.x-234;if(ly+204>h)ly=mouse.y-234;
  loupe.style.left=Math.max(0,lx)+'px';loupe.style.top=Math.max(0,ly)+'px';
}
async function drawRef(){
  let first=null;for(let f=0;f<files.length;f++){const r=lab(f,target);if(r&&r.state==='vis'&&r.src==='user'){first=r;break}}
  if(!first){refc.style.display='none';refl.style.display='none';return}
  const e=await load(first.frame_idx);if(!e)return;
  refc.style.display='block';refl.style.display='block';refl.textContent='target '+target+' first item, frame '+(first.frame_idx+1);
  const it=rowItem(first),c=ctrOf(it),sp=e.pw/e.fw,h=it.kind==='box'?Math.max(80,0.65*Math.max(it.box[2]-it.box[0],it.box[3]-it.box[1])):80;
  rctx.clearRect(0,0,160,160);
  rctx.drawImage(e.bmp,c[0]*sp-h*sp,c[1]*sp-h*sp,2*h*sp,2*h*sp,0,0,160,160);
  rctx.strokeStyle=COL[target-1];
  if(it.kind==='box'){const k=80/h;rctx.strokeRect(80+(it.box[0]-c[0])*k,80+(it.box[1]-c[1])*k,(it.box[2]-it.box[0])*k,(it.box[3]-it.box[1])*k)}
  else{rctx.beginPath();rctx.arc(80,80,6,0,7);rctx.stroke()}
}
// ---- saving
async function postOps(i,ops,rawEdit){
  const seq=++postSeq;
  const r=await fetch('/api/label',{method:'POST',body:JSON.stringify({burst:B,i,ops})});
  const d=await r.json();
  if(!r.ok){statusMsg='SAVE FAILED: '+d.error;draw();return false}
  if(seq>postApplied){postApplied=seq;setRows(d.rows)}
  statusMsg='saved';draw();return true;
}
function rawProp(t,f){const p=props[t]?props[t][f]:null;if(!p)return null;return p.k==='box'?{box:p.b}:{x:p.x,y:p.y}}
function opOf(t,it,src,prop){const o={target:t,state:'vis',kind:it.kind,src,prop};if(it.kind==='box')o.box=it.box;else{o.x=it.x;o.y=it.y}return o}
function localRow(f,t,it,src){ // optimistic row, replaced by the server's rows
  const r={frame_idx:f,target:t,kind:it.kind,state:'vis',src,x:null,y:null,x0:null,y0:null,x1:null,y1:null};
  if(it.kind==='box'){[r.x0,r.y0,r.x1,r.y1]=it.box}else{r.x=it.x;r.y=it.y}labels[f+'|'+t]=r;
}
async function edit(it){ // the user placed or moved an item of the current target on this frame
  const f=cur,t=target;
  localRow(f,t,it,'user');act=null;editT0=performance.now();draw();
  const ok=await postOps(f,[opOf(t,it,'user',rawProp(t,f))]);
  if(ok){layout();draw();for(let k=1;k<=3;k++)askProps(k,500)}
}
async function occl(){const f=cur,t=target;if(await postOps(f,[{target:t,state:'occl'}])){editT0=performance.now();for(let k=1;k<=3;k++)askProps(k,500)}}
async function clearPt(){const f=cur,t=target;if(await postOps(f,[{target:t,state:'clear'}])){editT0=performance.now();for(let k=1;k<=3;k++)askProps(k,500)}}
function confirmShown(all){ // the proposals on screen when the user moves on
  if(!propsOn)return;const ops=[];
  for(let t=1;t<=3;t++){
    const r=lab(cur,t);if(r&&(r.state==='occl'||r.src==='user'||r.src==='prop_ok'))continue;
    const p=props[t]?props[t][cur]:null;if(!p||p.k!==(tkind(t)||p.k))continue;
    const it=propItem(p);const pr=rawProp(t,cur);
    if(t===target||all)ops.push(opOf(t,it,'prop_ok',pr));else if(!r)ops.push(opOf(t,it,'prop',pr));
  }
  if(ops.length)postOps(cur,ops);
}
function advance(all){confirmShown(all);go(cur+stride)}
// ---- proposals
function askProps(t,delay){
  clearTimeout(ptimer[t]);const s=pst[t];if(s&&s.state==='ready')s.waiting=true;
  ptimer[t]=setTimeout(()=>fetchProps(t),delay);
}
async function fetchProps(t){
  if(!B)return;const b=B,seq=++pseq[t];let d;
  try{d=await (await fetch('/api/props?burst='+encodeURIComponent(b)+'&target='+t)).json()}catch(e){d={state:'error',error:String(e)}}
  if(b!==B||seq!==pseq[t])return;
  pst[t]=d;
  if(d.state==='run'){ptimer[t]=setTimeout(()=>fetchProps(t),400)}
  else if(d.state==='ready'){props[t]=d.props;if(editT0){window.__propTimes.push({target:t,edit_to_shown_ms:Math.round(performance.now()-editT0),server_ms:d.ms})}}
  else if(d.state==='none')props[t]=null;
  draw();
}
// ---- mouse
function hit(it,mx,my){
  if(!it||it.occl)return null;
  if(it.kind==='dot'){const [cx,cy]=f2c(it.x,it.y);return Math.hypot(mx-cx,my-cy)<=16?{m:'dot'}:null}
  const [x0,y0]=f2c(it.box[0],it.box[1]),[x1,y1]=f2c(it.box[2],it.box[3]),tol=9;
  const inx=mx>=x0-tol&&mx<=x1+tol,iny=my>=y0-tol&&my<=y1+tol;if(!(inx&&iny))return null;
  const l=Math.abs(mx-x0)<=tol&&iny,r=Math.abs(mx-x1)<=tol&&iny&&!l,t=Math.abs(my-y0)<=tol&&inx,b=Math.abs(my-y1)<=tol&&inx&&!t;
  if(l||r||t||b)return {m:'resize',l,r,t,b};
  if(mx>x0&&mx<x1&&my>y0&&my<y1)return {m:'move'};
  return null;
}
function clampF(e,x,y){return [Math.min(Math.max(x,0),e.fw-1),Math.min(Math.max(y,0),e.fh-1)]}
function round1(v){return Math.round(v*10)/10}
function normBox(a,b){return [round1(Math.min(a[0],b[0])),round1(Math.min(a[1],b[1])),round1(Math.max(a[0],b[0])),round1(Math.max(a[1],b[1]))]}
function actMove(p){
  const e=cache.get(cur);if(!e||!act)return;const k=e.fw/e.pw,s=view.s,cx=(p.x-view.ox)/s*k,cy=(p.y-view.oy)/s*k; // pointer in full px
  const [px,py]=clampF(e,cx,cy);
  const moved=Math.hypot(p.x-act.x0,p.y-act.y0);act.moved=Math.max(act.moved,moved);
  if(act.m==='unk'&&moved>4)act.m='new';
  if(act.m==='dot'||act.m==='unk')act.val={kind:'dot',x:round1(px),y:round1(py)};
  else if(act.m==='new')act.val={kind:'box',box:normBox(act.f0,[px,py])};
  else if(act.m==='move'){const dx=cx-act.f0[0],dy=cy-act.f0[1],b=act.it0.box,w=b[2]-b[0],h=b[3]-b[1];
    const x0=Math.min(Math.max(b[0]+dx,0),e.fw-1-w),y0=Math.min(Math.max(b[1]+dy,0),e.fh-1-h);act.val={kind:'box',box:[round1(x0),round1(y0),round1(x0+w),round1(y0+h)]}}
  else if(act.m==='resize'){const b=act.it0.box.slice(),h=act.h;if(h.l)b[0]=px;if(h.r)b[2]=px;if(h.t)b[1]=py;if(h.b)b[3]=py;act.val={kind:'box',box:normBox([b[0],b[1]],[b[2],b[3]])}}
}
function attach(){
  const pos=ev=>{const r=stage.getBoundingClientRect();return {x:ev.clientX-r.left,y:ev.clientY-r.top}};
  stage.oncontextmenu=ev=>ev.preventDefault();
  stage.onmousemove=ev=>{mouse=pos(ev);
    if(act&&act.pan){view.ox+=ev.movementX;view.oy+=ev.movementY}
    else if(act)actMove(mouse);
    draw()};
  stage.onmouseleave=()=>{mouse=null;draw()};
  stage.onmousedown=ev=>{
    const e=cache.get(cur);if(!e)return;const p=pos(ev);mouse=p;ev.preventDefault();
    if(ev.button!==0||ev.shiftKey){act={pan:true};return}
    const it=itemOf(cur,target),h=hit(it,p.x,p.y),tk=tkind(target);
    const k=e.fw/e.pw/view.s,f0=[(p.x-view.ox)*k,(p.y-view.oy)*k];
    if(h&&h.m!=='dot')act={m:h.m,h,it0:it,f0,x0:p.x,y0:p.y,moved:0};
    else if(tk==='box')act={m:'new',f0,x0:p.x,y0:p.y,moved:0};
    else act={m:tk==='dot'?'dot':'unk',f0,x0:p.x,y0:p.y,moved:0};
    if(act.m==='dot'||act.m==='unk')actMove(p);
    draw();
  };
  window.onmouseup=ev=>{
    if(!act)return;const a=act;act=null;
    if(a.pan){draw();return}
    const e=cache.get(cur);if(!e){draw();return}
    if(a.m==='unk'||a.m==='dot'){const p=pos(ev);act=a;actMove(p);const v=a.val;act=null;
      const m=8/view.s;const ix=(p.x-view.ox)/view.s,iy=(p.y-view.oy)/view.s;
      if(ix<-m||iy<-m||ix>e.pw+m||iy>e.ph+m){draw();return}
      edit(v);return}
    if(a.m==='new'&&a.val&&a.moved>4&&a.val.box[2]-a.val.box[0]>=4&&a.val.box[3]-a.val.box[1]>=4){edit(a.val);return}
    if((a.m==='move'||a.m==='resize')&&a.moved>2&&a.val){edit(a.val);return}
    draw();
  };
  window.onresize=()=>{if(B)resize()};
}
window.addEventListener('keydown',ev=>{
  if(!B||ev.ctrlKey||ev.metaKey||ev.altKey)return;const k=ev.key;
  if(k==='ArrowRight'||k===' '){advance(false)}
  else if(k==='Enter'){advance(true)}
  else if(k==='ArrowLeft'){go(cur-stride)}
  else if(k==='Home'){go(0)}else if(k==='End'){go(files.length-1)}
  else if(k==='1'||k==='2'||k==='3'){target=+k;layout();draw()}
  else if(k==='o'||k==='O'){occl()}
  else if(k==='Backspace'){clearPt()}
  else if(k==='t'||k==='T'){toggleProps()}
  else if(k==='z'||k==='Z'){fitMode=!fitMode;layout();draw()}
  else if(k==='s'||k==='S'){cycleStride()}
  else if(k==='l'||k==='L'){zoomL=zoomL%3+2;draw()}
  else if(k==='Escape'){showList()}
  else return;
  ev.preventDefault();
});
showList();
</script></body></html>
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('bursts_dir')
    ap.add_argument('out_csv')
    ap.add_argument('--host', default='127.0.0.1')
    ap.add_argument('--port', type=int, default=8108)
    ap.add_argument('--cache', default=os.path.join(tempfile.gettempdir(), 'label_points_cache'))
    a = ap.parse_args()
    store = Store(a.bursts_dir, a.out_csv, a.cache)
    if not store.bursts:
        sys.exit(f'no bursts (sub-folders with CR3 files) in {a.bursts_dir}')
    srv = ThreadingHTTPServer((a.host, a.port), make_handler(store, Warmer(store), Tracker(store, a.cache)))
    print(f'label_points: http://{a.host}:{a.port}/  {len(store.bursts)} bursts, csv {a.out_csv}', flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
