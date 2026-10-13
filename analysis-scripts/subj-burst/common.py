# throwaway spike, 2026-10-15 (subj-burst). Shared loaders for the per-burst subject spike. numpy + pandas only.
"""Loaders for sets G, N, P: one frame table per set with the AF-field row, the human label and the cached
Subject results of the per-frame run (eagle-b46/subj_batch.py). Paths come from MAGPIE_DATA (the magpie-data folder, must be set) / MAGPIE_RAWS."""

import csv
import json
import os

import pandas as pd

DATA = os.environ['MAGPIE_DATA']
SCR = os.path.join(DATA, '_scratch')
OUT = os.path.join(SCR, 'subj-burst')
RAWS = os.environ.get('MAGPIE_RAWS', '')
ISO_BANDS = (('<1600', 0, 1600), ('1600-5000', 1600, 5001), ('>=6400', 5001, 10**9))


def key_of(path):
    return (os.path.basename(os.path.dirname(path)), os.path.basename(path))


def band(iso):
    for nm, lo, hi in ISO_BANDS:
        if lo <= iso < hi:
            return nm
    return None


def cached_a(jsonl):
    """(dir, file) -> the cached per-frame result row of subj_batch.py"""
    out = {}
    if os.path.exists(jsonl):
        for line in open(jsonl):
            o = json.loads(line)
            out[key_of(o['path'])] = o
    return out


def frame_path(path):
    """the CR3 under the current layout (the tables store the layout of their day)"""
    if os.path.exists(path):
        return path
    base, d = os.path.basename(path), os.path.basename(os.path.dirname(path))
    for sub in (('shoots', 'park1', d), ('shoots', d), (d,), ('park1', d)):
        p = os.path.join(RAWS, *sub, base)
        if os.path.exists(p):
            return p
    return None


def load_set(name):
    """-> DataFrame with columns path (usable), dir, file, burst (str, unique per set), iso, grade (human, G/N),
    af (the af_field row as dict), a_* the cached per-frame run. For P also item, u_log2, grade_human."""
    if name in ('G', 'N'):
        t = pd.read_csv(os.path.join(SCR, 'nn-design', 'tables', name + '.csv'))
        af = pd.read_csv(
            os.path.join(
                SCR, 'nn-design', 'af' if name == 'G' else os.path.join('..', 'eagle-b46', 'af_nm'), 'frames.csv'
            ),
            low_memory=False,
        )
        ca = cached_a(os.path.join(SCR, 'eagle-b46', 'subj854.jsonl' if name == 'G' else 'subjNM.jsonl'))
        rows = []
        amap = {(str(r['dir']), str(r['file'])): r for r in af.to_dict('records')}
        dirs = sorted({k[0] for k in amap})
        for r in t.to_dict('records'):
            k = key_of(r['path'])
            if name == 'N':  # the N table names the burst; the AF rows sit in the numbered link folders
                k = next(d for d in dirs if '-' + r['burst'] + '-iso' in d), k[1]
            a = amap.get(k)
            p = frame_path(r['path'])
            c = ca.get(k) or {}
            rows.append(
                dict(
                    path=p,
                    orig=r['path'],
                    dir=k[0],
                    file=k[1],
                    burst=name + ':' + r['burst'],
                    iso=r['iso'],
                    grade=r['grade'],
                    af=a,
                    a_src=c.get('src'),
                    a_p=c.get('subj_p'),
                    a_level=c.get('subj_level'),
                    a_zone=c.get('zone'),
                    box_w=r.get('box_w'),
                )
            )
        return pd.DataFrame(rows)
    # P
    U = [r for r in csv.DictReader(open(os.path.join(SCR, 'r1-weights', 'frames_u.csv'))) if r['in_fits'] == '1']
    S = json.load(open(os.path.join(DATA, 'pair-sets', 'rate-2026-10.json')))['bursts']
    af = pd.read_csv(os.path.join(SCR, 'r1-weights', 'af', 'frames.csv'), low_memory=False)
    amap = {(str(r['dir']), str(r['file'])): r for r in af.to_dict('records')}
    ca = cached_a(os.path.join(SCR, 's1-term', 'subjP.jsonl'))
    rows = []
    for r in U:
        it = S[int(r['item']) - 1]
        path = next(f['path'] for f in it['frames'] if os.path.basename(f['path']) == r['frame'])
        k = key_of(path)
        a = amap.get(k)
        c = ca.get(k) or {}
        rows.append(
            dict(
                path=frame_path(path),
                orig=path,
                dir=k[0],
                file=k[1],
                burst='P:' + r['item'],
                iso=float(a['iso']) if a else float('nan'),
                item=r['item'],
                u_log2=float(r['u_log2']),
                grade=r['grade_human'],
                af=a,
                a_src=c.get('src'),
                a_p=c.get('subj_p'),
                a_level=c.get('subj_level'),
                a_zone=c.get('zone'),
            )
        )
    return pd.DataFrame(rows)


def no_single(a):
    """True when the frame has no single camera AF box (af_mode != 'single' or no single box in af_boxes / mbox)"""
    if a is None:
        return True
    if str(a.get('af_mode')) != 'single':
        return True
    return not (a.get('box_cx') == a.get('box_cx'))  # NaN: no single box


def bursts(name):
    """-> list of dict(key, frames=[dict(path, file, dir, af)], labelled=set of file names) in burst order: the whole
    burst (every frame of it, as the viewer tracks it), ordered by capture index; frames without a readable file are dropped"""
    d = load_set(name)
    out = []
    if name == 'P':
        S = json.load(open(os.path.join(DATA, 'pair-sets', 'rate-2026-10.json')))['bursts']
        af = pd.read_csv(os.path.join(SCR, 'r1-weights', 'af', 'frames.csv'), low_memory=False)
        amap = {(str(r['dir']), str(r['file'])): r for r in af.to_dict('records')}
        for item in sorted({int(x) for x in d['item']}):
            fr = []
            for f in S[item - 1]['frames']:
                k = key_of(f['path'])
                p = frame_path(f['path'])
                if p:
                    fr.append(dict(path=p, file=k[1], dir=k[0], af=amap.get(k)))
            lab = set(d[d['item'] == str(item)]['file'])
            out.append(dict(key=f'P:{item}', frames=fr, labelled=lab))
        return out
    if name == 'G':
        af = pd.read_csv(os.path.join(SCR, 'nn-design', 'af', 'frames.csv'), low_memory=False)
    else:
        af = pd.read_csv(os.path.join(SCR, 'eagle-b46', 'af_nm', 'frames.csv'), low_memory=False)
    d['bn'] = [a['burst'] if a is not None else -1 for a in d.af]
    for (key0, bn), g in d.groupby(['burst', 'bn'], sort=False):  # the viewer's burst is the af_field burst
        if bn < 0:
            continue
        key = key0 if d[d.burst == key0].bn.nunique() == 1 else f'{key0}#{bn}'
        dd = g.iloc[0]['dir']
        rows = af[(af['dir'].astype(str) == dd) & (af['burst'] == bn)].sort_values('i')
        fr = []
        for r in rows.to_dict('records'):
            if name == 'G':
                p = frame_path(os.path.join(RAWS, 'park1', dd, r['file']))
            else:
                p = os.path.join(SCR, 'rate-viewer', 'raws', dd, r['file'])
                p = p if os.path.exists(p) else None
            if p:
                fr.append(dict(path=p, file=r['file'], dir=dd, af=r))
        out.append(dict(key=key, frames=fr, labelled=set(g['file'])))
    return out
