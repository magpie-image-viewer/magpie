"""web/tests/nrf_canary.py - the draws web/engine/nrfdraws.h reproduces against numpy's: the standard-normal float32 draws
of field/rawcrop.py noise_patches (default_rng(NRF_SEED), the NRF_V levels x 4 planes x (NRF_PATCH / 2) squared, in
that order). Exit 0 when their hash is the one the engine was checked against; a new numpy whose generator changes
the draws changes the native Noise Range Floor, and nrfdraws.h must follow it.
    python web/tests/nrf_canary.py"""

import hashlib
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from field import rawcrop

SHA16 = '43a8c473ac86911b'  # sha256 of the draws' float32 bytes, the first 16 hex digits (numpy 2.5.4)

rng = np.random.default_rng(rawcrop.NRF_SEED)
side = rawcrop.NRF_PATCH // 2
z = np.concatenate([rng.standard_normal((side, side), np.float32).ravel() for _ in range(len(rawcrop.NRF_V) * 4)])
got = hashlib.sha256(z.tobytes()).hexdigest()[:16]
print(f'{z.size} draws, numpy {np.__version__}: sha {got}', 'ok' if got == SHA16 else f'CHANGED (engine has {SHA16})')
sys.exit(0 if got == SHA16 else 1)
