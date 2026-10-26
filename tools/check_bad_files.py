# SPDX-License-Identifier: GPL-3.0-or-later
"""Regression check: no bad file in a folder may stop the viewer, stall the folder or fail the other frames (never imported at runtime).

    python tools/check_bad_files.py --url http://127.0.0.1:8101 --src <good.CR3> <good2.CR3> --work <scratch folder>
                                    [--crash] [--hang] [--timeout 180]

Builds the bad inputs under <work> (the good frames are symbolic links to --src, read only; nothing is written next to them),
opens each case folder in the running viewer (POST /api/root/add), waits for the folder to be done and checks, per case:
the state is done, every good frame has a scored row, every bad file has a row (an error row, or scored when its damage does
not reach the analysed data) and the expected cases name the truth in the row's text, the image endpoints answer a bad
file with a 4xx or a picture and never 5xx, and the viewer still answers. PASS or FAIL per case; exit 1 on any FAIL.
Cases: broken_link, fifo, unreadable (skipped when running as root), zero_len, random, jpeg_renamed, truncated, flipped
and mixed (all of them in one folder; the good frames must still score after a damaged one, which a decoder that keeps
state from the failed file would break).
--crash and --hang add the worker-failure cases; they need a viewer started with MAGPIE_TEST_CRASH_ON=crash_me.CR3 (crash)
or MAGPIE_TEST_HANG_ON=hang_me.CR3 and MAGPIE_TASK_TIMEOUT=8 (hang), see docs/getting-started/CONFIGURATION.md."""

import argparse
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


def call(base, path, data=None, timeout=60):
    """(status, body bytes) of one request to the viewer; an HTTP error status is returned, not raised"""
    req = urllib.request.Request(
        base + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={'Content-Type': 'application/json'} if data is not None else {},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def make_fifo(path):
    os.mkfifo(path)


def damaged_copy(src, dst, flip=False, cut=None):
    """copy of the good CR3 src at dst, cut to its first `cut` bytes, or with a run of bytes inverted in the middle"""
    data = open(src, 'rb').read()
    if cut:
        data = data[:cut]
    if flip:
        mid = len(data) // 2
        data = data[:mid] + bytes(b ^ 0xFF for b in data[mid : mid + 4096]) + data[mid + 4096 :]
    with open(dst, 'wb') as f:
        f.write(data)


def jpeg_renamed(dst):
    """a real JPEG named .CR3 (made with PIL, which the viewer needs anyway)"""
    from PIL import Image

    Image.new('RGB', (640, 480), (90, 120, 150)).save(dst, 'JPEG')


def build(work, srcs):
    """-> {case: (folder, good names, {bad name: expected text or None})}; the folders are created under work"""
    cases = {}

    def folder(name, bad):
        d = os.path.join(work, name)
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)
        good = []
        for i, s in enumerate(srcs):
            g = 'good_%d.CR3' % i
            os.symlink(os.path.abspath(s), os.path.join(d, g))
            good.append(g)
        want = {}
        for n, (maker, text) in bad.items():
            maker(os.path.join(d, n))
            want[n] = text
        cases[name] = (d, good, want)

    def zero(p):
        open(p, 'wb').close()

    def rnd(p):
        open(p, 'wb').write(os.urandom(1 << 20))

    def unreadable(p):
        open(p, 'wb').write(b'x' * 100)
        os.chmod(p, 0)

    src0 = srcs[0]
    allbad = {
        'broken_link.CR3': (lambda p: os.symlink('does-not-exist.CR3', p), 'broken link'),
        'fifo.CR3': (make_fifo, 'not a regular file'),
        'zero_len.CR3': (zero, 'empty'),
        'random.CR3': (rnd, 'Not a valid CR3'),
        'jpeg_renamed.CR3': (jpeg_renamed, 'Not a valid CR3'),
        'truncated.CR3': (lambda p: damaged_copy(src0, p, cut=1 << 20), None),
        'flipped.CR3': (lambda p: damaged_copy(src0, p, flip=True), None),
    }
    if hasattr(os, 'geteuid') and os.geteuid() != 0:
        allbad['unreadable.CR3'] = (unreadable, 'permission denied')
    folder('broken_link', {k: v for k, v in allbad.items() if k == 'broken_link.CR3'})
    folder('fifo', {k: v for k, v in allbad.items() if k == 'fifo.CR3'})
    if 'unreadable.CR3' in allbad:
        folder('unreadable', {k: v for k, v in allbad.items() if k == 'unreadable.CR3'})
    folder('zero_len', {k: v for k, v in allbad.items() if k == 'zero_len.CR3'})
    folder('random', {k: v for k, v in allbad.items() if k == 'random.CR3'})
    folder('jpeg_renamed', {k: v for k, v in allbad.items() if k == 'jpeg_renamed.CR3'})
    folder('truncated', {k: v for k, v in allbad.items() if k == 'truncated.CR3'})
    folder('flipped', {k: v for k, v in allbad.items() if k == 'flipped.CR3'})
    folder('mixed', allbad)
    return cases


