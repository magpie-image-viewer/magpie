"""THROWAWAY prototype code (research spike, branch sparrow-fallback-recal): does a frame's level depend on the other frames of its burst?

Reads eagle's stored per-frame features of the whole 1/120 s 70-200 card (magpie-data/eagle-card2/card.json, the single-box supplement
card_digital.json, bursts as bursts*.json; the features are the runtime's own feats, the card is no longer mounted) and runs this
worktree's field.merged.burst_explain twice per frame: over its real burst, and alone (a burst of one frame: C = 0, the frame's own
values as the burst medians). Frames with a target-state (no target) are left out, as in eagle's d_levels.py. Writes cardshift.json
(per frame: ids, burst, path, S and level in the burst and alone, u_abs both ways). usage: python cardshift.py OUT.json"""

import json
import math
import os
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import fbcommon as FB  # noqa: E402

from field import merged  # noqa: E402

E = os.environ.get('EAGLE_CARD2', '/home/yaro/personal-repos/r52-viewer/magpie-data/eagle-card2')
SETS = (('card', 'card.json', 'bursts.json'), ('digital', 'card_digital.json', 'bursts_digital.json'))
LV = ('sharp', 'likely', 'soft', 'vsoft')


def lvi(name):
    name = (name or '').replace('very soft', 'vsoft').replace('verysoft', 'vsoft')
    return LV.index(name) if name in LV else -1


def main():
    out = {}
    for tag, cf, bf in SETS:
        rows = [r for r in json.load(open(os.path.join(E, cf))) if 'err' not in r]
        bursts = json.load(open(os.path.join(E, bf)))
        by = defaultdict(list)
        for r in rows:
            if not r['feats'].get('tg_state'):
                by[bursts[r['id']]].append(r)
        for b, rs in by.items():
            fs = [r['feats'] for r in rs]
            eb = merged.burst_explain(fs)
            for r, f, e in zip(rs, fs, eb):
                if not e or e.get('model') != 'main':
                    continue
                a = merged.burst_explain([f])[0]
                ok, _s = FB.edge_path(f)
                out[f'{tag}:{r["id"]}'] = dict(
                    id=r['id'],
                    set=tag,
                    name=r['name'],
                    burst=b,
                    n_burst=len(rs),
                    edge=bool(ok),
                    capped=e.get('capped') or '',
                    S_b=e['score'],
                    lv_b=lvi(e['level']),
                    u_b=e['u_abs'],
                    S_a=a['score'],
                    lv_a=lvi(a['level']),
                    u_a=a['u_abs'],
                    c=e['c'],
                    cap_a=a.get('capped') or '',
                    box=r.get('box_used'),
                    af_boxes=r['extra'].get('af_boxes'),
                    iso=r['extra'].get('iso'),
                )
    json.dump(out, open(sys.argv[1], 'w'))
    v = list(out.values())
    print(
        len(v),
        'rated frames;',
        sum(1 for x in v if x['edge']),
        'edge path,',
        sum(1 for x in v if not x['edge']),
        'fallback path',
    )
    print('frames with a non-finite value:', sum(1 for x in v if not math.isfinite(x['S_b'] + x['S_a'])))


if __name__ == '__main__':
    main()
