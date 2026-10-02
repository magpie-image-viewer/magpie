"""Run MODULE.main() with phase timing: exif (serial), pool, post; system CPU busy and sde read MB."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, time, importlib, runpy

mod = sys.argv[1]
sys.argv = [mod] + sys.argv[2:]
sys.path.insert(0, PATHS.REPO)
sys.path.insert(0, f'{PATHS.SCRATCH}/speed')


def stat():
    c = list(map(int, open('/proc/stat').readline().split()[1:]))
    idle = c[3] + c[4]
    rd = [l.split() for l in open('/proc/diskstats') if l.split()[2] == 'sde'][0]
    return sum(c), idle, int(rd[5]) * 512


if __name__ == '__main__':
    M = importlib.import_module(mod)
    marks = []

    def mark(name):
        marks.append((name, time.perf_counter(), stat()))

    import concurrent.futures as cf

    if hasattr(M, 'exif'):
        oe = M.exif

        def exif(p):
            mark('exif')
            r = oe(p)
            mark('pool')
            return r

        M.exif = exif
    oj = M.json.dump

    def dump(*a, **k):
        mark('post')
        return oj(*a, **k)

    M.json.dump = dump
    mark('start')
    M.main()
    mark('end')
    for (n, t, s), (n2, t2, s2) in zip(marks, marks[1:]):
        tot = s2[0] - s[0]
        busy = 1 - (s2[1] - s[1]) / max(tot, 1)
        print(
            f'PHASE {n:6s} {t2 - t:7.2f}s  cpu busy {busy:5.0%}  sde read {(s2[2] - s[2]) / 1e6:8.0f} MB',
            file=sys.stderr,
        )
