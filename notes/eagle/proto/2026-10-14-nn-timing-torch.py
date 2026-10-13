"""PROTOTYPE, not runtime code.

Feasibility timing only (random weights, random input, no data, no training run): one forward + backward +
SGD step of the proposed tower on a batch of 64 x 64 plane px tiles, PyTorch CPU. Run with the export
venv's Python (launch.py's ultralytics environment, which already holds CPU torch).
"""

import time
import torch
import torch.nn as nn

TOWER = [(2, 16, 1), (16, 24, 1), (24, 32, 2), (32, 32, 1), (32, 48, 2), (48, 48, 1), (48, 64, 2)]


def tower():
    layers = []
    for i, o, s in TOWER:
        layers += [nn.Conv2d(i, o, 3, s, 1), nn.ReLU()]
    layers += [nn.Conv2d(64, 32, 1), nn.ReLU(), nn.Conv2d(32, 3, 1)]
    return nn.Sequential(*layers)


def main():
    torch.manual_seed(0)
    for th in (8, 16):
        torch.set_num_threads(th)
        net = tower()
        opt = torch.optim.Adam(net.parameters(), 1e-3)
        x = torch.randn(128, 2, 64, 64)
        y = torch.randn(128, 3, 8, 8)
        for k in range(8):
            if k == 3:
                t0 = time.perf_counter()
            opt.zero_grad()
            loss = ((net(x) - y) ** 2).mean()
            loss.backward()
            opt.step()
        dt = (time.perf_counter() - t0) / 5
        print(
            f'threads {th}: {dt * 1e3:.0f} ms per step of 128 tiles, {128 / dt:.0f} tiles/s, '
            f'params {sum(p.numel() for p in net.parameters())}'
        )


if __name__ == '__main__':
    main()
