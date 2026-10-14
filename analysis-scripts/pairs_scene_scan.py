"""Scene window scan for the local Pair Rating export: finds, for each scene (one tripod framing, several series), the window
of the sensor where the content gate reads the most detail, so that the exporter can rate every series of the scene there
(analysis-scripts/pairs_export_local.py --windows).

For the frames of the scene's detail series (the 6400 / 12800 ones, named with --series) it decodes the whole sensor once,
cuts every window of the grid (the exporter's window size, origins multiples of 4 so every window keeps the Bayer phase) and
reads field.pairs.content_reading on it. The window with the highest mean-of-top-frames t wins, a window where several
frames reach GATE_T preferred; it is the best t of any frame, ties broken by the number of frames with t >= GATE_T.
Writes <out>/windows.json (the exporter's window file), <out>/scan.json (per scene: window, t, frames at GATE_T, the
centre window's t) and <out>/scene_<name>.png (a downsized frame with the window drawn).

Usage: python analysis-scripts/pairs_scene_scan.py <folder of CR3> --out <out> --scene A:0,1,2:1 [--scene B:3,4,5,6:3 ...]
           [--size 30] [--step 256] [--frames 6]
  --scene NAME:SERIES,SERIES,...:DETAIL  the series of the scene and the one scanned; series k = files k*size .. k*size+size-1.
Throwaway research tool: nothing under the source folder is written.
"""

import argparse
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from field import pairs, rawcrop, rawedge, rawfeat_cpp  # noqa: E402


def scan_frame(path, step):
    """every grid window of one frame -> (list of (x0, y0, t), (cx, cy, t) of the frame centre window, downsized RGB
    thumbnail array, crop, full-sensor size)"""
    inf = rawcrop.info(path)
    cl, ct, cw, ch = inf['crop']
    fw = pairs.CS + 2 * pairs.PAD_R
    full = rawcrop.sensor(path, cl, ct, cl + cw, ct + ch)
    ox, oy = cl, ct  # the mosaic's origin on the sensor; keep it a multiple of 4 for the phase
    ox4, oy4 = (ox + 3) & ~3, (oy + 3) & ~3
    out = []

    def read(x0, y0):
        win = full[y0 - oy : y0 - oy + fw, x0 - ox : x0 - ox + fw]
        pl, _g = rawedge.planes_of(win, inf['ph'], (x0, y0), inf['black'])
        off = rawedge.offsets_from_plane_offsets(rawfeat_cpp.plane_offsets(inf['ph'], (x0, y0)))
        return pairs.content_reading(pl['G1'], pl['G2'], (off['G2'][0], off['G2'][1]))[1]

    for y0 in range(oy4, oy + ch - fw + 1, step):
        for x0 in range(ox4, ox + cw - fw + 1, step):
            out.append((x0, y0, read(x0, y0)))
    x0c, y0c = pairs._origin(cl + cw / 2, ct + ch / 2, inf['crop'], fw)
    centre = (x0c + fw // 2, y0c + fw // 2, read(x0c, y0c))
    g = full[::16, ::16].astype(np.float32)
    g = np.clip((g - g.min()) / (np.percentile(g, 99.5) - g.min() + 1e-6), 0, 1) ** 0.5
    return out, centre, (g * 255).astype(np.uint8), inf['crop']


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('src')
    ap.add_argument('--out', required=True)
    ap.add_argument('--scene', action='append', required=True)
    ap.add_argument('--size', type=int, default=30)
    ap.add_argument('--step', type=int, default=256, help='grid step, sensor px (a multiple of 4)')
    ap.add_argument('--frames', type=int, default=6, help='frames of the detail series scanned (spread evenly)')
    a = ap.parse_args()
    files = sorted(glob.glob(os.path.join(a.src, '*.CR3')) + glob.glob(os.path.join(a.src, '*.cr3')))
    os.makedirs(a.out, exist_ok=True)
    fw = pairs.CS + 2 * pairs.PAD_R
    scenes, scan = {}, {}
    for spec in a.scene:
        name, ser, det = spec.split(':')
        series = [int(x) for x in ser.split(',')]
        det = int(det)
        fr = files[det * a.size : (det + 1) * a.size]
        pick = [fr[i] for i in sorted({int(round(i)) for i in np.linspace(0, len(fr) - 1, a.frames)})]
        ts, cts, thumb, crop = None, [], None, None
        for p in pick:
            wins, cen, thumb, crop = scan_frame(p, a.step)
            ts = np.array([[w[2] for w in wins]]) if ts is None else np.vstack([ts, [w[2] for w in wins]])
            cts.append(cen[2])
            grid = [(w[0], w[1]) for w in wins]
            print(
                name, os.path.basename(p), 'best', round(float(ts[-1].max()), 1), 'centre', round(cen[2], 1), flush=True
            )
        n4 = (ts >= pairs.GATE_T).sum(axis=0)
        best = ts.max(axis=0)
        # best window: most frames at GATE_T, ties by the best t
        k = int(np.lexsort((best, n4))[-1])
        x0, y0 = grid[k]
        win = [x0 + fw // 2, y0 + fw // 2]
        scenes[name] = dict(series=series, window=win)
        scan[name] = dict(
            series=series,
            detail_series=det,
            window=win,
            t_best=round(float(best[k]), 1),
            frames_t4=int(n4[k]),
            frames_scanned=len(pick),
            centre_t=[round(float(c), 1) for c in cts],
        )
        im = Image.fromarray(thumb).convert('RGB')
        d = ImageDraw.Draw(im)
        s = 16
        d.rectangle(
            [(x0 - crop[0]) / s, (y0 - crop[1]) / s, (x0 - crop[0] + fw) / s, (y0 - crop[1] + fw) / s],
            outline=(255, 0, 0),
            width=2,
        )
        im.save(os.path.join(a.out, f'scene_{name}.png'))
    with open(os.path.join(a.out, 'windows.json'), 'w', encoding='utf-8') as f:
        json.dump(dict(scenes=scenes), f, indent=1)
    with open(os.path.join(a.out, 'scan.json'), 'w', encoding='utf-8') as f:
        json.dump(scan, f, indent=1)
    print(json.dumps(scan, indent=1))


if __name__ == '__main__':
    main()
