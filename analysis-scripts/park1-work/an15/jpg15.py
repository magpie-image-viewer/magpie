"""JPEG sanity: batch 15 (in-camera M JPEG 6000x4000, first JPEG-only batch) vs CR3 batches 7 (same old page, receding,
twigs in part) and 14 (bird-sim2 darts, -38 deg).  Decode rate, focus-strip state, strip peak contrast (cache _ruler),
perched focus / geometry noise, box sizes, focus-box and focus-lens offsets, timing residual, file sizes.
usage: python3 jpg15.py > jpg15.txt"""

import sys, json, os
import numpy as np, pandas as pd

sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib15 import *


def peak_ratio(prof):
    v = np.array([p[1] for p in prof], float)
    if not np.isfinite(v).all() or v.max() <= 0:
        return np.nan, np.nan
    v = np.convolve(v, np.ones(3) / 3, mode='same')
    v[0], v[-1] = v[1], v[-2]
    k = int(np.argmax(v))
    half = v > (np.median(v) + (v[k] - np.median(v)) / 2)  # bins above half height (peak width, bins)
    return v[k] / np.median(v), int(half.sum())


out = {}
for b in ['batch7', 'batch14', 'batch15']:
    raw = pd.read_csv(f'{BASE}/cr3/{b}/bird_frames.csv', low_memory=False)
    d = load(b)
    c = json.load(open(f'{BASE}/cr3/{b}/bird_cache.json'))
    pr = {}
    for v in c.values():
        if v.get('_ruler'):
            pr[v['file']] = peak_ratio(v['_ruler'])
    d['pk'] = d.file.map(lambda f: pr.get(f, (np.nan, np.nan))[0])
    d['pkw'] = d.file.map(lambda f: pr.get(f, (np.nan, np.nan))[1])
    bd = d[d.bird == 1]
    per = bd[bd.t_ms < 0]
    fl = bd[(bd.t_ms >= 0) & (bd.bird_in == 1)]
    r = {}
    r['files'] = len(raw)
    r['decoded ok'] = f"{(raw.status == 'ok').sum()} ({(raw.status == 'ok').mean():.1%})"
    r['image width px'] = ','.join(map(str, sorted(d.img_w.unique())))
    fs = bd.focus_state.fillna('none').value_counts(normalize=True)
    r['strip state, bird drawn: ok / edge / flat / none'] = ' / '.join(
        f"{fs.get(k, 0):.1%}" for k in ('ok', 'edge', 'flat', 'none')
    )
    fsp = per.focus_state.fillna('none').value_counts(normalize=True)
    r['strip ok, perched stills'] = f"{fsp.get('ok', 0):.1%}"
    fsf = fl.focus_state.fillna('none').value_counts(normalize=True)
    r['strip ok, flight stills'] = f"{fsf.get('ok', 0):.1%}"
    r['strip peak/median, perched: median [p10]'] = f"{per.pk.median():.2f} [{per.pk.quantile(0.1):.2f}]"
    r['strip peak/median, flight: median [p10]'] = f"{fl.pk.median():.2f} [{fl.pk.quantile(0.1):.2f}]"
    r['strip peak width (bins of 64 above half height), perched'] = f"{per.pkw.median():.0f}"
    # perched focus noise: SD of z_focus within takeoff (strip ok, >= 4 perched stills), and in DOF units
    g = per[per.focus_state == 'ok'].groupby('takeoff')
    sdz = g.z_focus_mm.std()[g.size() >= 4]
    sdd = (g.z_focus_mm.std() / g.dof_mm.median())[g.size() >= 4]
    r['perched z_focus SD within takeoff, mm: median [n takeoffs]'] = f"{sdz.median():.1f} [{len(sdz)}]"
    r['   same in DOF units'] = f"{sdd.median():.3f}"
    sdh = per.groupby('takeoff').z_head_mm.std()[per.groupby('takeoff').size() >= 4]
    r['perched z_head SD within takeoff, mm (geometry noise)'] = f"{sdh.median():.2f}"
    sdt = d.groupby('takeoff').screen_turn.std()
    r['screen_turn SD within takeoff, deg'] = f"{sdt.median():.2f}"
    r['median z_head / DOF mm'] = f"{d.z_head_mm.median():.0f} / {d.dof_mm.median():.1f}"
    r['bird body height px (perched) / per 1000 px image width'] = (
        f"{per.bird_px.median():.0f} / {(per.bird_px / per.img_w).median() * 1000:.1f}"
    )
    r['af_box_rel perched (box / body height), single box on bird'] = f"{per[per.on_s].af_box_rel.median():.2f}"
    bw = per[per.af_mode == 'single'].af_boxes.map(lambda s: float(s.split(',')[2]) - float(s.split(',')[0]))
    r['AF box width, perched, px / per 1000 px'] = (
        f"{bw.median():.0f} / {(bw / per[per.af_mode == 'single'].img_w).median() * 1000:.1f}"
    )
    r['sharp_screen median (scale-dependent)'] = f"{d.sharp_screen.median():.3f}"
    w = d[(d.t_ms >= 150) & (d.t_ms < 300) & d.on_s & (d.focus_state == 'ok')]
    r['focus - box mm, 150-300 ms, box on bird (F3: 0..-9)'] = f"{(w.z_focus_mm - w.z_box_mm).median():+.1f}"
    lm = d[(d.focus_state == 'ok') & d.fd_lo.notna()]
    lens = (pd.to_numeric(lm.fd_lo, errors='coerce') + pd.to_numeric(lm.fd_hi, errors='coerce')) / 2 * 1000
    r['strip focus - lens bracket middle mm (F19: about -67)'] = f"{(lm.z_focus_mm - lens).median():+.0f}"
    r['stills multi-box (no subject)'] = f"{(d.af_mode == 'multi').mean():.1%}"
    # timing residual
    res = []
    for tk, s in d.groupby('takeoff'):
        s = s.sort_values('ts')
        ct = (s.ts - s.ts.iloc[0]).dt.total_seconds().values * 1000
        e = s.t_ms.values - ct
        res += list(np.abs(e - np.median(e)))
    r['|t_ms - camera time| median / p95 ms'] = f"{np.median(res):.1f} / {np.percentile(res, 95):.1f}"
    out[b] = r

keys = list(out['batch15'].keys())
print(f"{'metric':62} {'batch7 CR3':>22} {'batch14 CR3':>22} {'batch15 M JPEG':>22}")
for k in keys:
    print(f'{k:62} ' + ' '.join(f"{out[b].get(k, ''):>22}" for b in ['batch7', 'batch14', 'batch15']))
print('\nraw file sizes on the SSD (os.path.getsize): see jpg15_sizes.txt')
