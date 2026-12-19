# SPDX-License-Identifier: GPL-3.0-or-later
"""web/tests/ref_librows.py - the native reference of the browser's Library View rows (web/app/librows.js; never imported at
runtime): field/librows.py build() of every frame of FRAME.jsonl as af_viewer.get_libview_rows calls it for the AF target with
the detector off and no Library View result (the display-map numbers from the stored row, map_numbers' fallback), scored by
rawgate.score_frames after burst.analyse (the frame's explain dict is its mg_ex, the viewer's mgx). The frame gets the
subject-stage columns the browser's frames carry (web/app/burstcols.js subjectFill: NaN, 0 or '' when absent) and no Blur
Meter columns (the browser serves them as None). Each frame is
built three times (bm=1 blind=0, bm=0 blind=0, bm=1 blind=1) on a generated geometry (the sensor crop and size, varied by
frame; none for every seventh frame). Prints one JSON line a frame: path, burst, geom, fr (the frame given to build), outs
(the three replies, NaN as null). Run from the repository root:
    python web/tests/ref_librows.py [--mutate] FRAME.jsonl ROWS_OUT.jsonl > LIBROWS.jsonl
    python web/tests/ref_librows.py --regions N > REGIONS.jsonl
    python web/tests/ref_librows.py --gen N FRAME.jsonl > GEN.jsonl
--regions: librows.regions on N generated boxes and geometries instead (border boxes, small and odd ones).
--gen: librows.build on N generated readings (librows.inputs replaced) on FRAME.jsonl's single-box rows.
--mutate: web/tests/ref_score.py mutate(rows); ROWS_OUT keeps the rows scored (the stored rows of the browser's check,
web/tests/librows_check.mjs)
"""

import hashlib
import json
import math
import os
import sys

import pandas as pd

sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ref_score import clean, mutate

from field import burst, librows, libview, rawgate

SUBJ_NAN = [
    'fa_s_conf',
    'fa_s_iou',
    'fa_s_off',
    'fa_s_cov',
    'fa_s_tile75',
    'fa_s_hf',
    'fa_s_ob',
    'fa_s_ob25',
    'fa_s_obz',
    'fa_s_bb',
    'fa_z_tile75',
    'fa_z_hf',
    'fa_s_bf25',
    's_mode',
    'lib_es_c50',
    'lib_es_n50',
    'lib_ob_med',
    'lib_ob_q25',
    'lib_noise_ref',
    'lib_p_tex',
    'fa_sm_zone',
    'fa_sm_tiles_q',
    'fa_sm_rej',
    'fa_sm_tiles_rej',
    'fa_sm_tiles_meas',
    'gd_z',
    'gd_rel',
    'rgd_ok',
    'rgd_ref',
    'rgd_why',
    'mg_p_base',
    'bl_x',
    'bl_rel',
    'bl_term',
]
BLUR_COLS = [
    'blur_px',
    'blur_dir',
    'blur_lvl',
    'blur_la',
    'blur_lc',
    'blur_tiles',
    'blur_max',
    'blur_region',
    'blur_meas',
    'blur_cap',
]
SUBJ_ZERO = [
    'fa_s_mask',
    'fa_s_tiles',
    'fa_s_obn',
    'fa_s_bbn',
    'fa_z_tiles',
    'fa_s_bfn',
    'lib_tiles_c',
    'lib_tiles_total',
    'lib_ob_n',
    'lib_tx_ok',
]


def num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def map_numbers(row, fr):
    """af_viewer.map_numbers with no Library View result (its fallbacks)"""
    out = {}
    v = num(row.get('lib_es_c50')) or num(fr.get('fa_tile75'))
    if v is not None:
        out['tiles'] = v
    v = num(row.get('lib_es_n50'))
    if v is not None:
        out['edges'] = v
    v = num(row.get('lib_ob_med')) or num(fr.get('fa_ob'))
    if v is not None:
        out['points'] = v
    return out


def geom_of(path, row, i):
    """a sensor crop and size for the frame (rawcrop.info's crop and sensor; img the crop's size), varied by a hash of its path"""
    if i % 7 == 6:
        return {'img': None, 'crop': None, 'sensor': None}
    h = hashlib.sha256(str(path).encode()).digest()
    w = int(num(row.get('img_w')) or 6000)
    hh = int(num(row.get('img_h')) or 4000)
    cl, ct = h[0] % 160, h[1] % 120
    sw, sh = cl + w + h[2] % 96, ct + hh + h[3] % 64
    return {'img': (w, hh), 'crop': (cl, ct, w, hh), 'sensor': (sw, sh)}


