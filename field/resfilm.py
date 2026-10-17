# SPDX-License-Identifier: GPL-3.0-or-later
"""ResFiLM: Deep Neural Sharpness Ranker for Canon EOS R5 Mark II RAW Bursts (proposed; retired and always off since the Region-Balanced Band Ladder replaced it, 2026-10-17).
Pure NumPy and ONNX Runtime CPU inference for high-noise bursts with camera-independent measured RAW noise
gating (Ln >= 0.60, GATE_LN0 = 0.60). Conditions on sensor noise parameters (a, b) via FiLM layers and pools
spatial features via heteroscedastic precision pooling, predicting a residual refinement over Band Ladder.
It is off by default: it was trained on one body's tripod focus sweeps, its gain over Band Ladder is not significant and
its weight and scale are not fitted. With it off no frame gets an rf shift (field/regdetail.py apply)."""

import math
import os
import threading

import numpy as np

from field import bandladder

RF_V = 'rf1'  # version of ResFiLM architecture and weights
MODEL_NAME = 'resfilm_nano.onnx'
NUM_THREADS = 4

# Gating matching Band Ladder regime
GATE_LN0 = 0.60  # Ln at which neural refinement starts
GATE_LNW = 0.25  # Ln ramp width (full weight at Ln >= 0.85)
W_TERM = 2.00  # Logit shift scaling factor at full gate
TERM_SCALE = 0.25  # Normalizing scale for neural delta
TERM_MIN, TERM_MAX = -0.5, 0.5

HALF_TAPS = 4
OFFSET = (0.5, 0.5)

_ranker = None
_lock = threading.Lock()


def get_model_path():
    """Resolves the absolute path to resfilm_nano.onnx."""
    try:
        from . import paths

        p = paths.models() / MODEL_NAME
        if p.is_file():
            return str(p)
    except Exception:
        pass
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, 'models', MODEL_NAME)


def available():
    """Returns (True, '') if onnxruntime is installed and model file exists."""
    try:
        import onnxruntime  # noqa: F401
    except ImportError:
        return False, 'onnxruntime not installed'
    path = get_model_path()
    if not os.path.isfile(path):
        return False, f'model file {MODEL_NAME} missing'
    return True, ''


def enabled():
    """Always False since the Region-Balanced Band Ladder (bandladder.BL_V rb1) replaced ResFiLM (owner decision 2026-10-17): the
    module stays as a record, but its Band Ladder input and its z-score floor are the old zone reading, so it must not run."""
    return False


def why_off():
    """Explains why ResFiLM is disabled."""
    return 'replaced by the Region-Balanced Band Ladder (MAGPIE_RESFILM no longer turns it on)'


def get_ranker():
    """Returns the singleton ResFiLMRanker instance, initializing lazily under a lock."""
    global _ranker
    if _ranker is None:
        with _lock:
            if _ranker is None:
                model_path = get_model_path()
                _ranker = ResFiLMRanker(model_path=model_path, num_threads=NUM_THREADS)
    return _ranker


def weight_at(ln):
    """ResFiLM weight ramp matching Band Ladder: 0 below GATE_LN0, W_TERM at GATE_LN0 + GATE_LNW."""
    ln = np.asarray(ln, float)
    w = W_TERM * np.clip((np.where(np.isfinite(ln), ln, -np.inf) - GATE_LN0) / GATE_LNW, 0.0, 1.0)
    return float(w) if w.ndim == 0 else w


def bl_zscore(bl):
    """Band Ladder scores of one burst as z-scores, the input the network was trained on. A frame without a reading (NaN)
    takes the burst median of the others (0.0 when none has one): bl is a sum of logs on an absolute scale, so 0.0 is not
    neutral. The spread is floored at bandladder.NOISE_SD, the noise-only sd of a Band Ladder reading, so a flat burst
    (or two frames) does not turn measurement noise into whole-sd differences. -> float array like bl"""
    bl = np.array(bl, float)
    fin = np.isfinite(bl)
    bl[~fin] = float(np.median(bl[fin])) if fin.any() else 0.0
    return (bl - bl.mean()) / max(float(bl.std()), bandladder.NOISE_SD)


def burst_term(rf_delta):
    """Normalizes neural delta into bounded logit shift term."""
    r = np.asarray(rf_delta, float) / TERM_SCALE
    return np.where(np.isfinite(r), np.clip(r, TERM_MIN, TERM_MAX), 0.0)


def _half_shift_taps(s, n=HALF_TAPS):
    m = np.arange(-n + 1, n + 1, dtype=np.float64)
    x = s - m
    h = np.sinc(x) * np.sinc(x / n)
    return m.astype(int), h / h.sum()


def _shift_axis(P, s, axis):
    m, h = _half_shift_taps(s)
    pad = [(0, 0), (0, 0)]
    pad[axis] = (HALF_TAPS, HALF_TAPS)
    P_pad = np.pad(P, pad, mode='reflect')
    out = np.zeros_like(P, dtype=np.float64)
    for shift, weight in zip(m, h):
        rolled = np.roll(P_pad, -shift, axis=axis)
        sl = [slice(None), slice(None)]
        sl[axis] = slice(HALF_TAPS, HALF_TAPS + P.shape[axis])
        out += weight * rolled[tuple(sl)]
    return out


