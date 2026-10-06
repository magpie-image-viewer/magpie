# THROWAWAY: test D of rawdetail_v2 on the cross-body samples (R1, R5, R5 Mark II, lossless; no AF boxes, so a central box)
# plus the C-RAW R5 Mark II park1 frames. Per frame: noise (a, a/(ISO/1000), b, shutter, bits), z on Dark Strip windows
# (should be N(0,1)), v1 vs v2 on the central box, and a JPEG crop beside the v2 tile z map for the agent visual check.
# Usage: eval_bodies.py <out.json> <imgdir>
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

from field import cr3, fastmeta

RN = os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'rawnoise')  # scratch area of this spike

SAMPLES = os.environ.get('MAGPIE_SAMPLES', 'raw-samples')
SCAN = RN + '/review-5/scan.json'


def strip_z(b, a, nf):
    """z_REF, z_B2 (v2) and v1 z_B2 of 120 row windows of the Dark Strip; the floor comes from another chunk"""
    st = b['strip']
    o0, oy0 = b['strip_origin']
    n = st.shape[0] // 120
    out = []
    if n < 3:
        return out
    for k in range(n):
        j = (k + 2) % n
        sb = dict(b)
        sb.update(
            win=np.ascontiguousarray(st[120 * k : 120 * (k + 1)]),
            origin=(o0, oy0 + 120 * k),
            strip=np.ascontiguousarray(st[120 * j : 120 * (j + 1)]),
            strip_origin=(o0, oy0 + 120 * j),
        )
        o = R.compute(sb, a=a, nf=nf)
        v = R.v1_values(sb)
        out.append(
            (o['z_REF'], o['z_B2'], v['v1_z_B2'], v['lum_r2post'], o['state'] == 'detail' and o['r2post_v2'] > -0.93)
        )
    return out


def main():
    out, imgdir = sys.argv[1], sys.argv[2]
    os.makedirs(imgdir, exist_ok=True)
    files = []
    for ln in open(SAMPLES + '/INDEX.tsv'):
        d, f, model, iso, kind = ln.rstrip('\n').split('\t')
        files.append((os.path.join(SAMPLES, d[2:], f), model, 'lossless'))
    sc = [s for s in json.load(open(SCAN)) if len(s['boxes']) == 1]
    seen = set()
    for s in sc:  # C-RAW R5 Mark II park1 frames (Quality 'CRAW'), one per ISO
        if s['iso'] in seen:
            continue
        try:
            q = fastmeta.meta(cr3.read_head(s['path'])).get('Quality')
        except Exception:  # noqa
            continue
        if q == 'CRAW':
            seen.add(s['iso'])
            files.append((s['path'], s['model'], 'craw:' + str(q)))
    t0 = time.time()
    rows = []
    for p, model, kind in files:
        try:
            head, jpg = cr3.read_cr3(p)
            im = Image.open(io.BytesIO(jpg)).convert('RGB')
            W, H = im.size
            box = (int(W * 0.35), int(H * 0.35), int(W * 0.35) + 384, int(H * 0.35) + 384)
            b = R.prepare(p, box)
            m = fastmeta.meta(head)
        except Exception as e:  # noqa
            rows.append(dict(path=p, model=model, kind=kind, error=str(e)))
            print('ERR', p, e, flush=True)
            continue
        o = R.compute(b)
        o.update(R.v1_values(b))
        sz = strip_z(b, b['a_frame'], b['nf_frame'])
        r = {
            k: o[k]
            for k in (
                'noise_a',
                'noise_b',
                'noise_nf',
                'noise_a_iso',
                'z_REF',
                'z_B2',
                'state',
                'r2post_v2',
                'raw_tr2',
                'raw_tn',
                'raw_tt',
                'raw_sigma',
                'raw_sigma_state',
                'lum_r2post',
                'v1_z_B2',
            )
        }
        r.update(
            path=p,
            model=model,
            kind=kind,
            iso=b['iso'],
            shutter=b['shutter'],
            nbits=b['nbits'],
            a_norm=b['a_norm'],
            drive=m.get('ContinuousDrive'),
            quality=m.get('Quality'),
            noise_tiles=b['noise_tiles'],
            strip_z=sz,
            box=box,
            black=b['black'],
            white=b['white'],
        )
        rows.append(r)
        # agent visual check image: JPEG crop (box + margin) beside the tile z map
        ts = o.get('_tile')
        if ts is not None and len(rows) % 3 == 0:
            ni, nj = int(ts['ti'].max()) + 1, int(ts['tj'].max()) + 1
            zm = np.zeros((ni, nj))
            zm[ts['ti'], ts['tj']] = ts['zt']
            hi = np.zeros((ni, nj))
            hi[ts['ti'], ts['tj']] = ts['c_hi'] / np.maximum(ts['c_ref'], 1e-9)
            crop = im.crop(box).resize((384, 384))
            m1 = Image.fromarray((np.clip(zm / 20, 0, 1) * 255).astype(np.uint8)).resize((384, 384), Image.NEAREST)
            m2 = Image.fromarray((np.clip(hi, 0, 1) * 255).astype(np.uint8)).resize((384, 384), Image.NEAREST)
            canvas = Image.new('RGB', (384 * 3, 384))
            canvas.paste(crop, (0, 0))
            canvas.paste(m1.convert('RGB'), (384, 0))
            canvas.paste(m2.convert('RGB'), (768, 0))
            canvas.save(os.path.join(imgdir, os.path.basename(p).replace('.CR3', '').replace('.cr3', '') + '.png'))
        print(os.path.basename(p), model, kind, b['iso'], '%.0f s' % (time.time() - t0), flush=True)
    json.dump(rows, open(out, 'w'))


if __name__ == '__main__':
    main()
