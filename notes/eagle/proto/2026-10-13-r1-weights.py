# PROTOTYPE, not runtime code. eagle, 2026-10-13. numpy only (pandas only to read the af_field.py table, as the runtime does).
"""R1: Fusion Score weights refit and stricter level cuts against the Pair Rating picks (the user's own pairwise picks, HUMAN).

One command, rerunnable on a newer copy of picks.csv:

  source <magpie-data>/agent-env.sh
  $MAGPIE_PY notes/eagle/proto/2026-10-13-r1-weights.py PICKS.csv [--items 1-30] [--boot 1000] [--out DIR]

PICKS.csv  a read-only copy of the Pair Rating picks.csv (append only, so a later copy contains every earlier row).
--items    set items (1-based, the order of rate-2026-10.json) to use; default: all 46. Item 23 (skipped, occluded) and
           item 26 (unreliable) are always excluded; item 27 (too noisy) is run as a sensitivity case (with / without).
--out      scratch folder (default <magpie-data>/_scratch/r1-weights). The RAW features of the set's frames are computed
           once by the runtime (af_field.py of this checkout, merged11) into OUT/af and reused (delete OUT/af to redo).

Steps (each printed as a section; the report numbers come from this output):
  1. Replay of the picks per burst exactly as field/pairs.py Manager._replay does (trusted versions, current crop and part,
     undo, motion marks, legacy anchors of pr3/pr4) and the runtime fit (fit_bt, anchor_scale_d0 mixture over D0):
     per frame u = log2 D (D: disc diameter, sensor px, total blur on the anchor scale) and its se.
  2. Human grades of the rated frames: noise_bands.json near_miss user_grade (2026-10-12) first, else the 854-set grade
     (merged_v2.csv). Both are the user's own grades (HUMAN).
  3. The user's grade limits on the pair scale: ordinal probit P(grade <= k) = Phi((th_k - u) / sqrt(se^2 + s^2)), th_k = log2
     of the limit in px, s the user's grading noise (log2), maximum likelihood, burst bootstrap.
  4. Diffraction: is the Airy disc inside u (absolute scale) or must the limits carry it (hypot(L, airy))? Likelihood of
     the limit model with the Airy diameter scaled by kappa (0 = limits on u as is, 1 = limits hypot(L, airy) as
     field/blurscale.py does); D0 of the bursts against their Airy diameter.
  5. Fusion Score refit against the pair-derived target y = P(D < L1) = Phi((th_1 - u) / se): merged11 as shipped (M0),
     recalibration of its logit (A), the merged form with a prior centred on merged11 (B, lambda by leave-one-burst-out),
     the merged form from zero (C, lambda 5). Leave-one-burst-out; AUC, rank correlation with u, within-burst pair
     accuracy; paired differences against M0, burst bootstrap 95 % CI; weights with burst bootstrap CI.
  6. Level cuts: the shipped 0.67 / 0.34 / 0.10, the proposed 0.75 / 0.45 / 0.10, strict 0.82 / 0.45 / 0.10, and the
     cuts mapped from the px limits (the p at which P(D < L_k | p) = 0.5), against the pair-derived classes.
  7. Item 27: steps 3-6 with and without it.
Units: D disc diameter in sensor px; u = log2 D; logits natural; W75 = ln 3 / c1 log2 units.
"""

import argparse
import json
import math
import os
import subprocess
import sys
from collections import Counter, defaultdict

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, REPO)
from field import diffraction, merged, pairs  # noqa: E402

DATA = os.path.join(os.path.dirname(REPO), 'magpie-data')
SET = os.path.join(DATA, 'pair-sets', 'rate-2026-10.json')
NEAR = os.path.join(REPO, 'analysis-scripts', 'testsets', 'noise_bands.json')
G854 = os.path.join(DATA, '_scratch', 'rawnoise', 'merged854', 'merged_v2.csv')
OUTCOME = {'L': 1.0, 'R': 0.0, 'T': 0.5}
EXCLUDE = {23: 'skipped by the user (occluded)', 26: 'unreliable (user)'}
SENS = 27  # sensitivity item (user: too noisy)
GRADE = {'sharp': 0, 'slight': 1, 'soft': 2, 'verysoft': 2}
CUTS = {
    'shipped 0.67/0.34/0.10': (0.67, 0.34, 0.10),
    'proposed 0.75/0.45/0.10': (0.75, 0.45, 0.10),
    'strict 0.82/0.45/0.10': (0.82, 0.45, 0.10),
}
RNG = np.random.default_rng(20261013)


# ---------------------------------------------------------------------------------------------------------------------
# small numerics (no scipy)
# ---------------------------------------------------------------------------------------------------------------------
def _erf(x):
    """erf by Abramowitz and Stegun 7.1.26 (|error| < 1.5e-7), vectorised"""
    x = np.asarray(x, float)
    s = np.sign(x)
    a = np.abs(x)
    t = 1.0 / (1.0 + 0.3275911 * a)
    y = 1.0 - (
        ((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592
    ) * t * np.exp(-a * a)
    return s * y


def Phi(x):
    return 0.5 * (1.0 + _erf(np.asarray(x, float) / math.sqrt(2.0)))


def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -40, 40)))


def auc(score, label, w=None):
    """AUC of score for label 1 over label 0 (ties count half); w: optional per-row weights"""
    s, y = np.asarray(score, float), np.asarray(label, bool)
    w = np.ones(len(s)) if w is None else np.asarray(w, float)
    pos, neg = s[y], s[~y]
    wp, wn = w[y], w[~y]
    if len(pos) == 0 or len(neg) == 0:
        return math.nan
    d = pos[:, None] - neg[None, :]
    m = (d > 0) + 0.5 * (d == 0)
    return float((wp[:, None] * wn[None, :] * m).sum() / (wp.sum() * wn.sum()))


def rank(x):
    o = np.argsort(x, kind='mergesort')
    r = np.empty(len(x))
    r[o] = np.arange(len(x))
    # average ties
    xs = np.asarray(x)[o]
    i = 0
    while i < len(xs):
        j = i
        while j + 1 < len(xs) and xs[j + 1] == xs[i]:
            j += 1
        r[o[i : j + 1]] = 0.5 * (i + j)
        i = j + 1
    return r


