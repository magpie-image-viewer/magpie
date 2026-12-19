# SPDX-License-Identifier: GPL-3.0-or-later
"""web/tests/ref_noise.py - the native matched noise of the Blur scale (field/blurscale.py noise_model, frame_noise,
white_noise, add_noise) for web/tests/noise_check.mjs.

    python web/tests/ref_noise.py DIR FOLDER_JSON OUT [N]
    python web/tests/ref_noise.py --gen OUT      generated regions (flat, clipped, small, two levels, few tiles, ties)

N frames of DIR (rows of the native /api/folder reply FOLDER_JSON, as ref_swatch.py picks them; up to 3 rows without an
AF box are added: their model is taken around the image centre). Per frame: the decoded 512 px region (frame_noise,
tjdec.decode at scale 1 as the viewer), the YCbCr planes, the kernels' outputs (sharp.local_range, focus_abs._gblur),
every intermediate of noise_model (block masks and means, the quantiles, own, the level curve, the picked tiles, the
grain spectrum, c) and its result, which must equal blurscale.noise_model's. Then the noisy swatches: the frame as the
target, the next frame's crop as the reference (and the star pattern), with white_noise of a seed from the frame name
(stored: the check feeds it in). OUT.json holds the index, OUT.bin the bytes."""

import hashlib
import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ref_swatch import Out

import af_viewer as av
from field import blurscale as bs
from field import cppbox, focus_abs, native, sharp, tjdec

REPS = (0.75, 2.25, 4.5, 6.0)


