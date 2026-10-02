#!/usr/bin/env python3
"""Validate af_field.py (run blind) against the screen ground truth of af_bird.py.

usage: python3 analysis-scripts/fieldlib/validate_screen.py VALDIR batch14 batch13 ...
  VALDIR/<batch>/frames.csv   af_field.py output for the batch (run without any screen decoding)
  cr3/<batch>/bird_edgefix_frames.csv (if present) or bird_frames.csv: ground truth

Checks: focus score vs |focus error| (AUC, calibration per batch / aperture /
box kind / file type), ring vs box, frozen box vs af_frozen, head box vs
af_box_rel, bursts vs takeoffs, focus-distance tag lag vs the dot strip,
focus-distance reversals vs strip reversals. Unit caveat: AUCs are over stills,
which are correlated within a takeoff; the per-takeoff numbers are the honest ones.
"""

import os, sys
import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
import field.burst as B


def spearman(a, b):
    a, b = pd.Series(a).rank(), pd.Series(b).rank()
    return a.corr(b)


def auc(pos, neg):
    pos, neg = np.asarray(pos, float), np.asarray(neg, float)
    pos, neg = pos[np.isfinite(pos)], neg[np.isfinite(neg)]
    if not len(pos) or not len(neg):
        return np.nan
    r = pd.Series(np.r_[pos, neg]).rank().values
    return (r[: len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))


def auc_ci(d, score, pos, neg, unit='takeoff', n=400, seed=0):
    """AUC with a cluster bootstrap over takeoffs (stills within a takeoff are correlated)"""
    rng = np.random.default_rng(seed)
    a = auc(d[score][pos], d[score][neg])
    ids = d[unit].dropna().unique()
    if len(ids) < 5:
        return a, np.nan, np.nan
    groups = {k: np.flatnonzero((d[unit] == k).values) for k in ids}
    bs = []
    P, N, S = pos.values, neg.values, d[score].values
    for _ in range(n):
        idx = np.concatenate([groups[k] for k in rng.choice(ids, len(ids))])
        bs.append(auc(S[idx][P[idx]], S[idx][N[idx]]))
    lo, hi = np.nanpercentile(bs, [2.5, 97.5])
    return a, lo, hi


def load(valdir, batches):
    out = []
    for b in batches:
        gt = os.path.join(REPO, 'cr3', b, 'bird_edgefix_frames.csv')
        if not os.path.exists(gt):
            gt = os.path.join(REPO, 'cr3', b, 'bird_frames.csv')
        g = pd.read_csv(gt, low_memory=False)
        f = pd.read_csv(os.path.join(valdir, b, 'frames.csv'), low_memory=False)
        keep = [
            'file',
            'status',
            'takeoff',
            't_ms',
            'scen',
            'af_overlap',
            'af_box_rel',
            'af_frozen',
            'focus_state',
            'focus_err_dof',
            'focus_err_mm',
            'z_head_mm',
            'z_box_mm',
            'z_focus_mm',
            'dof_mm',
            'bird_in',
            'af_mode',
            'fnum',
            'focus_u',
            'screen_turn',
        ]
        g = g[[c for c in keep if c in g.columns]].add_prefix('gt_').rename(columns={'gt_file': 'file'})
        d = f.merge(g, on='file', how='left')
        d['batch'] = b
        d['takeoff'] = b + ':' + d.gt_takeoff.astype(str)
        d['err_box_dof'] = (d.gt_z_focus_mm - d.gt_z_box_mm) / (d.gt_dof_mm / 2)
        out.append(d)
    return pd.concat(out, ignore_index=True)


def section(t):
    print('\n' + '=' * 8 + ' ' + t)


