import os

# THROWAWAY: tables for tests A (white-noise null) and B (synthetic ladder) from eval_synth.py output. Synthetic data, no human labels.
import glob
import json
import sys

import numpy as np

RN = os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'rawnoise')  # scratch area of this spike

D = sys.argv[1] if len(sys.argv) > 1 else RN + '/v2'
rows = []
for f in sorted(glob.glob(D + '/synth_*.json')):
    rows += json.load(open(f))
rng = np.random.default_rng(0)
FEATS = ['lum_r2post', 'lum_z2_log10', 'r2post_v2', 'raw_tr2', 'neg_sigma']


def feat(r, k):
    if k == 'neg_sigma':
        s = r['raw_sigma_state']
        return -r['raw_sigma'] if s == 'measured' else (-r['raw_sigma_lo'] if s == 'lowerbound' else np.nan)
    return r[k] if r[k] is not None else np.nan


def called(r):
    return dict(
        v1=r['lum_r2post'] > -0.93,
        v2=(r['state'] == 'detail' and r['r2post_v2'] > -0.93),
        sig=(r['raw_sigma_state'] == 'measured' and r['raw_sigma'] <= 0.75),
    )


def auc(p, n):
    """P(positive > negative), ties half; median-filled NaN by caller"""
    p, n = np.asarray(p), np.asarray(n)
    if len(p) == 0 or len(n) == 0:
        return np.nan
    allv = np.concatenate([p, n])
    rk = allv.argsort().argsort() + 1.0
    # ties: average ranks
    u, inv, cnt = np.unique(allv, return_inverse=True, return_counts=True)
    cs = np.cumsum(cnt)
    avg = (cs - (cnt - 1) / 2.0)[inv]
    return (avg[: len(p)].sum() - len(p) * (len(p) + 1) / 2) / (len(p) * len(n))


def spearman(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 3:
        return np.nan
    rx, ry = x[ok].argsort().argsort(), y[ok].argsort().argsort()
    return float(np.corrcoef(rx, ry)[0, 1])


def boot(vals_by_scene, fn, n=300):
    """scene-level bootstrap 95 % CI of fn(list of per-scene row lists)"""
    sc = list(vals_by_scene)
    est = fn(sc)
    b = [fn([sc[i] for i in rng.integers(0, len(sc), len(sc))]) for _ in range(n)]
    return est, np.nanpercentile(b, 2.5), np.nanpercentile(b, 97.5)


def fmt(t):
    return '%.2f [%.2f, %.2f]' % t


print('# Test A: white-noise windows (flat mean 2500 DN), synthetic, no labels')
print(
    'share called sharp (v1: lum_r2post > -0.93; v2: detail and r2post_v2 > -0.93; sigma: measured and <= 0.75 px); n per cell; sd of z_B2'
)
for pat in (False, True):
    for iso in sorted({r['iso'] for r in rows}):
        for n in (240, 512):
            s = [r for r in rows if r['test'] == 'A' and r['iso'] == iso and r['n'] == n and r['pattern'] == pat]
            if not s:
                continue
            c = [called(r) for r in s]
            st = {k: sum(r['state'] == k for r in s) for k in ('detail', 'lowsnr', 'nodetail')}
            print(
                'pattern=%d ISO %5d n=%d rows=%d: v1 %.3f v2 %.3f sigma %.3f | states %s | sd z_B2 v2 %.2f v1 %.2f | sd z_REF v2 %.2f'
                % (
                    pat,
                    iso,
                    n,
                    len(s),
                    np.mean([x['v1'] for x in c]),
                    np.mean([x['v2'] for x in c]),
                    np.mean([x['sig'] for x in c]),
                    st,
                    np.std([r['z_B2'] for r in s]),
                    np.std([r['v1_z_B2'] for r in s]),
                    np.std([r['z_REF'] for r in s]),
                )
            )

print()
print(
    '# Test B: synthetic blur ladder (agent-made scenes, synthetic noise), AUC sharp (sigma <= 0.5) vs soft (>= 1.5), scene bootstrap 95 % CI'
)
for pat in (False, True):
    for iso in sorted({r['iso'] for r in rows}):
        for n in (None,):
            s = [r for r in rows if r['test'] == 'B' and r['iso'] == iso and r['pattern'] == pat]
            if not s:
                continue
            scs = sorted({r['scene'] for r in s})
            bys = {sc: [r for r in s if r['scene'] == sc] for sc in scs}
            line = []
            for k in FEATS:
                allv = np.array([feat(r, k) for r in s], float)
                med = np.nanmedian(allv) if np.isfinite(allv).any() else 0
                cov = float(np.isfinite(allv).mean())

                def fn(sc_list, k=k, med=med):
                    p, q = [], []
                    for rs in sc_list:
                        for r in rs:
                            v = feat(r, k)
                            v = med if not np.isfinite(v) else v
                            if r['sigma'] <= 0.5:
                                p.append(v)
                            elif r['sigma'] >= 1.5:
                                q.append(v)
                    return auc(p, q)

                line.append('%s %s cov %.2f' % (k, fmt(boot([bys[x] for x in scs], fn)), cov))
            print('pattern=%d ISO %5d rows=%d scenes=%d' % (pat, iso, len(s), len(scs)))
            for l in line:
                print('   ', l)
            sp = []
            for k in FEATS:
                sp.append('%s %.2f' % (k, spearman([r['sigma'] for r in s], [feat(r, k) for r in s])))
            print('    Spearman(true sigma, feature):', ', '.join(sp))
            soft = [r for r in s if r['sigma'] >= 1.5]
            sharp = [r for r in s if r['sigma'] <= 0.5]
            cs = [called(r) for r in soft]
            ch = [called(r) for r in sharp]
            print(
                '    soft windows called sharp: v1 %.3f v2 %.3f sigma %.3f | sharp windows called sharp: v1 %.3f v2 %.3f sigma %.3f'
                % (
                    np.mean([x['v1'] for x in cs]),
                    np.mean([x['v2'] for x in cs]),
                    np.mean([x['sig'] for x in cs]),
                    np.mean([x['v1'] for x in ch]),
                    np.mean([x['v2'] for x in ch]),
                    np.mean([x['sig'] for x in ch]),
                )
            )
