"""The rater server: standard library only, one round folder.

  python -m raterkit serve <round dir> [--host ADDR] [--port N] [--detach]
  python -m raterkit status <round dir>
  python -m raterkit stop <round dir>

It serves exactly: the page (page.html of this package), config.json and items.json of the round folder, `img/<n>_x.jpg`,
`img/<n>_h.png` and `img/<n>_c<key>.jpg`, and the API

  GET  /api/picks   {idx: pick} of every item with a current pick
  POST /api/pick    {idx, pick}  pick is a button value, a card key or skip (as config.json allows); a later pick of the same
                    item replaces the earlier one when the file is read back (the last row wins)
  POST /api/undo    {idx}  takes back the current pick of the item (an undo row)

Tap mode (config mode = tap) adds GET /api/taps ({idx: [cx, cy, zoom]} of the items whose current pick is a tap) and lets a
`next` pick carry x, y (the tapped point in crop pixels) and zoom (the page scale). The server maps the point to the stored
frame with the item's crop window and orientation from the private strata.csv and records cx, cy, fx, fy, zoom in picks.csv
(columns TAP_COLS); `noeye` and `cant` carry no point. Rounds of the other modes keep the five columns.

Nothing else is reachable: strata.csv, server.json, picks files and the work folders stay private. picks.csv and
picks.log.csv (columns time, item, id, pick, undo) are append-only: every action appends one row to both, nothing is ever
rewritten, and an existing file is read at start and continued. The state is the replay of picks.csv.

The bind address is the host of server.json (written by items.build from the config: 'auto' = the Wi-Fi address) or --host.
0.0.0.0 and other unspecified addresses are refused. The server prints the ufw command that opens the port to the local
network only. `serve --detach` starts it in the background (log server.log, PID in server.pid); `stop` ends it by PID
(interrupt, then terminate); `status` shows the PID, the address and the answered count.
"""

import argparse
import csv
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import crop, net

HERE = os.path.dirname(os.path.abspath(__file__))
COLS = ['time', 'item', 'id', 'pick', 'undo']
TAP_COLS = COLS + ['cx', 'cy', 'fx', 'fy', 'zoom']  # tap mode: crop px, stored-frame px, page scale
IMG = re.compile(r'^\d+_(x\.jpg|h\.png|c[a-z0-9]+\.jpg)$')
CTYPE = {'.jpg': 'image/jpeg', '.png': 'image/png'}


class App:
    """Items, allowed picks and picks of one round folder; every write is under a lock."""

    def __init__(self, d):
        self.dir = os.path.abspath(d)
        self.lock = threading.Lock()
        self.items = json.load(open(os.path.join(self.dir, 'items.json')))['items']
        cfg = json.load(open(os.path.join(self.dir, 'config.json')))
        self.tap = cfg.get('mode') == 'tap'
        self.cols = TAP_COLS if self.tap else COLS
        self.allowed = {b['value'] for b in cfg['buttons']} | {c['key'] for c in cfg['cards']}
        if cfg['skip']:
            self.allowed.add('skip')
        self.csv = os.path.join(self.dir, 'picks.csv')
        self.log = os.path.join(self.dir, 'picks.log.csv')
        self.state = replay(self.csv)
        self.last = replay_rows(self.csv)
        self.geom = tap_geometry(self.dir) if self.tap else {}

    def append(self, path, row):
        new = not os.path.isfile(path)
        with open(path, 'a', newline='') as f:
            w = csv.DictWriter(f, self.cols, restval='')
            if new:
                w.writeheader()
            w.writerow(row)
            f.flush()
            os.fsync(f.fileno())

    def picks(self):
        with self.lock:
            return dict(self.state)

    def taps(self):
        with self.lock:
            return {i: [float(r['cx']), float(r['cy']), float(r['zoom'])] for i, r in self.last.items()
                    if i in self.state and r.get('cx') not in (None, '')}  # fmt: skip

    def add(self, idx, pick, undo, tap=None):
        """append one pick (or undo) row; tap = (x, y, zoom) in crop px for a tap-mode `next` pick"""
        with self.lock:
            if undo:
                pick = self.state.pop(idx, '')
            else:
                self.state[idx] = pick
            row = dict(
                time=time.strftime('%Y-%m-%dT%H:%M:%S'), item=idx, id=self.items[idx]['id'], pick=pick, undo=int(undo)
            )
            if tap is not None:
                win, ori = self.geom[idx]
                fx, fy = crop.to_frame(win, ori, tap[0], tap[1])
                row.update(cx='%.1f' % tap[0], cy='%.1f' % tap[1], fx='%.1f' % fx, fy='%.1f' % fy, zoom='%.3f' % tap[2])
            if undo:
                self.last.pop(idx, None)
            else:
                self.last[idx] = row
            self.append(self.csv, row)
            self.append(self.log, row)


