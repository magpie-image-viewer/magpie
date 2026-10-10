"""Rows of round 7 for raterkit.items.build, read from a built round-7 folder (strata.csv and work/links, read only).

A round script normally makes its rows from a pool (see ../../README.md); this one turns the strata of an existing round back
into rows so that the kit can be checked against it (repro.py). Every column of strata.csv that is not an identity column goes
into the hidden `strata` fields.
"""

import csv
import os

IDENT = {'idx', 'id', 'file', 'datetime', 'burst', 'box', 'orientation', 'tag'}  # columns that are row keys, not strata


def load_rows(d):
    """rows (dicts for items.build) of the round folder d, in the order of its strata.csv"""
    out = []
    with open(os.path.join(d, 'strata.csv'), newline='') as f:
        for r in csv.DictReader(f):
            out.append(dict(
                source=os.path.join(d, 'work', 'links', r['tag'], r['file']),
                file=r['file'], datetime=r['datetime'], burst=r['burst'], box=r['box'], orientation=r['orientation'],
                strata={k: v for k, v in r.items() if k not in IDENT},
            ))  # fmt: skip
    return out
