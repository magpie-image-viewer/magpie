"""Page-side image-switch timing for the Magpie viewer, in headless Chrome over the DevTools protocol.

One scratch viewer (agent port 8101-8119) per session, one fresh Chrome profile per session. Modes:
  grid   browse mode: ArrowRight moves the selection, the preview is drawn on #pcanvas
  view   viewer open: ArrowRight switches the frame, the image is committed on #vcanvas
  viewz  view mode zoomed to 1:1, so every switch needs the full-size image
Cadence: slow = one press per --slow-ms; held = one press per --held-ms (about key auto-repeat).
Each session: cold traversal (new viewer process, so an empty server LRU; new profile, so an empty HTTP cache),
then --warm traversals of the same frames in the same page (warm server LRU, page caches, HTTP cache).

Method (times are performance.now() of the page unless stated):
  preview painted  requestAnimationFrame after drawFrame() of the target file's bitmap (not full size).
  overlays shown   requestAnimationFrame after afPanel(fr) (view) or renderInfo(fr) (grid).
  full-res shown   requestAnimationFrame after drawFrame() with V.full set (viewz only).
  A rAF callback runs at most one frame before the composite, so each paint time is an upper bound by one frame.
  Hooks replace window.<name> for the viewer's global functions and call the original; the viewer's own calls
  (bare identifiers) go through the hooks. Wrapped costs are inclusive and overlap (render contains drawFrame).
  Server wait = Resource Timing TTFB of the target /api/prvw or /api/full; decode proxy = paint - responseEnd.
  Fan-out = Resource Timing per press window; Network domain totals (wire bytes, canceled, cache hits) per traversal.
  Main-thread cost = CPU profile (Profiler domain, line ticks, 0.5 ms sampling) and longtask entries (>50 ms).

Usage (after `source` of the agent env file, so MAGPIE_PY and friends are set):
  python tools/bench_browse_page.py ROOT --scratch DIR [--port 8106] [--n 40] [--warm 6]
         [--modes grid,view,viewz] [--cadences slow,held] [--json PATH]
ROOT is a folder of CR3 files (read only). The scratch folder gets state/, profiles/, raw/, viewer.log, chrome.log.
"""

import argparse
import base64
import collections
import json
import math
import os
import shutil
import signal
import socket
import statistics
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
AGENT_PORTS = range(8101, 8120)  # test ports; 8052-8054, 8060 and 8061 belong to other viewers
NEVER_PORTS = {8052, 8053, 8054, 8060, 8061}
KEY = {'key': 'ArrowRight', 'code': 'ArrowRight', 'windowsVirtualKeyCode': 39, 'nativeVirtualKeyCode': 39}
ENTER = {'key': 'Enter', 'code': 'Enter', 'windowsVirtualKeyCode': 13, 'nativeVirtualKeyCode': 13}
IGNORE_NET = {'status', 'folder', 'engines', 'tracked'}  # polls of the page, not part of a switch
VIEWPORT = {'width': 1366, 'height': 768, 'deviceScaleFactor': 1, 'mobile': False}
API_TYPES = [
    ('/api/prvw', 'prvw'),
    ('/api/full', 'full'),
    ('/api/thumb', 'thumb'),
    ('/api/subject', 'subject'),
    ('/api/exif', 'exif'),
    ('/api/libview', 'libview'),
    ('/api/lineup', 'lineup'),
    ('/api/status', 'status'),
    ('/api/folder', 'folder'),
    ('/api/tracked', 'tracked'),
    ('/api/engines', 'engines'),
]

