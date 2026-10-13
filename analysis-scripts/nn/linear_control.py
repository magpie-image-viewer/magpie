"""RESEARCH SCRIPT, not runtime code: linear control of the NN sharpness experiment (design step 2).

Features per 32 x 32 plane-px tile of the network input (G1 and G2s, noise-normalised): the mean of the cross-power Re(F1 conj F2)
and of the difference power |F1 - F2|^2 over 8 radial frequency bands (16 features). Ridge regression of the synthetic label
u = log2 hypot(D, 0.8 L, 0.5) of the same generator train.py uses (the bundle's sources, no human labels). The model is a small
.npz that eval.py scores like the network (`--onnx model.npz`); the frame reading is the mean of the tile readings.

  fit:  python analysis-scripts/nn/linear_control.py fit --bundle <bundle> --out <dir> [--windows 4000]
  gap:  python analysis-scripts/nn/linear_control.py gap --model <dir>/linear.npz --out <dir>   (known blur 1.5 / 3 / 6 px on the
        base crops of set P, needs the repository and the RAW folder: source <magpie-data>/agent-env.sh first)

The gap check blurs each P pair crop with the generator's disc (D = 0, 1.5, 3, 6 px, no rim, no motion), tops the noise up to the
frame's own (a, b) exactly as train.py does, and reads the linear control: the mean reading must rise with D, frame by frame.
"""

import argparse
import csv
import json
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

TILE = 32  # plane px
STRIDE = 16  # plane px between tiles
NB = 8  # radial bands over 0 .. 0.5 cycles per plane px
COHERENCE = (
    True  # a third block: band cross power over band mean power (content-free coherence); False = the two plain blocks
)


def band_index(n=TILE):
    """radial band (0 .. NB-1) of every FFT bin of an n x n tile, -1 outside r < 0.5"""
    f = np.fft.fftfreq(n)
    r = np.hypot(f[:, None], f[None, :])
    b = np.floor(r / 0.5 * NB).astype(int)
    b[r >= 0.5] = -1
    return b


_BI = band_index()
_HANN = np.outer(np.hanning(TILE), np.hanning(TILE))
_HNORM = float((_HANN**2).sum())


def tiles_of(x, origin_max=None):
    """x [2, H, W] -> tiles [T, 2, TILE, TILE] at STRIDE, and their (row, col) origins"""
    H, W = x.shape[1:]
    rs = np.arange(0, H - TILE + 1, STRIDE)
    cs = np.arange(0, W - TILE + 1, STRIDE)
    out = np.stack([x[:, r : r + TILE, c : c + TILE] for r in rs for c in cs])
    rc = np.array([(r, c) for r in rs for c in cs])
    return out, rc


def features(t):
    """t [T, 2, TILE, TILE] -> [T, 3 * NB]: asinh of the band mean of the cross power, log of half the band mean difference power, band coherence"""
    f = np.fft.fft2(t * _HANN, axes=(-2, -1))
    cross = (f[:, 0] * np.conj(f[:, 1])).real / _HNORM
    diff = np.abs(f[:, 0] - f[:, 1]) ** 2 / _HNORM
    pw = 0.5 * (np.abs(f[:, 0]) ** 2 + np.abs(f[:, 1]) ** 2) / _HNORM
    out = np.empty((t.shape[0], 3 * NB if COHERENCE else 2 * NB))
    for k in range(NB):
        m = _BI == k
        out[:, k] = np.arcsinh(cross[:, m].mean(1))
        out[:, NB + k] = np.log(np.maximum(0.5 * diff[:, m].mean(1), 1e-3))
        if COHERENCE:
            out[:, 2 * NB + k] = cross[:, m].mean(1) / np.maximum(pw[:, m].mean(1), 1e-3)
    return out


def predict_tiles(model, t):
    """tile readings (log2 D) of tiles t [T, 2, TILE, TILE]"""
    z = (features(t) - model['mu']) / model['sd']
    return z @ model['w'] + model['b']


def region_readings(model, x, margin_plane):
    """readings of the network-input region x [1, 2, H, W] as eval.py wants them: tiles whose block lies inside the window minus
    the margin; dict of mean, q25, se, mean_sd, motion"""
    x = x[0, :, margin_plane : x.shape[2] - margin_plane, margin_plane : x.shape[3] - margin_plane]
    t, _ = tiles_of(x)
    m = predict_tiles(model, t)
    sd = float(model['resid_sd'])
    return {
        'mean': float(m.mean()),
        'q25': float(np.percentile(m, 25)),
        'se': sd / math.sqrt(len(m)),
        'mean_sd': sd,
        'motion': 0.0,
    }


def load_model(path):
    z = np.load(path)
    return {k: z[k] for k in z.files}


# ------------------------------------------------------------------------------------------------------------------
# fit


