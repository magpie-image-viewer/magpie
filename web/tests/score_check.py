# SPDX-License-Identifier: GPL-3.0-or-later
"""web/tests/score_check.py - the browser engine's Fusion Score (web/engine/score.cpp, built natively as a shared library)
against the native Python in the same process (never imported at runtime). Four checks:
  consts  the constants and the U_GRID of levelv3 (all 750 values bit for bit)
  level   levelv3.level_of on every call the scoring of the rows makes and on N generated inputs (each field None, a value at
          a threshold, just off it, or random): state and capped exact, S, u, u1, u2, ue, u_lim, ln within TOL relative
  bd      levelv3.breakdown (the Library View's composition of S) on the same inputs: binding, censored, used and the why
          texts exact, the numbers within BD_TOL (finite differences of the log likelihood: an ulp of libm is amplified)
  fx      rawgate.merged_inputs of every row of the tables (the readings the Library View's rows show) against mw_score's
          fx_* columns
  table   rawgate.score_frames on the rows of FRAME.jsonl files (web/tests/ref_frame.py, after burst.analyse) against
          mw_score on the same rows marshalled as web/app/score.js does: the scored columns, the levels, ranks, why and cap texts
A discrete mismatch prints the margin of the reading that decides it. Run from the repository root, SHARP_ISA=scalar not needed
(no library call):
    g++ -std=c++17 -O2 -ffp-contract=off -shared -fPIC -o LIB web/engine/score.cpp
    python web/tests/score_check.py LIB [--fuzz N] FRAME.jsonl...
"""

import ctypes
import json
import math
import os
import random
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.getcwd())
from field import burst, cutofflib, emptytarget, framenoise, levelv3, merged, rawgate
from web.tests.ref_score import mutate

TOL = 1e-9  # relative, for the continuous outputs (libm and numpy's SIMD exp / log differ by an ulp)
args = sys.argv[1:]
lib = ctypes.CDLL(args.pop(0))
fuzz = 20000
if args and args[0] == '--fuzz':
    fuzz = int(args[1])
    args = args[2:]
lib.mw_score_fields.restype = ctypes.c_void_p
lib.mw_score_consts.restype = ctypes.c_void_p
lib.mw_score.restype = ctypes.c_void_p
lib.mw_free.argtypes = [ctypes.c_void_p]
lib.mw_breakdown.restype = ctypes.c_void_p
BD_TOL = 1e-7


def text(p):
    s = ctypes.string_at(p).decode()
    lib.mw_free(p)
    return s


FIELDS = json.loads(text(lib.mw_score_fields()))
assert len(FIELDS) == lib.mw_score_nfields(), 'field list'
bad = 0


def close(a, b, tol=TOL):
    if a is None or b is None:
        return a is None and b is None
    if math.isnan(a) or math.isnan(b):
        return math.isnan(a) and math.isnan(b)
    return a == b or abs(a - b) <= tol * max(abs(a), abs(b), 1e-300) or abs(a - b) < 1e-12


# ---- consts ----
c = json.loads(text(lib.mw_score_consts()))
want = {
    'D_PIX': levelv3.D_PIX,
    'KD_LIM': levelv3.KD_LIM,
    'SN_CLIP': levelv3.SN_CLIP,
    'EW_PIN': levelv3.EW_PIN,
    'RD_Z': levelv3.RD_Z,
    'RD_X_FLOOR': levelv3.RD_X_FLOOR,
    'CUT_PIN': levelv3.CUT_PIN,
    'grid_sum': float(np.sum(levelv3.U_GRID)),
    'grid_last': float(levelv3.U_GRID[-1]),
    'grid_1': float(levelv3.U_GRID[1]),
}
from field import diffraction

want['S0_PX'] = diffraction.S0_PX
# the constants web/app/librows.js reads from the module
want.update(
    BETA=levelv3.BETA,
    CAP_S=levelv3.CAP_S,
    SN_MAX=merged.SN_MAX,
    K_SLOPE=merged.K_SLOPE,
    Z_F_MIN=levelv3.Z_F_MIN,
    BANDS=list(levelv3.BANDS),
    MAIN_S0=merged.MAIN['s0'],
    MAIN_LO=merged.MAIN['lo'],
    MAIN_HI=merged.MAIN['hi'],
    J5_BIAS=merged.J5['bias'],
    J5_CUTS=list(merged.J5_CUTS),
    J5_T=[list(t[1:]) for t in merged.J5['terms']],
    MODEL_V=merged.MODEL_V,
)
for k, py in (('D_PIX', merged.D_PIX), ('BETA', merged.BETA), ('BANDS', list(merged.BANDS))):  # merged's own copies
    if want[k] != py:
        print(f'consts: merged.{k} {py!r} != levelv3 {want[k]!r}')
        bad += 1
