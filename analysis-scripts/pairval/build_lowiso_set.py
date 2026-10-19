#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-10-20 (eagle) -- build the low-ISO RAW-path pair set (notes/eagle/2026-10-20-lowiso-pairset.md).

Purpose: a fresh, never-fitted Pair Rating set below ISO 1600 on the camera AF box, to decide whether a RAW-only box input
(Exposure Tone, Exposure Tone + JPEG XL d 2, Exposure Tone + JPEG q 50) can replace the camera JPEG box. The pairs are chosen
where the JPEG box and the candidate arms disagree on the order, plus a random share, and are asked as re-judge items
("ask" pairs, crop pinned on the reference frame's AF box, part 'af'), so that every asked pair is a pre-registered pair.

Steps (each writes into --work, a scratch folder; nothing is written next to a RAW file):
  inventory  read the maker notes of every CR3 under the roots (ISO, time, AF mode and box, lens), group bursts
             (field/burst.group), mark every frame that any existing pair set, picks copy, the N set or the retired 854
             table names (those bursts are not fresh)
  candidates choose the fresh bursts below ISO 1600 with a valid single AF box (field bursts) and the fresh low-ISO card
             sweeps; cut a window of at most WIN frames
  register   per candidate burst: the pair page's own preparation (pairs.prepare, crop pinned on the reference's AF box, part
             'af') gives the crop and every frame's registration; then every arm's box inputs on the registered crops
             (et-score / oj-codecs prototypes: shipped shrink, camera JPEG, Exposure Tone, + JPEG XL d 2, + JPEG q 50)
  select     per burst: the stage-A burst term C of each arm (frozen weights: merged14 for the JPEG box, the 5ar Exposure
             Tone refit for the RAW arms), every frame pair classified as discordant (some arm orders it against the JPEG
             box) or concordant; pairs drawn: discordant first (weighted to cover every arm), plus a random 30 % share
  write      the set file (re-judge items) and a label-free selection table (inclusion probabilities for the reweighted
             estimate)

The order the arms give is machine output (no label); the owner's answers will be the only ground truth.
Prototype research code: it is not imported by the runtime.

usage: build_lowiso_set.py inventory --work DIR
       build_lowiso_set.py candidates --work DIR
       build_lowiso_set.py register --work DIR
       build_lowiso_set.py select --work DIR [--seed N]
       build_lowiso_set.py write --work DIR --out SET.json

A later tranche (pre-registration section 4: "a burst added after this note is a new tranche with the same rules; its draws do
not change the earlier ones") runs the same steps in a work folder of its own with --tranche N and --prior: the frames of
every earlier tranche (its set file and its candidates.json, every candidate window, registered or not) are left out of the
candidates, the new items get ids that do not depend on the burst numbering (adding files renumbers bursts), select may cap
the field items at --max-items by a seeded draw over the registered items (no reading of the scores), and write puts the
earlier set's items first, verbatim (same frames, crop, part and ask: the viewer keys a burst's picks by its first frame,
frame count, crop and part, so the answered pairs replay and are not asked again):
       build_lowiso_set.py candidates --work DIR2 --tranche 2 --prior SET1.json,DIR1/candidates.json
       build_lowiso_set.py select --work DIR2 --tranche 2 --max-items 150
       build_lowiso_set.py write --work DIR2 --tranche 2 --base SET1.json --out SET2.json
