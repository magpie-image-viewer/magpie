# SPDX-License-Identifier: GPL-3.0-or-later
"""Seed page for the burst tracker prototype (research, throwaway): the first frames of a burst with every
subject candidate numbered, so the user can pick the subject to track.

usage: python seed_page.py FRAMES_CSV FIRST.CR3 OUT_DIR [--n 3]

Candidates per frame: whole-frame YOLO detections (1/4-scale decode, detector input 1280 px), the detections of
the viewer's search region around the AF box (field/subject.find_subject, return_all), and the Camera subject
(field/subject_cpu.camera, the CPU finder seeded from the AF box). The AF box comes from FRAMES_CSV (an
af_field.py run in scratch). Writes OUT_DIR/index.html, OUT_DIR/f<name>.png and OUT_DIR/candidates.json.
"""

import argparse
import html
import json
import os

import numpy as np
import pandas as pd
from PIL import Image

import tracklib as T
from field import subject, subject_cpu, tjdec

SHOW = 4  # page images at 1/4 scale (2048 px wide)


def candidates(jpg, W, H, af, prev_af):
    out = []
    rgb = tjdec.decode(jpg, None, scale=4, gray=False)
    for d in subject.detect(rgb, 1280):
        b = tuple(int(round(v * 4)) for v in d['box'])
        out.append(dict(src='yolo-frame', box=b, conf=round(d['conf'], 3), cls=subject.COCO[d['cls']]))
    if af is not None:
        res, R, dets = subject.find_subject(jpg, af, prev_af, W, H, return_all=True)
        for d in dets:
            b = tuple(int(round(v)) for v in d['box'])
            if any(c['src'] == 'yolo-frame' and T.iou(c['box'], b) > 0.7 for c in out):
                continue
            out.append(dict(src='yolo-region', box=b, conf=round(d['conf'], 3), cls=subject.COCO[d['cls']]))
        if res is not None:
            out.append(
                dict(
                    src='yolo-picked',
                    box=tuple(res['box']),
                    conf=round(res['conf'], 3),
                    cls=subject.COCO[res['cls']] if res.get('cls') is not None else '',
                )
            )
        if subject_cpu.available():
            R, sc, Rs = subject_cpu.region_grid(af, prev_af, W, H)
            reg = tjdec.decode(jpg, Rs, scale=sc, gray=False)
            c = subject_cpu.camera(reg, R, sc, af)
            if c['box'] is not None:
                out.append(dict(src='camera', box=tuple(int(v) for v in c['box']), conf=round(c['conf'], 3), cls=''))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('frames_csv')
    ap.add_argument('first')
    ap.add_argument('out')
    ap.add_argument('--n', type=int, default=3)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    fr = pd.read_csv(a.frames_csv)
    folder = os.path.dirname(a.first)
    name = os.path.basename(a.first)
    i0 = int(fr.index[fr.file == name][0])
    rows = fr.iloc[i0 : i0 + a.n]
    allc, prev = {}, None
    parts = []
    for _, r in rows.iterrows():
        path = os.path.join(folder, r.file)
        jpg, W, H, _ = T.read_jpeg(path)
        af = T.parse_box(r.af_boxes) if r.af_mode == 'single' else None
        cs = candidates(jpg, W, H, af, prev)
        prev = af
        for k, c in enumerate(cs, 1):
            c['id'] = k
        allc[r.file] = dict(af_box=af, candidates=cs)
        im = Image.fromarray(tjdec.decode(jpg, None, scale=SHOW, gray=False))
        col = dict(
            T.COLORS,
            **{
                'yolo-frame': T.COLORS['yolo'],
                'yolo-region': T.COLORS['cand'],
                'yolo-picked': (0, 90, 255),
                'camera': T.COLORS['cam'],
            },
        )
        T.draw(im, [(af, T.COLORS['af'], 'AF')] + [(c['box'], col[c['src']], f"{c['id']}") for c in cs], SHOW)
        png = f'f{r.file[:-4]}.png'
        im.save(os.path.join(a.out, png), compress_level=3)
        trs = ''.join(
            f"<tr><td>{c['id']}</td><td>{c['src']}</td><td>{c['cls']}</td><td>{c['conf']}</td>"
            f"<td>{','.join(map(str, c['box']))}</td></tr>"
            for c in cs
        )
        parts.append(
            f"<h2>{html.escape(r.file)}</h2><p>AF box (yellow): {af}</p><img src='{png}'>"
            f"<table><tr><th>#</th><th>source</th><th>class</th><th>conf</th>"
            f"<th>box x0,y0,x1,y1 (full-res px)</th></tr>{trs}</table>"
        )
    with open(os.path.join(a.out, 'candidates.json'), 'w') as f:
        json.dump(allc, f, indent=1)
    page = (
        "<!doctype html><meta charset='utf-8'><title>Seed candidates</title><style>body{background:#111;"
        "color:#ddd;font:14px sans-serif}img{max-width:100%;height:auto;display:block}td,th{padding:2px 8px;"
        "border-bottom:1px solid #333}</style><h1>Pick the subject</h1><p>Colours: yellow AF box, cyan whole-frame"
        " YOLO, orange YOLO in the AF search region, blue the detector's picked subject, green the Camera "
        "subject (CPU finder). Tell the tracker a box (x0,y0,x1,y1 full-res px) or a candidate number.</p>"
        + ''.join(parts)
    )
    with open(os.path.join(a.out, 'index.html'), 'w') as f:
        f.write(page)
    print(
        json.dumps(
            {k: [(c['id'], c['src'], c['cls'], c['conf'], c['box']) for c in v['candidates']] for k, v in allc.items()},
            indent=0,
        )
    )


if __name__ == '__main__':
    main()
