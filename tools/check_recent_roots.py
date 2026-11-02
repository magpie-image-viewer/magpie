# SPDX-License-Identifier: GPL-3.0-or-later
"""Check of the recent folders list of the explorer: remove one entry, undo it (never imported at runtime).

    python tools/check_recent_roots.py [--port 8102] --work <folder inside the workspace>

Two parts, both on throwaway state (a work folder it creates and removes; nothing of a checkout's own state is read or written):
in this process, recent_remove / recent_restore on a scratch config.json (remove and undo put the entry back where it was; a folder
opened between the two stays; a removal that loses a race with an open is still undone; the memory of removed entries is bounded;
the list stays bounded; an entry never removed cannot be restored; one already back is 'present'; a list with damaged entries is
read as the strings in it), and the HTTP handler with a non-local client (403 and no paths in the list). Then a scratch viewer
started with --state-dir, --ratings and --owner agent on 127.0.0.1:<port>: GET /api/tree carries recent_list (name, parent,
exists, open), a missing folder can be removed and restored, bad JSON / types / oversize bodies are refused (400, 413), a path
that is not listed is 404, the files and the roots are untouched by a removal, and the bulk Forget (/api/root/forget) still
empties the list. The viewer is stopped by its PID. Exit code 0 when everything passed, else 1."""

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
FAILS = []


def check(name, ok, info=''):
    """record and print one result"""
    print(('PASS ' if ok else 'FAIL ') + name + (f'  [{info}]' if info and not ok else ''))
    if not ok:
        FAILS.append(name)