"""

import argparse
import csv
import glob
import json
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)

RAWS = os.environ.get('MAGPIE_RAWS') or ''
DATA = os.environ.get('MAGPIE_DATA_DIR') or os.path.join(
    os.path.dirname(REPO.rstrip('/').split('/.claude/')[0]), 'magpie-data'
)

# the local roots the brief names (MAGPIE_RAWS-relative); 2026-October-14-highiso is the H set's ISO ladder (all >= 6400)
ROOTS = (
    'shoots/park1',
    'shoots/park30sep',
    'shoots/cam0929-card1',
    'shoots/2026-October-16-card',
    'shoots/card-100EOSR5',
    'shoots/card-101EOSR5',
    'shoots/card-102EOSR5',
    'shoots/2026-October-13-14',
    'shoots/2026-raws',
)
SEP = ('park1', 'park30sep', 'cam0929', 'stack0929', 'validation')  # September shoots: their own file numbering
ISO_MAX = 1600  # EXIF ISO below this (the JPEG box band of merged14)
WIN = 12  # frames of a burst window at most
MIN_FRAMES = 3  # a burst needs this many frames below ISO_MAX with a valid single AF box


def family(path):
    """'sep' (park1, park30sep, cam0929-card1, stack0929, validation copies) or 'oct' (the October card and its copies): the
    two camera numberings. Inside 'sep' the folder tells the cards apart; inside 'oct' one card holds 100/101/102EOSR5 and the
    copies rename folders (2026-October-14-highiso = 100EOSR5), so the file name alone is the identity there (conservative)"""
    p = str(path)
    return 'sep' if any(s in p for s in SEP) else 'oct'


def ident(path, folder=None):
    """identity of a frame across copies: (family, folder or '*', file name)"""
    fam = family(path if folder is None else f'{folder}/{path}')
    name = os.path.basename(str(path))
    if fam == 'sep':
        d = folder if folder is not None else os.path.basename(os.path.dirname(str(path)))
        if d.startswith('park1-b') or d.startswith('park30sep-b'):
            d = '*'  # a validation copy: moved out of its shoot, never on the local shoot roots again
        return (fam, d, name)
    return (fam, '*', name)


def is_used(idt, used):
    """True when the identity idt is named by a used set (used_frames), also through a folder-less entry of its family (a
    validation copy, whose camera folder is not in its path)"""
    return idt in used or (idt[0], '*', idt[2]) in used


# ---------------------------------------------------------------------------------------------------------------- inventory
def used_frames():
    """identities of every frame an existing pair set, picks copy, the N set or the retired 854 table names -> set, and the
    count per source (dict). The 854 table is read for its path column only (its grades are retired and not read)"""
    out, cnt = set(), {}

    def add(src, idt):
        out.add(idt)
        cnt[src] = cnt.get(src, 0) + 1

    for f in sorted(glob.glob(os.path.join(DATA, 'pair-sets', '*.json'))):
        if os.path.basename(f).startswith(
            'lowiso-raw-'
        ):  # this set itself: its own items stay candidates when it grows
            continue
        try:
            j = json.load(open(f, encoding='utf-8'))
        except (OSError, ValueError):
            continue
        bl = (j.get('near_miss') or j).get('bursts') if isinstance(j, dict) else None
        for b in bl or []:
            for x in b.get('frames') or []:
                p = x['path'] if isinstance(x, dict) else str(x)
                add(os.path.basename(f), ident(p))
    nb = os.path.join(REPO, 'analysis-scripts', 'testsets', 'noise_bands.json')
    if os.path.isfile(nb):
        j = json.load(open(nb, encoding='utf-8'))
        for b in j['near_miss']['bursts']:
            for x in b['frames']:
                add('noise_bands', ident(x['path']))
    fam_of = dict(H='oct', Rj='oct', C='oct', P='oct', R='sep', R5='sep', V1='sep', V2='sep')
    for f in sorted(glob.glob(os.path.join(DATA, '_scratch', 'algo-help-b', 'picks', '*.csv'))):
        s = os.path.basename(f)[:-4]
        with open(f, newline='', encoding='utf-8') as fh:
            for r in csv.DictReader(fh):
                folder = r['burst'].split('/')[0]
                first = r['burst'].split('/')[-1].split('+')[0]
                for n in (r.get('a') or '', r.get('b') or '', first):
                    if n.endswith('.CR3'):
                        if fam_of.get(s) == 'oct':
                            add('picks:' + s, ('oct', '*', n))
                        else:
                            add('picks:' + s, ident(n, folder))
    g = os.path.join(DATA, '_scratch', 'nn-design', 'tables')
    for t in ('G.csv', 'N.csv'):
        p = os.path.join(g, t)
        if os.path.isfile(p):
            with open(p, newline='', encoding='utf-8') as fh:
                for r in csv.DictReader(fh):
                    if r.get('path'):
                        add(t, ident(r['path']))
    return out, cnt


def read_one(path):
    """the maker-note row of one CR3 (no pixel decode): dict or dict(error)"""
    from field import fastframe, frame, meta, rawcrop, tjdec

    try:
        name = os.path.basename(path)
        e, _head, jpg = fastframe._meta(path, name, False)
        W, H, _ = tjdec.header(jpg)
        boxes = meta.af_boxes(e, W, H)
        mode, use, _mbox = fastframe._use_box(boxes, frame._in_focus_points(e), W, H)
        inf = rawcrop.info(path)
        box = use[0] if mode == 'single' and use else None
        return dict(
            path=path,
            dir=os.path.dirname(path),
            file=name,
            size=os.path.getsize(path),
            time=e.get('SubSecDateTimeOriginal'),
            BurstShotNumber=e.get('BurstShotNumber'),
            PowerOnTime=e.get('PowerOnTime'),
            setting=meta.settings_key(e),
            iso=e.get('ISO'),
            fl=e.get('FocalLength'),
            fnum=e.get('FNumber'),
            exp=e.get('ExposureTime'),
            model=e.get('Model'),
            lens=e.get('LensModel'),
            quality=e.get('Quality'),
            af_area=e.get('AFAreaMode'),
            subject=e.get('AFDetectedSubject'),
            af_mode=mode,
            box=','.join(str(round(v)) for v in box) if box is not None else '',
            crop_l=int(inf['crop'][0]),
            crop_t=int(inf['crop'][1]),
            img_w=W,
            img_h=H,
        )
    except Exception as ex:  # a file the reader cannot open stays out
        return dict(path=path, error=repr(ex))


def canon_folder(path):
    """the camera folder of a frame, the same for every local copy of one card folder ('card-101EOSR5' -> '101EOSR5')"""
    d = os.path.basename(os.path.dirname(path))
    return d[5:] if d.startswith('card-') else d


def cmd_inventory(a):
    import multiprocessing as mp

    import pandas as pd

    from field import burst

    os.makedirs(a.work, exist_ok=True)
    meta_csv = os.path.join(a.work, 'meta.csv')
    roots = list(ROOTS) + [r for r in (a.extra_roots or '').split(',') if r]
    files, seen = [], set()
    for r in roots:
        for p in sorted(glob.glob(os.path.join(RAWS, r, '**', '*.CR3'), recursive=True)):
            k = (canon_folder(p), os.path.basename(p), os.path.getsize(p))
            if k in seen:  # one card file under two copies (2026-October-16-card, card-10xEOSR5): the first root wins
                continue
            seen.add(k)
            files.append(p)
    old = pd.read_csv(meta_csv, low_memory=False) if os.path.isfile(meta_csv) else None
    todo = [p for p in files if old is None or p not in set(old.path)]  # the maker-note pass is cached in meta.csv
    print(f'{len(files)} files under {len(roots)} roots, {len(todo)} to read', flush=True)
    bad = []
    if todo:
        t0 = time.time()
        with mp.Pool(2) as pool:
            rows = pool.map(read_one, todo, chunksize=16)
        print(f'read in {time.time() - t0:.0f} s', flush=True)
        bad = [r for r in rows if 'error' in r]
        new = pd.DataFrame([r for r in rows if 'error' not in r])
        old = new if old is None else pd.concat([old, new], ignore_index=True)
        old.to_csv(meta_csv, index=False)
    df = old[old.path.isin(set(files))].copy()
    df['folder'] = df.path.map(canon_folder)
    df = df.drop_duplicates(['folder', 'file', 'size'], keep='first').copy()
    used, cnt = used_frames()
    df['used'] = [is_used(ident(p), used) for p in df.path]
    df['path_dir'] = df.dir
    df['dir'] = df.folder  # burst grouping: one camera folder is one sequence, whatever local copy holds the file
    df = burst.group(df)
    df['bkey'] = df.dir + ':' + df.burst.astype(str)
    df.to_csv(os.path.join(a.work, 'inventory.csv'), index=False)
    json.dump(
        dict(used_by_source=cnt, unreadable=[r['path'] for r in bad]),
        open(os.path.join(a.work, 'used.json'), 'w'),
        indent=1,
    )
    print('used identities per source:', cnt)
    print(
        f'{len(df)} frames, {df.burst.nunique()} bursts, {int(df.used.sum())} frames named by an existing set',
        flush=True,
    )


# ------------------------------------------------------------------------------------------------------------ arm scoring
PROTO = os.path.join(REPO, 'notes', 'eagle', 'proto')
ARMS = ('J', 'S', 'E', 'E_jx2', 'E_pj50')  # camera JPEG box, shipped shrink, Exposure Tone, + JPEG XL d 2, + JPEG q 50
CANDIDATES = ('E', 'E_jx2', 'E_pj50')  # the pre-registered RAW-only arms (A), (B), (C)
# stage-A weights (merged.PHI order) of the 5ar Exposure Tone arm, all rows (notes/eagle/2026-10-20-exposure-tone-acceptance.md)
W_ETONE = (0.3546, 0.7518, -0.0454, -0.3401, -0.1342, -0.0175, 3.5843, -1.8462, 2.8421, -0.7386, 2.8676, -0.0886)
_MODS = {}


def _load(name, path):
    import importlib.util

    if name not in _MODS:
        spec = importlib.util.spec_from_file_location(name, path)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _MODS[name] = m
    return _MODS[name]


def protos():
    """the prototypes this builder reuses (notes/eagle/proto): oj-score (the merged14 cache records with the shrink, JPEG and
    Exposure Tone box inputs on one region), oj-codecs (JPEG XL, Pillow JPEG on the camera grid), jl-ablate (box_feats), the
    Exposure Tone, m14-lib (the stage-A term matrix of a burst)"""
    sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))
    oj = _load('ojscore', os.path.join(PROTO, '2026-10-20-oj-score.py'))
    co = _load('ojcodecs', os.path.join(PROTO, '2026-10-20-oj-codecs.py'))
    lib = _load('m14lib', os.path.join(PROTO, '2026-10-19-m14-lib.py'))
    return oj, co, lib


def score_job(ck, paths, crop, reg, npz_dir, tmp):
    """the merged14 records of one burst on its crop (oj-score) plus every arm's (fa_p, fa_tile75, es_n50) per frame below
    ISO 1600: rec['arms'] = {arm: [fa_p, tile75, es_n50] or None}"""
    oj, co, _lib = protos()
    oj.NPZ_DIR = npz_dir
    recs = oj.score_burst(ck, paths, crop, reg)
    for rec in recs:
        rec['arms'] = None
        if not rec.get('npz'):
            continue
        z = np.load(os.path.join(npz_dir, rec['npz']))
        frow = json.loads(str(z['row']))
        ox, oy = co.grid_offset(z['rd'])
        e = oj.ET.exposure_tone(z['y_shr'])
        arms = {}
        arms['J'] = [rec['jpg'].get(k) for k in ('fa_p', 'fa_tile75', 'es_n50')] if rec.get('jpg') else None
        arms['S'] = [rec['raw'].get(k) for k in ('fa_p', 'fa_tile75', 'es_n50')] if rec.get('raw') else None
        arms['E'] = [rec['etone'].get(k) for k in ('fa_p', 'fa_tile75', 'es_n50')] if rec.get('etone') else None
        for name, fn in (
            ('E_jx2', lambda g: co.jxl(g, 2, 7, tmp)),
            ('E_pj50', lambda g: co.pillow_jpeg(g, quality=50, ox=ox, oy=oy)),
        ):
            try:
                arms[name] = oj.AB.box_feats(np.ascontiguousarray(fn(e)), frow)
            except Exception as ex:
                arms[name] = None
                rec.setdefault('arm_err', {})[name] = repr(ex)
        rec['arms'] = arms
    return recs


def run_jobs(jobs, out_json, npz_dir, tmp):
    """score every (ck, paths, crop, reg) job once; the cache is out_json"""
    cache = json.load(open(out_json)) if os.path.isfile(out_json) else {}
    os.makedirs(npz_dir, exist_ok=True)
    for ck, paths, crop, reg in jobs:
        if ck in cache:
            continue
        t0 = time.time()
        try:
            fr = score_job(ck, paths, crop, reg, npz_dir, tmp)
        except Exception as ex:
            print('failed', ck, repr(ex), flush=True)
            continue
        cache[ck] = dict(names=[os.path.basename(p) for p in paths], paths=list(paths), crop=crop, reg=reg, frames=fr)
        print(f'scored {ck}: {len(paths)} frames, {time.time() - t0:.0f} s', flush=True)
        with open(out_json + '.new', 'w') as f:
            json.dump(cache, f)
        os.replace(out_json + '.new', out_json)
    return cache


def td_terms(_k, fr):
    """the Detail SNR terms tdf, tdm of a cached frame (as 2026-10-19-m14-eval.py td_terms): log10 max(z, 0.3) of the Empty
    Target band sums over their noise-only sd from the frame's noise line"""
    from field import emptytarget

    raw = fr.get('raw') or {}
    td = emptytarget.unpack(raw.get('td') or '')
    nl = fr.get('noise')
    if td is None or not nl or nl[0] is None:
        return dict(tdm=math.nan, tdf=math.nan)
    s2 = float(nl[0]) * max(td['m'], 0.0) + float(nl[1])
    z = []
    for S_, nb in zip(td['S'], td['nb']):
        sd = td['kappa'] * s2 * math.sqrt(max(nb, 1)) / td['N']
        z.append(S_ / sd if sd > 0 and math.isfinite(S_) else math.nan)
    c, m, f = (math.log10(max(x, 0.3)) if math.isfinite(x) else math.nan for x in z)
    return dict(tdm=m, tdf=f)


