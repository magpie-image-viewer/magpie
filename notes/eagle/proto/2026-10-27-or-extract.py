#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-27). Own Render spike, pass 1: Box Edges of every pair crop on several greys.
"""For every frame named by a decided owner pair (sets H, C, P, L, R, V1, V2), on the registered 480 px pair crop exactly as
field/pairscore.score_burst places it, run the runtime's track.measure with the noise route off (MAGPIE_RAW_ROUTE=0, so the RAW
Box is made on every frame) and keep, besides the runtime's own inputs of level v3, the two-pass Box Edges (sharplib
measure_u8_2p, the same call, box and ISO as the runtime) on these greys of the same RAW Box decode region:

  J        the embedded Canon JPEG box (the runtime's lib_es_q75_2p, read from the row)
  S        the shipped RAW Box (shrink k 1, MHC, Scoring Tone; the runtime's rb_es_q75_2p)
  O        oracle: our shrunk RAW luma mapped onto the JPEG's own grey levels of the window (rawcrop.tone_curve; reads the JPEG)
  O0       the same oracle tone on the unshrunk full decode (NR ablation)
  Hc       capped Scoring Tone (no clip)
  E        Exposure Tone on absolute luma (5aq)
  Ea       Anchored Exposure Tone (pre-registered Own Render candidate; see 2026-10-27-own-render.py)
  Ea0      Ea on the unshrunk full decode (no NR)
  Ea2      Ea with Box Shrink k 2 (stronger NR)
  S2       Scoring Tone with Box Shrink k 2

Every value is Diffraction-Corrected like fa_tile75 (diffraction.es_fix with the frame's Airy sigma). Per frame also the level v3
inputs (feats), the Empty Target state, and per grey the share of the box at 255 and the tile count. No label is read here
except the frame lists of the pick copies.

usage: 2026-10-27-or-extract.py --out DIR [--sets H,C,P,L,R,V1,V2] [--jobs 8] [--limit-bursts N]"""

import argparse
import json
import math
import os
import sys
import time

os.environ['MAGPIE_RAW_ROUTE'] = '0'  # both boxes on every frame (before field.rawgate is imported)
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO_CODE') or os.path.dirname(
    os.path.dirname(os.path.dirname(HERE))
)  # a checkout at ff16856 with built kernels
DATA = os.environ.get('MAGPIE_DATA') or os.path.join(os.path.dirname(REPO), 'magpie-data')
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))

import importlib.util  # noqa: E402

import numpy as np  # noqa: E402

spec = importlib.util.spec_from_file_location('own_render', os.path.join(HERE, '2026-10-27-own-render.py'))
OR = importlib.util.module_from_spec(spec)
spec.loader.exec_module(OR)

SETS = {
    'H': (f'{DATA}/pairs-hiiso-state4/picks.csv', 'H'),
    'C': (f'{DATA}/pairs-card1017-state/picks.csv', 'C'),
    'P': (f'{DATA}/pairs-afpulse-state/picks.csv', 'P'),
    'L': (f'{DATA}/pairs-lowiso-state/picks.csv', None),  # paths from the set file
    'R': (f'{DATA}/eagle-lowiso/picks/R.csv', 'R'),
    'V1': (f'{DATA}/eagle-lowiso/picks/V1.csv', 'V1'),
    'V2': (f'{DATA}/eagle-lowiso/picks/V2.csv', 'V2'),
}
L_SETFILE = f'{DATA}/pair-sets/lowiso-raw-2026-10-20-t2r.json'
ARMS = ('J', 'S', 'O', 'O0', 'Hc', 'E', 'Ea', 'Ea0', 'Ea2', 'S2')

_CTX = {}  # per frame: jpg, sa, out (arm results)


def roots_of(env_key):
    v = os.environ.get(f'MAGPIE_ROOTS_{env_key}', '').split()
    return [v[i + 1] for i in range(0, len(v) - 1, 2) if v[i] == '--root']


def l_paths():
    d = json.load(open(L_SETFILE))
    m = {}
    for b in d['bursts']:
        ps = [f['path'] for f in b['frames']]
        key = f'{os.path.basename(os.path.dirname(ps[0]))}/{b["first"]}+{b["n_burst"]}'
        m[key] = {os.path.basename(p): p for p in ps}
    return m


