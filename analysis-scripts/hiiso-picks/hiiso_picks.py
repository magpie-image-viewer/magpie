# THROWAWAY analysis code (hiiso human pair picks, 2026-10-14). Not runtime. numpy and pandas only.
"""First human check above ISO 12800: the user's pair picks (HUMAN) on the 6 hiiso stacks of 9 frames against the hidden
physical blur labels |c| (PHYSICAL, agent-made) and against the machine readings.

Inputs (read only, under $MAGPIE_DATA): _scratch/pairs-hiiso/state/picks.csv, pair-sets/hiiso-2026-10-14.json,
pair-sets/hiiso-2026-10-14-labels.csv, _scratch/card-1014*/field-out/frames.csv (via analysis-scripts/bandladder/03_eval.py
load_stacks and stack_readings: gd_z, box_std, raw_ew_share, mg_p, band_ladder, coarse_only, fine_only at the 288 and 576 px
zones of the AF box centre). Usage: python hiiso_picks.py [out.md]   (env MAGPIE_DATA)

Replay (as notes/eagle/proto/2026-10-13-pair-check-2.py): rows with pick 'unratable' / 'ratable' (marks) are dropped; an
'undo' row drops the last kept pick of its burst; a pair judged again: the LAST pick is its pick (the repeat table lists
the others). Frame-frame pairs rank; anchor rows (anchor:<D>, a synthetic blur disc of D sensor px) only feed the
anchor fit of section 5 (the runtime's fit_bt and anchor_scale_d0, base = the frame of the calibration pairs).
A human tie (T) is no pick: it is skipped in sections 1 and 2 and counted.

Metric: a pair is correct when the picked frame is the one with the smaller |c| (section 1) or when the reading ranks the
picked frame higher (section 2; tie 0.5; missing value lowest, as 03_eval). Label ties (|dlog2 |c|| <= 0.28, |c| floored at
0.05) are skipped in section 1 and in the label-tie-skipped variant of section 2. 95 % CIs: 2000-draw bootstrap over stacks
(6 stacks in all, 1 / 2 / 3 per ISO group: tiny) and over pairs within the group; paired differences use the same draws.
"""

import csv
import importlib.util
import json
import math
import os
import sys
from collections import Counter, defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
DATA = os.environ.get("MAGPIE_DATA", os.path.join(os.path.dirname(REPO), "magpie-data"))
os.environ["MAGPIE_DATA"] = DATA
sys.path.insert(0, REPO)
from field import pairs  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "bl_eval", os.path.join(REPO, "analysis-scripts", "bandladder", "03_eval.py")
)
ev = importlib.util.module_from_spec(_spec)
sys.path.insert(0, os.path.join(REPO, "analysis-scripts", "bandladder"))
_spec.loader.exec_module(ev)

PICKS = os.path.join(DATA, "_scratch/pairs-hiiso/state/picks.csv")
SET = os.path.join(DATA, "pair-sets/hiiso-2026-10-14.json")
LABELS = os.path.join(DATA, "pair-sets/hiiso-2026-10-14-labels.csv")
OUT = {"L": 1.0, "R": 0.0, "T": 0.5}  # outcome for item a
DRAWS = 2000
DLOG = 0.28  # label tie, log2
BASE = ("gd_z", "box_std", "raw_ew_share", "mg_p")
BANDS = ("band_ladder", "coarse_only", "fine_only")
GROUPS = {"6400": (6400,), "12800": (12800,), "25600": (25600,), "all": (6400, 12800, 25600)}
SUBS = ("all pairs", "both <6 px")
LINES = []


def w(s=""):
    LINES.append(s)
    print(s)


def stem(name):
    return os.path.basename(name).split(".")[0]


