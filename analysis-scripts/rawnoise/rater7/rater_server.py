# THROWAWAY research code (RAW noise spike, round-7 phone rater, 2026-10-10). Not runtime code. Writes only picks.csv and
# picks.log.csv in --dir, both append-only. Serves only rater.html, items.json and img/*: strata.csv and the work folder stay
# private.
"""Server of the round-7 phone rater (BLIND: one wide crop per item, the grade soft / mid / sharp or no subject).

  python rater_server.py --host <lan ip> --port 8120 [--dir <rater folder>]

Default folder: $MAGPIE_SCRATCH/rater7 (items.json and img/ written by build_rater7.py).

  GET  /                the page (rater.html of this folder)
  GET  /items.json      the items: position, id, crop size and zone (nothing else: strata.csv holds the readings and stays private)
  GET  /img/<name>      images (name pattern <n>_x.jpg, the wide 100 % crop; <n>_e.png, the edge overlay of the same size)
  GET  /api/picks       {idx: pick} of every item that has a current pick
  POST /api/pick        {idx, pick}  pick is soft, mid, sharp, nosubject or skip; a new pick of the same item replaces the
                        earlier one when the file is read back (the last row of an item wins)
  POST /api/undo        {idx}  takes back the current pick of the item (an undo row)

picks.csv and picks.log.csv have the columns time, item, id, pick, undo. Every action appends one row to both files; an
undo row has undo = 1 and the pick it takes back. Nothing is ever rewritten or truncated: an existing file is read at start
and continued. The current state is the replay of picks.csv: a pick row sets the item, an undo row clears it.
"""

import argparse
import csv
import json
import os
import re
import signal
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
SCRATCH = os.environ.get('MAGPIE_SCRATCH', '.')
PICKS = ('soft', 'mid', 'sharp', 'nosubject', 'skip')
COLS = ['time', 'item', 'id', 'pick', 'undo']
IMG = re.compile(r'^\d+_(x\.jpg|e\.png)$')


class App:
    """Items and picks of one rater folder; every write is under a lock."""

    def __init__(self, d):
        self.dir = os.path.abspath(d)
        self.lock = threading.Lock()
        self.items = json.load(open(os.path.join(self.dir, 'items.json')))['items']
        self.csv = os.path.join(self.dir, 'picks.csv')
        self.log = os.path.join(self.dir, 'picks.log.csv')
        self.state = {}
        if os.path.isfile(self.csv):  # replay: a pick row sets the item, an undo row clears it
            with open(self.csv, newline='') as f:
                for r in csv.DictReader(f):
                    if r['undo'] == '1':
                        self.state.pop(int(r['item']), None)
                    else:
                        self.state[int(r['item'])] = r['pick']

    @staticmethod
    def append(path, row):
        new = not os.path.isfile(path)
        with open(path, 'a', newline='') as f:
            w = csv.DictWriter(f, COLS)
            if new:
                w.writeheader()
            w.writerow(row)
            f.flush()
            os.fsync(f.fileno())

    def picks(self):
        with self.lock:
            return dict(self.state)

    def add(self, idx, pick, undo):
        with self.lock:
            if undo:
                pick = self.state.pop(idx, '')
            else:
                self.state[idx] = pick
            row = dict(
                time=time.strftime('%Y-%m-%dT%H:%M:%S'), item=idx, id=self.items[idx]['id'], pick=pick, undo=int(undo)
            )
            self.append(self.csv, row)
            self.append(self.log, row)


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
            if p in ('/', '/index.html', '/rater.html'):
                return self.file(os.path.join(HERE, 'rater.html'), 'text/html; charset=utf-8')
            if p == '/items.json':
                return self.file(os.path.join(app.dir, 'items.json'), 'application/json')
            if p == '/api/picks':
                return self.send(200, json.dumps(app.picks()).encode())
            if p.startswith('/img/') and IMG.match(p[5:]):
                return self.file(
                    os.path.join(app.dir, 'img', p[5:]),
                    'image/png' if p.endswith('.png') else 'image/jpeg',
                    'max-age=3600',
                )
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
                if not 0 <= idx < len(app.items) or (not undo and pick not in PICKS):
                    raise ValueError('bad item or pick')
            except (ValueError, KeyError, TypeError) as e:
                return self.send(400, json.dumps({'error': str(e)}).encode())
            app.add(idx, pick, undo)
            self.send(200, b'{"ok":true}')

    return H


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', default='127.0.0.1')
    ap.add_argument('--port', type=int, default=8120)
    ap.add_argument('--dir', default=os.path.join(SCRATCH, 'rater7'))
    a = ap.parse_args()
    if a.host == '0.0.0.0':
        raise SystemExit('refusing 0.0.0.0: give the LAN address')
    app = App(a.dir)
    srv = ThreadingHTTPServer((a.host, a.port), make_handler(app))
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=srv.shutdown, daemon=True).start())
    print(f'rater on http://{a.host}:{a.port}/  ({len(app.items)} items, picks -> {app.csv})', flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
