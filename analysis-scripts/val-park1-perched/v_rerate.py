"""Agreement of the validator's blind re-rating (rerate/my_ratings.csv, frozen before any rater file was opened;
rerate/MY_RATINGS_SHA256) with the raters. Pass-A items: vs the list rater (calibration: majority of the 4).
Pass-B items: vs the pass-B rater. Prints by stratum; no IDs."""

from vcommon import *
import hashlib

h = hashlib.sha256(open('rerate/my_ratings.csv', 'rb').read()).hexdigest()
print('my_ratings sha256', h, 'frozen:', h in open('rerate/MY_RATINGS_SHA256').read())
mp = {r['r']: r for r in rd('rerate/map.csv')}
me = {r['r']: r for r in rd('rerate/my_ratings.csv')}
A3 = {i for (i, im), k in KI.items() if k['crop_rule'] == 'manual'}
pairs = []
for k, m in mp.items():
    if m['stratum'] == 'P':
        rs = [r for r in B if r['id'] == m['id'] and r['image'] == m['image']]
        box = KP[(m['id'], m['image'])]['box_state']
    else:
        rs = [r for r in A if r['id'] == m['id'] and r['image'] == m['image']]
        box = KI[(m['id'], m['image'])]['box_state']
    c = Counter(r['rating'] for r in rs).most_common()
    theirs = c[0][0] if len(c) == 1 or c[0][1] > c[1][1] else 'tie:' + '/'.join(x for x, _ in c)
    pairs.append(
        dict(
            r=k,
            stratum=m['stratum'],
            box=box,
            a3=m['id'] in A3,
            cal=m['id'] in CAL,
            mine=me[k]['rating'],
            theirs=theirs,
            rater=','.join(r['rater'] for r in rs),
            all=[r['rating'] for r in rs],
            mine_cs=me[k]['clutter_sharp'],
            their_cs=[r['clutter_sharp'] for r in rs],
        )
    )
cats = ['sharp', 'soft', 'cant_judge']


def rep(ps, lab):
    a = [p['mine'] for p in ps]
    b = [p['theirs'] for p in ps]
    ag = np.mean([x == y for x, y in zip(a, b)])
    J = [(x, y) for x, y in zip(a, b) if x in cats[:2] and y in cats[:2]]
    agJ = np.mean([x == y for x, y in J]) if J else float('nan')
    kJ = cohen([x for x, _ in J], [y for _, y in J], cats[:2]) if len(J) > 1 else float('nan')
    print(
        f'{lab}: n {len(ps)} | 3-cat agreement {ag:.3f}, kappa {cohen(a, b, cats):.2f} | both judged {len(J)}: '
        f'agreement {agJ:.3f}, kappa {kJ:.2f} | sharp share among judged: mine {np.mean([x == "sharp" for x, _ in J]):.2f} theirs {np.mean([y == "sharp" for _, y in J]):.2f}'
    )
    print('   table (mine, theirs):', dict(Counter(zip(a, b))))


rep(pairs, 'all 38')
rep([p for p in pairs if p['stratum'] != 'P'], 'pass A (32)')
rep([p for p in pairs if p['stratum'] == 'S'], 'pass A subject box (22)')
rep([p for p in pairs if p['stratum'] == 'N'], 'pass A none (10)')
rep([p for p in pairs if p['stratum'] == 'P'], 'pass-B rescues (6)')
print('A3 items in sample:', sum(p['a3'] for p in pairs), [(p['mine'], p['theirs']) for p in pairs if p['a3']])
print('cal items:', sum(p['cal'] for p in pairs))
print('disagreements (stratum, box, mine, theirs, raters):')
for p in pairs:
    if p['mine'] != p['theirs']:
        print('  ', p['r'], p['stratum'], p['box'], p['mine'], p['theirs'], p['rater'], p['all'])
# clutter_sharp agreement on both-soft
cs = [
    (p['mine_cs'], p['their_cs'][0])
    for p in pairs
    if p['mine'] == 'soft' and p['theirs'] == 'soft' and len(p['their_cs']) == 1
]
print('clutter_sharp on both-soft:', Counter(cs))
# per rater
for q in RATERS:
    ps = [p for p in pairs if p['rater'] == q]
    J = [(p['mine'], p['theirs']) for p in ps if p['mine'] in cats[:2] and p['theirs'] in cats[:2]]
    print(
        f'  vs {q}: n {len(ps)}, both judged {len(J)}, agree {np.mean([x == y for x, y in J]) if J else float("nan"):.2f}'
    )
