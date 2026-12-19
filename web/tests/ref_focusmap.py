# SPDX-License-Identifier: GPL-3.0-or-later
"""web/tests/ref_focusmap.py - the native GET /api/focusmap replies of every frame of a folder, for
web/tests/focusmap_check.mjs (never imported at runtime). Asks a running native viewer (a scratch one: --detector off,
SHARP_ISA=scalar for the bit-exact comparison with a SHARP_WASM_SIMD=OFF build), waits for the folder's first pass,
then prints one JSON line per frame: {"file", "reply"} (the reply as served; NaN as null). Standard library only.
    python web/tests/ref_focusmap.py http://127.0.0.1:PORT DIR > FOCUSMAP.jsonl
With --gen N it prints N generated Stack Map cases instead (no viewer, no files): af_viewer's own stack_of on generated
burst rows (focus distances, focal lengths, f-numbers, sensor sizes, some missing) and generated focus maps (some chunks
without a p, some maps failed), with the store, the file signature and the map computation replaced by the case's
data. Each line: {"frames", "maps" (by file, null for a failed one), "file", "chunk", "stack"}. Run from the repository
root with the repository's Python:
    python web/tests/ref_focusmap.py --gen 3000 > STACKGEN.jsonl
"""

import json
import sys
import time
import urllib.parse
import urllib.request


def get(base, path, **q):
    url = base + path + '?' + urllib.parse.urlencode(q)
    with urllib.request.urlopen(url, timeout=600) as r:
        return json.loads(r.read().decode().replace('NaN', 'null'))


def gen(n):
    import math
    import os
    import random

    sys.path.insert(0, os.getcwd())
    import af_viewer
    from field import focusmap

    rnd = random.Random(2026)
    case = {}

    class Store:
        def loaded(self, d):
            return {'fmap': case['fmap']}

    af_viewer.STORE = Store()
    af_viewer.sig = lambda p: p
    af_viewer.full_bytes = lambda p: p

    def compute(jpg, iso, chunk):
        m = case['maps'][os.path.basename(jpg)]
        if m is None:
            raise ValueError('a failed map')
        return m

    focusmap.compute = compute
    diags = [math.hypot(36, 24), math.hypot(36, 24) * 1.005, 28.8, 21.6, 17.3, None, 'x']
    for c in range(n):
        nf, nshot = rnd.randint(2, 14), rnd.randint(1, 6)
        base_fd = rnd.choice([150.0, 300.0, 800.0, 2500.0, 12000.0])
        fds = [base_fd + rnd.uniform(0, 40) * s for s in range(nshot)]
        fl = rnd.choice([24.0, 50.0, 100.0, 105.0, 400.0, 600.0, None])
        fnum = rnd.choice([1.4, 2.8, 5.6, 8.0, 11.0, 22.0, None])
        diag = rnd.choice(diags)
        chunk = rnd.choice([128, 336, 512])
        cols, rows = rnd.randint(1, 9), rnd.randint(1, 7)
        frames, maps = {}, {}
        order = list(range(nf))
        rnd.shuffle(order)
        for j in range(nf):
            name = f'c{c}_{j:02d}.CR3'
            fd = rnd.choice(fds) + rnd.choice([0.0, 0.0, 0.3, -0.2])
            r = {
                'file': name,
                'burst': c % 3 if rnd.random() < 0.1 else 7,
                'i': order[j] if rnd.random() < 0.9 else None,
                'fl': fl,
                'fnum': fnum,
                'sensor_diag': diag,
            }
            if rnd.random() < 0.85:
                r['fd_img'] = fd
            elif rnd.random() < 0.7:
                r['fd_mm'] = fd
            frames[name] = r
            if rnd.random() < 0.1:
                maps[name] = None
            else:
                p = [
                    None if rnd.random() < 0.2 else rnd.choice([rnd.random(), 0.5, 0.0625, 1.0])
                    for _ in range(cols * rows)
                ]
                maps[name] = {'p': p, 'chunk': chunk, 'cols': cols, 'rows': rows}
        case.update(fmap=frames, maps=maps)
        name = rnd.choice([f for f, r in frames.items() if r['burst'] == 7] or list(frames))
        try:
            st = af_viewer.H.stack_of(None, '/g/' + name, chunk)
        except Exception as e:  # noqa: BLE001 - af_viewer.get_focusmap serves any error of stack_of this way
            st = {'error': f'{type(e).__name__}: {e}'}
        print(
            json.dumps({'frames': list(frames.values()), 'maps': maps, 'file': name, 'chunk': chunk, 'stack': st})
            .replace('NaN', 'null')
            .replace('Infinity', '"inf"')
        )


def main():
    if sys.argv[1] == '--gen':
        return gen(int(sys.argv[2]))
    base, d = sys.argv[1].rstrip('/'), sys.argv[2].rstrip('/')
    t0 = time.time()
    while True:
        f = get(base, '/api/folder', d=d)
        if f.get('state') != 'running':
            break
        if time.time() - t0 > 1800:
            sys.exit('the first pass did not end in 30 min')
        time.sleep(2)
    for fr in f['frames']:
        print(json.dumps({'file': fr['file'], 'reply': get(base, '/api/focusmap', p=d + '/' + fr['file'])}), flush=True)


if __name__ == '__main__':
    main()
