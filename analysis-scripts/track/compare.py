# SPDX-License-Identifier: GPL-3.0-or-later
"""Burst tracker comparison (research, throwaway): classic (NCC only) against combined (YOLO association with
the NCC fallback) on one burst, from one seed box; per-frame overlays, timings, and the sharpness of each
tracked box next to the stored AF-box result.

usage: python compare.py FRAMES_CSV FIRST.CR3 LAST.CR3 SEED.CR3 X0,Y0,X1,Y1 OUT_DIR [--trackers classic,combined]
                         [--no-measure] [--tag NAME]

FRAMES_CSV is an af_field.py run over the burst (scratch). Frames are read once into memory first, so the
tracker's own read time is the in-memory lookup; the file read time is reported apart. Writes
OUT_DIR/<tracker>/fNNNN.png (1/8-scale frame: magenta tracked box, yellow AF box, cyan stored detector box),
OUT_DIR/<tracker>/cNNNN.jpg (1/2-scale crop around the tracked box), OUT_DIR/<tracker>.json and
OUT_DIR/index.html.
"""

import argparse
import html
import json
import os
import time

import numpy as np
import pandas as pd
from PIL import Image

import tracklib as T
from field import tjdec, track

TR = dict(classic=False, combined=True)


def main():
    ap = argparse.ArgumentParser()
    for k in ('frames_csv', 'first', 'last', 'seed', 'box', 'out'):
        ap.add_argument(k)
    ap.add_argument('--trackers', default='classic,combined')
    ap.add_argument('--no-measure', action='store_true')
    ap.add_argument('--tag', default='')
    a = ap.parse_args()
    folder = os.path.dirname(a.first)
    files = T.burst_files(os.path.basename(a.first), os.path.basename(a.last), folder)
    names = [os.path.basename(p) for p in files]
    seed_i = names.index(os.path.basename(a.seed))
    seed_box = tuple(int(v) for v in a.box.split(','))
    fr = pd.read_csv(a.frames_csv).set_index('file')
    t0 = time.perf_counter()
    frames = [T.read_jpeg(p) for p in files]
    read_ms = [f[3] for f in frames]
    print(f'read {len(files)} JPEGs: {1e3 * (time.perf_counter() - t0) / len(files):.1f} ms/frame', flush=True)
    read = lambda i: frames[i][:3]
    os.makedirs(a.out, exist_ok=True)
    summary = {}
    for name in a.trackers.split(','):
        nn = TR[name]
        track.detections(frames[0][0], (0, 0, 64, 64))  # warm the detector (model load) outside the timing
        t0 = time.perf_counter()
        res = track.track(read, len(files), seed_i, seed_box, nn=nn)
        wall = 1e3 * (time.perf_counter() - t0)
        d = os.path.join(a.out, name + a.tag)
        os.makedirs(d, exist_ok=True)
        rows = []
        for i, (n, r) in enumerate(zip(names, res)):
            st = fr.loc[n].to_dict() if n in fr.index else {}
            af = T.parse_box(st.get('af_boxes')) if st.get('af_mode') == 'single' else None
            sb = T.parse_box(st.get('subj_box'))
            jpg = frames[i][0]
            m = None
            if r['box'] is not None and not a.no_measure:
                m = track.measure(files[i], jpg, st, r['box'], st.get('floor'))
            im = Image.fromarray(tjdec.decode(jpg, None, scale=8, gray=False))
            T.draw(
                im,
                [(af, T.COLORS['af'], ''), (sb, T.COLORS['yolo'], ''), (r['box'], T.COLORS['track'], r['how'])],
                8,
                2,
            )
            im.save(os.path.join(d, f'f{n[4:8]}.png'), compress_level=3)
            if r['box'] is not None:
                b = r['box']
                g = 0.3 * max(b[2] - b[0], b[3] - b[1])
                W, H = frames[i][1], frames[i][2]
                C = (
                    int(max(0, b[0] - g)) // 2 * 2,
                    int(max(0, b[1] - g)) // 2 * 2,
                    int(min(W, b[2] + g)),
                    int(min(H, b[3] + g)),
                )
                cr = Image.fromarray(tjdec.decode(jpg, (C[0] // 2, C[1] // 2, C[2] // 2, C[3] // 2), 2, False))
                sh = lambda bb: None if bb is None else (bb[0] - C[0], bb[1] - C[1], bb[2] - C[0], bb[3] - C[1])
                T.draw(cr, [(sh(af), T.COLORS['af'], 'AF'), (sh(b), T.COLORS['track'], '')], 2, 2)
                cr.save(os.path.join(d, f'c{n[4:8]}.jpg'), quality=88)
            rows.append(
                dict(
                    file=n,
                    how=r['how'],
                    box=r['box'],
                    ncc=r.get('ncc'),
                    second=r.get('second'),
                    conf=r.get('conf'),
                    ms=r.get('ms'),
                    read_file_ms=read_ms[i],
                    af_box=af,
                    af_in_track=None if (af is None or r['box'] is None) else T.overlap(af, r['box']),
                    track_in_af=None if (af is None or r['box'] is None) else T.overlap(r['box'], af),
                    iou_af=None if (af is None or r['box'] is None) else T.iou(af, r['box']),
                    stored=dict(
                        mg_p=st.get('mg_p'), band=st.get('band'), fa_p=st.get('fa_p'), mg_model=st.get('mg_model')
                    ),
                    m=m,
                )
            )
        ms = [x['ms'] for x in rows if x['ms'] and x['how'] != 'seed']
        tm = dict(
            wall_ms=wall,
            frames=len(files),
            decode=float(np.mean([x['decode'] for x in ms])),
            ncc=float(np.mean([x.get('ncc', 0) for x in ms])),
            det=float(np.mean([x.get('det', 0) for x in ms])),
            seed=res[seed_i]['ms'],
            read_file=float(np.mean(read_ms)),
        )
        tm['track_only'] = tm['ncc'] + tm['det']
        tm['with_decode'] = tm['track_only'] + tm['decode']
        tm['with_read'] = tm['with_decode'] + tm['read_file']
        summary[name + a.tag] = tm
        print(name, json.dumps({k: (round(v, 1) if isinstance(v, float) else v) for k, v in tm.items()}), flush=True)
        with open(os.path.join(a.out, name + a.tag + '.json'), 'w') as f:
            json.dump(
                dict(timing=tm, rows=rows, seed=dict(file=names[seed_i], box=seed_box)),
                f,
                indent=1,
                default=lambda o: None if isinstance(o, float) and not np.isfinite(o) else str(o),
            )
        for x in rows:
            m = x['m'] or {}
            print(
                f"{x['file']} {x['how']:6s} {str(x['box']):26s} ncc={x['ncc'] if x['ncc'] is None else round(x['ncc'], 3)}"
                f" 2nd={x['second'] if x['second'] is None else round(x['second'], 3)} conf={x['conf']}"
                f" p={m.get('p') and round(m['p'], 3)} {m.get('band')} lib={m.get('lib_p') and round(m['lib_p'], 3)}"
                f" | AF {x['stored']['band']} {x['stored']['mg_p'] and round(x['stored']['mg_p'], 3)}"
                f" iouAF={x['iou_af'] and round(x['iou_af'], 2)}",
                flush=True,
            )
    page(a.out)


def page(out):
    parts = []
    for fn in sorted(os.listdir(out)):
        if not fn.endswith('.json'):
            continue
        name = fn[:-5]
        j = json.load(open(os.path.join(out, fn)))
        tm = j['timing']
        trs = []
        for x in j['rows']:
            m = x['m'] or {}
            st = x['stored']
            fmt = lambda v, n=3: (
                ''
                if v is None or v == '' or (isinstance(v, float) and not np.isfinite(v))
                else (f'{v:.{n}f}' if isinstance(v, float) else str(v))
            )
            trs.append(
                f"<tr><td>{x['file']}</td><td>{x['how']}</td><td>{fmt(x['ncc'])}</td><td>{fmt(x['conf'])}</td>"
                f"<td>{html.escape(str(x['box']))}</td><td>{fmt(m.get('p'))}</td><td>{m.get('band', '')}</td>"
                f"<td>{fmt(m.get('lib_p'))}</td><td>{fmt(st.get('mg_p'))}</td><td>{st.get('band', '')}</td>"
                f"<td>{fmt(x['iou_af'], 2)}</td><td>{fmt(x['af_in_track'], 2)}</td>"
                f"<td><a href='{name}/f{x['file'][4:8]}.png'><img src='{name}/f{x['file'][4:8]}.png' "
                f"height=120></a></td><td><a href='{name}/c{x['file'][4:8]}.jpg'><img "
                f"src='{name}/c{x['file'][4:8]}.jpg' height=120></a></td></tr>"
            )
        parts.append(
            f"<h2>{html.escape(name)}</h2><p>seed {j['seed']['file']} {j['seed']['box']}; per frame: decode "
            f"{tm['decode']:.1f} ms, NCC {tm['ncc']:.1f} ms, detector {tm['det']:.1f} ms, file read "
            f"{tm['read_file']:.1f} ms; wall {tm['wall_ms']:.0f} ms for {tm['frames']} frames</p>"
            "<table><tr><th>frame</th><th>how</th><th>NCC</th><th>det conf</th><th>tracked box</th>"
            "<th>merged p</th><th>band</th><th>library p</th><th>AF-box merged p</th><th>AF-box band</th>"
            "<th>IoU AF</th><th>AF inside track</th><th>frame</th><th>crop</th></tr>" + ''.join(trs) + "</table>"
        )
    with open(os.path.join(out, 'index.html'), 'w') as f:
        f.write(
            "<!doctype html><meta charset='utf-8'><title>Burst tracker comparison</title><style>body{background:"
            "#111;color:#ddd;font:13px sans-serif}td,th{padding:2px 6px;border-bottom:1px solid #333}"
            "a{color:#8cf}</style><h1>Burst tracker comparison (prototype)</h1><p>Frames: magenta tracked box "
            "(label: how), yellow AF box, cyan the analysis pass's detector box. Bands of the tracked box: "
            "merged model on that box (field/track.py measure). AF-box columns: the stored af_field.py result."
            "</p>" + ''.join(parts)
        )


if __name__ == '__main__':
    main()