def spearman(a, b):
    if len(a) < 3:
        return math.nan
    ra, rb = rank(np.asarray(a, float)), rank(np.asarray(b, float))
    if ra.std() == 0 or rb.std() == 0:
        return math.nan
    return float(np.corrcoef(ra, rb)[0, 1])


def nelder_mead(f, x0, step, iters=600, tol=1e-9):
    """plain Nelder-Mead minimiser (no scipy)"""
    n = len(x0)
    pts = [np.asarray(x0, float)]
    for k in range(n):
        p = np.asarray(x0, float).copy()
        p[k] += step[k]
        pts.append(p)
    val = [f(p) for p in pts]
    for _ in range(iters):
        o = np.argsort(val)
        pts, val = [pts[i] for i in o], [val[i] for i in o]
        if abs(val[-1] - val[0]) < tol:
            break
        c = np.mean(pts[:-1], axis=0)
        xr = c + (c - pts[-1])
        fr = f(xr)
        if fr < val[0]:
            xe = c + 2 * (c - pts[-1])
            fe = f(xe)
            pts[-1], val[-1] = (xe, fe) if fe < fr else (xr, fr)
        elif fr < val[-2]:
            pts[-1], val[-1] = xr, fr
        else:
            xc = c + 0.5 * (pts[-1] - c)
            fc = f(xc)
            if fc < val[-1]:
                pts[-1], val[-1] = xc, fc
            else:
                pts = [pts[0] + 0.5 * (p - pts[0]) for p in pts]
                val = [f(p) for p in pts]
    i = int(np.argmin(val))
    return pts[i], val[i]


# ---------------------------------------------------------------------------------------------------------------------
# 1. picks replay and the runtime fit
# ---------------------------------------------------------------------------------------------------------------------
def load_rows(path):
    import csv

    return list(csv.DictReader(open(path, newline='')))


def burst_key(item):
    p0 = item['frames'][0]['path']
    return f'{os.path.basename(os.path.dirname(p0))}/{os.path.basename(p0)}+{len(item["frames"])}'


def replay(rows, key, names):
    """Manager._replay on the rows of one burst. Returns dict(items, comps, cur (item -> D), legacy (item -> D), base,
    motion (frame names), unratable, crop, part) or None when the burst has no trusted judgement"""
    rs = [r for r in rows if r['burst'] == key]
    marks = [r['pick'] for r in rs if r['pick'] in pairs.MARKS]
    trusted = [r for r in rs if r['pipeline'] in pairs.TRUSTED and r['pick'] in OUTCOME]
    if not trusted:
        return None
    crop, part = trusted[-1]['crop'], trusted[-1]['part']  # the burst's current crop and part
    items = list(names)
    idx = {n: i for i, n in enumerate(names)}
    cur, legacy = {}, {}

    def item(name, ver):
        if not name.startswith('anchor:'):
            return idx.get(name)
        k = name if ver in pairs.SAME_CROPS else name + '@legacy'
        if k not in idx:
            try:
                d = float(name[7:])
            except ValueError:
                return None
            idx[k] = len(items)
            items.append(k)
            (cur if ver in pairs.SAME_CROPS else legacy)[idx[k]] = d
        return idx[k]

    comps, seq, motion, rowsk = [], [], set(), []
    for r in rs:
        p = r['pick']
        if p in pairs.MARKS or p == 'review':
            continue
        if p == pairs.MOTION:
            if r['a'] in names:
                (motion.add if r.get('note') == 'motion' else motion.discard)(r['a'])
            continue
        if p == 'undo':
            if seq and seq.pop():
                comps.pop()
                rowsk.pop()
            continue
        ver = r['pipeline']
        ok = ver in pairs.TRUSTED and r['crop'] == crop and r['part'] == part and p in OUTCOME
        ia = ib = None
        if ok:
            ia, ib = item(r['a'], ver), item(r['b'], ver)
            ok = ia is not None and ib is not None
        seq.append(ok)
        if ok:
            comps.append((ia, ib, OUTCOME[p]))
            rowsk.append(r)
    # base: the frame of the calibration pairs (current anchors 4.2 / 6) in the first current rows; with no current
    # rows, the registration reference (reg 0,0) of the legacy rows, and the legacy anchors act as the current group
    cal = Counter()
    for r in [r for r in rowsk if r['pipeline'] in pairs.SAME_CROPS][:8]:
        if {r['a'], r['b']} & {'anchor:4.2', 'anchor:6'}:
            cal.update(x for x in (r['a'], r['b']) if not x.startswith('anchor:'))
    base = idx[cal.most_common(1)[0][0]] if cal else None
    if not cur and legacy:
        refc = Counter()
        for r in rowsk:
            ra, rb = r['reg'].split('/')
            for nm, rg in ((r['a'], ra), (r['b'], rb)):
                if not nm.startswith('anchor:') and rg == '0,0':
                    refc[nm] += 1
        base = idx[refc.most_common(1)[0][0]] if refc else None
        cur, legacy = legacy, {}
    unr = bool(marks) and marks[-1] == 'unratable'
    return dict(
        items=items, comps=comps, cur=cur, legacy=legacy, base=base, motion=motion, unratable=unr, crop=crop, part=part
    )


