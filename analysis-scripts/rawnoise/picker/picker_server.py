# THROWAWAY research code (RAW noise spike, reading picker, 2026-10-06). Not runtime code: nothing under field/, the
# viewer or sharplib imports it. Raw files are opened read only (measure.py); it writes only picks.csv in --dir.
"""Server of the reading picker (stdlib http.server).

  python picker_server.py --host 127.0.0.1 --port 8102 [--dir <pick folder>] [--base <base folder>]

Default folders: $MAGPIE_SCRATCH/rawnoise/pick (items.json, crops/, written by build_picker.py) and
$MAGPIE_SCRATCH/rawnoise/base (frames.csv for the ranks of point readings). Only picker.html, items.json and crops/
are served.

  GET  /                  the page
  GET  /items.json        the frames, in picking order
  GET  /crops/<file>      crops
  GET  /pcrops/<file>     JPEG / RAW crops of a point box, made by /api/measure
  GET  /api/state         {n, picks: {rel: latest row}, resume: index to open}
  GET  /api/prep?rel=     prepare a frame for point measures (the page calls it when a frame is shown)
  POST /api/measure       {rel, x, y, size} -> the three readings of a square box (embedded-JPEG px) around (x, y)
                          and its JPEG / RAW crops (crop.j, crop.r under /pcrops/)
  POST /api/pick          {rel, pick (1, 2, 3, P or clear), idx, pt_x, pt_y, nosharp, yolo_cov, j5_p_pt, raw_proxy_pt,
                          r2post_v2_pt, v2_state_pt, pt_size} -> appended to picks.csv (the latest row of a rel wins)
"""

import argparse
import csv
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
SCRATCH = os.environ.get('MAGPIE_SCRATCH', '.')
COLS = ['t', 'rel', 'file', 'pick', 'idx', 'pt_x', 'pt_y', 'nosharp', 'yolo_cov', 'j5_p_pt', 'raw_proxy_pt',
        'r2post_v2_pt', 'v2_state_pt', 'pt_size']  # fmt: skip
PICKS = ('1', '2', '3', 'P')  # P: the user flagged the frame 'no sharp point' without picking a reading
TYPES = {'.png': 'image/png', '.jpg': 'image/jpeg', '.json': 'application/json', '.html': 'text/html; charset=utf-8'}


class App:
    def __init__(self, a):
        self.dir = os.path.abspath(a.dir)
        self.csv = os.path.abspath(a.picks) if a.picks else os.path.join(self.dir, 'picks.csv')
        self.lock = threading.Lock()
        self.items = json.load(open(os.path.join(self.dir, 'items.json')))
        self.index = {it['rel']: i for i, it in enumerate(self.items)}
        self.meas = None
        self.meas_args = (self.dir, os.path.abspath(a.base))

    def measurer(self):
        if self.meas is None:
            with self.lock:
                if self.meas is None:
                    import measure

                    self.meas = measure.Measurer(*self.meas_args)
        return self.meas

    def rows(self):
        if not os.path.isfile(self.csv):
            return []
        with open(self.csv, newline='') as f:
            return list(csv.DictReader(f))

    def state(self):
        last = {}
        rows = self.rows()
        for r in rows:
            last[r['rel']] = r
        resume = 0
        if rows:
            r = rows[-1]
            i = self.index.get(r['rel'], 0)
            resume = min(i + 1, len(self.items) - 1) if r['pick'] in PICKS else i
        return dict(n=len(self.items), picks=last, resume=resume)

    def add(self, d):
        rel = d.get('rel')
        if rel not in self.index:
            raise ValueError('unknown rel')
        pick = str(d.get('pick'))
        if pick not in PICKS and pick != 'clear':
            raise ValueError('bad pick')
        row = {k: d.get(k, '') for k in COLS}
        row.update(t=time.strftime('%Y-%m-%dT%H:%M:%S'), rel=rel, file=self.items[self.index[rel]]['file'], pick=pick)
        row = {k: ('' if v is None else v) for k, v in row.items()}
        with self.lock:
            new = not os.path.isfile(self.csv) or os.path.getsize(self.csv) == 0
            with open(self.csv, 'a', newline='') as f:
                w = csv.DictWriter(f, COLS)
                if new:
                    w.writeheader()
                w.writerow(row)
        return row


def make_handler(app):
    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def send(self, code, body, ctype='application/json'):
            self.send_response(code)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)

        def js(self, o, code=200):
            self.send(code, json.dumps(o).encode())

        def file(self, p):
            try:
                with open(p, 'rb') as f:
                    body = f.read()
            except OSError:
                return self.send(404, b'not found', 'text/plain')
            self.send(200, body, TYPES.get(os.path.splitext(p)[1], 'application/octet-stream'))

        def do_GET(self):
            u = urlparse(self.path)
            p = u.path
            try:
                if p in ('/', '/index.html', '/picker.html'):
                    return self.file(os.path.join(HERE, 'picker.html'))
                if p == '/items.json':
                    return self.file(os.path.join(app.dir, 'items.json'))
                if p.startswith('/crops/'):
                    name = os.path.basename(p)
                    return self.file(os.path.join(app.dir, 'crops', name))
                if p.startswith('/pcrops/'):
                    return self.file(os.path.join(app.dir, 'pcrops', os.path.basename(p)))
                if p == '/api/state':
                    return self.js(app.state())
                if p == '/api/prep':
                    rel = parse_qs(u.query).get('rel', [''])[0]
                    if rel not in app.index:
                        return self.js(dict(error='unknown rel'), 400)
                    t0 = time.perf_counter()
                    app.measurer().prep(rel)
                    return self.js(dict(ok=True, ms=round(1e3 * (time.perf_counter() - t0))))
            except Exception as e:
                return self.js(dict(error=f'{type(e).__name__}: {e}'), 500)
            self.send(404, b'not found', 'text/plain')

        def do_POST(self):
            p = urlparse(self.path).path
            try:
                n = int(self.headers.get('Content-Length') or 0)
                d = json.loads(self.rfile.read(n) or b'{}')
                if p == '/api/pick':
                    return self.js(dict(ok=True, row=app.add(d)))
                if p == '/api/measure':
                    if d.get('rel') not in app.index:
                        return self.js(dict(error='unknown rel'), 400)
                    return self.js(app.measurer().measure(d['rel'], float(d['x']), float(d['y']), int(d['size'])))
            except Exception as e:
                return self.js(dict(error=f'{type(e).__name__}: {e}'), 400)
            self.send(404, b'not found', 'text/plain')

    return H


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', default='127.0.0.1')
    ap.add_argument('--port', type=int, default=8102)
    ap.add_argument('--picks', default='', help='picks.csv to append to and resume from (default: <dir>/picks.csv)')
    ap.add_argument('--dir', default=os.path.join(SCRATCH, 'rawnoise', 'pick'))
    ap.add_argument('--base', default=os.path.join(SCRATCH, 'rawnoise', 'base'))
    a = ap.parse_args()
    app = App(a)
    srv = ThreadingHTTPServer((a.host, a.port), make_handler(app))
    print(f'picker on http://{a.host}:{a.port}/  ({len(app.items)} frames, picks -> {app.csv})', flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
