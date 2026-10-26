#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Image comparisons (skill magpie-harness): crops through the runtime's own decode paths, labelled sheets, same-content A/B, burst
strips and blind picksheets for the owner. Display only: nothing here feeds a score.

  mh_view.py crops   TARGET... --out DIR [--src scoring,display,jpeg] [--zoom 2] [--margin 0] [--score]
  mh_view.py compare TARGET TARGET [...] --out FILE.png [--src display] [--window 160] [--zoom 2] [--score]
  mh_view.py strip   TARGET... --out FILE.png [--src display] [--cell 240] [--cols 8] [--score]
  mh_view.py blind   TARGET... --out DIR [--seed 1] [--cell 480] [--per-page 16]
  mh_view.py index   DIR                      an index.html of the PNG/JPG files in DIR (captions from <name>.txt)

TARGET as in mh_score.py (FILE.CR3[@x0,y0,x1,y1] in JPEG px, FOLDER, preset:NAME, list:FILE.json); the crop is the target's box (the
camera AF box when none is given) plus --margin px.
Image sources (--src), all through field/:
  scoring   the grey every measurement reads: rawcrop.box_grey with the frame's Box Shrink plan (rawgate.shrink_plan), Scoring Tone
  display   the Library View image: rawcrop.box_grey(display=True) (Carrier Notch, capped tone)
  jpeg      the embedded camera JPEG's luma (tjdec.decode_gray);  jpeg-rgb  its colour (tjdec.decode)
  shared    linear RAW luma with the Carrier Notch and ONE gain for all frames of the sheet (honest brightness / noise comparison)