# Page-side hooks. Installed once per page load; they only record, and call the original function.
HOOK_JS = r"""
(() => {
  if (window.__hk) return 'exists';
  const H = window.__hk = { ev: [], lt: [], cost: {}, n: {}, err: 0 };
  const now = () => performance.now();
  const push = (k, o) => { o.k = k; o.t = now(); H.ev.push(o); };
  const paintAfter = (k, o) => requestAnimationFrame(() => { o.k = k + '_paint'; o.t = now(); H.ev.push(o); });
  const cost = (name, dt) => { H.cost[name] = (H.cost[name] || 0) + dt; H.n[name] = (H.n[name] || 0) + 1; };
  performance.setResourceTimingBufferSize(200000);
  new PerformanceObserver(l => { for (const e of l.getEntries()) H.lt.push([e.startTime, e.duration]); })
    .observe({ entryTypes: ['longtask'] });
  window.addEventListener('error', () => { H.err++; });
  window.addEventListener('keydown', e => push('key', { key: e.key, rep: e.repeat }), true);
  const timed = name => {
    if (typeof window[name] !== 'function') return;
    const orig = window[name];
    window[name] = function (...a) { const t0 = now(); try { return orig.apply(this, a); } finally { cost(name, now() - t0); } };
  };
  for (const n of ['render', 'drawStrip', 'exifUpdate', 'renderInfo', 'lvUpdate', 'afPanel', 'setRender', 'tbSync'])
    timed(n);
  const oSel = window.select;
  window.select = function (k, scroll) {
    const r = oSel.apply(this, arguments);
    push('sel', { idx: S.sel, file: S.view[S.sel] ? S.view[S.sel].file : null });
    return r;
  };
  const oPresent = window.present;
  window.present = function () { push('present', {}); return oPresent.apply(this, arguments); };
  const oCommit = window.commit;
  window.commit = function (fr, bmp, full) {
    push('commit', { file: fr ? fr.file : null, full: !!full });
    return oCommit.apply(this, arguments);
  };
  const oDF = window.drawFrame;
  window.drawFrame = function (cv, bmp, fr) {
    const t0 = now(); const r = oDF.apply(this, arguments); cost('drawFrame', now() - t0);
    if (bmp && cv && (cv.id === 'vcanvas' || cv.id === 'pcanvas')) {
      const o = { cv: cv.id, file: fr ? fr.file : null, full: cv.id === 'vcanvas' ? !!V.full : false, w: bmp.width };
      push('draw', o); paintAfter('draw', { cv: o.cv, file: o.file, full: o.full });
    }
    return r;
  };
  const oAF = window.afPanel;
  window.afPanel = function (fr) {
    const r = oAF.apply(this, arguments); const file = fr ? fr.file : null;
    push('afp', { file }); paintAfter('afp', { file }); return r;
  };
  const oRI = window.renderInfo;
  window.renderInfo = function (fr) {
    const r = oRI.apply(this, arguments); const file = fr ? fr.file : null;
    push('info', { file }); paintAfter('info', { file }); return r;
  };
  const oCIB = window.createImageBitmap;
  window.createImageBitmap = function (...a) {
    const t0 = now();
    return oCIB.apply(window, a).then(b => { cost('createImageBitmap', now() - t0); return b; });
  };
  return 'installed';
})()
"""

# Reads the hook log from index I0 (page events), longtasks from R0 (page time), and the resource entries from R0.
DUMP_JS = (
    "JSON.stringify({ev: window.__hk.ev.slice(I0), lt: window.__hk.lt.filter(x => x[0] >= R0),"
    " cost: window.__hk.cost, n: window.__hk.n, err: window.__hk.err, sel: S.sel, mode: S.mode,"
    " full: !!V.full, z: V.view ? V.view.z : null,"
    " res: performance.getEntriesByType('resource').filter(e => e.startTime >= R0).map(e => [e.name,"
    " e.initiatorType, e.startTime, e.responseStart, e.responseEnd, e.transferSize, e.encodedBodySize])})"
)


def url_type(u):
    """Map a URL to the endpoint name used in the report."""
    path = urllib.parse.urlsplit(u).path
    for pre, name in API_TYPES:
        if path.startswith(pre):
            return name
    return 'api_other' if path.startswith('/api/') else 'static'


def res_file(name):
    """The frame file name of an image URL (its p= parameter)."""
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(name).query)
    return q.get('p', [''])[0].rsplit('/', 1)[-1]


def nearest_rank(vals, p):
    v = sorted(vals)
    return round(v[max(0, math.ceil(p / 100 * len(v)) - 1)], 1)


def summ(vals):
    v = [x for x in vals if x is not None]
    return {
        'n': len(v),
        'p50': round(statistics.median(v), 1) if v else None,
        'p90': nearest_rank(v, 90) if v else None,
        'max': round(max(v), 1) if v else None,
    }


def http_get(port, path, timeout=10):
    """GET on the local port; None when nothing answers (startup waits use this)."""
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{port}{path}', timeout=timeout) as r:
            return r.read()
    except (OSError, urllib.error.URLError):
        return None


def jget(port, path, timeout=10):
    raw = http_get(port, path, timeout)
    return json.loads(raw) if raw else None


def wait_for(pred, timeout, what, interval=0.25):
    """Poll pred() until it returns a true value; raise TimeoutError after timeout seconds."""
    end = time.monotonic() + timeout
    while True:
        v = pred()
        if v:
            return v
        if time.monotonic() >= end:
            raise TimeoutError(f'{what}: not within {timeout} s')
        time.sleep(interval)


# ---- processes: start by Popen, stop by PID (SIGINT, then SIGTERM), descendants by PID -----------------------------


