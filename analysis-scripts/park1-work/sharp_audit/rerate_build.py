"""Blind re-rating set for the stage-2 REF audit (FIELD-SHARPNESS-GT.md, task 3). PREPARED, NOT LAUNCHED.

Items (one image each, rated independently, absolute criterion, no REF shown):
  ref_esrel  the 57 stage-2 REF frames that were chosen by max af_field es_rel (no stage-1 1to1 sharp call existed)
  control_soft  20 frames that stage-2 raters called soft (unanimous, no instrument rater), same rules and quota as
             control_sharp (added 2026-09-25 at the user's request, to measure specificity)
  control_sharp 20 frames that stage-2 raters called sharp as ordinary (un-anchored) 1:1 images, no instrument-assisted
             rater, frame t0-2 .. t0+2, not one of the 57, one per burst, ISO-band quota matched to the 57
             (<=1600 3, 1601-3200 5, 3201-6399 2, >=6400 10), drawn with the public seed 20260925
Crop: true 1:1, 1024 x 1024 px + 20 px label strip = 1.069 MP (below the 1.15 MP limit at which agent image viewers
downscale; no 1,400 px cap, no downscaling of the rated image). Centre = best head estimate of that frame:
  a  stage2_target   the head target marked for this very frame in stage 1 and used for its stage-2 crop
                     (posthoc.geometry kind = frame: centre of the marked cells / 1:1 panel)
  b  stage1_zones    stage-1 head_zone cells of this frame (any stage-1 rater, main rater first), wide-panel geometry of
                     stage2.py
  c  nearest_target  a or b from the nearest frame within 5 frames, shifted by the AF-box centre displacement
  d  predicted_head  BL.centres() 1:1 centre (box centre or head predicted from a nearby head box; the old REF centre)
A context image per item (<ID>_context.jpg, not rated): 3 x 3 crop sides around the crop, downscaled to 1024 px, grey
3 x 3 grid with zone letters, the rated crop = centre cell (yellow). It lets the rater report target_zone when the head
is outside the crop. No AF box is drawn anywhere.
Blinding: 5-letter IDs from `secrets` (never containing a stage-1 / stage-2 / perched ID, 'TS' or 'AD'); item order and
file write order from a secrets-drawn seed; JPEGs written by PIL without EXIF; all files get one constant mtime; the
folder holds only images, INSTRUCTIONS.md and ASSIGNMENT.csv (rater, order, id). Key (outside the folder):
$MAGPIE_RAWS/park1-blindkey/ref_rerate_key.csv.
Usage: python3 rerate_build.py [-j 8]        (refuses to run if the key or a non-empty park_blind3/ exists)
       python3 rerate_build.py --rebuild     (deletes the unrated park_blind3/ material and the key first; new IDs)
       python3 rerate_build.py --test DIR    (build into DIR with throw-away IDs, no key)"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, os, secrets, sys
from concurrent.futures import ProcessPoolExecutor

os.environ.setdefault('PYTHONDONTWRITEBYTECODE', '1')
sys.dont_write_bytecode = True
import numpy as np, pandas as pd
from PIL import Image, ImageDraw, ImageFont

W_ = f'{PATHS.RAWS}/park1-work/'
REPO = f'{PATHS.REPO}/'
sys.path.insert(0, W_ + 'park/phaseB')
sys.path.insert(0, W_ + 'park/an')
sys.path.insert(0, REPO)
from core import af_bird  # noqa: E402  read_cr3 only
from field import tjdec  # noqa: E402
import blind as BL  # noqa: E402
import posthoc as PH  # noqa: E402  geometry() only
import common as PC  # noqa: E402
from load import load  # noqa: E402

AUD = W_ + 'sharp_audit/'
OUT = W_ + 'park_blind3/'
BK = f'{PATHS.RAWS}/park1-blindkey/'
KEY = BK + 'ref_rerate_key.csv'
SIDE, LAB, CTX = 1024, 20, 1024
PUBLIC_SEED = 20260925
QUOTA = {'<=1600': 3, '1601-3200': 5, '3201-6399': 2, '>=6400': 10}
MTIME = 1790000000  # constant mtime for every file in the folder
FONT = ImageFont.truetype('/usr/share/fonts/TTF/DejaVuSans-Bold.ttf', 14)
FONT_S = ImageFont.truetype('/usr/share/fonts/TTF/DejaVuSans-Bold.ttf', 12)
ZN = {
    (0, 0): 'TL',
    (1, 0): 'T',
    (2, 0): 'TR',
    (0, 1): 'L',
    (1, 1): 'C',
    (2, 1): 'R',
    (0, 2): 'BL',
    (1, 2): 'B',
    (2, 2): 'BR',
}


def select():
    A = pd.read_csv(AUD + 'ref_audit.csv')
    refs = A[A.ref_how == 'max es_rel'].copy()
    refs['kind'] = 'ref_esrel'
    assert len(refs) == 57
    L = pd.read_csv(AUD + 'ratings_long.csv', low_memory=False)
    s = L[(L.src == 'S2f') & (L.instr == 0) & (L.judged == 1)]
    fr = (
        s.groupby(['B', 'dir', 'file'])
        .agg(n=('sharp', 'size'), k=('sharp', 'sum'), rel_t0=('rel_t0', 'first'))
        .reset_index()
    )
    fr = fr[fr.rel_t0.between(-2, 2) & ~fr.file.isin(refs.file)]
    F = pd.read_csv(REPO + 'field/park1/frames.csv', low_memory=False, usecols=['dir', 'file', 'iso'])
    fr = fr.merge(F, on=['dir', 'file'], how='left', validate='1:1')
    fr['iso_band'] = pd.cut(fr.iso, [0, 1600, 3200, 6399, 1e6], labels=list(QUOTA)).astype(str)
    b1, _ = PC.stage1()
    out = []
    for kind, unanimous in (('control_sharp', fr.k == fr.n), ('control_soft', fr.k == 0)):
        c0 = fr[unanimous]
        rng = np.random.default_rng(PUBLIC_SEED)
        c0 = c0.iloc[rng.permutation(len(c0))]
        c0 = c0.sort_values(
            ['n', 'rel_t0'], ascending=[False, True], key=lambda c: c if c.name == 'n' else c.abs(), kind='stable'
        )
        ctl, used = [], set()
        for band, q in QUOTA.items():
            c = c0[(c0.iso_band == band) & ~c0.B.isin(used)].drop_duplicates('B')
            assert len(c) >= q, (kind, band, len(c))
            c = c.head(q)
            used |= set(c.B)
            ctl.append(c)
        ctl = pd.concat(ctl)
        ctl['kind'] = kind
        ctl = ctl.merge(b1[['B', 't0', 'set']], on='B', how='left', validate='m:1')
        ctl['frame'] = (ctl.t0 + ctl.rel_t0).astype(int)
        out.append(ctl[['B', 'dir', 'file', 'frame', 'kind', 'set', 'iso']])
    it = pd.concat([refs[['B', 'dir', 'file', 'frame', 'kind', 'set', 'iso']]] + out, ignore_index=True)
    assert not it.duplicated(['dir', 'file']).any()
    return it


def centres(it):
    """best head estimate per item (rules a-d of the docstring)"""
    G, sel = PH.geometry()
    _, Fq = PH.ST.read_ratings()
    f = load()
    gt = G[G.kind == 'frame']
    out = []
    for r in it.itertuples():
        s = sel[sel.B == r.B].iloc[0]
        g = f[f.B == r.B].sort_values('j').reset_index(drop=True)
        assert g.file.iloc[r.frame] == r.file
        cs = BL.centres(g)

        def target(k):
            a = gt[(gt.B == r.B) & (gt.frame == k)]
            if len(a):
                return float(a.tx.iloc[0]), float(a.ty.iloc[0]), 'stage2_target'
            fq = Fq[(Fq.id == s.id) & (Fq.frame == k)]
            fq = pd.concat(
                [fq[(fq.kind == 'main') & (fq.rater == s.rater)], fq[~((fq.kind == 'main') & (fq.rater == s.rater))]]
            )
            for _, q in fq.groupby(['rater', 'kind'], sort=False):
                zones = [z for z in q.head_zone.dropna() if z in PH.ST.ZONES]
                if zones:
                    _, _, sz, _, _, (bcx, bcy) = cs[k]
                    wide = min(max(3 * BL.FP, 1.3 * sz), BL.H)
                    RW = BL.clampbox(bcx, bcy, wide, wide)
                    cw = (RW[2] - RW[0]) / 3
                    xs = [RW[0] + (PH.ST.ZONES[z][0] + 0.5) * cw for z in zones]
                    ys = [RW[1] + (PH.ST.ZONES[z][1] + 0.5) * cw for z in zones]
                    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, 'stage1_zones'
            return None

        t = target(r.frame)
        how = t[2] if t else None
        if t is None:
            for d in sorted(range(-5, 6), key=lambda d: (abs(d), d)):
                k = r.frame + d
                if d == 0 or k < 0 or k >= len(g):
                    continue
                tk = target(k)
                if tk:
                    dx = cs[r.frame][5][0] - cs[k][5][0]
                    dy = cs[r.frame][5][1] - cs[k][5][1]
                    t = (tk[0] + dx, tk[1] + dy)
                    how = 'nearest_target'
                    break
        if t is None:
            t = (cs[r.frame][0], cs[r.frame][1])
            how = 'predicted_head'
        R = BL.clampbox(t[0], t[1], SIDE, SIDE)
        R = tuple(int(round(v)) for v in R)
        R = (R[0], R[1], R[0] + SIDE, R[1] + SIDE)
        oc = cs[r.frame]
        out.append(
            dict(
                center_how=how,
                cx=t[0],
                cy=t[1],
                x0=R[0],
                y0=R[1],
                x1=R[2],
                y1=R[3],
                dist_old_ref_centre=float(np.hypot(t[0] - oc[0], t[1] - oc[1])),
            )
        )
    return pd.concat([it.reset_index(drop=True), pd.DataFrame(out)], axis=1)


def work(task):
    iid, dr, fl, R, out = task
    jpg = af_bird.read_cr3(os.path.join(BL.RAW, dr, fl))[1]
    a = tjdec.decode(jpg, R, scale=1, gray=False)
    crop = Image.fromarray(np.ascontiguousarray(a))
    assert crop.size == (SIDE, SIDE), crop.size
    o = Image.new('RGB', (SIDE, SIDE + LAB), (20, 20, 20))
    o.paste(crop, (0, LAB))
    ImageDraw.Draw(o).text((4, 2), f'{iid}   (1:1 pixels, rate this image)', fill=(255, 255, 255), font=FONT)
    # context: 3 x 3 crop sides around the crop centre, clamped to the frame, downscaled to CTX px
    cx, cy = (R[0] + R[2]) / 2, (R[1] + R[3]) / 2
    ps = min(3 * SIDE, BL.H)
    P = tuple(int(round(v)) for v in BL.clampbox(cx, cy, ps, ps))
    P = (P[0], P[1], P[0] + ps, P[1] + ps)
    sc = 2
    b = tjdec.decode(jpg, (P[0] // sc, P[1] // sc, P[2] // sc, P[3] // sc), scale=sc, gray=False)
    im = Image.fromarray(np.ascontiguousarray(b)).resize((CTX, CTX), Image.LANCZOS)
    f = CTX / ps
    d = ImageDraw.Draw(im)
    gx0, gy0 = (R[0] - SIDE - P[0]) * f, (R[1] - SIDE - P[1]) * f
    c = SIDE * f
    for i in range(4):
        d.line([(gx0 + i * c, gy0), (gx0 + i * c, gy0 + 3 * c)], fill=(150, 150, 150), width=1)
        d.line([(gx0, gy0 + i * c), (gx0 + 3 * c, gy0 + i * c)], fill=(150, 150, 150), width=1)
    for (zx, zy), z in ZN.items():
        d.text((gx0 + zx * c + 6, gy0 + zy * c + 4), z, fill=(255, 255, 255), font=FONT)
    d.rectangle([gx0 + c, gy0 + c, gx0 + 2 * c, gy0 + 2 * c], outline=(255, 220, 0), width=3)
    oc = Image.new('RGB', (CTX, CTX + LAB), (20, 20, 20))
    oc.paste(im, (0, LAB))
    ImageDraw.Draw(oc).text(
        (4, 3),
        f'{iid}   context (not rated): yellow = the rated crop, letters = target_zone',
        fill=(255, 255, 255),
        font=FONT_S,
    )
    return iid, o, oc


INSTR = """# Re-rating: bird head sharpness at 1:1 (blind)

