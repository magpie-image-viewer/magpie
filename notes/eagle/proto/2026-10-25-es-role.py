"""PROTOTYPE, not runtime code. eagle 2026-10-25: the role of Edge Steepness (es_n50) next to Box Edges (fa_tile75) and Spectral Cutoff
(raw_cut) in the level v3 posterior. Analysis only: no model build, nothing fitted on the eye boxes or the diag frames.

Readings as blur-like log2 numbers (larger = blurrier): x_be = -log2 fa_tile75, x_es = -log2 es_n50, x_cut = -log2 raw_cut (pinned at 2.0 =
the green Nyquist). Each is forward-mapped to u (log2 equal-disc blur, sensor px) on its own fit, so the three scales are comparable:
  Box Edges, Spectral Cutoff: the level v3 forward models (Tobit on the u_geo stacks + label-free ISO-ladder drift; e_fit.py).
  Edge Steepness: its own Tobit on the u_geo stacks with a noise interaction, because its noise bias depends on the blur (far frames read
                  sharp with noise, near frames hardly move): x_es = a + (b + d p) u + c p + o_jpeg [JPEG box], sd = sqrt(s0^2 + (s1 p)^2),
                  p = max(0, Ln), Ln = log2(sn_ref / 2.10), censored at its ceiling (97th pct). Fitted at every noise (no gate).
Single-reading u = posterior median of that reading alone (flat prior on a grid, censoring at pins and ceilings).
Arms of the combined posterior (sum of log-likelihoods; S = 100 x 2^-max(0, u - u_lim); caps and Level Evidence as level v3):
  A0 be+cut (level v3 as designed) | A1 + es with the v3 constants and the sn_ref 4 gate | A2 + es (own fit, every frame)
  A3 + es only when Box Edges is missing | A4 + es only when the cutoff is pinned at Nyquist. A3 / A4 are the brief's two hypotheses,
  set before looking at any result; five arms, so read single CIs with that multiplicity in mind.
Held out: u_geo frames leave one scene out; card frames use forward fits on the old stacks only and a ladder drift without their scene;
pair frames whose scene is in the u_geo stacks use fits without that scene.
Labels: owner pair picks (human); u_geo geometry (human-derived); card = Burst Octaves reference (owner-endorsed agent reference, not
per-frame ratings); eye-box grades and diag verdicts (human, acceptance only); scenes agent-inferred.
Run: $MAGPIE_PY 2026-10-25-es-role.py   (writes <magpie-data>/eagle-es-role/analysis.md and rows.json)"""

import importlib.util
import json
import math
import os
import sys
from collections import defaultdict

import numpy as np

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
DATA = os.environ.get('MAGPIE_DATA', os.path.join(REPO, '..', 'magpie-data'))
V3 = f'{DATA}/eagle-level-v3'
OUT = f'{DATA}/eagle-es-role'
sys.path.insert(0, V3)
sys.path.insert(0, REPO)
import e_fit as E  # noqa: E402  (level v3 fits: ladder drift, Tobit, metrics)

L = E.L
RNG = np.random.default_rng(25)
U = L.U_GRID
BANDS = (
    ('<1600', 0, 1600),
    ('1600-5000', 1600, 6400),
    ('6400-12800', 6400, 25600),
    ('>=25600', 25600, 10**7),
    ('all', 0, 10**7),
)
ARMS = ('A0', 'A1', 'A2', 'A3', 'A4')
SINGLE = ('be', 'cut', 'es')
EPS = 0.05  # octave: a smaller single-reading difference inside a pair is no vote (pinned or tied readings)


def band_of(iso):
    for name, lo, hi in BANDS[:-1]:
        if lo <= iso < hi:
            return name
    return None


def lg(v):
    return -math.log2(v) if (v is not None and v == v and v > 0) else None


def pp(sn):
    return max(0.0, math.log2(sn / L.S0))


# ------------------------------------------------------------------ Edge Steepness forward model (own fit)
def fit_es(old, arm):
    rows = []
    for r in old:
        x = lg(r['es_' + arm])
        if x is None:
            continue
        rows.append((x, E.ut(r), pp(r['sn_ref']), 1.0 if E.src_of(r, arm) == 'jpeg' else 0.0))
    x, u, p, j = (np.array(c, float) for c in zip(*rows))
    hi = float(np.percentile(x, 97))
    cen = x >= hi - 1e-9

    def nll(t):
        a, b, c, d, oj, s0, s1 = t
        sd = np.sqrt(s0**2 + (s1 * p) ** 2) + 1e-3
        mu = a + (b + d * p) * u + c * p + oj * j
        ll = np.where(cen, L.norm_logcdf((mu - hi) / sd), -0.5 * ((x - mu) / sd) ** 2 - np.log(sd))
        return -ll.sum()

    t = E.nelder_mead(nll, [1.9, 0.45, 0.0, 0.0, 0.0, 0.3, 0.3], [0.3, 0.2, 0.2, 0.1, 0.1, 0.1, 0.1], iters=6000)
    a, b, c, d, oj, s0, s1 = (float(v) for v in t)
    return dict(a=a, b=b, c=c, d=d, o_jpeg=oj, sg=[abs(s0), abs(s1)], hi=hi, n=len(x))


# ------------------------------------------------------------------ log-likelihoods on the u grid
def ll_v3(rd, x, f, K):
    k = K[rd]
    ln = math.log2(f['sn_ref'] / L.S0)
    mu = (
        k['a']
        + k['b'] * U
        + L.drift(k['c'], ln)
        + (k.get('o_jpeg', 0.0) if (f['box_src'] == 'jpeg' and rd != 'cut') else 0.0)
    )
    sd = L.sigma_of(k['sg'], ln)
    return L.loglik_reading(x, mu, sd, L.X_NYQ if rd == 'cut' else None, k.get('hi'))