if [t[0] for t in merged.J5['terms']] != ['fa_p', 'fa_tile75']:
    print('consts: J5 terms are not fa_p, fa_tile75')
    bad += 1
for k, v in want.items():
    if c[k] != v:
        print(f'consts: {k} {c[k]!r} != {v!r}')
        bad += 1
g = (ctypes.c_double * 750)()
lib.mw_score_grid(g)
if len(levelv3.U_GRID) != 750 or any(g[i] != levelv3.U_GRID[i] for i in range(750)):
    print('consts: U_GRID differs')
    bad += 1
print(f'consts: {"same" if not bad else "FAIL"}')

# ---- level ----
LV_KEYS = ('fa_tile75', 'raw_cut', 'sn_ref', 'airy', 'tdf', 'ew_s', 'c_zc', 'lum_z2_log10')
STATES = ('measured', 'blur-evidenced', 'noise-limited', 'not-measurable')
OUT = ('S', 'u', 'u1', 'u2', 'ue', 'u_lim', 'ln')


def d(v):
    return math.nan if v is None else float(v)


def level_c(f, smear):
    a = (ctypes.c_double * 8)(*[d(f.get(k)) for k in LV_KEYS])
    o = (ctypes.c_double * 9)()
    lib.mw_level_of(a, int(bool(smear)), o)
    r = {'state': STATES[int(o[0])], 'capped': bool(o[8])}
    for k, v in zip(OUT, o[1:8]):
        r[k] = None if math.isnan(v) else v
    return r


def level_cmp(f, smear, tag):
    p = levelv3.level_of(dict(f, box_src='raw'), smear)
    q = level_c(f, smear)
    d = []
    if p['state'] != q['state'] or bool(p['capped']) != q['capped']:
        d.append(f'state {p["state"]}/{q["state"]} capped {p["capped"]}/{q["capped"]}')
    for k in OUT:
        if not close(p[k], q[k]):
            d.append(f'{k} {p[k]!r} != {q[k]!r}')
    if d:
        print(f'level {tag}: ' + '; '.join(d) + f' (f {json.dumps({k: f.get(k) for k in LV_KEYS})}, smear {smear})')
    return 1 if d else 0


BD_NUM = ('base', 'noise', 'cap', 'rest', 'total')
BD_ROW = ('w', 'c', 'm', 'sd_u')


def bd_cmp(f, smear, tag):
    # rawgate.merged_inputs gives ew_s as a float (NaN when missing, never None), which the gate's reason reads
    f = dict(f, ew_s=math.nan if f.get('ew_s') is None else f['ew_s'])
    p = levelv3.breakdown(dict(f, box_src='raw'), smear)
    a = (ctypes.c_double * 8)(*[d(f.get(k)) for k in LV_KEYS])
    q = json.loads(text(lib.mw_breakdown(a, int(bool(smear)))))
    dd = []
    for k in BD_NUM:
        if not close(p[k], q[k], BD_TOL):
            dd.append(f'{k} {p[k]!r} != {q[k]!r}')
    if p['binding'] != q['binding']:
        dd.append(f'binding {p["binding"]!r} != {q["binding"]!r}')
    for k in ('u', 'ln', 'S'):
        if not close(p['level'][k], q['lv_' + k]):
            dd.append(f'level {k} {p["level"][k]!r} != {q["lv_" + k]!r}')
    for rk in ('be', 'cut', 'ew', 'rd'):
        pr, qr = p['rows'][rk], q['rows'][rk]
        for k in BD_ROW:
            if not close(pr[k], qr[k], BD_TOL):
                dd.append(f'{rk}.{k} {pr[k]!r} != {qr[k]!r}')
        for k in ('censored', 'used', 'why'):
            if pr[k] != qr[k]:
                dd.append(f'{rk}.{k} {pr[k]!r} != {qr[k]!r}')
    if dd:
        print(f'bd {tag}: ' + '; '.join(dd) + f' (f {json.dumps({k: f.get(k) for k in LV_KEYS})}, smear {smear})')
    return 1 if dd else 0


calls = []
_lo = levelv3.level_of


def spy(f, smear):
    calls.append((dict(f), smear))
    return _lo(f, smear)


