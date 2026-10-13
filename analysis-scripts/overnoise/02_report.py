# THROWAWAY spike code (Noise Ceiling / overnoise spike, 2026-10-14). Not runtime. numpy and pandas only.
"""Step 2 of the overnoise spike: tables from the table_<card>.csv files of 01_table.py (PHYSICAL labels |c|, agent-made,
not the user's ratings). Writes results.md to $MAGPIE_DATA/_scratch/overnoise/.

Cells: ISO group (ref ISO 1600-6400, ISO <= 6400, 12800, 25600, 51200) x noise bin of rb_noise_sigma against the Noise
Ceiling C (below C, 1-1.5 C, 1.5-2 C, above 2 C). A frame belongs to the bin of its own sigma; a pair of frames to the bin
of the larger sigma of the two. Rates: recovery = share of the frames under 3 px that read sharp|likely (sharp alone), false
sharp = share of the frames over 6 px that do; the denominators count every frame of the cell, a frame with no level
counts as not sharp. 95 % CI: bootstrap over stacks (2000 draws; the frames of a stack are not independent).
Pair accuracy (pacc): share of the within-stack frame pairs with |dlog2 |c|| > 0.28 that a reading orders correctly (the
frame with the smaller |c| must read higher; a tie counts 0.5; a missing value counts as the lowest), CI by stack bootstrap;
'both < 6 px' = pairs where both frames have |c| < 6 px.

Run: MAGPIE_DATA=... python 02_report.py <name> [<name> ...]
"""

import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
from field import merged  # noqa: E402

DATA = os.environ["MAGPIE_DATA"]
OUT = os.path.join(DATA, "_scratch", "overnoise")
C = merged.noise_max()
NB = [("<C", 0, C), ("1-1.5C", C, 1.5 * C), ("1.5-2C", 1.5 * C, 2 * C), (">2C", 2 * C, 1e9)]
GROUPS = [
    ("ref 1600-6400", lambda i: (i >= 1600) & (i <= 6400)),
    ("<=6400", lambda i: i <= 6400),
    ("12800", lambda i: i == 12800),
    ("25600", lambda i: i == 25600),
    ("51200", lambda i: i == 51200),
]
CB = [("<3", 0, 3), ("3-6", 3, 6), ("6-12", 6, 12), (">12", 12, 1e9)]
DRAWS = 2000
DLOG = 0.28
X_LIST = (11.0, 13.4, 17.9, 26.8)
VARS = [("V0", "level0"), ("V1", "level1"), ("V2", "level2")] + [("V3_%g" % x, "levelX%g" % x) for x in X_LIST]
LINES = []


def out(s=""):
    print(s)
    LINES.append(s)


def boot(sid, nums, den, seed=14):
    """(estimates, draws) of sum(num) / sum(den) for each num array, bootstrapping the stacks of sid together"""
    u, inv = np.unique(sid, return_inverse=True)
    k = len(u)
    sn = np.array([np.bincount(inv, weights=np.asarray(n, float), minlength=k) for n in nums])  # (m, k)
    sd = np.bincount(inv, weights=np.asarray(den, float), minlength=k)
    est = sn.sum(1) / max(sd.sum(), 1e-12)
    rng = np.random.default_rng(seed)
    pick = rng.integers(0, k, (DRAWS, k))
    num_d = sn[:, pick].sum(2)  # (m, DRAWS)
    den_d = sd[pick].sum(1)
    with np.errstate(invalid="ignore", divide="ignore"):
        d = num_d / den_d
    return est, d


def ci(est, d):
    lo, hi = np.nanpercentile(d, [2.5, 97.5]) if np.isfinite(d).any() else (np.nan, np.nan)
    return "%.1f %% [%.1f, %.1f]" % (100 * est, 100 * lo, 100 * hi)


def cell_mask(T, gi, bi):
    g = GROUPS[gi][1](T["iso"].values)
    s = T["sigma"].values
    return g & (s >= NB[bi][1]) & (s < NB[bi][2])


def rate(sub, col, lo, hi, kinds):
    """(n, text) of the share of frames of sub with |c| in [lo, hi) whose level in col is in kinds, CI by stacks"""
    s = sub[(sub["c"] >= lo) & (sub["c"] < hi)]
    if len(s) == 0:
        return 0, "n/a"
    hit = s[col].isin(kinds).values.astype(float)
    est, d = boot(s["stack"].values, [hit], np.ones(len(s)))
    return len(s), "%s (n %d)" % (ci(est[0], d[0]), len(s))


