# PROTOTYPE, not runtime code. eagle, 2026-10-15. numpy only (plus the repository's RAW readers, read only).
"""Deep-research review, check (a): G1 x G2 cross-spectrum Green Detail against the noise-subtracted gd_z.

Question: does replacing the noise-model subtraction in Green Detail by the G1 x G2s cross product (noise-unbiased by
construction, section 0 of notes/eagle/KNOWLEDGE.md) improve the registered, burst-relative reading on set P (human
Pair Rating picks)?

Identity used (hp is linear, S = G1 + G2s, D = G1 - G2s, G2s = G2 moved onto the G1 positions):
    hp(S)^2 - hp(D)^2 = 4 hp(G1) hp(G2s)
so the spatial-domain cross product over a region equals the band-weighted real cross spectrum (Parseval), and its
expectation over the noise is the in-band signal power minus the one-axis alias power (the Alias Meter's A, 5p):
    E[hp(S)^2] = 4 |s|^2 + 4 |A_corner|^2 + N,   E[hp(D)^2] = 4 |A_1axis|^2 + N   (same N: independent plane noise)
Variants per registered crop (same crop, same ok tiles, same high-pass as the reference):
    gd_z   reference: mean(hpS^2 - var_hp) / mean(var_hp)            (noise model a m + b subtracted)
    gd_x   cross:     mean(hpS^2 - hpD^2) / mean(var_hp)               (no subtraction; model only scales)
    gd_r   free:      mean(hpS^2) / mean(hpD^2) - 1                    (no noise model at all; D power as the noise)
    gd_fx  FFT cross: 4 sum Re(F1 conj F2s) / n^2 / mean(var_hp)       (= gd_x up to the ok mask; check of Parseval)
    gd_fr  the report's estimator: 4 sum max(0, Re(F1 conj F2s)) / n^2 / mean(var_hp)   (per-bin rectified)
    nr     mean(hpD^2) / mean(var_hp): empirical over modelled noise power (1 when the model is right and alias small)

Run:
  python notes/eagle/proto/2026-10-15-dr-cross-check.py --synthetic
  $MAGPIE_PY notes/eagle/proto/2026-10-15-dr-cross-check.py --run --jobs 8     (decodes the golden crops of set P)
  $MAGPIE_PY notes/eagle/proto/2026-10-15-dr-cross-check.py --eval            (ladder pacc, burst bootstrap)
Output: $MAGPIE_DATA/_scratch/dr-review/cross_P.csv and cross_eval.txt
"""

import argparse
import csv
import importlib.util
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, REPO)
DATA = os.environ.get('MAGPIE_DATA', os.path.join(os.path.dirname(REPO), 'magpie-data'))
SCR = os.path.join(DATA, '_scratch')
OUT = os.path.join(SCR, 'dr-review')
GOLDEN = os.path.join(SCR, 'rgd-spec', 'golden_P.csv')


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ref = _load('rgdref', os.path.join(HERE, '2026-10-15-rgd-reference.py'))


# ---------------------------------------------------------------------------------------------------------------------
# the variants on one region (same filters, mask and tiles as ref.green_detail)


def cross_detail(G1, G2, off2, a, b, white_mb, margin):
    """returns dict of the variants (see the module docstring) or None"""
    G2s = ref.g2_on_g1(G2, off2)
    S, D = G1 + G2s, G1 - G2s
    hpS = S - ref.gauss_blur(S, ref.HP_SIGMA)
    hpD = D - ref.gauss_blur(D, ref.HP_SIGMA)
    m = np.maximum(ref.box_mean(S / 2, 2), 0.0)
    var_hp = (a * m + b) * (1 + ref.shift_noise_gain()) * ref.hp_noise_gain(ref.HP_SIGMA)
    ok = np.ones(S.shape, bool)
    if white_mb is not None:
        sat = (G1 > ref.SAT * white_mb) | (G2 > ref.SAT * white_mb)
        ok = ref.box_mean(sat.astype(float), 4) == 0
    sl = (slice(margin, -margin), slice(margin, -margin))
    hpS, hpD, var_hp, ok = hpS[sl], hpD[sl], var_hp[sl], ok[sl]
    T = ref.TILE
    ny, nx = hpS.shape[0] // T, hpS.shape[1] // T

    def tile_sum(x):
        return x[: ny * T, : nx * T].reshape(ny, T, nx, T).sum((1, 3)).ravel()

    n = tile_sum(ok.astype(float))
    keep = n > 0.5 * T * T
    if keep.sum() < 4:
        return None
    n_ok = n[keep].sum()

    def mean_ok(x):
        return tile_sum(np.where(ok, x, 0.0))[keep].sum() / n_ok

    PS, PD, V = mean_ok(hpS**2), mean_ok(hpD**2), mean_ok(var_hp)
    # FFT form over the whole cut region (no mask): hp(G1) and hp(G2s) are (hpS + hpD) / 2 and (hpS - hpD) / 2
    h1, h2 = (hpS + hpD) / 2, (hpS - hpD) / 2
    C = np.fft.fft2(h1) * np.conj(np.fft.fft2(h2))
    nn = h1.size
    return {
        'gd_z': (PS - V) / V,
        'gd_x': (PS - PD) / V,
        'gd_r': PS / PD - 1,
        'gd_fx': 4 * C.real.sum() / nn**2 / V,
        'gd_fr': 4 * np.maximum(C.real, 0).sum() / nn**2 / V,
        'nr': PD / V,
        'PS': PS,
        'PD': PD,
        'V': V,
    }


