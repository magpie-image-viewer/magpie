"""JPEG (M, 6000x4000) sanity vs CR3 batches: strip state, strip peak/median, perched repeatability, box alignment
and scaling, file sizes. Cross-session levels only (no same-still RAW vs JPEG pair exists)."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import json, os, collections, glob
import numpy as np
from vlib import *

SSD = PATHS.DATA


def peak_ratio(prof):
    v = np.array([p[1] for p in prof], float)
    if not np.isfinite(v).all() or v.max() <= 0:
        return np.nan
    v = np.convolve(v, np.ones(3) / 3, mode='same')
    v[0], v[-1] = v[1], v[-2]
    return v.max() / np.median(v)


for batch in ('batch7', 'batch14', 'batch15'):
    p = f'{R}/{batch}/bird_frames.csv'
    if not os.path.exists(p):
        continue
    rows = load(batch)
    cache = json.load(open(f'{R}/{batch}/bird_cache.json'))
    prof = {v['file']: v.get('_ruler') for v in cache.values() if isinstance(v, dict) and 'file' in v}
    drawn = [d for d in rows if d['bird'] == 1 and d['bird_in'] == 1]
    st = collections.Counter(d['focus_state'] or 'none' for d in drawn)
    per = [d for d in drawn if d['t_ms'] < 0]
    fl = [d for d in drawn if d['t_ms'] >= 0]
    pr_per = [peak_ratio(prof[d['file']]) for d in per if prof.get(d['file'])]
    pr_fl = [peak_ratio(prof[d['file']]) for d in fl if prof.get(d['file'])]
    # perched repeatability within takeoff
    by = collections.defaultdict(list)
    for d in per:
        by[d['takeoff']].append(d)
    sdf = [
        np.std([d['z_focus_mm'] for d in g if d['z_focus_mm'] is not None and d['focus_state'] == 'ok'])
        for g in by.values()
        if sum(d['z_focus_mm'] is not None and d['focus_state'] == 'ok' for d in g) >= 3
    ]
    sdh = [np.std([d['z_head_mm'] for d in g if d['z_head_mm'] is not None]) for g in by.values() if len(g) >= 3]
    boxw = [
        (float(d['af_boxes'].split(',')[2]) - float(d['af_boxes'].split(',')[0])) / float(d['img_w']) * 1000
        for d in per
        if d['af_mode'] == 'single'
    ]
    eye = [d['af_eye_dist'] for d in per if d['af_mode'] == 'single' and d['af_eye_dist'] is not None]
    ovp = [d['af_overlap'] for d in per if d['af_mode'] == 'single' and d['af_overlap'] is not None]
    rel = [d['af_box_rel'] for d in per if d['af_mode'] == 'single' and d['af_box_rel'] is not None]
    fmb = [
        d['z_focus_mm'] - d['z_box_mm']
        for d in fl
        if 150 <= d['t_ms'] < 300 and d['focus_state'] == 'ok' and d['z_box_mm'] is not None
    ]
    multi = np.mean([d['af_mode'] == 'multi' for d in rows])
    print(
        '== %s: %d stills, img_w %s =='
        % (batch, len(rows), collections.Counter(d['img_w'] for d in rows).most_common(1))
    )
    tot = sum(st.values())
    print(
        '  strip state (bird drawn & in frame): '
        + '  '.join('%s %.1f%%' % (k, 100 * v / tot) for k, v in st.most_common())
    )
    okp = np.mean([d['focus_state'] == 'ok' for d in per])
    okf = np.mean([d['focus_state'] == 'ok' for d in fl])
    print('  strip ok perched %.1f%%  flight %.1f%%' % (100 * okp, 100 * okf))
    print(
        '  strip peak/median perched median %.1f [p10 %.1f]; flight %.1f [p10 %.1f]'
        % (np.nanmedian(pr_per), np.nanpercentile(pr_per, 10), np.nanmedian(pr_fl), np.nanpercentile(pr_fl, 10))
    )
    print('  perched SD within takeoff: z_focus %.1f mm, z_head %.1f mm' % (np.median(sdf), np.median(sdh)))
    print(
        '  perched box: width per 1000 px %.1f; box/body %.2f; overlap median %.2f; box-eye dist %.2f body-h'
        % (np.median(boxw), np.median(rel), np.median(ovp), np.median(eye))
    )
    print(
        '  focus - box 150-300 ms: median %.1f mm (n %d)   multi-box stills %.1f%%'
        % (np.median(fmb), len(fmb), 100 * multi)
    )
    # flight-still strip 'edge' timing
    ed = [d for d in drawn if d['focus_state'] == 'edge']
    if ed:
        print('  edge readings: n %d, median t_ms %.0f' % (len(ed), np.median([d['t_ms'] for d in ed])))

for batch, pat in (('batch14', '*.CR3'), ('batch15', '*.JPG'), ('batch7', '*.CR3')):
    fs = glob.glob(f'{SSD}/{batch}/{pat}')
    if fs:
        sz = np.array([os.path.getsize(f) for f in fs]) / 1e6
        print('%s: %d files, median %.1f MB, total %.1f GB' % (batch, len(fs), np.median(sz), sz.sum() / 1e3))
