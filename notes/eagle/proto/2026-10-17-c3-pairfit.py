# PROTOTYPE, not runtime code. eagle 2026-10-17, design note notes/eagle/2026-10-17-c3-pairfit-design.md.
"""C3 fit from pair data only: a synthetic end-to-end check of the three stages.

Stage 0  per burst: Bradley-Terry fit of the picks (frames and known-blur anchors) and the anchor line
         t = c0 - c1 log2 hypot(D_anchor, D0) -> per-frame u = log2 D (sensor px, disc diameter) and its se.
         (A compact copy of field/pairs.py fit_bt / anchor_scale_d0 / log2d_of; Davidson ties, nu 1.)
Stage A  weights: pairwise logistic on feature differences of the decided frame-frame picks, no intercept,
         ridge on the standardised weights. Columns: z_k and z_k * Ln (the merged form's interactions).
         Burst-constant terms (bias, w_N Ln) cancel in a difference and are NOT fitted here.
Stage B  calibration: on the through-focus stacks only (base frame = the lens/sensor floor), regress the stage-0 u on
         the stage-A score eta with a burst random offset:  u = mu + b eta + g Ln + delta_burst + eps,
         eps ~ N(0, se^2 + tau^2), delta ~ N(0, omega^2). Then the Fusion p of a frame is
         p = sigmoid(k (log2 L1 - u_hat)),  k = pi / (sqrt(3) sigma_pred),  sigma_pred^2 = tau^2 + omega^2,
         which is the merged logistic form with bias = k (log2 L1 - mu), w_N = -k g, w = -k b w_A.

What the synthetic test shows (run: python 2026-10-17-c3-pairfit.py):
  1. stage A recovers the within-burst direction of the oracle weights from picks alone;
  2. a scene-offset feature (large burst-constant bias, like lum_r2post on outline-dominated subjects) and its
     scene-normalised twin get the SAME within-burst weight: pairs cannot see a scene offset. Only stage B's between-burst
     offset sd omega sees it (smaller omega = better absolute calibration);
  3. the intercept from floor-anchored stacks is close to the truth; from field bursts whose base frame is soft it is
     biased when D0 (the base's blur) is not resolved by the anchors;
  4. the levels built from p reach the planned sharp-level purity against the true D.

Units: D, L1 in sensor px (blur-disc diameter); u = log2 D; Ln = clipped log2 noise ratio (merged.py); features are
standardised z scores (dimensionless). numpy only.
"""

import math

import numpy as np

RNG = np.random.default_rng(20261017)
NU = 1.0  # Davidson tie parameter (field/pairs.py NU)
PRIOR_SD = 5.0  # BT strengths' prior sd, logit units (field/pairs.py PRIOR_SD)
ANCHOR_D = (1.5, 2.1, 3.0, 4.2, 6.0, 8.5)  # anchor discs, px (field/pairs.py ANCHOR_D_HIGH)
D0_GRID = np.geomspace(0.5, 6.0, 12)  # base blur grid, px (field/pairs.py D0_GRID)
L1 = 3.0  # sharp limit on the pair scale, px (default proposed in the note)
PERCEPT = 1.3  # the user's perceptual floor, px: what a perfect crop looks like on the screen (makes D0 >= this)
C1_USER = 5.0  # the user's discrimination, logit per log2 unit (real bursts: c1 2..10)


# ----------------------------------------------------------------------------------------------------------------------
# synthetic world
# ----------------------------------------------------------------------------------------------------------------------
# Feature k reads z_k = slope_k(Ln) * (MID - u) + scene_k(burst) + noise_k. Columns: an edge reading, a raw spectral
# ratio with large scene offsets (lum_r2post-like), its scene-normalised twin (C2-like: small offset, a bit noisier),
# and a weak noisy reading. slope_k(Ln) = s0_k + s1_k Ln: the interaction the merged form models.
FEATS = ['edge', 'detail_raw', 'detail_scene_norm', 'weak']
S0 = np.array([1.0, 0.9, 0.9, 0.3])
S1 = np.array([-0.25, 0.0, 0.0, 0.0])  # the edge reading loses slope with noise
SCENE_SD = np.array([0.25, 0.9, 0.25, 0.3])  # burst-constant scene offset sd, z units
NOISE_SD = np.array([0.45, 0.45, 0.55, 0.8])
MID = 1.6  # log2 px where z is centred


