"""Side-by-side crops of the shared noise-band frames, one labelled grid JPEG per frame, every panel at 100 %.

  python analysis-scripts/rawview/compare_crops.py [--out DIR] [--crop af|X,Y,SIZE] [--size N] [--all]
                                                   [--set noise_bands|near_miss]
                                                   [--bands ID,ID] [--quality Q] RENDERER [RENDERER ...]

The frames come from analysis-scripts/testsets/noise_bands.json (see analysis-scripts/testsets/README.md); the
primary frame of each band, or with --all its extra frames too (--bands keeps only the listed band ids). --set near_miss
uses the manifest's near-miss set instead: every frame of the park30sep bursts 23, 34 and 45 (needs MAGPIE_RAWS), the
title of each grid carrying the frame's tag (an af_field verdict, not a rating); --all has no effect there.

A RENDERER is NAME=SPEC or just SPEC (the name is then the spec). SPEC is one of
  jpeg       the camera's embedded full-size JPEG
  raw        the RAW view, full decode (field/rawrender.py render(path, False))
  rawp       the RAW view, pruned decode (field/rawrender.py render(path, True))
  rawv       the RAW view, full decode with the view pass (render(path, False, True))
  rawpv      the RAW view, pruned decode with the chroma-only view pass (render(path, True, True))
  MODULE:FUNC  any python callable func(path) -> uint8 RGB array (height x width x 3) of the frame's JPEG area
               (path is the CR3 file as a string); MODULE is imported from the python path, so run with
               PYTHONPATH set or give a file next to the repository root. An array of another size than the
               camera JPEG is cropped at the crop centre scaled by the size ratio.

--crop af (default): a square of --size pixels (default 512) centred on the AF box (the single box, or the union of
the in-focus boxes) in camera JPEG pixels. --crop X,Y,SIZE: a square of SIZE pixels centred on X,Y in the same
pixels. The window is moved to stay inside the image.

Output, under --out (default: MAGPIE_SCRATCH, else the system temp folder): <band id>[_<frame>].jpg per frame (a
title line with the band, ISO, frame name and crop window, then one panel per renderer under its name) and
index.html (every grid, in manifest order). Reads the CR3 files only. numpy and PIL only."""

import argparse
import html
import importlib
import io
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'fieldlib'))
import testsets

from field import cr3, paths

SIZE = 512  # default crop side in camera JPEG pixels
GAP = 8  # pixels between panels
LABEL_H = 28  # height of the label line over a panel
FONT_PX = 16  # label font size


def font():
    """the label font: PIL's default scalable font, or its bitmap font on a Pillow without size support"""
    try:
        return ImageFont.load_default(FONT_PX)
    except TypeError:
        return ImageFont.load_default()


def camera_jpeg(path):
    """RGB8 array of the camera's embedded full-size JPEG"""
    return np.asarray(Image.open(io.BytesIO(cr3.read_cr3(path)[1])).convert('RGB'))


def make_renderer(spec):
    """func(path) -> RGB8 array for a renderer spec (jpeg, raw, rawp, rawv, rawpv or MODULE:FUNC); ValueError for anything else"""
    if spec == 'jpeg':
        return camera_jpeg
    if spec in ('raw', 'rawp', 'rawv', 'rawpv'):
        from field import rawrender

        pruned, view_pass = spec in ('rawp', 'rawpv'), spec in ('rawv', 'rawpv')
        return lambda path: rawrender.render(path, pruned, view_pass)
    if ':' in spec:
        mod, func = spec.split(':', 1)
        return getattr(importlib.import_module(mod), func)
    raise ValueError("renderer %r: expected jpeg, raw, rawp, rawv, rawpv or MODULE:FUNC" % spec)


def af_centre(path):
    """(x, y, width, height): the measured AF box centre and the JPEG size of a CR3 frame, in JPEG pixels; ValueError
    when the frame has no AF box"""
    from field import fastframe, frame, meta, tjdec

    e, _, jpg = fastframe._meta(path, os.path.basename(path), False)
    w, h, _ = tjdec.header(jpg)
    mode, use, mbox = fastframe._use_box(meta.af_boxes(e, w, h), frame._in_focus_points(e), w, h)
    if mbox is None:
        raise ValueError('%s: no AF box (use --crop X,Y,SIZE)' % os.path.basename(path))
    return (mbox[0] + mbox[2]) / 2, (mbox[1] + mbox[3]) / 2, w, h


def window(cx, cy, size, w, h):
    """(x0, y0, x1, y1) of a size x size window centred on cx, cy, moved to lie inside a w x h image"""
    size = min(size, w, h)
    x0 = int(round(min(max(cx - size / 2, 0), w - size)))
    y0 = int(round(min(max(cy - size / 2, 0), h - size)))
    return x0, y0, x0 + size, y0 + size


