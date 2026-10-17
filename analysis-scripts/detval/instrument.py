"""THROWAWAY prototype (detector validation spike 2, 2026-10-17). Not part of the runtime.

Two in-process jobs on the sessions of the detector variants (ref = onnxruntime fp32, fast = ncnn fp16, exact32 = ncnn
fp32), built as detect_all.py builds them.

  trace  WORK ANALYSIS.json OUT.json     where the level changes of the fast variant come from: for every frame whose
         downstream level differs between ref and fast, one line with the mask IoU at each stage
           s1  whole-frame detect mask of the picked detection (ref pick vs fast pick, from the analysis rows)
           s2  subject.segment_box mask, with the full-res picked box as the seed measurement gets it:
                 as run     ref session on the ref box vs fast session on the fast box
                 box only   ref session on the ref box vs ref session on the fast box (the 1-px box difference)
                 net only   ref session on the ref box vs fast session on the ref box (the fp16 difference)
           s3  final subject mask (subj_mask of the seed replies, ref vs fast vs hybrid) and the fusion zone
         dp, levels
  time   WORK OUT.json [N]               detect() + segment_box() time of ref, fast and hybrid (fast detect, exact32
         crop pass) on a sample of N frames (default 60), warm, rotating order, time.perf_counter, caches cleared

The seed measurement after segment_box (frame.subject_sources, the zone measure) is the same code for all variants and
is not timed here.
"""

import io
import json
import math
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))

ENV = {
    'fast': dict(MAGPIE_DET_MODE='fast'),
    'exact32': dict(MAGPIE_DET_MODE='exact'),
    'ref': dict(MAGPIE_DET_MODE='exact', MAGPIE_DET_BACKEND='ort'),
}
KEYS = ('MAGPIE_DET_MODE', 'MAGPIE_DET_BACKEND', 'MAGPIE_SUBJECT_MODEL', 'MAGPIE_NCNN_FP16')
SAMPLE_STEP = 6  # time: one frame in every SAMPLE_STEP of the downstream list


def build(subject):
    sess = {}
    for v, env in ENV.items():
        for k in KEYS:
            os.environ.pop(k, None)
        os.environ.update(env)
        subject._sess = subject._sess1 = None
        subject._failed = False
        subject._info.clear()
        s = subject.session()
        assert s is not None, v
        sess[v] = (s, subject._sess1)
    return sess


def use(subject, sess, v):
    subject._sess, subject._sess1 = sess[v]


def frame_path(work, c, f):
    return os.path.join(work, 'data', c, f)


def raster(m, box, xs, ys):
    """bool grid of a mask (own resolution, mapped over box) sampled at the frame coordinates xs (columns), ys (rows)"""
    x0, y0, x1, y1 = box
    h, w = m.shape
    ix = np.clip(((xs - x0) * w / max(x1 - x0, 1)).astype(int), 0, w - 1)
    iy = np.clip(((ys - y0) * h / max(y1 - y0, 1)).astype(int), 0, h - 1)
    return m[iy][:, ix] & ((ys >= y0) & (ys < y1))[:, None] & ((xs >= x0) & (xs < x1))[None, :]


def mask_iou(a, b, st=2):
    """IoU of two (mask, box) pairs rasterised on one grid with step st px of the frame; None when one is missing"""
    if a is None or b is None:
        return None
    x0, y0 = min(a[1][0], b[1][0]), min(a[1][1], b[1][1])
    x1, y1 = max(a[1][2], b[1][2]), max(a[1][3], b[1][3])
    xs, ys = np.arange(x0, x1, st), np.arange(y0, y1, st)
    ga, gb = raster(a[0], a[1], xs, ys), raster(b[0], b[1], xs, ys)
    u = (ga | gb).sum()
    return float((ga & gb).sum() / u) if u else 1.0


def seg_pair(r):
    """(mask, box) of a segment_box result, None when it has no mask"""
    if r is None or r.get('mask') is None:
        return None
    return np.asarray(r['mask'], bool), r['box']


def final_pair(seed):
    """(mask, box) of a seed reply's subj_mask at full res"""
    from field import subject_cpu

    u = subject_cpu.unpack_mask((seed or {}).get('subj_mask') or '')
    return None if u is None else (u[4], u[:4])


def box_iou(a, b):
    if a is None or b is None:
        return None
    iw, ih = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if iw <= 0 or ih <= 0:
        return 0.0
    i = iw * ih
    return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i)


def fmt(x):
    return '  -  ' if x is None else '%.3f' % x


