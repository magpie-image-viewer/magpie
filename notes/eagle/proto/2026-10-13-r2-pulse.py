# PROTOTYPE, not runtime code.
# R2 (eagle 2026-10-13): focus pulse / hunting / drift / miss inside a burst, from the Pair Rating picks (the user's own
# judgements, HUMAN), and what the per-frame metadata says about it.
#
# Usage (rerunnable on a newer picks file):
#   source <repo>/../magpie-data/agent-env.sh
#   $MAGPIE_PY notes/eagle/proto/2026-10-13-r2-pulse.py --picks <picks.csv> --set <rate-2026-10.json> --out <scratch dir>
#       [--step 0.14] [--z 1.645] [--items 1-30]
# Inputs are read only (picks copy, set file, CR3 headers through field/fastmeta). Outputs go to --out:
#   frames.csv  one row per rated-window frame: u, se, se_rel, departure, flags, metadata features
#   bursts.csv  one row per item: class under the point rule and the significance rule, counts
#   timeline_<NN>_<id>.png, timelines_all.png   per-burst defocus timelines
#   detector.txt  univariate AUCs and the leave-one-burst-out logistic detector
#   meta_cache.json  per-file metadata (reused on the next run)
#
# Model of a frame (field/pairs.py, the runtime fit, reused as is): Davidson Bradley-Terry strengths t of the frames and
# anchors; anchors at t = c0 - c1 log2 hypot(D, D0); u = log2 D of a frame (D = total blur disc, sensor px, D0 the base
# crop's own blur, fitted). se (runtime) includes the scale uncertainty (c0, c1), which is common to all frames of a burst
# and cancels in a within-burst comparison; se_rel = sqrt(var t_i) / c1 is the within-burst se used for the departures.
#
# Departure of frame i: d_i = u_i - trend_i (trend = weighted median of the burst, or the weighted line when the drift
# test passes). Point rule: d_i > step. Significance rule: d_i > max(step, z * se_rel_i). step = the pooled
# discrimination step W75 = 0.14 log2 (KNOWLEDGE 5m; 95 % 0.11-0.22).
import argparse
import csv
import json
import math
import os
import sys
from collections import Counter, defaultdict

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, REPO)
from field import fastmeta, meta, pairs  # noqa: E402

OUTC = {'L': 1.0, 'R': 0.0, 'T': 0.5}
EXCLUDE = {23: 'skipped (occluded)', 26: 'unreliable (user)'}
SENSITIVITY = {27: 'noisy (user)'}
SE_WEAK = 1.0  # a burst whose median within-burst se exceeds this (log2) is not classified (dark or flat crops)
NOTES = {
    7: 'motion frames marked',
    15: 'AF point on grass (AF-point truth, not subject)',
    17: 'belly edge picks',
    40: 'static leaf near perch (AF/timeline truth, not subject)',
}


# ---------------------------------------------------------------------------------------------------------------------
# picks -> per-burst fit
# ---------------------------------------------------------------------------------------------------------------------
def load_picks(path):
    """replay like Manager._replay: per burst, the kept rows in order (an undo drops the burst's last pick row, trusted or
    not); motion marks, last row per frame wins; marks rows (unratable / ratable) recorded separately"""
    seq = defaultdict(list)  # burst -> list of rows (trusted or not), undo pops
    motion = defaultdict(dict)
    marks = defaultdict(list)
    for r in csv.DictReader(open(path)):
        k = r['burst']
        if r['pick'] == 'review':  # the Gap Pairs review row is no judgement
            continue
        if r['pick'] in pairs.MARKS:
            marks[k].append(r['pick'])
            continue
        if r['pick'] == pairs.MOTION:
            motion[k][r['a']] = r.get('note') == 'motion'
            continue
        if r['pick'] == 'undo':
            if seq[k]:
                seq[k].pop()
            continue
        seq[k].append(r)
    kept = {k: [r for r in v if r['pipeline'] in pairs.TRUSTED] for k, v in seq.items()}
    mot = {k: {f for f, on in v.items() if on} for k, v in motion.items()}
    return kept, mot, marks


def anchor_d(name):
    return float(name[7:])


