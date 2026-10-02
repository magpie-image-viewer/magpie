#!/usr/bin/env python3
# THROWAWAY spike (stack-eval): prototype code, not part of the runtime.
"""Score evaluation on focus stacks against AGENT LABELS from the RAW band-pass curve (not human ratings).

Reads the per-frame CSV of score_stacks.py (scores) and the curve CSV of rawcurve.py (band-pass energy e per
frame) and writes tables, a markdown summary and one curve plot per stack. It imports nothing from the runtime,
so rerun it on a new scores CSV (for example from a newer merged model) with the same command.

Agent label of a frame: c = (e - min) / (max - min) along its stack; sharp when c >= --thr (default 0.7;
sensitivity at 0.5 and 0.85). Scores: mg_p (Fusion Score, main or J5 as the runtime picks), j5_p (J5 for every
frame), dc_p (Detail Contrast, the library p), fa2_p (Absolute Focus fa2 box model), es (burst edge steepness)
and three deliberately weak scores: idx (frame number), fa_sn (JPEG noise sigma), rnd (random, seed 1).
Missing score policy 'low' (primary): a frame without a score ranks below every scored frame (the runtime
gives it no band, noedge or nodata); 'drop': only frames with a score.

Metrics per stack: AUC (Mann-Whitney, ties 0.5), Spearman vs the curve e, peak error (|argmax score - argmax
curve|, ties first, missing lowest), band counts of mg_p. Pooled: mean over stacks with a stack-level bootstrap
95 % CI (2000 resamples, seed 1), paired differences mg_p - X per stack.

usage: eval_stacks.py --scored frames_scored.csv --curves curves.csv --out DIR [--thr 0.7]
"""

import argparse, os
import numpy as np
import pandas as pd

SCORES = ('mg_p', 'j5_p', 'dc_p', 'fa2_p', 'es')
WEAK = ('idx', 'fa_sn', 'rnd')
ISO_BANDS = (('ISO<1600', 0, 1600), ('ISO 1600-5000', 1600, 6400), ('ISO>=6400', 6400, 1e9))
N_BOOT = 2000


def auc(s, y):
    """Mann-Whitney AUC of score s for boolean labels y; NaN when a class is empty"""
    s, y = np.asarray(s, float), np.asarray(y, bool)
    if y.all() or (~y).all():
        return np.nan
    r = pd.Series(s).rank(method='average').to_numpy()
    n1, n0 = y.sum(), (~y).sum()
    return float((r[y].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def spearman(a, b):
    ra, rb = pd.Series(a).rank().to_numpy(), pd.Series(b).rank().to_numpy()
    if ra.std() == 0 or rb.std() == 0:
        return np.nan
    return float(np.corrcoef(ra, rb)[0, 1])


def fill_low(s):
    """missing -> below every finite value"""
    s = np.asarray(s, float)
    f = np.isfinite(s)
    return np.where(f, s, (s[f].min() - 1.0) if f.any() else 0.0)


def boot_mean(v, rng):
    """mean of v (NaN dropped) and its stack-level bootstrap 95 % CI"""
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    if len(v) == 0:
        return np.nan, np.nan, np.nan, 0
    if len(v) == 1:
        return float(v[0]), np.nan, np.nan, 1
    m = rng.choice(v, (N_BOOT, len(v))).mean(1)
    return float(v.mean()), float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5)), len(v)


def fmt(t):
    m, lo, hi, n = t
    if n == 0:
        return 'n/a'
    return f'{m:.3f} [{lo:.3f}, {hi:.3f}] (k={n})' if np.isfinite(lo) else f'{m:.3f} (k={n}, no CI)'