# ---------------------------------------------------------------------------------------------------- loading
def load_set():
    """stacks of the set: list of dict(id, iso, card, stack, frames [stems], c {stem: |c|}), readings by name"""
    sset = json.load(open(SET))
    lab = {stem(r["path"]): abs(float(r["c_px_signed"])) for r in csv.DictReader(open(LABELS))}
    stacks, cal = ev.load_stacks("A")
    bykey = {(s["card"], s["stack"]): s for s in stacks}
    out = []
    for b in sset["bursts"]:
        st = bykey[(b["card"].replace("card-", ""), b["stack"])]
        names = [stem(f["path"]) for f in b["frames"]]
        g = st["g"].set_index("stem")
        read = {}
        for zone in ev.B.ZONES:
            rd = ev.stack_readings(st, zone, cal, None)
            for k, x in rd.items():
                if k in BANDS:
                    read["%s_%d" % (k, zone)] = dict(zip(g.index, x))
                elif k in BASE and zone == ev.B.ZONES[0]:
                    read[k] = dict(zip(g.index, x))
        cph = {n: lab[n] for n in names}
        chk = max(abs(g.c[n] - cph[n]) for n in names)
        out.append(
            dict(
                id=b["id"],
                iso=b["iso"],
                card=b["card"],
                stack=b["stack"],
                names=names,
                c=cph,
                read={k: np.array([v[n] for n in names], float) for k, v in read.items()},
                chk=chk,
            )
        )
    return out


def replay():
    """kept rows per burst key, plus counters of what was dropped"""
    kept = defaultdict(list)
    ex = Counter()
    for r in csv.DictReader(open(PICKS)):
        if r["pick"] in pairs.MARKS or r["pick"] == "review":  # the Gap Pairs review rows are no judgement
            ex["marks"] += 1
        elif r["pick"] == "undo":
            ex["undo rows"] += 1
            if kept[r["burst"]]:
                kept[r["burst"]].pop()
                ex["undone picks"] += 1
        else:
            kept[r["burst"]].append(r)
    return kept, ex


def burst_of(stacks, rows):
    names = {stem(x) for r in rows for x in (r["a"], r["b"]) if not x.startswith("anchor:")}
    for s in stacks:
        if names <= set(s["names"]):
            return s
    raise SystemExit("no stack for %s" % sorted(names))


def is_anchor(x):
    return x.startswith("anchor:")


# ---------------------------------------------------------------------------------------------------- statistics
def correctness(d):
    """1 / 0.5 / 0 from the reading difference picked minus other; NaN pairs by the 'missing is lowest' rule come in as
    +-inf already"""
    return np.where(d > 0, 1.0, np.where(d == 0, 0.5, 0.0))


def lowest(x):
    return np.where(np.isfinite(x), x, -np.inf)


class Boot:
    """bootstrap of the mean of per-pair values v within one group; sid = stack id per pair"""

    def __init__(self, sid, rng):
        self.sid = np.asarray(sid)
        self.rng = rng

    def stat(self, v, mask):
        v = np.asarray(v, float)
        m = np.asarray(mask, bool)
        n = int(m.sum())
        if n == 0:
            return None
        pt = v[m].mean()
        ids = np.unique(self.sid[m])
        sums = np.array([v[m & (self.sid == s)].sum() for s in ids])
        cnt = np.array([(m & (self.sid == s)).sum() for s in ids])
        ci_s = (np.nan, np.nan)
        if len(ids) > 1:
            dr = self.rng.integers(0, len(ids), (DRAWS, len(ids)))
            bs = sums[dr].sum(1) / cnt[dr].sum(1)
            ci_s = tuple(np.percentile(bs, [2.5, 97.5]))
        vv = v[m]
        dp = self.rng.integers(0, n, (DRAWS, n))
        ci_p = tuple(np.percentile(vv[dp].mean(1), [2.5, 97.5]))
        return pt, ci_s, ci_p, n, len(ids)


def fmt(t):
    if t is None:
        return "n/a (n 0)"
    pt, cs, cp, n, ns = t
    f = lambda c: "n/a" if not np.isfinite(c[0]) else "[%.3f, %.3f]" % c  # noqa: E731
    return "%.3f stack-CI %s pair-CI %s (n %d pairs, %d stacks)" % (pt, f(cs), f(cp), n, ns)


