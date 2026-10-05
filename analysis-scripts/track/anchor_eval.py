# SPDX-License-Identifier: GPL-3.0-or-later
"""Anchored Nano spike (research, throwaway; not imported by the runtime): NanoTrack with a YOLO detection every
N frames. See notes/2026-10-05-nano-anchor.md for the protocol and the numbers.

The Anchored Nano tracker is a copy of field.track._nano_step with an anchor block, swapped in for the run
(field/ is not changed). Anchor frames are every N-th frame counted from the seed, in both directions. On an
anchor frame the detector runs on the region of the Nano box, its pick (field.track._det_search) is compared with
the Nano box. Rule 'reseed': IoU below 0.5 takes the detection and a fresh NanoTrack template, else the Nano box
stands. Rule 'refresh': the detection and a fresh template always. A trigger variant also anchors when the Nano
box area against the previous frame changes by more than 1.5x.

The reference is a detector-derived chain (YOLO whole-frame detections walked from the seed), NOT human ground
truth. Hits on anchor frames are circular (the box is a detector box); the honest measure is the non-anchor rate.

Stages (python analysis-scripts/track/anchor_eval.py STAGE ...), all files under --out (a scratch folder):
  dets      whole-frame detections of every burst frame -> dets.json (a feasibility scan for seeds)
  chain     reference boxes (detector chain in regions) -> refs.json, counts printed
  runall    run the conditions -> results.json (also checks N=0 is bit-equal to plain Nano)
  report    paired tables with burst-bootstrap CIs from results.json and refs.json
  time      isolated ms per frame (median of 3 passes after one warm-up) -> timing_<tag>.json
  profile   per-stage breakdown of plain Nano and one A(N) -> profile.json
  mask      subject-mask source count (segment_box on the tracked boxes)
  overlay   side-by-side 1/8 images of the Detector Tracker, plain Nano and one A(N)
Environment: MAGPIE_RAWS (park1 raws), ANCHOR_PAN (the folder holding the pan-burst CR3 copies).
"""

import argparse
import json
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tracklib as T  # noqa: E402

from field import track  # noqa: E402

# name -> (root key, sub folder, first frame number, last frame number, seed box on frame 0, group)
# crow: the box of the earlier note; pan730: hand placed (the detector misses the bird); others: the detector's
# whole-frame pick on frame 0.
BURSTS = {
    'crow': ('raws', '101EOSR5', 3242, 3280, (3882, 2121, 4453, 3274), 'old'),
    'bldg': ('raws', '100EOSR5', 6731, 6770, (3238, 2210, 4129, 2777), 'old'),
    'sparrow': ('raws', '100EOSR5', 7519, 7556, (3736, 2369, 4778, 3151), 'old'),
    'pan142': ('pan', '', 142, 184, (4154, 4353, 5568, 5234), 'pan'),
    'pan329': ('pan', '', 329, 351, (3473, 2502, 4448, 3310), 'pan'),
    'pan687': ('pan', '', 687, 711, (4303, 1653, 6313, 3030), 'pan'),
    'pan730': ('pan', '', 730, 757, (4980, 1770, 5470, 2250), 'pan'),
}
NS = (2, 3, 4, 6, 8, 12)  # anchor spacings
RULES = ('reseed', 'refresh')
AGREE = 0.5  # reseed rule: IoU of the Nano box and the detection from which the Nano box stands
TRIG = 1.5  # trigger variant: area ratio of the Nano box against the previous box that anchors
CH_CONF = 0.3  # reference chain: detection confidence at least this (as in notes/burst-track.md)
CH_GROW = 1.5  # reference chain: detector region = the last chain box + this x its long side x (1 + gap)
BOOT = 20000  # bootstrap resamples
BOOT_SEED = 20261005


def path_of(name, i):
    root, sub, a, _, _, _ = BURSTS[name]
    base = os.environ['MAGPIE_RAWS'] if root == 'raws' else os.environ['ANCHOR_PAN']
    return os.path.join(base, sub, f'R52_{a + i:04d}.CR3')


