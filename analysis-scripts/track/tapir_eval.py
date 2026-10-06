# SPDX-License-Identifier: GPL-3.0-or-later
"""TAPIR / BootsTAPIR point-tracker spike (RESEARCH, THROWAWAY; not imported by the runtime). Protocol, tables, licences and
caveats: notes/2026-10-06-tapir-spike.md. Evaluates DeepMind tapnet (github.com/google-deepmind/tapnet, PyTorch port) as a
single-click tracker on the round-3 protocol of point_eval3.py (one click at the first visible label, long run forward,
truth = src user + prop_ok, hit@1 / hit@3 % of the width, survival, recovery, lost score, paired against H3).

Heavy dependencies (torch, tapnet, onnx, onnxruntime) are imported only inside the stages that need them, from the spike's
own venv; the runtime never imports this file. Stages (python analysis-scripts/track/tapir_eval.py STAGE ...):
  prep    decode every burst's frames to RGB at half size (npy under --out/frames)
  run     TAPIR runs: models x inputs x targets -> --out/runs.pkl  (inputs: W = whole frame downscaled, C = crop window
          that follows the H3 prediction); --models boots,causal[,tapir]
  report  tables of the round-3 protocol with TAPIR columns beside H3 (needs the repo venv: imports point_eval3)
  strips  side-by-side strips (TAPIR, H3, user click)
Paths come from arguments or the environment variables TAPNET_DIR (tapnet checkout), TAPIR_CKPT (checkpoint folder).
Raws and labels are read only; bulk output goes to --out.
"""

import argparse
import json
import os
import pickle
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))

H3 = 'H3_r4_b4_n3_s32'  # the H3 config the brief names
WIN = 0.25  # input C: window side, share of the full width
CROP_PX = 256  # input C: model input side (px)
W_HW = (512, 768)  # input W: whole frame, (height, width) of the model input (frames are 3:2)
CKPT = dict(
    boots=('bootstapir_checkpoint_v2.pt', dict(pyramid_level=1)),
    causal=('causal_bootstapir_checkpoint.pt', dict(pyramid_level=1, use_casual_conv=True)),
    tapir=('tapir_checkpoint_panning.pt', dict(pyramid_level=0, extra_convs=False)),
)  # model name -> (checkpoint file, TAPIR kwargs)
MODEL_NAMES = ('boots', 'causal', 'tapir', 'tapnextpp')
NEXT_CKPT = 'tapnextpp_ckpt.pt'  # TAPNext++ (256 x 256, online, PyTorch)
INPUTS = ('W', 'C')


# ---- data -----------------------------------------------------------------------------------------------------


def burst_list(bursts_dir):
    return sorted(d for d in os.listdir(bursts_dir) if os.path.isdir(os.path.join(bursts_dir, d)))


def prep(a):
    """decode every frame of every burst (embedded JPEG, RGB, 1/2 size) -> OUT/frames/<burst>/rgb2.npy + meta.json"""
    from concurrent.futures import ThreadPoolExecutor

    from field import cr3, tjdec

    import point_eval as pe

    def dec(path):
        jpg = cr3.read_cr3(path)[1]
        w, h, _ = tjdec.header(jpg)
        return np.ascontiguousarray(tjdec.decode(jpg, None, 2, False)), int(w), int(h)

    for b in burst_list(a.bursts):
        d = os.path.join(a.out, 'frames', b)
        if os.path.exists(os.path.join(d, 'meta.json')) and not a.force:
            print(b, 'cached', flush=True)
            continue
        os.makedirs(d, exist_ok=True)
        paths = pe.burst_paths(a.bursts, b)
        t0 = time.perf_counter()
        with ThreadPoolExecutor(8) as ex:
            r = list(ex.map(dec, paths))
        np.save(os.path.join(d, 'rgb2.npy'), np.stack([x[0] for x in r]))
        json.dump(dict(n=len(r), w=r[0][1], h=r[0][2]), open(os.path.join(d, 'meta.json'), 'w'))
        print(f'{b}: {len(r)} frames {r[0][1]}x{r[0][2]} {time.perf_counter() - t0:.1f} s', flush=True)


# ---- the models ------------------------------------------------------------------------------------------------


def load_model(a, name):
    """-> the tapnet PyTorch TAPIR of model name (CPU, eval)"""
    import torch

    sys.path.insert(0, a.tapnet)
    if name == 'tapnextpp':
        from tapnet.tapnextpp.votsp2026.model import TAPNextPP

        return TAPNextPP.from_checkpoint(os.path.join(a.ckpt, NEXT_CKPT), device='cpu')
    from tapnet.torch import tapir_model

    f, kw = CKPT[name]
    m = tapir_model.TAPIR(**kw)
    m.load_state_dict(torch.load(os.path.join(a.ckpt, f), map_location='cpu'))
    return m.eval()