def make_burst(kind, n=12):
    """one burst: true u (log2 D), features, Ln. kind 'stack': a through-focus sweep, its sharpest frame at the floor;
    kind 'field': a field burst whose sharpest frame may itself be soft (base blur B up to 4 px)."""
    floor = RNG.uniform(1.0, 1.8)  # lens + OLPF + pixel + diffraction floor, disc-equivalent px
    if kind == 'stack':
        c = np.linspace(-1, 1, n) * RNG.uniform(6, 12) + RNG.normal(0, 0.3)  # signed defocus disc, px; passes 0
        extra = np.abs(c)
    else:
        base_blur = RNG.choice([0.0, 0.0, 1.5, 3.0, 4.0])  # some field bursts are soft as a whole
        extra = np.hypot(np.abs(RNG.normal(0, 2.5, n)), base_blur)
    D = np.hypot(extra, floor)
    # the pair scale reads the blur the user perceives: the disc-equivalent blur combined with his perceptual floor
    # (anchors sit at hypot(D_anchor, D0) with D0 = hypot(D_base, PERCEPT)); L1 is defined on this scale, as in R1
    u = np.log2(np.hypot(D, PERCEPT))
    Ln = RNG.uniform(-0.2, 2.0)
    scene = RNG.normal(0, SCENE_SD)
    slope = S0 + S1 * Ln
    Z = slope[None, :] * (MID - u)[:, None] + scene[None, :] + RNG.normal(0, NOISE_SD, (n, len(FEATS)))
    return dict(kind=kind, u=u, D=np.hypot(D, PERCEPT), D_phys=D, Z=Z, Ln=np.full(n, Ln), n=n)


def user_strength(D):
    """the user's perceived sharpness: -c1 log2 of the blur combined with his perceptual floor"""
    return -C1_USER * np.log2(np.hypot(D, PERCEPT))


def davidson(ti, tj):
    a, b = math.exp(ti), math.exp(tj)
    s = NU * math.sqrt(a * b)
    den = a + b + s
    return a / den, b / den, s / den


