# SPDX-License-Identifier: GPL-3.0-or-later
"""Focused checks of the runtime analysis worker count (Settings > Performance, /api/workers, field/workload.py).

    python tools/check_workers.py [--root FOLDER] [--port 8106] [--scratch DIR] [--unit-only]

Unit part (no viewer): Measure's pick (smallest count within 5 % of the best), its candidate counts and sample,
the steady rate over whole loops, AutoCap's steps (shrink on inflation without more frames/s, grow when flat, bounds),
ElasticPool (a larger size adds a shard at once, a smaller one waits for an idle point; routing; retire; close).

Viewer part (real viewers from this tree on --port, scratch state folders under --scratch, the folder --root read
only, default the bif test set): -j forcing (409, rows disabled state), persistence of n and auto in workers.json
across a restart, 400 / 409 answers, a worker count changed twice during a first pass gives rows identical to a
fixed -j run (the timing fields rb_ms and raw_ms aside), a count shrunk mid-pass (8 -> 2) holds 2 frames in
flight, grown again (2 -> 8) runs 8 workers within 1 s and the rate rises, rows again identical, Measure pauses the pass (no row lands, cache.json unchanged),
Stop ends it within about 2 s and the pass resumes and completes, a full Measure writes neither cache.json nor a row
and stores its result in workers.json. Exit status 1 on any failure."""

import argparse
import hashlib
import json
import math
import os
import shutil
import signal
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from field import workload  # noqa: E402

RESERVED = (8052, 8053, 8054, 8060, 8061)
TIMING = ('rb_ms', 'raw_ms')


class Unit(unittest.TestCase):
    def test_pick_smallest_within_tol(self):
        self.assertEqual(workload.pick({2: 10, 8: 29, 16: 31, 30: 31.5}), (16, 30))
        self.assertEqual(workload.pick({2: 10, 8: 30.0, 16: 31.5}), (8, 16))
        self.assertEqual(workload.pick({4: None}), (None, None))

    def test_candidates(self):
        c = workload.candidates(32, 30, 12)
        self.assertTrue({2, 30, 12, 32} <= set(c) and len(c) <= 5 and c == sorted(c))
        self.assertEqual(workload.candidates(1, 1, 1), [1])
        self.assertTrue(set(workload.candidates(4, 2, 3)) <= {1, 2, 3, 4})

    def test_sample_spread(self):
        p = [f'f{i:03d}' for i in range(116)]
        s = workload.sample(p)
        self.assertEqual((len(s), s[0], s[-1]), (24, 'f000', 'f115'))
        self.assertEqual(workload.sample(p[:5]), p[:5])

    def test_steady_rate_whole_loops(self):
        done = [0.1 * k for k in range(1, 41)]  # 10 frames per loop, 4 loops, 1 s each
        self.assertAlmostEqual(workload.steady_rate(done, 10, 4.0), 10.0)
        self.assertIsNone(workload.steady_rate(done[:5], 10, 1.0))

    def test_autocap(self):
        a = workload.AutoCap(16)
        a.start(False)
        self.assertEqual(a.cap, 8)
        for _ in range(16):  # cool start window: 0.5 CPU s per frame
            a.feed(0.5)
        self.assertAlmostEqual(a.base, 0.5)
        for _ in range(16):  # flat: grows by a quarter
            a.feed(0.5)
        self.assertEqual(a.cap, 10)
        a.prev_fps = 1e9  # frames/s cannot have risen: inflation shrinks
        for _ in range(20):
            a.feed(0.7)
        self.assertEqual(a.cap, 8)
        a.cap = 16
        a.means.clear()
        for _ in range(40):
            a.feed(0.5)
        self.assertEqual(a.cap, 16)  # never above the pool size
        a.cap, a.prev_fps = 1, 1e9
        for _ in range(8):
            a.feed(5.0)
        self.assertEqual(a.cap, 1)  # never below 1

    def test_elastic_pool(self):
        from concurrent.futures import Future

        made, ended, trackers = [], [], []

        class Ex:
            def __init__(self, n, tr):
                self.n, self.tr, self._pending_work_items, self._processes, self.futs = n, tr, {}, {}, []

            def submit(self, *a):
                f = Future()
                self.futs.append(f)
                self._pending_work_items[len(self.futs)] = f
                return f

            def shutdown(self, **k):
                pass

        def make(n, tr):
            made.append(Ex(n, tr))
            return made[-1]

        p = workload.ElasticPool(make, 4, ended.append, lambda: trackers.append(object()) or trackers[-1])
        fs = [p.submit(1) for _ in range(4)]
        self.assertEqual((len(made), p.live, p.slots), (1, 4, 4))
        self.assertTrue(p.resize(6))  # busy: growing still adds a shard at once
        self.assertEqual((len(made), made[1].n, p.live, p.slots), (2, 2, 6, 6))
        self.assertIs(made[1].tr, made[0].tr)  # one tracker for every shard
        p.submit(1)
        p.submit(1)
        self.assertEqual(len(made[1].futs), 2)  # the new tasks go to the shard with idle workers
        p.submit(1)  # every worker busy: one queued, still no third shard
        self.assertEqual(len(made), 2)
        self.assertFalse(p.resize(2))  # busy: the smaller size waits for an idle point
        self.assertEqual(p.live, 6)
        for e in made:
            for f in e.futs:
                f.set_result(None)
            e._pending_work_items = {}
        self.assertTrue(p.settle())
        self.assertEqual((p.live, p.slots), (0, 2))
        p.submit(1)
        self.assertEqual((len(made), made[-1].n, p.live), (3, 2, 2))
        self.assertIsNot(made[-1].tr, made[0].tr)  # a new generation, a new tracker
        self.assertFalse(p.settle())  # the size it has
        made[-1].futs[0].set_result(None)
        made[-1]._pending_work_items = {}
        self.assertTrue(p.retire())
        self.assertEqual(p.processes(), 0)
        time.sleep(0.2)
        self.assertEqual(len(ended), 3)
        p.close()
        self.assertRaises(RuntimeError, p.submit, 1)  # closed: no executor is made after it
        del fs


