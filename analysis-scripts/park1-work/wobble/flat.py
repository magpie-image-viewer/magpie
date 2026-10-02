"""Fixed per-bin texture gain of the focus strip ('flat field') from the cached af_bird profiles.
ratio = raw profile / its own heavy smooth (Gaussian sigma 3 bins), median over stills, per batch and near/at the peak.
python3 flat.py > flat.txt  (writes flat_gain.npy)"""

from lib import *


def gsmooth(v, sig=3.0):
    x = np.arange(-10, 11)
    k = np.exp(-0.5 * (x / sig) ** 2)
    k /= k.sum()
    p = np.pad(v, 10, mode='edge')
    return np.convolve(p, k, mode='same')[10:-10]


S = pd.read_pickle(f'{W}/stills.pkl')
G = {}
Gpk = {}
for b in BATCHES:
    ru = rulers(b)
    fs = S[(S.batch == b) & (S.focus_state == 'ok')].file
    R = []
    Rpk = []
    for f in fs:
        if f not in ru:
            continue
        u, v = ru[f]
        if not np.isfinite(v).all():
            continue
        sm = gsmooth(v)
        r = v / sm
        R.append(r)
        k = int(np.argmax(sm))
        m = np.zeros(64, bool)
        m[max(0, k - 6) : k + 7] = True  # only near the peak
        Rpk.append(np.where(m, r, np.nan))
    G[b] = np.median(np.array(R), 0)
    Gpk[b] = np.nanmedian(np.array(Rpk), 0)
    print(b, len(R), 'gain range', G[b][2:-2].min().round(2), G[b][2:-2].max().round(2))
bs = list(G)
M = np.array([G[b] for b in bs])
print('correlation of per-bin gain across batches (bins 2..61):')
C = np.corrcoef(M[:, 2:-2])
print('        ' + ' '.join(f'{b[5:]:>6}' for b in bs))
for i, b in enumerate(bs):
    print(f'{b:8}' + ' '.join(f'{c:6.2f}' for c in C[i]))
Mp = np.array([Gpk[b] for b in bs])
print(
    'near-peak gain vs all-bins gain, corr per batch:',
    [round(np.corrcoef(np.nan_to_num(Mp[i, 2:-2], nan=1), M[i, 2:-2])[0, 1], 2) for i in range(len(bs))],
)
gain = np.median(M, 0)
np.save(f"{W}/flat_gain.npy", gain)
np.save(f"{W}/flat_gain_batch.npy", G, allow_pickle=True)
print('pooled gain:', ' '.join(f'{g:.2f}' for g in gain))
