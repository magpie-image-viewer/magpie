# THROWAWAY prototype (Blur Meter rounds 2 to 4): not part of the runtime.
"""Score the labelled groups with the runtime Blur Meter and compare candidate motion scores.

usage: evalset.py <ring-npz-dir> [--seed N] [--per-group N] [--region box|ring|auto] [--cap on|off]

The npz files are ringcache.py's (the decoded crop g and the box lb in it). --region picks what is rated: the box alone, the whole
crop (box and ring), or auto = blurmeter.rate_crop (the box, its ring when the box gives fewer than MIN_TILES tiles).

Groups (proxy labels from shutter speed and the focus band of af_field.py; agent-made, NOT human ratings):
  sharp    1/2000 s or faster, band sharp (negatives: still and in focus)
  defocus  1/2000 s or faster, band soft or unsure (negatives for motion: soft because of focus, bird not verified here)
  sharp-mid  1/500 to 1/1600 s, band sharp (the cap leaves room here: the group shows what the meter itself does)
  rook     R52_0094..0097, the flying rook at 1/250 s (the only flying-bird frames at 1/250 s or slower on the cards)
  smear-L  frames of the sharp group blurred with a line PSF of L px at a random angle (known truth, synthetic)
Prints per group the median / p10 / p90 of each candidate score and the AUC against the sharp and the defocus groups with a
burst-level bootstrap 95 % CI.

--cap on (default) limits the px scores of the real frames to exp_s x blurmeter.V_MAX, as the runtime does; off leaves the
raw measurement. The synthetic smears are not capped in either case: they are drawn on frames of 1/2000 s or faster, where
the exposure cannot make a smear of that length, so the cap would only test itself."""

import glob
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import cv2
import numpy as np

from field import blurmeter as bm

LS = (16, 32, 64)  # synthetic smear lengths, full-res px


def shutter(s):
    s = str(s)
    return 1.0 / float(s.split('/')[1]) if '/' in s else float(s)


def line_psf(L, th):
    n = max(int(np.ceil(L)) | 1, 3) + 2
    k = np.zeros((n, n), np.float32)
    c = n // 2
    dx, dy = np.cos(np.radians(th)) * (L - 1) / 2, np.sin(np.radians(th)) * (L - 1) / 2
    cv2.line(
        k,
        (int(round(c - dx * 16)), int(round(c - dy * 16))),
        (int(round(c + dx * 16)), int(round(c + dy * 16))),
        1.0,
        1,
        cv2.LINE_AA,
        4,
    )
    return k / k.sum()


CAP = True


def scores(r, sh=None):
    """candidate frame scores (full-res px, CAL applied) from a rate() dict; NaN when no tile was rated. With CAP and an
    exposure sh (s), the px scores are limited to sh x V_MAX like the runtime's blur_px"""
    nan = float('nan')
    if not r['tiles']:
        return dict(top=nan, med=nan, sq=nan, coh=nan, lc=nan, scale=r['scale'], tiles=0)
    s = r['scale']
    la, lc, u = np.array(r['tile_la']), np.array(r['tile_lc']), np.radians(r['tile_u'])
    k = bm.CAL[s] * s
    m = np.maximum(la - lc, 0) * k
    q = np.sort(m)[min(len(m) - 1, int(np.ceil(bm.TOP_Q * len(m))) - 1)]
    sq = np.sqrt(np.maximum(la**2 - lc**2, 0)) * k
    coh = np.abs((m * np.exp(2j * u)).sum()) / len(m)
    cap = sh * bm.V_MAX if (CAP and sh) else float('inf')
    return dict(
        top=min(q, cap),
        med=min(float(np.median(m)), cap),
        sq=min(float(np.median(sq)), cap),
        coh=float(coh),
        lc=float(np.median(lc) * s),
        scale=s,
        tiles=r['tiles'],
    )


REGION = 'auto'


def rate_g(g, lb=None):
    """rate() dict of the crop g with the box lb (x0, y0, x1, y1 in crop px; None: the whole of g is the box) for REGION"""
    if lb is None:
        lb = (0, 0, g.shape[1], g.shape[0])
    if REGION == 'ring':
        return bm.rate_region(g)
    return bm.rate_crop(g, lb, ring=REGION == 'auto')


def load(z):
    """(crop, box in it) of an npz: ringcache.py's g and lb, or the older boxcache.py's box-only g"""
    if 'lb' in z.files:
        return z['g'], np.round(z['lb']).astype(int)
    return z['g'], None


def auc(pos, neg):
    pos, neg = np.asarray(pos), np.asarray(neg)
    if not len(pos) or not len(neg):
        return float('nan')
    d = pos[:, None] - neg[None, :]
    return float(((d > 0).sum() + 0.5 * (d == 0).sum()) / d.size)