def vis_prob(occ, dist):
    """-> P(visible) of the TAPIR outputs (occlusion and expected-distance logits), as the tapnet demos"""
    s = lambda x: 1.0 / (1.0 + np.exp(-x))  # noqa: E731
    return (1 - s(occ)) * (1 - s(dist))


def track_offline(model, frames, q_yx):
    """-> (tracks (T, 2) x y in input px, occlusion logits (T,), distance logits (T,)) of an offline TAPIR on frames
    (T, H, W, 3) uint8, query = (y, x) at frame 0"""
    import torch

    with torch.no_grad():
        v = torch.from_numpy(frames).float() / 255 * 2 - 1
        q = torch.tensor([[0.0, q_yx[0], q_yx[1]]])
        o = model(v[None], q[None])
    return o['tracks'][0, 0].numpy(), o['occlusion'][0, 0].numpy(), o['expected_dist'][0, 0].numpy()


def track_online(model, frames, q_yx):
    """-> as track_offline, for the causal TAPIR run frame by frame (tapnet torch_causal_tapir_demo)"""
    import torch

    with torch.no_grad():
        v = torch.from_numpy(frames).float() / 255 * 2 - 1
        q = torch.tensor([[0.0, q_yx[0], q_yx[1]]])
        grids = model.get_feature_grids(v[None, 0:1], is_training=False)
        qf = model.get_query_features(v[None, 0:1], is_training=False, query_points=q[None], feature_grids=grids)
        state = model.construct_initial_causal_state(1, len(qf.resolutions) - 1)
        tr, oc, di = [], [], []
        for i in range(len(v)):
            fg = model.get_feature_grids(v[None, i : i + 1], is_training=False)
            t = model.estimate_trajectories(
                v.shape[-3:-1],
                is_training=False,
                feature_grids=fg,
                query_features=qf,
                query_points_in_video=None,
                query_chunk_size=64,
                causal_context=state,
                get_causal_context=True,
            )
            state = t['causal_context']
            tr.append(t['tracks'][-1][0, 0, 0].numpy())
            oc.append(t['occlusion'][-1][0, 0, 0].item())
            di.append(t['expected_dist'][-1][0, 0, 0].item())
    return np.array(tr), np.array(oc), np.array(di)


def track_next(model, frames, q_yx):
    """-> as track_offline, for TAPNext++ run frame by frame online (tapnet torch_tapnextpp_demo): frames (T, 256, 256, 3);
    the occlusion logit is minus the visibility logit and the distance logit is a constant large negative (no such head)"""
    import torch

    inner = model._model
    with torch.no_grad():
        v = torch.from_numpy(frames).float() / 255 * 2 - 1
        q = torch.tensor([[[0.0, q_yx[0], q_yx[1]]]], dtype=torch.float32)
        tr, _, vis, state = inner(video=v[None, 0:1], query_points=q)
        T, V = [tr.numpy().reshape(-1, 2)[0]], [vis.numpy().reshape(-1)[0]]
        for i in range(1, len(v)):
            tr, _, vis, state = inner(video=v[None, i : i + 1], state=state)
            T.append(tr.numpy().reshape(-1, 2)[0])
            V.append(vis.numpy().reshape(-1)[0])
    return np.array(T), -np.array(V), np.full(len(V), -30.0)


def resize(img, hw):
    """-> uint8 (h, w, 3) area-resampled copy of img (antialiased bilinear in torch)"""
    import torch
    import torch.nn.functional as F

    x = torch.from_numpy(np.ascontiguousarray(img)).permute(2, 0, 1)[None].float()
    y = F.interpolate(x, size=hw, mode='bilinear', antialias=True, align_corners=False)
    return y[0].permute(1, 2, 0).round().clamp(0, 255).byte().numpy()


