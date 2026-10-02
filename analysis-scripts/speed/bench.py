"""Alternating, repeated cold-cache benchmark. Each run: evict sample from page cache, fresh --out, time."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import subprocess, sys, time, os, shutil, re, json

S = os.path.dirname(os.path.abspath(__file__))
D = f'{PATHS.DATA}/'
batch, first, last, reps = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
cfgs = json.loads(sys.argv[5])  # [[label, python, module, j], ...]
lo, hi = int(first[4:]), int(last[4:])
files = [D + batch + '/R52_%04d.CR3' % i for i in range(lo, hi + 1)]
res = {}
for rep in range(reps):
    for label, py, mod, j in cfgs:
        for p in files:
            fd = os.open(p, os.O_RDONLY)
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
            os.close(fd)
        out = f'{S}/bench/{label}'
        shutil.rmtree(out, ignore_errors=True)
        os.makedirs(out)
        time.sleep(5)
        t = time.perf_counter()
        r = subprocess.run(
            [py, f'{S}/phase.py', mod, D + batch, '--from', first, '--to', last, '--out', out + '/bird', '-j', str(j)],
            capture_output=True,
            text=True,
        )
        wall = time.perf_counter() - t
        ph = dict(re.findall(r'PHASE (\w+)\s+([\d.]+)s', r.stderr))
        res.setdefault(label, []).append(wall)
        print(f'rep{rep} {label:14s} wall {wall:6.2f}s  {len(files) / wall:5.1f} files/s  phases {ph}', flush=True)
print('\nbest of', reps)
for k, v in res.items():
    print(f'{k:14s} min {min(v):6.2f}s  {len(files) / min(v):5.1f} files/s   median {sorted(v)[len(v) // 2]:6.2f}s')