def children_map():
    kids = collections.defaultdict(list)
    for d in os.listdir('/proc'):
        if d.isdigit():
            try:
                with open(f'/proc/{d}/stat') as f:
                    ppid = int(f.read().rsplit(')', 1)[1].split()[1])
                kids[ppid].append(int(d))
            except (OSError, ValueError, IndexError):
                pass
    return kids


def tree(pid):
    kids, out, stack = children_map(), [], [pid]
    while stack:
        for c in kids.get(stack.pop(), []):
            out.append(c)
            stack.append(c)
    return out


def alive(pid):
    try:
        with open(f'/proc/{pid}/stat') as f:
            return f.read().rsplit(')', 1)[1].split()[0] != 'Z'
    except OSError:
        return False


def stop_tree(proc, waits=(10, 10)):
    """SIGINT to the process, then SIGTERM; then SIGTERM to its descendants still alive. Returns the count left."""
    pid = proc.pid
    kids = tree(pid)
    for sig, w in ((signal.SIGINT, waits[0]), (signal.SIGTERM, waits[1])):
        if proc.poll() is not None:
            break
        os.kill(pid, sig)
        try:
            proc.wait(timeout=w)
        except subprocess.TimeoutExpired:
            pass
    left = [p for p in kids if alive(p)]
    for p in left:
        os.kill(p, signal.SIGTERM)
    end = time.monotonic() + 10
    while any(alive(p) for p in left) and time.monotonic() < end:
        time.sleep(0.2)
    return sum(alive(p) for p in left)


class Viewer:
    """One scratch viewer process: --owner agent, scratch state dir and ratings file."""

    def __init__(self, a, state_dir):
        self.a, self.state_dir, self.proc = a, state_dir, None

    def start(self):
        a = self.a
        os.makedirs(self.state_dir, exist_ok=True)
        cmd = [
            a.py,
            os.path.join(a.src, 'af_viewer.py'),
            a.root,
            '--host',
            '127.0.0.1',
            '--port',
            str(a.port),
            '--owner',
            'agent',
            '--state-dir',
            self.state_dir,
            '--ratings',
            os.path.join(self.state_dir, 'ratings-scratch.csv'),
        ]
        with open(os.path.join(a.scratch, 'viewer.log'), 'ab') as log:
            self.proc = subprocess.Popen(cmd, cwd=a.src, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)

        def ready():
            if self.proc.poll() is not None:
                raise RuntimeError(f'viewer exited at start (code {self.proc.returncode}); see viewer.log')
            return http_get(a.port, '/api/engines', 5) is not None

        wait_for(ready, 120, 'viewer start', interval=0.5)


def wait_pass1(a):
    """Wait until the folder's analysis (pass 1) is done; the timing must not include analysis work."""
    q = urllib.parse.urlencode({'d': a.root})

    def done():
        st = jget(a.port, '/api/status?' + q, 30) or {}
        if st.get('state') in ('error', 'cancelled'):
            raise RuntimeError(f"pass 1 ended in state {st.get('state')}: {st.get('err')}")
        return st if st.get('state') == 'done' else None

    return wait_for(done, a.pass1_timeout, 'pass 1 of the folder', interval=2)


class Chrome:
    """One headless Chrome with its own profile and DevTools port."""

    def __init__(self, a, profile):
        self.a, self.profile, self.proc, self.ws = a, profile, None, None

    def start(self):
        a = self.a
        os.makedirs(self.profile, exist_ok=True)
        cmd = [
            a.chrome,
            '--headless=new',
            '--no-first-run',
            '--no-default-browser-check',
            '--disable-gpu',
            f'--user-data-dir={self.profile}',
            f'--remote-debugging-port={a.cdp_port}',
            '--window-size=1366,768',
            'about:blank',
        ]
        with open(os.path.join(a.scratch, 'chrome.log'), 'ab') as log:
            self.proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        wait_for(lambda: http_get(a.cdp_port, '/json/version', 5), 60, 'chrome DevTools', interval=0.5)

        def page_ws():
            for t in jget(a.cdp_port, '/json', 5) or []:
                if t.get('type') == 'page':
                    return t['webSocketDebuggerUrl']
            return None

        self.ws = wait_for(page_ws, 30, 'chrome page target', interval=0.5)
        self.version = (jget(a.cdp_port, '/json/version', 5) or {}).get('Browser', '?')


