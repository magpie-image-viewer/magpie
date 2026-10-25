# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-10-25 -- levelcheck adapter: the runtime level of this checkout with the MAGPIE_LEVEL switch as the environment has it
(MAGPIE_LEVEL=v3 and MAGPIE_LEVEL_PARTS are read by field/levelv3.py at import, so set them before the process starts). The frame is read with
the runtime functions (readings.read_frame), then merged.explain scores it. Use: levelcheck.py --measure cand_runtime:measure. A frame the level
leaves unrated (level v3: not measurable, noise-limited, or no reading) has no level and no score: state 'noise-limited' or 'unrated'.
Throwaway research code."""

from readings import read_frame

LEVEL = {'sharp': 'sharp', 'likely': 'likely', 'soft': 'soft', 'verysoft': 'vsoft'}  # merged level -> levelcheck level


def measure(path, box, meta):
    """f(path, box, meta) -> the levelcheck record of the runtime level (merged.explain) on this frame"""
    from field import merged

    f = read_frame(path, box)  # carries c_zc with the other PARITY_KEYS (rawgate.parity_inputs)
    if 'err' in f:
        return dict(S=None, level=None, u=None, state='unrated', error=f['err'])
    e = merged.explain(f)
    v3 = e.get('v3')
    s = e.get('score')
    lvl = LEVEL.get(e.get('level'))
    if v3 is not None and not v3['rated']:
        state = 'noise-limited' if v3['state'] == 'noise-limited' else 'unrated'
        s = lvl = None
    else:
        state = 'measured'
    return dict(
        S=None if s is None else float(s),
        level=lvl,
        u=e.get('u_abs'),
        rank=e.get('logit'),
        state=state,
        capped=bool(e.get('capped')),
        model=merged.MODEL_V,
        v3=v3,
    )
