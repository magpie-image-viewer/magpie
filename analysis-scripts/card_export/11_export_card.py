# THROWAWAY export code (set C training export, 2026-10-17). Not runtime. numpy only (+ field.pairs / rawcrop through the repo).
"""Build a training package from the human Pair Rating picks of the card focus stacks (set C), in the format of the
high-ISO export (10_export_training.py in analysis-scripts/hiiso_rank), with 12-frame series.

Inputs: a SCRATCH COPY of picks.csv (never the live state dir), the pair-set json (card-2026-10-17.json), an output folder.
Per burst the script re-runs field.pairs.prepare() with window = the centre of the rated crop (the crop is read from the
picks), so the rated crop, the registration offsets and the rendered 480 px pictures are the ones the rater saw (up to the
part-based search the viewer used; the script compares its registration with the `reg` column of the picks and reports
the differences). The RAW planes are cut at the registered position of each frame: the plane window origin is the
rated crop's (x, y) plus 2 * reg (reg = (dy, dx) in half sensor px, as prepare() stores it), less MARGIN sensor px.
Output: README.md, loader.py, pairs.csv, series.json, crops/sNN.npz, planes/sNN.npz, series_map.csv, skipped.txt.
pairs.csv rows: series, a, b (0-11 frame, 12-17 synthetic blur anchor of the series ladder), label (1 = a sharper, 0 = b
sharper, 0.5 = tie), weight, top, n_votes, conflict, iso, mode (classic | gapbl), kind (frame | anchor).
Usage: python 11_export_card.py <picks.csv copy> <pair-set json> <out dir> [--jobs 8] [--no-planes]
Needs the environment of agent-env.sh (MAGPIE_RAWS, MAGPIE_CANON_CRXFAST, MAGPIE_SHARPLIB, MAGPIE_MODELS) and the card mounted.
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
NF = 12  # frames per series
FLIP = {'a': 'b', 'b': 'a', 't': 't'}


def work(t):
    """prepare one burst the way the viewer did (window = the rated crop's centre) and cut its planes. t: dict(key, paths,
    ref, crop (x, y), planes). Returns a dict (arrays, registration, noise, ladder) or a string on failure"""
    try:
        from field import pairs, rawcrop, rawedge

        b = pairs.Burst(t['key'], t['key'], t['paths'])
        cx, cy = t['crop']
        if t['cands']:  # the viewer's own path: the stored parts of every frame, no network
            pairs.prepare(b, t['ref'], lambda p: {k: (tuple(v) if v else None) for k, v in t['cands'][p].items()})
        else:  # no stored parts: centre on the rated crop (the part search of moved frames is not reproduced)
            pairs.prepare(b, t['ref'], lambda p: {}, window=(cx + SIDE // 2, cy + SIDE // 2), force=True)
        n = len(t['paths'])
        got = [int(x) for x in b.crop.split(',')]
        out = dict(
            crop=got,
            pix=np.stack([p if p is not None else np.zeros((SIDE, SIDE, 3), np.uint8) for p in b.pix]),
            ok=np.array(b.ok, np.uint8),
            noise=np.array(b.noise, float),
            reg=np.array(b.reg[:n], int),
            ladder=[float(d) for d in b.ladder],
            base=int(b.ref),
            iso=(b.meta or {}).get('iso'),
            gate_how=b.gate_how,
            why_reg=list(b.why_reg),
        )
        if t['planes']:
            g1s, g2s = [], []
            for k in range(n):
                if not b.ok[k]:
                    g1s.append(None)
                    g2s.append(None)
                    continue
                inf = rawcrop.info(t['paths'][k])
                # the registered crop of frame k: the rated crop shifted by 2 * reg (reg is in half sensor px)
                x0 = (got[0] + 2 * int(b.reg[k][1])) & ~1
                y0 = (got[1] + 2 * int(b.reg[k][0])) & ~1
                wx, wy, S = x0 - MARGIN, y0 - MARGIN, SIDE + 2 * MARGIN
                win = rawcrop.sensor(t['paths'][k], wx, wy, wx + S, wy + S)
                pl, _off = rawedge.planes_of(win, inf['ph'], (wx, wy), inf['black'])
                g1s.append(np.clip(np.rint(pl['G1']), 0, 65535).astype(np.uint16))
                g2s.append(np.clip(np.rint(pl['G2']), 0, 65535).astype(np.uint16))
            shp = next(g.shape for g in g1s if g is not None)
            out['g1'] = np.stack([g if g is not None else np.zeros(shp, np.uint16) for g in g1s])
            out['g2'] = np.stack([g if g is not None else np.zeros(shp, np.uint16) for g in g2s])
        return out
    except Exception as e:  # noqa: BLE001
        import traceback

        return f'{type(e).__name__}: {e}\n{traceback.format_exc()[-600:]}'


def cands_of(stored, b):
    """path -> parts dict of the frames of burst b from the stored parts (key path|size|mtime|pp1|1); {} without any"""
    out = {}
    for x in b['frames']:
        st = os.stat(x['path'])
        k = f"{os.path.realpath(x['path'])}|{st.st_size}|{int(st.st_mtime)}|pp1|1"
        if k not in stored:
            return {}
        out[x['path']] = stored[k]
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


def pick_rows(path, key_of, names_of, ladder_of):
    """pair rows of one picks.csv copy: undo takes back the last live judgement of its burst, the last verdict of an
    unordered pair wins. Returns (rows, frame_reg, stats). rows: dict(series, a, b, pick (a|b|t), top, mode, n, conflict);
    frame_reg: series -> frame index -> set of (dy, dx) seen in the `reg` column"""
    live = {}
    reg = {}
    stat = dict(undo=0, marks=0, unknown_burst=0, bad_item=0)
    with open(path, newline='', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            s = key_of.get(r['burst'])
            if s is None:
                stat['unknown_burst'] += 1
                continue
            if r['pick'] in ('unratable', 'ratable', 'motion', 'rerate'):
                stat['marks'] += 1
                continue
            seq = live.setdefault(s, [])
            if r['pick'] == 'undo':
                stat['undo'] += 1
                if seq:
                    seq.pop()
                continue
            ia, ib = item_index(r['a'], names_of[s], ladder_of[s]), item_index(r['b'], names_of[s], ladder_of[s])
            if ia is None or ib is None:
                stat['bad_item'] += 1
                continue
            seq.append(
                dict(
                    series=s,
                    a=ia,
                    b=ib,
                    pick={'L': 'a', 'R': 'b', 'T': 't'}[r['pick']],
                    top=r['note'] == 'top',
                    mode='gapbl' if r.get('mode') == 'gapbl' else 'classic',
                )
            )
            if r['reg']:
                ra, rb = r['reg'].split('/')
                for i, v in ((ia, ra), (ib, rb)):
                    if i < NF:
                        reg.setdefault(s, {}).setdefault(i, set()).add(tuple(int(x) for x in v.split(',')))
    seen = {}
    for s in sorted(live):
        for r in live[s]:
            key = (r['series'], min(r['a'], r['b']), max(r['a'], r['b']))
            v = r['pick'] if r['a'] < r['b'] else FLIP[r['pick']]  # verdict seen from the lower index
            if key in seen:
                d = seen[key]
                d['n'] += 1
                d['conflict'] |= d['_v'] != v
                d.update(a=r['a'], b=r['b'], pick=r['pick'], _v=v, top=d['top'] or r['top'], mode=r['mode'])
            else:
                seen[key] = dict(r, n=1, conflict=False, _v=v)
    rows = []
    for d in seen.values():
        d.pop('_v')
        rows.append(d)
    return rows, reg, stat


README = """# Card focus stacks, human pair picks (set C export of 2026-10-17)