def boot_auc(pos, neg, n=1000, seed=0):
    """pos, neg: lists of (burst, score); bursts resampled with replacement over both groups"""
    rng = np.random.default_rng(seed)
    bursts = sorted({b for b, _ in pos} | {b for b, _ in neg})
    pb = {b: [v for bb, v in pos if bb == b] for b in bursts}
    nb = {b: [v for bb, v in neg if bb == b] for b in bursts}
    out = []
    for _ in range(n):
        pick = rng.choice(len(bursts), len(bursts))
        p = [v for i in pick for v in pb[bursts[i]]]
        q = [v for i in pick for v in nb[bursts[i]]]
        if p and q:
            out.append(auc(p, q))
    a = auc([v for _, v in pos], [v for _, v in neg])
    return a, (np.percentile(out, 2.5), np.percentile(out, 97.5)) if out else (float('nan'),) * 2


def main():
    d = sys.argv[1]
    seed = int(sys.argv[sys.argv.index('--seed') + 1]) if '--seed' in sys.argv else 0
    per = int(sys.argv[sys.argv.index('--per-group') + 1]) if '--per-group' in sys.argv else 60
    global REGION, CAP
    CAP = (sys.argv[sys.argv.index('--cap') + 1] if '--cap' in sys.argv else 'on') == 'on'
    REGION = sys.argv[sys.argv.index('--region') + 1] if '--region' in sys.argv else 'auto'
    rng = np.random.default_rng(seed)
    rows = {'sharp': [], 'sharp-mid': [], 'defocus': [], 'rook': []}
    mid_files = []
    syn = {L: [] for L in LS}
    files = sorted(glob.glob(os.path.join(d, '*.npz')))
    sharp_files = []
    for f in files:
        z = np.load(f)
        m = [str(v) for v in z['meta']]
        name, sh, band, burst = os.path.basename(f)[:-4], shutter(m[1]), m[3], m[4]
        if name in ('R52_0094', 'R52_0095', 'R52_0096', 'R52_0097'):
            rows['rook'].append((burst, scores(rate_g(*load(z)), sh), name))
        elif 'mode' in z.files and str(z['mode']) != 'single':
            continue
        elif sh <= 1 / 2000 and band == 'sharp':
            sharp_files.append((f, burst, sh))
        elif sh <= 1 / 2000 and band in ('soft', 'unsure'):
            rows['defocus'].append((burst, None, f, sh))
        elif 1 / 1600 - 1e-9 <= sh <= 1 / 500 + 1e-9 and band == 'sharp':
            mid_files.append((f, burst, sh))
    # subsample the big groups at random
    rng.shuffle(sharp_files)
    rng.shuffle(mid_files)
    for f, burst, sh in mid_files[:per]:
        rows['sharp-mid'].append((burst, scores(rate_g(*load(np.load(f))), sh), os.path.basename(f)[:-4]))
    for f, burst, sh in sharp_files[:per]:
        z = np.load(f)
        g, lb = load(z)
        rows['sharp'].append((burst, scores(rate_g(g, lb), sh), os.path.basename(f)[:-4]))
        for L in LS:
            th = float(rng.uniform(0, 180))
            gb = cv2.filter2D(g.astype(np.float32), -1, line_psf(L, th), borderType=cv2.BORDER_REFLECT)
            syn[L].append((burst, scores(rate_g(gb, lb)), os.path.basename(f)[:-4]))
    rng.shuffle(rows['defocus'])
    rows['defocus'] = [
        (b, scores(rate_g(*load(np.load(f))), sh), os.path.basename(f)[:-4]) for b, _, f, sh in rows['defocus'][:per]
    ]
    groups = dict(rows)
    for L in LS:
        groups['smear-%d' % L] = syn[L]
    print('\nmedian score / true smear length by working scale (the CAL check; CAL in use %s)' % bm.CAL)
    for L in LS:
        for sc in (1, 2, 4):
            x = np.array([s['med'] for _, s, _ in syn[L] if s['scale'] == sc and not np.isnan(s['med'])])
            if len(x):
                print(
                    '  L %2d scale %d  n %2d  median %5.1f  ratio %.2f  (p10 %.1f p90 %.1f)'
                    % (L, sc, len(x), np.median(x), np.median(x) / L, np.percentile(x, 10), np.percentile(x, 90))
                )
    for key in ('top', 'med', 'sq', 'coh', 'lc'):
        print('\nscore', key)
        for g, v in groups.items():
            x = np.array([s[key] for _, s, _ in v])
            ok = x[~np.isnan(x)]
            n_bursts = len({b for b, _, _ in v})
            if not len(ok):
                print('  %-10s no rating' % g)
                continue
            print(
                '  %-10s n %3d rated %3d bursts %2d  median %6.1f p10 %6.1f p90 %6.1f'
                % (g, len(x), len(ok), n_bursts, np.median(ok), np.percentile(ok, 10), np.percentile(ok, 90))
            )
        for pg in ['rook'] + ['smear-%d' % L for L in LS]:
            for ng in ('sharp', 'sharp-mid', 'defocus'):
                pos = [(b, s[key]) for b, s, _ in groups[pg] if not np.isnan(s[key])]
                neg = [(b, s[key]) for b, s, _ in groups[ng] if not np.isnan(s[key])]
                a, ci = boot_auc(pos, neg)
                print(
                    '  AUC %-9s vs %-8s %.3f  95%% CI %.3f-%.3f  (pos %d, neg %d)'
                    % (pg, ng, a, ci[0], ci[1], len(pos), len(neg))
                )


if __name__ == '__main__':
    main()
