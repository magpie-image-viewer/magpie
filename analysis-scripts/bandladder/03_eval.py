# THROWAWAY spike code (Band Ladder / Band Shape, 2026-10-14). Not runtime. numpy and pandas only.
"""Evaluation step of the Band Ladder spike. Within-stack pair accuracy of the Band Ladder, Band Shape, fine-only and
coarse-only readings (bl_lib, from af_features.csv of 02_features.py) against the baselines of the existing frames.csv
(gd_z, box_std, raw_ew_share, mg_p) and a RAW contrast stand-in (raw_std), per ISO, on the fixed AF-box zone at 288 px and
576 px. Labels are the PHYSICAL (agent-made) blur-disc labels of the ladders spike (labels.csv, variant A) or the variant-B
labels (z from the box_std peak; written by run_varB.sh to scratch). No user rating is read.

Metric (as analysis-scripts/ladders/02_metrics.py): the pairs of one stack whose |c| differ by more than 0.28 in log2
(|c| floored at 0.05 px); a pair is correct when the reading ranks the smaller |c| higher, a tie counts 0.5, a missing value
counts as the lowest. The accuracy of an ISO group is the pooled share over its pairs (all pairs, both |c| under 6 px, both
under 3 px). The 95 % CI is a 2000-draw stack bootstrap (stacks resampled with replacement); paired differences use the
same resampled stacks and the same pairs. Noise (a, b) is pooled per stack (median of raw_a_used and raw_bg over the stack).
Contrast jitter: a per-frame gain g, log-uniform in [0.8, 1.25] (seeded), multiplies the signal contrast: the excess band
powers (and the excess variance of raw_std, and gd_z, which is excess over noise) scale by g^2, box_std by g; the noise is
untouched. Seed 0 is the main run, seeds 1-4 check it.

Run: python 03_eval.py [A|B]   (env MAGPIE_DATA) ; writes results_<variant>.md and per-stack CSVs to $MAGPIE_DATA/_scratch/bandladder
"""

import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bl_lib as B  # noqa: E402

DATA = os.environ["MAGPIE_DATA"]
SCR = os.path.join(DATA, "_scratch")
OUT = os.path.join(SCR, "bandladder")
CARDS = {"1014": "card-1014", "1014b": "card-1014b"}
ISOS = (6400, 12800, 25600, 51200)
GROUPS = {"6400": (6400,), "12800": (12800,), "25600": (25600,), "51200": (51200,), "12800+25600": (12800, 25600)}
DLOG = 0.28  # minimum |dlog2 |c|| of a pair
DRAWS = 2000
JIT = (0.8, 1.25)
SUBSETS = ("all", "lt6", "lt3")
COLS = {"all": (0, 1), "lt6": (2, 3), "lt3": (4, 5)}  # (correct, pairs) columns of the per-stack arrays
BASE = ("gd_z", "box_std", "raw_ew_share", "mg_p")
BANDS = (
    "band_ladder",
    "band_shape",
    "fine_only",
    "coarse_only",
    "band_ladder_w",
    "band_ladder_perframe",
    "band_shape_neg",
    "oct0",
    "oct1",
    "oct2",
    "oct3",
    "oct4",
)


def pair_idx(a):
    la = np.log2(np.maximum(a, 0.05))
    i, j = np.triu_indices(len(a), 1)
    m = np.abs(la[i] - la[j]) > DLOG
    return i[m], j[m]


def pair_correct(x, a, i, j):
    """1 when the reading ranks the smaller |c| higher, 0.5 on a tie, 0 otherwise; NaN counts as the lowest value."""
    xi = np.where(np.isfinite(x), x, -np.inf)
    sgn = np.where(a[i] < a[j], 1.0, -1.0)
    with np.errstate(invalid="ignore"):
        d = xi[i] - xi[j]
    d = np.where(np.isnan(d), 0.0, d)  # -inf - -inf: both missing, a tie
    return np.where(d == 0, 0.5, (d * sgn > 0).astype(float))


def ranks(v):
    x = np.where(np.isfinite(v), v, -np.inf)
    order = np.argsort(x, kind="stable")
    r = np.empty(len(x))
    r[order] = np.arange(len(x))
    for u in np.unique(x):
        m = x == u
        if m.sum() > 1:
            r[m] = r[m].mean()
    return r


