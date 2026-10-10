# THROWAWAY spike code (RAW-only at high noise, 2026-10-11). Not runtime. numpy only.
"""RAW v2 state (rawdetail_v2.features_v2, frame's own noise) of the frames the label checks need: burst 660, the spot 9 round
and the round 7 frames the No-Edge Rule dropped. Writes $FUSCAL_OUT/v2.csv: set, file, state, z_REF, z_B2, r2post_v2, noise_a.
Usage: m3_v2.py"""

import csv
import os

import rawdetail_v2 as R

SC = os.environ['MAGPIE_SCRATCH']
OUT = os.environ['FUSCAL_OUT']


def rd(p):
    return list(csv.DictReader(open(p, newline='')))


def box_of(s):
    return tuple(int(float(v)) for v in s.replace('(', '').replace(')', '').split(','))


def jobs():
    L660 = os.path.join(SC, 'rawonly', 'links660')
    import json

    c = json.load(open(os.path.join(SC, 'rawonly', 'state660', 'cache.json')))
    for v in c.values():
        yield '660', v['file'], os.path.join(L660, v['file']), box_of(v['af_boxes']), v['iso'], v.get('fnum')
    for r in rd(os.path.join(SC, 'spot9', 'round', 'strata.csv')):
        yield 'spot9', r['file'], r['source'], box_of(r['box']), float(r['iso']), None
    p7 = {(r['file'], r['datetime']): r for r in rd(os.path.join(SC, 'rater7', 'work', 'pool7.csv'))}
    for r in rd(os.path.join(SC, 'rater7', 'strata.csv')):
        q = p7.get((r['file'], r['datetime']))
        if q is None or q['noedge'] != 'True':
            continue
        yield (
            'r7ne',
            r['file'],
            os.path.join(SC, 'rater7', 'work', 'links', r['tag'], r['file']),
            box_of(r['box']),
            float(r['iso']),
            None,
        )


def main():
    rows = []
    for s, f, path, box, iso, fn in jobs():
        try:
            o = R.features_v2(path, box, iso=iso, fnum=fn)
            rows.append([s, f, o['state'], o['z_REF'], o['z_B2'], o['r2post_v2'], o['noise_a']])
        except Exception as e:  # noqa
            rows.append([s, f, 'err:' + str(e)[:40], '', '', '', ''])
        print(rows[-1], flush=True)
    with open(os.path.join(OUT, 'v2.csv'), 'w', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(['set', 'file', 'state', 'z_REF', 'z_B2', 'r2post_v2', 'noise_a'])
        w.writerows(rows)


if __name__ == '__main__':
    main()
