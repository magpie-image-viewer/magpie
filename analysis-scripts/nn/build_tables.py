"""RESEARCH SCRIPT, not runtime code: build the eval.py test tables G (854 human-graded set) and N (near-miss set).

  python analysis-scripts/nn/build_tables.py --af-frames <af_field frames.csv> --out <tables dir>

Label sources (HUMAN grades, never agent labels):
  G  the `grade` column of the scratch copy merged_v2.csv of the 854-frame study table (the user's own grades).
  N  `user_grade` of analysis-scripts/testsets/noise_bands.json near_miss bursts (the user's own ratings, rate-viewer
     session 2026-10-12); frames graded motion / nosubject are not focus grades and are left out.
p is `mg_p` of an af_field.py frames.csv run with the current model (merged11 p, blank when the model gives none: no edge).
Box frame: x0..y1 of merged_v2.csv and box_cx / box_cy / box_w / box_h of af_field frames.csv are the same box, in
embedded-JPEG px (x0 = box_cx - box_w / 2), i.e. the frame field/rawfeat.py box_window() takes (sensor = JPEG px + crop_left /
crop_top). eval.py adds the crop offset of rawcrop.info() to the centre, which is that same mapping.
"""

import argparse
import csv
import json
import os

COLS = ['path', 'burst', 'iso', 'grade', 'p', 'box_cx', 'box_cy', 'box_w', 'box_h']


def main():
    data = os.environ.get('MAGPIE_DATA', '')
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--af-frames', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--merged-v2', default=os.path.join(data, '_scratch', 'rawnoise', 'merged854', 'merged_v2.csv'))
    ap.add_argument(
        '--near-miss',
        default=os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'testsets', 'noise_bands.json'),
    )
    ap.add_argument('--raws', default=os.environ.get('MAGPIE_RAWS', ''))
    a = ap.parse_args()
    af = {(r['dir'], r['file']): r for r in csv.DictReader(open(a.af_frames, newline=''))}
    os.makedirs(a.out, exist_ok=True)

    g = []
    nop = 0
    for m in csv.DictReader(open(a.merged_v2, newline='')):
        r = af.get((m['dir'], m['file']))
        p = r['mg_p'] if r else ''
        nop += not p
        x0, y0, x1, y1 = (float(m[k]) for k in ('x0', 'y0', 'x1', 'y1'))
        g.append([m['path'], m['group'], m['iso'], m['grade'], p, (x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0])
    with open(os.path.join(a.out, 'G.csv'), 'w', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(COLS)
        w.writerows(g)
    print(f'G: {len(g)} rows, {len({r[1] for r in g})} bursts, {nop} without merged11 p (no edge or not in the af run)')

    n, skipped = [], {'no_grade': 0, 'not_focus': 0, 'no_box': 0, 'no_p': 0}
    for b in json.load(open(a.near_miss))['near_miss']['bursts']:
        for f in b['frames']:
            gr = f.get('user_grade')
            if gr is None:
                skipped['no_grade'] += 1
                continue
            if gr not in ('sharp', 'slight', 'soft', 'verysoft'):
                skipped['not_focus'] += 1
                continue
            d, fn = os.path.basename(os.path.dirname(f['path'])), os.path.basename(f['path'])
            r = af.get((d, fn))
            if r is None or not r['box_cx']:
                skipped['no_box'] += 1
                continue
            if not r['mg_p']:
                skipped['no_p'] += 1
                continue
            path = os.path.join(a.raws, f['path']) if a.raws else f['path']
            n.append([path, b['id'], r['iso'], gr, r['mg_p'], r['box_cx'], r['box_cy'], r['box_w'], r['box_h']])
    with open(os.path.join(a.out, 'N.csv'), 'w', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(COLS)
        w.writerows(n)
    print(
        f'N: {len(n)} rows, {len({r[1] for r in n})} bursts, sharp {sum(r[3] == "sharp" for r in n)}; skipped {skipped}'
    )


if __name__ == '__main__':
    main()
