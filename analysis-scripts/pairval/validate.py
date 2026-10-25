#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-10-17 -- Pair Rating validator: how often does each per-frame algorithm score agree with the user?

Reads only the picks.csv files named on the command line (copies of the user's Pair Rating answers; never the live ratings
file), scores every frame the picks name on the SAME registered pair crop with the runtime's own functions
(field/pairscore.score_burst: the Fusion Score on the crop and on the AF box, its inputs, Green Detail, Band Ladder), and
counts per pair: the algorithm agrees when the frame it scores higher is the frame the user called sharper. A cannot-tell
answer, an anchor row (a synthetic blur) and a pair the score cannot order (a missing reading, an exact tie) are left out of
that algorithm's count. Higher is read as sharper for every column (rb_sn is the RAW noise reading, a control that should sit
near 50 %).

Per set and per ISO band (under 1600, 1600 to 6399 shown as "1600-5000", 6400 and up): pair agreement with a stack-level
bootstrap 95 % CI (the unit is the burst, 2000 draws), the paired difference to the Fusion Score on the crop (same pairs),
and for the Fusion logit on the crop the agreement against the size of its gap (quartile bands of |gap|, and the cumulative
"gap at least t" rows with the share of the pairs they keep). The user's answers are human answers; no agent labels here.

