# SPDX-License-Identifier: GPL-3.0-or-later
"""Slow-drive verdict checks (field/drivespeed.py): python tools/check_drive.py [--real FOLDER].

The unit tests feed synthetic /proc/diskstats sequences. --real FOLDER reads the folder's files with O_DIRECT (past the
page cache, read only) for a few seconds and prints the real busy rate, utilisation and verdict of its drive."""

import mmap
import os
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from field import drivespeed

MOUNTS = """/dev/nvme0n1p2 / ext4 rw 0 0
/dev/sdb1 /media/card exfat rw 0 0
/dev/mapper/luks-abc /media/vault btrfs rw 0 0
/dev/mmcblk0p1 /media/old\\040card vfat rw 0 0
server:/share /mnt/nas nfs rw 0 0
sshfs#me@host: /mnt/ssh fuse.sshfs rw 0 0
"""


class Disk:
    """A device's counters, advanced by rates: MB/s read and written, util 0..1 (io_ticks), and the writes' share of the
    request time (wshare; by default their share of the bytes)."""

    def __init__(self, name, short=False):
        self.name, self.short = name, short
        self.rd = self.wr = 0
        self.ticks = self.rms = self.wms = 0.0

    def run(self, secs, rd=0.0, wr=0.0, util=0.0, wshare=None):
        self.rd += int(rd * secs * 1e6 / 512)
        self.wr += int(wr * secs * 1e6 / 512)
        busy = util * secs * 1000
        ws = wshare if wshare is not None else wr / (rd + wr) if rd + wr else 0.0
        self.ticks += busy
        self.rms += busy * (1 - ws)
        self.wms += busy * ws

    def line(self):
        if self.short:  # a partition line without io_ticks: reads, sectors read, writes, sectors written
            return f'8 17 {self.name} 10 {self.rd} 10 {self.wr}'
        f = [10, 0, self.rd, int(self.rms), 10, 0, self.wr, int(self.wms), 0, int(self.ticks), 0, 0, 0, 0, 0, 0, 0]
        return f'259 2 {self.name} ' + ' '.join(map(str, f))


class Rig:
    def __init__(self, *disks):
        self.disks = {d.name: d for d in disks}
        self.t = 100.0
        res = {'/dev/mapper/luks-abc': 'dm-0'}
        par = {'sdb1': 'sdb', 'nvme0n1p2': 'nvme0n1'}
        self.mon = drivespeed.DiskMonitor(
            read_stats=lambda: '\n'.join(d.line() for d in self.disks.values()),
            read_mounts=lambda: MOUNTS,
            resolve=lambda s: res.get(s, os.path.basename(s)),
            parent_of=par.get,
            clock=lambda: self.t,
        )

    def go(self, path, secs, every=1.0, **rates):
        """Run the rates for secs, polling every `every` s; the last sample."""
        out, n = None, max(1, round(secs / every))
        for _ in range(n):
            for d in self.disks.values():
                if d.name in rates.get('on', (d.name,)):
                    d.run(every, **{k: v for k, v in rates.items() if k != 'on'})
            self.t += every
            out = self.mon.sample(path)
        return out


