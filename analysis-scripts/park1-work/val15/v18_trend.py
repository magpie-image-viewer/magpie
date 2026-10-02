"""Held by session half and third, per type (both TS), from prim_val15.csv (primary outcomes)."""

import csv

r = [x for x in csv.DictReader(open('prim_val15.csv')) if int(x['flight']) >= 5]
for lab, parts in (('halves', ((5, 44), (45, 84))), ('thirds', ((5, 30), (31, 57), (58, 84)))):
    for sc, nm in (('1', 'slow'), ('2', 'medium')):
        out = []
        for lo, hi in parts:
            v = [int(x['held']) for x in r if x['scen'].startswith(sc) and lo <= int(x['flight']) <= hi]
            out.append('%d-%d: %d/%d (%.0f%%)' % (lo, hi, sum(v), len(v), 100 * sum(v) / len(v)))
        print('%-7s %-7s %s' % (lab, nm, '   '.join(out)))
