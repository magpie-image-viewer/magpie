"""Check that raterkit reproduces round 7 from its own rows: python repro.py <round-7 folder> <output folder>

Builds a round from the strata of the round-7 folder (its rows in their order, no shuffle, exclusion off, an empty temporary
registry) and compares with the round-7 files, read only: items.json (idx, id, x of every item) and img/<n>_x.jpg byte for byte.
The round-7 folder is never written. Exit code 0 when everything is equal.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..'))
sys.path.insert(0, HERE)

from raterkit import config, items  # noqa: E402
from rows import load_rows  # noqa: E402


def main():
    src, out = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
    if os.path.commonpath([src, out]) == src:
        raise SystemExit('the output folder must not be inside the round-7 folder')
    raw = config.read_file(os.path.join(HERE, 'round.toml'))
    raw.update(dir=out, seed=None, exclusion='allow')
    cfg = config.normalise(raw)
    reg = out + '.registry.csv'
    if os.path.isfile(reg):
        os.remove(reg)
    items.build(load_rows(src), cfg, force=True, registry=reg)
    import json

    a = json.load(open(os.path.join(src, 'items.json')))['items']
    b = json.load(open(os.path.join(out, 'items.json')))['items']
    bad = 0
    if len(a) != len(b):
        print('item count differs: %d vs %d' % (len(a), len(b)))
        bad += 1
    for x, y in zip(a, b):
        for k in ('idx', 'id', 'x'):
            if x.get(k) != y.get(k):
                print('items.json differs at idx %s key %s: %r vs %r' % (x['idx'], k, x.get(k), y.get(k)))
                bad += 1
        extra = sorted(set(x) - set(y))
        if extra and x['idx'] == 0:
            print('round-7 items carry extra keys the kit does not write for this round: %s' % extra)
    same = 0
    for x in a:
        p, q = os.path.join(src, 'img', '%d_x.jpg' % x['idx']), os.path.join(out, 'img', '%d_x.jpg' % x['idx'])
        if open(p, 'rb').read() == open(q, 'rb').read():
            same += 1
        else:
            print('crop %d_x.jpg differs' % x['idx'])
            bad += 1
    print('crops byte-equal: %d / %d; problems: %d' % (same, len(a), bad))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
