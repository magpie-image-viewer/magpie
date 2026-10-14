"""Local export for Pair Rating: prepare bursts of CR3 files once and keep everything the rating page shows in a folder,
so that the viewer serves and rates them with the RAW drive unmounted.

For each burst (a series of consecutive CR3 files) it
  1. picks the reference: with a window, the frame with the highest RAW Detail z_b2 at that window; without one, the frame
     with the highest content-gate t (field.pairs.content_reading) at the frame's first part (the gate then judges it),
  2. runs field.pairs.prepare (registration, noise models, machine readings, anchors, cached pictures) and
  3. writes field.pairs.save_local into <out>/<dir>/burst.npz.
<out>/index.json lists the bursts with the key picks.csv files them under (made from the original CR3 file names, so a
later analysis joins picks.csv on them). A burst the gate refuses gets no burst.npz; the reason is printed and kept in
<out>/refused.json. Nothing is written under the source folder; reading it is the only access.

Rate from the export (no RAW access):
    MAGPIE_PAIR_LOCAL=<out> python af_viewer.py --host 127.0.0.1 --port 8102 --state-dir <state> --ratings <scratch>/r.csv
then open /pairs.html. The picks are <state>/picks.csv.

A window file (--windows) replaces the parts for the series it names: the crops of every frame centre on that sensor point
(the point of most detail found for the scene), the part is named 'scene' (the part column of picks.csv, so keys do not collide
with the parts of other exports), and the frame centre's reading is recorded as a comparison (centre_t, and the 'centre' entry
of gate). With --force a series whose gate fails at the window is exported anyway, gate_how 'forced', and index.json marks it.

Window file, JSON: {"scenes": {"A": {"series": [0, 1, 2], "window": [cx, cy]}, ...}}; cx, cy in sensor px (the centre of the
window; analysis-scripts/pairs_scene_scan.py finds it).

Usage: python analysis-scripts/pairs_export_local.py <folder of CR3> --out <out> --state-dir <scratch state>
           [--size 30] [--jobs 4] [--only 0,3,5] [--windows windows.json] [--force]
"""

import argparse
import glob
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import numpy as np  # noqa: E402

import af_viewer  # noqa: E402
import pairs_window_pick as pwp  # noqa: E402
from field import fastframe, framenoise, heatlib_box, pairs, rawcrop, rawedge, rawfeat_cpp  # noqa: E402

ANCHOR_FRAMES = 6  # frames of a series sampled (whole-crop z_b2) to find the anchor the series is registered to


def _init(state_dir):
    """worker start: a scratch state folder of its own (the part store, pair_cands, replaces its file by name: two
    workers sharing a folder would race)"""
    own = os.path.join(state_dir, f'w{os.getpid()}')
    os.makedirs(own, exist_ok=True)
    af_viewer.set_state_dir(own)


def window_t(path, window=None):
    """the content gate's two readings (bins, t) of one frame's window: window (cx, cy sensor px) when given, else the first
    part the frame has in PART_ORDER, else the frame centre, as pairs.prepare reads the reference -> (bins, t)"""
    inf = rawcrop.info(path)
    cl, ct, cw, ch = inf['crop']
    fw = pairs.CS + 2 * pairs.PAD_R
    if window:
        cx, cy = window
    else:
        cands = af_viewer.pair_cands(path)
        kinds = [k for k in pairs.PART_ORDER if cands.get(k)] or ['centre']
        c0 = pairs.part_centre(cands, kinds[0], inf['crop'])[0] if kinds[0] != 'centre' else None
        cx, cy = c0 if c0 else (cl + cw / 2, ct + ch / 2)
    x0, y0 = pairs._origin(cx, cy, inf['crop'], fw)
    win = rawcrop.sensor(path, x0, y0, x0 + fw, y0 + fw)
    pl, _g1 = rawedge.planes_of(win, inf['ph'], (x0, y0), inf['black'])
    off = rawedge.offsets_from_plane_offsets(rawfeat_cpp.plane_offsets(inf['ph'], (x0, y0)))
    return pairs.content_reading(pl['G1'], pl['G2'], (off['G2'][0], off['G2'][1]))


