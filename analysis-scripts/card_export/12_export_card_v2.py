# THROWAWAY export code (sets C and P training export v2, 2026-10-17). Not runtime. numpy only (+ field.pairs / rawcrop through the repo).
"""Build the v2 training package from the human Pair Rating picks of set C (card focus stacks, rerated in the 6-answer gap
mode, five bursts excluded by the owner) and set P (AF-pulse bursts, rated in the gap mode, seven bursts excluded), in the
format of the v1 export (11_export_card.py), with 12-frame series (a shorter burst is padded with `ok` = 0 frames).

Inputs, all SCRATCH COPIES (never the live state dirs): per set a picks.csv copy, the stored-parts copy (pair_parts.json of
the state dir) and the *-ssd pair-set json. Usage: python 12_export_card_v2.py <out dir> --set C <picks> <parts> <json> --set P
<picks> <parts> <json> [--jobs 8] [--no-planes]. Needs the environment of agent-env.sh and the SSD mounted (read only).
Replay rules (the ones of field/pairs.py Manager._replay): the rows of a burst before its LAST `rerate` row are superseded
(judgements and undos); after it an `undo` takes back the last live judgement of the burst, the last verdict of an unordered
pair wins; a `review` row (pick = review, mode = review) is no judgement, it goes to review.csv. A judgement row whose crop
differs from the burst's rated crop (the crop of its last live row) is dropped and counted.
Per burst field.pairs.prepare() runs with the viewer's stored parts (the viewer's own path), so crop, registration and the
rendered pictures are the viewer's; the registration is compared with the `reg` column of the live picks rows. The planes are
cut at the registered position: window origin = rated crop (x, y) + 2 * reg (reg = (dy, dx) half sensor px), less MARGIN.
pairs.csv columns: series, a, b (0-11 frame, 12-17 synthetic blur anchor of the series ladder), label (1 = a sharper, 0 = b
sharper, 0.5 = tie), weight, top, n_votes, conflict, iso, mode (classic | gapbl), kind (frame | anchor), role (range | sharp |
empty), set (C | P).
"""

import argparse
import csv
import json
import os
import sys
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)

SIDE = 480  # rated square, sensor px
MARGIN = 32  # extra sensor px around the square in the plane export (context for the net)
NF = 12  # frames per series (shorter bursts are padded)
NA = 6  # anchors per series
FLIP = {'a': 'b', 'b': 'a', 't': 't'}
EXCLUDED = {  # burst numbers the owner excluded (handoff note, sections 2.1 and 2.1b)
    'C': {557, 558, 560, 576, 586},
    'P': {61, 145, 435, 436, 36, 495, 3049},
}


