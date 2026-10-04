# THROWAWAY prototype (Blur Meter round 2): not part of the runtime.
"""Run the runtime Blur Meter on cached full-resolution grey crops and save every tile's values.

usage: r2_probe.py <npz-dir> <out.pkl> [--mask] [--scale S]

Each npz holds g (the grey crop, full resolution) and optionally m (subject mask, loadframes.py) and meta
(boxcache.py). Without --mask the whole crop is rated (the AF-box path of the default pass). --scale forces the
working scale (default: field/blurmeter.work_scale). Output: a pickle {name: dict(rate() output, meta, scale)}."""

import glob
import os
import pickle
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import numpy as np

from field import blurmeter as bm


def main():
    d, out = sys.argv[1], sys.argv[2]
    use_mask = '--mask' in sys.argv
    force = int(sys.argv[sys.argv.index('--scale') + 1]) if '--scale' in sys.argv else 0
    res = {}
    for f in sorted(glob.glob(os.path.join(d, '*.npz'))):
        z = np.load(f)
        g = z['g'].astype(np.float32)
        m = z['m'] if (use_mask and 'm' in z.files) else None
        s = force or bm.work_scale(g.shape[1], g.shape[0])
        gb = bm.bin_to(g, s)
        mb = bm.bin_to(m.astype(np.float32), s) > 0.5 if m is not None else None
        r = bm.rate(gb, mb, s)
        r['scale'] = s
        mt = z['meta'] if 'meta' in z.files else None
        r['meta'] = None if mt is None else ([str(mt)] if mt.ndim == 0 else [str(v) for v in mt])
        res[os.path.basename(f)[:-4]] = r
    pickle.dump(res, open(out, 'wb'))
    ms = np.array([r['ms'] for r in res.values()])
    print(len(res), 'frames; ms median %.1f p90 %.1f max %.1f' % (np.median(ms), np.percentile(ms, 90), ms.max()))


if __name__ == '__main__':
    main()