# the value pools of the generated inputs: None, the thresholds each side, the pins, random
EPS = 1e-12
R = random.Random(20261208)
POOL = {
    'fa_tile75': [
        None,
        0.0,
        -0.1,
        2 ** -levelv3.BE['hi'],
        2 ** -levelv3.BE['hi'] * (1 + EPS),
        2 ** -levelv3.BE['hi'] * (1 - EPS),
    ],
    'raw_cut': [
        None,
        levelv3.CUT_PIN,
        levelv3.CUT_PIN * (1 + 2e-9),
        levelv3.F_FINE,
        levelv3.F_FINE * (1 - EPS),
        0.25,
        0.25 * (1 + EPS),
        0.0,
    ],
    'sn_ref': [levelv3.SN_CLIP, levelv3.SN_CLIP * (1 + EPS), levelv3.S0, 0.5, 40.0],
    'airy': [0.0, None, 0.5, 4.0],
    'tdf': [None, math.log10(3.0), math.log10(3.0) - EPS, -0.5, 1.5],
    'ew_s': [None, math.nan, 0.40, 0.40 + 1e-9, 0.40 + 2e-9, 0.2, 0.0, -1.0],
    'c_zc': [None, levelv3.CZC_PIN, levelv3.CZC_PIN - EPS, levelv3.RD_CZC, levelv3.RD_CZC - EPS, -1.0],
    'lum_z2_log10': [None, math.nan, -levelv3.RD_X_FLOOR, -levelv3.RD_X_FLOOR + 2e-9, levelv3.RD_Z, levelv3.RD_Z - EPS],
}
RAND = {
    'fa_tile75': lambda: R.uniform(0.02, 0.5),
    'raw_cut': lambda: 2 ** R.uniform(-7.5, -1.5),
    'sn_ref': lambda: 2 ** R.uniform(-1.5, 4.5),
    'airy': lambda: R.uniform(0, 5),
    'tdf': lambda: R.uniform(-1, 2.5),
    'ew_s': lambda: 2 ** R.uniform(-2, 3),
    'c_zc': lambda: R.uniform(-1, 4),
    'lum_z2_log10': lambda: R.uniform(-0.6, 2.5),
}


def gen():
    f = {}
    for k in LV_KEYS:
        f[k] = R.choice(POOL[k]) if R.random() < 0.35 else RAND[k]()
    return f, R.random() < 0.15


# ---- table ----
def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return math.nan


def floats(t, n):
    """the numbers of a packed text, as Python's [float(x) for x in str(t).split(',')], None when one fails or n does not fit"""
    try:
        v = [float(x) for x in str(t).split(',')]
    except ValueError:
        return None
    return v if len(v) in n else None


IDS = {}


def sid(v):
    if v is None:
        return -1.0
    return float(IDS.setdefault(('s', v) if isinstance(v, str) else ('x', repr(v)), len(IDS)))


def marshal(r):
    """one row dict -> the input row of mw_score (FIELDS order), as web/app/score.js builds it"""
    x = dict.fromkeys(FIELDS, math.nan)
    x['burst'] = _f(r.get('burst'))
    x['single'] = 1.0 if r.get('af_mode') == 'single' else 0.0
    x['cpp'] = 1.0 if r.get('box_backend') == 'cpp' else 0.0
    x['hold'] = 1.0 if ('zone_hold' in r and str(r['zone_hold'])) else 0.0
    x['gate'] = {'on': 1.0, 'off': 2.0, 'fail': 3.0}.get(r.get('raw_gate'), 0.0)
    for k in (
        'rb_rc',
        'iso',
        'raw_nbits',
        'fnum',
        'raw_a',
        'raw_a_se',
        'raw_bins',
        'raw_mw',
        'raw_bg',
        'raw_contam',
        'raw_full',
        'fn_a',
        'fn_step',
        'fl',
        'fd_mm',
        'sensor_diag',
        'img_w',
        'img_h',
        'raw_ew_x',
        'raw_ew_s',
        'box_mb',
        'blur_px',
        'lum_z2_log10',
        'raw_cut',
    ):
        x[k] = _f(r.get(k))
    for p in ('rb_', 'lib_'):
        for k in ('es_c50', 'es_n50', 'ob_q25', 'ob_med', 'ob_n', 'tiles_c', 'hf_n', 'tx_ok', 'p_tex', 'es_q75_2p'):
            x[p + k] = _f(r.get(p + k))
    x['model_id'] = sid(r.get('Model'))
    x['shutter_id'] = sid(r.get('ShutterMode'))
    cr = framenoise._craw(r.get('Quality'))
    x['craw'] = -1.0 if cr is None else float(cr)
    x['ew_state'] = {'edge': 1.0, 'texture': 2.0}.get(r.get('raw_ew_state'), 0.0)
    ds = r.get('box_es_dirs')  # merged.motion_smear: Python's min of the parsed list
    if isinstance(ds, str) and ds:
        try:
            v = [float(t) for t in ds.split() if t.strip()]
            x['dirs_min'] = min(v) if v else math.nan
        except ValueError:
            pass
    td = floats(r.get('raw_td', ''), (9, 11))
    x['td_n'] = float(len(td)) if td else 0.0
    for i, v in enumerate(td or []):
        x[f'td{i}'] = v
    cx = floats(r.get('raw_cx', ''), (2 + 2 * cutofflib.BINS,))
    x['cx_n'] = 1.0 if cx else 0.0
    for i, v in enumerate((cx or [])[2:]):
        x[f'cx{i}'] = v
    return [x[k] for k in FIELDS]


