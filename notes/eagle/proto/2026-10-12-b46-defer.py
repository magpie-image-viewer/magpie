# PROTOTYPE, not runtime code. eagle, 2026-10-12. numpy only. HUMAN grades (854 set; near-miss set, user_grade).
"""Burst 46 follow-up, part 2: (a) stricter level cuts on the merged11 p, (b) the AF-box score deferring to the Subject
Fusion (the Fusion Score of the Subject-mode zone, af_viewer.track_subject + track.measure_zone, merged11 runtime; tracked box
approximated by the AF box grown 2.5x, no class prior, Part Stage off), (c) burst 46 under every variant.

Inputs: strict.json and strict_z.npz of 2026-10-12-b46-strictness.py (LOBO logits on the 854 set, shipped logits on the
near-miss set), subj854.jsonl / subjNM.jsonl of subj_batch.py, the burst-46 af_field run (af/frames.csv).
Deferral rules (only where a subject mask gave a zone p):
  D1 defer   p = p_zone
  D2 disagree  p = p_zone where the level of p_zone differs from the level of p_box, else p_box
  D3 min     p = min(p_box, p_zone)
Usage: py.sh 2026-10-12-b46-defer.py SCRATCH_DIR"""

import importlib.util
import json
import os
import sys

import numpy as np
import pandas as pd

import m1_models as M1
from field import merged, rawgate

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('st', os.path.join(HERE, '2026-10-12-b46-strictness.py'))
ST = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ST)

CUT_GRID = [(0.67, 0.34), (0.75, 0.34), (0.75, 0.45), (0.82, 0.45), (0.82, 0.50), (0.90, 0.50), (0.90, 0.60)]


def levels(p, sharp, likely, unsure=0.10):
    return (p >= unsure).astype(int) + (p >= likely) + (p >= sharp)


def lv_stats(lv, g, iso, bands):
    sh = lv == 3
    out = dict(
        exact=float((lv == g).mean()),
        ba=ST.ba(lv, g),
        sharp_n=int(sh.sum()),
        purity=float((g[sh] == 3).mean()) if sh.any() else float('nan'),
        reach=float((lv[g == 3] == 3).mean()),
        notsharp_in_sharp=int((sh & (g < 3)).sum()),
        soft_in_likely_or_better=int(((lv >= 2) & (g <= 1)).sum()),
    )
    out['bands'] = {
        bn: dict(
            n=int(m.sum()),
            exact=float((lv[m] == g[m]).mean()),
            purity=float((g[m & sh] == 3).mean()) if (m & sh).any() else float('nan'),
            reach=float((lv[m & (g == 3)] == 3).mean()) if (m & (g == 3)).any() else float('nan'),
        )
        for bn, lo, hi in bands
        for m in [(iso >= lo) & (iso < hi)]
        if m.any()
    }
    return out


def moved(a, b, g, iso, bands):
    return dict(
        down=int((a < b).sum()),
        down_graded_sharp=int(((a < b) & (g == 3)).sum()),
        up=int((a > b).sum()),
        bands={bn: int(((a < b) & (iso >= lo) & (iso < hi)).sum()) for bn, lo, hi in bands},
    )


def load_subj(path):
    out = {}
    for l in open(path):
        d = json.loads(l)
        out[os.path.realpath(d['path'])] = d
    return out


def deferred(pb, pz, rule):
    has = np.isfinite(pz)
    if rule == 'D1':
        return np.where(has, pz, pb)
    if rule == 'D2':
        lb, lz = levels(pb, *merged.LEVELS[:2]), levels(np.nan_to_num(pz), *merged.LEVELS[:2])
        return np.where(has & (lb != lz), pz, pb)
    if rule == 'D3':
        return np.where(has, np.minimum(pb, np.nan_to_num(pz, nan=1.0)), pb)
    raise ValueError(rule)


def evaluate_set(name, pb, pz, g, iso, grp, bands, R):
    y = (g == 3).astype(float)
    base_lv = levels(pb, *merged.LEVELS[:2])
    R[name] = dict(
        n=int(len(g)),
        with_zone=int(np.isfinite(pz).sum()),
        disagree=int((np.isfinite(pz) & (levels(np.nan_to_num(pz), *merged.LEVELS[:2]) != base_lv)).sum()),
    )
    zone_only = np.isfinite(pz)
    R[name]['zone_rows'] = dict(
        box_pairs=ST.pairs(np.where(zone_only, pb, -1), g, grp),
        zone_pairs=ST.pairs(np.where(zone_only, pz, -1), g, grp),
        box_auc=ST.auc(pb[zone_only], y[zone_only]),
        zone_auc=ST.auc(pz[zone_only], y[zone_only]),
    )
    R[name]['rules'] = {}
    for rule in ('box', 'D1', 'D2', 'D3'):
        p = pb if rule == 'box' else deferred(pb, pz, rule)
        lv = levels(p, *merged.LEVELS[:2])
        d = ST.boot_pair_diff(p, pb, g, grp) if rule != 'box' else None
        R[name]['rules'][rule] = dict(
            pairs=ST.pairs(p, g, grp),
            auc=ST.auc(p, y),
            d_pairs=d,
            levels=lv_stats(lv, g, iso, bands),
            moved=moved(lv, base_lv, g, iso, bands),
        )
    R[name]['cuts'] = {
        f'{s}/{l}': dict(
            levels=lv_stats(levels(pb, s, l), g, iso, bands), moved=moved(levels(pb, s, l), base_lv, g, iso, bands)
        )
        for s, l in CUT_GRID
    }


