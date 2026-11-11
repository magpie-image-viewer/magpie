"""Pilot for the 2026-11-11 high-ISO review (magpie). Read-only on the RAWs. Recomputes every Pair Rating crop of sets H, C, P through
the runtime at the current main checkout (field.pairscore.score_burst, the function validate.py uses) and keeps, per frame, the stored
scores, the level's inputs (feats), the level v3 terms (u1, u2, ue) and the 40-bin G1 x G2 cross spectrum (raw_cx S, V) and Empty
Target bands (raw_td). Nothing is fitted here. Usage: dump.py OUT_DIR [SET ...]; output OUT_DIR/dump.json (bulk data area, never the repository).
Labels used later: the owner's pair picks (human)."""

import json, os, sys, math, time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # the checkout this script lives in
H = os.path.join(REPO, '.claude', 'skills', 'magpie-harness', 'scripts')
sys.path.insert(0, H)
import _mh

_mh.load_env()
_mh.use_tree(REPO)
import validate as V
import mh_truth as T
from field import pairscore, levelv3, cutofflib, emptytarget, merged

OUT = os.path.join(sys.argv[1], 'dump.json')  # argv[1]: the output folder in the bulk data area
d = _mh.data_dir()
sets = {p.split('=')[0]: V.read_picks(os.path.join(d, p.split('=')[1]), p.split('=')[0]) for p in T.PICKS}
roots = []
for k in 'HCP':
    tok = os.environ.get(f'MAGPIE_ROOTS_{k}', '').split()
    roots += [tok[i + 1] for i in range(len(tok) - 1) if tok[i] == '--root']
cap = []
orig = pairscore._read


def _read(path, jpg, row, box, ro=None):
    m = orig(path, jpg, row, box, ro)
    if ro is not None:
        cap.append((path, dict(ro)))
    return m


pairscore._read = _read


def num(v):
    try:
        v = float(v)
        return v if math.isfinite(v) else None
    except Exception:
        return None


res = {}
if os.path.isfile(OUT):
    res = json.load(open(OUT))
man = _mh.run_manifest(REPO)
res['_manifest'] = man
only = set(sys.argv[2:])  # optional set names (H, C, P)
for sname, groups in sets.items():
    if only and sname not in only:
        continue
    for (key, crop), g in groups.items():
        ck = f'{sname}|{key}|{crop}'
        if ck in res:
            continue
        names = g['names']
        paths = [V.find(roots, key, n, sname) for n in names]
        if any(p is None for p in paths):
            print('MISSING', ck, flush=True)
            continue
        del cap[:]
        r = pairscore.score_burst(paths, crop, [g['reg'][n] for n in names], [True] * len(names))
        ros = {p: ro for p, ro in cap}
        frames = []
        for k, p in enumerate(paths):
            o, f, ro = r['frames'][k], r['feats'][k], ros.get(p, {})
            rec = dict(
                name=names[k],
                s_crop=o.get('s_crop'),
                uabs=o.get('uabs_crop'),
                level=o.get('level_crop'),
                gd_z=o.get('gd_z'),
                bl_rel=o.get('bl_rel'),
                tg=o.get('tg_state'),
            )
            if f:
                for q in (
                    'fa_tile75',
                    'fa_p',
                    'es_n50',
                    'sn_ref',
                    'tdm',
                    'tdf',
                    'airy',
                    'ew_s',
                    'ew_se',
                    'ew_state',
                    'raw_cut',
                    'c_zc',
                    'lum_z2_log10',
                    'x_E',
                    'fa_tiles',
                ):
                    v = f.get(q)
                    rec[q] = v if isinstance(v, str) else num(v)
                try:
                    if f.get('sn_ref'):
                        sm = bool(merged.motion_smear(f)) if hasattr(merged, 'motion_smear') else False
                        lv = levelv3.level_of(f, sm)
                        rec.update(
                            v3_state=lv['state'],
                            v3_S=lv['S'],
                            v3_u=lv['u'],
                            v3_u1=lv['u1'],
                            v3_u2=lv['u2'],
                            v3_ue=lv['ue'],
                            v3_ulim=lv['u_lim'],
                            v3_ln=lv['ln'],
                            smear=sm,
                        )
                except Exception as e:
                    rec['v3_err'] = repr(e)[:120]
            cx = cutofflib.unpack(ro.get('raw_cx', '')) if ro else None
            if cx:
                rec.update(cx_side=cx['side'], cx_S=cx['S'], cx_V=cx['V'])
            td = emptytarget.unpack(ro.get('raw_td', '')) if ro else None
            if td:
                rec['td'] = {
                    q: (list(map(float, td[q])) if isinstance(td[q], (list, tuple)) else float(td[q]))
                    for q in td
                    if q in ('S', 'nb', 'N', 'm', 'kappa')
                }
            for q in ('raw_a_used', 'raw_bg', 'raw_a'):
                if ro and q in ro:
                    rec[q] = num(ro.get(q))
            frames.append(rec)
        iso = None
        try:
            iso = pairscore.frame_row(paths[0])[0].get('iso')
        except Exception:
            pass
        res[ck] = dict(iso=iso, names=names, frames=frames, ms=r['ms'])
        print(f'scored {ck}: {len(names)} frames, {r["ms"]} ms, iso {iso}', flush=True)
        with open(OUT + '.new', 'w') as fh:
            json.dump(res, fh)
        os.replace(OUT + '.new', OUT)
print('DUMP_DONE', flush=True)