def stack_metrics(g, thr, policy, rng):
    """metric dict of one stack g (rows sorted by idx, columns of scores and curve)"""
    e = g['e'].to_numpy(float)
    c = (e - e.min()) / max(e.max() - e.min(), 1e-300)
    y = c >= thr
    out = dict(n=len(g), n_sharp=int(y.sum()), peak_curve=int(np.argmax(e)))
    cols = {k: g[k].to_numpy(float) for k in SCORES + ('fa_sn',)}
    cols['idx'] = g['idx'].to_numpy(float)
    cols['rnd'] = rng.random(len(g))
    for k, v in cols.items():
        fin = np.isfinite(v)
        out['cov_' + k] = float(fin.mean())
        if policy == 'low':
            vv, yy, ee = fill_low(v), y, e
        else:
            vv, yy, ee = v[fin], y[fin], e[fin]
        out['auc_' + k] = auc(vv, yy) if len(vv) else np.nan
        if k in SCORES:
            out['rho_' + k] = spearman(vv, ee) if len(vv) > 2 else np.nan
            out['peak_err_' + k] = abs(int(np.argmax(fill_low(v))) - out['peak_curve']) if fin.any() else np.nan
    mg = g['mg_p'].to_numpy(float)
    out['sharp_ge90'] = int((y & (mg >= 0.9)).sum())
    out['sharp_70_90'] = int((y & (mg >= 0.7) & (mg < 0.9)).sum())
    out['sharp_lt70'] = int((y & (mg < 0.7)).sum())
    out['sharp_nop'] = int((y & ~np.isfinite(mg)).sum())
    out['soft_ge70'] = int((~y & (mg >= 0.7)).sum())
    mm = g['mg_model'].fillna('')
    out['n_main'], out['n_j5'] = int((mm == 'main').sum()), int((mm == 'J5').sum())
    out['mix'] = (
        'all J5'
        if out['n_main'] == 0 and out['n_j5'] > 0
        else 'main'
        if out['n_j5'] == 0 and out['n_main'] > 0
        else 'mixed'
        if out['n_main'] and out['n_j5']
        else 'none'
    )
    # AUC of mg_p restricted to the frames of one model (circularity split); only scored frames
    for m in ('main', 'J5'):
        sel = (mm == m).to_numpy()
        out['auc_mg_' + m] = auc(mg[sel], y[sel]) if sel.any() else np.nan
    out['iso'], out['fnum'], out['fl'] = g['iso'].iloc[0], g['fnum'].iloc[0], g['fl'].iloc[0]
    out['box_moves'] = int(g['box'].nunique() > 1)
    out['first'], out['last'] = g['file'].iloc[0], g['file'].iloc[-1]
    return out


def groups_of(T):
    """name -> boolean mask over the stack table T (excluded stack 1 of canon_0929 is in no pooled group)"""
    ok = ~T['excluded']
    G = {
        'all (excluding canon_0929 stack 1)': ok,
        'Olympus': (T['set'] == 'olympus').to_numpy(),
        'Canon new stacks': (T['set'] == 'canon_new').to_numpy(),
        'Canon stack0929 (2-8)': ((T['set'] == 'canon_0929') & ok).to_numpy(),
    }
    for name, lo, hi in ISO_BANDS:
        G[name] = (ok & (T['iso'] >= lo) & (T['iso'] < hi)).to_numpy()
    G['stacks all J5'] = (ok & (T['mix'] == 'all J5')).to_numpy()
    G['stacks all main'] = (ok & (T['mix'] == 'main')).to_numpy()
    G['stacks mixed'] = (ok & (T['mix'] == 'mixed')).to_numpy()
    return G


def pooled_lines(T, title):
    rng = np.random.default_rng(1)
    L = [f'### {title}', '']
    G = groups_of(T)
    L += ['Mean within-stack AUC, bootstrap over stacks (k = stacks with both classes):', '']
    for name, m in G.items():
        L.append(f'- {name} ({int(m.sum())} stacks, {int(T.loc[m, "n"].sum())} frames)')
        for k in SCORES + WEAK:
            L.append(f'  - {k}: {fmt(boot_mean(T.loc[m, "auc_" + k], rng))}')
    L += ['', 'Paired differences of the per-stack AUC (mg_p minus X, same stacks, same rows):', '']
    for name, m in G.items():
        parts = []
        for k in ('fa2_p', 'j5_p', 'dc_p', 'es'):
            parts.append(f'mg-{k} {fmt(boot_mean(T.loc[m, "auc_mg_p"] - T.loc[m, "auc_" + k], rng))}')
        L.append(f'- {name}: ' + '; '.join(parts))
    L += ['', 'AUC of mg_p on the frames of one model only (mean over stacks with both classes):', '']
    for name, m in G.items():
        L.append(
            f'- {name}: main rows {fmt(boot_mean(T.loc[m, "auc_mg_main"], rng))}; J5 rows {fmt(boot_mean(T.loc[m, "auc_mg_J5"], rng))}'
        )
    return L


