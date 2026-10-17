# THROWAWAY analysis code (Band Ladder noise-gated weight fit, 2026-10-15). Not runtime. numpy only. Copy of 01_features.py with the NN nets
# dropped and the Fusion Score's noise reading (rb_sn, 8-bit Scoring Tone units: the input of merged.noise_term) and the frame's noise line (a, b) written out.
"""Per-frame readings of the high-ISO series at the window the user rated: mg_p, Green Detail, Band Ladder and the NN nets.

For every series s of the local export (<LOCAL>/s<NN>/burst.npz) that the picks snapshot has frame-vs-frame picks for, and for
every registered frame k of it, the 480 px crop the user saw is the sensor square at origin (crop_x + 2 reg_dx, crop_y + 2 reg_dy)
(reg is in half px, field/pairs.py prepare; checked against the exported pictures). On that square this script reads, from the CR3:

  - gd_z and the Band Ladder features through field.regdetail.region_gd (the runtime path; the noise line is the frame's own
    framenoise.measure_file line, as pairs.prepare uses it, not the af_field raw_a_used / raw_bg: these frames have none),
  - gd_rel (regdetail.burst_term over the series' registered frames) and bl_rel (bandladder.burst_scores, the series' pooled noise
    line), the burst-relative values the code makes,
  - mg_p_base: the Fusion Score of the square taken as a box (field.track.measure, the Subject Fusion path). The viewer gives NO
    mg_p to these frames (the AF mode is 'multi', 21 points: af_field scores single-box rows only), so this is a counterfactual
    "AF box = the rated window". p is None when the Fusion Score has no p there (overnoise, no edge tile): lib_p (the library's
    box p) is kept as the fallback reading. mg_p = apply_term(mg_p_base, W_TERM x gd_rel), the viewer's formula,
  - the NN score of the net (-mean of eval.score_region over the square) for each ONNX given.

Usage (after `source <magpie-data>/agent-env.sh`; MAGPIE_DATA must be set):
  python analysis-scripts/hiiso_rank/01_features.py --picks <picks snapshot> --out <out dir> [--series 6,5] [--jobs 8]
Writes <out>/features.csv (one row per frame of the series) and <out>/features.log.
"""

import argparse
import csv
import importlib.util
import json
import os
import sys
import time
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
from field import paths  # noqa: E402

DATA = str(paths.data(required=True))  # MAGPIE_DATA, no default
SCR = os.path.join(DATA, '_scratch')
LOCAL = os.path.join(SCR, 'pairs-hiiso-local4')  # the local export the user rated from
LINK = os.path.join(SCR, 'hiiso-rank-test', 'cr3link')  # symlinks to the CR3 of the read-only SSD
AF = os.path.join(
    SCR, 'hiiso-rank-test', 'af', 'cache.json'
)  # af_field first-pass rows of the frames (EXIF inputs for track.measure)
EXPORT_LOG = os.path.join(SCR, 'pairs-hiiso-windows', 'export4.log')  # per series: window, drift, z_b2
NN_DIR = os.path.join(SCR, 'nn-design')
NETS = ()  # NN runs scored (model.onnx in each)
SIDE = 480  # crop side, sensor px

_nn = importlib.util.spec_from_file_location('nn_eval', os.path.join(REPO, 'analysis-scripts', 'nn', 'eval.py'))
ev = importlib.util.module_from_spec(_nn)
sys.modules['nn_eval'] = ev
_nn.loader.exec_module(ev)

_ROWS = {}


def af_rows():
    """the first-pass rows of af_field by file name (cached in the process)"""
    if not _ROWS:
        for k, v in json.load(open(AF)).items():
            _ROWS[os.path.basename(k.split(':')[1])] = v
    return _ROWS


def one(t):
    """all frame-level readings at the square (ox, oy) of file name -> dict"""
    from field import framenoise, rawcrop, regdetail, track

    import af_viewer

    rawcrop.THREADS = 1
    out = dict(name=t['name'], err='')
    path = os.path.join(LINK, t['name'])
    ox, oy = t['ox'], t['oy']
    try:
        inf = rawcrop.info(path, measure=True)
        nz = framenoise.measure_file(path, inf)
        ab = (float(nz['a']), float(nz['b_g']))
        out.update(a=ab[0], b=ab[1], iso=float(inf['iso']))
        g = regdetail.region_gd(path, inf, ab, ox, oy)
        if g:
            out['gd_z'] = g.get('gd_z')
            if g.get('bl'):
                out.update(bl_e=[float(v) for v in g['bl']['E']], bl_mloc=g['bl']['mloc'], bl_m=g['bl']['m'])
    except Exception as e:  # noqa: BLE001
        out['err'] += f'gd {type(e).__name__}: {e}; '
    try:
        cl, ct = inf['crop'][0], inf['crop'][1]
        box = (ox - cl, oy - ct, ox - cl + SIDE, oy - ct + SIDE)
        m = track.measure(path, af_viewer.full_bytes(path), af_rows().get(t['name'], {}), box)
        out.update(
            mg_base=m.get('p'),
            rb_sn=m.get('rb_sn'),
            lib_p=m.get('lib_p'),
            mg_level=m.get('level'),
            mg_why=m.get('why', ''),
        )
    except Exception as e:  # noqa: BLE001
        out['err'] += f'measure {type(e).__name__}: {e}; '
    for net in NETS:
        try:
            r = ev.read_job(dict(onnx=os.path.join(NN_DIR, net, 'model.onnx'), path=path, x0=ox, y0=oy, side=SIDE))
            out['nn_' + net] = -r['mean'] if 'mean' in r else None
            if 'err' in r:
                out['err'] += f'nn {net} {r["err"]}; '
        except Exception as e:  # noqa: BLE001
            out['err'] += f'nn {net} {type(e).__name__}: {e}; '
    return out


