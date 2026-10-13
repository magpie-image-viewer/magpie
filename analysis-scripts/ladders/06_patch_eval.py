# THROWAWAY spike code (virtual AF boxes on the f/4 ladders, 2026-10-14). Not runtime. numpy and pandas only.
"""Phase 2, step C: evaluate the RAW Box readings of the virtual AF boxes (patch_rows.csv of 05_patch_measure.py).

All labels are PHYSICAL blur discs |c| (agent-made, not human ratings): c of a (patch, frame) is the blur disc of the
frame's smoothed lens distance against the patch's own distance. Two ways to get the patch distance:
- primary: the peak of the JPEG band-pass energy of the patch over the lens distance (04_patch_select.py; no reading
  that is evaluated here enters it);
- reverse (circularity check): the peak of a RAW reading of the same patch (RAW Edge Width core share, robust z of the
  curve of the stacks with ISO <= LOW_ISO, clear peak z >= REV_Z), then the same blur disc maths; the evaluated readings
  are mg_p / level and the JPEG band-pass energy (jpg_bp) of the patch.
Patch classes: edge when the structure-tensor coherence of the best-focus JPEG patch is >= 0.5 (04_patch_select.py),
else texture; texture patches split by terciles of the best-focus JPEG grey std (contrast). Groups are also split by ISO
band. Per group: level shares per |c| bin, noedge rate under 3 px, pair accuracy (pacc, pairs of one patch in one stack
with |dlog2 c| > 0.28; NaN is the lowest) for all pairs and for pairs with both |c| < 6 px, bootstrap 95 % CI over
stacks (the per-stack value is the mean over the patch series of the stack), and the No-Edge fill variants.

Output: LADDERS_OUT/patch_results.md. Run: python 06_patch_eval.py (env as 04_patch_select.py).
"""

import csv
import importlib.util
import os
import sys

import warnings

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "noedge"))
import ladders_lib as L  # noqa: E402
import noedge_lib as N  # noqa: E402

spec = importlib.util.spec_from_file_location("m02", os.path.join(HERE, "02_metrics.py"))
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)

warnings.filterwarnings("ignore", category=RuntimeWarning)  # inf - inf in pair_correct, handled there
LOW_ISO = 800
REV_Z = 6.0  # clear peak of the reverse reading, robust z units
READ = ["mg_p", "raw_ew_x", "raw_ew_core", "raw_ew_share", "raw_ms", "raw_a"]
CB = [(0, 1.5), (1.5, 3), (3, 6), (6, 12), (12, 1e9)]
BANDS = [("ISO<1600", 0, 1600), ("ISO>=6400", 6400, 10**9)]
LEVELS = ("sharp", "likely", "unsure", "noedge", "overnoise")
LINES = []


def out(s=""):
    print(s)
    LINES.append(s)


def pc(x):
    return "n/a" if not np.isfinite(x) else "%.1f %%" % (100 * x)


def series(df):
    """list of (patch, stack, frame index array) per patch series sorted by frame index"""
    d = df.sort_values(["pid", "stack", "idx"])
    return [(k, g.index.values) for k, g in d.groupby(["pid", "stack"], sort=False)]


def pacc(df, col, ser, both6=False):
    """(mean, lo, hi, n stacks) of pair accuracy of reading col over the patch series ser (list of index arrays)"""
    per = {}
    cv, xv = df["c"].to_numpy(float), df[col].to_numpy(float)
    for (pid, st), ix in ser:
        a, x = cv[ix], xv[ix]
        i, j, _ = M.pair_idx(a)
        if both6:
            m = (a[i] < 6) & (a[j] < 6)
            i, j = i[m], j[m]
        if len(i) == 0:
            continue
        per.setdefault(st, []).append(M.pair_correct(x, a, i, j).mean())
    st = list(per)
    return M.boot([np.mean(per[s]) for s in st], st, "stack")


def shares(d):
    for lo, hi in CB:
        s = d[(d["c"] >= lo) & (d["c"] < hi)]
        if len(s):
            out(
                "  - |c| %g-%g px (n %d): %s"
                % (lo, hi, len(s), ", ".join("%s %.0f %%" % (lv, 100 * (s["level"] == lv).mean()) for lv in LEVELS))
            )