def fit_burst(rows, names, iso):
    """the runtime fit (pairs.Burst.solve) on the kept rows of one burst. Frames = the set window's file names.
    pr5/pr6 rows: anchors are the burst's own ladder; pr3/pr4 rows: legacy anchor items. A burst with only pr3/pr4 rows
    uses its old anchors as its own ladder (as the pair checks did). Base (b.ref) = the calibration frame of the current
    group (most frequent frame against anchors 4.2 / 6 in the first 12 such rows), else the frame registered at 0,0"""
    cur = [r for r in rows if r['pipeline'] in pairs.SAME_CROPS]
    if cur:
        ladder = tuple(pairs.anchor_ladder(iso))
        used = {anchor_d(x) for r in cur for x in (r['a'], r['b']) if x.startswith('anchor:')}
        if not all(any(abs(d - l) < 1e-6 for l in ladder) for d in used):  # ladder mismatch: take the other one
            ladder = tuple(pairs.ANCHOR_D_HIGH if ladder == tuple(pairs.ANCHOR_D) else pairs.ANCHOR_D)
    else:
        ladder = tuple(sorted({anchor_d(x) for r in rows for x in (r['a'], r['b']) if x.startswith('anchor:')}))
    b = pairs.Burst('k', 'k', names)
    b.set_ladder(ladder)
    b.items = list(names) + [f'anchor:{d:g}' for d in ladder]
    b.ok = [True] * len(names)
    b.mach = [None] * len(names)
    idx = {nm: i for i, nm in enumerate(names)}

    def item(name, ver):
        if not name.startswith('anchor:'):
            return idx.get(name)
        d = anchor_d(name)
        if ver in pairs.SAME_CROPS or not cur:
            for k, l in enumerate(ladder):
                if abs(l - d) < 1e-6:
                    return len(names) + k
            return None
        key = f'anchor:{d:g}@legacy'
        if key not in b.items:
            b.items.append(key)
            b.legacy[len(b.items) - 1] = d
        return b.items.index(key)

    for r in rows:
        ia, ib = item(r['a'], r['pipeline']), item(r['b'], r['pipeline'])
        if ia is None or ib is None:
            continue
        b.comps.append((ia, ib, OUTC[r['pick']], ia))
    # base frame
    cal = Counter()
    src = cur if cur else rows
    hits = [r for r in src if {r['a'], r['b']} & {'anchor:4.2', 'anchor:6'}][:12]
    for r in hits:
        cal.update(x for x in (r['a'], r['b']) if not x.startswith('anchor:') and x in idx)
    if cal:
        b.ref = idx[cal.most_common(1)[0][0]]
    else:
        reg0 = Counter()
        for r in rows:
            ra, rb = (r['reg'].split('/') + ['', ''])[:2]
            for nm, rg in ((r['a'], ra), (r['b'], rb)):
                if nm in idx and rg == '0,0':
                    reg0[nm] += 1
        b.ref = idx[reg0.most_common(1)[0][0]] if reg0 else 0
    sol = b.solve()
    cnt = b.counts()[: len(names)]
    out = dict(n_picks=len(b.comps), cnt=cnt, ok_scale=sol['ok_scale'], ref=b.ref, ladder=ladder)
    if sol['ok_scale']:
        c1 = sol['c1']
        out.update(
            u=np.array(sol['u']),
            se=np.array(sol['se']),
            c1=c1,
            d0=sol['d0']['cur'],
            se_rel=np.sqrt(np.diag(sol['cov'])[: len(names)]) / c1,
        )
    return out


# ---------------------------------------------------------------------------------------------------------------------
# metadata
# ---------------------------------------------------------------------------------------------------------------------
META_KEYS = (
    'SubSecDateTimeOriginal',
    'Canon_0x4058',
    'FocusDistanceLower',
    'FocusDistanceUpper',
    'LensFocusDriveCount',
    'LensDriveCount2',
    'AFTrackingArea',
    'AFAreaXPositions',
    'AFAreaYPositions',
    'AFAreaWidths',
    'ValidAFPoints',
    'AFPointsInFocus',
    'AFDetectedSubject',
    'AFTrackingTarget',
    'AFDetectedParts',
    'BurstShotNumber',
    'ServoAFCharacteristics',
    'CaseAutoSetting',
    'AFTrackingSensitivity',
    'AFAccelDecelTracking',
    'AIServoFirstImage',
    'AIServoSecondImage',
    'InitialAFPointInServo',
    'SubjectSwitching',
    'ShutterMode',
    'AFAreaMode',
    'SubjectToDetect',
    'EyeDetection',
    'WholeAreaTracking',
    'ContinuousDrive',
    'LensModel',
    'FocalLength',
    'FNumber',
    'ISO',
    'ExposureTime',
    'AFSamplingRate',
    'BlackoutFreeShooting',
    'Model',
    'ImageStabilization',
    'ImageStabilizationMode',
    'FocusMode',
    'ActionPriority',
    'Quality',
    'PowerOnTime',
    'FocalPlaneXResolution',
    'FocalPlaneResolutionUnit',
)


def read_meta(path):
    """the tags above from the CR3 (read only; crxfast reader, header plus the CTMD block)"""
    try:
        e = fastmeta.meta(b'', extra=True, path=path)
    except Exception as ex:  # noqa: BLE001
        return {'error': repr(ex)}
    out = {}
    for k in META_KEYS:
        v = e.get(k)
        if k == 'AFAreaXPositions' or k == 'AFAreaYPositions' or k == 'AFAreaWidths':
            n = int(e.get('ValidAFPoints') or 0)
            v = [int(x) for x in str(v).split()[:n]] if v is not None and n else None
        out[k] = v
    out['fd_mm'], out['fd_src'] = meta.focus_mm(e)
    return out


def ts_of(s):
    """'YYYY:MM:DD hh:mm:ss.ss+zz:zz' -> seconds of the day (10 ms resolution)"""
    if not s:
        return float('nan')
    t = s.split(' ')[1]
    for sep in ('+', '-'):
        t = t.split(sep)[0]
    h, m, sec = t.split(':')
    return int(h) * 3600 + int(m) * 60 + float(sec)


