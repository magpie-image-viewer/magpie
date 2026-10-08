# SPDX-License-Identifier: GPL-3.0-or-later
"""Unified Focus Rating & Sharpness Measurement Engine (Subsystem 1).

Replaces the conflicting tri-model ladder (AF Box vs Subject vs Fusion) with a single 5-layer physical hierarchy:
Layer 1: Optical Limit (Airy disk sigma ceiling and lens floor MTF via diffraction.py and lensfloor.py).
         Normalizes sharpness against optical limit at given (fnum, pitch, fd_mm) so diffraction isn't penalized as defocus.
Layer 2: Spatial Target Resolution (Landmark > Subject Anchor Zone > Hardware AF Box).
         Disambiguates whether focus is evaluated on a tracked landmark, a salient subject zone, or the hardware AF box.
Layer 3: Hybrid Multi-Spectral Detail (RAW edge-gated cross-spectral power and JPEG coherent-edge steepness).
Layer 4: Sensor-Calibrated Noise Gating (ISO & optical-black noise floor calibration via rawgate.py).
Layer 5: Unified Focus Verdict (Merged P(sharp) logistic fusion into unified 4-tier levels:
         sharp >= 0.78, acceptable >= 0.31, soft >= 0.14, blur < 0.14, or noedge).

Subsystem 2 compatibility: defocus_mm is returned as None (parked per user directive).
"""

import math
import os
import time
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np

from field import boxbackend, cppmodel, diffraction, lensfloor, merged, optics, rawgate, sharp, tjdec

VERSION = 'focus_v1'

LEVELS = (0.78, 0.31, 0.14)  # sharp, acceptable, soft (below 0.14 is blur)
LEVEL_NAMES = ('sharp', 'acceptable', 'soft', 'blur', 'noedge', 'nodata')

ROW_KEYS = (
    'iso',
    'Model',
    'img_w',
    'img_h',
    'file',
    'dir',
    'HighISONoiseReduction',
    'PictureStyle',
    'Sharpness',
    'fnum',
    'fl',
    'fd_mm',
    'sensor_diag',
)


def parse_box(b: Union[str, List[float], Tuple[float, ...], None]) -> Optional[Tuple[float, float, float, float]]:
    """Parse box from string 'x0,y0,x1,y1' or sequence into 4-tuple float."""
    if not b:
        return None
    if isinstance(b, str):
        parts = [p.strip() for p in b.split(',') if p.strip()]
        if len(parts) == 4:
            try:
                return (float(parts[0]), float(parts[1]), float(parts[2]), float(parts[3]))
            except ValueError:
                return None
        return None
    if isinstance(b, (list, tuple)) and len(b) >= 4:
        try:
            return (float(b[0]), float(b[1]), float(b[2]), float(b[3]))
        except (ValueError, TypeError):
            return None
    return None


def unified_level(p: Optional[float]) -> str:
    """Map P(sharp) in [0.0, 1.0] to unified 4-tier level string."""
    if p is None or not math.isfinite(p):
        return 'nodata'
    if p >= 0.78:
        return 'sharp'
    if p >= 0.31:
        return 'acceptable'
    if p >= 0.14:
        return 'soft'
    return 'blur'