What this is: 43 series of 12 frames each (a focus pull or wiggle of a static scene shot on 2026-10-16, tripod burst, one
lens: RF 70-200 + 2x, 400 mm, mostly f/5.6, ISO 100-25600), and the pairs a person picked as "this one is sharper".
Labels are HUMAN picks of the Magpie author, made on 480 px crops of the registered frames, rated 2026-10-17. No agent label
is in this package. It has the format of the high-ISO export (set H) with these differences: a series has **12 frames, not
30**; pairs.csv has two more columns, `mode` and `kind`; a series is keyed by its position in the pair-set json (see
`series_map.csv`).

## Files

- `pairs.csv`: one row per judged pair after undo and de-duplication (the last verdict of a pair wins).
  Columns: `series, a, b, label, weight, top, n_votes, conflict, iso, mode, kind`.
  - `a`, `b`: image index inside the series. 0-11 = frame, 12-17 = synthetic blur anchor (the base frame of the series blurred
    with a disc; the six diameters of the series are `ladder` in `series.json`, ladder index = a - 12; they are 1.0, 1.5, 2.1,
    3.0, 4.2, 6.0 px below ISO 6400 and 1.5, 2.1, 3.0, 4.2, 6.0, 8.5 px from ISO 6400). Anchor images are in `crops` only
    (18 images); they have no RAW planes.
  - `label`: 1 = `a` is sharper, 0 = `b` is sharper, 0.5 = tie. `weight`: 1 for a decided pair, 0.5 for a tie.
  - `top`: always 0 here (no top-frames round in set C; the column is kept for the format).
  - `n_votes`, `conflict`: how many times the pair was judged and whether the verdicts disagreed.
  - `mode`: `classic` = the rater chose the pairs (classic flow, set C-full), `gapbl` = Gap Pairs, pairs chosen by the largest
    Band Ladder gap, 3 to 6 answers per burst. Gap rows over-sample EASY pairs and were chosen by Band Ladder: weight or
    stratify them, report classic and gapbl separately, never pool them blindly (see the handoff note, section 2.2).
  - `kind`: `frame` = both items are frames, `anchor` = one item is a synthetic anchor.
