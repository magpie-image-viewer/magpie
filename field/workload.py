# SPDX-License-Identifier: GPL-3.0-or-later
"""The analysis worker count: sensors, the pool whose size changes between tasks, Auto and Measure.

Runtime module (the viewer's Settings > Performance rows; tools/bench_workers.py imports the sensors and rates from
here). Nothing here reads a frame or changes a reading: the worker count only decides how many frames are analysed at
once, and every frame gives the same row with any count.

- Sensors (Linux /sys, each optional, None when missing): the CPU clock (cpufreq), the package temperature (hwmon
  coretemp / k10temp / zenpower, else a thermal zone), RAPL energy, AC or battery, a process's RSS.
- ElasticPool: a process pool whose size can change while the viewer runs. Its users keep the ElasticPool, which
  forwards submit and map to its ProcessPoolExecutors: a larger size adds an executor of the missing workers at once
  (a running pass uses them within a second or two), a smaller one replaces the executors only at an idle point (no
  task queued or running); no frame is dropped, run twice or reordered.
- AutoCap: the experimental Auto mode. It moves the cap of frames in flight during a pass from the worker CPU seconds
  per frame (time.process_time in the worker around each frame): throttling and SMT contention raise them whichever
  frames come up, the frames' own cost spread only on average, so it compares medians of windows with the window of
  the cool start, with hysteresis.
- MeasureRun: the Measure button. A fixed sample of the open folder's frames, repeated in the same order, through the
  real first-pass worker on a fresh pool per candidate worker count, within a time budget; the steady frames/s per
  count and a pick: the SMALLEST count within 5 % of the best (a laptop that throttles under full load gains nothing
  from the last workers but pays their memory and heat)."""

import glob
import os
import statistics
import sys
import threading
import time
from collections import deque

FIRST_WINDOW = 15.0
TOL = 0.05  # Measure's pick: the smallest count within this share of the best frames/s
MB_PER_WORKER = 280  # the resident memory of one analysis worker, about (docs/STATUS.md, Speed)


def read(path, conv=float):
    try:
        with open(path) as f:
            return conv(f.read().strip())
    except (OSError, ValueError):
        return None


def temp_path():
    """the package temperature file (coretemp, k10temp, zenpower; else a thermal zone), or None"""
    for d in sorted(glob.glob('/sys/class/hwmon/hwmon*')):
        if read(f'{d}/name', str) in ('coretemp', 'k10temp', 'zenpower') and os.path.exists(f'{d}/temp1_input'):
            return f'{d}/temp1_input'
    for want in ('x86_pkg_temp', 'acpitz'):
        for d in sorted(glob.glob('/sys/class/thermal/thermal_zone*')):
            if read(f'{d}/type', str) == want:
                return f'{d}/temp'
    return None


TEMP = temp_path()
RAPL = '/sys/class/powercap/intel-rapl:0/energy_uj'


def temp_c():
    v = read(TEMP) if TEMP else None
    return None if v is None else v / 1000


def on_ac():
    """'AC', 'battery' or None (no power supply information)"""
    supplies = glob.glob('/sys/class/power_supply/*')
    if any(read(f'{p}/type', str) == 'Mains' and read(f'{p}/online') == 1 for p in supplies):
        return 'AC'
    for p in supplies:
        if read(f'{p}/type', str) == 'Battery' and read(f'{p}/scope', str) != 'Device':
            return 'battery' if read(f'{p}/status', str) == 'Discharging' else 'AC'
    return None


def proc_kb(pid, key='VmRSS:'):
    try:
        with open(f'/proc/{pid}/status') as f:
            return next((int(line.split()[1]) for line in f if line.startswith(key)), 0)
    except OSError:
        return 0


def cpu_ids():
    return sorted(os.sched_getaffinity(0)) if hasattr(os, 'sched_getaffinity') else []


def clock_mhz(cpus, top=None):
    """the mean current clock of cpus in MHz (of the top fastest ones when top is given: the busy ones), or None"""
    f = [read(f'/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq') for c in cpus]
    f = sorted((x for x in f if x is not None), reverse=True)[: top or None]
    return sum(f) / len(f) / 1000 if f else None


