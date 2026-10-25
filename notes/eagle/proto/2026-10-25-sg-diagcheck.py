# PROTOTYPE, not runtime code (eagle 2026-10-25, signal gate)
"""Acceptance check (not a fit): the gate statistic and the RAW Edge Width variants on the owner's diagnostic frames, on each
frame's camera AF box. Prints z_f (fine-band G1 x G2 SNR, the gate), the shipped reading (s, se, state, pinned), variant x (core
detected on R / B) and its step-model reading x5. A gate that withholds an owner-sharp frame, or a variant that loses its reading
there, fails the check. usage: .venv/bin/python notes/eagle/proto/2026-10-25-sg-diagcheck.py DIAG_DIR NAME[,NAME...]"""

import importlib.util
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(HERE))))

from field import emptytarget, pairscore  # noqa: E402


def mod(name, fn):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, fn))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


rc = mod('sgrc', '2026-10-25-sg-recompute.py')


def main():
    d = sys.argv[1]
    for nm in sys.argv[2].split(','):
        p = os.path.join(d, nm if nm.endswith('.CR3') else f'R52_{nm}.CR3')
        if not os.path.isfile(p):
            print(nm, 'MISSING FILE')
            continue
        row, jpg, box, _ = pairscore.frame_row(p)
        if box is None:
            print(nm, 'no AF box')
            continue
        F = rc.sgdiag.load_window(p, box)
        td = emptytarget.measure(F['win'], F['ph'], F['origin'], F['black'])
        sig2 = F['a'] * td['m'] + float(F['obv'][1])
        zf = td['S'][2] / (td['kappa'] * sig2 * math.sqrt(td['nb'][2]) / td['N'])
        zm = td['S'][1] / (td['kappa'] * sig2 * math.sqrt(td['nb'][1]) / td['N'])
        r = rc.one_frame(p, box, 4)
        s5 = None
        if r.get('s_x'):
            import numpy as np
            from field import rawedge

            if r.get('pinned_x'):
                s5 = 0.4
            else:
                l1 = float(np.interp(math.log(r['s_x']), np.log(rawedge.S_GRID), rawedge.CAL_L1))
                s5 = rawedge.s_from_step_L1(l1 * 2 * r['p_x'])
        fmt = lambda v: None if v is None else round(v, 3)  # noqa: E731
        print(
            json.dumps(
                dict(
                    frame=nm,
                    iso=row.get('iso'),
                    box=[int(v) for v in box],
                    z_f=round(zf, 1),
                    z_m=round(zm, 1),
                    ship=(r.get('state'), fmt(r.get('s')), fmt(r.get('se')), r.get('pinned')),
                    x=(r.get('state_x'), fmt(r.get('s_x')), fmt(r.get('se_x')), r.get('pinned_x')),
                    x5=fmt(s5),
                )
            )
        )


if __name__ == '__main__':
    main()