def make_input(kind, rgb2, w_full, rec, k0):
    """-> (frames (T, H, W, 3) uint8 from frame k0 on, query (y, x) in input px, back (T, 3) = x0, y0, scale: full px =
    x0 + input px * scale) of input kind: 'W' the whole frame resized to W_HW, 'C' a window of WIN x width centred on the
    H3 prediction of each frame (rec['m'][H3]), resized to CROP_PX; the click is the seed (frame k0)"""
    n = len(rgb2)
    T = n - k0
    seed = rec['m'][H3][0][0]
    if kind == 'W':
        sc = w_full / W_HW[1]
        fr = np.stack([resize(rgb2[k0 + i], W_HW) for i in range(T)])
        back = np.tile([0.0, 0.0, sc], (T, 1))
        return fr, (seed[1] / sc, seed[0] / sc), back
    S = WIN * w_full  # window side, full px
    H2, W2 = rgb2.shape[1:3]
    hfull = H2 * w_full / W2
    P = rec['m'][H3][0]
    last = seed
    frames, back = [], []
    for i in range(T):
        p = P[i] if i < len(P) and np.isfinite(P[i][0]) else last
        last = p
        x0 = float(np.clip(p[0] - S / 2, 0, w_full - S))
        y0 = float(np.clip(p[1] - S / 2, 0, hfull - S))
        s2 = W2 / w_full
        xa, ya, sa = int(round(x0 * s2)), int(round(y0 * s2)), int(round(S * s2))
        frames.append(resize(rgb2[k0 + i][ya : ya + sa, xa : xa + sa], (CROP_PX, CROP_PX)))
        back.append((x0, y0, S / CROP_PX))
    back = np.array(back)
    q = ((seed[1] - back[0, 1]) / back[0, 2], (seed[0] - back[0, 0]) / back[0, 2])
    return np.stack(frames), q, back


def run_stage(a):
    """run every (model, input) on every target of the long-run records -> OUT/runs.pkl {(burst, target, model, input):
    dict(P (T, 2) full px, occ, dist, ms per frame)}"""
    import torch

    torch.set_num_threads(a.threads)
    recs = pickle.load(open(os.path.join(a.spikes3, 'results3.pkl'), 'rb'))
    path = os.path.join(a.out, 'runs.pkl')
    out = pickle.load(open(path, 'rb')) if os.path.exists(path) else {}
    for name in a.models.split(','):
        model = load_model(a, name)
        fn = dict(causal=track_online, tapnextpp=track_next).get(name, track_offline)
        for b in sorted({r['burst'] for r in recs}):
            if a.only and b not in a.only.split(','):
                continue
            meta = json.load(open(os.path.join(a.out, 'frames', b, 'meta.json')))
            rgb2 = np.load(os.path.join(a.out, 'frames', b, 'rgb2.npy'), mmap_mode='r')
            for rec in [r for r in recs if r['burst'] == b]:
                for kind in a.inputs.split(','):
                    key = (b, rec['target'], name, kind)
                    if key in out:
                        continue
                    fr, q, back = make_input(kind, rgb2, meta['w'], rec, rec['k0'])
                    t0 = time.perf_counter()
                    tr, oc, di = fn(model, fr, q)
                    ms = (time.perf_counter() - t0) * 1000 / len(fr)
                    P = back[:, :2] + tr * back[:, 2:3]
                    out[key] = dict(P=P, occ=oc, dist=di, ms=ms)
                    print(key, f'{len(fr)} frames {ms:.0f} ms/frame', flush=True)
                    pickle.dump(out, open(path, 'wb'))


# ---- the report -----------------------------------------------------------------------------------------------


def load_runs(a):
    """-> (recs of the long runs with the TAPIR columns added to rec['m'], column labels [H3[L], boots-W, ...], runs dict,
    [(model, input)]); targets without every column are left out so the rows stay paired"""
    recs = pickle.load(open(os.path.join(a.spikes3, 'results3.pkl'), 'rb'))
    runs = pickle.load(open(os.path.join(a.out, 'runs.pkl'), 'rb'))
    keys = sorted({(k[2], k[3]) for k in runs}, key=lambda k: (MODEL_NAMES.index(k[0]), INPUTS.index(k[1])))
    labels = ['H3[L]'] + [f'{m}-{i}' for m, i in keys]
    keep = []
    for rec in recs:
        if not all((rec['burst'], rec['target'], m, i) in runs for m, i in keys):
            continue
        n = len(rec['frames'])
        rec['m'] = dict(rec['m'])
        rec['m']['H3[L]'] = rec['m'][H3]
        for m, i in keys:
            P = runs[(rec['burst'], rec['target'], m, i)]['P']
            Q = np.full((n, 2), np.nan)
            Q[: min(n, len(P))] = P[:n]
            rec['m'][f'{m}-{i}'] = (Q,)
        keep.append(rec)
    return keep, labels, runs, keys


