import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, time, subprocess, os

sys.path.insert(0, PATHS.REPO)
from core import af_bird as A

D = f'{PATHS.DATA}/batch13/'
fs = [D + 'R52_%d.CR3' % i for i in range(5100, 5140)]
T = ['-' + t + '#' for t in A.NUM_TAGS] + ['-' + t for t in A.TEXT_TAGS]


def rd():
    return [int(l.split()[5]) * 512 for l in open('/proc/diskstats') if l.split()[2] == 'sde'][0]


def evict():
    for p in fs:
        fd = os.open(p, os.O_RDONLY)
        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
        os.close(fd)


outs = {}
for opt in [[], ['-fast'], ['-fast2']]:
    for cold in (1, 0):
        if cold:
            evict()
        a = rd()
        t = time.time()
        o = subprocess.run(['exiftool', '-j', '-q'] + opt + T + fs, capture_output=True, text=True).stdout
        print(opt, 'cold' if cold else 'warm', '%.2fs' % (time.time() - t), 'read %d MB' % ((rd() - a) / 1e6))
        outs[str(opt)] = o
print('fast same:', outs['[]'] == outs["['-fast']"], 'fast2 same:', outs['[]'] == outs["['-fast2']"])
