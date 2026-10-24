#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research tool 2026-10-25 (one-shot rank refit, Job 4; no runtime change) -- refit of the one-shot rank with the Band Ratio
in place of the absolute Detail SNR (eagle: notes/eagle/2026-10-25-underexposure-2706.md, section 1; content-router-v2.md section 6).

A one-shot rank scores a frame from its own readings only (no burst medians, nothing read from other frames): s = w . x(frame),
higher = sharper, x = the own readings minus a fixed reference (the column means over the frames of the pair crops; a missing reading
sits at the reference and contributes 0). Columns: Ln; z_fa_p, z_fa_tile75, z_x_E; Ln x those three; les; Ln x les; the gated Band Ratio
BR = tdm - tdf (only when the fine band is detected: tdf >= log10 3, i.e. z >= 3; below it BR is missing, so its terms are 0) and Ln x BR.
Arms (R = rank):
  R0  A5b: the shipped Stage A weights on the own readings, Stage B own z terms at 0 (fixed, no fit). Baseline equal to mg_rank in-burst
  R1  Stage A refit: Ln, the three z, Ln x z, les, Ln x les, BR, Ln x BR; tdf, tdm, Ln x tdf, Ln x tdm are gone (all four, since Ln x tdf
      depends on the exposure as well); prior = the shipped weights, 0 on BR
  R2  R1 with the Stage B own z terms of A5 (fa_tile75, x_E) in the prior. The regressors are the same columns as R1 (the own z already
      is a Stage A column), so R2 differs from R1 only through the ridge prior (A5 totals instead of A5b totals)
  R3  R1 without les and Ln x les (les is the ln of the box's edge steepness at the median tile; the exposure check below is printed beside it)
Fit: pairwise logistic on the owner's decided pairs of sets H, C, P, R (difference of the two frames' x, no intercept), row weight
1 / sqrt(pairs of the burst) rescaled to mean 1 (merged14's rule), ridge toward alpha x the arm's prior weights in standardised units
(alpha = the logistic scale of the prior on the training pairs), lambda from {1, 10, 100, 1000} by an inner 4-fold CV by scene. Held out =
leave one inferred scene out (validate.assign_scenes) over all four sets; the pair tables score each frame with the model of the fold
that left its scene out. The final model (all rows; shown coefficients) scores the graded sets below, which are not pair-set frames
(overlap counted and printed). Order Stability tables: H, C, P through validate.compare against mg_rank (logit_crop of the same cache).

usage: refit_r.py --collect full27/collect.json --collect rfit/collect.json --work WORKDIR --out OUT.md
  env: MAGPIE_DATA (picks and grades)"""

import argparse
import csv
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'pairval'))
sys.path.insert(0, HERE)
import arms  # noqa: E402
import nearmiss  # noqa: E402
import pairarms  # noqa: E402
import validate  # noqa: E402

from field import merged  # noqa: E402

DATA = os.environ.get('MAGPIE_DATA', '')
R_PICKS = '_scratch/pair-check/picks-5.csv'  # set R (the stage-B fit set), under MAGPIE_DATA
GATE = math.log10(3.0)  # fine-band detection z >= 3: tdf = log10(max(z, 0.3)) >= log10 3
LAMS = (1.0, 10.0, 100.0, 1000.0)  # ridge strengths of the inner CV
COLS = (
    'Ln',
    'z_fa_p',
    'z_fa_tile75',
    'z_x_E',
    'Lx_z_fa_p',
    'Lx_z_fa_tile75',
    'Lx_z_x_E',
    'les',
    'Lx_les',
    'BR',
    'Lx_BR',
)
NC = len(COLS)
PHI2COL = list(range(1, 9))  # PHI terms 0..7 (three z, three Ln x z, les, Ln x les) sit in columns 1..8
EXPOSURE_LES = 'les'  # the column checked against the exposure proxy
WRONG = ('wrongpart', 'nosubject')
GRADE = {'sharp': 0, 'slight': 1, 'soft': 2}  # the owner's three grades of the full-burst sets


def frame_row(f):
    """the NC own readings of one frame (NaN missing), or None when the frame has no noise term"""
    t = arms.own_terms(f)
    if t is None:
        return None
    L, z, les, tf, tm = t['L'], t['z'], t['les'], t['tdf'], t['tdm']
    br = tm - tf if (math.isfinite(tf) and math.isfinite(tm) and tf >= GATE) else math.nan
    return np.array([L, z[0], z[1], z[2], L * z[0], L * z[1], L * z[2], les, L * les, br, L * br])


def w_ship():
    """the shipped one-shot weights (A5b) on the NC columns: s = -u5b, u5b = bLn Ln + bC STAGE_A . (phi - ref) + const"""
    w = np.zeros(NC)
    w[0] = -merged.STAGE_B[1]
    for j, c in enumerate(PHI2COL):
        w[c] = -merged.STAGE_B[2] * merged.STAGE_A[j]
    return w


def arm_spec():
    """name -> (column indexes, prior weights over all NC columns)"""
    w0 = w_ship()
    w2 = w0.copy()
    w2[2] += -merged.STAGE_B[4]  # z_fa_tile75 own (A5)
    w2[3] += -merged.STAGE_B[5]  # z_x_E own (A5)
    keep3 = [c for c in range(NC) if c not in (7, 8)]
    return {'R1': (list(range(NC)), w0), 'R2': (list(range(NC)), w2), 'R3': (keep3, w0)}


class Model:
    """the frames' own readings of the pair-crop caches, their reference and the standardisation"""

    def __init__(self, cache):
        self.raw = {}
        rows = []
        for ck, e in cache.items():
            m = np.full((len(e['feats']), NC), np.nan)
            ok = np.zeros(len(e['feats']), bool)
            for k, f in enumerate(e['feats']):
                r = None if f is None else frame_row(f)
                if r is not None:
                    m[k], ok[k] = r, True
                    rows.append(r)
            self.raw[ck] = (m, ok)
        allr = np.array(rows)
        self.ref = np.nanmean(allr, axis=0)
        self.sd = np.nanstd(np.where(np.isfinite(allr), allr, self.ref), axis=0)
        self.nframes = len(rows)

    def centre(self, m):
        """readings -> centred, a missing reading at 0"""
        return np.where(np.isfinite(m), m, self.ref) - self.ref

    def frame_x(self, f):
        """centred x of one feature dict, or None without a noise term"""
        r = frame_row(f)
        return None if r is None else self.centre(r)


def pair_rows(sets, cache, mod):
    """the decided pairs as dict(ck, ia, ib, y (+1 a sharper), pid, scene later) where both frames have a row"""
    out = []
    for sname, groups in sets.items():
        for (key, crop), g in groups.items():
            ck = f'{sname}|{key}|{crop}'
            e = cache.get(ck)
            if not e:
                continue
            idx = {n: i for i, n in enumerate(e['names'])}
            ok = mod.raw[ck][1]
            for a, b, pick, _kind in g['rows'].values():
                if pick == 'T' or not (ok[idx[a]] and ok[idx[b]]):
                    continue
                out.append(
                    dict(
                        ck=ck,
                        ia=idx[a],
                        ib=idx[b],
                        y=1.0 if pick == 'L' else -1.0,
                        pid=f'{ck}|{"|".join(sorted((a, b)))}',
                    )
                )
    return out


def design(rows, mod):
    """difference matrix of the rows (n, NC), labels, weights (1 / sqrt pairs of the burst, mean 1)"""
    D = np.array([mod.centre(mod.raw[r['ck']][0][r['ia']]) - mod.centre(mod.raw[r['ck']][0][r['ib']]) for r in rows])
    y = np.array([r['y'] for r in rows])
    cnt = {}
    for r in rows:
        cnt[r['ck']] = cnt.get(r['ck'], 0) + 1
    om = np.array([1.0 / math.sqrt(cnt[r['ck']]) for r in rows])
    return D, y, om / om.mean()


def sigm(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30, 30)))


