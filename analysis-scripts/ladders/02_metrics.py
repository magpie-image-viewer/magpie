# THROWAWAY spike code (physical defocus ladders, 2026-10-14). Not runtime. numpy and matplotlib only.
"""Steps 3 to 5 of the ladders spike: score every sharpness reading of frames.csv against the PHYSICAL blur-disc
diameter |c| (labels.csv from 01_labels.py) within each focus stack. Writes metrics.md, metrics_stacks.csv and plots to
LADDERS_OUT.

Metrics per stack: pacc_f (pacc on pairs where both frames have a value), pacc_6 and pacc_12 (both |c| below 6 or 12 px), pacc (share of frame pairs with |dlog2 |c|| > 0.28 that the reading orders correctly, a tie counts
0.5), pacc_s (the same on pairs where both frames have |c| < 3 px), Spearman against -|c|, peak-frame error (frames and
the |c| of the frame where the reading peaks). A missing value (NaN) counts as the lowest value of the reading, so a
reading that has no value on a blurred frame is not punished for it and one that has none on a sharp frame is.
Orientation (larger = sharper) is fixed per reading by the sign of its mean Spearman over all labelled stacks; this
uses the physical labels, which is stated here because it is a (one-bit) fit. Group means are means over stacks;
confidence intervals are 2000-draw bootstrap percentiles over stacks (rows 'stack') or over scenes (rows 'scene').
"""

import csv
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ladders_lib as L  # noqa: E402

READINGS = [  # column of frames.csv -> short description
    ("mg_p", "merged11u P(sharp), with the Registered Green Detail term"),
    ("mg_p_base", "merged11u P(sharp) without the Green Detail term"),
    ("fa_p", "focus-aware P(sharp) (library model)"),
    ("gd_z", "Registered Green Detail z score (Burst Registration crop, where registered)"),
    ("gd_rel", "Green Detail relative to the burst reference"),
    ("raw_ew_x", "RAW Edge Width x_E (minus log2 edge width)"),
    ("raw_ew_core", "RAW Edge Width core share"),
    ("raw_ew_share", "RAW Edge Width zone share"),
    ("raw_ms", "RAW window mean slope"),
    ("raw_a", "Frame Noise slope a (control, no sharpness information expected)"),
    ("box_lapn", "AF box normalised Laplacian"),
    ("box_std", "AF box standard deviation"),
    ("box_es40", "AF box edge spread at 40"),
    ("es", "AF box edge spread (es)"),
    ("lib_hf_snr", "library high-frequency SNR"),
    ("blur_px", "Blur Meter length px (motion blur meter; lower = sharper)"),
]
BANDS = [("ISO<1600", 0, 1600), ("ISO1600-5000", 1600, 5001), ("ISO>=6400", 6400, 10**9)]
CBINS = [(0, 1.5), (1.5, 3), (3, 6), (6, 12), (12, 1e9)]
SAT_EDGES = [0, 1.5, 3, 6, 12, 24, 48, 96, 200]
DLOG = 0.28  # minimum |dlog2 |c|| of a pair
DRAWS = 2000
rng = np.random.default_rng(14)


def ranks(v):
    """Average ranks of v with NaN counted as the lowest value (all NaN tie at the bottom)."""
    x = np.where(np.isfinite(v), v, -np.inf)
    order = np.argsort(x, kind="stable")
    r = np.empty(len(x))
    r[order] = np.arange(len(x))
    for u in np.unique(x):  # ties get the mean rank
        m = x == u
        if m.sum() > 1:
            r[m] = r[m].mean()
    return r


def spearman(a, b):
    ra, rb = ranks(a), ranks(b)
    if ra.std() == 0 or rb.std() == 0:
        return float("nan")
    return float(np.corrcoef(ra, rb)[0, 1])


def pair_idx(a):
    """Index arrays (i, j) of the frame pairs of one stack with |dlog2 |c|| > DLOG, plus a flag for both |c| < 3 px."""
    la = np.log2(np.maximum(a, 0.05))
    i, j = np.triu_indices(len(a), 1)
    m = np.abs(la[i] - la[j]) > DLOG
    i, j = i[m], j[m]
    return i, j, (a[i] < 3) & (a[j] < 3)