You rate how sharp a wild bird's head is in single photos. Each image is one frame from a photo burst, shot with a
telephoto lens. Your ratings will be compared between groups of images. You are not told what the groups are, and you
must not try to find out.

## Rules

- **Use only this folder** (`park_blind3/`): `ASSIGNMENT.csv`, `INSTRUCTIONS.md` and the images.
  - Do not open anything outside this folder, in particular other rating folders, sheets, keys or instructions.
  - Do not read image metadata, and do not look for the original files.
- **Judge by eye only.** Do not run scripts or compute any measurement (gradients, Laplacian, edge width, contrast,
  histograms, FFT or similar) on the images, and do not zoom beyond 1:1 or process the images. Look at them as they are.
- **Work alone.** Rate each image from what you see. Do not compare images with each other to decide.
- **Your list:** the rows of `ASSIGNMENT.csv` with your rater code, in the `order` given.
- **Write the results as you go** (append rows), so the work can be resumed. If you must stop, report the last `order`
  you finished.

## What the images are

- `<ID>.jpg`: **the image you rate.** It is at true 1:1 pixels (one image pixel = one screen pixel), 1024 x 1024 px,
  cut from a full-size 45 MP photo. The ID is printed at the top. No AF box is drawn.
- `<ID>_context.jpg`: a reduced view of the surroundings, **not rated**. The rated crop is the centre cell (yellow
  frame) of a 3 x 3 grid; the letters name the cells (`TL T TR / L C R / BL B BR`). Use it only to find the bird and to
  report where the head is when it is not inside the rated crop.
