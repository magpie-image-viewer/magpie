# Draw the validator's blind re-rating sample (rule in DECLARATION.md). Prints counts only.
import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import csv, shutil, os, numpy as np

W = f'{PATHS.RAWS}/park1-work'
ki = list(csv.DictReader(open(f'{W}/perched/key_images.csv')))
kp = list(csv.DictReader(open(f'{W}/perched/key_passB.csv')))
N = sorted([(r['id'], r['image']) for r in ki if r['box_state'] == 'none'])
S = sorted([(r['id'], r['image']) for r in ki if r['box_state'] in ('head', 'body')])
P = sorted([(r['id'], r['image']) for r in kp if r['kind'] == 'rescue'])
print(len(N), len(S), len(P))
rng = np.random.default_rng(31415926)
iN = rng.choice(len(N), 10, replace=False)
iS = rng.choice(len(S), 22, replace=False)
iP = rng.choice(len(P), 6, replace=False)
items = [('N',) + N[i] for i in iN] + [('S',) + S[i] for i in iS] + [('P',) + P[i] for i in iP]
perm = rng.permutation(len(items))
os.makedirs('blind', exist_ok=True)
with open('map.csv', 'w', newline='') as f:
    w = csv.writer(f)
    w.writerow(['r', 'stratum', 'id', 'image'])
    for k, j in enumerate(perm):
        s, i, im = items[j]
        r = f'r{k + 1:02d}'
        src = f'{W}/park_blind2/passB/{i}_{im}.jpg' if s == 'P' else f'{W}/park_blind2/{i}/{i}_i{im}.jpg'
        shutil.copyfile(src, f'blind/{r}.jpg')
        shutil.copyfile(f'{W}/park_blind2/{i}/{i}_wide.jpg', f'blind/{r}_wide.jpg')
        w.writerow([r, s, i, im])
print('items', len(items))