def frames_of(name):
    """the burst's frames pre-read: [(jpeg bytes, W, H)]"""
    _, _, a, b, _, _ = BURSTS[name]
    out = []
    for i in range(b - a + 1):
        jpg, W, H, _ = T.read_jpeg(path_of(name, i))
        out.append((jpg, W, H))
    return out


# ---- instrumentation (counts detector calls per frame; knows the frame the tracker is on) -------------------

STATE = dict(i=None, calls={}, tdet={}, anchors=set(), trig=set())
AN = dict(N=0, rule='reseed', trig=False, seed_i=0)
_get0, _det0, _step0 = track._Ahead.get, track.detections, track._nano_step


def _get(self, i):
    STATE['i'] = i
    return _get0(self, i)


def _det(jpg, R):
    t0 = time.perf_counter()
    r = _det0(jpg, R)
    k = STATE['i']
    STATE['calls'][k] = STATE['calls'].get(k, 0) + 1
    STATE['tdet'][k] = STATE['tdet'].get(k, 0.0) + 1e3 * (time.perf_counter() - t0)
    return r


track._Ahead.get = _get
track.detections = _det


def anchored_step(tr, jpg, W, H, det, ms):
    """field.track._nano_step with the anchor block (everything else is the copied code)"""
    _c, _clip, _shift, _vis, iou = track._c, track._clip, track._shift, track._vis, track.iou
    i = STATE['i']
    k = abs(i - AN['seed_i'])
    anchor = AN['N'] > 0 and k > 0 and k % AN['N'] == 0
    bw, bh = tr.box[2] - tr.box[0], tr.box[3] - tr.box[1]
    pred = _shift(tr.box, track.NANO_VEL * tr.v[0], track.NANO_VEL * tr.v[1])
    full = _shift(tr.box, *tr.v)
    vis = _vis(full, W, H)
    tr.nano.ms = {}
    r = tr.nano.step(jpg, W, H, centre=_c(pred))
    for key, v in tr.nano.ms.items():
        ms[key] = ms.get(key, 0.0) + v
    score = r['score']
    res = dict(nano=score, ncc=None, second=None, conf=None, cls=None, vis=round(vis, 3))
    nbox = _clip(r['box'], W, H)
    a = math.sqrt(max(1e-9, (nbox[2] - nbox[0]) * (nbox[3] - nbox[1]) / tr.area0))
    if not track.SIZE_LIM[0] <= a <= track.SIZE_LIM[1]:
        kk = min(max(a, track.SIZE_LIM[0]), track.SIZE_LIM[1]) / a
        cx, cy = _c(nbox)
        nw, nh = (nbox[2] - nbox[0]) * kk, (nbox[3] - nbox[1]) * kk
        nbox = _clip((cx - nw / 2, cy - nh / 2, cx + nw / 2, cy + nh / 2), W, H)
    if AN['trig'] and not anchor and k > 0:
        a0 = max(1.0, bw * bh)
        ratio = (nbox[2] - nbox[0]) * (nbox[3] - nbox[1]) / a0
        if ratio > TRIG or ratio < 1 / TRIG:
            anchor = True
            STATE['trig'].add(i)
    if anchor:
        STATE['anchors'].add(i)
    new, how, fresh = None, None, False
    searched, best = False, None
    if anchor and det:
        refs = [full] + ([nbox] if score >= track.NANO_REF else [])
        best = track._det_search(tr, jpg, refs, bw, bh, W, H, ms)
        searched = True
        if best is not None:
            res.update(conf=float(best['conf']), cls=int(best['cls']))
            if AN['rule'] == 'refresh' or iou(nbox, best['box']) < AGREE:
                new, how, fresh = tuple(best['box']), 'yolo', True
            else:
                new, how = nbox, 'nano'
    if new is None and score >= track.NANO_OK:
        new, how = nbox, 'nano'
    if new is None:
        if det and not searched:
            refs = [full] + ([nbox] if score >= track.NANO_REF else [])
            best = track._det_search(tr, jpg, refs, bw, bh, W, H, ms)
            if best is not None:
                new, how, fresh = tuple(best['box']), 'yolo', True
                res.update(conf=float(best['conf']), cls=int(best['cls']))
        if new is None:
            t0 = time.perf_counter()
            cl = tr.classic()
            cl.box, cl.v = tr.box, tr.v
            g = track._grey(jpg)
            m = track._ncc(cl, g, *_c(full), bw, bh, None)
            ms['ncc'] = ms.get('ncc', 0) + 1e3 * (time.perf_counter() - t0)
            if m is not None:
                res.update(ncc=m['score'], second=m['second'])
                if m['score'] >= track.NCC_OK:
                    s_ = m['scale']
                    cx, cy = m['cx'] * track.SC, m['cy'] * track.SC
                    new, how = (
                        _clip((cx - bw * s_ / 2, cy - bh * s_ / 2, cx + bw * s_ / 2, cy + bh * s_ / 2), W, H),
                        'ncc',
                    )
    if new is None and vis < track.VIS_OUT and score < track.NCC_STAY:
        tr.state = 'out'
        res.update(box=None, how='out')
        return res
    if new is None:
        tr.coast += 1
        if tr.coast > track.MAX_COAST:
            tr.state = 'lost'
            res.update(box=None, how='lost')
            return res
        tr.v = (tr.v[0] * 0.9, tr.v[1] * 0.9)
        tr.place(full, jpg, W, H)
        res.update(box=tuple(int(round(v)) for v in _clip(full, W, H)), how='coast')
        return res
    tr.coast = 0
    tr.vfresh = False
    (ox, oy), (nx, ny) = _c(tr.box), _c(new)
    tr.v = (
        track.V_KEEP * tr.v[0] + (1 - track.V_KEEP) * (nx - ox),
        track.V_KEEP * tr.v[1] + (1 - track.V_KEEP) * (ny - oy),
    )
    tr.place(new, jpg, W, H, fresh)
    res.update(box=tuple(int(round(v)) for v in new), how=how)
    return res


