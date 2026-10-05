# SPDX-License-Identifier: GPL-3.0-or-later
"""Stabilised burst views (RESEARCH, THROWAWAY; not imported by the runtime). User request: "create a pan stabilized
view using H3? Cancel out the pan and output every image from the burst more or less stabilized". Method and notes:
notes/2026-10-06-stab-view.md.

Per burst (the eight labelled bursts of the point-label session, target 1 = the first dot, seeded at its first visible
user click) it writes, under --out/<burst>/:
  bg/    background-stabilised JPEGs: every frame warped onto frame 0's coordinates by the cumulative inverse background
         motion (KLT RANSAC affine of the round 3 cache, Pan Diff translation where the affine is missing, has too few
         inliers or is implausible, see AFF_DEV); the window is a fixed world rectangle centred on the median frame centre. The camera pan disappears, the
         subject moves across a still background. Blue ring = H3 dot, green ring = the user's click.
  subj/  subject-stabilised JPEGs: a fixed CROP_W x CROP_H window of the full-resolution frame centred on the H3 dot
         (round 3 config H3_r4_b4_n3_s32, carried forward and backward from the seed). The subject stays still, the
         background slides. Red border = probably lost (H3 and the M2_r4 KLT carry disagree by more than DIS_PCT of the
         image width); grey banner = the user marked the target occluded in this frame.
  pair/  H3-centred window (left) beside the user-click-centred window (right, ground-truth reference, only where the
         user clicked): the tracker's error is the offset between the two views.
  <mode>_8fps.mp4, <mode>_3fps.mp4 and contact_<mode>.jpg; and --out/<burst>.html (flipbook) and --out/index.html.

Stages: python analysis-scripts/track/stab_view.py calib|run --labels CSV --root R --aff A --bursts B --out O
(calib: pick DIS_PCT from the round 3 results, read only). Inputs are the round 1 / 2 frame cache (--root, with
cache/<burst>/), the round 3 affine cache (--aff, with cache3/<burst>/klt_aff.npz) and the burst folders (read only).
Environment: MAGPIE_SHARPLIB. Raws, labels and the caches are read only; every output goes under --out.
"""

import argparse
import io
import json
import os
import pickle
import shutil
import subprocess
import sys
import time
from multiprocessing import Pool

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import point_eval as pe  # noqa: E402
import point_eval3 as p3  # noqa: E402

from field import cr3  # noqa: E402

H3_NAME = 'H3_r4_b4_n3_s32'  # the round 3 best single-click carry
M2_NAME = 'M2_r4'  # the independent KLT carry the lost flag compares H3 with
TARGET = 1  # the target carried and shown in every burst
DIS_PCT = 2.0  # H3 vs M2_r4 distance, % of the image width, above which a frame is flagged lost (see the calib stage)
AFF_DEV = 0.02  # a background affine whose linear part differs from identity by more than this uses the translation
CROP_W, CROP_H = 1600, 1200  # full-resolution crop of the subject-stabilised view
PAIR_W, PAIR_H = 1200, 900  # each half of the pair view (the crop at 0.75)
BG_MAX_W = 2400  # widest background-stabilised output, px
WIN_MAX = 2.0  # the world window is at most this many frame sizes wide / high
JPEG_Q = 88
FPS = (8, 3)
CONTACT = 8  # frames in a contact sheet
MODES = ('bg', 'subj', 'pair')
MODE_TITLE = {
    'bg': 'Background-stabilised (camera pan removed)',
    'subj': 'Subject-stabilised (H3 dot centred)',
    'pair': 'H3 centred (left) beside the user click centred (right)',
}
BG_FILL = (24, 24, 24)

# ---- tracking ------------------------------------------------------------------------------------------------


def world_maps(ctx):
    """-> (F (n, 3, 3) frame 0 -> frame k maps, share of steps that used the affine): the cumulative background motion in
    full px, a step falling back to the Pan Diff translation when the affine is not ok or its linear part is off the
    identity by more than AFF_DEV"""
    F = np.zeros((ctx.n, 3, 3))
    F[0] = np.eye(3)
    used = 0
    for j in range(ctx.n - 1):
        A = ctx.A[j]
        if ctx.aff_ok[j] and np.abs(A[:, :2] - np.eye(2)).max() <= AFF_DEV:
            M = np.vstack([A, [0, 0, 1]])
            used += 1
        else:
            M = np.eye(3)
            M[:2, 2] = ctx.pan[j + 1]
        F[j + 1] = M @ F[j]
    return F, used / max(1, ctx.n - 1)


