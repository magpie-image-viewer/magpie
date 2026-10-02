"""Pass-B rescue/control/rater rules re-derived from the frozen pass-A files (A2)."""

from vcommon import *

Z = {'TL', 'T', 'TR', 'L', 'R', 'BL', 'B', 'BR'}
RS = {'not_in_crop', 'other_bird', 'which_bird', 'cut_off'}
cand = defaultdict(list)
for r in A:
    if r['rating'] == 'cant_judge' and r['reason'] in RS:
        cand[(r['id'], r['image'])].append(r)
resc = {}
for k, rs in cand.items():
    zs = [r for r in rs if r['target_zone'] in Z]
    if k[0] in CAL:
        if len(zs) >= 2:
            c = Counter(r['target_zone'] for r in zs).most_common()
            top = [z for z, n in c if n == c[0][1]]
            z = sorted([r for r in zs if r['target_zone'] in top], key=lambda r: r['rater'])[0]['target_zone']
            resc[k] = z
    elif zs:
        resc[k] = zs[0]['target_zone']
keyres = {(r['id'], r['src_image']): r['zone'] for r in KP.values() if r['kind'] == 'rescue'}
print(
    'rescues re-derived',
    len(resc),
    'key',
    len(keyres),
    'same set',
    set(resc) == set(keyres),
    'same zones',
    all(resc[k] == keyres.get(k) for k in resc),
)
notres = [(r['reason'], r['target_zone']) for k, rs in cand.items() if k not in resc for r in rs]
print('cant_judge rows with rescue reasons not rescued (reason, zone):', Counter(notres))
# shift: one cell (1024) for not_in_crop/other_bird/which_bird, half (512) for cut_off
dx = {'TL': (-1, -1), 'T': (0, -1), 'TR': (1, -1), 'L': (-1, 0), 'R': (1, 0), 'BL': (-1, 1), 'B': (0, 1), 'BR': (1, 1)}
okshift = 0
clamp = 0
for kp in KP.values():
    if kp['kind'] != 'rescue':
        continue
    ka = KI[(kp['id'], kp['src_image'])]
    s = 512 if kp['reason'] == 'cut_off' else 1024
    ex = int(ka['x0']) + dx[kp['zone']][0] * s
    ey = int(ka['y0']) + dx[kp['zone']][1] * s
    if (ex, ey) == (int(kp['x0']), int(kp['y0'])):
        okshift += 1
    else:
        clamp += 1
print('rescue shift as declared', okshift, ' differs (clamped at image edge?)', clamp)
# controls: judged pass-A image by the same list's rater, same burst if possible
okc = 0
same_burst = 0
ctr = [r for r in KP.values() if r['kind'] == 'control']
for kp in ctr:
    src = [r for r in A if r['id'] == kp['id'] and r['image'] == kp['src_image']]
    okc += any(judged(r) for r in src) and (kp['id'], kp['src_image']) not in keyres
    ka = KI[(kp['id'], kp['src_image'])]
    offx = (int(kp['x0']) - int(ka['x0'])) / 1024
    offy = (int(kp['y0']) - int(ka['y0'])) / 1024
    kp['off'] = (round(offx, 2), round(offy, 2))
resc_bursts = Counter(r['id'] for r in KP.values() if r['kind'] == 'rescue')
ctrl_bursts = Counter(r['id'] for r in ctr)
print(
    'controls',
    len(ctr),
    'valid source',
    okc,
    '; bursts with rescues',
    len(resc_bursts),
    'with controls',
    len(ctrl_bursts),
    '; controls in a rescue burst',
    sum(1 for r in ctr if r['id'] in resc_bursts),
)
print('control offsets |max| (sides):', max(max(abs(a), abs(b)) for a, b in (r['off'] for r in ctr)))
# pass-B rater rule Q(k mod 4)+1
nxt = {'Q1': 'Q2', 'Q2': 'Q3', 'Q3': 'Q4', 'Q4': 'Q1'}
print(
    'pass-B rater rule ok (non-cal):',
    all(nxt[r['passA']] == r['passB'] for r in KP.values() if r['id'] not in CAL),
    ' cal pass-B raters',
    Counter(r['passB'] for r in KP.values() if r['id'] in CAL),
)
# box-off rows by list: which lists produce rescues
print('rescues by pass-A list rater', Counter(r['passA'] for r in KP.values() if r['kind'] == 'rescue'))
print(
    'pass-A cant_judge by rater',
    Counter(r['rater'] for r in A if r['rating'] == 'cant_judge'),
    ' zone given',
    Counter(r['rater'] for r in A if r['target_zone'] in Z),
)