def cond_name(c):
    """condition tuple -> name: ('combined',), ('nano',), ('A', N, rule, trig)"""
    if c[0] in ('combined', 'nano', 'classic'):
        return c[0]
    return f'A{c[1]}_{c[2]}' + ('_trig' if c[3] else '')


def parse_cond(s):
    if s in ('combined', 'nano', 'classic'):
        return (s,)
    n, rule, *t = s[1:].split('_')
    return ('A', int(n), rule, bool(t))


def run(fr, seed_box, c):
    """one burst under condition c -> dict(rows [box, how, calls, anchor], wall ms, ms sums, n)"""
    STATE.update(i=None, calls={}, tdet={}, anchors=set(), trig=set())
    AN.update(N=0, rule='reseed', trig=False, seed_i=0)
    tracker = 'combined' if c[0] == 'combined' else 'classic' if c[0] == 'classic' else 'nano'
    if c[0] == 'A':
        AN.update(N=c[1], rule=c[2], trig=c[3])
        track._nano_step = anchored_step
    try:
        t0 = time.perf_counter()
        out = track.track(lambda i: fr[i], len(fr), 0, seed_box, tracker=tracker)
        wall = 1e3 * (time.perf_counter() - t0)
    finally:
        track._nano_step = _step0
    rows = []
    sums = {}
    for i, o in enumerate(out):
        rows.append([o['box'], o['how'], STATE['calls'].get(i, 0), i in STATE['anchors']])
        for k, v in (o.get('ms') or {}).items():
            sums[k] = sums.get(k, 0.0) + v
    return dict(
        rows=rows,
        wall=wall,
        ms=sums,
        ncalls=sum(STATE['calls'].values()),
        tdet=sum(STATE['tdet'].values()),
        seed_calls=STATE['calls'].get(None, 0),
        trig=sorted(STATE['trig']),
    )


# ---- reference chain -----------------------------------------------------------------------------------------


