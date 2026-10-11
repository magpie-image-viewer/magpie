# THROWAWAY (raw-scoring, 2026-10-11). Not runtime. Dumps the frames of a scratch viewer folder to a CSV (all scalar columns).
"""Usage: p3_dump.py PORT FOLDER OUT.csv   Waits (max 40 min) for the folder pass to finish, then writes one CSV row per frame."""

import csv
import json
import sys
import time
import urllib.parse
import urllib.request

port, folder, out = sys.argv[1:4]
url = f'http://127.0.0.1:{port}/api/folder?d=' + urllib.parse.quote(folder)
t0 = time.time()
while True:
    d = json.load(urllib.request.urlopen(url))
    if d.get('state') == 'done' and d.get('frames'):
        break
    if time.time() - t0 > 2400:
        sys.exit('timeout')
    time.sleep(3)
rows = d['frames']
keys = sorted({k for r in rows for k, v in r.items() if not isinstance(v, (dict, list))})
lv = d.get('levels')
with open(out, 'w', newline='') as f:
    w = csv.writer(f)
    w.writerow(keys + ['levels_box_yolo'])
    for r in rows:
        w.writerow([r.get(k) for k in keys] + [json.dumps((r.get('levels') or {}).get('box.yolo'))])
print(len(rows), 'frames', round(time.time() - t0, 1), 's wait', 'noise_max', d.get('noise_max'))