def pair_correct(x, a, i, j):
    """Per pair: 1 when the reading ranks the frame with the smaller |c| higher, 0.5 on a tie, 0 otherwise."""
    xi = np.where(np.isfinite(x), x, -np.inf)
    sgn = np.where(a[i] < a[j], 1.0, -1.0)  # +1: frame i is sharper
    d = np.where(np.isfinite(xi[i]) | np.isfinite(xi[j]), xi[i] - xi[j], 0.0)
    d = np.where(np.isnan(d), 0.0, d)
    d = np.where(np.isinf(d), np.sign(d), d)
    return np.where(d == 0, 0.5, (d * sgn > 0).astype(float))


def boot(vals, groups, by, rows=None):
    """Mean and 95 % bootstrap CI of vals (one per stack, NaN skipped), resampling stacks (by='stack') or scenes (by=
    'scene': the stack values of a scene are averaged first)."""
    vals, groups = np.asarray(vals, float), np.asarray(groups)
    m = np.isfinite(vals)
    vals, groups = vals[m], groups[m]
    if len(vals) == 0:
        return float("nan"), float("nan"), float("nan"), 0
    if by == "scene":
        u = np.unique(groups)
        units = np.array([vals[groups == g].mean() for g in u])
    else:
        units = vals
    bs = np.array([units[rng.integers(0, len(units), len(units))].mean() for _ in range(DRAWS)])
    return float(units.mean()), float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5)), len(units)


def fmt(t, d=3):
    if not np.isfinite(t[0]):
        return "n/a"
    return "%.*f [%.*f, %.*f] n=%d" % (d, t[0], d, t[1], d, t[2], t[3])


