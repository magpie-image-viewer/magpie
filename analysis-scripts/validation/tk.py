import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys

sys.path.insert(0, f'{PATHS.SCRATCH}/validation')
from lib import *


def on(r):
    return len(r['boxes']) == 1 and (r['af_overlap'] or 0) >= 0.25


def my_freeze(v):
    """first t of a run (>=3 stills) of identical single box after takeoff while the eye moves >0.5 body heights from where it was at run start"""
    i = 0
    n = len(v)
    while i < n:
        j = i
        while j + 1 < n and len(v[i]['boxes']) == 1 and v[j + 1]['boxes'] == v[i]['boxes']:
            j += 1
        if j - i + 1 >= 3 and v[i]['eye_x'] is not None:
            for q in v[i + 1 : j + 1]:
                if (
                    q['t_ms'] > 90
                    and q['bird']
                    and q['eye_x'] is not None
                    and np.hypot(q['eye_x'] - v[i]['eye_x'], q['eye_y'] - v[i]['eye_y']) > 0.5 * q['bird_px']
                ):
                    return q['t_ms'], v[i]['t_ms']
        i = j + 1
    return None, None


def build(rows):
    tk = takeoffs(rows)
    out = []
    # sessions: time gaps > 10 min within folder
    for key, v in tk.items():
        v = [r for r in v]
        post = [r for r in v if r['t_ms'] >= 0 and r['bird_in'] == 1]
        d = dict(
            key=key,
            folder=key[0],
            case=v[0]['case'],
            scen=int(v[0]['scen']),
            mirror=int(v[0]['mirror'] or 0),
            fmt=int(v[0]['code_fmt']),
            fnum=v[0]['fnum'],
            twigs=int(any((r['occl'] or 0) > 0 for r in v)),
            t0=min(r['ts'] for r in v),
            turn=np.median([r['screen_turn'] for r in v if r['screen_turn'] is not None])
            if any(r['screen_turn'] is not None for r in v)
            else None,
            speed=max((r['speed'] or 0) for r in v),
            area=v[0]['AFAreaMode'],
            first_file=min(r['file'] for r in v),
        )
        d['first'] = next((r['t_ms'] for r in post if not on(r)), 600)
        d['first_auth'] = next((r['t_ms'] for r in post if (r['af_overlap'] or 0) < 0.25), 600)
        fz = next((r['t_ms'] for r in v if r['af_frozen'] == 1), None)
        d['frz_auth'] = fz
        d['frz_my'], d['frz_run_start'] = my_freeze(v)
        # recovery after freeze
        if d['frz_auth'] is not None:
            d['recover'] = any(on(r) and r['t_ms'] > d['frz_auth'] and r['boxes'] != [] for r in post)
        lags = [r['af_lag_ms'] for r in v if 100 <= r['t_ms'] < 300 and r['af_lag_ms'] is not None]
        d['lag'] = np.median(lags) if lags else np.nan
        fzr = [r for r in post if r['focus_err_dof'] is not None]
        d['depth'] = bool(fzr)
        for lo, hi in [(0, 100), (100, 200), (200, 300), (300, 400), (200, 400), (0, 300)]:
            z = [abs(r['focus_err_dof']) <= 1 for r in fzr if lo <= r['t_ms'] < hi]
            d[f'if{lo}_{hi}'] = np.mean(z) if z else np.nan
            b = [on(r) for r in post if lo <= r['t_ms'] < hi]
            d[f'ob{lo}_{hi}'] = np.mean(b) if b else np.nan
        d['soft'] = next((r['t_ms'] for r in fzr if abs(r['focus_err_dof']) > 1), 600) if fzr else np.nan
        med = lambda L: np.median(L) if L else np.nan
        W = [r for r in post if 100 <= r['t_ms'] < 300]
        d['fh'] = med(
            [r['z_focus_mm'] - r['z_head_mm'] for r in W if r['z_focus_mm'] is not None and r['z_head_mm'] is not None]
        )
        d['fb'] = med(
            [r['z_focus_mm'] - r['z_box_mm'] for r in W if r['z_focus_mm'] is not None and r['z_box_mm'] is not None]
        )
        d['bh'] = med(
            [r['z_box_mm'] - r['z_head_mm'] for r in W if r['z_box_mm'] is not None and r['z_head_mm'] is not None]
        )
        d['flag'] = med([r['focus_lag_ms'] for r in W if r['focus_lag_ms'] is not None])
        P = [r for r in v if r['t_ms'] < 0 and r['z_focus_mm'] is not None]
        d['fb_pre'] = med([r['z_focus_mm'] - r['z_box_mm'] for r in P if r['z_box_mm'] is not None])
        d['fh_pre'] = med([r['z_focus_mm'] - r['z_head_mm'] for r in P if r['z_head_mm'] is not None])
        d['zh_pre'] = med([r['z_head_mm'] for r in v if r['t_ms'] < 0 and r['z_head_mm'] is not None])
        d['zh_250'] = med([r['z_head_mm'] for r in v if 250 <= r['t_ms'] < 300 and r['z_head_mm'] is not None])
        d['dof'] = med([r['dof_mm'] for r in v if r['dof_mm'] is not None])
        d['n'] = len(v)
        out.append(d)
    return out


def label(d):
    s = d['case']
    if d['fmt'] == 4:
        s += ' away' if d['mirror'] else ' towards'
    if d['twigs']:
        s += ' twigs'
    return s
