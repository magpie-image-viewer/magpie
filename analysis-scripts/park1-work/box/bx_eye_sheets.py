"""Eye-check sheets S1-S4 (plan: box/eye/PLAN.md, fixed before generation).

usage: python3 bx_eye_sheets.py [-j 12]   -> box/eye/S{1..4}_NN.jpg, box/eye/key_S{1..4}.csv
Raws are only read (af_bird.read_cr3 -> embedded full-size JPEG). Panels carry random IDs only.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, json, os, secrets, argparse
from multiprocessing import Pool
import numpy as np, pandas as pd
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, PATHS.REPO)
from core import af_bird  # noqa: E402
from bx_load import OUT

RAW = f'{PATHS.RAWS}/shoots/park1/'
EYE = OUT + 'eye/'
rng = np.random.default_rng(20260925)
FONT = ImageFont.load_default()
try:
    FONT = ImageFont.truetype('/usr/share/fonts/TTF/DejaVuSans-Bold.ttf', 18)
except Exception:
    pass


def img(d, fn):
    _, jpg = af_bird.read_cr3(RAW + d + '/' + fn)
    import io

    return Image.open(io.BytesIO(jpg)).convert('RGB')


def parse(s):
    if not isinstance(s, str) or not s:
        return None
    v = [float(x) for x in s.split(';')[0].split(',')]
    return v if len(v) == 4 else None


def crop_scaled(im, cx, cy, size, out):
    W, H = im.size
    size = min(size, H)
    x0 = int(min(max(0, cx - size / 2), W - size))
    y0 = int(min(max(0, cy - size / 2), H - size))
    c = im.crop((x0, y0, x0 + int(size), y0 + int(size))).resize((out, out), Image.LANCZOS)
    return c, x0, y0, out / size


def draw_box(dr, b, x0, y0, s, col, w=2, dash=False):
    if b is None:
        return
    r = [(b[0] - x0) * s, (b[1] - y0) * s, (b[2] - x0) * s, (b[3] - y0) * s]
    if not dash:
        dr.rectangle(r, outline=col, width=w)
    else:
        for xa, ya, xb, yb in [
            (r[0], r[1], r[2], r[1]),
            (r[0], r[3], r[2], r[3]),
            (r[0], r[1], r[0], r[3]),
            (r[2], r[1], r[2], r[3]),
        ]:
            n = 12
            for k in range(0, n, 2):
                dr.line(
                    [
                        xa + (xb - xa) * k / n,
                        ya + (yb - ya) * k / n,
                        xa + (xb - xa) * (k + 1) / n,
                        ya + (yb - ya) * (k + 1) / n,
                    ],
                    fill=col,
                    width=w,
                )


def label(im, text):
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 8 + 11 * len(text), 24], fill=(0, 0, 0))
    d.text((4, 2), text, fill=(255, 255, 255), font=FONT)


# ---------- panel makers (run in workers) ----------
def p_s1(r):
    im = img(r['dir'], r['file'])
    b = parse(r['af_boxes'])
    cx, cy, s = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, max(b[2] - b[0], b[3] - b[1])
    wide, x0, y0, sc = crop_scaled(im, cx, cy, max(1200, 4 * s), 360)
    draw_box(ImageDraw.Draw(wide), b, x0, y0, sc, (255, 0, 0), 2)
    tight, x1, y1, sc1 = crop_scaled(im, cx, cy, max(1.25 * s, 180), 360)
    draw_box(ImageDraw.Draw(tight), b, x1, y1, sc1, (255, 0, 0), 1)
    p = Image.new('RGB', (724, 364), (40, 40, 40))
    p.paste(wide, (0, 2))
    p.paste(tight, (364, 2))
    label(p, r['pid'])
    return p


def p_s2(r):
    a, c = img(r['dir'], r['file_prev']), img(r['dir'], r['file'])
    bp, bc = parse(r['boxes_prev']), parse(r['af_boxes'])
    xs = [bp[0], bp[2], bc[0], bc[2]]
    ys = [bp[1], bp[3], bc[1], bc[3]]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    size = max(1500, 1.3 * (max(xs) - min(xs)), 1.3 * (max(ys) - min(ys)))
    out = []
    for im, own in [(a, bp), (c, bc)]:
        w, x0, y0, sc = crop_scaled(im, cx, cy, size, 300)
        d = ImageDraw.Draw(w)
        draw_box(d, bp, x0, y0, sc, (255, 220, 0), 2, dash=(own is bc))
        if own is bc:
            draw_box(d, bc, x0, y0, sc, (255, 0, 0), 2)
        out.append(w)
    s = max(bc[2] - bc[0], bc[3] - bc[1])
    t, x1, y1, sc1 = crop_scaled(c, (bc[0] + bc[2]) / 2, (bc[1] + bc[3]) / 2, max(1.3 * s, 200), 200)
    draw_box(ImageDraw.Draw(t), bc, x1, y1, sc1, (255, 0, 0), 1)
    p = Image.new('RGB', (812, 304), (40, 40, 40))
    p.paste(out[0], (0, 2))
    p.paste(out[1], (304, 2))
    p.paste(t, (608, 2))
    label(p, r['pid'])
    return p


def p_s3(r):
    ref, cur = img(r['dir0'], r['file0']), img(r['dir'], r['file'])
    b0, b1 = parse(r['boxes0']), parse(r['af_boxes'])
    xs = [b0[0], b0[2], b1[0], b1[2]]
    ys = [b0[1], b0[3], b1[1], b1[3]]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    size = max(2500, 1.6 * (max(xs) - min(xs)), 1.6 * (max(ys) - min(ys)))
    pans = []
    for im, bb, extra in [(ref, b0, None), (cur, b1, b0)]:
        w, x0, y0, sc = crop_scaled(im, cx, cy, size, 400)
        d = ImageDraw.Draw(w)
        if extra is not None:
            draw_box(d, extra, x0, y0, sc, (255, 220, 0), 2, dash=True)
        draw_box(d, bb, x0, y0, sc, (255, 0, 0), 2)
        pans.append(w)
    if isinstance(r.get('file3'), str):
        im3 = img(r['dir3'], r['file3'])
        w, x0, y0, sc = crop_scaled(im3, cx, cy, size, 400)
        d = ImageDraw.Draw(w)
        draw_box(d, b0, x0, y0, sc, (255, 220, 0), 2, dash=True)
        b3 = parse(r['boxes3'])
        if b3 is not None:
            draw_box(d, b3, x0, y0, sc, (255, 0, 0), 2)
        else:
            for fb in (r['fpts3'] or '').split(';'):
                q = parse(fb)
                if q:
                    draw_box(d, q, x0, y0, sc, (255, 140, 0), 1)
        pans.append(w)
    else:
        pans.append(Image.new('RGB', (400, 400), (0, 0, 0)))
    p = Image.new('RGB', (1208, 404), (40, 40, 40))
    for k, w in enumerate(pans):
        p.paste(w, (k * 404, 2))
    label(p, r['pid'])
    return p


def p_s4(r):
    im = img(r['dir'], r['file'])
    mb = parse(r['mbox'])
    lb = parse(r['last_box'])
    pts = [parse(q) for q in (r['fpts'] or '').split(';') if parse(q)]
    xs = [mb[0], mb[2]] + ([lb[0], lb[2]] if lb else [])
    ys = [mb[1], mb[3]] + ([lb[1], lb[3]] if lb else [])
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    size = max(2000, 1.4 * (max(xs) - min(xs)), 1.4 * (max(ys) - min(ys)))
    w, x0, y0, sc = crop_scaled(im, cx, cy, size, 420)
    d = ImageDraw.Draw(w)
    for q in pts:
        draw_box(d, q, x0, y0, sc, (255, 140, 0), 1)
    draw_box(d, lb, x0, y0, sc, (0, 220, 255), 2, dash=True)
    s = max(mb[2] - mb[0], mb[3] - mb[1])
    t, x1, y1, sc1 = crop_scaled(im, (mb[0] + mb[2]) / 2, (mb[1] + mb[3]) / 2, max(1.2 * s, 300), 300)
    d2 = ImageDraw.Draw(t)
    for q in pts:
        draw_box(d2, q, x1, y1, sc1, (255, 140, 0), 1)
    p = Image.new('RGB', (728, 424), (40, 40, 40))
    p.paste(w, (0, 2))
    p.paste(t, (424, 2))
    label(p, r['pid'])
    return p


MAKERS = dict(S1=p_s1, S2=p_s2, S3=p_s3, S4=p_s4)


def work(a):
    k, r = a
    try:
        return r['pid'], MAKERS[k](r)
    except Exception as e:
        print('ERR', k, r.get('pid'), e, flush=True)
        return r['pid'], None


def sheets(name, rows, panels, cols, per):
    order = [r['pid'] for r in rows]
    ims = [panels[p] for p in order if panels.get(p) is not None]
    pw, phh = ims[0].size
    for s in range(0, len(ims), per):
        chunk = ims[s : s + per]
        nr = (len(chunk) + cols - 1) // cols
        sh = Image.new('RGB', (cols * pw, nr * phh), (20, 20, 20))
        for k, im in enumerate(chunk):
            sh.paste(im, ((k % cols) * pw, (k // cols) * phh))
        sh.save(EYE + '%s_%02d.jpg' % (name, s // per + 1), quality=90)


def pid():
    return ''.join(secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ') for _ in range(4))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('-j', type=int, default=12)
    a = ap.parse_args()
    f = pd.read_pickle(OUT + 'frames_box2.pkl')
    per = f[(f.bset == 'no_takeoff') | ((f.bset == 'takeoff') & (f.phase == 'pre'))]
    todo, keys = [], {}
    # S1
    rows = []
    for kind in ['head', 'body']:
        c = per[per.bs == kind]
        Bs = rng.permutation(c.B.unique())[:40]
        for B in Bs:
            g = c[c.B == B]
            r = g.iloc[rng.integers(0, len(g))]
            rows.append(dict(pid=pid(), B=int(B), j=int(r.j), dir=r.dir, file=r.file, af_boxes=r.af_boxes, kind=kind))
    rows = [rows[i] for i in rng.permutation(len(rows))]
    keys['S1'] = rows
    # S2: all perched jumps
    fs = f.sort_values(['B', 'j']).reset_index(drop=True)
    prev = fs.shift(1)
    J = fs[fs.jump_b & ((fs.bset == 'no_takeoff') | ((fs.bset == 'takeoff') & (fs.phase == 'pre')))]
    rows2 = []
    for i, r in J.iterrows():
        pr = prev.loc[i]
        rows2.append(
            dict(
                pid=pid(),
                B=int(r.B),
                j=int(r.j),
                dir=r.dir,
                file=r.file,
                af_boxes=r.af_boxes,
                file_prev=pr.file,
                boxes_prev=pr.af_boxes,
                kind_prev=pr.bs,
                kind=r.bs,
            )
        )
    rows2 = [rows2[i] for i in rng.permutation(len(rows2))]
    keys['S2'] = rows2
    # S3: first-loss frames with a single box
    tk = pd.read_csv(OUT + 'fate_takeoffs.csv', index_col=0)
    ft = pd.read_pickle(OUT + 'fate_frames.pkl')
    cache = None
    rows3 = []
    for B, t in tk[tk.fate.isin(['perch', 'moved'])].iterrows():
        g = ft[ft.B == B].set_index('rel')
        k = t.first_off
        r0, r1 = g.loc[-1], g.loc[k]
        d = dict(
            pid=pid(),
            B=int(B),
            rel=int(k),
            fate=t.fate,
            dir0=r0.dir,
            file0=r0.file,
            boxes0=r0.af_boxes,
            dir=r1.dir,
            file=r1.file,
            af_boxes=r1.af_boxes,
            file3=None,
            dir3=None,
            boxes3=None,
            fpts3=None,
        )
        if (k + 3) in g.index:
            r3 = g.loc[k + 3]
            d.update(file3=r3.file, dir3=r3.dir, boxes3=r3.af_boxes if r3.single else None, bs3=r3.bs, rel3=int(k + 3))
        rows3.append(d)
    rows3 = [rows3[i] for i in rng.permutation(len(rows3))]
    keys['S3'] = rows3
    # S4: multi frames
    cache = json.load(open(f'{PATHS.REPO}/field/park1/cache.json'))
    fp = {(v['dir'], v['file']): v.get('focus_pts') for v in cache.values()}
    del cache
    m = fs[fs.bs == 'multi'].copy()
    m['grp'] = np.where(
        m.bset == 'no_takeoff',
        'NT',
        np.where(
            (m.bset == 'takeoff') & (m.phase.isin(['pre', 'post'])),
            'T',
            np.where((m.bset == 'takeoff') & (m.phase == 'late'), 'late', None),
        ),
    )
    # last single box before each multi frame in the same B
    last = fs.where(fs.single).groupby(fs.B).af_boxes.ffill()
    m['last_box'] = last.reindex(m.index).where(fs.loc[m.index].B == fs.B.loc[m.index])
    rows4 = []
    for grp, nn in [('NT', 15), ('T', 15), ('late', 10)]:
        c = m[m.grp == grp]
        c = c[c.mbox.notna()]
        pick, per_b = [], {}
        for i in rng.permutation(c.index.values):
            B = c.at[i, 'B']
            if per_b.get(B, 0) >= 2:
                continue
            per_b[B] = per_b.get(B, 0) + 1
            pick.append(i)
            if len(pick) == nn:
                break
        for i in pick:
            r = c.loc[i]
            rows4.append(
                dict(
                    pid=pid(),
                    B=int(r.B),
                    j=int(r.j),
                    dir=r.dir,
                    file=r.file,
                    mbox=r.mbox,
                    grp=grp,
                    last_box=r.last_box if isinstance(r.last_box, str) else None,
                    fpts=fp.get((r.dir, r.file)),
                    n_in_focus=int(r.af_in_focus),
                )
            )
    rows4 = [rows4[i] for i in rng.permutation(len(rows4))]
    keys['S4'] = rows4
    # S3 needs focus points for the +3 frame when it is multi
    for d in rows3:
        if d.get('file3') and d.get('boxes3') is None:
            d['fpts3'] = fp.get((d['dir3'], d['file3']))
    os.makedirs(EYE, exist_ok=True)
    for k in keys:
        pd.DataFrame(keys[k]).to_csv(EYE + 'key_%s.csv' % k, index=False)
        todo += [(k, r) for r in keys[k]]
    print({k: len(v) for k, v in keys.items()}, flush=True)
    with Pool(a.j) as pool:
        res = dict(pool.map(work, todo, chunksize=2))
    sheets('S1', keys['S1'], res, 2, 8)
    sheets('S2', keys['S2'], res, 2, 8)
    sheets('S3', keys['S3'], res, 1, 4)
    sheets('S4', keys['S4'], res, 2, 8)
    print('failed:', [p for p, v in res.items() if v is None])


if __name__ == '__main__':
    main()
