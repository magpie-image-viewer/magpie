"""THROWAWAY prototype (burst 68 of a park folder; set B68_SCRATCH, B68_MODELS, MAGPIE_SHARPLIB, MAGPIE_CANON_CRXFAST: tracking research, notes/2026-10-10-burst68-tracking.md).
Shared helpers: burst frame list, thumbnail decode, box drawing and contact sheets. Reads the CR3s only (through
symbolic links in the scratch folder); writes to the scratch OUT folder. Not runtime code."""

import io
import json
import os
import sys

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
S = os.environ['B68_SCRATCH']  # scratch folder (links to the raws in raws/, outputs in out/)
RAWS = S + '/raws'
OUT = S + '/out'
FIRST, LAST = 1232, 1277  # burst 68 of /api/folder: R52_1232 .. R52_1277
MODELS = os.environ['B68_MODELS']  # folder of the yolo11{m,s,n}-seg .onnx and ncnn files


def path_of(n):
    return f'{RAWS}/R52_{n:04d}.CR3'


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - ix
    return ix / u if u > 0 else 0.0


def thumb(n, width):
    """-> (PIL image of the embedded JPEG of frame n at about width px, scale factor to full-resolution px)"""
    from field import cr3

    _, jpg = cr3.read_cr3(path_of(n))
    im = Image.open(io.BytesIO(jpg))
    W = im.size[0]
    im.draft('RGB', (width, width))
    im = im.convert('RGB')
    if im.size[0] != width:
        im = im.resize((width, round(im.size[1] * width / im.size[0])))
    return im, im.size[0] / W


def sheet(boxes, out, cols=6, width=560, labels=None, extra=None):
    """contact sheet of the burst with boxes drawn. boxes: {n: [x0,y0,x1,y1] full-res px or None} red;
    extra: {n: box} drawn green (the agent reference). labels: {n: text}"""
    ns = list(range(FIRST, LAST + 1))
    ims = {}
    for n in ns:
        im, k = thumb(n, width)
        d = ImageDraw.Draw(im)
        for bx, col in ((extra or {}).get(n), (0, 255, 0)), ((boxes or {}).get(n), (255, 40, 40)):
            if bx:
                d.rectangle([v * k for v in bx], outline=col, width=3)
        d.rectangle([0, 0, 250, 22], fill=(0, 0, 0))
        d.text((4, 4), f'{n}' + (f'  {labels[n]}' if labels and n in labels else ''), fill=(255, 255, 0))
        ims[n] = im
    h = max(i.size[1] for i in ims.values())
    rows = -(-len(ns) // cols)
    sh = Image.new('RGB', (cols * width, rows * h))
    for j, n in enumerate(ns):
        sh.paste(ims[n], ((j % cols) * width, (j // cols) * h))
    sh.save(out, quality=88)
    return out


def load_page_track():
    j = json.load(open(OUT + '/track_page.json'))
    return {int(f['file'][4:8]): f for f in j['frames']}


def crop_sheet(boxes, out, cols=6, cw=640, ch=440, span=(1500, 1030), labels=None, extra=None, ns=None, bulk=None):
    """contact sheet of crops (span px of the full frame, at cw x ch each) centred on the first available box of
    boxes (or the previous centre); boxes red, extra (reference) green. bulk: {n: full-res PIL image} cache"""
    from field import cr3

    ns = ns or list(range(FIRST, LAST + 1))
    rows = -(-len(ns) // cols)
    sh = Image.new('RGB', (cols * cw, rows * ch))
    cen = None
    for j, n in enumerate(ns):
        b = (boxes or {}).get(n) or (extra or {}).get(n)
        if b:
            cen = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
        if cen is None:
            cen = (3500, 1800)
        _, jpg = cr3.read_cr3(path_of(n))
        im = Image.open(io.BytesIO(jpg)).convert('RGB')
        x0 = int(min(max(0, cen[0] - span[0] / 2), im.size[0] - span[0]))
        y0 = int(min(max(0, cen[1] - span[1] / 2), im.size[1] - span[1]))
        c = im.crop((x0, y0, x0 + span[0], y0 + span[1])).resize((cw, ch))
        k = cw / span[0]
        d = ImageDraw.Draw(c)
        for bx, col in ((extra or {}).get(n), (0, 255, 0)), ((boxes or {}).get(n), (255, 40, 40)):
            if bx:
                d.rectangle(
                    [(bx[0] - x0) * k, (bx[1] - y0) * k, (bx[2] - x0) * k, (bx[3] - y0) * k], outline=col, width=2
                )
        d.rectangle([0, 0, 230, 16], fill=(0, 0, 0))
        d.text((3, 2), f'{n}' + (f' {labels[n]}' if labels and n in labels else ''), fill=(255, 255, 0))
        sh.paste(c, ((j % cols) * cw, (j // cols) * ch))
    sh.save(out, quality=88)
    return out


def grid_crop(n, box, pad=250, scale=0.8, step=100):
    """PIL crop of frame n around box (+pad px) with a labelled grid every step full-resolution px, for placing a
    reference box by eye. -> (image, (x0, y0))"""
    from field import cr3

    _, jpg = cr3.read_cr3(path_of(n))
    im = Image.open(io.BytesIO(jpg)).convert('RGB')
    x0, y0 = max(0, int(box[0] - pad)), max(0, int(box[1] - pad))
    x1, y1 = min(im.size[0], int(box[2] + pad)), min(im.size[1], int(box[3] + pad))
    c = im.crop((x0, y0, x1, y1)).resize((int((x1 - x0) * scale), int((y1 - y0) * scale)))
    d = ImageDraw.Draw(c)
    for gx in range(-(-x0 // step) * step, x1, step):
        d.line([(gx - x0) * scale, 0, (gx - x0) * scale, c.size[1]], fill=(255, 255, 0), width=1)
        d.text(((gx - x0) * scale + 2, 2), str(gx), fill=(255, 255, 0))
    for gy in range(-(-y0 // step) * step, y1, step):
        d.line([0, (gy - y0) * scale, c.size[0], (gy - y0) * scale], fill=(0, 255, 255), width=1)
        d.text((2, (gy - y0) * scale + 2), str(gy), fill=(0, 255, 255))
    return c, (x0, y0)
