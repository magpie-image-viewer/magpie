#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Find the first-pass worker count a machine sustains best, power and heat throttling included.

Each candidate worker count j runs the viewer's real first pass (af_field.first_pass with the viewer's tracked box
pool, one native thread per worker, the pool warmed first) on the frames of ROOT, repeated without a pause for at
least --duration seconds, so that the boost clocks of a laptop wear off. No analysis cache is read: every frame is
measured again on every loop. Per run it reports the frames/s of the first 15 s and of the last half (steady state),
both rounded to whole loops of the folder because frames differ in cost (see rates()), the drop between them, the mean CPU clock of the CPUs in use, the peak package temperature, the mean package power
(RAPL, when readable), AC or battery, and the peak RSS of the pool. Sensors are optional (Linux /sys): a missing one
reads n/a. Between runs it waits until the package is back within 3 C of its idle reading (at most --cooldown s);
the order of the candidates alternates between reps to cancel drift.

Recommendation: the SMALLEST j whose median steady-state frames/s is within --tol of the best one, so a laptop that
throttles under full load is not given more workers than pay. The viewer's default (usable CPUs - 2) is compared.
The stored readings of every frame must be identical across all runs (the timing fields rb_ms and raw_ms aside);
a difference prints FAIL and exits with status 1.

usage:
  python tools/bench_workers.py ROOT --scratch DIR [--jobs 1,2,4] [--duration 90] [--reps 2] [--cooldown 20]
                                [--tol 0.05] [--cpus 0-3] [--json OUT]

