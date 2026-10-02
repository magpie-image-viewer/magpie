"""Glare / IPS-glow check: per batch, the per-pixel median of ~15 stills rectified to screen coordinates (bird removed by the
median). A reflection of a lamp/window or IPS glow is static on the screen and survives the median. Also the raw frame
(outside the screen) for context. -> glare_<batch>.png, glare_montage.png"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, io, json

sys.path.insert(0, '.')
sys.path.insert(0, PATHS.REPO)
from vlib import *
from PIL import Image
from core import af_bird

S = pd.read_pickle('S.pkl')
GW, GH = 640, 320
tiles = []
for b in BATCHES:
    g = S[(S.batch == b)]
    pick = g.iloc[np.linspace(0, len(g) - 1, 15).astype(int)]
    cr = json.load(open(R + 'cr3/' + b + '/' + CSV[b].replace('_frames.csv', '_cache.json')))
    geo = {v['file']: v for v in cr.values() if v.get('file') in set(pick.file)}
    stack = []
    raw0 = None
    for f in pick.file:
        v = geo.get(f)
        if not v or not v.get('_H'):
            continue
        data = af_bird.read_cr3(SSD + b + '/' + f)[1] if f.endswith('.CR3') else open(SSD + b + '/' + f, 'rb').read()
        im = Image.open(io.BytesIO(data))
        W0, H0 = im.size
        im.draft('RGB', (W0 // 8, H0 // 8))
        im = im.convert('RGB')
        a = np.asarray(im).astype(float)
        sc = a.shape[1] / W0
        Hm = np.diag([sc, sc, 1]) @ np.array(v['_H'])
        uu, vv = np.meshgrid((np.arange(GW) + 0.5) / GW, (np.arange(GH) + 0.5) / GH)
        p = af_bird.apply(Hm, np.c_[uu.ravel(), vv.ravel()])
        x = np.clip(np.round(p[:, 0]).astype(int), 0, a.shape[1] - 1)
        y = np.clip(np.round(p[:, 1]).astype(int), 0, a.shape[0] - 1)
        stack.append(a[y, x].reshape(GH, GW, 3))
        if raw0 is None:
            raw0 = a
    med = np.median(np.array(stack), axis=0)
    Y = med @ np.array([0.299, 0.587, 0.114])
    # background region (v 0.1-0.8, excluding the strip and band): luminance by column fifth and row third
    bg = Y[int(0.1 * GH) : int(0.8 * GH)]
    cols = [bg[:, int(k * GW / 5) : int((k + 1) * GW / 5)].mean() for k in range(5)]
    rows_ = [bg[int(k * bg.shape[0] / 3) : int((k + 1) * bg.shape[0] / 3)].mean() for k in range(3)]
    band = Y[int(0.88 * GH) :]
    bk = [np.percentile(band[:, int(k * GW / 5) : int((k + 1) * GW / 5)], 5) for k in range(5)]
    # high-pass residual of the background: local bright blobs
    from numpy.fft import fft2, ifft2, fftfreq

    ky = fftfreq(bg.shape[0])[:, None]
    kx = fftfreq(bg.shape[1])[None, :]
    sm = np.real(ifft2(fft2(bg) * np.exp(-2 * (np.pi * 12) ** 2 * (kx**2 + ky**2))))
    print(
        f'{b:8} n {len(stack)}: background mean by column fifth (u 0->1) {np.round(cols, 1)}; by row third {np.round(rows_, 1)}; '
        f'band black p5 by fifth {np.round(bk, 1)}; max local excess over 12-px smooth {np.max(bg - sm):.1f}'
    )
    Image.fromarray(np.clip(med, 0, 255).astype(np.uint8)).save(f'glare_{b}.png')
    # contrast-stretched version to make faint glare visible
    st = np.clip((Y - np.percentile(Y, 1)) / (np.percentile(Y, 99) - np.percentile(Y, 1)) * 255, 0, 255)
    tiles.append(np.clip(med, 0, 255).astype(np.uint8))
    tiles.append(np.repeat(st[..., None], 3, 2).astype(np.uint8))
mont = np.concatenate([np.concatenate(tiles[i : i + 2], axis=1) for i in range(0, len(tiles), 2)], axis=0)
Image.fromarray(mont).resize((mont.shape[1] // 2, mont.shape[0] // 2)).save('glare_montage.png')