def fit_alpha(d0, y, om):
    """logistic scale alpha of the prior score d0 (the pair differences of s0) on the pairs"""
    a = 1.0
    for _ in range(30):
        p = sigm(y * a * d0)
        g = -(om * y * d0 * (1 - p)).sum()
        h = (om * d0 * d0 * p * (1 - p)).sum() + 1e-9
        a = max(0.05, a - g / h)
    return a


def fit_w(D, y, om, cols, m, lam, sd):
    """ridge logistic of the pairs on the columns `cols`, prior alpha m (standardised penalty); returns the weights over all NC columns"""
    X = D[:, cols]
    m0 = m[cols]
    sdc = sd[cols]
    alpha = fit_alpha(X @ m0, y, om)
    w = alpha * m0
    P = lam * np.diag(sdc**2)
    for _ in range(40):
        p = sigm(y * (X @ w))
        g = -(X * (om * y * (1 - p))[:, None]).sum(0) + 2 * P @ (w - alpha * m0)
        H = (X * (om * p * (1 - p))[:, None]).T @ X + 2 * P + 1e-9 * np.eye(len(cols))
        step = np.linalg.solve(H, g)
        w = w - step
        if np.abs(step).max() < 1e-9:
            break
    out = np.zeros(NC)
    out[cols] = w
    return out, alpha