def resolve_target(
    row: Dict[str, Any],
    target_info: Optional[Dict[str, Any]] = None,
    subject_info: Optional[Dict[str, Any]] = None,
    W: Optional[int] = None,
    H: Optional[int] = None,
) -> Tuple[Tuple[int, int, int, int], str]:
    """Resolve the spatial target ROI following Priority 1 (Landmark) > Priority 2 (Subject Zone) > Priority 3 (AF Box).
    Returns (roi_box, target_source) where target_source in ('landmark', 'subject_zone', 'af_box', 'center').
    """
    img_w = W or int(row.get('img_w') or 8192)
    img_h = H or int(row.get('img_h') or 5464)

    # Priority 1: Landmark / Target Reticle
    if target_info:
        lm = target_info.get('landmark')
        if lm and len(lm) >= 2 and math.isfinite(lm[0]) and math.isfinite(lm[1]):
            lx, ly = float(lm[0]), float(lm[1])
            rad = 64
            x0 = max(0, min(img_w - 2 * rad, int(round(lx - rad))))
            y0 = max(0, min(img_h - 2 * rad, int(round(ly - rad))))
            return (x0, y0, x0 + 2 * rad, y0 + 2 * rad), 'landmark'
        tb = parse_box(target_info.get('box'))
        if tb:
            return (
                int(max(0, math.floor(tb[0]))),
                int(max(0, math.floor(tb[1]))),
                int(min(img_w, math.ceil(tb[2]))),
                int(min(img_h, math.ceil(tb[3]))),
            ), 'landmark'

    # Priority 2: Subject Anchor Zone (sharpest 3x3 block or instance mask bounding box)
    if subject_info:
        zone = parse_box(subject_info.get('zone') or subject_info.get('fa_sm_zone'))
        if zone:
            return (
                int(max(0, math.floor(zone[0]))),
                int(max(0, math.floor(zone[1]))),
                int(min(img_w, math.ceil(zone[2]))),
                int(min(img_h, math.ceil(zone[3]))),
            ), 'subject_zone'
        sbox = parse_box(subject_info.get('box') or subject_info.get('subj_box'))
        if sbox:
            return (
                int(max(0, math.floor(sbox[0]))),
                int(max(0, math.floor(sbox[1]))),
                int(min(img_w, math.ceil(sbox[2]))),
                int(min(img_h, math.ceil(sbox[3]))),
            ), 'subject_zone'

    # Priority 3: Hardware AF Box
    af = parse_box(row.get('mbox') or row.get('af_boxes') or row.get('box'))
    if af:
        return (
            int(max(0, math.floor(af[0]))),
            int(max(0, math.floor(af[1]))),
            int(min(img_w, math.ceil(af[2]))),
            int(min(img_h, math.ceil(af[3]))),
        ), 'af_box'

    # Fallback: Image center 128x128
    cx, cy = img_w // 2, img_h // 2
    return (cx - 64, cy - 64, cx + 64, cy + 64), 'center'


