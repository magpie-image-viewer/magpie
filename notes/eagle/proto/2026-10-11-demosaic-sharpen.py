# PROTOTYPE, not runtime code. eagle 2026-10-11. numpy only (plus the existing ctypes bindings to sharplib/crxfast).
"""Own RAW luminance pipelines for the AF box, fed to the C++ library box measurement (cppbox.measure_u8), to see which
demosaic / denoise / sharpening recovers the within-burst ranking information the camera JPEG has.

Observation model (per frame, AF box window, R5 Mark II RGGB, sensor px units):
    mosaic(x) = CFA( (scene * h_lens * h_olpf * h_pixel)(x) ) + n(x),  var n = a * m + b   (DN)
The library box measure reads local steepest gradients relative to contrast on an 8-bit grey. The JPEG grey is
    camera demosaic -> NR -> sharpening (Picture Style) -> tone -> JPEG.
Our grey is
    black / white balance (file) -> [denoise] -> demosaic -> camera-matrix luma -> [sharpen] -> tone M -> uint8.

Pipelines (name = demosaic + '_' + sharpen):
  demosaic   PMHC  pruned crxfast decode + Malvar-He-Cutler (the shipped merged10 RAW box path, reference)
             MHC   full decode + Malvar-He-Cutler (5x5 linear, gradient-corrected)
             BIL   full decode + bilinear
             HA    full decode + Hamilton-Adams directional green (edge-directed, the family of PPG/AHD/RCD/LMMSE:
                   choose the interpolation direction from local gradients, then colour differences for R and B)
             WN    sharplib cross-channel Wiener denoiser on the Bayer window (sharp_raw_denoise_grey, field/denoise.py):
                   denoise + reconstruction to a linear grey in one step
  sharpen    none  nothing
             usm   unsharp mask in the gamma (display) domain: g + k (g - G_s * g), s = 1.0 sensor px, k = 1.0
             rl    Richardson-Lucy deconvolution in the linear domain with a Gaussian PSF s = 0.7 sensor px, 10 iterations
                   (the core of RawTherapee capture sharpening, without its contrast mask)
Tone: M (median of the window to 0.18 linear, then the sRGB gamma), the merged10 Scoring Tone; no JPEG is read for it.

Evaluation (human grades, the 854 set): within-burst pair accuracy of the library p (fa_p, Diffraction Correction applied as
p1_fit.corrected) and of fa_tile75 (es_q75 corrected), binary (sharp vs not sharp) and ordinal (every pair of different grade,
ties 0.5), on the bursts given, against the JPEG grey measured by the same library code (J).

Usage: py.sh 2026-10-11-demosaic-sharpen.py OUT.csv burst [burst ...]      (writes one row per frame and pipeline)
       py.sh 2026-10-11-demosaic-sharpen.py --test                           (synthetic check of the filters)
"""

import csv
import io
import os
import sys
import time

import numpy as np

PAD = 8  # sensor px of mosaic kept around the window for the demosaic and the deconvolution
MARGIN = 32  # JPEG px around the AF box, as p1_feat / fastframe
USM_SIGMA, USM_AMOUNT = 1.0, 1.0
RL_SIGMA, RL_ITERS = 0.7, 10


# ---------------------------------------------------------------- small linear filters (numpy, readable) ----------
def gaussian_kernel(sigma):
    """1-D normalised Gaussian taps, radius ceil(3 sigma)"""
    r = max(1, int(np.ceil(3 * sigma)))
    x = np.arange(-r, r + 1, dtype=np.float64)
    k = np.exp(-0.5 * (x / sigma) ** 2)
    return k / k.sum()


def blur(img, sigma):
    """separable Gaussian blur with reflected borders (same shape)"""
    k = gaussian_kernel(sigma)
    r = len(k) // 2
    a = np.pad(img, r, mode='reflect')
    tmp = sum(k[i] * a[:, i : i + img.shape[1]] for i in range(len(k)))  # along x
    return sum(k[i] * tmp[i : i + img.shape[0], :] for i in range(len(k)))  # along y (rows r..r+h of the padded rows)


def shift(a, dy, dx):
    """a shifted so that out[y, x] = a[y + dy, x + dx] (reflected borders)"""
    p = max(abs(dy), abs(dx))
    b = np.pad(a, p, mode='reflect')
    return b[p + dy : p + dy + a.shape[0], p + dx : p + dx + a.shape[1]]


# ---------------------------------------------------------------- demosaics --------------------------------------------
def masks(cfa):
    """boolean planes of the colour index array cfa (0 R, 1 G, 2 B)"""
    return cfa == 0, cfa == 1, cfa == 2