def regions_cases(n):
    """librows.regions on n generated AF boxes and geometries (border boxes, sides under 32 px, odd coordinates, no geometry)"""
    import random

    R = random.Random(20261218)
    for i in range(n):
        w, h = R.choice((6000, 6720, 8192, 3000, 641)), R.choice((4000, 4480, 5464, 2000, 427))
        cl, ct = R.randint(0, 200), R.randint(0, 150)
        geom = {
            'img': (w, h),
            'crop': (cl, ct, w, h),
            'sensor': (cl + w + R.randint(0, 120), ct + h + R.randint(0, 80)),
        }
        k = i % 5
        if k == 0:
            geom = {'img': None, 'crop': None, 'sensor': None}
        elif k == 1:
            geom = {'img': (w, h), 'crop': None, 'sensor': None}
        x0 = R.choice((R.randint(-40, 40), R.randint(0, w), w - R.randint(0, 60)))
        y0 = R.choice((R.randint(-40, 40), R.randint(0, h), h - R.randint(0, 60)))
        bw, bh = (
            R.choice((R.randint(1, 31), R.randint(32, 64), R.randint(64, 900))),
            R.choice((R.randint(1, 31), R.randint(32, 900))),
        )
        box = (x0, y0, x0 + bw, y0 + bh)
        print(json.dumps({'box': box, 'geom': geom, 'out': clean(librows.regions(box, geom))}))


def mutate_more(rows):
    """three more paths of the evidence rows on the rows ref_score.mutate leaves alone (every sixth): no reading at all
    (not measurable), the noise raised far above the detail (noise-limited) and a plain target (no Box Edges and no
    edge width: RAW Detail and the Spectral Cutoff carry the level)"""
    out = []
    for i, r in enumerate(rows):
        r = dict(r)
        k = i % 18
        none = {'rb_es_q75': None, 'raw_ew_s': None, 'raw_ew_x': None}
        if k == 0:
            r.update(none, raw_cut=None, raw_cx=None, raw_ew_state=None, lum_z2_log10=None, lum_r2post=None)
        elif k == 6 and r.get('raw_bg') is not None:
            r.update(none, raw_bg=float(r['raw_bg']) * 1e4 + 1e4)
        elif k == 12:
            r.update(none)
        out.append(r)
    return out


def gen_cases(n, frame_path):
    """librows.build on n generated readings (librows.inputs replaced: the features dict is given), on the stored rows and
    frames of FRAME.jsonl's single-box frames (their AF box, raw_cx, ISO), with the frame's mg_p, level and cap those of
    merged.explain of the readings (its ex): every path of the rows the real frames reach rarely (unrated main frames, a
    plain target with RAW Detail, J5, clipped noise). Generator after eagle's review of web-evidence-5"""
    import random

    from field import merged

    with open(frame_path) as fh:
        base = [json.loads(line) for line in fh if line.strip()]
    base = [r for r in base if 'error' not in r and r.get('af_mode') == 'single']
    R = random.Random(20261218)

    def maybe(v, p=0.25):
        return None if R.random() < p else v

    for i in range(n):
        row = base[i % len(base)]
        f = {
            'fa_p': maybe(R.random()),
            'fa_tile75': maybe(R.uniform(0.08, 0.45), 0.4),
            'sn_ref': R.choice([R.uniform(0.3, 30), R.uniform(0.3, 6), None]),
            'x_E': maybe(R.uniform(-2, 3), 0.4),
            'es_n50': maybe(R.uniform(0.05, 0.4)),
            'tdf': maybe(R.uniform(-0.6, 1.5), 0.2),
            'tdm': maybe(R.uniform(-0.6, 1.5)),
            'airy': R.choice([0.0, R.uniform(0.3, 3.0)]),
            'raw_cut': maybe(R.uniform(0.003, 0.25), 0.4),
            'ew_s': R.choice([math.nan, R.uniform(0.3, 8.0), 0.40]),
            'c_zc': maybe(R.uniform(-1, 2)),
            'lum_z2_log10': maybe(R.uniform(-0.6, 2), 0.4),
            'lum_r2post': maybe(R.uniform(-0.2, 0.9), 0.4),
            'box_src': 'raw',
            'ew_state': R.choice(['edge', 'texture', None]),
        }
        if R.random() < 0.15:  # a directional smear (merged.motion_smear): the Level Cap's cap and floor
            f.update(box_mb=0.3, box_es_dirs='0.1 0.3')
        ex = merged.explain(f)
        fr = dict(
            row,
            mg_p=ex['p'],
            mg_uabs=ex.get('u_abs'),
            mg_model=ex['model'],
            mg_why='',
            mg_cap=ex.get('capped') or '',
            level=ex['level'],
        )
        for k in BLUR_COLS:
            fr[k] = None
        fr['subj_box'] = '' if not isinstance(row.get('subj_box'), str) else row['subj_box']
        geom = geom_of(row['path'], row, i)
        librows.inputs = lambda fr_, row_, rawf_, f=f: (dict(f), True, None)
        outs = []
        for bm, blind in ((True, False), (False, False), (True, True)):
            o = librows.build(
                fr,
                row,
                None,
                'no RAW reading: test',
                geom,
                None,
                bm=bm,
                blind=blind,
                box=None,
                scored=True,
                maps=map_numbers(row, fr),
                ex=ex,
            )
            o.update(file=os.path.basename(row['path']), mode='box', basis='af', header='AF box')
            outs.append(clean(libview.clean(o)))
        g = {k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in f.items()}
        g['ew_s_nan'] = math.isnan(f['ew_s'])
        g['_smear'] = merged.motion_smear(f)
        print(
            json.dumps(
                {'path': row['path'], 'geom': geom, 'fr': clean(fr), 'row': clean(row), 'feats': g, 'outs': outs},
                default=str,
            )
        )


