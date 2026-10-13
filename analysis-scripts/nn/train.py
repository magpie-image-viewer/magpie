"""RESEARCH SCRIPT, not runtime code: train the per-tile blur regressor (architecture A of
notes/2026-10-14-nn-sharpness-design.md) on synthetic blur put on real sharp RAW tiles.

Portable and self-contained: needs only torch and numpy, no repository import, no CR3 access. It reads a data bundle
folder made by prep_sources.py (manifest.json, src_*.npz, aux_*.npz) and writes, to --out, a checkpoint (ckpt.pt, best.pt),
the ONNX export (model.onnx) and the training log (log.csv, summary.json). It is resumable (re-run the same command) and
seeded. --smoke runs a tiny job in about a minute on CPU; without --bundle it makes its own random-texture sources.

Training data per step:
  - synthetic: a random 96 x 96 plane-px window of a source frame is degraded twice (disc defocus, motion line or both,
    on the green quincunx lattice, see notes/eagle/proto/2026-10-14-quincunx-blur.py), the noise is topped up to a target
    (a, b) drawn from the pool's noise-versus-ISO fit, and the 64 x 64 centre goes through the network. Label: log2 of
    hypot(D, 0.8 L, 0.5) (D disc diameter, L motion length, sensor px), motion flag when L > 2. Loss = Gaussian NLL per
    cell + motion BCE + within-window logistic ranking between the two degradations.
  - auxiliary (--aux-weight, default 0.3, 0 = off): real registered crops of one burst with the viewer's machine px
    (Registered Spectral Ratio against the burst's base crop, field/pairs.py). Machine labels, not human ratings. Loss =
    gap-weighted pairwise ranking of the frame scores + Huber regression of the burst-centred scores to the burst-centred
    log2 hypot(machine px, 0.5) (machine px are relative to the base crop, so only the centred part is used).
  - real (run 2, --real <package folder of prep_run2.py>, --real-frac, default 0.5 of every step): real defocus tiles with a
    physical blur disc label D (focus ladders, Dual Pixel RAW disparity; agent-made, not human ratings). 80 x 80 plane-px
    windows normalised with the frame's own (a, b), no synthetic noise, the 64 x 64 centre goes through the network.
    Label log2 hypot(D, 0.5); cells of tiles with D < 2 px are left out of the NLL. Within-stack ranking: pairs of tiles
    (same position, one stack, |delta D| >= 3 px) with a logistic loss on the difference of the frame scores (--pair-share,
    --rank-weight). --init starts from run 1 weights (fine-tune); best.pt is then chosen on the real validation scenes.
Human labels are never used here (they are the test set, eval.py).
"""

import argparse
import csv
import json
import math
import os
import time

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

CELL = 8  # plane px per output cell (three stride-2 layers)
WIN = 96  # generated window, plane px
TILE = 64  # training tile, plane px (centre of the window)
HALF_TAPS = 8  # Lanczos half-pixel shift, taps per side
OFFSET = (0.5, -0.5)  # G2 grid relative to G1, plane px (G1 at (2i, 2j+1), G2 at (2i+1, 2j))
LABEL_FLOOR = 0.5  # sensor px, floor inside the log2 label
MOTION_PX = 2.0  # sensor px, motion flag above this length
MOTION_EQ = 0.8  # equivalent disc diameter per px of motion length (uniform line, averaged over the two axes)
ISO_BANDS = ((100.0, 1600.0), (1600.0, 5000.0), (5000.0, 12800.0))  # target noise, one third of the samples each


# ------------------------------------------------------------------------------------------------------------------
# model


class Tower(nn.Module):
    """Architecture A: seven conv3x3 layers (three of them stride 2) and two 1x1 layers, 84,523 parameters. Input
    [N, 2, H, W] (G1 and G2s in noise sd units), output [N, 3, H/8, W/8]: mu = log2 D, s = log sd, m = motion logit."""

    def __init__(self):
        super().__init__()
        spec = [(2, 16, 1), (16, 24, 1), (24, 32, 2), (32, 32, 1), (32, 48, 2), (48, 48, 1), (48, 64, 2)]
        layers = []
        for ci, co, st in spec:
            layers += [nn.Conv2d(ci, co, 3, st, 1), nn.ReLU(inplace=True)]
        layers += [nn.Conv2d(64, 32, 1), nn.ReLU(inplace=True), nn.Conv2d(32, 3, 1)]
        self.net = nn.Sequential(*layers)

    def forward(self, x):
        return self.net(x)


# ------------------------------------------------------------------------------------------------------------------
# input normalisation (the numpy twin is in eval.py; keep them equal)