class Sampler(threading.Thread):
    """every second: mean clock of cpus (MHz), package temperature, RAPL energy, pool RSS (sum over pids)"""

    def __init__(self, cpus, pids):
        super().__init__(daemon=True)
        self.cpus, self.pids, self.stop, self.s = cpus, pids, threading.Event(), []

    def run(self):
        while not self.stop.is_set():
            rss = sum(proc_kb(p) for p in self.pids) if sys.platform.startswith('linux') else None
            self.s.append((time.monotonic(), clock_mhz(self.cpus), temp_c(), read(RAPL), rss))
            self.stop.wait(1.0)

    def summary(self):
        col = lambda i: [x[i] for x in self.s if x[i] is not None]
        mhz, temp, e, rss = col(1), col(2), [(x[0], x[3]) for x in self.s if x[3] is not None], col(4)
        watts = None
        if len(e) >= 2 and e[-1][1] >= e[0][1]:  # a wrapped counter is skipped
            watts = (e[-1][1] - e[0][1]) / 1e6 / (e[-1][0] - e[0][0])
        return dict(
            mhz=sum(mhz) / len(mhz) if mhz else None,
            peak_temp=max(temp) if temp else None,
            watts=watts,
            rss_mb=max(rss) / 1024 if rss else None,
        )


def rates(done, n, wall):
    """-> (first f/s, steady f/s, whole loops). Frames differ in cost (a frame without a box is 10 times cheaper), so a
    window spans whole loops of the folder: the first from 0 to the first loop end at or after FIRST_WINDOW s, the
    steady one from the first loop end in the second half to the last loop end. Without two loop ends in the second
    half (a short --duration) the windows are plain time spans and whole is False"""
    ends = [0.0] + [done[k - 1] for k in range(n, len(done) + 1, n)]
    first = next((t for t in ends if t >= FIRST_WINDOW), None)
    tail = [t for t in ends if t >= wall / 2]
    if first is not None and len(tail) >= 2:
        return (
            ends.index(first) * n / first,
            (ends.index(tail[-1]) - ends.index(tail[0])) * n / (tail[-1] - tail[0]),
            True,
        )
    half = wall / 2
    return sum(t <= FIRST_WINDOW for t in done) / min(FIRST_WINDOW, wall), sum(t > half for t in done) / half, False


def steady_rate(done, n, wall):
    """Measure's frames/s of one candidate: done holds the completion times (s from the start) of a sample of n frames
    run over and over in the same order. The first loop is the warm-up (left out); the rate spans whole loops after
    it, so every candidate is measured on the same frames. Without two loop ends after the warm-up: the frames after
    the first loop over the time after it (None when there are none)"""
    ends = [done[k - 1] for k in range(n, len(done) + 1, n)]
    if len(ends) >= 2:
        return (len(ends) - 1) * n / (ends[-1] - ends[0])
    if ends and wall > ends[0] and len(done) > n:
        return (len(done) - n) / (wall - ends[0])
    return None


def pick(fps, tol=TOL):
    """-> (pick, best count): the smallest count whose frames/s is within tol of the best"""
    ok = {j: v for j, v in fps.items() if v}
    if not ok:
        return None, None
    best = max(ok, key=ok.get)
    return min(j for j, v in ok.items() if v >= (1 - tol) * ok[best]), best