def ll_es(x, f, Kes):
    p = pp(f['sn_ref'])
    mu = Kes['a'] + (Kes['b'] + Kes['d'] * p) * U + Kes['c'] * p + (Kes['o_jpeg'] if f['box_src'] == 'jpeg' else 0.0)
    sd = max(0.05, math.sqrt(Kes['sg'][0] ** 2 + (Kes['sg'][1] * p) ** 2))
    return L.loglik_reading(x, mu, sd, None, Kes['hi'])


def median_of(logp):
    p = np.exp(logp - logp.max())
    p /= p.sum()
    return float(np.interp(0.5, np.cumsum(p), U))


def readings(f):
    return dict(be=lg(f['fa_tile75']), es=lg(f['es_n50']), cut=lg(f['raw_cut']))


def u_all(f, K, Kes):
    """-> dict of u per single reading and per arm (None when the arm has no reading)"""
    x = readings(f)
    ll = {}
    if x['be'] is not None:
        ll['be'] = ll_v3('be', x['be'], f, K)
    if x['cut'] is not None:
        ll['cut'] = ll_v3('cut', x['cut'], f, K)
    if x['es'] is not None:
        ll['es'] = ll_es(x['es'], f, Kes)
        w = L.es_gate(f['sn_ref'])
        k = K['es']
        ln = math.log2(f['sn_ref'] / L.S0)
        mu = k['a'] + k['b'] * U + (k.get('o_jpeg', 0.0) if f['box_src'] == 'jpeg' else 0.0)
        ll['es_g'] = (
            w * L.loglik_reading(x['es'], mu, L.sigma_of(k['sg'], ln), None, k.get('hi')) if w >= 1e-3 else None
        )
    out = {r: (median_of(ll[r]) if r in ll else None) for r in SINGLE}
    pinned = x['cut'] is not None and x['cut'] <= L.X_NYQ + 1e-9
    use = {
        'A0': ['be', 'cut'],
        'A1': ['be', 'cut', 'es_g'],
        'A2': ['be', 'cut', 'es'],
        'A3': ['be', 'cut'] + (['es'] if x['be'] is None else []),
        'A4': ['be', 'cut'] + (['es'] if pinned else []),
    }
    for a, rs in use.items():
        terms = [ll[r] for r in rs if ll.get(r) is not None]
        out[a] = median_of(sum(terms)) if terms else None
    out['pinned'] = pinned
    return out


def s_level(u, f):
    """S and level of a blur u for frame f (level v3: u_lim from airy and noise; motion and no-Box-Edges caps; Level Evidence)"""
    if u is None:
        return None, 'none'
    ln = math.log2(f['sn_ref'] / L.S0)
    S = 100.0 * 2.0 ** -max(0.0, u - L.u_limit(f.get('airy'), ln))
    return S, ('sharp' if S >= 74 else 'likely' if S >= 45 else 'soft' if S >= 28 else 'vsoft')


def s_capped(u, f, state):
    S, _ = s_level(u, f)
    if S is None or state == 'noise-limited':
        return None
    if E.capped(f) or f['fa_tile75'] is None:
        S = min(S, 73.9)
    return S


LV = {'sharp': 0, 'likely': 1, 'soft': 2, 'vsoft': 3}


def lvl(S):
    return None if S is None else 'sharp' if S >= 74 else 'likely' if S >= 45 else 'soft' if S >= 28 else 'vsoft'


# ------------------------------------------------------------------ frame tables
def frame_f(r, arm):
    """frames.json row -> reading dict (arm = 'two' or 'stored')"""
    return dict(
        fa_tile75=r['be_' + arm], es_n50=r['es_' + arm], raw_cut=r['raw_cut'], sn_ref=r['sn_ref'], box_src=E.src_of(r, arm),
        airy=r['airy'], tdf=r['tdf'], box_mb=r.get('box_mb'), box_es_dirs=r.get('box_es_dirs'), fa_tiles=r.get('fa_tiles'),
    )  # fmt: skip


def meas_f(r, two=None):
    """frames2 / stored.json row -> reading dict; two = the probe_box row of the two-pass arm (Box Edges and Edge Steepness only)"""
    f, x = r['feats'], r['extra']
    d = dict(
        fa_tile75=f.get('fa_tile75'), es_n50=f.get('es_n50'), raw_cut=x.get('raw_cut'), sn_ref=f.get('sn_ref'), box_src=f.get('box_src') or 'raw',
        airy=f.get('airy'), tdf=f.get('tdf'), box_mb=f.get('box_mb'), box_es_dirs=f.get('box_es_dirs'), fa_tiles=f.get('fa_tiles'),
    )  # fmt: skip
    if two is not None:
        d['fa_tile75'], d['es_n50'], d['box_src'] = (
            two.get('in_fa_tile75'),
            two.get('es_n50'),
            two.get('box_src') or d['box_src'],
        )
        d['fa_tiles'] = two.get('ro_fa_tiles')
    return d


def edge_share(cm):
    if not cm or 'info' not in cm:
        return None
    e, t = cm['info'].get('edge', 0.0), cm['info'].get('texture', 0.0)
    return e / (e + t) if (e + t) > 0 else None


def score_frame(f, K, Kes):
    u = u_all(f, K, Kes)
    st = L.evidence(f)
    rec = dict(u=u, state=st, S={}, lv={})
    for a in SINGLE + ARMS:
        if a in SINGLE:
            S, lvv = s_level(u[a], f)  # single readings: no caps (the caps are separate detectors)
        else:
            S = s_capped(u[a], f, st)
            lvv = lvl(S) if S is not None else ('nl' if st == 'noise-limited' else 'none')
        rec['S'][a] = S
        rec['lv'][a] = lvv
    return rec


# ------------------------------------------------------------------ bootstrap helpers
def boot_mean(vals, groups, draws=2000):
    v = np.array([np.nan if x is None else x for x in vals], float)
    ok = np.isfinite(v)
    if not ok.any():
        return None
    gs = sorted(set(g for g, o in zip(groups, ok) if o))
    gi = {g: i for i, g in enumerate(gs)}
    b = np.array([gi[g] for g, o in zip(groups, ok) if o])
    vv = v[ok]
    num = np.bincount(b, weights=vv, minlength=len(gs))
    den = np.bincount(b, minlength=len(gs)).astype(float)
    ix = RNG.integers(0, len(gs), (draws, len(gs)))
    n, k = den[ix].sum(1), num[ix].sum(1)
    g = n > 0
    q = k[g] / n[g]
    return float(vv.mean()), float(np.percentile(q, 2.5)), float(np.percentile(q, 97.5)), int(ok.sum()), len(gs)