def simulate_picks(B, per_frame=8, anchor_reps=2):
    """frame-frame and frame-anchor picks of one burst, as field/pairs.py would collect them. Items 0..n-1 frames,
    n..n+5 anchors (the base frame blurred by ANCHOR_D)."""
    n = B['n']
    base = int(np.argmin(B['D'] + RNG.normal(0, 0.05, n)))  # the machine picks a near-best base
    Dp = B['D_phys']
    D_items = np.concatenate([Dp, np.hypot(np.array(ANCHOR_D), Dp[base])])
    t_true = user_strength(D_items)
    comps = []
    for _ in range(per_frame * n // 2):
        i, j = RNG.choice(n, 2, replace=False)
        comps.append((i, j, draw(t_true[i], t_true[j])))
    for k in range(len(ANCHOR_D)):
        for _ in range(anchor_reps):
            comps.append((base, n + k, draw(t_true[base], t_true[n + k])))
            f = int(RNG.integers(n))
            comps.append((f, n + k, draw(t_true[f], t_true[n + k])))
    return comps, base


def draw(ti, tj):
    pi, pj, _ = davidson(ti, tj)
    r = RNG.random()
    return 1.0 if r < pi else 0.0 if r < pi + pj else 0.5


# ----------------------------------------------------------------------------------------------------------------------
# stage 0: per-burst BT + anchor scale (compact copy of field/pairs.py)
# ----------------------------------------------------------------------------------------------------------------------
def fit_bt(n, comps, iters=60):
    """Davidson BT, N(0, PRIOR_SD^2) prior, Newton with the exact Hessian -> strengths t, covariance"""
    t = np.zeros(n)
    for _ in range(iters):
        g = -t / PRIOR_SD**2
        H = -np.eye(n) / PRIOR_SD**2
        for i, j, o in comps:
            pi, pj, pt = davidson(t[i], t[j])
            ei, ej = pi + 0.5 * pt, pj + 0.5 * pt  # expected score of i and j
            g[i] += o - ei
            g[j] += (1 - o) - ej
            vii, vjj, vij = pi + 0.25 * pt - ei**2, pj + 0.25 * pt - ej**2, 0.25 * pt - ei * ej
            H[i, i] -= vii
            H[j, j] -= vjj
            H[i, j] -= vij
            H[j, i] -= vij
        step = np.linalg.solve(H, -g)
        t += step
        if np.max(np.abs(step)) < 1e-8:
            break
    return t, np.linalg.inv(-H)


def frame_u(n, comps, base):
    """per-frame u = log2 D and se on the anchor scale, averaged over the D0 grid by the fits' chi-square weights"""
    m = n + len(ANCHOR_D)
    t, cov = fit_bt(m, comps)
    idx = np.r_[np.arange(n, m), base]
    var = np.maximum(np.diag(cov), 1e-6)
    fits = []
    for d0 in D0_GRID:
        x = np.r_[np.log2(np.hypot(np.array(ANCHOR_D), d0)), math.log2(d0)]
        A = np.stack([np.ones_like(x), -x], 1)
        w = 1.0 / var[idx]
        M = A.T @ (A * w[:, None])
        c = np.linalg.solve(M, A.T @ (w * t[idx]))
        chi = float(np.sum(w * (t[idx] - A @ c) ** 2))
        fits.append((chi, c, np.linalg.inv(M)))
    chi0 = min(f[0] for f in fits)
    wts = np.array([math.exp(-0.5 * (f[0] - chi0)) for f in fits])
    wts /= wts.sum()
    us, vs = [], []
    for wt, (_, c, cc) in zip(wts, fits):
        c0, c1 = c
        u = (c0 - t[:n]) / c1
        v = (np.diag(cov)[:n] + cc[0, 0] + u**2 * cc[1, 1] - 2 * u * cc[0, 1]) / c1**2
        us.append(u)
        vs.append(v)
    us, vs = np.array(us), np.array(vs)
    u_mean = wts @ us
    var_tot = wts @ vs + wts @ (us - u_mean) ** 2  # mixture variance: D0 uncertainty included
    c1_mean = float(sum(wt * f[1][1] for wt, f in zip(wts, fits)))
    return u_mean, np.sqrt(var_tot), c1_mean


# ----------------------------------------------------------------------------------------------------------------------
# stage A: pairwise ridge logistic on feature differences
# ----------------------------------------------------------------------------------------------------------------------
def design(Z, Ln):
    """merged-form columns of one frame set: z_k and z_k * Ln (no bias, no Ln main effect: they cancel in pairs)"""
    return np.hstack([Z, Z * Ln[:, None]])


def pair_rows(bursts, picks, use):
    """difference rows X_i - X_j and outcomes of the decided frame-frame picks of the bursts in use"""
    dX, y, grp = [], [], []
    for b in use:
        B, (comps, _) = bursts[b], picks[b]
        X = design(B['Z'], B['Ln'])
        for i, j, o in comps:
            if i < B['n'] and j < B['n'] and o != 0.5:  # frames only; ties dropped in this demo (Davidson in the note)
                dX.append(X[i] - X[j])
                y.append(o)
                grp.append(b)
    return np.array(dX), np.array(y), np.array(grp)


def fit_pairwise(dX, y, lam):
    """ridge logistic without intercept: maximise sum log sigmoid(+-dX w) - lam/2 |w|^2 (Newton)"""
    w = np.zeros(dX.shape[1])
    for _ in range(50):
        p = 1 / (1 + np.exp(-dX @ w))
        g = dX.T @ (y - p) - lam * w
        H = -(dX.T * (p * (1 - p))) @ dX - lam * np.eye(len(w))
        step = np.linalg.solve(H, -g)
        w += step
        if np.max(np.abs(step)) < 1e-9:
            break
    return w


# ----------------------------------------------------------------------------------------------------------------------
# stage B: calibration of eta to u on floor-anchored stacks (burst random offset)
# ----------------------------------------------------------------------------------------------------------------------
def fit_calibration(u, se, eta, Ln, grp):
    """u = mu + b eta + g Ln + delta_grp + eps. Profile ML over a (tau, omega) grid; GLS for (mu, b, g) at each point.
    Returns dict(mu, b, g, tau, omega)"""
    A = np.stack([np.ones_like(u), eta, Ln], 1)
    groups = [np.where(grp == v)[0] for v in np.unique(grp)]
    best = None
    for tau in np.linspace(0.05, 1.0, 20):
        for om in np.linspace(0.0, 1.0, 21):
            M = np.zeros((3, 3))
            r = np.zeros(3)
            Vinv_blocks = []
            logdet = 0.0
            for ix in groups:
                V = np.diag(se[ix] ** 2 + tau**2) + om**2
                Vi = np.linalg.inv(V)
                Vinv_blocks.append(Vi)
                logdet += np.linalg.slogdet(V)[1]
                M += A[ix].T @ Vi @ A[ix]
                r += A[ix].T @ Vi @ u[ix]
            beta = np.linalg.solve(M, r)
            q = sum(float((u[ix] - A[ix] @ beta) @ Vi @ (u[ix] - A[ix] @ beta)) for ix, Vi in zip(groups, Vinv_blocks))
            nll = 0.5 * (logdet + q)
            if best is None or nll < best[0]:
                best = (nll, beta, tau, om)
    _, beta, tau, om = best
    return dict(mu=beta[0], b=beta[1], g=beta[2], tau=tau, omega=om)


def to_merged(wA, cal, l1=L1):
    """stage A + B -> the merged logistic form: bias, w_N, weights (z then z*Ln)"""
    sig = math.hypot(cal['tau'], cal['omega'])
    k = math.pi / (math.sqrt(3) * sig)
    return dict(bias=k * (math.log2(l1) - cal['mu']), w_N=-k * cal['g'], w=-k * cal['b'] * wA, k=k)


def p_of(model, Z, Ln):
    s = model['bias'] + model['w_N'] * Ln + design(Z, Ln) @ model['w']
    return 1 / (1 + np.exp(-s))


# ----------------------------------------------------------------------------------------------------------------------
# run
# ----------------------------------------------------------------------------------------------------------------------
def pair_accuracy(score, bursts, picks, use):
    good = tot = 0
    for b in use:
        comps, _ = picks[b]
        s = score[b]
        n = bursts[b]['n']
        for i, j, o in comps:
            if i < n and j < n and o != 0.5:
                win, lose = (i, j) if o == 1 else (j, i)
                tot += 1
                good += 1 if s[win] > s[lose] else 0.5 if s[win] == s[lose] else 0
    return good / tot


def main():
    kinds = ['stack'] * 30 + ['field'] * 30
    bursts = [make_burst(k) for k in kinds]
    picks = [simulate_picks(B) for B in bursts]
    nb = len(bursts)

    # stage 0
    st0 = [frame_u(B['n'], *picks[b]) for b, B in enumerate(bursts)]
    err = np.concatenate([st0[b][0] - bursts[b]['u'] for b in range(nb)])
    print(f'stage 0: u error (fit - true), log2: median {np.median(err):+.3f}, sd {np.std(err):.3f}')
    for kind in ('stack', 'field'):
        e = np.concatenate([st0[b][0] - bursts[b]['u'] for b in range(nb) if kinds[b] == kind])
        print(
            f'  {kind}: median {np.median(e):+.3f}; frames within 0.5 log2 of the base: '
            f'{np.median(np.concatenate([(st0[b][0] - bursts[b]["u"])[bursts[b]["u"] < bursts[b]["u"].min() + 0.5] for b in range(nb) if kinds[b] == kind])):+.3f}'
        )

    # oracle within-burst direction: regress true u on within-burst-centred design (huge sample)
    big = [make_burst(k) for k in kinds * 20]
    Xc = np.vstack([design(B['Z'], B['Ln']) - design(B['Z'], B['Ln']).mean(0) for B in big])
    uc = np.concatenate([B['u'] - B['u'].mean() for B in big])
    w_or = -np.linalg.lstsq(Xc, uc, rcond=None)[0]

    # stage A, leave one burst out (pair accuracy) and on all bursts (weights)
    lam = 3.0
    oof = {}
    for b in range(nb):
        dX, y, _ = pair_rows(bursts, picks, [c for c in range(nb) if c != b])
        w = fit_pairwise(dX, y, lam)
        oof[b] = design(bursts[b]['Z'], bursts[b]['Ln']) @ w
    dX, y, _ = pair_rows(bursts, picks, range(nb))
    wA = fit_pairwise(dX, y, lam)
    cos = float(wA @ w_or / np.linalg.norm(wA) / np.linalg.norm(w_or))
    print(f'stage A: {len(y)} decided frame pairs; cosine(weights, oracle direction) {cos:.3f}')
    print('  weights z:   ' + ' '.join(f'{f}={v:+.2f}' for f, v in zip(FEATS, wA[:4])))
    print('  weights zLn: ' + ' '.join(f'{f}={v:+.2f}' for f, v in zip(FEATS, wA[4:])))
    print(
        '  oracle  z:   '
        + ' '.join(f'{f}={v:+.2f}' for f, v in zip(FEATS, w_or[:4] * np.linalg.norm(wA) / np.linalg.norm(w_or)))
    )
    acc_m = pair_accuracy(oof, bursts, picks, range(nb))
    raw = {b: bursts[b]['Z'][:, 1] for b in range(nb)}
    acc_r = pair_accuracy(raw, bursts, picks, range(nb))
    tru = {b: -bursts[b]['u'] for b in range(nb)}
    acc_t = pair_accuracy(tru, bursts, picks, range(nb))
    print(f'  LOBO pair accuracy: fitted {acc_m:.3f}; detail_raw alone {acc_r:.3f}; true u (ceiling) {acc_t:.3f}')

    # stage B on stacks vs on field bursts
    def calib(sel):
        u = np.concatenate([st0[b][0] for b in sel])
        se = np.concatenate([st0[b][1] for b in sel])
        eta = np.concatenate([design(bursts[b]['Z'], bursts[b]['Ln']) @ wA for b in sel])
        Ln = np.concatenate([bursts[b]['Ln'] for b in sel])
        g = np.concatenate([[b] * bursts[b]['n'] for b in sel])
        ok = se < 1.5  # frames the pair scale resolves
        return fit_calibration(u[ok], se[ok], eta[ok], Ln[ok], g[ok])

    stacks = [b for b in range(nb) if kinds[b] == 'stack']
    fields = [b for b in range(nb) if kinds[b] == 'field']
    cs, cf = calib(stacks), calib(fields)
    for name, c, sel in (('stacks', cs, stacks), ('field', cf, fields)):
        pred = np.concatenate(
            [c['mu'] + c['b'] * (design(bursts[b]['Z'], bursts[b]['Ln']) @ wA) + c['g'] * bursts[b]['Ln'] for b in sel]
        )
        tru_u = np.concatenate([bursts[b]['u'] for b in sel])
        print(
            f'stage B on {name}: mu {c["mu"]:+.3f} b {c["b"]:+.3f} g {c["g"]:+.3f} tau {c["tau"]:.2f} omega {c["omega"]:.2f}; '
            f'mean(u_hat - u_true) {np.mean(pred - tru_u):+.3f} log2'
        )

    # scene-offset demonstration: swap the scene-normalised feature out, refit A and B, compare omega
    def without(col):
        keep = [k for k in range(8) if k % 4 != col]
        dXk = dX[:, keep]
        wk = fit_pairwise(dXk, y, lam)
        u = np.concatenate([st0[b][0] for b in stacks])
        se = np.concatenate([st0[b][1] for b in stacks])
        eta = np.concatenate([design(bursts[b]['Z'], bursts[b]['Ln'])[:, keep] @ wk for b in stacks])
        Ln = np.concatenate([bursts[b]['Ln'] for b in stacks])
        g = np.concatenate([[b] * bursts[b]['n'] for b in stacks])
        ok = se < 1.5
        return fit_calibration(u[ok], se[ok], eta[ok], Ln[ok], g[ok])

    c_no_norm, c_no_raw = without(2), without(1)
    print(
        f'scene offsets: omega with only detail_raw {c_no_norm["omega"]:.2f}, with only detail_scene_norm '
        f'{c_no_raw["omega"]:.2f} (pairs alone cannot tell them apart; omega can)'
    )

    # levels on held-out world (fresh bursts), cuts 0.82 / 0.45, purity against the TRUE D
    model = to_merged(wA, cs)
    test = [make_burst('stack') for _ in range(200)] + [make_burst('field') for _ in range(200)]
    p = np.concatenate([p_of(model, B['Z'], B['Ln']) for B in test])
    D = np.concatenate([B['D'] for B in test])
    sharp = p >= 0.82
    likely = (p >= 0.45) & ~sharp
    print(
        f'levels (fresh bursts): sharp purity P(D < L1) {np.mean(D[sharp] < L1):.3f}, reach {np.mean(sharp[D < L1]):.3f}; '
        f'likely purity {np.mean(D[likely] < L1):.3f}; sharp frames at D >= 2 L1: {int(np.sum(D[sharp] >= 2 * L1))}'
    )
    lo, hi = math.log2(L1) - math.log(0.82 / 0.18) / model['k'], math.log2(L1) - math.log(0.45 / 0.55) / model['k']
    print(
        f'cuts in px through the Blur Estimate: sharp at D_hat <= {2**lo:.2f} px, likely at D_hat <= {2**hi:.2f} px (L1 {L1} px)'
    )


if __name__ == '__main__':
    main()