def variants(d):
    ne = d[d["level"] == "noedge"]
    ok = d[d["level"].isin(["sharp", "likely", "unsure"])]

    def rate(s, col, lo, hi):
        s = s[(s["c"] >= lo) & (s["c"] < hi)][col]
        if len(s) == 0:
            return 0, np.nan, np.nan
        return len(s), ((s == "sharp") | (s == "likely")).mean(), (s == "sharp").mean()

    n3, r3, rs3 = rate(ok, "level", 0, 3)
    n6, f6, fs6 = rate(ok, "level", 6, 1e9)
    out(
        "  - today's scored frames: recovery %s (%s) n %d, false sharp %s (%s) n %d"
        % (pc(r3), pc(rs3), n3, pc(f6), pc(fs6), n6)
    )
    for v in ("A_min", "B_med", "C_drop"):
        n3, r3, rs3 = rate(ne, v, 0, 3)
        n6, f6, fs6 = rate(ne, v, 6, 1e9)
        out(
            "  - %s on noedge frames: recovery %s (%s) n %d, false sharp %s (%s) n %d"
            % (v, pc(r3), pc(rs3), n3, pc(f6), pc(fs6), n6)
        )


def report(df, title, cols=("mg_p", "raw_ew_x", "raw_ew_core", "raw_ew_share"), full=True):
    df = df.reset_index(drop=True)
    ser_all = series(df)
    out("")
    out("### %s: patches %d, patch-frames %d, stacks %d" % (title, df["pid"].nunique(), len(df), df["stack"].nunique()))
    if not len(df):
        return
    if full:
        shares(df)
        s3 = df[df["c"] < 3]
        out("  - noedge rate under 3 px: %s (n %d)" % (pc((s3["level"] == "noedge").mean()), len(s3)))
        variants(df)
    for c in cols:
        a = pacc(df, c, ser_all)
        b = pacc(df, c, ser_all, True)
        out("  - pacc %s: all %s | both <6 px %s" % (c, M.fmt(a) if len(df) else "n/a", M.fmt(b)))


