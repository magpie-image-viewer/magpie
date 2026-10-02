"""batch15 twig primary as a sensitivity target: first eligible twig crossing per takeoff (af_compare.twig_crossings
logic: a run of stills with occl > 0 that starts with the box on the bird (still before it) and ends inside the flight);
held = box on the bird (af_overlap >= 0.25) at the first clear still after the crossing.
Import: first_crossing(rows_of_one_takeoff sorted by t_ms) -> (eligible, held, files)."""

from lib import *


def first_crossing(g):
    g = g[(g.t_ms >= 0) & (g.bird_in == 1)].sort_values('t_ms')
    on = (g.af_overlap.fillna(0) >= 0.25).values
    occ = (g.occl.fillna(0) > 0).values
    i = 0
    n = len(g)
    while i < n:
        if not occ[i]:
            i += 1
            continue
        j = i
        while j < n and occ[j]:
            j += 1
        if i > 0 and on[i - 1] and j < n:
            return True, bool(on[j]), (g.file.iloc[i - 1], g.file.iloc[j]), (i - 1, j)
        i = j
    return False, False, None, None


if __name__ == '__main__':
    df = load('batch15')
    res = []
    for tk, g in df.groupby('tk'):
        el, held, fs, _ = first_crossing(g)
        res.append(dict(tk=tk, ts=g.tsens.iloc[0], el=el, held=held))
    R = pd.DataFrame(res)
    for ts, h in R.groupby('ts'):
        print(
            f'TS {ts:+d}: takeoffs {len(h)}, eligible {h.el.sum()}, held {h.held.sum()}/{len(h)} (of eligible {h[h.el].held.sum()}/{h.el.sum()})'
        )