def fmt_b(t, scale=100.0, sign=False):
    if t is None:
        return '-'
    f = '{:+.1f}' if sign else '{:.1f}'
    return f'{f.format(scale * t[0])} [{f.format(scale * t[1])}, {f.format(scale * t[2])}] (n {t[3]}, g {t[4]})'


def auc(pos, neg):
    return E.auc(pos, neg)


def boot_auc(rows, key, higher_sharper, draws=400):
    """sharp vs soft AUC on cls labels, stack bootstrap; None values are left out"""
    by = defaultdict(list)
    for r in rows:
        by[r['stack']].append(r)
    st = sorted(by)

    def a(sts):
        pos = [r[key] for s in sts for r in by[s] if r['cls'] == 'sharp' and r[key] is not None]
        neg = [r[key] for s in sts for r in by[s] if r['cls'] == 'soft' and r[key] is not None]
        if not higher_sharper:
            pos, neg = [-v for v in pos], [-v for v in neg]
        return auc(pos, neg)

    pt = a(st)
    bs = [a([st[i] for i in RNG.integers(0, len(st), len(st))]) for _ in range(draws)]
    bs = [b for b in bs if b == b]
    return pt, (float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))) if bs else (float('nan'),) * 2


# ------------------------------------------------------------------ main
def main():
    rows = json.load(open(f'{V3}/frames.json'))
    card = [r for r in rows if r['kind'] == 'card']
    old = [r for r in rows if r['kind'] == 'old']
    fr2 = json.load(open(f'{DATA}/eagle-jl2/frames2.json'))
    cm_of = {(r['group'], r['name']): r.get('cmap') for r in fr2 if r['kind'] == 'pair'}
    rep = [
        '# Edge Steepness role: analysis tables (eagle 2026-10-25)\n',
        __doc__.split('Run:')[0].replace('\n', '\n> '),
        '',
    ]
    consts = {}

    # ---------------- constants (two-pass arm for card / old / eyes / diag; stored arm for the pair crops, which only have stored readings)
    old_sc = sorted(set(r['scene'] for r in old))
    card_sc = sorted(set(r['scene'] for r in card))
    K = {}
    for arm in ('two', 'stored'):
        k_sig = json.load(open(f'{V3}/constants.json'))[arm]['k_sig']
        K[arm] = dict(
            all=E.fit_all(old, card, arm) | {'k_sig': k_sig},
            old={s: E.fit_all(old, card, arm, skip_scene_old=s) | {'k_sig': k_sig} for s in old_sc},
            card={s: E.fit_all(old, card, arm, skip_scene_card=s) | {'k_sig': k_sig} for s in card_sc},
            es_all=fit_es(old, arm),
            es_old={s: fit_es([r for r in old if r['scene'] != s], arm) for s in old_sc},
        )
        consts[arm] = dict(es_full=K[arm]['es_all'], v3_es_gated=K[arm]['all']['es'])
    rep.append('## Edge Steepness own forward fit (all u_geo stacks; LOSO versions used for every number)\n')
    rep.append(
        '| arm | a | b | c (per p) | d (u x p) | o_jpeg | s0 | s1 | ceiling | rows | slope b + d p at p 0 / 1 / 2 / 2.6 |'
    )
    rep.append('|---|---|---|---|---|---|---|---|---|---|---|')
    for arm in ('two', 'stored'):
        k = K[arm]['es_all']
        sl = ' / '.join(f'{k["b"] + k["d"] * p:.2f}' for p in (0, 1, 2, 2.6))
        rep.append(
            f'| {arm} | {k["a"]:.3f} | {k["b"]:.3f} | {k["c"]:.3f} | {k["d"]:.3f} | {k["o_jpeg"]:.3f} | {k["sg"][0]:.3f} | {k["sg"][1]:.3f} | '
            f'{k["hi"]:.2f} | {k["n"]} | {sl} |'
        )
    rep.append(
        '\np = max(0, log2(sn_ref / 2.10)); p 1 ~ ISO 6400, 2 ~ 12800-25600, 2.6 ~ 51200 on the R5 Mark II (sn_ref 4.2 / 8.4 / 12.7).\n'
    )

    # ---------------- score every stack frame
    for r in card:
        f = frame_f(r, 'two')
        r['f'] = f
        r['rec'] = score_frame(f, K['two']['card'][r['scene']], K['two']['es_all'])
    for r in old:
        f = frame_f(r, 'two')
        r['f'] = f
        r['rec'] = score_frame(f, K['two']['old'][r['scene']], K['two']['es_old'][r['scene']])
        r['es_share'] = edge_share(cm_of.get((r['stack'], r['name'])))
        r['u_t'] = E.ut(r)

    # ---------------- (A) single readings and arms: card / u_geo AUC by ISO
    for kind, rr_all, bands in (('card', card, E.CARD_BANDS), ('old (u_geo, LOSO)', old, E.OLD_BANDS)):
        rep.append(
            f'\n## {kind}: sharp v soft AUC of u (stack bootstrap), single readings and arms; coverage = frames with a value\n'
        )
        keys = list(SINGLE) + list(ARMS)
        rep.append('| band | sharp/soft | ' + ' | '.join(keys) + ' | S A0 | S A2 | S A3 |')
        rep.append('|---|---|' + '---|' * (len(keys) + 3))
        for bn, lo, hi in bands:
            rr = [r for r in rr_all if lo <= r['iso'] < hi]
            if not rr:
                continue
            for r in rr:
                for kk in keys:
                    r['_u_' + kk] = r['rec']['u'][kk]
                for a in ('A0', 'A2', 'A3'):
                    r['_S_' + a] = r['rec']['S'][a]
            cells = []
            for kk in keys:
                a, c = boot_auc(rr, '_u_' + kk, False)
                cov = sum(r['_u_' + kk] is not None for r in rr if r['cls'] in ('sharp', 'soft'))
                ncs = sum(r['cls'] in ('sharp', 'soft') for r in rr)
                cells.append(f'{a:.3f} [{c[0]:.2f}, {c[1]:.2f}] ({cov}/{ncs})')
            for a_ in ('A0', 'A2', 'A3'):
                a, c = boot_auc(rr, '_S_' + a_, True)
                cells.append(f'{a:.3f}')
            nsh = sum(r['cls'] == 'sharp' for r in rr)
            nso = sum(r['cls'] == 'soft' for r in rr)
            rep.append(f'| {bn} | {nsh}/{nso} | ' + ' | '.join(cells) + ' |')
        # within-1 and rho (stack metrics)
        rep.append(
            '\nwithin-1 (best frame within one step of the reference) / median within-stack rho, per arm and single reading:\n'
        )
        rep.append('| band | ' + ' | '.join(keys) + ' |')
        rep.append('|---|' + '---|' * len(keys))
        for bn, lo, hi in bands:
            rr = [r for r in rr_all if lo <= r['iso'] < hi]
            if not rr:
                continue
            cells = []
            for kk in keys:
                for r in rr:
                    r['_m'] = r['rec']['u'][kk]
                w, rho, n = E.stack_metrics(rr, '_m', False)
                cells.append(f'{w:.2f} / {rho:.2f}')
            rep.append(f'| {bn} | ' + ' | '.join(cells) + ' |')

    # ---------------- (B) u_geo frame-level error per reading (old, LOSO): who is closer to the geometry
    rep.append('\n## u_geo frames: error u_r - u_t per single reading (median / rms, n), by ISO band and blur zone\n')
    rep.append('| band | zone | be | cut | es | A0 | A2 | A3 |')
    rep.append('|---|---|---|---|---|---|---|---|')
    for bn, lo, hi in BANDS:
        for zn, zlo, zhi in (('near u_t<1.6', -9, 1.6), ('mid 1.6-2.5', 1.6, 2.5), ('far >=2.5', 2.5, 99)):
            rr = [r for r in old if lo <= r['iso'] < hi and zlo <= r['u_t'] < zhi]
            if not rr:
                continue
            cells = []
            for kk in ('be', 'cut', 'es', 'A0', 'A2', 'A3'):
                e = np.array([r['rec']['u'][kk] - r['u_t'] for r in rr if r['rec']['u'][kk] is not None])
                cells.append(f'{np.median(e):+.2f} / {np.sqrt(np.mean(e**2)):.2f} ({len(e)})' if len(e) else '-')
            rep.append(f'| {bn} | {zn} | ' + ' | '.join(cells) + ' |')

    # ---------------- (C) frame-level level disagreements (|du| >= 1 octave) and who is right
    rep.append(
        '\n## Frame-level disagreements: |u_es - u_X| >= 1 octave (X = Box Edges, Spectral Cutoff), who is right\n'
    )
    rep.append(
        'u_geo: right = closer to u_t (human-derived geometry). Card: right = level consistent with the Burst Octaves class (agent reference): '
        'peak frame read at least Probably sharp, a frame >= 4 steps past read Soft or below; gap frames not judged.\n'
    )
    rep.append('| set | band | vs | disagree / both read | es right | X right | es reads sharper (of disagreements) |')
    rep.append('|---|---|---|---|---|---|---|')
    for kind, rr_all in (('u_geo', old), ('card', card)):
        for bn, lo, hi in BANDS:
            rr = [r for r in rr_all if lo <= r['iso'] < hi]
            for X in ('be', 'cut'):
                both = [r for r in rr if r['rec']['u']['es'] is not None and r['rec']['u'][X] is not None]
                dis = [r for r in both if abs(r['rec']['u']['es'] - r['rec']['u'][X]) >= 1.0]
                er = xr = jud = 0
                for r in dis:
                    ue, ux = r['rec']['u']['es'], r['rec']['u'][X]
                    if kind == 'u_geo':
                        e1, e2 = abs(ue - r['u_t']), abs(ux - r['u_t'])
                        er += e1 < e2
                        xr += e2 < e1
                    else:
                        if r['cls'] == 'gap':
                            continue
                        le, lx = LV[r['rec']['lv']['es']], LV[r['rec']['lv'][X]]
                        ok = (lambda lv_: lv_ <= 1) if r['cls'] == 'sharp' else (lambda lv_: lv_ >= 2)
                        er += ok(le)
                        xr += ok(lx)
                    jud += 1
                sharper = sum(r['rec']['u']['es'] < r['rec']['u'][X] for r in dis)
                if both:
                    rep.append(
                        f'| {kind} | {bn} | {X} | {len(dis)} / {len(both)} | {er}/{jud} | {xr}/{jud} | {sharper}/{len(dis)} |'
                    )

    # ---------------- (D) ordered pairs: card (same side of the peak), u_geo (|du_t| >= 0.5), owner picks
    pairs = []
    for kind, rr_all in (('card', card), ('u_geo', old)):
        by = defaultdict(list)
        for r in rr_all:
            by[r['stack']].append(r)
        for st, rr in by.items():
            for i in range(len(rr)):
                for j in range(i + 1, len(rr)):
                    a, b = rr[i], rr[j]
                    if kind == 'card':
                        if (
                            (a['k'] > 0 and b['k'] < 0)
                            or (a['k'] < 0 and b['k'] > 0)
                            or abs(abs(a['k']) - abs(b['k'])) < 1
                        ):
                            continue
                        t = 1 if abs(a['k']) > abs(b['k']) else -1  # +1: a blurrier
                    else:
                        if abs(a['u_t'] - b['u_t']) < 0.5:
                            continue
                        t = 1 if a['u_t'] > b['u_t'] else -1
                    pairs.append(dict(set=kind, group=st, scene=a['scene'], iso=a['iso'], a=a, b=b, t=t))
    # owner picks: pair crops (stored readings), constants LOSO by scene where the scene is in the u_geo stacks
    recs = [r for r in json.load(open(f'{DATA}/eagle-noise-confidence/recs.json')) if r['model'] == 'm27']
    pf = {(r['group'], r['name']): r for r in fr2 if r['kind'] == 'pair'}
    scored = {}
    for p in recs:
        sc = p['scene']
        Kp = K['stored']['old'].get(sc, K['stored']['all'])
        Ke = K['stored']['es_old'].get(sc, K['stored']['es_all'])
        fs = []
        for n in p['names']:
            key = (p['burst'], n)
            if key not in scored:
                r2 = pf.get(key)
                if r2 is None:
                    scored[key] = None
                else:
                    f = meas_f(r2)
                    scored[key] = dict(
                        f=f, rec=score_frame(f, Kp, Ke), es_share=edge_share(r2.get('cmap')), name=n, iso=p['iso']
                    )
            fs.append(scored[key])
        if fs[0] is None or fs[1] is None:
            continue
        # pick > 0: names[0] is the sharper one? recs: agree(sa, sb, pick) counts sa > sb as right when pick > 0, so pick > 0 means
        # names[0] sharper -> a = names[0] is NOT blurrier -> t = -1
        t = -1 if p['pick'] > 0 else 1
        pairs.append(
            dict(set=p['set'], group=p['burst'], scene=sc, iso=p['iso'], a=fs[0], b=fs[1], t=t, rk=p['rk'], S27=p['S'])
        )

    def vote(p, kk):
        ua, ub = p['a']['rec']['u'][kk], p['b']['rec']['u'][kk]
        if ua is None or ub is None or abs(ua - ub) < EPS:
            return None
        return 1 if ua > ub else -1

    def tiles_min(p):
        ta = p['a']['f'].get('fa_tiles') or 0
        tb = p['b']['f'].get('fa_tiles') or 0
        return min(ta, tb)

    def content(p):
        e = [x.get('es_share') for x in (p['a'], p['b'])]
        e = [v for v in e if v is not None]
        if not e:
            return 'n/a'
        return 'edge-rich' if np.mean(e) >= 0.5 else 'texture'

    for p in pairs:
        p['v'] = {kk: vote(p, kk) for kk in SINGLE + ARMS}
        p['be_missing'] = p['a']['f']['fa_tile75'] is None or p['b']['f']['fa_tile75'] is None
        p['cut_pinned_both'] = p['a']['rec']['u']['pinned'] and p['b']['rec']['u']['pinned']
        p['tiles'] = tiles_min(p)
        p['content'] = content(p)
        p['band'] = band_of(p['iso'])

    def setname(p):
        return 'owner (H,C,P)' if p['set'] in ('H', 'C', 'P') else p['set']

    # D1: accuracy of each single reading where it votes, per set and band
    rep.append(
        '\n## Ordered pairs: accuracy of each single reading where it votes (|du| >= 0.05 oct), per set and ISO band\n'
    )
    rep.append(
        'Sets: owner = H, C, P picks (human); u_geo = stack pairs with |du_t| >= 0.5 (human-derived geometry); card = stack pairs on the same '
        'side of the Burst Octaves peak, one step or more apart (agent reference). Cells: right / votes (share).\n'
    )
    rep.append('| set | band | pairs | be | cut | es | A0 | A2 | A3 |')
    rep.append('|---|---|---|---|---|---|---|---|---|')

    def acc(pp_, kk):
        v = [p for p in pp_ if p['v'][kk] is not None]
        ok = sum(p['v'][kk] == p['t'] for p in v)
        return f'{ok}/{len(v)} ({100 * ok / len(v):.0f} %)' if v else '-'

    for sname in ('owner (H,C,P)', 'u_geo', 'card'):
        for bn, lo, hi in BANDS:
            pp_ = [p for p in pairs if setname(p) == sname and lo <= p['iso'] < hi]
            if pp_:
                rep.append(
                    f'| {sname} | {bn} | {len(pp_)} | '
                    + ' | '.join(acc(pp_, kk) for kk in ('be', 'cut', 'es', 'A0', 'A2', 'A3'))
                    + ' |'
                )

    # D2: disagreement classes
    def cls_of(p):
        e, b, c = p['v']['es'], p['v']['be'], p['v']['cut']
        if e is None:
            return None
        if b is not None and c is not None:
            if b == c and e != b:
                return 'es alone vs be+cut'
            if b != c:
                return 'be vs cut split, es sides with ' + ('be' if e == b else 'cut')
            return 'all three agree'
        if b is None and c is not None:
            return 'be no vote: es vs cut ' + ('agree' if e == c else 'DISAGREE')
        if c is None and b is not None:
            return 'cut no vote: es vs be ' + ('agree' if e == b else 'DISAGREE')
        return 'es only reading voting'

    rep.append(
        '\n## Disagreement classes on ordered pairs: who is right (es right = Edge Steepness orders as the label)\n'
    )
    rep.append('| set | band | class | pairs | es right | be right | cut right | A0 right | A2 right | A3 right |')
    rep.append('|---|---|---|---|---|---|---|---|---|---|')
    classes = ['es alone vs be+cut', 'be vs cut split, es sides with be', 'be vs cut split, es sides with cut', 'be no vote: es vs cut DISAGREE',
               'be no vote: es vs cut agree', 'cut no vote: es vs be DISAGREE', 'cut no vote: es vs be agree', 'es only reading voting',
               'all three agree']  # fmt: skip

    def right(pp_, kk):
        v = [p for p in pp_ if p['v'][kk] is not None]
        return f'{sum(p["v"][kk] == p["t"] for p in v)}/{len(v)}' if v else '-'

    for sname in ('owner (H,C,P)', 'u_geo', 'card'):
        for bn, lo, hi in BANDS:
            for c in classes:
                pp_ = [p for p in pairs if setname(p) == sname and lo <= p['iso'] < hi and cls_of(p) == c]
                if len(pp_) < 1:
                    continue
                rep.append(
                    f'| {sname} | {bn} | {c} | {len(pp_)} | '
                    + ' | '.join(right(pp_, kk) for kk in ('es', 'be', 'cut', 'A0', 'A2', 'A3'))
                    + ' |'
                )

    # D3: regimes (Box Edges missing in a frame / cutoff pinned in both / tile count / content), all sets, pooled bands
    rep.append('\n## Regimes: single-reading accuracy and the A0 -> A2 / A3 change, per set (right / votes)\n')
    rep.append('| set | regime | pairs | be | cut | es | A0 | A2 | A3 | A4 |')
    rep.append('|---|---|---|---|---|---|---|---|---|---|')
    regimes = [
        ('Box Edges missing in >= 1 frame, ISO < 6400', lambda p: p['be_missing'] and p['iso'] < 6400),
        ('Box Edges missing in >= 1 frame, 6400-12800', lambda p: p['be_missing'] and 6400 <= p['iso'] < 25600),
        ('Box Edges missing in >= 1 frame, >= 25600', lambda p: p['be_missing'] and p['iso'] >= 25600),
        ('cutoff pinned in both, ISO < 6400', lambda p: p['cut_pinned_both'] and p['iso'] < 6400),
        ('cutoff pinned in both, >= 6400', lambda p: p['cut_pinned_both'] and p['iso'] >= 6400),
        ('stored tiles min 1-9', lambda p: 1 <= p['tiles'] <= 9),
        ('stored tiles min 10-49', lambda p: 10 <= p['tiles'] <= 49),
        ('stored tiles min >= 50', lambda p: p['tiles'] >= 50),
        ('content edge-rich (Content Router share >= 0.5)', lambda p: p['content'] == 'edge-rich'),
        ('content texture (share < 0.5)', lambda p: p['content'] == 'texture'),
        ('edge-rich, >= 6400', lambda p: p['content'] == 'edge-rich' and p['iso'] >= 6400),
        ('texture, >= 6400', lambda p: p['content'] == 'texture' and p['iso'] >= 6400),
    ]
    for sname in ('owner (H,C,P)', 'u_geo', 'card'):
        for name, fn in regimes:
            pp_ = [p for p in pairs if setname(p) == sname and fn(p)]
            if pp_:
                rep.append(
                    f'| {sname} | {name} | {len(pp_)} | '
                    + ' | '.join(right(pp_, kk) for kk in ('be', 'cut', 'es', 'A0', 'A2', 'A3', 'A4'))
                    + ' |'
                )

    # ---------------- (E) conditional gain on owner pairs: S (noise-limited = tie) and u, paired vs A0, scene and burst bootstrap
    own = [p for p in pairs if p['set'] in ('H', 'C', 'P')]
    for p in own:
        nl = p['a']['rec']['state'] == 'noise-limited' or p['b']['rec']['state'] == 'noise-limited'
        p['nl'] = nl
        for a in ARMS:
            sa, sb = p['a']['rec']['S'][a], p['b']['rec']['S'][a]
            if nl:
                p['S_' + a] = 0.5
            elif sa is None or sb is None:
                p['S_' + a] = None
            elif sa == sb:
                p['S_' + a] = 0.5
            else:
                p['S_' + a] = 1.0 if ((sa < sb) == (p['t'] > 0)) else 0.0  # a blurrier (t > 0) -> right if S_a < S_b
            ua, ub = p['a']['rec']['u'][a], p['b']['rec']['u'][a]
            p['u_' + a] = (
                None
                if (ua is None or ub is None)
                else (0.5 if ua == ub else (1.0 if ((ua > ub) == (p['t'] > 0)) else 0.0))
            )
    rep.append(
        '\n## Conditional gain on the owner pairs (human): agreement and paired difference vs A0 (be + cut), held out\n'
    )
    rep.append('S ranking with noise-limited pairs as ties (0.5), and the u ranking (no caps, no states). CI: scene bootstrap; burst bootstrap in '
               'the last column for A2 - A0 (S).\n')  # fmt: skip
    rep.append(
        '| set | band | pairs | S A0 | S A2 - A0 | S A3 - A0 | S A1 - A0 | S A4 - A0 | u A0 | u A2 - A0 | u A3 - A0 | S A2 - A0 burst CI |'
    )
    rep.append('|---|---|---|---|---|---|---|---|---|---|---|---|')
    for sname in ('H', 'C', 'P', 'all'):
        for bn, lo, hi in BANDS:
            pp_ = [p for p in own if (sname == 'all' or p['set'] == sname) and lo <= p['iso'] < hi]
            if not pp_:
                continue
            sc = [p['scene'] for p in pp_]
            bu = [p['group'] for p in pp_]

            def dif(k1, k0, groups=sc):
                v = [None if (p[k1] is None or p[k0] is None) else p[k1] - p[k0] for p in pp_]
                return boot_mean(v, groups)

            rep.append(
                f'| {sname} | {bn} | {len(pp_)} | {fmt_b(boot_mean([p["S_A0"] for p in pp_], sc))} | {fmt_b(dif("S_A2", "S_A0"), sign=True)} | '
                f'{fmt_b(dif("S_A3", "S_A0"), sign=True)} | {fmt_b(dif("S_A1", "S_A0"), sign=True)} | {fmt_b(dif("S_A4", "S_A0"), sign=True)} | '
                f'{fmt_b(boot_mean([p["u_A0"] for p in pp_], sc))} | {fmt_b(dif("u_A2", "u_A0"), sign=True)} | {fmt_b(dif("u_A3", "u_A0"), sign=True)} | '
                f'{fmt_b(dif("S_A2", "S_A0", bu), sign=True)} |'
            )
    # conditional gain inside the regimes (owner pairs, pooled sets)
    rep.append('\n### Conditional gain inside each regime (owner pairs, S with noise-limited ties; scene bootstrap)\n')
    rep.append('| regime | pairs | S A0 | S A2 - A0 | S A3 - A0 | S A4 - A0 |')
    rep.append('|---|---|---|---|---|---|')
    for name, fn in regimes:
        pp_ = [p for p in own if fn(p)]
        if not pp_:
            continue
        sc = [p['scene'] for p in pp_]

        def dif2(k1):
            return boot_mean([None if (p[k1] is None or p['S_A0'] is None) else p[k1] - p['S_A0'] for p in pp_], sc)

        rep.append(f'| {name} | {len(pp_)} | {fmt_b(boot_mean([p["S_A0"] for p in pp_], sc))} | {fmt_b(dif2("S_A2"), sign=True)} | '
                   f'{fmt_b(dif2("S_A3"), sign=True)} | {fmt_b(dif2("S_A4"), sign=True)} |')  # fmt: skip

    # Order stability table (baseline merged27 S as in the level v3 note; flips also vs A0)
    top5 = [p for p in own if p['rk'][0] < 5 and p['rk'][1] < 5]
    for p in own:
        s0, s1 = p['S27']
        # S27 is ordered as recs['names']: a = names[0]
        p['S_m27'] = 0.5 if s0 == s1 else (1.0 if ((s0 < s1) == (p['t'] > 0)) else 0.0)

    def stab(pp_, key, base):
        ag = sum(p[key] for p in pp_ if p[key] is not None)
        fl = bet = wor = 0
        for p in pp_:
            a, b = p[base], p[key]
            if a is None or b is None or a == 0.5 or b == 0.5 or a == b:
                continue
            fl += 1
            bet += b > a
            wor += b < a
        return ag, len(pp_), fl, bet, wor

    for base, bname in (('S_m27', 'merged27 S'), ('S_A0', 'A0 (v3, be + cut) S')):
        rep.append(
            f'\n### Ground Truth Fusion Order Stability (owner pairs H, C, P; S ranking, ties 0.5; baseline {bname}; first check on stored readings)\n'
        )
        rep.append(
            '| Adjustment Step | All Pairs Agreement | All Pairs Flips vs Baseline | Top-5 Pairs Agreement | Top-5 Flips vs Baseline |'
        )
        rep.append('| :--- | :--- | :--- | :--- | :--- |')
        for key, name in (('S_m27', 'merged27 S'), ('S_A0', 'A0 be + cut'), ('S_A1', 'A1 + es gated sn 4'), ('S_A2', 'A2 + es own fit'),
                          ('S_A3', 'A3 + es when Box Edges missing'), ('S_A4', 'A4 + es when cutoff pinned')):  # fmt: skip
            a, n, f, b, w = stab(own, key, base)
            a5, n5, f5, b5, w5 = stab(top5, key, base)
            rep.append(f'| {name} | {a:.1f}/{n} ({100 * a / n:.2f}%) | {f} ({100 * f / n:.2f}%) (+{b}, -{w}) | {a5:.1f}/{n5} ({100 * a5 / n5:.2f}%) | '
                       f'{f5} ({100 * f5 / n5:.2f}%) (+{b5}, -{w5}) |')  # fmt: skip

    # ---------------- (F) eyes and diag (re-measured at 9f7478a; two-pass arm primary, stored as a check)
    st_rows = json.load(open(f'{OUT}/stored.json'))
    two = {d['path'].split('/')[-1] + '|' + d['path'].split('/')[-2]: d for d in json.load(open(f'{OUT}/two.json'))}
    grades = {}
    import csv

    for g in csv.DictReader(open(f'{DATA}/eyebox-grading/ratings.csv')):
        grades[g['file']] = ((g['grade'] or g['rating']).strip(), (g['tags'] or '').strip())
    eye_rows = []
    for r in st_rows:
        if 'err' in r:
            continue
        folder = r['path'].split('/')[-2]
        t = two.get(r['name'] + '|' + folder)
        res = {}
        for armname, tt, Ka, Ke in (
            ('two', t, K['two']['all'], K['two']['es_all']),
            ('stored', None, K['stored']['all'], K['stored']['es_all']),
        ):
            f = meas_f(r, tt)
            res[armname] = dict(f=f, rec=score_frame(f, Ka, Ke))
        b = r['box_used']
        eye_rows.append(dict(kind=r['kind'], name=r['name'], iso=r['extra'].get('iso'), side=int(round(min(b[2] - b[0], b[3] - b[1]))),
                             grade=grades.get(r['name'], (None, None)) if r['kind'] == 'eye' else (None, None), res=res,
                             es_share=edge_share(r.get('cmap'))))  # fmt: skip
    eyes = [
        e
        for e in eye_rows
        if e['kind'] == 'eye' and e['grade'][0] in ('sharp', 'slight') and 'nosubject' not in e['grade'][1]
    ]
    GV = {'sharp': 0, 'slight': 1}
    rep.append(
        '\n## Eye boxes (owner grades, human; 26 graded with a subject: 15 sharp, 11 slight), each reading alone and the arms\n'
    )
    rep.append('Single readings without caps; arms with the v3 caps (motion smear, no Box Edges -> at most Probably sharp). Same forward '
               'models (all u_geo stacks), same u_lim. Owner levels: sharp = 0, slight = Probably sharp = 1.\n')  # fmt: skip
    for armname in ('two', 'stored'):
        rep.append(f'\n### Box Edges arm: {armname}\n')
        rep.append(
            '| reading / arm | read | exact | within one level | owner-sharp read Soft or Very soft | owner-sharp read Very soft | median e = u - u_lim, owner-sharp | AUC sharp v slight (u) |'
        )
        rep.append('|---|---|---|---|---|---|---|---|')
        for kk in SINGLE + ARMS + ('m27',):
            ex = w1 = n = sb = sv = 0
            es_ = []
            pos, neg = [], []
            for e in eyes:
                rec = e['res'][armname]['rec']
                f = e['res'][armname]['f']
                if kk == 'm27':
                    continue
                lvv = rec['lv'][kk]
                if lvv not in LV:
                    continue
                o = GV[e['grade'][0]]
                p_ = LV[lvv]
                n += 1
                ex += o == p_
                w1 += abs(o - p_) <= 1
                if o == 0:
                    sb += p_ >= 2
                    sv += p_ == 3
                    ln = math.log2(f['sn_ref'] / L.S0)
                    es_.append(rec['u'][kk] - L.u_limit(f.get('airy'), ln))
                (pos if o == 0 else neg).append(-rec['u'][kk])
            if kk == 'm27':
                continue
            nsh = sum(GV[e['grade'][0]] == 0 for e in eyes)
            rep.append(f'| {kk} | {n}/{len(eyes)} | {ex} | {w1} ({100 * w1 / max(n, 1):.0f} %) | {sb}/{sum(1 for _ in es_)} of {nsh} | {sv} | '
                       f'{np.median(es_) if es_ else float("nan"):+.2f} | {auc(pos, neg):.3f} |')  # fmt: skip
    # per-frame eye table (bulk)
    lines = ['| frame | ISO | box px | grade | tags | tiles | x_be | x_es | x_cut | u be | u cut | u es | u A0 | u A2 | e es | lv be / cut / es / A0 / A2 / A3 |',
             '|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|']  # fmt: skip
    for e in sorted(eye_rows, key=lambda e: (e['kind'], e['name'])):
        rec, f = e['res']['two']['rec'], e['res']['two']['f']
        x = readings(f)
        ln = math.log2(f['sn_ref'] / L.S0)
        ul = L.u_limit(f.get('airy'), ln)

        def g(v):
            return '-' if v is None else f'{v:.2f}'

        lines.append(
            f'| {e["name"]} ({e["kind"]}) | {e["iso"]} | {e["side"]} | {e["grade"][0] or ""} | {e["grade"][1] or ""} | {f.get("fa_tiles")} | {g(x["be"])} | '
            f'{g(x["es"])} | {g(x["cut"])} | {g(rec["u"]["be"])} | {g(rec["u"]["cut"])} | {g(rec["u"]["es"])} | {g(rec["u"]["A0"])} | {g(rec["u"]["A2"])} | '
            f'{g(rec["u"]["es"] - ul if rec["u"]["es"] is not None else None)} | '
            + ' / '.join(rec['lv'][k] for k in ('be', 'cut', 'es', 'A0', 'A2', 'A3'))
            + ' |'
        )
    open(f'{OUT}/eye_frames.md', 'w').write('\n'.join(lines) + '\n')

    # diag checks per reading / arm (two-pass arm)
    D = {e['name']: e for e in eye_rows if e['kind'] == 'diag'}
    checks = [
        ('Case 2: 0609 > 0608, both Sharp', [('R52_0609.CR3', 'R52_0608.CR3')], ['R52_0609.CR3', 'R52_0608.CR3']),
        ('Case 3: 0805 Soft (S < 28)', [], []),
        ('Case 4: 1262 > 1261, 1262 not Soft', [('R52_1262.CR3', 'R52_1261.CR3')], []),
        ('Case 5: 1343 Sharp', [], ['R52_1343.CR3']),
        ('Case 6: 1969 > 1966, both Sharp', [('R52_1969.CR3', 'R52_1966.CR3')], ['R52_1969.CR3', 'R52_1966.CR3']),
        ('Case 7: 2193 and 2191 Sharp', [], ['R52_2193.CR3', 'R52_2191.CR3']),
        ('Case 8: 0031 and 0032 Sharp', [], ['R52_0031.CR3', 'R52_0032.CR3']),
    ]
    rep.append(
        '\n## Diag cases (owner verdicts, acceptance only; AF box, two-pass Box Edges; S per reading alone without caps, arms with caps)\n'
    )
    rep.append('| check | ' + ' | '.join(SINGLE + ARMS) + ' |')
    rep.append('|---|' + '---|' * (len(SINGLE) + len(ARMS)))
    for name, orders, sharp in checks:
        cells = []
        for kk in SINGLE + ARMS:
            S = {n: D[n]['res']['two']['rec']['S'][kk] for n in D}
            u = {n: D[n]['res']['two']['rec']['u'][kk] for n in D}
            try:
                if name.startswith('Case 3'):
                    ok = S['R52_0805.CR3'] < 28
                elif name.startswith('Case 4'):
                    ok = u['R52_1262.CR3'] < u['R52_1261.CR3'] and S['R52_1262.CR3'] >= 45
                else:
                    ok = all(u[a] < u[b] for a, b in orders) and all(S[n] >= 74 for n in sharp)
                cells.append('PASS' if ok else 'FAIL')
            except (TypeError, KeyError):
                cells.append('n/a')
        rep.append(f'| {name} | ' + ' | '.join(cells) + ' |')
    rep.append('\nDiag S per frame (two-pass): ' + '; '.join(
        f'{n[4:8]} ' + '/'.join('-' if D[n]['res']['two']['rec']['S'][k] is None else f'{D[n]["res"]["two"]["rec"]["S"][k]:.0f}' for k in ('be', 'cut', 'es', 'A0', 'A2'))
        for n in ('R52_0608.CR3', 'R52_0609.CR3', 'R52_0805.CR3', 'R52_1261.CR3', 'R52_1262.CR3', 'R52_1343.CR3', 'R52_1966.CR3', 'R52_1969.CR3',
                  'R52_2191.CR3', 'R52_2193.CR3', 'R52_0031.CR3', 'R52_0032.CR3')
    ) + '  (S be / cut / es / A0 / A2)\n')  # fmt: skip

    open(f'{OUT}/analysis.md', 'w').write('\n'.join(rep) + '\n')
    json.dump(consts, open(f'{OUT}/es_constants.json', 'w'), indent=1)
    slim = [dict(set=p['set'], group=p['group'], scene=p['scene'], iso=p['iso'], t=p['t'], v=p['v'], be_missing=p['be_missing'],
                 cut_pinned_both=p['cut_pinned_both'], tiles=p['tiles'], content=p['content']) for p in pairs]  # fmt: skip
    json.dump(slim, open(f'{OUT}/pairs_votes.json', 'w'))
    print('\n'.join(rep))


if __name__ == '__main__':
    main()