def merged_of(fr, row, rawf, why, ex):
    """af_viewer.merged_of on a frame the analysis pass gave its RAW features (rawgate.stored): [the Inspector's headline
    (libview.merged_view, cleaned), why it is None]"""
    from field import regdetail

    if fr.get('tg_state') and fr.get('mg_why'):
        return [None, fr['mg_why']]
    if fr.get('af_mode') != 'single' and not fr.get('zone_box'):
        return [None, fr.get('mg_why') or 'the merged model scores the AF box of single-box frames or the target zone']
    m = libview.merged_view(fr, row, rawf, why, ex if not fr.get('zone_box') else None)
    if not m:
        return [None, 'the frame has no box reading in its AF box']
    m['rgd'], m['p_base'] = regdetail.describe(fr), librows._num(fr.get('mg_p_base'))
    return [clean(libview.clean(m)), None]


def main(argv):
    from field import regdetail

    if not regdetail.enabled():  # the advisory rows would read "libsharp not available" (eagle): set MAGPIE_SHARPLIB
        sys.exit('ref_librows.py: the sharplib library is not loaded (MAGPIE_SHARPLIB): the reference would differ')
    if argv[:1] == ['--gen']:
        gen_cases(int(argv[1]), argv[2])
        return
    if argv[:1] == ['--regions']:
        regions_cases(int(argv[1]))
        return
    mut = '--mutate' in argv
    argv = [a for a in argv if a != '--mutate']
    with open(argv[0]) as fh:
        rows = [json.loads(line) for line in fh if line.strip()]
    rows = [r for r in rows if 'error' not in r]
    if mut:
        rows = mutate_more(mutate(rows))
    with open(argv[1], 'w') as fh:
        fh.writelines(json.dumps(r, default=str) + '\n' for r in rows)
    stored = {r['path']: r for r in rows}
    df = burst.analyse(pd.DataFrame(rows))
    rawgate.score_frames(df)
    recs = df.to_dict('records')
    for i, r in enumerate(recs):
        row = stored[r['path']]
        ex = r.pop('mg_ex', None)
        fr = dict(r)
        box = fr.get('af_mode') == 'single'
        for k in SUBJ_NAN:
            fr.setdefault(k, math.nan)
        for k in SUBJ_ZERO:
            fr.setdefault(k, 0 if box else None)
        if not isinstance(fr.get('subj_box'), str):  # absent in the row (pandas gave NaN): subjectFill's value
            fr['subj_box'] = '' if box else None
        for (
            k
        ) in BLUR_COLS:  # the browser serves no Blur Meter columns (af_viewer.py BLUR_COLS with the Motion switch off)
            fr[k] = None
        fr['level'] = fr.get('mg_level') or 'nodata'
        geom = geom_of(r['path'], row, i)
        rawf, why = rawgate.stored({**fr, **row, 'raw_a_used': fr.get('raw_a_used'), 'raw_step': fr.get('raw_step')})
        peers = [f for f in recs if f.get('burst') == fr.get('burst')]

        def fin(v):
            return num(v) is not None

        bst = {
            'n': len(peers),
            'reg': sum(1 for f in peers if f.get('rgd_ok') == 1 and fin(f.get('gd_z'))),
            'pending': any(
                (f.get('af_mode') == 'single' or f.get('zone_box')) and not fin(f.get('rgd_ok')) for f in peers
            ),
        }
        outs = []
        for bm, blind in ((True, False), (False, False), (True, True)):
            o = librows.build(
                fr,
                row,
                rawf,
                why,
                geom,
                None,
                bm=bm,
                blind=blind,
                box=None,
                scored=True,
                scored_why=None,
                burst=bst if 'rgd_ok' in fr else None,
                maps=map_numbers(row, fr),
                ex=ex if isinstance(ex, dict) else None,
            )
            o.update(file=os.path.basename(r['path']), mode='box', basis='af', header='AF box')
            outs.append(clean(libview.clean(o)))
        print(
            json.dumps(
                {
                    'path': r['path'],
                    'burst': clean(r.get('burst')),
                    'geom': geom,
                    'fr': clean(fr),
                    'outs': outs,
                    'merged': merged_of(fr, row, rawf, why, ex if isinstance(ex, dict) else None),
                    'nofeat': not (rawf or why),
                },
                default=str,
            )
        )


if __name__ == '__main__':
    main(sys.argv[1:])
