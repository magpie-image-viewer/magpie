# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-10-25 -- levelcheck adapter: the shipped level (field/merged.py explain, MODEL_V of the checkout), recomputed from
the RAWs with the runtime functions (readings.read_frame). Use: levelcheck.py --measure cand_merged27:measure. Throwaway research code."""

from readings import read_frame

LEVEL = {'sharp': 'sharp', 'likely': 'likely', 'soft': 'soft', 'verysoft': 'vsoft'}  # merged level -> levelcheck level


def measure(path, box, meta):
    """f(path, box, meta) -> the levelcheck record of the shipped model on this frame (a J5 frame has a level but no S)"""
    from field import merged

    f = read_frame(path, box)
    if 'err' in f:
        return dict(S=None, level=None, u=None, state='unrated', error=f['err'])
    e = merged.explain(f)
    s = e.get('score')
    return dict(
        S=None if s is None else float(s),
        level=LEVEL.get(e.get('level')),
        u=e.get('u_abs'),
        rank=e.get(
            'logit'
        ),  # S saturates at 100, so a diagnostic pair is ordered on the frame-alone logit (monotone in u_hat)
        state='measured',
        capped=bool(e.get('capped')),
        model=merged.MODEL_V,
    )