- **The crop is placed where the bird's head is expected**, but the estimate can be off. The head can be anywhere in
  the crop, including near an edge. Search the whole image.
- **Which bird:** the bird nearest the centre of the rated crop. If you can't tell which bird is meant, use
  `cant_judge` with reason `which_bird`.

## What to rate

**`rating`**, about the head (eye, eye rim, face, crown), in absolute terms (there is no reference image):
- **`sharp`:** the eye rim and the fine feather structure around the eye or on the crown are crisp at 1:1.
  - Do not call an image `sharp` because the background, a twig, grass or the body plumage is crisp.
- **`soft`:** the head is visibly blurred. Give the blur type in `blur`:
  - `defocus`: even blur in all directions; often something else at another distance is crisp;
  - `motion`: smeared along one direction, with edges crisp across the smear;
  - `unclear`: can't tell.
- **`cant_judge`** (unsure because the head cannot be seen): give the reason in `reason`:
  - `not_in_crop`: the head isn't in the rated image (give its cell in `target_zone` if the context image shows it);
  - `cut_off`: the head is cut by the image edge (give the cell where most of the head lies in `target_zone`);
  - `hidden`: the head is behind leaves, twigs or another bird;
  - `from_behind`: seen from behind with no crown detail;
  - `which_bird`: you can't tell which bird is meant;
  - `other`: explain in `notes`.