def run_case(base, name, d, good, want, timeout):
    """-> list of failure strings (empty: PASS) for one case folder"""
    fails = []
    t0 = time.time()
    code, _ = call(base, '/api/root/add', {'root': d})
    if code != 200:
        return [f'/api/root/add answered {code}']
    q = urllib.parse.quote(d)
    st = {}
    while time.time() - t0 < timeout:
        code, body = call(base, '/api/status?d=' + q)
        if code != 200:
            return [f'/api/status answered {code}']
        st = json.loads(body)
        if st.get('state') in ('done', 'error'):
            break
        time.sleep(0.5)
    if st.get('state') != 'done':
        return [f'folder state {st.get("state")!r} after {timeout} s (err {st.get("err")})']
    code, body = call(base, '/api/folder?d=' + q)
    rows = {r['file']: r for r in json.loads(body)['frames']}
    for g in good:
        r = rows.get(g)
        if r is None:
            fails.append(f'{g}: no row')
        elif r.get('error'):
            fails.append(f'{g}: good frame not scored ({r["error"]})')
    for n, text in want.items():
        r = rows.get(n)
        if r is None:
            fails.append(f'{n}: no row')
            continue
        if text is not None:
            have = (r.get('error') or '') + ' | ' + (r.get('note') or '')
            if text.lower() not in have.lower():
                fails.append(f'{n}: expected {text!r} in the row, got {have!r}')
        if os.path.abspath(d) in (r.get('error') or ''):
            fails.append(f'{n}: the error text holds a path: {r["error"]!r}')
        for ep in ('/api/thumb', '/api/prvw', '/api/exif'):
            code, _ = call(base, f'{ep}?p=' + urllib.parse.quote(os.path.join(d, n)))
            if code >= 500:
                fails.append(f'{n}: {ep} answered {code}')
    code, _ = call(base, '/api/tree')
    if code != 200:
        fails.append(f'the viewer does not answer after the case (/api/tree {code})')
    print(
        f'    {name}: {len(rows)} rows, {sum(1 for r in rows.values() if not r.get("error"))} scored, {time.time() - t0:.1f} s'
    )
    return fails


def worker_case(base, work, srcs, kind, timeout):
    """the crash or hang case: a copy of the good frame named crash_me.CR3 / hang_me.CR3 among good frames"""
    name = kind + '_me.CR3'
    d = os.path.join(work, kind)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    good = []
    for i, s in enumerate(srcs):
        g = 'good_%d.CR3' % i
        os.symlink(os.path.abspath(s), os.path.join(d, g))
        good.append(g)
    os.symlink(os.path.abspath(srcs[0]), os.path.join(d, name))
    return run_case(base, kind, d, good, {name: None}, timeout) + _expect_error(base, d, name, kind)


def _expect_error(base, d, name, kind):
    """the hooked file must be an error row that says what happened"""
    code, body = call(base, '/api/folder?d=' + urllib.parse.quote(d))
    r = {x['file']: x for x in json.loads(body)['frames']}.get(name) or {}
    text = 'crashed' if kind == 'crash' else 'timed out'
    return [] if text in (r.get('error') or '') else [f'{name}: expected {text!r} in the error, got {r.get("error")!r}']


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--url', required=True, help='base URL of the running scratch viewer')
    ap.add_argument('--src', nargs='+', required=True, help='two or more good CR3 files (read only)')
    ap.add_argument('--work', required=True, help='scratch folder the case folders are built in')
    ap.add_argument('--crash', action='store_true', help='also run the crash case (viewer with MAGPIE_TEST_CRASH_ON)')
    ap.add_argument('--hang', action='store_true', help='also run the hang case (viewer with MAGPIE_TEST_HANG_ON)')
    ap.add_argument('--timeout', type=float, default=180.0, help='seconds to wait for each folder')
    a = ap.parse_args()
    if len(a.src) < 2:
        sys.exit('give at least two good CR3 files in --src')
    for s in a.src:
        if not os.path.isfile(s):
            sys.exit(f'missing input file: {s}')
    os.makedirs(a.work, exist_ok=True)
    base = a.url.rstrip('/')
    cases = build(a.work, a.src)
    bad = 0
    print('case results')
    todo = [(n, lambda n=n, v=v: run_case(base, n, v[0], v[1], v[2], a.timeout)) for n, v in cases.items()]
    if a.crash:
        todo.append(('crash', lambda: worker_case(base, a.work, a.src, 'crash', a.timeout)))
    if a.hang:
        todo.append(('hang', lambda: worker_case(base, a.work, a.src, 'hang', a.timeout)))
    for n, fn in todo:
        fails = fn()
        print(('PASS ' if not fails else 'FAIL ') + n)
        for f in fails:
            print('    ' + f)
        bad += bool(fails)
    print('ALL PASS' if not bad else f'{bad} case(s) FAILED')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