def main():
    rows = L.load_frames()
    by_path = {"%s/%s" % (r["dir"], r["file"]): r for r in rows}
    labs = list(csv.DictReader(open(os.path.join(L.OUT_DIR, "labels.csv"))))
    stacks = {}
    for q in labs:
        stacks.setdefault(int(q["stack"]), []).append(q)
    out = []

    def w(s=""):
        out.append(s)
        print(s)

    # collect labelled ladder stacks
    S = []
    for si, qs in sorted(stacks.items()):
        if len(qs) < L.MIN_STACK or qs[0]["c_px_signed"] == "":
            continue
        c = np.array([float(q["c_px_signed"]) for q in qs])
        rr = [by_path[q["path"]] for q in qs]
        S.append(
            dict(
                stack=si,
                scene=int(qs[0]["scene"]),
                iso=int(qs[0]["iso"]),
                fnum=float(qs[0]["fnum"]),
                fl=float(qs[0]["fl_mm"]),
                lens=rr[0]["LensModel"],
                c=c,
                a=np.abs(c),
                rr=rr,
                level=[r["level"] for r in rr],
                x={k: np.array([L.fnum_of(r, k) for r in rr]) for k, _ in READINGS},
            )
        )
    for s in S:  # gd_z only on registered frames
        reg = np.array([L.fnum_of(r, "rgd_ok") == 1 for r in s["rr"]])
        s["x"]["gd_z"] = np.where(reg, s["x"]["gd_z"], np.nan)
        s["x"]["gd_rel"] = np.where(reg, s["x"]["gd_rel"], np.nan)
    w("# Ladders spike: readings vs physical blur disc |c| (agent-made physical labels, not user ratings)")
    w("")
    w(
        "labelled stacks: %d (scenes %d), frames %d"
        % (len(S), len({s["scene"] for s in S}), sum(len(s["c"]) for s in S))
    )

    # orientation
    orient = {}
    w("")
    w("## Reading coverage and orientation")
    w(
        "reading: share of labelled frames with a value, mean within-stack Spearman with -|c| as measured (sign sets the orientation), orientation used"
    )
    for k, desc in READINGS:
        cov = np.mean(np.concatenate([np.isfinite(s["x"][k]) for s in S]))
        sp = np.nanmean([spearman(s["x"][k], -s["a"]) for s in S])
        orient[k] = 1.0 if (not np.isfinite(sp) or sp >= 0) else -1.0
        w(
            "- %s (%s): coverage %.1f %%, Spearman %+.3f, used %s"
            % (k, desc, cov * 100, sp, "as is" if orient[k] > 0 else "flipped")
        )
    for s in S:
        for k in orient:
            s["x"][k] = s["x"][k] * orient[k]

    # per-stack metrics
    M = {k: {} for k, _ in READINGS}
    recs = []
    for s in S:
        i, j, sharp = pair_idx(s["a"])
        s["npairs"], s["npairs_s"] = len(i), int(sharp.sum())
        kt = int(np.argmin(s["a"]))
        for k, _ in READINGS:
            x = s["x"][k]
            pc = pair_correct(x, s["a"], i, j)
            fin = np.isfinite(x[i]) & np.isfinite(x[j])
            n6 = (s["a"][i] < 6) & (s["a"][j] < 6)
            n12 = (s["a"][i] < 12) & (s["a"][j] < 12)
            m = dict(
                pacc=pc.mean() if len(pc) else np.nan,
                pacc_s=pc[sharp].mean() if sharp.any() else np.nan,
                spear=spearman(x, -s["a"]),
                pacc_f=pc[fin].mean() if fin.any() else np.nan,
                pacc_6=pc[n6].mean() if n6.any() else np.nan,
                pacc_12=pc[n12].mean() if n12.any() else np.nan,
            )
            xp = np.where(np.isfinite(x), x, -np.inf)
            kp = int(np.argmax(xp)) if np.isfinite(x).any() else -1
            m["peak_err_fr"] = abs(kp - kt) if kp >= 0 else np.nan
            m["peak_err_px"] = s["a"][kp] if kp >= 0 else np.nan
            s.setdefault("m", {})[k] = m
            recs.append(
                [
                    s["stack"],
                    s["scene"],
                    s["iso"],
                    s["fnum"],
                    k,
                    "%.4f" % m["pacc"],
                    "%.4f" % m["pacc_s"] if np.isfinite(m["pacc_s"]) else "",
                    "%.4f" % m["spear"] if np.isfinite(m["spear"]) else "",
                    m["peak_err_fr"],
                    "%.2f" % m["peak_err_px"] if np.isfinite(m["peak_err_px"]) else "",
                ]
            )
        s["pairs"] = (i, j, sharp)
    with open(os.path.join(L.OUT_DIR, "metrics_stacks.csv"), "w", newline="") as fh:
        cw = csv.writer(fh)
        cw.writerow(
            ["stack", "scene", "iso", "fnum", "reading", "pacc", "pacc_s", "spearman", "peak_err_frames", "peak_err_px"]
        )
        cw.writerows(recs)

    # step 5: can the test see differences
    w("")
    w("## Test visibility: |c| range per stack, frames and pairs at the sharp end")
    for lk in sorted({(s["lens"], s["fnum"]) for s in S}):
        ss = [s for s in S if (s["lens"], s["fnum"]) == lk]
        mn = np.array([s["a"].min() for s in ss])
        mx = np.array([s["a"].max() for s in ss])
        n3 = np.array([(s["a"] < 3).sum() for s in ss])
        n15 = np.array([(s["a"] < 1.5).sum() for s in ss])
        w(
            "- %s f/%g: %d stacks, %d frames; min |c| per stack median %.2f px (range %.2f-%.2f); max |c| median %.0f px; frames below 3 px per stack median %d (total %d, stacks with none %d); below 1.5 px total %d; pairs total %d, pairs both below 3 px total %d (stacks with at least one: %d)"
            % (
                lk[0],
                lk[1],
                len(ss),
                sum(len(s["a"]) for s in ss),
                np.median(mn),
                mn.min(),
                mn.max(),
                np.median(mx),
                np.median(n3),
                n3.sum(),
                (n3 == 0).sum(),
                n15.sum(),
                sum(s["npairs"] for s in ss),
                sum(s["npairs_s"] for s in ss),
                sum(s["npairs_s"] > 0 for s in ss),
            )
        )
    allc = np.concatenate([s["a"] for s in S])
    w(
        "- all labelled frames: %d; |c| below 1.5 px %d, 1.5-3 px %d, 3-6 px %d, 6-12 px %d, above 12 px %d"
        % (len(allc), *[int(((allc >= lo) & (allc < hi)).sum()) for lo, hi in CBINS])
    )
    w(
        "- smallest step of |c| between neighbouring frames near the peak (median over stacks): %.1f px"
        % np.median(
            [np.abs(np.diff(s["c"]))[max(0, int(np.argmin(s["a"])) - 1) : int(np.argmin(s["a"])) + 1].mean() for s in S]
        )
    )

    # grouped tables
    def groups_of():
        g = [("all", lambda s: True)]
        g += [(n, (lambda s, lo=lo, hi=hi: lo <= s["iso"] < hi)) for n, lo, hi in BANDS]
        for iso in sorted({s["iso"] for s in S}):
            g.append(("ISO %d" % iso, (lambda s, iso=iso: s["iso"] == iso)))
        for lk in sorted({(s["lens"], s["fnum"]) for s in S}):
            g.append(
                (
                    "%s f/%g" % (lk[0].split()[0].replace("RF", "RF "), lk[1]),
                    (lambda s, lk=lk: (s["lens"], s["fnum"]) == lk),
                )
            )
        return g

    G = groups_of()
    names = [k for k, _ in READINGS]
    for metric, title in [
        ("pacc", "Pair accuracy pacc (|dlog2 c| > 0.28; chance 0.5)"),
        ("pacc_s", "Sharp-end pair accuracy pacc_s (both |c| < 3 px)"),
        ("pacc_6", "Near-peak pair accuracy pacc_6 (both |c| < 6 px)"),
        ("pacc_12", "Near-peak pair accuracy pacc_12 (both |c| < 12 px)"),
        ("pacc_f", "Pair accuracy on pairs where both frames have a value (pacc_f)"),
        ("spear", "Within-stack Spearman with -|c|"),
        ("peak_err_fr", "Peak-frame error in frames (reading argmax vs |c| minimum)"),
        ("peak_err_px", "|c| in px at the frame where the reading peaks"),
    ]:
        w("")
        w("## %s, mean over stacks [bootstrap 95 %% CI over stacks] n=stacks" % title)
        for gn, gf in G:
            ss = [s for s in S if gf(s)]
            if not ss:
                continue
            w("### %s (%d stacks, %d scenes)" % (gn, len(ss), len({s["scene"] for s in ss})))
            for k in names:
                v = [s["m"][k][metric] for s in ss]
                w("- %s: %s" % (k, fmt(boot(v, [s["scene"] for s in ss], "stack"), 2 if "err" in metric else 3)))
    # scene-level CI for the all-group pacc
    w("")
    w("## pacc over all stacks, scene-level bootstrap (stacks of a scene averaged first)")
    for k in names:
        w("- %s: %s" % (k, fmt(boot([s["m"][k]["pacc"] for s in S], [s["scene"] for s in S], "scene"))))

    # paired differences
    w("")
    w("## Paired differences of pacc on the same pairs (A minus B), stack-level and scene-level bootstrap")
    pairs = [
        ("mg_p", "mg_p_base"),
        ("mg_p", "fa_p"),
        ("gd_z", "mg_p"),
        ("gd_z", "mg_p_base"),
        ("gd_z", "raw_ew_x"),
        ("gd_z", "box_lapn"),
        ("raw_ew_x", "mg_p_base"),
        ("mg_p_base", "fa_p"),
        ("box_lapn", "mg_p_base"),
    ]
    for a, b in pairs:
        w("### %s minus %s" % (a, b))
        for gn, gf in G[:4] + [x for x in G if x[0].startswith("RF")]:
            ss = [s for s in S if gf(s)]
            d = [s["m"][a]["pacc"] - s["m"][b]["pacc"] for s in ss]
            gs = [s["scene"] for s in ss]
            w("- %s: stack %s | scene %s" % (gn, fmt(boot(d, gs, "stack")), fmt(boot(d, gs, "scene"))))

    # saturation: pooled pacc of pairs with both |c| >= edge
    w("")
    w(
        "## Saturation: pooled pair accuracy over pairs with both |c| >= edge (all labelled stacks); sat = first edge where it drops under 0.60 (with at least 300 pairs)"
    )
    w("edges px: %s" % SAT_EDGES)
    for k in names:
        vals, cnt = [], []
        for e in SAT_EDGES:
            tot, n = 0.0, 0
            for s in S:
                i, j, _ = s["pairs"]
                m = (s["a"][i] >= e) & (s["a"][j] >= e)
                if m.any():
                    pc = pair_correct(s["x"][k], s["a"], i[m], j[m])
                    tot += pc.sum()
                    n += len(pc)
            vals.append(tot / n if n else np.nan)
            cnt.append(n)
        sat = next((e for e, v, n in zip(SAT_EDGES, vals, cnt) if n >= 300 and np.isfinite(v) and v < 0.60), None)
        w(
            "- %s: %s; sat at %s"
            % (k, " ".join("%.2f" % v for v in vals), "%g px" % sat if sat is not None else "not within range")
        )
    w("(pairs per edge: %s)" % cnt)
    for gn, gf in [x for x in G if x[0] in ("ISO<1600", "ISO1600-5000", "ISO>=6400")]:
        w("### saturation by band %s" % gn)
        for k in ("mg_p", "mg_p_base", "gd_z", "raw_ew_x", "box_lapn"):
            vals = []
            for e in SAT_EDGES:
                tot, n = 0.0, 0
                for s in S:
                    if not gf(s):
                        continue
                    i, j, _ = s["pairs"]
                    m = (s["a"][i] >= e) & (s["a"][j] >= e)
                    if m.any():
                        pc = pair_correct(s["x"][k], s["a"], i[m], j[m])
                        tot += pc.sum()
                        n += len(pc)
                vals.append(tot / n if n >= 100 else np.nan)
            w("- %s: %s" % (k, " ".join("%.2f" % v for v in vals)))

    # level vs c
    w("")
    w("## Level (af_field frame level) share by |c| bin")
    levels = ["sharp", "likely", "unsure", "noedge", "overnoise", "nodata"]
    for gn, gf in [
        x
        for x in G
        if x[0] == "all"
        or x[0].startswith("ISO")
        and "<" in x[0]
        or x[0].startswith("ISO")
        and ">" in x[0]
        or x[0] == "ISO1600-5000"
    ]:
        w("### %s" % gn)
        if not any(gf(s) for s in S):
            w("- (no stacks)")
            continue
        lv = np.concatenate([np.array(s["level"]) for s in S if gf(s)])
        ac = np.concatenate([s["a"] for s in S if gf(s)])
        for lo, hi in CBINS:
            m = (ac >= lo) & (ac < hi)
            if not m.any():
                continue
            w(
                "- |c| %g-%s px (%d frames): %s"
                % (
                    lo,
                    "%g" % hi if hi < 1e8 else "inf",
                    m.sum(),
                    ", ".join("%s %.1f %%" % (l, 100.0 * (lv[m] == l).mean()) for l in levels),
                )
            )

    # plots for one scene
    plot_scene(S)
    with open(os.path.join(L.OUT_DIR, "metrics.md"), "w") as fh:
        fh.write("\n".join(out) + "\n")