def pairs_of(T):
    """pair table over all stacks: row indices i, j (the frame with the smaller |c| first), stack, pair noise bin, flags"""
    I, J, S = [], [], []
    for sid, g in T.groupby("stack"):
        ix = g.index.values
        c = g["c"].values
        la = np.log2(np.maximum(c, 0.05))
        a, b = np.triu_indices(len(ix), 1)
        m = np.abs(la[a] - la[b]) > DLOG
        a, b = a[m], b[m]
        sw = c[a] > c[b]
        a2 = np.where(sw, b, a)
        b2 = np.where(sw, a, b)
        I.append(ix[a2])
        J.append(ix[b2])
        S.append(np.full(len(a), sid, object))
    I, J, S = np.concatenate(I), np.concatenate(J), np.concatenate(S)
    sg = np.fmax(T.loc[I, "sigma"].values, T.loc[J, "sigma"].values)
    return dict(i=I, j=J, s=S, sg=sg, lt6=(T.loc[J, "c"].values < 6), iso=T.loc[I, "iso"].values)


def corr(T, P, col):
    """per pair 1 / 0.5 / 0: the reading col ranks the frame with the smaller |c| higher (NaN lowest)"""
    v = np.where(np.isfinite(T[col].values.astype(float)), T[col].values.astype(float), -np.inf)
    a, b = v[P["i"]], v[P["j"]]
    return np.where(a > b, 1.0, np.where(a == b, 0.5, 0.0))