- `series.json`: per series: `id` (the burst id of the pair set), `key` (the picks key), `iso`, `focal_length_mm`, `lens`,
  `scene` (null: the pair-set json has no scene id), `names` (frame file names R52_nnnn, informational), `ok` (per frame:
  registered and usable), `noise_a_b` (per frame, the noise model var = a * mean + b, plane DN), `reg_plane_px` (per frame
  (dy, dx) in plane px = half sensor px, relative to the reference frame), `ref` (reference frame index: the one the crop was
  placed on), `base` (the frame the anchors are blurred from), `ladder`, `crop` (x, y, size of the rated square, sensor px on the
  reference frame), `rated_size` (480 in every series).
- `crops/sNN.npz`: `pix` (18, 480, 480, 3) uint8 rendered crops (12 frames, then the 6 anchors; a frame that is not `ok` is
  zeros), `ok` (12), `noise` (18, 2). These are the pictures the user looked at; use them to look, not as the net input.
- `planes/sNN.npz`: `g1`, `g2` (12, S, S) uint16 (S = 272 or as stored), the two green Bayer planes of the rated square plus
  32 sensor px of margin on each side (so the central about 240 x 240 plane px are the rated square), cut at the REGISTERED
  position of each frame (window origin = crop x, y + 2 * reg, less the margin), black level removed, `g2` is the second green
  sampled half a pixel off `g1` (quincunx; the net input shifts it onto g1), `a`, `b` (12) the frame noise line, `ok` (12).
  This is the real input of the sharpness net. A frame that is not `ok` has zero planes.
- `series_map.csv`: series id, burst id, ISO, picks key. `skipped.txt`: the bursts of the set that are not in the export.

## Split and protocol

- Split by SCENE (about 11 scenes in set C; bursts b118-b122 are one scene), never by frame, pair or burst alone: use
  leave-one-scene-out or folds of whole scenes. `series.json` carries no scene id (the pair set has none); group the series by
  hand with the handoff note (series s00-s04 are one scene).
- Keep ISO bands balanced between folds: < 1600, 1600-5000, >= 6400.
- Metrics: pairwise accuracy on decided pairs (ties excluded) with a scene-level bootstrap 95 % CI; classic and gapbl rows
  reported separately; best-frame hit1 per series against the Bradley-Terry order of the picks.
