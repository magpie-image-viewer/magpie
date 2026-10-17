#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-18). Weight-refit pilot of the Fusion Score on the owner's pair picks.
"""Pair agreement per algorithm and a pilot pairwise refit of the Fusion Score, on the owner's own Pair Rating picks (HUMAN
labels). No agent label enters a fit or a score here.

Inputs (all copies in the scratch folder, never the live state):
  <S>/val/scores.json, <S>/valR/scores.json   per-frame scores on the judged 480 px crop, written by
                                              analysis-scripts/pairval/validate.py (field/pairscore.score_burst, the
                                              runtime functions; version string in each entry)
  <S>/{H,C,P,R}/picks.csv                     copies of the owner's picks
  <magpie-data>/pair-sets/*.json              burst ids, for the owner's exclusions

Read rules (notes/2026-10-17-nn-training-data-handoff.md 3.1, plus the rate-2026-10 README):
  - rows replayed in file order per burst; 'undo' cancels the previous judgement of that burst;
  - 'rerate' supersedes the earlier GAP rows of that burst (classic rows are kept: b118's classic rows predate its rerate);
  - the last judgement of a pair wins; T (cannot tell) is dropped from the agreement and the fit;
  - anchor rows (synthetic blur) are not frame pairs: left out here;
  - exclusions by the owner: C b557 b558 b560 b576 b586 (two subjects), P b61 b145 b435 b436 b36 b495 b3049 (muddy),
    R items 23 (occluded) and 26 (unreliable); R items 27 and 2 are sensitivity cases (flags).

Units: Ln = log2(rb_sn / s0) (rb_sn: RAW grey noise sigma, 8-bit Scoring Tone units), z = standardised inputs as merged.MAIN,
x_rel = ln(max(gd_z, 0) + 0.1) (Green Detail), bl = bl_rel / 5 (mean octave log of the Region-Balanced Band Ladder).

Model (pairwise logistic = Bradley-Terry with a linear strength): P(a sharper than b) = sigmoid(w . (f(a) - f(b))), no
intercept (the order of a and b carries no information), ridge lam |w - w0|^2 on standardised differences. Only weights of
features that vary inside a burst are identified (KNOWLEDGE 5ad): the bias, the noise prior w_N Ln and every scene-constant
offset cancel, so the absolute level needs a second stage (anchors / near-miss grades), not shown here.

Evaluation: leave one SCENE out (H: 6 scenes by the (n+1)//4 rule, C: 9 scene groups by burst number, P: the ruler / cage
bursts grouped, else one burst one scene, R: one burst one scene); cluster bootstrap over scenes, 2000 draws; paired
difference against the shipped Fusion logit on the crop (logit_crop, with its burst terms) on the same pairs.
"""

import csv
import json
import math
import os
import sys

import numpy as np

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
sys.path.insert(0, REPO)
from field import bandladder, merged  # noqa: E402  (constants only: MAIN weights, the BL gate)

S = os.environ.get('REFIT_SCRATCH', os.path.join(os.path.dirname(REPO), 'magpie-data', '_scratch', 'refit-2026-10-18'))
SETS_DIR = os.path.join(os.path.dirname(REPO), 'magpie-data', 'pair-sets')
BANDS = (('<1600', 0, 1600), ('1600-5000', 1600, 6400), ('>=6400', 6400, 10**9))
C_EXCL = {'R52_3965', 'R52_4058', 'R52_4112', 'R52_4307', 'R52_4407'}  # b557 b558 b560 b576 b586 (first frames)
P_EXCL = {
    'R52_9405',
    'R52_9894',
    'R52_2071',
    'R52_2084',
    'R52_9222',
    'R52_3257',
    'R5M21288',
}  # b61 b145 b435 b436 b36 b495 b3049
R_EXCL = {'park30sep/R52_1818', '100EOSR5/R52_8954'}  # items 26, 23
R_SENS = {'park30sep/R52_1886': 'item27', 'park30sep/R52_0963': 'item2'}