def work(t):
    """prepare one burst the way the viewer did (its stored parts) and cut its planes. t: dict(key, paths, ref, crop, planes,
    cands). Returns a dict of arrays padded to NF frames (+ NA anchors) or a string on failure"""
    try:
        from field import pairs, rawcrop, rawedge

        b = pairs.Burst(t['key'], t['key'], t['paths'])
        pairs.prepare(b, t['ref'], lambda p: {k: (tuple(v) if v else None) for k, v in t['cands'][p].items()})
        n = len(t['paths'])
        got = [int(x) for x in b.crop.split(',')]
        pix = np.zeros((NF + NA, SIDE, SIDE, 3), np.uint8)
        noise = np.zeros((NF + NA, 2), float)
        ok = np.zeros(NF, np.uint8)
        reg = np.zeros((NF, 2), int)
        for k in range(n):
            if b.pix[k] is not None:
                pix[k] = b.pix[k]
            noise[k] = b.noise[k]
            ok[k] = int(b.ok[k])
            reg[k] = b.reg[k]
        for i in range(NA):
            pix[NF + i] = b.pix[n + i]
            noise[NF + i] = b.noise[n + i]
        out = dict(
            crop=got,
            pix=pix,
            ok=ok,
            noise=noise,
            reg=reg,
            ladder=[float(d) for d in b.ladder],
            base=int(b.ref),
            ref_used=int(b.ref),
            gate_how=b.gate_how,
            part=b.part,
            n=n,
        )
        if t['planes']:
            g1 = g2 = None
            for k in range(n):
                if not b.ok[k]:
                    continue
                inf = rawcrop.info(t['paths'][k])
                x0 = (got[0] + 2 * int(b.reg[k][1])) & ~1
                y0 = (got[1] + 2 * int(b.reg[k][0])) & ~1
                wx, wy, S = x0 - MARGIN, y0 - MARGIN, SIDE + 2 * MARGIN
                win = rawcrop.sensor(t['paths'][k], wx, wy, wx + S, wy + S)
                pl, _off = rawedge.planes_of(win, inf['ph'], (wx, wy), inf['black'])
                if g1 is None:
                    g1 = np.zeros((NF,) + pl['G1'].shape, np.uint16)
                    g2 = np.zeros((NF,) + pl['G1'].shape, np.uint16)
                g1[k] = np.clip(np.rint(pl['G1']), 0, 65535).astype(np.uint16)
                g2[k] = np.clip(np.rint(pl['G2']), 0, 65535).astype(np.uint16)
            out['g1'], out['g2'] = g1, g2
        return out
    except Exception as e:  # noqa: BLE001
        import traceback

        return f'{type(e).__name__}: {e}\n{traceback.format_exc()[-600:]}'


def cands_of(stored, b):
    """path -> parts dict of the frames of burst b from the stored parts (key path|size|mtime|pp1|1). The rating ran on the card
    (another mount point than the SSD copy), so a frame is found by its real key first, else by file name + size; {} when one
    is missing"""
    byname = {}
    for k, v in stored.items():
        pth, size = k.split('|')[:2]
        byname[(os.path.basename(pth), int(size))] = v
    out = {}
    for x in b['frames']:
        st = os.stat(x['path'])
        k = f'{os.path.realpath(x["path"])}|{st.st_size}|{int(st.st_mtime)}|pp1|1'
        v = stored.get(k) or byname.get((os.path.basename(x['path']), st.st_size))
        if v is None:
            return {}
        out[x['path']] = v
    return out


def item_index(name, names, ladder):
    """'R52_9656.CR3' gives its index in names; 'anchor:4.2' gives NF + the ladder index; None when unknown"""
    if name.startswith('anchor:'):
        d = float(name[7:])
        for i, x in enumerate(ladder):
            if abs(x - d) < 1e-6:
                return NF + i
        return None
    return names.index(name) if name in names else None


def replay(rows, key):
    """the live rows of one burst: (judgements, reviews, stats). rows: all csv rows (file order). Rows before the burst's last
    `rerate` are dropped; an undo pops the last live judgement; review rows after the last rerate are returned apart"""
    last_re = max((n for n, r in enumerate(rows) if r['burst'] == key and r['pick'] == 'rerate'), default=-1)
    live, reviews = [], []
    st = dict(superseded=0, undo=0, undo_empty=0)
    for n, r in enumerate(rows):
        if r['burst'] != key or r['pick'] in ('unratable', 'ratable', 'motion', 'rerate'):
            continue
        if n < last_re:
            st['superseded'] += 1
            continue
        if r['pick'] == 'review':
            reviews.append(r)
        elif r['pick'] == 'undo':
            st['undo'] += 1
            if live:
                live.pop()
            else:
                st['undo_empty'] += 1
        else:
            live.append(r)
    return live, reviews, st


def dedup(live):
    """de-duplicated pair rows of one burst's live judgements (index-resolved dicts with a, b, pick, mode, role, reg)"""
    seen = {}
    for r in live:
        key = (min(r['a'], r['b']), max(r['a'], r['b']))
        v = r['pick'] if r['a'] < r['b'] else FLIP[r['pick']]  # verdict seen from the lower index
        if key in seen:
            d = seen[key]
            d['n'] += 1
            d['conflict'] |= d['_v'] != v
            d.update(a=r['a'], b=r['b'], pick=r['pick'], _v=v, mode=r['mode'], role=r['role'])
        else:
            seen[key] = dict(r, n=1, conflict=False, _v=v)
    out = []
    for d in seen.values():
        d.pop('_v')
        out.append(d)
    return out