def focus_score(d):
    section('focus score vs ground-truth focus error (box on the bird, single box, strip ok)')
    s = d[
        (d.gt_status == 'ok') & (d.gt_focus_state == 'ok') & (d.af_mode == 'single') & (d.gt_af_overlap >= 0.25)
    ].copy()
    s['aerr'] = s.err_box_dof.abs()
    s['aerr_head'] = s.gt_focus_err_dof.abs()
    s['ftype'] = np.where(s.file.str.upper().str.endswith('.JPG'), 'jpg', 'cr3')
    print(
        f'{len(s)} stills, {s.takeoff.nunique()} takeoffs; GT = error at the box centre (z_focus - z_box) in DOF/2 units; '
        f'in focus |err| <= 1, out |err| > 2'
    )
    rows = []
    for key, g in (
        [('ALL', s)]
        + list(s.groupby('batch'))
        + [(f'f/{k}', v) for k, v in s.groupby('fnum')]
        + [(f'box {k}', v) for k, v in s.groupby('box_kind')]
        + [(f'type {k}', v) for k, v in s.groupby('ftype')]
    ):
        pos, neg = g.aerr <= 1, g.aerr > 2
        a, lo, hi = auc_ci(g, 'es_rel', pos, neg)
        rows.append(
            dict(
                group=key,
                stills=len(g),
                takeoffs=g.takeoff.nunique(),
                n_in=int(pos.sum()),
                n_out=int(neg.sum()),
                auc_es_rel=a,
                ci=f'[{lo:.2f}, {hi:.2f}]',
                auc_es_abs=auc(g.es[pos], g.es[neg]),
                auc_lapn=auc(g.box_lapn[pos], g.box_lapn[neg]),
                auc_head_gt=auc(g.es_rel[g.aerr_head <= 1], g.es_rel[g.aerr_head > 2]),
                sens=float((g.es_rel[pos] >= B.SHARP).mean()),
                spec=float((g.es_rel[neg] < B.SHARP).mean()),
            )
        )
    t = pd.DataFrame(rows)
    with pd.option_context('display.width', 250, 'display.max_columns', 30):
        print(t.round(3).to_string(index=False))
    print(
        f'sens = share of in-focus stills judged sharp (es_rel >= {B.SHARP}); spec = share of |err| > 2 stills judged not sharp'
    )
    section('calibration: es_rel and verdict by |focus error| (DOF/2 units at the box)')
    s['bin'] = pd.cut(s.aerr, [0, 0.5, 1, 1.5, 2, 3, 5, 100])
    cal = s.groupby(['ftype', 'bin'], observed=True).agg(
        stills=('es_rel', 'size'),
        es_rel_med=('es_rel', 'median'),
        es_rel_q25=('es_rel', lambda v: v.quantile(0.25)),
        es_rel_q75=('es_rel', lambda v: v.quantile(0.75)),
        es_med=('es', 'median'),
        judged_sharp=('verdict', lambda v: (v == 'sharp').mean()),
        soft=('verdict', lambda v: (v == 'soft').mean()),
        motion=('verdict', lambda v: (v == 'motion').mean()),
        bg=('verdict', lambda v: (v == 'bg').mean()),
    )
    print(cal.round(3).to_string())
    section('per takeoff: tool share judged sharp vs ground-truth share in focus (takeoffs with >= 8 stills)')
    s2 = s.groupby('takeoff').filter(lambda g: len(g) >= 8)
    per = s2.groupby('takeoff').agg(
        gt_in=('aerr', lambda v: (v <= 1).mean()),
        tool=('verdict', lambda v: (v == 'sharp').mean()),
        batch=('batch', 'first'),
    )
    print(
        f'{len(per)} takeoffs: Pearson r = {per.gt_in.corr(per.tool):.3f}, Spearman = {spearman(per.gt_in.values, per.tool.values):.3f}, '
        f'median |tool - gt| = {np.median(np.abs(per.tool - per.gt_in)):.3f}, mean tool - gt = {np.mean(per.tool - per.gt_in):+.3f}'
    )
    for b, g in per.groupby('batch'):
        print(
            f'  {b}: {len(g)} takeoffs r = {g.gt_in.corr(g.tool):.2f}, mean tool - gt {np.mean(g.tool - g.gt_in):+.3f}'
        )
    return s


def ring(d, s):
    section(
        'ring vs box: can the ring tell "focus off the subject"? (screen = flat plane: ring and box at similar depth)'
    )
    pos, neg = s.aerr <= 1, s.aerr > 2
    print(
        f'bg_ratio (ring es / box es): median in focus {s.bg_ratio[pos].median():.2f}, out {s.bg_ratio[neg].median():.2f}; '
        f'AUC(out > in) {auc(s.bg_ratio[neg], s.bg_ratio[pos]):.3f}'
    )
    print(
        f'ring_rel: median in focus {s.ring_rel[pos].median():.2f}, out {s.ring_rel[neg].median():.2f}; '
        f'"bg" verdict rate in focus {(s.verdict[pos] == "bg").mean():.3f}, out {(s.verdict[neg] == "bg").mean():.3f}'
    )
    # directional test on the turned screen: focus behind the box = the far side of the ring is sharper
    o = d[(d.gt_status == 'ok') & (d.af_mode == 'single') & (d.gt_af_overlap < 0.25) & (d.gt_bird_in == 1)]
    print(
        f'box off the bird (overlap < 0.25, single, bird on screen): {len(o)} stills, tool verdicts {o.verdict.value_counts(normalize=True).round(2).to_dict()}'
    )


