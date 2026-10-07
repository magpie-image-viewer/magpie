# THROWAWAY research code (RAW noise spike, round-5 phone rater, 2026-10-07). Not runtime code. Writes only picks.csv
# and picks.log.csv in --dir. Serves only rater.html, items.json and img/*: strata.csv and the work folder stay private.
"""Server of the round-5 BLIND phone rater (a human grade of one frame per screen: soft, mid, sharp or skip).

  python rater_server.py --host <lan ip> --port 8122 [--dir <rater folder>]

Default folder: $MAGPIE_SCRATCH/rawnoise/rater5 (items.json and img/ written by build_rater5.py).

  GET  /                the page (rater.html of this folder)
  GET  /items.json      the blind items: position, image names, crop scale. No file name, ISO, reading or score.
  GET  /img/<name>      crops (name pattern <n>_c.jpg, <n>_w.jpg)
  GET  /api/picks       {idx: grade} of every graded or skipped item
  POST /api/pick        {idx, grade}  grade is soft, mid, sharp or skip; one row per item in picks.csv (a new pick of
                        the same item overwrites it); every action is also appended to picks.log.csv
  POST /api/undo        {idx}  removes the pick of the item from picks.csv; logged as grade 'undo'

picks.csv columns: idx, id (the item id of strata.csv), grade, t. picks.log.csv: the same, one row per action. An
existing picks file is never reset or truncated: it is read at start and continued.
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
GRADES = ('soft', 'mid', 'sharp', 'skip')
COLS = ['idx', 'id', 'grade', 't']
IMG = re.compile(r'^\d+_[cw]\.jpg$')


class App:
    """Items and picks of one rater folder; every write is under a lock."""

    def __init__(self, d):
        self.dir = os.path.abspath(d)
        self.lock = threading.Lock()
        self.items = json.load(open(os.path.join(self.dir, 'items.json')))['items']
        self.csv = os.path.join(self.dir, 'picks.csv')
        self.log = os.path.join(self.dir, 'picks.log.csv')
        self.rows = {}
        if os.path.isfile(self.csv):
            with open(self.csv, newline='') as f:
                for r in csv.DictReader(f):
                    self.rows[int(r['idx'])] = r

    def write(self):
        tmp = self.csv + '.tmp'
        with open(tmp, 'w', newline='') as f:
            w = csv.DictWriter(f, COLS)
            w.writeheader()
            for k in sorted(self.rows):
                w.writerow(self.rows[k])
        os.replace(tmp, self.csv)

    def logrow(self, row):
        new = not os.path.isfile(self.log)
        with open(self.log, 'a', newline='') as f:
            w = csv.DictWriter(f, COLS)
            if new:
                w.writeheader()
            w.writerow(row)

    def picks(self):
        with self.lock:
            return {k: r['grade'] for k, r in self.rows.items()}

    def add(self, idx, grade):
        row = dict(idx=idx, id=self.items[idx]['id'], grade=grade, t=time.strftime('%Y-%m-%dT%H:%M:%S'))
        with self.lock:
            if grade == 'undo':
                self.rows.pop(idx, None)
            else:
                self.rows[idx] = row
            self.write()
            self.logrow(row)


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
                self.send(200, open(p, 'rb').read(), ctype, cache)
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
                return self.file(os.path.join(app.dir, 'img', p[5:]), 'image/jpeg', 'max-age=86400')
            self.send(404, b'not found', 'text/plain')

        def do_POST(self):
            p = self.path.split('?')[0]
            if p not in ('/api/pick', '/api/undo'):
                return self.send(404, b'not found', 'text/plain')
            try:
                j = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))))
                idx = int(j['idx'])
                grade = 'undo' if p == '/api/undo' else j['grade']
                if not 0 <= idx < len(app.items) or (grade not in GRADES and grade != 'undo'):
                    raise ValueError('bad item or grade')
            except (ValueError, KeyError, TypeError) as e:
                return self.send(400, json.dumps({'error': str(e)}).encode())
            app.add(idx, grade)
            self.send(200, b'{"ok":true}')

    return H


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', default='127.0.0.1')
    ap.add_argument('--port', type=int, default=8122)
    ap.add_argument('--dir', default=os.path.join(SCRATCH, 'rawnoise', 'rater5'))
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
