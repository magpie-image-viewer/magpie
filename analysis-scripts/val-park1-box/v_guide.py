"""Validator: guide checks (a) first box by AF area x tone, (b) jay B190 metadata, (c) SubjectSwitching constant."""

import numpy as np, pandas as pd
import v_load as V

f = (
    pd.read_csv(V.REPO + 'field/park1/frames.csv', low_memory=False)
    .rename(columns={'File': 'file'})
    .sort_values('ts')
    .reset_index(drop=True)
)
f['Ball'] = (f.ts.diff() > 1.0).cumsum()
f['hb'] = f.af_mode.eq('single') & f.af_boxes.map(V.parse_box).notna()
won = f.groupby('Ball').filter(lambda g: (g.WholeAreaTracking == 'On').all())
g = won.groupby('Ball')
bb = pd.DataFrame(
    {
        'first': g.hb.first(),
        'area': g.AFAreaMode.first(),
        'n': g.size(),
        'first_file': g.file.first(),
        'dir': g.dir.first(),
    }
)
kb = pd.read_csv(V.PW + 'park/blind_key.csv')[['first', 'B']]
kb['dir'] = kb['first'].str.split('/').str[0]
kb['first_file'] = kb['first'].str.split('/').str[1]
sp = pd.read_csv(V.REPO + 'analysis-scripts/park1/phaseA2/species.csv')[['B', 'tone']]
bb = (
    bb.reset_index()
    .merge(kb[['dir', 'first_file', 'B']], on=['dir', 'first_file'], how='left')
    .merge(sp, on='B', how='left')
)
print('WAT-on bursts %d, mapped to B %d' % (len(bb), bb.B.notna().sum()))
print(
    bb.groupby(['area', bb.tone.fillna('unlabelled')])
    .agg(bursts=('first', 'size'), no_box_frame0=('first', lambda s: int((~s).sum())))
    .to_string()
)
# (b) jay B190 = 101EOSR5/R52_1170-1182
j = f[(f.dir == '101EOSR5') & f.file.between('R52_1170.CR3', 'R52_1182.CR3')].copy()
j['fd2'] = j.fd_mm.shift(-2)
print(
    '\njay B190:',
    j[
        ['file', 'WholeAreaTracking', 'AFAreaMode', 'af_mode', 'n_af', 'af_boxes', 'box_kind', 'frozen', 'fd_mm', 'fd2']
    ].to_string(index=False),
)
print('\nSubjectSwitching values:', dict(f.SubjectSwitching.value_counts()))