# ---------------------------------------------------------------------------------------------------- sections
def pair_table(stacks, kept):
    """one record per unordered frame pair judged (last pick wins) and the row-level repeat bookkeeping"""
    recs = []
    reps = defaultdict(Counter)
    ties_rows = Counter()
    for key, rows in kept.items():
        s = burst_of(stacks, rows)
        seen = defaultdict(list)
        for r in rows:
            if is_anchor(r["a"]) or is_anchor(r["b"]):
                continue
            a, b, o = stem(r["a"]), stem(r["b"]), OUT[r["pick"]]
            if a > b:
                a, b, o = b, a, 1 - o
            seen[(a, b)].append(o)
        for (a, b), v in seen.items():
            o = v[-1]
            recs.append(dict(stack=s["id"], iso=s["iso"], a=a, b=b, o=o, outs=v, s=s))
            for o2 in v[1:]:
                o0 = v[0]
                reps[s["id"]]["repeats"] += 1
                if o2 == o0:
                    reps[s["id"]]["same"] += 1
                elif 0.5 in (o2, o0):
                    reps[s["id"]]["tie vs pick"] += 1
                else:
                    reps[s["id"]]["flip"] += 1
        ties_rows[s["id"]] = sum(r["pick"] == "T" for r in rows if not is_anchor(r["a"]) and not is_anchor(r["b"]))
    return recs, reps, ties_rows


def section_labels(recs, rng):
    w(
        "## 1. HUMAN picks against PHYSICAL (agent-made) |c|, frame pairs, last pick per pair, label ties and human ties skipped"
    )
    dec = [r for r in recs if r["o"] != 0.5]
    w("- frame pairs judged %d, HUMAN ties %d, decisive %d" % (len(recs), len(recs) - len(dec), len(dec)))
    rows = []
    for r in dec:
        s = r["s"]
        win, lose = (r["a"], r["b"]) if r["o"] == 1.0 else (r["b"], r["a"])
        cw, cl = s["c"][win], s["c"][lose]
        rows.append(dict(r=r, cw=cw, cl=cl, tie=abs(math.log2(max(cw, 0.05)) - math.log2(max(cl, 0.05))) <= DLOG))
    w("- label ties among them %d (skipped)" % sum(x["tie"] for x in rows))
    use = [x for x in rows if not x["tie"]]
    sid = [x["r"]["stack"] for x in use]
    corr = np.array([x["cw"] < x["cl"] for x in use], float)
    lt6 = np.array([x["cw"] < 6 and x["cl"] < 6 for x in use])
    iso = np.array([x["r"]["iso"] for x in use])
    w("- per stack (HUMAN vs PHYSICAL):")
    for s in sorted({x["r"]["stack"] for x in use}):
        m = np.array([q == s for q in sid])
        m6 = m & lt6
        w(
            "  - %s (ISO %d): all pairs %d/%d = %.3f; both <6 px %d/%d%s"
            % (
                s,
                iso[m][0],
                corr[m].sum(),
                m.sum(),
                corr[m].mean(),
                corr[m6].sum(),
                m6.sum(),
                " = %.3f" % corr[m6].mean() if m6.any() else "",
            )
        )
    for gname, isos in GROUPS.items():
        gm = np.isin(iso, isos)
        b = Boot(np.array(sid, dtype=object)[gm], rng)
        for sub, sm in (("all pairs", np.ones(gm.sum(), bool)), ("both <6 px", lt6[gm])):
            w("- ISO %s, %s: HUMAN vs PHYSICAL %s" % (gname, sub, fmt(b.stat(corr[gm], sm))))
    w("")
    return rows