def occ_score(rec, runs, m, i):
    """-> (n,) lost score of a TAPIR run, 1 - P(visible), higher = more lost (NaN beyond the run)"""
    r = runs[(rec['burst'], rec['target'], m, i)]
    n = len(rec['frames'])
    s = np.full(n, np.nan)
    v = 1.0 - vis_prob(r['occ'], r['dist'])
    s[: min(n, len(v))] = v[:n]
    return s


def report(a):
    """tables of the round-3 protocol with the TAPIR columns beside H3 -> OUT/report.txt (repo venv)"""
    import point_eval2 as p2
    import point_eval3 as p3

    recs, labels, runs, keys = load_runs(a)
    tgs = p3.load_targets(a.labels, p3.burst_frames(a.root))
    R = p3.Rows(recs, labels, p3.box_diag(tgs))
    X = R.E
    L = [
        'TAPIR SPIKE REPORT. truth = user labels (human, src user + prop_ok); long run seeded at the first visible label,'
        ' never reseeded; H3[L] = ' + H3 + '; columns <model>-<input> (W whole frame, C crop that follows H3).',
        f'runs {len(recs)} (targets with every column), scored vis rows {int(R.vis.sum())}, occl rows {int((~R.vis).sum())}',
        '',
    ]
    L += p3.table_block('LONG RUN, truth set', R, labels, X, R.vis, 'H3[L]') + ['']
    L += p3.table_block('LONG RUN, src=user only', R, labels, X, R.vis & (R.src == 'user'), 'H3[L]') + ['']
    L += p3.survival_block(R, labels, X) + ['']
    L += p3.recovery_block(R, labels, X) + ['']
    L += p3.box_block(R, labels, X) + ['']
    L.append('per burst (vis rows): hit@3 % / hit@1 % / median error % width')
    for b in R.bursts:
        m = R.vis & (R.burst == b)
        L.append(
            f'  {b:22s} rows {int(m.sum()):4d} runs {len({r["target"] for r in recs if r["burst"] == b})} | '
            + ' | '.join(
                f'{nm} {100 * (X[m, j] < 3).mean():3.0f}/{100 * (X[m, j] < 1).mean():3.0f}/{np.nanmedian(X[m, j]):5.2f}'
                for j, nm in enumerate(labels)
            )
        )
    L += [
        '',
        'LOST SCORE of the TAPIR output: score = 1 - P(visible) with P = (1-sigmoid(occ)) * (1-sigmoid(dist)); AUC, burst bootstrap CI',
    ]
    for m, i in keys:
        j = labels.index(f'{m}-{i}')
        sc = []
        for r in recs:
            sel = np.where(r['lab'])[0]
            sc.append(occ_score(r, runs, m, i)[sel[sel >= 1]])
        sc = np.concatenate(sc)
        ok = np.isfinite(sc)
        pos = ~R.vis
        e, lo, hi = p2.boot_auc(sc[ok], pos[ok], R.burst[ok])
        L.append(
            f'  {m}-{i} vs occluded rows ({int((pos & ok).sum())} occl, {int((R.vis & ok).sum())} vis): AUC {e:.3f} [{lo:.3f}, {hi:.3f}]'
        )
        v = R.vis & ok
        lost = X[:, j] >= 3.0
        if lost[v].any() and (~lost[v]).any():
            e, lo, hi = p2.boot_auc(sc[v], lost[v], R.burst[v])
            L.append(
                f'  {m}-{i} vs error >= 3 % on visible rows ({int(lost[v].sum())} lost of {int(v.sum())}): AUC {e:.3f} [{lo:.3f}, {hi:.3f}]'
            )
    L += [
        '',
        'ms per frame of the CPU PyTorch runs of this pass (machine shared with other work; idle numbers: tapir_onnx scripts)',
    ]
    for m, i in keys:
        ms = [r['ms'] for k, r in runs.items() if k[2] == m and k[3] == i]
        L.append(f'  {m}-{i}: median {np.median(ms):.0f} ms/frame over {len(ms)} runs')
    open(os.path.join(a.out, 'report.txt'), 'w').write('\n'.join(L) + '\n')
    print('\n'.join(L))


STRIP_JOBS = (('tern-flight-0807', 2), ('wagtail-flight-0503', 2), ('soccer-0613', 2))
STRIP_STEP = 3  # every 3rd frame of the long run
STRIP_PX = 280  # cell side (px)