def solve(rp, nf):
    """Burst.solve: fit_bt, then the anchor line with D0 averaged over its chi-square weights"""
    n = len(rp['items'])
    t, cov = pairs.fit_bt(n, rp['comps'])
    cnt = np.zeros(n, int)
    for i, j, _ in rp['comps']:
        cnt[i] += 1
        cnt[j] += 1
    pts = [(i, d, False) for i, d in rp['cur'].items() if cnt[i] > 0]
    pts += [(i, d, True) for i, d in rp['legacy'].items() if cnt[i] > 0]
    out = dict(t=t, cnt=cnt[:nf], c1=None, u=None, se=None, d0=None, d0_sd=None)
    if len(pts) < 3:
        return out
    fits = pairs.anchor_scale_d0(t, cov, pts, rp['base'])
    wt = np.array([f['w'] for f in fits])
    c1 = float(wt @ [f['c1'] for f in fits])
    ld0 = np.log2([f['d0'] for f in fits])
    out.update(
        c1=c1,
        d0=float(2 ** (wt @ ld0)),
        d0_sd=float(math.sqrt(max(wt @ ld0**2 - (wt @ ld0) ** 2, 0))),
    )
    if c1 > 0.3:
        us, ses = zip(*(pairs.log2d_of(t[:nf], cov[:nf, :nf], f['c0'], f['c1'], f['cc']) for f in fits))
        us, ses = np.array(us), np.array(ses)
        u = wt @ us
        out.update(u=u, se=np.sqrt(np.maximum(wt @ (ses**2 + us**2) - u**2, 0)))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# 2. grades, features
# ---------------------------------------------------------------------------------------------------------------------
def relkey(path):
    """'park1/100EOSR5/R52_0001.CR3' from any of the raw layouts (shoots/... or the old root)"""
    p = path.replace('\\', '/')
    for tag in ('/shoots/', 'shoots/', '/r52-raws/'):
        if tag in p:
            p = p.split(tag, 1)[1]
            break
    return p.lstrip('/')


def human_grades():
    """relkey -> (grade name, source). near-miss user_grade first (2026-10-12), then the 854-set grade"""
    out = {}
    import csv

    if os.path.exists(G854):
        for r in csv.DictReader(open(G854)):
            if r.get('grade'):
                out[relkey(r['path'])] = (r['grade'], '854 ' + (r.get('lsrc') or ''))
    nb = json.load(open(NEAR))['near_miss']
    for b in nb['bursts']:
        for f in b['frames']:
            if f.get('user_grade'):
                out[relkey(f['path'])] = (f['user_grade'], 'near-miss')
    return out


def ensure_af(out, paths):
    """the runtime's own rows (af_field.py of this checkout: RAW Box, RAW Detail, Edge Width, merged11 p) of the set frames"""
    af = os.path.join(out, 'af')
    if os.path.exists(os.path.join(af, 'frames.csv')):
        return af
    os.makedirs(out, exist_ok=True)
    env = dict(os.environ, MAGPIE_SCRATCH=os.path.join(out, 'tmp'))
    os.makedirs(env['MAGPIE_SCRATCH'], exist_ok=True)
    cmd = [
        sys.executable,
        os.path.join(REPO, 'af_field.py'),
        *paths,
        '--out',
        af,
        '-j',
        '12',
        '--no-sheets',
        '--no-plots',
    ]
    print('running af_field.py on', len(paths), 'frames ...', flush=True)
    subprocess.run(
        cmd,
        check=True,
        env=env,
        cwd=REPO,
        stdout=open(os.path.join(out, 'af.log'), 'w'),
        stderr=subprocess.STDOUT,
        timeout=7200,
    )
    return af


def features(af):
    """(dir, file) -> dict(feats (merged inputs or None), p (mg_p), fnum, n_eff, airy (disc px, 4 sigma), iso). The inputs
    are captured from the runtime's own scoring call (rawgate.score_frames -> merged_inputs), so they are exactly what
    merged11 scores"""
    import pandas as pd
    from field import rawgate

    fr = pd.read_csv(os.path.join(af, 'frames.csv'), low_memory=False)
    seen = []
    orig = rawgate.merged_inputs

    def spy(r):
        res = orig(r)
        seen.append(res[0])
        return res

    rawgate.merged_inputs = spy
    try:
        rawgate.score_frames(fr)
    finally:
        rawgate.merged_inputs = orig
    # score_frames calls merged_inputs once per single-box cpp row, in row order
    single = ((fr['box_backend'] == 'cpp') & (fr['af_mode'] == 'single')).to_numpy()
    rows = fr.to_dict('records')
    out, k = {}, 0
    for i, r in enumerate(rows):
        f = None
        if single[i]:
            f = seen[k]
            k += 1
        d = diffraction.terms(r)
        sa = d.get('sa')
        out[(str(r['dir']), str(r['file']))] = dict(
            feats=f,
            p=float(r['mg_p']) if r.get('mg_p') == r.get('mg_p') else math.nan,
            fnum=float(r.get('fnum') or math.nan),
            n_eff=float(d.get('n_eff') or math.nan),
            airy=4.0 * sa if sa else math.nan,
            iso=float(r.get('iso') or math.nan),
        )
    assert k == len(seen), (k, len(seen))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# 3. grade limits on the pair scale
# ---------------------------------------------------------------------------------------------------------------------
def limit_nll(params, u, se, g, airy, kappa):
    """ordinal probit; params th1, log(th2 - th1), log s. Limit k in px L_k = 2^th_k; with diffraction the limit a frame is
    held to is hypot(L_k, kappa airy)"""
    th1, dl, ls = params
    th = np.array([th1, th1 + math.exp(dl)])
    s = math.exp(ls)
    sd = np.sqrt(se**2 + s**2)
    a = np.nan_to_num(kappa * airy)
    lim = np.log2(np.hypot(2.0 ** th[None, :], a[:, None]))  # (n, 2)
    c = Phi((lim - u[:, None]) / sd[:, None])  # P(grade <= k)
    pk = np.where(g == 0, c[:, 0], np.where(g == 1, c[:, 1] - c[:, 0], 1 - c[:, 1]))
    return -float(np.sum(np.log(np.maximum(pk, 1e-12))))


def fit_limits(u, se, g, airy=None, kappa=0.0, quick=False):
    airy = np.zeros(len(u)) if airy is None else airy
    best = None
    for th1 in (1.5,) if quick else (1.0, 1.5, 2.0):
        for ls in (-1.5,) if quick else (-2.0, -1.0):
            x, v = nelder_mead(lambda p: limit_nll(p, u, se, g, airy, kappa), [th1, 0.0, ls], [0.3, 0.3, 0.5])
            if best is None or v < best[1]:
                best = (x, v)
    x, v = best
    return dict(L1=2 ** x[0], L2=2 ** (x[0] + math.exp(x[1])), s=math.exp(x[2]), nll=v)


