import json, struct, sys, os
import numpy as np, pandas as pd

d = json.load(open(sys.argv[1]))
gt = pd.read_csv(sys.argv[2])
gt = gt.set_index('file')
rows = []
for e in d:
    f = os.path.basename(e['SourceFile'])
    r = {'file': f}
    for k, v in e.items():
        k = k.split(':')[1] if ':' in k else k
        if isinstance(v, str) and ' ' in v and all(t.lstrip('-').isdigit() for t in v.split()):
            vals = [int(t) for t in v.split()]
            if len(vals) <= 20:
                for i, t in enumerate(vals):
                    r[f'{k}[{i}]'] = t
            else:
                nz = [i for i, t in enumerate(vals) if t]
                r[k + '_nz'] = ' '.join(f'{i}:{vals[i]}' for i in nz[:12])
        else:
            r[k] = v
    rows.append(r)
df = pd.DataFrame(rows).set_index('file')
var = [c for c in df.columns if df[c].astype(str).nunique() > 1]
print('varying:', var)
j = df.join(gt, rsuffix='_gt')
for c in var:
    if c in ('SourceFile', 'ImageUniqueID', 'SubSecDateTimeOriginal'):
        continue
    s = pd.to_numeric(j[c], errors='coerce')
    out = f'{c:32s} nuniq={df[c].astype(str).nunique():4d} ex={list(df[c].astype(str).unique()[:5])}'
    if s.notna().sum() > 20:
        for g in ('z_focus_mm', 'z_box_mm', 'z_head_mm', 't_ms', 'n_af', 'af_frozen', 'fd_lo'):
            if g in j:
                gg = pd.to_numeric(j[g], errors='coerce')
                m = s.notna() & gg.notna()
                if m.sum() > 20 and s[m].std() > 0 and gg[m].std() > 0:
                    out += f' r[{g}]={np.corrcoef(s[m], gg[m])[0, 1]:+.2f}'
    print(out[:400])
