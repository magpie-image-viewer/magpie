# THROWAWAY research code (RAW noise spike, reading picker, 2026-10-06). Not runtime code: nothing under field/, the
# viewer or sharplib imports it. Builds the precomputed files of picker_server.py / picker.html. Raw folders are read
# only. No human ratings and no agent ratings are read or shown: the base is unlabelled.
"""Crop and score builder of the reading picker.

Stages (run in this order; every stage writes into the pick folder, default $MAGPIE_SCRATCH/rawnoise/pick):

  v2       RAW Detail v2 features (rawdetail_v2.py) of the base frames and of a random reference sample of the same
           (folder, ISO band) strata (REF_PER_STRATUM frames each, not in the base), noise pooled per key over all of
           them; r2post_v2_rank = percentile rank of a base frame among the sample of its stratum plus itself.
           -> v2.csv, uses 6 worker processes
  subject  the runtime detector (field/subject.py, MAGPIE_DET_MODE=fast like the viewer) on the embedded JPEG of
           every frame: best subject box near the AF box, confidence, AF box coverage. -> subject.json (one process)
  crops    JPEG and RAW crops of the AF box + margin, neighbours (2 before, 2 after in the burst) at the same
           region, and the context crop around the union of AF box and subject box. -> crops/, crops_meta.json
  items    items.json: order, contributions of the J5 model and of the RAW proxy, v2 values, check sums.

The base is base/selected.csv without the rel paths listed in <pick folder>/exclude.txt.
Usage: build_picker.py <stage> [--out DIR] [--jobs 6]   (env: MAGPIE_SCRATCH, MAGPIE_RAWS, MAGPIE_SHARPLIB, ...)
"""

import argparse
import csv
import io
import json
import math
import os
import pickle
import re
import sys
import time
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # readings
sys.path.insert(0, os.path.join(HERE, '..'))  # rawdetail_v2
sys.path.insert(0, os.path.join(HERE, '..', '..', '..'))  # field
import numpy as np

SCRATCH = os.environ.get('MAGPIE_SCRATCH', '.')
RAWS = os.environ.get('MAGPIE_RAWS', '.')
BASE = os.path.join(SCRATCH, 'rawnoise', 'base')
REF_PER_STRATUM = 80  # reference frames per (folder, ISO band) for the v2 rank
SEED = 20261006  # order and sample seed
CTX_LONG = 1100  # context crop, longest saved side (px)
CTX_MIN_FACTOR = 3.0  # context region is at least this many AF box widths / heights
MARGIN_FRAC = 0.25  # AF crop margin per side, fraction of the box size (at least MARGIN_MIN px)
MARGIN_MIN = 24
COCO = {0: 'person', 1: 'bicycle', 2: 'car', 3: 'motorcycle', 4: 'airplane', 5: 'bus', 6: 'train', 7: 'truck',
        8: 'boat', 14: 'bird', 15: 'cat', 16: 'dog', 17: 'horse', 18: 'sheep', 19: 'cow', 20: 'elephant', 21: 'bear',
        22: 'zebra', 23: 'giraffe'}  # fmt: skip


def read_csv(p):
    with open(p, newline='') as f:
        return list(csv.DictReader(f))


def fnum(v, d=float('nan')):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


def box_of(r):
    return tuple(int(float(v)) for v in r['af_boxes'].split(','))


def raw_path(r):
    """raw file of a frames.csv row: <root>/<rel>, else <root>/<folder>/<file> (folders without a camera subfolder)"""
    for p in (os.path.join(RAWS, r['rel']), os.path.join(RAWS, r['folder'], r['file'])):
        if os.path.isfile(p):
            return p
    raise FileNotFoundError(r['rel'])


def load_base(out):
    """(selected rows without the excluded ones, all frames rows)"""
    ex = set()
    p = os.path.join(out, 'exclude.txt')
    if os.path.isfile(p):
        ex = {l.strip() for l in open(p) if l.strip()}
    sel = [r for r in read_csv(os.path.join(BASE, 'selected.csv')) if r['rel'] not in ex]
    return sel, read_csv(os.path.join(BASE, 'frames.csv'))


def clear_decoders():
    from field import rawcrop

    try:
        with rawcrop._lock:
            rawcrop._frames.clear()
    except Exception:
        pass


def init_worker():
    from field import rawcrop

    rawcrop.THREADS = 1