def _decode(path):
    """whole-sensor decode of one frame -> (mosaic, info, noise slope a, read variances of the four planes)"""
    inf = rawcrop.info(path)
    W, H = inf['sensor']
    full = rawcrop.sensor(path, 0, 0, W, H)
    o0, o1 = inf['ob']
    obv = rawfeat_cpp.ob_variances(full[:, o0:o1], inf['ph'], (o0, 0))
    nz = framenoise.measure_file(path, inf)
    a = nz['a'] if nz.get('status') == 0 and np.isfinite(nz['a']) and nz['a'] > 0 else 1.0
    return full, inf, a, obv


def _detail_at(full, inf, a, obv, window):
    """RAW Detail z_b2 (heatlib_box.detail_map) of the window pairs.prepare decodes, centre window (cx, cy) -> float"""
    fw = pairs.CS + 2 * pairs.PAD_R
    x0, y0 = pairs._origin(window[0], window[1], inf['crop'], fw)
    m = heatlib_box.detail_map(full[y0 : y0 + fw, x0 : x0 + fw], inf['ph'], (x0, y0), inf['black'], obv, a)
    return float(m['z_b2'])


def choose_reference(files, window):
    """the reference frame of a series with a window: the frame with the highest RAW Detail z_b2 (the fine-band energy over
    the frame's own noise model) at the place the window's content is in that frame. The camera drifts within a series, so
    the window is not at one sensor point: every frame is registered to the sharpest of ANCHOR_FRAMES sampled frames (whole
    crop z_b2; phase correlation of pairs_window_pick.shift_of) and its window is the series' window moved by its
    displacement minus the median displacement (the window is the series' median pose). Returns (ref, window of the ref
    frame (cx, cy), z_b2 list, shift list of (dx, dy) sensor px relative to the median pose)"""
    n = len(files)
    best = None
    for i in sorted({int(round(v)) for v in np.linspace(0, n - 1, ANCHOR_FRAMES)}):
        full, inf, a, obv = _decode(files[i])
        cl, ct, cw, ch = inf['crop']
        x0, y0 = (cl + 3) & ~3, (ct + 3) & ~3
        m = heatlib_box.detail_map(full[y0 : ct + ch, x0 : cl + cw], inf['ph'], (x0, y0), inf['black'], obv, a)
        if best is None or m['z_b2'] > best[0]:
            best = (float(m['z_b2']), pwp.binned(full, inf)[0])
    sh = []
    for p in files:
        full, inf, _a, _obv = _decode(p)
        dx, dy, _pk = pwp.shift_of(best[1], pwp.binned(full, inf)[0])
        sh.append((dx * pwp.BIN, dy * pwp.BIN))
    med = np.median(np.array(sh), axis=0)
    rel = [(dx - med[0], dy - med[1]) for dx, dy in sh]
    zs = []
    for p, (dx, dy) in zip(files, rel):
        full, inf, a, obv = _decode(p)
        zs.append(_detail_at(full, inf, a, obv, (window[0] + dx, window[1] + dy)))
    ref = int(np.argmax(zs))
    return ref, (window[0] + rel[ref][0], window[1] + rel[ref][1]), zs, rel


