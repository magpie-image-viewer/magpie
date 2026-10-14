# PROTOTYPE, not runtime code.
"""ISO 51200 lit flat (2026-10-15, R52_8343..8349; R5 Mark II, RF 50 f/1.4L, mechanical, lossless, DPRAW Off):
f/1.4 1/6400 vs f/4 1/800 (equal exposure). Decides between the two readings of the aperture gain at 51200:
- U = 5 (gain weaker at 51200): g = 5 / (5 - 0.333) = 1.0714, so a ratio f/1.4 / f/4 about 1.071.
- fixed gain plus post-gain read share: g = 4 / (4 - 0.333) = 1.0909, so a ratio about 1.091.
Both before the 0.8-1.0 ln shortfall of a seen in sessions 3 and 5.

Reuses the pair photon transfer of `2026-10-15-gemini5-dpraw.py` (row-normalised difference of two frames of one
cell, 128-px tiles, G1 and G2) with this capture's pairs, and reports a per m window plus the strip b ratio
f/1.4 / f/4 (strip carries the gain, so strip ratio = g^2 plus any post-gain share).
Usage: python 2026-10-15-gemini5-51200.py <cr3 folder> <img/strip factor> [<img/strip factor 2> ...]
"""

import importlib.util
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "..")))
spec = importlib.util.spec_from_file_location("ab3", os.path.join(HERE, "2026-10-15-aperture-ab3.py"))
AB3 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(AB3)

# (label, frame 1, frame 2); the f/1.4 cell has 3 frames, so 8346-8347 (consecutive) and 8343-8346
PAIRS = [
    ("f/1.4 1/6400", 8346, 8347),
    ("f/1.4 1/6400", 8343, 8346),
    ("f/4 1/800", 8344, 8345),
    ("f/4 1/800", 8348, 8349),
]
F14 = (8343, 8346, 8347)
F4 = (8344, 8345, 8348, 8349)


def main():
    folder = sys.argv[1]
    factors = [float(x) for x in sys.argv[2:]]
    P = {n: AB3.planes(os.path.join(folder, f"R52_{n}.CR3")) for n in F14 + F4}

    # strip b ratio f/1.4 / f/4, G1 and G2 mean, frame medians
    sb = {n: 0.5 * (P[n]["b_G1"] + P[n]["b_G2"]) for n in P}
    s14, s4 = np.median([sb[n] for n in F14]), np.median([sb[n] for n in F4])
    print(f"strip b: f/1.4 {s14:.0f} (n {len(F14)}), f/4 {s4:.0f} (n {len(F4)}), ratio {s14 / s4:.4f}")
    print("  per frame:", {n: round(sb[n]) for n in sorted(sb)})

    for factor in factors:
        rows = []
        for label, n1, n2 in PAIRS:
            A, B = P[n1], P[n2]
            for g in ("G1", "G2"):
                t = AB3.tile_pairs(A[g], B[g], factor * A["b_" + g], factor * B["b_" + g])
                t["label"], t["pair"], t["plane"] = label, f"{n1}-{n2}", g
                rows.append(t)
        T = pd.concat(rows)
        T.to_csv(os.path.join(os.environ.get("OUT", "."), f"tiles51200_f{factor:.3f}.csv"), index=False)
        print(f"\nimage/strip factor {factor:.3f}")
        lo_all, hi_all = T.m.quantile(0.02), T.m.quantile(0.98)
        edges = np.unique(np.round(np.geomspace(max(lo_all, 100), hi_all, 7)))
        for lo, hi in zip(edges[:-1], edges[1:]):
            S = T[(T.m > lo) & (T.m < hi)]
            out = {}
            for label, g in S.groupby("label"):
                out[label] = (len(g), g.m.median(), g.a.median())
            line = f"  m {lo:6.0f}-{hi:6.0f}"
            for label in ("f/1.4 1/6400", "f/4 1/800"):
                if label in out:
                    n, m, a = out[label]
                    line += f" | {label}: n {n:4d} m {m:6.0f} a {a:7.2f}"
            if len(out) == 2:
                line += f" | ratio {out['f/1.4 1/6400'][2] / out['f/4 1/800'][2]:.4f}"
            print(line)
        # pair bootstrap of the ratio in the m window where both cells have most tiles
        print(
            "  overall medians:",
            T.groupby("label").agg(n=("a", "size"), m=("m", "median"), a=("a", "median")).to_dict("index"),
        )


if __name__ == "__main__":
    main()