README = """# Card focus stacks and AF-pulse bursts, human pair picks (sets C and P, export v2 of 2026-10-17)

What this is: series of up to 12 frames (a focus pull or wiggle of a static scene; set C = the 2026-10-16 card shoot,
RF 70-200 + 2x, 400 mm, ISO 100-25600; set P = field bursts where the AF pulsed, several focal lengths) and the pairs a person
picked as "this one is sharper". Labels are HUMAN picks of the Magpie author, made on 480 px crops of the registered frames,
rated 2026-10-17. No agent label is in this package. It has the format of the high-ISO export (set H) with these
differences: a series has **12 frames, not 30** (a burst of 11 frames is padded to 12 with a frame that is not `ok`); pairs.csv
has the columns `mode`, `kind`, `role`, `set`; `series_map.csv` names the set of each series; reviews are in `review.csv`.
This v2 replaces the v1 export (set C only): the owner redid every set C burst in the 6-answer mode and five bursts were excluded.

## Files

- `pairs.csv`: one row per judged pair after the replay (rows before a burst's last `rerate` row dropped, `undo` applied in
  order, the last verdict of a pair wins). Columns: `series, a, b, label, weight, top, n_votes, conflict, iso, mode, kind, role, set`.
  - `a`, `b`: image index inside the series. 0-11 = frame, 12-17 = synthetic blur anchor (the base frame blurred with a disc;
    the six diameters of the series are `ladder` in `series.json`, ladder index = a - 12). Anchor images are in `crops` only.
  - `label`: 1 = `a` is sharper, 0 = `b` is sharper, 0.5 = tie. `weight`: 1 for a decided pair, 0.5 for a tie.
  - `top`: always 0 (no top-frames round in these sets; kept for the format). `n_votes`, `conflict`: repeats of the pair and
    whether they disagreed.
  - `mode`: `gapbl` = Gap Pairs (pairs chosen by Band Ladder), `classic` = the rater chose the pairs.
  - `role` (gap rows): `range` = sharpest vs worst, sharpest vs median, median vs worst (coarse order); `sharp` = pairs among the
    sharpest frames (1v2, 2v3, 1v3; fine ranking, the informative rows: weight them up); empty on classic rows. `review` = an extra pair asked after a
    review marked frames out of place (a marked frame against a neighbour; a real judgement, kept here). Gap rows were chosen by Band Ladder: a model that
    copies Band Ladder looks better on them than it is; report `range` and `sharp` apart.
  - `kind`: `frame` = both items are frames, `anchor` = one item is a synthetic anchor. `set`: C or P.
- `review.csv`: one row per end-of-burst review of a gap burst (after the burst's last rerate): `series, set, burst_id, time, ok,
  order, flagged`. `order` = frame indices in Band Ladder order, sharpest first (the model's order, shown to the owner);
  `flagged` = frame indices the owner marked out of place; `ok` = 1 the owner accepted the order (an endorsement of Band
  Ladder's order of those frames, NOT an independent ranking), 0 frames flagged (extra pairs follow in pairs.csv), empty = the
  review was skipped. A review shows at most 12 frames, an even sample of the order. These rows are not in pairs.csv.
- `series.json`: per series: `id`, `set`, `key`, `iso`, `focal_length_mm`, `scene` (null: not derivable), `names`, `n_frames`
  (real frames; the rest is padding), `ok` (12), `noise_a_b`, `reg_plane_px` ((dy, dx) in plane px = half sensor px, relative
  to the reference frame), `ref`, `base` (the frame the anchors are blurred from), `ladder`, `crop` (x, y, size on the reference
  frame), `rated_size` (480 everywhere).
- `crops/sNN.npz`: `pix` (18, 480, 480, 3) uint8 rendered crops (12 frames, then 6 anchors; a frame that is not `ok` or a pad is
  zeros), `ok` (12), `noise` (18, 2). `planes/sNN.npz`: `g1`, `g2` (12, S, S) uint16 (S = 271), the two green Bayer planes of the
  rated square plus 32 sensor px of margin, cut at the REGISTERED position of each frame (window origin = crop x, y + 2 * reg,
  less the margin), black removed, `g2` sampled half a pixel off `g1` (quincunx), `a`, `b` (12) the frame noise line, `ok` (12).
  This is the real input of the sharpness net. Frames that are not `ok` (and pads) have zero planes.
- `series_map.csv`: series id, set, burst id, ISO, picks key, n_frames. `dropped.txt`: bursts left out and why.

## Split and protocol

- Split by SCENE, never by frame, pair or burst alone (about 11 scenes in set C; b118-b122 are one scene; set P scenes are not
  known). Keep the ISO bands balanced: < 1600, 1600-5000, >= 6400.
- Report pair accuracy per set (C, P), per mode and role, per ISO band, against Band Ladder and the shipped Fusion on the same rows.
- Do not use the noise level or the ISO as a shortcut to the label; keep every comparison inside one series.
- Anchors are synthetic blurs of the base frame; frame-vs-anchor pairs (`kind=anchor`) are a separate group when scoring.
- Do not treat a tie as label 0.5 in a hard cross-entropy; use the weight.

## Loader

See `loader.py` (numpy only):

    import loader
    d = loader.load('.')                # dict: pairs, series, review
    s = d['series'][3]                  # pix (18,480,480,3), g1, g2 (12,S,S), a, b, ok, meta (n_frames: the real frames)

"""

