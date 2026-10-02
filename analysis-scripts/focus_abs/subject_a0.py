#!/usr/bin/env python3
"""A0 gate for the subject-context band: does the lagging AF box sit beside the bird?

    <venv with onnxruntime>/bin/python analysis-scripts/focus_abs/subject_a0.py FRAMES_CSV OUT_DIR N1 N2 ...

FRAMES_CSV: park1 frame table with the burst geometry (path, dir, file, burst, i,
af_boxes, box_cx, box_cy, frozen, dt_ms, img_w, img_h), e.g. dumped from the park1
cache after field.burst.analyse. N1 N2 ...: 100EOSR5 frame numbers (R52_<N>.CR3).

For every frame it renders the search region (grey), the previous frame's AF box
(yellow), the AF box (red), the box motion (arrow), every bird detection (cyan) and
the picked subject (green), and writes a0_subject.csv with the subject offset from
the box along the motion direction (in box sizes) and the subject/box overlap.
"""

import csv, os, sys
import numpy as np, pandas as pd
from PIL import Image, ImageDraw

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
from core import af_bird  # noqa: E402
from field import subject, tjdec  # noqa: E402


def box_of(s):
    try:
        b = [float(v) for v in str(s).split(',')]
    except ValueError:
        return None
    return b if len(b) == 4 and b[2] > b[0] and b[3] > b[1] else None


def iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - ix
    return ix / u if u > 0 else 0.0


def main():
    fr = pd.read_csv(sys.argv[1])
    out = sys.argv[2]
    os.makedirs(out, exist_ok=True)
    nums = [int(n) for n in sys.argv[3:]]
    fr['n'] = fr.file.str.extract(r'_(\d+)')[0].astype(int)
    rows = []
    for n in nums:
        r = fr[(fr.dir == '100EOSR5') & (fr.n == n)].iloc[0]
        box = box_of(r.af_boxes)
        prev = fr[(fr.burst == r.burst) & (fr.i == r.i - 1) & (fr.dir == r.dir)]
        pbox = box_of(prev.af_boxes.iloc[0]) if len(prev) and r.dt_ms <= 100 else None
        head, jpg = af_bird.read_cr3(r.path)
        W, H, _ = tjdec.header(jpg)
        res, R, dets = subject.find_subject(jpg, box, pbox, W, H, frozen=bool(r.frozen), return_all=True)
        # render: the search region plus a margin, ~1000 px long side
        m = 0.15 * max(R[2] - R[0], R[3] - R[1])
        V = (int(max(0, R[0] - m)), int(max(0, R[1] - m)), int(min(W, R[2] + m)), int(min(H, R[3] + m)))
        sc = 1
        for s in (8, 4, 2):
            if max(V[2] - V[0], V[3] - V[1]) / s >= 900:
                sc = s
                break
        rgb = tjdec.decode(jpg, (V[0] // sc, V[1] // sc, -(-V[2] // sc), -(-V[3] // sc)), scale=sc, gray=False)
        im = Image.fromarray(rgb)
        k = 1000 / max(im.size)
        im = im.resize((round(im.size[0] * k), round(im.size[1] * k)), Image.LANCZOS)
        f = k / sc
        T = lambda b: [(b[0] - V[0]) * f, (b[1] - V[1]) * f, (b[2] - V[0]) * f, (b[3] - V[1]) * f]
        d = ImageDraw.Draw(im)
        d.rectangle(T(R), outline=(150, 150, 150), width=1)
        for dt in dets:
            d.rectangle(T(dt['box']), outline=(0, 220, 255), width=1)
            d.text((T(dt['box'])[0] + 2, T(dt['box'])[1] + 2), f"{dt['conf']:.2f}", fill=(0, 220, 255))
        if res and res.get('mask') is not None:  # bird mask: green tint
            tb = [int(round(v)) for v in T(res['box'])]
            if tb[2] - tb[0] >= 2 and tb[3] - tb[1] >= 2:
                mk = Image.fromarray(res['mask'].astype(np.uint8) * 90).resize((tb[2] - tb[0], tb[3] - tb[1]))
                im.paste(Image.new('RGB', mk.size, (0, 255, 0)), (tb[0], tb[1]), mk)
        if pbox:
            d.rectangle(T(pbox), outline=(255, 220, 0), width=1)
        d.rectangle(T(box), outline=(255, 40, 40), width=2)
        c = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
        row = dict(
            file=r.file,
            burst=r.burst,
            frozen=int(r.frozen),
            box=r.af_boxes,
            prev='' if pbox is None else ','.join('%d' % v for v in pbox),
        )
        mv = (0.0, 0.0)
        if pbox:
            mv = (c[0] - (pbox[0] + pbox[2]) / 2, c[1] - (pbox[1] + pbox[3]) / 2)
            a, b = T([c[0] - mv[0], c[1] - mv[1], c[0], c[1]])[:2], T([c[0] - mv[0], c[1] - mv[1], c[0], c[1]])[2:]
            d.line([a[0], a[1], b[0], b[1]], fill=(255, 220, 0), width=2)
        row.update(motion_px=round(float(np.hypot(*mv)), 1), n_det=len(dets))
        if res:
            sb, conf = res['box'], res['conf']
            d.rectangle(T(sb), outline=(40, 255, 40), width=3)
            s = max(box[2] - box[0], box[3] - box[1])
            sc_ = ((sb[0] + sb[2]) / 2, (sb[1] + sb[3]) / 2)
            off = (sc_[0] - c[0], sc_[1] - c[1])
            mn = float(np.hypot(*mv))
            along = (off[0] * mv[0] + off[1] * mv[1]) / mn / s if mn > 0.5 else float('nan')
            row.update(
                conf=round(conf, 3),
                subj=','.join(map(str, sb)),
                iou=round(iou(box, sb), 3),
                box_in_subj=round(
                    iou(box, sb)
                    and max(0, min(box[2], sb[2]) - max(box[0], sb[0]))
                    * max(0, min(box[3], sb[3]) - max(box[1], sb[1]))
                    / ((box[2] - box[0]) * (box[3] - box[1])),
                    3,
                ),
                off_box=round(float(np.hypot(*off)) / s, 2),
                along=round(along, 2),
            )
        d.text((6, 6), f'{r.file} frozen={int(r.frozen)} n_det={len(dets)}', fill=(255, 255, 255))
        im.save(os.path.join(out, f'{os.path.splitext(r.file)[0]}.jpg'), quality=88)
        rows.append(row)
        print(row, flush=True)
        del res
    keys = sorted({k for r in rows for k in r}, key=lambda k: list(rows[0]).index(k) if k in rows[0] else 99)
    with open(os.path.join(out, 'a0_subject.csv'), 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    print('model', subject._info)


if __name__ == '__main__':
    main()
