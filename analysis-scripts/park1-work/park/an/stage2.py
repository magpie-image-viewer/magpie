"""Stage 2 of the blinded rating (FIELD-PARK1-ANALYSIS.md §4.1): true 1:1 head crops for every locatable frame.

Inputs (read only): park_blind/ratings_{bursts,frames}_R{1..4}.csv (stage-1 main ranges), park_blind/overlap_*_R{2..4}.csv
(calibration orders 1-8), park/blind_key*.csv (analyst key, never written into park_blind), field/park1 frames (AF boxes).
Scope: bursts whose stage-1 main rater gave a t0 AND af_on_bird_pre = yes (the primary's exclusion rule; declared
before stage-2 rating), frames t0-2 ... t0+14 in which the head is locatable: any rater (main or calibration overlap)
gave a head_zone, or said source = 1to1.
Crop per frame (true 1:1 pixels, no AF box drawn, no metadata): the union of the marked 3 x 3 cells of that frame's
stage-1 wide panel (recomputed exactly as blind.py drew it; checked r = 0.97 against the sheet) plus the 1:1 panel if
source = 1to1, grown by one full cell (256 px for a 1:1-only target) on each side, since the raters' cell calls are often
off by one; at least 512 px, at most 1400 px (then centred on the union's centre).
REF per burst: the best pre-takeoff frame = among frames max(0, t0-8) ... t0-1 with a single AF box, the one the
stage-1 main rater called sharp at source 1to1 (latest such), else the one with the highest af_field es_rel; cropped
768 px around the stage-1 1:1 panel centre. File names: stage2/<ID>/<ID>_fNN.jpg and <ID>_REF_fNN.jpg.
Assignment to 4 stage-2 raters S1-S4: 6-burst shared calibration set (3 TS-2/AD+2 + 3 TS+2/AD+2, random among bursts
with 4-10 images); the rest assigned greedily per setting stratum to balance setting mix and image count, never to
S_k for a burst that stage-1 rater R_k handled (main range). Rating order within each list is random.
Outputs: park_blind/stage2/<ID>/*.jpg, stage2/ASSIGNMENT.csv (rater, order, id, calibration, n_images),
stage2/manifest_stage2.csv (id, frame, file, kind); analyst-side park/stage2_key.csv (id, B, setting, primary rater).
Usage: python3 stage2.py [-j 14]   (refuses to overwrite an existing stage2/ folder)"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PATHS.REPO)
from core import af_bird  # noqa: E402
from field import tjdec  # noqa: E402
import blind as BL  # noqa: E402
from load import load, P  # noqa: E402

BLIND = BL.OUT
OUT = BLIND + 'stage2/'
FONT = ImageFont.truetype('/usr/share/fonts/TTF/DejaVuSans-Bold.ttf', 14)
ZONES = {
    'TL': (0, 0),
    'T': (1, 0),
    'TR': (2, 0),
    'L': (0, 1),
    'C': (1, 1),
    'R': (2, 1),
    'BL': (0, 2),
    'B': (1, 2),
    'BR': (2, 2),
}


def read_ratings():
    B, F = [], []
    for r in range(1, 5):
        for kind, pre in (('main', 'ratings'), ('overlap', 'overlap')):
            pb, pf = BLIND + f'{pre}_bursts_R{r}.csv', BLIND + f'{pre}_frames_R{r}.csv'
            if os.path.exists(pb):
                b = pd.read_csv(pb, dtype={'id': str})
                b['rater'] = f'R{r}'
                b['kind'] = kind
                B.append(b)
            if os.path.exists(pf):
                f = pd.read_csv(pf, dtype={'id': str})
                f['rater'] = f'R{r}'
                f['kind'] = kind
                F.append(f)
    B, F = pd.concat(B, ignore_index=True), pd.concat(F, ignore_index=True)
    F['head_zone'] = F.head_zone.astype(str).str.strip().str.upper().where(F.head_zone.notna(), None)
    return B, F


def crop_task(t):
    (aid, k, kind, d, fn, R) = t
    _, jpg = af_bird.read_cr3(os.path.join(BL.RAW, d, fn))
    im = Image.fromarray(np.ascontiguousarray(tjdec.decode(jpg, R, gray=False)))
    lab = f'burst {aid}   fr {k:02d}   1:1' + ('   REF (best pre-takeoff frame)' if kind == 'ref' else '')
    out = Image.new('RGB', (im.size[0], im.size[1] + 20), (20, 20, 20))
    out.paste(im, (0, 20))
    ImageDraw.Draw(out).text((4, 2), lab, fill=(255, 255, 0) if kind == 'ref' else (255, 255, 255), font=FONT)
    name = f'{aid}/{aid}_REF_f{k:02d}.jpg' if kind == 'ref' else f'{aid}/{aid}_f{k:02d}.jpg'
    os.makedirs(OUT + aid, exist_ok=True)
    out.save(OUT + name, quality=92)
    return aid, k, kind, name


def _init(o):
    global OUT
    OUT = o


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('-j', type=int, default=14)
    ap.add_argument('--out', default=None, help='test output folder instead of park_blind/stage2/ (no key written)')
    a = ap.parse_args()
    global OUT
    if a.out:
        OUT = a.out.rstrip('/') + '/'
    if os.path.exists(OUT):
        sys.exit(f'{OUT} exists; not overwriting')
    Bq, Fq = read_ratings()
    main_b = Bq[Bq.kind == 'main'].copy()
    key = pd.read_csv(P + 'blind_key.csv')
    main_b = main_b.merge(key[['id', 'B', 'set']], on='id')
    sel = main_b[main_b.t0.notna() & (main_b.af_on_bird_pre.astype(str).str.lower() == 'yes')].copy()
    sel['t0'] = sel.t0.astype(int)
    f = load()
    f = f[f.B.isin(sel.B)]
    tasks, meta = [], []
    for _, s in sel.iterrows():
        g = f[f.B == s.B].sort_values('j').reset_index(drop=True)
        cs = BL.centres(g)
        rr = Fq[(Fq.id == s.id) & (Fq.frame >= s.t0 - 2) & (Fq.frame <= s.t0 + 14)]
        for k, fr in rr.groupby('frame'):
            k = int(k)
            if k >= len(g):
                continue
            zones = [z for z in fr.head_zone.dropna() if z in ZONES]
            one = (fr.source == '1to1').any()
            if not zones and not one:
                continue
            cx, cy, sz, b, kd, (bcx, bcy) = cs[k]
            wide = min(max(3 * BL.FP, 1.3 * sz), BL.H)
            RW = BL.clampbox(bcx, bcy, wide, wide)
            cw = (RW[2] - RW[0]) / 3
            rects = [
                (
                    RW[0] + ZONES[z][0] * cw,
                    RW[1] + ZONES[z][1] * cw,
                    RW[0] + (ZONES[z][0] + 1) * cw,
                    RW[1] + (ZONES[z][1] + 1) * cw,
                )
                for z in zones
            ]
            grow = cw  # one full cell each side: raters' cell calls are often off by one
            if one:
                R1 = BL.clampbox(cx, cy, BL.FP, BL.FP)
                rects.append(R1)
                if not zones:
                    grow = BL.FP
            x0, y0 = min(r[0] for r in rects) - grow, min(r[1] for r in rects) - grow
            x1, y1 = max(r[2] for r in rects) + grow, max(r[3] for r in rects) + grow
            side = min(max(512, x1 - x0, y1 - y0), 1400)
            R = BL.clampbox((x0 + x1) / 2, (y0 + y1) / 2, side, side)
            tasks.append((s.id, k, 'frame', g.dir.iloc[k], g.file.iloc[k], R))
            meta.append(
                dict(id=s.id, frame=k, kind='frame', zones=';'.join(sorted(set(zones))), one=int(one), side=R[2] - R[0])
            )
        # REF
        lo = max(0, s.t0 - 8)
        cand = g[(g.j >= lo) & (g.j < s.t0) & (g.af_mode == 'single') & (g.af_boxes != '0,0,0,0')]
        if len(cand):
            mr = Fq[
                (Fq.id == s.id)
                & (Fq.kind == 'main')
                & (Fq.rater == s.rater)
                & (Fq.rating == 'sharp')
                & (Fq.source == '1to1')
                & (Fq.frame < s.t0)
            ]
            ks = sorted(set(mr.frame.astype(int)) & set(cand.j))
            k = (
                ks[-1]
                if ks
                else int(cand.loc[cand.es_rel.idxmax(), 'j'])
                if cand.es_rel.notna().any()
                else int(cand.j.iloc[-1])
            )
            cx, cy, sz, b, kd, _ = cs[k]
            R = BL.clampbox(cx, cy, 768, 768)
            tasks.append((s.id, k, 'ref', g.dir.iloc[k], g.file.iloc[k], R))
            meta.append(dict(id=s.id, frame=k, kind='ref', zones='', one=1, side=768))
    os.makedirs(OUT, exist_ok=True)
    with ProcessPoolExecutor(a.j, initializer=_init, initargs=(OUT,)) as pool:
        res = list(pool.map(crop_task, tasks, chunksize=4))
    man = pd.DataFrame(meta)
    man['file'] = [r[3] for r in res]
    man[['id', 'frame', 'kind', 'file']].to_csv(OUT + 'manifest_stage2.csv', index=False)
    # assignment
    rng = np.random.default_rng(20260924)
    cnt = man.groupby('id').size().rename('n_images')
    sel = sel.merge(cnt, left_on='id', right_index=True)
    stage1 = dict(zip(sel.id, sel.rater))
    cal = []
    for st in ('TS-2 AD+2', 'TS+2 AD+2'):
        pool_ = sel[(sel.set == st) & sel.n_images.between(4, 10)]
        cal += list(rng.choice(pool_.id.values, 3, replace=False))
    rest = sel[~sel.id.isin(cal)].copy()
    raters = ['S1', 'S2', 'S3', 'S4']
    load_img = {r: int(sel[sel.id.isin(cal)].n_images.sum()) for r in raters}
    assign = {r: [] for r in raters}
    strata = [('TS-2 AD+2',), ('TS+2 AD+2',)]
    rest['stratum'] = np.where(rest.set.isin(['TS-2 AD+2', 'TS+2 AD+2']), rest.set, 'other')
    for st in ('TS-2 AD+2', 'TS+2 AD+2', 'other'):
        part = (
            rest[rest.stratum == st]
            .sample(frac=1, random_state=int(rng.integers(1e9)))
            .sort_values('n_images', ascending=False)
        )
        per = {r: 0 for r in raters}
        for _, q in part.iterrows():
            ok = [r for r in raters if not stage1[q.id].endswith(r[1])] or raters
            r = min(ok, key=lambda r: (per[r], load_img[r]))
            assign[r].append(q.id)
            per[r] += 1
            load_img[r] += int(q.n_images)
    rows = []
    for r in raters:
        ids = list(cal) + assign[r]
        ids = list(rng.permutation(ids))
        for o, i in enumerate(ids, 1):
            rows.append(dict(rater=r, order=o, id=i, calibration=int(i in cal), n_images=int(cnt[i])))
    A = pd.DataFrame(rows)
    A.to_csv(OUT + 'ASSIGNMENT.csv', index=False)
    k2 = sel[['id', 'B', 'set', 'rater', 'n_images']].rename(columns={'rater': 'stage1_rater'})
    k2['calibration'] = k2.id.isin(cal).astype(int)
    k2['stage2_rater'] = k2.id.map({i: r for r in raters for i in assign[r]}).fillna('all')
    if not a.out:
        k2.to_csv(P + 'stage2_key.csv', index=False)
    print(f'{len(sel)} bursts, {len(man)} images ({int((man.kind == "ref").sum())} REF); calibration {cal}')
    print(A.groupby('rater').agg(bursts=('id', 'size'), images=('n_images', 'sum')).to_string())
    print(k2.groupby(['stage2_rater', 'set']).size().unstack(fill_value=0).to_string())
    print('stage-1 rater clash:', int(sum(1 for r in raters for i in assign[r] if stage1[i].endswith(r[1]))))
    print('crop side px:', man[man.kind == 'frame'].side.describe().round(0).to_dict())


if __name__ == '__main__':
    main()
