# research spike, throwaway (Edge Spread, 2026-10-07). Not runtime. Raw files are opened read only.
"""Features of the es spike: Edge Spread (es.edge_spread; G1/G2 split fit, and the G+R+B fit), the v1 band numbers needed for
v1_dn (r2, z_B2, z_REF), the EXIF f-number, body and pixel pitch, and the time of every step. Zones:

  854    the AF box of each graded frame                       -> $ES_OUT/feat854_es.csv, key path
  items  the 119 round-3 item zones                            -> $ES_OUT/items_es.csv, key idx
  ref3   the content tiles (rec c == 1) of the round-3 reference -> $ES_OUT/ref3_es.csv, key rel + box
  tiles  the 296 round-2 pick tiles                            -> $ES_OUT/tiles_es.csv, key rel
  ref2   the round-2 common reference tiles                    -> $ES_OUT/ref2_es.csv, key rel + cell

Usage: feat_es.py <mode> [workers]  (<= 12, nice 10). Env: ES_OUT, ES_LIMIT, ES_RGB (default 1)."""

import csv
import json
import os
import sys
import time
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (
    HERE,
    os.path.join(HERE, '..'),
    os.path.join(HERE, '..', 'v3n'),
    os.path.join(HERE, '..', 'picker'),
    os.path.join(HERE, '..', '..', '..'),
):
    sys.path.insert(0, p)

RN = os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'rawnoise')
RAWS = os.environ.get('MAGPIE_RAWS', '.')
V3 = os.environ.get('V3_OUT', os.path.join(RN, 'v3'))
V3N = os.environ.get('V3N_OUT', os.path.join(RN, 'v3n'))
R3 = os.environ.get('R3_DIR', os.path.join(RN, 'rater3'))
OUT = os.environ.get('ES_OUT', os.path.join(RN, 'es'))
RGB = os.environ.get('ES_RGB', '1') == '1'
CAP = 256  # half-res px per side (512 sensor px); larger zones are measured on a centred CAP square
_EXIF = {}


def resolve(rel, folder=None, file=None):
    """raw path of a registry rel: RAWS/rel, else RAWS/<folder>/<file> (duplicated folder names in some rels)"""
    for p in (os.path.join(RAWS, rel), os.path.join(RAWS, folder or rel.split('/')[0], file or os.path.basename(rel))):
        if os.path.isfile(p):
            return p
    raise FileNotFoundError(rel)


def exif(path):
    """FNumber, body model and pixel pitch (um) of a CR3 from its head, as af_viewer.pitch does (cached per file)"""
    if path not in _EXIF:
        from field import cr3, fastmeta, optics

        head = cr3.read_head(path)
        e = fastmeta.meta(head, strict=False, extra=True)
        d = optics.diag_from_head(head)
        pitch = optics.pitch_from_diag(d, e['ExifImageWidth'], e['ExifImageHeight'])
        _EXIF[path] = dict(
            fnum=float(e.get('FNumber') or float('nan')),
            model=str(e.get('Model') or ''),
            pitch_um=float(pitch or float('nan')),
        )
    return _EXIF[path]


def run_box(path, box):
    import numpy as np

    import es as ES
    import rawdetail_v2 as R

    t0 = time.perf_counter()
    b = R.prepare(path, box)
    offs = R.plane_offsets(b['ph'], b['origin'])
    pl, _ = R.split(b['win'], offs, b['black'])
    a = b.get('a_frame', float('nan'))
    if a is None or not np.isfinite(a):
        from field import rawfeat as RF

        a = RF.noise_a(b['iso'])
    obv = list(b['obv'])
    zone = ES.window_zone(b)
    # cap: es cost grows with zone area (a 1600 px box took 270 s), so a zone wider than CAP half-res px per side is measured on a
    # centred CAP square (planes cropped with the same 16 px margin); v1 still uses the whole box. es_capped marks these rows.
    zw, zh = zone[2] - zone[0], zone[3] - zone[1]
    capped = int(max(zw, zh) > CAP)
    if capped:
        cx, cy = 0.5 * (zone[0] + zone[2]), 0.5 * (zone[1] + zone[3])
        hw, hh = min(zw, CAP) / 2, min(zh, CAP) / 2
        zn = (cx - hw, cy - hh, cx + hw, cy + hh)
        px0, py0 = max(0, int(zn[0]) - 16), max(0, int(zn[1]) - 16)
        px1, py1 = int(zn[2]) + 17, int(zn[3]) + 17
        pl_es = [p[py0:py1, px0:px1] for p in pl]
        zone_es = (zn[0] - px0, zn[1] - py0, zn[2] - px0, zn[3] - py0)
    else:
        pl_es, zone_es = pl, zone
    ms_prep = 1e3 * (time.perf_counter() - t0)
    o = dict(
        iso_es=b['iso'],
        a_es=float(a),
        ms_prep=ms_prep,
        es_capped=capped,
        zone_w=2 * (zone[2] - zone[0]),
        zone_h=2 * (zone[3] - zone[1]),
    )
    o.update(exif(path))
    for k, v in zip(('R', 'G1', 'G2', 'B'), obv):
        o['obv_' + k] = float(v)
    for tag, rgb in (('es', False),) + ((('rgb', True),) if RGB else ()):
        r = ES.edge_spread(pl_es, offs, float(a), obv, zone_es, rgb)
        for k in (
            'state',
            'sigma',
            'sd_log2',
            'sigma_q25',
            'sigma_med',
            'n_items',
            'n_valid',
            'n_signif',
            'tmax',
            'model',
            'ms',
        ):
            o[f'{tag}_{k}'] = r.get(k)
    from field import rawfeat_cpp

    t1 = time.perf_counter()
    f = rawfeat_cpp.lum_features(
        b['win'], b['ph'], b['black'], b['obv'], b['iso'], origin=b.get('origin', (0, 0)), threads=1
    )
    for k in ('lum_r2post', 'lum_z2_log10', 'z_B2', 'z_REF', 'S_B2', 'S_REF', 'r2'):
        o['v1_' + k] = float(f[k])
    o['ms_v1'] = 1e3 * (time.perf_counter() - t1)
    o['ms_total'] = 1e3 * (time.perf_counter() - t0)
    return o


