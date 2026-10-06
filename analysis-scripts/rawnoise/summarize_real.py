import os

# THROWAWAY: tables from eval_park.py (test A real windows, pooling, cost F) and eval_bodies.py (test D). No human labels.
import json
import sys

import numpy as np

RN = os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'rawnoise')  # scratch area of this spike

D = RN + '/v2'
P = json.load(open(D + '/park.json'))['rows']
sharp1 = lambda r: r['lum_r2post'] > -0.93  # noqa: E731
sharp2 = lambda r: r['state'] == 'detail' and r['r2post_v2'] > -0.93  # noqa: E731
sharps = lambda r: r['raw_sigma_state'] == 'measured' and r['raw_sigma'] <= 0.75  # noqa: E731

print('# Test A, real windows (R5 Mark II park1, ISO >= 1600; pooled a per (model, ISO, shutter, bits))')
for kind in ('strip', 'flat'):
    s = [r for r in P if r['kind'] == kind]
    print(
        '%s windows: n=%d  called sharp: v1 %d (%.3f)  v2 %d (%.3f)  sigma %d (%.3f)  | sd z_B2 v2 %.2f, v1 %.2f | sd z_REF v2 %.2f | states %s'
        % (
            kind,
            len(s),
            sum(map(sharp1, s)),
            np.mean(list(map(sharp1, s))),
            sum(map(sharp2, s)),
            np.mean(list(map(sharp2, s))),
            sum(map(sharps, s)),
            np.mean(list(map(sharps, s))),
            np.std([r['z_B2'] for r in s]),
            np.std([r['v1_z_B2'] for r in s]),
            np.std([r['z_REF'] for r in s]),
            {k: sum(r['state'] == k for r in s) for k in ('detail', 'lowsnr', 'nodetail')},
        )
    )
fl = [r for r in P if r['kind'] == 'flat']
ff = [r for r in fl if r['rawflat'] < 0.05]
print(
    'flat windows verified flat on the RAW (16-px G block mean std/mean < 0.05): n=%d  called sharp: v1 %d (%.3f)  v2 %d  sigma %d | sd z_B2 v2 %.2f v1 %.2f | sd z_REF v2 %.2f | states %s'
    % (
        len(ff),
        sum(map(sharp1, ff)),
        np.mean(list(map(sharp1, ff))),
        sum(map(sharp2, ff)),
        sum(map(sharps, ff)),
        np.std([r['z_B2'] for r in ff]),
        np.std([r['v1_z_B2'] for r in ff]),
        np.std([r['z_REF'] for r in ff]),
        {k: sum(r['state'] == k for r in ff) for k in ('detail', 'lowsnr', 'nodetail')},
    )
)
print(
    'flat boxes: JPEG sub-block std/mean median %.3f, RAW 16-px G block mean std/mean median %.3f max %.3f'
    % (np.median([r['jflat'] for r in fl]), np.median([r['rawflat'] for r in fl]), max(r['rawflat'] for r in fl))
)
print(
    'flat boxes called sharp by v1 (iso, lum_r2post):', [(r['iso'], round(r['lum_r2post'], 2)) for r in fl if sharp1(r)]
)

print()
print(
    '# Noise pooling: per key (model, ISO, shutter, bits): n frames, a/(ISO/1000) (median over frames, per-frame spread), a per 1e4 range, b'
)
af = [r for r in P if r['kind'] == 'af']
keys = sorted({(r['model'], r['iso'], r['shutter'], r['nbits']) for r in af}, key=lambda k: (k[0], k[1]))
sp = []
for k in keys:
    s = [r for r in af if (r['model'], r['iso'], r['shutter'], r['nbits']) == k]
    ai = np.array([r['a_frame'] / (r['iso'] / 1000) for r in s])
    pa = s[0]['pool_a'] / (k[1] / 1000)
    rel = np.array([r['a_frame'] / r['pool_a'] for r in s]) if len(s) > 1 else np.array([1.0])
    sp += list(rel) if len(s) > 2 else []
    print(
        '%s ISO %5d %s %s-bit n=%2d  pooled a/(ISO/1000)=%.3f  per-frame sd %.3f (rel sd %.3f)  a_norm %.2f  b %.0f  nf %.3f'
        % (
            k[0][11:],
            k[1],
            k[2],
            k[3],
            len(s),
            pa,
            ai.std(),
            rel.std(),
            np.mean([r['a_norm'] for r in s]),
            np.mean([r['b_frame'] for r in s]),
            s[0]['pool_nf'] if 'pool_nf' in s[0] else np.nan,
        )
    )
print('per-frame / pooled a, keys with n >= 3: rel sd %.3f (n=%d frames)' % (np.std(sp), len(sp)))
allrel = np.array([r['a_frame'] / (r['iso'] / 1000) for r in af])
print('a/(ISO/1000) over all %d frames: median %.3f, sd %.3f' % (len(af), np.median(allrel), allrel.std()))
# what pooling buys: AF-box z_B2 / state / r2post with the frame's own a vs the pooled a
d = [
    (
        r['z_B2'],
        r['af_frameA']['z_B2'],
        r['r2post_v2'],
        r['af_frameA']['r2post_v2'],
        r['state'],
        r['af_frameA']['state'],
    )
    for r in af
]
print(
    'AF boxes, pooled vs own a: median |dz_B2| %.2f, max %.2f; r2post_v2 median |d| %.3f max %.3f; state changes %d of %d'
    % (
        np.median([abs(x[0] - x[1]) for x in d]),
        max(abs(x[0] - x[1]) for x in d),
        np.median([abs(x[2] - x[3]) for x in d]),
        max(abs(x[2] - x[3]) for x in d),
        sum(x[4] != x[5] for x in d),
        len(d),
    )
)

print()
print('# Test F cost, ms per frame (perf_counter, numpy, load average high), AF boxes n=%d' % len(af))
for k in ('decode', 'noise', 'cross', 'tiles', 'fit', 'noise_apply'):
    v = [r['ms'][k] for r in af if r['ms'] and k in r['ms']]
    print('  %-12s median %.1f  p90 %.1f' % (k, np.median(v), np.percentile(v, 90)))

print()
print('# Test D: bodies (eval_bodies.py)')
B = json.load(open(D + '/bodies.json'))
for r in B:
    if 'error' in r:
        print('ERR', r['path'].split('/')[-1], r['error'])
        continue
    sz = np.array([x[:3] for x in r['strip_z']]) if r['strip_z'] else np.zeros((0, 3))
    print(
        '%-8s %-9s %6d %s %2db %-12s a/(ISO/1000) %.2f a %.2f b %.0f nf %.2f | strip windows %2d: sd z_B2 v2 %.2f v1 %.2f | box: v1 %.2f v2 %s %.2f sigma %s %.1f tr2 %.2f'
        % (
            r['model'][10:],
            r['kind'][:9],
            r['iso'],
            (r['shutter'] or '?')[:4],
            r['nbits'],
            (r['drive'] or '?')[:12],
            r['noise_a_iso'],
            r['noise_a'],
            r['noise_b'],
            r['noise_nf'],
            len(sz),
            sz[:, 1].std() if len(sz) else np.nan,
            sz[:, 2].std() if len(sz) else np.nan,
            r['lum_r2post'],
            r['state'],
            r['r2post_v2'],
            r['raw_sigma_state'],
            r['raw_sigma'],
            r['raw_tr2'],
        )
    )