def loss(D, y, om, w):
    return float((om * np.log1p(np.exp(-np.clip(y * (D @ w), -30, 30)))).sum() / om.sum())


def pick_lam(D, y, om, scenes, cols, m, sd):
    """lambda of LAMS by an inner 4-fold CV by scene (held-out weighted log loss)"""
    us = sorted(set(scenes))
    fold = {s: i % 4 for i, s in enumerate(us)}
    fv = np.array([fold[s] for s in scenes])
    best = None
    for lam in LAMS:
        tot = 0.0
        for k in range(4):
            tr, te = fv != k, fv == k
            if not te.any() or not tr.any():
                continue
            w, _ = fit_w(D[tr], y[tr], om[tr], cols, m, lam, sd)
            tot += loss(D[te], y[te], om[te], w) * om[te].sum()
        if best is None or tot < best[0]:
            best = (tot, lam)
    return best[1]


def loso(rows, D, y, om, scenes, cols, m, sd):
    """{scene: weights} of the leave-one-scene-out models and the lambda used per scene; plus the final model (all rows)"""
    sc = np.array(scenes)
    per, lams = {}, {}
    for s in sorted(set(scenes)):
        tr = sc != s
        lam = pick_lam(D[tr], y[tr], om[tr], list(sc[tr]), cols, m, sd)
        per[s], _ = fit_w(D[tr], y[tr], om[tr], cols, m, lam, sd)
        lams[s] = lam
    lam = pick_lam(D, y, om, scenes, cols, m, sd)
    final, alpha = fit_w(D, y, om, cols, m, lam, sd)
    return per, lams, final, lam, alpha


def scored_cache(cache, mod, wfor):
    """a validate cache whose logit_crop (and s_crop) is the one-shot score of each frame: wfor(ck) -> weights"""
    out = {}
    for ck, e in cache.items():
        m, ok = mod.raw[ck]
        w = wfor(ck)
        fr = []
        for k, x in enumerate(e['frames']):
            s = float(mod.centre(m[k]) @ w) if ok[k] else None
            fr.append(dict(x, logit_crop=s, s_crop=s))
        out[ck] = dict(e, frames=fr)
    return out


def agree_stats(r1, r0):
    """all-pairs agreement of the arm and the baseline over the pairs both have a verdict on (logit_crop), and top-5 flips (baseline top 5)"""
    a1, a0 = validate.agree_vec(r1, 'logit_crop'), validate.agree_vec(r0, 'logit_crop')
    ok = ~np.isnan(a1) & ~np.isnan(a0)
    return float(a1[ok].mean()), float(a0[ok].mean()), int(ok.sum()), len(pairarms.top5_flips(r1, r0))


def matched(recs1, recs0):
    m0 = {r['pid']: r for r in recs0}
    pr = [(r, m0[r['pid']]) for r in recs1 if r['pid'] in m0]
    return [p[0] for p in pr], [p[1] for p in pr]


