# THROWAWAY spike code (per-frame noise model validation, 2026-10-07). Not runtime. numpy only. CR3 files read only.
"""Step 1: the per-frame noise estimator (nmodel.estimate, design 2.2) on the band rows of every frame of the 854 set.

The band is the one the RAW path reads (field.rawfeat.band_rows around the AF window of merged_v2.csv, columns from the
left margin), the Dark Strip variances are rawfeat.ob_variances of the strip (the b of v1), the AF window +- 64 sensor
px is left out of the tiles, exactly as the v2 spike's `prepare`. Per frame: the full estimate (both quincunx
directions + the axial R / B / G1 passes, timed) and the runtime form (one direction, no axial, timed).
Output: $NOISE_OUT/frames854.csv. Usage: frames854.py [workers] (<= 8)."""

import csv
import math
import os
import sys
import time
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.insert(0, HERE)
sys.path.insert(0, REPO)
SCRATCH = os.environ.get('MAGPIE_SCRATCH', '.')
RN = os.path.join(SCRATCH, 'rawnoise')
OUT = os.environ.get('NOISE_OUT', os.path.join(RN, 'noise', 'spike'))
EXCL = 64  # sensor px around the AF window left out (the v2 spike's NOISE_BOX_EXCL)

COLS = ['path', 'iso', 'nbits', 'model', 'shutter', 'a', 'a_se', 'n_bins', 'n_tiles', 'contam', 'a_one', 'a_one_se',
        'n_bins_one', 'a_quad', 'c_quad', 'a_R', 'a_B', 'a_G1ax', 'g_R', 'g_B', 'bR', 'bG1', 'bG2', 'bB',
        'brow_G1', 'm_lo', 'm_hi', 'ms_full', 'ms_rt', 'ms_decode', 'band_rows', 'm_med']  # fmt: skip


