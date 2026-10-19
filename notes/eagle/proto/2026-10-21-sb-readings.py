#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-21). Sharpness bias, pass 2: every score reading on the EDGE + TEXTURE tiles.
"""Pass 2 of the sharpness-bias study (notes/eagle/2026-10-21-sharpness-bias.md). For every cached frame with a saved window it
reads the tile class map of 2026-10-20-pp-lib.py and re-reads every merged14n input on the in-focus content only, the EDGE and
TEXTURE tiles (the owner's rule, 2026-10-21: "if the segment of the crop is completely blurred, it gets rejected, and we focus on
where the actual texture / edges lie"). FLAT, DEFOCUS, COARSE and SAT tiles are left out.

Readings per frame (suffix _full: the whole box through the same code path, the control; suffix _foc: EDGE + TEXTURE; suffix _nf
and the readings xNF, tdfNF, tdmNF: every class but FLAT and SAT, the FLAT-only rejection):
  x_E        xF: RAW Edge Width (core re-chosen on the mask, band sums, step table, jackknife, shrinkage) inside EDGE + TEXTURE
             tiles; xEe (EDGE only) and xPP (push-pull) come from pp-lib's summary
  tdf, tdm   tdfF, tdmF (pp-lib): the Detail SNR inside EDGE + TEXTURE
  cutoff     cutF (pp-lib)
  fa_tile75  t75c_*: the 75 % quantile of the qualified 160 px Box Edges tile values (heatbox edge_map, the scored kernel's own
             tiles) that the class set covers by at least half, with the Diffraction Correction (diffraction.tile75), as the
             shipped fa_tile75
  es_n50     n50_*: the edge steepness of the subject-mode call (subject_cpu.mask_features, no occluder rejection) with the set as
             the mask
  fa_p       fap_*: the library contrast model (cppmodel.classify, Diffraction Correction of es_c50, es_n50, ob_q25 by
             diffraction.lib_row) on the mask features es_c50, es_n50, ob_q25 of the same call; fap_box: the box call
             (cppbox.measure_u8 on the box), which is how the shipped fa_p is read (parity)
The box terms are read on the RAW Box grey (prefix none) and on the embedded JPEG grey of the same region (prefix j, when pass 1
saved it): below sn_ref 1.70 merged14n takes fa_p, fa_tile75, es_n50 from the JPEG box.

ROI: with --roi, a frame's subject mask (plane grid of the window, .npz key roi) cuts the class map (tiles under half cover are
OUTSIDE) and every reading (the Subject ROI target).

Counts for the "not in focus here" state: n_et3, the EDGE + TEXTURE tiles whose sharpest compatible blur (2^y_lo, pooled) is under
S_ABS = 3 sensor px, and n_blur3, the detected tiles (mid-scale z >= 3) proven at least 3 px wide.

Labels: none read here.
usage: sb-readings.py --scores scores.json --npz DIR --out sb.json [--rows rows.json] [--roi DIR] [--workers 8] [--only S]"""

import argparse
import importlib.util
import json
import math
import os
import sys
import time
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, REPO)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


PP = _load('pplib', os.path.join(HERE, '2026-10-20-pp-lib.py'))
PR = _load('ppreadings', os.path.join(HERE, '2026-10-20-pp-readings.py'))
TILE_COVER_BOX = PR.TILE_COVER_BOX
FOC = (PP.EDGE, PP.TEXTURE)
NOT_FLAT = (
    PP.DEFOCUS,
    PP.COARSE,
    PP.EDGE,
    PP.TEXTURE,
)  # the FLAT-only rejection (sky, blank wall out; blurred content kept)
NOT_OUT = (PP.FLAT, PP.DEFOCUS, PP.COARSE, PP.EDGE, PP.TEXTURE, PP.SAT)  # every tile inside the target