def grid(title, panels, fnt):
    """one RGB8 image: a title line, then the (label, crop array) panels side by side with their labels"""
    n, s = len(panels), panels[0][1].shape[0]
    wd = n * s + (n - 1) * GAP
    im = Image.new('RGB', (wd, 2 * LABEL_H + s), (32, 32, 32))
    d = ImageDraw.Draw(im)
    d.text((4, 4), title, fill=(255, 255, 255), font=fnt)
    for i, (lab, a) in enumerate(panels):
        x = i * (s + GAP)
        d.text((x + 4, LABEL_H + 4), lab, fill=(255, 220, 80), font=fnt)
        im.paste(Image.fromarray(a), (x, 2 * LABEL_H))
    return im


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('renderers', nargs='+', help='NAME=SPEC or SPEC: jpeg, raw, rawp, rawv, rawpv or MODULE:FUNC')
    ap.add_argument('--out', default=None, help='output folder (default: MAGPIE_SCRATCH)')
    ap.add_argument('--crop', default='af', help='af (AF box centre) or X,Y,SIZE in camera JPEG pixels')
    ap.add_argument('--size', type=int, default=SIZE, help='crop side for --crop af (default %d)' % SIZE)
    ap.add_argument(
        '--set', default='noise_bands', choices=('noise_bands', 'near_miss'), help='frame set (default noise_bands)'
    )
    ap.add_argument('--all', action='store_true', help='include the extra frames of each band')
    ap.add_argument('--bands', default='', help='comma separated band ids to keep (default: all)')
    ap.add_argument('--quality', type=int, default=95, help='JPEG quality of the grids')
    a = ap.parse_args(argv)
    rends = []
    for r in a.renderers:
        name, _, spec = r.partition('=')
        rends.append((name, make_renderer(spec)) if spec else (r, make_renderer(r)))
    xys = None
    if a.crop != 'af':
        x, y, size = (float(v) for v in a.crop.split(','))
        xys = (x, y, int(size))
    out = os.path.join(str(a.out), '') if a.out else os.path.join(str(paths.scratch()), 'compare-crops')
    os.makedirs(out, exist_ok=True)
    keep = {b for b in a.bands.split(',') if b}
    fnt = font()
    items = []
    for band in testsets.near_miss() if a.set == 'near_miss' else testsets.noise_bands(primary_only=not a.all):
        if keep and band['id'] not in keep:
            continue
        for k, path in enumerate(band['paths']):
            stem = os.path.splitext(os.path.basename(path))[0]
            name = band['id'] + ('' if len(band['paths']) == 1 else '_' + stem)
            if xys:
                cx, cy, size = xys
            else:
                cx, cy, _, _ = af_centre(path)
                size = a.size
            panels, win = [], None
            for label, fn in rends:
                img = fn(path)
                if img.dtype != np.uint8 or img.ndim != 3 or img.shape[2] != 3:
                    raise ValueError(
                        'renderer %s: expected a uint8 RGB array, got %s %s' % (label, img.dtype, img.shape)
                    )
                h, w = img.shape[:2]
                if win is None:
                    ref = (w, h)  # coordinates are in the first renderer's pixels; the others scale to it
                    win = window(cx, cy, size, w, h)
                sx, sy = w / ref[0], h / ref[1]
                x0, y0, x1, y1 = (int(round(v * s)) for v, s in zip(win, (sx, sy, sx, sy)))
                x1, y1 = x0 + win[2] - win[0], y0 + win[3] - win[1]
                panels.append((label, np.ascontiguousarray(img[y0:y1, x0:x1])))
            tag = '  [%s]' % band['tags'][k] if band.get('tags') and band['tags'][k] else ''
            title = '%s  ISO %d  %s%s  crop x%d y%d %dpx (100%%)' % (
                band['id'],
                band['iso'],
                os.path.basename(path),
                tag,
                win[0],
                win[1],
                win[2] - win[0],
            )
            fn_out = name + '.jpg'
            grid(title, panels, fnt).save(os.path.join(out, fn_out), 'JPEG', quality=a.quality, subsampling=0)
            items.append((fn_out, title))
            print('wrote', os.path.join(out, fn_out), flush=True)
    rows = ''.join('<h3>%s</h3>\n<img src="%s">\n' % (html.escape(t), html.escape(f)) for f, t in items)
    with open(os.path.join(out, 'index.html'), 'w') as f:
        f.write(
            '<!doctype html><meta charset="utf-8"><title>compare_crops</title>\n<body style="background:#222;color:#ddd">\n%s</body>\n'
            % rows
        )
    print('wrote', os.path.join(out, 'index.html'))


if __name__ == '__main__':
    main()
