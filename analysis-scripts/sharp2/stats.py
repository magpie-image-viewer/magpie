"""Summary statistics of the per-edge-point widths returned by analysis-scripts/fieldlib/sharp2.focus(return_points=True).

  med       median width (= focus()['w'])
  p10, p25  10th / 25th percentile width
  strongQ   median width of the strongest Q share of edge points by visible amplitude (es analogue)
  atL       width reached by the sharpest L box sides of edge length: sort widths ascending and take
            the width at edge length L x side (points scaled by per_fit); NaN if the box has less
            edge than that. Absolute in edge length, so background clutter elsewhere in the box does
            not move it.
"""
import numpy as np

MIN_PTS = 15


def summarise(w, a, per_fit, side):
    w = np.asarray(w, np.float64); a = np.asarray(a, np.float64)
    out = {}
    n = w.size
    ok = n >= MIN_PTS
    out['med'] = float(np.median(w)) if ok else np.nan
    out['p10'] = float(np.percentile(w, 10)) if ok else np.nan
    out['p25'] = float(np.percentile(w, 25)) if ok else np.nan
    for q in (0.1, 0.25):
        if ok:
            k = max(MIN_PTS, int(round(q * n)))
            i = np.argsort(-a)[:k]
            out[f'strong{q}'] = float(np.median(w[i]))
        else:
            out[f'strong{q}'] = np.nan
    ws = np.sort(w)
    for L in (0.25, 0.5, 1.0):
        k = int(np.ceil(L * side / max(per_fit, 1e-9)))
        k = max(k, MIN_PTS)
        out[f'at{L}'] = float(ws[k - 1]) if n >= k else np.nan
    return out