def reverse_c(df, lab, pat):
    """frame table with c_rev from the RAW-reading peak (rev patch distance) and jpg_bp (JPEG band-pass energy of the patch)"""
    r0 = pd.read_csv(os.path.join(L.IN_DIR, "frames.csv"), nrows=1).iloc[0]
    pitch = float(r0["sensor_diag"]) / np.hypot(float(r0["img_w"]), float(r0["img_h"]))
    z = np.load(os.path.join(L.OUT_DIR, "patch_energy.npz"))
    E, paths = z["E"], list(z["paths"])
    pidx = {p: i for i, p in enumerate(paths)}
    labd = lab.set_index("path")
    rows = []
    for pid, g in df.groupby("pid"):
        p = pat[pat["pid"] == pid].iloc[0]
        cy, cx, k = int(p["y0"] // 144), int(p["x0"] // 144), int((p["x1"] - p["x0"]) // 144)
        ds = []
        for st, gs in g.groupby("stack"):
            if gs["iso"].iloc[0] > LOW_ISO:
                continue
            gs = gs.sort_values("idx")
            fd = labd.loc[gs["path"], "d_f_smooth_mm"].values.astype(float)
            v = gs["raw_ew_core"].values.astype(float)
            v = np.where(np.isfinite(v), v, np.nanmedian(v) if np.isfinite(v).any() else 0.0)
            med = np.median(v)
            sd = 1.4826 * np.median(np.abs(v - med)) + 1e-9
            d, kf, pk, iso = L.peak_focus(fd, (v - med) / sd, REV_Z, 0.2)
            if iso and 3 <= kf < len(fd) - 3:
                ds.append(d)
        if not ds or np.ptp(ds) > 1.5:
            continue
        d0 = float(np.median(ds))
        g = g.copy()
        g["c"] = np.abs(
            L.blur_disc_px(
                labd.loc[g["path"], "d_f_smooth_mm"].to_numpy(float),
                d0,
                labd.loc[g["path"], "fl_mm"].to_numpy(float),
                g["fnum"].to_numpy(float),
                pitch,
            )
        )
        g["jpg_bp"] = [float(E[pidx[q], cy : cy + k, cx : cx + k].mean()) for q in g["path"]]
        rows.append(g)
    return pd.concat(rows, ignore_index=True)


def main():
    df = pd.read_csv(os.path.join(L.OUT_DIR, "patch_rows.csv"), low_memory=False)
    lab = pd.read_csv(os.path.join(L.OUT_DIR, "labels.csv"))
    pat = pd.read_csv(os.path.join(L.OUT_DIR, "patches.csv"))
    for v in N.VARIANTS:
        df[v] = df[v].fillna("")
    q1, q2 = np.percentile(pat["contrast"], [33.3, 66.7])
    out("# f/4 ladders, virtual AF boxes (PHYSICAL labels, agent-made, not human ratings)")
    out("")
    out("Patches kept %d (small %d, large %d) in scenes %s; patch-frames %d; contrast terciles of JPEG grey std at %.1f and %.1f; edge = coherence >= 0.5."
        % (len(pat), (pat["size"] == "small").sum(), (pat["size"] == "large").sum(), sorted(pat["scene"].unique().tolist()), len(df), q1, q2))  # fmt: skip
    out(
        "Peak threshold (04_patch_select.py): score E/floor-1 >= 1.0, median score < 0.2 of the peak, peak >= 3 frames from the sweep ends, border cells excluded, other low-ISO stacks within 1.5 mm."
    )
    out("RAW class counts: " + ", ".join("%s %d" % (k, v) for k, v in pat["cls"].value_counts().items()))
    df["tert"] = np.where(df["contrast"] < q1, "T1 low", np.where(df["contrast"] < q2, "T2 mid", "T3 high"))
    df["klass"] = np.where(df["cls"] == "edge", "edge", "texture " + df["tert"])
    out("")
    out("## Frames per |c| bin (patch-frames, primary labels)")
    for lo, hi in CB:
        out("- %g-%g px: %d" % (lo, hi, ((df["c"] >= lo) & (df["c"] < hi)).sum()))
    out("")
    out("## Primary labels (patch distance from the JPEG band-pass peak)")
    report(df, "all patches")
    for bn, lo, hi in BANDS:
        report(df[(df["iso"] >= lo) & (df["iso"] < hi)], "all patches, " + bn)
    for k in ["edge", "texture T1 low", "texture T2 mid", "texture T3 high"]:
        report(df[df["klass"] == k], "class " + k)
        for bn, lo, hi in BANDS:
            report(df[(df["klass"] == k) & (df["iso"] >= lo) & (df["iso"] < hi)], "class %s, %s" % (k, bn))
    out("")
    out("## Per scene (primary labels)")
    for sc in sorted(df["scene"].unique()):
        report(df[df["scene"] == sc], "scene %d" % sc, cols=("mg_p", "raw_ew_core"))
    out("")
    out(
        "## Reverse labels (patch distance from the RAW Edge Width core share peak; JPEG band-pass energy jpg_bp evaluated)"
    )
    rv = reverse_c(df, lab, pat)
    report(rv, "all patches, reverse", cols=("mg_p", "raw_ew_x", "raw_ew_core", "jpg_bp"))
    for bn, lo, hi in BANDS:
        report(rv[(rv["iso"] >= lo) & (rv["iso"] < hi)], "reverse, " + bn, cols=("mg_p", "jpg_bp"))
    # the JPEG band-pass energy against the primary labels is circular by construction: shown as the control
    z = np.load(os.path.join(L.OUT_DIR, "patch_energy.npz"))
    Eall = z["E"]
    pidx = {p: i for i, p in enumerate(list(z["paths"]))}
    pm = pat.set_index("pid")
    df["jpg_bp"] = [
        float(Eall[pidx[p], int(pm.at[i, "y0"] // 144) : int(pm.at[i, "y0"] // 144) + int((pm.at[i, "x1"] - pm.at[i, "x0"]) // 144),
                     int(pm.at[i, "x0"] // 144) : int(pm.at[i, "x0"] // 144) + int((pm.at[i, "x1"] - pm.at[i, "x0"]) // 144)].mean())
        for p, i in zip(df["path"], df["pid"])
    ]  # fmt: skip
    out("")
    out("## Control: JPEG band-pass energy against the primary labels (circular by construction)")
    report(df, "all patches, jpg_bp", cols=("jpg_bp", "mg_p"), full=False)
    with open(os.path.join(L.OUT_DIR, "patch_results.md"), "w") as fh:
        fh.write("\n".join(LINES) + "\n")
    _ = csv


if __name__ == "__main__":
    main()