**How to decide:**
- Judge detail, not contrast or brightness. Dark heads (crows, pigeons) can be sharp even with low contrast: look for
  the eye highlight, the eye rim and the feather edges at the crown or nape.
- Noise at high ISO is not blur. Grain can sit on top of a sharp head.
- If you're torn between sharp and soft, pick the one it's closer to. Use `cant_judge` only for the reasons above.
- The scale is the same as in earlier rounds: `sharp` / `soft` / `cant_judge` (unsure).

## Output

Write **one file per rater** in this folder: rater T1 writes `ratings_T1.csv`, T2 `ratings_T2.csv`, T3 `ratings_T3.csv`. Use plain CSV with no spaces after the
commas. Leave empty fields empty.

```
rater,order,id,rating,blur,reason,target_zone,notes
T1,1,ZZZZZ,sharp,,,,
T1,2,YYYYY,soft,motion,,,head smeared left-right
T1,3,WWWWW,cant_judge,,not_in_crop,TR,
```

Columns:

| Column | Content |
|---|---|
| `rater` | your rater code (`T1`, `T2` or `T3`) |
| `order` | the item's `order` in your list in `ASSIGNMENT.csv` |
| `id` | the 5-letter ID printed on the image (= the file name without `.jpg`) |
| `rating` | `sharp`, `soft` or `cant_judge` (unsure) |
| `blur` | with `soft` only: `defocus`, `motion` or `unclear` |
| `reason` | with `cant_judge` only: `not_in_crop`, `cut_off`, `hidden`, `from_behind`, `which_bird` or `other` |
| `target_zone` | with `not_in_crop` / `cut_off` only: `TL`, `T`, `TR`, `L`, `C`, `R`, `BL`, `B` or `BR` (from the context image) |
| `notes` | free text, optional; no commas |

