# THROWAWAY spike code (Noise Ceiling / overnoise spike, 2026-10-14). Not runtime. numpy and pandas only.
"""Step 4 of the overnoise spike: the HUMAN sets (G, the 854 graded frames; N, the near-miss set with the user's grades) have
only a few frames above the Noise Ceiling. This lists them with the user's grade, today's level and the V1 / V2 P(sharp), from
the af_field run of the No-Edge Rule spike ($MAGPIE_DATA/_scratch/noedge/spike-1014/af, links.csv; the frames of that run are
the runtime's own rows). Reads the graded copy merged_v2.csv and noise_bands.json; no live ratings file. Output: human.md.

Run: MAGPIE_DATA=... python 04_human.py
"""

import importlib
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
T1 = importlib.import_module("01_table")
N, merged = T1.N, T1.merged
DATA = os.environ["MAGPIE_DATA"]
SP = os.path.join(DATA, "_scratch", "noedge", "spike-1014")
G854 = os.path.join(DATA, "_scratch", "rawnoise", "merged854", "merged_v2.csv")
NEAR = os.path.join(HERE, "..", "testsets", "noise_bands.json")


def main():
    fo = pd.read_csv(os.path.join(SP, "af", "frames.csv"), low_memory=False)
    recs = fo.to_dict("records")
    key = {(str(r["dir"]), str(r["file"])): i for i, r in enumerate(recs)}
    lk = pd.read_csv(os.path.join(SP, "links.csv"))
    lk["i"] = [key.get((os.path.basename(os.path.dirname(p)), os.path.basename(p)), -1) for p in lk["link"]]
    g = pd.read_csv(G854, low_memory=False)
    grade = {}
    for _, r in g.iterrows():
        grade[("G", T1_rk(r["path"]))] = r["grade"]
    for b in json.load(open(NEAR))["near_miss"]["bursts"]:
        for f in b["frames"]:
            if f.get("user_grade"):
                grade[("N", T1_rk(f["path"]))] = f["user_grade"]
    out = [
        "# Human sets: frames above the Noise Ceiling (C = %.2f) or with level overnoise" % T1.CEIL,
        "",
        "Grades are the USER's (human). Rows: set, grade, ISO, sigma, today's level, today's p, V1 p (floor fill, Ln held), V2 p (Ln unclipped).",
        "",
        "| set | grade | ISO | sigma | level today | p today | V1 p | V2 p |",
        "|---|---|---|---|---|---|---|---|",
    ]
    n = 0
    for _, r in lk.iterrows():
        if r["i"] < 0:
            continue
        rec = recs[int(r["i"])]
        sg = merged._num(rec.get("rb_noise_sigma"))
        if not (rec.get("level") == "overnoise" or (sg is not None and sg > T1.CEIL)):
            continue
        kind, f, rgd = N.inputs_of(rec)
        p1 = p2 = np.nan
        if f is not None and sg is not None:
            p1 = (
                T1.p_of(f, rgd, sg, T1.HI, kind == "overnoise")
                if kind == "overnoise"
                else T1.p_of(f, rgd, sg, T1.HI, False)
            )
            p2 = T1.p_of(f, rgd, sg, 1e9, kind == "overnoise")
        p0 = merged._num(rec.get("mg_p"))
        out.append(
            "| %s | %s | %s | %.1f | %s | %s | %.2f | %.2f |"
            % (
                r["set"],
                grade.get((r["set"], r["relkey"]), "?"),
                int(rec["iso"]),
                sg,
                rec.get("level"),
                "-" if p0 is None else "%.2f" % p0,
                p1,
                p2,
            )
        )
        n += 1
    out.append("")
    out.append("%d frames." % n)
    open(os.path.join(T1.OUT, "human.md"), "w").write("\n".join(out) + "\n")
    print("\n".join(out))


def T1_rk(path):
    """'park1/100EOSR5/R52_0001.CR3' from any raw layout (as 01_links.py)"""
    p = path.replace("\\", "/")
    for tag in ("/shoots/", "shoots/", "/r52-raws/"):
        if tag in p:
            p = p.split(tag, 1)[1]
            break
    return p.lstrip("/")


if __name__ == "__main__":
    main()
