# SPDX-License-Identifier: GPL-3.0-or-later
"""Build P/features.pkl: one row per rated CR3, every numeric tag (arrays split per element), the bytes of the
binary maker-note tags 0x4033/0x4035/0x4037 from P/bin/, the rating and burst position.
FRAMES is a CSV of rated frames with columns path, rating, burst, iso, dir, file.

    python3 features.py WORKDIR FRAMES.csv

Scratch record of the 2026-09-25 CR3 tag sweep; see ../README.md.
"""

import sys, pickle, csv, re, os, numpy as np, pandas as pd

P = sys.argv[1] if len(sys.argv) > 1 else '.'  # work folder (dump, pickles, tables)
F = pickle.load(open(f'{P}/parsed.pkl', 'rb'))
rows = list(csv.DictReader(open(sys.argv[2])))
binsz = re.compile(r'\(Binary data (\d+) bytes')


def nums(s):
    try:
        return [float(x) for x in s.split()]
    except:
        return None


feat = {}
for r in rows:
    p = r['path']
    d = F[os.path.dirname(p) + '/' + os.path.basename(p)]
    f = {}
    for k, v in d.items():
        g, i, n = k.split('|')[:3]
        if g.startswith('Track4:Doc2') or g in ('System:Main', 'File:Main', 'ExifTool:Main'):
            continue
        m = binsz.match(v)
        if m:
            f[f'{k}:bytes'] = float(m.group(1))
            continue
        a = nums(v)
        if a is None or len(a) == 0:
            continue
        if len(a) == 1:
            f[k] = a[0]
        elif len(a) <= 300:
            for j, x in enumerate(a):
                f[f'{k}[{j}]'] = x
        else:
            for j, x in enumerate(a[:8]):
                f[f'{k}[{j}]'] = x
            f[f'{k}:nnz'] = float(sum(1 for x in a if x != 0))
    # binaries
    bd = f'{P}/bin' + os.path.dirname(p)
    base = os.path.splitext(os.path.basename(p))[0]
    for t in ('0x4033', '0x4035', '0x4037'):
        b = open(f'{bd}/{base}.Canon_{t}.dat', 'rb').read()
        for j, x in enumerate(np.frombuffer(b[: len(b) // 2 * 2], dtype='<i2')):
            f[f'bin{t}.i16[{j}]'] = float(x)
        for j, x in enumerate(b):
            f[f'bin{t}.u8[{j}]'] = float(x)
    # derived
    f['subsec_time'] = None
    f['meta_path'] = p
    f['rating'] = r['rating']
    f['burst'] = r['burst']
    f['iso_csv'] = float(r['iso'])
    f['dir'] = r['dir']
    f['file'] = r['file']
    dt = d.get('Composite:Main|-|SubSecDateTimeOriginal', '')
    feat[p] = f
df = pd.DataFrame.from_dict(feat, orient='index')
# time
t = pd.to_datetime(
    pd.Series(
        {
            p: F[os.path.dirname(p) + '/' + os.path.basename(p)]['Composite:Main|-|SubSecDateTimeOriginal'][:22]
            for p in df.index
        }
    ),
    format='%Y:%m:%d %H:%M:%S.%f',
)
df['t_s'] = (t - t.min()).dt.total_seconds()
df['fnum'] = df['file'].str.extract(r'(\d+)')[0].astype(float)
df = df.sort_values(['dir', 'burst', 'fnum'])
df['burst_pos'] = df.groupby(['dir', 'burst']).cumcount().astype(float)
df['burst_n'] = df.groupby(['dir', 'burst'])['fnum'].transform('size').astype(float)
df['burst_posrel'] = df['burst_pos'] / (df['burst_n'] - 1).clip(lower=1)
# gap to previous frame in same burst
df['dt_prev'] = df.groupby(['dir', 'burst'])['t_s'].diff()
df.to_pickle(f'{P}/features.pkl')
print(df.shape)
