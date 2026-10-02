"""H3: analyst's by-eye classification (unblinded) of the 36 lens excursions >= 2 DOF (park/h3/extremes_1..5.jpg:
nearest vs farthest lens frame of the widest E-run, 1200 px around the AF box at 1/3):
  OBJ   at one extreme a non-bird object at another distance is sharp while the bird is soft
        (foreground grass / twig / leaf / branch / bench, or background grass / gravel / bushes)
  BIRD  the bird is sharp at one extreme, nothing is sharp at the other (over- or undershoot, 1-1.5 DOF)
  MOVE  the bird moved in depth or left (takeoff / flight); the box then sat on foliage or the lens followed the bird
  U     unclear
'where' = what was sharp at the off-bird extreme. Output park/h3/extremes_labels.csv + tally. Usage: python3 h3_extremes_labels.py"""

import pandas as pd
from load import P

L = {
    205: ('MOVE', 'bird gone, box on branch'),
    204: ('BIRD', 'overshoot behind, sky/far trees behind'),
    256: ('OBJ', 'background bushes/car at >100 m (large body box)'),
    230: ('MOVE', 'crow took off; box on willow leaves'),
    126: ('OBJ', 'background gravel behind; front overshoot with nothing sharp'),
    15: ('MOVE', 'crow flapping / taking off'),
    257: ('MOVE', 'crow took off'),
    3: ('OBJ', 'foreground grass'),
    261: ('MOVE', 'camera panned to another scene'),
    259: ('MOVE', 'crow in flight'),
    233: ('OBJ', 'foreground bench/grass (near) and grass behind (far)'),
    234: ('OBJ', 'foreground grass'),
    191: ('BIRD', 'overshoot behind (WAT off); background leaves not clearly sharp'),
    17: ('OBJ', 'background grass; near extreme after the bird left'),
    137: ('OBJ', 'foreground twigs'),
    152: ('MOVE', 'tit left; box on leaves behind'),
    74: ('MOVE', 'bird not visible; box on leaves'),
    145: ('MOVE', 'tit left; box on trunk'),
    133: ('MOVE', 'tit took off'),
    134: ('MOVE', 'tit took off; box on leaves'),
    163: ('MOVE', 'tit left; box on branches'),
    135: ('MOVE', 'tit took off'),
    0: ('OBJ', 'foreground leaf/twig'),
    141: ('MOVE', 'tit took off; box on foliage'),
    69: ('OBJ', 'background grass'),
    123: ('MOVE', 'pigeon flying'),
    138: ('MOVE', 'tit left; box on leaf'),
    27: ('OBJ', 'background grass'),
    60: ('OBJ', 'background grass'),
    114: ('U', 'bird behind a foreground leaf'),
    23: ('BIRD', 'front overshoot, nothing sharp'),
    183: ('OBJ', 'foreground leaves'),
    25: ('OBJ', 'foreground grass'),
    142: ('MOVE', 'tit left; box on twigs'),
    171: ('MOVE', 'bird not visible; leaves'),
    22: ('OBJ', 'background grass'),
}
x = pd.read_csv(P + 'h3/extremes_list.csv')
x['cls'] = x.B.map(lambda b: L[b][0])
x['where'] = x.B.map(lambda b: L[b][1])
assert len(x) == len(L)
x.to_csv(P + 'h3/extremes_labels.csv', index=False)
print(pd.crosstab(x.tone, x.cls, margins=True).to_string())
p = x[x.cls != 'MOVE']
print(
    f'\nperched-bird excursions (MOVE excluded): {len(p)}; OBJ {int((p.cls == "OBJ").sum())}, BIRD {int((p.cls == "BIRD").sum())}, '
    f'U {int((p.cls == "U").sum())}; OBJ in front {int(p["where"].str.contains("foreground").sum())}, behind '
    f'{int(p["where"].str.contains("background|behind").sum() - p["where"].str.contains("overshoot").sum())}'
)
print(x[['B', 'species', 'tone', 'range_dof', 'cls', 'where', 'near_file', 'far_file']].round(1).to_string(index=False))
