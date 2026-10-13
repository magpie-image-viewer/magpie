# THROWAWAY spike code (No-Edge Rule removal on the f/4 and f/5.6 ladders, 2026-10-14). Not runtime. numpy and pandas only.
"""Step 3 of the f/4 ladders job: the No-Edge fill variants (noedge_lib.py) on the new ladders (card-1014b), on the old
ladders (card-1014) and on both together, with PHYSICAL labels (blur disc |c| from the lens focus distance, agent-made,
not human ratings). The variant constants (fit statistics of fa_tile75, the C_drop refit) come from the same fit rows as
02_analyze.py (the G854 frames of the user's earlier grading, ISO >= 1600, merged11u inputs); the rows come from
$MAGPIE_DATA/_scratch/noedge/spike-1014/af/frames.csv (made by 01_links.py and af_field.py).

Per set and ISO band: recovery (|c| < 3 px noedge frames that become sharp or likely; sharp alone), false sharp (|c| > 6 px
noedge frames that become sharp or likely; sharp alone), with n; the reference is the rate of today's scored frames (kind ok)
on the same bins. Per subject: the noedge rate of the |c| < 3 px frames. Output: results_f4.md in the new ladders folder.

Run: python 03_f4_variants.py   (agent-env.sh sourced, MAGPIE_DATA exported, 01_labels.py run for card-1014b)
"""

import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import noedge_lib as N  # noqa: E402

DATA = N.DATA
SPIKE = N.OUT
G854 = os.path.join(DATA, "_scratch", "rawnoise", "merged854", "merged_v2.csv")
SETS = {  # name -> (card folder)
    "old (13 Oct, f/2)": os.path.join(DATA, "_scratch", "card-1014"),
    "new (14 Oct, f/4 f/5.6)": os.path.join(DATA, "_scratch", "card-1014b"),
}
# subject of a scene of the new set (looked at in contact.png)
NEW_SUBJECT = {
    0: "pen",
    1: "pen",
    2: "card text",
    3: "card text",
    4: "cork",
    5: "cork",
    6: "gnome",
    7: "gnome cloth",
    8: "gnome",
}
CB = ((0, 3), (3, 6), (6, 12), (12, 1e9))
LINES = []


def out(s=""):
    print(s)
    LINES.append(s)


def relkey(path):
    p = path.replace("\\", "/")
    for tag in ("/shoots/", "shoots/", "/r52-raws/"):
        if tag in p:
            p = p.split(tag, 1)[1]
            break
    return p.lstrip("/")


def fit_constants():
    """(fs, M4) the fit statistics of fa_tile75 and the C_drop constants, as 02_analyze.py main() makes them"""
    _, arecs = N.load_af(os.path.join(SPIKE, "af", "frames.csv"))
    pre = [N.inputs_of(r) for r in arecs]
    akey = {(str(r["dir"]), str(r["file"])): i for i, r in enumerate(arecs)}
    lk = pd.read_csv(os.path.join(SPIKE, "links.csv"))
    lk["i"] = [akey.get((os.path.basename(os.path.dirname(p)), os.path.basename(p)), -1) for p in lk["link"]]
    g = pd.read_csv(G854, low_memory=False)
    g["rk"] = g["path"].map(relkey)
    g["i"] = g["rk"].map(lk[lk["set"] == "G"].set_index("relkey")["i"]).fillna(-1).astype(int)
    fit = [(k, i) for k, i in zip(g.index, g["i"]) if i >= 0 and pre[i][0] == "ok" and g.at[k, "iso"] >= 1600]
    ids = np.array([i for _, i in fit])
    y = np.array([g.at[k, "grade"] == "sharp" for k, _ in fit], float)
    X5, sn = N.feats_matrix([pre[i][1] for i in ids], N.NAMES5)
    iso = np.array([g.at[k, "iso"] for k, _ in fit], float)
    fs = N.fit_stats(X5)
    names4 = tuple(k for k in N.NAMES5 if k != "fa_tile75")
    keep4 = [N.NAMES5.index(k) for k in names4]
    M4 = N.Form(names4, X5[:, keep4], sn, iso, y, np.ones(len(ids), bool)).as_main()
    out(
        "fit rows %d (sharp %d); fa_tile75 min %.4f p1 %.4f median %.4f"
        % (len(ids), int(y.sum()), fs["min"], fs["p1"], fs["median"])
    )
    return fs, M4


def load_set(card, fs, M4):
    """DataFrame of the labelled frames of a set: path, scene, stack, c, iso, fnum, kind, today_level, variant levels"""
    fo = pd.read_csv(os.path.join(card, "field-out", "frames.csv"), low_memory=False)
    lab = pd.read_csv(os.path.join(card, "ladders", "labels.csv"))
    lab = lab[lab["c_px_signed"].notna()].copy()
    recs = fo.to_dict("records")
    pre = [N.inputs_of(r) for r in recs]
    key = {(str(r["dir"]), str(r["file"])): i for i, r in enumerate(recs)}
    rows = []
    for _, q in lab.iterrows():
        i = key.get((os.path.dirname(q["path"]), os.path.basename(q["path"])))
        if i is None:
            i = key.get((os.path.basename(os.path.dirname(q["path"])), os.path.basename(q["path"])))
        if i is None:
            continue
        kind, f, rgd = pre[i]
        rec = dict(
            path=q["path"],
            scene=int(q["scene"]),
            stack=int(q["stack"]),
            c=abs(float(q["c_px_signed"])),
            iso=float(recs[i]["iso"]),
            fnum=float(recs[i]["fnum"]),
            kind=kind,
            today=recs[i]["level"],
        )
        if kind == "noedge" and f is not None:
            for v in N.VARIANTS:
                rec[v] = N.level_of(N.variant_p(v, f, rgd, fs, M4))
        rows.append(rec)
    return pd.DataFrame(rows)


