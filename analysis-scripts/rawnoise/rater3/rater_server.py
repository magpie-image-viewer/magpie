# THROWAWAY research code (RAW noise spike, round-3 phone rater, 2026-10-06). Not runtime code. Writes only picks.csv
# (and its backup copies and picks.log.csv) in --dir.
"""Server of the round-3 phone rater (stdlib http.server).

  python rater_server.py --host 192.168.1.171 --port 8121 [--dir <rater folder>]

Default folder: $MAGPIE_SCRATCH/rawnoise/rater3 (items.json and img/ written by build_rater3.py). Serves rater.html (from
this folder), items.json and img/ only.

  GET  /                the page
  GET  /items.json      {variants, items}
  GET  /img/<file>      card and crop images
  GET  /api/picks       {idx: pick} of every picked item
  POST /api/pick        {idx, pick}  pick is a variant id of items.json; one row per item in picks.csv, a new pick
                        of the same item overwrites it; every pick is also appended to picks.log.csv

picks.csv columns: idx, rel, tile_box, iso, d, which, both, <id>_verdict, <id>_rank and <id>_score (the raw reading) for
every variant, pick, t.
An existing picks.csv is never reset: when its header differs from the current columns the server writes a backup
copy picks.csv.bak-<time>, then rewrites the rows under the new header (new columns empty).
"""

import argparse
import csv
import json
import os
import shutil
import signal
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
SCRATCH = os.environ.get('MAGPIE_SCRATCH', '.')
TYPES = {'.jpg': 'image/jpeg', '.json': 'application/json', '.html': 'text/html; charset=utf-8'}


class App:
    def __init__(self, d):
        self.dir = os.path.abspath(d)
        meta = json.load(open(os.path.join(self.dir, 'items.json')))
        self.variants = [v['id'] for v in meta['variants']]
        self.items = meta['items']
        self.csv = os.path.join(self.dir, 'picks.csv')
        self.log = os.path.join(self.dir, 'picks.log.csv')
        self.cols = ['idx', 'rel', 'tile_box', 'iso', 'd', 'which', 'both']
        for v in self.variants:
            self.cols += [v + '_verdict', v + '_rank', v + '_score']
        self.cols += ['pick', 't']
        self.lock = threading.Lock()
        self.rows = {}
        self.load()

    def load(self):
        if not os.path.isfile(self.csv) or os.path.getsize(self.csv) == 0:
            return
        with open(self.csv, newline='') as f:
            rd = csv.DictReader(f)
            head = rd.fieldnames
            rows = list(rd)
        if head != self.cols:
            shutil.copy2(self.csv, f'{self.csv}.bak-{time.strftime("%Y%m%d-%H%M%S")}')
            self.write(rows)
        self.rows = {int(r['idx']): r for r in rows}

    def write(self, rows):
        tmp = self.csv + '.tmp'
        with open(tmp, 'w', newline='') as f:
            w = csv.DictWriter(f, self.cols, extrasaction='ignore')
            w.writeheader()
            w.writerows(rows)
        os.replace(tmp, self.csv)

    def picks(self):
        with self.lock:
            return {i: r['pick'] for i, r in self.rows.items()}

    def add(self, idx, pick):
        if not (0 <= idx < len(self.items)) or pick not in self.variants:
            raise ValueError('bad idx or pick')
        it = self.items[idx]
        row = dict(idx=idx, rel=it['rel'], tile_box=' '.join(str(v) for v in it['box']), iso=it['iso'], d=it['d'],
                   which=it['which'], both=int(bool(it.get('both'))), pick=pick, t=time.strftime('%Y-%m-%dT%H:%M:%S'))  # fmt: skip
        for v in self.variants:
            c = it['cards'].get(v) or ['', '']
            row[v + '_verdict'], row[v + '_rank'] = c[0], '' if c[1] is None else c[1]
            x = it.get('scores', {}).get(v)
            row[v + '_score'] = '' if x is None else x
        with self.lock:
            self.rows[idx] = row
            self.write([self.rows[i] for i in sorted(self.rows)])
            new = not os.path.isfile(self.log)
            with open(self.log, 'a', newline='') as f:
                w = csv.DictWriter(f, self.cols)
                if new:
                    w.writeheader()
                w.writerow(row)


def make_handler(app):
    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            print('%s %s' % (self.address_string(), fmt % args), flush=True)

        def send(self, code, body, ctype='application/json', cache='no-store'):
            self.send_response(code)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', cache)
            self.end_headers()
            self.wfile.write(body)

        def file(self, p, cache='no-store'):
            try:
                with open(p, 'rb') as f:
                    b = f.read()
            except OSError:
                return self.send(404, b'not found', 'text/plain')
            self.send(200, b, TYPES.get(os.path.splitext(p)[1], 'application/octet-stream'), cache)

        def do_GET(self):
            p = self.path.split('?')[0]
            if p in ('/', '/index.html'):
                return self.file(os.path.join(HERE, 'rater.html'))
            if p == '/items.json':
                return self.file(os.path.join(app.dir, 'items.json'))
            if p == '/api/picks':
                return self.send(200, json.dumps(app.picks()).encode())
            if p.startswith('/img/') and '/' not in p[5:] and '..' not in p:
                return self.file(os.path.join(app.dir, 'img', p[5:]), 'max-age=3600')
            self.send(404, b'not found', 'text/plain')

        def do_POST(self):
            if self.path.split('?')[0] != '/api/pick':
                return self.send(404, b'not found', 'text/plain')
            try:
                n = int(self.headers.get('Content-Length', 0))
                d = json.loads(self.rfile.read(n))
                app.add(int(d['idx']), str(d['pick']))
            except (ValueError, KeyError, TypeError) as e:
                return self.send(400, json.dumps(dict(error=str(e))).encode())
            self.send(200, b'{"ok":true}')

    return H


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', default='127.0.0.1')
    ap.add_argument('--port', type=int, default=8121)
    ap.add_argument('--dir', default=os.path.join(SCRATCH, 'rawnoise', 'rater3'))
    a = ap.parse_args()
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
