#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Benchmark the viewer's browsing path: first pass, per-frame requests, burst subject detection.

It starts a scratch viewer on a test port, waits with timeouts, measures each stage over HTTP and stops the viewer
by PID (SIGINT, then SIGTERM, then the worker processes it left, by PID). Stages:

  first   pass 1 of ROOT on a fresh state folder (cold), then the same folder after a restart (warm: the analysis
          cache is reused, only the scoring runs). Per run: time to the first analysed frame, time to done, frames
          per second, CPU seconds of the server and its worker processes (from /proc), pool utilisation
          (CPU s / (wall s x worker processes)) and the bytes of /api/status.
  frames  the requests the page issues on a frame switch, on k sampled frames: /api/prvw, /api/thumb, /api/full,
          /api/exif, /api/libview/rows and /api/subject. Per URL: the first request is the cold hit, the second the
          warm hit (median over the k frames), and the payload bytes. Also the bytes of /api/folder and /api/status.
  burst   T on one burst: GET /api/trackcands on its first frame (the detector runs), then POST /api/track with the
          first candidate's box (else the frame's AF box), each cold and warm, and GET /api/tracked.

The page-side timing (headless Chrome, key to paint) is a separate job: --page is a stub that exits with status 2.

usage:
  python tools/bench_browse.py ROOT --scratch DIR [--stages first,frames,burst] [--port 8104] [-j N]
                               [--repeats N] [--samples K] [--src DIR] [--py PYTHON] [--label TEXT] [--json OUT]