def reading_diffs(recs):
    """per decisive pair: picked-minus-other reading difference for every reading (NaN lowest), plus |c| of the pair"""
    dec = [r for r in recs if r["o"] != 0.5]
    names = list(dec[0]["s"]["read"])
    D = {k: [] for k in names}
    meta = []
    for r in dec:
        s = r["s"]
        win, lose = (r["a"], r["b"]) if r["o"] == 1.0 else (r["b"], r["a"])
        iw, il = s["names"].index(win), s["names"].index(lose)
        for k in names:
            x = lowest(s["read"][k][[iw, il]])
            d = x[0] - x[1]
            D[k].append(0.0 if np.isnan(d) else d)
        cw, cl = s["c"][win], s["c"][lose]
        meta.append(
            dict(
                stack=r["stack"],
                iso=r["iso"],
                lt6=cw < 6 and cl < 6,
                ltie=abs(math.log2(max(cw, 0.05)) - math.log2(max(cl, 0.05))) <= DLOG,
            )
        )
    return names, {k: correctness(np.array(v)) for k, v in D.items()}, meta


def section_readings(recs, rng):
    names, C, meta = reading_diffs(recs)
    iso = np.array([m["iso"] for m in meta])
    sid = np.array([m["stack"] for m in meta], dtype=object)
    lt6 = np.array([m["lt6"] for m in meta])
    ltie = np.array([m["ltie"] for m in meta])
    order = list(BASE) + [k for k in names if k not in BASE]
    show = ["gd_z", "box_std"] + [k for k in order if k not in ("gd_z", "box_std")]
    for variant, keep in (("all HUMAN-decisive pairs", np.ones(len(sid), bool)), ("label ties also skipped", ~ltie)):
        w("## 2. Readings against HUMAN picks, %s (reading ranks the picked frame higher; tie 0.5)" % variant)
        for gname, isos in GROUPS.items():
            gm = np.isin(iso, isos) & keep
            b = Boot(sid[gm], rng)
            for sub, sm in (("all pairs", np.ones(gm.sum(), bool)), ("both <6 px", lt6[gm])):
                w("- ISO %s, %s:" % (gname, sub))
                for k in show:
                    w("  - %s: %s" % (k, fmt(b.stat(C[k][gm], sm))))
                for a, bb in (
                    ("band_ladder_288", "box_std"),
                    ("band_ladder_288", "gd_z"),
                    ("gd_z", "box_std"),
                    ("band_ladder_576", "box_std"),
                    ("band_ladder_576", "gd_z"),
                ):
                    w("  - paired difference %s - %s: %s" % (a, bb, fmt(b.stat(C[a][gm] - C[bb][gm], sm))))
        w("")


def bt_order(s, rows):
    """frame-only Bradley-Terry (the runtime's fit_bt, Davidson ties) of one stack from all kept frame-frame rows"""
    idx = {n: i for i, n in enumerate(s["names"])}
    comps = [
        (idx[stem(r["a"])], idx[stem(r["b"])], OUT[r["pick"]])
        for r in rows
        if not is_anchor(r["a"]) and not is_anchor(r["b"])
    ]
    return comps