class CDP:
    """Minimal DevTools client over a stdlib WebSocket (client frames masked, text messages, ping/pong)."""

    def __init__(self, ws_url, timeout=30):
        u = urllib.parse.urlsplit(ws_url)
        self.sock = socket.create_connection((u.hostname, u.port), timeout=timeout)
        self.buf = bytearray()
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall(
            (
                f'GET {u.path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\nUpgrade: websocket\r\n'
                f'Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n'
            ).encode()
        )
        while b'\r\n\r\n' not in self.buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError('websocket handshake: connection closed')
            self.buf += chunk
        head, _, rest = bytes(self.buf).partition(b'\r\n\r\n')
        if b' 101 ' not in head.split(b'\r\n', 1)[0]:
            raise ConnectionError(f'websocket handshake refused: {head[:80]!r}')
        self.buf = bytearray(rest)
        self.sock.settimeout(None)
        self.lock, self.wlock, self.cv = threading.Lock(), threading.Lock(), threading.Condition()
        self.nid, self.resp, self.wanted, self.events, self.closed = 0, {}, set(), [], False
        self.thread = threading.Thread(target=self._reader, daemon=True)
        self.thread.start()

    def _need(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError('devtools socket closed')
            self.buf += chunk
        out = bytes(self.buf[:n])
        del self.buf[:n]
        return out

    def _send(self, op, data):
        n = len(data)
        hdr = bytearray([0x80 | op])
        if n < 126:
            hdr.append(0x80 | n)
        elif n < 65536:
            hdr.append(0x80 | 126)
            hdr += struct.pack('>H', n)
        else:
            hdr.append(0x80 | 127)
            hdr += struct.pack('>Q', n)
        mask = os.urandom(4)
        hdr += mask
        body = bytes(b ^ mask[i & 3] for i, b in enumerate(data))
        with self.wlock:
            self.sock.sendall(bytes(hdr) + body)

    def _reader(self):
        msg = bytearray()
        try:
            while True:
                b1, b2 = self._need(2)
                op, ln = b1 & 0x0F, b2 & 0x7F
                if ln == 126:
                    ln = struct.unpack('>H', self._need(2))[0]
                elif ln == 127:
                    ln = struct.unpack('>Q', self._need(8))[0]
                payload = self._need(ln)
                if op == 0x9:
                    self._send(0xA, payload)
                elif op == 0x8:
                    break
                elif op in (0x0, 0x1):
                    msg += payload
                    if b1 & 0x80:
                        obj = json.loads(bytes(msg))
                        msg = bytearray()
                        with self.cv:
                            if 'id' in obj:
                                if obj['id'] in self.wanted:
                                    self.resp[obj['id']] = obj
                            else:
                                self.events.append((obj.get('method', ''), obj.get('params', {})))
                            self.cv.notify_all()
        except (OSError, ConnectionError, ValueError):
            pass
        finally:
            with self.cv:
                self.closed = True
                self.cv.notify_all()

    def send(self, method, params=None):
        """Fire and forget (key events: the reply is not waited for, the order on the socket is kept)."""
        with self.lock:
            self.nid += 1
            i = self.nid
        self._send(0x1, json.dumps({'id': i, 'method': method, 'params': params or {}}).encode())

    def call(self, method, params=None, timeout=60):
        with self.lock:
            self.nid += 1
            i = self.nid
        with self.cv:
            self.wanted.add(i)
        self._send(0x1, json.dumps({'id': i, 'method': method, 'params': params or {}}).encode())
        end = time.monotonic() + timeout
        with self.cv:
            while i not in self.resp:
                if self.closed:
                    raise ConnectionError(f'{method}: devtools closed')
                rem = end - time.monotonic()
                if rem <= 0:
                    raise TimeoutError(f'{method}: no reply in {timeout} s')
                self.cv.wait(rem)
            r = self.resp.pop(i)
            self.wanted.discard(i)
        if 'error' in r:
            raise RuntimeError(f'{method}: {r["error"]}')
        return r.get('result', {})

    def snapshot(self, start):
        with self.cv:
            return list(self.events[start:])

    def close(self):
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()


def ev(cdp, expr):
    """Runtime.evaluate by value; a page exception raises."""
    r = cdp.call('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': False})
    if 'exceptionDetails' in r:
        raise RuntimeError(f'page: {expr[:70]}: {r["exceptionDetails"].get("text")}')
    return r.get('result', {}).get('value')


def press(cdp, spec):
    for typ in ('keyDown', 'keyUp'):
        cdp.send('Input.dispatchKeyEvent', dict(spec, type=typ))


def pending_net(events):
    """Requests started and not finished or failed (page polls excluded)."""
    open_ids = set()
    for m, p in events:
        if m == 'Network.requestWillBeSent' and url_type(p['request']['url']) not in IGNORE_NET:
            open_ids.add(p['requestId'])
        elif m in ('Network.loadingFinished', 'Network.loadingFailed'):
            open_ids.discard(p.get('requestId'))
    return len(open_ids)