class MetaCache:
    def __init__(self, path):
        self.path = path
        self.d = json.load(open(path)) if os.path.exists(path) else {}
        self.dirty = False

    def get(self, p):
        if p not in self.d:
            self.d[p] = read_meta(p)
            self.dirty = True
        return self.d[p]

    def save(self):
        if self.dirty:
            json.dump(self.d, open(self.path, 'w'))


# ---------------------------------------------------------------------------------------------------------------------
# classification
# ---------------------------------------------------------------------------------------------------------------------
def wmedian(x, w):
    o = np.argsort(x)
    c = np.cumsum(w[o])
    return float(x[o][np.searchsorted(c, 0.5 * c[-1])])


def runs(flags):
    """consecutive True runs -> list of (start, end) inclusive"""
    out, s = [], None
    for k, f in enumerate(flags):
        if f and s is None:
            s = k
        if not f and s is not None:
            out.append((s, k - 1))
            s = None
    if s is not None:
        out.append((s, len(flags) - 1))
    return out


def classify(tau, u, se, step, z):
    """tau: time s; u: log2 D; se: within-burst se (all arrays over the fitted frames, in time order).
    Returns dict(label, trend, d, flag, ...). Labels, first match wins:
      miss-all  the burst's weighted median D >= 6 px (focus never on the part)
      hunting   >= 2 flagged runs, >= 30 % of frames flagged, range of u >= 4 step
      miss      a run of >= 4 flagged frames, or a run of >= 2 at the burst's end with no return, mean departure
                >= 0.5 log2 (D x 1.41)
      drift     weighted line: |slope| t > 2 and change over the burst >= 2 step; no departures from the line remain
      drift+pulse  the same, departures from the line remain
      pulse     every flagged run <= 3 frames (0.1 s at 30 fps) and back within the trend after it (a run that ends the
                burst counts when it is one frame); 'pulse' when the largest departure < 1 log2, 'pulse-large' else
      excursion flagged frames that fit none of the above
      stable    no frame flagged"""
    n = len(u)
    w = 1.0 / np.maximum(se, 0.05) ** 2
    if n < 3:
        return dict(label='n<3', trend=np.full(n, np.nan), d=np.full(n, np.nan), flag=np.zeros(n, bool))
    base = wmedian(u, w)
    # drift: weighted line in time
    A = np.stack([np.ones(n), tau - tau.mean()], 1)
    M = A.T @ (A * w[:, None])
    c = np.linalg.solve(M, A.T @ (w * u))
    res = u - A @ c
    s2 = max(float(np.sum(w * res**2) / max(n - 2, 1)), 1.0)  # overdispersion, at least 1
    se_slope = math.sqrt(np.linalg.inv(M)[1, 1] * s2)
    change = c[1] * (tau.max() - tau.min())
    drift = n >= 4 and abs(c[1] / se_slope) > 2 and abs(change) >= 2 * step
    trend = A @ c if drift else np.full(n, base)
    d = u - trend
    flag = (d > step) & (d > z * se)
    rr = runs(flag)
    out = dict(trend=trend, d=d, flag=flag, base=base, slope=float(c[1]), change=float(change), runs=rr)
    longrun = any(((e - s + 1 >= 4) or (e == n - 1 and e - s + 1 >= 2)) and d[s : e + 1].mean() >= 0.5 for s, e in rr)
    pulses = rr and all(e - s + 1 <= 3 and (e < n - 1 or e == s) for s, e in rr)
    if 2**base >= 6.0:
        out['label'] = 'miss-all'
    elif len(rr) >= 2 and flag.mean() >= 0.3 and (u.max() - u.min()) >= 4 * step:
        out['label'] = 'hunting'
    elif longrun:
        out['label'] = 'miss'
    elif drift:
        out['label'] = 'drift+pulse' if rr else 'drift'
    elif pulses:
        out['label'] = 'pulse' if max(d[flag]) < 1.0 else 'pulse-large'
    elif rr:
        out['label'] = 'excursion'
    else:
        out['label'] = 'stable'
    return out


