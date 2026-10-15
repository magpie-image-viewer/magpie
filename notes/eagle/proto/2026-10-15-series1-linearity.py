# PROTOTYPE, not runtime code.
"""Series 1 (2026-10-15, R52_8350..8400; R5 Mark II, ISO 6400, f/4, mechanical, lossless, DPRAW Off, lit flat).
Pass A: 8350-8361, 1/250-1/500, 3 frames per speed. Pass B: 8362-8400, 1/250-1/4000 in third stops, 3 per speed.
Physical data, no labels.

Questions (Gemini round 5, problem 6; review 5):
1. Linearity of the mean: slope gamma of ln m against ln t (nominal shutter time). Gemini's superlinear-ramp model
   needs gamma = 1.042 (a rises +2.8 % per doubling of m). Kill it if gamma = 1.000 +- 0.003.
2. a(m) by frame-pair photon transfer (row-normalised difference, 128-px tiles, G1 and G2, `aperture-ab3.tile_pairs`),
   image b = strip b x FACTOR. Is a flat in m over 16x?
3. Which way does a depend on m: across exposure at a fixed tile (texture and vignetting fixed), or across tiles
   inside one exposure (shutter fixed)? A superlinear response predicts the same slope both ways. Scene residue from a
   sub-pixel shift predicts a term in texture x m: regress a on ln m and on the tile's relative texture power.
Usage: python 2026-10-15-series1-linearity.py <cr3 folder> [factor]; writes series1_frames.csv, series1_tiles.csv to $OUT.
"""

import importlib.util
import os
import subprocess
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "..")))
spec = importlib.util.spec_from_file_location("ab3", os.path.join(HERE, "2026-10-15-aperture-ab3.py"))
AB3 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(AB3)

# Frame range and the last frame of pass A from the environment (defaults: series 1). Series 2 (R52_8401..8433,
# 1/40-1/4 s, one pass): SERIES="8401 8433 8400" TAG=series2.
_first, _last, _last_a = (int(x) for x in os.environ.get("SERIES", "8350 8400 8361").split())
FRAMES = range(_first, _last + 1)
TAG = os.environ.get("TAG", "series1")
EXIFTOOL = os.path.join(HERE, "..", "..", "..", "..", "exiftool", "exiftool")


