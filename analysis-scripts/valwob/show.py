import sys

sys.path.insert(0, '.')
from vlib import *

S = pd.read_pickle('S.pkl')
b, f0, nb, na = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
g = S[S.batch == b]
tk = g[g.file == f0].tk.iloc[0]
h = g[g.tk == tk].reset_index(drop=True)
k = h.index[h.file == f0][0]
q = h.iloc[max(0, k - nb) : k + na + 1].copy()
q['ex_lag2'] = [h.fdm[i + 2] if i + 2 < len(h) else np.nan for i in q.index]
print(tk, 'A/D', h.AFAccelDecelTracking.iloc[0], 'TS', h.AFTrackingSensitivity.iloc[0])
print(
    q[
        [
            'file',
            't_ms',
            'on',
            'af_box_rel',
            'z_head_mm',
            'z_box_mm',
            'focus_state',
            'z_focus_mm',
            'focus_u',
            'fdm',
            'ex_lag2',
            'dof_mm',
        ]
    ].to_string(index=False)
)