def arm_C(frames, arm):
    """(frame indices, stage-A burst term C) of one burst for one arm: the arm's box inputs in the JPEG slot (read against J5's
    mean and sd, as merged14 reads the JPEG box and as 5ar read the Exposure Tone), the shipped shrink in the RAW slot; weights
    frozen: merged14 for J and S, the 5ar Exposure Tone refit (all rows) for the RAW-only arms. Selection only: the acceptance
    test refits every arm held out (5ar harness)"""
    import copy

    from field import merged

    _oj, _co, lib = protos()
    fr2 = []
    for fr in frames:
        f = copy.copy(fr)
        a = (fr.get('arms') or {}).get(arm)
        f['jpg'] = None if a is None else dict(fa_p=a[0], fa_tile75=a[1], es_n50=a[2])
        if a is None:
            f['raw'] = None  # no reading of this arm: the frame is left out for every arm (common frames only)
        fr2.append(f)
    src = 'raw' if arm == 'S' else 'jpg'
    w = np.array(merged.STAGE_A if arm in ('J', 'S') else W_ETONE, float)
    b = lib.Burst(fr2, list(merged.PHI), src=src, extra_of=td_terms)
    return list(b.idx), (b.D @ w if b.n else np.zeros(0))


def burst_orders(frames):
    """{arm: {frame index: C}} over the frames every arm scores"""
    per = {a: dict(zip(*arm_C(frames, a))) for a in ARMS}
    common = set.intersection(*(set(v) for v in per.values())) if per else set()
    return {a: {k: float(v[k]) for k in sorted(common)} for a, v in per.items()}


def discord(orders, i, j):
    """per candidate arm: True when it orders frames i, j against the JPEG box (an exact tie in either counts as no order)"""
    sj = np.sign(orders['J'][i] - orders['J'][j])
    return {a: bool(sj != 0 and np.sign(orders[a][i] - orders[a][j]) == -sj) for a in CANDIDATES}


