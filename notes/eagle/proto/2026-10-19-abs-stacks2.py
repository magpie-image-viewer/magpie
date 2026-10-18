# PROTOTYPE, not runtime code (eagle 2026-10-19). Paths: MAGPIE_SCRATCH holds eagle-roi/ (this run) and eagle-plevel/ (validate.py score
# cache hcp_scores.json and the stack geometry ugeo.json of 2026-10-18); MAGPIE_REPO is the magpie checkout or worktree.
import os as _os
import json, math
import numpy as np

E = _os.environ['MAGPIE_SCRATCH'] + '/eagle-plevel/'
ug = json.load(open(E + 'ugeo.json'))
sc = json.load(open(E + 'hcp_scores.json'))
R = json.load(open('stack_rows.json'))


def sp(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    ok = np.isfinite(a) & np.isfinite(b)
    ra = np.argsort(np.argsort(a[ok]))
    rb = np.argsort(np.argsort(b[ok]))
    return np.corrcoef(ra, rb)[0, 1], ok.sum()


feat = {}
for ck, g in ug.items():
    e = sc.get(ck)
    if not e or g['n_pairs'] < 20:
        continue
    for n, f in zip(e['names'], e['frames']):
        if n in g['u']:
            feat[(ck, n)] = f
best = {}
for ck in {r['ck'] for r in R}:
    g = ug[ck]
    e = sc[ck]
    n = min((x for x in e['names'] if x in g['u']), key=lambda x: g['u'][x])
    best[ck] = (g['u'][n], feat[(ck, n)], [r for r in R if r['ck'] == ck])
ugm = [best[c][0] for c in best]
print('per-stack best frame (26 stacks): Spearman with u_geo min (higher reading = sharper expected negative)')
uhb = {c: min(best[c][2], key=lambda r: r['ug'])['uh'] for c in best}
print('  u_hat', sp(ugm, [uhb[c] for c in best]))
for k in ('x_E', 'fa_tile75', 'es_n50', 'fa_p', 'gd_z', 'rb_sn', 'sn_ref', 'bl_rel', 'logit_base'):
    v = [best[c][1].get(k) for c in best]
    print(f'  {k}', sp(ugm, [np.nan if x is None else x for x in v]))
print('pooled all frames (633): Spearman with u_geo')
allf = [(ug[ck]['u'][n], f) for (ck, n), f in feat.items()]
for k in ('x_E', 'fa_tile75', 'es_n50', 'fa_p', 'gd_z', 'logit_base', 'logit_crop'):
    print(f'  {k}', sp([a for a, _ in allf], [np.nan if f.get(k) is None else f[k] for _, f in allf]))
print('  u_hat', sp([r['ug'] for r in R], [r['uh'] for r in R]))