def bilinear(m, cfa):
    """bilinear demosaic of the white-balanced mosaic m: each missing colour is the mean of its nearest same-colour
    samples. G at R/B: 4 cardinal neighbours. R (B) at G: 2 neighbours along the row or column that holds R (B).
    R at B (B at R): 4 diagonal neighbours. Implemented as a normalised convolution of the sparse colour planes."""
    out = []
    k = np.array([[0.25, 0.5, 0.25], [0.5, 1.0, 0.5], [0.25, 0.5, 0.25]])
    for c in range(3):
        plane = np.where(cfa == c, m, 0.0)
        wsum = np.where(cfa == c, 1.0, 0.0)
        kk = np.array([[0, 0.25, 0], [0.25, 1.0, 0.25], [0, 0.25, 0]]) if c == 1 else k
        num = sum(kk[dy + 1, dx + 1] * shift(plane, dy, dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1))
        den = sum(kk[dy + 1, dx + 1] * shift(wsum, dy, dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1))
        out.append(np.where(cfa == c, m, num / np.maximum(den, 1e-9)))
    return out


def malvar(m, cfa):
    """Malvar-He-Cutler 2004 (the field/rawcrop.py filters, reused so the reference matches the runtime)"""
    from field import rawcrop

    p = rawcrop.PAD
    mp = np.pad(m, p, mode='reflect')
    cp = np.pad(cfa, p, mode='reflect')  # reflect by 2 keeps the CFA phase
    return rawcrop._demosaic(mp, cp)


def hamilton_adams(m, cfa):
    """edge-directed green (Hamilton and Adams 1997), then R and B from bilinear colour differences.

    At an R or B site with value C:
        horizontal estimate  gh = (G_w + G_e) / 2 + (2 C - C_ww - C_ee) / 4
        vertical estimate    gv = (G_n + G_s) / 2 + (2 C - C_nn - C_ss) / 4
        gradients            dh = |G_w - G_e| + |2 C - C_ww - C_ee|,  dv likewise
    take the estimate along the smaller gradient (mean when equal): interpolate along an edge, never across it.
    The Laplacian term of the own colour restores the high frequencies green misses (colours are correlated).
    R and B: the difference C - G is smooth, so interpolate it bilinearly and add G back.
    This is the shared core of PPG, AHD, RCD and LMMSE (they differ in how they pick or blend the two directions)."""
    r_m, g_m, b_m = masks(cfa)
    G_w, G_e, G_n, G_s = shift(m, 0, -1), shift(m, 0, 1), shift(m, -1, 0), shift(m, 1, 0)
    C_ww, C_ee, C_nn, C_ss = shift(m, 0, -2), shift(m, 0, 2), shift(m, -2, 0), shift(m, 2, 0)
    lap_h, lap_v = 2 * m - C_ww - C_ee, 2 * m - C_nn - C_ss
    gh = 0.5 * (G_w + G_e) + 0.25 * lap_h
    gv = 0.5 * (G_n + G_s) + 0.25 * lap_v
    dh = np.abs(G_w - G_e) + np.abs(lap_h)
    dv = np.abs(G_n - G_s) + np.abs(lap_v)
    g_est = np.where(dh < dv, gh, np.where(dv < dh, gv, 0.5 * (gh + gv)))
    G = np.where(g_m, m, g_est)
    out = []
    for c, cm in ((0, r_m), (2, b_m)):
        diff = np.where(cm, m - G, 0.0)
        wsum = cm.astype(np.float64)
        k = np.array([[0.25, 0.5, 0.25], [0.5, 1.0, 0.5], [0.25, 0.5, 0.25]])
        num = sum(k[dy + 1, dx + 1] * shift(diff, dy, dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1))
        den = sum(k[dy + 1, dx + 1] * shift(wsum, dy, dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1))
        out.append(G + np.where(cm, m - G, num / np.maximum(den, 1e-9)))
    return out[0], G, out[1]


# ---------------------------------------------------------------- sharpening -------------------------------------------
def usm(g, sigma=USM_SIGMA, amount=USM_AMOUNT):
    """unsharp mask: g + amount (g - blur(g)). Gain at frequency f: 1 + amount (1 - exp(-2 pi^2 sigma^2 f^2))."""
    return g + amount * (g - blur(g, sigma))


def richardson_lucy(y, sigma=RL_SIGMA, iters=RL_ITERS):
    """Richardson-Lucy deconvolution of the linear image y (>= 0) with a Gaussian PSF (symmetric, so the adjoint is the
    same blur): x <- x * blur(y / blur(x)). Maximum-likelihood under Poisson noise; noise grows with the iterations,
    so the iteration count is the regulariser (RawTherapee capture sharpening adds a contrast mask on top)."""
    eps = 1e-6
    x = np.maximum(y, eps)
    yy = np.maximum(y, eps)
    for _ in range(iters):
        x = x * blur(yy / np.maximum(blur(x, sigma), eps), sigma)
    return x