ROOT is a folder of CR3 files, read only. --scratch holds the report (bench_workers.json) and, when its path is
short enough for Python's process-pool socket (75 characters), the pool's temporary files. --cpus restricts the
benchmark to those CPUs (taskset syntax) to emulate a smaller machine.
"""

import os
import sys

for _v in ('OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'):  # as af_viewer.py: one BLAS / OpenMP thread per worker
    os.environ.setdefault(_v, '1')
if __name__ == '__mp_main__':
    os.environ.setdefault('OMP_NUM_THREADS', '1')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import argparse
import glob
import hashlib
import json
import math
import statistics
import threading
import time
from concurrent.futures import CancelledError, ProcessPoolExecutor

import numpy as np

TIMING = ('rb_ms', 'raw_ms')  # wall-clock fields of a row, not readings
FIRST_WINDOW = 15.0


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


class Sampler(threading.Thread):
    """every second: mean clock of cpus (MHz), package temperature, RAPL energy, pool RSS (sum over pids)"""

    def __init__(self, cpus, pids):
        super().__init__(daemon=True)
        self.cpus, self.pids, self.stop, self.s = cpus, pids, threading.Event(), []

    def run(self):
        while not self.stop.is_set():
            f = [read(f'/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq') for c in self.cpus]
            f = [x for x in f if x is not None]
            rss = sum(proc_kb(p) for p in self.pids) if sys.platform.startswith('linux') else None
            self.s.append((time.monotonic(), np.mean(f) / 1000 if f else None, temp_c(), read(RAPL), rss))
            self.stop.wait(1.0)

    def summary(self):
        col = lambda i: [x[i] for x in self.s if x[i] is not None]
        mhz, temp, e, rss = col(1), col(2), [(x[0], x[3]) for x in self.s if x[3] is not None], col(4)
        watts = None
        if len(e) >= 2 and e[-1][1] >= e[0][1]:  # a wrapped counter is skipped
            watts = (e[-1][1] - e[0][1]) / 1e6 / (e[-1][0] - e[0][0])
        return dict(
            mhz=float(np.mean(mhz)) if mhz else None,
            peak_temp=max(temp) if temp else None,
            watts=watts,
            rss_mb=max(rss) / 1024 if rss else None,
        )


def canon(v):
    """a row value in a form that compares bit for bit"""
    if isinstance(v, np.ndarray):
        return ['nd', str(v.dtype), list(v.shape), v.tobytes().hex()]
    if isinstance(v, (float, np.floating)):
        return 'nan' if math.isnan(v) else float(v).hex()
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, dict):
        return {str(k): canon(x) for k, x in sorted(v.items()) if k not in TIMING}
    if isinstance(v, (list, tuple)):
        return [canon(x) for x in v]
    return v


def run(paths, root, jobs, duration):
    """one sustained run with jobs workers -> (stats dict, {file name: row hash})"""
    import af_field
    from field import blurmeter, boxbackend, cr3compat

    box = boxbackend.require()
    tr = af_field.Tracker(jobs + 4)
    pool = ProcessPoolExecutor(
        jobs, initializer=af_field.init_tracked, initargs=(tr, af_field._init_box, None, box['name'])
    )
    pool.magpie_tracker = tr
    try:
        for f in [pool.submit(af_field.warm) for _ in range(jobs)]:
            f.result(timeout=300)
        loops = max(2, int(duration * 200 / len(paths)) + 2)  # far more than can finish: the run is cut by time
        todo = paths * loops
        sampler = Sampler(
            sorted(os.sched_getaffinity(0)) if hasattr(os, 'sched_getaffinity') else [], list(pool._processes)
        )
        sampler.start()
        t0, done, hashes, bad = time.monotonic(), [], {}, set()
        stop = lambda: time.monotonic() - t0 >= duration
        try:
            for k, r in af_field.first_pass(
                pool, cr3compat.work, todo, root, jobs, cancelled=stop, blur=blurmeter.ENABLED
            ):
                done.append(time.monotonic() - t0)
                name = os.path.basename(todo[k])
                h = hashlib.sha256(json.dumps(canon(r), sort_keys=True).encode()).hexdigest()
                if hashes.setdefault(name, h) != h:
                    bad.add(name)  # a frame read differently on a later loop of the same run
        except CancelledError:
            pass
        wall = time.monotonic() - t0
        sampler.stop.set()
        sampler.join(3)
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    first, steady, whole = rates(done, len(paths), wall)
    st = dict(
        jobs=jobs,
        frames=len(done),
        wall=wall,
        first_fps=first,
        steady_fps=steady,
        whole_loops=whole,
        unstable=sorted(bad),
        **sampler.summary(),
    )
    st['drop_pct'] = 100 * (1 - st['steady_fps'] / st['first_fps']) if st['first_fps'] else None
    return st, hashes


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


def ladder(n):
    """1, 2, 3, 4, 6, 8, 12, 16, 24, 32, ... up to n, with n and the viewer default n - 2"""
    out, k = {1, 2, 3, 4}, 4
    while k < n:
        out |= {k, k * 3 // 2}
        k *= 2
    return sorted(j for j in out | {n, max(1, n - 2)} if j <= n)


def cpu_list(s):
    out = set()
    for part in s.split(','):
        a, _, b = part.partition('-')
        out |= set(range(int(a), int(b or a) + 1))
    return out


def cool_down(idle, limit):
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit:
        t = temp_c()
        if idle is not None and t is not None and t <= idle + 3:
            return
        time.sleep(1)


def fmt(v, f='{:.1f}'):
    return 'n/a' if v is None else f.format(v)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('root')
    ap.add_argument('--scratch', required=True)
    ap.add_argument('--jobs', help='comma list of worker counts (default: a ladder up to the usable CPUs)')
    ap.add_argument('--duration', type=float, default=90.0, help='seconds of sustained load per run')
    ap.add_argument('--reps', type=int, default=2)
    ap.add_argument('--cooldown', type=float, default=20.0, help='most seconds to wait between runs')
    ap.add_argument('--tol', type=float, default=0.05, help='steady-state share of the best a pick may lose')
    ap.add_argument('--cpus', help='CPUs to run on, taskset syntax (0-3, 0,2,4)')
    ap.add_argument('--json', help='report path (default <scratch>/bench_workers.json)')
    a = ap.parse_args()
    if a.cpus:
        if not hasattr(os, 'sched_setaffinity'):
            sys.exit('--cpus needs os.sched_setaffinity (Linux)')
        os.sched_setaffinity(0, cpu_list(a.cpus))  # before the pool's forkserver starts: the workers inherit it
    os.makedirs(a.scratch, exist_ok=True)
    scratch = os.path.abspath(a.scratch)
    if len(scratch) <= 75:  # the pool socket path must fit in 107 bytes
        os.environ['TMPDIR'] = scratch
    from field import cpus

    n = cpus.usable()
    js = sorted({int(x) for x in a.jobs.split(',')}) if a.jobs else ladder(n)
    import af_field

    paths = [p for p in af_field.find([a.root]) if p.upper().endswith('.CR3')]
    if not paths:
        sys.exit(f'no CR3 files in {a.root}')
    idle = temp_c()
    print(
        f'{len(paths)} frames, {n} usable CPUs, jobs {js}, {a.duration:.0f} s x {a.reps} reps; idle '
        f'{fmt(idle)} C, {on_ac() or "power n/a"}, load {fmt(os.getloadavg()[0] if hasattr(os, "getloadavg") else None, "{:.2f}")}'
    )
    runs, ref, fails = [], None, []
    for rep in range(a.reps):
        for j in js if rep % 2 == 0 else js[::-1]:
            cool_down(idle, a.cooldown)
            load = os.getloadavg()[0] if hasattr(os, 'getloadavg') else None
            st, hashes = run(paths, a.root, j, a.duration)
            st.update(rep=rep, load1=load, power=on_ac())
            runs.append(st)
            ref = ref or hashes
            diff = sorted(k for k in set(ref) | set(hashes) if k in ref and k in hashes and ref[k] != hashes[k])
            fails += [f'j{j} rep{rep}: {k}' for k in diff + st['unstable']]
            print(
                f'  rep {rep} j {j}: {st["frames"]} frames, steady {st["steady_fps"]:.2f} f/s, first '
                f'{st["first_fps"]:.2f} f/s{"" if st["whole_loops"] else " (time windows: too short for whole loops)"}, {fmt(st["mhz"], "{:.0f}")} MHz, {fmt(st["peak_temp"])} C, load {fmt(load, "{:.2f}")}',
                flush=True,
            )

    def med(j, k):
        v = [r[k] for r in runs if r['jobs'] == j and r[k] is not None]
        return statistics.median(v) if v else None

    steady = {j: med(j, 'steady_fps') for j in js}
    best = max(steady.values())
    pick = min(j for j in js if steady[j] >= (1 - a.tol) * best)
    print('\n| j | steady f/s | first 15 s f/s | drop % | clock MHz | peak temp C | power W | pool RSS MB |')
    print('|---|---|---|---|---|---|---|---|')
    for j in js:
        mark = ' (pick)' if j == pick else ''
        print(
            f'| {j}{mark} | {steady[j]:.2f} | {med(j, "first_fps"):.2f} | {fmt(med(j, "drop_pct"))} | '
            f'{fmt(med(j, "mhz"), "{:.0f}")} | {fmt(med(j, "peak_temp"))} | {fmt(med(j, "watts"))} | {fmt(med(j, "rss_mb"), "{:.0f}")} |'
        )
    default = max(1, n - 2)
    print(f'\nrecommendation: -j {pick} (smallest within {a.tol:.0%} of the best steady {best:.2f} f/s)')
    if default in steady:
        print(
            f'viewer default -j {default}: steady {steady[default]:.2f} f/s, {100 * (steady[default] / steady[pick] - 1):+.1f} % against -j {pick}'
        )
    else:
        print(f'viewer default -j {default}: not measured (add it to --jobs)')
    out = a.json or os.path.join(scratch, 'bench_workers.json')
    with open(out, 'w') as f:
        json.dump(
            dict(root=a.root, usable=n, cpus=a.cpus, tol=a.tol, pick=pick, default=default, runs=runs, row_diffs=fails),
            f,
            indent=1,
        )
    print(f'report: {out}')
    if fails:
        print(f'FAIL: stored readings differ between runs on {len(fails)} frames, e.g. {fails[:5]}')
        sys.exit(1)
    print(f'rows: identical across all {len(runs)} runs ({len(ref)} frames; {", ".join(TIMING)} ignored)')


if __name__ == '__main__':
    main()
