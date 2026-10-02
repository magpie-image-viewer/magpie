import sys

sys.path.insert(0, '.')
from vlib import *

S = pd.read_pickle('S_tag.pkl')
b, f0, nb, na = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
g = S[S.batch == b]
tk = g[g.file == f0].tk.iloc[0]
h = g[g.tk == tk].reset_index(drop=True)
k = h.index[h.file == f0][0]
q = h.iloc[max(0, k - nb) : k + na + 1].copy()
sh = lambda col, m: [h[col][i + m] if i + m < len(h) else np.nan for i in q.index]
q['br_l2'] = sh('fdm', 2)
q['fl_l2'] = sh('fdf', 2)
q['fl_l3'] = sh('fdf', 3)
q['fl_l25'] = (np.array(q.fl_l2) + np.array(q.fl_l3)) / 2
print(tk, 'A/D', h.AFAccelDecelTracking.iloc[0])
print(
    q[['file', 't_ms', 'af_box_rel', 'z_head_mm', 'z_box_mm', 'zf', 'br_l2', 'fl_l2', 'fl_l25', 'fl_l3', 'fdf']]
    .round(1)
    .to_string(index=False)
)
