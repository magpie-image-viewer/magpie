# THROWAWAY spike code (No-Edge Rule removal, 2026-10-14). Not runtime. numpy and pandas only (pandas reads the af_field table).
"""Shared helpers of the No-Edge Rule spike: score the frames that today get the noedge level (no measurable edge tile in
the RAW Box, so fa_tile75 is missing) with the main model, under five ways of filling the missing fa_tile75.

Variants (the rest of the model is unchanged; the overnoise level is out of scope and stays):
  today   no p, level noedge (the rule)
  A_min   fa_tile75 = the minimum of fa_tile75 over the fit rows (ISO >= 1600 rows of the 854 set, as merged11 was fitted)
  A_p1    fa_tile75 = its 1st percentile over the fit rows
  B_med   fa_tile75 = the fit median (what merged._z does for a missing value, and what rawgate.rank_inputs already scores)
  B_fap   fa_tile75 = fa_p as it stands (the brief's "if on the same scale"; it is not: see fit_stats) clipped like a z
  B_fapq  fa_tile75 = the fit quantile of fa_tile75 that fa_p has among the fit rows' fa_p (quantile mapping); median when
          fa_p is missing too
  C_drop  the fa_tile75 term and its Ln interaction dropped: a four-input model (fa_p, lum_r2post, lum_z2_log10, x_E)
          refitted on the fit rows with the merged11 procedure (ridge lambda 5, ISO >= 1600, Ln of the RAW noise sigma)
For the ladders the Registered Green Detail term (2.19 x_rel, field/regdetail.py) is added to the logit as the runtime does
(taken from the row's own mg_rank minus mg_rank_base); for the human sets it is off (the 854 set was fitted without it).

Inputs are the rows of an af_field.py frames.csv of this checkout (merged11u). Labels made elsewhere; no rating file is read.
"""

import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, REPO)
from field import merged, rawgate  # noqa: E402

DATA = os.environ.get("MAGPIE_DATA", "")
OUT = os.path.join(DATA, "_scratch", "noedge", "spike-1014")
VARIANTS = ("A_min", "A_p1", "B_med", "B_fap", "B_fapq", "C_drop")
LAM = 5.0  # ridge lambda of merged11 (analysis-scripts/rawnoise/rawscore/p1_fit.py)
CUTS = merged.LEVELS  # 0.82 / 0.45
NAMES5 = ("fa_p", "fa_tile75", "lum_r2post", "lum_z2_log10", "x_E")
ISO_BANDS = (
    ("ISO<1600", lambda i: i < 1600),
    ("ISO1600-5000", lambda i: (i >= 1600) & (i <= 5000)),
    ("ISO>=6400", lambda i: i >= 6400),
)
SEED = 20261014


def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -40, 40)))


def level_of(p):
    """sharp / likely / unsure of a p (merged.level with the shipped cuts); nodata when p is NaN"""
    return merged.level(p, CUTS)


# ---------------------------------------------------------------------------------------------------------------------
# rows of an af_field table
# ---------------------------------------------------------------------------------------------------------------------
def load_af(path):
    """(DataFrame, list of row dicts) of an af_field.py frames.csv"""
    import pandas as pd

    df = pd.read_csv(path, low_memory=False)
    return df, df.to_dict("records")


def inputs_of(r):
    """(kind, feats, rgd): kind in ok (a merged p exists), noedge, overnoise, other. feats: the main model's inputs (for a
    noedge row the rank_inputs, with fa_tile75 NaN and fa_p as measured or NaN); None when the row has no RAW reading.
    rgd: the Registered Green Detail logit offset of the row (mg_rank minus mg_rank_base in logit units), 0 when absent"""
    lv = r.get("level")
    if lv in ("noedge", "overnoise"):
        f = rawgate.rank_inputs(r)
        rgd = 0.0
        a, b = merged._num(r.get("mg_rank")), merged._num(r.get("mg_rank_base"))
        if f is not None and a is not None and b is not None and 0 < a < 1 and 0 < b < 1:
            rgd = math.log(a / (1 - a)) - math.log(b / (1 - b))
        return lv, f, rgd
    f, _, _ = rawgate.merged_inputs(r)
    return ("ok" if f is not None else "other"), f, 0.0


