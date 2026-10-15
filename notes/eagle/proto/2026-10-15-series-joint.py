# PROTOTYPE, not runtime code.
"""Joint linearity fit of the long-exposure sweeps (2026-10-15, R5 Mark II, ISO 6400, f/4, mechanical, lossless, lit
flat; physical data, no labels):
- series 2: R52_8401..8433, 1/4 -> 1/40 s (down), 15 minutes before the others.
- series 3: R52_8434..8466, 1/40 -> 1/4 s (up); series 4: R52_8467..8496, 1/5 -> 1/40 s (down), shot right after.
- cap-on: R52_8497..8499 (1/40 s), R52_8500..8502 (1/4 s): the dark level of the image area at these times.

Model for the central-half mean m of every lit frame (black from the file removed, dark offset delta removed):
    ln(m - delta) = gamma ln t + c_block + d1 (time - t_mid) [+ d2 (time - t_mid)^2]
t is the exact third-stop time 0.25 * 2^(-k/3) s. Series 3 and 4 form one block (one lamp state, up then down), so the
lamp drift d1, d2 and gamma are separable there: the sweep direction reverses while time runs on.
Usage: python 2026-10-15-series-joint.py <cr3 folder>   (needs series2/3/4_frames.csv from
2026-10-15-series1-linearity.py in $OUT)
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
EXIFTOOL = os.path.join(HERE, "..", "..", "..", "..", "exiftool", "exiftool")
K = {
    "1/4": 0,
    "1/5": 1,
    "1/6": 2,
    "1/8": 3,
    "1/10": 4,
    "1/13": 5,
    "1/15": 6,
    "1/20": 7,
    "1/25": 8,
    "1/30": 9,
    "1/40": 10,
}


def clock(folder, ns):
    out = subprocess.run(
        [EXIFTOOL, "-q", "-T", "-FileName", "-ExposureTime", "-SubSecDateTimeOriginal"]
        + [os.path.join(folder, f"R52_{n}.CR3") for n in ns],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    rows = []
    for line in out.strip().splitlines():
        f, t, ts = line.split("\t")
        hms = ts.split(" ")[1][:11]  # HH:MM:SS.ss
        h, m, s = hms.split(":")
        rows.append(dict(n=int(f[4:8]), k=K[t], sec=3600 * int(h) + 60 * int(m) + float(s)))
    return pd.DataFrame(rows)


def central(a):
    h, w = a.shape
    return a[h // 4 : 3 * h // 4, w // 4 : 3 * w // 4]


def fit(df, delta, quad):
    """least squares; returns gamma, its standard error (from residual scatter), residual rms."""
    y = np.log(df.m - delta)
    cols = [np.log(df.t)]
    for b in sorted(df.block.unique()):
        sel = (df.block == b).to_numpy()
        tc = np.where(sel, df.sec - df.sec[sel].mean(), 0.0)
        cols += [sel.astype(float), tc]
        if quad:
            cols.append(tc**2)
    X = np.column_stack(cols)
    c, *_ = np.linalg.lstsq(X, y, rcond=None)
    r = y - X @ c
    dof = len(y) - X.shape[1]
    cov = np.linalg.inv(X.T @ X) * (r @ r) / dof
    return c[0], np.sqrt(cov[0, 0]), r.std(), c


def main():
    folder = sys.argv[1]
    out = os.environ.get("OUT", ".")

    # dark frames: image-area mean above the file black, central half and whole image
    print("== cap-on frames (image mean minus file black, DN)")
    dark = []
    for n in range(8497, 8503):
        P = AB3.planes(os.path.join(folder, f"R52_{n}.CR3"))
        G = 0.5 * (P["G1"] + P["G2"])
        dark.append(
            dict(
                n=n,
                t=0.025 if n < 8500 else 0.25,
                central=central(G).mean(),
                whole=G.mean(),
                b=0.5 * (P["b_G1"] + P["b_G2"]),
            )
        )
    D = pd.DataFrame(dark)
    print(D.round(3).to_string(index=False))
    dk = D.groupby("t").central.mean()
    print("dark offset, central half: 1/40 s %.3f DN, 1/4 s %.3f DN" % (dk[0.025], dk[0.25]))

    F = pd.concat([pd.read_csv(os.path.join(out, f"series{i}_frames.csv")).assign(series=i) for i in (2, 3, 4)])
    C = clock(folder, F.n.tolist())
    F = F.drop(columns="t").merge(C, on="n")
    F["t"] = 0.25 * 2.0 ** (-F.k / 3)
    F["block"] = np.where(F.series == 2, "s2", "s34")
    # dark offset per frame: linear in exposure time between the two cap-on times
    slope = (dk[0.25] - dk[0.025]) / (0.25 - 0.025)
    F["delta"] = dk[0.025] + slope * (F.t - 0.025)
    print("\n== joint fits (gamma, SE, residual rms)")
    for name, sub in (("s3+s4 block", F[F.block == "s34"]), ("s2 alone", F[F.block == "s2"]), ("all", F)):
        for quad in (False, True):
            for dname, dl in (("delta 0", 0.0), ("delta measured", sub.delta)):
                g, se, rms, _ = fit(sub.reset_index(drop=True), dl if np.isscalar(dl) else dl.to_numpy(), quad)
                print(
                    f"  {name:12s} drift {'quadratic' if quad else 'linear   '} {dname:15s}: gamma {g:.4f} +- {se:.4f}, rms {100 * rms:.3f} %"
                )
    # lamp drift per block from the linear fit with measured delta
    g, se, rms, c = fit(F.reset_index(drop=True), F.delta.to_numpy(), False)
    print(
        "\n  drift (all, linear, measured delta): %s"
        % ", ".join(f"{b} {100 * c[2 + 2 * i]:+.3f} %/s" for i, b in enumerate(sorted(F.block.unique())))
    )
    # up vs down at each speed inside block s34 (same speed, ~ symmetric in time)
    s = F[F.block == "s34"].groupby(["k", "series"]).m.mean().unstack()
    print("\n  series 4 / series 3 mean per speed (k = thirds below 1/4 s):", (s[4] / s[3]).round(4).to_dict())
    F.to_csv(os.path.join(out, "series_joint_frames.csv"), index=False)


if __name__ == "__main__":
    main()