# ---------------------------------------------------------------------------------------------------------------------
# synthetic check (no RAWs): bias on pure noise, response to blur, effect of a 5 % noise-model error


def synthetic():
    a, b, level = 2.0, 30.0, 800.0
    print('synthetic: 1/f^2 texture, disc + pixel box, a 2 b 30 level 800 DN, 240 x 240 plane px, seed 11')
    for D in (0.0, 1.5, 3.0, 4.5, 6.0):
        G1, G2, off2 = ref.synth_planes(np.random.default_rng(11), 256, D, level, a, b)
        r = cross_detail(G1, G2, off2, a, b, None, 8)
        r5 = cross_detail(G1, G2, off2, 1.05 * a, 1.05 * b, None, 8)
        print(
            f'  disc {D:3.1f}: gd_z {r["gd_z"]:7.3f} (model +5 %: {r5["gd_z"]:7.3f})  gd_x {r["gd_x"]:7.3f}  '
            f'gd_r {r["gd_r"]:7.3f}  gd_fx {r["gd_fx"]:7.3f}  gd_fr {r["gd_fr"]:7.3f}  nr {r["nr"]:.3f}'
        )
    print('  pure noise (8 seeds), heavy noise a 20 b 3000 (ISO 12800-like at 800 DN):')
    for name, (aa, bb) in (('mid', (a, b)), ('heavy', (20.0, 3000.0))):
        vals = {k: [] for k in ('gd_z', 'gd_x', 'gd_r', 'gd_fr')}
        for s in range(8):
            rng = np.random.default_rng(100 + s)
            flat = [level + rng.standard_normal((256, 256)) * math.sqrt(aa * level + bb) for _ in range(2)]
            r = cross_detail(flat[0], flat[1], (0.5, -0.5), aa, bb, None, 8)
            for k in vals:
                vals[k].append(r[k])
        print(f'    {name}: ' + '  '.join(f'{k} {np.mean(v):+.4f} sd {np.std(v):.4f}' for k, v in vals.items()))


# ---------------------------------------------------------------------------------------------------------------------
# set P run