def spearman(a, b):
    ra, rb = ranks(a), ranks(b)
    if ra.std() == 0 or rb.std() == 0:
        return float("nan")
    return float(np.corrcoef(ra, rb)[0, 1])


def load_stacks(variant):
    """List of stack dicts for ISOS: frame table columns, |c|, features per zone, pooled noise."""
    feat = pd.read_csv(os.path.join(OUT, "af_features.csv"))
    cal = json.load(open(os.path.join(OUT, "calibration.json")))
    stacks = []
    for card, d in CARDS.items():
        fr = pd.read_csv(os.path.join(SCR, d, "field-out", "frames.csv"), low_memory=False)
        fr["path"] = fr["dir"] + "/" + fr["file"]
        lp = (
            os.path.join(SCR, d, "ladders", "labels.csv")
            if variant == "A"
            else os.path.join(OUT, "varB-" + card, "labels.csv")
        )
        lab = pd.read_csv(lp)
        lab = lab[lab.c_px_signed.notna() & lab.iso.isin(ISOS)]
        t = lab.merge(
            fr[["path", "gd_z", "rgd_ok", "box_std", "raw_ew_share", "mg_p", "raw_a_used", "raw_bg"]], on="path"
        )
        t["stem"] = t["path"].str.extract(r"/([^/]+)\.CR3$")[0]
        t["c"] = t["c_px_signed"].abs()
        t["gd_z"] = np.where(t["rgd_ok"] == 1, t["gd_z"], np.nan)
        for zone in B.ZONES:
            f = feat[(feat.card == card) & (feat.zone == zone)].set_index("stem")
            for col in ["E%d" % k for k in range(B.NOCT)] + ["mloc", "m", "vs", "sat"]:
                t["%s_%d" % (col, zone)] = t["stem"].map(f[col])
        for sid, g in t.groupby("stack"):
            g = g.sort_values("idx")
            if len(g) < 14 or g["E0_288"].isna().any():
                continue
            stacks.append(
                dict(
                    card=card,
                    stack=int(sid),
                    scene=int(g.scene.iloc[0]),
                    iso=int(g.iso.iloc[0]),
                    fnum=float(g.fnum.iloc[0]),
                    g=g.reset_index(drop=True),
                )
            )
    return stacks, cal


def stack_readings(st, zone, cal, seed, perframe_ok=True):
    """dict name -> score array (higher = sharper) for one stack and zone. seed None = no jitter."""
    g = st["g"]
    n = len(g)
    gain = None
    if seed is not None:
        gain = np.exp(
            np.random.default_rng(1000 * seed + st["stack"] + (0 if st["card"] == "1014" else 50000)).uniform(
                np.log(JIT[0]), np.log(JIT[1]), n
            )
        )
    E = g[["E%d_%d" % (k, zone) for k in range(B.NOCT)]].to_numpy()
    mloc, m, vs = g["mloc_%d" % zone].to_numpy(), g["m_%d" % zone].to_numpy(), g["vs_%d" % zone].to_numpy()
    a_p, b_p = float(np.median(g.raw_a_used)), float(np.median(g.raw_bg))
    gk, rel = np.array(cal[str(zone)]["g"]), np.array(cal[str(zone)]["relsd"])
    x, P, sd = B.octave_x(E, mloc, m, a_p, b_p, gk, rel, gain)
    out = B.readings(x, P, sd)
    xf, _, _ = B.octave_x(
        E, mloc, m, g.raw_a_used.to_numpy(), g.raw_bg.to_numpy(), gk, rel, gain
    )  # per-frame noise line
    out["band_ladder_perframe"] = (xf - np.median(xf, axis=0)).sum(axis=1)
    v = 2.0 * (a_p * mloc + b_p)
    ex = vs - v
    if gain is not None:
        ex = ex * gain**2
    out["band_shape_neg"] = -out["band_shape"]  # diagnostic: the opposite sign of the note definition
    out["raw_std"] = np.sqrt(np.maximum(ex, 0.0)) / m
    jg = np.ones(n) if gain is None else gain
    out["gd_z"] = g.gd_z.to_numpy() * jg**2
    out["box_std"] = g.box_std.to_numpy() * jg
    out["raw_ew_share"] = g.raw_ew_share.to_numpy()
    out["mg_p"] = g.mg_p.to_numpy()
    return out


