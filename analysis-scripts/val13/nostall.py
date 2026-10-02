import pickle, numpy as np
from stats import sdiff

X, EV = pickle.load(open('x13_drop_0.pkl', 'rb'))
stall_f = {'R52_3983.CR3', 'R52_4501.CR3', 'R52_5449.CR3', 'R52_5726.CR3'}
# my file0 = first flight still? no: file0 = first still of takeoff; map via load
from met import *

T = takeoffs(load('batch13'))
st = set()
for k, s in T.items():
    fly, _ = prep(s)
    if fly and fly[0]['file'] in stall_f:
        st.add(k[1])
print('stall takeoffs', st)
for nm, sel in (
    ('all', lambda x: True),
    ('no stalls', lambda x: x['tk'] not in st),
    ('no darts', lambda x: x['sc'] != 14),
    ('f1.4 no stalls', lambda x: x['tk'] not in st and x['fnum'] == 1.4),
):
    S = [x for x in X if sel(x)]
    print('\n--', nm, sum(x['ad'] == -2 for x in S), sum(x['ad'] == 2 for x in S))
    for k, mg in (('if_on', 5), ('abserr', 5), ('al2', 5), ('al_all', 5), ('tau', 4)):
        e, ci, ci90, _ = sdiff([x for x in S if x['ad'] == -2], [x for x in S if x['ad'] == 2], k)
        s = 100 if k == 'if_on' else 1
        print(
            f'{k:7s} {e * s:+6.2f} 95%[{ci[0] * s:+.2f},{ci[1] * s:+.2f}] 90%[{ci90[0] * s:+.2f},{ci90[1] * s:+.2f}]',
            'EQUIV±%s' % mg if ci90[0] * s > -mg and ci90[1] * s < mg else 'not equiv',
        )