compare intersects the boxes in JPEG px and picks the --window px square with the most gradient energy over all frames (same image
coordinates in every panel). --score labels each panel with S, level and u (mh_score.score_one, the runtime). Coordinates: JPEG px
everywhere; sensor px = JPEG px + the crop origin. Owner sheets (blind) carry names only; the key is written apart (key.json)."""

import argparse
import html
import os
import random
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _mh  # noqa: E402

FONT = '/usr/share/fonts/TTF/DejaVuSansMono.ttf'


def font(size=14):
    from PIL import ImageFont

    try:
        return ImageFont.truetype(FONT, size)
    except OSError:
        return ImageFont.load_default()


def frame_ctx(t):
    """(row, jpg, box J px, crop origin, read) of one target; read = the noise read the Box Shrink plan needs, None when unavailable"""
    from field import pairscore, rawgate

    row, jpg, af, origin = pairscore.frame_row(t['path'])
    box = [int(round(v)) for v in (t.get('box') or af or ())]
    if len(box) != 4:
        raise SystemExit(f'{t["path"]}: no box (no single AF point): give FILE@x0,y0,x1,y1')
    try:
        rd = rawgate._noise_read(t['path'], row, box_read=True, window=tuple(box))
    except rawgate.Unavailable:
        rd = None
    return row, jpg, box, origin, rd


def region(box, margin, w, h):
    """the crop region in JPEG px: the box plus margin, even origin (the Bayer phase, as the runtime rounds), clipped to the image"""
    x0, y0 = max(0, (box[0] - margin) & ~1), max(0, (box[1] - margin) & ~1)
    return [x0, y0, min(w, box[2] + margin), min(h, box[3] + margin)]


def grab(t, src, margin=0):
    """(image uint8 HxW or HxWx3, region J px, linear luma for 'shared' or None) of one target from one source"""
    from field import rawcrop, rawgate, tjdec

    row, jpg, box, _o, rd = frame_ctx(t)
    R = region(box, margin, row['img_w'], row['img_h'])
    if src == 'jpeg':
        return tjdec.decode_gray(jpg, R), R, None
    if src == 'jpeg-rgb':
        return tjdec.decode(jpg, R, gray=False), R, None
    black = rd['inf']['black'] if rd else None
    plan = rawgate.shrink_plan(rd['est'], rd['obv'], rd['box_read']) if rd else None
    if src == 'scoring':
        return rawcrop.box_grey(t['path'], R, black=black, shrink=plan), R, None
    if src == 'display':
        return rawcrop.box_grey(t['path'], R, black=black, shrink=plan, display=True), R, None
    if src == 'shared':
        y = rawcrop.bayer_notch(rawcrop.box_luma(t['path'], R, black=black, shrink=plan))
        return None, R, y
    raise SystemExit(f'unknown --src {src}')


def tone_shared(ys):
    """uint8 sRGB greys of linear lumas with ONE gain: the pooled median to rawcrop.TONE_MID, capped so the pooled TONE_TOP_Q percentile
    stays at TONE_TOP (the Library View's display rule, applied across the sheet instead of per window)"""
    from field import rawcrop

    pool = np.concatenate([y.ravel() for y in ys])
    gain = min(
        rawcrop.TONE_MID / max(float(np.median(pool)), 1e-6),
        rawcrop.TONE_TOP / max(float(np.percentile(pool, rawcrop.TONE_TOP_Q)), 1e-6),
    )
    out = []
    for y in ys:
        v = np.clip(y * gain, 0, 1)
        g = np.where(v <= 0.0031308, 12.92 * v, 1.055 * np.power(v, 1 / 2.4) - 0.055)
        out.append(np.clip(np.rint(g * 255), 0, 255).astype(np.uint8))
    return out, gain


def best_window(gs, n):
    """top-left (x, y) and side of the n px window with the most summed gradient energy over all greys (same coordinates in each)"""
    h, w = min(g.shape[0] for g in gs), min(g.shape[1] for g in gs)
    n = max(8, min(n, h - 1, w - 1))
    e = 0
    for g in gs:
        g = g[:h, :w].astype(np.float32)
        if g.ndim == 3:
            g = g.mean(2)
        e = e + np.diff(g, axis=1)[:-1] ** 2 + np.diff(g, axis=0)[:, :-1] ** 2
    ii = np.pad(e, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    s = ii[n:, n:] - ii[:-n, n:] - ii[n:, :-n] + ii[:-n, :-n]
    y, x = np.unravel_index(int(np.argmax(s)), s.shape)
    return int(x), int(y), n


def score_label(t):
    from mh_score import score_one

    r = score_one(t)
    if r.get('error'):
        return f'error: {r["error"][:60]}'
    return f'S {_mh.fmt(r.get("S"), 1)} {r.get("level") or r.get("state")}  u {_mh.fmt(r.get("u"), 2)} lim {_mh.fmt(r.get("u_lim"), 2)}'


def sheet(cells, cols, title=None, gap=6, label_h=None, bg=(32, 32, 32)):
    """a grid image of (uint8 array, [label lines], highlight bool) cells, labels above each cell"""
    from PIL import Image, ImageDraw

    ft = font(14)
    nl = max(len(c[1]) for c in cells)
    lh = label_h if label_h is not None else 18 * nl + 4
    cw = max(
        max(c[0].shape[1] for c in cells), int(max(ft.getlength(s) for c in cells for s in c[1])) + 8
    )  # room for the labels
    ch = max(c[0].shape[0] for c in cells)
    rows = (len(cells) + cols - 1) // cols
    top = 28 if title else 0
    im = Image.new('RGB', (cols * (cw + gap) + gap, top + rows * (ch + lh + gap) + gap), bg)
    d = ImageDraw.Draw(im)
    if title:
        d.text((gap, 6), title, font=font(16), fill=(240, 240, 240))
    for i, (a, labels, hi) in enumerate(cells):
        x = gap + (i % cols) * (cw + gap)
        y = top + gap + (i // cols) * (ch + lh + gap)
        for k, s in enumerate(labels):
            d.text((x, y + 18 * k), s, font=ft, fill=(255, 210, 80) if hi and k == 0 else (225, 225, 225))
        im.paste(Image.fromarray(np.ascontiguousarray(a)).convert('RGB'), (x, y + lh))
    return im


def zoom(a, k):
    return a if k <= 1 else np.repeat(np.repeat(a, k, 0), k, 1)


def outline(a, box, R, color=255):
    """draw the box (J px) on a grey crop of region R, when it fits"""
    a = np.array(a, copy=True)
    x0, y0, x1, y1 = box[0] - R[0], box[1] - R[1], box[2] - R[0] - 1, box[3] - R[1] - 1
    h, w = a.shape[:2]
    if 0 <= x0 < x1 < w and 0 <= y0 < y1 < h:
        a[y0, x0:x1] = a[y1, x0:x1] = color
        a[y0:y1, x0] = a[y0:y1, x1] = color
    return a


def cmd_crops(a):
    tree = _mh.use_tree(a.tree)
    ts = _mh.targets(a.targets, tree)
    os.makedirs(a.out, exist_ok=True)
    srcs = a.src.split(',')
    for t in ts:
        imgs, R = [], None
        for s in srcs:
            g, R, y = grab(t, s, a.margin)
            imgs.append(tone_shared([y])[0][0] if g is None else g)
        x, y0, n = best_window([i if i.ndim == 2 else i.mean(2).astype(np.uint8) for i in imgs], a.window)
        lab = [os.path.basename(t['path'])] + ([score_label(t)] if a.score else [])
        cells = [(i, lab + [f'{s} 100%', f'region {R}'], False) for i, s in zip(imgs, srcs)]
        cells += [
            (
                zoom(i[y0 : y0 + n, x : x + n], a.zoom),
                [f'{s} {a.zoom * 100}% of {n}px at ({R[0] + x},{R[1] + y0})'],
                False,
            )
            for i, s in zip(imgs, srcs)
        ]
        p = os.path.join(a.out, os.path.splitext(t['id'].replace('|', '_').replace('/', '_'))[0] + '.png')
        sheet(cells, len(srcs)).save(p)
        print(p)
    return 0


def cmd_compare(a):
    tree = _mh.use_tree(a.tree)
    ts = _mh.targets(a.targets, tree)
    got = [grab(t, a.src, 0) for t in ts]
    if a.src == 'shared':
        imgs, gain = tone_shared([y for _g, _R, y in got])
    else:
        imgs, gain = [g if g.ndim == 2 else g for g, _R, _y in got], None
    Rs = [R for _g, R, _y in got]
    ix0, iy0 = max(r[0] for r in Rs), max(r[1] for r in Rs)
    ix1, iy1 = min(r[2] for r in Rs), min(r[3] for r in Rs)
    if ix1 - ix0 < 16 or iy1 - iy0 < 16:
        raise SystemExit(f'the boxes do not overlap enough for same-coordinate panels: {Rs}')
    inter = [g[iy0 - R[1] : iy1 - R[1], ix0 - R[0] : ix1 - R[0]] for g, R in zip(imgs, Rs)]
    x, y, n = best_window([i if i.ndim == 2 else i.mean(2) for i in inter], a.window)
    cells = []
    for t, i in zip(ts, inter):
        lab = [os.path.basename(t['path'])] + ([score_label(t)] if a.score else [])
        cells.append(
            (
                zoom(i[y : y + n, x : x + n], a.zoom),
                lab + [f'{a.src}, {a.zoom * 100}%, {n}px at image ({ix0 + x},{iy0 + y})'],
                False,
            )
        )
    title = f'same image coordinates in every panel; source {a.src}' + (f', shared gain {gain:.3g}' if gain else '')
    sheet(cells, min(len(cells), a.cols), title).save(a.out)
    print(a.out)
    return 0


def cmd_strip(a):
    tree = _mh.use_tree(a.tree)
    ts = _mh.targets(a.targets, tree)
    got = [grab(t, a.src, 0) for t in ts]
    imgs = tone_shared([y for _g, _R, y in got])[0] if a.src == 'shared' else [g for g, _R, _y in got]
    from PIL import Image

    cells = []
    for t, i in zip(ts, imgs):
        im = Image.fromarray(np.ascontiguousarray(i))
        im.thumbnail((a.cell, a.cell))
        cells.append((np.asarray(im), [os.path.basename(t['path'])] + ([score_label(t)] if a.score else []), False))
    sheet(cells, a.cols, f'{len(ts)} frames, source {a.src}').save(a.out)
    print(a.out)
    return 0


def cmd_blind(a):
    """owner picksheet: names only, seeded shuffle, the key apart; the cell is the target's display crop fitted to --cell px"""
    tree = _mh.use_tree(a.tree)
    ts = _mh.targets(a.targets, tree)
    os.makedirs(a.out, exist_ok=True)
    order = list(range(len(ts)))
    random.Random(a.seed).shuffle(order)
    from PIL import Image

    key, cells = [], []
    for k, i in enumerate(order):
        t = ts[i]
        g, R, _y = grab(t, 'display', 0)
        im = Image.fromarray(g)
        if max(im.size) > a.cell:
            im.thumbnail((a.cell, a.cell))
        lab = chr(ord('A') + k % 26) + (str(k // 26) if k >= 26 else '')
        key.append(dict(label=lab, path=t['path'], box=t.get('box'), region=R))
        cells.append((np.asarray(im), [lab], False))
    for p in range(0, len(cells), a.per_page):
        f = os.path.join(a.out, f'sheet-{p // a.per_page + 1}.jpg')
        sheet(cells[p : p + a.per_page], 4).save(f, quality=95, subsampling=0)
        print(f)
    _mh.write_json(
        os.path.join(a.out, 'key.json'),
        dict(seed=a.seed, key=key, note='agent-made sheet; the owner grades are the labels'),
    )
    print(os.path.join(a.out, 'key.json'), '(keep apart from the sheets)')
    return 0


def cmd_index(a):
    fs = sorted(f for f in os.listdir(a.dir) if f.lower().endswith(('.png', '.jpg')))
    h = [
        '<!doctype html><meta charset=utf-8><title>sheets</title><body style="background:#181818;color:#ddd;font:14px monospace;margin:20px">'
    ]
    for f in fs:
        cap = os.path.join(a.dir, os.path.splitext(f)[0] + '.txt')
        h.append(f'<h3>{html.escape(f)}</h3><img src="{html.escape(f)}" style="max-width:100%">')
        if os.path.exists(cap):
            h.append(f'<pre>{html.escape(open(cap).read())}</pre>')
    p = os.path.join(a.dir, 'index.html')
    open(p, 'w').write('\n'.join(h))
    print(p)
    return 0


def main():
    _mh.load_env()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--tree')
    sp = ap.add_subparsers(dest='cmd', required=True)
    s = sp.add_parser('crops')
    s.add_argument('targets', nargs='+')
    s.add_argument('--out', required=True)
    s.add_argument('--src', default='scoring,display,jpeg')
    s.add_argument('--zoom', type=int, default=2)
    s.add_argument('--window', type=int, default=160)
    s.add_argument('--margin', type=int, default=0)
    s.add_argument('--score', action='store_true')
    s = sp.add_parser('compare')
    s.add_argument('targets', nargs='+')
    s.add_argument('--out', required=True)
    s.add_argument('--src', default='display')
    s.add_argument('--window', type=int, default=160)
    s.add_argument('--zoom', type=int, default=2)
    s.add_argument('--cols', type=int, default=4)
    s.add_argument('--score', action='store_true')
    s = sp.add_parser('strip')
    s.add_argument('targets', nargs='+')
    s.add_argument('--out', required=True)
    s.add_argument('--src', default='display')
    s.add_argument('--cell', type=int, default=240)
    s.add_argument('--cols', type=int, default=8)
    s.add_argument('--score', action='store_true')
    s = sp.add_parser('blind')
    s.add_argument('targets', nargs='+')
    s.add_argument('--out', required=True)
    s.add_argument('--seed', type=int, default=1)
    s.add_argument('--cell', type=int, default=480)
    s.add_argument('--per-page', type=int, default=16)
    s = sp.add_parser('index')
    s.add_argument('dir')
    a = ap.parse_args()
    sys.exit(dict(crops=cmd_crops, compare=cmd_compare, strip=cmd_strip, blind=cmd_blind, index=cmd_index)[a.cmd](a))


if __name__ == '__main__':
    main()
