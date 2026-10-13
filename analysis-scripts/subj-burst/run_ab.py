# throwaway spike, 2026-10-15 (subj-burst). Per-burst subject (B) against per-frame subject (A), one burst at a time.
"""For every burst of a set: the AutoSubject seed (af_viewer.autoseed_pick on the first single-AF-box frame, as
POST /api/autoseed does), then
  A  track.track combined tracker with Seed Merge (nn True), every frame's box measured by af_viewer.track_subject
     (the detector on a tight crop of the tracked box: a new mask per frame);
  B  track.track classic tracker (nn False) from the same seed box, class and detector mask; every frame's box
     measured by the same track_subject with subject.segment_box replaced by the seed's mask (moved with the box).
Only the labelled frames are measured (the labels carry the accuracy; the timing counts every frame's cost by
measuring unlabelled frames of the first bursts too with --time-all).
Parts (eye / head) are switched off in both: they change the zone, never p. Output: one JSON line per burst.

  source <magpie-data>/agent-env.sh
  MAGPIE_DET_BACKEND=ort $MAGPIE_PY analysis-scripts/subj-burst/run_ab.py G --out $SCR/subj-burst/runG.jsonl [--limit N]
"""

import argparse
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
sys.path.insert(0, HERE)
import common as C  # noqa: E402

import af_viewer as V  # noqa: E402
from field import subject, tjdec, track  # noqa: E402

V.parts.ENABLED = False  # the zone's part (eye / head) does not enter p
_real_segment = subject.segment_box


def seed_of(frames, nn=True):
    """the AutoSubject seed of a burst -> (index, box, cls name, af box, cands tried) or None"""
    single = [
        i
        for i, f in enumerate(frames)
        if f['af'] is not None and f['af'].get('af_mode') == 'single' and V.parse_box(f['af'].get('af_boxes'))
    ]
    at = single[0] if single else 0
    tried = 0
    for i in V.autoseed_order(len(frames), at):
        f = frames[i]
        a = f['af'] or {}
        af = V.parse_box(a.get('mbox') or '') or V.parse_box(a.get('af_boxes') or '')
        cands, err = V.track_candidates(f['path'], nn, af)
        tried += 1
        pick = V.autoseed_pick(cands, af)
        if pick is not None:
            return i, [float(v) for v in pick['box']], pick.get('cls'), af, tried
        if err:
            break
    return None


def measure(frames, i, box, cls, seg_fn):
    """track_subject of frame i on box; seg_fn None: the real detector; else subject.segment_box -> seg_fn(box)"""
    f = frames[i]
    jpg = V.full_bytes(f['path'])
    W, H, _ = tjdec.header(jpg)
    fr = dict(f['af'] or {})
    if seg_fn is not None:
        subject.segment_box = lambda jpg_, b, W_, H_, cls_=None, anchor=None: seg_fn(b)
    else:
        subject.segment_box = _real_segment
    try:
        t0 = time.perf_counter()
        sj = V.track_subject(jpg, W, H, box, float(fr.get('iso') or math.nan), cls, V.anchor_of(fr, box), fr)
        ms = 1e3 * (time.perf_counter() - t0)
    finally:
        subject.segment_box = _real_segment
    return dict(
        src=sj.get('src'),
        p=sj.get('p'),
        level=sj.get('level'),
        zone=sj.get('zone'),
        mask=sj.get('mask'),
        sbox=sj.get('sbox'),
        why=sj.get('why'),
        ms=round(ms, 1),
    )


def run_burst(b, time_all):
    fr = b['frames']
    names = [f['file'] for f in fr]
    out = dict(key=b['key'], n=len(fr), labelled=sorted(b['labelled']))
    t0 = time.perf_counter()
    sd = seed_of(fr)
    out['ms_seed_pick'] = round(1e3 * (time.perf_counter() - t0), 1)
    if sd is None:
        out['err'] = 'no seed'
        return out
    si, sbox, scls, af, tried = sd
    out.update(seed_i=si, seed_box=sbox, seed_cls=scls, seed_tried=tried)
    cls = subject.COCO.index(scls) if scls in subject.COCO else None

    def read(i):
        j = V.full_bytes(fr[i]['path'])
        W, H, _ = tjdec.header(j)
        return j, W, H

    jpg, W, H = read(si)
    t0 = time.perf_counter()
    smask, scls_i = track._seed_mask(jpg, W, H, tuple(sbox), None, cls, True)  # the detector's mask on the seed
    out['ms_seed_mask'] = round(1e3 * (time.perf_counter() - t0), 1)
    out['seed_mask_src'] = 'finder' if smask is None or cls is None and scls_i is None else 'detector'
    meas_idx = [i for i, f in enumerate(fr) if f['file'] in b['labelled'] or time_all]
    for mode in ('A', 'B'):
        t0 = time.perf_counter()
        try:
            rows = track.track(
                read,
                len(fr),
                si,
                tuple(sbox),
                nn=(mode == 'A'),
                seed_mask=smask,
                seed_cls=scls_i,
                merge=(mode == 'A'),
                names=names,
            )
        except Exception as e:
            out[mode] = dict(err=f'{type(e).__name__}: {e}')
            continue
        t_track = 1e3 * (time.perf_counter() - t0)
        fr_out = {}
        t1 = time.perf_counter()
        for i in meas_idx:
            r = rows[i]
            if r is None or r.get('box') is None:
                fr_out[names[i]] = dict(how=(r or {}).get('how'), box=None)
                continue
            box = tuple(float(v) for v in r['box'])
            c = r.get('cls') if r.get('cls') is not None else scls_i
            if mode == 'A':
                m = measure(fr, i, box, c, None)
            else:
                sc = scls_i

                def seg_fn(b_, i=i):
                    bi = tuple(int(round(v)) for v in b_)
                    return dict(box=bi, conf=1.0, cls=sc, mask=smask) if smask is not None else None

                m = measure(fr, i, box, c, seg_fn)
            m.update(box=list(box), how=r.get('how'))
            fr_out[names[i]] = m
        out[mode] = dict(
            ms_track=round(t_track, 1),
            ms_measure=round(1e3 * (time.perf_counter() - t1), 1),
            n_measured=len(meas_idx),
            frames=fr_out,
        )
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('set')
    ap.add_argument('--out', required=True)
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--skip', type=int, default=0)
    ap.add_argument('--time-all', action='store_true')
    a = ap.parse_args()
    bs = C.bursts(a.set)[a.skip :]
    if a.limit:
        bs = bs[: a.limit]
    done = set()
    if os.path.exists(a.out):
        done = {json.loads(l)['key'] for l in open(a.out)}
    print('backend', subject.session() and subject._info, flush=True)
    with open(a.out, 'a') as f:
        for b in bs:
            if b['key'] in done:
                continue
            t0 = time.time()
            try:
                o = run_burst(b, a.time_all)
            except Exception as e:
                o = dict(key=b['key'], err=f'{type(e).__name__}: {e}')
            f.write(json.dumps(o, default=str) + '\n')
            f.flush()
            print(b['key'], len(b['frames']), f'{time.time() - t0:.1f}s', o.get('err', ''), flush=True)


if __name__ == '__main__':
    main()
