"""THROWAWAY prototype (detector validation spike, 2026-10-17). Not part of the runtime.

Catalogue candidate frame chunks for the detector validation: for every source folder, split the sorted CR3 names
into chunks of CHUNK consecutive files (a chunk stands in for a burst) and read the metadata of the first file of
each chunk (ISO, focal length, aperture, exposure, time, drive mode). Writes one JSON list of chunk dicts. CR3 files
are only read.

usage: python catalog.py OUT.json FOLDER [FOLDER ...]   (FOLDER: a folder of CR3 files)
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from field import cr3, fastmeta  # noqa: E402

CHUNK = 12  # consecutive files per chunk


def main():
    out, folders = sys.argv[1], sys.argv[2:]
    res = []
    for d in folders:
        names = sorted(f for f in os.listdir(d) if f.upper().endswith('.CR3'))
        for k in range(0, len(names) - CHUNK + 1, CHUNK):
            p = os.path.join(d, names[k])
            try:
                m = fastmeta.meta(cr3.read_head(p))
            except Exception as e:  # unreadable header: skip the chunk
                print('skip', p, e, file=sys.stderr)
                continue
            res.append(
                dict(
                    dir=d,
                    first=names[k],
                    files=names[k : k + CHUNK],
                    iso=m.get('ISO'),
                    fl=m.get('FocalLength'),
                    fnum=m.get('FNumber'),
                    exp=m.get('ExposureTime'),
                    t=m.get('SubSecDateTimeOriginal'),
                    drive=m.get('ContinuousDrive'),
                    af=m.get('AFAreaMode'),
                    lens=m.get('LensModel'),
                )
            )
    json.dump(res, open(out, 'w'))
    print(len(res), 'chunks')


if __name__ == '__main__':
    main()