def tap_geometry(d):
    """{item: (crop window (x0, y0, x1, y1) in the stored frame, orientation text)} from the private strata.csv of a tap round"""
    out = {}
    with open(os.path.join(d, 'strata.csv'), newline='') as f:
        for r in csv.DictReader(f):
            out[int(r['idx'])] = (tuple(int(v) for v in r['crop_win'].split(',')), r['orientation'])
    return out


def replay_rows(path):
    """{item: row dict} of the current pick of every item of a picks.csv (the last row wins, an undo row clears it)"""
    state = {}
    if os.path.isfile(path):
        with open(path, newline='') as f:
            for r in csv.DictReader(f):
                if r['undo'] == '1':
                    state.pop(int(r['item']), None)
                else:
                    state[int(r['item'])] = r
    return state


def replay(path):
    """{item: pick} of a picks.csv: a pick row sets the item, an undo row clears it (empty when the file is missing)"""
    state = {}
    if os.path.isfile(path):
        with open(path, newline='') as f:
            for r in csv.DictReader(f):
                if r['undo'] == '1':
                    state.pop(int(r['item']), None)
                else:
                    state[int(r['item'])] = r['pick']
    return state


def make_handler(app):
    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def send(self, code, body, ctype='application/json', cache='no-store'):
            self.send_response(code)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', cache)
            self.end_headers()
            self.wfile.write(body)

        def file(self, p, ctype, cache='no-store'):
            try:
                with open(p, 'rb') as f:
                    self.send(200, f.read(), ctype, cache)
            except OSError:
                self.send(404, b'not found', 'text/plain')

        def do_GET(self):
            p = self.path.split('?')[0]
            if p in ('/', '/index.html'):
                return self.file(os.path.join(HERE, 'page.html'), 'text/html; charset=utf-8')
            if p in ('/items.json', '/config.json'):
                return self.file(os.path.join(app.dir, p[1:]), 'application/json')
            if p == '/api/picks':
                return self.send(200, json.dumps(app.picks()).encode())
            if p == '/api/taps' and app.tap:
                return self.send(200, json.dumps(app.taps()).encode())
            if p.startswith('/img/') and IMG.match(p[5:]):
                return self.file(os.path.join(app.dir, 'img', p[5:]), CTYPE[os.path.splitext(p)[1]], 'max-age=86400')
            self.send(404, b'not found', 'text/plain')

        def do_POST(self):
            p = self.path.split('?')[0]
            if p not in ('/api/pick', '/api/undo'):
                return self.send(404, b'not found', 'text/plain')
            try:
                j = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))))
                idx = int(j['idx'])
                undo = p == '/api/undo'
                pick = '' if undo else j['pick']
                if not 0 <= idx < len(app.items) or (not undo and pick not in app.allowed):
                    raise ValueError('bad item or pick')
                tap = None
                if app.tap and pick == 'next':  # the confirm button needs the tapped point, inside the crop
                    w, h = app.items[idx]['x']['size']
                    tap = (float(j['x']), float(j['y']), float(j['zoom']))
                    if not (0 <= tap[0] <= w and 0 <= tap[1] <= h and tap[2] > 0):
                        raise ValueError('tap outside the crop')
            except (ValueError, KeyError, TypeError) as e:
                return self.send(400, json.dumps({'error': str(e)}).encode())
            app.add(idx, pick, undo, tap)
            self.send(200, b'{"ok":true}')

    return H


def pid_path(d):
    return os.path.join(os.path.abspath(d), 'server.pid')


