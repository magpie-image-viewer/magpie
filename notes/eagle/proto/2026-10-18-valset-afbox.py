#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-18). Score the validation-set frames on their AF box, read only.
"""For every CR3 under <raws>/validation (read only), track.measure on the frame's AF box (the runtime's own function, as
field/pairscore._read): the Fusion base logit and its inputs. No burst terms (no registration here). Writes a json cache
{relpath: dict} to the scratch folder, rewritten after each burst. usage: valset-afbox.py RAWS_VALIDATION OUT.json"""

import json, os, sys, time

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
sys.path.insert(0, REPO)
from field import pairscore  # noqa: E402

root, outp = sys.argv[1], sys.argv[2]
out = json.load(open(outp)) if os.path.isfile(outp) else {}
for dp, dn, fn in sorted(os.walk(root)):
    fs = sorted(f for f in fn if f.upper().endswith('.CR3'))  # .cr3 too (body samples)
    if not fs:
        continue
    t0 = time.time()
    for f in fs:
        p = os.path.join(dp, f)
        rel = os.path.relpath(p, root)
        if rel in out:
            continue
        try:
            row, jpg, af, _ = pairscore.frame_row(p)
            ro = {}
            m = pairscore._read(p, jpg, row, af, ro)
        except Exception as e:  # a failed frame is recorded, not fatal
            out[rel] = dict(err=str(e)[:200])
            continue
        if m is None:
            out[rel] = dict(err='no box reading', iso=row.get('iso'))
            continue
        out[rel] = dict(
            iso=row.get('iso'),
            logit=m.get('logit'),
            p=m.get('p'),
            level=m.get('level'),
            fnum=row.get('fnum'),
            fl=row.get('fl'),
            sensor_diag=row.get('sensor_diag'),
            img_w=row.get('img_w'),
            img_h=row.get('img_h'),
            model=row.get('Model'),
            es_n50=ro.get('rb_es_n50') if ro.get('rb_es_n50') is not None else ro.get('lib_es_n50'),
            **{k: m.get(k) for k in ('lib_p', 'fa_tile75', 'lum_r2post', 'lum_z2_log10', 'x_E', 'rb_sn')},
        )
    json.dump(out, open(outp + '.new', 'w'))
    os.replace(outp + '.new', outp)
    print(f'{os.path.relpath(dp, root)}: {len(fs)} frames, {time.time() - t0:.0f} s', flush=True)