def _box_mean(x, r):
    k = 2 * r + 1
    p = np.pad(x, r, mode='reflect')
    c = np.pad(np.cumsum(np.cumsum(p, 0), 1), ((1, 0), (1, 0)))
    return (c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / (k * k)


def compute_physical_raw_input(G1, G2, a, b):
    """Constructs 4-channel physically stabilized RAW tensor (240x240) from 270x270 input."""
    g2s = _shift_axis(_shift_axis(G2, -OFFSET[0], 0), -OFFSET[1], 1)
    m1, m2 = _box_mean(G1, 3), _box_mean(g2s, 3)
    m = np.maximum(0.5 * (m1 + m2), 0.0)
    var = np.maximum(a * m + b, 1e-3)
    sd = np.sqrt(var)

    # Ch 0 & 1: Bayer residuals (z-scores above photon shot noise)
    c0 = (G1 - m1) / sd
    c1 = (g2s - m2) / sd

    # Ch 2: Unbiased Quincunx Laplacian Energy
    g1_pad = np.pad(G1, 1, mode='reflect')
    g1_mean = 0.25 * (g1_pad[:-2, :-2] + g1_pad[:-2, 1:-1] + g1_pad[1:-1, :-2] + g1_pad[1:-1, 1:-1])
    delta_q = G2.astype(np.float64) - g1_mean
    c2 = (delta_q**2 - 1.25 * var) / var

    # Ch 3: Weber-Anscombe log-SNR luminance plane
    c3 = np.log1p(m / sd)

    chans = [c0, c1, c2, c3]
    crop = np.stack(chans)[:, 15:255, 15:255].astype(np.float32)
    return crop


def compute_z_noise(iso, a, b, mean_signal):
    """4D physical noise conditioning vector."""
    snr = mean_signal / math.sqrt(max(a * mean_signal + b, 1e-3))
    z0 = math.log10(max(iso, 100) / 100.0) / 3.0
    z1 = math.log10(max(a, 0.1) / 0.5) / 3.0
    z2 = math.log10(max(b, 1.0) / 10.0) / 4.0
    z3 = math.log10(max(snr, 0.1)) / 2.0
    return np.array([z0, z1, z2, z3], dtype=np.float32)


class ResFiLMRanker:
    """Production ONNX Runtime CPU wrapper for Magpie-ResFiLM-Nano."""

    def __init__(self, model_path=None, num_threads=NUM_THREADS):
        if model_path is None:
            model_path = get_model_path()

        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = num_threads
        opts.inter_op_num_threads = 1
        opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

        self.session = ort.InferenceSession(model_path, opts, providers=['CPUExecutionProvider'])

    def rank_burst(self, g1_crops, g2_crops, noise_params, iso, bl_scores):
        """Ranks an entire burst of RAW frames.

        Args:
            g1_crops: list of (270, 270) float32/uint16 Green1 Bayer planes
            g2_crops: list of (270, 270) float32/uint16 Green2 Bayer planes
            noise_params: list of (a, b) photon shot & read noise parameters per frame
            iso: integer ISO value
            bl_scores: list of float Band Ladder heuristic scores per frame

        Returns:
            scores: numpy array of final neural sharpness scores [B]
            ranks: 0-indexed ranking order (best frame at rank 0)
        """
        B = len(g1_crops)
        assert B == len(g2_crops) == len(noise_params) == len(bl_scores), 'Batch size mismatch'
        if B == 0:
            return np.empty(0, dtype=np.float32), np.empty(0, dtype=int)

        # 1. Normalize Band Ladder scores within burst
        bl_rel = bl_zscore(bl_scores).astype(np.float32)
        bl_input = bl_rel[:, None]  # [B, 1]

        # 2. Extract 4-channel tensors and 4D noise vectors
        x_list = []
        z_list = []
        for i in range(B):
            a, b = float(noise_params[i][0]), float(noise_params[i][1])
            m = float(np.mean(g1_crops[i]))
            x_crop = compute_physical_raw_input(g1_crops[i], g2_crops[i], a, b)
            z_n = compute_z_noise(iso, a, b, m)
            x_list.append(x_crop)
            z_list.append(z_n)

        x_batch = np.stack(x_list, axis=0)  # [B, 4, 240, 240]
        z_batch = np.stack(z_list, axis=0)  # [B, 4]

        # 3. ONNX inference
        outputs = self.session.run(None, {'x': x_batch, 'z_noise': z_batch, 'bl_rel': bl_input})
        scores = outputs[0]  # [B]

        # 4. Descending order ranking (highest sharpness first -> rank 0)
        order = np.argsort(-scores)
        ranks = np.empty_like(order)
        ranks[order] = np.arange(len(order))
        return scores, ranks
