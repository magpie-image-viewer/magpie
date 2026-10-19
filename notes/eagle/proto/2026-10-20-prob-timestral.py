#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Stage 2: Timestral-123M leave-one-frame-out forecast of u_hat in a burst.
"""Framing. A burst (a focus stack, an AF-pulse burst) is a short series, one frame per time step, frames in file order.
  variates   (V = 5)  per frame: merged14 held-out u_hat (the target, variate 0), fa_p, es_n50, x_E (RAW or JPEG box readings as
             merged14 reads them), Ln (noise term). NaN where missing.
  covariates known for every frame, past and future (the EXIF is in the file before any reading): log2 ISO, f-number, focal
             length, log2 shutter, log2(shutter x focal length), focus distance fd_mm (tag 0x4058) minus the burst median in
             log2, frame number in the burst.
  target     u_hat of frame t, never seen by the model: leave-one-frame-out.

Timestral cannot fill a mid-series hole (it is a causal forecaster), so frame t is predicted twice: forward (context = frames
before t, horizon 1, known covariates up to and including t) and backward (the burst reversed in time, same thing). The two
21-quantile forecasts are summarised as Gaussians (median, (q90 - q10) / 2.563) and combined as a product (the two sides carry
independent evidence about t, only through the shared target series: an approximation, flagged in the report).

The prior never sees the readings OF frame t (they are the measurement, and past covariates cannot see the horizon). So it is a
burst-context prior for u_hat_t, to be combined with the frame's own reading by the caller (stage 3), not a replacement for it.

Circularity, stated plainly: the target is a function of the same readings the other variates carry, so the forecast spread
measures how predictable the burst's reading sequence is from its neighbours and EXIF, not the error against the true blur.

usage: python -I prob-timestral.py --tables T.json --out O.json [--model mistralai/Timestral-123M] [--min-ctx 4]
env: HF_HOME (weights cache; offline after the first download)"""

import argparse
import json
import math
import os
import time

import numpy as np
import torch

LEVELS = None


def frame_matrix(rows):
    """(V, n) variates and (C, n) covariates of the scored frames of one burst, in file order"""
    rows = sorted(rows, key=lambda r: r['num'])
    n = len(rows)

    def g(k, d=None):
        return [float('nan') if r.get(k) is None else float(r[k]) for r in rows]

    def ex(k):
        return [float('nan') if not r.get('exif') or r['exif'].get(k) is None else float(r['exif'][k]) for r in rows]

    iso, fn, fl, exp, fd = ex('iso'), ex('fnum'), ex('fl'), ex('exp_s'), ex('fd_mm')
    fdm = np.nanmedian(fd) if np.isfinite(fd).any() else float('nan')
    cov = np.array(
        [
            [math.log2(max(x, 1.0)) if math.isfinite(x) else float('nan') for x in iso],
            fn,
            fl,
            [math.log2(x) if math.isfinite(x) and x > 0 else float('nan') for x in exp],
            [
                math.log2(e * f) if math.isfinite(e) and e > 0 and math.isfinite(f) else float('nan')
                for e, f in zip(exp, fl)
            ],
            [math.log2(x / fdm) if math.isfinite(x) and x > 0 and fdm > 0 else float('nan') for x in fd],
            list(range(n)),
        ],
        float,
    )
    var = np.array([g('uhat'), g('fa_p'), g('es_n50'), g('x_E'), g('Ln')], float)
    var[1] = np.log(np.maximum(var[1], 1e-6))  # fa_p, es_n50 are ratios spanning decades
    var[2] = np.log(np.maximum(var[2], 1e-6))
    for i in range(
        1, var.shape[0]
    ):  # a reading missing on some frames is carried from the nearest earlier frame (else later)
        ok = np.isfinite(var[i])
        if not ok.any():
            var[i] = 0.0
            continue
        last = var[i][np.argmax(ok)]
        for j in range(n):
            if ok[j]:
                last = var[i, j]
            else:
                var[i, j] = last
    return rows, var, cov


