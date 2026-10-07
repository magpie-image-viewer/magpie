# THROWAWAY research code (RAW noise spike, round-4 phone rater, 2026-10-07). Not runtime code. Raw files read only.
"""Worker initializer of the round-4 tile stage: rater3's tilejob with a Measurer that reads a frame from the `path` of its
items.json entry (round-4 frames may lie outside the raw root, on an external drive) and falls back to the raw root."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import registry4  # noqa: F401  (the extra readings must be known in every worker)
import tilejob


def patch_measurer():
    """make measure.Measurer.path_of return the item's own `path` when it has one"""
    import measure

    old = measure.Measurer.path_of

    def path_of(self, rel):
        p = self.items[rel].get('path')
        return p if p and os.path.isfile(p) else old(self, rel)

    measure.Measurer.path_of = path_of


def init_worker(work, base):
    patch_measurer()
    tilejob.init_worker(work, base)