usage: python analysis-scripts/pairval/validate.py --set NAME=picks.csv [--set ...] --root DIR [--root DIR ...] --out DIR
  --root: the folders the frame names are found under (the burst key of a picks row is <folder>/<first frame>+<n>, the frame
          is <root>/<folder>/<name>; the card's DCIM folder, the SSD, the raws folder).
          SET=DIR scopes a root to one set; a set with scoped roots never falls back to the shared ones (file numbers repeat across cards)
  --out:  scratch folder: scores.json (the per-frame scores, a cache between runs), validate.md (the tables)
  --draws, --seed: bootstrap draws (default 2000) and seed

Prototype code, throwaway in the sense of the project's research-tool rule: it is not imported by the runtime."""

import argparse
import csv
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

BANDS = (('<1600', 0, 1600), ('1600-5000', 1600, 6400), ('>=6400', 6400, 10**9))  # name, lo, hi (ISO, hi exclusive)
COLS = (
    ('logit_crop', 'Fusion logit on the crop (merged12, in its burst, as the viewer)'),
    ('p_crop', 'shipped p = P(D < 3 px) on the crop (in its burst; merged12n p)'),
    ('s_crop', 'Sharpness score S, 0 to 100, on the crop (merged13, in its burst; the shown number)'),
    ('s_crop@t', 'Sharpness score S on the crop, an exact tie counted 0.5 (S saturates at 100)'),
    ('p_lvl_crop', 'p_lvl = chance of the Sharp level on the crop (diagnostic since merged13)'),
    ('logit_crop_nr', 'Fusion logit on the crop, no frame withheld (before Empty Target)'),
    ('logit_base', 'Fusion logit on the crop alone (a burst of one: no burst centring)'),
    ('logit_af', 'Fusion logit on the AF box alone'),
    ('fa_p', 'Detail Contrast p (input)'),
    ('fa_tile75', 'fa_tile75 (input)'),
    ('es_n50', 'edge steepness es_n50 (input)'),
    ('lum_r2post', 'RAW Detail lum_r2post (input)'),
    ('lum_z2_log10', 'RAW Detail lum_z2_log10 (input)'),
    ('x_E', 'RAW Edge Width x_E (input)'),
    ('gd_z', 'Green Detail gd_z'),
    ('bl_rel', 'Band Ladder bl_rel'),
    ('rb_sn', 'RAW noise rb_sn (control)'),
    ('sn_ref', 'Exposure Noise sn_ref (control, flat in a burst)'),
)


def parse_reg(s):
    """'dy,dx/dy,dx' -> ((dy, dx), (dy, dx)) of the pair's two frames, or None"""
    try:
        a, b = s.split('/')
        return tuple(tuple(int(v) for v in x.split(',')) for x in (a, b))
    except (ValueError, AttributeError):
        return None


EXCLUDE = {
    'C': {
        'R52_3965',
        'R52_4058',
        'R52_4112',
        'R52_4307',
        'R52_4407',
    },  # first frames of b557 b558 b560 b576 b586 (two subjects)
    'P': {
        'R52_9405',
        'R52_9894',
        'R52_2071',
        'R52_2084',
        'R52_9222',
        'R52_3257',
        'R5M21288',
    },  # b61 b145 b435 b436 b36 b495 b3049 (muddy)
    'R': {'park30sep/R52_1818', '100EOSR5/R52_8954'},  # items 26 (unreliable) and 23 (occluded); folder/first frame
}  # the owner's exclusions per set (notes/2026-10-17-nn-training-data-handoff.md, the set READMEs)


def excluded(sname, key):
    """True when the burst `key` (<folder>/<first>+<n>) of set `sname` is one the owner excluded"""
    first = key.split('+')[0].replace('.CR3', '')
    if sname == 'R':
        return first in EXCLUDE['R']
    return first.split('/')[-1] in EXCLUDE.get(sname, ())


def read_picks(path, sname=''):
    """picks.csv -> {(burst key, crop): {names: [...], reg: {name: (dy, dx)}, rows: {pair: (a, b, pick, kind)}, kind gap (a gap-mode row) or full, hist: {pair: [(a, b, pick, note)] every judgement in force in file order}}}. Read rules
    (notes/2026-10-17-nn-training-data-handoff.md, 3.1): rows are replayed in file order per burst; an 'undo' row cancels the
    previous judgement of that burst; a 'rerate' row supersedes the earlier gap-mode rows (mode gapbl) of that burst; the last
    judgement of a pair wins (a repeat row of mode gapval2, note 'repeat', is the re-asking of an answered pair with its sides
    swapped: when it flips, its answer is the one in force; when it is a cannot-tell, the pair has no decided answer and drops
    out of the agreement count; retest() reads the pairs of hist for the test-retest); anchor rows (a synthetic blur) are left out of the pairs but count for 'undo'; the owner's
    exclusions of the set `sname` (EXCLUDE) are dropped. A frame whose last `skip` / `unskip` row (a = the frame name) is `skip`
    was marked not comparable by the owner: every pair involving it is dropped and it is not scored"""
    with open(path, newline='', encoding='utf-8') as f:
        rows = list(csv.DictReader(f))
    gone = {}
    for r in rows:
        if r['pick'] in ('skip', 'unskip'):
            gone.setdefault(r['burst'], {})[r['a']] = r['pick'] == 'skip'
    last_rerate = {}
    for i, r in enumerate(rows):
        if r['pick'] == 'rerate':
            last_rerate[r['burst']] = i
    stack = {}
    for i, r in enumerate(rows):
        k, p = r['burst'], r['pick']
        if p == 'undo':
            if stack.get(k):
                stack[k].pop()
            continue
        if p not in ('L', 'R', 'T'):
            continue
        a, b = r['a'], r['b']
        anchor = a.startswith('anchor:') or b.startswith('anchor:')
        sup = (r.get('mode') or '') == 'gapbl' and i < last_rerate.get(k, -1)
        stack.setdefault(k, []).append((r, anchor, sup))
    out = {}
    for k, st in stack.items():
        if excluded(sname, k):
            continue
        for r, anchor, sup in st:
            if anchor or sup:
                continue
            reg = parse_reg(r['reg'])
            if reg is None:
                continue
            a, b, pick = r['a'], r['b'], r['pick']
            if gone.get(k, {}).get(a) or gone.get(k, {}).get(b):
                continue
            g = out.setdefault((k, r['crop']), dict(names=[], reg={}, rows={}, hist={}))
            for n, rg in zip((a, b), reg):
                if n not in g['reg']:
                    g['names'].append(n)
                g['reg'][n] = rg
            g['rows'][frozenset((a, b))] = (a, b, pick, 'gap' if (r.get('mode') or '') == 'gapbl' else 'full')
            g['hist'].setdefault(frozenset((a, b)), []).append((a, b, pick, r.get('note') or ''))
    return out


def find(roots, key, name, sname=''):
    """the file of frame `name` of the burst `key` (<folder>/<first>+<n>) of set `sname` under the roots, or None. A root is
    DIR (any set) or SET=DIR (only that set); the scoped roots of the set are tried first, since the camera numbers its files
    again on every card and a plain shared root can hand back another card's frame of the same name"""
    d = os.path.dirname(key)
    scoped = [r.split('=', 1)[1] for r in roots if '=' in r and r.split('=', 1)[0] == sname]
    for root in scoped or [
        r for r in roots if '=' not in r
    ]:  # a set with scoped roots never falls back to the shared ones
        for p in (os.path.join(root, d, name), os.path.join(root, os.path.basename(d), name), os.path.join(root, name)):
            if os.path.isfile(p):
                return p
    return None


def score_all(sets, roots, cache_path):
    """the scores of every burst of every set: {set: {key|crop: dict(iso, names, frames)}}; reuses cache_path"""
    from field import pairscore

    cache = {}
    if os.path.isfile(cache_path):
        with open(cache_path, encoding='utf-8') as f:
            cache = json.load(f)
    for sname, groups in sets.items():
        for (key, crop), g in groups.items():
            ck = f'{sname}|{key}|{crop}'
            if ck in cache and cache[ck].get('v') == pairscore.version():
                continue
            names = g['names']
            paths = [find(roots, key, n, sname) for n in names]
            if any(p is None for p in paths):
                print('missing frames, burst left out:', sname, key, [n for n, p in zip(names, paths) if p is None][:3])
                continue
            reg = [g['reg'][n] for n in names]
            res = pairscore.score_burst(paths, crop, reg, [True] * len(names))
            iso, dt, dtf = None, None, None
            try:
                iso = pairscore.frame_row(paths[0])[0].get('iso')
                from field import fastframe

                dtf = str(fastframe._meta(paths[0], names[0], False)[0].get('SubSecDateTimeOriginal') or '') or None
                dt = dtf[:10] if dtf else None
            except Exception:
                pass
            cache[ck] = dict(
                v=pairscore.version(), iso=iso, dt=dt, dtf=dtf, names=names, frames=res['frames'], ms=res['ms']
            )
            print(f'scored {ck}: {len(names)} frames, {res["ms"]} ms, iso {iso}', flush=True)
            with open(cache_path + '.new', 'w', encoding='utf-8') as f:
                json.dump(cache, f)
            os.replace(cache_path + '.new', cache_path)
    return cache


def retest(sets):
    """the test-retest of the repeat rows (mode gapval2, note 'repeat') -> {set: dict(n, same, flip, tie)}: per repeated pair the
    answer before the repeat (the last judgement before it) against the repeat, read by frame (the repeat shows the sides
    swapped). same: both name the same sharper frame; flip: they name different frames (the repeat's answer is the one in
    force); tie: one of the two is a cannot-tell (the pair is left out of the agreement count when the repeat is the cannot-tell)"""
    out = {}
    for sname, groups in sets.items():
        o = dict(n=0, same=0, flip=0, tie=0)
        for g in groups.values():
            for h in g['hist'].values():
                for q, (a, b, pick, note) in enumerate(h):
                    if note != 'repeat' or q == 0:
                        continue
                    pa, pb, pp, _n = h[q - 1]
                    o['n'] += 1
                    if pp == 'T' or pick == 'T':
                        o['tie'] += 1
                        continue
                    w0 = pa if pp == 'L' else pb
                    w1 = a if pick == 'L' else b
                    o['same' if w0 == w1 else 'flip'] += 1
        out[sname] = o
    return out


def pair_table(sets, cache):
    """one record per decided pair: dict(set, burst, iso, pick (+1 a sharper, -1 b), s: {col: (sa, sb)})"""
    recs = []
    for sname, groups in sets.items():
        for (key, crop), g in groups.items():
            e = cache.get(f'{sname}|{key}|{crop}')
            if not e:
                continue
            idx = {n: i for i, n in enumerate(e['names'])}
            lg = [f.get('logit_crop') for f in e['frames']]  # rank 0 = highest logit in the burst (None last)
            order = sorted(range(len(lg)), key=lambda i: -(lg[i] if lg[i] is not None else -1e9))
            rank = {i: q for q, i in enumerate(order)}
            for a, b, pick, kind in g['rows'].values():
                if pick == 'T':
                    continue
                fa, fb = e['frames'][idx[a]], e['frames'][idx[b]]
                recs.append(
                    dict(
                        pid=f'{sname}|{key}|{crop}|{"|".join(sorted((a, b)))}',
                        rk=(rank[idx[a]], rank[idx[b]]),
                        dtf=e.get('dtf'),
                        set=sname,
                        kind=kind,
                        burst=f'{sname}|{key}|{crop}',
                        iso=e['iso'],
                        pick=1 if pick == 'L' else -1,
                        s={c: (fa.get(c), fb.get(c)) for c, _ in COLS if '@' not in c},
                        lg=tuple(
                            f['logit_crop'] if f.get('logit_crop') is not None else f.get('lv3_logit') for f in (fa, fb)
                        ),  # the burst-order logit, also of a frame level v3 left unrated
                        unr=bool(
                            fa.get('lv3_unrated') or fb.get('lv3_unrated')
                        ),  # level v3: a frame left unrated, the pair is a tie
                    )
                )
    return recs


UNRATED = 'tie'  # --unrated: how a pair with a frame level v3 left unrated (no S) is scored: 'tie' = 0.5, 'logit' = ordered by logit_crop (a no-edge frame has one), 'logit-all' = also by the logit of a noise-limited frame (what ranking it would give)


def agree_vec(recs, col):
    """per record 1.0 agree, 0.0 disagree, nan no verdict -> array. A column named 'x@t' reads column x and counts an exact tie as 0.5
    (the Sharpness score S saturates at 100, so a tie is common); a missing reading is still no verdict. A pair with an unrated frame
    (level v3, record key unr) is a 0.5 tie in every column under UNRATED 'tie'; under 'logit' it is ordered by logit_crop (the burst
    order a no-edge frame keeps) in every column, and stays a tie when a frame has none (noise-limited); 'logit-all' also reads the logit
    of a noise-limited frame (lg), which the viewer does not rank"""
    tie = col.endswith('@t')
    col = col.split('@')[0]
    v = np.full(len(recs), np.nan)
    for i, r in enumerate(recs):
        if r.get('unr'):
            la, lb = (r['lg'] if UNRATED == 'logit-all' else r['s']['logit_crop']) if UNRATED != 'tie' else (None, None)
            if la is None or lb is None or la == lb:
                v[i] = 0.5  # level v3 (MAGPIE_LEVEL) left a frame unrated: the pair is a tie, never a flip
            else:
                v[i] = 1.0 if (la > lb) == (r['pick'] > 0) else 0.0
            continue
        sa, sb = r['s'][col]
        if sa is None or sb is None:
            continue
        if sa == sb:
            if tie:
                v[i] = 0.5
            continue
        v[i] = 1.0 if (sa > sb) == (r['pick'] > 0) else 0.0
    return v


def boot(bursts, num, den, draws, rng):
    """bootstrap over bursts: bursts = per-record burst index (0..B-1), num and den per-record arrays (0/1 and 0/1 counted) ->
    (point, lo, hi, n pairs); the burst is the resampling unit"""
    B = int(bursts.max()) + 1 if len(bursts) else 0
    n = np.bincount(bursts, weights=den, minlength=B)
    k = np.bincount(bursts, weights=num, minlength=B)
    if den.sum() == 0:
        return None
    pt = k.sum() / n.sum()
    ix = rng.integers(0, B, size=(draws, B))
    ns, ks = n[ix].sum(1), k[ix].sum(1)
    ok = ns > 0
    q = np.percentile(ks[ok] / ns[ok], [2.5, 97.5])
    return pt, q[0], q[1], int(n.sum())


def fmt(r):
    return '-' if r is None else f'{100 * r[0]:.1f} [{100 * r[1]:.1f}, {100 * r[2]:.1f}] (n {r[3]})'


def fmt_d(r):
    return '-' if r is None else f'{100 * r[0]:+.1f} [{100 * r[1]:+.1f}, {100 * r[2]:+.1f}]'


def stats(recs, draws, rng):
    """the markdown rows of one group of records: per column agreement with CI and the paired difference to logit_crop"""
    if not recs:
        return ['(no pairs)']
    bu = {b: i for i, b in enumerate(sorted({r['burst'] for r in recs}))}
    bi = np.array([bu[r['burst']] for r in recs])
    ref = agree_vec(recs, 'logit_crop')
    st = [r['s']['s_crop'] for r in recs if None not in r['s']['s_crop']]
    lines = [
        f'{len(recs)} decided pairs, {len(bu)} bursts; S ties: {sum(a == b for a, b in st)} of {len(st)} pairs with S on both frames',
        '',
        '| score | agreement % [95 % CI] | paired diff to Fusion crop, pts |',
        '|---|---|---|',
    ]
    for c, label in COLS:
        v = agree_vec(recs, c)
        m = ~np.isnan(v)
        a = boot(bi[m], v[m], np.ones(m.sum()), draws, rng)
        d = None
        if c != 'logit_crop':
            both = m & ~np.isnan(ref)
            if both.sum():
                d = boot(bi[both], v[both] - ref[both], np.ones(both.sum()), draws, rng)  # mean of the difference
        lines.append(f'| {label} | {fmt(a)} | {"" if c == "logit_crop" else fmt_d(d)} |')
    return lines


def empty_target(sets, roots, cache, draws, rng, near=40):
    """the Empty Target check of the scored crops -> (markdown lines, dict(withheld: [frame record], near: [frame record])).
    Per set and per ISO band: the frames read on their pair crop, how many the rule called empty (U under C_MIN) and how many it
    left undetermined (noisy), the withheld share, the decided pairs the rule takes out (a pair with a withheld frame has no Fusion
    verdict any more) and, on the pairs that remain, the agreement of the Fusion logit on the crop with the rule against with no
    frame withheld, with the paired difference and its burst-level bootstrap CI. A frame record names the frame, its crop in
    sensor px, ISO, state, L and U and whether the owner called it sharper in any decided pair. near: the `near` rated frames
    of all sets with the lowest L at or above C_MIN (the closest to being withheld)"""
    from field import emptytarget

    frames, rated = [], []
    for sname, groups in sets.items():
        for (key, crop), g in groups.items():
            e = cache.get(f'{sname}|{key}|{crop}')
            if not e:
                continue
            x0, y0, side = (int(v) for v in crop.split(','))
            win = {}
            for a, b, pick, _k in g['rows'].values():
                if pick != 'T':
                    win[a if pick == 'L' else b] = win.get(a if pick == 'L' else b, 0) + 1
            for n, f in zip(e['names'], e['frames']):
                if f.get('tg_state') is None:
                    continue
                dy, dx = g['reg'][n]
                rec = dict(
                    set=sname,
                    burst=f'{sname}|{key}|{crop}',
                    key=key,
                    name=n,
                    iso=e['iso'],
                    state=f['tg_state'],
                    L=f.get('tg_l'),
                    U=f.get('tg_u'),
                    box=[x0 + 2 * int(dx), y0 + 2 * int(dy), side],
                    sharper=win.get(n, 0),
                    path=find(roots, key, n, sname),
                )
                frames.append(rec)
                if not rec['state'] and rec['L'] is not None:
                    rated.append(rec)
    recs = pair_table(sets, cache)
    md = [
        f'frames: a frame read on its judged crop (Empty Target needs a crop of at least {emptytarget.MIN_PLANE} green-plane px and a Frame Noise line; '
        f'otherwise the rule abstains and the frame is rated). Empty: U under C_MIN {emptytarget.C_MIN}. Undetermined: noisy, L under C_MIN and U not.',
        '',
        '| set | ISO band | frames read | rule ran | empty | undetermined | withheld % of frames read | withheld picked sharper (frames) | decided pairs | pairs lost | agreement, rule | agreement, no rule | diff on remaining pairs, pts |',
        '|---|---|---|---|---|---|---|---|---|---|---|---|---|',
    ]
    ref, nr = 'logit_crop', 'logit_crop_nr'
    for sname in list(sets) + ['all']:
        for bn, lo, hi in (('all', 0, 10**9),) + BANDS:
            fs = [
                r
                for r in frames
                if (sname == 'all' or r['set'] == sname) and r['iso'] is not None and lo <= r['iso'] < hi
            ]
            if not fs:
                continue
            em = sum(r['state'] == emptytarget.STATE_EMPTY for r in fs)
            nz = sum(r['state'] == emptytarget.STATE_NOISY for r in fs)
            sh = sum(1 for r in fs if r['state'] and r['sharper'])
            rs = [
                r
                for r in recs
                if (sname == 'all' or r['set'] == sname) and r['iso'] is not None and lo <= r['iso'] < hi
            ]
            a_nr, a_rule = agree_vec(rs, nr), agree_vec(rs, ref)
            lost = int((~np.isnan(a_nr) & np.isnan(a_rule)).sum())
            keep = ~np.isnan(a_nr) & ~np.isnan(a_rule)
            ag = dg = None
            if keep.sum():
                bu = {b: i for i, b in enumerate(sorted({r['burst'] for r in rs}))}
                bi = np.array([bu[r['burst']] for r in rs])
                ag = boot(bi[keep], a_rule[keep], np.ones(keep.sum()), draws, rng)
                an = boot(bi[keep], a_nr[keep], np.ones(keep.sum()), draws, rng)
                dg = boot(bi[keep], a_rule[keep] - a_nr[keep], np.ones(keep.sum()), draws, rng)
            md.append(
                f'| {sname} | {bn} | {len(fs)} | {sum(r["L"] is not None for r in fs)} | {em} | {nz} | {100 * (em + nz) / len(fs):.2f} | {sh} | '
                f'{int((~np.isnan(a_nr)).sum())} | {lost} | {fmt(ag)} | {"-" if ag is None else fmt(an)} | {fmt_d(dg)} |'
            )
    wh = [r for r in frames if r['state']]
    rated.sort(key=lambda r: r['L'])
    return md, dict(withheld=wh, near=rated[:near])


def gap_curve(recs, draws, rng):
    """agreement of the Fusion logit on the crop against |gap|: quartile bands and cumulative thresholds -> lines"""
    ag = agree_vec(recs, 'logit_crop')
    gp = np.array(
        [
            abs(r['s']['logit_crop'][0] - r['s']['logit_crop'][1])
            if ag[i] == ag[i] and None not in r['s']['logit_crop']
            else np.nan
            for i, r in enumerate(recs)
        ]
    )
    m = ~np.isnan(ag) & ~np.isnan(gp)  # a tie with an unrated frame has no gap
    if m.sum() < 8:
        return ['(too few pairs)']
    bu = {b: i for i, b in enumerate(sorted({r['burst'] for r in recs}))}
    bi = np.array([bu[r['burst']] for r in recs])
    q = np.percentile(gp[m], [0, 25, 50, 75, 100])
    lines = ['| |gap| band (logit) | agreement % [95 % CI] |', '|---|---|']
    for k in range(4):
        sel = m & (gp >= q[k]) & ((gp < q[k + 1]) if k < 3 else (gp <= q[k + 1]))
        lines.append(
            f'| {q[k]:.2f} to {q[k + 1]:.2f} | {fmt(boot(bi[sel], ag[sel], np.ones(sel.sum()), draws, rng))} |'
        )
    lines += ['', '| gap at least | share of pairs kept % | agreement % [95 % CI] |', '|---|---|---|']
    for t in (0, 1, 2, 3, 4, 6, 8):
        sel = m & (gp >= t)
        if sel.sum() >= 8:
            lines.append(
                f'| {t} | {100 * sel.sum() / m.sum():.0f} | {fmt(boot(bi[sel], ag[sel], np.ones(sel.sum()), draws, rng))} |'
            )
    return lines


SCENE_GAP_MIN = 0.4  # minutes of capture-time gap between two bursts of a set that start a new scene (no scene id exists; 0.4 min gives H 6 and C 11 scenes, the counts of the handoff note)


def assign_scenes(recs, gap_min=SCENE_GAP_MIN):
    """adds rec['scene'] in place: per set, the bursts sorted by the capture time of their pairs' frames (SubSecDateTimeOriginal, dtf of the
    cache) are chained into a scene while the gap to the previous burst is under gap_min minutes; a burst with no time is its own scene.
    Returns {set: number of scenes}. This is an inference (no scene labels exist), stated as such wherever it is used"""
    import datetime

    def t(x):
        try:
            return datetime.datetime.strptime(
                x[:19], '%Y-%m-%dT%H:%M:%S' if 'T' in x else '%Y:%m:%d %H:%M:%S'
            ).timestamp()
        except (ValueError, TypeError):
            return None

    out = {}
    for sname in sorted({r['set'] for r in recs}):
        bt = {}
        for r in recs:
            if r['set'] == sname:
                bt.setdefault(r['burst'], t(r['dtf']) if r.get('dtf') else None)
        timed = sorted((v, b) for b, v in bt.items() if v is not None)
        sid, n, prev = {}, 0, None
        for v, b in timed:
            if prev is None or v - prev > 60 * gap_min:
                n += 1
            sid[b] = f'{sname}{n}'
            prev = v
        for b, v in bt.items():
            if v is None:
                n += 1
                sid[b] = f'{sname}{n}'
        out[sname] = len(set(sid.values()))
        for r in recs:
            if r['set'] == sname:
                r['scene'] = sid[r['burst']]
    return out


def unit_idx(recs, key):
    """per-record integer index of the bootstrap unit r[key] ('burst' or 'scene')"""
    u = {b: i for i, b in enumerate(sorted({r[key] for r in recs}))}
    return np.array([u[r[key]] for r in recs])


def top5_mask(recs):
    """per record: both frames of the pair are in the top 5 of their burst by the Fusion logit on the crop (this commit's own ranking)"""
    return np.array([max(r['rk']) < 5 for r in recs])


def compare(recs, recs0, l1, l0, draws, rng):
    """markdown lines comparing two commits scored on the same picks: recs (commit l1, the step) and recs0 (commit l0, the baseline).
    Pairs are matched by pid; the rankings are the in-burst P(D < 3 px) (logit_crop, p_blur3) and the shown score S (s_crop, ties 0.5).
    1. the Ground Truth Fusion Order Stability layout (docs/RULES.md): all pairs, and Top-5 = pairs whose two frames are both in the top 5 of
       their burst by the ranking logit_crop of the BASELINE (the definition that reproduces 1089/1478 and 225/258 on the merged11z cache);
       a flip is a pair whose frame order reversed between the commits, +better toward the owner's pick, -worse away from it.
    2. per set (C split into full and gap) and per ISO band: agreement of both commits, paired difference (l1 minus l0) with a burst-level
       and a scene-level bootstrap 95 % CI, and the number of S ties"""
    m0 = {r['pid']: r for r in recs0}
    pr = [(r, m0[r['pid']]) for r in recs if r['pid'] in m0]
    r1 = [a for a, b in pr]
    r0 = [b for a, b in pr]
    md = [f'{len(pr)} pairs matched of {len(recs)} ({l1}) and {len(recs0)} ({l0}) decided pairs', '']
    t0, t1 = top5_mask(r0), top5_mask(r1)
    for name, col in (('p_blur3 (logit_crop)', 'logit_crop'), ('S (s_crop, ties 0.5)', 's_crop@t')):
        a1, a0 = agree_vec(r1, col), agree_vec(r0, col)
        ok = ~np.isnan(a1) & ~np.isnan(a0)
        c = col.split('@')[0]
        d1 = np.array([(x['s'][c][0] - x['s'][c][1]) if None not in x['s'][c] else np.nan for x in r1])
        d0 = np.array([(x['s'][c][0] - x['s'][c][1]) if None not in x['s'][c] else np.nan for x in r0])
        flip = (
            ok & ~np.isnan(d1) & ~np.isnan(d0) & (np.sign(d1) != np.sign(d0))
        )  # a tie with an unrated frame is no flip
        better, worse = flip & (a1 > a0), flip & (a1 < a0)
        md += [
            f'### Ground Truth Fusion Order Stability, ranking by {name}',
            '',
            '| Step | All Pairs Agreement | All Pairs Flips vs Baseline | Top-5 Pairs Agreement (baseline top 5) | Top-5 Flips vs Baseline | Top-5 Agreement (own top 5) |',
            '| :--- | :--- | :--- | :--- | :--- | :--- |',
        ]
        n = int(ok.sum())
        for lab, a, own in ((l0, a0, t0), (l1, a1, t1)):
            sel = ok & t0
            sel_own = ok & own
            fl = (
                '0 (0.00%)'
                if a is a0
                else f'{int(flip.sum())} ({100 * flip.sum() / n:.2f}%) (+{int(better.sum())}, -{int(worse.sum())})'
            )
            tf = flip & t0
            tfl = (
                '0 (0.00%)'
                if a is a0
                else f'{int(tf.sum())} ({100 * tf.sum() / sel.sum():.2f}%) (+{int((better & t0).sum())}, -{int((worse & t0).sum())})'
            )
            md.append(
                f'| {lab} | {a[ok].sum():g}/{n} ({100 * a[ok].mean():.2f}%) | {fl} | {a[sel].sum():g}/{int(sel.sum())} ({100 * a[sel].mean():.2f}%) | {tfl} | '
                f'{a[sel_own].sum():g}/{int(sel_own.sum())} ({100 * a[sel_own].mean():.2f}%) |'
            )
        md.append('')
    sc = assign_scenes(r1)
    assign_scenes(r0)
    md += [f'Scenes inferred (capture-time chain, gap under {SCENE_GAP_MIN} min): {sc}', '']
    groups = []
    for sname in sorted({r['set'] for r in r1}):
        groups.append((sname, [i for i, r in enumerate(r1) if r['set'] == sname]))
        if sname == 'C':
            for kd in ('full', 'gap'):
                groups.append((f'C-{kd}', [i for i, r in enumerate(r1) if r['set'] == 'C' and r['kind'] == kd]))
    groups.append(('all', list(range(len(r1)))))
    md += [
        '### Per set and ISO band (agreement %, paired difference in points; CI: bootstrap over bursts | over inferred scenes; 2000 draws)',
        '',
        '| set | ISO band | ranking | pairs | S ties | l0 agreement | l1 agreement | diff l1 - l0 [burst CI] | [scene CI] |',
        '|---|---|---|---|---|---|---|---|---|',
    ]
    for gname, ix in groups:
        for bn, lo, hi in (('all', 0, 10**9),) + BANDS:
            jx = [i for i in ix if r1[i]['iso'] is not None and lo <= r1[i]['iso'] < hi]
            if not jx:
                continue
            s1, s0 = [r1[i] for i in jx], [r0[i] for i in jx]
            ties = sum(1 for x in s1 if None not in x['s']['s_crop'] and x['s']['s_crop'][0] == x['s']['s_crop'][1])
            ties0 = sum(1 for x in s0 if None not in x['s']['s_crop'] and x['s']['s_crop'][0] == x['s']['s_crop'][1])
            bi, si = unit_idx(s1, 'burst'), unit_idx(s1, 'scene')
            for name, col in (('p_blur3', 'logit_crop'), ('S', 's_crop@t')):
                a1, a0 = agree_vec(s1, col), agree_vec(s0, col)
                ok = ~np.isnan(a1) & ~np.isnan(a0)
                if not ok.sum():
                    continue
                one = np.ones(ok.sum())
                x1 = boot(bi[ok], a1[ok], one, draws, rng)
                x0 = boot(bi[ok], a0[ok], one, draws, rng)
                db = boot(bi[ok], a1[ok] - a0[ok], one, draws, rng)
                ds = boot(si[ok], a1[ok] - a0[ok], one, draws, rng)
                tie = f'{ties0}->{ties}' if name == 'S' else ''
                md.append(
                    f'| {gname} | {bn} | {name} | {int(ok.sum())} | {tie} | {fmt(x0)} | {fmt(x1)} | {fmt_d(db)} | {fmt_d(ds)} |'
                )
    return md


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--set', action='append', required=True, help='NAME=picks.csv')
    ap.add_argument('--root', action='append', default=[])
    ap.add_argument('--out', required=True)
    ap.add_argument(
        '--empty-target', action='store_true', help='add the Empty Target check table and write empty_target.json'
    )
    ap.add_argument(
        '--base-scores',
        help='scores.json of another commit scored on the same picks: adds the two-commit comparison section',
    )
    ap.add_argument(
        '--labels', default='step,baseline', help='LABEL1,LABEL0 of this run and --base-scores for the comparison'
    )
    ap.add_argument(
        '--no-tables', action='store_true', help='skip the per-score tables of the run (keep the comparison)'
    )
    ap.add_argument(
        '--unrated',
        choices=('tie', 'logit', 'logit-all'),
        default='tie',
        help="level v3: a pair with an unrated frame is a 0.5 tie (tie), ordered by logit_crop (logit, as shipped) or also by the logit of noise-limited frames (logit-all, a what-if)",
    )
    ap.add_argument('--sample', type=int, default=1, help='keep every Nth burst of each set (a timing run)')
    ap.add_argument('--draws', type=int, default=2000)
    ap.add_argument('--seed', type=int, default=1)
    a = ap.parse_args()
    global UNRATED
    UNRATED = a.unrated
    roots = list(a.root)  # MAGPIE_RAWS is no longer added: it is a shared root that can hand back another card's frame
    if any('=' not in r for r in roots):
        print('note: unscoped roots in use; file numbers repeat across cards, prefer SET=DIR roots')
    os.makedirs(a.out, exist_ok=True)
    sets = {}
    for s in a.set:
        name, path = s.split('=', 1)
        sets[name] = read_picks(path, name)
        if a.sample > 1:
            sets[name] = dict(list(sets[name].items())[:: a.sample])
        print(f'{name}: {len(sets[name])} bursts, {sum(len(g["rows"]) for g in sets[name].values())} frame pairs')
    cache = score_all(sets, roots, os.path.join(a.out, 'scores.json'))
    for sname in sets:  # the capture-date range of the scored bursts of each set: a wrong card shows up as an odd date
        ds = sorted(e['dt'] for k, e in cache.items() if k.split('|')[0] == sname and e.get('dt'))
        print(f'{sname}: capture dates {ds[0]} .. {ds[-1]}' if ds else f'{sname}: no capture dates')
    recs = pair_table(sets, cache)
    rng = np.random.default_rng(a.seed)
    md = [
        '# Pair Rating validator (research tool 2026-10-17)',
        '',
        f'Human answers, {len(recs)} decided pairs; bootstrap unit: the burst, {a.draws} draws.',
        '',
    ]
    rt = retest(sets)
    if any(v['n'] for v in rt.values()):
        md += [
            '## Test-retest (repeat rows of mode gapval2)',
            '',
            '| set | repeated pairs | same | flipped | cannot-tell involved |',
            '|---|---|---|---|---|',
        ]
        md += [f'| {n} | {v["n"]} | {v["same"]} | {v["flip"]} | {v["tie"]} |' for n, v in rt.items() if v['n']]
        md += [
            '',
            'A flipped repeat: its answer is the one in force for the pair. A repeat answered cannot-tell leaves the pair out of the agreement count.',
            '',
        ]
    if a.empty_target:
        em, fr = empty_target(sets, roots, cache, a.draws, rng)
        md += ['## Empty Target check (runtime rule on the judged crops)', '', *em, '']
        with open(os.path.join(a.out, 'empty_target.json'), 'w', encoding='utf-8') as f:
            json.dump(fr, f)
    if a.base_scores:
        with open(a.base_scores, encoding='utf-8') as f:
            cache0 = json.load(f)
        l1, l0 = a.labels.split(',')
        md += [f'## Comparison {l1} vs {l0}', '', *compare(recs, pair_table(sets, cache0), l1, l0, a.draws, rng), '']
    groups = [(n, [r for r in recs if r['set'] == n]) for n in sets] + [('all sets', recs)]
    for n, rs in [] if a.no_tables else groups:
        md += [f'## {n}', '', *stats(rs, a.draws, rng), '']
        for bn, lo, hi in BANDS:
            sub = [r for r in rs if r['iso'] is not None and lo <= r['iso'] < hi]
            if sub:
                md += [f'### {n}, ISO {bn}', '', *stats(sub, a.draws, rng), '']
        md += [f'### {n}: Fusion logit on the crop, agreement against |gap|', '', *gap_curve(rs, a.draws, rng), '']
    with open(os.path.join(a.out, 'validate.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(md))
    print('\n'.join(md))


if __name__ == '__main__':
    main()