def section_bt(stacks, kept, rng):
    w("## 3. Bradley-Terry order of the HUMAN frame-frame picks (all kept rows, ties 0.5) per stack")
    per = []
    for key, rows in kept.items():
        s = burst_of(stacks, rows)
        comps = bt_order(s, rows)
        per.append((s, comps))
    per.sort(key=lambda x: x[0]["id"])
    read = list(per[0][0]["read"])
    show = ["gd_z", "box_std"] + [k for k in read if k not in ("gd_z", "box_std")]

    def metrics(s, comps):
        t, _ = pairs.fit_bt(len(s["names"]), comps)
        cnt = np.zeros(len(t), int)
        for i, j, _o in comps:
            cnt[i] += 1
            cnt[j] += 1
        res = {}
        top_h = np.flatnonzero(t >= t.max() - 1e-9)
        for k in show:
            x = s["read"][k]
            sp = ev.spearman(x, t)
            xx = lowest(x)
            tops = np.flatnonzero(xx >= xx.max() - 1e-12)
            res[k] = (
                sp,
                float(len(set(tops) & set(top_h)) / len(tops)) if len(set(tops) & set(top_h)) else 0.0,
                len(tops),
            )
        c = np.array([s["c"][n] for n in s["names"]])
        res["PHYSICAL |c| (agent)"] = (ev.spearman(-c, t), float(int(np.argmin(c)) in set(top_h)), 1)
        return res, t, cnt

    base_res = []
    for s, comps in per:
        res, t, cnt = metrics(s, comps)
        base_res.append(res)
        order = " ".join("%s(%.1f)" % (s["names"][i][4:], t[i]) for i in np.argsort(-t))
        w(
            "- %s (ISO %d): %d comparisons on %d frames (frames with none: %d); HUMAN BT order, sharpest first: %s"
            % (s["id"], s["iso"], len(comps), len(t), int((cnt == 0).sum()), order)
        )
    keys = list(base_res[0])
    w(
        "- Spearman of each reading against the HUMAN BT order, and top-1 match (reading's sharpest frame = HUMAN's sharpest; a reading tie at the maximum counts its share):"
    )
    for k in keys:
        sp = np.array([r[k][0] for r in base_res])
        tp = np.array([r[k][1] for r in base_res])
        # stack bootstrap
        dr = rng.integers(0, len(per), (DRAWS, len(per)))
        cs = np.nanpercentile(np.nanmean(sp[dr], 1), [2.5, 97.5])
        ct = np.percentile(tp[dr].mean(1), [2.5, 97.5])
        # pick bootstrap: resample the comparison rows of each stack, refit
        bsp, btp = [], []
        for _ in range(300):
            sps, tps = [], []
            for s, comps in per:
                cc = [comps[q] for q in rng.integers(0, len(comps), len(comps))]
                r2, _, _ = metrics(s, cc)
                sps.append(r2[k][0])
                tps.append(r2[k][1])
            bsp.append(np.nanmean(sps))
            btp.append(np.mean(tps))
        cps = np.percentile(bsp, [2.5, 97.5])
        cpt = np.percentile(btp, [2.5, 97.5])
        w(
            "  - %s: mean Spearman %.3f stack-CI [%.3f, %.3f] pick-CI [%.3f, %.3f]; per stack %s; top-1 %.2f stack-CI [%.2f, %.2f] pick-CI [%.2f, %.2f] (%d of 6 stacks, n 6 stacks)"
            % (
                k,
                np.nanmean(sp),
                cs[0],
                cs[1],
                cps[0],
                cps[1],
                " ".join("%.2f" % v for v in sp),
                tp.mean(),
                ct[0],
                ct[1],
                cpt[0],
                cpt[1],
                int(round(tp.sum())),
            )
        )
    w("")


def section_consistency(stacks, kept, recs, reps):
    w("## 4. Consistency of the HUMAN picks (frame-frame)")
    for s in sorted({r["stack"] for r in recs}):
        rr = [r for r in recs if r["stack"] == s]
        c = reps[s]
        # triads on last pick, decisive pairs only
        beat = {}
        for r in rr:
            if r["o"] == 0.5:
                continue
            a, b = (r["a"], r["b"]) if r["o"] == 1.0 else (r["b"], r["a"])
            beat[(a, b)] = True
        names = sorted({n for r in rr for n in (r["a"], r["b"])})
        full = cyc = 0
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                for k in range(j + 1, len(names)):
                    x, y, z = names[i], names[j], names[k]
                    e = {}
                    for p, q in ((x, y), (y, z), (x, z)):
                        if (p, q) in beat:
                            e[(p, q)] = 1
                        elif (q, p) in beat:
                            e[(q, p)] = 1
                    if len(e) < 3:
                        continue
                    full += 1
                    wins = Counter(p for p, q in e)
                    if sorted(wins.values()) == [1, 1, 1]:
                        cyc += 1
        w(
            "- %s: pairs judged %d (distinct), repeated judgements %d (same %d, tie vs pick %d, flip %d); decisive triads %d, intransitive %d"
            % (s, len(rr), c["repeats"], c["same"], c["tie vs pick"], c["flip"], full, cyc)
        )
    tot = Counter()
    for c in reps.values():
        tot.update(c)
    w(
        "- all stacks: repeated judgements %d, same %d, tie vs pick %d, flip %d"
        % (tot["repeats"], tot["same"], tot["tie vs pick"], tot["flip"])
    )
    w("")


