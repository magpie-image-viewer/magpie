# THROWAWAY spike (Content Map, round 2, 2026-10-17). Not runtime.
"""POST /api/track on the scratch viewer (start_viewer.py, port arg) seeded with a frame's camera AF box; saves the reply
(the tracked subject box and measurement of every frame of the burst, the Subject-mode result) to <scratch>/track_<seed>.json.
Usage: run_track.py <port> <seed frame number, e.g. 16>"""

import json
import os
import sys
import urllib.parse
import urllib.request

import env

port, seed = sys.argv[1], int(sys.argv[2])
base = 'http://127.0.0.1:%s' % port
d = os.path.join(env.SCR, 'burstlink')
fo = json.load(urllib.request.urlopen(base + '/api/folder?d=' + urllib.parse.quote(d), timeout=60))
fr = [f for f in fo['frames'] if f['file'] == 'R52_%04d.CR3' % seed][0]
print({k: fr.get(k) for k in ('file', 'burst', 'af_boxes', 'af_mode')})
box = [float(v) for v in str(fr['af_boxes']).split(';')[0].split(',')]
req = urllib.request.Request(
    base + '/api/track',
    data=json.dumps(dict(p=os.path.join(d, fr['file']), box=box)).encode(),
    headers={'Content-Type': 'application/json'},
)
out = json.load(urllib.request.urlopen(req, timeout=900))
json.dump(out, open(os.path.join(env.SCR, 'track_%d.json' % seed), 'w'), indent=1)
print([k for k in out], len(out.get('frames', [])))