# ---------------------------------------------------------------------------------------------------------------------
# scenes and agent content tags (AGENT tags from the set READMEs and the 5ae contact-sheet tally; not labels)
# ---------------------------------------------------------------------------------------------------------------------
def c_scene(first):
    """C scene group from the first file number (card 2026-10-17 README order); returns (scene, content tag)"""
    n = int(first[4:8])
    folder100 = n >= 9000
    if folder100:
        return 'C-antenna', 'outline-sky'  # b118-b122 crow on an antenna against the sky
    for lo, hi, s, t in (
        (495, 700, 'C-rooktree', 'bird-twigs'),  # b223-b228
        (1076, 1230, 'C-lamp', 'lines'),  # b329-b333 street lamp, far targets
        (1300, 1500, 'C-leaves', 'texture'),  # b352-b357
        (1530, 1640, 'C-pigeons', 'feathers'),  # b371-b374
        (2434, 2850, 'C-crowtree', 'bird-twigs'),  # b460-b468
        (3965, 4560, 'C-sparrow', 'bird-twigs'),  # b557-b587
        (4567, 4600, 'C-roof', 'outline-sky'),  # b595
        (4822, 4950, 'C-willow', 'bird-twigs'),  # b618-b620
    ):
        if lo <= n < hi:
            return s, t
    return 'C-other', 'unknown'


H_TAGS = {
    0: 'texture',
    1: 'texture',
    2: 'busy-depth',
    3: 'flat-lowcontrast',
    4: 'lines',
    5: 'lines',
}  # flowers, fabric,
# plant, white toy, "Perfor" text, "HOGY VA" text (5ae contact sheet, agent look)


def scene_of(sname, key):
    """(scene id, content tag) of a burst key"""
    folder, rest = key.split('/')
    first = rest.split('+')[0].replace('.CR3', '')
    if sname == 'H':
        n = (int(first[4:]) - 6178) // 30
        s = (n + 1) // 4
        return f'H{s}', H_TAGS.get(s, 'unknown')
    if sname == 'C':
        return c_scene(first)
    if sname == 'P':
        if folder == '2026-October-13-14':
            return ('P-ruler', 'lines') if first != 'R52_3785' else ('P-cage', 'lines')
        return f'P-{first}', 'field-bird'
    return f'R-{key}', 'field-animal'


# ---------------------------------------------------------------------------------------------------------------------
# picks -> decided pairs
# ---------------------------------------------------------------------------------------------------------------------
def replay(path, sname):
    """the decided judgements of one picks file: list of dict(key, crop, a, b, pick, kind); kind = H, C-full, C-range,
    C-sharp, P-range, P-sharp, P-cl, R"""
    rows = list(csv.DictReader(open(path, newline='', encoding='utf-8')))
    last_rerate = {}
    for i, r in enumerate(rows):
        if r['pick'] == 'rerate':
            last_rerate[r['burst']] = i
    stack = {}  # burst -> list of judgements (for undo)
    for i, r in enumerate(rows):
        k, p = r['burst'], r['pick']
        if p == 'undo':
            if stack.get(k):
                stack[k].pop()
            continue
        if p not in ('L', 'R', 'T'):
            continue
        st = stack.setdefault(k, [])
        a, b = r['a'], r['b']
        anchor = a.startswith('anchor:') or b.startswith('anchor:')
        mode = r.get('mode') or ''
        note = (r.get('note') or '').split(';')[0]
        gap = mode == 'gapbl'
        superseded = gap and i < last_rerate.get(k, -1)
        if sname == 'H':
            kind = 'H'
        elif sname == 'R':
            kind = 'R'
        elif gap:
            kind = f'{sname}-{note}' if note in ('range', 'sharp') else f'{sname}-gap3'
        else:
            kind = f'{sname}-full' if sname == 'C' else f'{sname}-cl'
        st.append(dict(key=k, crop=r['crop'], a=a, b=b, pick=p, kind=kind, anchor=anchor, sup=superseded, t=i))
    out = {}
    for k, st in stack.items():
        for j in st:
            if j['anchor'] or j['sup']:
                continue
            out[(k, j['crop'], frozenset((j['a'], j['b'])))] = j  # the last judgement of a pair wins
    return list(out.values())


