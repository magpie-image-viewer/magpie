import csv, numpy as np, sys

SC = sys.argv[1]
ld = lambda k: {r['file'].split('.')[0]: r for r in csv.DictReader(open(f'{SC}/out_{k}_frames.csv'))}
ref = ld('cr3')
f = lambda r, c: float(r[c]) if r.get(c) not in (None, '') else np.nan
print('size  ok  same_rep/t  |Δoverlap|>.1  med|Δz_head|  med|Δz_focus| p90|Δz_focus|  focus_ok  med|Δbird_px|%')
for k in ['cr3', 'L', 'M', 'S1', 'S2']:
    d = ld(k)
    com = [s for s in ref if s in d]
    ok = sum(d[s]['status'] == 'ok' for s in com)
    same = sum(d[s].get('rep') == ref[s].get('rep') and d[s].get('t_ms') == ref[s].get('t_ms') for s in com)
    dov = np.array([abs(f(d[s], 'af_overlap') - f(ref[s], 'af_overlap')) for s in com])
    dzh = np.array([abs(f(d[s], 'z_head_mm') - f(ref[s], 'z_head_mm')) for s in com])
    dzf = np.array([abs(f(d[s], 'z_focus_mm') - f(ref[s], 'z_focus_mm')) for s in com])
    fok = sum(d[s].get('focus_state') == 'ok' for s in com)
    dpx = np.array(
        [abs(f(d[s], 'bird_px') * 8192 / float(d[s]['img_w']) / f(ref[s], 'bird_px') - 1) * 100 for s in com]
    )
    print(
        f"{k:4} {ok:4} {same:6} {np.nansum(dov > 0.1):10} {np.nanmedian(dzh):10.1f} {np.nanmedian(dzf):12.1f} {np.nanpercentile(dzf, 90):10.1f} {fok:8} {np.nanmedian(dpx):8.2f}   n_zf={np.isfinite(dzf).sum()}"
    )