def jobs_of(sets, limit=None):
    """[(set, key, crop, names, reg, paths)] of every burst with decided pairs"""
    import validate as V

    out = []
    lmap = l_paths()
    for s in sets:
        path, rk = SETS[s]
        groups = V.read_picks(path, s if s in ('C', 'P', 'R') else '')
        roots = roots_of(rk) if rk else []
        n = 0
        for (key, crop), g in groups.items():
            if not any(p != 'T' for _a, _b, p, _k in g['rows'].values()):
                continue
            names = g['names']
            if s == 'L':
                paths = [lmap.get(key, {}).get(nm) for nm in names]
                paths = [p if p and os.path.isfile(p) else None for p in paths]
            else:
                paths = [V.find(roots, key, nm, s) for nm in names]
            if any(p is None for p in paths):
                print('missing', s, key, file=sys.stderr)
                continue
            out.append((s, key, crop, names, [list(g['reg'][nm]) for nm in names], paths))
            n += 1
            if limit and n >= limit:
                break
    return out


def _measure(grey, bx, iso):
    from field import cppbox, diffraction

    rc, f, be2p = cppbox.measure_u8_2p(np.ascontiguousarray(grey), bx, iso)
    x0, y0, x1, y1 = bx
    clip = float(np.mean(grey[y0:y1, x0:x1] == 255))
    if rc != 0 or not (be2p == be2p) or be2p <= 0:
        return dict(v=None, raw=None, rc=int(rc), clip=clip, tiles=None)
    v = float(diffraction.es_fix(be2p, _CTX['sa'])) if _CTX['sa'] is not None else float(be2p)
    d = f.as_dict()
    return dict(v=v, raw=float(be2p), rc=0, clip=clip, tiles=d.get('tiles', d.get('n_tiles')))


def _hook_box_features(orig):
    """wrap rawgate.box_features: after the runtime's RAW Box, build the other greys from the same decode"""

    def wrapped(path, box, iso, inf, shrink=None):
        res = orig(path, box, iso, inf, shrink=shrink)
        try:
            _arms(path, box, iso, inf, shrink)
        except Exception as e:  # a failed arm leaves the runtime reading standing
            _CTX['out']['err'] = repr(e)
        return res

    return wrapped


def _arms(path, box, iso, inf, shrink):
    from field import rawcrop, rawgate, tjdec

    cw, ch = inf['crop'][2], inf['crop'][3]
    reg = rawgate.box_region(box, cw, ch)
    if reg is None or shrink is None:
        return
    Rd, ib, bx = reg
    o = _CTX['out']
    t = time.perf_counter()
    y1 = rawcrop.box_luma(path, Rd, black=inf['black'], shrink=shrink)  # shipped linear luma (k 1)
    o['ms_luma'] = 1e3 * (time.perf_counter() - t)
    y2 = rawcrop.box_luma(path, Rd, black=inf['black'], shrink=dict(shrink, k=2.0))
    y0 = rawcrop.luma(path, Rd, black=inf['black'], mosaic=shrink['read'])  # full decode, no NR
    J = tjdec.decode_gray(_CTX['jpg'], Rd)
    o['geom_ok'] = J.shape == y1.shape
    o['med_y'] = float(np.median(y1))
    o['p999_y'] = float(np.percentile(y1, 99.9))
    o['gain_a'] = OR.anchor_gain(y1)
    greys = dict(
        S_chk=rawcrop.tone_m(y1),
        Hc=rawcrop.tone_m(y1, cap=True),
        E=OR.tone_expo(y1),
        Ea=OR.tone_anchor(y1),
        Ea0=OR.tone_anchor(y0),
        Ea2=OR.tone_anchor(y2),
        S2=rawcrop.tone_m(y2),
        Jr=J,
    )
    if o['geom_ok']:
        for nm, y in (('O', y1), ('O0', y0)):
            xp, fp = rawcrop.tone_curve(y, J)
            greys[nm] = np.clip(np.rint(np.interp(y, xp, fp)), 0, 255).astype(np.uint8)
    t = time.perf_counter()
    for nm, g in greys.items():
        o['arm_' + nm] = _measure(g, bx, iso)
    o['ms_arms'] = 1e3 * (time.perf_counter() - t)
    x0, y0_, x1, y1_ = bx
    jb = J[y0_:y1_, x0:x1]
    o['jp'] = [float(np.percentile(jb, q)) for q in (1, 50, 99)]


def init():
    from field import rawgate

    if not getattr(rawgate, '_or_hooked', False):
        rawgate.box_features = _hook_box_features(rawgate.box_features)
        rawgate._or_hooked = True