# ------------------------------------------------------------------------------------------------------------------ sizing
def picks_jobs(specs, roots, iso_max=ISO_MAX):
    """(jobs, decided) of the picks copies specs ['SET=picks.csv', ...] below iso_max: jobs (ck, paths, crop, reg); decided
    {ck: [(name a, name b, 1 if a was picked sharper else 0)]} (the owner's decided answers, cannot-tell left out)"""
    import validate as V

    from field import pairscore

    jobs, decided = [], {}
    for spec in specs:
        sname, path = spec.split('=', 1)
        for (key, crop), g in V.read_picks(path, sname).items():
            names = g['names']
            paths = [V.find(roots, key, n, sname) for n in names]
            if any(p is None for p in paths):
                continue
            try:
                iso = pairscore.frame_row(paths[0])[0].get('iso')
            except Exception:
                continue
            if iso is None or float(iso) >= iso_max:
                continue
            ck = f'{sname}|{key}|{crop}'
            jobs.append((ck, paths, crop, [list(g['reg'][n]) for n in names]))
            decided[ck] = [(a_, b_, 1 if p_ == 'L' else 0) for a_, b_, p_, _k in g['rows'].values() if p_ in ('L', 'R')]
    return jobs, decided


def cmd_sizing(a):
    """the discordance rates the set size rests on, from the owner's low-ISO field pairs (V and R below ISO 1600): every arm's
    burst order (frozen weights) on the judged crops; per candidate arm the share of within-burst frame pairs it orders against
    the JPEG box, on all pairs of the judged frames and on the pairs the owner decided"""
    sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))
    jobs, decided = picks_jobs(a.set, a.root)
    print(f'{len(jobs)} low-ISO bursts to score', flush=True)
    cache = run_jobs(jobs, os.path.join(a.work, 'sizing_scores.json'), os.path.join(a.work, 'npz'), a.work)
    rows = []
    for ck, e in cache.items():
        o = burst_orders(e['frames'])
        idx = list(o['J'])
        name_of = dict(enumerate(e['names']))
        dec = {(x, y): v for x, y, v in decided.get(ck, [])}
        for ii in range(len(idx)):
            for jj in range(ii + 1, len(idx)):
                i, j = idx[ii], idx[jj]
                d = discord(o, i, j)
                na, nb = name_of[i], name_of[j]
                y = dec.get((na, nb))
                if y is None and (nb, na) in dec:
                    y = 1 - dec[(nb, na)]
                agree = {}
                if y is not None:
                    for arm in ARMS:
                        s = np.sign(o[arm][i] - o[arm][j])
                        agree[arm] = None if s == 0 else int((s > 0) == (y == 1))
                rows.append(dict(ck=ck, set=ck.split('|')[0], i=i, j=j, decided=y is not None, agree=agree, **d))
    json.dump(rows, open(os.path.join(a.work, 'sizing_pairs.json'), 'w'))
    report_sizing(rows)


def report_sizing(rows):
    """discordance shares per arm, all pairs and decided pairs, and per-burst spread (design effect input)"""
    import collections

    for sel, lab in ((lambda r: True, 'all pairs of the judged frames'), (lambda r: r['decided'], 'decided pairs')):
        rs = [r for r in rows if sel(r)]
        nb = len({r['ck'] for r in rs})
        out = [f'{lab}: {len(rs)} pairs, {nb} bursts']
        for arm in CANDIDATES:
            q = np.mean([r[arm] for r in rs]) if rs else math.nan
            by = collections.defaultdict(list)
            for r in rs:
                by[r['ck']].append(r[arm])
            out.append(f'  {arm}: discordant {q:.3f}')
        anyq = np.mean([any(r[a] for a in CANDIDATES) for r in rs]) if rs else math.nan
        out.append(f'  any candidate: {anyq:.3f}')
        if lab == 'decided pairs':
            for arm in ARMS:
                ag = [r['agree'][arm] for r in rs if r['agree'].get(arm) is not None]
                out.append(f'  frozen-weight agreement {arm}: {np.mean(ag):.3f} ({len(ag)})')
        print('\n'.join(out), flush=True)


# -------------------------------------------------------------------------------------------------------------- candidates
NOT_OWNER = ('review/r52-samples/downloads',)  # third-party sample files: not the owner's shooting
STACKS = ('stacks-card', 'stacks.csv')  # analysis-scripts/stacks/find_stacks.py output (agent detection, no labels)


