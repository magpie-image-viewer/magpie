"""Pass B of the perched blind rating (FIELD-PARK1-PERCHED.md §1.7, A2): rescue crops for box-off frames, with
controls. Run only after every pass-A list (park_blind2/perched_ratings_Q{1..4}.csv) is complete.

Rescue candidates: pass-A images rated cant_judge with reason not_in_crop / other_bird / which_bird / cut_off and a
target_zone in TL T TR L R BL B BR (the cell of the image's wide-sheet panel that holds the target's head; cells have
the crop's size). Non-calibration bursts: the list rater's call. Calibration bursts: rescued if >= 2 of the 4 raters
gave a zone; modal zone and modal reason (ties -> the lowest rater number).
Rescue crop: 1024 px, true 1:1, centre = pass-A crop centre + s x side x (dx, dy) toward the zone, s = 1 (not_in_crop,
other_bird, which_bird) or 0.5 (cut_off), clamped inside the image.
Controls: one per rescue, public seed 20260926: a pass-A image judged sharp/soft by the same list's rater (calibration:
judged by >= 2 raters), from the same burst when one exists, else from the same list; re-cropped at its pass-A centre
+ U(-0.3, 0.3) x side in x and y, so that its head is off-centre like a rescue's.
Pass-B rater: bursts of list Qk -> Q(k mod 4 + 1); calibration rescues -> the rater with the fewest pass-B images so
far. A control goes to its rescue's pass-B rater. Image numbers b1..bm per burst and the list order are random from a
secrets-drawn seed (in the key only), so the rater can't tell rescues from controls.
Outputs: park_blind2/passB/<ID>_b<m>.jpg, park_blind2/passB/ASSIGNMENT_B.csv (rater, order, id, image);
key perched/key_passB.csv.
Usage: python3 build_b.py [-j 12]
       python3 build_b.py --ratings DIR --out DIR --key-out FILE   (test on fake ratings; nothing written to park_blind2)"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, os, secrets, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
from PIL import Image, ImageDraw

sys.path.insert(0, f'{PATHS.RAWS}/park1-work/perched')
import build as Bd  # noqa: E402
from field import tjdec  # noqa: E402
from core import af_bird  # noqa: E402

ZONES = {
    'TL': (-1, -1),
    'T': (0, -1),
    'TR': (1, -1),
    'L': (-1, 0),
    'R': (1, 0),
    'BL': (-1, 1),
    'B': (0, 1),
    'BR': (1, 1),
}
RESC = {'not_in_crop': 1.0, 'other_bird': 1.0, 'which_bird': 1.0, 'cut_off': 0.5}
PUBLIC_SEED_B = 20260926
RATERS = ['Q1', 'Q2', 'Q3', 'Q4']


def read(dirn):
    R = []
    for r in RATERS:
        p = os.path.join(dirn, f'perched_ratings_{r}.csv')
        if not os.path.exists(p):
            sys.exit(f'missing {p}: pass B needs every pass-A list')
        q = pd.read_csv(p, dtype=str).fillna('')
        for c in q.columns:
            q[c] = q[c].str.strip()
        q['rating'] = q.rating.str.lower()
        q['reason'] = q.reason.str.lower()
        q['target_zone'] = q.target_zone.str.upper()
        q['image'] = q.image.astype(int)
        R.append(q)
    return pd.concat(R, ignore_index=True)


def crop(task):
    aid, name, d, fn, Rc, out = task
    jpg = af_bird.read_cr3(os.path.join(Bd.BL.RAW, d, fn))[1]
    im = Image.fromarray(np.ascontiguousarray(tjdec.decode(jpg, Rc, scale=1, gray=False)))
    o = Image.new('RGB', (im.size[0], im.size[1] + Bd.LAB), (20, 20, 20))
    o.paste(im, (0, Bd.LAB))
    ImageDraw.Draw(o).text((4, 2), f'{aid}   image {name}   (1:1 pixels)', fill=(255, 255, 255), font=Bd.FONT)
    o.save(out + f'{aid}_{name}.jpg', quality=95, subsampling=0)
    return aid, name


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('-j', type=int, default=12)
    ap.add_argument('--ratings', default=Bd.OUT)
    ap.add_argument('--out', default=Bd.OUT + 'passB/')
    ap.add_argument('--key-out', default=Bd.HERE + 'key_passB.csv')
    a = ap.parse_args()
    out = a.out.rstrip('/') + '/'
    if a.j > 12:
        sys.exit('-j <= 12')
    if os.path.exists(out):
        sys.exit(f'{out} exists; not overwriting')
    kb = pd.read_csv(Bd.HERE + 'key_bursts.csv')
    ki = pd.read_csv(Bd.HERE + 'key_images.csv')
    cal = set(kb[kb.calibration == 1].id)
    lst = dict(zip(kb.id, kb.rater))
    R = read(a.ratings)
    R = R[R.id.isin(kb.id)]
    # rescue candidates
    cand = []
    for (aid, img), g in R.groupby(['id', 'image']):
        z = g[(g.rating == 'cant_judge') & g.reason.isin(RESC) & g.target_zone.isin(ZONES)]
        if aid in cal:
            if len(z) < 2:
                continue
            zc = z.target_zone.value_counts()
            top = sorted(zc[zc == zc.max()].index, key=lambda v: z[z.target_zone == v].rater.min())[0]
            rc = z.reason.value_counts()
            rtop = sorted(rc[rc == rc.max()].index, key=lambda v: z[z.reason == v].rater.min())[0]
            cand.append(dict(id=aid, src_image=img, zone=top, reason=rtop, passA=','.join(sorted(z.rater))))
        else:
            z = z[z.rater == lst[aid]]
            if len(z):
                cand.append(
                    dict(id=aid, src_image=img, zone=z.target_zone.iloc[0], reason=z.reason.iloc[0], passA=lst[aid])
                )
    C = pd.DataFrame(cand, columns=['id', 'src_image', 'zone', 'reason', 'passA'])
    print('rescue candidates:', len(C), ' by reason:', C.reason.value_counts().to_dict() if len(C) else {})
    if not len(C):
        sys.exit('nothing to rescue')
    rng = np.random.default_rng(PUBLIC_SEED_B)
    # judged pass-A images usable as controls
    J = R[R.rating.isin(['sharp', 'soft'])]
    judged = {}
    for (aid, img), g in J.groupby(['id', 'image']):
        if (aid in cal and len(g) >= 2) or (aid not in cal and (g.rater == lst[aid]).any()):
            judged[(aid, img)] = 1
    used = set(zip(C.id, C.src_image))
    nB = {r: 0 for r in RATERS}
    rows = []
    C = C.sort_values(['id', 'src_image']).reset_index(drop=True)
    C['cal'] = C.id.isin(cal)
    for _, c in pd.concat([C[~C.cal], C[C.cal]]).iterrows():
        if c.cal:
            rb = min(RATERS, key=lambda r: (nB[r], r))
        else:
            k = int(lst[c.id][1])
            rb = f'Q{k % 4 + 1}'
        e = ki[(ki.id == c.id) & (ki.image == c.src_image)].iloc[0]
        side = e.side
        dx, dy = ZONES[c.zone]
        s = RESC[c.reason]
        cx, cy = (e.x0 + e.x1) / 2 + s * side * dx, (e.y0 + e.y1) / 2 + s * side * dy
        Rr = Bd.clamp_rect(cx, cy, Bd.CMAX, Bd.CMAX)
        rows.append(
            dict(
                id=c.id,
                kind='rescue',
                src_image=int(c.src_image),
                frame=int(e.frame),
                dir=e.dir,
                file=e.file,
                box_state=e.box_state,
                zone=c.zone,
                reason=c.reason,
                passA=c.passA,
                passB=rb,
                x0=Rr[0],
                y0=Rr[1],
                x1=Rr[2],
                y1=Rr[3],
            )
        )
        nB[rb] += 1
        # control
        pool = [k for k in judged if k[0] == c.id and k not in used]
        if not pool:
            pool = [k for k in judged if lst[k[0]] == lst[c.id] and k not in used]
        if not pool:
            pool = [k for k in judged if k not in used]
        ck = pool[int(rng.integers(len(pool)))]
        used.add(ck)
        e2 = ki[(ki.id == ck[0]) & (ki.image == ck[1])].iloc[0]
        ox, oy = rng.uniform(-0.3, 0.3, 2) * e2.side
        Rc = Bd.clamp_rect((e2.x0 + e2.x1) / 2 + ox, (e2.y0 + e2.y1) / 2 + oy, Bd.CMAX, Bd.CMAX)
        rows.append(
            dict(
                id=ck[0],
                kind='control',
                src_image=int(ck[1]),
                frame=int(e2.frame),
                dir=e2.dir,
                file=e2.file,
                box_state=e2.box_state,
                zone='',
                reason='',
                passA=lst[ck[0]] if ck[0] not in cal else 'all',
                passB=rb,
                x0=Rc[0],
                y0=Rc[1],
                x1=Rc[2],
                y1=Rc[3],
            )
        )
        nB[rb] += 1
    K = pd.DataFrame(rows)
    seed = secrets.randbits(63)
    srng = np.random.default_rng(seed)
    K['image'] = ''
    for aid, g in K.groupby('id'):
        perm = srng.permutation(len(g)) + 1
        K.loc[g.index, 'image'] = [f'b{p}' for p in perm]
    K['secret_seed_b'] = seed
    A = []
    for r in RATERS:
        g = K[K.passB == r]
        g = g.iloc[srng.permutation(len(g))]
        for o, (_, q) in enumerate(g.iterrows(), 1):
            A.append(dict(rater=r, order=o, id=q.id, image=q.image))
    A = pd.DataFrame(A)
    os.makedirs(out, exist_ok=True)
    tasks = [(q.id, q.image, q.dir, q.file, (q.x0, q.y0, q.x1, q.y1), out) for q in K.itertuples()]
    tasks = [tasks[i] for i in srng.permutation(len(tasks))]  # write order random: inode order must not
    with ProcessPoolExecutor(1) as pool:  # reveal rescue/control pairs (one writer keeps it)
        list(pool.map(crop, tasks))
    A.to_csv(out + 'ASSIGNMENT_B.csv', index=False)
    for f in os.listdir(out):  # constant mtimes (no write-order information)
        os.utime(out + f, (1790240400, 1790240400))
    os.utime(out, (1790240400, 1790240400))
    K.to_csv(a.key_out, index=False)
    print(K.groupby(['passB', 'kind']).size().unstack(fill_value=0).to_string())
    print(f'{len(K)} images in {out}; key {a.key_out}')


if __name__ == '__main__':
    main()
