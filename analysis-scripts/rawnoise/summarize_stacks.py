import os

# THROWAWAY: test C tables from eval_stacks.py. AGENT PROXY labels (JPEG band-pass energy in the AF box), not human ratings.
import json
import sys

import numpy as np

RN = os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'rawnoise')  # scratch area of this spike

d = json.load(open(sys.argv[1] if len(sys.argv) > 1 else RN + '/v2/stacks.json'))
rows = d['rows']
rng = np.random.default_rng(0)


def sp(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 4 or np.ptp(x[ok]) == 0 or np.ptp(y[ok]) == 0:
        return np.nan
    return float(np.corrcoef(x[ok].argsort().argsort(), y[ok].argsort().argsort())[0, 1])


def fv(r, k):
    if k == 'neg_sigma':
        s = r['raw_sigma_state']
        return -r['raw_sigma'] if s == 'measured' else (-r['raw_sigma_lo'] if s == 'lowerbound' else np.nan)
    return r[k]


FE = ['lum_r2post', 'lum_z2_log10', 'r2post_v2', 'raw_tr2', 'neg_sigma']
stacks = sorted({r['stack'] for r in rows})
S = {s: sorted([r for r in rows if r['stack'] == s], key=lambda r: r['file']) for s in stacks}
print('stacks:', [(s, len(S[s]), S[s][0]['iso']) for s in stacks])
print(
    '# per-stack Spearman(feature, proxy) and peak error in frames (|argmax feature - argmax proxy|; NaN filled with the stack minimum)'
)
tab = {k: [] for k in FE}
err = {k: [] for k in FE}
for s in stacks:
    rs = S[s]
    if len(rs) < 8:
        continue
    px = [r['proxy'] for r in rs]
    ip = int(np.argmax(px))
    line = []
    for k in FE:
        v = np.array([fv(r, k) for r in rs], float)
        cov = np.isfinite(v).mean()
        vv = np.where(np.isfinite(v), v, np.nanmin(v) if np.isfinite(v).any() else 0)
        c = sp(v, px)
        e = abs(int(np.argmax(vv)) - ip)
        tab[k].append(c)
        err[k].append(e)
        line.append('%s rho %.2f err %d cov %.2f' % (k, c, e, cov))
    print('stack %d n=%d ISO %d proxy peak at %d | %s' % (s, len(rs), rs[0]['iso'], ip, ' | '.join(line)))
print('# mean over stacks with n >= 8 (stack-level bootstrap 95 % CI), stack 1 included; stacks:', len(tab[FE[0]]))
for k in FE:
    c = np.array(tab[k], float)
    e = np.array(err[k], float)
    b = [np.nanmean(c[rng.integers(0, len(c), len(c))]) for _ in range(400)]
    be = [np.median(e[rng.integers(0, len(e), len(e))]) for _ in range(400)]
    print(
        '%-14s mean rho %.2f [%.2f, %.2f]   median peak error %.1f frames [%.1f, %.1f]'
        % (
            k,
            np.nanmean(c),
            np.nanpercentile(b, 2.5),
            np.nanpercentile(b, 97.5),
            np.median(e),
            np.percentile(be, 2.5),
            np.percentile(be, 97.5),
        )
    )
st = {}
for r in rows:
    st[r['state']] = st.get(r['state'], 0) + 1
print('v2 states over all frames:', st)