def chain(fr, seed_box, cls=14):
    """the detector chain from the seed forward: on each frame the detector runs in the region of the last chain box
    (grown by CH_GROW x its long side x (1 + frames since the last link, at most MAX_COAST)); the same-class
    detection (confidence >= CH_CONF) that field.track._pick_det accepts against that box (IoU or distance gate and
    size gate, as the Detector Tracker's association) extends the chain -> [box or None] per frame. A first version
    that took the nearest detection without the gates wandered to other animals while the subject was out of reach.
    The reference therefore follows the Detector Tracker's own association rule: it favours that tracker"""
    ref = [tuple(seed_box)] + [None] * (len(fr) - 1)
    prev, gap = tuple(seed_box), 0
    for i in range(1, len(fr)):
        jpg, W, H = fr[i]
        bw, bh = prev[2] - prev[0], prev[3] - prev[1]
        ce = min(gap, track.MAX_COAST)
        g = CH_GROW * (1 + ce) * max(bw, bh)
        R = track._clip((prev[0] - g, prev[1] - g, prev[2] + g, prev[3] + g), W, H)
        dets = [d for d in _det0(jpg, R) if float(d['conf']) >= CH_CONF and int(d['cls']) == cls]
        best = track._pick_det(dets, [prev], bw, bh, ce, cls)
        if best is not None:
            ref[i], prev, gap = tuple(int(v) for v in best['box']), tuple(int(v) for v in best['box']), 0
        else:
            gap += 1
    return ref


def iou_of(a, b):
    return T.iou(a, b) if a is not None and b is not None else 0.0


# ---- statistics ----------------------------------------------------------------------------------------------


def boot_diff(h1, h0, n):
    """paired pooled hit-rate difference (h1 - h0) / n over bursts with a burst bootstrap 95 % CI -> (d, lo, hi)"""
    h1, h0, n = (np.asarray(v, float) for v in (h1, h0, n))
    if n.sum() == 0:
        return None
    rng = np.random.default_rng(BOOT_SEED)
    idx = rng.integers(0, len(n), (BOOT, len(n)))
    nn = n[idx].sum(1)
    ok = nn > 0
    d = ((h1[idx].sum(1) - h0[idx].sum(1))[ok]) / nn[ok]
    return (h1.sum() - h0.sum()) / n.sum(), float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))


def score_cond(res, refs, c, sets=None):
    """per burst arrays for one condition: scored frame mask (reference present, not the seed frame), hit, iou, ran
    (detector ran or anchor)"""
    out = {}
    for b, r in res[c].items():
        rows, ref = r['rows'], refs[b]
        sc = np.array([i > 0 and ref[i] is not None for i in range(len(rows))])
        io = np.array([iou_of(rows[i][0], ref[i]) if sc[i] else 0.0 for i in range(len(rows))])
        ran = np.array([rows[i][2] > 0 for i in range(len(rows))])
        out[b] = dict(sc=sc, io=io, hit=(io >= 0.5) & sc, ran=ran)
    return out


def groups():
    g = {'all seven': list(BURSTS)}
    g['old three'] = [b for b in BURSTS if BURSTS[b][5] == 'old']
    g['pan four'] = [b for b in BURSTS if BURSTS[b][5] == 'pan']
    return g


def pooled(sc, bursts, mask=None):
    """(hits, frames, mean iou) of one condition's score_cond over bursts; mask: {burst: bool array} of frames kept"""
    h = n = 0
    s = 0.0
    for b in bursts:
        m = sc[b]['sc'] if mask is None else sc[b]['sc'] & mask[b]
        h += int((sc[b]['hit'] & m).sum())
        n += int(m.sum())
        s += float(sc[b]['io'][m].sum())
    return h, n, (s / n if n else float('nan'))


def diff_row(sa, sb, bursts, mask=None):
    """paired hit-rate difference sa - sb with CI over bursts, on the frames of mask"""
    h1, h0, n = [], [], []
    for b in bursts:
        m = sa[b]['sc'] if mask is None else sa[b]['sc'] & mask[b]
        h1.append(int((sa[b]['hit'] & m).sum()))
        h0.append(int((sb[b]['hit'] & m).sum()))
        n.append(int(m.sum()))
    return boot_diff(h1, h0, n)


def fmt_d(d):
    return 'n/a' if d is None else f'{d[0]:+.3f} [{d[1]:+.3f}, {d[2]:+.3f}]'


