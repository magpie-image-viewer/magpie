"""Read speed of the drive that holds the analysed folder, and the slow-drive verdict (Linux only).

Two rates come from /proc/diskstats for the folder's block device:
- read_mb_s: demand, bytes read per wall second over the last ~3 s. Near 0 while the analysis is CPU-bound or the
  files are in the page cache, so it says nothing about what the drive can do.
- busy_mb_s: capability, bytes read per second the device was busy reading, over the last WINDOW_S. The busy time
  is io_ticks (field 13, ms with I/O in flight) times the reads' share of the request time (field 7 against fields
  11, 18, 20: writes, discards, flushes), so another program's small writes do not make the reads look slow.
  util is that read busy time / wall time. Reported only when at least MIN_READ_MB was read in the window.

The drive is 'slow' when, over the window, at least MIN_READ_MB was read, util >= MIN_UTIL (the drive was what the
work waited on) and busy_mb_s < USB2_MB_S; it stays slow until busy_mb_s > USB2_MB_S + HYST_MB_S or the window has
no qualifying reads. MB is 10^6 bytes everywhere here (and in the page). Each device keeps one ring of samples taken
at most every SAMPLE_S, whoever asks, so two pages polling at once do not shorten each other's window.

Elsewhere (no /proc/diskstats) or for a folder without a block device (network, FUSE, tmpfs): no rates, no verdict.
Test hook: MAGPIE_DRIVE_FAKE=slow forces a slow verdict (busy 22 MB/s, util 95 %) for UI screenshots only."""

import os
import re
import threading
import time
from collections import deque

USB2_MB_S = 35.0  # the typical real USB 2 read ceiling, MB/s (10^6 bytes)
HYST_MB_S = 5.0  # a slow drive clears above USB2_MB_S + HYST_MB_S
MIN_READ_MB = 32.0  # MB read over the window before any verdict (a few RAW headers are not a measurement)
MIN_UTIL = 0.5  # share of the window the device had I/O in flight
WINDOW_S = 10.0  # the verdict's window
MIN_SPAN_S = 2.0  # the shortest window that gives a verdict
SAMPLE_S = 1.0  # ring spacing
WALL_S = 3.0  # the demand rate's window
MB = 1e6
SECTOR = 512  # /proc/diskstats counts 512-byte sectors whatever the device's sector size


def _read_file(path):
    with open(path) as f:
        return f.read()


def _unescape(s):
    # /proc/mounts writes space, tab, newline and backslash as \ooo
    return re.sub(r'\\([0-7]{3})', lambda m: chr(int(m.group(1), 8)), s)


def _parent_of(dev):
    """The whole disk of a partition (nvme0n1p2 -> nvme0n1, sdb1 -> sdb, mmcblk0p1 -> mmcblk0), else None."""
    try:
        if os.path.exists(f'/sys/class/block/{dev}/partition'):
            return os.path.basename(os.path.dirname(os.path.realpath(f'/sys/class/block/{dev}')))
    except OSError:
        pass
    m = re.match(r'^((?:nvme\d+n\d+)|(?:mmcblk\d+))p\d+$', dev) or re.match(r'^((?:[shv]d|xvd)[a-z]+)\d+$', dev)
    return m.group(1) if m else None