def settle(cdp, net0, quiet=2.5, cap=40.0):
    """Wait until the hook log has not grown for quiet seconds and no page request is open. True when settled."""
    end = time.monotonic() + cap
    last, since = None, time.monotonic()
    while time.monotonic() < end:
        n = ev(cdp, 'window.__hk.ev.length')
        if n != last:
            last, since = n, time.monotonic()
        if time.monotonic() - since >= quiet and pending_net(cdp.snapshot(net0)) == 0:
            return True
        time.sleep(0.2)
    return False


def net_summary(events):
    """Per endpoint: requests, finished wire bytes, canceled and failed loads, cache hits, non-200 answers."""
    rq, agg = {}, collections.defaultdict(collections.Counter)
    for m, p in events:
        if m == 'Network.requestWillBeSent':
            t = rq[p['requestId']] = url_type(p['request']['url'])
            agg[t]['requests'] += 1
        elif m == 'Network.loadingFinished':
            t = rq.get(p.get('requestId'), '?')
            agg[t]['finished'] += 1
            agg[t]['wire_bytes'] += int(p.get('encodedDataLength', 0))
        elif m == 'Network.loadingFailed':
            t = rq.get(p.get('requestId'), '?')
            agg[t]['canceled' if p.get('canceled') else 'failed'] += 1
        elif m == 'Network.requestServedFromCache':
            agg[rq.get(p.get('requestId'), '?')]['from_cache'] += 1
        elif m == 'Network.responseReceived' and p['response'].get('status') != 200:
            agg[rq.get(p.get('requestId'), '?')]['status_' + str(p['response'].get('status'))] += 1
    return {k: dict(v) for k, v in sorted(agg.items())}


def profile_top(prof, top=12):
    """Self samples per source line (positionTicks when present, else the function's first line)."""
    nodes = {n['id']: n for n in prof['nodes']}
    total = len(prof.get('samples', []))
    ticks = collections.Counter()
    for nid, c in collections.Counter(prof.get('samples', [])).items():
        n = nodes.get(nid)
        if n is None:
            continue
        cf = n['callFrame']
        label = (cf['functionName'] or '(anon)', (cf['url'].rsplit('/', 1)[-1] or 'index.html') if cf['url'] else '-')
        pt = n.get('positionTicks') or []
        if pt:
            for x in pt:
                ticks[label + (x['line'],)] += x['ticks']
        else:
            ticks[label + (cf['lineNumber'] + 1,)] += c
    # V8 pseudo-frames are not costs: they are left out of the ranking and their share is returned apart
    pseudo = ('(idle)', '(program)', '(garbage collector)')
    idle = sum(c for k, c in ticks.items() if k[0] in pseudo)
    rows = [
        {'fn': k[0], 'file': k[1], 'line': k[2], 'pct': round(100.0 * c / total, 2) if total else 0.0}
        for k, c in ticks.most_common()
        if k[0] not in pseudo
    ][:top]
    return total, rows, round(100.0 * idle / total, 2) if total else 0.0


def fn_line(prof, name):
    """First line (1-based) of the first profile node named name, for the served-line check."""
    for n in prof['nodes']:
        cf = n['callFrame']
        if cf['functionName'] == name and cf['url']:
            return cf['lineNumber'] + 1
    return None


def cpu_model():
    """CPU model name from /proc/cpuinfo, recorded with every report."""
    with open('/proc/cpuinfo') as f:
        for line in f:
            if line.startswith('model name'):
                return line.split(':', 1)[1].strip()
    return '?'


def governor():
    """CPU frequency governor of cpu0 (the noise source the report must show), or '?' when not exposed."""
    path = '/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor'
    if not os.path.exists(path):
        return '?'
    with open(path) as f:
        return f.read().strip()


def loadavg():
    with open('/proc/loadavg') as f:
        return f.read().split()[:3]