def export_one(args):
    """one burst: reference choice, prepare, save_local -> dict(n, id, key, dir, iso, ref, gate, how, error)"""
    n, files, out, window, force = args
    t0 = time.time()
    meta, _h, _j = fastframe._meta(files[0], os.path.basename(files[0]), False)
    iso = meta.get('ISO')
    exp = meta.get('ExposureTime')
    shut = f'1/{round(1 / exp)}' if exp and exp < 1 else f'{exp}'
    sid = f'S{n:02d} ISO {iso} {shut} s'
    key = af_viewer.pair_key(files)
    row = dict(n=n, id=sid, key=key, dir=f's{n:02d}', iso=iso, count=len(files), first=os.path.basename(files[0]))
    if window:
        # the reference is the frame with the most fine-band detail at the series' window (z_b2), not the gate's highest t:
        # the base pool of pairs.prepare is the frames it can read against the reference, so a blurry one starves it
        ref, window, zs, rel = choose_reference(files, window)
        rt = window_t(files[ref], window)
        row.update(
            window=[round(window[0], 1), round(window[1], 1)],
            drift=[[round(float(dx), 1), round(float(dy), 1)] for dx, dy in rel],
            ref=ref,
            ref_z=round(zs[ref], 2),
            ref_bins=rt[0],
            ref_t=round(rt[1], 1),
            z_b2=[round(z, 2) for z in zs],
        )
    else:
        read = [window_t(p, window) for p in files]
        ref = int(np.argmax([r[1] for r in read]))
        row.update(
            ref=ref,
            ref_bins=read[ref][0],
            ref_t=round(read[ref][1], 1),
            frames_t4=int(sum(r[1] >= pairs.GATE_T for r in read)),
        )
    b = pairs.Burst(key, sid, files)
    try:
        pairs.prepare(b, ref, af_viewer.pair_cands, window=window, force=force, keep_ref=bool(window))
    except pairs.NotRatable as e:
        row.update(error=f'Not ratable: {e}', gate=[list(g) for g in b.gate])
        if window:
            row['centre_t'] = next((g[2] for g in b.gate if g[0] == 'centre'), None)
        return row
    if window:
        row['centre_t'] = next((g[2] for g in b.gate if g[0] == 'centre'), None)
    size = pairs.save_local(b, os.path.join(out, row['dir']))
    row.update(gate=[list(g) for g in b.gate], how=b.gate_how, part=b.part, bytes=size, secs=round(time.time() - t0))
    return row


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('src', help='folder of CR3 files (read only)')
    ap.add_argument('--out', required=True, help='export folder (created)')
    ap.add_argument('--state-dir', required=True, help='scratch state folder for the part store')
    ap.add_argument('--size', type=int, default=30, help='frames per burst, consecutive files in name order')
    ap.add_argument('--jobs', type=int, default=4)
    ap.add_argument('--only', default='', help='comma list of burst numbers (0-based) to export')
    ap.add_argument(
        '--windows', default='', help='JSON file of scene windows (see the header); a series it names is read there'
    )
    ap.add_argument(
        '--force', action='store_true', help='export a series whose gate fails at its window (gate_how forced)'
    )
    a = ap.parse_args()
    files = sorted(glob.glob(os.path.join(a.src, '*.CR3')) + glob.glob(os.path.join(a.src, '*.cr3')))
    groups = [files[i : i + a.size] for i in range(0, len(files), a.size)]
    only = {int(x) for x in a.only.split(',') if x.strip()}
    win = {}
    if a.windows:
        with open(a.windows, encoding='utf-8') as f:
            for sc in json.load(f)['scenes'].values():
                for n in sc['series']:
                    win[int(n)] = tuple(float(v) for v in sc['window'])
    jobs = [(n, g, a.out, win.get(n), a.force) for n, g in enumerate(groups) if len(g) > 1 and (not only or n in only)]
    os.makedirs(a.out, exist_ok=True)
    rows = []
    with ProcessPoolExecutor(a.jobs, initializer=_init, initargs=(a.state_dir,)) as ex:
        for row in ex.map(export_one, jobs):
            rows.append(row)
            print(json.dumps(row), flush=True)
    keep = [r for r in rows if 'error' not in r]
    idx = os.path.join(a.out, 'index.json')
    old = []
    try:
        with open(idx, encoding='utf-8') as f:
            old = [b for b in json.load(f).get('bursts', []) if b.get('series') not in {r['n'] for r in rows}]
    except (OSError, ValueError):
        pass
    bursts = sorted(
        old
        + [
            dict(
                id=r['id'],
                key=r['key'],
                n=r['count'],
                iso=r['iso'],
                dir=r['dir'],
                series=r['n'],
                gate_how=r.get('how', ''),
                **({'note': 'no detail measured here: forced'} if r.get('how') == 'forced' else {}),
            )
            for r in keep
        ],
        key=lambda b: b.get('series', 0),
    )
    with open(idx, 'w', encoding='utf-8') as f:
        json.dump(dict(bursts=[{k: v for k, v in b.items()} for b in bursts]), f, indent=1)
    with open(os.path.join(a.out, 'refused.json'), 'w', encoding='utf-8') as f:
        json.dump([r for r in rows if 'error' in r], f, indent=1)
    print(f'{len(keep)} exported, {len(rows) - len(keep)} refused, {sum(r.get("bytes", 0) for r in keep) / 1e6:.0f} MB')


if __name__ == '__main__':
    main()
