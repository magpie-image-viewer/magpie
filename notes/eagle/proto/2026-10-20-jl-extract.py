#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). JPEG vs RAW box below ISO 1600: extract the greys of every pair crop.
"""Pass 1 of the JPEG-vs-RAW low-ISO study. For every frame of the Pair Rating bursts below an ISO cut, on the judged 480 px
crop (registered as field/pairscore.score_burst does), keep:

  meta    the merged14 inputs of the shipped path (track.measure on the crop: RAW Box fa_p / fa_tile75 / es_n50, x_E, sn_ref,
          Empty Target td, the noise line) and the embedded JPEG box readings (library p with the Diffraction Correction,
          fa_tile75, es_n50), exactly as 2026-10-19-m14-score.py keeps them (its score code is imported, lite mode)
  arrays  (npz per frame, in scratch) over the RAW Box decode region Rd = rawgate.box_region(box) (box plus 32 px):
            J      the embedded JPEG's grey (tjdec.decode_gray, uint8): what the JPEG box measures
            y_shr  linear camera-matrix luma of the shipped RAW Box grey (full decode, finest wavelet level shrunk by the
                   noise model, Malvar-He-Cutler demosaic), float32, before the Scoring Tone
            y_full the same luma from the full decode without the shrink
            y_bil  the same luma with a bilinear demosaic of the full decode (demosaic ablation)
          and bx, the box in Rd px.

The RAW-to-JPEG pixel map is the runtime's: JPEG px (x, y) = sensor px (x + crop_left, y + crop_top), no scale, no warp.

Labels: none read here except the frame lists of the pick copies (the owner's picks, HUMAN, are read by the eval proto).
usage: jl-extract.py --set NAME=picks.csv ... --root [SET=]DIR ... --out DIR [--iso-max 1599]"""

import argparse
import importlib.util
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


M14 = _load('m14score', os.path.join(HERE, '2026-10-19-m14-score.py'))  # patches rawgate._noise_read (LAST_READ)
import validate as V  # noqa: E402


def bilinear_luma(win, cw, bk, gain, wy):
    """luma of a uint16 window with a bilinear demosaic (same black, gain and luma weights as rawcrop._luma_np).
    win: (h + 2 PAD, w + 2 PAD); returns the interior (h, w) float32"""
    from field import rawcrop

    P = rawcrop.PAD
    ys, xs = np.arange(win.shape[0]) % 2, np.arange(win.shape[1]) % 2
    cfa = cw[ys[:, None], xs[None, :]]
    m = np.maximum(win.astype(np.float32) - bk[cfa], 0) * gain[cfa]
    h, w = win.shape[0] - 2 * P, win.shape[1] - 2 * P
    out = []
    for c in range(3):  # per colour: normalised 3 x 3 box of the samples of that colour (bilinear on the Bayer lattice)
        mask = (cfa == c).astype(np.float32)
        k = np.array([[1, 2, 1], [2, 4, 2], [1, 2, 1]], np.float32)
        num = np.zeros((h, w), np.float32)
        den = np.zeros((h, w), np.float32)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                sl = (slice(P + dy, P + dy + h), slice(P + dx, P + dx + w))
                num += k[dy + 1, dx + 1] * (m * mask)[sl]
                den += k[dy + 1, dx + 1] * mask[sl]
        out.append(num / np.maximum(den, 1e-6))
    return wy[0] * out[0] + wy[1] * out[1] + wy[2] * out[2]


def lumas(path, Rd, rd):
    """(y_shr, y_full, y_bil) linear lumas of the JPEG-pixel region Rd from the shared decode of the noise read rd
    (rawgate._noise_read with box_read), as rawcrop.box_grey builds the shipped one"""
    from field import rawcrop

    inf, est, obv = rd['inf'], rd['est'], rd['obv']
    black = inf['black']
    read = rd.get('box_read')
    f0 = rawcrop._frame(path)
    m0 = f0.meta
    X0, Y0, X1, Y1 = rawcrop.shrink_box(Rd, m0['crop'], m0['size'])
    if read is None:
        read = (rawcrop.sensor(path, X0, Y0, X1, Y1), (X0, Y0))
    arr, (rx0, ry0) = read
    win = arr[Y0 - ry0 : Y1 - ry0, X0 - rx0 : X1 - rx0]
    sh = rawcrop.shrink_mosaic(
        win, (X0, Y0), m0['ph'], black, [float(v) for v in obv], float(est['a']), rawcrop.BOX_SHRINK
    )
    y_shr = rawcrop.luma(path, Rd, black=black, mosaic=(sh, (X0, Y0)))
    y_full = rawcrop.luma(path, Rd, black=black, mosaic=(np.ascontiguousarray(win), (X0, Y0)))
    # bilinear: the same black / gain / weights as rawcrop.luma
    cl, ct = m0['crop'][:2]
    P = rawcrop.PAD
    sx0, sy0, sx1, sy1 = Rd[0] + cl - P, Rd[1] + ct - P, Rd[2] + cl + P, Rd[3] + ct + P
    w2 = win[sy0 - Y0 : sy1 - Y0, sx0 - X0 : sx1 - X0]
    bl = np.array([black[0], black[1], black[3], black[2]], np.float32)
    cw = np.asarray(m0['ph'])[np.arange(sy0, sy0 + 2)[:, None] % 2, np.arange(sx0, sx0 + 2)[None, :] % 2]
    gain = (m0['wb'] / (m0['white'] - bl.mean())).astype(np.float32)
    wy = np.array([0.299, 0.587, 0.114], np.float32) @ m0['rgb_cam']
    y_bil = bilinear_luma(w2, cw, bl[:3], gain, wy)
    return y_shr, y_full, y_bil


