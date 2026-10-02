"""THROWAWAY diagnosis script (diag0930): measure the tracked box of frames as the viewer does (field/track.py measure).

Usage: python measure_box.py <state dir copy> <burst> <CR3 dir> <frame number> [<frame number> ...]
Per frame: the stored tracked box, then track.measure on it with the cache row (the viewer's lens floor left unset):
library p and band, merged p and band, es, noise sigma, raw gate, and the merged terms (value None = missing, the median used). Needs MAGPIE_SHARPLIB."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from field import cr3, merged, track  # noqa: E402

EX = []
_ex = merged.explain
merged.explain = lambda f: EX.append(_ex(f)) or EX[-1]  # keep the merged model's terms of each call

st, burst, raws = sys.argv[1:4]
d = list(json.load(open(os.path.join(st, 'tracked.json'))).values())[0][burst]['frames']
cache = {v['file']: v for v in json.load(open(os.path.join(st, 'cache.json'))).values()}
for n in (int(a) for a in sys.argv[4:]):
    k = 'R52_%04d.CR3' % n
    e = d[k]
    jpg = cr3.read_cr3(os.path.join(raws, k))[1]
    m = track.measure(os.path.join(raws, k), jpg, cache[k], e[5], None)
    print(
        k,
        'box',
        e[5],
        'stored p',
        e[0],
        {q: m.get(q) for q in ('lib_p', 'lib_band', 'p', 'band', 'es', 'fa_sn', 'raw_gate', 'model')},
    )
    if EX:
        x = EX.pop()
        print(
            '   logit %.3f bias %.3f' % (x['logit'], x['bias']),
            ' '.join(
                '%s=%s:%+.2f' % (t['name'], None if t['value'] is None else round(t['value'], 3), t['term'])
                for t in x['terms']
            ),
        )
