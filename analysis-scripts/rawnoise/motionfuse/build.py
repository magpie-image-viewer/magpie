# THROWAWAY spike code (motion into Fusion, 2026-10-11). Not runtime. numpy only.
"""Joins the viewer's frame rows (merged9 p, Blur Meter columns, exposure, focal length) with the user's own HUMAN labels
(scratch copy of the ratings, latest row per frame) into one npz. Labels: grade verysoft/soft/slight/sharp (rating column when
the grade is empty), tag motion (key 5 or rating 'motion'). Frames tagged wrong part / no subject / no bird are dropped.
Usage: build.py OUT_NPZ   Env: MFUSE (scratch folder)."""

import csv, json, os, sys
import numpy as np

S = os.environ['MFUSE']
LAB = os.path.join(os.environ['MAGPIE_SCRATCH'], 'rawnoise', 'labels', 'ratings_user_2026-10-07.csv')
GR = ('verysoft', 'soft', 'slight', 'sharp')
FOLDERS = {
    'park100': os.path.join(os.environ['MAGPIE_RAWS'], 'shoots', 'park1', '100EOSR5'),
    'park101': os.path.join(os.environ['MAGPIE_RAWS'], 'shoots', 'park1', '101EOSR5'),
    'rawsamples': os.environ.get('MAGPIE_RAWSAMPLES', 'rawsamples'),
    'p30': os.path.join(os.environ['MAGPIE_RAWS'], 'shoots', 'park30sep'),
}
T854 = {
    r['path']: r
    for r in csv.DictReader(open(os.path.join(os.environ['MAGPIE_SCRATCH'], 'rawnoise', 'merged854', 'merged_v2.csv')))
}
last = {}
for x in csv.DictReader(open(LAB)):
    last[x['path']] = x
COLS = [
    'iso',
    'exp_s',
    'fl',
    'mg_p',
    'fa_sn',
    'box_size',
    'fa_tiles',
    'blur_px',
    'blur_dir',
    'blur_la',
    'blur_lc',
    'blur_tiles',
    'blur_max',
    'blur_meas',
    'blur_cap',
    'burst',
    'rank',
]
rows = []
for k, d in FOLDERS.items():
    fr = json.load(open(f'{S}/fall_{k}.json'))['frames']
    for f in fr:
        p = d + '/' + f['file']
        if p not in last:
            continue
        x = last[p]
        tags = (x.get('tags') or '').split(';')
        if 'wrongpart' in tags or 'nosubject' in tags or x['rating'] in ('wrongpart', 'nosubject', 'nobird'):
            continue
        g = x.get('grade') or ''
        if g not in GR:
            g = x['rating'] if x['rating'] in GR else ''
        mot = 'motion' in tags or x['rating'] == 'motion'
        if not g and not mot:
            continue
        r = dict(
            path=p,
            folder=k,
            grade=GR.index(g) if g else -1,
            motion=int(mot),
            in854=int(p in T854),
            lvl=f.get('level') or '',
            model=f.get('mg_model') or '',
            bgroup=f"{k}:{f['burst']}",
        )
        for c in COLS:
            v = f.get(c)
            r[c] = np.nan if v is None else float(v)
        r['dir'] = f.get('blur_dir')
        rows.append(r)
print(len(rows), 'labelled frames with a viewer row')
out = {}
for c in rows[0]:
    out[c] = np.array([r[c] for r in rows])
np.savez(sys.argv[1], **out)