def ridge(X, y, lam):
    """ridge fit of y on standardised X with a free bias; returns w, b"""
    Xc = X - X.mean(0)
    yc = y - y.mean()
    w = np.linalg.solve(Xc.T @ Xc + lam * len(X) * np.eye(X.shape[1]), Xc.T @ yc)
    return w, float(y.mean())


def synth_rows(train, src, nm, nwin_total, seed, tag):
    """features and labels of nwin_total synthetic windows (two degradations each) of the generator in train.py"""
    import torch

    torch.set_num_threads(8)
    rng = np.random.default_rng(seed)
    F, U, M = [], [], []
    per = 16
    for _ in range(nwin_total // per):
        idx = rng.integers(0, len(src['black']), per)
        x, u, mot = train.synth_batch(src, idx, rng, nm, 'cpu', per)
        x = x.numpy()
        un, mn = u.numpy(), mot.numpy()
        for i in range(len(x)):
            t, _ = tiles_of(x[i])
            F.append(features(t))
            U.append(np.full(len(t), un[i]))
            M.append(np.full(len(t), mn[i]))
    print(f'  {tag}: {len(F)} tiles-windows, {sum(len(f) for f in F)} tile rows')
    return np.concatenate(F), np.concatenate(U), np.concatenate(M)


def cmd_fit(a):
    import train

    t0 = time.time()
    tr, va, _atr, _ava, _man = train.load_bundle(a.bundle)
    nm = train.NoiseModel(tr['iso'], tr['a'], tr['b'])
    Xtr, utr, _ = synth_rows(train, tr, nm, a.windows, a.seed, 'train')
    Xva, uva, _ = synth_rows(train, va if len(va['black']) else tr, nm, a.windows // 4, a.seed + 1, 'val')
    mu, sd = Xtr.mean(0), Xtr.std(0) + 1e-9
    Ztr, Zva = (Xtr - mu) / sd, (Xva - mu) / sd
    best = None
    for lam in (1e-4, 1e-3, 1e-2, 1e-1, 1.0):
        w, b = ridge(Ztr, utr, lam)
        err = float(np.mean((Zva @ w + b - uva) ** 2))
        print(f'  lambda {lam:g}: validation mse {err:.4f}')
        if best is None or err < best[0]:
            best = (err, lam, w, b)
    err, lam, w, b = best
    pv = Zva @ w + b
    resid = float(np.sqrt(err))
    print(
        f'  chosen lambda {lam:g}; validation resid sd {resid:.3f} (label sd {uva.std():.3f}); tile-reading correlation {np.corrcoef(pv, uva)[0, 1]:.3f}'
    )
    os.makedirs(a.out, exist_ok=True)
    np.savez(os.path.join(a.out, 'linear.npz'), mu=mu, sd=sd, w=w, b=b, resid_sd=resid, lam=lam)
    json.dump(
        {
            'lam': lam,
            'val_mse': err,
            'resid_sd': resid,
            'label_sd': float(uva.std()),
            'windows': a.windows,
            'seed': a.seed,
            'seconds': time.time() - t0,
        },
        open(os.path.join(a.out, 'linear.json'), 'w'),
        indent=1,
    )
    print(f'  wrote {a.out}/linear.npz in {time.time() - t0:.0f} s')


# ------------------------------------------------------------------------------------------------------------------
# gap check 1


def cmd_gap(a):
    import eval as ev  # network_input, read_p helpers (this folder)
    import torch
    import train

    model = load_model(a.model)
    ns = argparse.Namespace(
        pair_set=a.pair_set, frames_u=a.frames_u, picks=a.picks, raws=a.raws, onnx='', limit=a.limit, jobs=1, s1_csv=''
    )
    from field import framenoise, rawcrop, rawedge

    S = json.load(open(ns.pair_set))['bursts']
    crops = ev.crops_of_picks(ns.picks)
    U = [r for r in csv.DictReader(open(ns.frames_u, newline='')) if r['in_fits'] == '1']
    levels = (0.0, 1.5, 3.0, 6.0)
    reads, err = [], 0
    t0 = time.time()
    for r in U[: a.limit or None]:
        it = S[int(r['item']) - 1]
        key = ev.burst_key(it)
        path = next(f['path'] for f in it['frames'] if os.path.basename(f['path']) == r['frame'])
        c = crops.get((key, r['frame']))
        if c is None:
            continue
        try:
            path = ev.frame_paths(ns.raws, path)
            inf = rawcrop.info(path)
            nz = framenoise.measure_file(path, inf)
            ab = (float(nz['a']), float(nz['b_g']))
            x0, y0 = int(c[0]) & ~1, int(c[1]) & ~1
            wx, wy, side = x0 - ev.MARGIN, y0 - ev.MARGIN, c[2] + 2 * ev.MARGIN
            win = rawcrop.sensor(path, wx, wy, wx + side, wy + side)
            pl, _off = rawedge.planes_of(win, inf['ph'], (wx, wy), inf['black'])
            rd = []
            for D in levels:
                g1, g2 = blur_planes(train, torch, pl['G1'], pl['G2'], ab, D)
                x = ev.network_input(g1, g2, ab[0], ab[1])
                rd.append(region_readings(model, x, ev.MARGIN // 2)['mean'])
            reads.append((r['item'], r['frame'], rd))
        except Exception as e:  # report and go on
            err += 1
            if err < 4:
                print('  error', type(e).__name__, e)
    R = np.array([x[2] for x in reads])
    mono = np.all(np.diff(R, axis=1) > 0, axis=1)
    print(f'gap check 1: {len(R)} P crops ({err} errors), {time.time() - t0:.0f} s')
    for D, m, s in zip(levels, R.mean(0), R.std(0)):
        print(
            f'  D = {D:3.1f} px: mean reading {m:+.3f} (sd over frames {s:.3f}, log2 hypot(D, 0.5) = {math.log2(math.hypot(D, 0.5)):+.3f})'
        )
    print(f'  strictly monotone over 0 < 1.5 < 3 < 6 px: {mono.sum()} of {len(R)} frames ({mono.mean():.1%})')
    for i in range(3):
        print(
            f'  step {levels[i]} -> {levels[i + 1]}: reading rises on {(R[:, i + 1] > R[:, i]).mean():.1%} of frames, mean step {np.diff(R, axis=1)[:, i].mean():+.3f}'
        )
    os.makedirs(a.out, exist_ok=True)
    json.dump(
        {'levels': levels, 'n': len(R), 'mean': R.mean(0).tolist(), 'monotone_frames': int(mono.sum())},
        open(os.path.join(a.out, 'gap1.json'), 'w'),
        indent=1,
    )


def blur_planes(train, torch, G1, G2, ab, D):
    """the generator's disc blur (diameter D sensor px, no rim, no motion) of whole G1 / G2 planes, noise topped up to the frame's
    own (a, b) as train.synth_batch does; D = 0 returns the planes unchanged. numpy in, numpy out"""
    if D == 0:
        return G1, G2
    h, w = G1.shape
    if h != w:
        raise ValueError('square plane window expected')
    g1 = torch.from_numpy(G1[None].astype(np.float32))
    g2 = torch.from_numpy(G2[None].astype(np.float32))
    par = {
        k: torch.tensor([v], dtype=torch.float32)
        for k, v in {'D': D, 'L': 0.0, 'q': 0.0, 'theta': 0.0, 'tri': 0.0}.items()
    }
    n = 2 * h
    otf = train.blur_otf(par, n, 'cpu')
    _, _, diamond = train._grids(n, 'cpu')
    y1, y2 = train.quincunx_apply(g1, g2, otf, diamond)
    shape = torch.sqrt(torch.clamp(1.0 - otf**2, min=0.0))
    gen = torch.Generator().manual_seed(int(D * 100))
    wn = [torch.randn(1, h, h, generator=gen) for _ in range(2)]
    s1, s2 = train.quincunx_apply(wn[0], wn[1], shape, diamond)
    a, b = ab
    res = []
    for y, sh in ((y1, s1), (y2, s2)):
        m_loc = train.local_mean(y, 2).clamp_min(0.0)
        var_s = a * m_loc + b  # source noise already present is the frame's own, so the target equals it
        res.append(y + sh * torch.sqrt(var_s))
    return res[0][0].numpy().astype(np.float64), res[1][0].numpy().astype(np.float64)


def main():
    data = os.environ.get(
        'MAGPIE_DATA', os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(HERE))), 'magpie-data')
    )
    scr = os.path.join(data, '_scratch')
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sp = ap.add_subparsers(dest='cmd', required=True)
    f = sp.add_parser('fit')
    f.add_argument('--bundle', required=True)
    f.add_argument('--out', required=True)
    f.add_argument('--windows', type=int, default=4000)
    f.add_argument('--seed', type=int, default=7)
    g = sp.add_parser('gap')
    g.add_argument('--model', required=True)
    g.add_argument('--out', required=True)
    g.add_argument('--raws', default=os.environ.get('MAGPIE_RAWS', ''))
    g.add_argument('--pair-set', default=os.path.join(data, 'pair-sets', 'rate-2026-10.json'))
    g.add_argument('--frames-u', default=os.path.join(scr, 'r1-weights', 'frames_u.csv'))
    g.add_argument('--picks', default=os.path.join(scr, 'pair-check', 'picks-4.csv'))
    g.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()
    {'fit': cmd_fit, 'gap': cmd_gap}[a.cmd](a)


if __name__ == '__main__':
    main()