def exif(folder):
    out = subprocess.run(
        [EXIFTOOL, "-q", "-T", "-FileName", "-ExposureTime", "-ISO", "-FNumber"]
        + [os.path.join(folder, f"R52_{n}.CR3") for n in FRAMES],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    rows = []
    for line in out.strip().splitlines():
        f, t, iso, fn = line.split("\t")
        num, den = (t.split("/") + ["1"])[:2]
        rows.append(dict(n=int(f[4:8]), t=float(num) / float(den), iso=int(iso), fnum=float(fn)))
    d = pd.DataFrame(rows).sort_values("n")
    d["pass_"] = np.where(d.n <= _last_a, "A", "B")
    return d


def central(a):
    h, w = a.shape
    return a[h // 4 : 3 * h // 4, w // 4 : 3 * w // 4]


def texture(A, B):
    """Per tile relative texture power of the pair mean: (var of the 4-neighbour high-pass of (A+B)/2 minus its noise
    share) / m^2. The noise share is estimated from the same high-pass of (A-B)/2, which has the same noise and no
    scene."""
    s, d = 0.5 * (A + B), 0.5 * (A - B)

    def hp(x):
        return x[1:-1, 1:-1] - 0.25 * (x[:-2, 1:-1] + x[2:, 1:-1] + x[1:-1, :-2] + x[1:-1, 2:])

    hs, hd = hp(s), hp(d)
    T = AB3.TILE
    out = []
    for i in range(A.shape[0] // T):
        for j in range(A.shape[1] // T):
            ys, xs = slice(i * T, (i + 1) * T - 2), slice(j * T, (j + 1) * T - 2)
            m = A[i * T : (i + 1) * T, j * T : (j + 1) * T].mean()
            out.append((hs[ys, xs].var() - hd[ys, xs].var()) / max(m, 1.0) ** 2)
    return np.array(out)


def main():
    folder = sys.argv[1]
    factor = float(sys.argv[2]) if len(sys.argv) > 2 else 0.90
    outdir = os.environ.get("OUT", ".")
    d = exif(folder)
    assert (d.iso == 6400).all() and (d.fnum == 4.0).all(), "unexpected settings"

    frames, tiles = [], []
    cache = {}
    for (ps, t), g in d.groupby(["pass_", "t"]):
        ns = g.n.tolist()
        for n in ns:
            if n not in cache:
                cache[n] = AB3.planes(os.path.join(folder, f"R52_{n}.CR3"))
            P = cache[n]
            G = 0.5 * (P["G1"] + P["G2"])
            rm = central(G).mean(1)
            x = np.arange(len(rm))
            res = rm - np.polyval(np.polyfit(x, rm, 4), x)
            frames.append(
                dict(
                    n=n,
                    pass_=ps,
                    t=t,
                    m=float(central(G).mean()),
                    b=0.5 * (P["b_G1"] + P["b_G2"]),
                    flick=float(res.std() / rm.mean()),
                )
            )
        for n1, n2 in zip(ns[:-1], ns[1:]):  # consecutive pairs inside a speed
            A, B = cache[n1], cache[n2]
            for pl in ("G1", "G2"):
                tp = AB3.tile_pairs(A[pl], B[pl], factor * A["b_" + pl], factor * B["b_" + pl])
                tp["tex"] = texture(A[pl], B[pl])
                tp["pass_"], tp["t"], tp["pair"], tp["plane"] = ps, t, f"{n1}-{n2}", pl
                tiles.append(tp)
        for n in ns:
            cache.pop(n, None)
    F = pd.DataFrame(frames)
    T = pd.concat(tiles, ignore_index=True)
    F.to_csv(os.path.join(outdir, f"{TAG}_frames.csv"), index=False)
    T.to_csv(os.path.join(outdir, f"{TAG}_tiles.csv"), index=False)

    print("== 1. linearity of the mean (central half, G1+G2 mean, black removed)")
    S = (
        F.groupby(["pass_", "t"])
        .agg(m=("m", "median"), sd=("m", "std"), b=("b", "median"), flick=("flick", "median"))
        .reset_index()
    )
    print(S.to_string(index=False))
    for ps, s in S.groupby("pass_"):
        lt, lm = np.log(s.t), np.log(s.m)
        p1 = np.polyfit(lt, lm, 1)
        p2 = np.polyfit(lt, lm, 2) if len(s) > 3 else [np.nan] * 3
        res = lm - np.polyval(p1, lt)
        print(
            f"pass {ps}: gamma {p1[0]:.4f}, quadratic term {p2[0]:+.5f}, residual rms {res.std() * 100:.2f} %, speeds {len(s)}"
        )
    a_ = S[S.pass_ == "A"].set_index("t").m
    b_ = S[S.pass_ == "B"].set_index("t").m
    common = a_.index.intersection(b_.index)
    print("pass B / pass A at common speeds:", (b_[common] / a_[common]).round(4).to_dict())

    print("\n== 2. a(m), pass B, all central-half and outer tiles (tile m > 50 DN)")
    B_ = T[(T.pass_ == "B") & (T.m > 50)]
    edges = np.unique(np.round(np.geomspace(B_.m.quantile(0.01), B_.m.quantile(0.99), 10)))
    for lo, hi in zip(edges[:-1], edges[1:]):
        s = B_[(B_.m > lo) & (B_.m < hi)]
        if len(s) > 20:
            print(
                f"  m {lo:6.0f}-{hi:6.0f}: n {len(s):5d} m {s.m.median():7.1f} a {s.a.median():6.3f}  G1 {s[s.plane == 'G1'].a.median():6.3f} G2 {s[s.plane == 'G2'].a.median():6.3f}"
            )
    p = np.polyfit(np.log2(B_.m), np.log(B_.a.clip(1e-3)), 1)
    print(f"  ln a vs log2 m slope: {100 * (np.exp(p[0]) - 1):+.2f} % per doubling (all tiles)")

    print("\n== 3. across exposure at fixed tile vs across tiles inside one exposure, and texture")
    B_ = B_.copy()
    B_["tile"] = B_.ti.astype(str) + "_" + B_.tj.astype(str) + B_.plane
    B_["la"], B_["lm"] = np.log(B_.a.clip(1e-3)), np.log2(B_.m)
    # within tile: demean by tile, slope over exposure
    w = B_.groupby("tile")[["la", "lm"]].transform(lambda x: x - x.mean())
    sl_exp = np.polyfit(w.lm, w.la, 1)[0]
    # within exposure pair: demean by pair and plane, slope over tiles
    w2 = B_.groupby(["pair", "plane"])[["la", "lm"]].transform(lambda x: x - x.mean())
    sl_tile = np.polyfit(w2.lm, w2.la, 1)[0]
    print(f"  across exposure (fixed tile): {100 * (np.exp(sl_exp) - 1):+.2f} % per doubling")
    print(f"  across tiles (fixed pair):    {100 * (np.exp(sl_tile) - 1):+.2f} % per doubling")
    # regression a = a0 (1 + s lm) + k tex m  (scene residue term k tex m), least squares on all pass-B tiles
    X = np.column_stack([np.ones(len(B_)), B_.lm, B_.tex * B_.m])
    coef, *_ = np.linalg.lstsq(X, B_.a, rcond=None)
    print(
        f"  a = {coef[0]:.3f} + {coef[1]:.3f} log2 m + {coef[2]:.3g} tex m;  tex median {B_.tex.median():.3g}, p90 {B_.tex.quantile(0.9):.3g}"
    )
    X2 = np.column_stack([np.ones(len(B_)), B_.lm])
    c2, *_ = np.linalg.lstsq(X2, B_.a, rcond=None)
    print(f"  without the texture term: a = {c2[0]:.3f} + {c2[1]:.3f} log2 m")


if __name__ == "__main__":
    main()