def half_shift_taps(s, n=HALF_TAPS):
    """taps h[m], m = -n+1 .. n, of a Lanczos-windowed sinc sampling a plane at index i + s: out[i] = sum P[i+m] h[m]"""
    m = np.arange(-n + 1, n + 1, dtype=np.float64)
    x = s - m
    h = np.sinc(x) * np.sinc(x / n)
    return m.astype(int), h / h.sum()


def shift_axis(P, s, axis):
    """P [B, H, W] sampled at index + s along axis (1 rows, 2 columns), reflect padding"""
    m, h = half_shift_taps(s)
    pad = [0, 0, 0, 0]  # left, right, top, bottom of the last two dims
    if axis == 2:
        pad[0], pad[1] = int(-m[0]), int(m[-1])
    else:
        pad[2], pad[3] = int(-m[0]), int(m[-1])
    Q = F.pad(P[:, None], tuple(pad), mode='reflect')[:, 0]
    L = P.shape[axis]
    out = torch.zeros_like(P)
    for mi, hi in zip(m, h):
        o = int(mi - m[0])
        out = out + float(hi) * (Q[:, o : o + L, :] if axis == 1 else Q[:, :, o : o + L])
    return out


def g2_on_g1(G2):
    """G2 planes [B, H, W] resampled onto the G1 positions (offset OFFSET)"""
    return shift_axis(shift_axis(G2, -OFFSET[0], 1), -OFFSET[1], 2)


def local_mean(x, r=3):
    """(2r+1)^2 box mean of [B, H, W] with reflect padding"""
    k = 2 * r + 1
    return F.avg_pool2d(F.pad(x[:, None], (r, r, r, r), mode='reflect'), k, 1)[:, 0]


def normalise(g1, g2, a, b):
    """two channels (G1, G2s) of [B, H, W] signals (DN above black) as (P - 7 x 7 local mean) / sqrt(a m + b), a and b [B]"""
    g2s = g2_on_g1(g2)
    m1, m2 = local_mean(g1), local_mean(g2s)
    m = (0.5 * (m1 + m2)).clamp_min(0.0)
    sd = torch.sqrt(a[:, None, None] * m + b[:, None, None]).clamp_min(1e-3)
    return torch.stack([(g1 - m1) / sd, (g2s - m2) / sd], 1)


# ------------------------------------------------------------------------------------------------------------------
# synthetic blur on the green quincunx lattice


def _grids(n, device):
    """signed wrapped offsets (sensor px) of an n x n FFT-order grid, and the diamond mask |fx| + |fy| < 0.5"""
    k = torch.fft.fftfreq(n, d=1.0 / n, device=device)  # integer offsets in FFT order
    y, x = k[:, None], k[None, :]
    f = torch.fft.fftfreq(n, device=device)
    diamond = ((f[:, None].abs() + f[None, :].abs()) < 0.5).float()
    return x.expand(n, n), y.expand(n, n), diamond


def blur_otf(par, n, device):
    """OTF [B, n, n] of the degradation: disc (rim variants) times motion line, from the parameters in par"""
    x, y, _ = _grids(n, device)
    D = par['D'][:, None, None]
    r = torch.sqrt(x * x + y * y)[None]
    R = (0.5 * D).clamp_min(1e-3)
    edge = torch.clamp(0.1 * D, min=0.4)
    disc = torch.clamp((R - r) / edge + 0.5, 0.0, 1.0) * (1.0 + par['q'][:, None, None] * (r / R) ** 2)
    disc = disc.clamp_min(0.0)
    disc = disc / disc.sum((1, 2), keepdim=True).clamp_min(1e-9)
    otf_d = torch.fft.fft2(disc).real
    otf_d = torch.where(D > 0, otf_d, torch.ones_like(otf_d))
    L = par['L'][:, None, None]
    th = par['theta'][:, None, None]
    t = x[None] * torch.cos(th) + y[None] * torch.sin(th)
    p = -x[None] * torch.sin(th) + y[None] * torch.cos(th)
    half = (0.5 * L).clamp_min(1e-3)
    uni = torch.clamp((half - t.abs()) / 0.5 + 0.5, 0.0, 1.0)
    tri = torch.clamp(1.0 - t.abs() / half, min=0.0)
    prof = torch.where(par['tri'][:, None, None] > 0.5, tri, uni) * torch.exp(-(p**2) / (2 * 0.35**2))
    prof = prof / prof.sum((1, 2), keepdim=True).clamp_min(1e-9)
    otf_l = torch.fft.fft2(prof).real
    otf_l = torch.where(L > 0, otf_l, torch.ones_like(otf_l))
    return otf_d * otf_l