def srgb(v):
    v = np.clip(v, 0.0, 1.0)
    return np.where(v <= 0.0031308, 12.92 * v, 1.055 * np.power(v, 1 / 2.4) - 0.055)


def tone_m_float(y):
    """the Scoring Tone M as a float 0..255 (rounding happens after a display-domain sharpening)"""
    return 255.0 * srgb(y * (0.18 / max(float(np.median(y)), 1e-6)))


def to_u8(g):
    return np.clip(np.rint(g), 0, 255).astype(np.uint8)


def finish(y_lin, sharpen):
    """linear luma (window with PAD) -> uint8 grey of the interior, with the named sharpening"""
    if sharpen == 'rl':
        y_lin = richardson_lucy(y_lin)
    g = tone_m_float(y_lin[PAD:-PAD, PAD:-PAD] if sharpen != 'usm' else y_lin)
    if sharpen == 'usm':
        g = usm(g)[PAD:-PAD, PAD:-PAD]
    return to_u8(g)


# ---------------------------------------------------------------- RAW access (field/rawcrop helpers) ---------------
def mosaic(path, R, plane_mask):
    """white-balanced linear mosaic (float64, about 0..1) of JPEG-pixel region R plus PAD sensor px, its colour index,
    and the luma weights of white-balanced camera RGB (camera matrix from the file)"""
    from field import rawcrop

    f0 = rawcrop._frame(path)
    m0 = rawcrop._measure(f0)
    cl, ct, _, _ = m0['crop']
    x0, y0, x1, y1 = R
    sx0, sy0, sx1, sy1 = x0 + cl - PAD, y0 + ct - PAD, x1 + cl + PAD, y1 + ct + PAD
    f, win = rawcrop._window(path, sx0, sy0, sx1, sy1, plane_mask=plane_mask)
    meta = rawcrop._measure(f)
    ys, xs = np.arange(sy0, sy1) % 2, np.arange(sx0, sx1) % 2
    cfa = meta['ph'][ys[:, None], xs[None, :]]
    m = win.astype(np.float64)
    black = meta['black'][:3][cfa]
    gain = meta['wb'][cfa] / (meta['white'] - meta['black'].mean())
    wy = np.array([0.299, 0.587, 0.114]) @ meta['rgb_cam']
    return np.maximum(m - black, 0) * gain, cfa, wy


def wiener_luma(path, R, wy_green_scale):
    """sharplib Wiener denoised linear grey over R plus PAD (field/denoise.py window/grey); None if unavailable"""
    from field import denoise

    x0, y0, x1, y1 = R
    Rp = (x0 - PAD, y0 - PAD, x1 + PAD, y1 + PAD)
    wd = denoise.window(path, Rp)
    g, _ = denoise.grey(wd, threads=1)
    return g[wd['sl']].astype(np.float64)


# ---------------------------------------------------------------- per-frame driver ------------------------------------
DEMOS = ('PMHC', 'MHC', 'BIL', 'HA', 'WN')
SHARP = ('none', 'usm', 'rl')


def frame_rows(path, box, iso):
    from PIL import Image

    from field import cppbox, cr3
    from field.rawcrop import PRUNE_HF

    _, jpg = cr3.read_cr3(path)
    W, H = Image.open(io.BytesIO(jpg)).size
    Rd = (max(0, box[0] - MARGIN) & ~1, max(0, box[1] - MARGIN) & ~1, min(W, box[2] + MARGIN), min(H, box[3] + MARGIN))
    bx = (box[0] - Rd[0], box[1] - Rd[1], box[2] - Rd[0], box[3] - Rd[1])
    out = []

    def meas(name, img, ms):
        rc, f = cppbox.measure_u8(np.ascontiguousarray(img), bx, iso)
        d = f.as_dict() if rc == 0 else {}
        out.append(dict(path=path, variant=name, rc=rc, ms=f'{ms:.1f}', **{k: d.get(k, np.nan) for k in KEEP}))

    meas('J', cppbox.jpeg_luma_u8(jpg, Rd), 0.0)
    lumas = {}
    for name in DEMOS:
        t0 = time.perf_counter()
        if name == 'WN':
            try:
                y = wiener_luma(path, Rd, None)
            except Exception as e:  # noqa: the denoiser needs a dark strip and a Frame Noise slope
                print('WN skip', path, e, flush=True)
                continue
        else:
            m, cfa, wy = mosaic(path, Rd, (15 | PRUNE_HF) if name == 'PMHC' else 15)
            r, g, b = {'PMHC': malvar, 'MHC': malvar, 'BIL': bilinear, 'HA': hamilton_adams}[name](m, cfa)
            y = wy[0] * r + wy[1] * g + wy[2] * b
        lumas[name] = (y, 1e3 * (time.perf_counter() - t0))
    for name, (y, ms) in lumas.items():
        for s in SHARP:
            t0 = time.perf_counter()
            img = finish(y, s)
            meas(f'{name}_{s}', img, ms + 1e3 * (time.perf_counter() - t0))
    return out


