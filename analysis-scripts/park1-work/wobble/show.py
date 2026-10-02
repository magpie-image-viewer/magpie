"""Print the still-by-still record around an episode: python3 show.py batch file0 [n_before n_after]"""

import sys
from lib import *

S = pd.read_pickle(f'{W}/stills.pkl').merge(pd.read_pickle(f'{W}/refocus.pkl'), on=['batch', 'file'], how='left')
LAG = dict(batch7=-1, batch10=-2, batch11=-2, batch12=-2, batch13=-2, batch14=-2, batch15=0)
b, f0 = sys.argv[1], sys.argv[2]
nb = int(sys.argv[3]) if len(sys.argv) > 3 else 4
na = int(sys.argv[4]) if len(sys.argv) > 4 else 8
h = (
    S[(S.batch == b) & (S.tk == S[(S.batch == b) & (S.file == f0)].tk.iloc[0])]
    .sort_values(['ts', 'file'])
    .reset_index(drop=True)
)
L = LAG[b]
h['exif_al'] = h.fd_mid.shift(L)
i = h.index[h.file == f0][0]
w = h.iloc[max(0, i - nb) : i + na]
pd.set_option('display.width', 250)
print(b, 'takeoff', h.tk.iloc[0], 'scen', h.scen.iloc[0], 'A/D', h.ad.iloc[0], 'TS', h.tsens.iloc[0])
print(
    w[
        [
            'file',
            't_ms',
            'z_head_mm',
            'z_box_mm',
            'z_focus_mm',
            'z_cen',
            'focus_state',
            'focus_u',
            'exif_al',
            'fd_lo',
            'fd_hi',
            'af_overlap',
            'af_box_rel',
            'af_frozen',
            'p_width',
            'dof_mm',
        ]
    ].to_string(index=False)
)
