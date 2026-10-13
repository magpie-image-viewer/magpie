# PROTOTYPE, not runtime code. eagle, 2026-10-14. numpy only (PIL only to draw the PNG panels).
"""Alias focus map: does the Alias Map tile set locate the in-focus region?

Per frame (maps of 2026-10-14-alias-cert-run.py, region f: 2048 sensor px around the AF box, the whole active area for
items 8, 15, 40):
- alias peak: argmax of the 5 x 5-tile box count of certain tiles (160 sensor px); centroid of the certain tiles;
- S1 peak: argmax of the 5 x 5-tile mean of S1 (noise-normalised in-band hp energy, the 5p control), the "sharpest
  tile" of an existing reading;
- targets: the pair crop (the part the user judged; on frames below 3 px it is in focus by the user's picks) and the AF
  box, each grown by 64 sensor px;
- hit: the peak's tile centre is inside the grown target; baseline: the target's share of the valid tiles (a random
  peak); enrichment: share of the certain tiles inside the target over the target's share of the valid tiles.

  $MAGPIE_PY notes/eagle/proto/2026-10-14-alias-focusmap-eval.py [--png]
"""

import argparse
import csv
import glob
import io
import os
import sys

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, REPO)
DATA = os.path.join(os.path.dirname(REPO), 'magpie-data')
OUT = os.path.join(DATA, '_scratch', 'alias-cert')
GROW = 64
NB = 1000
FA = 0.002  # false-alarm share of a certain tile on noise (aliasmap docstring / ALGORITHMS row)


def box_sum(x, r=2):
    p = np.pad(x, r)
    c = np.pad(np.cumsum(np.cumsum(p, 0), 1), ((1, 0), (1, 0)))
    k = 2 * r + 1
    return c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]


def frame_maps(row):
    fn = os.path.join(OUT, 'maps', row['frame'].replace('.CR3', '') + f'_i{row["item"]}.npz')
    if not os.path.exists(fn):
        return None
    z = np.load(fn)
    return {k: z[k] for k in z.files}


def analyse(row, M):
    mask, s1, z = M['mask'], M['s1'], M['z']
    valid = np.isfinite(z)
    side, x0, y0 = int(M['side']), int(M['x0']), int(M['y0'])
    ny, nx = mask.shape
    yc = y0 + side * (np.arange(ny) + 0.5)
    xc = x0 + side * (np.arange(nx) + 0.5)
    XX, YY = np.meshgrid(xc, yc)

    def inside(rx, ry, rs):
        return (XX >= rx - GROW) & (XX < rx + rs + GROW) & (YY >= ry - GROW) & (YY < ry + rs + GROW)

    dens = box_sum(mask.astype(float))
    s1v = np.where(valid & np.isfinite(s1), s1, 0.0)
    s1m = box_sum(s1v) / np.maximum(box_sum(valid.astype(float)), 1)
    ia = np.unravel_index(np.argmax(dens), dens.shape)
    is1 = np.unravel_index(np.argmax(s1m), s1m.shape)
    n = int(mask.sum())
    out = dict(n=n, valid=int(valid.sum()), excess=n / max(1.0, FA * valid.sum()), dens_max=float(dens.max()))
    if n:
        out['cx'] = float(XX[mask].mean())
        out['cy'] = float(YY[mask].mean())
    # top-n S1 tiles (same count as the certain tiles) for a like-for-like enrichment
    k = max(1, n)
    order = np.argsort(np.where(valid, s1v, -np.inf).ravel())[::-1][:k]
    tops1 = np.zeros(mask.size, bool)
    tops1[order] = True
    tops1 = tops1.reshape(mask.shape)
    for t, key in (('crop', ('crop_x', 'crop_y', 'crop_s')), ('box', ('box_x', 'box_y', 'box_s'))):
        try:
            rx, ry, rs = (float(row[q]) for q in key)
        except (ValueError, KeyError):
            continue
        tin = inside(rx, ry, rs) & valid
        base = tin.sum() / max(1, valid.sum())
        out[f'{t}_base'] = base
        out[f'{t}_hitA'] = float(tin[ia]) if dens.max() >= 2 else np.nan
        out[f'{t}_hitS'] = float(tin[is1])
        out[f'{t}_enrA'] = (mask & tin).sum() / max(1, n) / max(base, 1e-9) if n else np.nan
        out[f'{t}_enrS'] = (tops1 & tin).sum() / k / max(base, 1e-9)
        out[f'{t}_shareA'] = (mask & tin).sum() / max(1, n) if n else np.nan
        if n:
            out[f'{t}_dist'] = float(np.hypot(out['cx'] - (rx + rs / 2), out['cy'] - (ry + rs / 2)))
    out['peakA'] = (float(XX[ia]), float(YY[ia]))
    out['peakS'] = (float(XX[is1]), float(YY[is1]))
    return out


def boot_mean(vals, bursts, rng):
    vals, bursts = np.asarray(vals, float), np.asarray(bursts)
    ok = np.isfinite(vals)
    vals, bursts = vals[ok], bursts[ok]
    ub = np.unique(bursts)
    groups = [vals[bursts == b] for b in ub]
    bs = []
    for _ in range(NB):
        pick = rng.integers(0, len(ub), len(ub))
        bs.append(np.concatenate([groups[i] for i in pick]).mean())
    return vals.mean(), np.percentile(bs, 2.5), np.percentile(bs, 97.5), len(vals), len(ub)


