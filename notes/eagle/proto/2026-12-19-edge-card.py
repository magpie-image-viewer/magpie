#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-12-19). The Info panel's "Edge crispness" card: what it should band.
# Today (viewer EV_CARDS 'edge'): the mean z of merged.explain's fa_p and fa_tile75 terms (the merged-era MAIN standardisation of the
# Box Edges inputs), banded at z +1 / 0 / -1. Level v3 does not read that z, so a frame at S 100 can read "average crispness".
# Proposed (E1): band the level's own blur over the limit, e = u - u_lim (log2 sensor px, BEFORE the smear cap), at the level cuts
# log2(100/74) = 0.434, log2(100/45) = 1.152, log2(100/28) = 1.837, so the card agrees with the level by construction (except a
# smear-capped frame, which the sentence explains), and word it by what set u (levelv3.breakdown binding and weights): the RAW Edge
# Width alone, the edges of the target (Box Edges weight >= 0.5) or mostly fine texture (Spectral Cutoff / RAW Detail).
# Why not a single reading: each reading's own scatter in u (sd / b) is ~1.1 (Box Edges), ~1.36 (RAW Edge Width), ~1.2 (Spectral
# Cutoff) log2 px at Ln 0, wider than a band (0.72 log2 px); only the combined u (posterior sd ~0.45-0.65) is narrower.
# usage: python 2026-12-19-edge-card.py --tree TREE --scores scores.json   (a scores.json of 2026-12-19-sublimit-run.py: '_feat' per frame)
import argparse
import json
import math
import os
import sys

ap = argparse.ArgumentParser()
ap.add_argument('--tree', required=True)
ap.add_argument('--scores', required=True)
a = ap.parse_args()
sys.path.insert(0, os.path.join(a.tree, '.claude', 'skills', 'magpie-harness', 'scripts'))
import _mh  # noqa: E402

_mh.load_env()
_mh.use_tree(a.tree)
from field import levelv3 as L3, merged  # noqa: E402

CUTS = tuple(math.log2(100.0 / b) for b in L3.BANDS)  # 0.434, 1.152, 1.837 log2 px: the level cuts as e = u - u_lim
KEYS = ('strong', 'good', 'neutral', 'weak')
WORD = ('crisp', 'fairly crisp', 'soft', 'very soft')  # the level's own words, one per band


def old_band(feats):
    """today's card: mean z of explain()'s fa_p and fa_tile75 terms, bands at +1 / 0 / -1 (viewer EV_BANDS)"""
    ex = merged.explain(feats)
    ts = [next((t for t in ex['terms'] if t['name'] == k), None) for k in ('fa_p', 'fa_tile75')]
    if None in ts or any(t['z'] is None for t in ts):
        return None, None
    z = sum(t['z'] for t in ts) / 2
    return z, ('strong' if z >= 1 else 'good' if z >= 0 else 'neutral' if z >= -1 else 'weak')


def band_of(e):
    """the card band of e = u - u_lim (log2 sensor px): the level band the score would have without a cap"""
    for i, c in enumerate(CUTS):
        if e < c:
            return i
    return 3


def edge_card(feats):
    """E1: dict(band (strong..weak or None), sentence, e, source) of one frame, from level v3 only (display only)"""
    smear = bool(merged.motion_smear(feats))
    bd = L3.breakdown(feats, smear)
    r = bd['level']
    if r['S'] is None or r['u'] is None:  # unrated: no bar, the reason in words
        if r['state'] == 'not-measurable':
            return dict(band=None, e=None, source='unrated', sentence='No edge or fine detail clear enough to measure.')
        if r['state'] == 'noise-limited':
            return dict(
                band=None, e=None, source='unrated', sentence='Edges cannot be told from the noise at this noise level.'
            )
        return dict(band=None, e=None, source='unrated', sentence='No edge reading.')
    e = r['u'] - r['u_lim']  # pre-cap
    i = band_of(e)
    rows = bd['rows']
    if bd['binding'] == 'ew':
        src = 'ew'
        ew = feats.get('ew_s')
        at = ew is not None and ew <= 0.40 + 1e-9
        s = f"The crispest edges are {WORD[i]}" + (
            ' (edge width at the 0.40 px floor).' if at else f' (edge width {ew:.2f} px).'
        )
    elif (rows['be']['w'] or 0.0) >= 0.5:
        src = 'be'
        s = f'The target edges are {WORD[i]}.'
    elif rows['be']['sd_u'] is not None:  # Box Edges reads, but the cutoff (fine texture) carries most of the weight
        src = 'mixed'
        s = f'The target edges and fine texture read {WORD[i]}.'
    else:  # no Box Edges tile: a texture-only target
        src = 'texture'
        s = f'Few clean edges: the fine texture reads {WORD[i]}.'
    if r['capped']:
        s += ' Motion smear holds the level lower.'
    return dict(band=KEYS[i], e=e, source=src, sentence=s, level=L3.BANDS and r['S'], capped=r['capped'])