def evaluate(stacks, cal, zone, seed, orient):
    """per reading: array (n_stacks, 6) of correct/pairs counts, and per-stack peak |c|"""
    names = None
    res, peak = {}, {}
    for si, st in enumerate(stacks):
        a = st["g"]["c"].to_numpy()
        i, j = pair_idx(a)
        n6 = (a[i] < 6) & (a[j] < 6)
        n3 = (a[i] < 3) & (a[j] < 3)
        rd = stack_readings(st, zone, cal, seed)
        if names is None:
            names = list(rd)
            res = {k: np.zeros((len(stacks), 6)) for k in names}
            peak = {k: np.full(len(stacks), np.nan) for k in names}
        for k, x in rd.items():
            x = x * orient.get(k, 1.0)
            pc = pair_correct(x, a, i, j)
            res[k][si] = [pc.sum(), len(pc), pc[n6].sum(), n6.sum(), pc[n3].sum(), n3.sum()]
            xp = np.where(np.isfinite(x), x, -np.inf)
            if np.isfinite(x).any():
                top = xp >= xp.max() - 1e-12
                peak[k][si] = a[top].mean()  # |c| at the argmax; frames tied at the maximum are averaged
    return res, peak


def orientation(stacks, cal):
    """larger = sharper for every reading: the sign of the mean within-stack Spearman with -|c| (one bit per reading)"""
    sp = {}
    for st in stacks:
        rd = stack_readings(st, 288, cal, None)
        a = st["g"]["c"].to_numpy()
        for k, x in rd.items():
            sp.setdefault(k, []).append(spearman(x, -a))
    # fixed orientation: every reading as the note defines it (larger = sharper); the measured sign is only reported
    return {k: 1.0 for k in sp}, {k: float(np.nanmean(v)) for k, v in sp.items()}


class Boot:
    """stack bootstrap draws for one group of stacks, shared by all readings so differences are paired"""

    def __init__(self, idx, rng):
        self.idx = idx
        self.draws = rng.integers(0, len(idx), (DRAWS, len(idx))) if len(idx) else None

    def ratio(self, arr, sub):
        c, n = COLS[sub]
        a = arr[self.idx]
        pt = a[:, c].sum() / a[:, n].sum() if a[:, n].sum() > 0 else np.nan
        if self.draws is None or a[:, n].sum() == 0:
            return pt, np.nan, np.nan
        sc, sn = a[:, c][self.draws].sum(1), a[:, n][self.draws].sum(1)
        ok = sn > 0
        bs = sc[ok] / sn[ok]
        return pt, np.percentile(bs, 2.5), np.percentile(bs, 97.5)

    def diff(self, arr_a, arr_b, sub):
        c, n = COLS[sub]
        a, b = arr_a[self.idx], arr_b[self.idx]
        tn = a[:, n].sum()
        if tn == 0:
            return np.nan, np.nan, np.nan
        pt = (a[:, c].sum() - b[:, c].sum()) / tn
        sn = a[:, n][self.draws].sum(1)
        ok = sn > 0
        bs = ((a[:, c][self.draws].sum(1) - b[:, c][self.draws].sum(1))[ok]) / sn[ok]
        return pt, np.percentile(bs, 2.5), np.percentile(bs, 97.5)


def fmt(t):
    if not np.isfinite(t[0]):
        return "n/a"
    return "%.3f [%.3f, %.3f]" % t


