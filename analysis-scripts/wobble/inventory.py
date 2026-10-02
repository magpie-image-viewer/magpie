"""Inventory: per batch x series, takeoffs, stills, type mix, mode, mirror, time span, blocks, z_head, DOF, turn.
python3 inventory.py > inventory.txt"""

from lib import *

TY = {
    1: 'slow',
    2: 'med',
    3: 'fast',
    4: 'lkaway',
    5: 'fast+turn',
    11: 'wander',
    12: 'zigzag',
    13: 'stopgo',
    14: 'dart',
    15: 'hover',
    16: 'straight',
}
A = load_all()
A['ser'] = 'TS' + A.tsens.astype(int).map('{:+d}'.format) + ' AD' + A.ad.astype(int).map('{:+d}'.format)
print(
    'Series inventory (status ok stills). Settings = exiftool values stored by af_bird.py (cross-checked in exifcheck.txt)'
)
print(
    f"{'batch':8} {'series':12} {'case':12} {'f/':4} {'img_w':5} {'mir':3} {'hold':4} {'tk':>4} {'stills':>6} {'perch':>5} {'fly':>5} {'zhead':>6} {'dof':>5} {'turn':>6}  {'first':>8}-{'last':8} types"
)
for (b, s), g in A.groupby(['batch', 'ser'], sort=False):
    tk = g.dropna(subset=['takeoff']).groupby('takeoff')
    sc = tk.scen.agg(lambda x: x.mode().iloc[0]).map(TY).value_counts().to_dict()
    hm = g.hold_mode.fillna(0).astype(int).max() if 'hold_mode' in g else 0
    print(
        f"{b:8} {s:12} {g.ServoAFCharacteristics.iloc[0]:12} {'/'.join(map(str, sorted(g.fnum.unique()))):4} {int(g.img_w.iloc[0]):5} {int(g.mirror.max()):3} {hm:4} "
        f"{g.takeoff.nunique():4d} {len(g):6d} {(g.t_ms < 0).sum():5d} {(g.t_ms >= 0).sum():5d} {g.z_head_mm.median():6.0f} {g.dof_mm.median():5.1f} {g.screen_turn.median():6.1f}  "
        f"{g.ts.min().strftime('%H:%M:%S')}-{g.ts.max().strftime('%H:%M:%S')} {sc}"
    )
print('\nTime order of takeoffs per batch (runs of the same series, capture order): series x n_takeoffs')
for b, g in A.groupby('batch', sort=False):
    t = (
        g.dropna(subset=['takeoff'])
        .groupby('takeoff')
        .agg(t0=('ts', 'min'), ser=('ser', 'first'), zh=('z_head_mm', 'median'))
        .sort_values('t0')
    )
    runs = []
    for s in t.ser:
        if runs and runs[-1][0] == s:
            runs[-1][1] += 1
        else:
            runs.append([s, 1])
    print(f"{b}: {len(runs)} runs: " + ' | '.join(f"{s.replace('TS', '').replace(' AD', '/')}x{n}" for s, n in runs))
print('\nPer-batch f-number blocks and distance drift (takeoff median z_head by time quartile)')
for b, g in A.groupby('batch', sort=False):
    t = (
        g.dropna(subset=['takeoff'])
        .groupby('takeoff')
        .agg(t0=('ts', 'min'), zh=('z_head_mm', 'median'))
        .sort_values('t0')
    )
    q = np.array_split(t.zh.values, 4)
    print(b, ' '.join(f'{np.median(x):.0f}' for x in q if len(x)))
