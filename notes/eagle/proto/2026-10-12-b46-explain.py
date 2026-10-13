# PROTOTYPE, not runtime code. eagle, 2026-10-12. Per-frame Fusion Score breakdown (merged.explain) of an af_field.py output. Usage: python this.py AF_OUT_DIR
import os, sys, math, pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
from field import merged, rawgate, cppmodel

df = pd.read_csv(sys.argv[1] + '/frames.csv', low_memory=False)
print(merged.MODEL_V, 'noise_max', round(merged.noise_max(), 3))
cols = [
    'file',
    'iso',
    'af_boxes',
    'box_px',
    'mbox',
    'rb_noise_sigma',
    'rb_tiles',
    'rb_tiles_c',
    'rb_es_q75',
    'fa_tile75',
    'lum_r2post',
    'lum_z2_log10',
    'raw_ew_x',
    'raw_ew_state',
    'raw_step',
    'raw_a_used',
    'mg_p',
    'mg_model',
    'level',
    'es_rel',
    'fd_mm',
    'exp_s',
    'fnum',
    'fl',
]
print(df[[c for c in cols if c in df]].to_string())
recs = df.to_dict('records')
for r in recs:
    feats, rawf, why = rawgate.merged_inputs(r)
    if feats is None:
        print(r['file'], 'NO P', why)
        continue
    ex = merged.explain(feats)
    L = ex['noise']['ln'] if ex['noise'] else None
    parts = ' '.join(
        f"{t['name']}={t['value']:.3f}:{t['term']:+.2f}"
        if t['value'] is not None
        else f"{t['name']}=NA:{t['term']:+.2f}"
        for t in ex['terms']
    )
    print(
        r['file'],
        ex['model'],
        f"p={ex['p']:.3f} lvl={merged.level(ex['p'])} logit={ex['logit']:+.2f} bias+noise={ex['bias']:+.2f} Ln={L if L is None else round(L, 3)} rb_sn={feats.get('rb_sn')} | {parts}",
    )
