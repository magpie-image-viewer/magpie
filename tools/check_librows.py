# SPDX-License-Identifier: GPL-3.0-or-later
"""Check of GET /api/libview/rows against a running scratch viewer (never imported at runtime).

    python tools/check_librows.py --url http://127.0.0.1:8102 --dir <folder of CR3s the viewer has analysed> [--save <folder>]

For every frame of the folder: the term rows' contrib plus the bias equals the logit to 1e-9; p is the scored row's mg_p (the
frame table of /api/folder) to 1e-6; every area lies inside the image; the term rows are sorted by the size of the weight; the blind reply has no
p, level, logit and no value, value_txt, contrib or weight in any row, and keeps ids, names and areas (no state, why or badge on a term or rule row). Exit 1 on a
failure. --save writes each reply (and its blind one) as JSON into that folder."""

import argparse
import json
import os
import sys
import urllib.parse
import urllib.request

TOL_SUM = 1e-9  # |sum of contrib + bias - logit|
TOL_P = 1e-6  # |p - mg_p|


def get(url):
    """JSON of a GET"""
    with urllib.request.urlopen(url, timeout=120) as r:
        return json.load(r)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--url', required=True)
    ap.add_argument('--dir', required=True)
    ap.add_argument('--save')
    a = ap.parse_args()
    q = urllib.parse.quote
    fol = get(f'{a.url}/api/folder?d={q(a.dir)}')
    frames = fol.get('frames') or fol.get('rows') or []
    mgp = {os.path.basename(str(f.get('file') or f.get('path'))): f.get('mg_p') for f in frames}
    bad, worst = 0, 0.0
    models = set()  # the footer's model text of every blind reply: one text, scored frame or not
    for name in sorted(mgp):
        p = os.path.join(a.dir, name)
        out = get(f'{a.url}/api/libview/rows?p={q(p)}')
        if 'rows' not in out:
            print(name, 'no rows:', out.get('unavailable') or out)
            bad += 1
            continue
        s = sum(r['contrib'] for r in out['rows'] if r['group'] == 'term' and r['contrib'] is not None)
        d = abs(s + out['bias'] - out['logit']) if out['logit'] is not None else None
        dp = abs(out['p'] - mgp[name]) if out['p'] is not None and mgp[name] is not None else None
        W, H = out['img'] or (None, None)
        areas = [r['area'] for r in out['rows'] if r['area']]
        inside = all(
            W is None or (x['x'] >= 0 and x['y'] >= 0 and x['x'] + x['w'] <= W and x['y'] + x['h'] <= H) for x in areas
        )
        ws = [r['weight'] for r in out['rows'] if r['group'] == 'term' and r['weight'] is not None]
        srt = ws == sorted(ws, key=abs, reverse=True)
        bl = get(f'{a.url}/api/libview/rows?p={q(p)}&blind=1')
        leak = [
            r['id']
            for r in bl['rows']
            if r['group'] != 'map'
            and any(r[k] not in (None, '') for k in ('weight', 'contrib', 'value', 'value_txt'))
            or r['group'] in ('term', 'rule')
            and any(r.get(k) not in (None, '') for k in ('state', 'why', 'badge'))
        ]
        keep = sorted(
            (r['id'], r['name'], str(r['area']), r['state'] if r['group'] == 'map' else '') for r in bl['rows']
        ) == sorted(
            (r['id'], r['name'], str(r['area']), r['state'] if r['group'] == 'map' else '') for r in out['rows']
        )
        models.add((bl['status']['model']['short'], bl['status']['model']['detail']))
        blind_ok = not leak and keep and all(bl[k] is None for k in ('p', 'level', 'logit'))
        ok = (d is None or d < TOL_SUM) and (dp is None or dp < TOL_P) and inside and srt and blind_ok
        worst = max(worst, d or 0.0)
        print(
            f'{name}: scorer {out["scorer"]} logit {out["logit"]} sum-diff {d} p-diff {dp} areas-inside {inside} sorted {srt} '
            f'blind-ok {blind_ok} {"OK" if ok else "FAIL"}'
        )
        bad += not ok
        if a.save:
            os.makedirs(a.save, exist_ok=True)
            for tag, o in (('', out), ('-blind', bl)):
                with open(os.path.join(a.save, f'{name}{tag}.json'), 'w') as f:
                    json.dump(o, f, indent=1)
    if len(models) > 1:
        print('blind footer model text differs between frames:', sorted(models))
        bad += 1
    print('worst sum-diff', worst, 'failures', bad)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