class DiskMonitor:
    """Samples the read rates and the slow verdict of the block device that holds a path.

    read_stats() returns /proc/diskstats' text, read_mounts() /proc/mounts' text, resolve(src) the kernel name of a
    mount source (/dev/mapper/x -> dm-0), parent_of(dev) a partition's disk, clock() monotonic seconds: all injectable
    for tools/check_drive.py."""

    def __init__(self, read_stats=None, read_mounts=None, resolve=None, parent_of=None, clock=None):
        self._read_stats = read_stats or (lambda: _read_file('/proc/diskstats'))
        self._read_mounts = read_mounts or (lambda: _read_file('/proc/mounts'))
        self._resolve = resolve or (lambda src: os.path.basename(os.path.realpath(src)))
        self._parent_of = parent_of or _parent_of
        self._clock = clock or time.monotonic
        self._lock = threading.Lock()
        self._dev_cache = {}
        self._ring = {}  # dev -> deque of (t, sectors_read, sectors_written, io_ticks_ms)
        self._slow = {}  # dev -> bool (the hysteresis state)
        self._warned = set()  # folders whose slow drive was logged

    def get_dev(self, path):
        """The kernel block device name (as in /proc/diskstats) of the mount that holds path, or None."""
        if not path:
            return None
        path = os.path.abspath(path)
        if path in self._dev_cache:
            return self._dev_cache[path]
        best_mnt, best_src = '', None
        try:
            for line in self._read_mounts().splitlines():
                parts = line.split()
                if len(parts) >= 2:
                    src, mnt = _unescape(parts[0]), _unescape(parts[1])
                    if path == mnt or path.startswith(mnt.rstrip('/') + '/'):
                        if len(mnt) >= len(best_mnt):
                            best_mnt, best_src = mnt, src
        except Exception:
            pass
        dev = None
        if best_src and best_src.startswith('/dev/'):
            try:
                dev = self._resolve(best_src) or None
            except Exception:
                dev = os.path.basename(best_src)
        self._dev_cache[path] = dev
        return dev

    def _counters(self, dev):
        """(sectors_read, read_ms, other_ms, io_ticks) of dev, from its parent disk when its own line has no io_ticks;
        the times are None on a line without them. other_ms: writing, discarding and flushing (fields 11, 18, 20)."""
        lines = {}
        for line in self._read_stats().splitlines():
            p = line.split()
            if len(p) >= 7:
                lines[p[2]] = p
        p = lines.get(dev)
        if p is None:
            return None
        if len(p) < 13:
            par = self._parent_of(dev)
            q = lines.get(par) if par else None
            if q is not None and len(q) >= 13:
                p = q
        if len(p) < 13:  # a partition line of 4 fields: reads, sectors read, writes, sectors written
            return int(p[4]), None, None, None
        other = int(p[10]) + (int(p[17]) if len(p) > 17 else 0) + (int(p[19]) if len(p) > 19 else 0)
        return int(p[5]), int(p[6]), other, int(p[12])

    def sample(self, path, active=True):
        """The status fields: read_mb_s, busy_mb_s, util, drive, drive_slow, drive_min.
        An idle folder gets no rates or verdict, even if another folder on its drive was slow recently."""
        out = dict(read_mb_s=0.0, busy_mb_s=None, util=None, drive='', drive_slow=False, drive_min=USB2_MB_S)
        dev = self.get_dev(path)
        if not dev:
            return out
        out['drive'] = dev
        if not active:
            return out
        try:
            c = self._counters(dev)
        except Exception:
            c = None
        if c is None:
            return out
        now = self._clock()
        cur = (now, *c)
        with self._lock:
            ring = self._ring.setdefault(dev, deque())
            if ring and any(x is not None and y is not None and x < y for x, y in zip(cur[1:], ring[-1][1:])):
                ring.clear()  # counters went back (device re-attached)
            while ring and now - ring[0][0] > WINDOW_S:
                ring.popleft()
            slow = False
            if ring:
                ref = next((e for e in reversed(ring) if now - e[0] >= min(WALL_S, now - ring[0][0])), ring[0])
                dt = now - ref[0]
                if dt > 0.05:
                    out['read_mb_s'] = round((cur[1] - ref[1]) * SECTOR / MB / dt, 1)
                t0, r0, rms0, oms0, k0 = ring[0]
                span = now - t0
                if span >= MIN_SPAN_S and cur[4] is not None and k0 is not None:
                    # the busy time spent on reads: io_ticks shared by the reads' part of the request time, so a
                    # stream of small writes or flushes from other programs does not count as slow reading
                    rms, oms = cur[2] - rms0, cur[3] - oms0
                    busy_s = (cur[4] - k0) / 1000.0 * (rms / (rms + oms) if rms + oms > 0 else 1.0)
                    util = min(1.0, busy_s / span)
                    out['util'] = round(util, 2)
                    rd = (cur[1] - r0) * SECTOR / MB
                    if busy_s > 0 and rd >= MIN_READ_MB:
                        busy = rd / busy_s
                        out['busy_mb_s'] = round(busy, 1)
                        if util >= MIN_UTIL:
                            slow = busy <= USB2_MB_S + HYST_MB_S if self._slow.get(dev) else busy < USB2_MB_S
            self._slow[dev] = slow
            if not ring or now - ring[-1][0] >= SAMPLE_S:
                ring.append(cur)
        out['drive_slow'] = slow
        if os.environ.get('MAGPIE_DRIVE_FAKE') == 'slow':
            out.update(busy_mb_s=22.0, util=0.95, drive_slow=True)
        return out

    def first_slow(self, folder):
        """True the first time folder is reported slow (one server log line per folder)."""
        with self._lock:
            if folder in self._warned:
                return False
            self._warned.add(folder)
            return True