ROOT is a folder of CR3 files, read only. --src is the tree to run (default: this repository); --py the viewer's
Python (default: this interpreter). Test ports are 8101-8119; 8052-8054, 8060 and 8061 belong to other viewers and
are refused. Scratch state folders stay under --scratch; delete them by hand.
"""

import argparse
import json
import os
import re
import shutil
import signal
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
RESERVED_PORTS = {8052, 8053, 8054, 8060, 8061}  # the live viewer and other users' viewers: never touched
AGENT_PORTS = range(8101, 8120)
HTTP_TIMEOUT = 120.0  # s, one ordinary request
TRACK_TIMEOUT = 600.0  # s, one GET /api/trackcands or POST /api/track
READY_TIMEOUT = 90.0  # s, the viewer answers GET /api/engines
PASS1_TIMEOUT = 3600.0  # s, one folder's first pass
STOP_WAIT_INT = 15.0  # s after SIGINT
STOP_WAIT_TERM = 10.0  # s after SIGTERM
POLL = 0.1  # s between two GET /api/status polls
CLK_TCK = os.sysconf('SC_CLK_TCK')


# ---- HTTP -----------------------------------------------------------------------------------------------------------
def http(port, path, body=None, timeout=HTTP_TIMEOUT):
    """-> (status, body bytes, seconds). A dict body makes a POST with JSON. HTTP errors return their status."""
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(f'http://127.0.0.1:{port}{path}', data=data, method='GET' if data is None else 'POST')
    if data is not None:
        req.add_header('Content-Type', 'application/json')
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            status, payload = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, payload = e.code, e.read()
    return status, payload, time.perf_counter() - t0


def jget(port, path, timeout=HTTP_TIMEOUT):
    """GET a JSON endpoint -> (parsed or None, bytes, seconds)."""
    _, body, dt = http(port, path, timeout=timeout)
    try:
        return json.loads(body), len(body), dt
    except ValueError:
        return None, len(body), dt


def qs(**kw):
    """query string of the given parameters; None values are dropped."""
    return '?' + urllib.parse.urlencode({k: v for k, v in kw.items() if v is not None})


# ---- processes (Linux /proc) ----------------------------------------------------------------------------------------
def _stat_fields(pid):
    """the fields of /proc/<pid>/stat after the command name, or None when the process is gone."""
    try:
        with open(f'/proc/{pid}/stat') as f:
            return f.read().rsplit(')', 1)[1].split()
    except (OSError, IndexError):
        return None


def descendants(pid):
    """pid and every process below it, now."""
    kids = {}
    for name in os.listdir('/proc'):
        if name.isdigit():
            fields = _stat_fields(int(name))
            if fields:
                kids.setdefault(int(fields[1]), []).append(int(name))
    out, todo = [], [pid]
    while todo:
        p = todo.pop()
        if p not in out:
            out.append(p)
            todo += kids.get(p, [])
    return out


def cpu_ticks(pids):
    """{pid: utime + stime, in clock ticks} of the pids still in /proc (fields 14 and 15 of stat)."""
    out = {}
    for p in pids:
        fields = _stat_fields(p)
        if fields:
            out[p] = int(fields[11]) + int(fields[12])
    return out


def cpu_seconds(before, after):
    """CPU seconds used between two cpu_ticks() maps, over the pids present in both."""
    return sum(after[p] - before[p] for p in before if p in after) / CLK_TCK


def pid_alive(pid):
    fields = _stat_fields(pid)
    return bool(fields) and fields[0] != 'Z'


def wait_gone(pids, timeout):
    """True when none of pids is alive after timeout seconds."""
    end = time.monotonic() + timeout
    while any(pid_alive(p) for p in pids) and time.monotonic() < end:
        time.sleep(0.2)
    return not any(pid_alive(p) for p in pids)


class Viewer:
    """One scratch viewer process: start, wait until it answers, stop by PID."""

    def __init__(self, args, state_dir):
        self.args, self.state_dir = args, state_dir
        self.pid = None
        self.proc = None
        self.leftover = 0

    def start(self):
        a = self.args
        os.makedirs(self.state_dir, exist_ok=True)
        cmd = [
            a.py,
            os.path.join(a.src, 'af_viewer.py'),
            a.root,
            '--host',
            '127.0.0.1',
            '--port',
            str(a.port),
            '--owner',
            'agent',
            '--state-dir',
            self.state_dir,
            '--ratings',
            os.path.join(self.state_dir, 'ratings-scratch.csv'),
        ]
        if a.jobs:
            cmd += ['-j', str(a.jobs)]
        log_path = os.path.join(a.scratch, 'viewer.log')  # the viewer's output: kept in scratch, not printed
        with open(log_path, 'ab') as log:
            self.proc = subprocess.Popen(cmd, cwd=a.src, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        self.pid = self.proc.pid
        end = time.monotonic() + READY_TIMEOUT
        while time.monotonic() < end:
            if self.proc.poll() is not None:
                raise RuntimeError(f'viewer exited at start (code {self.proc.returncode}); log {log_path}')
            try:
                if http(a.port, '/api/engines', timeout=5)[0] == 200:
                    return
            except OSError:
                pass
            time.sleep(0.25)
        self.stop()
        raise TimeoutError(f'viewer not ready after {READY_TIMEOUT} s; log {log_path}')

    def stop(self):
        """SIGINT to the viewer, then SIGTERM; then SIGTERM to the workers it left behind, by PID."""
        if self.pid is None:
            return
        kids = [p for p in descendants(self.pid) if p != self.pid]
        for sig, wait_s in ((signal.SIGINT, STOP_WAIT_INT), (signal.SIGTERM, STOP_WAIT_TERM)):
            if not pid_alive(self.pid):
                break
            os.kill(self.pid, sig)
            wait_gone([self.pid], wait_s)
        if self.proc is not None:
            try:
                self.proc.wait(timeout=5)  # reaps the child; a zombie is not alive
            except subprocess.TimeoutExpired:
                pass
        left = [p for p in kids if pid_alive(p)]
        for p in left:
            os.kill(p, signal.SIGTERM)
        wait_gone(left, STOP_WAIT_TERM)
        self.leftover = sum(pid_alive(p) for p in left)  # still alive after SIGTERM: reported, not escalated
        self.pid = self.proc = None


def _ms(vals):
    return round(1000 * statistics.median(vals), 2) if vals else None


# ---- stage: first pass --------------------------------------------------------------------------------------------
def stage_first(args, state_dir, label, log):
    """pass 1 of ROOT on state_dir: one cold or warm run, with timings and CPU."""
    v = Viewer(args, state_dir)
    v.start()
    try:
        ticks0 = cpu_ticks(descendants(v.pid))
        t0 = time.perf_counter()
        http(args.port, '/api/folder' + qs(d=args.root))  # starts pass 1 (or returns the cached state)
        workers = [p for p in descendants(v.pid) if p != v.pid]
        t_first = t_done = None
        last, total, status_bytes = {}, 0, 0
        end = time.monotonic() + PASS1_TIMEOUT
        while time.monotonic() < end:
            st, status_bytes, _ = jget(args.port, '/api/status' + qs(d=args.root), timeout=30)
            last = st or {}
            now = time.perf_counter() - t0
            if last.get('done') and t_first is None:
                t_first = now
            if last.get('state') not in (None, 'running'):
                t_done = now
                break
            time.sleep(POLL)
        if t_done is None:
            raise TimeoutError(f'pass 1 not done after {PASS1_TIMEOUT} s; state {last.get("state")}')
        total = last.get('total', 0)
        cpu = cpu_seconds(ticks0, cpu_ticks(descendants(v.pid)))
        workers = max(1, len([p for p in descendants(v.pid) if p != v.pid]) or len(workers))
        res = {
            'label': label,
            'state_dir': state_dir,
            'total': total,
            'state': last.get('state'),
            'errors': last.get('err'),
            't_first_s': round(t_first, 3) if t_first is not None else None,
            't_done_s': round(t_done, 3),
            'frames_per_s': round(total / t_done, 2) if total and t_done else None,
            'ms_per_frame_wall': round(1000 * t_done / total, 2) if total else None,
            'cpu_s': round(cpu, 2),
            'workers': workers,
            'pool_util': round(cpu / (t_done * workers), 3) if t_done else None,
            'status_bytes': status_bytes,
        }
    finally:
        v.stop()
    res['leftover'] = v.leftover
    log(
        f'  first[{label}]: {res["total"]} frames, first row {res["t_first_s"]} s, done {res["t_done_s"]} s, '
        f'{res["frames_per_s"]} fr/s, cpu {res["cpu_s"]} s over {res["workers"]} workers, util {res["pool_util"]}'
    )
    return res


# ---- stage: per-frame requests ------------------------------------------------------------------------------------
# one entry per switch of the viewer page that reads one frame. The lambdas take the frame's absolute path.
REQUEST_ENDPOINTS = {
    'prvw': lambda p: '/api/prvw' + qs(p=p),
    'thumb': lambda p: '/api/thumb' + qs(p=p),
    'full': lambda p: '/api/full' + qs(p=p),
    'exif': lambda p: '/api/exif' + qs(p=p),
    'subject': lambda p: '/api/subject' + qs(p=p),
    'libview': lambda p: '/api/libview' + qs(p=p, blind=0),
    'libview_rows': lambda p: '/api/libview/rows' + qs(p=p, blind=0),
}
FRAME_ENDPOINTS = REQUEST_ENDPOINTS  # old name


def wait_folder_done(args):
    """poll GET /api/status until the folder is done; -> the /api/folder JSON and its byte count."""
    end = time.monotonic() + PASS1_TIMEOUT
    while time.monotonic() < end:
        st, _, _ = jget(args.port, '/api/status' + qs(d=args.root), timeout=30)
        if st and st.get('state') not in (None, 'running'):
            folder, nbytes, _ = jget(args.port, '/api/folder' + qs(d=args.root))
            return folder or {}, nbytes
        time.sleep(POLL)
    raise TimeoutError(f'folder not done after {PASS1_TIMEOUT} s')


def stage_requests(args, state_dir, log):
    """Per endpoint one fresh viewer on state_dir (cached folder state, empty in-memory LRU). Cold = the first
    request for each sampled frame; warm = the same request again. Medians in ms, payload bytes per frame.
    The disk state is read, not rebuilt: state_dir must hold a finished first pass (the 'first' stage makes it)."""
    res = {'samples': 0, 'folder_bytes': None, 'status_bytes': None, 'endpoints': {}}
    frames = None
    for name, mk in REQUEST_ENDPOINTS.items():
        v = Viewer(args, state_dir)
        v.start()
        try:
            http(args.port, '/api/folder' + qs(d=args.root))  # cached state: returns at once; else starts pass 1
            folder, folder_bytes = wait_folder_done(args)
            if frames is None:
                rows = [r for r in folder.get('frames', []) if r.get('file') and not r.get('error')]
                step = max(1, len(rows) // max(1, args.samples))
                frames = [os.path.join(args.root, r['file']) for r in rows[::step][: args.samples]]
                res.update(
                    samples=len(frames),
                    folder_bytes=folder_bytes,
                    status_bytes=jget(args.port, '/api/status' + qs(d=args.root))[1],
                )
            cold, warm, sizes, codes = [], [], [], set()
            for p in frames:  # cold: first request for every frame in this process
                s1, b1, t1 = http(args.port, mk(p))
                cold.append(t1)
                sizes.append(len(b1))
                codes.add(s1)
            for p in frames:  # warm: the same requests again
                s2, _, t2 = http(args.port, mk(p))
                warm.append(t2)
                codes.add(s2)
        finally:
            v.stop()
        res['endpoints'][name] = {
            'cold_ms_median': _ms(cold),
            'warm_ms_median': _ms(warm),
            'bytes_median': int(statistics.median(sizes)) if sizes else None,
            'bytes_min': min(sizes) if sizes else None,
            'bytes_max': max(sizes) if sizes else None,
            'status_codes': sorted(codes),
            'leftover': v.leftover,
        }
        e = res['endpoints'][name]
        log(
            f'  requests[{name}]: cold {e["cold_ms_median"]} ms, warm {e["warm_ms_median"]} ms, '
            f'{e["bytes_median"]} B median, codes {e["status_codes"]}'
        )
    log(
        f'  requests: folder JSON {res["folder_bytes"]} B, status JSON {res["status_bytes"]} B, '
        f'{res["samples"]} frames sampled'
    )
    return res


def stage_frames(args, state_dir, log):
    """alias: the request-level stage"""
    return stage_requests(args, state_dir, log)


# ---- stage: burst -------------------------------------------------------------------------------------------------
def first_box(row):
    """the frame's own AF box (first of 'x0,y0,x1,y1;...' in af_boxes, single-point AF only), floats, or None.
    Mirrors the viewer's usable() test in the /api/trackcands handler."""
    if not row or row.get('af_mode') != 'single':
        return None
    parts = [p for p in str(row.get('af_boxes') or '').split(';') if p.strip()]
    try:
        v = [float(x) for x in parts[0].split(',')] if parts else []
    except ValueError:
        return None
    return v if len(v) == 4 else None