def trace(work, ana, out):
    import af_viewer as av
    from PIL import Image

    from field import subject

    sess = build(subject)
    rows = json.load(open(ana))['variants']['fast']['rows']
    ch = [r for r in rows if r.get('seed_ref') and r.get('seed_var') and r['lvl_ref'] != r['lvl_var']]
    res = []
    print(
        'frame        band  | s1 box  mask | s2 as-run  box-only  net-only | s3 mask(fast) mask(hybrid) zone(fast) | dp(fast) dp(hybrid) | level ref>fast ref>hybrid'
    )
    for r in ch:
        c, f = r['chunk'], r['file']
        jpg = av.full_bytes(frame_path(work, c, f))
        W, H = Image.open(io.BytesIO(jpg)).size
        sr, sf, sh = (json.load(open(os.path.join(work, v, c, f + '.json'))) for v in ('ref', 'fast', 'hybrid'))
        af = r['af_box']
        bref, bvar = tuple(sr['seed']['box']), tuple(sf['seed']['box'])  # the tracked box of the seed measurement

        def seg(v, box, cls):
            use(subject, sess, v)
            subject._region_memo.clear()
            return seg_pair(subject.segment_box(jpg, box, W, H, cls, anchor=af))

        ref = seg('ref', bref, r['cls_ref'])
        s2_run = mask_iou(ref, seg('fast', bvar, r['cls_var']))
        s2_box = mask_iou(ref, seg('ref', bvar, r['cls_ref']))
        s2_net = mask_iou(ref, seg('fast', bref, r['cls_ref']))
        a, b, h = (final_pair(x['seed']) for x in (sr, sf, sh))
        s3f, s3h = mask_iou(a, b), mask_iou(a, h)
        zone = lambda x: (
            [float(v) for v in x['seed']['fusion']['fa_sm_zone'].split(',')]
            if x['seed'].get('fusion') and x['seed']['fusion'].get('fa_sm_zone')
            else None
        )
        zf = box_iou(zone(sr), zone(sf))
        dpf = None if sr['seed']['p'] is None or sf['seed']['p'] is None else sf['seed']['p'] - sr['seed']['p']
        dph = None if sr['seed']['p'] is None or sh['seed']['p'] is None else sh['seed']['p'] - sr['seed']['p']
        row = dict(
            chunk=c,
            file=f,
            band=r['band'],
            s1_box=r.get('box_iou'),
            s1_mask=r.get('mask_iou'),
            s2_asrun=s2_run,
            s2_boxonly=s2_box,
            s2_netonly=s2_net,
            s3_fast=s3f,
            s3_hybrid=s3h,
            zone_iou_fast=zf,
            dp_fast=dpf,
            dp_hybrid=dph,
            lvl=(sr['seed']['level'], sf['seed']['level'], sh['seed']['level']),
            sub_lvl=(sr['seed']['sub_level'], sf['seed']['sub_level'], sh['seed']['sub_level']),
            same_box_ref_fast=bref == bvar,
        )
        res.append(row)
        print(
            '%s/%s %-9s | %s %s | %s %s %s | %s %s %s | %s %s | %s>%s %s>%s'
            % (
                c,
                f[:-4],
                r['band'],
                fmt(row['s1_box']),
                fmt(row['s1_mask']),
                fmt(s2_run),
                fmt(s2_box),
                fmt(s2_net),
                fmt(s3f),
                fmt(s3h),
                fmt(zf),
                '%+.3f' % dpf if dpf is not None else '  -  ',
                '%+.3f' % dph if dph is not None else '  -  ',
                row['lvl'][0],
                row['lvl'][1],
                row['lvl'][0],
                row['lvl'][2],
            ),
            flush=True,
        )
    json.dump(res, open(out, 'w'), indent=1)


def timing(work, out, n):
    import af_viewer as av
    from PIL import Image

    from field import cr3, subject, tjdec

    sess = build(subject)
    rows = json.load(open(os.path.join(work, 'an_all.json')))['variants']['fast']['rows']
    rows = [r for r in rows if r.get('pick_ref') and r.get('pick_var')][::SAMPLE_STEP][:n]
    names = ['ref', 'fast', 'hybrid']
    t = {v: [] for v in names}
    load0 = os.getloadavg()
    for i, r in enumerate(rows):
        p = frame_path(work, r['chunk'], r['file'])
        rgb = tjdec.decode(cr3.read_cr3(p)[1], None, scale=4, gray=False)
        jpg = av.full_bytes(p)
        W, H = Image.open(io.BytesIO(jpg)).size
        box = tuple(json.load(open(os.path.join(work, 'ref', r['chunk'], r['file'] + '.json')))['seed']['box'])
        for v in names[i % 3 :] + names[: i % 3]:
            det, crop = ('fast', 'exact32') if v == 'hybrid' else (v, v)
            subject._region_memo.clear()
            use(subject, sess, det)
            t0 = time.perf_counter()
            subject.detect(rgb, 1280)
            t1 = time.perf_counter()
            use(subject, sess, crop)
            subject.segment_box(jpg, box, W, H, r['cls_ref'], anchor=r['af_box'])
            t2 = time.perf_counter()
            t[v].append((t1 - t0, t2 - t1))
        if i % 10 == 0:
            print(i, len(rows), os.getloadavg()[0], flush=True)
    res = dict(n=len(rows), load_start=load0, load_end=os.getloadavg(), cpus=os.cpu_count(), step=SAMPLE_STEP)
    for v in names:
        a = np.array(t[v][6:])  # the first frames warm the sessions and the caches
        tot = a.sum(1)
        res[v] = dict(
            n=len(a),
            detect_median=float(np.median(a[:, 0])),
            crop_median=float(np.median(a[:, 1])),
            total_median=float(np.median(tot)),
            total_p90=float(np.percentile(tot, 90)),
            total_mean=float(tot.mean()),
        )
    json.dump(dict(res, raw={v: t[v] for v in names}), open(out, 'w'), indent=1)
    for v in names:
        print(v, res[v])
    print('load', res['load_start'], res['load_end'])


if __name__ == '__main__':
    if sys.argv[1] == 'trace':
        trace(*sys.argv[2:5])
    else:
        timing(sys.argv[2], sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 60)
