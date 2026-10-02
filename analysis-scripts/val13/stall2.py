from met import *
from fisher import fisher_exact

# my stall def: >=5 consecutive box-on (ov>=.25, not frozen) stills with focus >=40 mm behind the head along travel,
# AND EXIF lens distance bin agrees (fd bin centre closer to the zf-predicted fd than to the zh-predicted fd) in >=60% of them
rows13 = load('batch13')
ok = [r for r in rows13 if r['focus_state'] == 'ok' and r['fd_lo'] and r['z_focus_mm']]
c = np.polyfit([f(r['z_focus_mm']) for r in ok], [(f(r['fd_lo']) + f(r['fd_hi'])) / 2 * 1000 for r in ok], 1)
res = collections.defaultdict(lambda: [0, 0, 0])
lst = []
for b in ['batch10', 'batch11', 'batch12', 'batch13']:
    for k, s in takeoffs(load(b)).items():
        fly, t = prep(s, 'drop')
        if len(fly) < 8:
            continue
        ad = int(fly[0]['AFAccelDecelTracking'])
        sc = int(fly[0]['scen'])
        zh = A(fly, 'z_head_mm')
        zf = A(fly, 'z_focus_mm')
        ov = np.nan_to_num(A(fly, 'af_overlap'))
        fz = np.array([r['af_frozen'] == '1' for r in fly])
        fs = np.array([r['focus_state'] for r in fly])
        ok_ = np.isfinite(zh)
        if ok_.sum() < 5:
            continue
        zhi = np.interp(t, t[ok_], zh[ok_])
        v = vel(t, zhi)
        e = np.sign(v) * (zf - zhi)
        cond = (ov >= 0.25) & ~fz & (fs == 'ok') & (e <= -40) & (np.abs(v) > 50)
        run = best = 0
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
        stall = len(bi) >= 5
        agree = np.nan
        if stall:
            fdo = np.array([(f(fly[i]['fd_lo']) + f(fly[i]['fd_hi'])) / 2 * 1000 for i in bi])
            pf = np.polyval(c, zf[bi])
            ph = np.polyval(c, zhi[bi])
            agree = np.mean(np.abs(fdo - pf) < np.abs(fdo - ph))
            lst.append((b, fly[0]['file'], ad, sc, len(bi), round(np.nanmean(e[bi])), round(agree, 2)))
        res[(b, ad)][0] += 1
        res[(b, ad)][1] += stall
        res[(b, ad)][2] += sc == 14
for x in lst:
    print(x)
for k in sorted(res):
    print(k, 'takeoffs', res[k][0], 'stalls', res[k][1], 'darts', res[k][2])


def tot(ad, bs):
    return [sum(res[(b, ad)][1] for b in bs if (b, ad) in res), sum(res[(b, ad)][0] for b in bs if (b, ad) in res)]


b13 = ['batch13']
allb = ['batch10', 'batch11', 'batch12', 'batch13']
for nm, bs in (('b13', b13), ('all', allb)):
    a = tot(-2, bs)
    p = tot(2, bs)
    print(nm, '-2', a, '+2', p, 'Fisher p', round(fisher_exact([[a[0], a[1] - a[0]], [p[0], p[1] - p[0]]])[1], 3))