- Every image in your list gets exactly one row. `target_zone` is only needed with `not_in_crop` or `cut_off`.

## Workload

NITEMS images per rater; each takes one look at 1:1 (and at the context image when needed).
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('-j', type=int, default=8)
    ap.add_argument('--test', default=None)
    ap.add_argument('--raters', default='T1,T2,T3')
    ap.add_argument(
        '--rebuild',
        action='store_true',
        help='delete the old unrated material in park_blind3/ and overwrite the key (only before any rating)',
    )
    a = ap.parse_args()
    out = (a.test.rstrip('/') + '/') if a.test else OUT
    if not a.test and a.rebuild:
        assert not [n for n in os.listdir(OUT) if n.startswith('ratings_')], 'ratings exist: no rebuild'
        for n in os.listdir(OUT):
            assert n.endswith('.jpg') or n in ('INSTRUCTIONS.md', 'ASSIGNMENT.csv'), n
            os.remove(OUT + n)
        if os.path.exists(KEY):
            os.remove(KEY)
    if not a.test:
        if os.path.exists(KEY):
            sys.exit(f'{KEY} exists: set already built (a re-run would mint new IDs)')
        if os.path.exists(OUT) and os.listdir(OUT):
            sys.exit(f'{OUT} is not empty')
    it = centres(select())
    seed = secrets.randbits(63)
    rng = np.random.default_rng(seed)
    alpha = np.array(list('ACDEFGHJKLMNPQRUVWXY'))
    old = (
        set(pd.read_csv(BK + 'blind_key.csv', dtype={'id': str}).id)
        | set(pd.read_csv(BK + 'stage2_key.csv', dtype={'id': str}).id)
        | set(pd.read_csv(BK + 'perched/key_bursts.csv', dtype={'id': str}).id)
    )
    ids = set()
    while len(ids) < len(it):
        c = ''.join(rng.choice(alpha, 5))
        if 'AD' not in c and not any(o in c or c in o for o in old):
            ids.add(c)
    it['id'] = list(rng.permutation(sorted(ids)))
    raters = a.raters.split(',')
    rows = []
    for rt in raters:
        for o, i in enumerate(rng.permutation(it.id.to_numpy()), 1):
            rows.append(dict(rater=rt, order=o, id=i))
    A = pd.DataFrame(rows)
    tasks = [(r.id, r.dir, r.file, (r.x0, r.y0, r.x1, r.y1), out) for r in it.itertuples()]
    os.makedirs(out, exist_ok=True)
    with ProcessPoolExecutor(a.j) as pool:
        res = list(pool.map(work, tasks))
    files = []
    for iid, o, oc in res:
        files.append((f'{iid}.jpg', o))
        files.append((f'{iid}_context.jpg', oc))
    for k in rng.permutation(len(files)):  # random write order (no inode / order leak)
        n, im = files[k]
        im.save(out + n, quality=95, subsampling=0)
    with open(out + 'INSTRUCTIONS.md', 'w') as fh:
        fh.write(INSTR.replace('NITEMS', str(len(it))))
    A.to_csv(out + 'ASSIGNMENT.csv', index=False)
    for n in os.listdir(out):
        os.utime(out + n, (MTIME, MTIME))
    os.utime(out, (MTIME, MTIME))
    keep = [
        'id',
        'kind',
        'B',
        'dir',
        'file',
        'frame',
        'set',
        'iso',
        'center_how',
        'cx',
        'cy',
        'x0',
        'y0',
        'x1',
        'y1',
        'dist_old_ref_centre',
    ]
    it = it[keep].sort_values(['kind', 'B']).assign(secret_seed=seed, public_seed=PUBLIC_SEED)
    if a.test:
        print('test build, no key written; items', len(it))
    else:
        it.to_csv(KEY, index=False)
        print('key written:', KEY)
    print(f'{len(it)} items into {out}: kinds {it.kind.value_counts().to_dict()}')
    print('centre rule by kind:')
    print(pd.crosstab(it.kind, it.center_how).to_string())
    print('distance of the new centre from the old REF / 1:1 centre (px), by kind:')
    print(it.groupby('kind').dist_old_ref_centre.describe().round(0).to_string())


if __name__ == '__main__':
    main()
