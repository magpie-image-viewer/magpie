# THROWAWAY spike code (No-Edge Rule removal, 2026-10-14). Not runtime. numpy and pandas only.
"""Step 2: score the No-Edge frames with the main model under the fill variants of noedge_lib.py and measure them.

Part L (ladders, PHYSICAL labels made by an agent from lens focus distance, not human ratings): for the frames that are
noedge today, the level each variant gives, binned by the physical blur-disc diameter |c| (<3, 3-6, 6-12, >12 px), with the
Registered Green Detail term on (as the runtime). recovery = share of the <3 px noedge frames that become sharp or likely;
false sharp = share of the >6 px noedge frames that become sharp or likely. Also per ISO band.
Part H (HUMAN grades: G the 854 graded frames, N the near-miss set, user grades; P the 377 pair-pick frames, human pair
comparisons): pooled AUC (sharp vs rest) on G and N, within-burst pair accuracy on P, with noedge and overnoise frames
scored at the bottom today (score -1) and the noedge ones at the variant p otherwise; burst bootstrap 95 % CI, and the paired
difference to today on the same rows. Registered Green Detail off here (mg_p_base), as the 854 set was fitted without it.
Frames of the shipped model that have a p keep it unchanged in every variant (the shipped fit is in-sample on G); only the
variant C refit is leave-one-burst-out (the fit rows of the held-out burst left out). Output: results.md and csv files in
$MAGPIE_DATA/_scratch/noedge/spike-1014/.

Run: python 02_analyze.py   (agent-env.sh sourced; 01_links.py and af_field.py on the links done)
"""

import csv
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import noedge_lib as N  # noqa: E402

DATA = N.DATA
OUT = N.OUT
CARD = os.path.join(DATA, "_scratch", "card-1014")
G854 = os.path.join(DATA, "_scratch", "rawnoise", "merged854", "merged_v2.csv")
R1 = os.path.join(DATA, "_scratch", "r1-weights")
NEAR = os.path.join(N.REPO, "analysis-scripts", "testsets", "noise_bands.json")
CBINS = (("<3", 0, 3), ("3-6", 3, 6), ("6-12", 6, 12), (">12", 12, 1e9))
LOW = -1.0  # score of a frame that has no p today (below every p)
LINES = []


def out(s=""):
    print(s)
    LINES.append(s)


def relkey(path):
    """'park1/100EOSR5/R52_0001.CR3' from any raw layout"""
    p = path.replace("\\", "/")
    for tag in ("/shoots/", "shoots/", "/r52-raws/"):
        if tag in p:
            p = p.split(tag, 1)[1]
            break
    return p.lstrip("/")


def prep(recs):
    """per row: kind, feats, rgd (noedge_lib.inputs_of)"""
    return [N.inputs_of(r) for r in recs]


def lvl_counts(levels):
    """'sharp a / likely b / unsure c' of a list of levels"""
    return {k: sum(1 for x in levels if x == k) for k in ("sharp", "likely", "unsure")}


def fill_p(kind_feats_rgd, fs, M4, rgd_on):
    """{variant: p} of a noedge row (None: the row cannot be scored with the main model)"""
    kind, f, rgd = kind_feats_rgd
    if f is None:
        return None
    return {v: N.variant_p(v, f, rgd if rgd_on else 0.0, fs, M4) for v in N.VARIANTS}


def merged_num(v):
    return N.merged._num(v)


