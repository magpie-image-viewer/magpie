# THROWAWAY spike code (Noise Ceiling / overnoise spike, 2026-10-14). Not runtime. numpy and pandas only.
"""Step 1 of the overnoise spike: one row per labelled ladder frame with the levels and P(sharp) of the variants.

Inputs: an af_field output folder (frames.csv, merged11u runtime) and the PHYSICAL labels of the focus-stack ladders
(ladders/labels.csv of 01_labels.py in analysis-scripts/ladders: blur-disc diameter |c| from the lens focus distance; agent
labels, not the user's ratings). Output: table_<card>.csv in $MAGPIE_DATA/_scratch/overnoise/.

Variants for the frames above the Noise Ceiling (rb_noise_sigma > merged.noise_max(), 8.94 in merged11):
  V0   today: a frame with no edge tile is overnoise (no p); a frame with a p keeps its level, Ln held at hi
  V1   overnoise frames get fa_tile75 = 0.0859 (the fit minimum, A_min of notes/2026-10-14-noedge-removal-spike.md), Ln held at hi
  V2   as V1, and Ln unclipped above hi for every frame above the ceiling (the noise interaction is extrapolated)
  V3_X the ceiling raised to a noise sigma X: below X as V2, above X as V0 with Ln clipped at log2(X / s0)
The Registered Green Detail logit offset of the row (mg_rank vs mg_rank_base, or mg_p vs mg_p_base) is added as the runtime does.
The p of a variant is merged.logit's form with Ln replaced; a check column compares it with mg_p on the frames that have one.

Run: MAGPIE_DATA=... python 01_table.py <card dir> <name>     (card dir holds field-out/ and ladders/labels.csv)
"""

import math
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(HERE, "..", "noedge"))
import noedge_lib as N  # noqa: E402
from field import merged  # noqa: E402

DATA = os.environ["MAGPIE_DATA"]
OUT = os.path.join(DATA, "_scratch", "overnoise")
CEIL = merged.noise_max()
FLOOR_TILE = 0.0859  # A_min of the No-Edge Rule spike
X_LIST = (11.0, 13.4, 17.9, 26.8)  # raised ceilings (noise sigma, 8-bit Scoring Tone units); 1e9 is V2
S0, LO, HI = merged.MAIN["s0"], merged.MAIN["lo"], merged.MAIN["hi"]


def sigmoid(x):
    return 1.0 / (1.0 + math.exp(-max(-40.0, min(40.0, x))))


def logit_ln(f, ln):
    """the main model's logit for the feature dict f with the noise term ln given (no clipping here)"""
    s = merged.MAIN["bias"] + merged.MAIN["w_noise"] * ln
    for k, w, wl, med, mu, sd in merged.MAIN["terms"]:
        s += (w + wl * ln) * merged._z(f.get(k), med, mu, sd)
    return s


def p_of(f, rgd, sigma, hi_clip, floor):
    """P(sharp) of inputs f at noise sigma with Ln clipped to [LO, hi_clip]; floor: fa_tile75 fill for a missing tile"""
    g = dict(f)
    if floor and merged._num(g.get("fa_tile75")) is None:
        g["fa_tile75"] = FLOOR_TILE
    ln = min(hi_clip, max(LO, math.log2(max(sigma, 1e-6) / S0)))
    return sigmoid(logit_ln(g, ln) + rgd)


def lvl(p, keep):
    """level of p; keep: the level to keep when it is not a p level (wrongpart, nodata)"""
    return keep if keep in ("wrongpart", "nodata") else merged.level(p, merged.LEVELS)


