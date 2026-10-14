"""Check of GET /api/libview/heat on a running scratch viewer (a check script, not part of the runtime).

Usage: python libview_heat_check.py http://127.0.0.1:8102 FOLDER [N]

Takes the first N (default 3) raw files of FOLDER (the folder the viewer has open, a folder of CR3s or links), asks
/api/libview/rows for each frame's ISO and row list, then asks /api/libview/heat for every row that has an area. Prints one
line per frame and row id: ok or the why, the payload size in bytes, the wall time of the call and the server time
(total_ms), the map kind and its main numbers. The second call of each row shows the in-memory cache (time near zero).
Exit status 1 when a term row that is not off answered ok false for another reason than a missing reading (export missing
counts as a failure here: the page of a build without the exports paints nothing).
"""

import json
import os
import sys
import time
import urllib.parse
import urllib.request


def get(base, path, **q):
    """GET base+path with the query q; returns (parsed JSON, payload bytes, wall seconds)"""
    url = base + path + '?' + urllib.parse.urlencode(q)
    t = time.perf_counter()
    with urllib.request.urlopen(url, timeout=120) as r:
        raw = r.read()
    return json.loads(raw), len(raw), time.perf_counter() - t


def main():
    base, folder = sys.argv[1].rstrip('/'), sys.argv[2]
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 3
    files = sorted(f for f in os.listdir(folder) if f.lower().endswith('.cr3'))[:n]
    lst, _, _ = get(base, '/api/folder', d=folder)
    isos = {e['file']: e.get('iso') for e in lst.get('frames') or lst.get('files') or []}
    bad = 0
    for f in files:
        p = os.path.join(folder, f)
        rows, _, _ = get(base, '/api/libview/rows', p=p)
        iso = isos.get(f)
        print(f'{f}  iso {iso}  rows {len(rows.get("rows") or [])}')
        for r in rows.get('rows') or []:
            if not r.get('area') or (
                r.get('group') != 'term' and r['id'] != 'band'
            ):  # the term rows, and one map row as the control
                continue
            for call in (1, 2):
                d, size, wall = get(base, '/api/libview/heat', p=p, row=r['id'])
                what = d.get('kind', '-') if d.get('ok') else 'why: ' + str(d.get('why'))
                extra = ''
                if d.get('ok'):
                    k = d['kind']
                    if k == 'tiles':
                        extra = f'{len(d["rects"])} tiles'
                    elif k == 'smooth':
                        extra = f'{d["nx"]}x{d["ny"]} tiles'
                    elif k == 'dots':
                        extra = f'{len(d["px"])} dots, {len(d["bx"])} blocks, stride {d["stride"]}'
                    elif k == 'flat':
                        extra = f'{len(d["blocks"])} blocks'
                    elif k == 'delta':
                        extra = (
                            f'{d["nx"]}x{d["ny"]} tiles, vmax {d["vmax"]}, gd_z {d["gd_z"]} (ref {d.get("ref_gd_z")})'
                        )
                print(
                    f'  {r["id"]:12s} call {call}  {"ok " if d.get("ok") else "no "}{what:28s} {size:8d} B  '
                    f'wall {1e3 * wall:7.1f} ms  server {d.get("total_ms", 0):7.1f} ms  {extra}'
                )
                if call == 1 and not d.get('ok') and r.get('group') == 'term' and r.get('state') != 'off':
                    why = str(d.get('why'))
                    if 'export missing' in why or 'Error' in why:
                        bad += 1
        blind, _, _ = get(base, '/api/libview/heat', p=p, row='afbox', blind=1)
        print(f'  blind=1 -> {blind}')
    print('FAIL' if bad else 'OK')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