def why_text(code, r, feats):
    if code == 'notarget':
        return str(r.get('zone_why') or '') or rawgate.NO_TARGET_WHY
    return {
        'notcpp': "the merged model needs the C++ library's box features (cpp box backend)",
        'nodata': 'no box data (the library read nothing in the box)',
        'empty': emptytarget.WHY.get('empty'),
        'noisy': emptytarget.WHY.get('noisy'),
        'notmeas': merged._V3_WHY['not-measurable'],
        'noiselim': merged._V3_WHY['noise-limited'],
        'noread': merged._V3_WHY['none'],
        'j5noise': 'no reference-exposure noise: the frame has no noise line',
        'motion': merged.MOTION_WHY,
        'overnoise': merged.OVERNOISE_WHY,
        'noedge': merged.NOEDGE_WHY,
        'j5raw': rawgate.raw_box_why(r),
        'hold': str(r.get('zone_hold')),
    }.get(code, '')


NUM = (
    'mg_p',
    'mg_rank',
    'mg_p_lvl',
    'mg_e',
    'mg_uabs',
    'mg_airy',
    'mg_tile75',
    'tg_l',
    'tg_u',
    'raw_a_used',
    'raw_step',
    'rb_sn_ref',
)
STR = (('model', 'mg_model'), ('level', 'mg_level'), ('box_src', 'mg_box_src'), ('tg_state', 'tg_state'))
EXACT = ('mg_rank', 'raw_step')


def table(path):
    mut = path.endswith('+mut')
    path = path[:-4] if mut else path
    with open(path) as fh:
        rows = [json.loads(line) for line in fh if line.strip()]
    rows = [r for r in rows if 'error' not in r]
    if mut:
        rows = mutate(rows)
    df = burst.analyse(pd.DataFrame(rows))
    recs = df.to_dict('records')
    X = np.array([marshal(r) for r in recs], float)
    rawgate.score_frames(df)
    out = json.loads(text(lib.mw_score(X.ctypes.data_as(ctypes.POINTER(ctypes.c_double)), len(recs))))
    nb = 0
    for i, (r, o) in enumerate(zip(df.to_dict('records'), out)):
        d = []
        for k in NUM:
            p, q = _f(r.get(k)), o.get(k)
            q = math.nan if q is None else q
            if k in EXACT and not (p == q or (math.isnan(p) and math.isnan(q))) or not close(p, q):
                d.append(f'{k} {p!r} != {q!r}')
        for a, b in STR:
            p = r.get(b)
            p = '' if p is None or (isinstance(p, float) and math.isnan(p)) else p
            if p != o[a]:
                d.append(f'{b} {p!r} != {o[a]!r}')
        for k in ('diff_neff', 'diff_sa', 'diff_dr2'):
            p, q = _f(r.get(k)), o.get(k)
            if r.get('af_mode') == 'single' and not close(p, math.nan if q is None else q):
                d.append(f'{k} {p!r} != {q!r}')
        if r.get('af_mode') == 'single' and (r.get('diff') or None) != o.get('diff'):
            d.append(f'diff {r.get("diff")!r} != {o.get("diff")!r}')
        ex = r.get('mg_ex') or {}
        if why_text(o['why'], r, None) != (r.get('mg_why') or ''):
            d.append(f'mg_why {r.get("mg_why")!r} != {o["why"]} {why_text(o["why"], r, None)!r}')
        if why_text(o['cap'], r, None) != (r.get('mg_cap') or ''):
            d.append(f'mg_cap {r.get("mg_cap")!r} != {o["cap"]}')
        # the Library View's readings of the frame (rawgate.merged_inputs; librows.inputs): fx_*
        fx, _, _ = rawgate.merged_inputs(r)
        for k, q in (
            ('fa_p', 'fx_p'),
            ('fa_tile75', 'fx_tile'),
            ('sn_ref', 'fx_sn'),
            ('tdm', 'fx_tdm'),
            ('tdf', 'fx_tdf'),
            ('c_zc', 'fx_czc'),
            ('airy', 'fx_airy'),
        ):
            p_, q_ = _f(fx.get(k)), o.get(q)
            if not close(p_, math.nan if q_ is None else q_):
                d.append(f'fx {k} {p_!r} != {q_!r}')
        from field import cppmodel

        a_ = rawgate.noise_of(r)[0]  # the slope rawgate.stored reads (librows.js rawWhy)
        if not close(a_, math.nan if o.get('fx_a') is None else o['fx_a']):
            d.append(f'fx a {a_!r} != {o.get("fx_a")!r}')
        if bool(cppmodel.has_raw_box(r)) != o['fx_raw'] or bool(merged.motion_smear(fx)) != o['fx_smear']:
            d.append(f'fx raw_box {o["fx_raw"]} / smear {o["fx_smear"]}')
        if d:
            nb += 1
            v3 = ex.get('v3') or {}
            print(
                f'table {os.path.basename(str(r.get("path") or r.get("file")))}: '
                + '; '.join(d)
                + f' (v3 {v3.get("state")} S {_f(r.get("mg_p")) * 100!r} / {o.get("v3_S")!r})'
            )
    tally = {}
    for o in out:
        for k in ('model', 'level', 'tg_state', 'why', 'raw_step'):
            t = f'{k}={o[k]}'
            tally[t] = tally.get(t, 0) + 1
    print(
        f'table {os.path.basename(path)}{"+mut" * mut}: {len(out) - nb}/{len(out)} rows same; '
        + ', '.join(f'{k} {v}' for k, v in sorted(tally.items()))
    )
    return nb