class ElasticPool:
    """a process pool whose size can change while the viewer runs (see the module docstring). It holds one or more
    ProcessPoolExecutors (shards) whose workers share one tracker; the callers see submit, map, shutdown and the
    private fields the viewer reads (_broken, _processes, magpie_tracker) as on one executor.

    make(n, tracker) -> a new executor of n workers; end(executor) ends a dropped one; track() -> a new tracker with a
    slot for every worker the pool can have (or None). resize(n): a larger size adds a shard of the missing workers at
    once, so a running pass gets them within a second or two (the cap of frames in flight decides how many work); a
    smaller one waits for settle() at an idle point (no task queued or running), which drops the shards so that the
    next submit makes one executor of the new size. retire() drops them at an idle point whatever the size (Measure
    frees the memory). A submit goes to the shard with the most idle workers: no shard runs more tasks than it has
    workers while another has idle ones, so `slots` frames in flight keep every worker busy and no more. Works with
    every start method (fork too): a shard is an ordinary fixed-size executor"""

    def __init__(self, make, n, end, track=None):
        self._make, self._end, self._track, self.size = make, end, track, max(1, int(n))
        self._lock = threading.RLock()
        self._shards = []  # [executor, workers, tasks in flight]
        self._tracker = None
        self.closed = False  # after shutdown no executor is made (an exit during the warm-up must not leave workers)

    @property
    def live(self):
        """the workers of the shards there now (0: none)"""
        return sum(s[1] for s in self._shards)

    @property
    def slots(self):
        """the workers a pass can keep busy now: the live workers, else the size the next submit makes"""
        return self.live or self.size

    def _add(self, n):
        if self.closed:
            raise RuntimeError('cannot schedule new futures after shutdown')
        if not self._shards:
            self._tracker = self._track() if self._track is not None else None
        self._shards.append([self._make(n, self._tracker), n, 0])

    def _pick(self):
        with self._lock:
            if not self._shards:
                self._add(self.size)
            sh = max(self._shards, key=lambda s: s[1] - s[2])
            sh[2] += 1
            return sh

    def _done(self, sh):
        def cb(_f):
            with self._lock:
                sh[2] -= 1

        return cb

    def submit(self, *a, **k):
        sh = self._pick()
        try:
            f = sh[0].submit(*a, **k)
        except BaseException:
            with self._lock:
                sh[2] -= 1
            raise
        f.add_done_callback(self._done(sh))
        return f

    def map(self, *a, **k):
        with self._lock:
            if not self._shards:
                self._add(self.size)
            ex = max(self._shards, key=lambda s: s[1] - s[2])[0]
        return ex.map(*a, **k)

    @property
    def magpie_tracker(self):
        return self._tracker if self._shards else None

    @property
    def _broken(self):
        return any(getattr(s[0], '_broken', False) for s in list(self._shards))

    @property
    def _processes(self):
        out = {}
        for s in list(self._shards):
            out.update(getattr(s[0], '_processes', None) or {})
        return out

    def busy(self):
        """tasks queued or running in any shard (0 when there is none)"""
        return sum(len(getattr(s[0], '_pending_work_items', None) or {}) for s in list(self._shards))

    def processes(self):
        return len(self._processes)

    def resize(self, n):
        """-> True when the shards changed now (grown, or rebuilt at an idle point)"""
        with self._lock:
            self.size = max(1, int(n))
            if self._shards and self.live < self.size and not self.closed:
                self._add(self.size - self.live)  # grow now, also mid-pass
                return True
        return self.settle()

    def settle(self):
        """drop the shards when they hold more workers than wanted and they are idle -> True when it did (the next
        submit makes one executor of the size; the memory of the extra workers is freed)"""
        with self._lock:
            if not self._shards or self.busy() or self.live <= self.size:
                return False
            return self._drop()

    def retire(self):
        with self._lock:
            if not self._shards or self.busy():
                return not self._shards
            return self._drop()

    def _drop(self):
        old, self._shards = self._shards, []
        for s in old:
            threading.Thread(target=self._end, args=(s[0],), daemon=True).start()
        return True

    def shutdown(self, wait=True, cancel_futures=False):
        self.close(wait, cancel_futures)

    def close(self, wait=False, cancel_futures=True):
        """shut the pool down for good -> the worker processes of its shards, to end. Waits for a shard being made
        (the lock), so an exit during the warm-up sees its workers"""
        with self._lock:
            exs, self.closed = [s[0] for s in self._shards], True
            procs = list(self._processes.values())
        for ex in exs:
            ex.shutdown(wait=wait, cancel_futures=cancel_futures)
        return procs


def log(msg):
    print(f'workers: {msg}', file=sys.stderr, flush=True)