def excluded(sname, key):
    first = key.split('/')[1].split('+')[0].replace('.CR3', '')
    if sname == 'C':
        return first in C_EXCL
    if sname == 'P':
        return first in P_EXCL
    if sname == 'R':
        return key.split('+')[0].replace('.CR3', '') in R_EXCL
    return False


def load():
    """pair records with the per-frame features of a and b"""
    cache = {}
    for f in ('val/scores.json', 'valR/scores.json'):
        p = os.path.join(S, f)
        if os.path.isfile(p):
            cache.update(json.load(open(p)))
    recs, miss = [], 0
    for sname in ('H', 'C', 'P', 'R'):
        path = os.path.join(S, sname, 'picks.csv')
        if not os.path.isfile(path):
            continue
        for j in replay(path, sname):
            if excluded(sname, j['key']):
                continue
            e = cache.get(f"{sname}|{j['key']}|{j['crop']}")
            if not e:
                miss += 1
                continue
            idx = {n: i for i, n in enumerate(e['names'])}
            if j['a'] not in idx or j['b'] not in idx:
                miss += 1
                continue
            sc, tag = scene_of(sname, j['key'])
            sens = R_SENS.get(j['key'].split('+')[0].replace('.CR3', ''), '') if sname == 'R' else ''
            recs.append(
                dict(
                    set=sname,
                    kind=j['kind'],
                    key=j['key'],
                    scene=sc,
                    tag=tag,
                    sens=sens,
                    iso=e['iso'],
                    y=None if j['pick'] == 'T' else (1 if j['pick'] == 'L' else 0),
                    fa=e['frames'][idx[j['a']]],
                    fb=e['frames'][idx[j['b']]],
                )
            )
    return recs, miss


# ---------------------------------------------------------------------------------------------------------------------
# per-frame feature vector
# ---------------------------------------------------------------------------------------------------------------------
def num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def frame_feats(f):
    """dict of the candidate per-frame features. z: merged.MAIN standardisation with the median fill and the +-6 clip;
    Ln clipped as merged.noise_term; x_rel = ln(max(gd_z, 0) + 0.1) (burst median cancels in a pair); bl = bl_rel / 5;
    les = ln(es_n50) (edge steepness at the median tile, 1 / px scale)"""
    out = {}
    sn = num(f.get('rb_sn'))
    L = (
        None
        if sn is None or sn <= 0
        else min(merged.MAIN['hi'], max(merged.MAIN['lo'], math.log2(sn / merged.MAIN['s0'])))
    )
    Lu = None if sn is None or sn <= 0 else math.log2(sn / merged.MAIN['s0'])  # unclipped (the BL gate's)
    out['Ln'] = 0.0 if L is None else L
    out['Lu'] = Lu
    for k, w, wl, med, mu, sd in merged.MAIN['terms']:
        x = num(f.get(k))
        x = med if x is None else x
        out['z_' + k] = min(6.0, max(-6.0, (x - mu) / sd))
    g = num(f.get('gd_z'))
    out['xrel'] = None if g is None else math.log(max(g, 0.0) + 0.1)
    b = num(f.get('bl_rel'))
    out['bl'] = None if b is None else b / 5.0
    es = num(f.get('es_n50'))
    out['les'] = None if es is None or es <= 0 else math.log(es)
    return out


def diff_matrix(recs, names):
    """X (n, len(names)) of feature differences a - b, and the mask of rows where every named feature exists on both
    frames (a missing burst-relative reading counts 0 difference, as the runtime's 0 term)"""
    X = np.zeros((len(recs), len(names)))
    for i, r in enumerate(recs):
        fa, fb = frame_feats(r['fa']), frame_feats(r['fb'])
        for j, n in enumerate(names):
            X[i, j] = feat_diff(fa, fb, n)
    return X


def gate(L):
    """the shipped Band Ladder ramp weight / W_TERM at unclipped Ln (0 below 0.60, 1 from 0.85)"""
    if L is None:
        return 0.0
    return min(1.0, max(0.0, (L - bandladder.GATE_LN0) / bandladder.GATE_LNW))