def read_pid(d):
    """(pid, host, port) of the server file of a round folder, or None"""
    try:
        t = open(pid_path(d)).read().split()
        return int(t[0]), t[1], int(t[2])
    except (OSError, ValueError, IndexError):
        return None


def alive(pid):
    """True when a process with this PID exists (and, on Linux, runs raterkit)"""
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:
        with open('/proc/%d/cmdline' % pid, 'rb') as f:
            return b'raterkit' in f.read()
    except OSError:
        return True


def serve(d, host=None, port=None, detach=False):
    """run the server of round folder d in the foreground (or start it in the background); host defaults to server.json"""
    d = os.path.abspath(d)
    sj = {}
    try:
        sj = json.load(open(os.path.join(d, 'server.json')))
    except OSError:
        pass
    host = net.resolve_host(host or sj.get('host', 'auto'))
    port = int(port or sj.get('port', 8120))
    old = read_pid(d)
    if old and alive(old[0]):
        raise SystemExit('already running: pid %d on %s:%d (python -m raterkit stop %s)' % (*old, d))
    if detach:
        log = open(os.path.join(d, 'server.log'), 'ab')
        p = subprocess.Popen([sys.executable, '-m', 'raterkit', 'serve', d, '--host', host, '--port', str(port)],
                             stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True,
                             cwd=os.path.dirname(HERE))  # fmt: skip
        for _ in range(50):
            time.sleep(0.1)
            if read_pid(d) and read_pid(d)[0] == p.pid:
                break
            if p.poll() is not None:
                raise SystemExit('server exited at start, see %s' % os.path.join(d, 'server.log'))
        print('started pid %d on http://%s:%d/' % (p.pid, host, port))
        return
    app = App(d)
    srv = ThreadingHTTPServer((host, port), make_handler(app))
    with open(pid_path(d), 'w') as f:
        f.write('%d %s %d\n' % (os.getpid(), host, port))
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=srv.shutdown, daemon=True).start())
    print('rater on http://%s:%d/  (%d items, picks -> %s)' % (host, port, len(app.items), app.csv), flush=True)
    uf = net.ufw_command(host, port)
    if uf:
        print(
            'open the port to the local network only (run it yourself):\n  %s\nclose it again with:\n  %s' % uf,
            flush=True,
        )
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        try:
            os.remove(pid_path(d))
        except OSError:
            pass


def status(d):
    """print the state of the round folder's server; -> True when it runs"""
    pid = read_pid(d)
    state = replay(os.path.join(d, 'picks.csv'))
    n = len(json.load(open(os.path.join(d, 'items.json')))['items'])
    if not pid or not alive(pid[0]):
        print('not running; answered %d / %d' % (len(state), n))
        return False
    got = ''
    try:
        with urllib.request.urlopen('http://%s:%d/api/picks' % (pid[1], pid[2]), timeout=3) as r:
            got = '; answered %d / %d' % (len(json.load(r)), n)
    except Exception as e:
        got = '; no answer from the port (%s)' % e
    print('running pid %d on http://%s:%d/%s' % (*pid, got))
    return True


def stop(d):
    """end the round's server by PID: interrupt, then terminate; every wait is bounded; -> True when it is gone"""
    pid = read_pid(d)
    if not pid or not alive(pid[0]):
        print('not running')
        try:
            os.remove(pid_path(d))
        except OSError:
            pass
        return True
    for sig in (signal.SIGINT, signal.SIGTERM):
        os.kill(pid[0], sig)
        for _ in range(50):
            time.sleep(0.1)
            if not alive(pid[0]):
                print('stopped pid %d' % pid[0])
                try:
                    os.remove(pid_path(d))
                except OSError:
                    pass
                return True
    print('pid %d did not stop' % pid[0])
    return False


def main(argv=None):
    ap = argparse.ArgumentParser(prog='raterkit')
    ap.add_argument('cmd', choices=('serve', 'status', 'stop'))
    ap.add_argument('dir')
    ap.add_argument('--host')
    ap.add_argument('--port', type=int)
    ap.add_argument('--detach', action='store_true')
    a = ap.parse_args(argv)
    if a.cmd == 'serve':
        serve(a.dir, a.host, a.port, a.detach)
    elif a.cmd == 'status':
        status(a.dir)
    else:
        stop(a.dir)