# ---------------------------------------------------------------------------------------------------------------------
# 5. the Fusion Score form and its fits
# ---------------------------------------------------------------------------------------------------------------------
NAMES = ['bias', 'w_noise'] + [t[0] for t in merged.MAIN['terms']] + [t[0] + ' x Ln' for t in merged.MAIN['terms']]


def design(feats):
    """X row of the merged form: [1, Ln, z_1..z_5, z_1 Ln .. z_5 Ln] (z clipped, missing -> median, as merged._z)"""
    L = merged.noise_term(feats)
    z = [merged._z(feats.get(k), med, mu, sd) for k, _w, _wl, med, mu, sd in merged.MAIN['terms']]
    return np.array([1.0, L] + z + [v * L for v in z])


def beta_m11():
    M = merged.MAIN
    return np.array([M['bias'], M['w_noise']] + [t[1] for t in M['terms']] + [t[2] for t in M['terms']])


def fit_logistic(X, y, lam, prior, w=None, iters=100):
    """minimise sum w [-y log p - (1 - y) log(1 - p)] + lam / 2 |beta[1:] - prior[1:]|^2 + 1e-3 / 2 (beta_0 - prior_0)^2
    (fractional y allowed). Newton with step halving on the objective (no divergence on separable resamples)"""
    n, k = X.shape
    w = np.ones(n) if w is None else w
    P = np.eye(k) * lam
    P[0, 0] = 1e-3

    def obj(b):
        z = X @ b
        # log(1 + e^z) stable
        l1 = np.logaddexp(0, z)
        return float(np.sum(w * (l1 - y * z)) + 0.5 * (b - prior) @ P @ (b - prior))

    b = prior.copy()
    f = obj(b)
    for _ in range(iters):
        p = sigmoid(X @ b)
        g = X.T @ (w * (p - y)) + P @ (b - prior)
        H = (X * (w * p * (1 - p))[:, None]).T @ X + P
        step = np.linalg.solve(H, g)
        t = 1.0
        while t > 1e-6:
            bn = b - t * step
            fn = obj(bn)
            if fn <= f + 1e-12:
                break
            t *= 0.5
        b, df, f = bn, f - fn, fn
        if np.max(np.abs(t * step)) < 1e-9 or df < 1e-12:
            break
    return b


def fit_recal(lg, y):
    """A: logit' = a + b logit_m11 (a weak pull of b to 1, lambda 0.01)"""
    X = np.stack([np.ones_like(lg), lg], 1)
    return fit_logistic(X, y, 1e-2, np.array([0.0, 1.0]))


def px_line(lg, u, se):
    """Blur Estimate on the pair scale: u = a + b logit, weighted least squares with weights 1 / (se^2 + tau^2), tau^2 the
    scatter beyond the se (method of moments, iterated). Returns (a, b, tau)"""
    A = np.stack([np.ones_like(lg), lg], 1)
    tau2 = 0.25
    for _ in range(20):
        w = 1.0 / (se**2 + tau2)
        c = np.linalg.solve(A.T @ (A * w[:, None]), A.T @ (w * u))
        r = u - A @ c
        tau2 = max(float(np.sum(w * (r**2 - se**2)) / np.sum(w)), 1e-4)
    return float(c[0]), float(c[1]), math.sqrt(tau2)


# ---------------------------------------------------------------------------------------------------------------------
# metrics
# ---------------------------------------------------------------------------------------------------------------------
def pair_acc(score, u, burst, gap=0.28):
    """within-burst pair accuracy: frame pairs of one burst whose u differ by more than gap (2 W75), share the score orders
    as the pair scale does (ties half). -> (correct, n)"""
    c = n = 0.0
    for b in np.unique(burst):
        ix = np.where(burst == b)[0]
        for a in range(len(ix)):
            for bb in range(a + 1, len(ix)):
                i, j = ix[a], ix[bb]
                if abs(u[i] - u[j]) <= gap:
                    continue
                n += 1
                s = (score[i] - score[j]) * (u[j] - u[i])  # sharper (smaller u) should score higher
                c += 1.0 if s > 0 else 0.5 if s == 0 else 0.0
    return c, n


def metrics(score, u, lab, burst):
    c, n = pair_acc(score, u, burst)
    wb = [spearman(score[burst == b], -u[burst == b]) for b in np.unique(burst) if (burst == b).sum() >= 4]
    return dict(
        auc=auc(score, lab),
        rho=spearman(score, -u),
        rho_wb=float(np.nanmean(wb)) if wb else math.nan,
        pacc=c / n if n else math.nan,
        npairs=n,
    )


def boot_burst(fn, burst, B):
    """fn(index array) -> dict of numbers, on burst-resampled rows; returns list of dicts"""
    ub = np.unique(burst)
    by = {b: np.where(burst == b)[0] for b in ub}
    out = []
    for _ in range(B):
        pick = RNG.choice(ub, len(ub), replace=True)
        ix = np.concatenate([by[b] for b in pick])
        out.append(fn(ix, pick))
    return out


def ci(vals):
    v = np.array([x for x in vals if x == x])
    if len(v) == 0:
        return (math.nan, math.nan)
    return (float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5)))


def levels_of(p, cuts):
    return np.where(p >= cuts[0], 0, np.where(p >= cuts[1], 1, np.where(p >= cuts[2], 2, 3)))


def cut_table(p, k):
    """level (0 sharp, 1 likely, 2 unsure, 3 soft) of p against the pair class k (0 sharp ... 3 very soft)"""

    def run(cuts):
        lv = levels_of(p, cuts)
        s = lv == 0
        ba = np.mean([np.mean(lv[k == c] == c) for c in range(4) if (k == c).any()])
        return dict(
            purity=float(np.mean(k[s] == 0)) if s.any() else math.nan,
            reach=float(np.mean(lv[k == 0] == 0)) if (k == 0).any() else math.nan,
            exact=float(np.mean(lv == k)),
            within1=float(np.mean(np.abs(lv - k) <= 1)),
            ba=float(ba),
            n_sharp=int(s.sum()),
            bad_sharp=int(np.sum(s & (k >= 2))),
        )

    return run