# ---- stages --------------------------------------------------------------------------------------------------


def load(out, name):
    with open(os.path.join(out, name)) as f:
        return json.load(f)


def stage_dets(a):
    res = {}
    for name in BURSTS:
        rows = []
        for i, (jpg, W, H) in enumerate(frames_of(name)):
            ds = _det0(jpg, (0, 0, W, H))
            rows.append([[tuple(int(v) for v in x['box']), round(float(x['conf']), 2), int(x['cls'])] for x in ds])
        res[name] = rows
        print(name, [len(r) for r in rows], flush=True)
    with open(os.path.join(a.out, 'dets.json'), 'w') as f:
        json.dump(res, f)


def stage_chain(a):
    refs = {}
    for b in BURSTS:
        refs[b] = chain(frames_of(b), BURSTS[b][4])
        n = sum(r is not None for r in refs[b][1:])
        print(f'{b}: {n} reference frames of {len(refs[b]) - 1} (seed frame excluded)', flush=True)
    with open(os.path.join(a.out, 'refs.json'), 'w') as f:
        json.dump(refs, f)


def default_conds():
    cs = ['combined', 'nano']
    for r in RULES:
        cs += [f'A{n}_{r}' for n in NS]
    return cs


def stage_runall(a):
    conds = a.conds.split(',') if a.conds else default_conds()
    path = os.path.join(a.out, 'results.json')
    res = load(a.out, 'results.json') if os.path.exists(path) else {}
    fr = {b: frames_of(b) for b in BURSTS}
    # N = 0 must equal plain Nano
    for b in BURSTS:
        if a.skip_check:
            break
        p, q = run(fr[b], BURSTS[b][4], ('nano',)), run(fr[b], BURSTS[b][4], ('A', 0, 'reseed', False))
        same = [x[:2] for x in p['rows']] == [x[:2] for x in q['rows']]
        print(f'N=0 equals nano on {b}: {same}', flush=True)
    for cn in conds:
        c = parse_cond(cn)
        res[cn] = {b: run(fr[b], BURSTS[b][4], c) for b in BURSTS}
        calls = sum(r['ncalls'] for r in res[cn].values())
        nfr = sum(len(r['rows']) for r in res[cn].values())
        print(f'{cn}: detector calls {calls} over {nfr} frames', flush=True)
        with open(path, 'w') as f:
            json.dump(res, f)


def stage_report(a):
    res, refs = load(a.out, 'results.json'), load(a.out, 'refs.json')
    sc = {c: score_cond(res, refs, c) for c in res}
    gs = groups()
    nfr = {b: len(refs[b]) for b in BURSTS}
    print(
        'Scored frames per burst (reference present, seed excluded):',
        {b: int(sc['nano'][b]['sc'].sum()) for b in BURSTS},
    )
    for c in res:
        print(f'\n== {c}')
        ncl = sum(r['ncalls'] for r in res[c].values())
        nfm = sum(nfr.values())
        print(
            f'  detector calls {ncl} over {nfm} frames = {ncl / nfm:.3f} per frame (seed-phase calls {sum(r["seed_calls"] for r in res[c].values())})'
        )
        # non-anchor mask = no detector call on that frame in this condition
        na = {b: ~sc[c][b]['ran'] for b in BURSTS}
        for g, bs in gs.items():
            h, n, mi = pooled(sc[c], bs)
            h2, n2, mi2 = pooled(sc[c], bs, na)
            hn, nn_, min_ = pooled(sc['nano'], bs, na)
            hc, nc_, minc = pooled(sc['combined'], bs, na)
            line = f'  {g}: all {h}/{n} = {h / max(n, 1):.3f} (iou {mi:.3f}); non-anchor {h2}/{n2} = {h2 / max(n2, 1):.3f} (iou {mi2:.3f})'
            line += f'; nano on same {hn}/{nn_} = {hn / max(nn_, 1):.3f}; combined on same {hc}/{nc_} = {hc / max(nc_, 1):.3f}'
            print(line)
        if c in ('combined',):
            continue
        for g, bs in gs.items():
            if c != 'nano':
                print(f'  {g} diff vs combined, all frames: {fmt_d(diff_row(sc[c], sc["combined"], bs))}')
                print(f'  {g} diff vs combined, non-anchor frames: {fmt_d(diff_row(sc[c], sc["combined"], bs, na))}')
                print(f'  {g} diff vs nano, all frames: {fmt_d(diff_row(sc[c], sc["nano"], bs))}')
                print(f'  {g} diff vs nano, non-anchor frames: {fmt_d(diff_row(sc[c], sc["nano"], bs, na))}')
            else:
                print(f'  {g} diff vs combined, all frames: {fmt_d(diff_row(sc[c], sc["combined"], bs))}')
        print('  per burst (hits/scored all; hits/scored non-anchor):')
        for b in BURSTS:
            h, n, mi = pooled(sc[c], [b])
            h2, n2, _ = pooled(sc[c], [b], na)
            print(f'    {b}: {h}/{n} (iou {mi:.2f}); {h2}/{n2}')