def one(job):
    from field import rawcrop

    s1run = ref._load('s1run', '2026-10-15-s1-term-run.py')
    g, path = job
    try:
        p = s1run.frame_path(path)
        inf = rawcrop.info(p)
        x0, y0 = int(g['x0']) & ~1, int(g['y0']) & ~1
        M = ref.MARGIN
        pl, off2, _ = ref.window_planes(p, inf, x0 - M, y0 - M, ref.CROP + 2 * M)
        wmb = inf['white'] - max(inf['black'])
        r = cross_detail(pl['G1'], pl['G2'], off2, float(g['a']), float(g['b']), wmb, M // 2)
    except Exception as e:  # noqa: BLE001 (prototype: report and carry on)
        return {'item': g['item'], 'frame': g['frame'], 'err': repr(e)}
    out = {'item': g['item'], 'frame': g['frame'], 'gd_golden': g['gd_z']}
    out.update(r or {})
    return out


def run(jobs):
    from multiprocessing import Pool

    reg = {(r['item'], r['frame']): r['path'] for r in csv.DictReader(open(os.path.join(SCR, 's1-term', 'reg_P.csv')))}
    gold = [r for r in csv.DictReader(open(GOLDEN)) if r['ok'] == '1']
    tasks = [(g, reg[(g['item'], g['frame'])]) for g in gold]
    os.makedirs(OUT, exist_ok=True)
    with Pool(jobs) as pool:
        rows = list(pool.imap_unordered(one, tasks))
    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    with open(os.path.join(OUT, 'cross_P.csv'), 'w', newline='') as fh:
        w = csv.DictWriter(fh, keys)
        w.writeheader()
        w.writerows(rows)
    d = [
        abs(float(r['gd_z']) - float(r['gd_golden'])) / max(abs(float(r['gd_golden'])), 1e-9)
        for r in rows
        if 'gd_z' in r
    ]
    print(f'{len(rows)} crops; errors {sum("err" in r for r in rows)}; gd_z vs golden max rel diff {max(d):.2e}')


# ---------------------------------------------------------------------------------------------------------------------
# evaluation with the ladder's pairs and burst bootstrap (HUMAN Pair Rating picks)


def evaluate(boot):
    lad = _load('ladder', os.path.join(REPO, 'analysis-scripts', 'nn', 'ladder.py'))
    T = lad.build_table(SCR, GOLDEN)
    R, lab = lad.readings(T)
    X = {(r['item'], r['frame']): r for r in csv.DictReader(open(os.path.join(OUT, 'cross_P.csv')))}
    burst, u, D, iso, ok, L = lab['burst'], lab['u'], lab['D'], lab['iso'], lab['ok'], lab['L']

    def col(c):
        return np.array([lad.num(X.get((t['u']['item'], t['u']['frame']), {}).get(c)) for t in T])

    V = {k: np.where(ok, col(k), np.nan) for k in ('gd_z', 'gd_x', 'gd_r', 'gd_fx', 'gd_fr', 'nr')}
    lines = []

    def log(s=''):
        print(s, flush=True)
        lines.append(s)

    P = lad.pair_index(burst, u, D)
    W = list(lad.boot_weights(burst, P, boot))
    y = (D < lad.L1_PX).astype(float)
    S = {}
    for k in ('gd_z', 'gd_x', 'gd_r', 'gd_fr'):
        S[f'{k} raw'] = V[k]
        x_rel = lad.burst_rel_log(V[k], ok & np.isfinite(V[k]), burst)
        S[f'merged11 + {k} term (w 2.19)'] = L + lad.W_TERM * x_rel
        S[f'merged11 + {k} term (LOBO w)'] = lad.lobo_offset(L, x_rel, y, burst)[0]
    S['merged11'] = L

    def diff(s, base, mask):
        both = mask & np.isfinite(s[P[0]]) & np.isfinite(s[P[1]]) & np.isfinite(base[P[0]]) & np.isfinite(base[P[1]])
        d = lad.pacc(s, P, both)[0] - lad.pacc(base, P, both)[0]
        c = lad.ci([lad.pacc(s, P, both, w)[0] - lad.pacc(base, P, both, w)[0] for w in W])
        return d, c, int(both.sum())

    log(
        f'set P (HUMAN Pair Rating picks): {len(T)} frames, {len(np.unique(burst))} bursts, '
        f'{len(P[0])} pairs; boot {boot}'
    )
    log(f'registered frames with a reading: {int(np.isfinite(V["gd_z"]).sum())}')
    log('')
    all_m = np.ones(len(P[0]), bool)
    bands = [('all', all_m), ('sharp end (both D < 3)', P[3])]
    bi = iso[P[0]]
    for bn, lo, hi in lad.BANDS:
        bands.append((bn, (bi >= lo) & (bi < hi)))
    pairs_of_ref = {'raw': 'gd_z raw', 'w': 'merged11 + gd_z term (w 2.19)', 'L': 'merged11 + gd_z term (LOBO w)'}
    for bn, mb in bands:
        log(f'== {bn}')
        for name, s in S.items():
            pa, n = lad.pacc(s, P, mb)
            refname = (
                pairs_of_ref['raw']
                if name.endswith('raw')
                else (pairs_of_ref['w'] if '2.19' in name else pairs_of_ref['L'] if 'LOBO' in name else None)
            )
            txt = f'  {name:34s} pacc {pa:6.3f} ({n:4d})'
            if refname and refname != name:
                d, c, nb = diff(s, S[refname], mb)
                txt += f'  vs gd_z same form {d:+.3f} [{c[0]:+.3f}, {c[1]:+.3f}] ({nb})'
            if name != 'merged11' and not name.endswith('raw'):
                d, c, nb = diff(s, L, mb)
                txt += f'  vs merged11 {d:+.3f} [{c[0]:+.3f}, {c[1]:+.3f}]'
            log(txt)
    log('')
    log('empirical / modelled noise power nr = mean hp(D)^2 / mean var_hp (median, p10, p90) by ISO band:')
    for bn, lo, hi in lad.BANDS:
        m = (iso >= lo) & (iso < hi) & np.isfinite(V['nr'])
        q = np.percentile(V['nr'][m], [50, 10, 90])
        log(f'  {bn:14s} n {m.sum():3d}: {q[0]:.3f} ({q[1]:.3f}, {q[2]:.3f})')
    m = np.isfinite(V['gd_x']) & np.isfinite(V['gd_fx'])
    log(f'gd_fx / gd_x median {np.median(V["gd_fx"][m] / V["gd_x"][m]):.3f} (FFT without mask vs spatial with mask)')
    log(f'gd_z < 0 on {(V["gd_z"] < 0).sum()} frames; gd_x < 0 on {(V["gd_x"] < 0).sum()}')
    with open(os.path.join(OUT, 'cross_eval.txt'), 'w') as fh:
        fh.write('\n'.join(lines) + '\n')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--synthetic', action='store_true')
    ap.add_argument('--run', action='store_true')
    ap.add_argument('--eval', action='store_true')
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--boot', type=int, default=1000)
    a = ap.parse_args()
    if a.synthetic:
        synthetic()
    if a.run:
        run(a.jobs)
    if a.eval:
        evaluate(a.boot)


if __name__ == '__main__':
    main()
