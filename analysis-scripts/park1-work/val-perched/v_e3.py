"""E3 (box off - box on), pass-B controls, calibration agreement; re-derived. Also rater composition and
post hoc drops."""

from vcommon import *

E1rows = [r for r in A if r['box'] in ('head', 'body')]
offA = [r for r in A if r['box'] == 'none']
resc = [r for r in B if r['kind'] == 'rescue']


def e3(on_rows, off_rows, nb=10000, seed=5, label=''):
    on = image_share(on_rows)
    off = image_share(off_rows)
    d = float(np.mean(list(off.values())) - np.mean(list(on.values())))
    # cluster bootstrap over bursts from the union
    cl_on, cl_off = defaultdict(list), defaultdict(list)
    for (i, _), v in on.items():
        cl_on[i].append(v)
    for (i, _), v in off.items():
        cl_off[i].append(v)
    U = sorted(set(cl_on) | set(cl_off))
    rng = np.random.default_rng(seed)
    so = np.array([sum(cl_on.get(u, [])) for u in U])
    no = np.array([len(cl_on.get(u, [])) for u in U])
    sf = np.array([sum(cl_off.get(u, [])) for u in U])
    nf = np.array([len(cl_off.get(u, [])) for u in U])
    idx = rng.integers(0, len(U), (nb, len(U)))
    with np.errstate(invalid='ignore'):
        bd = sf[idx].sum(1) / nf[idx].sum(1) - so[idx].sum(1) / no[idx].sum(1)
    bd = bd[np.isfinite(bd)]
    # within burst
    both = [u for u in U if u in cl_on and u in cl_off]
    wd = np.array([np.mean(cl_off[u]) - np.mean(cl_on[u]) for u in both])
    bw = wd[rng.integers(0, len(wd), (nb, len(wd)))].mean(1)
    # sign flip exact-ish (random 20000)
    sf_ = rng.choice([-1, 1], (20000, len(wd)))
    pw = float(np.mean(np.abs((sf_ * wd).mean(1)) >= abs(wd.mean()) - 1e-12))
    print(
        f'{label}: off {np.mean(list(off.values())):.3f} (n {len(off)}, bursts {len(cl_off)}) on {np.mean(list(on.values())):.3f} (n {len(on)}, {len(cl_on)}) '
        f'diff {d:+.3f} [{np.percentile(bd, 2.5):+.3f},{np.percentile(bd, 97.5):+.3f}] | within {wd.mean():+.3f} '
        f'[{np.percentile(bw, 2.5):+.3f},{np.percentile(bw, 97.5):+.3f}] n {len(wd)} signflip p {pw:.4f}'
    )
    return wd


wd = e3(E1rows, offA + resc, label='E3 declared')
print('   within-burst diffs:', sorted(np.round(wd, 2)))
e3(E1rows, offA, label='none pass A only')
e3(E1rows, [r for r in resc if r['box'] == 'none'], label='rescued none')
e3(E1rows, [r for r in resc if r['box'] != 'none'], label='rescued subject-box')
A3 = {i for (i, im), k in KI.items() if k['crop_rule'] == 'manual'}
e3([r for r in E1rows if r['id'] not in A3], [r for r in offA + resc if r['id'] not in A3], label='no A3 bursts')
e3(E1rows, [r for r in offA + resc if not (r in resc and r['reasonA'] == 'cut_off')], label='rescues w/o cut_off')
e3(
    [r for r in E1rows if r['rater'] != 'Q3'],
    [r for r in offA + resc if r['rater'] != 'Q3' and not (r in offA and r['rater'] == 'Q3')],
    label='drop Q3 all rows (A+B)',
)
# the analyst's S-noQ3: drop Q3 pass-A rows (cal = Q1,Q2,Q4) but keep Q3's pass-B rows
e3(
    [r for r in E1rows if r['rater'] != 'Q3'],
    [r for r in offA if r['rater'] != 'Q3'] + resc,
    label='drop Q3 pass A only',
)
# box-off rows by rater
off_all = offA + resc
print(
    'box-off rater rows',
    Counter(r['rater'] for r in off_all if judged(r)),
    'passA',
    Counter(r['rater'] for r in offA if judged(r)),
    'passB',
    Counter(r['rater'] for r in resc if judged(r)),
)
for q in RATERS:
    x = [r['rating'] == 'sharp' for r in off_all if judged(r) and r['rater'] == q]
    y = [r['rating'] == 'sharp' for r in E1rows if judged(r) and r['rater'] == q]
    print(
        f'  {q}: box-off sharp {np.mean(x) if x else float("nan"):.2f} (n {len(x)}), box-on sharp {np.mean(y):.3f} (n {len(y)})'
    )
