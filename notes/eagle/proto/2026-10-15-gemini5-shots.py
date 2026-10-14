# PROTOTYPE, not runtime code.
"""New captures for Gemini round 5 (2026-10-15, R5 Mark II, RF 50 f/1.4L, ISO 25600, all lossless).

Per frame: the dark statistics of `2026-10-15-aperture-ab-measure.py` (strip and image b per plane, dark offset,
banding, comb index) plus the code-histogram comb spectrum of the G1 + G2 image codes (`2026-10-15-aperture-ab3.py`),
with its three strongest peaks above 0.02 cycles per code.
Usage: python 2026-10-15-gemini5-shots.py <cr3 folder> <first num> <last num> <out.csv> [n_workers]
The CR3 folder is read only; nothing is written next to it.
"""

import importlib.util
import multiprocessing as mp
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, REPO)


def load(name, fname):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, fname))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MEAS = load("meas", "2026-10-15-aperture-ab-measure.py")
AB3 = load("ab3", "2026-10-15-aperture-ab3.py")


def comb_peaks(path, n_peaks=3):
    """Three strongest comb peaks (cycles per code) and their power over the median, on G1 + G2 image codes."""
    from field import rawcrop, rawfeat

    inf = rawcrop.info(path)
    cl, ct, cw, ch = inf["crop"]
    m = rawcrop.sensor(path, cl & ~1, ct & ~1, (cl + cw) & ~1, (ct + ch) & ~1)
    offs = rawfeat.plane_offsets(inf["ph"], (cl & ~1, ct & ~1))
    codes = np.concatenate([m[offs[k][0] :: 2, offs[k][1] :: 2].ravel() for k in (1, 2)])
    f, P = AB3.comb_spectrum(codes)
    band = f > 0.02
    Pb = np.where(band, P, 0)
    med = np.median(P[band])
    out = {}
    for i in range(n_peaks):
        k = int(np.argmax(Pb))
        out[f"peak{i}_f"] = float(f[k])
        out[f"peak{i}_snr"] = float(P[k] / med)
        Pb[max(0, k - 20) : k + 20] = 0
    return out


def one(path):
    row = MEAS.measure(path)
    row = {k: v for k, v in row.items() if not k.startswith("tile_")}
    row.update(comb_peaks(path))
    return row


def main():
    folder, first, last, out_csv = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
    nw = int(sys.argv[5]) if len(sys.argv) > 5 else 4
    files = [os.path.join(folder, f"R52_{n}.CR3") for n in range(first, last + 1)]
    files = [p for p in files if os.path.exists(p)]
    with mp.Pool(nw) as pool:
        rows = pool.map(one, files, chunksize=2)
    pd.DataFrame(rows).to_csv(out_csv, index=False)
    print("wrote", len(rows), out_csv)


if __name__ == "__main__":
    main()
