"""Blinded rating material for the park1 PERCHED-bird sharpness baseline (FIELD-PARK1-PERCHED.md §1, fixed before
this script ran).

Sample: bursts whose stage-1 main rater said takeoff = no and bird_judgeable = yes (124 of the 238 candidates;
WAT-off bursts are not candidates). Per burst K = 5 frames, j_i = floor(i (n-1)/4 + 0.5), i = 0..4 (deterministic,
blind to box state and sharpness).
Box state per frame (maker notes): head (square single box), body (non-square single box), none (multi-point frame or
degenerate 0,0,0,0 box).
Crop (true 1:1, no AF box, label strip 20 px, <= 1024 px side so the image stays < 1.15 MP):
  head: centre = box centre, side = clip(1.5 x size, 768, 1024)
  body <= 890 px: centre = box centre, side = clip(1.15 x size, 768, 1024)
  body > 890 px: side 1024, centre = predicted head (nearest head-box frame h within +-15 frames; its head centre
       relative to the body box of the body-box frame nearest to h, <= 3 frames from h; applied to this body box),
       else the body-box centre
  none: centre and side of the previous subject-box frame ('last box position'), else the next one.
Wide sheet (not rated, <= 1.15 MP): target panel = region (1076 x 380 display) around the burst's first subject box
(the target bird), width clip(24 x head box | 6 x body box, 4096, 8192) px, cyan ring; one panel per image = 3 x 3
cells of the crop's size (grey grid), the crop itself = the centre cell (yellow), plus a zone legend. No AF box.
Amendments A1-A4 (FIELD-PARK1-PERCHED.md §1.7, fixed after a 6-burst geometry test, before the real build): every
crop 1024 px; zone grid + target_zone for pass B; manual target for the 2 bursts without any subject box.
IDs: 5 letters from `secrets`; image order within a burst and burst order within each list from a secrets-drawn seed
(stored only in the key). Calibration set and list assignment from the public seed 20260925.
Outputs: park_blind2/<ID>/<ID>_wide.jpg, <ID>_i1..5.jpg, park_blind2/ASSIGNMENT.csv (rater, order, id, calibration,
n_images). Key (outside park_blind2): perched/key_bursts.csv, perched/key_images.csv.
Usage: python3 build.py [-j 12]           (refuses to run once perched/key_bursts.csv exists; --force overrides)
       python3 build.py --test 4 --out DIR  (first N bursts of the sample into DIR, no key, no assignment)"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, os, secrets, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, f'{PATHS.REPO}/analysis-scripts/park1')
sys.path.insert(0, PATHS.REPO)
from core import af_bird  # noqa: E402  (read_cr3 only)
from field import tjdec  # noqa: E402
import blind as BL  # noqa: E402  (box(), clampbox(), RAW, W, H)
from load import load, P  # noqa: E402

SP = f'{PATHS.RAWS}/park1-work/'
HERE = SP + 'perched/'
OUT = SP + 'park_blind2/'
STAGE1 = SP + 'park_blind/'
SPECIES = f'{PATHS.REPO}/analysis-scripts/park1/phaseA2/species.csv'
K = 5
PUBLIC_SEED = 20260925
W, H = BL.W, BL.H
CMIN, CMAX = 768, 1024
LAB = 20
TW, TH = 1076, 380  # target panel
PW = 300  # per-image panel (2 rows of 3 cells)
SHEET_W = 1080
FONT = ImageFont.truetype('/usr/share/fonts/TTF/DejaVuSans-Bold.ttf', 14)
FONT_S = ImageFont.truetype('/usr/share/fonts/TTF/DejaVuSans-Bold.ttf', 12)
# Deviation (FIELD-PARK1-PERCHED.md §3): two bursts have no subject box in any frame, so no 'last box position' exists.
# The analyst located the wagtail / blue tit head by eye on 1/8-scale full frames (perched/locate/, position only;
# frames between two located ones of B91 interpolated linearly): image px (x, y) per sampled frame; crop side 1024.
MANUAL = {
    31: {0: (4784, 2840), 5: (4720, 2880), 10: (4320, 2840), 15: (4176, 2864), 20: (4120, 2880)},
    91: {0: (3960, 3056), 2: (4001, 3029), 5: (4096, 2976), 7: (4120, 2955), 9: (4144, 2936)},
}
BLOCK = {
    **{r: 1 for r in range(1, 5)},
    **{r: 2 for r in range(5, 11)},
    **{r: 3 for r in range(11, 15)},
    **{r: 4 for r in range(15, 20)},
}


def sample_idx(n, k=K):
    return sorted(set(int(np.floor(i * (n - 1) / (k - 1) + 0.5)) for i in range(k)))


def geom(g):
    """per frame of burst g (rows sorted by j): dict(state, box, cx, cy, side, rule)"""
    bx = []
    for r in g.itertuples():
        b = BL.box(r.af_boxes) if r.af_mode == 'single' else None
        if b is None:
            bx.append((None, 'none'))
            continue
        w, h = b[2] - b[0], b[3] - b[1]
        bx.append((b, 'head' if abs(w - h) <= 0.02 * max(w, h) else 'body'))
    heads = [k for k, (b, s) in enumerate(bx) if s == 'head']
    bodies = [k for k, (b, s) in enumerate(bx) if s == 'body']
    out = [None] * len(bx)
    for k, (b, s) in enumerate(bx):
        if s == 'none':
            continue
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        size = max(b[2] - b[0], b[3] - b[1])
        # amendment A1 (FIELD-PARK1-PERCHED.md §1.7): every crop is CMAX = 1024 px (was clip(1.5 x head, 768, 1024) /
        # clip(1.15 x body, 768, 1024)): the test build showed head boxes a few hundred px off the head
        if s == 'head':
            side, rule = CMAX, 'head'
        elif size <= 890:
            side, rule = CMAX, 'body_whole'
        else:
            side, rule = CMAX, 'body_centre'
            if heads:
                hh = min(heads, key=lambda q: (abs(q - k), q))
                if abs(hh - k) <= 15 and bodies:
                    bb = min(bodies, key=lambda q: (abs(q - hh), q))
                    if abs(bb - hh) <= 3:
                        hb, B0 = bx[hh][0], bx[bb][0]
                        rx = ((hb[0] + hb[2]) / 2 - B0[0]) / (B0[2] - B0[0])
                        ry = ((hb[1] + hb[3]) / 2 - B0[1]) / (B0[3] - B0[1])
                        rx, ry = min(max(rx, 0), 1), min(max(ry, 0), 1)
                        cx, cy = b[0] + rx * (b[2] - b[0]), b[1] + ry * (b[3] - b[1])
                        rule = 'body_pred'
        out[k] = dict(state=s, box=b, cx=cx, cy=cy, side=side, rule=rule)
    subj = [k for k in range(len(bx)) if out[k] is not None]
    for k in range(len(bx)):
        if out[k] is not None:
            continue
        prev = [q for q in subj if q < k]
        nxt = [q for q in subj if q > k]
        if prev:
            q, rule = prev[-1], 'last_box'
        elif nxt:
            q, rule = nxt[0], 'next_box'
        else:
            out[k] = dict(state='none', box=None, cx=W / 2, cy=H / 2, side=CMAX, rule='frame_centre')
            continue
        out[k] = dict(state='none', box=None, cx=out[q]['cx'], cy=out[q]['cy'], side=out[q]['side'], rule=rule)
    return out


def region_decode(jpg, R, disp_w):
    """decode region R = (x0, y0, x1, y1) with the largest DCT scale that keeps >= disp_w px width"""
    w = R[2] - R[0]
    s = 1
    while s < 8 and w / (2 * s) >= disp_w:
        s *= 2
    a = tjdec.decode(jpg, (R[0] // s, R[1] // s, R[2] // s, R[3] // s), scale=s, gray=False)
    return Image.fromarray(np.ascontiguousarray(a))


def clamp_rect(cx, cy, w, h):
    return BL.clampbox(cx, cy, w, h)


def work(task):
    aid, rows, imgs, tgt, out = task
    g = pd.DataFrame(rows)
    cache = {}

    def jpg_of(j):
        if j not in cache:
            r = g[g.j == j].iloc[0]
            cache[j] = af_bird.read_cr3(os.path.join(BL.RAW, r.dir, r.file))[1]
        return cache[j]

    os.makedirs(out + aid, exist_ok=True)
    panels = []
    for im in imgs:  # im: dict(image, j, R, ...)
        jpg = jpg_of(im['j'])
        R = im['R']
        a = tjdec.decode(jpg, R, scale=1, gray=False)
        crop = Image.fromarray(np.ascontiguousarray(a))
        o = Image.new('RGB', (crop.size[0], crop.size[1] + LAB), (20, 20, 20))
        o.paste(crop, (0, LAB))
        ImageDraw.Draw(o).text((4, 2), f'{aid}   image {im["image"]}   (1:1 pixels)', fill=(255, 255, 255), font=FONT)
        o.save(out + f'{aid}/{aid}_i{im["image"]}.jpg', quality=95, subsampling=0)
        # small panel around the crop: 3 x 3 cells of the crop's size, crop = centre cell (yellow)
        side = R[2] - R[0]
        cx, cy = (R[0] + R[2]) / 2, (R[1] + R[3]) / 2
        ps = min(3 * side, H)
        RP = clamp_rect(cx, cy, ps, ps)
        p = region_decode(jpg, RP, PW).resize((PW, PW), Image.LANCZOS)
        sc = PW / (RP[2] - RP[0])
        dp = ImageDraw.Draw(p)
        for t in (-1, 0, 1, 2):
            xv = (R[0] + t * side - RP[0]) * sc
            yv = (R[1] + t * side - RP[1]) * sc
            dp.line([xv, 0, xv, PW], fill=(150, 150, 150), width=1)
            dp.line([0, yv, PW, yv], fill=(150, 150, 150), width=1)
        dp.rectangle(
            [(R[0] - RP[0]) * sc, (R[1] - RP[1]) * sc, (R[2] - RP[0]) * sc - 1, (R[3] - RP[1]) * sc - 1],
            outline=(255, 230, 0),
            width=2,
        )
        panels.append((im['image'], p))
    # target panel
    jpg = jpg_of(tgt['j'])
    b = tgt['box']
    bw = max(b[2] - b[0], b[3] - b[1])
    tw = float(np.clip((24 if tgt['state'] == 'head' else 6) * bw, 4096, W))  # amendment A4: wide, context over detail
    tcx, tcy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    RT = clamp_rect(tcx, tcy, tw, tw * TH / TW)
    tp = region_decode(jpg, RT, TW).resize((TW, TH), Image.LANCZOS)
    sc = TW / (RT[2] - RT[0])
    rad = max(0.75 * bw * sc, 14)
    x, y = (tcx - RT[0]) * sc, (tcy - RT[1]) * sc
    ImageDraw.Draw(tp).ellipse([x - rad, y - rad, x + rad, y + rad], outline=(0, 230, 255), width=3)
    hdr, lab, gap = 24, 18, 6
    ncol = 3
    sheet = Image.new('RGB', (SHEET_W, hdr + TH + gap + 2 * (PW + lab + gap)), (40, 40, 40))
    d = ImageDraw.Draw(sheet)
    d.text(
        (4, 4),
        f'{aid}   wide view (not rated).  Cyan ring = the target bird.  Yellow = where each 1:1 image is cut.',
        fill=(255, 255, 255),
        font=FONT_S,
    )
    sheet.paste(tp, (2, hdr))
    y0 = hdr + TH + gap
    gapx = (SHEET_W - ncol * PW) // (ncol + 1)
    cells = sorted(panels) + [('legend', None)]
    for i, (k, p) in enumerate(cells):
        x0 = gapx + (i % ncol) * (PW + gapx)
        yy = y0 + (i // ncol) * (PW + lab + gap)
        if p is None:  # zone legend
            c = PW // 3
            for zy, row in enumerate((('TL', 'T', 'TR'), ('L', 'C', 'R'), ('BL', 'B', 'BR'))):
                for zx, z in enumerate(row):
                    rx, ry = x0 + zx * c, yy + zy * c
                    d.rectangle(
                        [rx, ry, rx + c - 1, ry + c - 1],
                        outline=(255, 230, 0) if z == 'C' else (150, 150, 150),
                        width=2 if z == 'C' else 1,
                    )
                    d.text((rx + c // 2 - 8, ry + c // 2 - 7), z, fill=(255, 255, 255), font=FONT)
            d.text((x0 + 4, yy + PW + 2), 'zones (target_zone)', fill=(255, 255, 255), font=FONT_S)
            continue
        sheet.paste(p, (x0, yy))
        d.rectangle([x0, yy + PW, x0 + PW - 1, yy + PW + lab - 1], fill=(15, 15, 15))
        d.text((x0 + 4, yy + PW + 2), f'image {k}', fill=(255, 255, 255), font=FONT_S)
    sheet.save(out + f'{aid}/{aid}_wide.jpg', quality=92)
    return aid


def select():
    """the 124 bursts: stage-1 main rater takeoff = no, bird_judgeable = yes"""
    B = pd.concat(
        [
            pd.read_csv(STAGE1 + f'ratings_bursts_R{r}.csv', dtype={'id': str}).assign(stage1_rater=f'R{r}')
            for r in range(1, 5)
        ],
        ignore_index=True,
    )
    key = pd.read_csv(P + 'blind_key.csv')
    s = B[(B.takeoff == 'no') & (B.bird_judgeable == 'yes')].merge(
        key[['id', 'B', 'set', 'run', 'n', 'fd_m', 'dof_mm', 'ext', 'fl', 'fnum', 'iso']], on='id'
    )
    sp = pd.read_csv(SPECIES)[['B', 'species', 'tone']]
    s = s.merge(sp, on='B', how='left').rename(columns={'id': 'stage1_id'})
    s['block'] = s.run.map(BLOCK)
    return s.sort_values('B').reset_index(drop=True)


def assign(s):
    """calibration set + 4 lists, public seed. Returns dict B -> 'all' | 'Q1'..'Q4'."""
    rng = np.random.default_rng(PUBLIC_SEED)
    cal, used_runs = [], set()
    strata = [('TS-2 AD+2', 2), ('TS+2 AD+2', 2), ('TS-2 AD+0', 1), (('TS+0 AD+2', 'TS+2 AD+0'), 1)]
    for st, m in strata:
        sts = st if isinstance(st, tuple) else (st,)
        for _ in range(m):
            pool = s[s.set.isin(sts) & ~s.run.isin(used_runs) & ~s.B.isin(cal)]
            q = pool.iloc[int(rng.integers(len(pool)))]
            cal.append(int(q.B))
            used_runs.add(int(q.run))
    who = {b: 'all' for b in cal}
    raters = ['Q1', 'Q2', 'Q3', 'Q4']
    nb = {r: 0 for r in raters}
    rest = s[~s.B.isin(cal)]
    # deal within each run (time order): 1) fewest bursts of this run so far (run balance), 2) prefer a rater other
    # than the burst's stage-1 rater (Qk avoids Rk's bursts where run balance allows), 3) fewest bursts overall, 4) random
    for run in sorted(rest.run.unique()):
        part = rest[rest.run == run]
        part = part.iloc[rng.permutation(len(part))]
        nrun = {r: 0 for r in raters}
        for _, q in part.iterrows():
            tie = dict(zip(raters, rng.permutation(len(raters))))
            r = min(raters, key=lambda r: (nrun[r], r[1] == q.stage1_rater[1], nb[r], tie[r]))
            who[int(q.B)] = r
            nb[r] += 1
            nrun[r] += 1
    return who, cal


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('-j', type=int, default=12)
    ap.add_argument('--test', type=int, default=0)
    ap.add_argument('--out', default=None)
    ap.add_argument('--force', action='store_true')
    a = ap.parse_args()
    out = (a.out.rstrip('/') + '/') if a.out else OUT
    if a.j > 12:
        sys.exit('-j <= 12 (coordinator constraint)')
    if not a.test and os.path.exists(HERE + 'key_bursts.csv') and not a.force:
        sys.exit(
            'perched/key_bursts.csv exists: material already built; a re-run would mint new IDs. --force only '
            'if no rating has started (and empty park_blind2/ first).'
        )
    if not a.test:
        assert out == OUT and not HERE.startswith(out)
        if os.path.exists(OUT) and os.listdir(OUT):
            sys.exit(f'{OUT} is not empty')
    s = select()
    assert len(s) == 124, len(s)
    f = load()
    f = f[f.B.isin(s.B)]
    assert not f.watoff.any()
    secret_seed = secrets.randbits(63)
    srng = np.random.default_rng(secret_seed)
    alpha = np.array(list('ACDEFGHJKLMNPQRTUVWXY'))
    old_ids = set(pd.read_csv(P + 'blind_key.csv').id)  # stage-1 IDs: never a substring of a new ID
    ids = set()
    while len(ids) < len(s):
        c = ''.join(srng.choice(alpha, 5))
        if 'AD' not in c and 'TS' not in c and not any(o in c for o in old_ids):
            ids.add(c)
    ids = list(srng.permutation(sorted(ids)))
    s['id'] = ids
    tasks, kimg, kb = [], [], []
    for _, q in s.iterrows():
        g = f[f.B == q.B].sort_values('j').reset_index(drop=True)
        n = len(g)
        assert n == q.n and (g.j.values == np.arange(n)).all()
        gm = geom(g)
        js = sample_idx(n)
        assert len(js) == K
        if q.B in MANUAL:
            assert all(e['state'] == 'none' for e in gm) and sorted(MANUAL[q.B]) == js
            for j, (x, y) in MANUAL[q.B].items():
                gm[j] = dict(state='none', box=None, cx=x, cy=y, side=CMAX, rule='manual')
        perm = srng.permutation(K) + 1  # image number of each sampled frame (time order -> random)
        imgs = []
        for j, im in zip(js, perm):
            e = gm[j]
            R = clamp_rect(e['cx'], e['cy'], e['side'], e['side'])
            imgs.append(dict(image=int(im), j=int(j), R=R))
            kimg.append(
                dict(
                    id=q.id,
                    image=int(im),
                    B=int(q.B),
                    frame=int(j),
                    dir=g.dir[j],
                    file=g.file[j],
                    box_state=e['state'],
                    crop_rule=e['rule'],
                    af_boxes=g.af_boxes[j] if e['state'] != 'none' else '',
                    af_mode=g.af_mode[j],
                    x0=R[0],
                    y0=R[1],
                    x1=R[2],
                    y1=R[3],
                    side=R[2] - R[0],
                )
            )
        if q.B in MANUAL:
            tj = js[0]
            x, y = MANUAL[q.B][tj]
            tgt = dict(j=tj, box=[x - 125, y - 125, x + 125, y + 125], state='head')
        else:
            tj = next(k for k in range(n) if gm[k]['state'] != 'none')
            tgt = dict(j=tj, box=gm[tj]['box'], state=gm[tj]['state'])
        kb.append(
            dict(id=q.id, B=int(q.B), target_frame=int(tj), target_state='manual' if q.B in MANUAL else gm[tj]['state'])
        )
        cols = ['dir', 'file', 'j']
        tasks.append((q.id, g[cols].to_dict('records'), imgs, tgt, out))
    kb = s.merge(pd.DataFrame(kb), on=['id', 'B'])
    kimg = pd.DataFrame(kimg).sort_values(['B', 'frame'])
    if a.test:
        tasks = tasks[: a.test]
    else:
        who, cal = assign(s)
        kb['rater'] = kb.B.map(who)
        kb['calibration'] = kb.B.isin(cal).astype(int)
        kb['secret_seed'] = secret_seed
        kb['public_seed'] = PUBLIC_SEED
        # lists: random order (secret rng), calibration bursts interleaved
        rows = []
        for r in ['Q1', 'Q2', 'Q3', 'Q4']:
            lst = list(kb[(kb.rater == r) | (kb.calibration == 1)].id)
            lst = list(srng.permutation(lst))
            for o, i in enumerate(lst, 1):
                rows.append(
                    dict(rater=r, order=o, id=i, calibration=int(i in set(kb[kb.calibration == 1].id)), n_images=K + 1)
                )
        A = pd.DataFrame(rows)
        os.makedirs(OUT, exist_ok=True)
        kb.to_csv(HERE + 'key_bursts.csv', index=False)
        kimg.to_csv(HERE + 'key_images.csv', index=False)
        A.to_csv(OUT + 'ASSIGNMENT.csv', index=False)
    os.makedirs(out, exist_ok=True)
    with ProcessPoolExecutor(a.j) as pool:
        done = list(pool.map(work, tasks))
    print(f'{len(done)} bursts built into {out}')
    if a.test:
        print('test id -> B:', dict(zip(done, s.B[: len(done)].tolist())))
    if not a.test:
        print(A.groupby('rater').agg(bursts=('id', 'size'), images=('n_images', 'sum')).to_string())


if __name__ == '__main__':
    main()