def png(rows_res, item):
    from PIL import Image, ImageDraw

    from field import cr3

    sel = [(r, M, a) for r, M, a in rows_res if int(r['item']) == item]
    sel.sort(key=lambda t: float(t[0]['D_px']))
    sel = [sel[0], sel[len(sel) // 2], sel[-1]] if len(sel) >= 3 else sel
    panels = []
    for r, M, a in sel:
        _, jpg = cr3.read_cr3(r['path'])
        im = Image.open(io.BytesIO(jpg)).convert('RGB')
        cl, ct = int(M['crop'][0]), int(M['crop'][1])
        sc = 1024 / im.width
        im = im.resize((1024, int(im.height * sc)))
        dr = ImageDraw.Draw(im, 'RGBA')
        side = int(M['side'])
        for i, j in zip(*np.nonzero(M['mask'])):
            x = (int(M['x0']) - cl + side * j) * sc
            y = (int(M['y0']) - ct + side * i) * sc
            dr.rectangle([x, y, x + side * sc, y + side * sc], fill=(255, 0, 255, 150))
        for key, col in (
            (('crop_x', 'crop_y', 'crop_s'), (0, 255, 0, 255)),
            (('box_x', 'box_y', 'box_s'), (255, 255, 0, 255)),
        ):
            try:
                rx, ry, rs = (float(r[q]) for q in key)
            except ValueError:
                continue
            dr.rectangle(
                [(rx - cl) * sc, (ry - ct) * sc, (rx + rs - cl) * sc, (ry + rs - ct) * sc], outline=col, width=2
            )
        for pk, col in (('peakA', (255, 0, 255, 255)), ('peakS', (0, 200, 255, 255))):
            x, y = a[pk]
            x, y = (x - cl) * sc, (y - ct) * sc
            dr.ellipse([x - 9, y - 9, x + 9, y + 9], outline=col, width=3)
        dr.text(
            (6, 6),
            f'item {item} {r["frame"]} D {float(r["D_px"]):.1f} px ISO {r["iso"]} alias tiles {a["n"]}',
            fill=(255, 255, 255, 255),
        )
        panels.append(im)
    W = sum(p.width for p in panels)
    H = max(p.height for p in panels)
    canvas = Image.new('RGB', (W, H))
    x = 0
    for p in panels:
        canvas.paste(p, (x, 0))
        x += p.width
    fn = os.path.join(OUT, f'focusmap-item{item}.png')
    canvas.save(fn)
    return fn


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--png', action='store_true')
    a = ap.parse_args()
    rows = [
        r for r in csv.DictReader(open(os.path.join(OUT, 'frames.csv'))) if r['in_fits'] == '1' and not r.get('err')
    ]
    res = []
    for r in rows:
        M = frame_maps(r)
        if M is not None:
            res.append((r, M, analyse(r, M)))
    rng = np.random.default_rng(7)
    out = [f'frames with maps {len(res)}']
    for name, sel in (
        ('all, alias excess >= 3 (n >= 3 x false-alarm count)', lambda r, A: A['excess'] >= 3),
        ('D < 3 px, excess >= 3', lambda r, A: A['excess'] >= 3 and float(r['D_px']) < 3),
        ('D >= 3 px, excess >= 3', lambda r, A: A['excess'] >= 3 and float(r['D_px']) >= 3),
        (
            'D < 3 px, excess >= 3, items 8/15/40 out',
            lambda r, A: A['excess'] >= 3 and float(r['D_px']) < 3 and int(r['item']) not in (8, 15, 40),
        ),
    ):
        S = [(r, A) for r, M, A in res if sel(r, A)]
        if not S:
            continue
        bur = [r['burst'] for r, A in S]
        out.append(
            f'\n{name}: frames {len(S)}, bursts {len(set(bur))}, median certain tiles '
            f'{np.median([A["n"] for r, A in S]):.0f}, median excess {np.median([A["excess"] for r, A in S]):.1f}'
        )
        for t in ('crop', 'box'):
            for k in ('base', 'hitA', 'hitS', 'enrA', 'enrS', 'shareA'):
                vals = [A.get(f'{t}_{k}', np.nan) for r, A in S]
                m, lo, hi, n, nb = boot_mean(vals, bur, rng)
                out.append(f'  {t} {k:7s} {m:.3f} [{lo:.3f}, {hi:.3f}] (n {n}, bursts {nb})')
            d = [A.get(f'{t}_dist', np.nan) for r, A in S]
            out.append(f'  {t} centroid-to-centre distance median {np.nanmedian(d):.0f} sensor px')
    out.append(
        '\nAF-miss items, per frame: item frame D ISO n excess crop_hitA crop_hitS box_hitA box_hitS '
        'crop_shareA box_shareA'
    )
    for r, M, A in sorted(res, key=lambda t: (int(t[0]['item']), t[0]['frame'])):
        if int(r['item']) in (8, 15, 40):
            out.append(
                f'  {r["item"]} {r["frame"]} {float(r["D_px"]):.1f} {r["iso"]} {A["n"]} {A["excess"]:.1f} '
                f'{A.get("crop_hitA", np.nan)} {A.get("crop_hitS", np.nan)} {A.get("box_hitA", np.nan)} '
                f'{A.get("box_hitS", np.nan)} {A.get("crop_shareA", np.nan):.3f} {A.get("box_shareA", np.nan):.3f}'
            )
    txt = '\n'.join(out)
    print(txt)
    open(os.path.join(OUT, 'focusmap.txt'), 'w').write(txt + '\n')
    if a.png:
        for it in (8, 15, 40):
            print('wrote', png(res, it))


if __name__ == '__main__':
    main()