class AutoCap:
    """the experimental Auto mode: the cap of frames in flight during a pass, between 1 and hi (the pool size).
    feed(cpu_s) takes the worker CPU seconds of each frame as it finishes. A window closes after max(8, 2 x cap)
    frames; the first window of a pass (at start(), a moderate cap: half the pool) is the cool start. Each later
    window's mean CPU s per frame goes into the last three; their median over the cool start's is the inflation.
    Inflation above 15 % with frames/s not up on the previous window shrinks the cap by about 25 %; below 5 % grows it
    by about 25 %, up to hi. A change clears the window history, so the next decision needs fresh windows at the new
    cap. Each decision prints one line"""

    UP, DOWN = 0.05, 0.15

    def __init__(self, hi):
        self.hi = max(1, int(hi))
        self.lock = threading.Lock()
        self.start(False)

    def start(self, announce=True):
        with self.lock:
            self.cap = max(1, min(self.hi, (self.hi + 1) // 2))
            self.base = None
            self.means = deque(maxlen=3)
            self.win, self.t0, self.prev_fps, self.inflation = [], time.monotonic(), None, None
            self.decisions = deque(maxlen=20)
        if announce:
            log(f'auto: pass starts at {self.cap} of {self.hi} (cool start)')

    def feed(self, cpu_s):
        with self.lock:
            self.win.append(float(cpu_s))
            if len(self.win) < max(8, 2 * self.cap):
                return
            now = time.monotonic()
            mean = sum(self.win) / len(self.win)
            fps = len(self.win) / max(1e-6, now - self.t0)
            self.win, self.t0 = [], now
            if self.base is None:
                self.base = mean
                self._say(f'cool start {self.cap} workers: {mean:.3f} CPU s/frame, {fps:.1f} f/s')
                self.prev_fps = fps
                return
            self.means.append(mean)
            self.inflation = statistics.median(self.means) / self.base - 1
            old = self.cap
            if self.inflation > self.DOWN and (self.prev_fps is None or fps <= self.prev_fps) and self.cap > 1:
                self.cap = max(1, min(self.cap - 1, round(self.cap * 0.75)))
            elif self.inflation < self.UP and self.cap < self.hi:
                self.cap = min(self.hi, max(self.cap + 1, round(self.cap * 1.25)))
            what = 'keep' if self.cap == old else ('grow' if self.cap > old else 'shrink')
            self._say(
                f'{what} {old} -> {self.cap}: {mean:.3f} CPU s/frame, median {100 * self.inflation:+.0f} % over the '
                f'cool start, {fps:.1f} f/s (before {self.prev_fps:.1f})'
            )
            self.prev_fps = fps
            if self.cap != old:
                self.means.clear()

    def _say(self, msg):
        self.decisions.append((time.time(), msg))
        log('auto: ' + msg)

    def state(self):
        return dict(
            n=self.cap,
            hi=self.hi,
            inflation_pct=None if self.inflation is None else round(100 * self.inflation, 1),
            base_cpu_s=None if self.base is None else round(self.base, 4),
            signal='worker CPU s per frame over the cool start',
            log=[m for _, m in list(self.decisions)[-5:]],
        )


def candidates(usable, default, current, k=5):
    """Measure's worker counts: 2, the default, the current count and usable, filled with even steps to k values"""
    must = {min(2, usable), default, current, usable}
    out = {max(1, min(usable, j)) for j in must}
    steps = [round(2 + i * (usable - 2) / (k - 1)) for i in range(k)] if usable > 2 else []
    for j in steps:
        if len(out) >= k:
            break
        out.add(max(1, min(usable, j)))
    return sorted(out)


def sample(paths, k=24):
    """up to k paths spread evenly over the folder's name order (bursts are runs of names, so the sample spans them)"""
    if len(paths) <= k:
        return list(paths)
    return [paths[round(i * (len(paths) - 1) / (k - 1))] for i in range(k)]


class MeasureRun(threading.Thread):
    """Measure: for each count j of cands (in that order), make(j) -> a fresh warmed pool; run(pool, todo, j,
    cancelled) -> iterator over finished frames (the real first pass; its rows are dropped here: nothing is stored);
    end(pool) when done. The sample is repeated in the same order for every count. Each count gets an equal share of
    budget seconds. The live state (trying, elapsed, clock, temperature) and the result are in self.state(); done(rec)
    is called with the result (or None when stopped / failed)"""

    def __init__(self, paths, cands, make, run, end, budget=60.0, done=None, current=None):
        super().__init__(daemon=True)
        self.paths, self.cands, self.make, self.run_, self.end = list(paths), list(cands), make, run, end
        self.budget, self.on_done, self.current = budget, done, current
        self.stop_ev = threading.Event()
        self.st = 'running'
        self.err = ''
        self.trying = None
        self.t0 = time.monotonic()
        self.cpus = cpu_ids()
        self.clock = self.temp = None
        self.clock0 = None  # the busy CPUs' clock in the first seconds of the first count
        self.rows = []
        self.result = None
        self.pool = None

    def stop(self):
        self.stop_ev.set()

    def _sense(self):
        while not self.stop_ev.is_set() and self.st == 'running':
            self.clock, self.temp = clock_mhz(self.cpus, self.trying), temp_c()
            self.stop_ev.wait(1.0)

    def run(self):
        threading.Thread(target=self._sense, daemon=True).start()
        rec = None
        try:
            slot = self.budget / max(1, len(self.cands))
            n = len(self.paths)
            for j in self.cands:
                if self.stop_ev.is_set():
                    break
                self.trying = j
                t_slot = time.monotonic()
                pool = self.pool = self.make(j)
                clocks, temps, rss = [], [], 0
                try:
                    t_run = time.monotonic()
                    todo = self.paths * max(4, int(slot * 400 / max(1, n)))  # far more than fits: cut by time
                    over = lambda: self.stop_ev.is_set() or time.monotonic() - t_slot >= slot
                    done, t_s = [], 0.0
                    for _ in self.run_(pool, todo, j, over):
                        done.append(time.monotonic() - t_run)
                        if time.monotonic() - t_s >= 1:
                            t_s = time.monotonic()
                            rss = max(rss, sum(proc_kb(p) for p in list(getattr(pool, '_processes', {}) or {})))
                            if self.clock is not None:
                                clocks.append(self.clock)
                            if self.temp is not None:
                                temps.append(self.temp)
                    wall = time.monotonic() - t_run
                finally:
                    self.pool = None
                    self.end(pool)
                if self.stop_ev.is_set():
                    break
                fps = steady_rate(done, n, wall)
                if self.clock0 is None and clocks:
                    self.clock0 = sum(clocks[:3]) / len(clocks[:3])
                # throttled: the busy CPUs' clock more than 10 % under the first seconds of Measure, or falling more
                # than 10 % within this count's run
                c = sum(clocks) / len(clocks) if clocks else None
                drop = (c is not None and c < 0.9 * self.clock0) or (
                    len(clocks) >= 6 and sum(clocks[-3:]) < 0.9 * sum(clocks[:3])
                )
                self.rows.append(
                    dict(
                        j=j,
                        fps=None if fps is None else round(fps, 2),
                        frames=len(done),
                        clock=None if c is None else round(c),
                        temp=round(max(temps), 1) if temps else None,
                        rss_mb=round(rss / 1024) if rss else None,
                        throttled=bool(drop),
                    )
                )
                log(f'measure: {j} workers {self.rows[-1]}')
            if not self.stop_ev.is_set():
                p, best = pick({r['j']: r['fps'] for r in self.rows})
                if p is None:
                    raise RuntimeError('no frames finished: the sample is too slow for the time budget')
                throttled = any(r['throttled'] for r in self.rows)
                rec = dict(
                    clock0=None if self.clock0 is None else round(self.clock0),
                    pick=p,
                    best=best,
                    rows=self.rows,
                    throttled=throttled,
                    frames=n,
                    at=time.time(),
                )
                self.result = rec
                self.st = 'done'
                log(f'measure: pick {p} (best {best}), throttled {throttled}')
            else:
                self.st = 'idle'
                log('measure: stopped')
        except Exception as e:
            self.st, self.err = 'error', f'{type(e).__name__}: {e}'
            log('measure: ' + self.err)
        finally:
            self.trying = None
            if self.on_done:
                self.on_done(rec)

    def state(self):
        return dict(
            state=self.st,
            error=self.err or None,
            trying=self.trying,
            elapsed=round(time.monotonic() - self.t0, 1),
            budget=self.budget,
            clock_mhz=None if self.clock is None else round(self.clock),
            temp_c=None if self.temp is None else round(self.temp, 1),
            result=self.result,
            cands=self.cands,
        )