def gaussian_of(q):
    """(mean, sd) of a 21-quantile forecast: median and (q90 - q10) / (2 x 1.2816); levels are the model's"""
    i10, i50, i90 = LEVELS.index(0.1), LEVELS.index(0.5), LEVELS.index(0.9)
    return float(q[i50]), float((q[i90] - q[i10]) / 2.5631)


def one_step(fc, var, cov, t, direction):
    """forecast of variate 0 at step t from the steps before it (direction +1) or after it (-1, time reversed)"""
    n = var.shape[1]
    order = list(range(n)) if direction > 0 else list(range(n - 1, -1, -1))
    pos = order.index(t)
    ctx = order[:pos]
    seq = order[: pos + 1]
    # a variate with fewer than 2 observed values in this context carries nothing (the model returns NaN): drop it, keep the target
    vrows = [0] + [i for i in range(1, var.shape[0]) if np.isfinite(var[i, ctx]).sum() >= 2]
    c = torch.tensor(var[vrows][:, ctx][None], dtype=torch.float32)
    k = torch.tensor(cov[:, seq][None], dtype=torch.float32)
    # constant covariate rows carry nothing and some are all-NaN: drop non-finite rows, standardise the rest
    keep = [i for i in range(k.shape[1]) if bool(torch.isfinite(k[0, i]).all()) and float(k[0, i].std()) > 1e-4]
    k = k[:, keep]
    k = (k - k.mean(-1, keepdim=True)) / k.std(-1, keepdim=True)
    out = fc.forecast(c, 1, known_covariates=k if k.shape[1] else None)
    return out.quantiles[0, 0, 0].numpy()


def main():
    global LEVELS
    ap = argparse.ArgumentParser()
    ap.add_argument('--tables', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--model', default='mistralai/Timestral-123M')
    ap.add_argument('--min-ctx', type=int, default=4)
    ap.add_argument('--only', default=None, help='comma list of burst-key prefixes (a quick test)')
    a = ap.parse_args()
    from timestral import TimestralForecaster

    torch.set_num_threads(int(os.environ.get('OMP_NUM_THREADS', '4')))
    t0 = time.perf_counter()
    fc = TimestralForecaster.from_pretrained(a.model, local_files_only=True)
    t_load = time.perf_counter() - t0
    LEVELS = tuple(round(x, 4) for x in fc.quantile_levels)
    tab = json.load(open(a.tables))['frames']
    out, n_fc, t_fc = {}, 0, 0.0
    for ck, b in tab.items():
        if a.only and not any(ck.startswith(p) for p in a.only.split(',')):
            continue
        if len(b['rows']) < a.min_ctx + 2:
            continue
        rows, var, cov = frame_matrix(b['rows'])
        n = len(rows)
        res = {}
        for t in range(n):
            r = {}
            for dr, name in ((1, 'fwd'), (-1, 'rev')):
                ctx_len = t if dr > 0 else n - 1 - t
                if ctx_len < a.min_ctx or not np.isfinite(var[0, :t] if dr > 0 else var[0, t + 1 :]).sum() >= a.min_ctx:
                    continue
                t1 = time.perf_counter()
                q = one_step(fc, var, cov, t, dr)
                t_fc += time.perf_counter() - t1
                n_fc += 1
                r[name] = [float(x) for x in q]
            res[rows[t]['name']] = r
        out[ck] = res
    json.dump(
        dict(levels=list(LEVELS), burst=out, t_load=t_load, n_forecasts=n_fc, t_forecast=t_fc, model=a.model),
        open(a.out, 'w'),
    )
    print(
        f'{len(out)} bursts, {n_fc} forecasts, {t_fc:.1f} s ({1000 * t_fc / max(n_fc, 1):.0f} ms each), load {t_load:.1f} s'
    )


if __name__ == '__main__':
    main()
