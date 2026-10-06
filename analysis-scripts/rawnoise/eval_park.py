# THROWAWAY: real-frame parts of tests A (Dark Strip windows, flat-sky boxes), D (park1 R5m2 frames) and F (cost) of
# rawdetail_v2, on the 172 single-box park1 frames of review-5/scan.json (R5 Mark II, read only). No human labels.
# Usage: eval_park.py <out.json> [max_frames]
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

RN = os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'rawnoise')  # scratch area of this spike

SCAN = RN + '/review-5/scan.json'
BLOCK = 160
MIN_ISO_A = 1600


def jpeg_luma(path):
    head, jpg = cr3.read_cr3(path)
    im = Image.open(io.BytesIO(jpg)).convert('L')
    return np.asarray(im, np.float32)


def flat_box(path, af_box):
    """the flattest BLOCK x BLOCK block of the embedded JPEG (mean luma 40..215), 100 px away from the AF box:
    lowest std of the 20x20 sub-block means. Returns (box, std) or None."""
    L = jpeg_luma(path)
    H, W = L.shape
    best = None
    ax0, ay0, ax1, ay1 = af_box
    for y in range(200, H - BLOCK - 200, BLOCK // 2):
        for x in range(200, W - BLOCK - 200, BLOCK // 2):
            if x < ax1 + 100 and x + BLOCK > ax0 - 100 and y < ay1 + 100 and y + BLOCK > ay0 - 100:
                continue
            b = L[y : y + BLOCK, x : x + BLOCK]
            m = b.mean()
            if not 40 < m < 215:
                continue
            s = b.reshape(8, BLOCK // 8, 8, BLOCK // 8).mean((1, 3)).std() / m
            if best is None or s < best[1]:
                best = ((x, y, x + BLOCK, y + BLOCK), float(s))
    return best


def row_of(kind, s, o):
    r = {
        k: o[k]
        for k in (
            'noise_a',
            'noise_a_src',
            'noise_b',
            'noise_nf',
            'noise_a_iso',
            'z_REF',
            'z_B2',
            'r2',
            'r2_ub',
            'state',
            'r2post_v2',
            'r2post_v2_sd',
            'raw_tr2',
            'raw_tz',
            'raw_tn',
            'raw_tt',
            'raw_sigma',
            'raw_sigma_lo',
            'raw_sigma_hi',
            'raw_sigma_state',
            'raw_z_hi',
            'H',
            'W',
        )
    }
    for k in ('lum_r2post', 'lum_z2_log10', 'v1_z_B2', 'v1_z_REF'):
        r[k] = o.get(k)
    r.update(kind=kind, path=s['path'], iso=s['iso'], model=s['model'], fnum=s.get('fnum'), ms=o.get('ms'))
    return r


def main():
    out = sys.argv[1]
    nmax = int(sys.argv[2]) if len(sys.argv) > 2 else 999
    S = [s for s in json.load(open(SCAN)) if len(s['boxes']) == 1][:nmax]
    t0 = time.time()
    B = []
    for i, s in enumerate(S):
        try:
            b = R.prepare(s['path'], s['boxes'][0], fnum=s.get('fnum'))
        except Exception as e:  # noqa
            print('skip', s['path'], e, flush=True)
            continue
        B.append((s, b))
        if i % 20 == 0:
            print('prepared', i, '%.0f s' % (time.time() - t0), flush=True)
    pool = R.pool_noise([(R.pool_key(s['model'], b['iso'], b), b['a_frame'], b['nf_frame']) for s, b in B])
    rows = []
    for s, b in B:
        a, nf, n = pool[R.pool_key(s['model'], b['iso'], b)]
        # D / noise pooling: AF box with the pooled a and with the frame's own a (the single-frame comparison row)
        o = R.compute(b, a=a, nf=nf)
        o.update(R.v1_values(b))
        o['ms'].update(decode=b['ms_decode'], noise=b['ms_noise'])
        r = row_of('af', s, o)
        r.update(
            shutter=b['shutter'],
            nbits=b['nbits'],
            a_norm=b['a_norm'],
            b_frame=0.5 * (b['obv'][1] + b['obv'][2]),
            pool_n=n,
            pool_a=a,
            a_frame=b['a_frame'],
            nf_frame=b['nf_frame'],
            noise_tiles=b['noise_tiles'],
        )
        o1 = R.compute(b, a=None, nf=None)
        r['af_frameA'] = dict(
            z_B2=o1['z_B2'], r2post_v2=o1['r2post_v2'], state=o1['state'], raw_sigma_state=o1['raw_sigma_state']
        )
        rows.append(r)
        if b['iso'] < MIN_ISO_A:
            continue
        # test A, Dark Strip windows: analysis rows 0..120, floor from rows 240..end, so the window is not subtracted from itself
        st = b['strip']
        o0, oy0 = b['strip_origin']
        if st.shape[0] >= 360 and st.shape[1] >= 64:
            sb = dict(b)
            sb.update(
                win=np.ascontiguousarray(st[:120]),
                origin=(o0, oy0),
                strip=np.ascontiguousarray(st[240:]),
                strip_origin=(o0, oy0 + 240),
            )
            o = R.compute(sb, a=a, nf=nf)
            o.update(R.v1_values(sb))
            rows.append(row_of('strip', s, o))
        # test A, flat sky box
        fb = flat_box(s['path'], s['boxes'][0])
        if fb:
            try:
                bf = R.prepare(s['path'], fb[0], fnum=s.get('fnum'))
            except Exception as e:  # noqa
                print('flat skip', e)
                continue
            w = bf['win'].astype(np.float32)
            g = w[0::2, 1::2] if True else w
            h = (g.shape[0] // 16) * 16
            bm = g[:h, : g.shape[1] // 16 * 16].reshape(h // 16, 16, -1, 16).mean((1, 3))
            rawflat = float(bm.std() / max(g.mean() - bf['black'][1], 1))
            o = R.compute(bf, a=a, nf=nf)
            o.update(R.v1_values(bf))
            r = row_of('flat', s, o)
            r.update(jbox=fb[0], jflat=fb[1], rawflat=rawflat)
            rows.append(r)
    json.dump(dict(rows=rows, pool={'|'.join(map(str, k)): v for k, v in pool.items()}), open(out, 'w'))
    print('done', len(rows), '%.0f s' % (time.time() - t0))


if __name__ == '__main__':
    main()