# A3 bursts
print('A3 bursts judged images', [(r['rating']) for r in offA if r['id'] in A3 and judged(r)])
# who rated the A3 bursts
print('A3 raters', Counter(r['rater'] for r in offA if r['id'] in A3))
# pass-A none by crop rule
print('pass-A none judged by crop_rule', Counter((r['crop_rule'], r['rating']) for r in offA))
# ---- controls
ctrl = [r for r in B if r['kind'] == 'control']
ag, pa, pbv, calw = [], [], [], []
for r in ctrl:
    src = [x for x in A if x['id'] == r['id'] and x['image'] == r['src']]
    js = [x for x in src if judged(x)]
    if not judged(r) or not js:
        continue
    agree = np.mean([x['rating'] == r['rating'] for x in js])
    ag.append(agree)
    maj = Counter(x['rating'] for x in js).most_common()
    majr = maj[0][0] if len(maj) == 1 or maj[0][1] > maj[1][1] else 'tie'
    pa.append(majr)
    pbv.append(r['rating'])
ag = np.array(ag)
rng = np.random.default_rng(7)
bb = ag[rng.integers(0, len(ag), (10000, len(ag)))].mean(1)
print(
    f'controls judged both: {len(ag)}, agreement {ag.mean():.4f} [{np.percentile(bb, 2.5):.3f},{np.percentile(bb, 97.5):.3f}], '
    f'kappa vs pass-A majority {cohen(pa, pbv, ["sharp", "soft"]):.3f}, ties {pa.count("tie")}'
)
print('  table', Counter(zip(pa, pbv)))
print(
    '  control pass-B ratings',
    Counter(r['rating'] for r in ctrl),
    'reasons',
    Counter(r['reason'] for r in ctrl if r['rating'] == 'cant_judge'),
)
# ---- controls vs rescues sharp share, per pass-B rater
for q in RATERS:
    c = [r['rating'] == 'sharp' for r in ctrl if r['rater'] == q and judged(r)]
    s = [r['rating'] == 'sharp' for r in resc if r['rater'] == q and judged(r)]
    print(
        f'  pass-B {q}: controls sharp {np.mean(c) if c else float("nan"):.2f} ({len(c)}), rescues sharp {np.mean(s) if s else float("nan"):.2f} ({len(s)})'
    )
# ---- calibration
cal_rows = [r for r in A if r['cal']]
im = images(cal_rows)
cats = ['sharp', 'soft', 'cant_judge']
tab = [[sum(r['rating'] == c for r in rs) for c in cats] for k, rs in sorted(im.items())]
print('calibration images', len(tab), 'fleiss 3-cat', round(fleiss(tab), 4))
allagree = np.mean([max(t) == 4 for t in tab])
print('  all four agree', round(allagree, 3))
pw = np.mean(
    [
        np.mean(
            [
                a == b
                for ai, a in enumerate([r['rating'] for r in rs])
                for bi, b in enumerate([r['rating'] for r in rs])
                if ai < bi
            ]
        )
        for rs in im.values()
    ]
)
print('  mean pairwise agreement', round(pw, 3))
tab2 = [[t[0], t[1]] for t in tab if t[2] == 0]
print(
    '  sharp vs soft, images all four judged',
    len(tab2),
    round(fleiss(tab2), 4),
    'all agree',
    round(np.mean([max(t) == 4 for t in tab2]), 3),
)
rng = np.random.default_rng(11)
T = np.array(tab)
T2 = np.array(tab2)
bk = []
bk2 = []
for _ in range(10000):
    s = T[rng.integers(0, len(T), len(T))]
    try:
        bk.append(fleiss(s))
    except Exception:
        pass
    s2 = T2[rng.integers(0, len(T2), len(T2))]
    with np.errstate(all='ignore'):
        bk2.append(fleiss(s2))
bk = np.array(bk)
bk2 = np.array(bk2)
bk = bk[np.isfinite(bk)]
bk2 = bk2[np.isfinite(bk2)]
print(
    f'  boot CI 3-cat [{np.percentile(bk, 2.5):.3f},{np.percentile(bk, 97.5):.3f}] 2-cat [{np.percentile(bk2, 2.5):.3f},{np.percentile(bk2, 97.5):.3f}]'
)
by_r = {q: {k: r['rating'] for k, rs in im.items() for r in rs if r['rater'] == q} for q in RATERS}
K = sorted(im)
for a_ in range(4):
    for b_ in range(a_ + 1, 4):
        qa, qb = RATERS[a_], RATERS[b_]
        k3 = cohen([by_r[qa][k] for k in K], [by_r[qb][k] for k in K], cats)
        K2 = [k for k in K if by_r[qa][k] != 'cant_judge' and by_r[qb][k] != 'cant_judge']
        k2 = cohen([by_r[qa][k] for k in K2], [by_r[qb][k] for k in K2], cats[:2])
        print(f'  {qa}-{qb}: {k3:.2f} | {k2:.2f} (n2 {len(K2)})')
print(
    '  sharp calls',
    {q: sum(v == 'sharp' for v in by_r[q].values()) for q in RATERS},
    'cj',
    {q: sum(v == 'cant_judge' for v in by_r[q].values()) for q in RATERS},
)
# per-burst share per rater on calibration bursts (E1 rows)
for i in sorted(CAL, key=lambda x: int(KB[x]['B'])):
    s = []
    for q in RATERS:
        v = [r['rating'] == 'sharp' for r in E1rows if r['id'] == i and r['rater'] == q and judged(r)]
        s.append(round(np.mean(v), 2) if v else None)
    print('  cal burst B', KB[i]['B'], s, KB[i]['species'])