def carry_both(ctx, name, k0, p0):
    """-> (n, 2) points of method `name` seeded at frame k0 with p0: forward to the end, backward to frame 0"""
    P = np.full((ctx.n, 2), np.nan)
    fw = p3.carry3(ctx, name, k0, p0, 1)[0]
    P[k0 : k0 + len(fw)] = fw
    if k0 > 0:
        bw = p3.carry3(ctx, name, k0, p0, -1)[0]
        P[k0 - len(bw) + 1 : k0 + 1] = bw[::-1]
    return P


def track_burst(a, burst):
    """-> dict of one burst's tracks: seed frame and point, H3 and M2 points (n, 2), disagreement and click error in % of
    the width, lost flag, click centres, occluded flag, world maps F, window (ox, oy, wc, hc, s), paths"""
    ctx = p3.Ctx3(a.root, a.aff, burst)
    tg = p3.load_targets(a.labels, {burst: ctx.n})[(burst, TARGET)]
    k0 = int(tg.f[tg.vis][0])
    p0 = tg.c[tg.at(k0)].copy()
    P3 = carry_both(ctx, H3_NAME, k0, p0)
    P2 = carry_both(ctx, M2_NAME, k0, p0)
    n, w = ctx.n, ctx.w
    dis = np.hypot(*(P3 - P2).T) * 100.0 / w
    click = np.full((n, 2), np.nan)
    occl = np.zeros(n, bool)
    for f, v, c in zip(tg.f, tg.vis, tg.c):
        if v:
            click[f] = c
        else:
            occl[f] = True
    err = np.hypot(*(P3 - click).T) * 100.0 / w
    F, aff_share = world_maps(ctx)
    Fi = np.linalg.inv(F)
    wp = np.array([(Fi[k, :2, :2] @ P3[k] + Fi[k, :2, 2]) for k in range(n)])  # H3 dot in frame 0 coordinates
    corners = np.array([[0, 0], [w, 0], [w, ctx.h], [0, ctx.h]], float)
    allc = np.concatenate([(Fi[k, :2, :2] @ corners.T).T + Fi[k, :2, 2] for k in range(n)])
    lo, hi = allc.min(0), allc.max(0)
    wc, hc = min(hi[0] - lo[0], WIN_MAX * w), min(hi[1] - lo[1], WIN_MAX * ctx.h)
    cen = np.median([(Fi[k, :2, :2] @ [w / 2, ctx.h / 2] + Fi[k, :2, 2]) for k in range(n)], 0)  # median frame centre
    ox = float(np.clip(cen[0] - wc / 2, lo[0], hi[0] - wc))
    oy = float(np.clip(cen[1] - hc / 2, lo[1], hi[1] - hc))
    s = min(0.5, BG_MAX_W / wc)
    paths = pe.burst_paths(a.bursts, burst)
    return dict(
        burst=burst, n=n, w=w, h=ctx.h, k0=k0, p0=p0, h3=P3, m2=P2, dis=dis, err=err, lost=dis > DIS_PCT, click=click,
        occl=occl, F=F, aff_share=aff_share, win=(ox, oy, wc, hc, s), paths=paths, wp=wp,
    )  # fmt: skip


# ---- rendering -----------------------------------------------------------------------------------------------

_FONTS = {}
_TRK = {}


def font(sz):
    if sz not in _FONTS:
        _FONTS[sz] = ImageFont.load_default(size=sz)
    return _FONTS[sz]


def bar(img, text, sz):
    """draw a dark label strip with `text` along the top of img"""
    d = ImageDraw.Draw(img, 'RGBA')
    d.rectangle([0, 0, img.width, int(sz * 1.5)], fill=(0, 0, 0, 170))
    d.text((int(sz * 0.4), int(sz * 0.2)), text, fill=(255, 255, 255), font=font(sz))


def border(img, col, wid):
    d = ImageDraw.Draw(img)
    for i in range(wid):
        d.rectangle([i, i, img.width - 1 - i, img.height - 1 - i], outline=col)