def box_proxy(path, box):
    """the reference pick, no label: top-2 % mean squared Laplacian of the embedded JPEG grey inside the AF box"""
    from field import fastframe, tjdec

    _e, _h, jpg = fastframe._meta(path, os.path.basename(path), False)
    x0, y0, x1, y1 = (int(round(float(v))) for v in box.split(','))
    g = np.asarray(tjdec.decode_gray(jpg, (x0, y0, x1, y1)), np.float64)
    lap = g[1:-1, :-2] + g[1:-1, 2:] + g[:-2, 1:-1] + g[2:, 1:-1] - 4 * g[1:-1, 1:-1]
    e = np.sort((lap * lap).ravel())
    return float(e[-max(1, e.size // 50) :].mean()) if e.size else 0.0


def prior_frames(spec):
    """identities of every frame of the earlier tranches: spec is a comma list of set files (their bursts' frames) and
    candidates.json files (every candidate's frames, the whole burst, registered or not) -> set"""
    out = set()
    for f in [x for x in (spec or '').split(',') if x]:
        j = json.load(open(f, encoding='utf-8'))
        if isinstance(j, dict):
            for b in j.get('bursts') or []:
                for x in b.get('frames') or []:
                    p = x['path'] if os.path.isabs(x['path']) else os.path.join(RAWS, x['path'])
                    out.add(ident(p))
        else:
            for c in j:
                for p in c['paths']:
                    out.add(ident(p))
    return out


def cmd_candidates(a):
    """the fresh bursts below ISO 1600 (no frame named by any set; its frames below ISO 1600 with a single AF box, at least
    MIN_FRAMES of them) and the fresh low-ISO card sweeps (stacks.csv status 'new', kind 'sweep'); a window of at most WIN
    frames: field bursts the WIN consecutive frames centred on the frame of the highest box proxy, sweeps WIN frames spread
    evenly over the sweep with that frame in. -> candidates.json"""
    import pandas as pd

    inv = pd.read_csv(os.path.join(a.work, 'inventory.csv'), low_memory=False)
    inv['rel'] = inv.path_dir.str.replace(RAWS.rstrip('/') + '/', '', regex=False)
    prior = prior_frames(a.prior)
    inv['prior'] = [ident(p) in prior for p in inv.path]
    out = []
    for bk, g in inv.groupby('bkey', sort=False):
        g = g.sort_values('ts')
        if g.used.any():  # a burst any set names is not fresh, whichever of its frames the set holds
            continue
        if g.prior.any():  # a burst an earlier tranche holds or tried (a candidate window), registered or not
            continue
        g = g[(g.iso < ISO_MAX) & (g.af_mode == 'single')]
        if len(g) < MIN_FRAMES:
            continue
        if any(g.rel.iloc[0].startswith(s) for s in NOT_OWNER):
            continue
        cid = bk if a.tranche == 1 else f't{a.tranche}:{g.folder.iloc[0]}:{g.file.iloc[0][:-4]}:{g.rel.iloc[0]}'
        out.append(dict(id=cid, kind='field', paths=list(g.path), boxes=list(g.box), iso=float(g.iso.median())))
    st = pd.read_csv(os.path.join(DATA, *STACKS), low_memory=False)
    sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))
    import validate as V

    # a scene the owner excluded from set C (two subjects in the crop: validate.EXCLUDE) is left out with all its sweeps
    gone = {
        (r.folder, int(r.burst))
        for r in st.itertuples()
        if isinstance(r.picks, str) and r.picks.split('/')[-1].split('.')[0] in V.EXCLUDE['C']
    }
    st = st[(st.status == 'new') & (st.kind == 'sweep') & (st.iso_max < ISO_MAX)]
    st = st[[(f, int(b)) not in gone for f, b in zip(st.folder, st.burst)]]
    by_name = {(r.folder, r.file): r for r in inv.itertuples()}
    for s in st.itertuples():
        a0, a1 = int(s.first[4:8]), int(s.last[4:8])
        rows = [by_name.get((s.folder, f'R52_{k:04d}.CR3')) for k in range(a0, a1 + 1)]
        rows = [
            r
            for r in rows
            if r is not None and not r.used and not r.prior and r.af_mode == 'single' and r.iso < ISO_MAX
        ]
        if len(rows) < MIN_FRAMES:
            continue
        out.append(
            dict(
                id=f'sweep-{s.folder}-{s.first[:-4]}',
                kind='sweep',
                paths=[r.path for r in rows],
                boxes=[r.box for r in rows],
                iso=float(np.median([r.iso for r in rows])),
                stack=dict(first=s.first, last=s.last, sweep_px=float(s.sweep_px), scene_burst=int(s.burst)),
            )
        )
    for c in out:
        c['proxy'] = [box_proxy(p, b) for p, b in zip(c['paths'], c['boxes'])]
        n, k = len(c['paths']), int(np.argmax(c['proxy']))
        if n <= WIN:
            keep = list(range(n))
        elif c['kind'] == 'field':
            s0 = min(max(k - WIN // 2, 0), n - WIN)
            keep = list(range(s0, s0 + WIN))
        else:
            keep = sorted(set(np.rint(np.linspace(0, n - 1, WIN)).astype(int).tolist()) | {k})
            while len(keep) > WIN:  # drop the even-grid frame next to the best one
                keep.remove(min((x for x in keep if x != k), key=lambda x: abs(x - k)))
        c['window'] = keep
        print(c['id'], c['kind'], n, 'frames, window', len(keep), flush=True)
    json.dump(out, open(os.path.join(a.work, 'candidates.json'), 'w'), indent=1)
    print(f'{len(out)} candidates', flush=True)


# ---------------------------------------------------------------------------------------------------------------- register
def pin_crop(path, box):
    """the pinned crop 'x,y,size' (sensor px) of the reference frame, centred on its AF box as pairs.prepare cuts it"""
    from field import pairs, rawcrop

    inf = rawcrop.info(path)
    x0, y0, x1, y1 = (float(v) for v in box.split(','))
    cx, cy = (x0 + x1) / 2 + inf['crop'][0], (y0 + y1) / 2 + inf['crop'][1]
    fw = pairs.CS + 2 * pairs.PAD_R
    wx, wy = pairs._origin(cx, cy, inf['crop'], fw)
    return f'{wx + pairs.PAD_R},{wy + pairs.PAD_R},{pairs.CS}'


def register_one(c):
    """the pair page's own preparation of one candidate window (pairs.prepare with the crop pinned on the reference's AF box,
    part 'af'): crop, per-frame registration and whether the frame registered"""
    from field import pairs

    keep = c['window']
    paths = [c['paths'][k] for k in keep]
    boxes = [c['boxes'][k] for k in keep]
    proxy = [c['proxy'][k] for k in keep]
    ref = int(np.argmax(proxy))
    crop = pin_crop(paths[ref], boxes[ref])
    x, y, size = (int(v) for v in crop.split(','))
    b = pairs.Burst(c['id'], c['id'], paths)
    box_of = dict(zip(paths, boxes))

    def part_fn(p):
        bx = tuple(float(v) for v in box_of[p].split(','))
        return dict(head=None, eye=None, zone=None, af=bx)

    t0 = time.time()
    pairs.prepare(b, ref, part_fn, window=(x + size / 2, y + size / 2), pin_part='af')
    return dict(
        paths=paths,
        ref=ref,
        crop=b.crop,
        pin=crop,
        reused=b.crop == crop,
        ok=[bool(v) for v in b.ok],
        reg=[list(map(int, r)) for r in b.reg[: len(paths)]],
        why=list(b.why_reg),
        gate=[list(g) for g in b.gate],
        base=int(b.ref),
        s=round(time.time() - t0, 1),
    )


def cmd_register(a):
    """register every candidate window, then score every registered frame with every arm. -> register.json, scores.json"""
    cands = json.load(open(os.path.join(a.work, 'candidates.json')))
    rp = os.path.join(a.work, 'register.json')
    reg = json.load(open(rp)) if os.path.isfile(rp) else {}
    for c in cands:
        if c['id'] in reg:
            continue
        try:
            reg[c['id']] = register_one(c)
        except Exception as ex:  # the content gate refused the window, or the frame is too small
            reg[c['id']] = dict(error=repr(ex))
        r = reg[c['id']]
        print(c['id'], r.get('error') or f"{sum(r['ok'])}/{len(r['ok'])} registered, {r['s']} s", flush=True)
        json.dump(reg, open(rp, 'w'), indent=1)
    jobs = []
    for cid, r in reg.items():
        if 'error' in r or sum(r['ok']) < 2:
            continue
        ks = [k for k, ok in enumerate(r['ok']) if ok]
        jobs.append((cid, [r['paths'][k] for k in ks], r['crop'], [r['reg'][k] for k in ks]))
    run_jobs(jobs, os.path.join(a.work, 'scores.json'), os.path.join(a.work, 'npz'), a.work)


# ------------------------------------------------------------------------------------------------------------------ select
CAP_DISC = 8  # discordant pairs drawn per field burst at most
RAND_SHARE = 0.3  # share of a field burst's asks drawn at random from all its pairs (before the discordant draw)
MIN_RAND = 1  # random pairs per field burst at least
SWEEP_PAIRS = 8  # designed pairs per sweep (the best frame against frames along the sweep, both sides)
MC = 4000  # draws of the selection per burst for the inclusion probabilities


def draw(n_pairs, disc, n_r, n_d, rng):
    """one draw of a field burst's asks: n_r pairs at random from all n_pairs (simple random sample), then n_d at random from
    the discordant pairs not drawn yet -> {pair index: 'random' | 'disc'}"""
    got = {int(p): 'random' for p in rng.choice(n_pairs, size=min(n_r, n_pairs), replace=False)}
    rest = [p for p in disc if p not in got]
    if rest and n_d:
        for p in rng.choice(len(rest), size=min(n_d, len(rest)), replace=False):
            got[rest[int(p)]] = 'disc'
    return got


def select_field(orders, rng):
    """the asks of one field burst and every pair's inclusion probability (Monte Carlo over the same draw). -> list of
    dict(i, j, stratum, pi, disc per arm, dC per arm), and the population rows (every pair, asked or not)"""
    idx = list(orders['J'])
    P = [(idx[a], idx[b]) for a in range(len(idx)) for b in range(a + 1, len(idx))]
    flags = [discord(orders, i, j) for i, j in P]
    disc = [k for k, f in enumerate(flags) if any(f.values())]
    n_d = min(len(disc), CAP_DISC)
    n_r = min(len(P), max(MIN_RAND, int(math.ceil(n_d * RAND_SHARE / (1 - RAND_SHARE)))))
    sel = draw(len(P), disc, n_r, n_d, rng)
    hits = np.zeros(len(P))
    sim = np.random.default_rng(rng.integers(1 << 31))
    for _ in range(MC):
        for k in draw(len(P), disc, n_r, n_d, sim):
            hits[k] += 1
    pi = hits / MC
    rows = []
    for k, (i, j) in enumerate(P):
        rows.append(
            dict(
                i=i,
                j=j,
                asked=k in sel,
                stratum=sel.get(k, ''),
                pi=float(pi[k]),
                **{f'disc_{a}': flags[k][a] for a in CANDIDATES},
                **{f'dC_{a}': orders[a][i] - orders[a][j] for a in ARMS},
            )
        )
    return rows


def select_sweep(orders, proxy, rng):
    """the designed pairs of one sweep: the best frame (box proxy, no label) against SWEEP_PAIRS frames spread along the sweep
    on both sides (the full range, near and far), plus up to 4 discordant pairs; pi 1 (a deterministic design, analysed apart)"""
    idx = list(orders['J'])
    best = max(idx, key=lambda k: proxy[k])
    others = [k for k in idx if k != best]
    pick = sorted(set(np.rint(np.linspace(0, len(others) - 1, min(SWEEP_PAIRS, len(others)))).astype(int).tolist()))
    want = {tuple(sorted((best, others[p]))): 'sweep' for p in pick}
    P = [(idx[a], idx[b]) for a in range(len(idx)) for b in range(a + 1, len(idx))]
    disc = [p for p in P if any(discord(orders, *p).values()) and p not in want]
    for k in rng.permutation(len(disc))[:4]:
        want[disc[int(k)]] = 'sweep-disc'
    rows = []
    for i, j in P:
        f = discord(orders, i, j)
        rows.append(
            dict(
                i=i,
                j=j,
                asked=(i, j) in want,
                stratum=want.get((i, j), ''),
                pi=1.0 if (i, j) in want else 0.0,
                **{f'disc_{a}': f[a] for a in CANDIDATES},
                **{f'dC_{a}': orders[a][i] - orders[a][j] for a in ARMS},
            )
        )
    return rows


def cmd_select(a):
    """draw the asks of every scored candidate -> selection.json (every pair of every item, asked or not, with its stratum,
    inclusion probability, discordance flags and the arms' C differences: machine values, no label)"""
    cands = {c['id']: c for c in json.load(open(os.path.join(a.work, 'candidates.json')))}
    reg = json.load(open(os.path.join(a.work, 'register.json')))
    sc = json.load(open(os.path.join(a.work, 'scores.json')))
    import zlib

    out = {}
    ids = sorted(set(sc) & set(cands))  # the scores cache may hold candidates of an earlier run
    field_ids = [c for c in ids if cands[c]['kind'] == 'field' and len(sc[c]['frames']) >= 2]
    if a.max_items and len(field_ids) > a.max_items:
        # a later tranche capped at a target size: a seeded draw over the registered field items (no score is read; the rest
        # stays a reserve for a later tranche, its draws unchanged because every item draws with its own seed)
        keep = set(np.random.default_rng([a.seed, a.tranche, 150]).permutation(field_ids)[: a.max_items].tolist())
        reserve = [c for c in field_ids if c not in keep]
        json.dump(reserve, open(os.path.join(a.work, 'reserve.json'), 'w'), indent=1)
        print(
            f'{len(field_ids)} registered field items, {a.max_items} drawn, {len(reserve)} in reserve.json', flush=True
        )
        ids = [c for c in ids if c in keep or cands[c]['kind'] != 'field']
    for cid in ids:
        e, c, r = sc[cid], cands[cid], reg[cid]
        rng = np.random.default_rng(
            [a.seed, zlib.crc32(cid.encode())]
        )  # per item: adding items later keeps these draws
        orders = burst_orders(e['frames'])
        if len(orders['J']) < 2:
            print(cid, 'fewer than 2 frames scored by every arm: left out', flush=True)
            continue
        win_paths = r['paths']
        proxy = [c['proxy'][c['paths'].index(p)] for p in e['paths']]
        rows = select_field(orders, rng) if c['kind'] == 'field' else select_sweep(orders, proxy, rng)
        rng.shuffle(asked := [x for x in rows if x['asked']])
        out[cid] = dict(
            kind=c['kind'],
            iso=c['iso'],
            names=e['names'],
            paths=e['paths'],
            proxy=proxy,
            crop=r['crop'],
            pin=r['pin'],
            reg_ref=r['paths'][r['ref']],
            window_paths=win_paths,
            order=[(x['i'], x['j']) for x in asked],
            rows=rows,
        )
        nd = sum(1 for x in rows if any(x[f'disc_{k}'] for k in CANDIDATES))
        print(f"{cid}: {len(orders['J'])} frames, {len(rows)} pairs, {nd} discordant, {len(asked)} asked", flush=True)
    json.dump(out, open(os.path.join(a.work, 'selection.json'), 'w'), indent=1)


# ------------------------------------------------------------------------------------------------------------------- write
PREREG = dict(
    arms=dict(
        J='camera JPEG box (merged14 as shipped below ISO 1600; reference)',
        S='shipped RAW Box (shrink, Scoring Tone; reference for rule 2)',
        A='E: Exposure Tone RAW box (5ar)',
        B='E_jx2: Exposure Tone + JPEG XL distance 2 (cjxl -d 2 -e 7)',
        C='E_pj50: Exposure Tone + IJG JPEG q 50 on the camera grid (best RAW-only arm on the fit sets, 5at: 87.8)',
    ),
    metric='pair agreement with the owner on decided pairs (cannot-tell dropped), 5ar harness: stage A and B refit on H, C, P, '
    'R (all rows), this set scored with that fit; the arms change fa_p, fa_tile75, es_n50 below EXIF ISO 1600 only; '
    'paired on the pairs both arms order; burst bootstrap, 2000 draws',
    estimator='primary: the population difference X - J over all frame pairs of the field items, Horvitz-Thompson weighted by '
    'the pre-computed inclusion probabilities (selection table); secondary: the unweighted difference on the asked field '
    'pairs, the random stratum alone, the sweep items alone',
    rules=dict(
        rule1='fit sets below ISO 1600, X minus J: CI not entirely below 0 and point >= -1.5 (5ar, unchanged)',
        rule2='fit sets below ISO 1600, X minus S: point >= +1.5 (5ar, unchanged)',
        rule3='THIS SET (replaces V) below ISO 1600, X minus J, primary estimator: point not below -3',
        rule4='low-ISO card sweeps, Spearman X minus S: not below -0.01 (5ar, unchanged)',
        replace='a candidate replaces the JPEG box only if it passes rules 1-4 and the rule-3 CI lower bound is above -3',
    ),
    fitted='never: no fit, tuning, early stop or arm choice may use these answers; they are read once, after the rating',
)


def es_rel(proxy, ref):
    """es_rel per frame: the box proxy over its maximum, the reference (the pinned crop's frame) forced to 1.0 so that the
    page picks it"""
    m = max(proxy) or 1.0
    v = [round(min(p / m, 0.999), 3) for p in proxy]
    v[ref] = 1.0
    return v


def pair_key(paths):
    """the key the viewer files a burst's picks under (af_viewer.pair_key): the first frame's real folder and name, and the frame
    count"""
    real = os.path.realpath(paths[0])
    return f'{os.path.basename(os.path.dirname(real))}/{os.path.basename(real)}+{len(paths)}'


def item_id(s, names, tranche):
    """the set item id: tranche 1 'lo-<shoot>-<first>' (as written on 2026-10-20), later tranches 'lo<N>-<shoot>-<folder>-<first>'
    (park1 holds two camera folders with repeated names)"""
    rel = os.path.relpath(s['paths'][0], RAWS).split(os.sep)
    tag = rel[1] if rel[0] in ('shoots', 'review', 'testsets') and len(rel) > 2 else rel[0]
    if tranche == 1:
        return f'lo-{tag}-{names[0][:-4]}' + ('-sweep' if s['kind'] != 'field' else '')
    sub = rel[2] + '-' if rel[0] == 'shoots' and len(rel) > 3 else ''
    return f'lo{tranche}-{tag}-{sub}{names[0][:-4]}' + ('-sweep' if s['kind'] != 'field' else '')


def cmd_write(a):
    """the set file (re-judge items: ask pairs, crop pinned on the reference's AF box, part 'af') and selection.csv; a later
    tranche (--base) puts the earlier set's items first, verbatim, and its selection rows (tranche column)"""
    sel = json.load(open(os.path.join(a.work, 'selection.json')))
    items, table = [], []
    base = json.load(open(a.base, encoding='utf-8')) if a.base else None
    base_items = list(base['bursts']) if base else []
    for cid, s in sel.items():
        names = s['names']
        ref = s['paths'].index(s['reg_ref']) if s['reg_ref'] in s['paths'] else None
        if ref is None:
            print(cid, 'the registration reference was not scored: left out', flush=True)
            continue
        ask = [[names[i], names[j]] for i, j in s['order']]
        if not ask:
            continue
        kind = 'lowiso-field' if s['kind'] == 'field' else 'lowiso-sweep'
        items.append(
            dict(
                id=item_id(s, names, a.tranche),
                **({'tranche': a.tranche} if a.tranche > 1 else {}),
                iso=s['iso'],
                band='iso-lt1600',
                kind=kind,
                why=(
                    'fresh field burst, never fitted: pairs where the JPEG box and the RAW-only arms disagree, plus random pairs'
                    if s['kind'] == 'field'
                    else 'fresh low-ISO card sweep frames (scene of a C burst): the sharpest frame against frames along the sweep'
                ),
                n_burst=len(names),
                first=names[0],
                last=names[-1],
                crop=s['pin'],
                part='af',
                ask=ask,
                frames=[dict(path=p, es_rel=e) for p, e in zip(s['paths'], es_rel(s['proxy'], ref))],
            )
        )
        for r in s['rows']:
            table.append(
                dict(
                    **({'tranche': a.tranche} if a.tranche > 1 else {}),
                    item=items[-1]['id'],
                    a=names[r['i']],
                    b=names[r['j']],
                    asked=int(r['asked']),
                    stratum=r['stratum'],
                    pi=round(r['pi'], 5),
                    **{k: int(v) for k, v in r.items() if k.startswith('disc_')},
                    **{k: round(v, 5) for k, v in r.items() if k.startswith('dC_')},
                )
            )
    field = [i for i in items if i['kind'] == 'lowiso-field']
    about = (
        'Pair Rating set lowiso-raw-2026-10-20: fresh bursts below ISO 1600 that no pair set, picks file, N or the retired 854 '
        'table names (never fitted: read once, after the rating, for the pre-registered test in '
        'notes/eagle/2026-10-20-lowiso-pairset.md). Target: the camera AF box (crop pinned on the reference frame AF box, part af). '
        'Re-judge items: only the listed pairs are asked, once each, sides random, scores hidden. Field items: pairs where the '
        'camera JPEG box and the RAW-only arms (Exposure Tone, + JPEG XL d 2, + JPEG q 50) order the frames differently, plus '
        'a random 30 % share; sweep items: full-sweep pairs on two fresh low-ISO card sweeps. es_rel = top-2 % squared '
        'Laplacian of the camera JPEG inside the AF box over the item maximum (a reference-frame pick, no label). '
        'The arm orders are machine output; agent selection, not a user label.'
    )
    if base:
        about = base['about'] + (
            f' Tranche {a.tranche} (added later, same rules and pre-registration; its draws do not change the earlier ones): '
            'fresh low-ISO field bursts copied from the offload SSD (park1, park30sep) and the 2026-10-16/17 card; items '
            f'lo{a.tranche}-*, "tranche": {a.tranche}. The earlier items come first, unchanged.'
        )
        if os.path.isfile(a.base[:-5] + '.selection.csv'):  # the earlier tranche's selection rows, tranche 1
            with open(a.base[:-5] + '.selection.csv', newline='', encoding='utf-8') as f:
                old = [dict(tranche=r.pop('tranche', 1), **r) for r in csv.DictReader(f)]
            table = old + table
    paths_of = lambda b: [x['path'] if os.path.isabs(x['path']) else os.path.join(RAWS, x['path']) for x in b['frames']]
    all_items = base_items + items
    ids = [b['id'] for b in all_items]
    keys = [(pair_key(paths_of(b)), b.get('crop'), b.get('part')) for b in all_items]
    if len(set(ids)) != len(ids) or len({k[0] for k in keys}) != len(keys):
        raise SystemExit('two items share an id or a picks key (first frame folder/name + count): fix before writing')
    out = dict(about=about, prereg=PREREG, bursts=all_items)
    json.dump(out, open(a.out, 'w'), indent=1)
    with open(os.path.join(a.work, 'selection.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for r in table for k in r)))
        w.writeheader()
        w.writerows(table)
    if base:  # next to the set file, as tranche 1's
        with open(a.out[:-5] + '.selection.csv', 'w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for r in table for k in r)))
            w.writeheader()
            w.writerows(table)
    print(f'{len(base_items)} earlier items kept first, verbatim', flush=True)
    n_ask = sum(len(i['ask']) for i in items)
    print(
        f'{len(items)} items ({len(field)} field), {n_ask} pairs asked; selection table {len(table)} rows', flush=True
    )


# ----------------------------------------------------------------------------------------------------------------- offload
OFFLOAD_TABLES = (  # label-free maker-note tables of the full shoots (no RAW file is opened here)
    ('park1', ('sp-abs', 'out-p1', 'frames.csv'), 'offload SSD: r52-raws-offload/shoots/park1/<folder>'),
    ('park30sep', ('sp-abs', 'out-p30', 'frames.csv'), 'offload SSD: r52-raws-offload/shoots/park30sep'),
    ('card', ('_scratch', 'card1018', 'frames.csv'), 'camera card (2026-10-14..17): DCIM/<folder>'),
)
SINGLE_AREAS = (
    'Spot AF',
    '1-point AF',
    'Flexizone Single',
    'Flexible Zone AF 1',
    'Flexible Zone AF 2',
    'Flexible Zone AF 3',
)


def cmd_offload(a):
    """the fresh low-ISO bursts of the full shoots that are NOT on the local roots (park1, park30sep: offload SSD; the October
    card), from the label-free tables of earlier runs: no frame named by any set, frames below ISO 1600 with a single AF box
    (park tables: af_mode single; card table: a single-box AF area), at least MIN_FRAMES of them; a window of at most WIN
    consecutive frames from the middle. -> offload_copy_list.csv (one row per frame to copy), offload_bursts.csv"""
    import pandas as pd

    from field import burst

    used, _cnt = used_frames()
    have = set()
    inv = os.path.join(a.work, 'inventory.csv')
    if os.path.isfile(inv):
        for r in pd.read_csv(inv, low_memory=False).itertuples():
            have.add((family(r.path), r.folder if family(r.path) == 'sep' else '*', r.file))
    rows, bursts = [], []
    for shoot, rel, src in OFFLOAD_TABLES:
        p = os.path.join(DATA, *rel)
        if not os.path.isfile(p):
            continue
        d = pd.read_csv(p, low_memory=False)
        if shoot == 'card':
            d = d[d.file.str.upper().str.endswith('.CR3')].copy()
            d = d.rename(columns={'folder': 'dir', 'bsn': 'BurstShotNumber', 'power_on': 'PowerOnTime'})
            d = burst.group(d)
            d['single'] = d.af_mode.isin(SINGLE_AREAS)
            d['subj'] = d.af_subject
            fam = 'oct'
        else:
            d['single'] = d.af_mode == 'single'
            d['subj'] = d.AFDetectedSubject
            fam = 'sep'
        d['idt'] = [(fam, dd if fam == 'sep' else '*', ff) for dd, ff in zip(d['dir'], d['file'])]
        d['u'] = [is_used(t, used) for t in d.idt]
        d['local'] = [t in have for t in d.idt]
        for (dd, bn), g in d.groupby(['dir', 'burst']):
            if g.u.any():
                continue
            g = g[(g.iso < ISO_MAX) & g.single].sort_values('time')
            if len(g) < MIN_FRAMES or g.local.all():
                continue
            s0 = max(0, (len(g) - WIN) // 2)
            w = g.iloc[s0 : s0 + WIN]
            bid = f'{shoot}-{dd}-b{int(bn)}'
            subj = w.subj.dropna().mode()
            bursts.append(
                dict(
                    burst=bid,
                    shoot=shoot,
                    folder=dd,
                    first=w.file.iloc[0],
                    last=w.file.iloc[-1],
                    n_burst=len(g),
                    n_window=len(w),
                    iso=float(w.iso.median()),
                    date=str(w.time.iloc[0])[:10],
                    subject=str(subj.iloc[0]) if len(subj) else '',
                    gb=round(float(w['size'].sum()) / 1e9, 2)
                    if 'size' in w
                    else round(len(w) * 0.025, 2),  # C-RAW about 25 MB a frame (card table)
                )
            )
            for r in w.itertuples():
                rows.append(
                    dict(burst=bid, shoot=shoot, source=src.replace('<folder>', str(dd)), folder=dd, file=r.file)
                )
    pd.DataFrame(rows).to_csv(os.path.join(a.work, 'offload_copy_list.csv'), index=False)
    b = pd.DataFrame(bursts)
    b.to_csv(os.path.join(a.work, 'offload_bursts.csv'), index=False)
    print(b.groupby('shoot').agg(bursts=('burst', 'size'), frames=('n_window', 'sum'), gb=('gb', 'sum')))
    print(b.groupby(['shoot', 'subject']).size())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd')
    ap.add_argument('--work', required=True)
    ap.add_argument('--out', default=None)
    ap.add_argument('--seed', type=int, default=20261020)
    ap.add_argument('--extra-roots', default='', help='comma-separated MAGPIE_RAWS-relative roots added to ROOTS')
    ap.add_argument('--tranche', type=int, default=1, help='tranche number (1: the 2026-10-20 set)')
    ap.add_argument(
        '--prior', default='', help='candidates: comma list of earlier set files and candidates.json to leave out'
    )
    ap.add_argument('--max-items', type=int, default=0, help='select: field items at most (a seeded draw), 0 all')
    ap.add_argument('--base', default='', help='write: the earlier tranche set file, its items put first verbatim')
    ap.add_argument('--set', action='append', default=[], help='sizing: SET=picks.csv (a copy of the owner picks)')
    ap.add_argument('--root', action='append', default=[], help='sizing: [SET=]DIR as validate.py')
    a = ap.parse_args()
    dict(
        inventory=cmd_inventory,
        sizing=cmd_sizing,
        candidates=cmd_candidates,
        register=cmd_register,
        select=cmd_select,
        write=cmd_write,
        offload=cmd_offload,
    )[a.cmd](a)


if __name__ == '__main__':
    main()