def pass_ms(fr, c):
    """ms per frame of one pass over all bursts (tracker wall time) and the detector calls"""
    wall = frames = calls = 0
    for b in BURSTS:
        r = run(fr[b], BURSTS[b][4], c)
        wall += r['wall']
        frames += len(r['rows'])
        calls += r['ncalls']
    return wall / frames, calls


def wait_quiet(log):
    for k in range(21):
        la = os.getloadavg()[0]
        if la <= 2.0:
            return la
        if k == 20:
            log.append(f'load stayed above 2 for 10 minutes (last {la:.2f}); ran anyway')
            return la
        time.sleep(30)


def stage_time(a):
    conds = a.conds.split(',')
    fr = {b: frames_of(b) for b in BURSTS}
    out = {}
    log = []
    from field import nanotrack, subject

    info = dict(
        nano_threads=nanotrack.THREADS,
        det_ort_threads=subject.default_ort_threads(),
        det_backend=os.environ.get('MAGPIE_DET_BACKEND') or 'auto',
        cpus=os.cpu_count(),
    )
    print(info)
    for cn in conds:
        c = parse_cond(cn)
        load0 = wait_quiet(log)
        pass_ms(fr, c)  # warm-up, discarded
        t, loads = [], []
        for _ in range(3):
            loads.append(wait_quiet(log))
            ms, calls = pass_ms(fr, c)
            t.append(ms)
        out[cn] = dict(ms=float(np.median(t)), passes=t, load=loads, load_before_warmup=load0, calls=calls)
        print(
            f'{cn}: median {np.median(t):.1f} ms/frame, passes {[round(x, 1) for x in t]}, load {[round(x, 2) for x in loads]}, calls {calls}',
            flush=True,
        )
    out['_info'] = dict(
        info, log=log, tool='time.perf_counter around track.track, frames pre-read, median of 3 after 1 warm-up'
    )
    with open(os.path.join(a.out, f'timing_{a.tag}.json'), 'w') as f:
        json.dump(out, f, indent=1)


class _Prox:
    """an onnxruntime session whose run() is timed"""

    def __init__(self, s, acc, key):
        self.s, self.acc, self.key = s, acc, key

    def run(self, *x, **k):
        t0 = time.perf_counter()
        r = self.s.run(*x, **k)
        self.acc[self.key] = self.acc.get(self.key, 0.0) + 1e3 * (time.perf_counter() - t0)
        self.acc[self.key + '_n'] = self.acc.get(self.key + '_n', 0) + 1
        return r

    def __getattr__(self, k):
        return getattr(self.s, k)