def job854(j):
    path, box = j
    try:
        return dict(path=path, **run_box(path, box))
    except Exception as e:  # noqa
        return dict(path=path, err=repr(e))


def job_item(it):
    try:
        return dict(idx=it['idx'], **run_box(resolve(it['rel'], it['folder'], it['file']), tuple(it['box'])))
    except Exception as e:  # noqa
        return dict(idx=it['idx'], err=repr(e))


def job_ref3(t):
    try:
        return dict(
            rel=t['rel'],
            box=','.join(str(v) for v in t['box']),
            band=t['band'],
            **run_box(resolve(t['rel']), tuple(t['box'])),
        )
    except Exception as e:  # noqa
        return dict(rel=t['rel'], box=','.join(str(v) for v in t['box']), err=repr(e))


def job_tile(r):
    try:
        box = tuple(int(float(v)) for v in r['box'].split(','))
        return dict(rel=r['rel'], **run_box(resolve(r['rel'], None, r['file']), box))
    except Exception as e:  # noqa
        return dict(rel=r['rel'], err=repr(e))


def job_ref2(j):
    fm, t = j
    try:
        box = (int(t['x0']), int(t['y0']), int(t['x1']), int(t['y1']))
        return dict(rel=t['rel'], cell=t['cell'], **run_box(fm['path'], box))
    except Exception as e:  # noqa
        return dict(rel=t['rel'], cell=t['cell'], err=repr(e))


def write(rows, dst):
    cols = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    with open(dst, 'w', newline='') as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(rows)


def main():
    mode = sys.argv[1]
    nw = min(int(sys.argv[2]) if len(sys.argv) > 2 else 8, 12)
    os.nice(10)
    lim = int(os.environ.get('ES_LIMIT', '0'))
    t0 = time.time()
    os.makedirs(OUT, exist_ok=True)
    rows = []
    if mode == '854':
        src = list(csv.DictReader(open(os.path.join(RN, 'merged854', 'merged_v2.csv'))))
        src = src[:lim] if lim else src
        jobs = [(r['path'], tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1'))) for r in src]
        fn, dst = job854, 'feat854_es.csv'
    elif mode == 'items':
        jobs = json.load(open(os.path.join(R3, 'items.json')))['items']
        jobs = jobs[:lim] if lim else jobs
        fn, dst = job_item, 'items_es.csv'
    elif mode == 'ref3':
        jobs = [t for t in json.load(open(os.path.join(R3, 'work', 'ref_tiles_v3.json')))['tiles'] if t['rec']['c']]
        jobs = jobs[:lim] if lim else jobs
        fn, dst = job_ref3, 'ref3_es.csv'
    elif mode == 'tiles':
        src = list(csv.DictReader(open(os.path.join(V3, 'tiles_feat.csv'))))
        jobs = src[:lim] if lim else src
        fn, dst = job_tile, 'tiles_es.csv'
    else:
        fm = {r['rel']: r for r in csv.DictReader(open(os.path.join(V3N, 'ref_frames.csv')))}
        jobs = [(fm[t['rel']], t) for t in csv.DictReader(open(os.path.join(V3N, 'ref_tiles.csv')))]
        jobs = jobs[:lim] if lim else jobs
        fn, dst = job_ref2, 'ref2_es.csv'
    with Pool(nw) as pool:
        for i, x in enumerate(pool.imap(fn, jobs, chunksize=1)):
            if 'err' in x:
                print('FAIL', x, flush=True)
            else:
                rows.append(x)
            if i % 25 == 0:
                print(mode, i, len(jobs), '%.0f s' % (time.time() - t0), flush=True)
            if i % 100 == 99:
                write(rows, os.path.join(OUT, dst + '.part'))  # partial result, in case the run is cut
    write(rows, os.path.join(OUT, dst))
    print('done', len(rows), '%.0f s' % (time.time() - t0))


if __name__ == '__main__':
    main()