KEEP = (
    'noise_sigma',
    'es_q50',
    'es_q75',
    'tiles',
    'p_sharp',
    'es_c50',
    'es_n50',
    'ob_q25',
    'ob_med',
    'ob_n',
    'tiles_c',
    'hf_n',
    'tx_ok',
    'p_tex',
)


def run(outp, bursts):
    import m1_models as M1
    import v3lib as L

    S, _, _ = M1.load()
    mv = {r['path']: r for r in csv.DictReader(open(os.path.join(L.RN, 'merged854', 'merged_v2.csv')))}
    sel = np.ones(len(S['grp']), bool) if bursts == ['all'] else np.isin(S['grp'], bursts)
    # frames of the named bursts first, so a partial run already covers them
    done = set()
    if os.path.exists(outp):
        done = {r['path'] for r in csv.DictReader(open(outp))}
    fh = open(outp, 'a', newline='')
    wr = None
    for i in np.where(sel)[0]:
        p = S['path'][i]
        if p in done:
            continue
        r = mv[p]
        box = tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1'))
        try:
            rows = frame_rows(p, box, float(S['iso'][i]))
        except Exception as e:  # noqa
            print('ERR', p, repr(e), flush=True)
            continue
        if wr is None:
            wr = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            if not done:
                wr.writeheader()
        wr.writerows(rows)
        fh.flush()
    fh.close()


# ---------------------------------------------------------------- synthetic self-test -----------------------------------
def self_test():
    """A tilted step edge blurred by a Gaussian of sigma 1.0 sensor px, mosaicked (RGGB, grey scene so all colours equal),
    Poisson-Gaussian noise; check each demosaic returns the edge with its 10-90 % width close to the truth, and that RL with
    the true PSF narrows it. Prints the 10-90 % width (sensor px) along x averaged over rows, and the flat-area noise."""
    rng = np.random.default_rng(1)
    h, w = 96, 96
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    d = (xx - w / 2) + 0.1 * (yy - h / 2)  # edge tilted ~6 deg so the CFA phase varies along it
    sig = 1.0
    # erf-like step without scipy: integrate the Gaussian numerically on a fine grid
    t = np.linspace(-8, 8, 4001)
    cdf = np.cumsum(np.exp(-0.5 * (t / sig) ** 2))
    cdf /= cdf[-1]
    scene = 0.1 + 0.3 * np.interp(d, t, cdf)
    cfa = np.array([[0, 1], [1, 2]])[yy.astype(int) % 2, xx.astype(int) % 2]
    gain = 4000.0  # electrons per unit: shot noise sd = sqrt(v / gain)
    noisy = rng.poisson(scene * gain) / gain + rng.normal(0, 0.002, scene.shape)

    def width(img):
        ws = []
        for row in img[20:-20]:
            a = (row - row[5]) / (row[-6] - row[5])
            ws.append(
                np.interp(0.9, np.maximum.accumulate(a[10:-10]), np.arange(10, w - 10))
                - np.interp(0.1, np.maximum.accumulate(a[10:-10]), np.arange(10, w - 10))
            )
        return float(np.median(ws))

    truth = 2 * 1.2816 * sig
    print(f'truth 10-90 width {truth:.2f} sensor px')
    for name, fn in (('BIL', bilinear), ('MHC', malvar), ('HA', hamilton_adams)):
        _, g, _ = fn(scene, cfa)
        _, gn, _ = fn(noisy, cfa)
        flat = gn[10:-10, 5:30]
        print(
            f'{name}: clean width {width(g):.2f}, noisy width {width(gn):.2f}, flat sd {flat.std():.4f}'
            f' (mosaic sd {noisy[10:-10, 5:30].std():.4f})'
        )
    _, g, _ = hamilton_adams(scene, cfa)
    print(f'HA + RL(sigma {RL_SIGMA}, {RL_ITERS} it): clean width {width(richardson_lucy(g)):.2f}')
    print(
        f'HA + USM(sigma {USM_SIGMA}, k {USM_AMOUNT}): clean width {width(usm(g)):.2f} (overshoot shrinks the 10-90 width)'
    )
    _, gn, _ = hamilton_adams(noisy, cfa)
    print(
        f'flat sd after RL {richardson_lucy(gn)[10:-10, 5:30].std():.4f}, after USM {usm(gn)[10:-10, 5:30].std():.4f}'
    )


if __name__ == '__main__':
    if sys.argv[1] == '--test':
        self_test()
    else:
        run(sys.argv[1], sys.argv[2:])
