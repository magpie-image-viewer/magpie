# THROWAWAY research code (RAW noise spike, round-5 phone rater, 2026-10-07). Not runtime code. Raw files are read only.
"""Stage `items` of build_rater5.py: the four strata, the shuffle and the crops of the round-5 blind rater.

Reads the scratch work folder written by the earlier stages (cand.csv, readings.csv, af/frames.csv) and writes items.json
(blind: position, scale and size only), img/<n>_c.jpg (the 100 % crop of the AF box), img/<n>_w.jpg (the whole frame with
the box outline) and the hidden strata.csv.
"""

import csv
import io
import json
import os
import time
from multiprocessing import get_context

import numpy as np

import build_rater5 as B

READ_IDS = ('v1', 'v2', 'n1', 'n4', 'e1')  # the five RAW readings compared with the user's grades
N_RUN_BURSTS = (4, 5, 4)  # bursts per zone-SNR tertile in stratum 1 (13 bursts, up to 5 frames each)
N_DIS = 60  # stratum 2: RAW disagreement
N_MID = 40  # stratum 3: Fusion p between MID_LO and MID_HI
N_ANCHOR = (5, 5, 4, 4)  # stratum 4: anchors per grade of GRADES
MID_LO, MID_HI = 0.14, 0.78  # the middle band of mg_p
MAX_PER_BURST = 5  # frames per burst outside stratum 1
CROP_W, CROP_H = (
    1300,
    2100,
)  # crop size in image pixels: more than a phone screen at 1:1 in device pixels, the page clips the centre
BOX_FIT_W, BOX_FIT_H = 1200, 1900  # a box larger than this is shrunk to fit
CTX_W = 480  # whole-frame view width
EDGE_HI, FLAT_LO = (
    1000,
    100,
)  # content class by the number of kept edge points: edge >= EDGE_HI, flat < FLAT_LO or no e1
SHUFFLE_SEED = 20261011
CLASSES = ('edge', 'texture', 'flat')


def content_class(o):
    """edge / texture / flat from the kept Edge Width points of the AF box"""
    n = o['e2_nkept']
    if not np.isfinite(o['e1']) or n < FLAT_LO:
        return 'flat'
    return 'edge' if n >= EDGE_HI else 'texture'


def pct_rank(x, ref):
    """percentile rank (ties averaged) of x among the values ref, 0..1"""
    ref = np.asarray(ref, float)
    lo, hi = (ref < x).sum(), (ref <= x).sum()
    return float((lo + hi - 1) / 2.0 / max(1, len(ref) - 1))


def num(v):
    return float(v) if v not in (None, '') else float('nan')


def pool_table(out):
    """candidates joined with their readings and orientation, unreadable frames dropped.
    -> (list of dicts, tertile cuts): floats for the readings, 'snr', 'tert' (0..2, of the zone SNR of the run frames),
    'rk_<reading>' within-ISO-band percentile ranks, 'spread' (max - min of the ranks), 'content'"""
    import pandas as pd

    work = os.path.join(out, 'work')
    cand = B.read_csv(os.path.join(work, 'cand.csv'))
    rd = {int(r['idx']): r for r in B.read_csv(os.path.join(work, 'readings.csv'))}
    fr = pd.read_csv(os.path.join(work, 'af', 'frames.csv'), low_memory=False)
    ori = {(r['dir'], r['file']): r['Orientation'] for _, r in fr.iterrows()}
    rows = []
    for i, c in enumerate(cand):
        r = rd.get(i)
        if r is None or r['err']:
            continue
        o = dict(c, cid=i)
        for k in READ_IDS + ('snr', 'e2_nkept'):
            o[k] = num(r[k])
        for k in ('mg_p', 'fa_p'):
            o[k] = num(c[k])
        o['orientation'] = ori.get((c['dir'], c['file']), '')
        o['iso'] = float(c['iso'])
        if np.isfinite(o['snr']):
            rows.append(o)
    cut = np.percentile([o['snr'] for o in rows if o['role'] == 'run'], [100 / 3, 200 / 3])
    for o in rows:
        o['tert'] = int(o['snr'] > cut[0]) + int(o['snr'] > cut[1])
    for b in B.BANDS:  # within-ISO-band percentile ranks of the five readings and their spread
        sub = [o for o in rows if o['band'] == b]
        for k in READ_IDS:
            ref = [o[k] for o in sub if np.isfinite(o[k])]
            for o in sub:
                o['rk_' + k] = pct_rank(o[k], ref) if np.isfinite(o[k]) and len(ref) > 2 else float('nan')
    for o in rows:
        rk = [o['rk_' + k] for k in READ_IDS if np.isfinite(o['rk_' + k])]
        o['spread'] = max(rk) - min(rk) if len(rk) >= 4 else float('nan')
        o['content'] = content_class(o)
    return rows, cut