def canon(v):
    if isinstance(v, float):
        return 'nan' if math.isnan(v) else float(v).hex()
    if isinstance(v, dict):
        return {str(k): canon(x) for k, x in sorted(v.items()) if k not in TIMING}
    if isinstance(v, (list, tuple)):
        return [canon(x) for x in v]
    return v


def rows_of(state):
    """{file name: hash of the stored row, timing fields aside} from a state folder's cache.json"""
    with open(os.path.join(state, 'cache.json')) as f:
        c = json.load(f)
    return {
        os.path.basename(k.split(':')[1]): hashlib.sha256(json.dumps(canon(r), sort_keys=True).encode()).hexdigest()
        for k, r in c.items()
    }


class Viewer:
    def __init__(self, a, name, extra=(), env=None):
        self.a, self.state = a, os.path.join(a.scratch, name)
        self.extra, self.env, self.proc = list(extra), env or {}, None

    def start(self, fresh=True):
        if fresh:
            shutil.rmtree(self.state, ignore_errors=True)
        os.makedirs(self.state, exist_ok=True)
        cmd = [sys.executable, os.path.join(ROOT, 'af_viewer.py'), self.a.root, '--port', str(self.a.port)]
        cmd += ['--host', '127.0.0.1', '--state-dir', self.state, '--ratings', os.path.join(self.state, 'r.csv')]
        cmd += ['--owner', 'agent:hawk-workers-ui', '--detector', 'off', *self.extra]
        env = dict(os.environ, TMPDIR=self.a.scratch, **self.env)
        self.log = open(os.path.join(self.state, '..', os.path.basename(self.state) + '.log'), 'a')
        self.proc = subprocess.Popen(cmd, stdout=self.log, stderr=subprocess.STDOUT, env=env)
        t_end = time.time() + 90
        while time.time() < t_end:
            try:
                return self.get('/api/workers')
            except OSError:
                if self.proc.poll() is not None:
                    raise RuntimeError('viewer exited at start')
                time.sleep(0.3)
        raise RuntimeError('viewer did not answer')

    def stop(self):
        if self.proc is None:
            return
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGKILL):
            if self.proc.poll() is not None:
                break
            self.proc.send_signal(sig)
            try:
                self.proc.wait(20)
            except subprocess.TimeoutExpired:
                pass
        self.proc = None
        self.log.close()

    def url(self, path):
        return f'http://127.0.0.1:{self.a.port}{path}'

    def get(self, path):
        with urllib.request.urlopen(self.url(path), timeout=30) as r:
            return json.load(r)

    def post(self, q):
        req = urllib.request.Request(
            self.url('/api/workers'), json.dumps(q).encode(), {'Content-Type': 'application/json'}
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def open(self):
        return self.get('/api/folder?d=' + urllib.parse.quote(self.a.root))

    def status(self):
        return self.get('/api/status?d=' + urllib.parse.quote(self.a.root))

    def wait_done(self, limit=600):
        t_end = time.time() + limit
        while time.time() < t_end:
            s = self.status()
            if s.get('state') in ('done', 'error'):
                return s
            time.sleep(0.5)
        raise RuntimeError('the first pass did not finish')

    def wait_measure(self, limit):
        t_end = time.time() + limit
        while time.time() < t_end:
            m = self.get('/api/workers')['measure']
            if m['state'] != 'running':
                return m
            time.sleep(0.2)
        return None


FAILS = []


def check(ok, what):
    print(('PASS ' if ok else 'FAIL ') + what, flush=True)
    if not ok:
        FAILS.append(what)


def viewer_checks(a):
    # 1. the baseline: a fixed -j 4 run; -j forces the setting
    v = Viewer(a, 'fixed', ['-j', '4'])
    try:
        w = v.start()
        check(w['forced'] == '-j' and w['n'] == 4, f'-j 4 forces the setting (forced {w["forced"]}, n {w["n"]})')
        code, _ = v.post({'n': 3})
        check(code == 409, f'POST n with -j: 409 (got {code})')
        code, _ = v.post({'measure': 'start'})
        check(code == 409, f'POST measure with -j: 409 (got {code})')
        v.open()
        check(v.wait_done()['state'] == 'done', 'fixed -j 4 pass done')
    finally:
        v.stop()
    base = rows_of(v.state)
    check(not os.path.exists(os.path.join(v.state, 'workers.json')), '-j writes no workers.json')

    # 2. the count changed twice during a pass; 400 / 409 answers; persistence
    v = Viewer(a, 'changed')
    try:
        w = v.start()
        check(w['forced'] is None and w['n'] == w['default'], f'no -j, no file: default {w["default"]}')
        code, _ = v.post({'measure': 'start'})
        check(code == 409, f'Measure without an open folder: 409 (got {code})')
        for bad in ({'n': 0}, {'n': w['usable'] + 1}, {'n': 2.5}, {'auto': 'yes'}, {}):
            code, _ = v.post(bad)
            check(code == 400, f'POST {bad}: 400 (got {code})')
        code, j = v.post({'n': 2})
        check(code == 200 and j['active'] == 2, 'POST n 2')
        v.open()
        t0 = time.time()
        while v.status().get('done', 0) < 20 and time.time() - t0 < 120:
            time.sleep(0.2)
        code, j = v.post({'n': 6})
        d1 = v.status().get('done')
        check(code == 200 and j['active'] == 6, f'n 2 -> 6 during the pass (at {d1} rows)')
        while v.status().get('done', 0) < 70 and time.time() - t0 < 240:
            time.sleep(0.2)
        code, j = v.post({'n': 3})
        check(code == 200 and j['active'] == 3, f'n 6 -> 3 during the pass (at {v.status().get("done")} rows)')
        s = v.wait_done()
        check(s['state'] == 'done' and s['done'] == s['total'], 'changed pass done')
        code, _ = v.post({'auto': True})
        check(code == 200, 'POST auto on')
    finally:
        v.stop()
    got = rows_of(v.state)
    diff = sorted(k for k in base if got.get(k) != base[k])
    check(
        len(got) == len(base) and not diff,
        f'rows with n 2 -> 6 -> 3 mid-pass identical to -j 4 ({len(got)} frames, differ: {diff[:5]})',
    )
    with open(os.path.join(v.state, 'workers.json')) as f:
        c = json.load(f)
    check(c.get('n') == 3 and c.get('auto') is True, f'workers.json holds n 3, auto on ({c})')
    try:
        w = v.start(fresh=False)
        check(w['n'] == 3 and w['auto']['on'] and w['size'] == w['default'], 'restart: n 3 and auto on kept')
    finally:
        v.stop()

    # 2b. shrinking mid-pass holds exactly the new count in flight (8 -> 2); growing mid-pass takes effect at once
    # (2 -> 8: 8 processes, 8 frames in flight, the rate rises); rows still identical; after the pass a smaller count
    # rebuilds the pool smaller. The windows sit in the middle of the pass (bif: 116 frames, about 4 s at 8 workers)
    v = Viewer(a, 'grow')
    try:
        v.start()
        v.post({'n': 8})
        time.sleep(3)  # the pool warmed
        v.open()
        t0 = time.time()

        def window(seconds):
            """the most processes and frames in flight seen in the next seconds, and the frames/s over them"""
            np_, nb, d0, ta = 0, 0, v.status().get('done', 0), time.time()
            while time.time() < ta + seconds:
                w = v.get('/api/workers')
                np_, nb = max(np_, w['pool']), max(nb, w['busy'])
                time.sleep(0.05)
            return np_, nb, (v.status().get('done', 0) - d0) / (time.time() - ta)

        while v.status().get('done', 0) < 8 and time.time() - t0 < 120:
            time.sleep(0.05)
        code, _ = v.post({'n': 2})
        at = v.status().get('done')
        time.sleep(1.0)  # the frames in flight finish
        p0, b0, r0 = window(1.5)
        n0 = v.status()
        check(
            code == 200 and b0 <= 2 and n0['done'] < n0['total'],
            f'n 8 -> 2 at {at} rows: at most {b0} frames in flight ({p0} processes kept until the pass ends)',
        )
        code, _ = v.post({'n': 8})
        at = v.status().get('done')
        p1, b1, r1 = window(1.0)
        n1 = v.status()
        check(
            code == 200 and p1 == 8 and b1 == 8 and n1['done'] < n1['total'],
            f'n 2 -> 8 at {at} rows: {p1} processes, {b1} frames in flight within 1 s',
        )
        check(r1 > 1.8 * r0, f'n 2 -> 8: the rate rises ({r0:.1f} -> {r1:.1f} frames/s, first second included)')
        s = v.wait_done()
        check(s['state'] == 'done' and s['done'] == s['total'], 'shrunk / grown pass done')
        v.post({'n': 2})
        time.sleep(1.5)
        w = v.get('/api/workers')
        check(w['pool'] <= 2, f'n 8 -> 2 after the pass: the pool is rebuilt smaller ({w["pool"]} processes)')
    finally:
        v.stop()
    got = rows_of(v.state)
    diff = sorted(k for k in base if got.get(k) != base[k])
    check(
        len(got) == len(base) and not diff,
        f'rows with n 8 -> 2 -> 8 mid-pass identical to -j 4 ({len(got)} frames, differ: {diff[:5]})',
    )

    # 3. Measure pauses a running pass, Stop resumes it; a full Measure writes no row
    v = Viewer(a, 'measure', env={'MAGPIE_MEASURE_S': str(a.measure_s)})
    try:
        v.start()
        v.post({'n': 2})
        v.open()
        t0 = time.time()
        while v.status().get('done', 0) < 15 and time.time() - t0 < 120:
            time.sleep(0.2)
        cp = os.path.join(v.state, 'cache.json')
        code, j = v.post({'measure': 'start', 'd': a.root})
        check(code == 200 and j['active'] == 0, 'Measure starts during the pass (cap 0)')
        code, _ = v.post({'n': 5})
        check(code == 409, f'POST n while Measure runs: 409 (got {code})')
        code, _ = v.post({'measure': 'start'})
        check(code == 409, f'second Measure: 409 (got {code})')
        time.sleep(4)  # the frames in flight finish
        d0, m0 = v.status()['done'], os.stat(cp).st_mtime_ns if os.path.exists(cp) else None
        time.sleep(4)
        d1 = v.status()['done']
        check(d1 == d0, f'pass paused while measuring ({d0} -> {d1} rows)')
        check(v.get('/api/workers')['measure']['trying'] is not None, 'Measure is trying a count')
        t_stop = time.time()
        v.post({'measure': 'stop'})
        m = v.wait_measure(5)
        dt = time.time() - t_stop
        check(m is not None and m['state'] == 'idle' and dt < 2.5, f'Stop ends Measure in {dt:.1f} s')
        m1 = os.stat(cp).st_mtime_ns if os.path.exists(cp) else None
        check(m1 == m0, 'cache.json not written while measuring')
        s = v.wait_done()
        check(s['state'] == 'done' and s['done'] == s['total'], f'pass resumed and done ({s["done"]}/{s["total"]})')
        before = open(cp, 'rb').read()
        code, _ = v.post({'measure': 'start'})
        m = v.wait_measure(a.measure_s + 60)
        r = (m or {}).get('result') or {}
        check(
            code == 200 and m is not None and m['state'] == 'done' and r.get('pick'),
            f'full Measure done: pick {r.get("pick")}, rows {[(x["j"], x["fps"]) for x in r.get("rows", [])]}',
        )
        check(open(cp, 'rb').read() == before, 'full Measure: cache.json unchanged')
        check(v.status()['done'] == s['done'], 'full Measure: no row added')
        with open(os.path.join(v.state, 'workers.json')) as f:
            check((json.load(f).get('measure') or {}).get('pick') == r.get('pick'), 'Measure result in workers.json')
        code, j = v.post({'use': r.get('pick')})
        check(code == 200 and j['n'] == r.get('pick'), f'Use {r.get("pick")}')
    finally:
        v.stop()
    got = rows_of(v.state)
    check(got == base, 'rows of the paused / measured pass identical to -j 4')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--root', default=os.path.join(os.environ.get('MAGPIE_RAWS', ''), 'testsets/bif-bursts-2026-10-24'))
    ap.add_argument('--port', type=int, default=8106)
    ap.add_argument(
        '--scratch', required=True, help='scratch folder (short path: the pool socket and TMPDIR live there)'
    )
    ap.add_argument('--measure-s', type=float, default=15.0, help='Measure budget of the viewer part')
    ap.add_argument('--unit-only', action='store_true')
    a = ap.parse_args()
    if a.port in RESERVED:
        sys.exit(f'port {a.port} is reserved')
    r = unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(Unit))
    if not r.wasSuccessful():
        FAILS.append('unit')
    if not a.unit_only:
        a.scratch = os.path.abspath(a.scratch)
        os.makedirs(a.scratch, exist_ok=True)
        viewer_checks(a)
    print('FAIL: ' + '; '.join(FAILS) if FAILS else 'OK')
    sys.exit(1 if FAILS else 0)


if __name__ == '__main__':
    main()
