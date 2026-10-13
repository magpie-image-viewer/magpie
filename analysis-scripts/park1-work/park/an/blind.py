"""Blinded rating material for the park1 primary (FIELD-TEST-1.md sections 1-2).

Candidate bursts: every 1-s-gap burst with >= 10 frames, whole-area tracking on (238). Settings, lens, ISO,
times and file names never reach the output folder; images are written by PIL from decoded pixels, so they
carry no EXIF / maker notes.

OUT (park_blind/, nothing else in it):
  seq/<ID>_seq<k>.jpg     sequence view for picking t0: up to 48 frames per sheet (6 x 8), each a fixed region
                          around the perch (centre = median AF box centre of the first 5 tracked frames, width
                          8 x that box size, 1536-8192 px, 3:2), downscaled to 256 x 171; AF box drawn (red =
                          subject box, orange = in-focus points when the camera shows no subject box).
  frames/<ID>_f<a>-<b>.jpg per-frame view for sharpness: 18 frames per sheet (6 x 3). Each frame: top = 1:1 pixels,
                          256 x 256, centred on the AF box (square head/eye box: its centre; body box: the head
                          position predicted from the nearest head-box frame, else the box centre; no subject box:
                          the in-focus points / the last centre); bottom = a wider region (max(768, 1.3 x box) px
                          square, centred on the AF box) scaled to 256 x 256, with its scale printed. Frame numbers
                          = index in the burst (0-based), identical on both sheet types. 'gap' marks a frame taken
                          > 70 ms after the previous one.
  manifest.csv            rating order, ID, frames, sheet names, gap frames.
KEY (outside OUT, in the park/ scratchpad): blind_key.csv (ID -> burst, files, settings), blind_key_frames.csv
  (ID, frame -> dir/file).
Order: the TS -2 / A/D +2 and TS +2 / A/D +2 bursts (primary) first, randomly and proportionally interleaved
(every prefix holds the two groups in about their overall 103 : 82 ratio); then the other bursts in random order.
The rater is not told this.
Usage: python3 blind.py [-j 16]   (refuses to run again once park/blind_key.csv exists; --force overrides)"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, os, secrets, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, PATHS.REPO)
from core import af_bird  # noqa: E402
from field import tjdec  # noqa: E402
from load import load, P  # noqa: E402

OUT = f'{PATHS.RAWS}/park1-work/park_blind/'
RAW = f'{PATHS.RAWS}/shoots/park1/'
W, H = 8192, 5464
SC, SR = 256, 171  # sequence cell
SEQ_COLS, SEQ_ROWS = 6, 8
FP, FR_COLS, FR_ROWS = 256, 6, 3  # per-frame panel
LAB = 12
try:
    FONT = ImageFont.truetype('/usr/share/fonts/TTF/DejaVuSans-Bold.ttf', 11)
except OSError:
    FONT = ImageFont.load_default()


def box(s):
    if not isinstance(s, str) or not s:
        return None
    v = [float(t) for t in s.split(',')]
    return None if v[2] - v[0] < 1 or v[3] - v[1] < 1 else v


def centres(g):
    """per frame: (cx, cy, size, box, kind); kind 'subj' (single box), 'pts' (in-focus points), None.
    1:1 crop centre: a square (head/eye) box -> its centre. A non-square (body) box -> the head position predicted
    from the nearest head-box frame h (|k - h| <= 5): the head centre of frame h expressed relative to the body box
    of the body-box frame nearest to h (<= 2 frames away), applied to frame k's body box; else the body-box centre.
    In-focus points (no subject box) -> their bounding-box centre. No box -> the previous centre."""
    rows = list(g.itertuples())
    bx = []
    for r in rows:
        b = box(r.af_boxes) if r.af_mode == 'single' else None
        kind = 'subj' if b else None
        if b is None and r.af_mode == 'multi':
            b = box(r.mbox)
            kind = 'pts' if b else None
        sq = (
            b is not None
            and kind == 'subj'
            and abs((b[2] - b[0]) - (b[3] - b[1])) <= 0.02 * max(b[2] - b[0], b[3] - b[1])
        )
        bx.append((b, kind, sq))
    heads = [k for k, (b, kind, sq) in enumerate(bx) if sq]
    bodies = [k for k, (b, kind, sq) in enumerate(bx) if kind == 'subj' and not sq]
    out, last, lastb = [], (W / 2, H / 2, 192), (W / 2, H / 2)
    for k, (b, kind, sq) in enumerate(bx):
        if b is not None:
            cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            lastb = (cx, cy)
            if kind == 'subj' and not sq and heads:
                h = min(heads, key=lambda q: abs(q - k))
                if abs(h - k) <= 5 and bodies:
                    bb = min(bodies, key=lambda q: abs(q - h))
                    if abs(bb - h) <= 2:
                        hb, B0 = bx[h][0], bx[bb][0]
                        rx = ((hb[0] + hb[2]) / 2 - B0[0]) / (B0[2] - B0[0])
                        ry = ((hb[1] + hb[3]) / 2 - B0[1]) / (B0[3] - B0[1])
                        rx, ry = min(max(rx, 0), 1), min(max(ry, 0), 1)
                        cx, cy = b[0] + rx * (b[2] - b[0]), b[1] + ry * (b[3] - b[1])
            last = (cx, cy, max(b[2] - b[0], b[3] - b[1]))
        out.append((*last, b, kind, lastb))
    return out


def clampbox(cx, cy, w, h):
    w, h = min(w, W), min(h, H)
    x0 = min(max(0, cx - w / 2), W - w)
    y0 = min(max(0, cy - h / 2), H - h)
    return int(x0), int(y0), int(x0 + w), int(y0 + h)


def draw_box(d, b, kind, R, s):
    """draw box b (image px) into a tile showing region R = (x0, y0, x1, y1) at scale s (tile px per image px)"""
    if b is None:
        return
    x0, y0 = (b[0] - R[0]) * s, (b[1] - R[1]) * s
    x1, y1 = (b[2] - R[0]) * s, (b[3] - R[1]) * s
    col = (255, 40, 40) if kind == 'subj' else (255, 170, 0)
    d.rectangle([x0, y0, x1, y1], outline=col, width=2 if s < 0.5 else 1)


def work(task):
    bid, aid, rows = task
    g = pd.DataFrame(rows)
    n = len(g)
    cs = centres(g)
    tr = [c for c in cs[: max(5, 1)] if c[4] == 'subj'] or [c for c in cs if c[4] == 'subj'][:5]
    if tr:
        pcx, pcy, psz = np.median([c[0] for c in tr]), np.median([c[1] for c in tr]), np.median([c[2] for c in tr])
    else:
        pcx, pcy, psz = W / 2, H / 2, 400
    rw = float(np.clip(8 * psz, 1536, W))
    rh = rw * 2 / 3
    RS = clampbox(pcx, pcy, rw, rh)
    seq_cells, fr_cells = [], []
    for k, (_, r) in enumerate(g.iterrows()):
        _, jpg = af_bird.read_cr3(os.path.join(RAW, r.dir, r.file))
        cx, cy, sz, b, kind, (bcx, bcy) = cs[k]
        # sequence cell: DCT-scaled decode of the perch region
        sc = 8 if RS[2] - RS[0] >= 4096 else 4
        a = tjdec.decode(jpg, (RS[0] // sc, RS[1] // sc, RS[2] // sc, RS[3] // sc), scale=sc, gray=False)
        im = Image.fromarray(np.ascontiguousarray(a)).resize((SC, SR), Image.LANCZOS)
        draw_box(ImageDraw.Draw(im), b, kind, RS, SC / (RS[2] - RS[0]))
        seq_cells.append(im)
        # per-frame: 1:1 and wide
        wide = int(max(3 * FP, 1.3 * sz))
        wide = min(wide, H)
        RW_ = clampbox(bcx, bcy, wide, wide)
        R1 = clampbox(cx, cy, FP, FP)
        if wide <= 1024 and RW_[0] <= R1[0] and RW_[1] <= R1[1] and R1[2] <= RW_[2] and R1[3] <= RW_[3]:
            a = tjdec.decode(jpg, RW_, scale=1, gray=False)
            full = Image.fromarray(np.ascontiguousarray(a))
            one = full.crop((R1[0] - RW_[0], R1[1] - RW_[1], R1[2] - RW_[0], R1[3] - RW_[1]))
            wim = full.resize((FP, FP), Image.LANCZOS)
        else:
            a = tjdec.decode(jpg, R1, scale=1, gray=False)
            one = Image.fromarray(np.ascontiguousarray(a))
            s2 = 2 if wide <= 1024 else 4 if wide < 4096 else 8
            a = tjdec.decode(jpg, (RW_[0] // s2, RW_[1] // s2, RW_[2] // s2, RW_[3] // s2), scale=s2, gray=False)
            wim = Image.fromarray(np.ascontiguousarray(a)).resize((FP, FP), Image.LANCZOS)
        draw_box(ImageDraw.Draw(one), b, kind, R1, 1.0)
        draw_box(ImageDraw.Draw(wim), b, kind, RW_, FP / (RW_[2] - RW_[0]))
        fr_cells.append((one, wim, f'1/{(RW_[2] - RW_[0]) / FP:.1f}'))
    gap = [k for k in range(1, n) if g.dtB.iloc[k] > 0.07]
    ns, nf = compose(aid, n, seq_cells, fr_cells, gap)
    return bid, aid, n, ns, nf, gap


def label(d, x, y, text, w):
    d.rectangle([x, y, x + w - 1, y + LAB - 1], fill=(15, 15, 15))
    d.text((x + 3, y), text, fill=(255, 255, 255), font=FONT)


def compose(aid, n, seq_cells, fr_cells, gap):
    names_s, names_f = [], []
    per = SEQ_COLS * SEQ_ROWS
    nseq = (n + per - 1) // per
    for s in range(nseq):
        cells = seq_cells[s * per : (s + 1) * per]
        rows = (len(cells) + SEQ_COLS - 1) // SEQ_COLS
        im = Image.new('RGB', (SEQ_COLS * (SC + 4), 20 + rows * (SR + LAB + 4)), (40, 40, 40))
        d = ImageDraw.Draw(im)
        d.text(
            (4, 3),
            f'burst {aid}   sequence {s + 1}/{nseq}   frames {s * per}-{s * per + len(cells) - 1} of 0-{n - 1}',
            fill=(255, 255, 255),
            font=FONT,
        )
        for i, c in enumerate(cells):
            k = s * per + i
            x, y = (i % SEQ_COLS) * (SC + 4) + 2, 20 + (i // SEQ_COLS) * (SR + LAB + 4)
            im.paste(c, (x, y))
            label(d, x, y + SR, f'fr {k:02d}' + ('  gap' if k in gap else ''), SC)
        nm = f'seq/{aid}_seq{s + 1}.jpg'
        im.save(OUT + nm, quality=90)
        names_s.append(nm)
    per = FR_COLS * FR_ROWS
    for s in range(0, n, per):
        cells = fr_cells[s : s + per]
        rows = (len(cells) + FR_COLS - 1) // FR_COLS
        ph = FP + FP + LAB
        im = Image.new('RGB', (FR_COLS * (FP + 4), 16 + rows * (ph + 2)), (40, 40, 40))
        d = ImageDraw.Draw(im)
        d.text(
            (4, 2),
            f'burst {aid}   frames {s}-{s + len(cells) - 1} of 0-{n - 1}   top: 1:1 pixels   bottom: wider area (scale shown)',
            fill=(255, 255, 255),
            font=FONT,
        )
        for i, (one, wim, scale) in enumerate(cells):
            k = s + i
            x, y = (i % FR_COLS) * (FP + 4) + 2, 16 + (i // FR_COLS) * (ph + 2)
            im.paste(one, (x, y))
            im.paste(wim, (x, y + FP))
            d.line([x, y + FP, x + FP - 1, y + FP], fill=(255, 255, 255), width=1)
            label(d, x, y + 2 * FP, f'fr {k:02d}  wide {scale}' + ('  gap' if k in gap else ''), FP)
        nm = f'frames/{aid}_f{s:03d}-{s + len(cells) - 1:03d}.jpg'
        im.save(OUT + nm, quality=90)
        names_f.append(nm)
    return names_s, names_f


def _init(out):
    global OUT
    OUT = out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('-j', type=int, default=16)
    ap.add_argument('--test', type=int, default=0, help='only the first N bursts, into --out (no key written)')
    ap.add_argument('--out', default=None)
    ap.add_argument('--only', default='', help='comma list of burst ids B (with --test)')
    ap.add_argument(
        '--force', action='store_true', help='overwrite an existing key (new random IDs: invalidates ratings!)'
    )
    a = ap.parse_args()
    if not a.test and os.path.exists(P + 'blind_key.csv') and not a.force:
        sys.exit(
            'park/blind_key.csv exists: the material is already generated. Re-running would create new random IDs '
            'and invalidate any ratings. Use --force only if no rating has started (and empty park_blind first).'
        )
    global OUT
    if a.out:
        OUT = a.out.rstrip('/') + '/'
    f = load()
    f = f[f.nB >= 10].copy()
    assert not f.watoff.any()
    b = pd.read_csv(P + 'an/bursts_ge10.csv')
    assert set(b.B) == set(f.B)
    seed = secrets.randbits(32)
    rng = np.random.default_rng(seed)
    alpha = np.array(list('ACDEFGHJKLMNPQRTUVWXY'))
    ids = set()
    while len(ids) < len(b):
        c = ''.join(rng.choice(alpha, 4))
        if 'AD' not in c:
            ids.add(c)
    ids = sorted(ids)
    rng.shuffle(ids)
    # primary bursts first, proportionally interleaved (every prefix balanced to within ~1 burst per group):
    # key = (random rank within group + U(0,1)) / group size; then the other bursts in random order
    prim = b[b.set.isin(['TS-2 AD+2', 'TS+2 AD+2'])].copy()
    prim['k'] = 0.0
    for s_, g in prim.groupby('set'):
        r = rng.permutation(len(g))
        prim.loc[g.index, 'k'] = (r + rng.random(len(g))) / len(g)
    order = list(prim.sort_values('k').B.values)
    order += list(rng.permutation(b[~b.set.isin(['TS-2 AD+2', 'TS+2 AD+2'])].B.values))
    key = b.set_index('B').loc[order].reset_index()
    key.insert(0, 'id', ids[: len(key)])
    key.insert(0, 'order', range(1, len(key) + 1))
    key['primary'] = key.set.isin(['TS-2 AD+2', 'TS+2 AD+2']).astype(int)
    key['seed'] = seed
    kf = f.merge(key[['B', 'id']], on='B')[['id', 'B', 'j', 'dir', 'file', 'set']].rename(columns={'j': 'frame'})
    if not a.test:
        assert OUT.rstrip('/').endswith('park_blind') and not P.startswith(OUT)
        key.to_csv(P + 'blind_key.csv', index=False)
        kf.to_csv(P + 'blind_key_frames.csv', index=False)
    else:
        order = [int(x) for x in a.only.split(',')] if a.only else order[: a.test]
    os.makedirs(OUT + 'seq', exist_ok=True)
    os.makedirs(OUT + 'frames', exist_ok=True)
    cols = ['dir', 'file', 'af_mode', 'af_boxes', 'mbox', 'dtB', 'j']
    idmap = dict(zip(key.B, key.id))
    tasks = [(B, idmap[B], f[f.B == B].sort_values('j')[cols].to_dict('records')) for B in order]
    man = []
    with ProcessPoolExecutor(a.j, initializer=_init, initargs=(OUT,)) as pool:
        for k, (bid, aid, n, ns, nf, gap) in enumerate(pool.map(work, tasks)):
            man.append(
                dict(
                    order=k + 1,
                    id=aid,
                    n_frames=n,
                    seq_sheets=';'.join(ns),
                    frame_sheets=';'.join(nf),
                    gap_frames=';'.join(map(str, gap)),
                )
            )
            if (k + 1) % 20 == 0:
                print(f'{k + 1}/{len(tasks)}', file=sys.stderr)
    pd.DataFrame(man).to_csv(OUT + 'manifest.csv', index=False)
    print(
        f'{len(man)} bursts, {sum(len(m["seq_sheets"].split(";")) for m in man)} sequence sheets, '
        f'{sum(len(m["frame_sheets"].split(";")) for m in man)} per-frame sheets'
    )


if __name__ == '__main__':
    main()