def stage_profile(a):
    from field import nanotrack

    fr = {b: frames_of(b) for b in BURSTS}
    acc = {}
    init0 = nanotrack.Nano.__init__

    def init(self):
        init0(self)
        self.bb, self.hd = _Prox(self.bb, acc, 'backbone'), _Prox(self.hd, acc, 'head')

    nanotrack.Nano.__init__ = init
    out = {}
    for cn in a.conds.split(','):
        c = parse_cond(cn)
        for b in BURSTS:  # warm-up
            run(fr[b], BURSTS[b][4], c)
        acc.clear()
        tot = dict(frames=0, wall=0.0, ncalls=0, tdet=0.0, decode=0.0, model=0.0, post=0.0, ncc=0.0)
        for b in BURSTS:
            r = run(fr[b], BURSTS[b][4], c)
            tot['frames'] += len(r['rows'])
            tot['wall'] += r['wall']
            tot['ncalls'] += r['ncalls']
            tot['tdet'] += r['tdet']
            for k in ('decode', 'model', 'post', 'ncc'):
                tot[k] += r['ms'].get(k, 0.0)
        out[cn] = dict(tot, **{k: v for k, v in acc.items()})
        n = tot['frames']
        print(
            f'{cn}: per frame wall {tot["wall"] / n:.1f} ms; crop decode {tot["decode"] / n:.1f}; backbone '
            f'{acc.get("backbone", 0) / n:.1f} ({acc.get("backbone_n", 0)} runs); head {acc.get("head", 0) / n:.1f}; post {tot["post"] / n:.1f}; '
            f'ncc {tot["ncc"] / n:.1f}; detector {tot["tdet"] / n:.1f} ({tot["ncalls"]} calls, '
            f'{tot["tdet"] / max(tot["ncalls"], 1):.1f} ms per call)',
            flush=True,
        )
    with open(os.path.join(a.out, 'profile.json'), 'w') as f:
        json.dump(out, f, indent=1)


def stage_mask(a):
    from field import subject

    res = load(a.out, 'results.json')
    refs = load(a.out, 'refs.json')
    fr = {b: frames_of(b) for b in BURSTS}
    for cn in a.conds.split(','):
        cnt = dict(mask=0, ellipse=0)
        cnt_na = dict(mask=0, ellipse=0)
        for b in BURSTS:
            for i, (box, how, calls, anc) in enumerate(res[cn][b]['rows']):
                if box is None:
                    continue
                jpg, W, H = fr[b][i]
                seg = subject.segment_box(jpg, tuple(box), W, H, None)
                k = 'mask' if seg is not None and seg.get('mask') is not None else 'ellipse'
                cnt[k] += 1
                if calls == 0:
                    cnt_na[k] += 1
        print(f'{cn}: all boxed frames {cnt}; frames without a tracker detector call {cnt_na}', flush=True)


def stage_overlay(a):
    from PIL import Image

    from field import tjdec

    res = load(a.out, 'results.json')
    refs = load(a.out, 'refs.json')
    cc = a.conds.split(',')  # three condition names
    cols = [(255, 160, 0), (255, 40, 200), (0, 220, 255)]
    labs = ['Detector Tracker', 'Nano', cc[2]]
    want = {'pan142': (3, 4), 'pan329': (14, 15, 16, 17), 'pan687': (3, 12)}  # frame offsets from the burst start
    for b, offs in want.items():
        for o in offs:
            jpg, W, H, _ = T.read_jpeg(path_of(b, o))
            ims = []
            for k, cn in enumerate((cc[0], cc[1], cc[2])):
                im = Image.fromarray(tjdec.decode(jpg, None, scale=8, gray=False))
                bx = res[cn][b]['rows'][o][0]
                T.draw(im, [(bx, cols[k], labs[k]), (refs[b][o], (255, 255, 255), 'ref')], 8, 2)
                ims.append(im)
            w, h = ims[0].size
            sheet = Image.new('RGB', (w * 3, h))
            for k, im in enumerate(ims):
                sheet.paste(im, (k * w, 0))
            name = f'overlay_{b}_R52_{BURSTS[b][2] + o:04d}.png'
            sheet.save(os.path.join(a.out, name))
            print(name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=('dets', 'chain', 'runall', 'report', 'time', 'profile', 'mask', 'overlay'))
    ap.add_argument('--out', required=True, help='scratch folder')
    ap.add_argument('--conds', default='', help='comma list: combined, nano, A<N>_<rule>[_trig]')
    ap.add_argument('--tag', default='default')
    ap.add_argument('--skip-check', action='store_true')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    globals()['stage_' + a.stage](a)


if __name__ == '__main__':
    main()