def export_rows():
    """series number -> the export4.log row (window, drift, z_b2 ...)"""
    rows = {}
    for ln in open(EXPORT_LOG):
        if ln.startswith('{'):
            r = json.loads(ln)
            rows[r['n']] = r
    return rows


def snapshot_series(picks):
    """series numbers that have at least one frame-vs-frame pick in the snapshot: burst key '..R52_<first>.CR3+30', k = (first - 6178) / 30"""
    s = set()
    for r in csv.DictReader(open(picks)):
        if (
            r['a'].startswith('anchor:')
            or r['b'].startswith('anchor:')
            or r['pick'] in ('undo', 'unratable', 'ratable', 'motion', 'review')
        ):
            continue
        first = int(r['burst'].split('R52_')[1].split('.')[0])
        s.add((first - 6178) // 30)
    return sorted(s)


def main():
    from field import bandladder, regdetail

    ap = argparse.ArgumentParser()
    ap.add_argument('--picks', default='')
    ap.add_argument('--out', required=True)
    ap.add_argument('--series', default='')
    ap.add_argument('--jobs', type=int, default=8)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    series = [int(x) for x in a.series.split(',') if x] or snapshot_series(a.picks)
    exp = export_rows()
    log = open(os.path.join(a.out, 'features.log'), 'w')
    t0 = time.time()
    tasks, meta = [], []
    for s in series:
        z = np.load(os.path.join(LOCAL, f's{s:02d}', 'burst.npz'))
        info = json.loads(str(z['info']))
        cx, cy = [int(v) for v in info['crop'].split(',')[:2]]
        for k, nm in enumerate(info['names']):
            ok = bool(z['ok'][k])
            meta.append(
                dict(
                    series=s,
                    k=k,
                    name=nm,
                    ok=ok,
                    ox=cx + 2 * int(z['reg'][k][1]),
                    oy=cy + 2 * int(z['reg'][k][0]),
                    mach=float(z['mach'][k]),
                    iso=info['iso'],
                    z_b2=exp[s]['z_b2'][k],
                )
            )
            if ok:
                tasks.append(dict(name=nm, ox=meta[-1]['ox'], oy=meta[-1]['oy']))
    print(f'series {series}, frames {len(meta)}, registered {len(tasks)}', file=log, flush=True)
    with Pool(a.jobs) as p:
        res = {r['name']: r for r in p.imap(one, tasks, chunksize=1)}
    rows = []
    for s in series:
        ms = [m for m in meta if m['series'] == s]
        rr = [res.get(m['name'], {}) for m in ms]
        ok = np.array([m['ok'] for m in ms])
        gd = np.array([r.get('gd_z') if r.get('gd_z') is not None else np.nan for r in rr], float)
        rel = regdetail.burst_term(gd, ok & np.isfinite(gd))
        has = [i for i, r in enumerate(rr) if r.get('bl_e') is not None]
        a_, b_ = np.array([r.get('a', np.nan) for r in rr], float), np.array([r.get('b', np.nan) for r in rr], float)
        pool = bandladder.pool_noise(a_[ok], b_[ok])
        bl_x, bl_rel = np.full(len(ms), np.nan), np.full(len(ms), np.nan)
        if pool and len(has) >= bandladder.MIN_BURST:
            E = np.array([rr[i]['bl_e'] for i in has], float)
            bx, br = bandladder.burst_scores(
                E, [rr[i]['bl_mloc'] for i in has], [rr[i]['bl_m'] for i in has], pool[0], pool[1]
            )
            bl_x[has], bl_rel[has] = bx, br
        for i, (m, r) in enumerate(zip(ms, rr)):
            pb = r.get('mg_base')
            mg = (
                float(regdetail.apply_term(np.array([pb]), np.array([regdetail.W_TERM * rel[i]]), 1.0)[0])
                if pb is not None
                else None
            )
            rows.append(
                dict(
                    series=s,
                    k=m['k'],
                    name=m['name'],
                    iso=m['iso'],
                    registered=int(m['ok']),
                    ox=m['ox'],
                    oy=m['oy'],
                    gd_z=gd[i],
                    gd_rel=rel[i],
                    bl_x=bl_x[i],
                    bl_rel=bl_rel[i],
                    mg_base=pb,
                    rb_sn=r.get('rb_sn'),
                    a=r.get('a'),
                    b=r.get('b'),
                    mg_p=mg,
                    lib_p=r.get('lib_p'),
                    mg_level=r.get('mg_level', ''),
                    mg_why=r.get('mg_why', ''),
                    mach=m['mach'],
                    z_b2=m['z_b2'],
                    **{'nn_' + n: r.get('nn_' + n) for n in NETS},
                    err=r.get('err', ''),
                )
            )
        print(
            f'S{s:02d}: registered {int(ok.sum())}, gd {int(np.isfinite(gd).sum())}, bl {int(np.isfinite(bl_rel).sum())}, '
            f'mg_base {sum(r.get("mg_base") is not None for r in rr)}, errors {sum(bool(r.get("err")) for r in rr)}',
            file=log,
            flush=True,
        )
    with open(os.path.join(a.out, 'features.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f'done in {time.time() - t0:.0f} s', file=log, flush=True)


if __name__ == '__main__':
    main()
