"""Inventory: settings per file, blocks in time order, per-block takeoffs, type mix, z_head, DOF.
usage: python3 inv.py [batch ...]"""

import sys, collections, numpy as np
from lib import *

bs = sys.argv[1:] or ['batch13']
for b in bs:
    rows = load([b])
    rows.sort(key=lambda r: r['time'])
    print(f'==== {b}: {len(rows)} ok stills')
    c = collections.Counter(
        (
            r['ServoAFCharacteristics'],
            r['AFTrackingSensitivity'],
            r['AFAccelDecelTracking'],
            r['CaseAutoSetting'],
            r['fnum'],
            r['fl'],
            r['AFAreaMode'],
            r['WholeAreaTracking'],
            r['SubjectToDetect'],
            r['EyeDetection'],
            r['ContinuousDrive'],
            r['mirror'],
            r['hold_mode'],
        )
        for r in rows
    )
    for k, v in c.items():
        print('  ', v, k)
    tk = group(rows)
    order = sorted(tk.items(), key=lambda kv: min(r['time'] for r in kv[1]))
    # blocks: consecutive takeoffs with the same (TS, AD, fnum, mirror, hold)
    blocks = []
    for k, seq in order:
        r = seq[0]
        key = (r['AFTrackingSensitivity'], r['AFAccelDecelTracking'], r['fnum'], r['mirror'], r['hold_mode'])
        if not blocks or blocks[-1]['key'] != key:
            blocks.append(dict(key=key, tks=[]))
        blocks[-1]['tks'].append(seq)
    print(f'  {len(tk)} takeoffs, {len(blocks)} blocks')
    print(
        '  blk  TS  AD  f    mir hold ntk  stills  first..last file         t0..t1                     types (wa zz sg da ho st)  zhead  DOF  turn'
    )
    for i, bl in enumerate(blocks):
        seqs = bl['tks']
        allr = [r for s in seqs for r in s]
        types = collections.Counter(int(s[0]['scen']) for s in seqs)
        zh = np.nanmedian([fl(r, 'z_head_mm') for r in allr if int(r['t_ms']) >= 0])
        dof = np.nanmedian([fl(r, 'dof_mm') for r in allr if int(r['t_ms']) >= 0])
        turn = np.nanmedian([fl(r, 'screen_turn') for r in allr])
        f0 = min(r['file'] for r in allr)
        f1 = max(r['file'] for r in allr)
        t0 = min(r['time'] for r in allr)[11:19]
        t1 = max(r['time'] for r in allr)[11:19]
        ty = ' '.join(f'{types.get(s, 0):2d}' for s in (11, 12, 13, 14, 15, 16))
        print(
            f'  {i:3d} {bl["key"][0]:>3} {bl["key"][1]:>3} {bl["key"][2]:>4} {bl["key"][3]:>3} {bl["key"][4]:>3} {len(seqs):4d} {len(allr):6d}  {f0}..{f1}  {t0}..{t1}  {ty}  {zh:6.0f} {dof:5.1f} {turn:6.1f}'
        )