def main():
    variant = sys.argv[1] if len(sys.argv) > 1 else "A"
    stacks, cal = load_stacks(variant)
    orient, spm = orientation(stacks, cal)
    rng = np.random.default_rng(7)
    iso_of = np.array([s["iso"] for s in stacks])
    boots = {gname: Boot(np.where(np.isin(iso_of, isos))[0], rng) for gname, isos in GROUPS.items()}
    lines = []

    def w(s=""):
        lines.append(s)
        print(s)

    w("# Band Ladder spike, labels: physical (agent-made), variant %s" % variant)
    w("")
    w("- stacks %d, frames %d" % (len(stacks), sum(len(s["g"]) for s in stacks)))
    for gname, isos in GROUPS.items():
        idx = boots[gname].idx
        sel = [stacks[i] for i in idx]
        w(
            "- ISO %s: %d stacks, %d scenes, %d frames; f-numbers %s"
            % (
                gname,
                len(sel),
                len({(s["card"], s["scene"]) for s in sel}),
                sum(len(s["g"]) for s in sel),
                sorted({s["fnum"] for s in sel}),
            )
        )
    w(
        "- orientation (mean within-stack Spearman with -|c| of the raw reading, 288 px): "
        + ", ".join(
            "%s %+.2f" % (k, v)
            for k, v in spm.items()
            if k in BASE + ("band_ladder", "band_shape", "fine_only", "coarse_only", "raw_std")
        )
    )
    w(
        "- orientation is NOT flipped by data: every reading is scored as the note defines it (larger = sharper); band_shape_neg is its opposite sign, as a diagnostic"
    )
    w("")
    allres = {}
    for zone in B.ZONES:
        for seed in (None, 0, 1, 2, 3, 4):
            allres[(zone, seed)] = evaluate(stacks, cal, zone, seed, orient)
    names = list(allres[(288, None)][0])
    show = list(BANDS) + ["raw_std"] + list(BASE)

    def table(zone, seed, tag):
        res, _ = allres[(zone, seed)]
        w("## %s, zone %d px" % (tag, zone))
        for gname in GROUPS:
            bt = boots[gname]
            n_st = {s: int((res["gd_z"][bt.idx][:, COLS[s][1]] > 0).sum()) for s in SUBSETS}
            n_pr = {s: int(res["gd_z"][bt.idx][:, COLS[s][1]].sum()) for s in SUBSETS}
            w(
                "- ISO %s: all pairs %d (%d stacks), under 6 px %d (%d stacks), under 3 px %d (%d stacks)"
                % (gname, n_pr["all"], n_st["all"], n_pr["lt6"], n_st["lt6"], n_pr["lt3"], n_st["lt3"])
            )
            for k in show:
                w(
                    "  - %s: all %s; <6 px %s; <3 px %s"
                    % (k, fmt(bt.ratio(res[k], "all")), fmt(bt.ratio(res[k], "lt6")), fmt(bt.ratio(res[k], "lt3")))
                )
        w("")

    table(288, None, "No jitter")
    table(576, None, "No jitter")
    w("# Paired differences (same pairs, same resampled stacks)")
    comps = [
        ("band_ladder", "box_std", "all"),
        ("band_ladder", "gd_z", "lt6"),
        ("band_shape", "box_std", "all"),
        ("band_ladder", "box_std", "lt6"),
        ("band_shape", "gd_z", "lt6"),
        ("fine_only", "gd_z", "lt6"),
        ("coarse_only", "box_std", "all"),
        ("band_ladder_w", "box_std", "all"),
        ("band_ladder_w", "gd_z", "lt6"),
        ("band_ladder_perframe", "band_ladder", "all"),
        ("band_ladder_perframe", "band_ladder", "lt6"),
    ]
    for zone in B.ZONES:
        res, _ = allres[(zone, None)]
        w("## No jitter, zone %d px: A minus B (accuracy difference on the pairs of the subset)" % zone)
        for gname in GROUPS:
            for ka, kb, sub in comps:
                w(
                    "- ISO %s, %s - %s, %s pairs: %s"
                    % (gname, ka, kb, sub, fmt(boots[gname].diff(res[ka], res[kb], sub)))
                )
        w("")
    table(288, 0, "Contrast jitter seed 0 (gain 0.8-1.25)")
    table(576, 0, "Contrast jitter seed 0 (gain 0.8-1.25)")
    w("# Jitter paired differences")
    for zone in B.ZONES:
        res, _ = allres[(zone, 0)]
        w("## Jitter seed 0, zone %d px" % zone)
        for gname in GROUPS:
            for ka, kb, sub in comps[:8]:
                w(
                    "- ISO %s, %s - %s, %s pairs: %s"
                    % (gname, ka, kb, sub, fmt(boots[gname].diff(res[ka], res[kb], sub)))
                )
        w("")
    w("## Jitter seeds 0-4, band_shape - box_std (all pairs), point estimates")
    for zone in B.ZONES:
        for gname in GROUPS:
            pts = [
                boots[gname].diff(allres[(zone, s)][0]["band_shape"], allres[(zone, s)][0]["box_std"], "all")[0]
                for s in range(5)
            ]
            ptl = [
                boots[gname].diff(allres[(zone, s)][0]["band_ladder"], allres[(zone, s)][0]["box_std"], "all")[0]
                for s in range(5)
            ]
            w(
                "- zone %d ISO %s: band_shape - box_std %s (min %.3f); band_ladder - box_std %s"
                % (zone, gname, ", ".join("%+.3f" % p for p in pts), min(pts), ", ".join("%+.3f" % p for p in ptl))
            )
    w("")
    # top-1 peak error
    w(
        "# Top-1 peak error: |c| (px) at the reading's argmax, per stack (frames tied at the maximum averaged), zone 288 px, no jitter"
    )
    _, peak = allres[(288, None)]
    w("- chance level: mean |c| of all frames of the stack, median over stacks per ISO group, shown as 'chance'")
    for gname in GROUPS:
        idx = boots[gname].idx
        ch = np.array([stacks[i]["g"]["c"].mean() for i in idx])
        mn = np.array([stacks[i]["g"]["c"].min() for i in idx])
        w(
            "- ISO %s (%d stacks): chance median %.1f px; best possible (min |c| of the stack) median %.1f px"
            % (gname, len(idx), np.median(ch), np.median(mn))
        )
        for k in [
            "band_ladder",
            "band_shape",
            "band_shape_neg",
            "fine_only",
            "coarse_only",
            "band_ladder_w",
            "raw_std",
        ] + list(BASE):
            v = peak[k][idx]
            fin = v[np.isfinite(v)]
            if len(fin):
                w(
                    "  - %s: median %.1f px, mean %.1f, share under 3 px %.2f, under 6 px %.2f, under 12 px %.2f (n %d)"
                    % (k, np.median(fin), fin.mean(), (fin < 3).mean(), (fin < 6).mean(), (fin < 12).mean(), len(fin))
                )
    # kill criteria
    w("")
    w("# Kill criteria of the eagle note (zone 288 px, the note's zone; 576 px in brackets)")
    for zone in B.ZONES:
        res0, _ = allres[(zone, None)]
        resj, _ = allres[(zone, 0)]
        d1 = boots["25600"].diff(res0["band_ladder"], res0["box_std"], "all")
        d2 = boots["12800+25600"].diff(res0["band_ladder"], res0["gd_z"], "lt6")
        d3 = boots["25600"].diff(resj["band_shape"], resj["box_std"], "all")
        d4 = boots["12800+25600"].diff(resj["band_shape"], resj["box_std"], "all")
        w("## zone %d" % zone)
        w(
            "- Band Ladder kill 1 (under box_std - 0.02 on all pairs at 25600): diff %s; %s"
            % (fmt(d1), "FAIL (killed)" if d1[0] < -0.02 else "PASS")
        )
        w(
            "- Band Ladder kill 2 (under gd_z - 0.03 on pairs under 6 px, 12800 + 25600 pooled): diff %s; %s"
            % (fmt(d2), "FAIL (killed)" if d2[0] < -0.03 else "PASS")
        )
        w(
            "- Band Shape kill (with jitter, not 0.05 or more above jittered box_std on all pairs): at 25600 diff %s; %s. At 12800+25600 pooled %s"
            % (fmt(d3), "PASS" if d3[0] >= 0.05 else "FAIL (killed)", fmt(d4))
        )
        w("  - the note does not name the ISO for the Band Shape criterion; both shown; 51200 is not gated")
    w("")
    w("# Model checks (the note's predictions)")
    for zone in B.ZONES:
        res0, _ = allres[(zone, None)]
        w(
            "- zone %d coarse_only >= 0.95 all pairs at every ISO: " % zone
            + ", ".join(
                "%s %s" % (g, fmt(boots[g].ratio(res0["coarse_only"], "all")))
                for g in ("6400", "12800", "25600", "51200")
            )
        )
    open(os.path.join(OUT, "results_%s.md" % variant), "w").write("\n".join(lines) + "\n")
    # per-stack CSV
    rows = []
    res0, peak = allres[(288, None)]
    for si, st in enumerate(stacks):
        for k in show:
            rows.append([st["card"], st["stack"], st["scene"], st["iso"], st["fnum"], k, *res0[k][si], peak[k][si]])
    pd.DataFrame(
        rows,
        columns=[
            "card",
            "stack",
            "scene",
            "iso",
            "fnum",
            "reading",
            "c_all",
            "n_all",
            "c_lt6",
            "n_lt6",
            "c_lt3",
            "n_lt3",
            "peak_c_px",
        ],
    ).to_csv(os.path.join(OUT, "per_stack_%s.csv" % variant), index=False)


if __name__ == "__main__":
    main()