# ---------------------------------------------------------------- stage v2
def p1(job):
    i, path, box, bdir = job
    import rawdetail_v2 as R
    from field import cr3, fastmeta

    try:
        b = R.prepare(path, box)
        model = fastmeta.meta(cr3.read_head(path)).get('Model')
        key = R.pool_key(model, b['iso'], b)
        with open(os.path.join(bdir, f'{i}.pkl'), 'wb') as f:
            pickle.dump(b, f, protocol=4)
        out = dict(i=i, key=key, a=b['a_frame'], nf=b['nf_frame'], err='')
    except Exception as e:
        out = dict(i=i, err=f'{type(e).__name__}: {e}')
    clear_decoders()
    return out


def p2(job):
    i, a, nf, bdir = job
    import rawdetail_v2 as R

    fn = os.path.join(bdir, f'{i}.pkl')
    with open(fn, 'rb') as f:
        b = pickle.load(f)
    o = R.compute(b, a=a, nf=nf)
    o.update(R.v1_values(b))
    o.pop('_tile', None)
    o.pop('ms', None)
    o.update(i=i, a_frame=b['a_frame'], nf_frame=b['nf_frame'], shutter=b['shutter'], nbits=b['nbits'])
    os.remove(fn)
    return o


def pct_rank_in(sample, x):
    """percentile rank of x among sample + x (average rank of ties), in [0, 1]"""
    v = np.append(np.asarray(sample, float), x)
    lo, hi = (v < x).sum(), (v <= x).sum()
    return float((lo + hi - 1) / 2.0 / (len(v) - 1))


