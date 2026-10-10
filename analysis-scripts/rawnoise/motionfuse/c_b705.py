# THROWAWAY spike code (motion into Fusion, 2026-10-11). Burst 705 before/after of the penalty p' = p * exp(-max(0, px - m1) / m0).
import json, os
import numpy as np

j = json.load(open(os.environ['MFUSE'] + '/f705.json'))
rows = [x for x in j['frames'] if x['file'] >= 'R52_2154.CR3' or True]
for prm in [(6, 60), (10, 20), (10, 30), (15, 20)]:
    print('penalty m1=%d m0=%d' % prm)
    out = []
    for x in j['frames']:
        ok = x['blur_tiles'] >= 3
        f = np.exp(-max(0.0, x['blur_px'] - prm[0]) / prm[1]) if ok else 1.0
        out.append((x['file'][4:8], x['mg_p'], f, x['mg_p'] * f, x['blur_px'], x['blur_tiles']))
    for k, (n, p, f, pp, px, t) in enumerate(out):
        print(f'  {n} px {px:5.1f} tiles {t} p {p:.3f} f {f:.3f} p-prime {pp:.3f}')
    d = {n: pp for n, p, f, pp, px, t in out}
    print(
        '  2154 vs 2156 after:',
        'ranked above' if d['2154'] > d['2156'] else 'ranked below',
        '(%.3f vs %.3f)' % (d['2154'], d['2156']),
    )