def analyze(d, mode, n, sel0):
    """Per press: preview, overlay and full-res times, server wait, decode proxy, fan-out; then the summaries."""
    evs = d['ev']
    want_cv = 'pcanvas' if mode == 'grid' else 'vcanvas'
    keys = [e['t'] for e in evs if e['k'] == 'key' and e.get('key') == 'ArrowRight']
    sels = [e for e in evs if e['k'] == 'sel']
    draws = [e for e in evs if e['k'] == 'draw_paint']
    ovl = [e for e in evs if e['k'] in ('afp_paint', 'info_paint')]
    res = d['res']
    presses = []
    for k, tk in enumerate(keys):
        nxt = keys[k + 1] if k + 1 < len(keys) else math.inf
        prv = keys[k - 1] if k > 0 else tk - 5000
        s = next((e for e in sels if tk <= e['t'] < nxt), None)
        f = s['file'] if s else None
        rec = {'k': k, 'file': f}
        if f is None:
            presses.append(rec)
            continue
        p = next((e for e in draws if e['cv'] == want_cv and e['file'] == f and not e['full'] and e['t'] >= tk), None)
        o = next((e for e in ovl if e['file'] == f and e['t'] >= tk), None)
        fu = next((e for e in draws if e['cv'] == 'vcanvas' and e['file'] == f and e['full'] and e['t'] >= tk), None)
        rec['preview_ms'] = round(p['t'] - tk, 1) if p else None
        rec['preview_late'] = bool(p and p['t'] >= nxt)
        rec['overlay_ms'] = round(o['t'] - tk, 1) if o else None
        rec['full_ms'] = round(fu['t'] - tk, 1) if fu else None
        pv = next((r for r in res if url_type(r[0]) == 'prvw' and res_file(r[0]) == f and r[2] >= prv), None)
        fe = next((r for r in res if url_type(r[0]) == 'full' and res_file(r[0]) == f and r[2] >= prv), None)
        rec['prvw_ttfb_ms'] = round(pv[3] - pv[2], 1) if pv and pv[4] > 0 else None
        rec['prvw_cached'] = bool(pv and pv[5] == 0)
        rec['prvw_decode_ms'] = round(p['t'] - pv[4], 1) if p and pv and pv[4] > 0 else None
        rec['full_ttfb_ms'] = round(fe[3] - fe[2], 1) if fe and fe[4] > 0 else None
        win = [r for r in res if tk <= r[2] < nxt]
        rec['fanout'] = dict(collections.Counter(url_type(r[0]) for r in win))
        rec['res_bytes'] = sum(r[5] for r in win)
        presses.append(rec)
    sel_end = d['sel']
    cost_ms = {k: round(v, 1) for k, v in d['cost'].items()}
    lt = [x[1] for x in d['lt']]
    fan = collections.Counter()
    for r in presses:
        fan.update(r.get('fanout', {}))
    med_fan = {t: statistics.median([r.get('fanout', {}).get(t, 0) for r in presses]) for t in fan}
    out = {
        'presses': presses,
        'n_keys': len(keys),
        'n_sel': len(sels),
        'sel_start': sel0,
        'sel_end': sel_end,
        'preview': summ([r['preview_ms'] for r in presses]),
        'preview_never': sum(1 for r in presses if r.get('file') and r['preview_ms'] is None),
        'preview_late': sum(1 for r in presses if r.get('preview_late')),
        'overlay': summ([r['overlay_ms'] for r in presses]),
        'full': summ([r['full_ms'] for r in presses]),
        'prvw_ttfb': summ([r['prvw_ttfb_ms'] for r in presses]),
        'prvw_cached': sum(1 for r in presses if r.get('prvw_cached')),
        'prvw_decode': summ([r['prvw_decode_ms'] for r in presses]),
        'full_ttfb': summ([r['full_ttfb_ms'] for r in presses]),
        'fanout_median_per_press': med_fan,
        'res_bytes_median_per_press': statistics.median([r.get('res_bytes', 0) for r in presses]) if presses else 0,
        'commits': sum(1 for e in evs if e['k'] == 'commit'),
        'longtask': {'n': len(lt), 'sum_ms': round(sum(lt), 1), 'max_ms': round(max(lt), 1) if lt else 0.0},
        'cost_ms_inclusive': cost_ms,
        'cost_n': d['n'],
        'page_errors': d['err'],
    }
    return out


