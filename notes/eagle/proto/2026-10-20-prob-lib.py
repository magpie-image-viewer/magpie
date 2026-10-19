#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Probabilistic sharpness score: numpy-only baseline (c).
"""Ordered-probit pair model with a per-frame, noise-dependent spread (heteroscedastic), fitted by the pairwise likelihood on
the owner's picks (HUMAN labels), numpy only.

Observation model (log2 sensor px, lower = sharper, as u_hat of merged14):
  every frame f has a latent blur   u_f ~ N(m_f, s_f^2)     m_f = uhat_f + a . x_f   (k fixed 1: the latent stays in u units, log2 px)   (uhat_f: merged14 u_hat, held out)
                                                              log s_f = th . z_f          (z_f: Ln, ISO, motion, softness)
  the owner compares frames a, b of one burst; d = u_b - u_a (> 0: a is sharper), sigma^2 = s_a^2 + s_b^2:
      P(pick a)  = Phi((d - tau) / sigma)          P(pick b) = Phi((-d - tau) / sigma)
      P(cannot tell) = 1 - both                    tau >= 0 is the tie half-width (log2 px)
  This is an ordered probit on the latent difference; "cannot tell" is the middle class. s_f is the frame's reading
  uncertainty: it widens the middle class and flattens the pair probabilities for noisy / soft frames.

The interval of a frame is m_f +- z s_f (80 %: z 1.2816). What it covers is the owner-derived blur scale: this is a
measurement-uncertainty interval of a reading that was itself fitted to those picks, not a prediction interval of a held-out
camera (stage-B level error and scene offsets are not in s_f; callers report both).

Units: m, s, tau in log2 px. No scipy: Nelder-Mead below."""

import math

import numpy as np


def phi_cdf(x):
    """standard normal CDF, vectorised: Abramowitz-Stegun 7.1.26 erf (abs error 1.5e-7, enough for a likelihood)"""
    z = np.asarray(x, float) / math.sqrt(2.0)
    t = 1.0 / (1.0 + 0.3275911 * np.abs(z))
    poly = t * (0.254829592 + t * (-0.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429))))
    erf = np.sign(z) * (1.0 - poly * np.exp(-z * z))
    return 0.5 * (1.0 + erf)


def nelder_mead(f, x0, step=0.3, iters=800, tol=1e-7):
    """minimise f over R^n (plain Nelder-Mead; no bounds: callers reparametrise)"""
    n = len(x0)
    sim = [np.array(x0, float)] + [np.array(x0, float) + step * np.eye(n)[i] for i in range(n)]
    fs = [f(x) for x in sim]
    for _ in range(iters):
        o = np.argsort(fs)
        sim, fs = [sim[i] for i in o], [fs[i] for i in o]
        if abs(fs[-1] - fs[0]) < tol * (1 + abs(fs[0])):
            break
        c = np.mean(sim[:-1], axis=0)
        xr = c + (c - sim[-1])
        fr = f(xr)
        if fr < fs[0]:
            xe = c + 2 * (c - sim[-1])
            fe = f(xe)
            sim[-1], fs[-1] = (xe, fe) if fe < fr else (xr, fr)
        elif fr < fs[-2]:
            sim[-1], fs[-1] = xr, fr
        else:
            xc = c + 0.5 * ((xr if fr < fs[-1] else sim[-1]) - c)
            fc = f(xc)
            if fc < min(fr, fs[-1]):
                sim[-1], fs[-1] = xc, fc
            else:
                sim = [sim[0]] + [sim[0] + 0.5 * (s - sim[0]) for s in sim[1:]]
                fs = [fs[0]] + [f(s) for s in sim[1:]]
    i = int(np.argmin(fs))
    return sim[i], fs[i]


class PairModel:
    """ordered-probit pair model. Frame inputs per pair row: uhat (a, b), mean covariates xa, xb (n_x), spread covariates za, zb
    (n_z, first column 1). Parameters packed as [a (n_x), th (n_z), log tau]. The mean scale is fixed at 1 so that m, s and tau
    are in log2 px (the pair data alone fix only the ratios d / sigma, tau / sigma; the unit anchors the interval)."""

    def __init__(self, n_x, n_z, hetero=True, ridge=0.05):
        self.n_x, self.n_z, self.hetero, self.ridge = n_x, n_z, hetero, ridge
        self.p = np.zeros(1 + n_x + n_z)
        self.p[n_x] = -1.0  # log s start: s = 0.37 (first spread column is the constant 1)
        self.p[-1] = math.log(0.3)

    def unpack(self, p):
        a, th, lt = p[: self.n_x], p[self.n_x : self.n_x + self.n_z], p[-1]
        if not self.hetero:
            th = np.concatenate([th[:1], np.zeros(self.n_z - 1)])
        return a, th, math.exp(lt)

    def frame_ms(self, uhat, x, z, p=None):
        a, th, _ = self.unpack(self.p if p is None else p)
        return np.asarray(uhat) + np.asarray(x) @ a, np.exp(np.asarray(z) @ th)

    def class_probs(self, rows, p=None):
        """(P(a sharper), P(cannot tell), P(b sharper)) per pair row"""
        p = self.p if p is None else p
        _a, _th, tau = self.unpack(p)
        ma, sa = self.frame_ms(rows['ua'], rows['xa'], rows['za'], p)
        mb, sb = self.frame_ms(rows['ub'], rows['xb'], rows['zb'], p)
        d, sig = mb - ma, np.sqrt(sa**2 + sb**2)
        pa = phi_cdf((d - tau) / sig)
        pb = phi_cdf((-d - tau) / sig)
        return pa, np.clip(1.0 - pa - pb, 0.0, 1.0), pb

    def nll(self, p, rows, y, w):
        pa, pt, pb = self.class_probs(rows, p)
        pr = np.where(y == 1, pa, np.where(y == 0, pb, pt))
        a, th, _ = self.unpack(p)
        reg = self.ridge * (np.sum(th[1:] ** 2) + np.sum(a**2))
        return float(-(w * np.log(np.clip(pr, 1e-9, 1))).sum() / w.sum() + reg)

    def fit(self, rows, y, w, iters=900):
        """y: 1 a picked, 0 b picked, -1 cannot tell. w: row weights"""
        p, _f = nelder_mead(lambda q: self.nll(q, rows, y, w), self.p, iters=iters)
        self.p = p
        return self


def burst_weights(cks):
    """1 / sqrt(pairs of the burst), as merged14 (M14_WEIGHT=sqrt)"""
    u, inv, cnt = np.unique(np.asarray(cks), return_inverse=True, return_counts=True)
    return 1.0 / np.sqrt(cnt[inv])