def pick_burst(folder):
    """(file, burst id): the first frame with an AF box in a burst of at least three analysed frames; else the
    first analysed frame with an AF box; else the first analysed frame."""
    rows = [r for r in folder.get('frames', []) if r.get('file') and not r.get('error')]
    groups = {}
    for r in rows:
        groups.setdefault(r.get('burst'), []).append(r)
    for rs in groups.values():
        if len(rs) >= 3:
            for r in rs:
                if first_box(r):
                    return r['file'], r.get('burst')
    for r in rows:
        if first_box(r):
            return r['file'], r.get('burst')
    return (rows[0]['file'], rows[0].get('burst')) if rows else (None, None)


def burst_box(cands_j, row):
    """(box, source) for POST /api/track: the first subject candidate's box, else the frame's own AF box."""
    cands = (cands_j or {}).get('candidates') or []
    if cands and isinstance(cands[0], dict) and cands[0].get('box'):
        return [float(x) for x in cands[0]['box']], 'candidate'
    b = first_box(row)
    return (b, 'af_boxes') if b else (None, None)


def stage_burst(args, state_dir, log):
    """T on one burst: candidates (cold, warm), then the track (cold, warm), then GET /api/tracked."""
    v = Viewer(args, state_dir)
    v.start()
    res = {}
    try:
        folder, _ = wait_folder_done(args)
        fname, bid = pick_burst(folder)
        res.update(file=fname, burst=bid)
        if not fname:
            res['error'] = 'no analysed frame'
            return res
        p = os.path.join(args.root, fname)
        c_cold, cands_j, _ = _get_timed(args, '/api/trackcands' + qs(p=p), TRACK_TIMEOUT)
        c_warm, _, _ = _get_timed(args, '/api/trackcands' + qs(p=p), TRACK_TIMEOUT)
        row = next((r for r in folder.get('frames', []) if r.get('file') == fname), {})
        cands = (cands_j or {}).get('candidates') or []
        res.update(
            trackcands_cold_s=round(c_cold, 3),
            trackcands_warm_s=round(c_warm, 3),
            candidates=len(cands),
        )
        box, res['box_src'] = burst_box(cands_j, row)
        if not box:
            res['error'] = 'no box: no candidate and no AF box on the frame'
            return res
        body = {'p': p, 'box': [float(x) for x in box]}
        t_cold, r1, _ = _post_timed(args, '/api/track', body)
        t_warm, r2, _ = _post_timed(args, '/api/track', body)
        t_get = jget(args.port, '/api/tracked' + qs(d=args.root), timeout=TRACK_TIMEOUT)[2]
        res.update(
            track_cold_s=round(t_cold, 3),
            track_warm_s=round(t_warm, 3),
            track_applied=bool((r1 or {}).get('applied')),
            track_warm_applied=bool((r2 or {}).get('applied')),
            tracked_get_s=round(t_get, 4),
        )
        log(
            f'  burst[{bid}]: trackcands cold {res["trackcands_cold_s"]} s, warm {res["trackcands_warm_s"]} s, '
            f'{res["candidates"]} cands; track cold {res["track_cold_s"]} s, warm {res["track_warm_s"]} s, '
            f'applied {res["track_applied"]}'
        )
    finally:
        v.stop()
    res['leftover'] = v.leftover
    return res


