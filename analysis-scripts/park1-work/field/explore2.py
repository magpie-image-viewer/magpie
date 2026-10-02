import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import json, struct, sys, os
import numpy as np, pandas as pd

d = json.load(open('b14_meta.json'))
gt = pd.read_csv(f'{PATHS.REPO}/cr3/batch14/bird_frames.csv').set_index('file')
f32 = lambda v: struct.unpack('<f', struct.pack('<I', int(v)))[0]
rows = []
for e in d:
    r = {'file': os.path.basename(e['SourceFile'])}
    v58 = [int(t) for t in e['Canon:Canon_0x4058'].split()]
    r.update(fd_f1=f32(v58[1]), fd_f2=f32(v58[2]), fd_f3=f32(v58[3]))
    v56 = [int(t) for t in e['Canon:Canon_0x4056'].split()]
    for i in range(0, 60):
        r[f'u56_{i}'] = v56[i]
    r['x4039_0'] = int(e['Canon:Canon_0x4039'].split()[0])
    r['x4039_2'] = int(e['Canon:Canon_0x4039'].split()[2])
    r['aipf'] = e['Canon:AFPointsInFocus']
    r['aps'] = e['Canon:AFPointsSelected']
    r['subsec'] = e['Composite:SubSecDateTimeOriginal']
    r['seq'] = e['Canon:SequenceNumber']
    rows.append(r)
df = pd.DataFrame(rows).set_index('file').join(gt)
df = df.sort_values('subsec')
pd.set_option('display.width', 250)
pd.set_option('display.max_columns', 40)
print(
    df[
        [
            'subsec',
            'fd_lo',
            'fd_hi',
            'fd_f1',
            'fd_f2',
            'fd_f3',
            'z_focus_mm',
            'z_box_mm',
            'z_head_mm',
            't_ms',
            'takeoff',
            'x4039_0',
            'n_af',
            'af_frozen',
        ]
    ]
    .head(60)
    .to_string()
)
m = df.z_focus_mm.notna()
for c in ('fd_lo', 'fd_f1', 'fd_f2', 'fd_f3'):
    p = np.polyfit(df[c][m], df.z_focus_mm[m], 1)
    res = df.z_focus_mm[m] - np.polyval(p, df[c][m])
    pb = np.polyfit(df[c][m & df.z_box_mm.notna()], df.z_box_mm[m & df.z_box_mm.notna()], 1)
    print(c, 'fit z_focus', p, 'resid sd', res.std(), 'MAD', np.median(np.abs(res)))
var = [c for c in df.columns if c.startswith('u56_') and df[c].nunique() > 1]
print('4056 varying idx', var)
for c in var:
    s = df[c].astype(float)
    cc = {
        g: np.corrcoef(s[df[g].notna()], df[g][df[g].notna()])[0, 1]
        for g in ('eye_x', 'eye_y', 'bird_px', 'z_focus_mm', 't_ms', 'n_af', 'af_overlap')
        if df[g].notna().sum() > 20
    }
    print(c, df[c].unique()[:10], {k: round(v, 2) for k, v in cc.items()})