- Reference numbers (handoff note, 6 classic bursts): Band Ladder 0.938 [0.893, 0.969], Fusion Score 0.798 [0.731, 0.841].

## What NOT to do

- Do not use the noise level or the ISO as a shortcut to the label; keep every comparison inside one series.
- Do not mix these human picks with agent physical labels in one loss without a column that tells them apart.
- Do not split the 12 frames of one series over train and test.
- Anchors are synthetic blurs of the base frame; do not read an anchor win as a real-lens win.
- Do not treat a tie as label 0.5 in a hard cross-entropy; use the weight.
- Frame-vs-anchor pairs (`kind=anchor`) show how the user maps blur to the ladder; treat them as a separate group when scoring.
- The sharp end is coarse: most stacks have only 1-2 frames under 3 px of blur.

## Loader

See `loader.py` (numpy only). Example:

    import loader
    d = loader.load('.')                # dict: pairs, series
    s = d['series'][3]                  # pix (18,480,480,3), g1, g2 (12,S,S), a, b, ok, meta; pair a,b index pix (0-17) or g1 (0-11)

"""

LOADER = '''"""numpy-only loader for the set C package (see README.md). load(folder) -> {'pairs': list of dicts, 'series': {n: dict}}
A series has 12 frames (indices 0-11) and 6 anchors (12-17, in crops only)."""

import csv
import json
import os

import numpy as np

NF = 12  # frames per series


def load(folder, planes=True):
    pairs = []
    with open(os.path.join(folder, 'pairs.csv'), newline='') as f:
        for r in csv.DictReader(f):
            pairs.append(
                dict(
                    series=int(r['series']), a=int(r['a']), b=int(r['b']), label=float(r['label']),
                    weight=float(r['weight']), top=int(r['top']), n_votes=int(r['n_votes']),
                    conflict=int(r['conflict']), iso=int(r['iso']), mode=r['mode'], kind=r['kind'],
                )
            )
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
    return dict(pairs=pairs, series=series)
'''


def main():
    ap = argparse.ArgumentParser()
    for n in ('picks', 'setjson', 'out'):
        ap.add_argument(n)
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--no-planes', action='store_true')
    ap.add_argument(
        '--parts', default='', help='scratch copy of the state dir pair_parts.json (the viewer stored parts)'
    )
    a = ap.parse_args()
    for d in ('crops', 'planes'):
        os.makedirs(os.path.join(a.out, d), exist_ok=True)
    bursts = json.load(open(a.setjson))['bursts']
    prows = list(csv.DictReader(open(a.picks, newline='', encoding='utf-8')))
    crop_of, unratable = {}, set()
    for r in prows:
        if r['crop']:
            crop_of[r['burst']] = tuple(int(v) for v in r['crop'].split(',')[:2]) + (int(r['crop'].split(',')[2]),)
        if r['pick'] == 'unratable':
            unratable.add(r['burst'])
    sel, skipped = [], []
    for i, b in enumerate(bursts):
        key = f"{b['folder']}/{b['first']}+{len(b['frames'])}"
        if key in crop_of and key not in unratable:
            sel.append((i, b, key))
        else:
            skipped.append((i, b['id'], key, 'unratable' if key in unratable else 'no picks'))
    stored = json.load(open(a.parts)) if a.parts else {}
    tasks, ids = [], []
    for s, (i, b, key) in enumerate(sel):
        es = [x.get('es_rel') or 0 for x in b['frames']]
        tasks.append(
            dict(
                key=key,
                paths=[x['path'] for x in b['frames']],
                ref=int(max(range(len(es)), key=lambda k: es[k])),
                crop=crop_of[key][:2],
                planes=not a.no_planes,
                cands=cands_of(stored, b),
            )
        )
        ids.append(s)
    with Pool(a.jobs) as p:
        res = list(p.imap(work, tasks, chunksize=1))
    bad = [(sel[s][1]['id'], r) for s, r in zip(ids, res) if isinstance(r, str)]
    for bid, r in bad:
        print('FAILED', bid, r)
    key_of = {k: s for s, (_i, _b, k) in enumerate(sel)}
    names_of = {s: [os.path.basename(x['path']) for x in sel[s][1]['frames']] for s in ids}
    ladder_of = {s: res[s]['ladder'] for s in ids if not isinstance(res[s], str)}
    meta = {}
    reg_diff = []
    rows, regs, stat = pick_rows(a.picks, key_of, names_of, ladder_of)
    for s in ids:
        r = res[s]
        if isinstance(r, str):
            continue
        i, b, key = sel[s]
        m = dict(
            id=b['id'],
            key=key,
            iso=int(b['iso']),
            focal_length_mm=b.get('fl'),
            lens='RF 70-200 + 2x (from the shoot note; not read from the file)',
            scene=None,
            names=names_of[s],
            ok=[int(v) for v in r['ok'][:NF]],
            noise_a_b=[[float(x) for x in row] for row in r['noise'][:NF]],
            reg_plane_px=[[int(x) for x in row] for row in r['reg']],
            ref=tasks[s]['ref'],
            base=r['base'],
            ladder=r['ladder'],
            crop=list(crop_of[key]),
            rated_size=crop_of[key][2],
            crop_check=r['crop'][:2] == list(crop_of[key][:2]),
        )
        meta[str(s)] = m
        np.savez_compressed(
            os.path.join(a.out, 'crops', f's{s:02d}.npz'), pix=r['pix'], ok=r['ok'][:NF], noise=r['noise']
        )
        if 'g1' in r:
            np.savez_compressed(
                os.path.join(a.out, 'planes', f's{s:02d}.npz'),
                g1=r['g1'],
                g2=r['g2'],
                a=r['noise'][:NF, 0].astype(np.float32),
                b=r['noise'][:NF, 1].astype(np.float32),
                ok=r['ok'][:NF],
            )
        for k, seen in regs.get(s, {}).items():
            mine = tuple(int(x) for x in r['reg'][k])
            if seen != {mine}:
                reg_diff.append((s, k, sorted(seen), mine))
    print('crop differs from the picks crop:', [m['id'] for m in meta.values() if not m['crop_check']])
    json.dump(meta, open(os.path.join(a.out, 'series.json'), 'w'), indent=1)
    with open(os.path.join(a.out, 'pairs.csv'), 'w') as f:
        f.write('series,a,b,label,weight,top,n_votes,conflict,iso,mode,kind\n')
        for r in sorted(rows, key=lambda r: (r['series'], r['a'], r['b'])):
            lab = {'a': 1.0, 'b': 0.0, 't': 0.5}[r['pick']]
            kind = 'anchor' if max(r['a'], r['b']) >= NF else 'frame'
            f.write(
                f"{r['series']},{r['a']},{r['b']},{lab},{0.5 if r['pick'] == 't' else 1.0},{int(r['top'])},{r['n']},"
                f"{int(r['conflict'])},{meta[str(r['series'])]['iso']},{r['mode']},{kind}\n"
            )
    with open(os.path.join(a.out, 'series_map.csv'), 'w') as f:
        f.write('series,burst_id,iso,key\n')
        for s in ids:
            f.write(f"{s:02d},{sel[s][1]['id']},{sel[s][1]['iso']},{sel[s][2]}\n")
    with open(os.path.join(a.out, 'skipped.txt'), 'w') as f:
        for i, bid, key, why in skipped:
            f.write(f'item {i} {bid} {key}: {why}\n')
    open(os.path.join(a.out, 'README.md'), 'w').write(README)
    open(os.path.join(a.out, 'loader.py'), 'w').write(LOADER)
    print(f'series {len(meta)} rows {len(rows)} stats {stat} skipped {skipped}')
    print(f'reg differences vs picks: {len(reg_diff)}', reg_diff[:10])
    json.dump(
        dict(reg_diff=[(s, k, [list(x) for x in sn], list(mn)) for s, k, sn, mn in reg_diff]),
        open(os.path.join(a.out, '_reg_check.json'), 'w'),
    )


if __name__ == '__main__':
    main()
