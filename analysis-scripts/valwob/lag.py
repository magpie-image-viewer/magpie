"""Claim 6: EXIF FocusDistance vs the strip (image) - which still offset agrees best?
Pairs (EXIF of still k, strip of still k+L) inside a takeoff, camera order, strip 'ok'.
For every lag an OLS fit fd_mid ~ z_focus is refitted (lag-specific); report residual SD and r.
Dynamic version: corr(dEXIF over 3 stills, dStrip over 3 stills) - independent of the level fit.
Also by phase (perched / flight) and the head (ground truth) vs strip lag for reference."""

import sys

sys.path.insert(0, '.')
from vlib import *

S = pd.read_pickle('S.pkl')
LAGS = range(-5, 3)


def pairs(g, L, col='zf', dcol='fdm', phase=None, d3=False):
    X, Y = [], []
    for tk, h in g.groupby('tk'):
        z = h[col].values.astype(float)
        e = h[dcol].values.astype(float)
        n = len(h)
        ph = h[phase].values if phase else np.ones(n, bool)
        if d3:
            z = np.r_[z[3:] - z[:-3], [np.nan] * 3]
            e = np.r_[e[3:] - e[:-3], [np.nan] * 3]
        for k in range(n):
            j = k + L
            if 0 <= j < n and ph[k] and ph[j] and np.isfinite(z[j]) and np.isfinite(e[k]):
                X.append(z[j])
                Y.append(e[k])
    return np.array(X), np.array(Y)


def fitstat(X, Y):
    if len(X) < 30:
        return np.nan, np.nan, len(X)
    c = np.polyfit(X, Y, 1)
    r = Y - np.polyval(c, X)
    return r.std(), np.corrcoef(X, Y)[0, 1], len(X)


for b in BATCHES:
    g = S[S.batch == b]
    line = [f'{b:8}']
    res = {}
    for L in LAGS:
        sd, r, n = fitstat(*pairs(g, L))
        res[L] = sd
    best = min(res, key=res.get)
    # sub-still minimum by parabola through best-1..best+1
    y0, y1, y2 = res[best - 1], res[best], res.get(best + 1, np.nan)
    frac = best + 0.5 * (y0 - y2) / (y0 - 2 * y1 + y2) if np.isfinite(y2) else best
    dyn = {}
    for L in LAGS:
        X, Y = pairs(g, L, d3=True)
        m = np.isfinite(X) & np.isfinite(Y) & (np.abs(X) > 0)
        dyn[L] = np.corrcoef(X[m], Y[m])[0, 1]
    bd = max(dyn, key=dyn.get)
    ph = {}
    for p in ('perch', 'fly'):
        rr = {L: fitstat(*pairs(g, L, phase=p))[0] for L in LAGS}
        ph[p] = min(rr, key=rr.get)
    print(
        f"{b:8} level-fit resid SD by lag "
        + ' '.join(f'{L:+d}:{res[L]:.1f}' for L in LAGS)
        + f" | best {best:+d} (parabolic {frac:+.2f}) | d3-corr best {bd:+d} ("
        + ' '.join(f'{L:+d}:{dyn[L]:.2f}' for L in LAGS)
        + f") | best perched {ph['perch']:+d}, flight {ph['fly']:+d}"
    )
# head (ground truth) vs strip and head vs EXIF, flight, d3 correlation
print('\nflight, d3 correlations: strip(k) vs head(k+L), and EXIF(k) vs head(k+L); peak L')
for b in BATCHES:
    g = S[S.batch == b]
    out = []
    for nm, dcol in (('strip~head', 'zf'), ('exif~head', 'fdm')):
        dd = {}
        for L in range(-8, 3):
            X, Y = pairs(g, L, col='z_head_mm', dcol=dcol, phase='fly', d3=True)
            m = np.isfinite(X) & np.isfinite(Y)
            dd[L] = np.corrcoef(X[m], Y[m])[0, 1]
        out.append(
            f"{nm} peak {max(dd, key=dd.get):+d} ("
            + ' '.join(f'{L:+d}:{v:.2f}' for L, v in dd.items() if L >= -6)
            + ')'
        )
    print(b, ' | '.join(out))
