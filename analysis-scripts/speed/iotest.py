import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import os, time, struct

D = f'{PATHS.DATA}/batch13/'
fs = [D + 'R52_%d.CR3' % i for i in range(5100, 5140)]


def rd():
    return [int(l.split()[5]) * 512 for l in open('/proc/diskstats') if l.split()[2] == 'sde'][0]


def evict():
    for p in fs:
        fd = os.open(p, os.O_RDONLY)
        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
        os.close(fd)


for mode in ('normal', 'random'):
    evict()
    a = rd()
    t = time.time()
    for p in fs:
        fd = os.open(p, os.O_RDONLY)
        if mode == 'random':
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_RANDOM)
        h = os.pread(fd, 320 * 1024, 0)
        j = os.pread(fd, 3900000, 311808)
        os.close(fd)
    print(mode, '%.2fs' % (time.time() - t), 'read %d MB' % ((rd() - a) / 1e6))
