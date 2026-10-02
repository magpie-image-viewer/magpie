import sys

sys.path.insert(0, '.')
from core import *

d = takeoffs(merge={'47': '45'})
T = pd.read_pickle('tk14.pkl')
T = T[T.takeoff != '11']
grid = np.arange(0.05, 1.15, 0.05)
C = {}
for tk, s in d.groupby('takeoff'):
    if tk == '11':
        continue
    fl = flight(s.sort_values(['ts', 'file']))
    t = fl.t_ms.values / 1000
    z = fl.z_head_mm.values
    ok = np.isfinite(z)
    if t[ok].max() < 1.15:
        continue
    zz = np.interp(grid, t[ok], z[ok])
    C[tk] = zz - zz[0]
K = list(C)
pth = T.set_index('takeoff').path.to_dict()
W = []
Bt = []
nn = 0
for i, a in enumerate(K):
    ds = [(np.sqrt(np.mean((C[a] - C[b]) ** 2)), b) for b in K if b != a]
    for dd, b in ds:
        if a < b:
            (W if pth[a] == pth[b] else Bt).append(dd)
    nn += pth[min(ds)[1]] == pth[a]
print(
    'depth-trajectory RMS (mm) within path median %.1f, between %.1f; nearest neighbour same path %d/%d'
    % (np.median(W), np.median(Bt), nn, len(K))
)
