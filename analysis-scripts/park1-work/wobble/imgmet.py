"""Image metrics for moire / glare, per still, from the full-size JPEG (CR3 embedded JPEG via af_bird.read_cr3,
or the in-camera JPG for batch15). Read-only on the SSD.
Regions (screen geometry from the af_bird cache homography):
  afbox  : the camera's AF box (first box), padded to >= 160 px
  eye    : square of 0.4 body heights (>= 48 px) at the bird's eye
  bgup   : background patch 0.8 body heights wide, centred 1.3 body heights above the bird box top (same screen column
           = same depth as the bird)
  strip_h: focus strip at the head's screen column (+-0.015 of the width) = the head's depth
  strip_f: focus strip at the strip reading (the in-focus column)
  band_h : barcode band (black background with cells) at the head's column
  bgrow  : 9 background patches on a row at v = 0.30, u = 0.1 .. 0.9 (fixed screen positions; depth varies with u)
Metrics per region: mean luminance, p2/p5/p95/p98, contrast (p98-p2)/(p98+p2), chroma HF = RMS of Cb/Cr minus a
Gaussian blur (sigma 4 px) over mean luminance (colour moire / fringing), grid = spectral amplitude of luminance in
+-20 % around the expected monitor pixel pitch (from the homography Jacobian; 2560 px across the screen) over the
mean (how sharply the pixel grid is resolved), beat = luminance spectral amplitude at periods 6-30 px (moire beats,
also real content), pitch_x / pitch_y = expected grid period in image px (< 2 = beyond Nyquist, aliased).
python3 imgmet.py SAMPLE.csv OUT.pkl [-j 12]"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import io, os, sys, json

sys.path.insert(0, PATHS.REPO)
import numpy as np, pandas as pd
from PIL import Image
from concurrent.futures import ProcessPoolExecutor
from core import af_bird
from lib import SSD, R, FN, W

MON_PX = 2560


def gblur(a, s=4.0):
    r = int(3 * s)
    x = np.arange(-r, r + 1)
    k = np.exp(-0.5 * (x / s) ** 2)
    k /= k.sum()
    p = np.pad(a, r, mode='reflect')
    p = np.apply_along_axis(lambda v: np.convolve(v, k, mode='valid'), 1, p)
    return np.apply_along_axis(lambda v: np.convolve(v, k, mode='valid'), 0, p)


def region_metrics(rgb, px, py):
    if rgb.shape[0] < 24 or rgb.shape[1] < 24:
        return {}
    a = rgb.astype(float)
    Y = 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]
    cb = a[..., 2] - Y
    cr = a[..., 0] - Y
    m = max(Y.mean(), 1.0)
    q = np.percentile(Y, [2, 5, 50, 95, 98])
    out = dict(
        mean=Y.mean(), p2=q[0], p5=q[1], p50=q[2], p95=q[3], p98=q[4], contrast=(q[4] - q[0]) / max(q[4] + q[0], 1)
    )
    # chroma high-pass (sigma 4 px) on a crop limited to 256 px for speed
    c = slice(0, min(256, a.shape[0])), slice(0, min(256, a.shape[1]))
    hb = cb[c] - gblur(cb[c])
    hr = cr[c] - gblur(cr[c])
    out['chroma_hf'] = np.sqrt((hb**2 + hr**2).mean()) / m
    # spectra (Hann window), 1-D averaged along rows (x) and columns (y)
    Yc = Y[c] - Y[c].mean()
    ny, nx = Yc.shape
    wx, wy = np.hanning(nx), np.hanning(ny)
    sx = np.abs(np.fft.rfft(Yc * wx[None, :], axis=1)).mean(0) / (wx.sum() / 2)
    sy = np.abs(np.fft.rfft(Yc * wy[:, None], axis=0)).mean(1) / (wy.sum() / 2)
    fx = np.fft.rfftfreq(nx)
    fy = np.fft.rfftfreq(ny)

    def band(s, f, p):
        if not np.isfinite(p) or p <= 0:
            return np.nan
        f0 = 1 / p
        if f0 > 0.5:  # beyond Nyquist: aliased frequency
            f0 = abs(f0 - round(f0))
        mk = (f >= f0 / 1.2) & (f <= f0 * 1.2) & (f > 0.02)
        return s[mk].max() / m if mk.any() else np.nan

    out['grid_x'] = band(sx, fx, px)
    out['grid_y'] = band(sy, fy, py)
    mk = (fx >= 1 / 30) & (fx <= 1 / 6)
    out['beat_x'] = sx[mk].mean() / m
    mk = (fy >= 1 / 30) & (fy <= 1 / 6)
    out['beat_y'] = sy[mk].mean() / m
    out['pitch_x'] = px
    out['pitch_y'] = py
    return out


def crop(full, cx, cy, hw, hh):
    H_, W_ = full.shape[:2]
    x0, x1 = int(max(0, cx - hw)), int(min(W_, cx + hw))
    y0, y1 = int(max(0, cy - hh)), int(min(H_, cy + hh))
    return full[y0:y1, x0:x1]


def pitch(Hm, aspect, u, v):
    e = 1e-3
    p0 = af_bird.apply(Hm, [(u, v)])[0]
    pu = af_bird.apply(Hm, [(u + e, v)])[0]
    pv = af_bird.apply(Hm, [(u, v + e)])[0]
    return np.hypot(*(pu - p0)) / e / MON_PX, np.hypot(*(pv - p0)) / e / (MON_PX / aspect)


def one(args):
    b, f, info = args
    try:
        path = SSD + b + '/' + f
        if f.upper().endswith('.CR3'):
            _, jpg = af_bird.read_cr3(path)
        else:
            jpg = open(path, 'rb').read()
        full = np.asarray(Image.open(io.BytesIO(jpg)).convert('RGB'))
        Hm = np.array(info['H'])
        asp = info['aspect']
        Hinv = np.linalg.inv(Hm)
        res = dict(batch=b, file=f, img_w=full.shape[1])
        bp = info.get('bird_px') or 100
        ex, ey = info.get('eye_x'), info.get('eye_y')
        if ex is not None and np.isfinite(ex):
            ue, ve = af_bird.apply(Hinv, [(ex, ey)])[0]
            px, py = pitch(Hm, asp, ue, ve)
            h = max(24, 0.2 * bp)
            for k, v in region_metrics(crop(full, ex, ey, h, h), px, py).items():
                res['eye_' + k] = v
            bb = info.get('bird_box')
            if bb:
                x0, y0, x1, y1 = bb
                cx, cy = (x0 + x1) / 2, y0 - 1.3 * bp
                uu, vv = af_bird.apply(Hinv, [(cx, cy)])[0]
                if vv > 0.06:
                    px2, py2 = pitch(Hm, asp, uu, vv)
                    for k, v in region_metrics(crop(full, cx, cy, 0.4 * bp, 0.4 * bp), px2, py2).items():
                        res['bgup_' + k] = v
            # strip at the head column; barcode band at the head column
            for nm, uc in (('strip_h', ue), ('strip_f', info.get('focus_u'))):
                if uc is None or not np.isfinite(uc):
                    continue
                q = af_bird.apply(Hm, [(uc - 0.015, 0.014), (uc + 0.015, 0.036)])
                sub = full[int(min(q[:, 1])) : int(max(q[:, 1])), int(min(q[:, 0])) : int(max(q[:, 0]))]
                spx, spy = pitch(Hm, asp, uc, 0.025)
                for k, v in region_metrics(sub, spx, spy).items():
                    res[nm + '_' + k] = v
            band = info.get('band') or 0.11
            q = af_bird.apply(Hm, [(ue - 0.03, 1 - band + 0.01), (ue + 0.03, 0.995)])
            sub = full[int(min(q[:, 1])) : int(max(q[:, 1])), int(min(q[:, 0])) : int(max(q[:, 0]))]
            if sub.size:
                Yb = sub.astype(float) @ np.array([0.299, 0.587, 0.114])
                res['band_h_p5'] = np.percentile(Yb, 5)
                res['band_h_p25'] = np.percentile(Yb, 25)
                res['band_h_p95'] = np.percentile(Yb, 95)
        boxes = info.get('boxes') or []
        if len(boxes) >= 1:
            x0, y0, x1, y1 = boxes[0]
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            hw = max(80, (x1 - x0) / 2)
            hh = max(80, (y1 - y0) / 2)
            ub, vb = af_bird.apply(Hinv, [(cx, cy)])[0]
            px, py = pitch(Hm, asp, ub, vb)
            for k, v in region_metrics(crop(full, cx, cy, hw, hh), px, py).items():
                res['afbox_' + k] = v
            res['afbox_u'] = ub
        # background row: fixed screen positions
        for j, uu in enumerate(np.linspace(0.1, 0.9, 9)):
            c = af_bird.apply(Hm, [(uu, 0.30)])[0]
            px, py = pitch(Hm, asp, uu, 0.30)
            rm = region_metrics(crop(full, c[0], c[1], 64, 64), px, py)
            for k in ('chroma_hf', 'grid_x', 'grid_y', 'beat_x', 'contrast', 'p5', 'mean', 'pitch_x'):
                res[f'row{j}_{k}'] = rm.get(k, np.nan)
        # glare along the barcode band: black level at 9 columns
        band = info.get('band') or 0.11
        for j, uu in enumerate(np.linspace(0.1, 0.9, 9)):
            q = af_bird.apply(Hm, [(uu - 0.02, 1 - band + 0.01), (uu + 0.02, 0.995)])
            sub = full[int(min(q[:, 1])) : int(max(q[:, 1])), int(min(q[:, 0])) : int(max(q[:, 0]))]
            if sub.size:
                res[f'band{j}_p5'] = np.percentile(sub.astype(float) @ np.array([0.299, 0.587, 0.114]), 5)
        return res
    except Exception as ex:
        return dict(batch=b, file=f, error=repr(ex))


def load_info(pairs):
    """(batch, file) -> geometry + bird info from the af_bird cache and frames CSV."""
    out = {}
    need = {}
    for b, f in pairs:
        need.setdefault(b, set()).add(f)
    for b, fs in need.items():
        cr = json.load(open(f'{R}cr3/{b}/{FN[b]}_cache.json'))
        df = pd.read_csv(f'{R}cr3/{b}/{FN[b]}_frames.csv', low_memory=False).set_index('file')
        for v in cr.values():
            f = v['file']
            if f not in fs:
                continue
            r = df.loc[f]
            bb = [int(x) for x in str(r.bird_box).split(',')] if isinstance(r.bird_box, str) else None
            band = v['_d'].get('band') if v.get('_d') else None
            out[(b, f)] = dict(
                H=v['_H'],
                aspect=v['_aspect'],
                boxes=v.get('_boxes'),
                bird_px=r.bird_px,
                eye_x=r.eye_x,
                eye_y=r.eye_y,
                bird_box=bb,
                focus_u=r.focus_u,
                band=band,
            )
    return out


if __name__ == '__main__':
    smp = pd.read_csv(sys.argv[1])
    outp = sys.argv[2]
    nj = int(sys.argv[sys.argv.index('-j') + 1]) if '-j' in sys.argv else 12
    pairs = list(dict.fromkeys(zip(smp.batch, smp.file)))
    info = load_info(pairs)
    jobs = [(b, f, info[(b, f)]) for b, f in pairs if (b, f) in info]
    print('stills', len(jobs), flush=True)
    res = []
    with ProcessPoolExecutor(nj) as ex:
        for k, r in enumerate(ex.map(one, jobs, chunksize=4)):
            res.append(r)
            if k % 500 == 0:
                print(k, flush=True)
    pd.DataFrame(res).to_pickle(outp)
    print('done', len(res))
