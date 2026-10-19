#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Own-encode study, pass 2: every arm's box readings below ISO 1600.
"""For every frame below ISO 1600 that 2026-10-20-oj-score.py kept as an npz, builds the arm greys and measures each with the
same library call on the same region (2026-10-20-jl-ablate.py box_feats: cppbox.measure_u8 -> fa_p with the Diffraction
Correction, diffraction.tile75, es_n50; RAW Box prefix rb_). Output: arms.json {ck: {frame index: {arm: [fa_p, tile75,
es_n50]}}}, plus per-frame checks (grid alignment, clipping) and the codec timings.

Inputs per frame: S = rawcrop.tone_m(y_shr) (the shipped RAW Box grey, Scoring Tone), E = the Exposure Tone of y_shr, J = the
camera JPEG grey, O = the ORACLE tone (y_shr mapped onto J's grey levels per window, rawcrop.tone_curve; JPEG-dependent,
an ablation bound only). The DCT grid offset comes from the crop's JPEG-px origin (codecs.grid_offset).

Arms (name: input -> step):
  S, E, J, O                          the inputs themselves (S, E and J reproduce pass 1)
  S_dC, E_dC, O_dC                    numpy 8 x 8 DCT quantise / dequantise with Canon's luma table, camera grid
  E_q75 E_q81 E_q90 E_q95             numpy DCT with the IJG table at that quality, camera grid
  E_st1 E_st2 S_st1                   frequency-flat DCT soft threshold at k sigma(m) (k 1, 2), camera grid (NR control)
  S_pj<q> E_pj<q>                     Pillow (libjpeg-turbo) grey JPEG at IJG q 50 75 81 90 95, camera grid
  S_jx<d> E_jx<d>                     JPEG XL, cjxl -d d -e 7, d 0.5 1 1.5 2 3
  S_av<q> E_av<q>                     AVIF (aom), -q q -s 6, 4:4:4, q 50 65 80 90
  E_av65nf                            AVIF q 65 with CDEF and loop restoration off (enable-cdef=0, enable-restoration=0)
  E_av65dn                            AVIF q 65 with aom's denoiser and film-grain synthesis (denoise-noise-level=10)
  P, P_dC                             (with --curve) Pc: ONE fixed pooled Canon curve on the absolute luma (2026-10-20-oj-curve.py),
                                      alone and through the Canon-table DCT; no JPEG input per frame

usage: oj-arms.py --scores scores.json --npz-dir DIR --out arms.json [--only ARM,ARM] [--tmp DIR]"""

import argparse
import importlib.util
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, REPO)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


AB = _load('jlablate', os.path.join(HERE, '2026-10-20-jl-ablate.py'))  # box_feats, oracle_tone, u8
ET = _load('jlexptone', os.path.join(HERE, '2026-10-20-jl-exposure-tone.py'))
CO = _load('ojcodecs', os.path.join(HERE, '2026-10-20-oj-codecs.py'))

PJ_Q = (50, 75, 81, 90, 95)
JX_D = (0.5, 1, 1.5, 2, 3)
AV_Q = (50, 65, 80, 90)


def arm_specs(tmp):
    """name -> (input key, function(grey, ox, oy) -> grey)"""
    A = {}
    for k in ('S', 'E', 'J', 'O'):
        A[k] = (k, lambda g, ox, oy: g)
    for k in ('S', 'E', 'O'):
        A[f'{k}_dC'] = (k, lambda g, ox, oy: CO.dct_quantise(g, CO.CANON_LUMA, ox, oy))
    for q in (75, 81, 90, 95):
        A[f'E_q{q}'] = ('E', lambda g, ox, oy, q=q: CO.dct_quantise(g, CO.ijg_table(q), ox, oy))
    A['E_st1'] = ('E', lambda g, ox, oy: CO.dct_soft_threshold(g, 1.0, ox, oy))
    A['E_st2'] = ('E', lambda g, ox, oy: CO.dct_soft_threshold(g, 2.0, ox, oy))
    A['S_st1'] = ('S', lambda g, ox, oy: CO.dct_soft_threshold(g, 1.0, ox, oy))
    for k in ('S', 'E'):
        for q in PJ_Q:
            A[f'{k}_pj{q}'] = (k, lambda g, ox, oy, q=q: CO.pillow_jpeg(g, quality=q, ox=ox, oy=oy))
        for d in JX_D:
            A[f'{k}_jx{d}'] = (k, lambda g, ox, oy, d=d: CO.jxl(g, d, 7, tmp))
        for q in AV_Q:
            A[f'{k}_av{q}'] = (k, lambda g, ox, oy, q=q: CO.avif(g, q, 6, tmp))
    A['E_av65nf'] = ('E', lambda g, ox, oy: CO.avif(g, 65, 6, tmp, extra=('enable-cdef=0', 'enable-restoration=0')))
    A['E_av65dn'] = ('E', lambda g, ox, oy: CO.avif(g, 65, 6, tmp, extra=('denoise-noise-level=10',)))
    if CURVE is not None:
        A['P'] = ('P', lambda g, ox, oy: g)
        A['P_dC'] = ('P', lambda g, ox, oy: CO.dct_quantise(g, CO.CANON_LUMA, ox, oy))
    return A


