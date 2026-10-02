"""Batch 7: perched geometry of the flights around the start of the TS -2 twig block (flight 63 at 786 mm)."""

from vlib import *

rows = load('batch7')
fls = flights_by_time(rows)
for k in (62, 63, 64):
    fl = fls[k - 1]
    zs = [(d['file'], d['t_ms'], d['z_head_mm'], d['screen_turn'], d['bird_px']) for d in fl if d['t_ms'] < 0]
    print(
        'flight',
        k,
        'TS',
        fl[0]['TS'],
        'twigs',
        any((d['occl'] or 0) > 0 for d in fl),
        'n perched',
        len(zs),
        '(file, t_ms, z_head, turn, bird_px):',
        zs[:2],
        zs[-1:],
    )