def main():
    names = sys.argv[1:]
    T = pd.concat(
        [pd.read_csv(os.path.join(OUT, "table_%s.csv" % n), low_memory=False) for n in names], ignore_index=True
    )
    out("# Overnoise spike: results (PHYSICAL labels, agent-made from the lens focus distance; NOT human ratings)")
    out("")
    out(
        "Cards: %s. Labelled frames %d, stacks %d. Noise Ceiling C = %.2f (rb_noise_sigma). Runtime merged11u."
        % (", ".join(names), len(T), T["stack"].nunique(), C)
    )
    out("Frames per ISO: " + ", ".join("%g: %d" % (k, v) for k, v in T["iso"].value_counts().sort_index().items()))
    out("")

    out("## A. Frames and levels today (V0) per |c| bin: sharp/likely/unsure/noedge/overnoise/other (n)")
    out("")
    out("| ISO group | noise bin | frames | " + " | ".join("|c| %s px" % b[0] for b in CB) + " |")
    out("|---|---|---|" + "---|" * len(CB))
    for gi, (gn, _) in enumerate(GROUPS):
        for bi, (bn, _, _) in enumerate(NB):
            sub = T[cell_mask(T, gi, bi)]
            if len(sub) == 0:
                continue
            cells = []
            for _, lo, hi in CB:
                s = sub[(sub["c"] >= lo) & (sub["c"] < hi)]
                cnt = s["level0"].value_counts()
                oth = len(s) - sum(cnt.get(k, 0) for k in ("sharp", "likely", "unsure", "noedge", "overnoise"))
                cells.append(
                    "%d/%d/%d/%d/%d/%d (n %d)"
                    % (*[cnt.get(k, 0) for k in ("sharp", "likely", "unsure", "noedge", "overnoise")], oth, len(s))
                    if len(s)
                    else "-"
                )
            out("| %s | %s | %d | %s |" % (gn, bn, len(sub), " | ".join(cells)))
    out("")
    out(
        "Frames under 3 px per high-ISO band (does the test see recovery?): "
        + "; ".join(
            "%s: %d (above C: %d)"
            % (
                gn,
                int(((T["c"] < 3) & GROUPS[gi][1](T["iso"].values)).sum()),
                int(((T["c"] < 3) & GROUPS[gi][1](T["iso"].values) & (T["sigma"] > C)).sum()),
            )
            for gi, (gn, _) in enumerate(GROUPS)
        )
    )
    out("")

    out("## B. Recovery and false sharp per variant (stack bootstrap 95 % CI, n = frames)")
    out("")
    out(
        "recovery = <3 px frames reading sharp|likely (and sharp alone); false sharp = >6 px frames reading sharp|likely (and sharp alone)."
    )
    out("")
    out(
        "| ISO group | noise bin | variant | recovery sharp+likely | recovery sharp | false sharp sharp+likely | false sharp sharp |"
    )
    out("|---|---|---|---|---|---|---|")
    SL, S1 = ("sharp", "likely"), ("sharp",)
    for gi, (gn, _) in enumerate(GROUPS):
        for bi, (bn, _, _) in enumerate(NB):
            sub = T[cell_mask(T, gi, bi)]
            if len(sub) == 0:
                continue
            for vn, col in VARS:
                if bi == 0 and vn != "V0":
                    continue  # below the ceiling every variant equals V0
                out(
                    "| %s | %s | %s | %s | %s | %s | %s |"
                    % (
                        gn,
                        bn,
                        vn,
                        rate(sub, col, 0, 3, SL)[1],
                        rate(sub, col, 0, 3, S1)[1],
                        rate(sub, col, 6, 1e9, SL)[1],
                        rate(sub, col, 6, 1e9, S1)[1],
                    )
                )
    out("")

    out("## C. V3: where does false sharp start to rise (frames above C of all ISO, by sigma bin of the frame)")
    out("")
    out(
        "| noise bin | variant | frames | false sharp sharp+likely (>6 px) | false sharp sharp | recovery sharp+likely (<3 px) |"
    )
    out("|---|---|---|---|---|---|")
    for bi in (1, 2, 3):
        s = T[(T["sigma"] >= NB[bi][1]) & (T["sigma"] < NB[bi][2])]
        for vn, col in VARS:
            out(
                "| %s | %s | %d | %s | %s | %s |"
                % (
                    NB[bi][0],
                    vn,
                    len(s),
                    rate(s, col, 6, 1e9, SL)[1],
                    rate(s, col, 6, 1e9, S1)[1],
                    rate(s, col, 0, 3, SL)[1],
                )
            )
    out("")

    out("## D. Within-stack pair accuracy (pacc)")
    out("")
    P = pairs_of(T)
    readings = [
        ("mg_p V0", "p0"),
        ("mg_p V1", "p1"),
        ("mg_p V2", "p2"),
        ("mg_rank V0", "rank0"),
        ("mg_rank V1", "rank1"),
        ("mg_rank V2", "rank2"),
        ("gd_z", "gd_z"),
        ("box_std", "box_std"),
        ("raw_ew_share", "raw_ew_share"),
    ]
    CR = {n: corr(T, P, c) for n, c in readings}
    PS = pd.Series(P["s"])
    for subset, sm in (("all pairs", np.ones(len(P["i"]), bool)), ("pairs with both frames < 6 px", P["lt6"])):
        out("### %s" % subset)
        out("")
        out("| ISO group | pair noise bin | pairs | stacks | " + " | ".join(r[0] for r in readings) + " |")
        out("|---|---|---|---|" + "---|" * len(readings))
        for gi, (gn, gf) in enumerate(GROUPS):
            gm = gf(P["iso"])
            for bi in range(-1, len(NB)):
                bm = np.ones(len(gm), bool) if bi < 0 else (P["sg"] >= NB[bi][1]) & (P["sg"] < NB[bi][2])
                m = gm & bm & sm
                if m.sum() == 0:
                    continue
                sid = P["s"][m]
                cells = []
                for rn, _ in readings:
                    est, d = boot(sid, [CR[rn][m]], np.ones(m.sum()))
                    lo, hi = np.nanpercentile(d[0], [2.5, 97.5])
                    cells.append("%.3f [%.3f, %.3f]" % (est[0], lo, hi))
                out(
                    "| %s | %s | %d | %d | %s |"
                    % (gn, "all" if bi < 0 else NB[bi][0], m.sum(), len(np.unique(sid)), " | ".join(cells))
                )
        out("")
    out(
        "### Paired differences (same stacks): reading under V1 or V2 minus V0, pairs of the ISO group in the noise bin"
    )
    out("")
    out("| ISO group | pair noise bin | subset | reading | V1 - V0 | V2 - V0 |")
    out("|---|---|---|---|---|---|")
    for subset, sm in (("all pairs", np.ones(len(P["i"]), bool)), ("both < 6 px", P["lt6"])):
        for gi, (gn, gf) in enumerate(GROUPS):
            gm = gf(P["iso"])
            for bi in range(1, len(NB)):
                m = gm & (P["sg"] >= NB[bi][1]) & (P["sg"] < NB[bi][2]) & sm
                if m.sum() == 0:
                    continue
                for rn in ("mg_p", "mg_rank"):
                    a0, a1, a2 = CR[rn + " V0"][m], CR[rn + " V1"][m], CR[rn + " V2"][m]
                    est, d = boot(P["s"][m], [a1 - a0, a2 - a0], np.ones(m.sum()))
                    cells = []
                    for k in range(2):
                        lo, hi = np.nanpercentile(d[k], [2.5, 97.5])
                        cells.append("%+.3f [%+.3f, %+.3f]" % (est[k], lo, hi))
                    out("| %s | %s | %s | %s | %s |" % (gn, NB[bi][0], subset, rn, " | ".join(cells)))
    out("")
    with open(os.path.join(OUT, "results_%s.md" % "_".join(names)), "w") as fh:
        fh.write("\n".join(LINES) + "\n")


if __name__ == "__main__":
    main()