def quincunx_apply(g1, g2, filt, diamond):
    """filter the green quincunx (G1 [B, h, w] at (2i, 2j+1), G2 at (2i+1, 2j)) by filt [B, 2h, 2w] (real, true frequencies,
    inside the diamond only), times 2, read the green sites back; returns G1, G2"""
    B, h, w = g1.shape
    full = torch.zeros(B, 2 * h, 2 * w, dtype=g1.dtype, device=g1.device)
    full[:, 0::2, 1::2] = g1
    full[:, 1::2, 0::2] = g2
    y = torch.fft.ifft2(torch.fft.fft2(full) * (filt * diamond)).real * 2.0
    return y[:, 0::2, 1::2], y[:, 1::2, 0::2]


def sample_params(rng, nb):
    """degradation parameters for nb windows: kind (60 % defocus, 20 % motion, 20 % both), D, rim q, L, angle, profile"""
    kind = rng.choice(3, size=nb, p=[0.6, 0.2, 0.2])
    D = np.exp(rng.uniform(math.log(0.7), math.log(12.0), nb))
    D[rng.random(nb) < 0.15] = 0.0
    D[kind == 1] = 0.0
    L = np.exp(rng.uniform(0.0, math.log(15.0), nb))
    L[kind == 0] = 0.0
    both0 = (kind == 2) & (D == 0)
    D[both0] = np.exp(rng.uniform(math.log(0.7), math.log(12.0), both0.sum()))
    return {
        'D': D.astype(np.float32),
        'L': L.astype(np.float32),
        'q': rng.uniform(-0.3, 0.3, nb).astype(np.float32),
        'theta': rng.uniform(0, math.pi, nb).astype(np.float32),
        'tri': (rng.random(nb) < 0.5).astype(np.float32),
    }


def labels_of(par):
    """label arrays from the parameters: u = log2 hypot(D, 0.8 L, 0.5), motion flag"""
    d = np.sqrt(par['D'] ** 2 + (MOTION_EQ * par['L']) ** 2 + LABEL_FLOOR**2)
    return np.log2(d).astype(np.float32), (par['L'] > MOTION_PX).astype(np.float32)


class NoiseModel:
    """target noise (a, b) per ISO from the pool: log a and log b linear in log ISO, residual scatter kept"""

    def __init__(self, iso, a, b):
        li = np.log(np.asarray(iso, dtype=np.float64))
        self.fit = []
        for v in (a, b):
            lv = np.log(np.maximum(np.asarray(v, dtype=np.float64), 1e-6))
            c = np.polyfit(li, lv, 1) if li.std() > 1e-6 else np.array([0.0, lv.mean()])
            self.fit.append((c, float(np.std(lv - np.polyval(c, li)))))

    def draw(self, rng, nb):
        """target (a, b) for nb windows, ISO log-uniform inside a random band (a third each)"""
        band = rng.integers(0, 3, nb)
        lo = np.array([x[0] for x in ISO_BANDS])[band]
        hi = np.array([x[1] for x in ISO_BANDS])[band]
        iso = np.exp(rng.uniform(np.log(lo), np.log(hi)))
        out = []
        for c, sd in self.fit:
            out.append(np.exp(np.polyval(c, np.log(iso)) + sd * rng.standard_normal(nb)))
        return out[0].astype(np.float32), out[1].astype(np.float32)