def main():
    sc = sys.argv[1]
    R = {}
    Z = np.load(os.path.join(sc, 'strict_z.npz'))
    # 854
    S, X, _ = M1.load()
    assert list(Z['path854']) == list(S['path'])
    pb = ST.sig(Z['z854_base'])
    s854 = load_subj(os.path.join(sc, 'subj854.jsonl'))
    pz = np.array([float(s854.get(os.path.realpath(p), {}).get('fus_p') or np.nan) for p in S['path']])
    b854 = (('ISO < 1600', 0, 1600), ('ISO 1600-5000', 1600, 6400), ('ISO >= 6400', 6400, 1e9))
    evaluate_set('854', pb, pz, S['ord'], S['iso'], S['grp'], b854, R)
    # near-miss
    NM = ST.near_miss(os.path.join(sc, 'af_nm'))
    keep = np.array([not r['withheld'] for r in NM])
    pbN = ST.sig(Z['zNM_base'])
    sNM = load_subj(os.path.join(sc, 'subjNM.jsonl'))
    pzN = np.array([float(sNM.get(r['path'], {}).get('fus_p') or np.nan) for r in NM])
    gN = np.array([r['g'] for r in NM])
    isoN = np.array([r['iso'] for r in NM])
    grpN = np.array([r['burst'] for r in NM])
    bNM = (('ISO < 1600', 0, 1600), ('ISO 1600-8000', 1600, 9000), ('ISO >= 10000', 9000, 1e9))
    evaluate_set('nm', pbN[keep], pzN[keep], gN[keep], isoN[keep], grpN[keep], bNM, R)
    # burst 46
    st = json.load(open(os.path.join(sc, 'strict.json')))
    Mn = dict(st['M_nonoise'], terms=tuple(tuple(t) for t in st['M_nonoise']['terms']))
    BN = st['blur_fit_nm']
    df = pd.read_csv(os.path.join(sc, 'af', 'frames.csv'), low_memory=False)
    from field import blurscale, optics

    sub = {json.loads(l)['file']: json.loads(l) for l in []}
    sj = {d['file']: d for d in json.load(open(os.path.join(sc, 'subj.json')))}
    rows = []
    for r in df.to_dict('records'):
        feats, _, _ = rawgate.merged_inputs(r)
        zb = merged.logit(feats)
        old = merged.MAIN
        merged.MAIN = Mn
        zn = merged.logit(feats)
        merged.MAIN = old
        pitch = optics.pitch_from_diag(optics.sensor(r)[0], float(r['img_w']), float(r['img_h']))
        mo = optics.magnification(r)
        ne = optics.n_eff(float(r['fnum']), mo['m'])
        airy = blurscale.airy_px(ne, pitch) if ne else float('nan')
        T = ST.thresholds(np.array([airy]))
        mu = BN['a'] - BN['b'] * zb
        rows.append(
            dict(
                file=r['file'][4:8],
                iso=int(r['iso']),
                p=round(ST.sig(zb), 3),
                lv=merged.level(ST.sig(zb)),
                p_nonoise=round(ST.sig(zn), 3),
                lv_nonoise=merged.level(ST.sig(zn)),
                p_zone=sj.get(r['file'], {}).get('fus_p'),
                blur_est_px=round(2**mu, 2),
                sharp_eff_px=round(2 ** T[0, 0], 2),
                airy_px=round(airy, 2),
                lv_blur_q05=int(ST.blur_levels(BN, np.array([zb]), T, 0.5)[0]),
                lv_blur_q07=int(ST.blur_levels(BN, np.array([zb]), T, 0.7)[0]),
                ew_disc_px=round(4 * float(r['raw_ew_s']), 2),
                cuts={f'{s}/{l}': int(levels(np.array([ST.sig(zb)]), s, l)[0]) for s, l in CUT_GRID},
            )
        )
    R['b46'] = rows
    json.dump(R, open(os.path.join(sc, 'defer.json'), 'w'), indent=1, default=float)
    print(json.dumps(R, indent=1, default=float))


if __name__ == '__main__':
    main()
