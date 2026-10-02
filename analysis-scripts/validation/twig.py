import sys

sys.path.insert(0, '.')
from tk import *


def crossings(v, thr=0.0, need_on_before=True):
    seq = [r for r in v if r['t_ms'] >= 0 and r['bird_in'] == 1]
    out = []
    i = 0
    idx = 0
    while i < len(seq):
        if not (seq[i]['occl'] or 0) > thr:
            i += 1
            continue
        j = i
        while j < len(seq) and (seq[j]['occl'] or 0) > thr:
            j += 1
        idx += 1
        rec = dict(
            idx=idx,
            t_start=seq[i]['t_ms'],
            t_end=seq[j - 1]['t_ms'],
            nocc=j - i,
            maxocc=max(r['occl'] for r in seq[i:j]),
            on_before=(i > 0 and on(seq[i - 1])),
            has_after=j < len(seq),
            kept=(on(seq[j]) if j < len(seq) else None),
            t_after=seq[j]['t_ms'] if j < len(seq) else None,
            during=np.mean([on(r) for r in seq[i:j]]),
            frz_before=any(r['af_frozen'] == 1 for r in seq[:i]),
            lost_before=any(not on(r) for r in seq[:i]),
        )
        # was the box already trailing badly? overlap just before
        rec['ovl_before'] = seq[i - 1]['af_overlap'] if i > 0 else None
        rec['lag_before'] = seq[i - 1]['af_lag_ms'] if i > 0 else None
        out.append(rec)
        i = j
    return out