def section_anchors(stacks, kept, rng):
    w("## 5. Anchor picks: HUMAN px estimate per frame against PHYSICAL (agent-made) |c|")
    allu = []
    allc = []
    allst = []
    for key, rows in sorted(kept.items()):
        s = burst_of(stacks, rows)
        nanc = sum(is_anchor(r["a"]) or is_anchor(r["b"]) for r in rows)
        anchors = sorted({x for r in rows for x in (r["a"], r["b"]) if is_anchor(x)}, key=lambda x: float(x[7:]))
        frames = s["names"]
        items = frames + anchors
        idx = {x: i for i, x in enumerate(items)}
        nf = len(frames)
        comps = [
            (
                idx[stem(r["a"]) if not is_anchor(r["a"]) else r["a"]],
                idx[stem(r["b"]) if not is_anchor(r["b"]) else r["b"]],
                OUT[r["pick"]],
            )
            for r in rows
        ]
        cnt = np.zeros(len(items), int)
        for i, j, _o in comps:
            cnt[i] += 1
            cnt[j] += 1
        t, cov = pairs.fit_bt(len(items), comps)
        cal = Counter()
        for r in rows[:6]:
            if {r["a"], r["b"]} & {"anchor:4.2", "anchor:6"}:
                cal.update(stem(x) for x in (r["a"], r["b"]) if not is_anchor(x))
        base = idx[cal.most_common(1)[0][0]] if cal else None
        pts = [(k, float(items[k][7:]), False) for k in range(nf, len(items)) if cnt[k] > 0]
        w(
            "- %s (ISO %d): rows %d, anchor rows %d (%.2f of rows), anchors used %s, base frame %s; anchor strengths t: %s"
            % (
                s["id"],
                s["iso"],
                len(rows),
                nanc,
                nanc / max(len(rows), 1),
                [p[1] for p in pts],
                items[base] if base is not None else None,
                " ".join("%s:%.1f" % (items[p[0]][7:], t[p[0]]) for p in pts),
            )
        )
        if len(pts) < 3:
            w("  - too few anchors for the scale")
            continue
        fits = pairs.anchor_scale_d0(t, cov, pts, base)
        wt = np.array([f["w"] for f in fits])
        c0 = float(wt @ [f["c0"] for f in fits])
        c1 = float(wt @ [f["c1"] for f in fits])
        d0 = float(np.exp(wt @ np.log([f["d0"] for f in fits])))
        w("  - scale c1 %.2f (c1 must exceed 0.3), c0 %.2f, base blur D0 %.2f px" % (c1, c0, d0))
        if c1 <= 0.3:
            w("  - scale not fixed")
            continue
        us, ses = zip(*(pairs.log2d_of(t[:nf], cov[:nf, :nf], f["c0"], f["c1"], f["cc"]) for f in fits))
        us, ses = np.array(us), np.array(ses)
        u = wt @ us
        se = np.sqrt(np.maximum(wt @ (ses**2 + us**2) - u**2, 0))
        cph = np.array([s["c"][n] for n in frames])
        ok = cnt[:nf] > 0
        for i in np.argsort(cph):
            if ok[i]:
                w(
                    "    - %s |c| %.2f px (PHYSICAL); HUMAN D %.2f px (log2 %.2f +- %.2f); %d judgements"
                    % (frames[i], cph[i], 2 ** u[i], u[i], se[i], cnt[i])
                )
        sp = ev.spearman(u[ok], cph[ok]) if ok.sum() > 2 else float("nan")
        lr = u[ok] - np.log2(np.maximum(cph[ok], 0.05))
        w(
            "  - %d frames with judgements: Spearman(HUMAN D, PHYSICAL |c|) %.2f; median log2(HUMAN D / |c|) %+.2f"
            % (ok.sum(), sp, np.median(lr))
        )
        allu += list(u[ok])
        allc += list(cph[ok])
        allst += [s["id"]] * int(ok.sum())
    if allu:
        allu, allc = np.array(allu), np.array(allc)
        lr = allu - np.log2(np.maximum(allc, 0.05))
        sp = ev.spearman(allu, allc)
        ids = sorted(set(allst))
        st = np.array(allst, dtype=object)
        bs, bm = [], []
        for _ in range(DRAWS):
            pick = rng.integers(0, len(ids), len(ids))
            ii = np.concatenate([np.flatnonzero(st == ids[q]) for q in pick])
            bs.append(ev.spearman(allu[ii], allc[ii]))
            bm.append(np.median(lr[ii]))
        bf = []
        for _ in range(DRAWS):
            ii = rng.integers(0, len(allu), len(allu))
            bf.append(ev.spearman(allu[ii], allc[ii]))
        w(
            "- pooled %d frames in %d stacks: Spearman %.3f stack-CI [%.3f, %.3f] frame-CI [%.3f, %.3f]; median log2(HUMAN D / |c|) %+.2f stack-CI [%+.2f, %+.2f]"
            % (
                len(allu),
                len(ids),
                sp,
                *np.nanpercentile(bs, [2.5, 97.5]),
                *np.nanpercentile(bf, [2.5, 97.5]),
                np.median(lr),
                *np.percentile(bm, [2.5, 97.5]),
            )
        )
    w("")


