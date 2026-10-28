# SPDX-License-Identifier: GPL-3.0-or-later
"""Border Taper *(proposed, experimental, off by default)*: the collaborator's F5 (notes/eagle/2026-10-28-edge-fourier-findings.md
4.6; owner, 2026-10-28: "Implement Floor cliff, H1-a, F5 (I'll check it on the moving subjects a bit later)").

A fixed AF box on a moving subject can catch a high-contrast outline at its border (Edge Capture, debug pair R52_0504 / R52_0505:
the background crest in focus at the box edge, the eye inside it out of focus), and Box Edges and RAW Edge Width then read the
outline. The taper leans both readings to the box centre with a separable Tukey weight w(y, x) = w(u_y) w(u_x),
w(u) = W_MIN + (1 - W_MIN) tukey_ALPHA(u), u = (px + 0.5) / box side (taper regions [0, ALPHA / 2] and [1 - ALPHA / 2, 1]):
  - Box Edges (sharplib sharp_measure_tiles_tp): the selection key |grad Y| of every candidate pixel of the 120 and 240 px tile
    passes is multiplied by w, so the top-10 % edge pixels of a tile lean to the centre; the tile values are unweighted.
  - RAW Edge Width (rawedge.read_numpy): the detection z of both green planes is multiplied by w before the threshold, and each
    block's cross energies are summed with w as the pixel weight.
No pixel is dropped (W_MIN > 0), so a box never loses its last tile to the taper.

ALPHA and W_MIN are the collaborator's values, chosen with the one debug pair R52_0504 / R52_0505 (not derived from the AF-box
placement error, eagle's review 2026-10-28): UNVALIDATED on moving subjects, the case it is for. MODE (MAGPIE_BORDER_TAPER) is
'off' (shipped) or 'on'; 'on' puts '+tp' on rawgate.GATE_V and af_field.CACHE_V (tag()), so its rows never mix with the shipped
ones, needs a sharplib with sharp_measure_tiles_tp, and reads RAW Edge Width through the numpy reference (slower)."""

import os

import numpy as np

ALPHA = 0.25  # share of each box side in the two taper regions together (the collaborator's F5 value)
W_MIN = 0.15  # weight at the box border, so no pixel drops out (the collaborator's F5 value)
MODES = ('off', 'on')


def _mode():
    """MODE from MAGPIE_BORDER_TAPER: unset or empty is 'off'; '1', 'on', 'true' are 'on'; anything else is an error"""
    v = (os.environ.get('MAGPIE_BORDER_TAPER') or '').strip().lower()
    if v in ('', '0', 'off', 'false'):
        return 'off'
    if v in ('1', 'on', 'true'):
        return 'on'
    raise ValueError(f'MAGPIE_BORDER_TAPER={v!r}: use off or on')


MODE = _mode()
ON = MODE == 'on'


def tag():
    """'' when off (shipped), '+tp' when on (the suffix of rawgate.GATE_V and af_field.CACHE_V)"""
    return '+tp' if ON else ''


def weights_1d(n, alpha=ALPHA, w_min=W_MIN):
    """the taper weights of n samples along one box side, float64 array: w_min + (1 - w_min) tukey_alpha((i + 0.5) / n)
    (the same formula as sharplib's sharp_measure_tiles_tp)"""
    u = (np.arange(n, dtype=float) + 0.5) / max(n, 1)
    a2 = 0.5 * alpha
    r = np.ones(n)
    lo, hi = u < a2, u > 1.0 - a2
    r[lo] = 0.5 * (1.0 - np.cos(np.pi * u[lo] / a2))
    r[hi] = 0.5 * (1.0 - np.cos(np.pi * (1.0 - u[hi]) / a2))
    return w_min + (1.0 - w_min) * r


def weights_2d(h, w, alpha=ALPHA, w_min=W_MIN):
    """the separable taper weights of an h x w box, float64 array (rows, cols)"""
    return np.outer(weights_1d(h, alpha, w_min), weights_1d(w, alpha, w_min))
