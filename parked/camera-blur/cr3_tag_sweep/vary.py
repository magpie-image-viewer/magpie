# SPDX-License-Identifier: GPL-3.0-or-later
"""List every tag in P/parsed.pkl whose value differs between files.

    python3 vary.py WORKDIR

Scratch record of the 2026-09-25 CR3 tag sweep; see ../README.md.
"""

import sys, pickle, collections

P = sys.argv[1] if len(sys.argv) > 1 else '.'  # work folder (dump, pickles, tables)
F = pickle.load(open(f'{P}/parsed.pkl', 'rb'))
keys = collections.Counter()
for d in F.values():
    keys.update(d.keys())
out = []
for k, c in keys.items():
    vals = [d.get(k) for d in F.values()]
    s = set(vals)
    if len(s) > 1:
        out.append((k, c, len(s)))
out.sort()
for k, c, n in out:
    ex = [v for v in (d.get(k) for d in F.values()) if v is not None][:1]
    print(f'{k:70s} present={c:4d} distinct={n:4d} ex={str(ex[0])[:60] if ex else ""}')