# ---- graded full-burst sets and N ------------------------------------------------------------------------------------------------


def grade_table(path):
    """{dir/file: dict(g (0 sharp, 1 slight, 2 soft, None), tags)}, the last row of each frame wins"""
    out = {}
    with open(path, newline='', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            g = (r.get('grade') or r.get('rating') or '').strip()
            tg = {t for t in (r.get('tags') or '').replace(';', ',').split(',') if t.strip()} | (
                {g} if g in WRONG + ('motion',) else set()
            )
            out[r['dir'] + '/' + r['file']] = dict(g=GRADE.get(g), tags={t.strip() for t in tg})
    return out


def load_graded(work, subs, grades):
    """frames of the work subfolders with a record and a grade row: dict(burst, g, tags, rec, key)"""
    out, miss = [], 0
    for sub in subs:
        with open(os.path.join(work, sub, 'records.json'), encoding='utf-8') as f:
            for r in json.load(f):
                gr = grades.get(r['key'])
                if gr is None:
                    miss += 1
                    continue
                if not r.get('rated'):
                    continue
                out.append(dict(burst=f'{sub}#{r["extra"]["burst"]}', g=gr['g'], tags=gr['tags'], rec=r, key=r['key']))
    return out, miss


def score_frames(fr, mod, w):
    return np.array([float(mod.frame_x(x['rec']['feats']) @ w) for x in fr])


def graded_eval(fr, scores, draws, title):
    """markdown rows: within-burst pair agreement (clean frames: graded, no wrongpart / nosubject / motion), AUC, percentile of the off-target frames"""
    clean = np.array([x['g'] is not None and not ({'wrongpart', 'nosubject', 'motion'} & x['tags']) for x in fr])
    bursts = [x['burst'] for x in fr]
    prs = []
    for b in sorted(set(bursts)):
        ix = [i for i in range(len(fr)) if bursts[i] == b and clean[i]]
        for i in ix:
            for j in ix:
                if fr[i]['g'] < fr[j]['g']:
                    prs.append((i, j, b))
    bu = [p[2] for p in prs]
    md = [
        f'### {title}',
        '',
        f'frames {len(fr)} rated, clean graded {int(clean.sum())}, bursts {len(set(bursts))}, within-burst pairs of two grades {len(prs)}',
        '',
    ]
    md += [
        '| score | pairs agree % [burst CI] | diff to mg_rank, pts [burst CI] | pooled AUC sharp vs not [burst CI] |',
        '|---|---|---|---|',
    ]
    base = nearmiss.pair_acc(scores['mg_rank'], prs)
    y = np.array([1 if (x['g'] == 0) else 0 for x in fr])
    ub = sorted(set(bursts))
    bi = np.array([ub.index(b) for b in bursts])
    rng = np.random.default_rng(3)
    dr = [rng.integers(0, len(ub), len(ub)) for _ in range(draws)]
    res = {}
    for k, s in scores.items():
        v = nearmiss.pair_acc(s, prs)
        p = nearmiss.boot_pairs(v, bu, draws=draws)
        d = nearmiss.boot_pairs(v, bu, base, draws) if k != 'mg_rank' else None
        sel = clean & ~np.isnan(s)
        pt = nearmiss.auc(s[sel], y[sel])
        bs = []
        for d_ in dr:
            ix = np.concatenate([np.where(bi == b)[0] for b in d_])
            ix = ix[sel[ix]]
            bs.append(nearmiss.auc(s[ix], y[ix]))
        q = np.nanpercentile(bs, [2.5, 97.5])
        dd = '-' if d is None else f'{100 * d[0]:+.1f} [{100 * d[1]:+.1f}, {100 * d[2]:+.1f}]'
        md.append(
            f'| {k} | {100 * p[0]:.1f} [{100 * p[1]:.1f}, {100 * p[2]:.1f}] (n {p[3]}) | {dd} | {pt:.3f} [{q[0]:.3f}, {q[1]:.3f}] |'
        )
        res[k] = (p[0], None if d is None else d[0], pt)
    md += [
        '',
        'rank percentile inside the burst by each score (0 = judged sharpest, 1 = least; median; top-3 = frames in the 3 best of their burst)',
        '',
    ]
    groups = (
        ('owner-sharp clean', lambda x: x['g'] == 0 and not ({'wrongpart', 'nosubject', 'motion'} & x['tags'])),
        ('wrongpart', lambda x: 'wrongpart' in x['tags']),
        ('nosubject', lambda x: 'nosubject' in x['tags']),
    )
    md += ['| group | n | ' + ' | '.join(scores) + ' |', '|---|---|' + '---|' * len(scores)]
    for gname, sel in groups:
        cells, n = [], 0
        for k, s in scores.items():
            pct, top3, n = [], 0, 0
            for b in ub:
                ix = [i for i in range(len(fr)) if bursts[i] == b and not np.isnan(s[i])]
                order = sorted(ix, key=lambda i: -s[i])
                rk = {i: q for q, i in enumerate(order)}
                for i in ix:
                    if sel(fr[i]):
                        pct.append(rk[i] / max(1, len(ix) - 1))
                        top3 += rk[i] < 3
                        n += 1
            cells.append(f'{np.median(pct) if pct else float("nan"):.2f} / {top3}')
        md.append(f'| {gname} | {n} | ' + ' | '.join(cells) + ' |')
    md.append('')
    return md, res


def les_exposure(frames_feats, bursts, draws=2000):
    """within-burst standardised coefficient of tdf in an OLS of les on [BR, tdf] (BR holds the sharpness, tdf then carries the exposure x contrast); burst bootstrap CI"""
    rows = []
    for f, b in zip(frames_feats, bursts):
        r = frame_row(f)
        if r is None or not np.isfinite(r[9]) or not np.isfinite(r[7]):
            continue
        t = arms.own_terms(f)
        rows.append((b, r[7], r[9], t['tdf']))
    ub = sorted({r[0] for r in rows})
    bi = np.array([ub.index(r[0]) for r in rows])
    V = np.array([r[1:] for r in rows])
    for k in range(len(ub)):  # demean within burst
        V[bi == k] -= V[bi == k].mean(0)

    def coef(sel):
        v = V[sel]
        v = v / (v.std(0) + 1e-12)
        A = v[:, 1:]
        return np.linalg.lstsq(A, v[:, 0], rcond=None)[0]

    pt = coef(np.ones(len(rows), bool))
    rng = np.random.default_rng(5)
    bs = []
    for _ in range(draws):
        d = rng.integers(0, len(ub), len(ub))
        ix = np.concatenate([np.where(bi == b)[0] for b in d])
        bs.append(coef(ix)[1])
    q = np.percentile(bs, [2.5, 97.5])
    return len(rows), len(ub), pt, q


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--collect', action='append', required=True)
    ap.add_argument('--work', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--draws', type=int, default=2000)
    a = ap.parse_args()
    cache = {}
    for p in a.collect:
        with open(p, encoding='utf-8') as f:
            cache.update(json.load(f))
    picks = dict(pairarms.PICKS, R=R_PICKS)
    sets = {n: validate.read_picks(os.path.join(DATA, p), n) for n, p in picks.items()}
    cache = {k: v for k, v in cache.items() if k.split('|')[0] in sets}
    mod = Model(cache)
    rows = pair_rows(sets, cache, mod)
    recs0_all = validate.pair_table(sets, cache)
    validate.assign_scenes(recs0_all)
    scene_of = {r['burst']: r['scene'] for r in recs0_all}
    scenes = [scene_of[r['ck']] for r in rows]
    D, y, om = design(rows, mod)
    nsc = len(set(scenes))
    md = [
        '# One-shot rank refit R0-R3 (throwaway spike tool refit_r.py)',
        '',
        f'MODEL_V {merged.MODEL_V}; pair rows {len(rows)} (sets '
        + ', '.join(f'{s} {sum(1 for r in rows if r["ck"].startswith(s + "|"))}' for s in sets)
        + f'), inferred scenes {nsc}, frames with a row {mod.nframes}',
        f'columns {COLS}; gate tdf >= log10 3 = {GATE:.4f}; share of frames with a Band Ratio: '
        f'{float(np.mean([np.isfinite(m[ok][:, 9]).mean() for m, ok in mod.raw.values() if ok.any()])):.3f} (mean over bursts)',
        '',
    ]
    # R0 check against bandratio's A5b
    import bandratio

    ref5 = bandratio.a5_ref(cache)
    chk = 0.0
    w0 = w_ship()
    for ck, e in list(cache.items())[:40]:
        m, ok = mod.raw[ck]
        for k, f in enumerate(e['feats']):
            if ok[k]:
                chk = max(chk, abs((mod.centre(m[k]) @ w0) - (-bandratio.u_a5(f, ref5, False))))
    md.append(
        f'R0 check: s = x . w_ship equals -u_a5b of bandratio.py up to the constant; spread of the difference over 40 bursts {chk:.3g} (the constant is the reference; this is 0 when both references agree: they use the same frames)'
    )
    models, lam_note = {}, []
    spec = arm_spec()
    for name, (cols, pri) in spec.items():
        per, lams, final, lam, alpha = loso(rows, D, y, om, scenes, cols, pri, mod.sd)
        models[name] = dict(per=per, final=final)
        md.append(
            f'{name}: final lambda {lam:g}, alpha {alpha:.3f}; lambda over the {nsc} leave-one-scene-out fits '
            + ', '.join(f'{l:g}: {sum(1 for v in lams.values() if v == l)}' for l in LAMS)
        )
    md += [
        '',
        '## Final model weights (s = w . x, higher = sharper; the all-rows fit; prior in brackets)',
        '',
        '| column | R0 (shipped) | ' + ' | '.join(spec) + ' |',
        '|---|---|' + '---|' * len(spec),
    ]
    for c, nm in enumerate(COLS):
        cells = [f'{w0[c]:+.4f}'] + [
            f'{models[n]["final"][c]:+.4f} ({spec[n][1][c]:+.4f})' if c in spec[n][0] else '-' for n in spec
        ]
        md.append(f'| {nm} | ' + ' | '.join(cells) + ' |')
    # pair tables
    ck2scene = scene_of

    def wfor(name):
        if name == 'R0':
            return lambda ck: w0
        return lambda ck: models[name]['per'].get(ck2scene.get(ck), models[name]['final'])

    arm_names = ['R0'] + list(spec)
    summ = {}
    rng = np.random.default_rng(1)
    for hc, label in ((('H', 'C', 'P'), 'H, C, P'), (('R',), 'R')):
        ss = {k: sets[k] for k in hc}
        recs0 = validate.pair_table(ss, cache)
        for name in arm_names:
            c1 = scored_cache(cache, mod, wfor(name))
            recs1 = validate.pair_table(ss, c1)
            r1, r0 = matched(recs1, recs0)
            ag1, ag0, n, nf5 = agree_stats(r1, r0)
            fl = pairarms.top5_flips(r1, r0)
            summ[(label, name)] = (ag1, ag0, n, nf5)
            md += ['', f'## {name} on {label} (leave one scene out; the baseline is mg_rank)', '']
            md += validate.compare(recs1, recs0, name, 'mg_rank (runtime)', a.draws, rng)
            md += ['', f'### top-5 flips (baseline top 5, logit_crop order): {len(fl)}', ''] + [
                f'- {p} {w}' for p, w in fl
            ]
    md += [
        '',
        '## Summary, all untied pairs (agreement of each arm and of mg_rank on the same pairs; top-5 flips vs mg_rank)',
        '',
        '| sets | arm | pairs | arm % | mg_rank % | diff pts | top-5 flips |',
        '|---|---|---|---|---|---|---|',
    ]
    for (label, name), (ag1, ag0, n, nf5) in summ.items():
        md.append(f'| {label} | {name} | {n} | {100 * ag1:.2f} | {100 * ag0:.2f} | {100 * (ag1 - ag0):+.2f} | {nf5} |')
    # graded sets
    wfin = {n: models[n]['final'] for n in spec}
    wfin['R0'] = w0
    pairkeys = set()
    for ck, e in cache.items():
        folder = ck.split('|')[1].split('/')[0]
        for n in e['names']:
            pairkeys.add(f'{folder}/{n}')
    sets_g = {}
    for title, subs, gp in (
        ('portrait bursts, eyebox (card-eyebox-bursts-2026-10-21)', ['test_bursts'], 'bandoct'),
        ('portrait bursts, card2 (card2-bursts-2026-10-24)', ['test_c2b101', 'test_c2b102'], 'bandoct'),
        ('bird-in-flight bursts (bif-bursts-2026-10-24)', ['bif'], 'bif'),
    ):
        gr = grade_table(os.path.join(DATA, f'{gp}-grading', 'ratings.csv'))
        fr, miss = load_graded(a.work, subs, gr)
        ov = sum(1 for x in fr if x['key'] in pairkeys)
        sc = {'mg_rank': np.array([np.nan if x['rec'].get('rank') is None else x['rec']['rank'] for x in fr])}
        for nme in arm_names:
            sc[nme] = score_frames(fr, mod, wfin[nme])
        mdg, res = graded_eval(fr, sc, a.draws, title)
        md += [
            '',
            f'## {title}',
            '',
            f'frames in a pair-set crop (fit rows): {ov}; record keys with no grade row: {miss}',
        ] + mdg
        sets_g[title] = (fr, res)
    # N near-miss
    rowsn = [r for r in nearmiss.load(a.work) if r['burst'] != nearmiss.SENS]
    recn = [r['rec'] for r in rowsn]
    yn = np.array([r['y'] for r in rowsn])
    sc = {
        'mg_rank': np.array([np.nan if r.get('rank') is None else r['rank'] for r in recn]),
        'A0 S': np.array([r['score'] for r in recn]),
    }
    for nme in arm_names:
        sc[nme] = (
            score_frames(rowsn, mod, wfin[nme])
            if False
            else np.array([float(mod.frame_x(r['feats']) @ wfin[nme]) for r in recn])
        )
    prn = nearmiss.pair_idx(rowsn)
    bun = [b for _, _, b in prn]
    ovn = sum(1 for r in recn if r['key'] in pairkeys)
    md += [
        '',
        '## N near-miss grades (owner HUMAN grades 2026-10-12; sharp vs slight-or-soft within burst; final model)',
        '',
        f'frames {len(rowsn)}, pairs {len(prn)}, frames also in a pair-set crop (fit rows) {ovn}',
        '',
        '| score | pairs agree % [burst CI] | diff to mg_rank, pts [burst CI] | pooled AUC [burst CI] |',
        '|---|---|---|---|',
    ]
    base = nearmiss.pair_acc(sc['mg_rank'], prn)
    ubn = sorted({r['burst'] for r in rowsn})
    bin_ = np.array([ubn.index(r['burst']) for r in rowsn])
    rg = np.random.default_rng(2)
    drn = [rg.integers(0, len(ubn), len(ubn)) for _ in range(a.draws)]
    for k, s in sc.items():
        v = nearmiss.pair_acc(s, prn)
        p = nearmiss.boot_pairs(v, bun, draws=a.draws)
        d = nearmiss.boot_pairs(v, bun, base, a.draws) if k != 'mg_rank' else None
        sel = ~np.isnan(s)
        pt = nearmiss.auc(s[sel], yn[sel])
        bs = []
        for d_ in drn:
            ix = np.concatenate([np.where(bin_ == b)[0] for b in d_])
            ix = ix[sel[ix]]
            bs.append(nearmiss.auc(s[ix], yn[ix]))
        q = np.nanpercentile(bs, [2.5, 97.5])
        dd = '-' if d is None else f'{100 * d[0]:+.1f} [{100 * d[1]:+.1f}, {100 * d[2]:+.1f}]'
        md.append(
            f'| {k} | {100 * p[0]:.1f} [{100 * p[1]:.1f}, {100 * p[2]:.1f}] (n {p[3]}) | {dd} | {pt:.3f} [{q[0]:.3f}, {q[1]:.3f}] |'
        )
    # diag order rows
    with open(os.path.join(a.work, 'diag', 'records.json'), encoding='utf-8') as f:
        drec = {r['key'].split('/')[-1][4:8]: r for r in json.load(f) if r.get('rated')}
    pairs_d = (('1262', '1261'), ('1969', '1966'), ('0609', '0608'))
    md += [
        '',
        '## diag order rows (acceptance only, never a tuning input; first frame of the row should score higher; final model)',
        '',
        '| score | ' + ' | '.join(f'{x} > {z}' for x, z in pairs_d) + ' |',
        '|---|---|---|---|',
    ]
    for nm in ['mg logit (records)'] + arm_names:
        cells = []
        for x, z in pairs_d:
            if x not in drec or z not in drec:
                cells.append('missing')
                continue
            if nm.startswith('mg'):
                sx, sz = drec[x]['logit'], drec[z]['logit']
            else:
                sx, sz = (float(mod.frame_x(drec[q]['feats']) @ wfin[nm]) for q in (x, z))
            cells.append(f'{"pass" if sx > sz else "tie" if sx == sz else "FAIL"} ({sx:.3f} vs {sz:.3f})')
        md.append(f'| {nm} | ' + ' | '.join(cells) + ' |')
    # les exposure check
    md += [
        '',
        '## les exposure check (within-burst OLS of les on [BR, tdf], standardised; the tdf coefficient is what the exposure x contrast of the box adds to les at the same Band Ratio; burst bootstrap CI)',
        '',
    ]
    ff, bb = [], []
    for ck, e in cache.items():
        for f in e['feats']:
            if f is not None:
                ff.append(f)
                bb.append(ck)
    n, nb, pt, q = les_exposure(ff, bb, a.draws)
    md.append(
        f'- pair-set crop frames: n {n}, bursts {nb}: BR coefficient {pt[0]:+.3f}, tdf coefficient {pt[1]:+.3f} [{q[0]:+.3f}, {q[1]:+.3f}]'
    )
    fr, _ = sets_g['bird-in-flight bursts (bif-bursts-2026-10-24)']
    n, nb, pt, q = les_exposure([x['rec']['feats'] for x in fr], [x['burst'] for x in fr], a.draws)
    md.append(
        f'- bird-in-flight frames: n {n}, bursts {nb}: BR coefficient {pt[0]:+.3f}, tdf coefficient {pt[1]:+.3f} [{q[0]:+.3f}, {q[1]:+.3f}]'
    )
    # adoption rule
    md += [
        '',
        '## Pre-registered adoption rule (magpie): H/C/P all pairs within 1 point of mg_rank; top-5 flips <= 5; BIF pairs >= 80 %; portrait full-burst pairs not below mg_rank by more than 2 points',
        '',
        '| arm | H/C/P diff pts | top-5 flips | BIF pairs % | portrait eyebox diff pts | portrait card2 diff pts | rule: HCP / top-5 / BIF / portrait |',
        '|---|---|---|---|---|---|---|',
    ]
    keys = list(sets_g)
    for nm in arm_names:
        ag1, ag0, n, nf5 = summ[('H, C, P', nm)]
        dh = 100 * (ag1 - ag0)
        e_, c_, b_ = (sets_g[k][1][nm] for k in keys)
        de, dc = 100 * e_[1] if e_[1] is not None else 0.0, 100 * c_[1] if c_[1] is not None else 0.0
        if nm == 'R0':
            de = 100 * (e_[0] - sets_g[keys[0]][1]['mg_rank'][0])
            dc = 100 * (c_[0] - sets_g[keys[1]][1]['mg_rank'][0])
        ok = (dh >= -1.0, nf5 <= 5, 100 * b_[0] >= 80.0, de >= -2.0 and dc >= -2.0)
        md.append(
            f'| {nm} | {dh:+.2f} | {nf5} | {100 * b_[0]:.1f} | {de:+.1f} | {dc:+.1f} | '
            + ' / '.join('yes' if x else 'no' for x in ok)
            + ' |'
        )
    with open(a.out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(md))
    print('\n'.join(md))


if __name__ == '__main__':
    main()
