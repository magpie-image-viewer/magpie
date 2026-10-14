# PROTOTYPE, not runtime code.
"""Dual Pixel RAW lit frames (2026-10-15 captures, ISO 25600, mechanical, lossless): shot-noise slope a by frame-pair
photon transfer (`tile_pairs` of `2026-10-15-aperture-ab3.py`: row-normalised difference of two consecutive frames of
one cell, 128-px tiles, G1 and G2).

Two estimates per pair:
- 'a_b': (var(diff) - b1 - k^2 b2) / (m1 + k^2 m2) per tile, with b = strip b x the image/strip factor measured on
  the same session's cap-on frames (DPRAW Off: argument 2; DPRAW On: argument 3). Labels "E Off" are DPRAW Off.
- 'a_slope': the slope of var(diff)/(1 + k^2) against m over tiles in an m window (b-free; it absorbs any a(m) rise).
Usage: python 2026-10-15-gemini5-dpraw.py <cr3 folder> <img/strip factor, DPRAW Off> <img/strip factor, DPRAW On>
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

# (label, frame 1, frame 2): consecutive frames of one cell
PAIRS = [
    ("C f/1.4 1/8000", 8311, 8313),
    ("C f/1.4 1/8000", 8315, 8317),
    ("C f/4 1/8000", 8312, 8314),
    ("C f/4 1/8000", 8316, 8318),
    ("D f/1.4 1/6400", 8326, 8327),
    ("D f/1.4 1/6400", 8321, 8328),
    ("D f/4 1/800", 8322, 8323),
    ("D f/4 1/800", 8324, 8325),
    # reshoot, DPRAW Off, same lamp (dimmer by about 2x)
    ("E Off f/4 1/800", 8329, 8330),
    ("E Off f/4 1/800", 8331, 8332),
    ("E Off f/1.4 1/6400", 8333, 8334),
    ("E Off f/1.4 1/6400", 8335, 8336),
    ("E Off f/4 1/250", 8337, 8338),
]


def main():
    folder, f_off, f_on = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
    cache = {}

    def get(n):
        if n not in cache:
            cache[n] = AB3.planes(os.path.join(folder, f"R52_{n}.CR3"))
        return cache[n]

    rows = []
    for label, n1, n2 in PAIRS:
        A, B = get(n1), get(n2)
        factor = f_off if " Off " in label else f_on
        for g in ("G1", "G2"):
            t = AB3.tile_pairs(A[g], B[g], factor * A["b_" + g], factor * B["b_" + g])
            t["label"], t["pair"], t["plane"] = label, f"{n1}-{n2}", g
            t["b_strip"] = A["b_" + g]
            rows.append(t)
    T = pd.concat(rows)
    T.to_csv(os.path.join(os.environ.get("OUT", "."), "dpraw_tiles.csv"), index=False)
    for lo, hi in ((450, 650), (900, 1300), (1300, 2000), (1500, 1800), (2000, 4000)):
        S = T[(T.m > lo) & (T.m < hi)]
        print(f"m window {lo}-{hi}")
        for label, g in S.groupby("label"):
            slope = np.polyfit(g.m, g.y, 1)[0] if g.m.max() - g.m.min() > 200 else np.nan
            print(
                f"  {label:16s} tiles {len(g):4d} m {g.m.median():7.0f} a_b {g.a.median():6.2f}"
                f"  a_slope {slope:6.2f}  strip b {g.b_strip.median():7.0f}"
            )


if __name__ == "__main__":
    main()