def fval(f, n):
    """value of a named (possibly derived) feature on one frame's feature dict"""
    if n.startswith('Lx_'):  # Ln interaction
        v = fval(f, n[3:])
        return v * f['Ln']
    if n.startswith('G_'):  # behind the shipped BL gate
        return fval(f, n[2:]) * gate(f['Lu'])
    if n.startswith('lo_') or n.startswith('mid_') or n.startswith('hi_'):  # ISO-band split (on Ln: band of the frame)
        band, base = n.split('_', 1)
        L = f['Ln']
        b = 'lo' if L < 0.0 else ('mid' if L < 0.85 else 'hi')
        return fval(f, base) if b == band else 0.0
    v = f.get(n)
    return 0.0 if v is None else v


def feat_diff(fa, fb, n):
    base = n.split('_', 1)[1] if n.split('_', 1)[0] in ('Lx', 'G', 'lo', 'mid', 'hi') else n
    while base.split('_', 1)[0] in ('Lx', 'G', 'lo', 'mid', 'hi'):
        base = base.split('_', 1)[1]
    if base in ('xrel', 'bl', 'les') and (fa.get(base) is None or fb.get(base) is None):
        return 0.0
    return fval(fa, n) - fval(fb, n)


# ---------------------------------------------------------------------------------------------------------------------
# fit and evaluation
# ---------------------------------------------------------------------------------------------------------------------
def fit_pairwise(X, y, lam, w0=None, iters=60):
    """ridge pairwise logistic: maximise sum y log s + (1 - y) log (1 - s) - lam |w - w0|^2, s = sigmoid(X w); Newton"""
    n, d = X.shape
    w0 = np.zeros(d) if w0 is None else np.asarray(w0, float)
    w = w0.copy()
    for _ in range(iters):
        s = 1 / (1 + np.exp(-np.clip(X @ w, -30, 30)))
        g = X.T @ (y - s) - 2 * lam * (w - w0)
        H = (X * (s * (1 - s))[:, None]).T @ X + 2 * lam * np.eye(d)
        step = np.linalg.solve(H, g)
        w += step
        if np.max(np.abs(step)) < 1e-9:
            break
    return w


def loso(recs, names, lam, w0=None, scale=None):
    """leave-one-scene-out decision values (a - b) for the decided rows; scale: per-column sd to standardise the
    differences (from the training rows)"""
    X = diff_matrix(recs, names)
    y = np.array([r['y'] for r in recs], float)
    sc = np.array([r['scene'] for r in recs])
    out = np.zeros(len(recs))
    for s in np.unique(sc):
        tr, te = sc != s, sc == s
        sd = X[tr].std(0) + 1e-9
        ww0 = None if w0 is None else np.asarray(w0) * sd  # w0 in raw units -> standardised
        w = fit_pairwise(X[tr] / sd, y[tr], lam, ww0)
        out[te] = (X[te] / sd) @ w
    return out


def full_fit(recs, names, lam, w0=None):
    X = diff_matrix(recs, names)
    y = np.array([r['y'] for r in recs], float)
    sd = X.std(0) + 1e-9
    ww0 = None if w0 is None else np.asarray(w0) * sd
    return fit_pairwise(X / sd, y, lam, ww0) / sd  # raw-unit weights


def agree(recs, d):
    """1 agree / 0 disagree / nan (no order) per row, from a - b decision values d"""
    y = np.array([r['y'] for r in recs], float)
    v = np.where(d > 0, 1.0, np.where(d < 0, 0.0, np.nan))
    return np.where(np.isnan(v), np.nan, (v == y).astype(float))


def col_diff(recs, c):
    out = np.full(len(recs), np.nan)
    for i, r in enumerate(recs):
        a, b = num(r['fa'].get(c)), num(r['fb'].get(c))
        if a is not None and b is not None:
            out[i] = a - b
    return out