# ---------------------------------------------------------------------------------------------------------------------
# features for the frame-level detector (metadata and cheap readings only, no picks)
# ---------------------------------------------------------------------------------------------------------------------
def frame_features(ctx_meta, win_idx, es_rel):
    """ctx_meta: metadata dicts of the burst's frames (context, time order); win_idx: indices of the window frames in it;
    es_rel: the set file's es_rel per window frame (older af_field cache; a cheap sharpness reading, no picks).
    Features per window frame:
      fd_dev   |ln fd_i - median ln fd of the 4 nearest context frames|  (lens focus distance departure, relative)
      fd_step  |ln fd_i - ln fd_{i-1}|
      fd_px    thin-lens blur disc (sensor px) that the focus-distance departure fd_dev would give on a subject that
               stays at the burst's median distance: c = f^2 |s_i - s_med| / (N (s_med - f) s_i) / pitch; f, N and the
               pitch from the file (FocalLength, FNumber, FocalPlaneXResolution). LensFocusDriveCount was tried and
               dropped: it is constant inside a power-on session (not a per-frame counter)
      dt       frame interval, s
      af_move  AF tracking area centre move from the previous frame / its size
      es_dev   ln(median es_rel of the window) - ln es_rel_i   (positive = less detail than usual)"""
    fd = np.array([m.get('fd_mm') if m.get('fd_mm') is not None else np.nan for m in ctx_meta], float)
    lfd = np.log(fd)
    t = np.array([ts_of(m.get('SubSecDateTimeOriginal')) for m in ctx_meta])
    m0 = ctx_meta[win_idx[0]]
    f_mm, N = float(m0.get('FocalLength') or np.nan), float(m0.get('FNumber') or np.nan)
    res = float(m0.get('FocalPlaneXResolution') or np.nan)
    unit = {2: 25.4, 3: 10.0}.get(int(m0.get('FocalPlaneResolutionUnit') or 2), 25.4)
    pitch_mm = unit / res
    fd_med = np.nanmedian(fd)

    def disc_px(s_i):
        return f_mm**2 * abs(s_i - fd_med) / (N * (fd_med - f_mm) * s_i) / pitch_mm

    def area(m):
        a = m.get('AFTrackingArea')
        if a:
            x, y, w, h = (float(v) for v in str(a).split()[:4])
            return x, y, max(w, h)
        return np.nan, np.nan, np.nan

    ar = np.array([area(m) for m in ctx_meta])
    es = np.array([v if v is not None else np.nan for v in es_rel], float)
    es_med = np.nanmedian(es) if np.isfinite(es).any() else np.nan
    feats = []
    n = len(ctx_meta)
    for wk, i in enumerate(win_idx):
        nb = [j for j in sorted(range(n), key=lambda j: abs(j - i)) if j != i][:4]
        f = dict(
            fd_mm=fd[i],
            fd_dev=abs(lfd[i] - np.nanmedian(lfd[nb])) if nb else np.nan,
            fd_step=abs(lfd[i] - lfd[i - 1]) if i > 0 else np.nan,
            fd_px=disc_px(fd[i]),
            fd_px_prev=disc_px(fd[i - 1]) if i > 0 else np.nan,
            fd_px_next=disc_px(fd[i + 1]) if i + 1 < n else np.nan,
            dt=t[i] - t[i - 1] if i > 0 else np.nan,
            af_move=math.hypot(ar[i, 0] - ar[i - 1, 0], ar[i, 1] - ar[i - 1, 1]) / ar[i - 1, 2] if i > 0 else np.nan,
            es_dev=math.log(es_med) - math.log(es[wk]) if es[wk] > 0 and es_med > 0 else np.nan,
            t=t[i],
        )
        feats.append(f)
    return feats


FEATS = ('fd_dev', 'fd_step', 'fd_px', 'fd_px_prev', 'fd_px_next', 'dt', 'af_move', 'es_dev')


def auc(pos, neg):
    pos, neg = np.asarray(pos, float), np.asarray(neg, float)
    if len(pos) == 0 or len(neg) == 0:
        return np.nan
    gt = (pos[:, None] > neg[None, :]).sum() + 0.5 * (pos[:, None] == neg[None, :]).sum()
    return gt / (len(pos) * len(neg))


def burst_boot_auc(score, y, g, B=2000, seed=1):
    """AUC and its burst-bootstrap 95 % CI (resample bursts)"""
    rng = np.random.default_rng(seed)
    ug = np.unique(g)
    a0 = auc(score[y == 1], score[y == 0])
    bs = []
    for _ in range(B):
        pick = rng.choice(ug, len(ug))
        m = np.concatenate([np.flatnonzero(g == k) for k in pick])
        a = auc(score[m][y[m] == 1], score[m][y[m] == 0])
        if np.isfinite(a):
            bs.append(a)
    lo, hi = np.percentile(bs, [2.5, 97.5]) if bs else (np.nan, np.nan)
    return a0, lo, hi


def logistic_fit(X, y, l2=1.0, iters=50):
    """L2-penalised logistic regression by Newton (IRLS); the intercept is not penalised"""
    Xb = np.hstack([np.ones((len(X), 1)), X])
    w = np.zeros(Xb.shape[1])
    P = np.eye(Xb.shape[1]) * l2
    P[0, 0] = 0
    for _ in range(iters):
        p = 1 / (1 + np.exp(-Xb @ w))
        g = Xb.T @ (y - p) - P @ w
        H = Xb.T @ (Xb * (p * (1 - p))[:, None]) + P
        st = np.linalg.solve(H, g)
        w += st
        if np.max(np.abs(st)) < 1e-8:
            break
    return w