# ---------------------------------------------------------------------------------------------------------------------
# fit rows: statistics and the four-input refit
# ---------------------------------------------------------------------------------------------------------------------
def ridge_fit(A, y, lam):
    """ridge logistic by Newton, intercept first and unpenalised (as v3lib.fit)"""
    n, p = A.shape
    A = np.hstack([np.ones((n, 1)), A])
    w = np.zeros(p + 1)
    R = np.eye(p + 1) * lam
    R[0, 0] = 0.0
    for _ in range(80):
        pr = sigmoid(A @ w)
        g = A.T @ (pr - y) + R @ w
        H = (A * (pr * (1 - pr))[:, None]).T @ A + R + 1e-9 * np.eye(p + 1)
        st = np.linalg.solve(H, g)
        w -= st
        if np.abs(st).max() < 1e-9:
            break
    return w


class Form:
    """one fit of the merged form logit = b + w_noise Ln + sum (w + wl Ln) z on rows (X: n x k inputs, sn: RAW noise sigma,
    iso, y 0 / 1, tr: rows fitted), the procedure of analysis-scripts/rawnoise/diffr/t4_fusion.py Fus"""

    def __init__(self, names, X, sn, iso, y, tr):
        self.names = tuple(names)
        self.k = X.shape[1]
        self.s0 = float(np.median(sn[tr & (iso == 1600)]))
        ln = np.log2(np.maximum(sn[tr], 1e-6) / self.s0)
        self.lo, self.hi = (float(v) for v in np.percentile(ln, [2, 98]))
        self.med = np.nanmedian(X[tr], 0)
        Xf = np.where(np.isfinite(X[tr]), X[tr], self.med)
        self.mu, self.sd = Xf.mean(0), Xf.std(0) + 1e-9
        self.w = ridge_fit(self.design(X[tr], sn[tr]), y[tr], LAM)

    def design(self, X, sn):
        Xf = np.where(np.isfinite(X), X, self.med)
        Z = np.clip((Xf - self.mu) / self.sd, -6, 6)
        ln = np.clip(np.log2(np.maximum(sn, 1e-6) / self.s0), self.lo, self.hi)[:, None]
        return np.hstack([Z, Z * ln, ln])

    def logit(self, X, sn):
        return self.w[0] + self.design(X, sn) @ self.w[1:]

    def as_main(self):
        """the MAIN-style dict of the fit (field/merged.py layout)"""
        k = self.k
        terms = tuple(
            (
                nm,
                float(self.w[1 + j]),
                float(self.w[1 + k + j]),
                float(self.med[j]),
                float(self.mu[j]),
                float(self.sd[j]),
            )
            for j, nm in enumerate(self.names)
        )
        return dict(bias=float(self.w[0]), w_noise=float(self.w[-1]), s0=self.s0, lo=self.lo, hi=self.hi, terms=terms)


def feats_matrix(feats_list, names):
    """n x len(names) array of the inputs of a list of feature dicts (NaN where missing) and the noise sigma vector"""
    X = np.array(
        [[merged._num(f.get(k)) if merged._num(f.get(k)) is not None else np.nan for k in names] for f in feats_list],
        float,
    )
    sn = np.array(
        [merged._num(f.get("rb_sn")) if merged._num(f.get("rb_sn")) is not None else np.nan for f in feats_list], float
    )
    return X, sn


def fit_stats(X5):
    """fit-row statistics of fa_tile75 and the scale check against fa_p: dict(min, p1, median, q (sorted fa_tile75), pq
    (sorted fa_p))"""
    t = X5[:, 1]
    t = t[np.isfinite(t)]
    fp = X5[:, 0]
    fp = fp[np.isfinite(fp)]
    return dict(
        min=float(t.min()),
        p1=float(np.percentile(t, 1)),
        median=float(np.median(t)),
        mean=float(t.mean()),
        sd=float(t.std()),
        q=np.sort(t),
        pq=np.sort(fp),
        fap_median=float(np.median(fp)),
        fap_mean=float(fp.mean()),
        fap_sd=float(fp.std()),
        n=len(t),
    )