def cnt(s, lv):
    return int((s == lv).sum())


def rates(df, col, lo, hi):
    """(n, sharp|likely share, sharp share) of column col over rows with lo <= c < hi"""
    s = df[(df["c"] >= lo) & (df["c"] < hi)][col]
    if len(s) == 0:
        return 0, np.nan, np.nan
    return len(s), (cnt(s, "sharp") + cnt(s, "likely")) / len(s), cnt(s, "sharp") / len(s)


def pc(x):
    return "n/a" if not np.isfinite(x) else "%.1f %%" % (100 * x)


def variant_table(name, d):
    """recovery and false sharp of every variant per ISO band of one set d"""
    ne = d[d["kind"] == "noedge"]
    ok = d[d["kind"] == "ok"]
    out("")
    out(
        "### %s: noedge frames %d, scored frames %d, overnoise frames %d (variants leave overnoise unchanged)"
        % (name, len(ne), len(ok), (d["kind"] == "overnoise").sum())
    )
    for bn, bf in (("all ISO", lambda i: np.ones(len(i), bool)),) + N.ISO_BANDS:
        s, o = ne[bf(ne["iso"].values)], ok[bf(ok["iso"].values)]
        out("")
        out("%s | variant | recovery <3 px sharp|likely (sharp) | false sharp >6 px sharp|likely (sharp)" % bn)
        n3, r3, rs3 = rates(o, "today", 0, 3)
        n6, f6, fs6 = rates(o, "today", 6, 1e9)
        out(
            "scored frames today (reference) | - | %s (%s) n %d | %s (%s) n %d"
            % (pc(r3), pc(rs3), n3, pc(f6), pc(fs6), n6)
        )
        n3, _, _ = rates(s, "today", 0, 3)
        n6, _, _ = rates(s, "today", 6, 1e9)
        out("noedge today | today | 0.0 %% (0.0 %%) n %d | 0.0 %% (0.0 %%) n %d" % (n3, n6))
        for v in N.VARIANTS:
            n3, r3, rs3 = rates(s, v, 0, 3)
            n6, f6, fs6 = rates(s, v, 6, 1e9)
            out("%s | %s | %s (%s) n %d | %s (%s) n %d" % (bn, v, pc(r3), pc(rs3), n3, pc(f6), pc(fs6), n6))


def main():
    fs, M4 = fit_constants()
    sets = {k: load_set(v, fs, M4) for k, v in SETS.items()}
    sets["old+new"] = pd.concat(list(sets.values()), ignore_index=True)
    out("# f/4 ladders: No-Edge fill variants (PHYSICAL labels, agent-made, not human)")
    for k, d in sets.items():
        variant_table(k, d)
    out("")
    out("## Level shares by |c| bin and f-number, new set (today's levels)")
    d = sets["new (14 Oct, f/4 f/5.6)"]
    for fn in (4.0, 5.6):
        out("### f/%g" % fn)
        for bn, bf in (("all ISO", lambda i: np.ones(len(i), bool)),) + N.ISO_BANDS:
            for lo, hi in ((0, 1.5), (1.5, 3), (3, 6), (6, 12), (12, 1e9)):
                s = d[(d["fnum"] == fn) & bf(d["iso"].values) & (d["c"] >= lo) & (d["c"] < hi)]
                if len(s):
                    out(
                        "- %s |c| %g-%g px (n %d): %s"
                        % (
                            bn,
                            lo,
                            hi,
                            len(s),
                            ", ".join(
                                "%s %.0f %%" % (l, 100 * (s["today"] == l).mean())
                                for l in ("sharp", "likely", "unsure", "noedge", "overnoise")
                            ),
                        )
                    )
    out("")
    out("## Noedge rate of frames under 3 px per subject (new set; today's level)")
    d = d.assign(subject=d["scene"].map(NEW_SUBJECT))
    for sj, s in d[d["c"] < 3].groupby("subject"):
        out(
            "- %s: frames %d, noedge %d (%.0f %%), overnoise %d, sharp %d"
            % (
                sj,
                len(s),
                (s["today"] == "noedge").sum(),
                100 * (s["today"] == "noedge").mean(),
                (s["today"] == "overnoise").sum(),
                (s["today"] == "sharp").sum(),
            )
        )
    out("## same per scene and ISO, old set (scene ids of the old labels)")
    o = sets["old (13 Oct, f/2)"]
    for sc, s in o[o["c"] < 3].groupby("scene"):
        out(
            "- scene %d: frames %d, noedge %d (%.0f %%)"
            % (sc, len(s), (s["today"] == "noedge").sum(), 100 * (s["today"] == "noedge").mean())
        )
    with open(os.path.join(SETS["new (14 Oct, f/4 f/5.6)"], "ladders", "results_f4.md"), "w") as fh:
        fh.write("\n".join(LINES) + "\n")


if __name__ == "__main__":
    main()
