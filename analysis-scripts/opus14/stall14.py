"""Per-takeoff stall labels (pre-registered in prereg14.txt) + validator metrics, batch 14 (or 13 for comparison).
Stall core copied from scratchpad/val13/stall.py. Writes stall_<batch>.pkl. Prints no A/D split.
usage: python3 stall14.py [batch14|batch13]"""

import pickle
from lib14 import *

b = sys.argv[1] if len(sys.argv) > 1 else 'batch14'
if b == 'batch14':
    T, I = get(b)
else:
    T = takeoffs(load(b))
    I = [dict(key=k, tk=k[1], qc_bad=False) for k in T]
rows = [r for s in T.values() for r in s]
ok = [r for r in rows if r['focus_state'] == 'ok' and r['fd_lo'] and r['z_focus_mm']]
c = np.polyfit([f(r['z_focus_mm']) for r in ok], [(f(r['fd_lo']) + f(r['fd_hi'])) / 2 * 1000 for r in ok], 1)
res = np.array([(f(r['fd_lo']) + f(r['fd_hi'])) / 2 * 1000 for r in ok]) - np.polyval(
    c, [f(r['z_focus_mm']) for r in ok]
)
print(b, 'EXIF fd ~ z_focus fit', c.round(3), 'resid SD', res.std().round(1))


def longest(cond):
    bi = []
    cur = []
    for i, cnd in enumerate(cond):
        if cnd:
            cur.append(i)
        else:
            if len(cur) > len(bi):
                bi = cur
            cur = []
    if len(cur) > len(bi):
        bi = cur
    return bi


OUT = []
for x in I:
    s = T[x['key']]
    m, ev = metrics(s, 'drop', False)
    me, _ = metrics(s, 'drop', True)
    d = dict(x)
    d.update({k: v for k, v in m.items() if k not in ('b', 'tk')})
    d['nev'] = len(ev)
    for k in ('if_on', 'abserr', 'al2', 'al_all', 'tau', 'gain'):
        d[k + '_E'] = me.get(k, np.nan)
    fly, t = prep(s, 'drop')
    d['nfly'] = len(fly)
    if len(fly) < 8:
        OUT.append(d)
        continue
    zh = A(fly, 'z_head_mm')
    zf = A(fly, 'z_focus_mm')
    ov = np.nan_to_num(A(fly, 'af_overlap'))
    fz = np.array([r['af_frozen'] == '1' for r in fly])
    fs = np.array([r['focus_state'] for r in fly])
    u = A(fly, 'focus_u')
    ok_ = np.isfinite(zh)
    if ok_.sum() < 5:
        OUT.append(d)
        continue
    zhi = np.interp(t, t[ok_], zh[ok_])
    v = vel(t, zhi)
    e = np.sign(v) * (zf - zhi)
    on = (ov >= 0.25) & ~fz
    mv = np.abs(v) > 50
    edge = fs == 'edge'
    near = edge & (u > 0.5)
    far = edge & (u <= 0.5)
    floor_ok = (near & (v > 0)) | (far & (v < 0))  # clip direction makes the recorded 'behind' error a floor
    C = {
        'P': on & (fs == 'ok') & (e <= -40) & mv,
        'S_floor': on & (((fs == 'ok') & (e <= -40)) | (floor_ok & (e <= -40))) & mv,
        'S_upper': on & (((fs == 'ok') & (e <= -40)) | (edge & ((e <= -40) | ~floor_ok))) & mv,
        'S_ahead': on & (fs == 'ok') & (e >= 40) & mv,
        'S_60': on & (fs == 'ok') & (e <= -60) & mv,
    }
    C['S_either'] = on & (fs == 'ok') & (np.abs(e) >= 40) & mv
    for nm, cond in C.items():
        bi = longest(cond)
        d[nm + '_len'] = len(bi)
        d[nm] = len(bi) >= 5
        if nm == 'P':
            d['S_len3'] = len(bi) >= 3
        if bi:
            d[nm + '_mean'] = float(np.nanmean(e[bi]))
            d[nm + '_min'] = float(np.nanmin(e[bi]) if 'ahead' not in nm else np.nanmax(e[bi]))
            d[nm + '_dur'] = (t[bi[-1]] - t[bi[0]]) * 1000 + 33
            d[nm + '_t0'] = t[bi[0]] * 1000
            d[nm + '_edge'] = int(edge[bi].sum())
            if nm == 'P' and len(bi) >= 5:
                fdo = np.array([(f(fly[i]['fd_lo']) + f(fly[i]['fd_hi'])) / 2 * 1000 for i in bi])
                d['P_exif_agree'] = float(
                    np.mean(np.abs(fdo - np.polyval(c, zf[bi])) < np.abs(fdo - np.polyval(c, zhi[bi])))
                )
                d['P_files'] = f"{fly[bi[0]]['file']}-{fly[bi[-1]]['file']}"
    # analyst batch-13 rule
    d['S_an13'] = (np.nan_to_num(m.get('al2', np.nan), nan=0) < -15) or (
        np.nan_to_num(m.get('tau', np.nan), nan=0) > 50
    )
    # per-takeoff extra: fraction of box-on stills with e<=-40, near-end-clipped flight stills
    g = on & (fs == 'ok') & mv
    d['frac_behind40'] = float(np.mean(e[g] <= -40)) if g.sum() else np.nan
    d['n_near_clip'] = int(near.sum())
    d['n_edge'] = int(edge.sum())
    # first loss (box off the bird, whole bird on screen), ms; 4000 = never (af_sim2 convention)
    offs = [tt for tt, o in zip(t, ov) if o < 0.25]
    d['first_loss'] = offs[0] * 1000 if offs else 4000.0
    d['on_share'] = float(np.mean(ov >= 0.25))
    frz_t = [tt for tt, z in zip(t, fz) if z]
    d['freeze_t'] = frz_t[0] * 1000 if frz_t else np.nan
    d['vmax'] = float(np.nanmax(np.abs(v)))
    d['zh_range'] = float(np.ptp(zhi))
    OUT.append(d)
pickle.dump(OUT, open(f'{SP}/stall_{b}.pkl', 'wb'))
print('takeoffs', len(OUT), 'qc_bad', sum(o['qc_bad'] for o in OUT))
