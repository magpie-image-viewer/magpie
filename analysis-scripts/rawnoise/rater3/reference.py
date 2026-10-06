# THROWAWAY research code (RAW noise spike, round-3 phone rater, 2026-10-06). Not runtime code.
"""The common reference of the rater's ranks: content tiles (256 px grid tiles, same definition as the items' tiles)
drawn from reference frames, ranked within ISO band. Every reading of every tile is ranked against the same tiles,
so a rank means "this share of the reference tiles of the band reads lower"; verdict cuts 0.67 / 0.33 (readings.py)."""

import json
import math

import numpy as np


class Ranker:
    def __init__(self, tiles, ids):
        """tiles: the reference records (band, rec); only content tiles (rec['c'] == 1) with a score count"""
        s = {}
        for t in tiles:
            if not t['rec']['c']:
                continue
            for i in ids:
                v = t['rec'].get(i)
                if v is not None and math.isfinite(v):
                    s.setdefault((t['band'], i), []).append(v)
        self.s = {k: np.sort(np.asarray(v, float)) for k, v in s.items()}

    def count(self, band, i):
        return len(self.s.get((band, i), []))

    def rank(self, band, i, x):
        """percentile rank of x among the reference scores of the band (average rank of ties), in [0, 1]; None when x
        is missing or the band has too few reference tiles"""
        a = self.s.get((band, i))
        if x is None or a is None or len(a) < 20 or not math.isfinite(x):
            return None
        lo, hi = np.searchsorted(a, x, 'left'), np.searchsorted(a, x, 'right')
        return float((lo + hi) / 2.0 / len(a))

    def ranks(self, band, i, arr):
        """ranks of an array of scores (nan stays nan)"""
        out = np.full(arr.shape, np.nan)
        for k, x in np.ndenumerate(arr):
            r = self.rank(band, i, float(x)) if np.isfinite(x) else None
            if r is not None:
                out[k] = r
        return out


def load(path, ids):
    return Ranker(json.load(open(path))['tiles'], ids)
