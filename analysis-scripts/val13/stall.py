from met import *

rows = load('batch13')
T = takeoffs(rows)
ok = [r for r in rows if r['focus_state'] == 'ok' and r['fd_lo'] and r['z_focus_mm']]
fd = np.array([(f(r['fd_lo']) + f(r['fd_hi'])) / 2 * 1000 for r in ok])
zf = np.array([f(r['z_focus_mm']) for r in ok])
print('fd levels', sorted(set((r['fd_lo'], r['fd_hi']) for r in ok))[:30])
c = np.polyfit(zf, fd, 1)
res = fd - np.polyval(c, zf)
print('fd~zf fit', c, 'resid sd', res.std().round(1))
for f0 in ['R52_3978.CR3', 'R52_4495.CR3']:
    k = next(k for k, s in T.items() if any(r['file'] == f0 for r in s))
    s = T[k]
    print('\n##', f0, 'takeoff', k, 'scen', s[0]['scen'], 'A/D', s[0]['AFAccelDecelTracking'], 'n', len(s))
    print(' t_ms  zh   zb   zf   err  dof  state  fd_lo-hi  fd_resid  ov   u  sharp')
    for r in s:
        if int(r['t_ms']) < 0 or int(r['t_ms']) % 3:
            pass
        t = int(r['t_ms'])
        if t < 0:
            continue
        fdm = (f(r['fd_lo']) + f(r['fd_hi'])) / 2 * 1000
        rs = fdm - np.polyval(c, f(r['z_focus_mm'])) if r['z_focus_mm'] else np.nan
        print(
            f"{t:5d} {r['z_head_mm']:>4} {r['z_box_mm']:>4} {r['z_focus_mm']:>4} {r['focus_err_mm']:>6} {r['dof_mm']:>5} {r['focus_state']:>5} {r['fd_lo']}-{r['fd_hi']} {rs:6.0f} {r['af_overlap']:>4} {r['focus_u']:>6} {r['sharp_screen']}"
        )