def rows(folder_json, n):
    j = json.load(open(folder_json))
    rr = j['frames'] if isinstance(j, dict) else j
    good = [fr for fr in rr if not fr.get('error') and av.parse_box(fr.get('af_boxes'))]
    step = max(1, len(good) // n)
    out = good[::step][:n]
    nobox = [fr for fr in rr if not fr.get('error') and not av.parse_box(fr.get('af_boxes'))][:3]
    return out, nobox


def sn_of(fr):
    sn = av.fnum(fr.get('fa_sn'))
    return sn if math.isfinite(sn) and sn > 0 else None


def model_steps(rgb, box, sn, orientation, w):
    """noise_model step by step (the same code), with its intermediates"""
    T = bs.NOISE_T
    ycc = rgb.astype(np.float32) @ bs.YCC.T.astype(np.float32)
    y = ycc[..., 0]
    e = dict(shape=list(rgb.shape), ycc=w.put(ycc.astype(np.float32)))
    H, W = (y.shape[0] // T) * T, (y.shape[1] // T) * T
    e['HW'] = [H, W]
    if H < 2 * T or W < 2 * T:
        e['none'] = 'small'
        return e
    b = lambda a: a[:H, :W].reshape(H // 16, 16, W // 16, 16)
    ok = focus_abs.unclipped_blocks(y, H, W)
    e['ok'] = w.put(ok.astype(np.uint8))
    if not ok.any():
        e['none'] = 'clipped'
        return e
    lr = sharp.local_range(y)
    gb = focus_abs._gblur(y, 1.0)
    e['lr'], e['gb'] = w.put(np.asarray(lr, np.float32)), w.put(np.asarray(gb, np.float64))
    rb = b(lr).mean((1, 3))
    hb = b(y - gb).std((1, 3)) / 0.62
    mb = b(y).mean((1, 3))
    e['rb'], e['hb'], e['mb'] = w.put(rb.astype(np.float32)), w.put(hb.astype(np.float64)), w.put(mb.astype(np.float32))
    assert rb.dtype == np.float32 and mb.dtype == np.float32 and hb.dtype == np.float64
    qg = np.quantile(rb[ok], bs.NOISE_FLAT_Q)
    gflat = ok & (rb <= qg)
    e['q_gflat'] = float(qg)
    bm = np.ones_like(ok)
    if box is not None:
        cy, cx = np.arange(H // 16) * 16 + 8, np.arange(W // 16) * 16 + 8
        bm = ((cy >= box[1]) & (cy <= box[3]))[:, None] & ((cx >= box[0]) & (cx <= box[2]))[None, :]
        if (bm & ok).sum() < 8:
            bm = np.ones_like(ok)
    m0 = ok & bm
    qo = np.quantile(rb[m0], 0.25)
    fm = m0 & (rb <= qo)
    e['q_own'] = float(qo)
    e['gflat'], e['bm'], e['fm'] = w.put(gflat.astype(np.uint8)), w.put(bm.astype(np.uint8)), w.put(fm.astype(np.uint8))
    own = float(np.median(hb[fm]))
    e['own'] = own
    if not own > 0:
        e['none'] = 'own'
        return e
    sn_in = sn
    sn = float(sn) if sn is not None and math.isfinite(float(sn)) and float(sn) > 0 else own
    e['sn'] = sn
    tb = T // 16
    nty, ntx = H // T, W // T
    okt = ok.reshape(nty, tb, ntx, tb).all((1, 3)).ravel()
    rt = rb.reshape(nty, tb, ntx, tb).mean((1, 3)).ravel()
    cand = np.flatnonzero(okt)
    e['rt'] = w.put(rt.astype(np.float32))
    if len(cand) >= 4:
        pick = cand[np.argsort(rt[cand])[: int(np.clip(len(cand) // 4, 4, 64))]]
        e['pick'] = [int(i) for i in pick]
        # a tie at the cut: the order of equal rt values decides which tiles are picked
        srt = np.sort(rt[cand])
        k = int(np.clip(len(cand) // 4, 4, 64))
        e['cut_tie'] = bool(k < len(srt) and srt[k] == srt[k - 1])
    m = bs.noise_model(rgb, box, sn_in, orientation)
    e['model'] = dict(
        psd=w.put(m['psd'].astype(np.float32)),
        xs=[float(v) for v in m['xs']],
        sig=[float(v) for v in m['sig']],
        sn=float(m['sn']),
        c=float(m['c']),
    )
    return e


def main(d, folder_json, out, n):
    assert tjdec.available and cppbox.load() is not None and tjdec.lib_decode is not None
    assert native.check(), native.reason  # local_range and _gblur: the C kernels the browser runs
    dec = lambda j, r: tjdec.decode(j, r, 1, gray=False)
    w = Out(out)
    good, nobox = rows(folder_json, n)
    k, _ = focus_abs._gkernel(1.0)
    idx = dict(
        dir=os.path.abspath(d),
        gk=[float(v) for v in k],
        gain_hp=w.put(bs._gain_hp().astype(np.float64)),
        ycc_inv=[float(v) for v in bs.YCC_INV.ravel()],
        hann=[float(v) for v in np.hanning(bs.NOISE_T)],
        frames=[],
        swatches=[],
    )
    models = {}
    for fr in good + nobox:
        name, box = fr['file'], av.parse_box(fr.get('af_boxes'))
        jpg = av.full_bytes(os.path.join(d, name))
        bx = box
        if bx is None:
            ww, hh = bs._jpeg_size(jpg)
            bx = (ww / 2, hh / 2, ww / 2, hh / 2)
        e = dict(file=name, box=box, orientation=fr.get('Orientation'), fa_sn=fr.get('fa_sn'))
        try:
            rgb, rx0, ry0 = bs._region(jpg, bx, bs.NOISE_REGION, dec, half_max=bs.NOISE_REGION // 2)
        except ValueError as x:
            e['error'] = str(x)
            idx['frames'].append(e)
            continue
        e['region'] = [rx0, ry0, rx0 + rgb.shape[1], ry0 + rgb.shape[0]]
        e['rgb'] = w.put(rgb)
        rb_ = (bx[0] - rx0, bx[1] - ry0, bx[2] - rx0, bx[3] - ry0)
        e['rbox'] = list(rb_)
        e.update(model_steps(rgb, rb_, sn_of(fr), fr.get('Orientation'), w))
        m = bs.frame_noise(jpg, box, fr.get('Orientation'), dec, sn_of(fr))
        if 'model' in e:
            assert m is not None and [float(v) for v in m['sig']] == e['model']['sig'], name
            models[name] = m
        else:
            assert m is None, name
        idx['frames'].append(e)
        w.f.flush()
    # noisy swatches: target frame i, reference the crop of frame i + 1 (and the star pattern)
    for i, fr in enumerate(good):
        t = models.get(fr['file'])
        if t is None:
            continue
        rf = good[(i + 1) % len(good)]
        rname, rbox = rf['file'], av.parse_box(rf.get('af_boxes'))
        mr = models.get(rname)
        rjpg = av.full_bytes(os.path.join(d, rname))
        seed = int(hashlib.sha1(fr['file'].encode()).hexdigest()[:8], 16)
        for size in (32, 96, 256):
            white = bs.white_noise(size, seed)
            s = dict(target=fr['file'], ref=rname, size=size, seed=seed, white=w.put(white), crop={}, star={})
            try:
                lin = bs.crop_reference(rjpg, rbox, size, rf.get('Orientation'), dec)
            except ValueError as x:
                s['crop_error'] = str(x)
                lin = None
            dias = (0, 0.75, 1.3, 2.25, 4.5, 6.0, 10.0, 28.0) if size == 96 else REPS
            if lin is not None:
                s['lin'] = w.put(lin.astype(np.float32))
                for dia in dias:
                    s['crop'][repr(dia)] = w.put(bs.swatch_rgb(lin, dia, size, dict(white=white, target=t, ref=mr)))
            if size == 96 or i % 4 == 0:
                plin = bs.pattern('star', size)
                for dia in REPS:
                    s['star'][repr(dia)] = w.put(bs.swatch_rgb(plin, dia, size, dict(white=white, target=t, ref=None)))
            s['ref_has_model'] = mr is not None
            idx['swatches'].append(s)
    json.dump(idx, open(out + '.json', 'w'))
    print(f"{len(idx['frames'])} frames, {len(idx['swatches'])} swatch sets -> {out}.json")


def gen(out, n=48):
    """generated regions for the paths real frames do not reach: flat (own 0: no model), clipped, too small, sizes that
    are not multiples of 32, boxes past the edges or none, two brightness levels (the level curve), a few unclipped
    tiles only (white spectrum), quantised values (ties of the tile ranges at the cut); each with a noisy star swatch"""
    w = Out(out)
    g = np.random.default_rng(11)
    idx = {'dir': '', 'frames': [], 'swatches': []}
    for i in range(n):
        kind = ['flat', 'clipped', 'small', 'noise', 'two', 'fewtiles', 'quant', 'gradient'][i % 8]
        h, ww = int(g.integers(64, 420)), int(g.integers(64, 420))
        if kind == 'small':
            h = int(g.integers(8, 63))
        base = np.full((h, ww, 3), float(g.uniform(20, 230)))
        if kind == 'flat':
            rgb = base
        elif kind == 'clipped':
            rgb = base * 0 + 255
        elif kind == 'two':
            base[:, : ww // 2] = 60
            base[:, ww // 2 :] = 190
            rgb = base + g.normal(0, float(g.uniform(0.5, 6)), (h, ww, 3))
        elif kind == 'fewtiles':
            rgb = base * 0 + 255
            rgb[:40, :40] = 120 + g.normal(0, 3, (40, 40, 3))
        elif kind == 'quant':
            rgb = base + g.integers(0, 2, (h, ww, 1))
        elif kind == 'gradient':
            rgb = base + np.linspace(-60, 60, ww)[None, :, None] + g.normal(0, 2, (h, ww, 3))
        else:
            rgb = base + g.normal(0, float(g.uniform(0.3, 8)), (h, ww, 3)) * np.array([1, 0.8, 1.3])
        rgb = np.clip(np.round(rgb), 0, 255).astype(np.uint8)
        box = None
        if i % 3:
            x0, y0 = float(g.uniform(-40, ww)), float(g.uniform(-40, h))
            box = (x0, y0, x0 + float(g.uniform(1, 300)), y0 + float(g.uniform(1, 300)))
        sn = [None, float(g.uniform(0.3, 3)), float('nan')][i % 3]
        ori = ['Horizontal (normal)', 'Rotate 90 CW', 'Rotate 270 CW', 'Rotate 180'][i % 4]
        e = {'file': f'gen{i}-{kind}', 'box': None, 'orientation': ori, 'fa_sn': None if sn is None or sn != sn else sn}
        e['shape'] = list(rgb.shape)
        e['rgb'] = w.put(rgb)
        e['rbox'] = list(box) if box is not None else None
        e.update(model_steps(rgb, box, sn, ori, w))
        idx['frames'].append(e)
        if 'model' in e:
            m = bs.noise_model(rgb, box, sn, ori)
            white = bs.white_noise(32, i)
            s = {
                'target': e['file'],
                'ref': e['file'],
                'size': 32,
                'seed': i,
                'white': w.put(white),
                'crop': {},
                'star': {},
            }
            for dia in REPS:
                s['star'][repr(dia)] = w.put(
                    bs.swatch_rgb(bs.pattern('star', 32), dia, 32, {'white': white, 'target': m, 'ref': None})
                )
            s['ref_has_model'] = False
            idx['swatches'].append(s)
    with open(out + '.json', 'w') as f:
        json.dump(idx, f)
    print(f"{len(idx['frames'])} generated regions -> {out}.json")


if __name__ == '__main__':
    if sys.argv[1] == '--gen':
        assert native.check(), native.reason
        gen(sys.argv[2])
        sys.exit(0)
    main(sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 24)
