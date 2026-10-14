# PROTOTYPE, not runtime code. eagle 2026-10-15, Gemini round-4 check (problem 4).
# LeGall 5/3 lifting (linear float form of the CRX transform, periodic borders), 3 levels on white noise.
# Measures, per subband: the analysis variance gain Var(c_b) / Var0 and the synthesis gain g_b = pixel variance
# produced by unit-variance iid errors injected in that subband alone. Then tests Gemini's propagation formula
# Var_pixel = sum_b g_b Var(c_b) on unquantised white noise (it must give 1 if the formula holds).
import numpy as np


def fwd1(a, ax):
    """One 5/3 lifting step along axis ax: returns (low s, high d)."""
    a = np.moveaxis(a, ax, 0)
    ev, od = a[0::2], a[1::2]
    d = od - 0.5 * (ev + np.roll(ev, -1, 0))  # predict: high-pass taps (-1/2, 1, -1/2)
    s = ev + 0.25 * (np.roll(d, 1, 0) + d)  # update: low-pass taps (-1/8, 1/4, 3/4, 1/4, -1/8)
    return np.moveaxis(s, 0, ax), np.moveaxis(d, 0, ax)


def inv1(s, d, ax):
    s, d = np.moveaxis(s, ax, 0), np.moveaxis(d, ax, 0)
    ev = s - 0.25 * (np.roll(d, 1, 0) + d)
    od = d + 0.5 * (ev + np.roll(ev, -1, 0))
    out = np.empty((2 * ev.shape[0],) + ev.shape[1:])
    out[0::2], out[1::2] = ev, od
    return np.moveaxis(out, 0, ax)


def fwd(img, levels=3):
    bands, ll = {}, img
    for lv in range(levels):
        lo, hi = fwd1(ll, 1)  # columns (x)
        ll, lh = fwd1(lo, 0)  # rows (y)
        hl, hh = fwd1(hi, 0)
        bands[(lv, "HL")], bands[(lv, "LH")], bands[(lv, "HH")] = hl, lh, hh
    bands["LL"] = ll
    return bands


def inv(bands, levels=3):
    ll = bands["LL"]
    for lv in reversed(range(levels)):
        lo = inv1(ll, bands[(lv, "LH")], 0)
        hi = inv1(bands[(lv, "HL")], bands[(lv, "HH")], 0)
        ll = inv1(lo, hi, 1)
    return ll


rng = np.random.default_rng(0)
n = 512
w = rng.standard_normal((n, n))
B = fwd(w)
assert np.allclose(inv(B), w)
var_c, g_syn = {}, {}
for k, c in B.items():
    var_c[k] = c.var()
    E = {kk: np.zeros_like(cc) for kk, cc in B.items()}
    E[k] = rng.standard_normal(c.shape)
    g_syn[k] = inv(E).var()
tot = 0.0
for k in B:
    tot += g_syn[k] * var_c[k]
    print(
        "%-10s analysis Var(c)/Var0 %.4f   synthesis gain %.4f   product %.4f"
        % (k, var_c[k], g_syn[k], g_syn[k] * var_c[k])
    )
print("sum_b g_b Var(c_b) on white noise = %.4f (1 if the formula held)" % tot)
