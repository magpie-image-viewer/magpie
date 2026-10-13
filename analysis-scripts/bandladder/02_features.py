# THROWAWAY spike code (Band Ladder / Band Shape, 2026-10-14). Not runtime. numpy only.
"""Feature step of the Band Ladder spike: from the zone cache of 01_extract.py (green planes of the fixed AF-box window)
compute the band features of the 288 px and the 576 px zone of every frame (bl_lib.zone_features) and the noise
calibration on synthetic white noise (bl_lib.calibrate). Writes $MAGPIE_DATA/_scratch/bandladder/af_features.csv (one
row per frame and zone: E0..E4, mloc, m, vs, sat) and calibration.json (g and the relative sd of E_k per zone).

Run: python 02_features.py   (env MAGPIE_DATA; BL_WORKERS default 6)
"""

import glob
import json
import os
import sys
from multiprocessing import Pool

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bl_lib as B  # noqa: E402

OUT = os.path.join(os.environ["MAGPIE_DATA"], "_scratch", "bandladder")
WORKERS = int(os.environ.get("BL_WORKERS", "6"))
WIN_PL = 416  # plane px of the cached window


def one(f):
    z = np.load(f)
    g1 = z["g1"].astype(np.float64) - float(z["black"])
    g2 = z["g2"].astype(np.float64) - float(z["black"])
    delta = tuple(float(v) for v in z["delta"])
    white = float(z["white"])
    card = os.path.basename(os.path.dirname(f))
    stem = os.path.splitext(os.path.basename(f))[0]
    rows = []
    for zone in B.ZONES:
        n = zone // 2 + 2 * B.MARGIN_PL
        o = (WIN_PL - n) // 2
        a1, a2 = g1[o : o + n, o : o + n], g2[o : o + n, o : o + n]
        ft = B.zone_features(a1, a2, delta, zone // 2)
        c = B.MARGIN_PL + o
        raw1 = z["g1"][o + B.MARGIN_PL : o + B.MARGIN_PL + zone // 2, o + B.MARGIN_PL : o + B.MARGIN_PL + zone // 2]
        rows.append([card, stem, zone, *ft["E"], ft["mloc"], ft["m"], ft["vs"], float(np.mean(raw1 >= white - 64))])
    return rows


def main():
    files = sorted(glob.glob(os.path.join(OUT, "zones", "*", "*.npz")))
    print("zone files", len(files), flush=True)
    with Pool(WORKERS) as pool:
        res = pool.map(one, files, chunksize=8)
    rows = [r for rr in res for r in rr]
    cols = ["card", "stem", "zone"] + ["E%d" % k for k in range(B.NOCT)] + ["mloc", "m", "vs", "sat"]
    pd.DataFrame(rows, columns=cols).to_csv(os.path.join(OUT, "af_features.csv"), index=False)
    cal = B.calibrate(draws=300)
    js = {str(z): dict(g=list(map(float, g)), relsd=list(map(float, r))) for z, (g, r) in cal.items()}
    js["analytic_gain"] = list(map(float, B.GAIN))
    with open(os.path.join(OUT, "calibration.json"), "w") as fh:
        json.dump(js, fh, indent=1)
    print(
        "rows",
        len(rows),
        "calibration",
        {z: (np.round(g / B.GAIN, 3).tolist(), np.round(r, 4).tolist()) for z, (g, r) in cal.items()},
    )


if __name__ == "__main__":
    main()