def band_of(path, box):
    """the decoded band and everything the estimator needs: (mosaic band from column xa, ph, black, white, obv, strip,
    origin tuples, exclusion, rows, decode ms)"""
    from field import rawcrop, rawfeat

    t0 = time.perf_counter()
    inf = rawcrop.info(path, measure=False)
    W, H = inf['sensor']
    (sx0, sy0, sx1, sy1), (oy0, oy1) = rawfeat.box_window(box, inf['crop'][0], inf['crop'][1], W, H)
    tm, lm = inf['ob_extra']['margins']
    by0, by1 = rawfeat.band_rows(oy0, oy1, tm, H)
    X1 = max(sx1, lm + rawfeat.OB_SCAN_PAST + 1) + 1 & ~1
    m = rawcrop.sensor(path, 0, by0, X1, by1)
    ob, blk, note, _ = rawfeat.measure_rows(m, by0, path, lm, inf['ph'], inf['ob_extra']['tag_black'])
    if ob is None:
        raise RuntimeError('no optical-black strip: ' + str(note))
    o0, o1 = ob
    black = (float(blk[0]), float(blk[1]), float(blk[3]), float(blk[2]))
    mm = m[oy0 - by0 : oy1 - by0]
    strip = mm[:, o0:o1]
    obv = rawfeat.ob_variances(strip, inf['ph'], (o0, oy0))
    xa = (lm + 2) & ~1
    ex = ((sx0 - EXCL - xa) // 2, (sy0 - EXCL - by0) // 2, (sx1 + EXCL - xa) // 2, (sy1 + EXCL - by0) // 2)
    return m[:, xa:], inf, xa, by0, black, obv, strip, (o0, oy0), ex, by1 - by0, 1e3 * (time.perf_counter() - t0)


def meta_of(path):
    try:
        from field import cr3, fastmeta

        m = fastmeta.meta(cr3.read_head(path))
        return m.get('Model', '?'), m.get('ShutterMode')
    except Exception:
        return '?', None


def estimate_file(path, box=None):
    """one frame -> dict of COLS. box None: a band through the frame centre (the cross-body samples), no exclusion"""
    import nmodel as NM
    from field import rawcrop, rawfeat

    if box is not None:
        band, inf, xa, by0, black, obv, strip, so, ex, rows, ms_dec = band_of(path, box)
        strip_x0 = so[0]
        pstrip = strip
        ph = inf['ph']
    else:
        t0 = time.perf_counter()
        inf = rawcrop.info(path)
        cl, ct, cw, ch = inf['crop']
        if inf['ob'] is None:
            raise RuntimeError('no Dark Strip: ' + str(inf['ob_note']))
        o0, o1 = inf['ob']
        y0 = (ct + ch // 2 - 512) & ~1
        mfull = rawcrop.sensor(path, 0, y0, (cl + cw) & ~1, y0 + 1024)
        xa = (cl + 2) & ~1
        band, ph = mfull[:, xa:], inf['ph']
        black = inf['black']
        pstrip, strip_x0, by0, ex, rows = mfull[:, o0:o1], o0, y0, None, 1024
        obv = rawfeat.ob_variances(pstrip, ph, (o0, y0))
        ms_dec = 1e3 * (time.perf_counter() - t0)
    white = float(inf['white'])
    # the strip origin only fixes the parity of the plane offsets
    r = NM.estimate(band, ph, xa, by0, black, white, pstrip, strip_x0, exclude=ex, b_override=obv)
    r1 = NM.estimate(
        band, ph, xa, by0, black, white, pstrip, strip_x0, exclude=ex, axial=False, one_dir=True, b_override=obv
    )
    model, shutter = meta_of(path)
    iso = float(inf['iso'])
    b = r['b']
    return dict(
        path=path, iso=iso, nbits=int(math.ceil(math.log2(white + 1))), model=model, shutter=shutter,
        a=r['a'], a_se=r['a_se'], n_bins=r['n_bins'], n_tiles=r['n_tiles'], contam=r['contam'],
        a_one=r1['a'], a_one_se=r1['a_se'], n_bins_one=r1['n_bins'], a_quad=r['a_quad'], c_quad=r['c_quad'],
        a_R=r['a_R'], a_B=r['a_B'], a_G1ax=r['a_G1ax'], g_R=r['g_R'], g_B=r['g_B'],
        bR=b[0], bG1=b[1], bG2=b[2], bB=b[3], brow_G1=r['b_row'][1], m_lo=r['m_range'][0], m_hi=r['m_range'][1],
        ms_full=r['ms'], ms_rt=r1['ms'], ms_decode=ms_dec, band_rows=rows, m_med=r['m_med_tiles'],
    )  # fmt: skip


def job(j):
    try:
        return estimate_file(*j)
    except Exception as e:  # noqa: a decode failure on one file must not stop the others
        return dict(path=j[0], err=repr(e))


def write(rows, name):
    with open(os.path.join(OUT, name), 'w', newline='') as f:
        w = csv.DictWriter(f, COLS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k) for k in COLS})


def main():
    nw = min(int(sys.argv[1]) if len(sys.argv) > 1 else 8, 8)
    os.nice(10)
    os.makedirs(OUT, exist_ok=True)
    rows = list(csv.DictReader(open(os.path.join(RN, 'merged854', 'merged_v2.csv'))))
    lim = int(os.environ.get('NOISE_LIMIT', '0'))
    if lim:
        rows = rows[:lim]
    jobs = [(r['path'], tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1'))) for r in rows]
    t0 = time.time()
    out = []
    with Pool(nw) as p:
        for i, o in enumerate(p.imap(job, jobs, chunksize=2)):
            if 'err' in o:
                print('FAIL', o, flush=True)
            else:
                out.append(o)
            if i % 100 == 0:
                print('frames', i, '%.0f s' % (time.time() - t0), flush=True)
    write(out, 'frames854.csv')
    print('done', len(out), 'of', len(jobs), '%.0f s' % (time.time() - t0))


if __name__ == '__main__':
    main()