def frozen(d):
    section('frozen box: tool vs af_bird af_frozen (single-box stills with ground truth)')
    s = d[(d.gt_status == 'ok') & (d.af_mode == 'single')].copy()
    gtf = s.gt_af_frozen.fillna(0) == 1
    for name, pred in (('tool frozen', s.frozen == 1), ('naive: box identical to previous', s.box_same == 1)):
        tp, fp, fn = int((pred & gtf).sum()), int((pred & ~gtf).sum()), int((~pred & gtf).sum())
        print(
            f'{name:34s} TP {tp:5d} FP {fp:5d} FN {fn:5d}  precision {tp / max(tp + fp, 1):.3f} recall {tp / max(tp + fn, 1):.3f}'
        )
    # per takeoff: freeze onset
    tk = s.groupby('takeoff').agg(
        g_=('gt_af_frozen', lambda v: (v.fillna(0) == 1).any()), t_=('frozen', lambda v: (v == 1).any())
    )
    print(
        f'takeoffs with a freeze: GT {int(tk.g_.sum())}, tool {int(tk.t_.sum())}, both {int((tk.g_ & tk.t_).sum())} '
        f'of {len(tk)} takeoffs'
    )
    fp = s[(s.frozen == 1) & ~gtf]
    print(
        'false positives by GT context: t_ms<90 (perched/crouch) %d, bird off screen %d, other %d'
        % ((fp.gt_t_ms < 90).sum(), (fp.gt_bird_in != 1).sum(), ((fp.gt_t_ms >= 90) & (fp.gt_bird_in == 1)).sum())
    )


def box_kind(d):
    section('head/eye box (tool: square) vs af_box_rel < 0.8 (box on bird)')
    s = d[(d.gt_status == 'ok') & (d.af_mode == 'single') & d.gt_af_box_rel.notna() & (d.gt_af_overlap >= 0.25)]
    gt = s.gt_af_box_rel < 0.8
    pr = s.box_kind == 'head'
    print(
        f'{len(s)} stills: accuracy {(gt == pr).mean():.3f}; head recall {pr[gt].mean():.3f}, body recall {(~pr)[~gt].mean():.3f}'
    )
    for b, g in s.groupby('batch'):
        print(f'  {b}: acc {((g.gt_af_box_rel < 0.8) == (g.box_kind == "head")).mean():.3f}  n {len(g)}')
    fl = d[d.af_mode == 'single'].groupby('burst' if 'burst' in d else 'takeoff')
    rate = (
        d[(d.gt_status == 'ok') & (d.gt_t_ms > 0)]
        .groupby('takeoff')
        .agg(fl=('kind_flip', 'sum'), dur=('gt_t_ms', lambda v: v.max() - v.min()))
    )
    rate = rate[rate.dur > 300]
    print(
        f'head<->body flips per s in flight (t > 0, takeoffs > 300 ms): median {np.median(rate.fl / rate.dur * 1000):.1f}'
    )


def bursts(d):
    section('bursts (time gaps) vs takeoffs')
    s = d[d.gt_status == 'ok']
    per_tk = s.groupby('takeoff').apply(lambda g: g.batch.iloc[0] + str(sorted(g.burst.unique())), include_groups=False)
    nb = s.groupby('takeoff').burst.nunique()
    nt = s.groupby(['batch', 'burst']).takeoff.nunique()
    print(f'takeoffs {len(nb)}: in 1 burst {int((nb == 1).sum())}, split over >1 bursts {int((nb > 1).sum())}')
    print(
        f'bursts {len(nt)}: 1 takeoff {int((nt == 1).sum())}, >1 takeoffs {int((nt > 1).sum())} (median {nt.median():.0f}, max {nt.max()})'
    )


