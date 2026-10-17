# THROWAWAY spike (Content Map, 2026-10-17). Not runtime.
"""Pass 1: read every frame once and store what does not depend on the noise slope.

Three job kinds, each a list of dicts handled by a process pool (the RAW stays read only):
  tiles   the 835-frame study set: only the box window is read (rawgate._noise_read) and cmap.extract() run on it. The
          study's own stored inputs (analysis-scripts/rawnoise/edgewidth/common.load_set) are the V0 baseline.
  measure a frame on a given box (the Pair Rating crop, or the camera's single AF box): the runtime path
          track.measure(row_out=...) gives the measured row (RAW Box, RAW Detail sums, Edge Width), and the window it read is
          captured from rawgate._noise_read for cmap.extract(). Burst frames also keep their window (png of the green plane).
Usage: extract.py <set|picks|burst> [--jobs N]  -> <scratch>/extract_<name>.pkl (list of result dicts, input order).
"""

import argparse
import csv
import os
import pickle
import sys
import time
from multiprocessing import Pool

import env
import numpy as np

import cmap

SCR = env.SCR
OFFLOAD = os.environ.get('CONTENTMAP_OFFLOAD', '')  # folder that now holds the park1 and park30sep RAWs (read only)
BURST_DIR = os.environ.get('CONTENTMAP_BURST_DIR', '')  # folder of the user's burst R52_0001..0024
PICKS_LOCAL = os.environ.get('CONTENTMAP_PICKS_LOCAL', '')  # local export of the Pair Rating series (sNN/burst.npz)
PICKS_LINK = os.environ.get('CONTENTMAP_PICKS_LINK', '')  # folder of the high-ISO CR3 (links or files)
AF_CACHE = os.environ.get('CONTENTMAP_AF_CACHE', '')  # af_field first-pass rows of those frames (EXIF inputs)
MERGED_V2 = os.environ.get('CONTENTMAP_MERGED_V2', '')  # study table with the boxes (x0, y0, x1, y1) of the set
SIDE = 480  # Pair Rating crop side, sensor px

_cap = []  # the windows rawgate._noise_read returned in this worker, newest last


def _patch():
    from field import rawgate

    if getattr(rawgate._noise_read, 'spike', False):
        return
    orig = rawgate._noise_read

    def wrapped(*a, **k):
        rd = orig(*a, **k)
        _cap.append(rd)
        return rd

    wrapped.spike = True
    rawgate._noise_read = wrapped


def _init():
    from field import rawgate

    rawgate.worker_init()
    _patch()


def _extract_from(rd, box_img, keep_win=False):
    """cmap.extract() of a captured _noise_read result for a box in image px"""
    inf = rd['inf']
    sx0, sy0, sx1, sy1 = rd['window']
    cl, ct = inf['crop'][0], inf['crop'][1]
    bw = (box_img[0] + cl - sx0, box_img[1] + ct - sy0, box_img[2] + cl - sx0, box_img[3] + ct - sy0)
    ex = cmap.extract(rd['win'], inf['ph'], inf['black'], rd['obv'], (sx0, sy0), bw)
    ex['window'] = (sx0, sy0, sx1, sy1)
    ex['box_in_win'] = bw
    ex['est_a'] = float(rd['est']['a'])
    ex['black'] = tuple(inf['black'])
    ex['obv'] = [float(v) for v in rd['obv']]
    if keep_win:
        ex['win'] = np.array(rd['win'])
        ex['ph'] = np.array(inf['ph'])
    return ex


def work(job):
    from field import rawgate

    t0 = time.perf_counter()
    out = dict(key=job['key'], err='')
    try:
        if job['kind'] == 'tiles':
            _cap.clear()
            rd = rawgate._noise_read(job['path'], {}, box_read=False, window=job['box'])
            out['ex'] = _extract_from(rd, job['box'], keep_win=bool(job.get('keep_win')))
        else:
            from field import boxbackend, track

            import af_viewer

            base = boxbackend.analyse(job['path'], raw=False, blur=False)
            box = job.get('box')
            if job.get('crop'):  # Pair Rating crop: sensor origin (ox, oy) -> image px
                from field import rawcrop

                inf = rawcrop.info(job['path'], measure=False)
                ox, oy = job['crop']
                box = (ox - inf['crop'][0], oy - inf['crop'][1], ox - inf['crop'][0] + SIDE, oy - inf['crop'][1] + SIDE)
            elif box is None:
                if base.get('af_mode') != 'single':
                    out['err'] = 'no single AF box (af_mode %s)' % base.get('af_mode')
                    out['af_mode'] = base.get('af_mode')
                    return out
                box = [int(v) for v in str(base['af_boxes']).split(';')[0].split(',')]
            _cap.clear()
            zr = {}
            m = track.measure(job['path'], af_viewer.full_bytes(job['path']), base, tuple(box), row_out=zr)
            full = {k: base.get(k) for k in track.ROW_KEYS}
            full.update(zr)
            out['row'] = track.json_row(full)
            out['m'] = {k: v for k, v in m.items() if k in ('p', 'level', 'model', 'lib_p', 'raw_gate', 'why')}
            out['box'] = tuple(int(v) for v in zr['af_boxes'].split(','))
            if _cap and zr.get('raw_gate') == 'on':
                out['ex'] = _extract_from(_cap[-1], out['box'], keep_win=bool(job.get('keep_win')))
            with __import__('field.rawcrop', fromlist=['x'])._lock:  # drop the open RAW handle (one frame per call)
                __import__('field.rawcrop', fromlist=['x'])._frames.clear()
    except Exception as e:  # noqa: BLE001
        out['err'] = '%s: %s' % (type(e).__name__, e)
    out['ms'] = 1e3 * (time.perf_counter() - t0)
    return out


