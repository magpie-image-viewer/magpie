# PROTOTYPE, not runtime code. eagle 2026-10-14, Gemini round-3 check. Paths are placeholders: set them for your machine.
# C-RAW L0 step per ISO on park shoots, and spatial variation of the step inside a frame (64x64-coefficient blocks).
# RAW files read only via rawpy. Prints, per frame: dominant HL period over the whole window, and the share of blocks
# whose dominant period differs, split by block activity (LL-band local std) tercile.
import numpy as np, pandas as pd, rawpy, sys

inv = pd.read_csv(
    '<scratch>/gemini-data-work/inv.tsv', sep='\t', header=None, names=['dir', 'file', 'model', 'iso', 'q', 'sz']
)
inv = inv[(inv.model == 'Canon EOS R5m2') & inv.dir.str.contains('park1|park30sep')]
P = np.array(
    [
        5,
        6,
        7,
        8,
        9,
        10,
        11,
        12,
        13,
        14,
        15,
        16,
        18,
        20,
        23,
        25,
        29,
        32,
        36,
        40,
        45,
        51,
        57,
        64,
        72,
        80,
        90,
        102,
        114,
        128,
    ]
)


def lift(a, axis):
    a = np.moveaxis(a, axis, 0)
    ev, od = a[0::2].copy(), a[1::2].copy()
    evn = np.concatenate([ev[1:], ev[-1:]], 0)
    d = od - np.floor((ev + evn) / 2.0)
    dp = np.concatenate([d[:1], d[:-1]], 0)
    s = ev + np.floor((dp + d + 2) / 4.0)
    return np.moveaxis(s, 0, axis), np.moveaxis(d, 0, axis)


def fwd(x):
    L, H = lift(x, 1)
    LL, LH = lift(L, 0)
    HL, HH = lift(H, 0)
    return LL, HL, LH, HH


def period(v):
    v = v[np.abs(v) >= 3].ravel()
    if v.size < 200:
        return 0, 0.0
    s = np.array([abs(np.mean(np.exp(2j * np.pi * v / p))) for p in P])
    ok = np.where(s > 0.6)[0]
    return (int(P[ok.max()]), float(s[ok.max()])) if len(ok) else (0, float(s.max()))


rng = np.random.default_rng(1)
for iso in (100, 400, 640, 1000, 1250):
    rows = inv[inv.iso == iso]
    for _, r in rows.sample(min(2, len(rows)), random_state=iso).iterrows():
        with rawpy.imread(r.dir + '/' + r.file) as R:
            raw = R.raw_image.astype(float)
        g1 = raw[0::2, 1::2]  # sensor (even row, odd col) = G1 for RGBG pattern [[R,G],[G,B]]
        h, w = g1.shape
        y0, x0 = (h // 2 - 768) & ~7, (w // 2 - 1024) & ~7
        win = g1[y0 : y0 + 1536, x0 : x0 + 2048]
        LL, HL, LH, HH = fwd(win)
        p_all, s_all = period(HL)
        B = 64
        res = []
        for by in range(0, HL.shape[0] - B + 1, B):
            for bx in range(0, HL.shape[1] - B + 1, B):
                p, s = period(HL[by : by + B, bx : bx + B])
                act = LL[by : by + B, bx : bx + B].std()
                res.append((p, s, act))
        res = np.array(res)
        t = np.quantile(res[:, 2], [1 / 3, 2 / 3])
        txt = []
        for k, (lo, hi) in enumerate([(-1, t[0]), (t[0], t[1]), (t[1], 1e9)]):
            m = (res[:, 2] > lo) & (res[:, 2] <= hi)
            vals, cnt = np.unique(res[m, 0], return_counts=True)
            txt.append('act%d:' % k + ','.join('%d:%d' % (v, c) for v, c in zip(vals, cnt)))
        print(iso, r.file, 'HL period', p_all, '%.2f' % s_all, 'HH', period(HH)[0], '|', ' '.join(txt), flush=True)
