# THROWAWAY analysis code (Band Ladder runtime wiring, 2026-10-14). Not runtime. numpy and pandas only.
"""Held-out check of the Band Ladder term on the high-ISO human Pair Rating picks (HUMAN picks; no physical labels used).

Proxy: the hiiso raws are on an unmounted card, so the runtime pass cannot run here. mg_p_base and gd_rel come from the
frames.csv of the earlier runtime runs of the two ladder cards (_scratch/card-1014*/field-out); bl_x, bl_rel and bl_term are
computed with field/bandladder.py from the spike's E_k of the fixed 288 px zone at the AF box centre (af_features.csv), not the
registered crop the runtime uses. Pair accuracy of mg_p (GD 2.19, W_BL 0) against the same with other weights, picks
replayed as in hiiso_picks.py. Usage: python 06_hiiso_check.py   (env MAGPIE_DATA)"""

import importlib.util
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
DATA = os.environ.get("MAGPIE_DATA", os.path.join(os.path.dirname(REPO), "magpie-data"))
os.environ["MAGPIE_DATA"] = DATA
sys.path.insert(0, REPO)
from field import bandladder as BL  # noqa: E402

sp = importlib.util.spec_from_file_location(
    "hp", os.path.join(REPO, "analysis-scripts", "hiiso-picks", "hiiso_picks.py")
)
hp = importlib.util.module_from_spec(sp)
sp.loader.exec_module(hp)
hp.print = lambda *a, **k: None
SCR = os.path.join(DATA, "_scratch")
feat = pd.read_csv(os.path.join(SCR, "bandladder", "af_features.csv"))
feat = feat[feat.zone == 288]
fr = pd.concat(
    [
        pd.read_csv(os.path.join(SCR, "card-" + c, "field-out", "frames.csv"), low_memory=False).assign(card=c)
        for c in ("1014", "1014b")
    ]
)
fr["stem"] = fr["file"].str.replace(r"\.CR3$", "", regex=True)
fr = fr.merge(feat[["card", "stem", "E0", "E1", "E2", "E3", "E4", "mloc", "m"]], on=["card", "stem"], how="left")
lg = lambda p: np.log(p / (1 - p))  # noqa: E731
stacks = hp.load_set()
kept, _ = hp.replay()
recs, _, _ = hp.pair_table(stacks, kept)
score = {}  # stem -> dict(base, gd, bl)
for s in stacks:
    t = fr.set_index("stem").loc[s["names"]]
    a, b = BL.pool_noise(t["raw_a_used"].values, t["raw_bg"].values)
    _, rel = BL.burst_scores(t[["E0", "E1", "E2", "E3", "E4"]].values, t["mloc"].values, t["m"].values, a, b)
    term = BL.burst_term(rel)
    for n, bp, g, bt, mp in zip(s["names"], t["mg_p_base"].values, t["gd_rel"].values, term, t["mg_p"].values):
        score[n] = dict(base=lg(bp), gd=0.0 if not np.isfinite(g) else g, bl=bt, mgp=mp)
print("stacks", len(stacks), "pairs", len(recs), "ties", sum(r["o"] == 0.5 for r in recs))
rng = np.random.default_rng(1)
sid = np.array([r["stack"] for r in recs])
ok = np.array([r["o"] != 0.5 for r in recs])


def acc(wg, wb):
    v = []
    for r in recs:
        f = lambda n: score[n]["base"] + wg * score[n]["gd"] + wb * score[n]["bl"]  # noqa: E731
        d = f(r["a"]) - f(r["b"])
        v.append(1.0 if (d > 0) == (r["o"] == 1.0) and d != 0 else (0.5 if d == 0 else 0.0))
    return np.array(v)


def boot(v0, v1):
    ids = np.unique(sid[ok])
    dr = rng.integers(0, len(ids), (2000, len(ids)))
    sm = np.array([(v1 - v0)[ok & (sid == i)].sum() for i in ids])
    cn = np.array([(ok & (sid == i)).sum() for i in ids])
    bs = sm[dr].sum(1) / cn[dr].sum(1)
    return np.percentile(bs, [2.5, 97.5])


ref = acc(2.19, 0.0)
print(
    "check mg_p == base + 2.19 gd_rel, max |dp|:",
    max(abs(1 / (1 + np.exp(-(score[n]["base"] + 2.19 * score[n]["gd"]))) - score[n]["mgp"]) for n in score),
)
for name, wg, wb in (
    ("base only", 0, 0),
    ("GD 2.19 (current)", 2.19, 0),
    ("joint set P in-sample 2.011 / 0.091", 2.011, 0.091),
    ("GD 2.011 only", 2.011, 0),
    ("BL only 2.239", 0, 2.239),
    ("GD 2.19 + BL 0.5 (illustrative)", 2.19, 0.5),
):
    v = acc(wg, wb)
    lo, hi = boot(ref, v)
    print(
        "%-40s pacc %.3f (n=%d, ties of picks skipped)  d vs current %+.3f [%+.3f, %+.3f] (stack bootstrap, 6 stacks)"
        % (name, v[ok].mean(), ok.sum(), (v - ref)[ok].mean(), lo, hi)
    )
