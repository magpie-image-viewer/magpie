"""THROWAWAY: list the test frames with owner grade, main level, path and readings (look before fitting)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testload as T

rows = T.load()
n_own = sum(1 for r in rows if r['own'])
print(len(rows), 'frames', n_own, 'graded')
for r in sorted(rows, key=lambda r: (r['sub'], r['key'])):
    if not r['rated']:
        print(r['key'], 'unrated', r['why'])
        continue
    f = r['feats']
    o = r['own'] or {}
    print(
        f"{r['key']:28s} {o.get('grade', '-'):7s} {o.get('tags', ''):9s} {r['level']:8s} S={r['score']:5.1f} edge={int(r['has_edge'])} "
        f"usb={r['u_sb']:5.2f} uabs={r['u_abs']:5.2f} L={r['L']:5.2f} airy={r['airy']:4.2f} ew={f.get('ew_state')} s={f.get('ew_s')} "
        f"xE={f.get('x_E')} p={f.get('fa_p')} t75={f.get('fa_tile75')} tiles={f.get('fa_tiles')} es={f.get('es_n50')} cut={r['extra'].get('raw_cut')} "
        f"box={r['extra'].get('box_w')} iso={r['extra'].get('iso')} cap={'M' if r['motion'] else ''}{'N' if r['capped'] and not r['motion'] else ''}"
    )
