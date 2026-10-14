# PROTOTYPE, not runtime code.
"""Aperture A/B capture (2026-10-15, R5 Mark II, EF 50 f/1.8 STM and RF 50 f/1.4L VCM): per-frame dark statistics.

Question: does the f/2 raw gain (KNOWLEDGE 5w/5x: a x 1.08, b x 1.12 at f/2 vs f/4) follow the f-number, the lens,
the field position, or clock time?

Observation model per plane P (R, G1, G2, B), per pixel: x = black + o_P + n, var(n) = a m + b. The frames are cap-on
(checked here: mean above black ~ 0, MeasuredEV2 about -56), so m ~ 0 and only b (read-noise variance, DN^2) and the
dark offset o_P can be measured; a needs light. If the f/2 factor is a gain g applied ahead of part of the read chain
(analog) it scales both the Dark Strip b and the image-area dark variance. If it is a digital gain applied to the image
area only (for example a lens/aperture-keyed shading gain) the image-area variance grows by g^2 while the strip does
not; a position-dependent (radial) gain shows up in the tile map.

Per frame, written to one CSV row:
  strip_b_P     variance of the left optical-black columns, column means removed (as rawfeat.ob_variances), DN^2
  strip_mu_P    strip mean, DN
  img_mu_P      image-area mean minus strip mean, DN (dark offset; light leak check)
  img_b_P       image-area variance, column means removed, DN^2 (the same estimator as strip_b over the lit area)
  img_row_P     variance of the row means of the image area (row banding), DN^2
  img_hp_P      white-noise variance from the horizontal plane difference var(x[i,j] - x[i,j+1]) / 2, DN^2
  tile_G1_r_c   G1 image variance per tile (6 rows x 8 columns of the crop), column means removed per tile, DN^2
  comb_img / comb_strip  histogram comb index of G1 codes (std of h / smooth(h) - 1 over its Poisson value; 1 = none)
  fn_a, fn_b, fn_status, fn_contam  Frame Noise (field.framenoise.measure_file) on the frame, for reference

Usage: python 2026-10-15-aperture-ab-measure.py <folder> <out.csv> [n_workers]
"""

import csv, os, sys
import multiprocessing as mp

import numpy as np

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
sys.path.insert(0, REPO)

PLANES = ('R', 'G1', 'G2', 'B')
TILE_ROWS, TILE_COLS = 6, 8


def plane_slices(ph, x0, y0):
    """(row, col) offset of R, G1, G2, B inside a mosaic whose top-left is sensor (x0, y0)."""
    from field import rawfeat

    return rawfeat.plane_offsets(ph, (x0, y0))


def colrm_var(p):
    """variance after removal of the column means (fixed column pattern out), DN^2"""
    p = p - p.mean(0, keepdims=True)
    return float(p.var())


def comb_index(codes):
    """periodic comb in a code histogram. h(k) counts per integer code in mean +- 3 sd; smooth = 15-code moving average.
    Returns std((h - smooth) / sqrt(smooth)) over codes with smooth >= 200: 1 for a plain Poisson histogram, larger
    when digital non-integer scaling leaves periodic gaps or peaks."""
    c = codes.astype(np.int64).ravel()
    mu, sd = c.mean(), c.std()
    lo, hi = int(mu - 3 * sd), int(mu + 3 * sd) + 1
    h = np.bincount(c[(c >= lo) & (c < hi)] - lo, minlength=hi - lo).astype(float)
    k = np.ones(15) / 15
    s = np.convolve(h, k, mode='same')
    ok = s >= 200
    ok[:8] = False
    ok[-8:] = False
    if ok.sum() < 10:
        return float('nan')
    return float(np.std((h[ok] - s[ok]) / np.sqrt(s[ok])))


def measure(path):
    from field import framenoise, rawcrop

    inf = rawcrop.info(path)
    W, H = inf['sensor']
    cl, ct, cw, ch = inf['crop']
    o0, o1 = inf['ob']
    m = rawcrop.sensor(path, 0, 0, W, H).astype(np.float32)
    ph = inf['ph']
    out = dict(file=os.path.basename(path))
    y0, y1 = ct & ~1, (ct + ch) & ~1
    strip = m[y0:y1, o0:o1]
    img = m[y0:y1, cl & ~1 : (cl + cw) & ~1]
    so = plane_slices(ph, o0, y0)
    io = plane_slices(ph, cl & ~1, y0)
    for name, (sr, sc), (ir, ic) in zip(PLANES, so, io):
        s = strip[sr::2, sc::2]
        p = img[ir::2, ic::2]
        smu = float(s.mean())
        out['strip_mu_' + name] = smu
        out['strip_b_' + name] = colrm_var(s)
        out['strip_row_' + name] = float(s.mean(1).var())
        out['img_mu_' + name] = float(p.mean()) - smu
        out['img_b_' + name] = colrm_var(p)
        out['img_row_' + name] = float(p.mean(1).var())
        out['img_col_' + name] = float(p.mean(0).var())
        out['img_hp_' + name] = float(np.diff(p, axis=1).var() / 2)
        if name == 'G1':
            out['comb_img'] = comb_index(p[:1024, :1024])
            out['comb_strip'] = comb_index(s)
            R, C = p.shape
            for i in range(TILE_ROWS):
                for j in range(TILE_COLS):
                    t = p[i * R // TILE_ROWS : (i + 1) * R // TILE_ROWS, j * C // TILE_COLS : (j + 1) * C // TILE_COLS]
                    out[f'tile_G1_{i}_{j}'] = colrm_var(t)
    try:
        r = framenoise.measure_file(path, inf)
        out.update(fn_a=r['a'], fn_b=r['b_g'], fn_status=r['status'], fn_contam=r['contam'], fn_ase=r['a_se'])
    except Exception as e:  # dark frames may fail the fit; record why
        out.update(fn_a=float('nan'), fn_b=float('nan'), fn_status=-1, fn_contam=float('nan'), fn_ase=float('nan'))
        out['fn_err'] = str(e)[:80]
    return out


def main():
    folder, out_csv = sys.argv[1], sys.argv[2]
    nw = int(sys.argv[3]) if len(sys.argv) > 3 else 4
    files = sorted(os.path.join(folder, f) for f in os.listdir(folder) if f.upper().endswith('.CR3'))
    with mp.Pool(nw) as pool:
        rows = pool.map(measure, files, chunksize=4)
    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    with open(out_csv, 'w', newline='') as f:
        w = csv.DictWriter(f, keys)
        w.writeheader()
        w.writerows(rows)
    print('wrote', len(rows), out_csv)


if __name__ == '__main__':
    if len(sys.argv) == 2:  # single-file smoke test
        import json

        print(json.dumps({k: v for k, v in measure(sys.argv[1]).items() if not k.startswith('tile')}, indent=1))
    else:
        main()