def main():
    card, name = sys.argv[1], sys.argv[2]
    fo = pd.read_csv(os.path.join(card, "field-out", "frames.csv"), low_memory=False)
    lab = pd.read_csv(os.path.join(card, "ladders", "labels.csv"))
    lab["file"] = lab["path"].map(os.path.basename)
    lab["dir"] = lab["path"].map(os.path.dirname)
    recs = fo.to_dict("records")
    key = {(str(r["dir"]), str(r["file"])): i for i, r in enumerate(recs)}
    lab["i"] = [key.get((d, f), key.get((os.path.basename(d), f), -1)) for d, f in zip(lab["dir"], lab["file"])]
    lab = lab[(lab["i"] >= 0) & lab["c_px_signed"].notna()].copy()
    rows, chk = [], []
    for _, lr in lab.iterrows():
        r = recs[int(lr["i"])]
        kind, f, rgd = N.inputs_of(r)
        sg = merged._num(r.get("rb_noise_sigma"))
        lv0 = r.get("level")
        p0 = merged._num(r.get("mg_p"))
        pb = merged._num(r.get("mg_p_base"))
        if kind == "ok" and p0 is not None and pb is not None and 0 < p0 < 1 and 0 < pb < 1:
            rgd = math.log(p0 / (1 - p0)) - math.log(
                pb / (1 - pb)
            )  # the Registered Green Detail offset of a scored frame
        rk0 = merged._num(r.get("mg_rank"))
        row = dict(
            card=name,
            path=lr["path"],
            stack=name + "_%d" % int(lr["stack"]),
            scene=int(lr["scene"]),
            iso=float(lr["iso"]),
            fnum=float(lr["fnum"]),
            c=abs(float(lr["c_px_signed"])),
            sigma=np.nan if sg is None else sg,
            kind=kind,
            level0=lv0,
            p0=np.nan if p0 is None else p0,
            rank0=np.nan if rk0 is None else rk0,
            gd_z=merged._num(r.get("gd_z")),
            box_std=merged._num(r.get("box_std")),
            raw_ew_share=merged._num(r.get("raw_ew_share")),
        )
        for k in ("gd_z", "box_std", "raw_ew_share"):
            row[k] = np.nan if row[k] is None else row[k]
        above = sg is not None and sg > CEIL
        have = f is not None and sg is not None and kind in ("ok", "overnoise", "noedge")
        # reproduction check of the p formula on frames that have an mg_p
        if kind == "ok" and have and p0 is not None and merged.which(f) == "main":
            chk.append(abs(p_of(f, rgd, sg, HI, False) - p0))
        # V1 / V2 / V3
        for tag, hi_clip, who in (("1", HI, "ov"), ("2", 1e9, "all")):
            p, lv = row["p0"], lv0
            if above and have and kind == "overnoise":
                p = p_of(f, rgd, sg, hi_clip, True)
                lv = lvl(p, lv0)
            elif above and have and kind == "ok" and who == "all" and merged.which(f) == "main":
                p = p_of(f, rgd, sg, hi_clip, False)
                lv = lvl(p, lv0)
            row["p" + tag], row["level" + tag] = p, lv
            row["rank" + tag] = p if np.isfinite(p) else row["rank0"]
        for X in X_LIST:
            hiX = math.log2(X / S0)
            p, lv = row["p0"], lv0
            if above and have and kind == "overnoise" and sg <= X:
                p = p_of(f, rgd, sg, hiX, True)
                lv = lvl(p, lv0)
            elif above and have and kind == "ok" and merged.which(f) == "main":
                p = p_of(f, rgd, sg, hiX, False)
                lv = lvl(p, lv0)
            row["levelX%g" % X] = lv
            row["pX%g" % X] = p
        rows.append(row)
    T = pd.DataFrame(rows)
    os.makedirs(OUT, exist_ok=True)
    T.to_csv(os.path.join(OUT, "table_%s.csv" % name), index=False)
    chk = np.array(chk)
    print("card %s: labelled frames %d, stacks %d" % (name, len(T), T["stack"].nunique()))
    print("p formula vs mg_p on %d ok frames: max abs diff %.2e" % (len(chk), chk.max() if len(chk) else float("nan")))
    print(
        "above the ceiling (%.2f): %d frames; kinds %s"
        % (CEIL, int((T["sigma"] > CEIL).sum()), T[T["sigma"] > CEIL]["kind"].value_counts().to_dict())
    )


if __name__ == "__main__":
    main()