LOADER = '''"""numpy-only loader for the sets C and P package (see README.md).
load(folder) -> {'pairs': list of dicts, 'series': {n: dict}, 'review': list of dicts}. A series has 12 frame slots (0-11;
meta['n_frames'] are real, the others are padding with ok = 0) and 6 anchors (12-17, in crops only)."""

import csv
import json
import os

import numpy as np

NF = 12  # frame slots per series


def load(folder, planes=True):
    pairs = []
    with open(os.path.join(folder, 'pairs.csv'), newline='') as f:
        for r in csv.DictReader(f):
            pairs.append(
                dict(
                    series=int(r['series']), a=int(r['a']), b=int(r['b']), label=float(r['label']),
                    weight=float(r['weight']), top=int(r['top']), n_votes=int(r['n_votes']),
                    conflict=int(r['conflict']), iso=int(r['iso']), mode=r['mode'], kind=r['kind'], role=r['role'],
                    set=r['set'],
                )
            )
    with open(os.path.join(folder, 'review.csv'), newline='') as f:
        review = [
            dict(
                series=int(r['series']), set=r['set'], burst_id=r['burst_id'], time=r['time'], ok=r['ok'],
                order=[int(x) for x in r['order'].split()], flagged=[int(x) for x in r['flagged'].split()],
            )
            for r in csv.DictReader(f)
        ]
    meta = json.load(open(os.path.join(folder, 'series.json')))
    series = {}
    for n in sorted({p['series'] for p in pairs} | {int(k) for k in meta}):
        c = np.load(os.path.join(folder, 'crops', f's{n:02d}.npz'))
        d = dict(meta=meta[str(n)], pix=c['pix'], ok=c['ok'], noise=c['noise'])
        pf = os.path.join(folder, 'planes', f's{n:02d}.npz')
        if planes and os.path.exists(pf):
            z = np.load(pf)
            d.update(g1=z['g1'], g2=z['g2'], a=z['a'], b=z['b'])
        series[n] = d
    return dict(pairs=pairs, series=series, review=review)
'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out')
    ap.add_argument('--set', nargs=4, action='append', metavar=('NAME', 'PICKS', 'PARTS', 'JSON'), required=True)
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--no-planes', action='store_true')
    a = ap.parse_args()
    for d in ('crops', 'planes'):
        os.makedirs(os.path.join(a.out, d), exist_ok=True)
    sel, dropped, rows_of, tasks = [], [], {}, []
    for name, picks, parts, setjson in a.set:
        rows = list(csv.DictReader(open(picks, newline='', encoding='utf-8')))
        stored = json.load(open(parts))
        for i, b in enumerate(json.load(open(setjson))['bursts']):
            key = f'{b["folder"]}/{b["first"]}+{len(b["frames"])}'
            num = int(b['id'].rsplit('-b', 1)[1])
            mine = [r for r in rows if r['burst'] == key]
            live, _rv, _st = replay(rows, key)
            if num in EXCLUDED[name]:
                dropped.append(f'{name} item {i} {b["id"]} {key}: excluded by the owner')
                continue
            if not any(r['pick'] in ('L', 'R', 'T') for r in live):
                dropped.append(f'{name} item {i} {b["id"]} {key}: no live judgement ({len(mine)} rows)')
                continue
            crops = [r['crop'] for r in live if r['crop']]
            crop = tuple(int(v) for v in crops[-1].split(','))
            es = [x.get('es_rel') or 0 for x in b['frames']]
            sel.append((name, i, b, key))
            rows_of[len(sel) - 1] = rows
            tasks.append(
                dict(
                    key=key,
                    paths=[x['path'] for x in b['frames']],
                    ref=int(max(range(len(es)), key=lambda k: es[k])),
                    crop=crop[:2],
                    planes=not a.no_planes,
                    cands=cands_of(stored, b),
                )
            )
    print(
        'series to build',
        len(sel),
        'without stored parts',
        [sel[s][2]['id'] for s, t in enumerate(tasks) if not t['cands']],
    )
    with Pool(a.jobs) as p:
        res = list(p.imap(work, tasks, chunksize=1))
    for s, r in enumerate(res):
        if isinstance(r, str):
            print('FAILED', sel[s][2]['id'], r)
    meta, pair_rows, review_rows, reg_diff, notes = {}, [], [], [], []
    for s, (name, i, b, key) in enumerate(sel):
        r = res[s]
        if isinstance(r, str):
            continue
        rows = rows_of[s]
        names = [os.path.basename(x['path']) for x in b['frames']]
        live, reviews, st = replay(rows, key)
        crop = [int(v) for v in [r for r in live if r['crop']][-1]['crop'].split(',')]
        res_rows, regs, bad_crop, bad_item = [], {}, 0, 0
        for x in live:
            if x['crop'] != ','.join(str(v) for v in crop):
                bad_crop += 1
                continue
            ia, ib = item_index(x['a'], names, r['ladder']), item_index(x['b'], names, r['ladder'])
            if ia is None or ib is None:
                bad_item += 1
                continue
            res_rows.append(
                dict(
                    a=ia,
                    b=ib,
                    pick={'L': 'a', 'R': 'b', 'T': 't'}[x['pick']],
                    mode='gapbl' if x['mode'] == 'gapbl' else 'classic',
                    role=x['note'] if x['note'] in ('range', 'sharp', 'review') else '',
                )
            )
            if x['reg']:
                for idx, v in zip((ia, ib), x['reg'].split('/')):
                    if idx < NF:
                        regs.setdefault(idx, set()).add(tuple(int(q) for q in v.split(',')))
        for k, seen in regs.items():
            if seen != {tuple(int(q) for q in r['reg'][k])}:
                reg_diff.append((s, name, b['id'], k, sorted(seen), [int(q) for q in r['reg'][k]]))
        for d in dedup(res_rows):
            pair_rows.append(dict(d, series=s, set=name, iso=int(b['iso'])))
        for x in reviews:
            order = [item_index(n, names, []) for n in x['a'].split()]
            flagged = [item_index(n, names, []) for n in x['b'].split()]
            review_rows.append(
                dict(
                    series=s,
                    set=name,
                    burst_id=b['id'],
                    time=x['time'],
                    ok=x['note'].replace('ok=', ''),
                    order=' '.join(str(v) for v in order),
                    flagged=' '.join(str(v) for v in flagged),
                )
            )
        notes.append((s, b['id'], st, bad_crop, bad_item))
        meta[str(s)] = dict(
            id=b['id'],
            set=name,
            key=key,
            iso=int(b['iso']),
            focal_length_mm=b.get('fl'),
            scene=None,
            names=names,
            n_frames=len(names),
            ok=[int(v) for v in r['ok']],
            noise_a_b=[[float(q) for q in row] for row in r['noise'][:NF]],
            reg_plane_px=[[int(q) for q in row] for row in r['reg']],
            ref=tasks[s]['ref'],
            base=r['base'],
            ladder=r['ladder'],
            crop=crop,
            rated_size=crop[2],
            crop_check=r['crop'][:2] == crop[:2],
            part=r['part'],
        )
        np.savez_compressed(os.path.join(a.out, 'crops', f's{s:02d}.npz'), pix=r['pix'], ok=r['ok'], noise=r['noise'])
        if 'g1' in r and r['g1'] is not None:
            np.savez_compressed(
                os.path.join(a.out, 'planes', f's{s:02d}.npz'),
                g1=r['g1'],
                g2=r['g2'],
                a=r['noise'][:NF, 0].astype(np.float32),
                b=r['noise'][:NF, 1].astype(np.float32),
                ok=r['ok'],
            )
    print('crop differs from the picks crop:', [m['id'] for m in meta.values() if not m['crop_check']])
    json.dump(meta, open(os.path.join(a.out, 'series.json'), 'w'), indent=1)
    with open(os.path.join(a.out, 'pairs.csv'), 'w') as f:
        f.write('series,a,b,label,weight,top,n_votes,conflict,iso,mode,kind,role,set\n')
        for r in sorted(pair_rows, key=lambda r: (r['series'], r['a'], r['b'])):
            lab = {'a': 1.0, 'b': 0.0, 't': 0.5}[r['pick']]
            kind = 'anchor' if max(r['a'], r['b']) >= NF else 'frame'
            f.write(
                f'{r["series"]},{r["a"]},{r["b"]},{lab},{0.5 if r["pick"] == "t" else 1.0},0,{r["n"]},{int(r["conflict"])},'
                f'{r["iso"]},{r["mode"]},{kind},{r["role"]},{r["set"]}\n'
            )
    with open(os.path.join(a.out, 'review.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, ['series', 'set', 'burst_id', 'time', 'ok', 'order', 'flagged'])
        w.writeheader()
        w.writerows(review_rows)
    with open(os.path.join(a.out, 'series_map.csv'), 'w') as f:
        f.write('series,set,burst_id,iso,key,n_frames\n')
        for s, m in meta.items():
            f.write(f'{int(s):02d},{m["set"]},{m["id"]},{m["iso"]},{m["key"]},{m["n_frames"]}\n')
    with open(os.path.join(a.out, 'dropped.txt'), 'w') as f:
        f.write('\n'.join(dropped) + '\n')
    open(os.path.join(a.out, 'README.md'), 'w').write(README)
    open(os.path.join(a.out, 'loader.py'), 'w').write(LOADER)
    print('dropped', *dropped, sep='\n  ')
    print(f'series {len(meta)} pair rows {len(pair_rows)} review rows {len(review_rows)}')
    print('replay stats (series, id, stats, rows of another crop, unknown item):', *notes, sep='\n  ')
    print(f'reg differences vs live picks: {len(reg_diff)}', *reg_diff[:20], sep='\n  ')
    json.dump(reg_diff, open(os.path.join(a.out, '_reg_check.json'), 'w'), default=list)


if __name__ == '__main__':
    main()