def level_key(S):
    return KEYS[next((k for k, b in enumerate(L3.BANDS) if S >= b), 3)]


cache = json.load(open(a.scores))
rows = []
for ck, ent in cache.items():
    for nm, f in zip(ent['names'], ent['frames']):
        ft = f.get('_feat')
        if not ft:
            continue
        z, ob = old_band(ft)
        c = edge_card(ft)
        bd = L3.breakdown(ft, bool(merged.motion_smear(ft)))
        rb = bd['rows']['be']
        m_be = rb['m']
        e_be = None if m_be is None else m_be - bd['level']['u_lim']
        rows.append(
            dict(
                burst=ck,
                name=nm,
                iso=ent.get('iso'),
                S=f.get('s_crop'),
                lvl=None if f.get('s_crop') is None else level_key(f['s_crop']),
                z=z,
                old=ob,
                new=c['band'],
                src=c['source'],
                sent=c['sentence'],
                e=c['e'],
                capped=c.get('capped'),
                ew=ft.get('ew_s'),
                t75=ft.get('fa_tile75'),
                w_be=rb['w'],
                e_be=e_be,
                sd_be=rb['sd_u'],
                be_band=None if e_be is None else KEYS[band_of(e_be)],
            )
        )
json.dump(rows, open(os.path.join(os.path.dirname(a.scores), 'edge_card_rows.json'), 'w'), indent=0)
shown = [
    r for r in rows if r['lvl'] in ('strong', 'good')
]  # the card shows for Sharp / Probably sharp (and Unsure, wrongpart)
print('frames', len(rows), 'rated', sum(r['S'] is not None for r in rows), 'shown (Sharp/Probably sharp)', len(shown))
for nm, sel in (('all rated', [r for r in rows if r['S'] is not None]), ('shown', shown)):
    print(f'-- {nm}: n {len(sel)}')
    print(
        '  old band == level', sum(r['old'] == r['lvl'] for r in sel), ' old none', sum(r['old'] is None for r in sel)
    )
    print(
        '  new band == level',
        sum(r['new'] == r['lvl'] for r in sel),
        ' (capped frames:',
        sum(bool(r['capped']) for r in sel),
        ')',
    )
    print(
        '  Box Edges alone (m_be - u_lim at the cuts) == level',
        sum(r['be_band'] == r['lvl'] for r in sel),
        ' of',
        sum(r['be_band'] is not None for r in sel),
    )
    print(
        '  old != new',
        sum(r['old'] != r['new'] for r in sel),
        ' old above new',
        sum(r['old'] is not None and KEYS.index(r['old']) < KEYS.index(r['new']) for r in sel),
        ' old below new',
        sum(r['old'] is not None and KEYS.index(r['old']) > KEYS.index(r['new']) for r in sel),
    )
    print('  sources', {s: sum(r['src'] == s for r in sel) for s in ('ew', 'be', 'mixed', 'texture')})
    print(
        '  new != level and not capped',
        [(r['name'], r['S'], r['new'], r['lvl']) for r in sel if r['new'] != r['lvl'] and not r['capped']],
    )
    tr = {}
    for r in sel:
        tr[(r['old'], r['new'])] = tr.get((r['old'], r['new']), 0) + 1
    print('  old -> new', sorted(((str(k[0]), k[1]), v) for k, v in tr.items()))
sel = [r for r in rows if r['S'] is not None]
up = [r for r in sel if r['old'] in ('neutral', 'weak') and r['new'] == 'strong']
dn = [r for r in sel if r['old'] == 'strong' and r['new'] in ('neutral', 'weak')]
dn2 = [r for r in sel if r['old'] in ('strong', 'good') and KEYS.index(r['new']) > KEYS.index(r['old'])]
for lab, L in (
    ('old neutral/weak -> new strong', up),
    ('old strong -> new neutral/weak', dn),
    ('old strong/good -> new lower', dn2),
):
    print(lab, len(L))
    for r in sorted(L, key=lambda r: r['iso'] or 0)[:3]:
        print(
            '   ',
            r['burst'][:70],
            r['name'],
            'ISO',
            r['iso'],
            'S',
            round(r['S'], 1),
            'z',
            None if r['z'] is None else round(r['z'], 2),
            'e',
            round(r['e'], 2),
            'src',
            r['src'],
            'ew',
            r['ew'],
            't75',
            r['t75'],
            'w_be',
            None if r['w_be'] is None else round(r['w_be'], 2),
            '|',
            r['sent'],
        )
un = [r for r in rows if r['S'] is None]
print('unrated', len(un), {s: sum(r['sent'] == s for r in un) for s in {r['sent'] for r in un}})
print(
    'sd_u Box Edges alone: median',
    sorted(r['sd_be'] for r in rows if r['sd_be'])[len([r for r in rows if r['sd_be']]) // 2],
)