def lobo_logistic(X, y, g, l2=1.0):
    """leave-one-burst-out predicted probabilities (features standardised on the training bursts)"""
    pr = np.full(len(y), np.nan)
    for k in np.unique(g):
        tr, te = g != k, g == k
        if y[tr].min() == y[tr].max():
            continue
        mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-9
        w = logistic_fit((X[tr] - mu) / sd, y[tr], l2)
        pr[te] = 1 / (1 + np.exp(-(w[0] + ((X[te] - mu) / sd) @ w[1:])))
    return pr


# ---------------------------------------------------------------------------------------------------------------------
# plots
# ---------------------------------------------------------------------------------------------------------------------
def plot_burst(ax, rec, step, title):
    import matplotlib.ticker as mt

    t0 = np.nanmin(rec['t_all'])
    tt = rec['t_all'] - t0
    fitted = rec['fit_mask']
    u, se = rec['u_all'], rec['se_all']
    ax.set_yscale('log', base=2)
    for i in range(len(tt)):
        if not fitted[i]:
            ax.plot(tt[i], 1.0, marker='x', color='0.6', ms=5)
            continue
        col = 'C3' if rec['flag_all'][i] else ('C1' if rec['motion_all'][i] else 'C0')
        lo, hi = 2 ** (u[i] - se[i]), 2 ** (u[i] + se[i])
        ax.plot([tt[i], tt[i]], [lo, hi], color=col, lw=1.2, alpha=0.8)
        ax.plot(tt[i], 2 ** u[i], 'o', color=col, ms=4, mfc='white' if rec['motion_all'][i] else col)
    tr = rec['trend_all']
    m = fitted & np.isfinite(tr)
    if m.any():
        ax.plot(tt[m], 2 ** tr[m], '--', color='0.4', lw=0.8)
        ax.fill_between(tt[m], 2 ** tr[m], 2 ** (tr[m] + step), color='0.85', alpha=0.6, lw=0)
    for lim in pairs.LIMITS:
        ax.axhline(lim, color='0.75', lw=0.5, ls=':')
    ax.yaxis.set_major_formatter(mt.FuncFormatter(lambda v, _: f'{v:g}'))
    ax.set_ylim(0.5, 16)
    # focus distance on a twin axis
    ax2 = ax.twinx()
    fd = rec['fd_all']
    if np.isfinite(fd).any():
        ax2.plot(tt, (fd / np.nanmedian(fd) - 1) * 100, '.-', color='C2', lw=0.7, ms=3, alpha=0.7)
        ax2.tick_params(axis='y', labelsize=6, colors='C2')
    ax.set_title(title, fontsize=7)
    ax.tick_params(labelsize=6)
    return ax2


# ---------------------------------------------------------------------------------------------------------------------
def parse_items(s, n):
    if not s:
        return list(range(1, n + 1))
    out = []
    for part in s.split(','):
        a, _, b = part.partition('-')
        out += list(range(int(a), int(b or a) + 1))
    return out


def folder_key(path):
    return os.path.basename(os.path.dirname(path))