def _get_timed(args, path, timeout):
    j, nbytes, dt = jget(args.port, path, timeout=timeout)
    return dt, j, nbytes


def _post_timed(args, path, body):
    status, raw, dt = http(args.port, path, body=body, timeout=TRACK_TIMEOUT)
    try:
        j = json.loads(raw)
    except ValueError:
        j = None
    return dt, j, status


# ---- page hook ----------------------------------------------------------------------------------------------------
def page_hook(_args):
    """Page-side timing (key press to paint in headless Chrome) lives in tools/bench_browse_page.py."""
    print('page-side timing: run tools/bench_browse_page.py (see its --help)', file=sys.stderr)
    return 2


# ---- main ---------------------------------------------------------------------------------------------------------
def _read(path, default='unknown'):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return default


def cpu_model():
    for line in _read('/proc/cpuinfo', '').splitlines():
        if line.startswith('model name'):
            return line.split(':', 1)[1].strip()
    return 'unknown'


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__.split('\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument('root', help='folder of CR3 files (read only)')
    ap.add_argument('--scratch', required=True, help='scratch folder for state folders, the viewer log and the report')
    ap.add_argument('--stages', default='first,requests,burst', help='any of first,requests,burst (frames = requests)')
    ap.add_argument('--port', type=int, default=8104, help='test port 8101-8119 (default %(default)s)')
    ap.add_argument('-j', dest='jobs', type=int, default=None, help='analysis workers (default: the viewer default)')
    ap.add_argument(
        '--repeats', type=int, default=1, help='first-pass repeats, each a cold then a warm run (default 1)'
    )
    ap.add_argument('--samples', type=int, default=5, help='frames sampled by the frames stage (default %(default)s)')
    ap.add_argument('--src', default=REPO, help='source tree to run (default: this repository)')
    ap.add_argument('--py', default=sys.executable, help="the viewer's python (default: this interpreter)")
    ap.add_argument('--label', default='run', help='name of this run in the report (default %(default)s)')
    ap.add_argument('--json', help='report path (default <scratch>/bench-<label>.json)')
    ap.add_argument('--page', action='store_true', help='point to tools/bench_browse_page.py, the page-side timing')
    args = ap.parse_args(argv)
    if args.page:
        return page_hook(args)
    if args.port in RESERVED_PORTS or args.port not in AGENT_PORTS:
        ap.error(f'port {args.port} is not an agent test port (8101-8119)')
    if not os.path.isdir(args.root):
        ap.error(f'not a folder: {args.root}')
    stages = [s.strip() for s in args.stages.split(',') if s.strip()]
    if [s for s in stages if s not in ('first', 'frames', 'requests', 'burst')]:
        ap.error(f'unknown stage in {args.stages!r}')
    args.root = os.path.abspath(args.root)
    args.scratch = os.path.abspath(args.scratch)
    args.src = os.path.abspath(args.src)
    os.makedirs(args.scratch, exist_ok=True)
    stamp = re.sub(r'[^A-Za-z0-9_.-]', '_', args.label)
    json_path = args.json or os.path.join(args.scratch, f'bench-{stamp}.json')

    def log(msg):
        print(msg, flush=True)

    report = {
        'label': args.label,
        'src': args.src,
        'root': args.root,
        'port': args.port,
        'jobs': args.jobs or 'default',
        'python': sys.version.split()[0],
        'cpu': cpu_model(),
        'threads': os.cpu_count(),
        'governor': _read('/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor'),
        'stages': {},
    }
    cold_dir = os.path.join(args.scratch, f'state-{stamp}-cold')
    if 'first' in stages:
        runs = []
        for i in range(args.repeats):
            # a fresh state folder per cold run; the warm run restarts the viewer on the state the cold run left
            state = os.path.join(args.scratch, f'state-{stamp}-cold{i}')
            shutil.rmtree(state, ignore_errors=True)  # a cold run starts from an empty state folder
            runs.append(stage_first(args, state, f'cold{i}', log))
            runs.append(stage_first(args, state, f'warm{i}', log))
        report['stages']['first'] = runs
        cold_dir = os.path.join(args.scratch, f'state-{stamp}-cold0')
    if 'frames' in stages or 'requests' in stages:
        report['stages']['requests'] = stage_requests(args, cold_dir, log)
    if 'burst' in stages:
        report['stages']['burst'] = stage_burst(args, cold_dir, log)
    with open(json_path, 'w') as f:
        json.dump(report, f, indent=1)
    log(f'report: {json_path}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
