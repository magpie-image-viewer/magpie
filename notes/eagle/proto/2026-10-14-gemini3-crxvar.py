# PROTOTYPE, not runtime code. eagle 2026-10-14, Gemini round-3 check. Paths are placeholders: set them for your machine.
# (1) Variance ratio Var(Q(c))/sigma^2 for Gaussian c, reconstruction k*Q, encoder dead zone w (w = 1: plain rounding).
# (2) Pixel-domain variance ratio when only the L0 HL/LH/HH bands are quantised (step Q, HH 2Q), via 5/3 lifting.
# (3) Gemini's 1-D row lattice detector vs the 2-D HL comb on a C-RAW ladder zone (ISO 12800, step 40).
import numpy as np, glob, pandas as pd

rng = np.random.default_rng(0)


def qz(c, Q, w):
    k = np.where(np.abs(c) <= w * Q / 2, 0, np.sign(c) * np.floor((np.abs(c) - w * Q / 2) / Q + 1))
    return k * Q


print(
    'sigma/Q  ratio(w=1)  ratio(w=1.4)  [Gemini table: 0.40 0.44, 0.60 0.62, 0.75 0.68, 1.00 0.73, 1.50 0.80, 2.50 0.94]'
)
for x in (0.4, 0.6, 0.75, 1.0, 1.5, 2.5, 5.0):
    c = rng.standard_normal(400000) * x
    print('%.2f  %.3f  %.3f' % (x, qz(c, 1, 1).var() / x**2, qz(c, 1, 1.4).var() / x**2))


# 5/3 integer-ish lifting (float), 1 level forward / inverse
def lift_f(a, ax):
    a = np.moveaxis(a, ax, 0)
    ev, od = a[0::2].copy(), a[1::2].copy()
    d = od - np.floor((ev + np.concatenate([ev[1:], ev[-1:]], 0)) / 2)
    s = ev + np.floor((np.concatenate([d[:1], d[:-1]], 0) + d + 2) / 4)
    return np.moveaxis(s, 0, ax), np.moveaxis(d, 0, ax)


def lift_i(s, d, ax):
    s = np.moveaxis(s, ax, 0)
    d = np.moveaxis(d, ax, 0)
    ev = s - np.floor((np.concatenate([d[:1], d[:-1]], 0) + d + 2) / 4)
    od = d + np.floor((ev + np.concatenate([ev[1:], ev[-1:]], 0)) / 2)
    out = np.empty((ev.shape[0] * 2,) + ev.shape[1:])
    out[0::2] = ev
    out[1::2] = od
    return np.moveaxis(out, 0, ax)


print('pixel-domain ratio, L0 quantised only (HL/LH step Q, HH step 2Q), rounding / dead zone 1.4:')
for x in (0.5, 0.75, 1.0, 1.5, 2.0):
    img = np.round(rng.standard_normal((512, 512)) * x * 20)  # pixel sd x*20, Q = 20
    L, H = lift_f(img, 1)
    LL, LH = lift_f(L, 0)
    HL, HH = lift_f(H, 0)
    res = []
    for w in (1.0, 1.4):
        L2 = lift_i(LL, qz(LH, 20, w), 0)
        H2 = lift_i(qz(HL, 20, w), qz(HH, 40, w), 0)
        rec = lift_i(L2, H2, 1)
        res.append(rec.var() / img.var())
    sHL = HL.std() / 20
    print('pixel sd/Q %.2f (HL sd/Q %.2f): %.3f / %.3f' % (x, sHL, *res))
# (3) lattice detectors on a C-RAW 12800 zone
lab = pd.read_csv('<workspace>/scratch/gemini-data/D7_ladder_stacks/ladder_frames_labels.csv')
lab = lab[(lab.label_variant == 'A') & (lab.card.astype(str) == '1014') & (lab.iso == 12800) & (lab.Quality == 'CRAW')]
P = [20, 25, 32, 40, 51, 64, 80]


def comb(v):
    v = v[np.abs(v) >= 3].ravel()
    return ' '.join('%d:%.2f' % (p, abs(np.mean(np.exp(2j * np.pi * v / p)))) for p in P)


for st in lab.stem.iloc[:2]:
    z = np.load('<MAGPIE_DATA>/_scratch/bandladder/zones/1014/%s.npz' % st)
    g = z['g1'].astype(float)
    L, H = lift_f(g, 1)
    LL, LH = lift_f(L, 0)
    HL, HH = lift_f(H, 0)
    print(st, '2-D HL comb', comb(HL))
    print(st, '1-D row d comb', comb(H))
    # per 16x16 plane-px tile (8x8 HL coefficients): share of tiles whose best lattice score > 0.8 picks 40
    hits = 0
    tot = 0
    amb = 0
    for by in range(0, HL.shape[0] - 8, 8):
        for bx in range(0, HL.shape[1] - 8, 8):
            v = HL[by : by + 8, bx : bx + 8].ravel()
            v = v[v != 0]
            if v.size < 8:
                amb += 1
                continue
            sc = {p: np.mean(np.mod(v, p) == 0) for p in (20, 25, 28, 32, 40, 51, 64)}
            best = max(sc, key=lambda p: (sc[p] > 0.8, p if sc[p] > 0.8 else 0))
            tot += 1
            hits += best == 40 and sc[40] > 0.8
    print(
        st,
        'tile detector (2-D HL, 64 coeffs): picks 40 on %d / %d tiles; %d tiles with < 8 nonzero coefficients'
        % (hits, tot, amb),
    )