def stage_v2(a):
    import rawdetail_v2 as R

    sel, frames = load_base(a.out)
    selrel = {r['rel'] for r in sel}
    rng = np.random.default_rng(SEED)
    pool = {}
    for r in frames:
        if r['rel'] not in selrel and r.get('af_boxes'):
            pool.setdefault(r['stratum'], []).append(r)
    ref = []
    for k in sorted(pool):
        idx = rng.permutation(len(pool[k]))[:REF_PER_STRATUM]
        ref += [pool[k][j] for j in sorted(idx)]
    rows = [dict(r, role_v2='base') for r in sel] + [dict(r, role_v2='ref') for r in ref]
    bdir = os.path.join(a.out, '_bundles')
    os.makedirs(bdir, exist_ok=True)
    jobs = [(i, raw_path(r), box_of(r), bdir) for i, r in enumerate(rows)]
    t0 = time.time()
    with Pool(a.jobs, initializer=init_worker) as P:
        r1 = P.map(p1, jobs, chunksize=4)
        print('pass 1 done %.0f s, errors %d' % (time.time() - t0, sum(1 for x in r1 if x['err'])), flush=True)
        g = R.pool_noise([(x['key'], x['a'], x['nf']) for x in r1 if not x['err']])
        j2 = []
        for x in r1:
            if not x['err']:
                pa, pnf, n = g[x['key']]
                j2.append((x['i'], pa, pnf, bdir))
        r2 = P.map(p2, j2, chunksize=4)
    print('pass 2 done %.0f s' % (time.time() - t0), flush=True)
    byi = {x['i']: x for x in r2}
    keyi = {x['i']: x for x in r1 if not x['err']}
    # rank of every base frame among the reference sample of its stratum
    refv = {}
    for i, r in enumerate(rows):
        if r['role_v2'] == 'ref' and i in byi:
            refv.setdefault(r['stratum'], []).append(byi[i]['r2post_v2'])
    cols = ['rel', 'role_v2', 'stratum', 'state', 'r2post_v2', 'r2post_v2_rank', 'r2post_v2_sd', 'r2', 'z_REF', 'z_B2',
            'raw_tr2', 'raw_tz', 'raw_tn', 'raw_tt', 'raw_sigma', 'raw_sigma_lo', 'raw_sigma_hi', 'raw_sigma_state',
            'noise_a', 'noise_nf', 'a_frame', 'nf_frame', 'noise_b', 'pool_key', 'pool_n', 'err']  # fmt: skip
    with open(os.path.join(a.out, 'v2.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, cols, extrasaction='ignore')
        w.writeheader()
        for i, r in enumerate(rows):
            o = dict(rel=r['rel'], role_v2=r['role_v2'], stratum=r['stratum'], err='')
            if i not in byi:
                o['err'] = r1[i]['err']
            else:
                o.update(byi[i])
                k = keyi[i]['key']
                o.update(pool_key='|'.join(map(str, k)), pool_n=g[k][2])
                if r['role_v2'] == 'base':
                    o['r2post_v2_rank'] = pct_rank_in(refv.get(r['stratum'], []), byi[i]['r2post_v2'])
            w.writerow(o)
    try:
        os.rmdir(bdir)
    except OSError:
        pass
    print('wrote v2.csv', len(rows), 'rows')


# ---------------------------------------------------------------- stage subject
def stage_subject(a):
    os.environ.setdefault('MAGPIE_DET_MODE', 'fast')
    from field import cr3, subject
    from PIL import Image

    if not subject.available():
        sys.exit('subject detector not available')
    sel, _ = load_base(a.out)
    res = {}
    for n, r in enumerate(sel):
        path = raw_path(r)
        box = box_of(r)
        _, jpg = cr3.read_cr3(path)
        W, H = Image.open(io.BytesIO(jpg)).size
        s = subject.find_subject(jpg, box, None, W, H)
        o = dict(found=s is not None, W=W, H=H)
        if s is not None:
            sb = [int(v) for v in s['box']]
            ix = max(0, min(box[2], sb[2]) - max(box[0], sb[0])) * max(0, min(box[3], sb[3]) - max(box[1], sb[1]))
            cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
            o.update(
                box=sb,
                conf=round(float(s['conf']), 3),
                cls=COCO.get(s['cls'], 'subject') if s['cls'] is not None else 'subject',
                cov=round(ix / max(1, (box[2] - box[0]) * (box[3] - box[1])), 4),
                centre_in=bool(sb[0] <= cx <= sb[2] and sb[1] <= cy <= sb[3]),
            )
        res[r['rel']] = o
        if n % 40 == 0:
            print('subject', n, flush=True)
    json.dump(dict(model=subject.version(), frames=res), open(os.path.join(a.out, 'subject.json'), 'w'))
    print('subjects found', sum(1 for v in res.values() if v['found']), 'of', len(res))


# ---------------------------------------------------------------- stage crops
def srgb_enc(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)


def srgb_dec(x):
    return np.where(x <= 0.04045, x / 12.92, np.power((x + 0.055) / 1.055, 2.4))


def lin_luma(rgb):
    return 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]


def raw_rgb(path, R, target_mean):
    """uint8 RGB crop of the RAW over the JPEG-pixel region R: white balance, Malvar-He-Cutler demosaic (field/rawcrop),
    camera RGB to linear sRGB with the file's matrix, one scalar exposure gain so the mean linear luma equals
    target_mean (the JPEG crop's), sRGB encode. No sharpening, no denoising, no tone curve."""
    from field import rawcrop as rc

    m0 = rc._measure(rc._frame(path))
    cl, ct, cw, chh = m0['crop']
    x0, y0, x1, y1 = R
    P = rc.PAD
    sx0, sy0, sx1, sy1 = x0 + cl - P, y0 + ct - P, x1 + cl + P, y1 + ct + P
    f, win = rc._window(path, sx0, sy0, sx1, sy1)
    meta = rc._measure(f)
    ys, xs = np.arange(sy0, sy1) % 2, np.arange(sx0, sx1) % 2
    cfa = meta['ph'][ys[:, None], xs[None, :]]
    m = win.astype(np.float32)
    black = meta['black'][:3][cfa]
    gain = meta['wb'][cfa] / (meta['white'] - meta['black'].mean())
    m = np.maximum(m - black, 0) * gain
    r, g, b = rc._demosaic(m, cfa)
    lin = np.stack([r, g, b], -1) @ np.asarray(meta['rgb_cam'], np.float32).T
    lin = np.clip(lin, 0, None)
    k = target_mean / max(float(lin_luma(lin).mean()), 1e-6)
    return np.rint(255 * srgb_enc(lin * k)).astype(np.uint8)


def jpeg_pixels(path):
    from field import cr3
    from PIL import Image

    _, jpg = cr3.read_cr3(path)
    return Image.open(io.BytesIO(jpg)).convert('RGB')


def crop_pair(path, R, outbase):
    """save the JPEG crop and the RAW crop of region R as <outbase>_j.png and <outbase>_r.png"""
    from PIL import Image

    im = jpeg_pixels(path)
    jc = np.asarray(im.crop(R))
    target = float(lin_luma(srgb_dec(jc / 255.0)).mean())
    Image.fromarray(jc).save(outbase + '_j.png', optimize=False, compress_level=3)
    Image.fromarray(raw_rgb(path, R, target)).save(outbase + '_r.png', compress_level=3)
    return im.size


def crop_job(job):
    from PIL import Image
    from field import rawcrop

    idx, path, box, subj, neigh, out = job
    P = rawcrop.PAD
    meta = dict(idx=idx, err='')
    try:
        info = rawcrop._measure(rawcrop._frame(path))
        cw, chh = info['crop'][2], info['crop'][3]
        clear_decoders()
        bw, bh = box[2] - box[0], box[3] - box[1]
        m = max(MARGIN_MIN, int(MARGIN_FRAC * max(bw, bh)))
        R = (max(P, box[0] - m), max(P, box[1] - m), min(cw - P, box[2] + m), min(chh - P, box[3] + m))
        W, H = crop_pair(path, R, os.path.join(out, 'crops', f'{idx}'))
        clear_decoders()
        meta.update(region=list(R), size=[R[2] - R[0], R[3] - R[1]], jpeg_size=[W, H])
        # context crop: union of AF and subject box, at least CTX_MIN_FACTOR AF boxes wide / high, plus 10 %
        u = list(box)
        if subj:
            u = [min(u[0], subj[0]), min(u[1], subj[1]), max(u[2], subj[2]), max(u[3], subj[3])]
        uw, uh = (u[2] - u[0]) * 1.2, (u[3] - u[1]) * 1.2
        cw_, ch_ = max(uw, CTX_MIN_FACTOR * bw), max(uh, CTX_MIN_FACTOR * bh)
        ux, uy = (u[0] + u[2]) / 2, (u[1] + u[3]) / 2
        C = [int(max(0, ux - cw_ / 2)), int(max(0, uy - ch_ / 2)), int(min(W, ux + cw_ / 2)), int(min(H, uy + ch_ / 2))]
        im = jpeg_pixels(path)
        c = im.crop(C)
        sc = min(1.0, CTX_LONG / max(c.size))
        if sc < 1.0:
            c = c.resize((max(1, round(c.size[0] * sc)), max(1, round(c.size[1] * sc))), Image.LANCZOS)
        c.save(os.path.join(out, 'crops', f'{idx}_c.jpg'), quality=90)
        meta['ctx'] = dict(region=C, scale=c.size[0] / (C[2] - C[0]), size=list(c.size))
        nb = []
        for off, npath, nfile in neigh:
            tag = ('m' if off < 0 else 'p') + str(abs(off))
            try:
                crop_pair(npath, R, os.path.join(out, 'crops', f'n{idx}_{tag}'))
                nb.append(dict(off=off, file=nfile, tag=tag))
            except Exception as e:
                nb.append(dict(off=off, file=nfile, tag=tag, err=f'{type(e).__name__}: {e}'))
            clear_decoders()
        meta['neighbours'] = nb
    except Exception as e:
        meta['err'] = f'{type(e).__name__}: {e}'
        clear_decoders()
    return meta


def file_num(name):
    m = re.search(r'(\d+)', name)
    return int(m.group(1)) if m else 0


def neighbours(r, frames_by_burst):
    """up to two frames before and two after in the burst (frames.csv rows of the same folder and burst, sorted by
    file number): [(offset, path, file)]"""
    rows = frames_by_burst[(r['folder'], r['burst'])]
    k = next(i for i, x in enumerate(rows) if x['rel'] == r['rel'])
    out = []
    for off in (-2, -1, 1, 2):
        if 0 <= k + off < len(rows):
            x = rows[k + off]
            out.append((off, raw_path(x), x['file']))
    return out


def stage_crops(a):
    sel, frames = load_base(a.out)
    sub = json.load(open(os.path.join(a.out, 'subject.json')))['frames']
    fb = {}
    for r in frames:
        fb.setdefault((r['folder'], r['burst']), []).append(r)
    for v in fb.values():
        v.sort(key=lambda x: file_num(x['file']))
    os.makedirs(os.path.join(a.out, 'crops'), exist_ok=True)
    jobs = []
    for i, r in enumerate(sel):
        s = sub[r['rel']]
        jobs.append((i, raw_path(r), box_of(r), s.get('box'), neighbours(r, fb), a.out))
    t0 = time.time()
    with Pool(a.jobs, initializer=init_worker) as P:
        res = []
        for n, m in enumerate(P.imap(crop_job, jobs, chunksize=2)):
            res.append(m)
            if n % 30 == 0:
                print('crops', n, '%.0f s' % (time.time() - t0), flush=True)
    json.dump(res, open(os.path.join(a.out, 'crops_meta.json'), 'w'))
    print('errors', [(m['idx'], m['err']) for m in res if m['err']])


# ---------------------------------------------------------------- stage items
def stage_items(a):
    import readings as RD

    sel, frames = load_base(a.out)
    v2 = {r['rel']: r for r in read_csv(os.path.join(a.out, 'v2.csv')) if r['role_v2'] == 'base'}
    sub = json.load(open(os.path.join(a.out, 'subject.json')))['frames']
    cm = {m['idx']: m for m in json.load(open(os.path.join(a.out, 'crops_meta.json')))}
    # order: shuffled with a fixed seed inside each direction, directions interleaved by fractional position
    rng = np.random.default_rng(SEED)
    dirs = {}
    for i, r in enumerate(sel):
        dirs.setdefault(r['direction'], []).append(i)
    key = np.zeros(len(sel))
    for d, ids in dirs.items():
        ids = [ids[j] for j in rng.permutation(len(ids))]
        for j, i in enumerate(ids):
            key[i] = (j + rng.uniform(0.15, 0.85)) / len(ids)
    order = [int(i) for i in np.argsort(key, kind='stable')]
    items, maxd1, maxd2 = [], 0.0, 0.0
    for pos, i in enumerate(order):
        r = sel[i]
        f = dict(fa_p=fnum(r['lib_p']), es=fnum(r['es']), fa_tile75=fnum(r['fa_tile75']), fa_hf=fnum(r['fa_hf']),
                 fa_ob=fnum(r['fa_ob']), fa_sn=fnum(r['fa_sn']), lum_r2post=fnum(r['lum_r2post']),
                 lum_z2_log10=fnum(r['lum_z2_log10']))  # fmt: skip
        tot1, rows1 = RD.j5(f)
        tot2, L, rows2 = RD.v1(f)
        maxd1 = max(maxd1, abs(tot1 - fnum(r['j5_logit'])))
        maxd2 = max(maxd2, abs(tot2 - fnum(r['raw_proxy'])))
        info2 = RD.v1_info(fnum(r['noise_sigma']), fnum(r['noise_pred']), fnum(r['raw_sigma_ratio']), fnum(r['z_B2']), fnum(r['z_REF']), f['fa_sn'], L)  # fmt: skip
        v = v2[r['rel']]
        rk3 = fnum(v['r2post_v2_rank'])
        s = sub[r['rel']]
        yolo = dict(found=s['found'])
        if s['found']:
            yolo.update(box=s['box'], conf=s['conf'], cls=s['cls'], cov=s['cov'], centre_in=s['centre_in'])
        items.append(dict(
            pos=pos, rel=r['rel'], folder=r['folder'], file=r['file'], burst=r['burst'], iso=int(float(r['iso'])),
            isoband=r['isoband'], stratum=r['stratum'], box_w=int(float(r['box_w'])), af=list(box_of(r)), yolo=yolo,
            crop=cm[i],
            readings=[
                RD.reading('JPEG', fnum(r['rank_jpeg']), fnum(r['j5_logit']), rows1, [], p=fnum(r['j5_p'])),
                RD.reading('RAW v1', fnum(r['rank_raw']), fnum(r['raw_proxy']), rows2, info2),
                RD.reading('RAW v2', rk3, fnum(v['r2post_v2']), [], RD.v2_info(v), state=v['state']),
            ],
        ))  # fmt: skip
    dirmap = {sel[i]['rel']: sel[i]['direction'] for i in range(len(sel))}
    json.dump(RD.clean(items), open(os.path.join(a.out, 'items.json'), 'w'))
    json.dump(dirmap, open(os.path.join(a.out, '_directions_dev_only.json'), 'w'))  # not served, for the tester
    print('items', len(items), 'max |J5 contributions - j5_logit| %.3g, max |v1 contributions - raw_proxy| %.3g' % (maxd1, maxd2))  # fmt: skip


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=['v2', 'subject', 'crops', 'items'])
    ap.add_argument('--out', default=os.path.join(SCRATCH, 'rawnoise', 'pick'))
    ap.add_argument('--jobs', type=int, default=6)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    globals()['stage_' + a.stage](a)


if __name__ == '__main__':
    main()