def plot_scene(S, scene=2):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ss = [s for s in S if s["scene"] == scene]
    if not ss:
        return
    isos = sorted({s["iso"] for s in ss})
    cmap = plt.get_cmap("viridis")
    cols = {iso: cmap(n / max(1, len(isos) - 1)) for n, iso in enumerate(isos)}
    show = ["gd_z", "mg_p", "mg_p_base", "raw_ew_x", "box_lapn", "blur_px"]
    fig, axs = plt.subplots(2, 3, figsize=(19.2, 10.8))
    for ax, k in zip(axs.ravel(), show):
        for s in ss:
            x = s["x"][k]
            o = np.argsort(s["c"])
            ax.plot(s["c"][o], x[o], "-o", ms=3, lw=1, color=cols[s["iso"]], label="ISO %d" % s["iso"])
        ax.set_xscale("symlog", linthresh=3)
        ax.axvspan(-3, 3, color="0.9", zorder=0)
        ax.set_title("%s (scene %d)" % (k, scene))
        ax.set_xlabel("signed blur disc c (px); grey = |c| < 3 px")
    h, l = axs[0, 0].get_legend_handles_labels()
    seen = {}
    for a, b in zip(h, l):
        seen.setdefault(b, a)
    axs[0, 0].legend(seen.values(), seen.keys(), fontsize=8)
    fig.tight_layout()
    fig.savefig(os.path.join(L.OUT_DIR, "scene%d_readings_vs_c.png" % scene), dpi=100)
    plt.close(fig)


if __name__ == "__main__":
    main()