def _fin(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return math.nan
    return v if math.isfinite(v) else math.nan


def edge_width_on(cm, a, classes):
    """RAW Edge Width read inside the tiles of `classes` (pp-lib edge_family with another class set) -> x or NaN"""
    msk = PP.class_mask(cm, classes)
    from field import rawedge

    if msk.sum() < PP.MIN_TILES * PP.TILE * PP.TILE:
        return math.nan, math.nan, math.nan
    mk = rawedge.edge_mask(cm['planes'], a, cm['bd'], cm['off'], cm['excl'], msk)
    if mk['state'] == 'none' or mk['band'] is None:
        return math.nan, math.nan, math.nan
    B = rawedge.band_sums(cm['maps'], mk['band'])
    if B.shape[0] < rawedge.MIN_BLOCKS:
        return math.nan, math.nan, math.nan
    est = rawedge.estimate_from_blocks(B)
    if est is None:
        return math.nan, math.nan, math.nan
    y, se, _p = est
    return -rawedge.shrunk(y, se), y, se


def fap_mask(g, M, iso, row):
    """(fa_p, es_n50) of the library on the grey g inside the bool mask M: the subject-mode features (all tiles, no occluder
    rejection) put through the box contrast model with the Diffraction Correction, as cppmodel.rb_classify reads the box"""
    from field import cppmodel, diffraction, subject_cpu

    if M.sum() < 32 * 32:
        return math.nan, math.nan, 0
    sm = subject_cpu.mask_features(g, (0, 0), (0, 0, g.shape[1], g.shape[0], M), float(iso), reject=False)
    r = dict(row or {})
    r.update(rb_es_c50=sm.get('sm_es_c50_all'), rb_es_n50=sm.get('sm_es_n50_all'), rb_ob_q25=sm.get('sm_ob_q25_all'))
    r.update(rb_tiles_c=_fin(sm.get('sm_tiles_q')), rb_hf_n=math.nan, rb_ob_n=0, rb_ob_med=math.nan)
    if not r['rb_tiles_c'] > 0:
        return math.nan, _fin(sm.get('sm_es_n50_all')), 0
    p = cppmodel.classify(diffraction.lib_row(r, 'rb_'), prefix='rb_')[0]
    return _fin(p), _fin(sm.get('sm_es_n50_all')), int(r['rb_tiles_c'])


def fap_box(g, b, iso, row):
    """the shipped fa_p, fa_tile75, es_n50 of the grey g on the box b (2026-10-20-jl-ablate.py box_feats)"""
    from field import cppbox, cppmodel, diffraction

    rc, f = cppbox.measure_u8(np.ascontiguousarray(g), tuple(int(v) for v in b), float(iso))
    if rc != 0:
        return math.nan, math.nan, math.nan
    r = dict(row or {})
    r.update({'rb_' + k: v for k, v in f.as_dict().items()})
    r['rb_rc'] = 0.0
    p = cppmodel.classify(diffraction.lib_row(r, 'rb_'), prefix='rb_')[0]
    return _fin(p), _fin(diffraction.tile75(r, 'rb_es_q75')), _fin(r.get('rb_es_n50'))


def box_terms(cm, z, g, iso, row, pre):
    """the box terms of the grey g (RAW Box grey or JPEG grey of region z['Rd']) on the whole target and on EDGE + TEXTURE"""
    from field import diffraction, heatlib_box

    out = {}
    masks = {}
    _m, inside, b = PR.grey_mask(cm, z, ())
    full, _i, _b = PR.grey_mask(cm, z, NOT_OUT)
    masks['full'] = full if cm.get('roi') is not None else inside  # a mask ROI: its tiles; else the whole box
    masks['foc'], _i, _b = PR.grey_mask(cm, z, FOC)
    masks['nf'], _i, _b = PR.grey_mask(cm, z, NOT_FLAT)
    g = np.ascontiguousarray(g, np.uint8)
    out[pre + 'fap_box'], out[pre + 't75c_box'], out[pre + 'n50_box'] = fap_box(g, b, iso, row)
    try:
        h = heatlib_box.edge_map(g, b, float(iso))
        for nm, M in masks.items():
            vals = []
            for tt in h['tiles']:
                if tt['qualified'] != 1 or not (tt['y1'] > tt['y0'] and tt['x1'] > tt['x0']):
                    continue
                if M[tt['y0'] : tt['y1'], tt['x0'] : tt['x1']].mean() >= TILE_COVER_BOX:
                    vals.append(float(tt['value']))
            q = float(np.percentile(vals, 75)) if vals else math.nan
            r = dict(row or {})
            r['t'] = q
            out[pre + 't75c_' + nm] = _fin(diffraction.tile75(r, 't'))
            out[pre + 'nt_' + nm] = len(vals)
    except Exception as e:
        out[pre + 't75_error'] = repr(e)
    for nm, M in masks.items():
        try:
            out[pre + 'fap_' + nm], out[pre + 'n50_' + nm], out[pre + 'ntq_' + nm] = fap_mask(g, M, iso, row)
        except Exception as e:
            out[pre + 'fap_error'] = repr(e)
    return out


def one(job):
    """the readings of one frame: job = (ck, k, npz file, noise line or None, npz folder, ISO, EXIF row, roi file or None)"""
    from field import rawedge

    ck, k, fn, noise, npz_dir, iso, row, roi_fn = job
    try:
        z = np.load(os.path.join(npz_dir, fn))
        a = float(z['a_own'])
        if not (math.isfinite(a) and a > 0) and noise:
            a = float(noise[0])
        b_g = float(noise[1]) if noise and noise[1] is not None else float(z['obv'][1])
        win, ph, org = z['win'], z['ph'], tuple(int(round(float(v))) for v in z['origin'])
        blk, wht, obv = [float(v) for v in z['black']], float(z['white']), [float(v) for v in z['obv']]
        roi = None
        if roi_fn:
            if not os.path.isfile(roi_fn):
                return ck, k, dict(error='no roi')
            roi = np.load(roi_fn)['roi']
        t0 = time.perf_counter()
        r = PP.readings(win, ph, org, blk, wht, a, obv, b_g, roi)
        out = PP.summary(r)
        out['xF'], out['yF'], out['seF'] = edge_width_on(r['cm'], a, FOC)
        out['xNF'], out['yNF'], out['seNF'] = edge_width_on(r['cm'], a, NOT_FLAT)
        nfm = PP.class_mask(r['cm'], NOT_FLAT)
        out['tdmNF'], out['tdfNF'] = PP.detail_snr_masked(win, ph, org, blk, nfm, a, b_g)
        cm = r['cm']
        foc = np.isin(cm['cls'], FOC)
        wide = np.isfinite(cm['y_lo']) & (2.0 ** np.where(np.isfinite(cm['y_lo']), cm['y_lo'], 0.0) >= PP.S_ABS)
        out['n_et3'] = int(np.sum(foc & ~wide))  # in-focus tiles whose sharpest compatible blur is under S_ABS (3 px)
        out['n_blur3'] = int(
            np.sum(np.isin(cm['cls'], FOC + (PP.DEFOCUS,)) & wide & (cm['z'][:, 1] >= PP.Z_DET))
        )  # proven >= 3 px
        if roi is not None:
            out['xR'], out['yR'], out['seR'] = edge_width_on(r['cm'], a, NOT_OUT)
            allm = PP.class_mask(r['cm'], NOT_OUT)
            out['tdmR'], out['tdfR'] = PP.detail_snr_masked(win, ph, org, blk, allm, a, b_g)
        iso_ = iso if iso else float(z['iso'])
        if 'grey' in z.files and z['box'][0] >= 0:
            out.update(box_terms(r['cm'], z, z['grey'], iso_, row, ''))
            jg = os.path.join(npz_dir, 'jg_' + fn)
            if os.path.isfile(jg):
                out.update(box_terms(r['cm'], z, np.load(jg)['jgrey'], iso_, row, 'j'))
        if roi is None:
            whole = rawedge.read_numpy(win, ph, org, a, obv, blk, wht)
            out['x_E_whole'] = whole['x_E'] if whole['x_E'] is not None else math.nan
        out['a_used'] = a
        out['ms'] = 1e3 * (time.perf_counter() - t0)
        return ck, k, out
    except Exception as e:
        return ck, k, dict(error=repr(e))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scores', required=True)
    ap.add_argument('--npz', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--rows', default=None)
    ap.add_argument('--roi', default=None)
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--only', default=None)
    a = ap.parse_args()
    cache = json.load(open(a.scores))
    rows = json.load(open(a.rows)) if a.rows else {}
    jobs = []
    for ck, e in cache.items():
        if a.only and a.only not in ck:
            continue
        for k, fr in enumerate(e['frames']):
            if fr.get('npz') and fr.get('raw') is not None:
                row = fr.get('row') or (rows.get(ck) or {}).get(str(k)) or {}
                roi_fn = os.path.join(a.roi, fr['npz']) if a.roi else None
                if roi_fn and not os.path.isfile(roi_fn):
                    continue
                iso = (fr.get('exif') or {}).get('iso') or row.get('iso') or e.get('iso')
                jobs.append((ck, k, fr['npz'], fr.get('noise'), a.npz, iso, row, roi_fn))
    print(f'{len(jobs)} frames', flush=True)
    out = {ck: [None] * len(e['frames']) for ck, e in cache.items()}
    t0 = time.perf_counter()
    with Pool(a.workers) as pool:
        for i, (ck, k, r) in enumerate(pool.imap_unordered(one, jobs, chunksize=2)):
            out[ck][k] = r
            if (i + 1) % 100 == 0:
                print(f'{i + 1} frames, {time.perf_counter() - t0:.0f} s', flush=True)
    with open(a.out, 'w', encoding='utf-8') as f:
        json.dump(out, f)
    print('done', flush=True)


if __name__ == '__main__':
    main()
