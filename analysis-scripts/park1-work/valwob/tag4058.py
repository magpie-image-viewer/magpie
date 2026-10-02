"""Read Canon_0x4058 (word 1 = float32 focus distance, mm; as field/meta.py reads it) and FocusDistanceLower/Upper for
every raw of batches 7, 10-15. CR3: exiftool on the header bytes only (af_bird.read_cr3), one persistent exiftool per
worker; JPG: exiftool -fast on the file. Read-only on the SSD. python3 tag4058.py [-j 4] -> tag4058_<batch>.json"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, os, json, subprocess, tempfile, glob

sys.path.insert(0, PATHS.REPO)
from concurrent.futures import ProcessPoolExecutor

SSD = f'{PATHS.DATA}/'
ARGS = [
    '-j',
    '-q',
    '-u',
    '-fast',
    '-Canon_0x4058#',
    '-FocusDistanceLower#',
    '-FocusDistanceUpper#',
    '-SubSecDateTimeOriginal',
]
_et = None


def et():
    global _et
    if _et is None:
        _et = (
            subprocess.Popen(
                ['exiftool', '-stay_open', 'True', '-@', '-'],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            ),
            tempfile.mkdtemp(dir='/dev/shm'),
        )
    return _et


def one(path):
    from core import af_bird

    p, d = et()
    name = os.path.basename(path)
    if path.upper().endswith('.CR3'):
        tmp = os.path.join(d, name)
        open(tmp, 'wb').write(af_bird.read_cr3(path)[0])
        target = tmp
    else:
        tmp = None
        target = path
    p.stdin.write(('\n'.join(ARGS + [target, '-execute1']) + '\n').encode())
    p.stdin.flush()
    out = b''
    while not out.endswith(b'{ready1}\n'):
        line = p.stdout.readline()
        if not line:
            raise RuntimeError('exiftool died')
        out += line
    if tmp:
        os.unlink(tmp)
    body = out[: -len(b'{ready1}\n')].strip()
    r = json.loads(body)[0] if body else {}
    r['SourceFile'] = path
    return r


if __name__ == '__main__':
    nj = int(sys.argv[sys.argv.index('-j') + 1]) if '-j' in sys.argv else 4
    bs = [a for a in sys.argv[1:] if a.startswith('batch')] or [
        'batch7',
        'batch10',
        'batch11',
        'batch12',
        'batch13',
        'batch14',
        'batch15',
    ]
    for b in bs:
        files = sorted(glob.glob(SSD + b + '/*.CR3') + glob.glob(SSD + b + '/*.JPG'))
        with ProcessPoolExecutor(nj) as ex:
            res = list(ex.map(one, files, chunksize=16))
        json.dump(res, open(f'tag4058_{b}.json', 'w'))
        print(b, len(res), sum('Canon_0x4058' in r for r in res), flush=True)
