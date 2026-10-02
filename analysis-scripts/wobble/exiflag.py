"""EXIF FocusDistance vs strip timing: mean |EXIF bin mid - strip prediction| (mm) when EXIF of still i is compared with the
strip of still i+L (L < 0: EXIF lags). Per-batch linear fit fd ~ z_focus. python3 exiflag.py > exiflag.txt"""

from lib import *

S = pd.read_pickle(f'{W}/stills.pkl')
for b, g in S.groupby('batch', sort=False):
    res = {}
    for L in range(-6, 3):
        a = []
        for tk, h in g.groupby('tk'):
            fm = h.fd_mid.values
            fp = np.where(h.focus_state == 'ok', h.fd_pred * 1000, np.nan)
            n = len(h)
            idx = np.arange(max(0, -L), min(n, n - L))
            a += list(np.abs(fm[idx] - fp[idx + L]))
        res[L] = np.nanmean(a)
    print(f'{b}: best lag {min(res, key=res.get):+d} stills; ' + ' '.join(f'{k:+d}:{v:.1f}' for k, v in res.items()))