def jobs_of(name):
    if name == 'set':
        import common as C

        S = C.load_set()
        box = {}
        for r in csv.DictReader(open(MERGED_V2)):
            box[r['path']] = tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1'))
        return [
            dict(
                kind='tiles',
                key=p,
                path=p.replace('/r52-raws/park1/', '/r52-raws-offload/shoots/park1/')
                if not OFFLOAD
                else os.path.join(OFFLOAD, 'park1', os.path.basename(os.path.dirname(p)), os.path.basename(p)),
                box=box[p],
            )
            for p in S['path']
        ]
    if name in ('setwin', 'pickswin'):  # round 2: the same frames again, with their windows kept (variant V4)
        jobs = jobs_of('set' if name == 'setwin' else 'picks')
        if name == 'pickswin':
            prev = {r['key']: r for r in pickle.load(open(os.path.join(SCR, 'extract_picks.pkl'), 'rb'))}
            jobs = [
                dict(j, kind='tiles', box=prev[j['key']]['box'])
                for j in jobs
                if j['key'] in prev and prev[j['key']].get('box')
            ]
        return [dict(j, keep_win=True) for j in jobs]
    if (
        name == 'subj'
    ):  # round 2: the subject boxes of POST /api/track (run_track.py): tracked box and Subject-mode zone
        import json

        out = []
        for f in json.load(open(os.path.join(SCR, 'track_16.json')))['frames']:
            k = int(f['file'][4:8])
            sm = (f.get('fusion') or {}).get('fa_sm_zone')
            for tag, bx in (('sbox', f.get('box')), ('zone', [int(v) for v in sm.split(',')] if sm else None)):
                if bx:
                    out.append(
                        dict(
                            kind='measure',
                            key=(tag, k),
                            path=os.path.join(BURST_DIR, f['file']),
                            box=tuple(bx),
                            keep_win=True,
                        )
                    )
        return out
    if name == 'burst':
        return [
            dict(kind='measure', key='R52_%04d' % k, path=os.path.join(BURST_DIR, 'R52_%04d.CR3' % k), keep_win=True)
            for k in range(1, 25)
        ]
    if name == 'picks':
        # the frames of the frame-vs-frame picks (a scratch copy of the picks file), at the square the user saw: the series'
        # crop shifted by the registration of the frame (hiiso_rank/01_features.py; reg is in half px)
        import json

        sys.path.insert(0, os.path.join(env.REPO, 'analysis-scripts', 'hiiso_rank'))
        import picks_util as PU

        need = set()
        for d in PU.pick_rows(os.path.join(SCR, 'picks.csv')):
            if d['a'] < PU.SERIES_N and d['b'] < PU.SERIES_N:
                need.update([(d['series'], d['a']), (d['series'], d['b'])])
        out = []
        for s in sorted({s for s, _ in need}):
            z = np.load(os.path.join(PICKS_LOCAL, 's%02d' % s, 'burst.npz'))
            info = json.loads(str(z['info']))
            cx, cy = [int(v) for v in info['crop'].split(',')[:2]]
            for k, nm in enumerate(info['names']):
                if (s, k) in need and bool(z['ok'][k]):
                    out.append(
                        dict(
                            kind='measure',
                            key=(s, k),
                            path=os.path.join(PICKS_LINK, nm),
                            crop=(cx + 2 * int(z['reg'][k][1]), cy + 2 * int(z['reg'][k][0])),
                        )
                    )
        return out
    raise SystemExit('unknown set ' + name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('name')
    ap.add_argument('--jobs', type=int, default=6)
    ap.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()
    jobs = jobs_of(a.name)
    if a.limit:
        jobs = jobs[: a.limit]
    t0 = time.time()
    with Pool(a.jobs, initializer=_init) as p:
        res = []
        for i, r in enumerate(p.imap(work, jobs, chunksize=1)):
            res.append(r)
            if (i + 1) % 25 == 0:
                print('%d/%d %.0f s' % (i + 1, len(jobs), time.time() - t0), flush=True)
    pickle.dump(res, open(os.path.join(SCR, 'extract_%s.pkl' % a.name), 'wb'))
    print('done %d frames, errors %d, %.0f s' % (len(res), sum(bool(r['err']) for r in res), time.time() - t0))


if __name__ == '__main__':
    main()