def cover(f, smear, cnt):
    """count the level_of branches an input reaches (the check is only as good as what it reaches)"""
    g, why = levelv3.gate(dict(f, box_src='raw'))
    r = levelv3.level_of(dict(f, box_src='raw'), smear)
    xb, xc = levelv3._lg(g.get('fa_tile75')), levelv3._lg(g.get('raw_cut'))
    xr = levelv3.rd_x(g)[0]
    tags = ['state ' + r['state'], 'smear' if smear else 'no smear', 'S None' if r['S'] is None else 'S']
    tags += ['PIN guard'] * bool(why['cut']) + ['Texture Width Gate'] * bool(why['ew'])
    tags += ['ew at floor'] * bool(r['ue'] is not None and g['ew_s'] <= 0.40 + 1e-9) + ['ew bound'] * bool(
        r['ue'] is not None
    )
    tags += ['rd used'] * bool(xr is not None and (xb is not None or xc is not None))
    tags += ['rd at floor'] * bool(xr is not None and xr >= levelv3.RD_X_FLOOR - 1e-9)
    tags += ['BE at hi'] * bool(xb is not None and xb >= levelv3.BE['hi'] - 1e-9)
    tags += ['cut at Nyquist'] * bool(xc is not None and xc <= levelv3.X_NYQ + 1e-9)
    tags += ['c_zc None'] * (g.get('c_zc') is None) + ['capped'] * bool(r['capped'])
    tags += ['S 100'] * (r['S'] == 100.0)
    for t in tags:
        cnt[t] = cnt.get(t, 0) + 1


levelv3.level_of = spy
nt = sum(table(p) for p in args)
levelv3.level_of = _lo
bad += nt
nb = sum(bd_cmp(f, s, f'call {i}') for i, (f, s) in enumerate(calls))
print(f'bd: {len(calls) - nb}/{len(calls)} scoring calls same')
R2 = random.Random(20261218)
R, R0 = R2, R
nbg = 0
for i in range(fuzz):
    f, s = gen()
    nbg += bd_cmp(f, s, f'gen {i}')
R = R0
print(f'bd: {fuzz - nbg}/{fuzz} generated inputs same')
bad += nb + nbg
nl = sum(level_cmp(f, s, f'call {i}') for i, (f, s) in enumerate(calls))
print(f'level: {len(calls) - nl}/{len(calls)} scoring calls same')
ng = 0
for i in range(fuzz):
    f, s = gen()
    ng += level_cmp(f, s, f'gen {i}')
print(f'level: {fuzz - ng}/{fuzz} generated inputs same')
cs, cg = {}, {}
for f, s in calls:
    cover(f, s, cs)
R.seed(20261208)
for i in range(fuzz):
    cover(*gen(), cg)
print('coverage (scoring calls / generated):')
for t in sorted(set(cs) | set(cg)):
    print(f'  {t}: {cs.get(t, 0)} / {cg.get(t, 0)}')
bad += nl + ng
print('OK' if not bad else f'FAIL ({bad})')
sys.exit(1 if bad else 0)