def synth_batch(src, idx, rng, nm, device, nwin):
    """nwin windows, each degraded twice (so the batch is 2 * nwin tiles; tile i and i + nwin share the window). Returns
    inputs [2 nwin, 2, TILE, TILE], label u, motion flag, and nwin."""
    h = WIN
    g1 = np.empty((nwin, h, h), np.float32)
    g2 = np.empty((nwin, h, h), np.float32)
    ab = np.empty((nwin, 2), np.float32)
    for k, i in enumerate(idx):
        S = src['g1'].shape[1]
        r0, c0 = int(rng.integers(0, S - h + 1)), int(rng.integers(0, S - h + 1))
        g1[k] = src['g1'][i, r0 : r0 + h, c0 : c0 + h].astype(np.float32) - src['black'][i]
        g2[k] = src['g2'][i, r0 : r0 + h, c0 : c0 + h].astype(np.float32) - src['black'][i]
        ab[k] = (src['a'][i], src['b'][i])
    kexp = np.exp(rng.uniform(math.log(0.3), math.log(2.0), nwin)).astype(np.float32)  # exposure scale
    at, bt = nm.draw(rng, nwin)
    at = np.maximum(at, kexp * ab[:, 0])  # the target can not be cleaner than the scaled source
    bt = np.maximum(bt, kexp**2 * ab[:, 1])
    t = lambda v: torch.from_numpy(v).to(device)
    g1, g2 = t(g1) * t(kexp)[:, None, None], t(g2) * t(kexp)[:, None, None]
    kt, a_s, b_s, a_t, b_t = t(kexp), t(ab[:, 0]), t(ab[:, 1]), t(at), t(bt)
    g1, g2 = g1.repeat(2, 1, 1), g2.repeat(2, 1, 1)
    rep = lambda v: torch.cat([v, v])
    kt, a_s, b_s, a_t, b_t = rep(kt), rep(a_s), rep(b_s), rep(a_t), rep(b_t)
    par = sample_params(rng, 2 * nwin)
    u, mot = labels_of(par)
    parT = {k: t(v) for k, v in par.items()}
    n = 2 * h
    otf = blur_otf(parT, n, device)
    _, _, diamond = _grids(n, device)
    y1, y2 = quincunx_apply(g1, g2, otf, diamond)
    # noise top-up: shaped to what the blur removed, then white to the target
    shape = torch.sqrt(torch.clamp(1.0 - otf**2, min=0.0))
    outs = []
    for y, plane in ((y1, 0), (y2, 1)):
        m_loc = local_mean(y, 2).clamp_min(0.0)
        var_s = kt[:, None, None] * a_s[:, None, None] * m_loc + (kt**2 * b_s)[:, None, None]
        var_t = a_t[:, None, None] * m_loc + b_t[:, None, None]
        outs.append((y, m_loc, var_s, var_t))
    w = [torch.randn(2 * nwin, h, h, device=device) for _ in range(4)]
    s1, s2 = quincunx_apply(w[0], w[1], shape, diamond)
    res = []
    for (y, m_loc, var_s, var_t), sh, wh in zip(outs, (s1, s2), (w[2], w[3])):
        res.append(y + sh * torch.sqrt(var_s) + wh * torch.sqrt((var_t - var_s).clamp_min(0.0)))
    x = normalise(res[0], res[1], a_t, b_t)
    c0 = (h - TILE) // 2
    x = x[:, :, c0 : c0 + TILE, c0 : c0 + TILE]
    return x, t(u), t(mot)


# ------------------------------------------------------------------------------------------------------------------
# losses and metrics


def head_split(out):
    """network output [N, 3, h, w] to mu, log sd (clamped), motion logit"""
    return out[:, 0], out[:, 1].clamp(-4.0, 3.0), out[:, 2]


def frame_score(mu, s):
    """inverse-variance mean of mu over the cells of each tile, [N]"""
    wgt = torch.exp(-2.0 * s).detach()
    return (mu * wgt).sum((1, 2)) / wgt.sum((1, 2))


def synth_loss(out, u, mot, nwin, rank_gap=0.25):
    """NLL + motion BCE + within-window ranking; returns total and parts"""
    mu, s, ml = head_split(out)
    uu = u[:, None, None]
    nll = (0.5 * ((uu - mu) / torch.exp(s)) ** 2 + s).mean()
    bce = F.binary_cross_entropy_with_logits(ml, mot[:, None, None].expand_as(ml))
    f = frame_score(mu, s)
    d_u = u[:nwin] - u[nwin:]
    d_f = f[:nwin] - f[nwin:]
    keep = d_u.abs() > rank_gap
    rank = (F.softplus(-torch.sign(d_u) * d_f) * keep).sum() / keep.sum().clamp_min(1)
    return nll + 0.3 * bce + rank, {'nll': nll.item(), 'bce': bce.item(), 'rank': rank.item()}


def aux_loss(model, group, device, d0=0.5, gap=0.2):
    """machine-label loss over registered crops of one burst: gap-weighted pairwise ranking of frame scores plus Huber
    regression of the centred scores to the centred log2 hypot(machine px, d0)"""
    g1 = torch.from_numpy(group['g1']).float().to(device)
    g2 = torch.from_numpy(group['g2']).float().to(device)
    blk = torch.from_numpy(group['black']).float().to(device)[:, None, None]
    x = normalise(
        g1 - blk,
        g2 - blk,
        torch.from_numpy(group['a']).float().to(device),
        torch.from_numpy(group['b']).float().to(device),
    )
    x = x[:, :, 8:-8, 8:-8]
    mu, s, _ = head_split(model(x))
    f = frame_score(mu, s)
    tgt = torch.log2(torch.sqrt(torch.from_numpy(group['mach']).float().to(device) ** 2 + d0**2))
    dt = tgt[:, None] - tgt[None, :]
    df = f[:, None] - f[None, :]
    keep = (dt.abs() > gap).float()
    wgt = dt.abs().clamp(max=2.0) * keep
    rank = (F.softplus(-torch.sign(dt) * df) * wgt).sum() / wgt.sum().clamp_min(1e-6)
    hub = F.huber_loss(f - f.mean(), tgt - tgt.mean(), delta=0.5)
    return rank + hub, {'arank': rank.item(), 'ahuber': hub.item()}


