# SPDX-License-Identifier: GPL-3.0-or-later
"""Parse the exiftool dump P/dump_n.txt into P/parsed.pkl: {file path: {'group|id|name': value}}.

    python3 parse.py WORKDIR

Scratch record of the 2026-09-25 CR3 tag sweep; see ../README.md.
"""

import re, pickle, sys, collections

P = sys.argv[1] if len(sys.argv) > 1 else '.'  # work folder (dump, pickles, tables)
pat = re.compile(r'^\[([^\]]+)\]\s+(0x[0-9a-f]+|-)\s+(\S+?)\s*: ?(.*)$')
files = {}
cur = None
order = []


def flush():
    pass


for line in open(f'{P}/dump_n.txt', encoding='utf-8', errors='replace'):
    line = line.rstrip('\n')
    if line.startswith('========'):
        continue
    m = pat.match(line)
    if not m:
        continue
    g, i, n, v = m.groups()
    if n == 'ExifToolVersion':
        cur = collections.OrderedDict()
        cnt = collections.Counter()
        continue
    if n == 'Directory':
        d = v
    if n == 'FileName':
        fn = v
    k = f'{g}|{i}|{n}'
    cnt[k] += 1
    if cnt[k] > 1:
        k = f'{k}#{cnt[k]}'
    cur[k] = v
    if n == 'FileName':
        pass
    if 'Directory' in (n,):
        files[v + '/' + cur['System:Main|-|FileName']] = cur
print(len(files))
pickle.dump(files, open(f'{P}/parsed.pkl', 'wb'))