def px_cuts(lg, u, se, lims):
    """the p at which P(D < L_k | p) = 0.5 for each limit, from a logistic of the soft target Phi((log2 L_k - u) / se) on the
    logit (one fit per limit)"""
    out = []
    for L in lims:
        y = Phi((math.log2(L) - u) / np.maximum(se, 1e-3))
        a, b = fit_recal(lg, y)
        out.append(float(sigmoid(-a / b)) if b > 0 else math.nan)
    return out


# ---------------------------------------------------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------------------------------------------------
def parse_items(s, n):
    if not s:
        return set(range(1, n + 1))
    out = set()
    for part in s.split(','):
        a, _, b = part.partition('-')
        out |= set(range(int(a), int(b or a) + 1))
    return out


def fmt(x, d=3):
    return 'nan' if x is None or x != x else f'{x:.{d}f}'


def analyse(T, tag, B, lam_grid=(1, 3, 10, 30, 100, 300), limit_exclude=()):
    """steps 3, 5, 6 on the frame table T (dict of arrays). Returns a summary dict for the sensitivity comparison"""
    print(f'\n######## analysis: {tag} ########')
    S = {}
    # ---- 3. limits from the human grades
    gm = (T['grade'] >= 0) & ~np.isin(T['burst'], list(limit_exclude))
    u, se, g, br = T['u'][gm], T['se'][gm], T['grade'][gm], T['burst'][gm]
    print(
        f'graded frames (human): {gm.sum()} in {len(np.unique(br))} bursts; sharp {np.sum(g == 0)}, slight {np.sum(g == 1)}, soft {np.sum(g == 2)}'
    )
    lim = fit_limits(u, se, g)
    bl = boot_burst(lambda ix, _p: fit_limits(u[ix], se[ix], g[ix], quick=True), br, B)
    S['L1'], S['L2'], S['s'] = lim['L1'], lim['L2'], lim['s']
    S['L1_ci'], S['L2_ci'] = ci([b['L1'] for b in bl]), ci([b['L2'] for b in bl])
    print(
        f"limits (ordinal probit, se + user noise s): sharp/slight L1 {lim['L1']:.2f} px [{S['L1_ci'][0]:.2f}, {S['L1_ci'][1]:.2f}], "
        f"slight/soft L2 {lim['L2']:.2f} px [{S['L2_ci'][0]:.2f}, {S['L2_ci'][1]:.2f}], s {lim['s']:.2f} log2 [{ci([b['s'] for b in bl])[0]:.2f}, {ci([b['s'] for b in bl])[1]:.2f}]"
    )
    print(
        f'  sharp-over-slight AUC of -u: {auc(-u[g <= 1], g[g <= 1] == 0):.3f}; agreement at L1: {np.mean((u < math.log2(lim["L1"])) == (g == 0)):.3f}'
    )
    for L in (1.5, 2.0, 2.5, 3.0, 3.5, 4.0):
        print(f'  agreement sharp vs not at {L} px: {np.mean((u < math.log2(L)) == (g == 0)):.3f}')
    # ---- 4. diffraction (on the graded rows)
    a = T['airy'][gm]
    print(
        'diffraction: limit model hypot(L, kappa airy); -log L by kappa (airy = disc 4 sigma of the file N_eff and pitch):'
    )
    res = []
    for kap in (0.0, 0.5, 1.0, 1.5, 2.0):
        r = fit_limits(u, se, g, a, kap)
        res.append((kap, r))
        print(f"  kappa {kap:.1f}: nll {r['nll']:.2f}  L1 {r['L1']:.2f} L2 {r['L2']:.2f} s {r['s']:.2f}")
    S['diff'] = res
    for nb, lo, hi in (('f/7.1 and below', 0, 8), ('f/8 and above', 8, 99)):
        m = (T['fnum'][gm] >= lo) & (T['fnum'][gm] < hi)
        if m.sum() >= 6 and len(set(g[m])) > 1:
            r = fit_limits(u[m], se[m], g[m])
            print(
                f"  limits on u, {nb}: {m.sum()} frames, {len(np.unique(br[m]))} bursts, L1 {r['L1']:.2f} px, L2 {r['L2']:.2f}"
            )
    # ---- pair-derived target and classes
    th1, th2 = math.log2(S['L1']), math.log2(S['L2'])
    th3 = th2 + 1.0  # very soft: one doubling above the slight/soft limit (the Blur Scale's ratio); not fitted
    S['L3'] = 2**th3
    ok = T['feat_ok'] & ~T['motion']
    X, lg0, uu, ss, bb = T['X'][ok], T['lg0'][ok], T['u'][ok], T['se'][ok], T['burst'][ok]
    y = Phi((th1 - uu) / np.maximum(ss, 1e-3))
    lab = uu < th1
    k = np.where(uu < th1, 0, np.where(uu < th2, 1, np.where(uu < th3, 2, 3)))
    print(
        f'\nfit rows: {ok.sum()} frames with merged inputs and no motion mark, {len(np.unique(bb))} bursts; '
        f'pair-derived classes (u vs L1 / L2 / L3={S["L3"]:.2f}): {np.bincount(k, minlength=4).tolist()}; mean y {y.mean():.3f}'
    )
    # ---- 5. fits, leave one burst out
    b0 = beta_m11()
    ub = np.unique(bb)

    def lobo(fitfn):
        out = np.zeros(len(uu))
        for b in ub:
            tr, te = bb != b, bb == b
            out[te] = fitfn(tr)(te)
        return out

    def fA(tr):
        c = fit_recal(lg0[tr], y[tr])
        return lambda te: c[0] + c[1] * lg0[te]

    def fB(lam):
        def f(tr):
            bta = fit_logistic(X[tr], y[tr], lam, b0)
            return lambda te: X[te] @ bta

        return f

    def fC(tr):
        bta = fit_logistic(X[tr], y[tr], 5.0, np.zeros(len(b0)))
        return lambda te: X[te] @ bta

    def ll(lg):
        p = np.clip(sigmoid(lg), 1e-9, 1 - 1e-9)
        return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))

    print('lambda of B (prior on merged11) by leave-one-burst-out log loss:')
    best = None
    for lam in lam_grid:
        v = ll(lobo(fB(lam)))
        print(f'  lambda {lam}: {v:.4f}')
        if best is None or v < best[1]:
            best = (lam, v)
    lamB = best[0]
    S['lamB'] = lamB
    pred = {
        'M0 merged11': lg0,
        'A recal': lobo(fA),
        f'B prior m11 (lambda {lamB})': lobo(fB(lamB)),
        'C free (lambda 5)': lobo(fC),
    }
    print(
        '\nleave-one-burst-out, pair-derived target (AUC: sharp in px vs not; rho: Spearman with -u; rho_wb: mean within burst; pacc: within-burst pairs with |du| > 0.28 log2):'
    )
    base = metrics(lg0, uu, lab, bb)
    for name, lg in pred.items():
        m = metrics(lg, uu, lab, bb)
        print(
            f"  {name:28s} logloss {ll(lg):.4f}  AUC {m['auc']:.3f}  rho {m['rho']:.3f}  rho_wb {m['rho_wb']:.3f}  pacc {m['pacc']:.3f} ({int(m['npairs'])} pairs)"
        )
    # the user's own grades as the target (graded rows among the fit rows): merged11 and the LOBO refits
    hg = T['grade'][ok]
    hm = hg >= 0
    if hm.sum() >= 10:
        print(
            f'  human target (graded fit rows, {hm.sum()} frames; sharp vs slight or worse): '
            + '  '.join(f'{nm.split()[0]} AUC {auc(lg[hm], hg[hm] == 0):.3f}' for nm, lg in pred.items())
            + f'  | -u AUC {auc(-uu[hm], hg[hm] == 0):.3f}'
        )
    # paired differences against M0
    print('paired differences against M0, burst bootstrap 95 % CI:')
    S['paired'] = {}
    for name, lg in list(pred.items())[1:]:

        def fn(ix, _p, lg=lg):
            a1, a0 = metrics(lg[ix], uu[ix], lab[ix], bb[ix]), metrics(lg0[ix], uu[ix], lab[ix], bb[ix])
            return {kk: a1[kk] - a0[kk] for kk in ('auc', 'rho', 'pacc')}

        bs = boot_burst(fn, bb, max(200, B // 5))
        m1 = metrics(lg, uu, lab, bb)
        line = []
        for kk in ('auc', 'rho', 'pacc'):
            c = ci([x[kk] for x in bs])
            line.append(f'{kk} {m1[kk] - base[kk]:+.3f} [{c[0]:+.3f}, {c[1]:+.3f}]')
            S['paired'][(name, kk)] = (m1[kk] - base[kk], c)
        print(f'  {name:28s} ' + '  '.join(line))
    # weights of the full-data fits with burst bootstrap CI
    bA = fit_recal(lg0, y)
    bB = fit_logistic(X, y, lamB, b0)
    bC = fit_logistic(X, y, 5.0, np.zeros(len(b0)))
    bsA = boot_burst(lambda ix, _p: fit_recal(lg0[ix], y[ix]), bb, B)
    bsB = boot_burst(lambda ix, _p: fit_logistic(X[ix], y[ix], lamB, b0), bb, B)
    S['A'], S['B'] = bA, bB
    S['A_ci'] = [ci([v[j] for v in bsA]) for j in range(2)]
    S['B_ci'] = [ci([v[j] for v in bsB]) for j in range(len(b0))]
    print(
        f"\nA recal: logit' = {bA[0]:+.3f} [{S['A_ci'][0][0]:+.3f}, {S['A_ci'][0][1]:+.3f}] + {bA[1]:.3f} [{S['A_ci'][1][0]:.3f}, {S['A_ci'][1][1]:.3f}] x logit_m11"
    )
    print(f'weights (merged11 | B lambda {lamB} [95 % burst CI] | C lambda 5):')
    for j, nm in enumerate(NAMES):
        c = S['B_ci'][j]
        print(f'  {nm:18s} {b0[j]:+.3f} | {bB[j]:+.3f} [{c[0]:+.3f}, {c[1]:+.3f}] | {bC[j]:+.3f}')
    # ---- 6. cuts
    print(
        '\nlevel cuts on the pair-derived classes (sharp level purity = share with D < L1; reach = share of D < L1 frames in the sharp level; bad = sharp-level frames with D >= L2):'
    )
    p0 = sigmoid(lg0)
    pA = sigmoid(bA[0] + bA[1] * lg0)
    pB = sigmoid(X @ bB)
    S['cuts'] = {}
    lims = (S['L1'], S['L2'], S['L3'])
    pxc0 = px_cuts(lg0, uu, ss, lims)
    pxcB = px_cuts(X @ bB, uu, ss, lims)
    bpx = boot_burst(lambda ix, _p: px_cuts(lg0[ix], uu[ix], ss[ix], lims), bb, max(200, B // 5))
    S['pxcuts'] = pxc0
    S['pxcuts_ci'] = [ci([v[j] for v in bpx]) for j in range(3)]
    print(
        'px-mapped cuts on merged11 p (P(D < L_k | p) = 0.5): '
        + ', '.join(f'{c:.3f} [{lo:.3f}, {hi:.3f}]' for c, (lo, hi) in zip(pxc0, S['pxcuts_ci']))
    )
    print('px-mapped cuts on the B refit p: ' + ', '.join(f'{c:.3f}' for c in pxcB))
    allcuts = dict(CUTS)
    allcuts['px-mapped (merged11)'] = tuple(pxc0)
    for model, p in (('merged11 p', p0), ('B refit p (in sample)', pB)):
        run = cut_table(p, k)
        for nm, cuts in allcuts.items():
            r = run(cuts)
            bs = boot_burst(lambda ix, _p, cuts=cuts, p=p: cut_table(p[ix], k[ix])(cuts), bb, max(200, B // 5))
            pc, rc, bc = ci([x['purity'] for x in bs]), ci([x['reach'] for x in bs]), ci([x['ba'] for x in bs])
            S['cuts'][(model, nm)] = r
            print(
                f"  {model:22s} {nm:26s} purity {r['purity']:.3f} [{pc[0]:.3f}, {pc[1]:.3f}]  reach {r['reach']:.3f} [{rc[0]:.3f}, {rc[1]:.3f}]  "
                f"exact {r['exact']:.3f}  within1 {r['within1']:.3f}  BA {r['ba']:.3f} [{bc[0]:.3f}, {bc[1]:.3f}]  n_sharp {r['n_sharp']}  bad {r['bad_sharp']}"
            )
    # Blur Estimate on the pair scale: px of each cut
    a_, b_, tau = px_line(lg0, uu, ss)
    bl_ = boot_burst(lambda ix, _p: px_line(lg0[ix], uu[ix], ss[ix]), bb, max(200, B // 5))
    S['pxline'] = (a_, b_, tau)
    print(
        f'Blur Estimate on the pair scale: log2 D = {a_:+.3f} {b_:+.3f} x logit_m11, scatter tau {tau:.2f} log2 beyond se'
    )
    for c in (0.45, 0.50, 0.67, 0.71, 0.75, 0.82, 0.89, 0.34, 0.10):
        lgc = math.log(c / (1 - c))
        v = [2 ** (x[0] + x[1] * lgc) for x in bl_]
        lo, hi = ci(v)
        print(f'  p {c:.2f}: median D {2 ** (a_ + b_ * lgc):.2f} px [{lo:.2f}, {hi:.2f}]')
    # strict cut: smallest merged11 p cut whose sharp level reaches purity 0.90
    for target in (0.85, 0.90, 0.95):
        cs = None
        for c in np.arange(0.50, 0.99, 0.01):
            s = p0 >= c
            if s.sum() >= 10 and np.mean(k[s] == 0) >= target:
                cs = c
                break
        print(
            f'  merged11 sharp cut for purity >= {target:.2f}: {fmt(cs, 2)}'
            + (f" (reach {np.mean(p0[k == 0] >= cs):.3f})" if cs else '')
        )
    _ = pA
    return S


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('picks')
    ap.add_argument('--items', default='')
    ap.add_argument('--boot', type=int, default=1000)
    ap.add_argument('--out', default=os.path.join(DATA, '_scratch', 'r1-weights'))
    ap.add_argument('--set', default=SET)
    ap.add_argument(
        '--limit-exclude',
        default='2',
        help='items left out of the grade-limit fit only (item 2, b34: semi-unreliable, user 2026-10-14)',
    )
    ap.add_argument('--sens', type=int, default=SENS, help='sensitivity item: steps 3-7 with and without it')
    ap.add_argument(
        '--min-c1',
        type=float,
        default=2.0,
        help='bursts whose anchor slope c1 is below this have no identified px scale and are left out of steps 3-7',
    )
    a = ap.parse_args()
    S = json.load(open(a.set))['bursts']
    want = parse_items(a.items, len(S))
    rows = load_rows(a.picks)
    print(f'picks: {a.picks}, {len(rows)} rows; pipelines {dict(Counter(r["pipeline"] for r in rows))}')
    af = ensure_af(a.out, [f['path'] for b in S for f in b['frames']])
    F = features(af)
    G = human_grades()

    # ---- 1. per burst
    print(
        '\n######## 1. pair scale per burst (runtime fit: fit_bt NU %.1f PRIOR_SD %.1f, anchor_scale_d0 mixture) ########'
        % (pairs.NU, pairs.PRIOR_SD)
    )
    recs = []
    for it in sorted(want):
        b = S[it - 1]
        names = [os.path.basename(f['path']) for f in b['frames']]
        key = burst_key(b)
        rp = replay(rows, key, names)
        if it in EXCLUDE:
            print(f'item {it} {b["id"]}: excluded ({EXCLUDE[it]})')
            continue
        if rp is None:
            print(f'item {it} {b["id"]}: no trusted judgement')
            continue
        nf = len(names)
        sol = solve(rp, nf)
        nj = len(rp['comps'])
        fx = [
            F.get((os.path.basename(os.path.dirname(f['path'])), os.path.basename(f['path'])), {}) for f in b['frames']
        ]
        fnum = np.nanmedian([x.get('fnum', math.nan) for x in fx])
        airy = np.nanmedian([x.get('airy', math.nan) for x in fx])
        head = (
            f'item {it} {b["id"]} ISO {b["iso"]} f/{fnum:.1f} airy {airy:.2f} px part {rp["part"]}: {nj} judgements, '
            f'c1 {fmt(sol["c1"], 2)} (W75 {fmt(math.log(3) / sol["c1"] if sol["c1"] and sol["c1"] > 0 else math.nan, 2)}), '
            f'D0 {fmt(sol["d0"], 2)} px (sd {fmt(sol["d0_sd"], 2)} log2)'
            + ('  [UNRATABLE mark]' if rp['unratable'] else '')
            + ('  [sensitivity item]' if it == SENS else '')
        )
        print(head)
        if sol['u'] is None:
            print('   no px scale (c1 <= 0.3 or < 3 anchors)')
            continue
        if sol['c1'] < a.min_c1:
            print(
                f'   c1 below {a.min_c1}: px scale not identified, burst left out of the fits (listed for the record)'
            )
        for i, nm in enumerate(names):
            if sol['cnt'][i] == 0:
                continue
            rk = relkey(b['frames'][i]['path'])
            gr, src = G.get(rk, ('', ''))
            x = fx[i]
            mot = nm in rp['motion'] or gr == 'motion'
            print(
                f'   {nm}{"*" if i == rp["base"] else " "} D {2 ** sol["u"][i]:5.2f} px  u {sol["u"][i]:+.2f} se {sol["se"][i]:.2f}  n {sol["cnt"][i]:2d}'
                f'  p11 {fmt(x.get("p"), 3)}  grade {gr or "-"}{" (" + src + ")" if gr else ""}{"  MOTION" if mot else ""}'
            )
            recs.append(
                dict(
                    item=it,
                    name=nm,
                    u=float(sol['u'][i]),
                    se=float(sol['se'][i]),
                    grade=GRADE.get(gr, -1),
                    motion=mot,
                    fnum=x.get('fnum', math.nan),
                    airy=x.get('airy', math.nan),
                    iso=x.get('iso', math.nan),
                    feats=x.get('feats'),
                    p=x.get('p', math.nan),
                    d0=sol['d0'],
                    d0_sd=sol['d0_sd'],
                    c1=sol['c1'],
                )
            )
    # per-frame pair scale for later work (R2): one CSV row per rated frame
    import csv

    with open(os.path.join(a.out, 'frames_u.csv'), 'w', newline='') as fh:
        wr = csv.writer(fh)
        wr.writerow(
            [
                'item',
                'frame',
                'D_px',
                'u_log2',
                'se_log2',
                'motion',
                'grade_human',
                'p_merged11',
                'fnum',
                'airy_px',
                'burst_c1',
                'burst_d0_px',
                'in_fits',
            ]
        )
        for r in recs:
            gname = {0: 'sharp', 1: 'slight', 2: 'soft'}.get(r['grade'], '')
            wr.writerow(
                [
                    r['item'],
                    r['name'],
                    f"{2 ** r['u']:.3f}",
                    f"{r['u']:.4f}",
                    f"{r['se']:.4f}",
                    int(r['motion']),
                    gname,
                    f"{r['p']:.4f}",
                    r['fnum'],
                    f"{r['airy']:.3f}",
                    f"{r['c1']:.3f}",
                    f"{r['d0']:.3f}",
                    int(r['c1'] >= a.min_c1),
                ]
            )
    # check: the captured inputs reproduce merged11's p
    dif = [abs(merged.score(r['feats']) - r['p']) for r in recs if r['feats'] is not None and r['p'] == r['p']]
    print(
        f'\ncheck: merged.score of the captured inputs against mg_p, max |diff| {max(dif) if dif else math.nan:.2e} over {len(dif)} frames'
    )
    # D0 against the Airy diameter, per burst (one row per burst)
    seen = {}
    for r in recs:
        seen.setdefault(r['item'], r)
    d0 = np.array([math.log2(r['d0']) for r in seen.values()])
    ay = np.array([r['airy'] for r in seen.values()])
    fn = np.array([r['fnum'] for r in seen.values()])
    print(
        '\nD0 (base frame blur on the pair scale) by f-number, per burst: '
        + '; '.join(f'f/{f:.1f} {2**v:.2f}' for f, v in sorted(zip(fn, d0)))
    )
    for lo, hi, nm in ((0, 8, 'f/7.1 and below'), (8, 99, 'f/8 and above')):
        m = (fn >= lo) & (fn < hi)
        if m.any():
            print(
                f'  {nm}: {m.sum()} bursts, geometric mean D0 {2 ** d0[m].mean():.2f} px, mean Airy disc {ay[m].mean():.2f} px'
            )

    def table(rs):
        T = dict(
            u=np.array([r['u'] for r in rs]),
            se=np.array([r['se'] for r in rs]),
            grade=np.array([r['grade'] if not r['motion'] else -1 for r in rs]),
            motion=np.array([r['motion'] for r in rs]),
            burst=np.array([r['item'] for r in rs]),
            fnum=np.array([r['fnum'] for r in rs], float),
            airy=np.array([r['airy'] for r in rs], float),
            feat_ok=np.array([r['feats'] is not None and merged.which(r['feats']) == 'main' for r in rs]),
        )
        T['X'] = np.array([design(r['feats']) if ok else np.zeros(len(NAMES)) for r, ok in zip(rs, T['feat_ok'])])
        T['lg0'] = T['X'] @ beta_m11()
        return T

    keep = [r for r in recs if r['c1'] >= a.min_c1]
    print(f'\nkept for steps 3-7: {len(keep)} frames in {len(set(r["item"] for r in keep))} bursts (c1 >= {a.min_c1})')
    lx = tuple(int(x) for x in a.limit_exclude.split(',') if x)
    print(f'items left out of the limit fit: {lx}')
    Sw = analyse(table(keep), f'item {a.sens} in', a.boot, limit_exclude=lx)
    Sn = analyse(table([r for r in keep if r['item'] != a.sens]), f'item {a.sens} out', a.boot, limit_exclude=lx)
    # ---- 7. sensitivity summary
    print(f'\n######## 7. item {a.sens} sensitivity (with -> without) ########')
    for kk in ('L1', 'L2', 's'):
        print(
            f'  {kk}: {Sw[kk]:.2f} -> {Sn[kk]:.2f}'
            + (f'  CI {Sw[kk + "_ci"]} -> {Sn[kk + "_ci"]}' if kk + '_ci' in Sw else '')
        )
    print(f"  A recal: {Sw['A'][0]:+.3f} {Sw['A'][1]:.3f} -> {Sn['A'][0]:+.3f} {Sn['A'][1]:.3f}")
    print(f"  lambda B: {Sw['lamB']} -> {Sn['lamB']}")
    for j, nm in enumerate(NAMES):
        w, n = Sw['B'][j], Sn['B'][j]
        half = (Sw['B_ci'][j][1] - Sw['B_ci'][j][0]) / 2
        print(
            f'  B {nm:18s} {w:+.3f} -> {n:+.3f}  (shift / CI half-width {abs(n - w) / half if half > 0 else math.nan:.2f})'
        )
    print(
        '  px-mapped cuts: '
        + ', '.join(f'{x:.3f}' for x in Sw['pxcuts'])
        + ' -> '
        + ', '.join(f'{x:.3f}' for x in Sn['pxcuts'])
    )


if __name__ == '__main__':
    main()