def context_paths(win_paths, cache):
    """the window plus the frames of the same burst around it in the folder (BurstShotNumber continuing, time step
    <= 1.5 s), at most 6 each side"""
    d = os.path.dirname(win_paths[0])
    allf = sorted(f for f in os.listdir(d) if f.upper().endswith('.CR3'))
    i0 = allf.index(os.path.basename(win_paths[0]))
    i1 = allf.index(os.path.basename(win_paths[-1]))
    before, after = [], []
    prev = cache.get(win_paths[0])
    for k in range(i0 - 1, max(i0 - 7, -1), -1):
        p = os.path.join(d, allf[k])
        m = cache.get(p)
        if not (
            abs(ts_of(prev.get('SubSecDateTimeOriginal')) - ts_of(m.get('SubSecDateTimeOriginal'))) <= 1.5
            and (m.get('BurstShotNumber') or 0) < (prev.get('BurstShotNumber') or 1e9)
        ):
            break
        before.insert(0, p)
        prev = m
    prev = cache.get(win_paths[-1])
    for k in range(i1 + 1, min(i1 + 7, len(allf))):
        p = os.path.join(d, allf[k])
        m = cache.get(p)
        if not (
            abs(ts_of(m.get('SubSecDateTimeOriginal')) - ts_of(prev.get('SubSecDateTimeOriginal'))) <= 1.5
            and (m.get('BurstShotNumber') or 0) > (prev.get('BurstShotNumber') or -1)
        ):
            break
        after.append(p)
        prev = m
    return before + list(win_paths) + after, len(before)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--picks', required=True)
    ap.add_argument('--set', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--step', type=float, default=0.14)
    ap.add_argument('--z', type=float, default=1.645)
    ap.add_argument('--items', default='')
    ap.add_argument('--nearmiss', default=os.path.join(REPO, 'analysis-scripts/testsets/noise_bands.json'))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    sset = json.load(open(a.set))
    kept, motion, marks = load_picks(a.picks)
    cache = MetaCache(os.path.join(a.out, 'meta_cache.json'))
    grade = {}
    nb = json.load(open(a.nearmiss))
    for bb in nb['near_miss']['bursts']:
        for f in bb['frames']:
            grade[os.path.basename(f['path'])] = f.get('user_grade')

    # key of a picks burst: '<folder>/<first file>+<n>'
    items = parse_items(a.items, len(sset['bursts']))
    recs = []
    for no in items:
        bb = sset['bursts'][no - 1]
        paths = [f['path'] for f in bb['frames']]
        names = [os.path.basename(p) for p in paths]
        key = f'{folder_key(paths[0])}/{names[0]}+{len(paths)}'
        rows = kept.get(key, [])
        rec = dict(
            no=no,
            id=bb['id'],
            iso=bb['iso'],
            fl=bb['fl'],
            key=key,
            names=names,
            paths=paths,
            n_rows=len(rows),
            marks=marks.get(key, []),
            mot=motion.get(key, set()),
            es_rel=[f.get('es_rel') for f in bb['frames']],
            level=[f.get('level') for f in bb['frames']],
            status='ok',
        )
        if no in EXCLUDE:
            rec['status'] = 'excluded: ' + EXCLUDE[no]
        if not rows:
            rec['status'] = rec['status'] if no in EXCLUDE else 'no trusted picks'
        fit = fit_burst(rows, names, bb['iso']) if rows else dict(ok_scale=False, cnt=np.zeros(len(names), int))
        rec['fit'] = fit
        if rows and not fit['ok_scale'] and rec['status'] == 'ok':
            rec['status'] = 'scale not fixed'
        if fit['ok_scale'] and rec['status'] == 'ok':
            m = fit['cnt'] > 0
            if m.sum() < 3:
                rec['status'] = f'partial ({int(m.sum())} frames judged, {len(rows)} picks)'
            elif np.median(fit['se_rel'][m]) > SE_WEAK:
                rec['status'] = f"scale weak (median se_rel {np.median(fit['se_rel'][m]):.2f})"
        # metadata, window plus context
        ctx, off = context_paths(paths, cache)
        cm = [cache.get(p) for p in ctx]
        rec['ctx'] = ctx
        rec['ctx_meta'] = cm
        rec['win_idx'] = list(range(off, off + len(paths)))
        rec['feats'] = frame_features(cm, rec['win_idx'], rec['es_rel'])
        recs.append(rec)
        print(f'item {no:2d} {bb["id"]:22s} rows {len(rows):3d} ctx {len(ctx):2d} status {rec["status"]}', flush=True)
    cache.save()

    # ---- classification ----------------------------------------------------------------------------------------------
    frows = []
    for rec in recs:
        fit = rec['fit']
        nf = len(rec['names'])
        t = np.array([f['t'] for f in rec['feats']])
        fitted = np.zeros(nf, bool)
        if fit['ok_scale']:
            fitted = fit['cnt'] > 0
        # motion: the user's motion mark in the picks, or the user's 'motion' grade in noise_bands.json near_miss (HUMAN)
        mot = np.array([nm in rec['mot'] or grade.get(nm) == 'motion' for nm in rec['names']])
        rec['t_all'] = t
        rec['fit_mask'] = fitted
        rec['motion_all'] = mot
        rec['u_all'] = fit.get('u', np.full(nf, np.nan))
        rec['se_all'] = fit.get('se_rel', np.full(nf, np.nan))  # plotted bars: the within-burst se (scale se left out)
        rec['fd_all'] = np.array([f['fd_mm'] for f in rec['feats']], float)
        rec['flag_all'] = np.zeros(nf, bool)
        rec['flagp_all'] = np.zeros(nf, bool)
        rec['trend_all'] = np.full(nf, np.nan)
        rec['d_all'] = np.full(nf, np.nan)
        rec['cls'] = {'sig': '-', 'point': '-'}
        use = fitted & ~mot
        if rec['status'] == 'ok' and use.sum() >= 3:
            ii = np.flatnonzero(use)
            o = ii[np.argsort(t[ii])]
            for rule, zz in (('point', 0.0), ('sig', a.z)):
                c = classify(t[o], fit['u'][o], fit['se_rel'][o], a.step, zz)
                rec['cls'][rule] = c['label']
                if rule == 'sig':
                    # null calibration: the same frames, no departure (u ~ N(base, se_rel)); how often does the rule flag
                    # at least as many frames, and how often does it call anything but stable
                    rng = np.random.default_rng(rec['no'])
                    nsim, ge, nonstable = 1000, 0, 0
                    for _ in range(nsim):
                        us = c['base'] + rng.normal(0, fit['se_rel'][o])
                        cs = classify(t[o], us, fit['se_rel'][o], a.step, zz)
                        ge += int(cs['flag'].sum() >= c['flag'].sum())
                        nonstable += cs['label'] != 'stable'
                    rec['p_null'] = ge / nsim if c['flag'].sum() > 0 else 1.0
                    rec['null_nonstable'] = nonstable / nsim
                    rec['flag_all'][o] = c['flag']
                    rec['trend_all'][o] = c['trend']
                    rec['d_all'][o] = c['d']
                    rec['cinfo'] = c
                else:
                    rec['flagp_all'][o] = c['flag']
                    rec['cinfo_p'] = c
        for i in range(nf):
            f = rec['feats'][i]
            m = rec['ctx_meta'][rec['win_idx'][i]]
            frows.append(
                dict(
                    item=rec['no'],
                    id=rec['id'],
                    file=rec['names'][i],
                    iso=rec['iso'],
                    status=rec['status'],
                    fitted=int(fitted[i]),
                    n_judged=int(fit['cnt'][i]),
                    motion=int(mot[i]),
                    u=rec['u_all'][i],
                    D_px=2 ** rec['u_all'][i] if fitted[i] else np.nan,
                    se=rec['se_all'][i],
                    se_rel=fit['se_rel'][i] if fit.get('se_rel') is not None else np.nan,
                    dep=rec['d_all'][i],
                    flag_point=int(rec['flagp_all'][i]),
                    flag_sig=int(rec['flag_all'][i]),
                    user_grade_nearmiss=grade.get(rec['names'][i]),
                    level_old=rec['level'][i],
                    es_rel=rec['es_rel'][i],
                    **{k: f[k] for k in ('t', 'fd_mm') + FEATS},
                    af_subject=m.get('AFDetectedSubject'),
                    af_target=m.get('AFTrackingTarget'),
                    af_in_focus=m.get('AFPointsInFocus'),
                    bsn=m.get('BurstShotNumber'),
                )
            )
    with open(os.path.join(a.out, 'frames.csv'), 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=list(frows[0]))
        w.writeheader()
        for r in frows:
            w.writerow({k: (f'{v:.4f}' if isinstance(v, float) else v) for k, v in r.items()})

    # burst table
    brows = []
    for rec in recs:
        m0 = rec['ctx_meta'][rec['win_idx'][0]]
        fit = rec['fit']
        brows.append(
            dict(
                item=rec['no'],
                id=rec['id'],
                iso=rec['iso'],
                fl=rec['fl'],
                status=rec['status'],
                picks=rec['n_rows'],
                fitted=int(rec['fit_mask'].sum()),
                frames=len(rec['names']),
                motion=int(rec['motion_all'].sum()),
                cls_point=rec['cls']['point'],
                cls_sig=rec['cls']['sig'],
                n_flag_point=int(rec['flagp_all'].sum()),
                n_flag_sig=int(rec['flag_all'].sum()),
                p_null=rec.get('p_null', np.nan),
                null_nonstable=rec.get('null_nonstable', np.nan),
                cls_confirmed=(
                    rec['cls']['sig']
                    if rec.get('p_null', 1.0) < 0.05 or rec['cls']['sig'] in ('stable', 'miss-all', 'drift')
                    else ('stable (not above null)' if rec['cls']['sig'] != '-' else '-')
                ),
                base_D=2 ** rec['cinfo']['base'] if 'cinfo' in rec else np.nan,
                change_log2=rec['cinfo']['change'] if 'cinfo' in rec else np.nan,
                med_se_rel=float(np.nanmedian(fit['se_rel'][rec['fit_mask']]))
                if fit.get('se_rel') is not None and rec['fit_mask'].any()
                else np.nan,
                c1=fit.get('c1', np.nan),
                servo=meta.servo_label(m0) if m0.get('ServoAFCharacteristics') else '?',
                first=m0.get('AIServoFirstImage'),
                second=m0.get('AIServoSecondImage'),
                area=m0.get('AFAreaMode'),
                init_pt=m0.get('InitialAFPointInServo'),
                switching=m0.get('SubjectSwitching'),
                shutter=m0.get('ShutterMode'),
                drive=m0.get('ContinuousDrive'),
                lens=m0.get('LensModel'),
                subject=m0.get('AFDetectedSubject'),
                note=NOTES.get(rec['no'], SENSITIVITY.get(rec['no'], '')),
            )
        )
    with open(os.path.join(a.out, 'bursts.csv'), 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=list(brows[0]))
        w.writeheader()
        for r in brows:
            w.writerow({k: (f'{v:.3f}' if isinstance(v, float) else v) for k, v in r.items()})
    print('\n== bursts')
    for r in brows:
        print(
            f"{r['item']:2d} {r['id']:20s} {r['status'][:22]:22s} fit {r['fitted']:2d}/{r['frames']:2d} mot {r['motion']}"
            f" point {r['cls_point']:11s} ({r['n_flag_point']}) sig {r['cls_sig']:11s} ({r['n_flag_sig']})"
            f" p_null {r['p_null']:.3f} null_ns {r['null_nonstable']:.2f} conf {r['cls_confirmed']:12s}"
            f" baseD {r['base_D']:.2f} chg {r['change_log2']:+.2f} se_rel {r['med_se_rel']:.2f} {r['servo']} {r['area']}"
        )
    for incl27 in (True, False):
        sel = [r for r in brows if r['status'] == 'ok' and r['cls_sig'] != '-' and (incl27 or r['item'] != 27)]
        print(
            f"\ncounts ({'with' if incl27 else 'without'} item 27, n {len(sel)}): point",
            dict(Counter(r['cls_point'] for r in sel)),
            'sig',
            dict(Counter(r['cls_sig'] for r in sel)),
            'confirmed (p_null < 0.05)',
            dict(Counter(r['cls_confirmed'] for r in sel)),
        )
    # agreement with the user's earlier near-miss grades (HUMAN)
    gg = Counter(
        (r['user_grade_nearmiss'], r['flag_sig'])
        for r in frows
        if r['fitted'] and r['status'] == 'ok' and r['user_grade_nearmiss']
    )
    print('near-miss user grade x flag_sig:', dict(gg))

    # ---- plots -------------------------------------------------------------------------------------------------------
    import matplotlib

    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    shown = [r for r in recs if r['fit_mask'].any()]
    ncol = 5
    nrow = math.ceil(len(shown) / ncol)
    fig, axs = plt.subplots(nrow, ncol, figsize=(3.2 * ncol, 2.4 * nrow), squeeze=False)
    for k, rec in enumerate(shown):
        ax = axs[k // ncol][k % ncol]
        title = f"#{rec['no']} {rec['id']} ISO {rec['iso']} | {rec['cls']['sig']} / {rec['cls']['point']}"
        if rec.get('p_null') is not None and rec['cls']['sig'] not in ('-', 'stable'):
            title += f" p {rec['p_null']:.2f}"
        if rec['status'] != 'ok':
            title += f" [{rec['status'][:12]}]"
        plot_burst(ax, rec, a.step, title)
    for k in range(len(shown), nrow * ncol):
        axs[k // ncol][k % ncol].axis('off')
    fig.suptitle(
        'Defocus timelines from the Pair Rating picks (HUMAN). y: blur disc D px (log2), bar = within-burst se;'
        ' red = departure (sig rule), hollow orange = user motion mark, x = not fitted;\ndashed = trend,'
        f' grey band = trend + {a.step} log2; green (right axis) = focus distance tag, % from burst median.'
        ' Title: class sig rule / point rule. x: s from the window\'s first frame',
        fontsize=9,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    p_all = os.path.join(a.out, 'timelines_all.png')
    fig.savefig(p_all, dpi=110)
    plt.close(fig)
    for rec in shown:
        fig, ax = plt.subplots(figsize=(6, 3.2))
        ax2 = plot_burst(
            ax,
            rec,
            a.step,
            f"#{rec['no']} {rec['id']} ISO {rec['iso']} {rec['fl']} mm | sig {rec['cls']['sig']}"
            f" / point {rec['cls']['point']} | {rec['status']}",
        )
        ax.set_xlabel('time from first frame, s', fontsize=7)
        ax.set_ylabel('blur disc D, px', fontsize=7)
        ax2.set_ylabel('focus distance tag, % from median', fontsize=7, color='C2')
        fig.tight_layout()
        fig.savefig(os.path.join(a.out, f"timeline_{rec['no']:02d}_{rec['id']}.png"), dpi=110)
        plt.close(fig)
    print('plots', p_all)

    # ---- detector ----------------------------------------------------------------------------------------------------
    lines = []
    for incl27 in (True, False):
        for lab in ('flag_sig', 'flag_point'):
            R = [
                r
                for r in frows
                if r['status'] == 'ok'
                and r['fitted']
                and not r['motion']
                and (incl27 or r['item'] != 27)
                and r['item'] in {b['item'] for b in brows if b['cls_sig'] != '-'}
            ]
            y = np.array([r[lab] for r in R], int)
            g = np.array([r['item'] for r in R])
            lines.append(
                f'\n== label {lab}, {"with" if incl27 else "without"} item 27: frames {len(R)}, positives {int(y.sum())},'
                f' bursts {len(set(g))}, bursts with a positive {len(set(g[y == 1]))}'
            )
            if y.sum() < 3:
                lines.append('   too few positives')
                continue
            for fn in FEATS:
                x = np.array([r[fn] for r in R], float)
                m = np.isfinite(x)
                a0, lo, hi = burst_boot_auc(x[m], y[m], g[m])
                lines.append(f'   {fn:8s} AUC {a0:.3f} [{lo:.3f}, {hi:.3f}] (n {int(m.sum())}, pos {int(y[m].sum())})')
            for combo in (
                ('fd_px',),
                ('es_dev',),
                ('fd_px', 'es_dev'),
                ('fd_px', 'dt', 'af_move', 'es_dev'),
                ('fd_px', 'dt', 'af_move'),
            ):
                X = np.array([[r[k] for k in combo] for r in R], float)
                m = np.isfinite(X).all(1)
                pr = lobo_logistic(X[m], y[m], g[m])
                mm = np.isfinite(pr)
                a0, lo, hi = burst_boot_auc(pr[mm], y[m][mm], g[m][mm])
                lines.append(
                    f'   LOBO logistic {"+".join(combo):34s} AUC {a0:.3f} [{lo:.3f}, {hi:.3f}] (n {int(mm.sum())})'
                )
    txt = '\n'.join(lines)
    print(txt)
    open(os.path.join(a.out, 'detector.txt'), 'w').write(txt + '\n')


if __name__ == '__main__':
    main()