def plot_stack(g, m, path, thr):
    import matplotlib

    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    e = g['e'].to_numpy(float)
    c = (e - e.min()) / max(e.max() - e.min(), 1e-300)
    x = g['idx'].to_numpy()
    fig, ax = plt.subplots(figsize=(9, 3.6))
    ax.plot(x, c, 'k-o', ms=3, lw=1.6, label='RAW band-pass curve (normalised c)')
    ax.plot(x, g['mg_p'], 's-', ms=3, lw=1, color='#d95f02', label='mg_p (Fusion Score)')
    ax.plot(x, g['fa2_p'], '^-', ms=3, lw=1, color='#1b9e77', label='fa2_p (Absolute Focus)')
    ax.plot(x, g['dc_p'], 'v-', ms=3, lw=1, color='#7570b3', label='dc_p (Detail Contrast)')
    ax.axhline(thr, color='grey', ls=':', lw=1)
    ax.set_ylim(-0.03, 1.05)
    ax.set_xlabel('frame in stack')
    ax.set_ylabel('c and P(sharp)')
    ax.set_title(
        f"{m['set']} stack {m['stack']}: n={m['n']} ISO {m['iso']:.0f} f/{m['fnum']} {m['fl']:.0f} mm; "
        f"agent labels (RAW band-pass curve), sharp = c >= {thr}",
        fontsize=8,
    )
    ax.legend(fontsize=7, loc='upper right')
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scored', required=True)
    ap.add_argument('--curves', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--thr', type=float, default=0.7)
    a = ap.parse_args()
    os.makedirs(os.path.join(a.out, 'plots'), exist_ok=True)
    S = pd.read_csv(a.scored)
    C = pd.read_csv(a.curves)[['set', 'stack', 'file', 'e']]
    D = S.merge(C, on=['set', 'stack', 'file'], how='inner').sort_values(['set', 'stack', 'idx'])
    lines = ['# Stack evaluation against agent labels (RAW band-pass curve), not human ratings', '']
    tables = {}
    for thr in sorted({a.thr, 0.5, 0.85}):
        for policy in ('low', 'drop'):
            rng = np.random.default_rng(1)
            rows = []
            for (s, k), g in D.groupby(['set', 'stack']):
                m = stack_metrics(g, thr, policy, rng)
                m.update({'set': s, 'stack': k, 'excluded': s == 'canon_0929' and k == 1})
                rows.append(m)
            T = pd.DataFrame(rows)
            tables[(thr, policy)] = T
            T.to_csv(os.path.join(a.out, f'stacks_thr{thr}_{policy}.csv'), index=False)
            if thr == a.thr and policy == 'low':
                for (s, k), g in D.groupby(['set', 'stack']):
                    plot_stack(
                        g,
                        T[(T['set'] == s) & (T['stack'] == k)].iloc[0],
                        os.path.join(a.out, 'plots', f'{s}_{k}.png'),
                        thr,
                    )
            lines += pooled_lines(
                T, f'threshold c >= {thr}, missing score = {"lowest" if policy == "low" else "dropped"}'
            ) + ['']
    T = tables[(a.thr, 'low')]
    cols = [
        'set',
        'stack',
        'first',
        'last',
        'n',
        'iso',
        'fnum',
        'fl',
        'mix',
        'n_main',
        'n_j5',
        'n_sharp',
        'box_moves',
        'peak_curve',
    ]
    lines += [f'## Per stack (threshold {a.thr}, missing lowest)', '', T[cols].to_string(index=False), '']
    for blk in (
        ['cov_mg_p', 'cov_fa2_p', 'cov_es'],
        ['auc_' + k for k in SCORES + WEAK],
        ['rho_' + k for k in SCORES],
        ['peak_err_' + k for k in SCORES],
        ['sharp_ge90', 'sharp_70_90', 'sharp_lt70', 'sharp_nop', 'soft_ge70', 'auc_mg_main', 'auc_mg_J5'],
    ):
        lines += [T[['set', 'stack'] + blk].round(3).to_string(index=False), '']
    open(os.path.join(a.out, 'eval.md'), 'w').write('\n'.join(lines))
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