def boot(recs, v, ref=None, draws=2000, seed=1):
    """cluster bootstrap over scenes: (point, lo, hi, n) of mean(v) (rows with a verdict), or of mean(v - ref) on rows
    where both have one"""
    m = ~np.isnan(v) if ref is None else (~np.isnan(v) & ~np.isnan(ref))
    if m.sum() == 0:
        return None
    x = v[m] if ref is None else (v[m] - ref[m])
    sc = np.array([r['scene'] for r in recs])[m]
    if len(set(sc)) < 6:  # too few scenes for a cluster bootstrap: fall back to bursts (marked b in the output)
        sc = np.array(['b:' + r['key'] for r in recs])[m]
    u, inv = np.unique(sc, return_inverse=True)
    k = np.bincount(inv, weights=x, minlength=len(u))
    n = np.bincount(inv, minlength=len(u)).astype(float)
    rng = np.random.default_rng(seed)
    ix = rng.integers(0, len(u), size=(draws, len(u)))
    ks, ns = k[ix].sum(1), n[ix].sum(1)
    q = np.percentile(ks / np.maximum(ns, 1), [2.5, 97.5])
    return float(x.mean()), float(q[0]), float(q[1]), int(m.sum()), len(u)


def fmt(b, pct=True, sign=False):
    if b is None:
        return '-'
    f = (lambda v: f'{100 * v:+.1f}') if sign else (lambda v: f'{100 * v:.1f}')
    return f'{f(b[0])} [{f(b[1])}, {f(b[2])}] n{b[3]}/{b[4]}'  # n pairs / n clusters


def groups(recs):
    """(name, mask) evaluation groups: per set kind, the sharp-pair pool, ISO bands, content tags"""
    g = []
    kinds = sorted({r['kind'] for r in recs})
    for k in kinds:
        g.append((k, np.array([r['kind'] == k for r in recs])))
    g.append(('C+P sharp', np.array([r['kind'] in ('C-sharp', 'P-sharp') for r in recs])))
    g.append(('C+P range', np.array([r['kind'] in ('C-range', 'P-range') for r in recs])))
    g.append(('held-out C+P (all)', np.array([r['set'] in ('C', 'P') for r in recs])))
    for bn, lo, hi in BANDS:
        g.append((f'ISO {bn}', np.array([r['iso'] is not None and lo <= r['iso'] < hi for r in recs])))
        g.append(
            (
                f'ISO {bn} no-H',
                np.array([r['set'] != 'H' and r['iso'] is not None and lo <= r['iso'] < hi for r in recs]),
            )
        )
    for t in sorted({r['tag'] for r in recs}):
        g.append((f'tag {t}', np.array([r['tag'] == t for r in recs])))
    g.append(('all', np.ones(len(recs), bool)))
    g.append(('all, R item 27 and 2 out', np.array([r['sens'] == '' for r in recs])))
    return g


def sub(recs, m):
    return [r for r, k in zip(recs, m) if k]


SINGLE = (
    'logit_crop',
    'logit_base',
    'logit_af',
    'fa_p',
    'fa_tile75',
    'es_n50',
    'lum_r2post',
    'lum_z2_log10',
    'x_E',
    'gd_z',
    'bl_rel',
    'rb_sn',
)

# model forms: (name, feature list, ridge lam, centred on shipped?)
Z5 = ['z_fa_p', 'z_fa_tile75', 'z_lum_r2post', 'z_lum_z2_log10', 'z_x_E']
FORMS = {
    'F1 same form (5 z, 5 Ln x z, x_rel, gated bl)': Z5 + ['Lx_' + n for n in Z5] + ['xrel', 'G_bl'],
    'F2 compact (fa_tile75, es, x_rel, bl; Ln x each)': ['z_fa_tile75', 'les', 'xrel', 'bl']
    + ['Lx_z_fa_tile75', 'Lx_les', 'Lx_xrel', 'Lx_bl'],
    'F3 band weights (fa_tile75, es, x_rel, bl per Ln band)': [
        f'{b}_{n}' for b in ('lo', 'mid', 'hi') for n in ('z_fa_tile75', 'les', 'xrel', 'bl')
    ],
    'F4 F1 + bl ungated + es': Z5 + ['Lx_' + n for n in Z5] + ['xrel', 'bl', 'Lx_bl', 'les', 'Lx_les'],
    'F5 bl + Ln x bl only': ['bl', 'Lx_bl'],
}