def fd_lag(d):
    section('focus-distance tag lag vs the dot strip (z_focus_mm): correlation of tag[k stills later] with the image')
    s = d.sort_values(['batch', 'ts']).copy()
    s['ftype'] = np.where(s.file.str.upper().str.endswith('.JPG'), 'jpg', 'cr3')
    res = []
    for (b, ft), g in s.groupby(['batch', 'ftype']):
        for tag in ('fd_mm', 'fd_lo'):
            x = pd.to_numeric(g[tag], errors='coerce')
            best = []
            for k in (-1, 0, 1, 2, 2.5, 3, 4):
                lo, f = int(np.floor(k)), k - np.floor(k)
                sh = x.groupby(g.burst).shift(-lo)
                if f:
                    sh = (1 - f) * sh + f * x.groupby(g.burst).shift(-lo - 1)
                m = np.isfinite(sh) & np.isfinite(g.gt_z_focus_mm) & (g.gt_focus_state == 'ok')
                if m.sum() < 50:
                    continue
                # within-takeoff change: remove per-takeoff means so the session distance does not dominate
                zz = g.gt_z_focus_mm[m] - g.gt_z_focus_mm[m].groupby(g.takeoff[m]).transform('mean')
                ss = sh[m] - sh[m].groupby(g.takeoff[m]).transform('mean')
                best.append((k, float(np.corrcoef(zz, ss)[0, 1]), int(m.sum())))
            if best:
                kb = max(best, key=lambda t: t[1])
                res.append(
                    dict(batch=b, type=ft, tag=tag, best_lag=kb[0], r_best=kb[1], **{f'r{k}': r for k, r, _ in best})
                )
    t = pd.DataFrame(res)
    print(t.round(3).to_string(index=False))
    return t


def reversals(d):
    section('focus-distance reversals (tool fd_rev on fd_img) vs reversals of the strip focus (z_focus_mm)')
    s = d[(d.gt_status == 'ok')].sort_values(['batch', 'ts']).copy()
    import field.burst as B

    out = []
    for tk, g in s.groupby('takeoff'):
        z = g.gt_z_focus_mm.where(g.gt_focus_state == 'ok')
        dof = g.gt_dof_mm.median()
        if z.notna().sum() < 6 or not np.isfinite(dof):
            continue
        x = z.dropna().values
        ext, direction = [0], 0
        for k in range(1, len(x)):
            step = x[k] - x[ext[-1]]
            if direction == 0:
                if abs(step) >= B.REV_NOISE * dof:
                    direction = np.sign(step)
                    ext.append(k)
                continue
            if np.sign(step) == direction:
                ext[-1] = k
            elif abs(step) >= B.REV_NOISE * dof:
                direction = -direction
                ext.append(k)
        n_gt = sum(
            1
            for j in range(1, len(ext) - 1)
            if abs(x[ext[j]] - x[ext[j - 1]]) >= B.REV_DOF * dof and abs(x[ext[j + 1]] - x[ext[j]]) >= B.REV_DOF * dof
        )
        out.append(dict(takeoff=tk, n_gt=n_gt, n_tool=int(g.fd_rev.sum()), n=len(g), batch=g.batch.iloc[0]))
    t = pd.DataFrame(out)
    if not len(t):
        return
    print(
        f'{len(t)} takeoffs: reversals per takeoff GT mean {t.n_gt.mean():.2f}, tool {t.n_tool.mean():.2f}; '
        f'Spearman {spearman(t.n_gt.values, t.n_tool.values):.3f}; takeoffs with any: GT {int((t.n_gt > 0).sum())}, tool {int((t.n_tool > 0).sum())}, '
        f'both {int(((t.n_gt > 0) & (t.n_tool > 0)).sum())}'
    )
    for b, g in t.groupby('batch'):
        print(
            f'  {b}: GT {g.n_gt.mean():.2f} tool {g.n_tool.mean():.2f} per takeoff, Spearman {spearman(g.n_gt.values, g.n_tool.values):.2f}'
        )


if __name__ == '__main__':
    sys.path.insert(0, REPO)
    valdir, batches = sys.argv[1], sys.argv[2:]
    d = load(valdir, batches)
    s = focus_score(d)
    ring(d, s)
    frozen(d)
    box_kind(d)
    bursts(d)
    fd_lag(d)
    reversals(d)