def ring(img, xy, r, col, wid=3):
    d = ImageDraw.Draw(img)
    d.ellipse([xy[0] - r, xy[1] - r, xy[0] + r, xy[1] + r], outline=col, width=wid)


def banner(img, text, sz, col=(110, 110, 110)):
    d = ImageDraw.Draw(img, 'RGBA')
    d.rectangle([0, img.height - int(sz * 1.6), img.width, img.height], fill=col + (220,))
    d.text((int(sz * 0.4), img.height - int(sz * 1.35)), text, fill=(255, 255, 255), font=font(sz))


def info_text(t, k):
    s = f'{os.path.basename(t["paths"][k])[:-4]}  frame {k}/{t["n"] - 1}'
    if k == t['k0']:
        s += '  SEED'
    elif k < t['k0']:
        s += '  (backward from seed)'
    s += f'  H3-M2 {t["dis"][k]:.1f}%'
    if np.isfinite(t['err'][k]):
        s += f'  click err {t["err"][k]:.1f}%'
    if t['lost'][k]:
        s += '  LOST?'
    return s


def crop_at(img, c, cw, ch):
    """-> the cw x ch window of img centred on c (rounded to a pixel), black outside the image"""
    x0, y0 = int(round(c[0] - cw / 2)), int(round(c[1] - ch / 2))
    return img.crop((x0, y0, x0 + cw, y0 + ch))


