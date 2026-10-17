"""THROWAWAY prototype (detector validation spike, 2026-10-17). Not part of the runtime.

Drive a scratch viewer over HTTP for the detector validation.

  open  PORT DATA          ask the viewer to open every sub-folder of DATA (starts the first pass) and wait until
                           all are done (or TIMEOUT s)
  seeds PORT DATA OUT TAG [LIST]  for every frame (or only those 'chunk/file' lines of the file LIST) of every sub-folder of DATA: POST /api/autoseed {p} (the runtime's whole
                           frame detection, the pick for the AF box, the seed frame's measurement: Subject Score,
                           Fusion Score, level) and write the reply to OUT/TAG/<chunk>/<file>.json together with the
                           client wall time of the request (s) and the viewer's detector mode

usage: python drive.py open|seeds ...
"""

import json
import os
import sys
import time
import urllib.parse
import urllib.request

TIMEOUT = 3 * 3600  # open: longest wait (s)


def get(port, path, **q):
    u = f'http://127.0.0.1:{port}{path}?' + urllib.parse.urlencode(q)
    return json.load(urllib.request.urlopen(u, timeout=600))


def post(port, path, body):
    r = urllib.request.Request(
        f'http://127.0.0.1:{port}{path}', data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'}
    )
    return json.load(urllib.request.urlopen(r, timeout=1800))


def chunks(data):
    return sorted(d for d in os.listdir(data) if os.path.isdir(os.path.join(data, d)))


def do_open(port, data):
    ds = [os.path.join(data, c) for c in chunks(data)]
    t0 = time.time()
    for d in ds:
        get(port, '/api/folder', d=d)
    while True:
        st = [get(port, '/api/folder', d=d) for d in ds]
        pend = [s for s in st if s.get('state') != 'done' or s.get('phase')]
        print(f'{len(ds) - len(pend)}/{len(ds)} folders done, {time.time() - t0:.0f} s', flush=True)
        if not pend:
            return
        if time.time() - t0 > TIMEOUT:
            sys.exit('timeout')
        time.sleep(20)


def do_seeds(port, data, out, tag, only=None):
    for c in chunks(data):
        d = os.path.join(data, c)
        o = os.path.join(out, tag, c)
        os.makedirs(o, exist_ok=True)
        for f in sorted(os.listdir(d)):
            fo = os.path.join(o, f + '.json')
            if os.path.exists(fo) or (only is not None and f'{c}/{f}' not in only):
                continue
            t0 = time.perf_counter()
            try:
                r = post(port, '/api/autoseed', dict(p=os.path.join(d, f)))
            except Exception as e:  # keep going; the row records the error
                r = dict(error=f'{type(e).__name__}: {e}')
            r['wall_s'] = time.perf_counter() - t0
            r['req'] = f
            r['tag'] = tag
            json.dump(r, open(fo, 'w'))
        print(c, 'done', flush=True)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[0] == 'open':
        do_open(int(a[1]), a[2])
    else:
        do_seeds(int(a[1]), a[2], a[3], a[4], set(open(a[5]).read().split()) if len(a) > 5 else None)