CURVE = None  # (xp log2 luma, fp grey) of oj-curve.py, set by --curve


def pooled_curve(y):
    xp, fp = CURVE
    return np.clip(np.rint(np.interp(np.log2(np.maximum(y, 1e-6)), xp, fp)), 0, 255).astype(np.uint8)


def inputs(z):
    from field import rawcrop

    y = z['y_shr']
    J = z['jpg']
    extra = {} if CURVE is None else dict(P=pooled_curve(np.asarray(y, np.float64)))
    return dict(
        **extra,
        S=np.asarray(rawcrop.tone_m(np.array(y, np.float32)), np.uint8),
        E=ET.exposure_tone(y),
        J=np.ascontiguousarray(J),
        O=AB.u8(AB.oracle_tone(y, J)),
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scores', required=True)
    ap.add_argument('--npz-dir', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--only', default=None)
    ap.add_argument('--tmp', default=None)
    ap.add_argument('--curve', default=None)
    a = ap.parse_args()
    global CURVE
    if a.curve:
        c = json.load(open(a.curve))
        CURVE = (np.array(c['xp']), np.array(c['fp']))
    cache = json.load(open(a.scores))
    out = json.load(open(a.out)) if os.path.isfile(a.out) else {}
    A = arm_specs(a.tmp)
    if a.only:
        keep = set(a.only.split(','))
        A = {k: v for k, v in A.items() if k in keep}
    n_done = 0
    for ck, e in cache.items():
        for k, fr in enumerate(e['frames']):
            nm = fr.get('npz') if fr else None
            if not nm:
                continue
            slot = out.setdefault(ck, {}).setdefault(str(k), {})
            todo = [n for n in A if n not in slot]
            if not todo:
                continue
            z = np.load(os.path.join(a.npz_dir, nm))
            frow = json.loads(str(z['row']))
            ox, oy = CO.grid_offset(z['rd'])
            G = inputs(z)
            if 'chk' not in slot:  # grid check: J re-quantised on its own grid changes little, off by 4 px more
                J = G['J'].astype(int)
                on = np.abs(CO.dct_quantise(G['J'], CO.CANON_LUMA, ox, oy).astype(int) - J).mean()
                off = np.abs(CO.dct_quantise(G['J'], CO.CANON_LUMA, (ox + 4) % 8, (oy + 4) % 8).astype(int) - J).mean()
                slot['chk'] = dict(
                    on=float(on),
                    off=float(off),
                    clipS=float((G['S'] == 255).mean()),
                    clipE=float((G['E'] == 255).mean()),
                    clipJ=float((G['J'] == 255).mean()),
                )
            for n in todo:
                src, f = A[n]
                try:
                    g = f(G[src], ox, oy)
                    slot[n] = AB.box_feats(np.ascontiguousarray(g), frow)
                except Exception as ex:
                    slot[n] = None
                    slot.setdefault('err', {})[n] = repr(ex)
            n_done += 1
            if n_done % 20 == 0:
                json.dump(out, open(a.out + '.new', 'w'))
                os.replace(a.out + '.new', a.out)
                tm = {k2: round(1000 * float(np.median(v)), 1) for k2, v in CO.TIMES.items()}
                print(f'{n_done} frames; median ms {tm}', flush=True)
    json.dump(out, open(a.out + '.new', 'w'))
    os.replace(a.out + '.new', a.out)
    tm = {k2: (round(1000 * float(np.median(v)), 1), len(v)) for k2, v in CO.TIMES.items()}
    json.dump(tm, open(a.out + '.times.json', 'w'), indent=1)
    print('done', n_done, 'frames; median ms (n):', tm, flush=True)


if __name__ == '__main__':
    main()