def render_bg(img, t, k):
    ox, oy, wc, hc, s = t['win']
    W, H = int(wc * s) // 2 * 2, int(hc * s) // 2 * 2
    r = 2 ** int(np.floor(np.log2(1 / s)))  # PIL reduce factor (box filter) before the warp
    small = img.reduce(r)
    F = t['F'][k]
    L = F[:2, :2] / (s * r)
    c = (F[:2, :2] @ np.array([ox, oy]) + F[:2, 2]) / r
    out = small.transform(
        (W, H), Image.AFFINE, (L[0, 0], L[0, 1], c[0], L[1, 0], L[1, 1], c[1]), Image.BICUBIC, fillcolor=BG_FILL
    )
    Fi = np.linalg.inv(t['F'][k])
    for p, col in ((t['h3'][k], (60, 140, 255)), (t['click'][k], (60, 230, 90))):
        if np.isfinite(p[0]):
            q = Fi[:2, :2] @ p + Fi[:2, 2]
            ring(out, ((q[0] - ox) * s, (q[1] - oy) * s), max(10, W // 160), col)
    sz = max(14, W // 90)
    bar(out, info_text(t, k), sz)
    if t['lost'][k]:
        border(out, (230, 30, 30), max(4, W // 300))
    return out


def render_subj(img, t, k, cw=CROP_W, ch=CROP_H, centre=None, tag=None):
    """-> the crop centred on the H3 dot (or `centre`) with its marks; `tag` = text for the strip instead of info"""
    c = t['h3'][k] if centre is None else centre
    out = crop_at(img, c, cw, ch)
    if centre is None:
        ring(out, (cw / 2, ch / 2), max(10, cw // 60), (60, 140, 255))
    sz = max(14, cw // 55)
    bar(out, tag or info_text(t, k), sz)
    return out


def render_pair(img, t, k):
    sc = PAIR_W / CROP_W
    left = render_subj(img, t, k).resize((PAIR_W, PAIR_H), Image.LANCZOS)
    if t['lost'][k]:
        border(left, (230, 30, 30), 8)
    ck = t['click'][k]
    if np.isfinite(ck[0]):
        right = crop_at(img, ck, CROP_W, CROP_H).resize((PAIR_W, PAIR_H), Image.LANCZOS)
        ring(right, (PAIR_W / 2, PAIR_H / 2), 18, (60, 230, 90))
        bar(right, 'user click centred (reference)', max(14, PAIR_W // 55))
        # the H3 dot as seen in the click-centred window: the tracker error made visible
        q = (t['h3'][k] - ck) * sc + np.array([PAIR_W / 2, PAIR_H / 2])
        if 0 <= q[0] < PAIR_W and 0 <= q[1] < PAIR_H:
            ring(right, q, 18, (60, 140, 255))
    else:
        right = Image.new('RGB', (PAIR_W, PAIR_H), (70, 70, 70))
        bar(right, 'user click centred (reference)', max(14, PAIR_W // 55))
        msg = 'user: occluded' if t['occl'][k] else 'no user click in this frame'
        ImageDraw.Draw(right).text((PAIR_W // 2 - 200, PAIR_H // 2), msg, fill=(230, 230, 230), font=font(40))
    if t['occl'][k]:
        banner(left, 'user: target occluded in this frame', 26)
    out = Image.new('RGB', (2 * PAIR_W, PAIR_H))
    out.paste(left, (0, 0))
    out.paste(right, (PAIR_W, 0))
    return out


def worker(task):
    """render the three views of one frame -> (burst, k, seconds per stage)"""
    a, burst, k = task
    if burst not in _TRK:
        with open(os.path.join(a.out, burst, 'track.pkl'), 'rb') as f:
            _TRK[burst] = pickle.load(f)
    t = _TRK[burst]
    tm = {}
    t0 = time.perf_counter()
    img = Image.open(io.BytesIO(cr3.read_cr3(t['paths'][k])[1])).convert('RGB')
    tm['decode'] = time.perf_counter() - t0
    for mode, fn in (('bg', render_bg), ('subj', render_subj), ('pair', render_pair)):
        t0 = time.perf_counter()
        out = fn(img, t, k)
        t1 = time.perf_counter()
        out.save(os.path.join(a.out, burst, mode, f'{k:03d}.jpg'), quality=JPEG_Q)
        tm[mode], tm['save_' + mode] = t1 - t0, time.perf_counter() - t1
    return burst, k, tm


# ---- outputs: contact sheets, MP4, flipbook ------------------------------------------------------------------


def contact_sheet(dst, files, cols=4, tw=640):
    ims = [Image.open(f) for f in files]
    th = int(tw * ims[0].height / ims[0].width)
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new('RGB', (cols * tw, rows * th), (0, 0, 0))
    for i, im in enumerate(ims):
        sheet.paste(im.resize((tw, th), Image.LANCZOS), ((i % cols) * tw, (i // cols) * th))
    sheet.save(dst, quality=85)


def make_mp4(d, mode, fps):
    dst = os.path.join(d, f'{mode}_{fps}fps.mp4')
    cmd = [
        'ffmpeg', '-y', '-loglevel', 'error', '-framerate', str(fps), '-i', os.path.join(d, mode, '%03d.jpg'),
        '-vf', 'scale=trunc(iw/2)*2:trunc(ih/2)*2', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '20', dst,
    ]  # fmt: skip
    subprocess.run(cmd, check=True)


FLIP = """<!doctype html><html><head><meta charset="utf-8"><title>%(b)s stabilised</title>
<style>body{background:#111;color:#ddd;font:14px sans-serif;margin:8px}img{max-width:100%%;max-height:82vh;display:block;margin:6px auto}
button{margin-right:4px}.on{background:#468;color:#fff}#cap{font-family:monospace;margin:4px 0}a{color:#9bf}</style></head><body>
<div><a href="index.html">index</a> &nbsp; <b>%(b)s</b> &nbsp;
<button id="m_bg">1 background</button><button id="m_subj">2 subject</button><button id="m_pair">3 pair</button>
<button id="play">space play</button> speed <select id="fps"><option>3</option><option selected>8</option></select> fps &nbsp;
<small>left/right = step, space = play/pause, 1 2 3 = mode, home/end</small></div>
<div id="title"></div><div id="cap"></div><img id="im">
<script>
var B = "%(b)s", N = %(n)d, T = %(title)s, M = %(meta)s, mode = "bg", k = %(k0)d, timer = null;
var pre = {};
function src(m, i){ return B + "/" + m + "/" + ("00" + i).slice(-3) + ".jpg"; }
function show(){
  document.getElementById("im").src = src(mode, k);
  document.getElementById("title").textContent = T[mode];
  var m = M[k], s = "frame " + k + "/" + (N - 1) + "  H3-M2 " + m.dis.toFixed(1) + "%%";
  if (m.err !== null) s += "  click err " + m.err.toFixed(1) + "%%";
  if (m.lost) s += "  LOST?";
  if (m.occl) s += "  user: occluded";
  document.getElementById("cap").textContent = s;
  ["bg", "subj", "pair"].forEach(function(x){ document.getElementById("m_" + x).className = x == mode ? "on" : ""; });
}
function setMode(m){ mode = m; show(); }
function step(d){ k = (k + d + N) %% N; show(); }
function play(){
  if (timer){ clearInterval(timer); timer = null; return; }
  timer = setInterval(function(){ step(1); }, 1000 / +document.getElementById("fps").value);
}
document.getElementById("fps").onchange = function(){ if (timer){ play(); play(); } };
document.getElementById("play").onclick = play;
["bg", "subj", "pair"].forEach(function(x){ document.getElementById("m_" + x).onclick = function(){ setMode(x); }; });
document.onkeydown = function(e){
  if (e.key == "ArrowRight") step(1); else if (e.key == "ArrowLeft") step(-1);
  else if (e.key == " "){ play(); e.preventDefault(); }
  else if (e.key == "1") setMode("bg"); else if (e.key == "2") setMode("subj"); else if (e.key == "3") setMode("pair");
  else if (e.key == "Home"){ k = 0; show(); } else if (e.key == "End"){ k = N - 1; show(); }
};
["bg", "subj", "pair"].forEach(function(m){ for (var i = 0; i < N; i++){ var p = new Image(); p.src = src(m, i); pre[m + i] = p; } });
show();
</script></body></html>
"""


def write_flip(a, t):
    meta = [
        dict(
            dis=round(float(t['dis'][k]), 2),
            err=round(float(t['err'][k]), 2) if np.isfinite(t['err'][k]) else None,
            lost=bool(t['lost'][k]),
            occl=bool(t['occl'][k]),
        )
        for k in range(t['n'])
    ]
    with open(os.path.join(a.out, t['burst'] + '.html'), 'w') as f:
        f.write(FLIP % dict(b=t['burst'], n=t['n'], title=json.dumps(MODE_TITLE), meta=json.dumps(meta), k0=t['k0']))


def write_index(a, ts, tim):
    rows = []
    for t in ts:
        b = t['burst']
        e = t['err'][np.isfinite(t['err'])]
        stat = (
            f'{t["n"]} frames, seed frame {t["k0"]}, affine steps {t["aff_share"] * 100:.0f} %, '
            f'flagged lost {t["lost"].sum()}/{t["n"]}, click error median {np.median(e):.1f} % (n={len(e)}) of width'
        )
        links = ' '.join(f'<a href="{b}/{m}_{r}fps.mp4">{m} {r}fps mp4</a>' for m in MODES for r in FPS)
        thumbs = ' '.join(
            f'<a href="{b}/contact_{m}.jpg"><img src="{b}/contact_{m}.jpg" height="150"></a>' for m in MODES
        )
        rows.append(
            f'<div class="b"><h3><a href="{b}.html">{b}</a></h3><div>{stat}</div><div>{links}</div><div>{thumbs}</div></div>'
        )
    html = (
        '<!doctype html><html><head><meta charset="utf-8"><title>stabilised bursts</title><style>'
        'body{background:#111;color:#ddd;font:14px sans-serif;margin:12px}a{color:#9bf}.b{margin:14px 0;border-top:1px solid #333}'
        '</style></head><body><h2>Pan-stabilised views of the labelled bursts (research spike)</h2>'
        '<p>Open a burst for the flipbook (modes: background-stabilised, subject-stabilised on H3, pair with the user click). '
        'Blue = H3, green = user click, red border = H3 and the KLT carry disagree (probably lost), grey = user marked occluded.</p>'
        + ''.join(rows)
        + f'<p><small>{tim}</small></p></body></html>'
    )
    with open(os.path.join(a.out, 'index.html'), 'w') as f:
        f.write(html)


# ---- stages --------------------------------------------------------------------------------------------------


def calib(a):
    """print the H3 vs M2_r4 disagreement (% width) against the H3 error on the visible truth rows of the round 3 long
    runs (results3.pkl, read only): the threshold at 80 % recall of the lost rows (error >= 3 % width) and its false alarms"""
    with open(os.path.join(a.aff, 'results3.pkl'), 'rb') as f:
        recs = pickle.load(f)
    d, e = [], []
    for r in recs:
        P3, P2 = r['m'][H3_NAME][0], r['m'][M2_NAME][0]
        m = r['vis'] & np.isfinite(r['truth'][:, 0])
        d.append((np.hypot(*(P3 - P2).T) * 100.0 / r['w'])[m])
        e.append((np.hypot(*(P3 - r['truth']).T) * 100.0 / r['w'])[m])
    d, e = np.concatenate(d), np.concatenate(e)
    lost = e >= p3.LOST_AT
    print(f'rows {len(d)}, lost (err >= {p3.LOST_AT} %) {lost.sum()}')
    for thr in (0.5, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0):
        fl = d > thr
        print(
            f'  flag disagreement > {thr:g} %: recall {fl[lost].mean() * 100:.1f} %, false alarm {fl[~lost].mean() * 100:.1f} %, flagged {fl.mean() * 100:.1f} %'
        )


def run(a):
    os.makedirs(a.out, exist_ok=True)
    snap = os.path.join(a.out, 'points.snapshot.csv')
    shutil.copyfile(a.labels_src, snap)  # a copy of the label file; every read below uses it
    a.labels = snap
    bursts = sorted(os.listdir(os.path.join(a.root, 'cache')))
    if a.only:
        bursts = [b for b in bursts if b in a.only.split(',')]
    ts, tasks = [], []
    t0 = time.perf_counter()
    for b in bursts:
        t = track_burst(a, b)
        ts.append(t)
        for m in MODES:
            os.makedirs(os.path.join(a.out, b, m), exist_ok=True)
        with open(os.path.join(a.out, b, 'track.pkl'), 'wb') as f:
            pickle.dump(t, f)
        tasks += [(a, b, k) for k in range(t['n'])]
        print(
            f'{b}: n {t["n"]} seed {t["k0"]} affine steps {t["aff_share"] * 100:.0f} % lost {t["lost"].sum()} win {[round(float(v)) for v in t["win"][:4]]}',
            flush=True,
        )
    t_track = time.perf_counter() - t0
    t0 = time.perf_counter()
    with Pool(a.jobs) as pool:
        res = pool.map(worker, tasks, chunksize=2)
    t_render = time.perf_counter() - t0
    keys = list(res[0][2])
    mean = {k: np.mean([r[2][k] for r in res]) * 1000 for k in keys}
    t0 = time.perf_counter()
    for t in ts:
        d = os.path.join(a.out, t['burst'])
        for m in MODES:
            idx = np.linspace(0, t['n'] - 1, CONTACT).round().astype(int)
            contact_sheet(
                os.path.join(d, f'contact_{m}.jpg'),
                [os.path.join(d, m, f'{k:03d}.jpg') for k in idx],
                4 if m != 'pair' else 2,
                640 if m != 'pair' else 960,
            )
            for r in FPS:
                make_mp4(d, m, r)
        write_flip(a, t)
    t_out = time.perf_counter() - t0
    frames = len(tasks)
    tim = (
        f'{frames} frames; tracking {t_track:.1f} s total ({t_track / frames * 1000:.0f} ms per frame, both directions, H3 and M2); '
        f'render {t_render:.0f} s on {a.jobs} processes ({t_render / frames * 1000:.0f} ms per frame wall); '
        'mean ms per frame per stage (time.perf_counter): '
        + ', '.join(f'{k} {v:.0f}' for k, v in mean.items())
        + f'; contact sheets, mp4 and flipbooks {t_out:.0f} s'
    )
    write_index(a, ts, tim)
    with open(os.path.join(a.out, 'timing.txt'), 'w') as f:
        f.write(tim + '\n')
    print(tim)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('stage', choices=['calib', 'run'])
    ap.add_argument('--labels', required=True, help='points.csv of the label session (read only; copied under --out)')
    ap.add_argument('--root', required=True, help='round 1 / 2 scratch folder with cache/ (read only)')
    ap.add_argument('--aff', required=True, help='round 3 scratch folder with cache3/ and results3.pkl (read only)')
    ap.add_argument('--bursts', required=True, help='folder of the burst folders (read only)')
    ap.add_argument('--out', required=True, help='output folder (scratch)')
    ap.add_argument('--only', help='comma list of bursts')
    ap.add_argument('--jobs', type=int, default=8, help='render processes')
    a = ap.parse_args()
    a.labels_src = a.labels
    if a.stage == 'calib':
        calib(a)
    else:
        run(a)


if __name__ == '__main__':
    main()
