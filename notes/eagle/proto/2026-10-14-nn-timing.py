"""PROTOTYPE, not runtime code.

Feasibility timing for the small blur network of notes/2026-10-14-nn-sharpness-design.md.
Forward pass of the proposed tower (random weights) in plain numpy, im2col + matmul, float32.
It answers two questions only: how many parameters the tower has, and what one forward pass of a
pair crop (240 x 240 plane px = 480 sensor px) and of a large AF box (384 x 384 plane px) costs
on this CPU in numpy. No training, no real data.

Input: 2 channels (G1 and G2 shifted onto G1, both noise-normalised: (P - local mean) / sqrt(a m + b)),
units: noise sd. Output grid: one cell per 8 plane px with 3 numbers (log2 D, log sd, motion logit).
"""

import time
import numpy as np

# (in, out, stride) of each 3x3 conv layer, ReLU after each
TOWER = [(2, 16, 1), (16, 24, 1), (24, 32, 2), (32, 32, 1), (32, 48, 2), (48, 48, 1), (48, 64, 2)]
HEAD = [(64, 32), (32, 3)]  # 1x1 convs


def init(rng):
    """He-initialised weights: list of (W [out, in*9], bias [out]) and the head 1x1 layers."""
    conv = [
        (rng.standard_normal((o, i * 9), dtype=np.float32) * np.sqrt(2 / (i * 9)), np.zeros(o, np.float32))
        for i, o, _ in TOWER
    ]
    head = [(rng.standard_normal((o, i), dtype=np.float32) * np.sqrt(2 / i), np.zeros(o, np.float32)) for i, o in HEAD]
    return conv, head


def n_params(conv, head):
    return sum(W.size + b.size for W, b in conv + head)


def im2col3(x, stride):
    """x [C, H, W] -> columns [C*9, H'*W'] of the 3x3 neighbourhoods (zero padding 1), output stride `stride`."""
    C, H, W = x.shape
    xp = np.pad(x, ((0, 0), (1, 1), (1, 1)))
    Ho, Wo = (H + stride - 1) // stride, (W + stride - 1) // stride
    cols = np.empty((C, 9, Ho, Wo), np.float32)
    for dy in range(3):
        for dx in range(3):
            cols[:, dy * 3 + dx] = xp[:, dy : dy + H : stride, dx : dx + W : stride][:, :Ho, :Wo]
    return cols.reshape(C * 9, Ho * Wo), Ho, Wo


def forward(x, conv, head):
    """x [2, H, W] -> [3, H/8, W/8]; FLOP count returned with the result."""
    flops = 0
    for (W, b), (_, o, s) in zip(conv, TOWER):
        cols, Ho, Wo = im2col3(x, s)
        y = W @ cols + b[:, None]
        flops += 2 * W.shape[0] * W.shape[1] * cols.shape[1]
        x = np.maximum(y, 0).reshape(o, Ho, Wo)
    C, Ho, Wo = x.shape
    h = x.reshape(C, -1)
    for k, (W, b) in enumerate(head):
        h = W @ h + b[:, None]
        flops += 2 * W.size * h.shape[1]
        if k < len(head) - 1:
            h = np.maximum(h, 0)
    return h.reshape(-1, Ho, Wo), flops


def main():
    rng = np.random.default_rng(0)
    conv, head = init(rng)
    print('params', n_params(conv, head))
    for side in (240, 384):
        x = rng.standard_normal((2, side, side), dtype=np.float32)
        forward(x, conv, head)  # warm-up
        t = []
        for _ in range(5):
            t0 = time.perf_counter()
            out, fl = forward(x, conv, head)
            t.append(time.perf_counter() - t0)
        tm = float(np.median(t))
        print(
            f'side {side} plane px: out {out.shape}, {fl / 1e9:.2f} GFLOP, {tm * 1e3:.1f} ms, {fl / tm / 1e9:.1f} GFLOP/s'
        )


if __name__ == '__main__':
    main()
