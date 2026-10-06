# THROWAWAY: test C of rawdetail_v2 on the focus stacks (stack0929, read only). AGENT PROXY labels, not human ratings:
# the proxy focus curve is the JPEG-side band-pass energy in the AF box (DoG of the half-resolution luma, sigma 1 and 2
# half-px, noise-floor corrected with the recipe of analysis-scripts/stacks/rawcurve.py, which is RAW-based; this is a
# JPEG variant). Circularity: the proxy reads the same scene contrast as the features. Peak = argmax of the proxy.
# Usage: eval_stacks.py <frames.csv> <rawdir> <out.json>
import csv
import io
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import numpy as np
import rawdetail_v2 as R
from PIL import Image

from field import cr3

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'stacks'))
from rawcurve import CELL, FLAT_Q, SIG, gauss


def jpeg_proxy(path, box):
    head, jpg = cr3.read_cr3(path)
    L = np.asarray(Image.open(io.BytesIO(jpg)).convert('L'), np.float32)
    x0, y0, x1, y1 = [int(v) for v in box]
    m = 24
    c = L[max(0, y0 - m) : y1 + m, max(0, x0 - m) : x1 + m]
    c = c[: c.shape[0] // 2 * 2, : c.shape[1] // 2 * 2]
    G = c.reshape(c.shape[0] // 2, 2, c.shape[1] // 2, 2).mean((1, 3))
    d = gauss(G, SIG[0]) - gauss(G, SIG[1])
    mm = m // 2
    d = d[mm:-mm, mm:-mm]
    lvl = float(G[mm:-mm, mm:-mm].mean())
    h, w = d.shape
    ce = (d[: h // CELL * CELL, : w // CELL * CELL] ** 2).reshape(h // CELL, CELL, w // CELL, CELL).mean((1, 3)).ravel()
    flat = np.sort(ce)[: max(1, int(len(ce) * FLAT_Q))]
    nv = 0.0
    sel = (
        d[: h // CELL * CELL, : w // CELL * CELL]
        .reshape(h // CELL, CELL, w // CELL, CELL)
        .swapaxes(1, 2)
        .reshape(-1, CELL * CELL)
    )
    idx = np.argsort(ce)[: len(flat)]
    x = sel[idx].ravel()
    nv = (1.4826 * np.median(np.abs(x - np.median(x)))) ** 2
    return max(0.0, float((d**2).mean()) - nv) / max(lvl, 1) ** 2


def main():
    fr, rawdir, out = sys.argv[1:4]
    rows = list(csv.DictReader(open(fr)))
    rows.sort(key=lambda r: r['time'])
    # split stacks: time gap > 10 s, or an ISO / fnum / focal length change
    import datetime as dt

    def tsec(s):
        d = dt.datetime.strptime(s[:19], '%Y:%m:%d %H:%M:%S')
        return d.timestamp() + float('0.' + s[20:22]) if len(s) > 21 and s[19] == '.' else d.timestamp()

    sid, prev = -1, None
    for r in rows:
        t = tsec(r['time'])
        key = (r['iso'], r['fnum'], r['fl'])
        if prev is None or t - prev[0] > 10 or key != prev[1]:
            sid += 1
        r['stack'] = sid
        prev = (t, key)
    t0 = time.time()
    B = []
    for r in rows:
        box = [float(v) for v in r['af_boxes'].split(';')[0].split(',')]
        path = os.path.join(rawdir, r['file'])
        try:
            b = R.prepare(path, box, fnum=float(r['fnum']))
        except Exception as e:  # noqa
            print('skip', path, e, flush=True)
            continue
        r['_b'], r['_box'] = b, box
        B.append(r)
        if len(B) % 40 == 0:
            print('prepared', len(B), '%.0f s' % (time.time() - t0), flush=True)
    pool = R.pool_noise(
        [(R.pool_key(r['Model'], r['_b']['iso'], r['_b']), r['_b']['a_frame'], r['_b']['nf_frame']) for r in B]
    )
    res = []
    for r in B:
        b = r['_b']
        a, nf, n = pool[R.pool_key(r['Model'], b['iso'], b)]
        o = R.compute(b, a=a, nf=nf)
        o.update(R.v1_values(b))
        res.append(
            dict(
                file=r['file'],
                stack=r['stack'],
                iso=b['iso'],
                proxy=jpeg_proxy(os.path.join(rawdir, r['file']), r['_box']),
                lum_r2post=o['lum_r2post'],
                lum_z2_log10=o['lum_z2_log10'],
                r2post_v2=o['r2post_v2'],
                state=o['state'],
                raw_tr2=o['raw_tr2'],
                raw_sigma=o['raw_sigma'],
                raw_sigma_lo=o['raw_sigma_lo'],
                raw_sigma_state=o['raw_sigma_state'],
                z_REF=o['z_REF'],
                z_B2=o['z_B2'],
            )
        )
    json.dump(dict(rows=res, pool={'|'.join(map(str, k)): v for k, v in pool.items()}), open(out, 'w'), default=float)
    print('done', len(res), '%.0f s' % (time.time() - t0))


if __name__ == '__main__':
    main()
