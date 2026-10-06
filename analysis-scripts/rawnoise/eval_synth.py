# THROWAWAY: tests A (white-noise null) and B (synthetic blur ladder) of rawdetail_v2. Synthetic data only:
# no human labels. Usage: eval_synth.py <out.json> <iso> [reps]   (one ISO per process; run four in parallel)
import io
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import numpy as np
import rawdetail_v2 as R
from PIL import Image

from field import cr3, rawfeat_cpp

RN = os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'rawnoise')  # scratch area of this spike

SCAN = RN + '/review-5/scan.json'
S = [s for s in json.load(open(SCAN)) if len(s['boxes']) == 1]
LOWISO = [i for i, s in enumerate(S) if s['iso'] <= 250 and i not in (27, 73, 23)]
SCENES = [27, 73, 23] + LOWISO[:: max(1, len(LOWISO) // 6)][
    :6
]  # review-5 scenes (agent-judged sharp) + low-ISO frames (sharpness unchecked)
SIGMAS = [0.0, 0.5, 1.0, 1.5, 2.0, 3.0]
SIZES = [512, 240]
MEAN_G = 2500.0  # DN above black
WB = np.array([0.5, 1.0, 0.65])
PH = np.array([[0, 1], [1, 2]])  # colour of the RGGB cells (0 R, 1 G, 2 B)
PH4 = np.array([[0, 1], [2, 3]])  # R G1 / G2 B
A_PER_ISO = 2.6  # a = 2.6 ISO / 1000 (R5 Mark II, measured on real frames, noise_a_iso 2.58)
# ob read variances per colour (R G1 G2 B): real frames at ISO 1600 / 6400 / 12800; 25600 = 4 x 12800 (b ~ gain^2, assumed);
# 400: the ISO 1600 values (read noise in DN is flat at low ISO, assumed)
OBV = {
    400: (155, 149, 151, 196),
    1600: (155, 149, 151, 196),
    6400: (2049, 2032, 2028, 2524),
    12800: (8195, 7773, 7910, 10034),
    25600: (32780, 31092, 31640, 40136),
}
PAT = 0.05  # row / column pattern sd = PAT sqrt(b) DN (real strips: 0.3-0.8 DN at ISO 800-2000)


def scene(k, n):
    s = S[k]
    head, jpg = cr3.read_cr3(s['path'])
    im = Image.open(io.BytesIO(jpg)).convert('RGB')
    x0, y0, x1, y1 = s['boxes'][0]
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    m = 2 * n + 64
    a = np.asarray(im.crop((cx - m // 2, cy - m // 2, cx + m // 2, cy + m // 2)), np.float64) / 255
    lin = np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
    return lin.reshape(m // 2, 2, m // 2, 2, 3).mean((1, 3)) * WB


def blur(img, s):
    if s <= 0:
        return img
    H, W, _ = img.shape
    fy = np.fft.fftfreq(H)[:, None]
    fx = np.fft.rfftfreq(W)[None, :]
    g = np.exp(-2 * np.pi**2 * s * s * (fx * fx + fy * fy))
    return np.stack([np.fft.irfft2(np.fft.rfft2(img[..., c]) * g, s=(H, W)) for c in range(3)], -1)


def mosaic_clean(lin, n):
    c = lin[16 : 16 + n, 16 : 16 + n]
    m = np.empty((n, n))
    for r in range(2):
        for q in range(2):
            m[r::2, q::2] = c[r::2, q::2, PH[r, q]]
    return m * (MEAN_G / m[0::2, 1::2].mean())


def bmap(obv, shape):
    b = np.empty(shape)
    b[0::2, 0::2], b[0::2, 1::2], b[1::2, 0::2], b[1::2, 1::2] = obv
    return b


def noisy(s, a, obv, rng, pattern):
    """Poisson-Gaussian mosaic: poisson(s / a) a + N(0, b per colour) (+ row and column offsets at PAT sqrt(b))"""
    x = rng.poisson(np.maximum(s, 0) / a) * a + rng.standard_normal(s.shape) * np.sqrt(bmap(obv, s.shape))
    if pattern:
        sd = PAT * np.sqrt(np.mean(obv))
        x = x + rng.standard_normal((s.shape[0], 1)) * sd + rng.standard_normal((1, s.shape[1])) * sd
    return x.astype(np.float32)


def bundle(win, a, obv, iso, rng, pattern, strip_cols=64):
    strip = noisy(np.zeros((win.shape[0], strip_cols)), a, obv, rng, pattern)
    return dict(
        win=win,
        ph=PH,
        black=(0.0, 0.0, 0.0, 0.0),
        obv=obv,
        origin=(0, 0),
        iso=iso,
        strip=strip,
        strip_origin=(0, 0),
        fnum=None,
        pitch_um=None,
        a_frame=a,
        nf_frame=1.0,
    )


def call(win, a, obv, iso, rng, pattern):
    b = bundle(win, a, obv, iso, rng, pattern)
    o = R.compute(b, a=a, nf=1.0)
    f = rawfeat_cpp.lum_features(win, PH, (0.0, 0.0, 0.0, 0.0), obv, iso, origin=(0, 0), threads=1)
    row = {
        k: o[k]
        for k in (
            'z_REF',
            'z_B2',
            'r2',
            'state',
            'r2post_v2',
            'r2post_v2_sd',
            'raw_tr2',
            'raw_tz',
            'raw_sigma',
            'raw_sigma_lo',
            'raw_sigma_state',
            'raw_z_hi',
            'raw_tn',
        )
    }
    row.update(
        lum_r2post=float(f['lum_r2post']),
        lum_z2_log10=float(f['lum_z2_log10']),
        v1_z_B2=float(f['z_B2']),
        v1_z_REF=float(f['z_REF']),
    )
    return row


def main():
    out, iso = sys.argv[1], int(sys.argv[2])
    reps = int(sys.argv[3]) if len(sys.argv) > 3 else 20
    rng = np.random.default_rng(100 + iso)
    a = A_PER_ISO * iso / 1000
    obv = OBV[iso]
    rows = []
    t0 = time.time()
    for sc in SCENES:
        for n in SIZES:
            base = scene(sc, n)
            for sg in SIGMAS:
                clean = mosaic_clean(blur(base, sg), n)
                for pattern in (False, True):
                    for rep in range(reps):
                        r = call(noisy(clean, a, obv, rng, pattern), a, obv, iso, rng, pattern)
                        r.update(test='B', scene=sc, n=n, sigma=sg, iso=iso, rep=rep, pattern=pattern)
                        rows.append(r)
        print('scene', sc, '%.0f s' % (time.time() - t0), flush=True)
    # test A: white noise (flat mean) windows
    for n in SIZES:
        for pattern in (False, True):
            flat = np.full((n, n), MEAN_G)
            for rep in range(reps * 3):
                r = call(noisy(flat, a, obv, rng, pattern), a, obv, iso, rng, pattern)
                r.update(test='A', scene=-1, n=n, sigma=-1, iso=iso, rep=rep, pattern=pattern)
                rows.append(r)
    json.dump(rows, open(out, 'w'))
    print('done', len(rows), '%.0f s' % (time.time() - t0))


if __name__ == '__main__':
    main()