def logit_form(M, feats):
    """the merged-form logit of the constants M (a MAIN-style dict) for one feature dict; the terms of M only (a term missing
    from feats is the median, as merged._z)"""
    ln = merged.noise_term(feats)
    s = M["bias"] + M["w_noise"] * ln
    for k, w, wl, med, mu, sd in M["terms"]:
        s += (w + wl * ln) * merged._z(feats.get(k), med, mu, sd)
    return s


def tile_value(variant, fs, feats):
    """the fa_tile75 a tile variant puts in place of the missing one"""
    if variant == "A_min":
        return fs["min"]
    if variant == "A_p1":
        return fs["p1"]
    if variant == "B_med":
        return fs["median"]
    fp = merged._num(feats.get("fa_p"))
    if variant == "B_fap":
        return fs["median"] if fp is None else fp
    if variant == "B_fapq":
        if fp is None:
            return fs["median"]
        q = np.searchsorted(fs["pq"], fp) / len(fs["pq"])  # fraction of fit fa_p below this one
        return float(np.quantile(fs["q"], min(1.0, max(0.0, q))))
    raise KeyError(variant)


def variant_p(variant, feats, rgd, fs, M4):
    """P(sharp) of a noedge frame under a variant; rgd: Registered Green Detail logit offset; M4: constants of C_drop"""
    if variant == "C_drop":
        z = logit_form(M4, feats)
    else:
        f = dict(feats)
        if (
            merged._num(f.get("fa_tile75")) is None
        ):  # a measured tile stays (only fa_p was missing: the model's own median fill)
            f["fa_tile75"] = tile_value(variant, fs, feats)
        z = merged.logit(f)
    return float(sigmoid(z + rgd))


# ---------------------------------------------------------------------------------------------------------------------
# metrics
# ---------------------------------------------------------------------------------------------------------------------
def auc(score, label):
    """AUC of score for label 1 over label 0 (ties half); NaN with one class"""
    s, y = np.asarray(score, float), np.asarray(label, bool)
    pos, neg = s[y], s[~y]
    if len(pos) == 0 or len(neg) == 0:
        return math.nan
    allv = np.concatenate([pos, neg])
    order = np.argsort(allv, kind="mergesort")
    ranks = np.empty(len(allv))
    sv = allv[order]
    i = 0
    r = np.empty(len(allv))
    while i < len(sv):
        j = i
        while j + 1 < len(sv) and sv[j + 1] == sv[i]:
            j += 1
        r[i : j + 1] = 0.5 * (i + j) + 1
        i = j + 1
    ranks[order] = r
    return float((ranks[: len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def boot_ci(fn, groups, nb=1000, seed=SEED, relabel=False):
    """(estimate, lo, hi, draws) of fn(index array) over groups (burst ids): the group-level bootstrap of the rows. relabel:
    fn(index array, group labels) with a fresh label per drawn group, so that a group drawn twice stays two groups"""
    groups = np.asarray(groups)
    ug, inv = np.unique(groups, return_inverse=True)
    rows_of = [np.where(inv == g)[0] for g in range(len(ug))]
    rng = np.random.default_rng(seed)
    call = (lambda ix, lab: fn(ix, lab)) if relabel else (lambda ix, lab: fn(ix))
    est = call(np.arange(len(groups)), groups)
    ds = []
    for _ in range(nb):
        pick = rng.integers(0, len(ug), len(ug))
        idx = np.concatenate([rows_of[g] for g in pick])
        lab = np.concatenate([np.full(len(rows_of[g]), k) for k, g in enumerate(pick)])
        ds.append(call(idx, lab))
    ds = np.array(ds, float)
    lo, hi = np.nanpercentile(ds, [2.5, 97.5])
    return est, float(lo), float(hi), ds


def fmt_ci(t, d=3):
    """'x [lo, hi]' of a (est, lo, hi, ...) tuple"""
    if not np.isfinite(t[0]):
        return "n/a"
    return "%.*f [%.*f, %.*f]" % (d, t[0], d, t[1], d, t[2])
