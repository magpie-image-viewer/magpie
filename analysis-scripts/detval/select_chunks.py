"""THROWAWAY prototype (detector validation spike, 2026-10-17). Not part of the runtime.

Pick chunks from catalog.py's JSON by ISO band and lens reach (seeded random draw per stratum) and build the scratch
data folder: one sub-folder per chunk holding symbolic links to the CR3 files (the viewer opens each as a folder; the
links are the only thing written, under OUT). Writes OUT/chunks.json (chunk id, stratum, source, files).

usage: python select_chunks.py CATALOG.json OUT
"""

import json
import os
import random
import sys

# stratum -> number of chunks: (ISO band, lens) with lens 'tele' = focal length >= 200 mm (wildlife) else 'wide'
PLAN = {
    ('<1600', 'tele'): 10,
    ('1600-5000', 'tele'): 14,
    ('>=5000', 'tele'): 16,
    ('<1600', 'wide'): 6,
    ('1600-5000', 'wide'): 4,
    ('>=5000', 'wide'): 6,
}
SEED = 20261017


def band(iso):
    return '<1600' if iso < 1600 else '1600-5000' if iso <= 5000 else '>=5000'


def main():
    cat = json.load(open(sys.argv[1]))
    out = sys.argv[2]
    rng = random.Random(SEED)
    pools = {}
    for c in cat:
        if not c.get('iso'):
            continue
        pools.setdefault((band(c['iso']), 'tele' if (c['fl'] or 0) >= 200 else 'wide'), []).append(c)
    chosen = []
    for k, n in PLAN.items():
        p = pools.get(k, [])
        # spread over source folders: shuffle, then round-robin by folder
        rng.shuffle(p)
        byd = {}
        for c in p:
            byd.setdefault(c['dir'], []).append(c)
        got = []
        while len(got) < n and any(byd.values()):
            for d in list(byd):
                if byd[d] and len(got) < n:
                    got.append(byd[d].pop())
        for c in got:
            chosen.append(dict(c, stratum='%s %s' % k))
    chosen.sort(key=lambda c: (c['dir'], c['first']))
    os.makedirs(os.path.join(out, 'data'), exist_ok=True)
    for i, c in enumerate(chosen):
        c['id'] = 'c%02d' % (i + 1)
        d = os.path.join(out, 'data', c['id'])
        os.makedirs(d, exist_ok=True)
        for f in c['files']:
            link = os.path.join(d, f)
            if not os.path.lexists(link):
                os.symlink(os.path.join(c['dir'], f), link)
    json.dump(chosen, open(os.path.join(out, 'chunks.json'), 'w'), indent=1)
    print(len(chosen), 'chunks', sum(len(c['files']) for c in chosen), 'frames')


if __name__ == '__main__':
    main()
