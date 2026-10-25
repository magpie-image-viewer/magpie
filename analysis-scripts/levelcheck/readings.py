# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-10-25 -- the runtime readings of one frame on one box, as pairscore.score_burst builds them (sparrow-levelcheck).

read_frame(path, box) measures the CR3 on the box (JPEG px; None = the camera AF box) with the runtime functions and returns the
feature dict merged.explain reads (and level_v3 reads its subset of), or a dict with 'err' when the frame cannot be read. The frame's own
noise line is used (framenoise.measure_file); a frame without one falls back to the row's RAW reading, as score_burst does for a crop.
RAWs are read only. Throwaway research code: not imported by the runtime."""

import math
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO not in sys.path:
    sys.path.insert(0, REPO)


def num(v):
    """float of v, None when it is not a finite number -> float or None"""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def read_frame(path, box=None):
    """the runtime features of one frame on one box. path: CR3; box: (x0, y0, x1, y1) JPEG px or None for the camera AF box -> dict of
    features (fa_p, fa_tile75, sn_ref, es_n50, x_E, tdm, tdf, box_src, airy, box_mb, box_mb_dir, box_es_dirs and the rawgate.PARITY_KEYS,
    raw_cut included) with 'box' the box used, or dict(err=text)"""
    from field import framenoise, pairscore, rawcrop, rawgate

    try:
        row, jpg, af, _crop = pairscore.frame_row(path)
    except Exception as e:  # noqa: BLE001
        return dict(err=f'frame_row: {e}')
    box = tuple(box) if box is not None else af
    if box is None:
        return dict(err='no box')
    ro = {}
    m = pairscore._read(path, jpg, row, box, ro)
    if m is None:
        return dict(err='measure failed')
    try:
        nz = framenoise.measure_file(path, rawcrop.info(path))
        noise = (float(nz['a']), float(nz['b_g'])) if nz['status'] == 0 and math.isfinite(nz['a']) else None
    except Exception:  # noqa: BLE001
        noise = None
    sn_ref = num(m.get('sn_ref'))
    if sn_ref is None and noise is not None:
        b_g = num(ro.get('raw_bg'))
        sn_ref = num(rawgate.sn_ref_of(noise[0], noise[1] if b_g is None else b_g, ro.get('raw_full')))
    jpeg = m.get('box_src') == 'jpeg'  # a small sn_ref reads the JPEG box's inputs
    es_in = num(ro.get('lib_es_n50')) if jpeg else num(m.get('es_n50'))
    nz2 = noise if noise is not None else (None, None)
    tdm, tdf = (num(v) for v in rawgate.detail_snr_of(ro, nz2[0], nz2[1]))
    f = dict(
        fa_p=num(m.get('in_fa_p')),
        fa_tile75=num(m.get('in_fa_tile75')),
        sn_ref=sn_ref,
        es_n50=es_in,
        x_E=num(m.get('x_E')),
        tdm=tdm,
        tdf=tdf,
        box_src=m.get('box_src') or 'raw',
        airy=num(m.get('airy')) or 0.0,
        box_mb=num(ro.get('box_mb')),
        box_mb_dir=num(ro.get('box_mb_dir')),
        box_es_dirs=ro.get('box_es_dirs'),
    )
    f.update(rawgate.parity_inputs(ro))
    f['box'] = [float(v) for v in box]
    return f
