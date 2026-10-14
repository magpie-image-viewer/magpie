"""THROWAWAY research tool (not runtime code): sharpness maps and candidate windows for the local Pair Rating export, so that a
person picks, by eye, the window of each scene where the most detail shows at low ISO (the content gate's t of
pairs_scene_scan.py counts frames with a pattern, not detail, and chose soft places).

Scan mode (default). Per scene --scene NAME:SERIES,SERIES,...:DETAIL (series k = files k*size .. k*size+size-1) it
  1. decodes --frames frames of the detail series (the lowest ISO) once each (rawcrop.sensor of the whole sensor), reads the
     whole crop's RAW Detail fine-band reading (heatlib_box.detail_map, noise slope a from field.framenoise, read variances
     from the Dark Strip) and keeps the --top sharpest frames,
  2. on those frames reads RAW Detail (z_b2: the fine band's energy over the noise model, z_ref, lum_r2post, mean level) on
     every window of the 528 px grid (--step 128, origins multiples of 4 from the crop's corner); a window's score is the mean
     z_b2 of the kept frames. The content gate's t (pairs.content_reading) of the sharpest frame is read on the same grid,
  3. registers one frame of every series of the scene to the sharpest detail frame (phase correlation of the high-passed
     luminance binned 4 x 4, three frames per series, median) -> shifts.json: the sensor px by which a feature of the detail
     frame sits displaced in the series' frame,
  4. writes into --out: overview_<scene>.png (the sharpest frame, 1600 px wide, gamma, a grid labelled every 1024 sensor px),
     heat_<scene>.png (z_b2 over the overview), heat_t_<scene>.png (gate t, same), top8_<scene>.png (the 8 best non-overlapping
     windows, 1:1 from the sharpest frame, 2 rows of 4), cands_<scene>.json (ranked windows), cands.json (all scenes),
     shifts.json, scan_times.json.

Pick mode (--pick): turns the person's choices into the exporter's window file (analysis-scripts/pairs_export_local.py
--windows), same format {"scenes": {name: {"series": [...], "window": [cx, cy]}}}, cx, cy the window centre in sensor px.
  --pick A=x,y   window of scene A with top-left corner (x, y) (the origin the labels and cands.json show)
  --pick A=#3    the rank-3 candidate of cands.json
  --per-series   one entry per series, the window moved by that series' measured shift (shifts.json), named A_s<series>;
                 without it one entry per scene (every series rated at the same sensor point)
Usage: python analysis-scripts/pairs_window_pick.py <folder of CR3> --out <out> --scene A:0,1,2:0 [--scene ...] [--jobs 3]
       python analysis-scripts/pairs_window_pick.py --pick A=3328,1792 --pick B=#2 --out <out> [--per-series]
The source folder is read only; nothing is written under it.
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
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from field import framenoise, heatlib_box, pairs, rawcrop, rawedge, rawfeat_cpp  # noqa: E402

FW = pairs.CS + 2 * pairs.PAD_R  # window side, sensor px (528)
OVERVIEW_W = 1600  # overview width, px
GRID_EVERY = 1024  # overview grid line spacing, sensor px
N_CANDS = 40  # ranked non-overlapping windows kept in cands.json
BIN = 4  # binning of the registration images
REG_FRAMES = (0, 14, 29)  # frames of a series registered to the reference (median)


def _font(size):
    """a PIL font of the given size (the default one when no TrueType font is found)"""
    for p in ('DejaVuSans.ttf', 'LiberationSans-Regular.ttf'):
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def decode(path):
    """whole sensor of a frame -> (full uint16 mosaic with pixel (0, 0) at the sensor origin, info, noise dict (a, status),
    read variances of the four planes)"""
    inf = rawcrop.info(path)
    W, H = inf['sensor']
    full = rawcrop.sensor(path, 0, 0, W, H)
    o0, o1 = inf['ob']
    obv = rawfeat_cpp.ob_variances(full[:, o0:o1], inf['ph'], (o0, 0))
    return full, inf, framenoise.measure_file(path, inf), obv


def detail_of(full, inf, a, obv, x0, y0, x1, y1):
    """RAW Detail reading (dict of heatlib_box.detail_map) of the mosaic window [x0, x1) x [y0, y1) of the full decode"""
    return heatlib_box.detail_map(full[y0:y1, x0:x1], inf['ph'], (x0, y0), inf['black'], obv, a)


def grid_of(inf, step):
    """origins (x0, y0) of the window grid: multiples of 4 from the crop's corner, step apart -> (xs, ys)"""
    cl, ct, cw, ch = inf['crop']
    ox, oy = (cl + 3) & ~3, (ct + 3) & ~3
    return list(range(ox, cl + cw - FW + 1, step)), list(range(oy, ct + ch - FW + 1, step))


