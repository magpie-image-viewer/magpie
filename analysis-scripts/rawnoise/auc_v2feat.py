# THROWAWAY spike code (not runtime): RAW Detail v2 features on the 360-frame disagreement base (Test E of the
# rawdetail v2 note). Pool key = (camera model, ISO, shutter mode, bit depth), gain pooled by median over the base.
# Usage: auc_v2feat.py [workers]   (at most 6). Reads $MAGPIE_SCRATCH/rawnoise/base/selected.csv and the symlinks in
# $MAGPIE_SCRATCH/rawnoise/rate/frames (read only); writes $MAGPIE_SCRATCH/rawnoise/auc/v2feat.csv.
import csv
import os
import sys
import time
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import rawdetail_v2 as R

RN = os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'rawnoise')
KEEP = (
    'z_REF',
    'z_B2',
    'r2',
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
    'noise_a',
    'noise_a_src',
    'noise_b',
    'noise_nf',
    'noise_a_iso',
)


def prep(job):
    """decode and noise-estimate one frame. job = (key, path, box). Returns (key, bundle, model, error)."""
    from field import cr3, fastmeta

    key, path, box = job
    try:
        m = fastmeta.meta(cr3.read_head(path))
        b = R.prepare(path, box, fnum=m.get('FNumber'))
        return key, b, m.get('Model'), None
    except Exception as e:  # noqa
        return key, None, None, repr(e)


def comp(job):
    """v2 + v1 features of one prepared bundle with the pooled gain. job = (key, bundle, a, nf)."""
    key, b, a, nf = job
    t = time.perf_counter()
    o = R.compute(b, a=a, nf=nf)
    o.update(R.v1_values(b))
    r = {k: o.get(k) for k in KEEP}
    r.update(
        key=key,
        a_frame=b['a_frame'],
        nf_frame=b['nf_frame'],
        a_norm=b['a_norm'],
        shutter=b['shutter'],
        nbits=b['nbits'],
        noise_tiles=b['noise_tiles'],
        lum_r2post_v1=o['lum_r2post'],
        lum_z2_log10_v1=o['lum_z2_log10'],
        ms_decode=b['ms_decode'],
        ms_noise=b['ms_noise'],
        ms_compute=1e3 * (time.perf_counter() - t),
    )
    return r


def main():
    nw = min(int(sys.argv[1]) if len(sys.argv) > 1 else 6, 6)
    rows = list(csv.DictReader(open(RN + '/base/selected.csv')))
    jobs = []
    for r in rows:
        box = tuple(int(v) for v in r['af_boxes'].split(';')[0].split(','))
        jobs.append(
            (r['folder'] + '_' + r['file'], os.path.join(RN, 'rate', 'frames', r['folder'] + '_' + r['file']), box)
        )
    t0 = time.time()
    with Pool(nw) as p:
        prepared = []
        for i, x in enumerate(p.imap(prep, jobs, chunksize=2)):
            prepared.append(x)
            if i % 40 == 0:
                print('prepared', i, '%.0f s' % (time.time() - t0), flush=True)
        ok = [x for x in prepared if x[1] is not None]
        for x in prepared:
            if x[1] is None:
                print('FAIL', x[0], x[3], flush=True)
        keyf = {x[0]: R.pool_key(x[2], x[1]['iso'], x[1]) for x in ok}
        pool = R.pool_noise([(keyf[x[0]], x[1]['a_frame'], x[1]['nf_frame']) for x in ok])
        cj = []
        for x in ok:
            a, nf, n = pool[keyf[x[0]]]
            cj.append((x[0], x[1], a, nf))
        out = []
        for i, r in enumerate(p.imap(comp, cj, chunksize=2)):
            pk = keyf[r['key']]
            a, nf, n = pool[pk]
            r.update(pool_key='|'.join(map(str, pk)), pool_n=n, pool_a=a, pool_nf=nf)
            out.append(r)
            if i % 40 == 0:
                print('computed', i, '%.0f s' % (time.time() - t0), flush=True)
    cols = list(out[0].keys())
    with open(RN + '/auc/v2feat.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(out)
    print('done', len(out), 'of', len(jobs), '%.0f s' % (time.time() - t0))


if __name__ == '__main__':
    main()