class DriveSpeed(unittest.TestCase):
    def setUp(self):
        os.environ.pop('MAGPIE_DRIVE_FAKE', None)

    def test_fast_nvme_busy(self):
        r = Rig(Disk('nvme0n1p2'))
        r.mon.sample('/home/x')
        s = r.go('/home/x', 10, rd=1500, util=0.9)
        self.assertEqual(s['drive'], 'nvme0n1p2')
        self.assertAlmostEqual(s['busy_mb_s'], 1666.7, delta=5)
        self.assertAlmostEqual(s['read_mb_s'], 1500, delta=5)
        self.assertFalse(s['drive_slow'])
        self.assertEqual(s['drive_min'], drivespeed.USB2_MB_S)

    def test_cpu_bound_low_demand(self):
        r = Rig(Disk('nvme0n1p2'))
        r.mon.sample('/home/x')
        s = r.go('/home/x', 10, rd=5, util=0.01)  # a CPU-bound analysis: 5 MB/s demand, the drive almost idle
        self.assertLess(s['read_mb_s'], 35)
        self.assertLess(s['util'], 0.05)
        self.assertFalse(s['drive_slow'])

    def test_slow_usb2_card(self):
        r = Rig(Disk('sdb1'))
        r.mon.sample('/media/card/DCIM')
        s = r.go('/media/card/DCIM', 4, rd=20, util=0.95)
        self.assertEqual(s['drive'], 'sdb1')
        self.assertAlmostEqual(s['busy_mb_s'], 21.1, delta=0.3)
        self.assertGreaterEqual(s['util'], 0.94)
        self.assertTrue(s['drive_slow'])

    def test_no_verdict_before_min_span(self):
        r = Rig(Disk('sdb1'))
        r.mon.sample('/media/card')
        s = r.go('/media/card', 1, rd=60, util=1.0)  # 1 s is too short a window
        self.assertFalse(s['drive_slow'])
        self.assertIsNone(s['busy_mb_s'])

    def test_header_only_small_reads(self):
        r = Rig(Disk('sdb1'))
        r.mon.sample('/media/card')
        s = r.go('/media/card', 10, rd=2, util=0.9)  # 20 MB in the window, under MIN_READ_MB
        self.assertIsNone(s['busy_mb_s'])
        self.assertFalse(s['drive_slow'])

    def test_hysteresis(self):
        r = Rig(Disk('sdb1'))
        r.mon.sample('/media/card')
        self.assertTrue(r.go('/media/card', 10, rd=20, util=0.95)['drive_slow'])
        s = r.go('/media/card', 12, rd=36, util=0.95)  # 37.9 MB/s: between the two limits, stays slow
        self.assertAlmostEqual(s['busy_mb_s'], 37.9, delta=0.3)
        self.assertTrue(s['drive_slow'])
        self.assertFalse(r.go('/media/card', 12, rd=45, util=0.95)['drive_slow'])  # 47 MB/s clears
        self.assertFalse(r.go('/media/card', 12, rd=36, util=0.95)['drive_slow'])  # 37.9 from not-slow: not slow

    def test_clears_when_idle(self):
        r = Rig(Disk('sdb1'))
        r.mon.sample('/media/card')
        self.assertTrue(r.go('/media/card', 10, rd=20, util=0.95)['drive_slow'])
        self.assertFalse(r.go('/media/card', 11, rd=0, util=0.0)['drive_slow'])

    def test_finished_folder_hides_recent_slow_reads(self):
        r = Rig(Disk('sdb1'))
        r.mon.sample('/media/card')
        self.assertTrue(r.go('/media/card', 10, rd=20, util=0.95)['drive_slow'])
        s = r.mon.sample('/media/card', active=False)
        self.assertFalse(s['drive_slow'])
        self.assertIsNone(s['busy_mb_s'])
        self.assertIsNone(s['util'])
        self.assertEqual(s['read_mb_s'], 0)
        self.assertEqual(s['drive'], 'sdb1')
        self.assertFalse(r.mon.sample('/media/card/finished', active=False)['drive_slow'])
        self.assertTrue(r.mon.sample('/media/card')['drive_slow'])

    def test_fake_slow_only_while_active(self):
        r = Rig(Disk('sdb1'))
        with patch.dict(os.environ, MAGPIE_DRIVE_FAKE='slow'):
            self.assertTrue(r.mon.sample('/media/card')['drive_slow'])
            s = r.mon.sample('/media/card', active=False)
        self.assertFalse(s['drive_slow'])
        self.assertIsNone(s['busy_mb_s'])
        self.assertEqual(s['read_mb_s'], 0)

    def test_low_util_no_warning(self):
        r = Rig(Disk('sdb1'))
        r.mon.sample('/media/card')
        s = r.go('/media/card', 10, rd=8, util=0.3)  # the drive waited on less than half the time
        self.assertFalse(s['drive_slow'])

    def test_writes_count_as_busy_transfer(self):
        r = Rig(Disk('nvme0n1p2'))
        r.mon.sample('/home/x')
        s = r.go('/home/x', 10, rd=10, wr=1200, util=0.9)  # a big copy onto the same fast drive
        self.assertFalse(s['drive_slow'])

    def test_other_programs_small_writes(self):
        r = Rig(Disk('nvme0n1p2'))
        r.mon.sample('/home/x')
        # 4 MB/s of fast reads while fsyncs of a few KB keep the drive 60 % busy: the busy time is the writes'
        s = r.go('/home/x', 10, rd=4, wr=0.2, util=0.6, wshare=0.99)
        self.assertGreater(s['busy_mb_s'], 300)
        self.assertLess(s['util'], 0.05)
        self.assertFalse(s['drive_slow'])

    def test_slow_reads_with_writes(self):
        r = Rig(Disk('sdb1'))
        r.mon.sample('/media/card')
        s = r.go('/media/card', 10, rd=15, wr=1, util=1.0, wshare=0.2)  # a card that reads 18.75 MB/s, 80 % on reads
        self.assertAlmostEqual(s['busy_mb_s'], 18.75, delta=0.3)
        self.assertTrue(s['drive_slow'])

    def test_missing_io_ticks_uses_parent(self):
        r = Rig(Disk('sdb1', short=True), Disk('sdb'))
        r.mon.sample('/media/card')
        for _ in range(4):
            for d in r.disks.values():
                d.run(1, rd=20, util=0.95)
            r.t += 1
            s = r.mon.sample('/media/card')
        self.assertEqual(s['drive'], 'sdb1')
        self.assertTrue(s['drive_slow'])

    def test_missing_io_ticks_no_parent(self):
        r = Rig(Disk('sdb1', short=True))
        r.mon.sample('/media/card')
        s = r.go('/media/card', 4, rd=20)
        self.assertAlmostEqual(s['read_mb_s'], 20, delta=0.5)
        self.assertIsNone(s['busy_mb_s'])
        self.assertFalse(s['drive_slow'])

    def test_device_mapper(self):
        r = Rig(Disk('dm-0'))
        self.assertEqual(r.mon.get_dev('/media/vault/raws'), 'dm-0')
        r.mon.sample('/media/vault/raws')
        self.assertTrue(r.go('/media/vault/raws', 4, rd=20, util=0.95)['drive_slow'])

    def test_escaped_mount_and_mmc(self):
        r = Rig(Disk('mmcblk0p1'))
        self.assertEqual(r.mon.get_dev('/media/old card/DCIM'), 'mmcblk0p1')

    def test_network_and_fuse_no_verdict(self):
        r = Rig(Disk('nvme0n1p2'))
        for p in ('/mnt/nas/raws', '/mnt/ssh/raws'):
            r.mon.sample(p)
            s = r.go(p, 4, rd=20, util=0.95)
            self.assertEqual(s['drive'], '')
            self.assertIsNone(s['busy_mb_s'])
            self.assertFalse(s['drive_slow'])

    def test_unknown_device_and_no_proc(self):
        r = Rig(Disk('nvme0n1p2'))
        s = r.go('/media/card', 4, rd=20, util=0.95)  # sdb1 has no diskstats line
        self.assertEqual((s['drive'], s['busy_mb_s'], s['drive_slow']), ('sdb1', None, False))

        def gone():
            raise FileNotFoundError('/proc/diskstats')

        m = drivespeed.DiskMonitor(read_stats=gone, read_mounts=gone)  # not Linux
        self.assertEqual(
            m.sample('/x'), dict(read_mb_s=0.0, busy_mb_s=None, util=None, drive='', drive_slow=False, drive_min=35.0)
        )

    def test_two_pollers_share_window(self):
        one, two = Rig(Disk('sdb1')), Rig(Disk('sdb1'))
        one.mon.sample('/media/card')
        two.mon.sample('/media/card')
        a = one.go('/media/card', 10, every=1.0, rd=20, util=0.95)
        b = two.go('/media/card', 10, every=0.25, rd=20, util=0.95)  # four polls a second (two tabs)
        self.assertAlmostEqual(a['busy_mb_s'], b['busy_mb_s'], delta=0.3)
        self.assertEqual(a['drive_slow'], b['drive_slow'])
        self.assertGreaterEqual(len(two.mon._ring['sdb1']), 8)

    def test_counter_reset(self):
        r = Rig(Disk('sdb1'))
        r.mon.sample('/media/card')
        r.go('/media/card', 5, rd=20, util=0.95)
        r.disks['sdb1'].rd = 0
        r.disks['sdb1'].ticks = 0
        r.t += 1
        s = r.mon.sample('/media/card')
        self.assertFalse(s['drive_slow'])
        self.assertIsNone(s['busy_mb_s'])

    def test_first_slow_once_per_folder(self):
        m = drivespeed.DiskMonitor()
        self.assertTrue(m.first_slow('/a'))
        self.assertFalse(m.first_slow('/a'))
        self.assertTrue(m.first_slow('/b'))

    def test_fake_hook(self):
        r = Rig(Disk('nvme0n1p2'))
        with patch.dict(os.environ, {'MAGPIE_DRIVE_FAKE': 'slow'}):
            s = r.go('/home/x', 2, rd=1000, util=0.5)
        self.assertTrue(s['drive_slow'])
        self.assertEqual(s['busy_mb_s'], 22.0)


def real(folder, secs=6.0):
    """Read folder's files with O_DIRECT (past the page cache) for secs, sampling once a second; print each sample."""
    mon = drivespeed.DiskMonitor()
    files = sorted(p for p in Path(folder).iterdir() if p.is_file())
    print(f'{folder}: {len(files)} files, device {mon.get_dev(folder)}, load {os.getloadavg()}')
    mon.sample(folder)
    buf, t0, nxt, i, s = mmap.mmap(-1, 4 << 20), time.monotonic(), time.monotonic() + 1, 0, None
    while time.monotonic() - t0 < secs and files:
        fd = os.open(files[i % len(files)], os.O_RDONLY | getattr(os, 'O_DIRECT', 0))
        try:
            while os.readv(fd, [buf]) == len(buf) and time.monotonic() < nxt:
                pass
        except OSError:
            pass
        finally:
            os.close(fd)
        i += 1
        if time.monotonic() >= nxt:
            s = mon.sample(folder)
            print(f'  t={time.monotonic() - t0:4.1f}s {s}')
            nxt += 1
    return s


if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[1] == '--real':
        last = real(sys.argv[2])
        sys.exit(1 if last and last['drive_slow'] else 0)
    unittest.main()