def evaluate_target(
    path: str,
    jpg: bytes,
    row: Dict[str, Any],
    box: Tuple[int, int, int, int],
    target_source: str = 'af_box',
) -> Dict[str, Any]:
    """Evaluate focus and sharpness on a given target ROI box using the 5-layer physical hierarchy."""
    t0 = time.perf_counter()
    W, H, _ = tjdec.header(jpg)
    ib = (
        max(0, int(round(box[0]))),
        max(0, int(round(box[1]))),
        min(W, int(round(box[2]))),
        min(H, int(round(box[3]))),
    )
    if ib[2] - ib[0] < 32 or ib[3] - ib[1] < 32:
        return dict(
            error='the box is under 32 px a side',
            target_box=ib,
            target_source=target_source,
            p=None,
            level='nodata',
            defocus_mm=None,
        )

    # Layer 1: Physical Optical Baseline & Diffraction
    opt = diffraction.terms(row)
    sa = opt.get('sa')
    neff = opt.get('n_eff')
    dr2 = opt.get('dr2')
    lf_ent, _ = lensfloor.lookup(row)
    lf_sigma = lf_ent.get('sigma') if lf_ent else None

    # Layer 2 & 3: JPEG Coherent-Edge Detail Crop
    iso = float(row.get('iso', math.nan))
    R, _ = sharp.region(ib, W, H)
    mg = boxbackend.cpp_box_measure.margin
    Rd = (
        max(0, min(R[0], ib[0] - mg)) & ~1,
        max(0, min(R[1], ib[1] - mg)) & ~1,
        min(W, max(R[2], ib[2] + mg)),
        min(H, max(R[3], ib[3] + mg)),
    )
    crop_d = tjdec.decode_gray(jpg, Rd)
    r = {k: row.get(k) for k in ROW_KEYS}
    r.update(af_mode='single', af_boxes='%d,%d,%d,%d' % ib, iso=iso)
    r.update(boxbackend.cpp_box_measure(crop_d, (ib[0] - Rd[0], ib[1] - Rd[1], ib[2] - Rd[0], ib[3] - Rd[1]), iso))

    # Layer 3 & 4: Sensor-Calibrated Noise Gating and RAW Edge-Gated Cross
    is_cr3 = str(path).lower().endswith('.cr3')
    if is_cr3:
        rawgate.add_to_row(path, r)
        if r.get('raw_gate') == 'on':
            rf, _ = rawgate.stored({**r, 'raw_a_used': row.get('raw_a_used'), 'raw_step': row.get('raw_step')})
            if rf:
                r.update(lum_r2post=rf.get('lum_r2post'), lum_z2_log10=rf.get('lum_z2_log10'))
    else:
        r.update(raw_gate='off', raw_why='not a CR3')

    # Assemble Multi-Spectral Features for Layer 5 Logistic Fusion
    feats = {k: r.get(k) for k in merged.JPEG + merged.NOISE}
    lp, _ = cppmodel.lib_level(r) if cppmodel.has_features(r) else (float('nan'), 'nodata')
    feats['fa_p'] = lp
    feats['fa_tile75'] = diffraction.tile75(r)
    feats.update({k: r.get(k) for k in merged.RAW})

    # Layer 5: Unified Verdict
    why_str = ''
    if merged.no_edge(feats):
        P = None
        lvl = 'noedge'
        why_str = merged.NOEDGE_WHY
        model_name = 'noedge'
    else:
        ex = merged.explain(feats)
        P = float(ex['p']) if ex.get('p') is not None and math.isfinite(ex['p']) else None
        lvl = unified_level(P)
        model_name = ex.get('model', 'main')
        why_str = ex.get('why', '')

    num = lambda v: float(v) if v is not None and math.isfinite(float(v)) else None

    return dict(
        p=P,
        level=lvl,
        target_source=target_source,
        target_box=ib,
        optical=dict(
            airy_sigma=num(sa),
            neff=num(neff),
            dr2=num(dr2),
            lens_floor_sigma=num(lf_sigma),
        ),
        raw=dict(
            lum_r2post=num(r.get('lum_r2post')),
            lum_z2_log10=num(r.get('lum_z2_log10')),
            gated=(r.get('raw_gate') == 'on'),
            gamma=num(r.get('raw_gamma')),
            why=str(r.get('raw_why') or ''),
        ),
        jpeg=dict(
            fa_p=num(lp),
            fa_tile75=num(feats.get('fa_tile75')),
        ),
        noise_sigma=num(r.get('fa_sn')),
        defocus_mm=None,  # Parked Subsystem 2 compatibility
        model=f'focus_v1_{model_name}',
        why=why_str,
        ms=dict(total=1e3 * (time.perf_counter() - t0)),
    )


def evaluate_frame(
    path: str,
    jpg: Optional[bytes] = None,
    row: Optional[Dict[str, Any]] = None,
    target_info: Optional[Dict[str, Any]] = None,
    subject_info: Optional[Dict[str, Any]] = None,
    target: str = 'auto',
) -> Dict[str, Any]:
    """High-level entry point to evaluate focus on a frame.
    target: 'auto' (resolves via resolve_target), 'af_box', 'subject', or 'landmark'.
    """
    if jpg is None:
        from field import fulls

        jpg = fulls.full_bytes(path)
    W, H, _ = tjdec.header(jpg)
    r = row or {}

    if target == 'af_box':
        af = parse_box(r.get('mbox') or r.get('af_boxes') or r.get('box')) or (
            W // 2 - 64,
            H // 2 - 64,
            W // 2 + 64,
            H // 2 + 64,
        )
        roi_box = (
            int(max(0, math.floor(af[0]))),
            int(max(0, math.floor(af[1]))),
            int(min(W, math.ceil(af[2]))),
            int(min(H, math.ceil(af[3]))),
        )
        source = 'af_box'
    elif target in ('subject', 'subject_zone'):
        roi_box, source = resolve_target(r, subject_info=subject_info or dict(box=r.get('subj_box')), W=W, H=H)
    elif target == 'landmark':
        roi_box, source = resolve_target(r, target_info=target_info, W=W, H=H)
    else:
        roi_box, source = resolve_target(r, target_info=target_info, subject_info=subject_info, W=W, H=H)

    return evaluate_target(path, jpg, r, roi_box, target_source=source)