def pick_balanced(rows, n, rng, key=None, used=None):
    """n rows spread evenly over the zone-SNR tertiles, each tertile filled round robin over the content classes; inside a
    class the highest 'key' first (a random order when key is None); at most MAX_PER_BURST frames per burst in 'used'"""
    used = used if used is not None else {}
    out = []
    quota = {t: n // 3 + (1 if t < n % 3 else 0) for t in range(3)}
    for t in range(3):
        pool = [o for o in rows if o['tert'] == t]
        pool = [pool[j] for j in rng.permutation(len(pool))]
        if key:
            pool.sort(key=lambda o: -o[key])
        cls = {c: [o for o in pool if o['content'] == c] for c in CLASSES}
        got, k = [], 0
        while len(got) < quota[t] and any(cls.values()):
            c = CLASSES[k % 3]
            k += 1
            while cls[c]:
                o = cls[c].pop(0)
                if used.get(o['bid'], 0) < MAX_PER_BURST:
                    used[o['bid']] = used.get(o['bid'], 0) + 1
                    got.append(o)
                    break
        out += got
    return out


def choose_items(rows, rng):
    """the four strata -> list of (row, stratum)"""
    taken, chosen = {}, []
    # ---- 1: burst runs, bursts spread over the tertiles of their median zone SNR and over the ISO bands
    runs = {}
    for o in rows:
        if o['role'] == 'run':
            runs.setdefault(o['tag'], []).append(o)
    runs = {t: v for t, v in runs.items() if len(v) >= 4}
    for v in runs.values():
        v.sort(key=lambda o: (o['datetime'], o['file']))
    med = {t: float(np.median([o['snr'] for o in v])) for t, v in runs.items()}
    cut = np.percentile(list(med.values()), [100 / 3, 200 / 3])
    s1 = set()
    for tt, nb in enumerate(N_RUN_BURSTS):
        tags = [t for t in sorted(runs) if int(med[t] > cut[0]) + int(med[t] > cut[1]) == tt]
        tags = [tags[j] for j in rng.permutation(len(tags))]
        tags.sort(key=lambda t: -len(runs[t]))  # five-frame runs first (stable: the shuffled order breaks ties)
        byband = {b: [t for t in tags if runs[t][0]['band'] == b] for b in B.BANDS}
        got, k = [], 0
        while len(got) < nb and any(byband.values()):
            b = B.BANDS[k % 3]
            k += 1
            if byband[b]:
                got.append(byband[b].pop(0))
        for t in got:
            s1.add(t)
            for o in runs[t]:
                chosen.append((o, 'burst'))
                taken[o['bid']] = taken.get(o['bid'], 0) + 1
    other = [o for o in rows if o['role'] == 'run' and o['tag'] not in s1]
    # ---- 2: RAW disagreement (the frames whose five readings disagree most)
    dis = pick_balanced([o for o in other if np.isfinite(o['spread'])], N_DIS, rng, key='spread', used=taken)
    chosen += [(o, 'disagree') for o in dis]
    in2 = {o['cid'] for o in dis}
    # ---- 3: the middle of Fusion p
    mid = [o for o in other if MID_LO <= o['mg_p'] <= MID_HI and o['cid'] not in in2]
    chosen += [(o, 'middle') for o in pick_balanced(mid, N_MID, rng, used=taken)]
    # ---- 4: anchors, already graded frames shown blind again
    anc = [o for o in rows if o['role'] == 'anchor']
    for g, n in zip(B.GRADES, N_ANCHOR):
        pool = [o for o in anc if o['grade'] == g]
        pool = [pool[j] for j in rng.permutation(len(pool))]
        chosen += [(o, 'anchor') for o in pool[:n]]
    return chosen


def shuffle_items(chosen, rng):
    """seeded shuffle with no two frames of one burst next to each other"""
    order = [chosen[j] for j in rng.permutation(len(chosen))]
    n = len(order)

    def clash(i):
        return i + 1 < n and order[i][0]['bid'] == order[i + 1][0]['bid']

    for _ in range(50 * n):
        bad = [i for i in range(n - 1) if clash(i)]
        if not bad:
            break
        i = bad[int(rng.integers(len(bad)))] + 1
        j = int(rng.integers(n))
        order[i], order[j] = order[j], order[i]
    assert not any(clash(i) for i in range(n - 1)), 'shuffle left adjacent frames of one burst'
    return order


def crop_job(job):
    """(n, path, box, orientation, img folder) -> dict(n, scale, size) after writing <n>_c.jpg and <n>_w.jpg"""
    from PIL import Image, ImageDraw

    from field import cr3

    n, path, box, ori, img = job
    _, jpg = cr3.read_cr3(path)
    im = Image.open(io.BytesIO(jpg)).convert('RGB')
    W, H = im.size
    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0
    # the window is made in the stored orientation and turned afterwards, so a rotated frame gets the sides swapped
    turned = 'Rotate' in ori and '180' not in ori
    cw, ch = (CROP_H, CROP_W) if turned else (CROP_W, CROP_H)
    fw, fh = (BOX_FIT_H, BOX_FIT_W) if turned else (BOX_FIT_W, BOX_FIT_H)
    s = min(1.0, fw / bw, fh / bh)
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    sw, sh = cw / s, ch / s  # source window
    sx0, sy0 = int(round(cx - sw / 2)), int(round(cy - sh / 2))
    win = (max(0, sx0), max(0, sy0), min(W, int(sx0 + sw)), min(H, int(sy0 + sh)))
    part = im.crop(win)
    if s < 1.0:
        part = part.resize((max(1, round(part.width * s)), max(1, round(part.height * s))), Image.LANCZOS)
    canvas = Image.new('RGB', (cw, ch), (0, 0, 0))  # black padding keeps the box at the centre near the frame edge
    canvas.paste(part, (round((win[0] - sx0) * s), round((win[1] - sy0) * s)))
    ctx = im.resize((CTX_W, round(CTX_W * H / W)), Image.LANCZOS)
    k = CTX_W / W
    ImageDraw.Draw(ctx).rectangle([x0 * k, y0 * k, x1 * k, y1 * k], outline=(255, 212, 0), width=2)
    rot = {'Rotate 270 CW': Image.ROTATE_90, 'Rotate 90 CW': Image.ROTATE_270, 'Rotate 180': Image.ROTATE_180}.get(ori)
    if rot is not None:
        canvas, ctx = canvas.transpose(rot), ctx.transpose(rot)
    canvas.save(os.path.join(img, f'{n}_c.jpg'), quality=90)
    ctx.save(os.path.join(img, f'{n}_w.jpg'), quality=85)
    return dict(n=n, scale=s, size=list(canvas.size))


def fmt(v, d=5):
    return ('%.*f' % (d, v)) if np.isfinite(v) else ''


def run(a):
    """strata, shuffle, crops -> items.json (blind), img/, strata.csv"""
    rng = np.random.default_rng(B.SEED)
    rows, cut = pool_table(a.out)
    print('pool', len(rows), 'zone-SNR tertile cuts (run frames)', np.round(cut, 2))
    order = shuffle_items(choose_items(rows, rng), np.random.default_rng(SHUFFLE_SEED))
    img = os.path.join(a.out, 'img')
    os.makedirs(img, exist_ok=True)
    jobs = [
        (n, o['path'], tuple(int(v) for v in o['af_boxes'].split(',')), o['orientation'], img)
        for n, (o, _) in enumerate(order)
    ]
    t0 = time.time()
    with get_context('spawn').Pool(min(a.jobs, 8)) as P:
        res = {r['n']: r for r in P.imap_unordered(crop_job, jobs, chunksize=2)}
    print('crops %.0f s' % (time.time() - t0))
    ids = ['i%03d' % o['cid'] for o, _ in order]
    items = [dict(idx=n, id=ids[n], scale=round(res[n]['scale'], 4), size=res[n]['size']) for n in range(len(order))]
    json.dump(dict(items=items), open(os.path.join(a.out, 'items.json'), 'w'))
    cols = ['idx', 'id', 'stratum', 'path', 'burst', 'run_tag', 'iso', 'band', 'zone_snr', 'tertile', *READ_IDS, 'mg_p', 'fa_p',
            'spread', 'content', 'anchor_grade', 'box', 'scale', 'orientation', 'file', 'datetime']  # fmt: skip
    with open(os.path.join(a.out, 'strata.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(cols)
        for n, (o, st) in enumerate(order):
            w.writerow([n, ids[n], st, o['orig'], o['bid'], o['tag'] if st == 'burst' else '', int(o['iso']), o['band'],
                        fmt(o['snr'], 3), o['tert'], *(fmt(o[k]) for k in READ_IDS), fmt(o['mg_p'], 4), fmt(o['fa_p'], 4),
                        fmt(o['spread'], 3), o['content'], o['grade'], o['af_boxes'], '%.4f' % res[n]['scale'], o['orientation'],
                        o['file'], o['datetime']])  # fmt: skip
    print('items', len(order))
    for st in ('burst', 'disagree', 'middle', 'anchor'):
        sel = [o for o, s in order if s == st]
        print('%-9s %3d  tertiles %s  bands %s  content %s' % (st, len(sel), [sum(1 for o in sel if o['tert'] == t) for t in range(3)],
              [sum(1 for o in sel if o['band'] == b) for b in B.BANDS],
              {c: sum(1 for o in sel if o['content'] == c) for c in CLASSES}))  # fmt: skip
    print('tertiles overall', [sum(1 for o, _ in order if o['tert'] == t) for t in range(3)])
