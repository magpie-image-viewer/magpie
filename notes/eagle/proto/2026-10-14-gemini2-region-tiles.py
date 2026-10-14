# PROTOTYPE, not runtime code. eagle 2026-10-14, Gemini round 2 checks on set P (HUMAN Pair Rating picks).
"""Two of Gemini's round-2 proposals, on the registered 480 sensor-px crops of set P (crop origins and noise lines from
golden_P.csv, the Registered Green Detail reference run):

  salient   Green Detail on a 240 px sub-window of the registered crop, chosen on the burst's reference frame as the
            sub-window (4 x 4 grid, stride 80 sensor px) with the largest excess fine power; the same sub-window (same
            scene px) is read in every frame of the burst.
  trim      16 tiles (4 x 4, 120 sensor px each). Per tile t and frame k: g_kt = excess hp power / noise power (Green
            Detail of the tile); r_kt = ln(max(g_kt, 0) + 0.1) - median_k (burst); score = 25 % trimmed mean over tiles
            (drop 4 lowest, 4 highest). Also the tile median.
  full      Green Detail on the whole 480 crop (must reproduce golden gd_z).

Labels: frames_u.csv u_log2 (the pair scale fitted from the user's picks, HUMAN). Pairs inside a burst with
|du| > 0.28, both frames registered (golden ok == 1). Metric: pair accuracy, paired difference to `full` with a burst
bootstrap (2000 draws), ISO bands < 1600 / 1600-5000 / >= 6400 (burst ISO = median frame ISO).

Kill criteria (stated before the run):
  salient: kill if the >= 6400 difference to `full` is below +0.03 (Gemini's own) or the all-band CI upper bound < 0.
  trim:    kill if the all-band difference to `full` is below +0.01 or its CI lower bound < -0.01.

Paths: MAGPIE_DATA (scratch tables); RAW files are read only through field.rawcrop (crxfast window decode).
"""

import importlib.util
import math
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, REPO)
spec = importlib.util.spec_from_file_location('rgd', os.path.join(HERE, '2026-10-15-rgd-reference.py'))
rgd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rgd)
from field import rawcrop  # noqa: E402

SCR = os.path.join(os.environ['MAGPIE_DATA'], '_scratch')
OUT = os.environ.get('OUT', '.')


def maps(path, inf, ab, x0, y0, side=480):
    """excess-power map e (DN^2), noise map var (DN^2) and ok mask of the registered crop, in plane px (side / 2)"""
    x0, y0 = int(x0) & ~1, int(y0) & ~1
    M = rgd.MARGIN
    pl, off2, _ = rgd.window_planes(path, inf, x0 - M, y0 - M, side + 2 * M)
    G1, G2 = pl['G1'], pl['G2']
    a, b = ab
    S = G1 + rgd.g2_on_g1(G2, off2)
    hpS = S - rgd.gauss_blur(S, rgd.HP_SIGMA)
    m = np.maximum(rgd.box_mean(S / 2, 2), 0.0)
    var_hp = (a * m + b) * (1 + rgd.shift_noise_gain()) * rgd.hp_noise_gain(rgd.HP_SIGMA)
    wmb = inf['white'] - max(inf['black'])
    sat = (G1 > rgd.SAT * wmb) | (G2 > rgd.SAT * wmb)
    ok = rgd.box_mean(sat.astype(float), 4) == 0
    c = M // 2
    sl = (slice(c, -c), slice(c, -c))
    return (hpS**2 - var_hp)[sl], var_hp[sl], ok[sl]


def gd_of(e, v, ok):
    n = ok.sum()
    if n < 0.5 * ok.size:
        return math.nan
    return float((e * ok).sum() / (v * ok).sum())


