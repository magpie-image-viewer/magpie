# PROTOTYPE, not runtime code. eagle, 2026-10-12.
"""eagle 2026-10-12, PROTOTYPE: Subject Fusion (the Subject-mode zone's Fusion Score, merged11 runtime) for a list of frames.
Tracked box approximated by the AF box grown 2.5x about its centre; no class prior. Usage: subj_batch.py frames.csv paths.txt OUT.jsonl [workers]
frames.csv: af_field rows (file, dir, af_boxes, iso, ...); paths.txt: absolute CR3 paths (realpath matched on dir/file)."""

import sys, os, json, math
from concurrent.futures import ProcessPoolExecutor
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
W = None


def init():
    global V, merged, track, tjdec, cap
    import af_viewer as V
    from field import merged, track, tjdec

    cap = {}
    _ex = merged.explain

    def ex(feats, uw=None):
        out = _ex(feats, uw)
        cap['f'] = dict(feats)
        cap['e'] = out
        return out

    merged.explain = ex


def one(a):
    path, r = a
    out = dict(path=path)
    try:
        jpg = V.full_bytes(path)
        Wd, H, _ = tjdec.header(jpg)
        b = [float(v) for v in str(r['af_boxes']).split(',')]
        if len(b) != 4:
            out['err'] = 'not single'
            return out
        cx, cy, w, h = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, (b[2] - b[0]) * 2.5, (b[3] - b[1]) * 2.5
        tb = (max(0, cx - w / 2), max(0, cy - h / 2), min(Wd, cx + w / 2), min(H, cy + h / 2))
        sj = V.track_subject(jpg, Wd, H, tb, float(r['iso']), None, V.anchor_of(r, tb), r)
        out.update(
            src=sj.get('src'), part=sj.get('part'), zone=sj.get('zone'), subj_p=sj.get('p'), subj_level=sj.get('level')
        )
        if sj.get('src') == 'mask':
            cap.clear()
            fz = track.measure_zone(path, jpg, r, sj.get('zone'))
            out.update(fus_p=fz.get('fa_sm_mg_p'), fus_model=fz.get('fa_sm_mg_model'), why=fz.get('fa_sm_mg_why'))
            if cap.get('e'):
                e, f = cap['e'], cap['f']
                out.update(
                    z_rb_sn=f.get('rb_sn'),
                    z_fa_p=f.get('fa_p'),
                    z_tile75=f.get('fa_tile75'),
                    z_r2=f.get('lum_r2post'),
                    z_z2=f.get('lum_z2_log10'),
                    z_xE=f.get('x_E'),
                    z_logit=e['logit'],
                )
    except Exception as e:
        out['err'] = f'{type(e).__name__}: {e}'
    return out


if __name__ == '__main__':
    fr, pl, dst = sys.argv[1], sys.argv[2], sys.argv[3]
    nw = int(sys.argv[4]) if len(sys.argv) > 4 else 4
    df = pd.read_csv(fr, low_memory=False)
    key = {(str(r['dir']), str(r['file'])): r for r in df.to_dict('records')}
    jobs = []
    for p in open(pl).read().split():
        k = (os.path.basename(os.path.dirname(p)), os.path.basename(p))
        if k in key:
            jobs.append((p, key[k]))
    done = set()
    if os.path.exists(dst):
        done = {json.loads(l)['path'] for l in open(dst)}
    jobs = [j for j in jobs if j[0] not in done]
    print(len(jobs), 'jobs', flush=True)
    with ProcessPoolExecutor(nw, initializer=init) as ex, open(dst, 'a') as f:
        for k, o in enumerate(ex.map(one, jobs, chunksize=2)):
            f.write(json.dumps(o, default=str) + '\n')
            f.flush()
            if k % 50 == 0:
                print(k, flush=True)