def gate_t(full, inf, x0, y0):
    """the content gate's t (pairs.content_reading) of the window at (x0, y0)"""
    win = full[y0 : y0 + FW, x0 : x0 + FW]
    pl, _g = rawedge.planes_of(win, inf['ph'], (x0, y0), inf['black'])
    off = rawedge.offsets_from_plane_offsets(rawfeat_cpp.plane_offsets(inf['ph'], (x0, y0)))
    return pairs.content_reading(pl['G1'], pl['G2'], (off['G2'][0], off['G2'][1]))[1]


def binned(full, inf):
    """float32 luminance image of the crop, binned BIN x BIN (black taken off, all colours summed), for the registration"""
    cl, ct, cw, ch = inf['crop']
    x0, y0 = (cl + 3) & ~3, (ct + 3) & ~3
    a = full[y0 : y0 + (ch - 8) // BIN * BIN, x0 : x0 + (cw - 8) // BIN * BIN].astype(np.float32)
    a -= float(np.mean(inf['black']))
    h, w = a.shape[0] // BIN, a.shape[1] // BIN
    return a.reshape(h, BIN, w, BIN).sum((1, 3)), (x0, y0)


def highpass(x, r=6):
    """x minus its box mean of side 2 r + 1 (separable, cumulative sums), edges by reflection"""
    p = np.pad(x, r, mode='reflect')
    for ax in (0, 1):
        c = np.cumsum(p, axis=ax, dtype=np.float64)
        c = np.concatenate([np.zeros_like(np.take(c, [0], axis=ax)), c], axis=ax)
        n = 2 * r + 1
        p = (np.take(c, range(n, c.shape[ax]), axis=ax) - np.take(c, range(0, c.shape[ax] - n), axis=ax)) / n
    return x - p.astype(np.float32)


def shift_of(ref, mov):
    """displacement of the content, (dx, dy) in the binned images' px: a feature at (x, y) of ref sits at (x + dx, y + dy) of
    mov. Phase correlation of the high-passed, Hann-windowed images with a sub-pixel parabola on the peak -> (dx, dy, peak
    over the median of the correlation surface)"""
    h, w = min(ref.shape[0], mov.shape[0]), min(ref.shape[1], mov.shape[1])
    win = np.hanning(h)[:, None] * np.hanning(w)[None, :]
    A, B = (np.fft.rfft2(highpass(z[:h, :w]) * win) for z in (ref, mov))
    R = np.conj(A) * B
    R /= (
        np.maximum(np.abs(R), 1e-12) ** 0.7
    )  # a little less than whitening: the noise of a faint series does not dominate
    c = np.fft.irfft2(R, s=(h, w))
    iy, ix = np.unravel_index(int(np.argmax(c)), c.shape)
    c0 = c[iy, ix]
    d = []
    for i, n, m1, p1 in (
        (iy, h, c[(iy - 1) % h, ix], c[(iy + 1) % h, ix]),
        (ix, w, c[iy, (ix - 1) % w], c[iy, (ix + 1) % w]),
    ):
        den = m1 - 2 * c0 + p1
        v = i + (0.5 * (m1 - p1) / den if den else 0.0)
        d.append(v - n if v > n / 2 else v)
    return d[1], d[0], float(c.max() / (np.median(np.abs(c)) + 1e-12))


def nonoverlap(order, xs, ys, k):
    """greedy pick of up to k windows from the ranked indices order: a window is kept when it shares no sensor px with a kept one"""
    keep = []
    for i in order:
        if all(abs(xs[i] - xs[j]) >= FW or abs(ys[i] - ys[j]) >= FW for j in keep):
            keep.append(int(i))
            if len(keep) == k:
                break
    return keep


PAL = np.array(
    [(68, 1, 84), (59, 82, 139), (33, 145, 140), (94, 201, 98), (253, 231, 37)], np.float32
)  # a viridis-like ramp


def colour(v):
    """array v in 0..1 -> uint8 RGB through the ramp"""
    x = np.clip(v, 0, 1) * (len(PAL) - 1)
    i = np.minimum(x.astype(int), len(PAL) - 2)
    f = (x - i)[..., None]
    return (PAL[i] * (1 - f) + PAL[i + 1] * f).astype(np.uint8)


def overlay(over, scale, inf, xs, ys, vals, label):
    """the overview (PIL RGB) with the windows' values painted: every window as a translucent rectangle of its step cell; vals
    are scaled to 0..1 between their 5th and 99th percentile. The grid origin is the crop's corner"""
    cl, ct = inf['crop'][0], inf['crop'][1]
    v = np.asarray(vals, np.float32)
    lo, hi = np.percentile(v, 5), np.percentile(v, 99)
    v = (v - lo) / (hi - lo + 1e-9)
    col = colour(v)
    layer = Image.new('RGBA', over.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    step = (xs[1] - xs[0]) if len(xs) > 1 else 128
    k = 0
    for y in ys:
        for x in xs:
            cx0, cy0 = (x + FW / 2 - step / 2 - cl) * scale, (y + FW / 2 - step / 2 - ct) * scale
            d.rectangle([cx0, cy0, cx0 + step * scale, cy0 + step * scale], fill=(*[int(c) for c in col[k]], 150))
            k += 1
    out = Image.alpha_composite(over.convert('RGBA'), layer).convert('RGB')
    ImageDraw.Draw(out).text((8, 6), label, fill=(255, 255, 0), font=_font(22))
    return out


def grid_lines(im, scale, inf):
    """a coordinate grid over im (a copy): a line every GRID_EVERY sensor px, labelled with the sensor coordinate"""
    cl, ct = inf['crop'][0], inf['crop'][1]
    d = ImageDraw.Draw(im)
    f = _font(15)
    x = (cl // GRID_EVERY + 1) * GRID_EVERY
    while (x - cl) * scale < im.width:
        px = (x - cl) * scale
        d.line([(px, 0), (px, im.height)], fill=(255, 60, 60), width=1)
        d.text((px + 3, im.height - 20), f'x {x}', fill=(255, 120, 120), font=f)
        x += GRID_EVERY
    y = (ct // GRID_EVERY + 1) * GRID_EVERY
    while (y - ct) * scale < im.height:
        py = (y - ct) * scale
        d.line([(0, py), (im.width, py)], fill=(255, 60, 60), width=1)
        d.text((3, py + 2), f'y {y}', fill=(255, 120, 120), font=f)
        y += GRID_EVERY
    return im


def scene_job(job):
    """one scene -> dict(scene, cands, shifts, secs, notes). Writes the scene's pngs and cands_<scene>.json into out"""
    name, series, det, files, size, out, step, nframes, top = job
    t0 = time.time()
    fr = files[det * size : (det + 1) * size]
    pick = sorted({int(round(i)) for i in np.linspace(0, len(fr) - 1, nframes)})
    notes = []
    # 1. whole-crop RAW Detail of the sampled frames -> the sharpest `top`
    whole = []
    for i in pick:
        full, inf, nz, obv = decode(fr[i])
        a = nz['a'] if nz.get('status') == 0 and np.isfinite(nz['a']) and nz['a'] > 0 else float('nan')
        cl, ct, cw, ch = inf['crop']
        m = detail_of(full, inf, a if np.isfinite(a) else 1.0, obv, (cl + 3) & ~3, (ct + 3) & ~3, cl + cw, ct + ch)
        whole.append((i, float(m['z_b2']), a))
    good = [w[2] for w in whole if np.isfinite(w[2])]
    a_med = float(np.median(good)) if good else 1.0
    if len(good) < len(whole):
        notes.append(f'{len(whole) - len(good)} frames without an own noise slope took the median {a_med:.1f}')
    kept = sorted(sorted(whole, key=lambda w: -w[1])[:top], key=lambda w: -w[1])
    xs = ys = None
    zb, zr, r2, mean, tg = [], [], [], None, None
    for rank, (i, _z, a) in enumerate(kept):
        full, inf, nz, obv = decode(fr[i])
        a = a if np.isfinite(a) else a_med
        xs, ys = grid_of(inf, step)
        rows = []
        for y in ys:
            for x in xs:
                m = detail_of(full, inf, a, obv, x, y, x + FW, y + FW)
                rows.append((m['z_b2'], m['z_ref'], m['lum_r2post'], float(np.mean(m['mean']))))
        rows = np.array(rows)
        zb.append(rows[:, 0])
        zr.append(rows[:, 1])
        r2.append(rows[:, 2])
        if rank == 0:
            best = (i, fr[i])
            mean = rows[:, 3]
            tg = np.array([gate_t(full, inf, x, y) for y in ys for x in xs])
            full_best, inf_best, ob_best = full, inf, obv
    zb, zr, r2 = (np.mean(z, axis=0) for z in (zb, zr, r2))
    X = np.array([x for y in ys for x in xs])
    Y = np.array([y for y in ys for x in xs])
    order = np.argsort(-zb)
    top8 = nonoverlap(order, X, Y, 8)
    ranked = nonoverlap(order, X, Y, N_CANDS)
    cands = [
        dict(
            rank=r + 1,
            x0=int(X[k]),
            y0=int(Y[k]),
            cx=int(X[k] + FW // 2),
            cy=int(Y[k] + FW // 2),
            z_b2=round(float(zb[k]), 2),
            z_ref=round(float(zr[k]), 2),
            r2post=round(float(r2[k]), 2),
            mean_dn=round(float(mean[k]), 1),
            gate_t=round(float(tg[k]), 1),
        )
        for r, k in enumerate(ranked)
    ]
    # overview, heat maps, top8 from the sharpest frame
    cl, ct, cw, ch = inf_best['crop']
    y = rawcrop.luma(best[1], (0, 0, cw, ch), mosaic=(full_best, (0, 0)))
    hi = float(np.percentile(y[::8, ::8], 99.5))
    disp = (np.clip(y / hi, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)
    scale = OVERVIEW_W / cw
    over = Image.fromarray(disp).resize((OVERVIEW_W, int(round(ch * scale))), Image.LANCZOS).convert('RGB')
    iso = inf_best['iso']
    tag = f'scene {name}  S{det:02d}  ISO {iso}  {os.path.basename(best[1])}'
    grid_lines(over.copy(), scale, inf_best).save(os.path.join(out, f'overview_{name}.png'))
    for fn, vals, lab in (
        (f'heat_{name}.png', zb, f'{tag}  RAW Detail z_b2 per window (mean of {len(kept)} frames)'),
        (f'heat_t_{name}.png', tg, f'{tag}  content gate t per window'),
    ):
        grid_lines(overlay(over, scale, inf_best, xs, ys, vals, lab), scale, inf_best).save(os.path.join(out, fn))
    tile = FW
    hdr = 30
    sheet = Image.new('RGB', (4 * tile, 2 * (tile + hdr)), (20, 20, 20))
    sd = ImageDraw.Draw(sheet)
    ft = _font(19)
    for n, k in enumerate(top8):
        gx, gy = int(X[k]), int(Y[k])
        cr = disp[gy - ct : gy - ct + FW, gx - cl : gx - cl + FW]
        px, py = (n % 4) * tile, (n // 4) * (tile + hdr)
        sheet.paste(Image.fromarray(cr).convert('RGB'), (px, py + hdr))
        sd.text(
            (px + 4, py + 3), f'#{n + 1} x{gx} y{gy}  z {zb[k]:.1f}  t {tg[k]:.1f}  {name}', fill=(255, 255, 0), font=ft
        )
    sheet.save(os.path.join(out, f'top8_{name}.png'))
    # 3. registration of the series to the best detail frame
    ref, _o = binned(full_best, inf_best)
    shifts = {}
    for s in series:
        sf = files[s * size : (s + 1) * size]
        if s == det:
            shifts[str(s)] = dict(dx=0.0, dy=0.0, spread=0.0, peak=None, iso=iso)
            continue
        res = []
        for j in REG_FRAMES:
            full_s, inf_s, _nz, _ob = decode(sf[j])
            img, _o2 = binned(full_s, inf_s)
            res.append(shift_of(ref, img))
        dx = np.array([r[0] for r in res]) * BIN
        dy = np.array([r[1] for r in res]) * BIN
        shifts[str(s)] = dict(
            dx=round(float(np.median(dx)), 1),
            dy=round(float(np.median(dy)), 1),
            spread=round(float(max(np.ptp(dx), np.ptp(dy))), 1),
            peak=round(float(np.median([r[2] for r in res])), 1),
            iso=inf_s['iso'],
        )
    return dict(
        scene=name,
        series=series,
        detail_series=det,
        best_frame=os.path.basename(best[1]),
        frames_kept=[os.path.basename(fr[w[0]]) for w in kept],
        whole_z_b2={os.path.basename(fr[w[0]]): round(w[1], 2) for w in whole},
        cands=cands,
        shifts=shifts,
        notes=notes,
        secs=round(time.time() - t0, 1),
    )


def remeasure_mode(a):
    """--remeasure NAME:SERIES: the shift of one series again on --reg-frames frames spread over it, against the scene's
    sharpest detail frame (cands.json); the median, the spread and every frame's shift go to remeasure.json and the median
    replaces the series' entry of shifts.json"""
    files = sorted(glob.glob(os.path.join(a.src, '*.CR3')) + glob.glob(os.path.join(a.src, '*.cr3')))
    with open(os.path.join(a.out, 'cands.json'), encoding='utf-8') as f:
        cands = json.load(f)
    with open(os.path.join(a.out, 'shifts.json'), encoding='utf-8') as f:
        shifts = json.load(f)
    report = {}
    for spec in a.remeasure:
        name, s = spec.split(':')
        det = cands[name]['detail_series']
        best = next(p for p in files if os.path.basename(p) == cands[name]['best_frame'])
        full, inf, _nz, _ob = decode(best)
        ref, _o = binned(full, inf)
        sf = files[int(s) * a.size : (int(s) + 1) * a.size]
        idx = sorted({int(round(i)) for i in np.linspace(0, len(sf) - 1, a.reg_frames)})
        res = []
        for j in idx:
            full_s, inf_s, _nz, _ob = decode(sf[j])
            img, _o2 = binned(full_s, inf_s)
            dx, dy, pk = shift_of(ref, img)
            res.append(dict(frame=j, dx=round(dx * BIN, 1), dy=round(dy * BIN, 1), peak=round(pk, 1)))
        # a fit at exactly (0, 0) is the fixed pattern of a noisy frame, not a measured shift: left out when others remain
        use = [r for r in res if abs(r['dx']) >= 0.5 or abs(r['dy']) >= 0.5]
        use = use if len(use) >= 3 else res
        dx = np.array([r['dx'] for r in use])
        dy = np.array([r['dy'] for r in use])
        med = dict(
            dx=round(float(np.median(dx)), 1),
            dy=round(float(np.median(dy)), 1),
            spread=round(float(max(np.ptp(dx), np.ptp(dy))), 1),
            peak=round(float(np.median([r['peak'] for r in use])), 1),
            n_used=len(use),
            iso=inf_s['iso'],
        )
        report[spec] = dict(median=med, frames=res, detail_series=det)
        shifts[name][s] = med
        print(spec, json.dumps(report[spec]), flush=True)
    with open(os.path.join(a.out, 'remeasure.json'), 'w', encoding='utf-8') as f:
        json.dump(report, f, indent=1)
    with open(os.path.join(a.out, 'shifts.json'), 'w', encoding='utf-8') as f:
        json.dump(shifts, f, indent=1)


def pick_mode(a):
    """--pick: write the exporter's window file from the person's choices (see the module docstring)"""
    with open(os.path.join(a.out, 'cands.json'), encoding='utf-8') as f:
        cands = json.load(f)
    shifts = {}
    if a.per_series:
        with open(os.path.join(a.out, 'shifts.json'), encoding='utf-8') as f:
            shifts = json.load(f)
    scenes = {}
    for spec in a.pick:
        name, where = spec.split('=')
        info = cands[name]
        if where.startswith('#'):
            c = info['cands'][int(where[1:]) - 1]
            cx, cy = c['cx'], c['cy']
        else:
            x0, y0 = (int(v) for v in where.split(','))
            cx, cy = x0 + FW // 2, y0 + FW // 2
        if not a.per_series:
            scenes[name] = dict(series=info['series'], window=[cx, cy])
            continue
        for s in info['series']:
            sh = shifts[name][str(s)]
            scenes[f'{name}_s{s}'] = dict(series=[s], window=[int(round(cx + sh['dx'])), int(round(cy + sh['dy']))])
    path = os.path.join(a.out, 'windows.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(dict(scenes=scenes), f, indent=1)
    print(json.dumps(dict(scenes=scenes), indent=1))
    print('wrote', path)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('src', nargs='?', default='')
    ap.add_argument('--out', required=True)
    ap.add_argument('--scene', action='append', default=[])
    ap.add_argument('--size', type=int, default=30)
    ap.add_argument('--step', type=int, default=128, help='grid step, sensor px (a multiple of 4)')
    ap.add_argument('--frames', type=int, default=8, help='frames of the detail series read whole (spread evenly)')
    ap.add_argument('--top', type=int, default=3, help='sharpest frames the window scores are averaged over')
    ap.add_argument('--jobs', type=int, default=3)
    ap.add_argument(
        '--pick', action='append', default=[], help='NAME=x,y (window origin) or NAME=#rank; writes windows.json'
    )
    ap.add_argument(
        '--per-series', action='store_true', help='pick mode: one entry per series, moved by its measured shift'
    )
    ap.add_argument(
        '--remeasure', action='append', default=[], help='NAME:SERIES, shift measured again (see remeasure_mode)'
    )
    ap.add_argument('--reg-frames', type=int, default=8, help='remeasure mode: frames of the series registered')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    if a.remeasure:
        return remeasure_mode(a)
    if a.pick:
        return pick_mode(a)
    files = sorted(glob.glob(os.path.join(a.src, '*.CR3')) + glob.glob(os.path.join(a.src, '*.cr3')))
    jobs = []
    for spec in a.scene:
        name, ser, det = spec.split(':')
        jobs.append((name, [int(x) for x in ser.split(',')], int(det), files, a.size, a.out, a.step, a.frames, a.top))
    t0 = time.time()
    res = {}
    with ProcessPoolExecutor(a.jobs) as ex:
        for r in ex.map(scene_job, jobs):
            res[r['scene']] = r
            print(r['scene'], 'done', r['secs'], 's', flush=True)
            with open(os.path.join(a.out, f'cands_{r["scene"]}.json'), 'w', encoding='utf-8') as f:
                json.dump(r, f, indent=1)
    with open(os.path.join(a.out, 'cands.json'), 'w', encoding='utf-8') as f:
        json.dump(res, f, indent=1)
    with open(os.path.join(a.out, 'shifts.json'), 'w', encoding='utf-8') as f:
        json.dump({k: v['shifts'] for k, v in res.items()}, f, indent=1)
    with open(os.path.join(a.out, 'scan_times.json'), 'w', encoding='utf-8') as f:
        json.dump(
            dict(total_s=round(time.time() - t0, 1), per_scene={k: v['secs'] for k, v in res.items()}), f, indent=1
        )
    print('total', round(time.time() - t0, 1), 's')


if __name__ == '__main__':
    main()