@torch.no_grad()
def validate(model, src, aux, nm, device, nbatch, seed):
    """fixed-seed synthetic validation: NLL, mean abs error of the frame score, within-window pair accuracy
    (|du| > 0.28), mean predicted sd; and the machine-label pair accuracy on the validation bursts"""
    rng = np.random.default_rng(seed)
    nll, mae, acc, nacc, sdv = [], [], [], 0, []
    for _ in range(nbatch):
        nwin = 16
        idx = rng.integers(0, len(src['black']), nwin)
        x, u, _mot = synth_batch(src, idx, rng, nm, device, nwin)
        mu, s, _ = head_split(model(x))
        nll.append((0.5 * ((u[:, None, None] - mu) / torch.exp(s)) ** 2 + s).mean().item())
        f = frame_score(mu, s)
        mae.append((f - u).abs().mean().item())
        sdv.append(torch.exp(s).mean().item())
        du, df = u[:nwin] - u[nwin:], f[:nwin] - f[nwin:]
        k = du.abs() > 0.28
        acc.append(((torch.sign(du) == torch.sign(df)) & k).sum().item())
        nacc += k.sum().item()
    out = {
        'v_nll': float(np.mean(nll)),
        'v_mae': float(np.mean(mae)),
        'v_pairacc': sum(acc) / max(nacc, 1),
        'v_sd': float(np.mean(sdv)),
    }
    if aux:
        ok = tot = 0
        for gp in aux:
            g1 = torch.from_numpy(gp['g1']).float().to(device)
            g2 = torch.from_numpy(gp['g2']).float().to(device)
            blk = torch.from_numpy(gp['black']).float().to(device)[:, None, None]
            x = normalise(
                g1 - blk,
                g2 - blk,
                torch.from_numpy(gp['a']).float().to(device),
                torch.from_numpy(gp['b']).float().to(device),
            )
            mu, s, _ = head_split(model(x[:, :, 8:-8, 8:-8]))
            f = frame_score(mu, s).cpu().numpy()
            t = np.log2(np.hypot(gp['mach'], 0.5))
            dt, df = t[:, None] - t[None, :], f[:, None] - f[None, :]
            k = np.abs(dt) > 0.28
            ok += int(((np.sign(dt) == np.sign(df)) & k).sum())
            tot += int(k.sum())
        out['v_machacc'] = ok / max(tot, 1)
    return out


# ------------------------------------------------------------------------------------------------------------------
# real defocus pool (run 2, made by prep_run2.py)

REAL_D_MIN = 2.0  # px, tiles with a label disc below this stay out of the regression loss
REAL_CROP = (
    WIN - TILE
) // 2  # real tiles are 80 x 80 plane px, the 64 x 64 centre is the label tile (normalised first)


def load_real(path):
    """read real_{train,val,test}.npz of a prep_run2.py package folder; returns {split: dict(g1, g2 int16 [N, 80, 80], a, b,
    D (px), reg (bool, D >= REAL_D_MIN), pairs [P, 2] int (row indices, the blurrier tile first), iso, scene)}"""
    out = {}
    for name in ('train', 'val', 'test'):
        fn = os.path.join(path, f'real_{name}.npz')
        if not os.path.exists(fn):
            continue
        z = np.load(fn)
        out[name] = {k: z[k] for k in ('g1', 'g2', 'a', 'b', 'D', 'reg', 'pairs', 'iso', 'scene')}
        out[name]['reg'] = out[name]['reg'].astype(bool)
    return out


def real_input(R, idx, device):
    """normalised network input [n, 2, 64, 64] of the real tiles idx: the frame's own noise line (a, b), no synthetic noise"""
    t = lambda v: torch.from_numpy(np.ascontiguousarray(v)).to(device)
    g1, g2 = t(R['g1'][idx].astype(np.float32)), t(R['g2'][idx].astype(np.float32))
    x = normalise(g1, g2, t(R['a'][idx].astype(np.float32)), t(R['b'][idx].astype(np.float32)))
    return x[:, :, REAL_CROP : REAL_CROP + TILE, REAL_CROP : REAL_CROP + TILE]


def real_label(R, idx, device):
    """log2 of the label disc hypot(D, LABEL_FLOOR) of the real tiles idx [n], and the regression mask [n]"""
    D = R['D'][idx].astype(np.float32)
    u = np.log2(np.sqrt(D**2 + LABEL_FLOOR**2)).astype(np.float32)
    return torch.from_numpy(u).to(device), torch.from_numpy(R['reg'][idx]).to(device)


