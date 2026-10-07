# THROWAWAY spike code (per-frame noise model validation, 2026-10-07). Not runtime. numpy only.
"""The fallback chain of design 2.4, as a function of the folder's rows (no body tables).

Rows are dicts with iso, model, shutter, nbits, a, a_se, n_bins, bG (mean of the G1 and G2 Dark Strip variances) and
m_w (the mean signal above black of the AF window, DN). Steps:
  1 a_frame      ISO >= ISO_MIN, n_bins >= 3 and the relative se of the predicted variance at the window mean
                 se_a m_w / (a m_w + b) <= SE_MAX
  2 pool         median of the step-1 a_frame of the same key (model, ISO, [shutter,] nbits), other frames
  3 body slope   median of a / ISO over the step-1 frames of the same (model, nbits) with ISO >= ISO_SLOPE, times ISO
  4 own          the frame's own estimate, finite and positive
  5 legacy       rawfeat.noise_a (NOISE_A), flagged
"""

import numpy as np

ISO_MIN = 800  # step 1 needs ISO at or above this
SE_MAX = 0.05  # step 1: largest relative se of the predicted variance at the window mean
MIN_BINS = 3  # step 1: fewest mean bins
ISO_SLOPE = 1600  # step 3 takes its body slope from frames at or above this ISO


def rel_se(r):
    """relative standard error of the predicted variance a m_w + b at the window mean"""
    den = r['a'] * r['m_w'] + r['bG']
    return r['a_se'] * r['m_w'] / den if np.isfinite(den) and den > 0 else float('inf')


def valid1(r):
    return (
        r['iso'] >= ISO_MIN and np.isfinite(r['a']) and r['a'] > 0 and r['n_bins'] >= MIN_BINS and rel_se(r) <= SE_MAX
    )


def pool_key(r, shutter=False):
    return (r['model'], r['iso'], r['shutter'] if shutter else None, r['nbits'])


def apply(rows, shutter_in_key=False, legacy=None):
    """-> (a_used, step) lists, one per row. legacy(iso) -> NOISE_A value for step 5 (None: nan)"""
    ok = [valid1(r) for r in rows]
    pools, slopes = {}, {}
    for r, o in zip(rows, ok):
        if o:
            pools.setdefault(pool_key(r, shutter_in_key), []).append(r['a'])
            if r['iso'] >= ISO_SLOPE:
                slopes.setdefault((r['model'], r['nbits']), []).append(r['a'] / r['iso'])
    a_used, step = [], []
    for i, (r, o) in enumerate(zip(rows, ok)):
        if o:
            a_used.append(r['a'])
            step.append(1)
            continue
        others = [
            rr['a']
            for j, (rr, oo) in enumerate(zip(rows, ok))
            if oo and j != i and pool_key(rr, shutter_in_key) == pool_key(r, shutter_in_key)
        ]
        if others:
            a_used.append(float(np.median(others)))
            step.append(2)
        elif (r['model'], r['nbits']) in slopes:
            a_used.append(float(np.median(slopes[(r['model'], r['nbits'])])) * r['iso'])
            step.append(3)
        elif np.isfinite(r['a']) and r['a'] > 0:
            a_used.append(r['a'])
            step.append(4)
        else:
            a_used.append(float(legacy(r['iso'])) if legacy else float('nan'))
            step.append(5)
    return np.array(a_used), np.array(step)