def traverse(cdp, a, mode, cadence_ms, label, rawdir):
    """One traversal: n ArrowRight presses at the cadence, settle, then collect the page log and the profile."""
    i0 = ev(cdp, 'window.__hk.ev.length')
    r0 = ev(cdp, 'performance.now()')
    sel0 = ev(cdp, 'S.sel')
    cost0 = ev(cdp, 'JSON.stringify({c: window.__hk.cost, n: window.__hk.n})')
    net0 = len(cdp.events)
    load = loadavg()
    cdp.call('Profiler.start')
    t0 = time.monotonic()
    for k in range(a.n):
        due = t0 + k * cadence_ms / 1000.0
        if due > time.monotonic():
            time.sleep(due - time.monotonic())
        press(cdp, KEY)
    settled = settle(cdp, net0, quiet=2.5 if mode == 'viewz' else 1.5)
    prof = cdp.call('Profiler.stop')['profile']
    d = json.loads(ev(cdp, DUMP_JS.replace('I0', str(i0)).replace('R0', str(r0))))
    before = json.loads(cost0)
    d['cost'] = {k: v - before['c'].get(k, 0) for k, v in d['cost'].items()}
    d['n'] = {k: v - before['n'].get(k, 0) for k, v in d['n'].items()}
    d['files'] = a.files
    evs = cdp.snapshot(net0)
    exc = sum(1 for m, _ in evs if m == 'Runtime.exceptionThrown')
    out = analyze(d, mode, a.n, sel0)
    out.update(
        {
            'label': label,
            'mode': mode,
            'cadence_ms': cadence_ms,
            'settled': settled,
            'load_1_5_15': load,
            'exceptions': exc,
            'net': net_summary(evs),
            'wall_s': round(time.monotonic() - t0, 2),
        }
    )
    prof_total, top, idle_pct = profile_top(prof)
    out['profile_samples'] = prof_total
    out['profile_top'] = top
    out['profile_idle_pct'] = idle_pct
    out['fn_line_check'] = {'afPanel_profile_line': fn_line(prof, 'afPanel'), 'raw_key_count': len(d['ev'])}
    with open(os.path.join(rawdir, label + '.json'), 'w') as f:
        json.dump({'data': d, 'profile': prof}, f)
    return out


def setup(cdp):
    for m in ('Page.enable', 'Runtime.enable', 'Network.enable', 'Profiler.enable'):
        cdp.call(m)
    cdp.call('Profiler.setSamplingInterval', {'interval': 500})
    cdp.call('Emulation.setDeviceMetricsOverride', VIEWPORT)


def open_page(cdp, a):
    """Load the folder in a fresh page, wait for its frame list, install hooks, select frame 0."""
    cdp.call('Page.navigate', {'url': 'about:blank'})
    time.sleep(0.3)
    cdp.call('Page.navigate', {'url': f'http://127.0.0.1:{a.port}/#d={urllib.parse.quote(a.root, safe="")}'})
    wait_for(
        lambda: ev(cdp, '!!(typeof S !== "undefined" && S.view && S.view.length > 0)'),
        180,
        'folder list in page',
        interval=0.5,
    )
    ev(cdp, HOOK_JS)
    ev(cdp, 'select(0, true)')


def run_session(a, mode, cadence, sdir):
    """One viewer process and one Chrome profile: cold traversal, then warm traversals (A/A repeats)."""
    tag = f'{mode}-{cadence}'
    rawdir = os.path.join(a.scratch, 'raw', tag)
    os.makedirs(rawdir, exist_ok=True)
    cad = a.slow_ms if cadence == 'slow' else a.held_ms
    sess = {'mode': mode, 'cadence': cadence, 'cadence_ms': cad, 'traversals': []}
    viewer = Viewer(a, sdir)
    try:
        viewer.start()
        wait_pass1(a)
        chrome = Chrome(a, os.path.join(a.scratch, 'profiles', tag))
        try:
            chrome.start()
            sess['chrome_version'] = chrome.version
            sess['chrome_pid'] = chrome.proc.pid
            cdp = CDP(chrome.ws)
            try:
                setup(cdp)
                open_page(cdp, a)
                files = json.loads(ev(cdp, 'JSON.stringify(S.view.map(f => f.file))'))
                a.files = files
                if len(files) < a.n + 1:
                    raise RuntimeError(f'folder has {len(files)} frames, need {a.n + 1}')
                sess['page_dir_ok'] = ev(cdp, 'S.dir') == a.root
                wait_for(lambda: ev(cdp, 'S.sel === 0'), 30, 'selection on frame 0', interval=0.25)
                if mode in ('view', 'viewz'):
                    press(cdp, ENTER)
                    wait_for(lambda: ev(cdp, "S.mode === 'view' && !!V.bmpKey && !!V.view"), 60, 'viewer open')
                    settle(cdp, 0)
                if mode == 'viewz':
                    ev(
                        cdp,
                        "(() => { const cv = document.getElementById('vcanvas'); zoomAt(1, cv.width / 2, cv.height / 2, false, false); return true; })()",
                    )
                    settle(cdp, 0)
                    sess['zoom'] = {'full': ev(cdp, '!!V.full'), 'z': ev(cdp, 'V.view.z')}
                for i in range(1 + a.warm):
                    if i:
                        ev(cdp, 'select(0, true)')
                        settle(cdp, 0)
                    label = 'cold' if i == 0 else f'warm{i}'
                    sess['traversals'].append(traverse(cdp, a, mode, cad, label, rawdir))
                    print(f'  {tag} {label}: preview p50 {sess["traversals"][-1]["preview"]["p50"]} ms', flush=True)
            finally:
                cdp.close()
        finally:
            sess['chrome_left'] = stop_tree(chrome.proc)
    finally:
        sess['viewer_left'] = stop_tree(viewer.proc)
    return sess


