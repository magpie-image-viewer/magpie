# THROWAWAY spike (Content Map, 2026-10-17). Not runtime.
"""The variants of the spike as functions of one extracted frame (cmap.extract result), its noise slope and its shift.

V0   main as is (the stored / runtime RAW Detail pair, supplied by the caller)
V1T  control: the RAW Detail pair summed over ALL 128 px tiles of the box grid (isolates the tiling from the content choice)
V1   the pair over the content tiles only (cmap.kept_tiles)
V1B  V1 with eagle's option B: z / KAPPA, and z_REF < Z_REF_MIN gives r2 NaN (the soft side of the posterior)
V2   V1 plus the coverage rule: notarget when the content share < S_MIN or the content area < A_MIN map tiles
V2B  V1B plus the coverage rule
The coverage numbers come from the map of the frame (share = content map tiles / all map tiles of the box grid).
"""

import math

import numpy as np

import cmap


def lum_variants(ex, a, shift):
    """dict name -> dict(lum_r2post, lum_z2_log10, ...) for V1T, V1, V1B plus 'cov' = dict(share, area, ntiles, nkept, notarget)"""
    out = {}
    nan = float('nan')
    ok = ex is not None and ex.get('pm') is not None and math.isfinite(a) and a > 0
    if not ok:
        for k in ('V1T', 'V1', 'V1B'):
            out[k] = cmap.lum_of_tiles([], nan, shift)
        out['cov'] = dict(share=nan, area=0, ntiles=0, nkept=0, notarget=False, noslope=True)
        return out
    share, area = cmap.coverage(ex, a)
    kept = cmap.kept_tiles(ex, a)
    all_t = ex['tiles']
    kt = [all_t[k] for k in kept]
    out['V1T'] = cmap.lum_of_tiles(all_t, a, shift)
    out['V1'] = cmap.lum_of_tiles(kt, a, shift)
    out['V1B'] = cmap.lum_of_tiles(kt, a, shift, kappa=cmap.KAPPA, gate=True)
    out['cov'] = dict(
        share=share,
        area=area,
        ntiles=len(all_t),
        nkept=len(kept),
        notarget=bool(share < cmap.S_MIN or area < cmap.A_MIN),
        noslope=False,
    )
    return out
