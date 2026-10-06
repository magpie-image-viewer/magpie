# THROWAWAY research code (RAW noise spike, round-3 phone rater, 2026-10-06). Not runtime code. Raw files read only.
"""Worker jobs of the rater's tile stage: the registry readings of 256 px tiles (the same 256 px grid as
picker/grid.py), raw scores only (ranks come later from the common reference)."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'picker'))
sys.path.insert(0, HERE)
import grid
import registry


def init_worker(work, base):
    grid.init_worker(work, base)  # lower priority, one Measurer per process


def row_job(job):
    """(rel, idx, row, W, H) -> dict(idx, row, tiles): the records of the tiles of tile row `row` of the frame"""
    rel, idx, row, W, H = job
    nx, ny, x0, y0 = grid.geometry(W, H)
    tiles = []
    for c in range(nx):
        bx, by = x0 + c * grid.TILE, y0 + row * grid.TILE
        tiles.append(registry.tile_record(grid._M.measure_box(rel, (bx, by, bx + grid.TILE, by + grid.TILE))))
    return dict(idx=idx, row=row, tiles=tiles)


def box_job(job):
    """(rel, idx, boxes) -> dict(idx, boxes, tiles): the records of the listed boxes of one frame"""
    rel, idx, boxes = job
    return dict(idx=idx, boxes=boxes, tiles=[registry.tile_record(grid._M.measure_box(rel, tuple(b))) for b in boxes])


def v3_job(job):
    """(rel, idx, boxes) -> dict(idx, vals): the RAW v3 scores {variant: value or None} of the listed boxes of one frame; the
    frame's bundle is built once (Measurer cache)"""
    import v3

    rel, idx, boxes = job
    return dict(idx=idx, vals=[v3.scores(grid._M, rel, tuple(b)) for b in boxes])