def main():
    af_path = os.path.join(OUT, "af", "frames.csv")
    _, arecs = N.load_af(af_path)
    pre = prep(arecs)
    akey = {(str(r["dir"]), str(r["file"])): i for i, r in enumerate(arecs)}
    lk = pd.read_csv(os.path.join(OUT, "links.csv"))
    lk["dir"] = lk["link"].map(lambda p: os.path.basename(os.path.dirname(p)))
    lk["file"] = lk["link"].map(os.path.basename)
    lk["i"] = [akey.get((d, f), -1) for d, f in zip(lk["dir"], lk["file"])]
    out("# No-Edge Rule removal spike: results (frames of this checkout, merged11u runtime)")
    out("")
    out("af_field rows of G + N frames: %d, rows linked %d of %d links" % (len(arecs), (lk["i"] >= 0).sum(), len(lk)))

    # ---- labels
    g = pd.read_csv(G854, low_memory=False)
    g["rk"] = g["path"].map(relkey)
    gl = lk[lk["set"] == "G"].set_index("relkey")["i"]
    g["i"] = g["rk"].map(gl).fillna(-1).astype(int)
    nbj = json.load(open(NEAR))["near_miss"]
    nrows = []
    for b in nbj["bursts"]:
        for f in b["frames"]:
            if f.get("user_grade"):
                nrows.append((relkey(f["path"]), f["user_grade"], b["id"], b.get("iso")))
    nl = lk[lk["set"] == "N"].set_index("relkey")["i"]
    nt = pd.DataFrame(nrows, columns=["rk", "grade", "burst", "iso"])
    nt["i"] = nt["rk"].map(nl).fillna(-1).astype(int)

    # ---- fit rows: G frames with a measured fa_tile75 (kind ok) at ISO >= 1600, y = user grade sharp
    fit_i = [(k, i) for k, i in zip(g.index, g["i"]) if i >= 0 and pre[i][0] == "ok" and g.at[k, "iso"] >= 1600]
    ids = np.array([i for _, i in fit_i])
    fkeys = np.array([g.at[k, "rk"] for k, _ in fit_i])
    fgroup = np.array([g.at[k, "group"] for k, _ in fit_i])
    y = np.array([g.at[k, "grade"] == "sharp" for k, _ in fit_i], float)
    X5, sn = N.feats_matrix([pre[i][1] for i in ids], N.NAMES5)
    iso = np.array([g.at[k, "iso"] for k, _ in fit_i], float)
    tr = np.ones(len(ids), bool)
    fs = N.fit_stats(X5)
    out("")
    out("## Fit rows and the scale of fa_p against fa_tile75")
    out(
        "fit rows (G frames ISO >= 1600 with a measured fa_tile75, merged11u inputs): %d, sharp %d"
        % (len(ids), int(y.sum()))
    )
    out(
        "fa_tile75: min %.4f, p1 %.4f, median %.4f, mean %.4f, sd %.4f (shipped constants: median %.4f, mu %.4f, sd %.4f)"
        % (
            fs["min"],
            fs["p1"],
            fs["median"],
            fs["mean"],
            fs["sd"],
            N.merged.MAIN["terms"][1][3],
            N.merged.MAIN["terms"][1][4],
            N.merged.MAIN["terms"][1][5],
        )
    )
    out(
        "fa_p: median %.4f, mean %.4f, sd %.4f -> NOT on the scale of fa_tile75 (fa_p is a probability, fa_tile75 a tile ratio): B_fap puts a p where a tile value belongs and is reported as a sanity case; B_fapq maps fa_p to the fit quantile of fa_tile75"
        % (fs["fap_median"], fs["fap_mean"], fs["fap_sd"])
    )
    F5 = N.Form(N.NAMES5, X5, sn, iso, y, tr)
    M5 = F5.as_main()
    out(
        "refit of the 5-input model on these rows vs shipped MAIN (max |dw| over w, wl, bias, w_noise): %.3f"
        % max(
            abs(M5["bias"] - N.merged.MAIN["bias"]),
            abs(M5["w_noise"] - N.merged.MAIN["w_noise"]),
            *[abs(a[1] - b[1]) for a, b in zip(M5["terms"], N.merged.MAIN["terms"])],
            *[abs(a[2] - b[2]) for a, b in zip(M5["terms"], N.merged.MAIN["terms"])],
        )
    )
    NAMES4 = tuple(k for k in N.NAMES5 if k != "fa_tile75")
    keep4 = [N.NAMES5.index(k) for k in NAMES4]

    def fit4(excl):
        m = ~excl
        F = N.Form(NAMES4, X5[:, keep4], sn, iso, y, m)
        return F.as_main()

    M4all = fit4(np.zeros(len(ids), bool))
    out(
        "C_drop weights (full fit): "
        + ", ".join("%s %.3f/%.3f" % (t[0], t[1], t[2]) for t in M4all["terms"])
        + "; bias %.3f w_noise %.3f" % (M4all["bias"], M4all["w_noise"])
    )
    cache_m4 = {}

    def m4_for(keys=None):
        if keys is None:
            return M4all
        kk = tuple(sorted(keys))
        if kk not in cache_m4:
            cache_m4[kk] = fit4(np.isin(fkeys, list(kk)))
        return cache_m4[kk]

    # ---- ladders
    out("")
    out("## L: focus ladders (PHYSICAL labels, agent-made; Registered Green Detail ON)")
    fo = pd.read_csv(os.path.join(CARD, "field-out", "frames.csv"), low_memory=False)
    lab = pd.read_csv(os.path.join(CARD, "ladders", "labels.csv"))
    lab["file"] = lab["path"].map(os.path.basename)
    lab["dir"] = lab["path"].map(lambda p: os.path.dirname(p))
    fo["file"] = fo["file"].astype(str)
    out("ladder frames.csv rows %d, labels %d" % (len(fo), len(lab)))
    lrecs = fo.to_dict("records")
    lpre = prep(lrecs)
    lkey = {(str(r["dir"]), str(r["file"])): i for i, r in enumerate(lrecs)}
    lab["i"] = [lkey.get((d, f), lkey.get((os.path.basename(d), f), -1)) for d, f in zip(lab["dir"], lab["file"])]
    lab = lab[(lab["i"] >= 0) & lab["c_px_signed"].notna()].copy()
    lab["c"] = lab["c_px_signed"].abs()
    lab["kind"] = [lpre[i][0] for i in lab["i"]]
    lab["iso"] = [lrecs[i]["iso"] for i in lab["i"]]
    out("labelled ladder frames joined: %d; kinds: %s" % (len(lab), lab["kind"].value_counts().to_dict()))
    rows = []
    for _, r in lab.iterrows():
        i = int(r["i"])
        rec = dict(path=r["path"], c=r["c"], iso=float(r["iso"]), kind=r["kind"])
        if r["kind"] == "noedge":
            pv = fill_p(lpre[i], fs, M4all, True)
            for v in N.VARIANTS:
                rec[v] = N.level_of(pv[v]) if pv else "unscored"
        elif r["kind"] == "ok":
            rec["today_level"] = lrecs[i]["level"]
        rows.append(rec)
    L = pd.DataFrame(rows)
    L.to_csv(os.path.join(OUT, "ladders_rows.csv"), index=False)
    ne = L[L["kind"] == "noedge"]
    ov = L[L["kind"] == "overnoise"]
    out("noedge ladder frames with a |c| label: %d (overnoise %d, unchanged in all variants)" % (len(ne), len(ov)))
    out(
        "scored-frame reference (kind ok, today's level): false sharp = share sharp|likely among >6 px, recovery = among <3 px"
    )

    def share(df, col, lo, hi):
        s = df[(df["c"] >= lo) & (df["c"] < hi)]
        if len(s) == 0:
            return len(s), np.nan, np.nan, {}
        c = lvl_counts(list(s[col]))
        return len(s), (c["sharp"] + c["likely"]) / len(s), c["sharp"] / len(s), c

    ok = L[L["kind"] == "ok"]
    n3, r3, rs3, _ = share(ok, "today_level", 0, 3)
    n6, r6, rs6, _ = share(ok, "today_level", 6, 1e9)
    out(
        "  scored frames <3 px: n %d, sharp|likely %.1f %%, sharp %.1f %%; >6 px: n %d, sharp|likely %.1f %%, sharp %.1f %% (agent labels)"
        % (n3, 100 * r3, 100 * rs3, n6, 100 * r6, 100 * rs6)
    )
    bands = (("all ISO", lambda i: np.ones(len(i), bool)),) + N.ISO_BANDS
    out("")
    for bn, bf in bands:
        sub = ne[bf(ne["iso"].values)]
        out("### ladders, %s: noedge frames n %d (agent labels)" % (bn, len(sub)))
        out(
            "level by |c| bin, counts sharp/likely/unsure (n); recovery = <3 px sharp|likely, false sharp = >6 px sharp|likely"
        )
        out(
            "variant | "
            + " | ".join("|c| %s" % b[0] for b in CBINS)
            + " | recovery (<3) | false sharp (>6) | false sharp, sharp only (>6)"
        )
        for v in N.VARIANTS:
            cells = []
            for _, lo, hi in CBINS:
                n, sl, s, c = share(sub, v, lo, hi)
                cells.append(
                    "%d/%d/%d (n %d)" % (c.get("sharp", 0), c.get("likely", 0), c.get("unsure", 0), n)
                    if n
                    else "- (n 0)"
                )
            n3, rec3, _, _ = share(sub, v, 0, 3)
            n6, fs6, fss6, _ = share(sub, v, 6, 1e9)
            out(
                "%s | %s | %s | %s | %s"
                % (
                    v,
                    " | ".join(cells),
                    "n/a" if n3 == 0 else "%.1f %% (n %d)" % (100 * rec3, n3),
                    "n/a" if n6 == 0 else "%.1f %% (n %d)" % (100 * fs6, n6),
                    "n/a" if n6 == 0 else "%.1f %%" % (100 * fss6),
                )
            )
        out("today | all noedge (no level)")
        out("")

    # ---- human sets
    def scores_for(table, pre_, recs_, groups_key, label_fn, lobo_keys_fn):
        """rows: dict list with score arrays per variant, today"""
        res = []
        for _, r in table.iterrows():
            i = int(r["i"])
            if i < 0:
                continue
            kind, f, _ = pre_[i]
            rec = dict(rk=r["rk"], burst=r[groups_key], grade=r["grade"], iso=recs_[i]["iso"], kind=kind)
            if kind == "ok":
                p = merged_num(recs_[i].get("mg_p_base"))
                if p is None:
                    continue
                rec["today"] = p
                for v in N.VARIANTS:
                    rec[v] = p
            elif kind in ("noedge", "overnoise"):
                rec["today"] = LOW
                if kind == "overnoise" or f is None:
                    for v in N.VARIANTS:
                        rec[v] = LOW
                else:
                    M4 = m4_for(lobo_keys_fn(r))
                    pv = fill_p(pre_[i], fs, M4, False)
                    for v in N.VARIANTS:
                        rec[v] = pv[v]
                    rec["level_today"] = "noedge"
            else:
                continue
            res.append(rec)
        return pd.DataFrame(res)

    out("")
    out("## H: human sets (HUMAN grades; Registered Green Detail OFF)")
    g["burst"] = g["group"]
    g["rk"] = g["rk"]
    gset = {b: set(sub["rk"]) for b, sub in g.groupby("group")}
    GT = scores_for(g, pre, arecs, "burst", None, lambda r: gset[r["burst"]] if r["burst"] in gset else None)
    nset = {b: set(sub["rk"]) for b, sub in nt.groupby("burst")}
    NT = scores_for(nt, pre, arecs, "burst", None, lambda r: nset[r["burst"]])
    GT.to_csv(os.path.join(OUT, "G_scores.csv"), index=False)
    NT.to_csv(os.path.join(OUT, "N_scores.csv"), index=False)

    def auc_block(T, name):
        """pooled AUC sharp vs rest, per variant with burst bootstrap CI and the paired difference to today"""
        T = T[T["grade"].notna()].reset_index(drop=True)
        lab_ = (T["grade"] == "sharp").values
        nn = T[T["kind"] == "noedge"]
        no = T[T["kind"] == "overnoise"]
        out("")
        out(
            "### %s: rows %d (user grade sharp %d), bursts %d; noedge rows %d, overnoise rows %d (HUMAN grades)"
            % (name, len(T), lab_.sum(), T["burst"].nunique(), len(nn), len(no))
        )
        if len(nn) < 20:
            out(
                "WARNING: only %d noedge frames in %s: this set cannot show a benefit or a harm of any variant (fewer than about 20)."
                % (len(nn), name)
            )
        out(
            "noedge by ISO band: "
            + ", ".join("%s %d" % (bn, int(bf(nn["iso"].values.astype(float)).sum())) for bn, bf in N.ISO_BANDS)
        )
        sc = {k: T[k].values.astype(float) for k in ("today",) + N.VARIANTS}
        grp = T["burst"].values
        base = N.boot_ci(lambda ix: N.auc(sc["today"][ix], lab_[ix]), grp)
        out("today (noedge at the bottom): AUC %s" % N.fmt_ci(base))
        out("variant | AUC [95 % CI] | paired diff to today [95 % CI] | CI below 0?")
        verdict = {}
        for v in N.VARIANTS:
            a = N.boot_ci(lambda ix: N.auc(sc[v][ix], lab_[ix]), grp)
            d = N.boot_ci(lambda ix: N.auc(sc[v][ix], lab_[ix]) - N.auc(sc["today"][ix], lab_[ix]), grp)
            verdict[v] = d[2] < 0
            out(
                "%s | %s | %s | %s"
                % (v, N.fmt_ci(a), N.fmt_ci(d, 4), "YES (upper bound %.4f < 0)" % d[2] if d[2] < 0 else "no")
            )
        # noedge rows themselves: grade against the level of each variant
        out("noedge rows, user grade vs level of each variant (HUMAN grade; 'today' = noedge):")
        for _, r in nn.sort_values("burst").iterrows():
            out(
                "  %s grade %s ISO %d | " % (r["rk"], r["grade"], r["iso"])
                + ", ".join("%s p %.3f %s" % (v, r[v], N.level_of(r[v]) if r[v] > LOW else "-") for v in N.VARIANTS)
            )
        if len(no):
            out(
                "  overnoise rows (unchanged, bottom): "
                + ", ".join("%s grade %s" % (r["rk"], r["grade"]) for _, r in no.iterrows())
            )
        cm = {}
        for v in N.VARIANTS:
            for _, r in nn.iterrows():
                cm[(r["grade"], v, N.level_of(r[v]))] = cm.get((r["grade"], v, N.level_of(r[v])), 0) + 1
        out(
            "confusion (grade of noedge frames x level): "
            + "; ".join(
                "%s: " % v + ", ".join("%s->%s %d" % (k[0], k[2], n) for k, n in sorted(cm.items()) if k[1] == v)
                for v in N.VARIANTS
            )
        )
        return verdict

    gv = auc_block(GT, "G (854 set)")
    auc_block(NT, "N (near-miss set)")

    # ---- P
    out("")
    out("### P: pair-pick frames (HUMAN pair comparisons, within-burst pair accuracy, |du| > 0.28 log2)")
    u = pd.read_csv(os.path.join(R1, "frames_u.csv"))
    u = u[u["in_fits"] == 1].copy()
    pa = pd.read_csv(os.path.join(R1, "af", "frames.csv"), low_memory=False)
    precs = pa.to_dict("records")
    ppre = prep(precs)
    pfile = {}
    for j, r in enumerate(precs):
        pfile.setdefault(str(r["file"]), []).append(j)
    PR = []
    for _, r in u.iterrows():
        js = pfile.get(str(r["frame"]), [])
        if len(js) != 1:
            continue
        j = js[0]
        kind, f, _ = ppre[j]
        rec = dict(item=r["item"], u=r["u_log2"], kind=kind, iso=precs[j]["iso"])
        pbase = merged_num(precs[j].get("mg_p_base"))
        pbase = (
            merged_num(precs[j].get("mg_p")) if pbase is None else pbase
        )  # an older table has no Green Detail term: mg_p is the base p
        if precs[j].get("level") not in ("noedge", "overnoise") and pbase is not None:
            kind = "ok"  # the older r1-weights table: the stored RAW columns of the current reader may be absent, its own p is used
            for k in ("today",) + N.VARIANTS:
                rec[k] = float(pbase)
        elif kind in ("noedge", "overnoise"):
            rec["today"] = LOW
            pv = fill_p(ppre[j], fs, M4all, False) if (kind == "noedge" and f is not None) else None
            for v in N.VARIANTS:
                rec[v] = pv[v] if pv else LOW
        else:
            continue
        PR.append(rec)
    PT = pd.DataFrame(PR)
    out(
        "P af table kinds by the current reader: %s; levels: %s"
        % (pd.Series([k[0] for k in ppre]).value_counts().to_dict(), pa["level"].value_counts().to_dict())
    )
    nn = PT[PT["kind"] == "noedge"]
    out(
        "P rows joined %d of %d in-fit frames; noedge rows %d, overnoise rows %d"
        % (len(PT), len(u), len(nn), (PT["kind"] == "overnoise").sum())
    )
    if len(nn) < 20:
        out(
            "WARNING: only %d noedge frames in P: this set cannot show a benefit or a harm of any variant (fewer than about 20)."
            % len(nn)
        )
    out(
        "noedge by ISO band: "
        + ", ".join("%s %d" % (bn, int(bf(nn["iso"].values.astype(float)).sum())) for bn, bf in N.ISO_BANDS)
    )
    uu, bb = PT["u"].values.astype(float), PT["item"].values

    def pacc(sc, ix, lab):
        c, n = pair_acc(sc[ix], uu[ix], lab)
        return c / n if n else np.nan

    sc = {k: PT[k].values.astype(float) for k in ("today",) + N.VARIANTS}
    base = N.boot_ci(lambda ix, lab: pacc(sc["today"], ix, lab), bb, relabel=True)
    out("today: pair accuracy %s over %d pairs" % (N.fmt_ci(base), pair_acc(sc["today"], uu, bb)[1]))
    for v in N.VARIANTS:
        a = N.boot_ci(lambda ix, lab: pacc(sc[v], ix, lab), bb, relabel=True)
        d = N.boot_ci(lambda ix, lab: pacc(sc[v], ix, lab) - pacc(sc["today"], ix, lab), bb, relabel=True)
        out("%s | %s | paired diff %s" % (v, N.fmt_ci(a), N.fmt_ci(d, 4)))

    # ---- kill criterion
    out("")
    out("## Kill criterion (false sharp on >6 px noedge ladder frames > 10 %, or G paired-difference CI below 0)")
    sub = ne
    for v in N.VARIANTS:
        n6, fsl, _, _ = share(sub, v, 6, 1e9)
        out(
            "%s: ladder false sharp (sharp|likely, >6 px) %.1f %% (n %d, agent labels) -> %s; G paired-diff CI below 0: %s"
            % (v, 100 * fsl, n6, "FAIL" if fsl > 0.10 else "ok", "yes" if gv.get(v) else "no")
        )
    with open(os.path.join(OUT, "results.md"), "w") as fh:
        fh.write("\n".join(LINES) + "\n")


def pair_acc(score, u, burst, gap=0.28):
    """within-burst pair accuracy (as notes/eagle/proto/2026-10-13-r1-weights.py): pairs with |du| > gap, the sharper (smaller
    u) should score higher, ties half. -> (correct, n)"""
    c = n = 0.0
    for b in np.unique(burst):
        ix = np.where(burst == b)[0]
        du = u[ix][:, None] - u[ix][None, :]
        ds = score[ix][:, None] - score[ix][None, :]
        m = np.triu(np.abs(du) > gap, 1)
        s = ds * (-du)  # sharper = smaller u: (score_i - score_j) * (u_j - u_i)
        n += m.sum()
        c += (s[m] > 0).sum() + 0.5 * (s[m] == 0).sum()
    return c, n


if __name__ == "__main__":
    sys.exit(main())
