import sys

sys.path.insert(0, '.')
from core import *

d = takeoffs(merge={'47': '45'})
T = pd.read_pickle('tk14.pkl')
T = T[T.takeoff != '11'].set_index('takeoff').drop(columns=['npre'])
r = {}
for tk, s in d.groupby('takeoff'):
    if tk not in T.index:
        continue
    p = s[(s.t_ms < 0) & (s.focus_state == 'ok')]
    e0 = s[(s.t_ms >= 0) & (s.t_ms < 300) & (s.focus_state == 'ok')]
    r[tk] = dict(
        pre_err=p.focus_err_mm.abs().median() if len(p) else np.nan,
        err0_300=e0.focus_err_mm.abs().median(),
        npre=len(s[s.t_ms < 0]),
    )
X = T.join(pd.DataFrame(r).T)
X['y'] = X.P.fillna(False).astype(bool)
X['b0'] = X.gblk == 0
pd.set_option('display.width', 200)
print(X.groupby('b0')[['pre_err', 'err0_300', 'npre', 'on_t0', 'vmax']].median())
print(X.groupby('y')[['pre_err', 'err0_300', 'npre', 'on_t0', 'vmax']].median())
print(
    X[X.gblk.isin([0, 1, 6, 7])][['ad', 'gblk', 'y', 'pre_err', 'err0_300', 'npre', 't_first', 'zh', 'vmax', 'P_len']]
)