def shipped_w0(names):
    """the shipped weights in the F1 raw units (z, Ln x z, x_rel, gated bl), for the centred ridge"""
    w = []
    t = {k: (wm, wl) for k, wm, wl, *_ in merged.MAIN['terms']}
    for n in names:
        if n.startswith('Lx_z_'):
            w.append(t[n[5:]][1])
        elif n.startswith('z_'):
            w.append(t[n[2:]][0])
        elif n == 'xrel':
            w.append(2.19)
        elif n == 'G_bl':
            w.append(bandladder.W_TERM)
        else:
            w.append(0.0)
    return w


def main():
    recs, miss = load()
    dec = [r for r in recs if r['y'] is not None]
    print(f'# refit pilot: {len(recs)} pairs read, {len(dec)} decided (T dropped), {miss} without scores')
    for s in ('H', 'C', 'P', 'R'):
        rs = [r for r in dec if r['set'] == s]
        print(
            f'  {s}: {len(rs)} decided pairs, {len({r["key"] for r in rs})} bursts, {len({r["scene"] for r in rs})} scenes'
        )
    # check: rebuild the shipped base logit from the inputs and merged.logit (reproduction of the stored logit_base)
    errs = []
    for r in dec[:400]:
        for f in (r['fa'], r['fb']):
            if num(f.get('logit_base')) is None or f.get('rb_sn') is None:
                continue
            x = {k: f.get(k) for k in ('fa_p', 'fa_tile75', 'lum_r2post', 'lum_z2_log10', 'x_E', 'rb_sn')}
            errs.append(abs(merged.logit(x) - f['logit_base']))
    if errs:
        print(
            f'  reproduction of logit_base from the stored inputs: median |err| {np.median(errs):.4f}, max {max(errs):.4f}, n {len(errs)}'
        )

    G = groups(dec)
    ref = agree(dec, col_diff(dec, 'logit_crop'))
    print(
        '\n## single algorithms: agreement % [scene-bootstrap 95 % CI] n pairs / scenes; second line paired diff vs logit_crop'
    )
    for name, m in G:
        rs = sub(dec, m)
        if not rs:
            continue
        print(f'\n### {name}')
        rref = ref[m]
        for c in SINGLE:
            v = agree(rs, col_diff(rs, c))
            print(
                f'  {c:14s} {fmt(boot(rs, v))}   diff {fmt(boot(rs, v, rref), sign=True) if c != "logit_crop" else ""}'
            )

    print('\n## pilot refits, leave one scene out (pooled H + C + P + R, R items 27/2 kept)')
    res = {}
    for fname, names in FORMS.items():
        for lam, cen in ((1.0, False), (10.0, False), (10.0, True)):
            if cen and not fname.startswith('F1'):
                continue
            w0 = shipped_w0(names) if cen else None
            d = loso(dec, names, lam, w0)
            res[(fname, lam, cen)] = agree(dec, d)
    for (fname, lam, cen), v in res.items():
        print(f'\n### {fname}, lam {lam}{", centred on shipped" if cen else ""}')
        for name, m in G:
            rs = sub(dec, m)
            if rs:
                print(f'  {name:28s} {fmt(boot(rs, v[m]))}   diff {fmt(boot(rs, v[m], ref[m]), sign=True)}')
    print('\n## all-data weights (raw units), lam 1')
    for fname, names in FORMS.items():
        w = full_fit(dec, names, 1.0)
        print(f'  {fname}: ' + ', '.join(f'{n} {x:+.3f}' for n, x in zip(names, w)))
    # shuffled-label control for F2
    rng = np.random.default_rng(7)
    sh = [dict(r, y=int(rng.integers(0, 2))) for r in dec]
    v = agree(sh, loso(sh, FORMS['F2 compact (fa_tile75, es, x_rel, bl; Ln x each)'], 1.0))
    print(f'\n## shuffled-label control F2: {fmt(boot(sh, v))}')
    np.save(os.path.join(S, 'pilot_agree.npy'), np.array([res[k] for k in res]))


if __name__ == '__main__':
    main()