def score_burst(job):
    """one burst -> list of frame dicts"""
    import math as _m

    from field import diffraction, framenoise, pairscore, rawcrop, rawgate

    init()
    s, key, crop, names, reg, paths = job
    x0, y0, side = (int(v) for v in crop.split(','))
    own = []
    for p in paths:
        try:
            r = framenoise.measure_file(p, rawcrop.info(p))
            own.append((float(r['a']), float(r['b_g'])) if r['status'] == 0 and _m.isfinite(r['a']) else None)
        except Exception:
            own.append(None)
    got = [v for v in own if v]
    fill = (float(np.median([v[0] for v in got])), float(np.median([v[1] for v in got]))) if got else None
    noise = [v or fill for v in own]
    frames = []
    for k, p in enumerate(paths):
        fr = dict(set=s, burst=f'{s}|{key}|{crop}', name=names[k], path=p)
        frames.append(fr)
        try:
            row, jpg, _af, (cl, ct) = pairscore.frame_row(p)
        except Exception as e:
            fr['err'] = repr(e)
            continue
        fr['iso'] = row.get('iso')
        dy, dx = reg[k]
        sx, sy = x0 + 2 * int(dx), y0 + 2 * int(dy)
        box = (sx - cl, sy - ct, sx - cl + side, sy - ct + side)
        _CTX.update(jpg=jpg, sa=diffraction.terms(row)['sa'], out=fr)
        ro = {}
        t = time.perf_counter()
        m = pairscore._read(p, jpg, row, box, ro)
        fr['ms_measure'] = 1e3 * (time.perf_counter() - t)
        if m is None:
            fr['err'] = fr.get('err') or 'measure failed'
            continue
        num = pairscore._num
        sn_ref = num(m.get('sn_ref'))
        if sn_ref is None and noise[k] is not None:
            b_g = num(ro.get('raw_bg'))
            sn_ref = num(rawgate.sn_ref_of(noise[k][0], noise[k][1] if b_g is None else b_g, ro.get('raw_full')))
        tg, tl, tu = m.get('tg_state') or '', num(m.get('tg_l')), num(m.get('tg_u'))
        if tl is None and noise[k] is not None:
            tg, tl, tu = rawgate.target_state(ro, noise[k][0])
        nz = noise[k] if noise[k] is not None else (None, None)
        tdm, tdf = (num(v) for v in rawgate.detail_snr_of(ro, nz[0], nz[1]))
        feats = dict(
            fa_p=num(m.get('in_fa_p')),
            fa_tile75=num(m.get('in_fa_tile75')),
            sn_ref=sn_ref,
            es_n50=num(m.get('es_n50')),
            x_E=num(m.get('x_E')),
            tdm=tdm,
            tdf=tdf,
            box_src=m.get('box_src') or 'raw',
            airy=num(m.get('airy')) or 0.0,
            box_mb=num(ro.get('box_mb')),
            box_mb_dir=num(ro.get('box_mb_dir')),
            box_es_dirs=ro.get('box_es_dirs'),
        )
        feats.update(rawgate.parity_inputs(ro))
        fr['feats'] = {kk: (vv if not isinstance(vv, float) or _m.isfinite(vv) else None) for kk, vv in feats.items()}
        fr['tg_state'] = tg
        fr['jpeg_reject'] = m.get('jpeg_reject') or ''
        sa = _CTX['sa']
        fix = lambda v: (
            (float(diffraction.es_fix(v, sa)) if sa is not None else float(v))
            if v is not None and v == v and v > 0
            else None
        )  # noqa: E731
        fr['arm_J'] = dict(v=fix(num(ro.get('lib_es_q75_2p'))), raw=num(ro.get('lib_es_q75_2p')))
        fr['arm_S'] = dict(v=fix(num(ro.get('rb_es_q75_2p'))), raw=num(ro.get('rb_es_q75_2p')))
    return frames


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--sets', default='H,C,P,L,R,V1,V2')
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--limit-bursts', type=int, default=0)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    jobs = jobs_of(a.sets.split(','), a.limit_bursts or None)
    print(f'{len(jobs)} bursts, {sum(len(j[3]) for j in jobs)} frames', flush=True)
    t0 = time.time()
    res = []
    if a.jobs <= 1:
        for j in jobs:
            res.append(score_burst(j))
            print(f'{j[0]} {j[1]} {time.time() - t0:.0f}s', flush=True)
    else:
        import multiprocessing as mp

        with mp.get_context('spawn').Pool(a.jobs) as pool:
            for i, fr in enumerate(pool.imap_unordered(score_burst, jobs)):
                res.append(fr)
                if i % 10 == 0:
                    print(f'{i + 1}/{len(jobs)} {time.time() - t0:.0f}s', flush=True)
    flat = [f for b in res for f in b]
    with open(os.path.join(a.out, 'frames.json'), 'w') as f:
        json.dump(flat, f)
    print(f'done {len(flat)} frames in {time.time() - t0:.0f}s', flush=True)


if __name__ == '__main__':
    main()