def aa_spread(sessions):
    """A/A: spread of the warm p50 values of each slow session (warm repeats of the same run)."""
    out = {}
    for s in sessions:
        if s['cadence'] != 'slow':
            continue
        warm = [t for t in s['traversals'] if t['label'] != 'cold']
        for key in ('preview', 'overlay'):
            p50 = [t[key]['p50'] for t in warm if t[key]['p50'] is not None]
            if len(p50) >= 2:
                med = statistics.median(p50)
                out[f"{s['mode']}.{key}"] = {
                    'warm_p50': p50,
                    'min': min(p50),
                    'max': max(p50),
                    'spread_pct_of_median': round(100 * (max(p50) - min(p50)) / med, 1) if med else None,
                }
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__.split('\n')[1], formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument('root', help='folder of CR3 files (read only)')
    ap.add_argument('--scratch', required=True, help='scratch folder for state, profiles, raw data and the report')
    ap.add_argument('--port', type=int, default=8106, help='test port 8101-8119 (default %(default)s)')
    ap.add_argument('--cdp-port', type=int, default=9391, help='Chrome DevTools port (default %(default)s)')
    ap.add_argument('--n', type=int, default=40, help='presses per traversal (default %(default)s)')
    ap.add_argument('--warm', type=int, default=6, help='warm traversals after the cold one (default %(default)s)')
    ap.add_argument('--modes', default='grid,view', help='grid, view, viewz (default %(default)s)')
    ap.add_argument('--cadences', default='slow,held', help='slow, held (default %(default)s)')
    ap.add_argument('--slow-ms', type=int, default=1500, help='slow cadence, ms between presses (default %(default)s)')
    ap.add_argument(
        '--held-ms', type=int, default=80, help='held-key cadence, ms between presses (default %(default)s)'
    )
    ap.add_argument('--src', default=REPO, help='source tree to run (default: this worktree)')
    ap.add_argument('--py', default=os.environ.get('MAGPIE_PY', sys.executable), help="the viewer's python")
    ap.add_argument(
        '--chrome',
        default=shutil.which('google-chrome-stable') or shutil.which('google-chrome') or shutil.which('chromium'),
        help='Chrome executable',
    )
    ap.add_argument(
        '--pass1-timeout', type=float, default=1800, help='seconds to wait for pass 1 (default %(default)s)'
    )
    ap.add_argument('--json', help='report path (default <scratch>/page-report.json)')
    a = ap.parse_args(argv)
    if a.port not in AGENT_PORTS or a.port in NEVER_PORTS:
        ap.error(f'port {a.port} is not an agent test port (8101-8119)')
    if a.cdp_port in NEVER_PORTS or a.cdp_port == 9381:
        ap.error(f'DevTools port {a.cdp_port} is in use by another session')
    if not os.path.isdir(a.root):
        ap.error(f'root {a.root} is not a folder')
    if not a.chrome:
        ap.error('no Chrome found: pass --chrome')
    if http_get(a.port, '/api/engines', 3) is not None:
        ap.error(f'port {a.port} already answers: refuse to attach to it')
    a.root = os.path.abspath(a.root)
    a.scratch = os.path.abspath(a.scratch)
    os.makedirs(a.scratch, exist_ok=True)
    sdir = os.path.join(a.scratch, 'state')  # analysis cache kept; each session is a new viewer process
    modes = [m for m in a.modes.split(',') if m]
    cadences = [c for c in a.cadences.split(',') if c]
    report = {
        'config': {k: v for k, v in vars(a).items() if k != 'files'},
        'host': {
            'cpu': cpu_model(),
            'loadavg_start': loadavg(),
            'governor': governor(),
        },
        'sessions': [],
    }
    json_path = a.json or os.path.join(a.scratch, 'page-report.json')
    print(f'pass 1 and sessions: modes {modes}, cadences {cadences}, n {a.n}, warm {a.warm}', flush=True)
    for mode in modes:
        for cadence in cadences:
            report['sessions'].append(run_session(a, mode, cadence, sdir))
            with open(json_path, 'w') as f:
                json.dump(report, f, indent=1)
    report['aa'] = aa_spread(report['sessions'])
    with open(json_path, 'w') as f:
        json.dump(report, f, indent=1)
    print(json.dumps(report['aa'], indent=None)[:600])
    print('report', json_path)
    return 0


if __name__ == '__main__':
    sys.exit(main())