def section_crops(stacks, kept):
    import pandas as pd

    w("## Crop of the picks against the AF box of the readings")
    fr = {}
    for card, d in (("1014", "card-1014"), ("1014b", "card-1014b")):
        f = pd.read_csv(os.path.join(DATA, "_scratch", d, "field-out", "frames.csv"), low_memory=False)
        f["stem"] = f.file.str.replace(".CR3", "", regex=False)
        fr[card] = f.set_index("stem")
    for key, rows in sorted(kept.items()):
        s = burst_of(stacks, rows)
        crops = Counter((r["crop"], r["part"]) for r in rows)
        f = fr[s["card"].replace("card-", "")].loc[s["names"][0]]
        w(
            "- %s: crop (centre x, centre y, side px) and part of the rows %s; AF box of the readings: centre %.0f,%.0f, box_kind %s, box_w %.0f px; readings use fixed %s px zones at the box centre"
            % (s["id"], dict(crops), f.box_cx, f.box_cy, f.box_kind, f.box_w, "288 and 576")
        )
    w("")


def main():
    rng = np.random.default_rng(11)
    stacks = load_set()
    kept, ex = replay()
    w("# Hiiso HUMAN pair picks (user) against PHYSICAL (agent-made) |c| and machine readings")
    w("")
    w(
        "- picks kept %d (dropped: %s); bursts %d; stacks %d of 9 frames; label cross-check max |c| difference to 03_eval ladders labels: %.3f px"
        % (sum(map(len, kept.values())), dict(ex), len(kept), len(stacks), max(s["chk"] for s in stacks))
    )
    w("- stacks are 6 (ISO 6400 x1, 12800 x2, 25600 x3): every stack-level CI below rests on very few units")
    w("")
    section_crops(stacks, kept)
    recs, reps, ties = pair_table(stacks, kept)
    section_labels(recs, rng)
    section_readings(recs, rng)
    section_bt(stacks, kept, rng)
    section_consistency(stacks, kept, recs, reps)
    section_anchors(stacks, kept, rng)
    if len(sys.argv) > 1:
        open(sys.argv[1], "w").write("\n".join(LINES) + "\n")


if __name__ == "__main__":
    main()