def main():
    gold = pd.read_csv(os.path.join(SCR, 'rgd-spec', 'golden_P.csv'))
    regp = pd.read_csv(os.path.join(SCR, 's1-term', 'reg_P.csv'), low_memory=False)[['item', 'frame', 'path', 'iso']]
    fu = pd.read_csv(os.path.join(SCR, 'r1-weights', 'frames_u.csv'))
    t = gold.merge(regp, on=['item', 'frame']).merge(fu[['item', 'frame', 'u_log2', 'in_fits']], on=['item', 'frame'])
    t = t[t.ok == 1].reset_index(drop=True)
    cache = os.path.join(OUT, 'p_tiles.npz')
    if os.path.exists(cache):
        z = np.load(cache)
        full, tiles, subs = z['full'], z['tiles'], z['subs']
    else:
        full = np.full(len(t), np.nan)
        tiles = np.full((len(t), 16), np.nan)
        subs = np.full((len(t), 16), np.nan)
        for i, r in t.iterrows():
            inf = rawcrop.info(r.path)
            e, v, ok = maps(r.path, inf, (r.a, r.b), r.x0, r.y0)
            full[i] = gd_of(e, v, ok)
            n = e.shape[0]  # 240 plane px
            q = n // 4
            for ty in range(4):
                for tx in range(4):
                    s = (slice(ty * q, (ty + 1) * q), slice(tx * q, (tx + 1) * q))
                    tiles[i, ty * 4 + tx] = gd_of(e[s], v[s], ok[s])
                    s2 = (slice(ty * 40, ty * 40 + 120), slice(tx * 40, tx * 40 + 120))  # 240 sensor px, stride 80
                    subs[i, ty * 4 + tx] = gd_of(e[s2], v[s2], ok[s2])
            if i % 50 == 0:
                print(i, r.frame, 'full %.3f golden %.3f' % (full[i], r.gd_z), flush=True)
        np.savez(cache, full=full, tiles=tiles, subs=subs)
    print('full vs golden gd_z: max abs diff %.2e' % np.nanmax(np.abs(full - t.gd_z.to_numpy())))

    # readings
    t['full'] = full
    t['salient'] = np.nan
    t['trim'] = np.nan
    t['tmed'] = np.nan
    for item, g in t.groupby('item'):
        idx = g.index.to_numpy()
        ref = g.index[g.ref == 1]
        k = int(np.nanargmax(subs[ref[0]])) if len(ref) else int(np.nanargmax(np.nanmedian(subs[idx], 0)))
        t.loc[idx, 'salient'] = subs[idx, k]
        x = np.log(np.maximum(tiles[idx], 0) + 0.1)
        r = x - np.nanmedian(x, axis=0, keepdims=True)
        rs = np.sort(r, axis=1)
        t.loc[idx, 'trim'] = np.nanmean(rs[:, 4:12], axis=1)
        t.loc[idx, 'tmed'] = np.nanmedian(r, axis=1)

    # pairs
    rows = []
    for item, g in t.groupby('item'):
        g = g.reset_index(drop=True)
        iso = float(np.median(g.iso))
        for i in range(len(g)):
            for j in range(i + 1, len(g)):
                du = g.u_log2[i] - g.u_log2[j]
                if abs(du) <= 0.28:
                    continue
                sharper_i = du < 0
                rec = dict(item=item, iso=iso)
                for k in ('full', 'salient', 'trim', 'tmed'):
                    a, b = g[k][i], g[k][j]
                    rec[k] = (
                        0.5 if (not np.isfinite(a) or not np.isfinite(b) or a == b) else float((a > b) == sharper_i)
                    )
                rows.append(rec)
    P = pd.DataFrame(rows)
    band = np.where(P.iso < 1600, '<1600', np.where(P.iso < 6400, '1600-5000', '>=6400'))
    P['band'] = band
    rng = np.random.default_rng(7)
    for bname in ('all', '<1600', '1600-5000', '>=6400'):
        Q = P if bname == 'all' else P[P.band == bname]
        items = Q.item.unique()
        by = {it: Q[Q.item == it] for it in items}
        line = '%-10s bursts %2d pairs %4d  full %.3f' % (bname, len(items), len(Q), Q.full.mean())
        for k in ('salient', 'trim', 'tmed'):
            d = []
            for _ in range(2000):
                s = rng.choice(items, len(items))
                D = pd.concat([by[x] for x in s])
                d.append(D[k].mean() - D.full.mean())
            lo, hi = np.percentile(d, [2.5, 97.5])
            line += ' | %s %.3f (%+.3f [%+.3f, %+.3f])' % (k, Q[k].mean(), Q[k].mean() - Q.full.mean(), lo, hi)
        print(line, flush=True)


if __name__ == '__main__':
    main()
