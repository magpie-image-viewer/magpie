"""Outcome-definition attacks that respect twig B: clear stills between twig A and twig B only; tracking kept vs
box dropped (frozen / never back); box state classes at the first clear still."""
import collections
import numpy as np
from vlib import *
from v2_primary import report

rows = load('batch15')
fls = flights_by_time(rows)
FL = [dict(flight=k + 1, TS=fl[0]['TS'], scen=int(fl[0]['scen']), fl=fl) for k, fl in enumerate(fls)]
main = [f for f in FL if f['flight'] >= 5]


def state(d):
    if d['af_mode'] != 'single':
        return 'multi'
    if on_bird(d):
        return 'on'
    if d['af_frozen'] == 1:
        return 'frozen'
    if d['af_lag_ms'] is not None:
        return 'trailing'
    return 'off'


out = []
ngap = collections.Counter()
for f in main:
    s = flight_stills(f['fl'], order='T')        # capture order (fixes the flight 24 t_ms mis-decode)
    cr = crossings(s)
    i, j = cr[0]
    nxt = cr[1][0] if len(cr) > 1 else len(s)
    clear = s[j:nxt]                              # clear stills between twig A and twig B
    ngap[(f['scen'], len(clear))] += 1
    after = s[j:]                                 # everything after twig A while the bird is in frame
    st = [state(d) for d in after]
    rec = dict(TS=f['TS'], scen=f['scen'], flight=f['flight'],
               held=state(s[j]) == 'on',
               held_allclear=all(state(d) == 'on' for d in clear),
               held_anyclear=any(state(d) == 'on' for d in clear),
               tracking=state(s[j]) in ('on', 'trailing'),            # box still following the bird
               not_frozen_clear=state(s[j]) != 'frozen',
               never_frozen_after=all(x != 'frozen' for x in st),
               back_any=any(x == 'on' for x in st),
               on_share_after=np.mean([x == 'on' for x in st]),
               during_on=np.mean([state(d) == 'on' for d in s[i:j]]),
               pre_head=(s[i - 1]['af_box_rel'] or 9) < 0.8,
               lag_clear=s[j]['af_lag_ms'], st_clear=state(s[j]))
    out.append(rec)
print('clear stills between twig A and twig B (scen, n): count', sorted(ngap.items()))
for key, lab in [('held', 'primary (capture order)'),
                 ('held_allclear', 'on at every clear still between A and B'),
                 ('held_anyclear', 'on at any clear still between A and B'),
                 ('tracking', 'first clear still: on or trailing (not dropped)'),
                 ('not_frozen_clear', 'first clear still not frozen'),
                 ('never_frozen_after', 'box never frozen after twig A (bird in frame)'),
                 ('back_any', 'box on bird at any still after twig A')]:
    report(out, lab, key)
print()
print('state at first clear still, per TS x type:')
for sc in (1, 2):
    for ts_ in (-2, 2):
        c = collections.Counter(r['st_clear'] for r in out if r['TS'] == ts_ and r['scen'] == sc)
        print('  %s TS %+d: %s' % (('slow', 'medium')[sc - 1], ts_, dict(c)))
print('pre-twig head box (box_rel<0.8) at the still before twig A:')
for sc in (1, 2):
    for ts_ in (-2, 2):
        v = [r['pre_head'] for r in out if r['TS'] == ts_ and r['scen'] == sc]
        print('  %s TS %+d: %d/%d' % (('slow', 'medium')[sc - 1], ts_, sum(v), len(v)))
# continuous: share of after-twig stills on the bird; permutation within type
def perm_diff(key, B=20000, seed=3):
    rng = np.random.default_rng(seed)
    def stat(lab):
        ds, ws = [], []
        for sc in (1, 2):
            a = [r[key] for r, l in zip(out, lab) if r['scen'] == sc and l == -2]
            b = [r[key] for r, l in zip(out, lab) if r['scen'] == sc and l == 2]
            ds.append(np.mean(a) - np.mean(b)); ws.append(len(a) * len(b) / (len(a) + len(b)))
        return np.average(ds, weights=ws)
    lab = [r['TS'] for r in out]
    obs = stat(lab)
    null = []
    for _ in range(B):
        L = list(lab)
        for sc in (1, 2):
            idx = [k for k, r in enumerate(out) if r['scen'] == sc]
            vals = [L[k] for k in idx]; rng.shuffle(vals)
            for k, v in zip(idx, vals):
                L[k] = v
        null.append(stat(L))
    return obs, np.mean(np.abs(null) >= abs(obs) - 1e-12)
for key in ('on_share_after', 'during_on'):
    o, p = perm_diff(key)
    print('%-20s TS-2 minus TS+2 (type-weighted) %+.1f pts, permutation p %.3f' % (key, 100 * o, p))