def strips(a):
    """one PNG per STRIP_JOBS entry in OUT/strips: a crop around the user's item every STRIP_STEP-th frame; green circle =
    user label (dark green = prop_ok), blue cross = H3, orange = TAPIR on the whole frame, magenta = TAPIR on the crop
    (model --strip-model)"""
    from PIL import Image, ImageDraw

    recs, labels, runs, keys = load_runs(a)
    cols = [('H3[L]', (90, 120, 255)), (f'{a.strip_model}-W', (255, 150, 0)), (f'{a.strip_model}-C', (255, 0, 255))]
    os.makedirs(os.path.join(a.out, 'strips'), exist_ok=True)
    for b, t in STRIP_JOBS:
        cand = [r for r in recs if r['burst'] == b and r['target'] == t]
        if not cand:
            print('no run', b, t)
            continue
        r = cand[0]
        meta = json.load(open(os.path.join(a.out, 'frames', b, 'meta.json')))
        rgb2 = np.load(os.path.join(a.out, 'frames', b, 'rgb2.npy'), mmap_mode='r')
        H2, W2 = rgb2.shape[1:3]
        s2 = meta['w'] / W2
        cells = []
        last = np.array([np.nan, np.nan])
        for j in range(0, len(r['frames']), STRIP_STEP):
            k = int(r['frames'][j])
            tru = r['truth'][j]
            if np.isfinite(tru[0]):
                last = tru
            if not np.isfinite(last[0]):
                continue
            hh = int(max(32, 0.02 * meta['w'] * 2.2 / s2))
            x0 = max(0, min(W2 - 2 * hh, int(round(last[0] / s2)) - hh))
            y0 = max(0, min(H2 - 2 * hh, int(round(last[1] / s2)) - hh))
            sc = STRIP_PX / (2 * hh)
            im = Image.fromarray(np.ascontiguousarray(rgb2[k][y0 : y0 + 2 * hh, x0 : x0 + 2 * hh])).resize(
                (STRIP_PX, STRIP_PX)
            )
            d = ImageDraw.Draw(im)

            def xy(p):
                return ((p[0] / s2 - x0) * sc, (p[1] / s2 - y0) * sc)

            for nm, col in cols:
                p = r['m'][nm][0][j]
                if np.isfinite(p[0]):
                    x, y = xy(p)
                    d.line([(x - 7, y), (x + 7, y)], fill=col, width=2)
                    d.line([(x, y - 7), (x, y + 7)], fill=col, width=2)
            if np.isfinite(tru[0]):
                x, y = xy(tru)
                d.ellipse(
                    [x - 10, y - 10, x + 10, y + 10],
                    outline=(0, 255, 0) if r['src'][j] == 'user' else (0, 130, 0),
                    width=3,
                )
            d.text(
                (4, 4),
                f'f{k} {"vis" if r["vis"][j] else ("occl" if r["lab"][j] else "-")} {r["src"][j]}',
                fill=(255, 255, 255),
            )
            cells.append(im)
        per = 5
        rows = [cells[i : i + per] for i in range(0, len(cells), per)]
        sheet = Image.new('RGB', (STRIP_PX * per, STRIP_PX * len(rows) + 18), (0, 0, 0))
        for ri, row in enumerate(rows):
            for cj, im in enumerate(row):
                sheet.paste(im, (cj * STRIP_PX, 18 + ri * STRIP_PX))
        d = ImageDraw.Draw(sheet)
        d.text((4, 3), f'{b} t{t} green = user label;', fill=(0, 255, 0))
        x = 230
        for nm, col in cols:
            d.text((x, 3), nm, fill=col)
            x += 7 * len(nm) + 12
        out = os.path.join(a.out, 'strips', f'{b}-t{t}.png')
        sheet.save(out)
        print(out)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('stage')
    ap.add_argument('--out', required=True)
    ap.add_argument('--bursts', default='')
    ap.add_argument('--labels', default='')
    ap.add_argument('--spikes3', default='', help='point-spike3 scratch folder (results3.pkl, read only)')
    ap.add_argument('--tapnet', default=os.environ.get('TAPNET_DIR', ''))
    ap.add_argument('--ckpt', default=os.environ.get('TAPIR_CKPT', ''))
    ap.add_argument('--models', default='boots,causal')
    ap.add_argument('--inputs', default='W,C')
    ap.add_argument('--only', default='')
    ap.add_argument('--threads', type=int, default=16)
    ap.add_argument('--root', default='', help='round 1 / 2 scratch folder with cache/ (read only; frame counts)')
    ap.add_argument('--strip-model', default='boots')
    ap.add_argument('--force', action='store_true')
    a = ap.parse_args()
    globals()[a.stage + ('_stage' if a.stage == 'run' else '')](a)
