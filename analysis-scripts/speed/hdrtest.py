import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, os, struct, json, subprocess, time

sys.path.insert(0, PATHS.REPO)
from core import af_bird as A

D = f'{PATHS.DATA}/batch13/'
fs = [D + 'R52_%d.CR3' % i for i in range(5100, 5140)]
T = ['-' + t + '#' for t in A.NUM_TAGS] + ['-' + t for t in A.TEXT_TAGS]


def mdat_off(fd):
    pos = 0
    while True:
        h = os.pread(fd, 16, pos)
        size, typ = struct.unpack('>I4s', h[:8])
        if size == 1:
            size = struct.unpack('>Q', h[8:])[0]
        if typ == b'mdat':
            return pos
        pos += size


hp = []
for p in fs:
    fd = os.open(p, os.O_RDONLY)
    m = mdat_off(fd)
    for extra in (0,):
        data = os.pread(fd, m + 16, 0)
    os.close(fd)
    q = 'hdr/' + os.path.basename(p)
    open(q, 'wb').write(data)
    hp.append(q)
full = json.loads(subprocess.run(['exiftool', '-j', '-q'] + T + fs, capture_output=True, text=True).stdout)
for opt in ([], ['-fast']):
    t = time.time()
    hd = json.loads(subprocess.run(['exiftool', '-j', '-q'] + opt + T + hp, capture_output=True, text=True).stdout)
    dt = time.time() - t
    bad = 0
    for a, b in zip(full, hd):
        a = dict(a)
        b = dict(b)
        a.pop('SourceFile')
        b.pop('SourceFile')
        if a != b:
            bad += 1
            print({k: (a.get(k), b.get(k)) for k in set(a) | set(b) if a.get(k) != b.get(k)})
    print(opt, 'mismatch', bad, 'of', len(full), '%.2fs' % dt)