def lens_tags(path):
    """picture-style and lens-correction maker-note tags (exiftool, read only) -> dict"""
    import subprocess

    tags = (
        'LensModel FocalLength FNumber Quality PictureStyle Sharpness UnsharpMaskFineness UnsharpMaskThreshold '
        'PeripheralLightingSetting ChromaticAberrationSetting DistortionCorrectionSetting DigitalLensOptimizerSetting '
        'HighISONoiseReduction'
    ).split()
    try:
        out = subprocess.run(
            ['exiftool', '-fast', '-j', '-n'] + ['-' + t for t in tags] + [path], capture_output=True, timeout=60
        )
        return json.loads(out.stdout)[0]
    except Exception as e:
        return dict(error=str(e))


def do_burst(paths, crop, reg, outdir, ck):
    from field import pairscore, rawgate, tjdec

    recs = M14.score_burst(paths, crop, reg, True)  # shipped inputs (lite: no lum / xs / GD / BO)
    x0, y0, side = (int(v) for v in crop.split(','))
    frames = []
    for k, p in enumerate(paths):
        rec = recs[k]
        fr = dict(name=os.path.basename(p), base=rec, npz=None)
        frames.append(fr)
        if rec.get('raw') is None:
            continue
        try:
            row, jpg, _af, (cl, ct) = pairscore.frame_row(p)
            dy, dx = reg[k]
            sx, sy = x0 + 2 * int(dx), y0 + 2 * int(dy)
            box = (sx - cl, sy - ct, sx - cl + side, sy - ct + side)
            M14.LAST_READ.clear()
            ro = {}
            m = pairscore._read(p, jpg, row, box, ro)  # re-run to get this frame's LAST_READ (same values as rec)
            rd = dict(M14.LAST_READ)
            if m is None or rd.get('inf') is None:
                continue
            W, H, _ = tjdec.header(jpg)
            cw, ch = rd['inf']['crop'][2], rd['inf']['crop'][3]
            reg_ = rawgate.box_region(box, cw, ch)
            if reg_ is None:
                continue
            Rd, _ib, bx = reg_
            J = tjdec.decode_gray(jpg, Rd)
            y_shr, y_full, y_bil = lumas(p, Rd, rd)
            fn = f'{len(os.listdir(outdir))}.npz'
            np.savez(os.path.join(outdir, fn), J=J, y_shr=y_shr, y_full=y_full, y_bil=y_bil)
            fr.update(
                npz=fn,
                Rd=list(Rd),
                bx=list(bx),
                jpg_wh=[W, H],
                crop=list(rd['inf']['crop']),
                iso=row.get('iso'),
                row={k2: row.get(k2) for k2 in ('iso', 'fnum', 'fl', 'sensor_diag', 'img_w', 'img_h', 'exp_s')},
                a=float(rd['est']['a']),
                tags=lens_tags(p),
            )
        except Exception as e:
            fr['error'] = repr(e)
    return frames


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--set', action='append', default=[])
    ap.add_argument('--root', action='append', default=[])
    ap.add_argument('--out', required=True)
    ap.add_argument('--iso-max', type=float, default=1599)
    a = ap.parse_args()
    from field import pairscore

    os.makedirs(os.path.join(a.out, 'npz'), exist_ok=True)
    meta_p = os.path.join(a.out, 'meta.json')
    meta = json.load(open(meta_p)) if os.path.isfile(meta_p) else {}
    for spec in a.set:
        sname, path = spec.split('=', 1)
        for (key, crop), g in V.read_picks(path, sname).items():
            ck = f'{sname}|{key}|{crop}'
            if ck in meta:
                continue
            names = g['names']
            paths = [V.find(a.root, key, n, sname) for n in names]
            if any(p is None for p in paths):
                print('missing frames, left out:', ck, flush=True)
                continue
            try:
                iso = pairscore.frame_row(paths[0])[0].get('iso')
            except Exception:
                iso = None
            if iso is None or float(iso) > a.iso_max:
                continue
            t0 = time.perf_counter()
            fr = do_burst(paths, crop, [g['reg'][n] for n in names], os.path.join(a.out, 'npz'), ck)
            meta[ck] = dict(iso=iso, names=names, frames=fr)
            print(f'{ck}: {len(names)} frames, {time.perf_counter() - t0:.0f} s, iso {iso}', flush=True)
            with open(meta_p + '.new', 'w', encoding='utf-8') as f:
                json.dump(meta, f)
            os.replace(meta_p + '.new', meta_p)


if __name__ == '__main__':
    main()