def post(base, path, body, raw=None):
    """-> (status, JSON) of a POST (raw: bytes to send instead of the JSON of body)"""
    data = raw if raw is not None else json.dumps(body).encode()
    rq = urllib.request.Request(base + path, data=data, headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(rq, timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except ValueError:
            return e.code, {}


def get(base, path):
    """JSON of a GET"""
    with urllib.request.urlopen(base + path, timeout=60) as r:
        return json.load(r)


def unit(av, work):
    """recent_remove / recent_restore on a scratch config"""
    st = os.path.join(work, 'unit-state')
    av.set_state_dir(st)
    names = [f'/scratch/r{i}' for i in range(6)]
    av.save_config({'roots_recent': names[:4], 'other': 1})
    rec = av.recent_roots
    r = av.recent_remove(names[1])
    check('remove returns index and the entry that followed', r == (1, names[2]), r)
    check('remove drops only that entry', rec() == [names[0], names[2], names[3]], rec())
    check('remove keeps the other config keys', av.load_config().get('other') == 1)
    check('remove of an unlisted path is None', av.recent_remove('/scratch/zzz') is None)
    check(
        'restore puts it back in place',
        av.recent_restore(names[1], 1, names[2]) == 'restored' and rec() == names[:4],
        rec(),
    )
    check('restore twice: present, list unchanged', av.recent_restore(names[1]) is None and rec() == names[:4])
    av.recent_remove(names[2])
    check(
        'restore of one already back is present',
        (av.update_config(roots_recent=[names[2]] + rec()), av.recent_restore(names[2]))[1] == 'present',
    )
    av.save_config({'roots_recent': names[:4]})
    # a folder opened between the removal and the undo (config.json changed by another writer): both survive, the undo lands before its old neighbour
    av.recent_remove(names[1])
    av.update_config(roots_recent=[names[5]] + rec())
    check('concurrent open while removed', rec() == [names[5], names[0], names[2], names[3]], rec())
    check('undo after the concurrent open', av.recent_restore(names[1], 1, names[2]) == 'restored', rec())
    check('undo keeps the new entry and the order', rec() == [names[5], names[0], names[1], names[2], names[3]], rec())
    # the neighbour is gone as well: the remembered position is used (clamped)
    av.save_config({'roots_recent': [names[0], names[1]]})
    av.recent_remove(names[1])
    av.save_config({'roots_recent': []})
    check(
        'undo into an empty list', av.recent_restore(names[1], 5, 'gone') == 'restored' and rec() == [names[1]], rec()
    )
    # bounded
    many = [f'/scratch/m{i}' for i in range(60)]
    av.save_config({'roots_recent': many})
    for p in many:
        av.recent_remove(p)
    check(
        'memory of removed entries is bounded', len(av.REMOVED_RECENT) <= av.REMOVED_RECENT_MAX, len(av.REMOVED_RECENT)
    )
    check(
        'the oldest removal cannot be undone, the newest can',
        av.recent_restore(many[0]) is None and av.recent_restore(many[-1]) == 'restored',
    )
    av.save_config({'roots_recent': many[: av.RECENT_HARD_MAX]})
    av.REMOVED_RECENT['/scratch/extra'] = (0, None)
    av.recent_restore('/scratch/extra')
    check('the list never exceeds RECENT_HARD_MAX', len(rec()) <= av.RECENT_HARD_MAX, len(rec()))
    av.save_config({'roots_recent': ['/scratch/a', 7, None, '/scratch/b']})
    check('damaged entries are skipped', rec() == ['/scratch/a', '/scratch/b'], rec())
    check('a list of the wrong type reads as empty', (av.save_config({'roots_recent': 'x'}), rec())[1] == [])
    check('no paths for a browser on another computer', av.recent_list(False) == [])


def nonlocal_http(av, work):
    """the HTTP handler with a client that is not this computer: 403 for every mutation"""
    av.set_state_dir(os.path.join(work, 'nl-state'))
    av.save_config({'roots_recent': ['/scratch/a']})
    orig = av.H.local
    av.H.local = lambda self: False
    srv = ThreadingHTTPServer(('127.0.0.1', 0), av.H)
    srv.daemon_threads = True
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base = f'http://127.0.0.1:{srv.server_address[1]}'
    try:
        for ep in ('remove', 'restore'):
            code, j = post(base, f'/api/root/recent/{ep}', {'path': '/scratch/a'})
            check(f'non-local {ep} is 403', code == 403, (code, j))
        code, _ = post(base, '/api/root/forget', {})
        check('non-local forget is 403', code == 403, code)
        for endpoint in ('/api/root/prepare', '/api/root/prepare/cancel'):
            code, _ = post(base, endpoint, {})
            check(f'non-local {endpoint} is 403', code == 403, code)
        check('non-local requests changed nothing', av.recent_roots() == ['/scratch/a'], av.recent_roots())
    finally:
        srv.shutdown()
        srv.server_close()
        av.H.local = orig


def viewer(work, port):
    """HTTP checks against a scratch viewer"""
    state = os.path.join(work, 'v-state')
    os.makedirs(state)
    dirs = {n: os.path.join(work, n) for n in ('Shoot', 'Alpha', 'Beta')}
    dups = [os.path.join(work, 'x', 'Shoot'), os.path.join(work, 'y', 'Shoot')]
    for d in [*dirs.values(), *dups]:
        os.makedirs(d)
    keep = os.path.join(dirs['Alpha'], 'keep.txt')
    with open(keep, 'w') as f:
        f.write('x')
    gone = os.path.join(work, 'unmounted', 'Drive')
    seed = [dirs['Shoot'], gone, dups[0], dups[1], dirs['Beta']]
    with open(os.path.join(state, 'config.json'), 'w') as f:
        json.dump({'roots_recent': seed}, f)
    log = open(os.path.join(work, 'viewer.log'), 'w')
    pr = subprocess.Popen(
        [
            sys.executable,
            os.path.join(ROOT, 'af_viewer.py'),
            dirs['Alpha'],
            '--host',
            '127.0.0.1',
            '--port',
            str(port),
            '--owner',
            'agent',
            '--state-dir',
            state,
            '--ratings',
            os.path.join(work, 'r.csv'),
        ],
        stdout=log,
        stderr=subprocess.STDOUT,
        cwd=ROOT,
    )
    base = f'http://127.0.0.1:{port}'
    try:
        t0 = time.time()
        while True:
            try:
                get(base, '/api/engines')
                break
            except Exception:
                if pr.poll() is not None or time.time() - t0 > 90:
                    check('viewer started', False, 'exit %s' % pr.poll())
                    return
                time.sleep(0.5)
        t = get(base, '/api/tree')
        rl = t.get('recent_list')
        check('tree carries recent_list', isinstance(rl, list) and [r['path'] for r in rl] == seed, rl)
        check('recent count matches', t.get('recent') == len(seed))
        by = {r['path']: r for r in rl or []}
        check('exists flag: present and unmounted', by[dirs['Shoot']]['exists'] is True and by[gone]['exists'] is False)
        check('name and parent', by[gone]['name'] == 'Drive' and by[gone]['parent'] == os.path.dirname(gone))
        check('duplicate names are both listed', sum(r['name'] == 'Shoot' for r in rl) == 3)
        check('open flag only for an open root', not any(r['open'] for r in rl))
        roots0 = t['roots']
        # bad input
        check('bad JSON is 400', post(base, '/api/root/recent/remove', None, raw=b'{nope')[0] == 400)
        check('a list body is 400', post(base, '/api/root/recent/remove', None, raw=b'[1]')[0] == 400)
        for bad in (None, 5, '', ['x'], 'a\0b', 'p' * 5000):
            check(f'bad path {str(bad)[:12]!r} is 400', post(base, '/api/root/recent/remove', {'path': bad})[0] == 400)
        check(
            'an oversize body is refused',
            post(base, '/api/root/recent/remove', None, raw=b'{"path": "' + b'a' * 20000 + b'"}')[0] in (400, 413),
        )
        check(
            'an unlisted path is 404',
            post(base, '/api/root/recent/remove', {'path': os.path.join(work, 'nothing')})[0] == 404,
        )
        check('restore of one never removed is 404', post(base, '/api/root/recent/restore', {'path': gone})[0] == 404)
        # remove a missing folder
        code, j = post(base, '/api/root/recent/remove', {'path': gone})
        check(
            'a missing folder can be removed',
            code == 200 and gone not in [r['path'] for r in j['recent_list']],
            (code, j),
        )
        check('removal reports index and neighbour', j.get('index') == 1 and j.get('before') == dups[0], j)
        cfg = json.load(open(os.path.join(state, 'config.json')))
        check('config.json holds the rest, in order', cfg['roots_recent'] == [p for p in seed if p != gone], cfg)
        check(
            'roots and files untouched',
            get(base, '/api/tree')['roots'] == roots0 and os.path.exists(keep) and os.path.isdir(dirs['Shoot']),
        )
        for bad in ({'index': True}, {'index': -1}, {'index': 1.5}, {'index': 'a'}, {'index': 5000}, {'before': 3}):
            check(
                f'bad restore field {bad} is 400',
                post(base, '/api/root/recent/restore', dict({'path': gone}, **bad))[0] == 400,
            )
        # an open while removed, then the undo
        code, j = post(base, '/api/root/add', {'root': dirs['Alpha']})
        check('open while an entry is removed', code == 200, (code, j))
        code, j = post(base, '/api/root/recent/restore', {'path': gone, 'index': 1, 'before': dups[0]})
        got = [r['path'] for r in j.get('recent_list', [])]
        check(
            'undo keeps the concurrent open and the order',
            code == 200 and got == [dirs['Alpha'], dirs['Shoot'], gone, dups[0], dups[1]],
            got,
        )  # the open trimmed the list to RECENT_ROOTS (the oldest, Beta, went); the undo adds one
        check('the restored entry is not opened', gone not in get(base, '/api/tree')['roots'])
        check('the open root is flagged open', any(r['open'] for r in j['recent_list'] if r['path'] == dirs['Alpha']))
        # remove one of the duplicates only
        code, j = post(base, '/api/root/recent/remove', {'path': dups[1]})
        got = [r['path'] for r in j['recent_list']]
        check('only the chosen duplicate goes', dups[0] in got and dups[1] not in got and dirs['Shoot'] in got, got)
        # bulk forget
        code, j = post(base, '/api/root/forget', {})
        check('bulk forget still clears', code == 200 and j.get('cleared') == len(got), (code, j))
        check(
            'list empty after forget',
            get(base, '/api/tree')['recent_list'] == [] and get(base, '/api/tree')['recent'] == 0,
        )
        check(
            'undo after forget restores a removed entry',
            post(base, '/api/root/recent/restore', {'path': dups[1]})[0] == 200,
        )
        check('no traceback in the viewer log', 'Traceback' not in open(os.path.join(work, 'viewer.log')).read())
    finally:
        for sg in (signal.SIGINT, signal.SIGTERM):
            if pr.poll() is not None:
                break
            pr.send_signal(sg)
            try:
                pr.wait(20)
            except subprocess.TimeoutExpired:
                pass
        log.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--port', type=int, default=8102)
    ap.add_argument(
        '--work', required=True, help='scratch folder inside the workspace (a sub-folder is made and removed)'
    )
    a = ap.parse_args()
    if a.port in (8052, 8053, 8054, 8060, 8061):
        sys.exit('refused: reserved port')
    work = os.path.join(os.path.abspath(a.work), f'recent_{os.getpid()}')
    os.makedirs(work)
    try:
        import af_viewer as av

        unit(av, work)
        nonlocal_http(av, work)
        viewer(work, a.port)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print('OK' if not FAILS else f'FAILED: {len(FAILS)}')
    sys.exit(1 if FAILS else 0)


if __name__ == '__main__':
    main()
