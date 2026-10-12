"""Illustrative crop strips A-F (selection rule: v2/strips/RULE.md, fixed before generation).

usage: python3 bx2_strips.py [-j 8] > strips/strips.txt   -> v2/strips/strip_{A..F}_B<B>.jpg
Raws only read (af_bird.read_cr3 -> embedded full-size JPEG).
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, io, json, argparse
from multiprocessing import Pool
import numpy as np, pandas as pd
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, PATHS.REPO)
from core import af_bird

BOX = f'{PATHS.RAWS}/park1-work/box/'
OUTD = BOX + 'v2/strips/'
RAW = f'{PATHS.RAWS}/shoots/park1/'
try:
    FONT = ImageFont.truetype('/usr/share/fonts/TTF/DejaVuSans-Bold.ttf', 15)
except Exception:
    FONT = ImageFont.load_default()
PW = 320


def parse(s):
    if not isinstance(s, str) or not s:
        return None
    v = [float(x) for x in s.split(',')[:4]]
    return v if len(v) == 4 else None


def crop(im, cx, cy, size, out):
    W, H = im.size
    size = min(size, H)
    x0 = int(min(max(0, cx - size / 2), W - size))
    y0 = int(min(max(0, cy - size / 2), H - size))
    return im.crop((x0, y0, x0 + int(size), y0 + int(size))).resize((out, out), Image.LANCZOS), x0, y0, out / size


def rect(d, b, x0, y0, s, col, w=2, dash=False):
    if b is None:
        return
    r = [(b[0] - x0) * s, (b[1] - y0) * s, (b[2] - x0) * s, (b[3] - y0) * s]
    if not dash:
        d.rectangle(r, outline=col, width=w)
        return
    for xa, ya, xb, yb in [
        (r[0], r[1], r[2], r[1]),
        (r[0], r[3], r[2], r[3]),
        (r[0], r[1], r[0], r[3]),
        (r[2], r[1], r[2], r[3]),
    ]:
        for k in range(0, 10, 2):
            d.line(
                [
                    xa + (xb - xa) * k / 10,
                    ya + (yb - ya) * k / 10,
                    xa + (xb - xa) * (k + 1) / 10,
                    ya + (yb - ya) * (k + 1) / 10,
                ],
                fill=col,
                width=w,
            )


def panel(a):
    r, ref, cx, cy, size, fpts = a
    _, jpg = af_bird.read_cr3(RAW + r['dir'] + '/' + r['file'])
    im = Image.open(io.BytesIO(jpg)).convert('RGB')
    b = parse(r['af_boxes']) if r['single'] else None
    pts = [parse(q) for q in (fpts or '').split(';') if parse(q)]
    w, x0, y0, s = crop(im, cx, cy, size, PW)
    d = ImageDraw.Draw(w)
    rect(d, ref, x0, y0, s, (255, 220, 0), 1, dash=True)
    rect(d, b, x0, y0, s, (255, 0, 0), 2)
    for q in pts:
        rect(d, q, x0, y0, s, (255, 140, 0), 2)
    if b is not None:
        c = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
    elif pts:
        c = (np.mean([(q[0] + q[2]) / 2 for q in pts]), np.mean([(q[1] + q[3]) / 2 for q in pts]))
    else:
        c = (cx, cy)
    t, x1, y1, s1 = crop(im, c[0], c[1], PW, PW)
    d1 = ImageDraw.Draw(t)
    rect(d1, b, x1, y1, s1, (255, 0, 0), 1)
    for q in pts:
        rect(d1, q, x1, y1, s1, (255, 140, 0), 1)
    p = Image.new('RGB', (PW, 2 * PW + 44), (25, 25, 25))
    p.paste(w, (0, 22))
    p.paste(t, (0, PW + 44))
    dd = ImageDraw.Draw(p)
    dd.text((3, 2), r['file'][:-4] + '  ' + r['lab'], fill=(255, 255, 255), font=FONT)
    dd.text((3, PW + 24), '1:1  ' + r['bs'], fill=(200, 200, 200), font=FONT)
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('-j', type=int, default=8)
    a = ap.parse_args()
    rng = np.random.default_rng(20260926)
    f = pd.read_pickle(BOX + 'frames_box2.pkl').sort_values(['B', 'j'])
    b = pd.read_csv(BOX + 'bursts_box.csv', index_col=0)
    tk = pd.read_csv(BOX + 'fate_takeoffs.csv', index_col=0)
    l3 = pd.read_csv(BOX + 'eye/labels_S3.csv').merge(pd.read_csv(BOX + 'eye/key_S3.csv')[['pid', 'B']], on='pid')
    tk = tk.join(l3.set_index('B')[['at_loss']])
    tk['cls'] = np.where(tk.fate == 'followed', 'followed', np.where(tk.fate == 'multi', 'no_box', tk.at_loss))
    cache = json.load(open(f'{PATHS.REPO}/field/park1/cache.json'))
    fp = {(v['dir'], v['file']): v.get('focus_pts') for v in cache.values()}
    del cache
    picks = []
    # A
    ntb = b[(b.bset == 'no_takeoff') & (b.n >= 20) & (b.flips / b.t_ss >= 3)]
    B = int(rng.choice(sorted(ntb.index)))
    g = f[f.B == B]
    j0 = int(rng.integers(0, len(g) - 11))
    picks.append(('A', B, g[(g.j >= j0) & (g.j < j0 + 12)], None, len(ntb)))
    for nm, sel in [
        ('B', tk[(tk.ttype == 'fly') & (tk.cls == 'perch')]),
        ('C', tk[tk.cls == 'near_clutter']),
        ('D', tk[(tk.ttype == 'hop') & (tk.cls == 'followed')]),
    ]:
        B = int(rng.choice(sorted(sel.index)))
        g = f[f.B == B]
        t0 = int(b.at[B, 't0'])
        picks.append((nm, B, g[(g.j >= t0 - 2) & (g.j <= t0 + 9)], t0, len(sel)))
    # E
    per = f[(f.bset == 'no_takeoff') | ((f.bset == 'takeoff') & (f.phase == 'pre'))]
    nm_ = per[per.bs == 'multi'].groupby('B').size()
    cand = sorted(nm_[nm_ >= 3].index)
    B = int(rng.choice(cand))
    g = f[f.B == B]
    jm = int(g[g.bs == 'multi'].j.min())
    ja = max(0, jm - 6)
    picks.append(('E', B, g[(g.j >= ja) & (g.j < ja + 12)], None, len(cand)))
    picks.append(('F', 190, f[f.B == 190], None, 1))
    jobs, layout = [], []
    for nm, B, g, t0, ncand in picks:
        g = g.copy()
        refrow = g[g.j == t0 - 1].iloc[0] if t0 is not None else g[g.single].iloc[0]
        ref = parse(refrow.af_boxes)
        s0 = max(ref[2] - ref[0], ref[3] - ref[1])
        cx, cy = (ref[0] + ref[2]) / 2, (ref[1] + ref[3]) / 2
        size = max(1500, 5 * s0)
        rows = []
        for _, r in g.iterrows():
            bob = (
                {'yes': 'Y', 'no': 'N', 'none': 'N(none)', 'unclear': '?'}.get(r.box_on_bird, '-')
                if isinstance(r.box_on_bird, str)
                else '-'
            )
            lab = ('rel %+d' % (r.j - t0) if t0 is not None else 'j %d' % r.j) + '  box on bird: ' + bob
            rr = dict(dir=r.dir, file=r.file, af_boxes=r.af_boxes, single=bool(r.single), bs=r.bs, lab=lab)
            jobs.append((rr, ref, cx, cy, size, fp.get((r.dir, r.file)) if r.bs == 'multi' else None))
            rows.append(len(jobs) - 1)
        layout.append((nm, B, rows, g, ncand))
    with Pool(a.j) as pool:
        ims = pool.map(panel, jobs, chunksize=1)
    for nm, B, rows, g, ncand in layout:
        n = len(rows)
        cols = min(n, 13)
        nr = (n + cols - 1) // cols
        sh = Image.new('RGB', (cols * (PW + 4), nr * (2 * PW + 48)), (10, 10, 10))
        for k, ix in enumerate(rows):
            sh.paste(ims[ix], ((k % cols) * (PW + 4), (k // cols) * (2 * PW + 48)))
        fn = OUTD + 'strip_%s_B%d.jpg' % (nm, B)
        sh.save(fn, quality=85)
        bb = b.loc[B]
        print(
            '%s  B%d  %s/%s .. %s  (%d frames)  %s  %s  %s  %s  %.1f m  eligible %d  -> %s'
            % (
                nm,
                B,
                g.dir.iloc[0],
                g.file.iloc[0][:-4],
                g.file.iloc[-1][:-4],
                len(g),
                bb.set,
                bb.species,
                bb.clutter,
                bb.area,
                bb.fd_m,
                ncand,
                fn.split('/')[-1],
            )
        )


if __name__ == '__main__':
    main()
