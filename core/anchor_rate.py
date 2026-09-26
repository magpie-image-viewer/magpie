#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Blind rating page for the user's own anchor ratings of bird sharpness.

usage: python3 core/anchor_rate.py ITEMS_DIR RATINGS_CSV [--port 8053] [--host 0.0.0.0]

ITEMS_DIR holds <ID>.jpg (the 1:1 crop), <ID>_ctx.jpg (context), order.txt
(one ID per line) and optionally config.json (question, rating keys and help
text; without it the round-1 head-sharpness set is used). The page shows only
the random IDs: no file names, settings or scores. Every key press appends a row
(id, rating, ts) to RATINGS_CSV; the last row of an ID wins, so going back and
re-rating overrides the earlier answer.
"""
import argparse, csv, json, os, re, threading, time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

ID = re.compile(r'^[A-Z]{5}$')
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # repo root (this file lives in core/)
DEFAULT_CONFIG = {                  # round 1: the bird's head
    'title': 'Head Sharpness Rating',
    'store': 'anchor',
    'what': 'Rate the <b>HEAD</b>: eye, eye rim, crown. Not the body.',
    'ratings': [
        {'key': '1', 'id': 'sharp', 'name': 'sharp', 'color': '#3fb950'},
        {'key': '2', 'id': 'slight', 'name': 'slightly soft', 'color': '#d8b030'},
        {'key': '3', 'id': 'soft', 'name': 'soft', 'color': '#e5534b'},
        {'key': '4', 'id': 'cant', 'name': "can't tell", 'color': '#8d8f96'},
    ],
    'help_title': "Rate the bird's head",
    'help': [
        'The image is at true 1:1 pixels, cut from the full 45 MP photo. Rate the <b>head</b> (eye, eye rim, face, '
        'crown) of the bird nearest the centre. It can sit anywhere in the crop.',
        '<b>1 sharp</b>: eye rim and fine feathers at the eye or crown are crisp.',
        '<b>2 slightly soft</b>: detail is there but not crisp; you would keep it only if nothing better existed.',
        '<b>3 soft</b>: the head is clearly blurred (defocus or motion).',
        "<b>4 can't tell</b>: no head visible (not in the crop, hidden, from behind, which bird?).",
        '<b>Only the head counts.</b> A sharp body, wing, twig or background with a soft head is <b>soft</b>. A sharp '
        'head on a blurred body (wing motion) is <b>sharp</b>. Grain at high ISO is not blur.',
        'Judge each image on its own. <kbd>C</kbd> shows where the crop sits in the frame. Answers save instantly; '
        'go back with <kbd>&larr;</kbd> to change one.',
    ],
}


class App:
    def __init__(self, items, out):
        self.items, self.out = items, out
        with open(os.path.join(items, 'order.txt')) as f:
            self.order = [l.strip() for l in f if ID.match(l.strip())]
        self.known = set(self.order)
        cf = os.path.join(items, 'config.json')
        self.config = json.load(open(cf)) if os.path.exists(cf) else DEFAULT_CONFIG
        self.ratings = {r['id'] for r in self.config['ratings']}
        self.lock = threading.Lock()
        if not os.path.exists(out):
            with open(out, 'w', newline='') as f:
                csv.writer(f).writerow(['id', 'rating', 'ts'])

    def rated(self):
        r = {}
        with open(self.out, newline='') as f:
            for row in csv.DictReader(f):
                r[row['id']] = row['rating']
        return r

    def rate(self, i, rating):
        with self.lock, open(self.out, 'a', newline='') as f:
            csv.writer(f).writerow([i, rating, time.strftime('%Y-%m-%dT%H:%M:%S')])
            f.flush()
            os.fsync(f.fileno())


def handler(app):
    page = open(os.path.join(HERE, 'viewer', 'anchor.html'), 'rb').read()

    class H(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def log_message(self, *a):
            pass

        def send(self, code, body, ctype, cache=False):
            self.send_response(code)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'private, max-age=86400' if cache else 'no-store')
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            p = self.path.split('?')[0]
            if p == '/':
                return self.send(200, page, 'text/html; charset=utf-8')
            if p == '/api/state':
                body = json.dumps(dict(order=app.order, rated=app.rated(), config=app.config)).encode()
                return self.send(200, body, 'application/json')
            m = re.match(r'^/(img|ctx)/([A-Z]{5})\.jpg$', p)
            if m and m.group(2) in app.known:
                fn = os.path.join(app.items, m.group(2) + ('.jpg' if m.group(1) == 'img' else '_ctx.jpg'))
                with open(fn, 'rb') as f:
                    return self.send(200, f.read(), 'image/jpeg', cache=True)
            self.send(404, b'not found', 'text/plain')

        def do_POST(self):
            if self.path != '/api/rate':
                return self.send(404, b'not found', 'text/plain')
            n = int(self.headers.get('Content-Length') or 0)
            try:
                d = json.loads(self.rfile.read(min(n, 4096)))
                i, r = d['id'], d['rating']
            except Exception:
                return self.send(400, b'bad request', 'text/plain')
            if i not in app.known or r not in app.ratings:
                return self.send(400, b'bad id or rating', 'text/plain')
            app.rate(i, r)
            self.send(200, b'{"ok":true}', 'application/json')

    return H


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('items')
    ap.add_argument('ratings')
    ap.add_argument('--port', type=int, default=8053)
    ap.add_argument('--host', default='0.0.0.0')
    a = ap.parse_args()
    app = App(os.path.abspath(a.items), os.path.abspath(a.ratings))
    srv = ThreadingHTTPServer((a.host, a.port), handler(app))
    print(f'anchor rating: http://{a.host}:{a.port}/  ({len(app.order)} items, ratings -> {app.out})', flush=True)
    srv.serve_forever()


if __name__ == '__main__':
    main()