def real_batch_idx(R, rng, n, pair_share=0.5):
    """row indices of a real batch of n tiles: pair_share of them as ranking pairs (a pair is two consecutive entries,
    blurrier tile first), the rest single tiles. Returns (idx [n], npairs)"""
    npair = min(int(n * pair_share) // 2, len(R['pairs']))
    pr = R['pairs'][rng.integers(0, len(R['pairs']), npair)] if npair else np.zeros((0, 2), int)
    sing = rng.integers(0, len(R['D']), n - 2 * npair)
    return np.concatenate([pr.reshape(-1), sing]), npair


def real_loss(out, u, reg, npair):
    """regression NLL over the cells of the tiles with D >= REAL_D_MIN, plus the within-stack ranking loss: logistic on
    f(blurrier) - f(sharper) of the inverse-variance cell mean of mu over the first npair pairs (entries 2k, 2k + 1)"""
    mu, s, _ = head_split(out)
    cell = 0.5 * ((u[:, None, None] - mu) / torch.exp(s)) ** 2 + s
    w = reg.float()[:, None, None].expand_as(cell)
    nll = (cell * w).sum() / w.sum().clamp_min(1.0)
    rank = out.new_zeros(())
    if npair:
        f = frame_score(mu[: 2 * npair], s[: 2 * npair])
        rank = F.softplus(-(f[0::2] - f[1::2])).mean()
    return nll, rank


@torch.no_grad()
def validate_real(model, R, device, chunk=256):
    """metrics on a real split: v_rnll (masked NLL), v_rmae (|frame score - label| in log2 px, regression tiles),
    v_rpair (share of ranking pairs with the blurrier tile scored higher), v_rsd (mean predicted sd)"""
    n = len(R['D'])
    f = np.zeros(n, np.float32)
    nll = []
    sd = []
    for i in range(0, n, chunk):
        idx = np.arange(i, min(i + chunk, n))
        mu, s, _ = head_split(model(real_input(R, idx, device)))
        u, reg = real_label(R, idx, device)
        cell = 0.5 * ((u[:, None, None] - mu) / torch.exp(s)) ** 2 + s
        w = reg.float()[:, None, None].expand_as(cell)
        nll.append(((cell * w).sum() / w.sum().clamp_min(1.0)).item() * float(w.sum()))
        sd.append(torch.exp(s).mean().item())
        f[idx] = frame_score(mu, s).cpu().numpy()
    uu = np.log2(np.sqrt(R['D'].astype(np.float32) ** 2 + LABEL_FLOOR**2))
    reg = R['reg']
    out = {
        'v_rnll': float(sum(nll) / max(reg.sum() * 64, 1)),
        'v_rmae': float(np.abs(f - uu)[reg].mean()) if reg.any() else float('nan'),
        'v_rsd': float(np.mean(sd)),
    }
    pr = R['pairs']
    out['v_rpair'] = float((f[pr[:, 0]] > f[pr[:, 1]]).mean()) if len(pr) else float('nan')
    return out


# ------------------------------------------------------------------------------------------------------------------
# bundle


def load_bundle(path):
    """read manifest.json, src_*.npz and aux_*.npz of a bundle folder; returns (train src, val src, train aux list, val aux list,
    manifest). src dicts hold stacked arrays; aux lists hold one dict per burst"""
    with open(os.path.join(path, 'manifest.json')) as fh:
        man = json.load(fh)
    keys = ('g1', 'g2', 'black', 'a', 'b', 'iso', 'split')
    parts = {k: [] for k in keys}
    for name in man['src_shards']:
        z = np.load(os.path.join(path, name))
        for k in keys:
            parts[k].append(z[k])
    all_src = {k: np.concatenate(v) for k, v in parts.items()}
    tr = {k: v[all_src['split'] == 0] for k, v in all_src.items()}
    va = {k: v[all_src['split'] == 1] for k, v in all_src.items()}
    atr, ava = [], []
    for name in man.get('aux_shards', []):
        z = np.load(os.path.join(path, name))
        gp = {k: z[k] for k in ('g1', 'g2', 'black', 'a', 'b', 'mach')}
        (ava if int(z['split']) == 1 else atr).append(gp)
    return tr, va, atr, ava, man


def smoke_bundle(rng, n=12, size=160):
    """random-texture stand-in sources (band-limited noise images with edges) for --smoke without a bundle"""
    f = np.fft.fftfreq(size)
    rad = np.sqrt(f[:, None] ** 2 + f[None, :] ** 2)
    g = []
    for _ in range(2 * n):
        spec = (rng.standard_normal((size, size)) + 1j * rng.standard_normal((size, size))) / (rad + 0.02) ** 1.2
        im = np.fft.ifft2(spec).real
        im = (im - im.min()) / (im.max() - im.min())
        g.append((im * 8000 + 500).astype(np.uint16))
    g = np.array(g)
    src = {
        'g1': g[:n],
        'g2': g[n:],
        'black': np.full(n, 500, np.float32),
        'a': np.full(n, 0.9, np.float32),
        'b': np.full(n, 20.0, np.float32),
        'iso': np.full(n, 400.0, np.float32),
        'split': np.zeros(n, np.uint8),
    }
    return src, {k: v[:2] for k, v in src.items()}, [], [], {'note': 'smoke stand-in'}


# ------------------------------------------------------------------------------------------------------------------
# main


def export_onnx(model, path):
    """ONNX export with dynamic batch, height and width (input [N, 2, H, W], output [N, 3, H/8, W/8])"""
    model = model.cpu().eval()
    dummy = torch.zeros(1, 2, 96, 96)
    torch.onnx.export(
        model,
        dummy,
        path,
        input_names=['x'],
        output_names=['y'],
        dynamic_axes={'x': {0: 'n', 2: 'h', 3: 'w'}, 'y': {0: 'n', 2: 'h', 3: 'w'}},
        opset_version=17,
        dynamo=False,
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--bundle', help='bundle folder (manifest.json, src_*.npz, aux_*.npz); --smoke may omit it')
    ap.add_argument('--out', required=True, help='output folder (checkpoints, model.onnx, log.csv, summary.json)')
    ap.add_argument('--steps', type=int, default=20000)
    ap.add_argument(
        '--batch', type=int, default=64, help='tiles per step (windows are degraded twice: batch/2 windows)'
    )
    ap.add_argument('--lr', type=float, default=2e-3)
    ap.add_argument('--aux-weight', type=float, default=0.3, help='weight of the machine-label loss, 0 turns it off')
    ap.add_argument('--aux-groups', type=int, default=2, help='bursts per step in the machine-label loss')
    ap.add_argument('--real', help='run 2: folder with real_train/val/test.npz of prep_run2.py (real defocus tiles)')
    ap.add_argument(
        '--real-frac',
        type=float,
        default=0.5,
        help='share of every step (tiles and loss) that comes from the real pool',
    )
    ap.add_argument(
        '--pair-share', type=float, default=0.5, help='share of the real tiles of a step drawn as ranking pairs'
    )
    ap.add_argument(
        '--rank-weight', type=float, default=1.0, help='weight of the within-stack ranking loss of the real tiles'
    )
    ap.add_argument(
        '--init', help='start from these weights (best.pt or ckpt.pt of run 1: fine-tune); omit to start from scratch'
    )
    ap.add_argument('--device', default='auto', help='auto, cuda, mps or cpu')
    ap.add_argument(
        '--gen-device', default='same', help='device of the blur generator (same, or cpu when mps misses FFT ops)'
    )
    ap.add_argument('--threads', type=int, default=0, help='torch CPU threads, 0 = default')
    ap.add_argument('--seed', type=int, default=0)
    ap.add_argument('--val-every', type=int, default=500)
    ap.add_argument('--save-every', type=int, default=500)
    ap.add_argument('--smoke', action='store_true', help='tiny job, about a minute on CPU')
    a = ap.parse_args()
    if a.smoke:
        a.steps, a.batch, a.val_every, a.save_every = 30, 16, 15, 15
    if a.threads > 0:
        torch.set_num_threads(a.threads)
    dev = a.device
    if dev == 'auto':
        dev = 'cuda' if torch.cuda.is_available() else ('mps' if torch.backends.mps.is_available() else 'cpu')
    gdev = dev if a.gen_device == 'same' else a.gen_device
    os.makedirs(a.out, exist_ok=True)
    rng_boot = np.random.default_rng(a.seed)
    if a.bundle:
        tr, va, atr, ava, _man = load_bundle(a.bundle)
    elif a.smoke:
        tr, va, atr, ava, _man = smoke_bundle(rng_boot)
    else:
        raise SystemExit('--bundle is required (or --smoke)')
    nm = NoiseModel(tr['iso'], tr['a'], tr['b'])
    print(
        f'device {dev} (generator {gdev}), {len(tr["black"])} train / {len(va["black"])} val sources, '
        f'{len(atr)} / {len(ava)} machine-labelled bursts',
        flush=True,
    )
    real = load_real(a.real) if a.real else {}
    if a.real and 'train' not in real:
        raise SystemExit(f'--real {a.real}: real_train.npz not found')
    if real:
        print(
            'real pool: '
            + ', '.join(f'{k} {len(v["D"])} tiles / {len(v["pairs"])} pairs' for k, v in real.items())
            + f'; share {a.real_frac}',
            flush=True,
        )
    model = Tower().to(dev)
    if a.init:
        st0 = torch.load(a.init, map_location=dev, weights_only=False)
        model.load_state_dict(st0['model'] if 'model' in st0 else st0)
        print('initialised from', a.init, flush=True)
    print('parameters', sum(p.numel() for p in model.parameters()), flush=True)
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=1e-4)

    def sched(s):
        return (
            0.5 * (1 + math.cos(math.pi * min(s, a.steps) / a.steps)) * min(1.0, (s + 1) / 200 if not a.smoke else 1.0)
        )

    ck = os.path.join(a.out, 'ckpt.pt')
    step, best = 0, float('inf')
    if os.path.exists(ck):
        st = torch.load(ck, map_location=dev, weights_only=False)
        model.load_state_dict(st['model'])
        opt.load_state_dict(st['opt'])
        step, best = st['step'], st['best']
        print('resumed at step', step, flush=True)
    logp = os.path.join(a.out, 'log.csv')
    new_log = not os.path.exists(logp) or step == 0
    logf = open(logp, 'w' if new_log else 'a', newline='')
    cols = [
        'step',
        'lr',
        'loss',
        'nll',
        'bce',
        'rank',
        'arank',
        'ahuber',
        'v_nll',
        'v_mae',
        'v_pairacc',
        'v_sd',
        'v_machacc',
        'rnll',
        'rrank',
        'v_rnll',
        'v_rmae',
        'v_rpair',
        'v_rsd',
        'sec',
    ]
    lw = csv.DictWriter(logf, cols)
    if new_log:
        lw.writeheader()
    rng = np.random.default_rng([a.seed, step])
    t0 = time.time()
    model.train()
    while step < a.steps:
        for g in opt.param_groups:
            g['lr'] = a.lr * sched(step)
        share = a.real_frac if real else 0.0
        nreal = int(round(a.batch * share)) // 2 * 2
        nwin = max((a.batch - nreal) // 2, 1)  # the synthetic part keeps at least one window
        idx = rng.integers(0, len(tr['black']), nwin)
        x, u, mot = synth_batch(tr, idx, rng, nm, gdev, nwin)
        x, u, mot = x.to(dev), u.to(dev), mot.to(dev)
        loss, parts = synth_loss(model(x), u, mot, nwin)
        if nreal:
            ridx, npair = real_batch_idx(real['train'], rng, nreal, a.pair_share)
            ru, rreg = real_label(real['train'], ridx, dev)
            rnll, rrank = real_loss(model(real_input(real['train'], ridx, dev)), ru, rreg, npair)
            loss = (1.0 - share) * loss + share * (rnll + a.rank_weight * rrank)
            parts.update({'rnll': rnll.item(), 'rrank': rrank.item()})
        if a.aux_weight > 0 and atr:
            for gi in rng.integers(0, len(atr), a.aux_groups):
                al, ap_ = aux_loss(model, atr[int(gi)], dev)
                loss = loss + a.aux_weight * al / a.aux_groups
                parts.update(ap_)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        nn.utils.clip_grad_norm_(model.parameters(), 5.0)
        opt.step()
        step += 1
        row = {
            'step': step,
            'lr': opt.param_groups[0]['lr'],
            'loss': loss.item(),
            'sec': round(time.time() - t0, 1),
            **parts,
        }
        if step % a.val_every == 0 or step == a.steps:
            model.eval()
            row.update(validate(model, va, ava, nm, gdev if gdev != dev else dev, 6 if a.smoke else 40, 12345))
            if 'val' in real:
                row.update(validate_real(model, real['val'], dev))
            model.train()
            sel = (
                row['v_rnll'] if 'val' in real else row['v_nll']
            )  # the checkpoint is chosen on the real validation scenes
            if sel < best:
                best = sel
                torch.save(model.state_dict(), os.path.join(a.out, 'best.pt'))
            print({k: (round(v, 4) if isinstance(v, float) else v) for k, v in row.items()}, flush=True)
        lw.writerow(row)
        logf.flush()
        if step % a.save_every == 0 or step == a.steps:
            torch.save({'model': model.state_dict(), 'opt': opt.state_dict(), 'step': step, 'best': best}, ck)
    logf.close()
    if os.path.exists(os.path.join(a.out, 'best.pt')):
        model.load_state_dict(torch.load(os.path.join(a.out, 'best.pt'), map_location=dev))
    export_onnx(model, os.path.join(a.out, 'model.onnx'))
    model.to(dev).eval()
    final = {k: validate_real(model, real[k], dev) for k in ('val', 'test') if k in real}
    with open(os.path.join(a.out, 'summary.json'), 'w') as fh:
        json.dump(
            {
                'steps': step,
                'best_val_nll': best,
                'real_best_weights': final,
                'args': vars(a),
                'device': dev,
                'seconds': round(time.time() - t0, 1),
            },
            fh,
            indent=1,
        )
    print('done; wrote', a.out, flush=True)


if __name__ == '__main__':
    main()
