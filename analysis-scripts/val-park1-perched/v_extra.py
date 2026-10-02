"""Head vs body (both rules), rater strictness x list composition, dense-clutter lead, distance-matched perched
baseline vs the phase-B arms, order-1 sensitivity."""

from vcommon import *

E1rows = [r for r in A if r['box'] in ('head', 'body')]
for r in E1rows:
    r['sq'] = square_exact(r['af_boxes'])


def within(rows, fa, fb, lab):
    ia = image_share([r for r in rows if fa(r)])
    ib = image_share([r for r in rows if fb(r)])
    ca, cb = defaultdict(list), defaultdict(list)
    for (i, _), v in ia.items():
        ca[i].append(v)
    for (i, _), v in ib.items():
        cb[i].append(v)
    both = [i for i in ca if i in cb]
    w = np.array([np.mean(cb[i]) - np.mean(ca[i]) for i in both])
    rng = np.random.default_rng(4)
    bw = w[rng.integers(0, len(w), (10000, len(w)))].mean(1)
    print(
        f'{lab}: A {np.mean(list(ia.values())):.3f} ({len(ia)}) B {np.mean(list(ib.values())):.3f} ({len(ib)}) pooled B-A {np.mean(list(ib.values())) - np.mean(list(ia.values())):+.3f} '
        f'within {w.mean():+.3f} [{np.percentile(bw, 2.5):+.3f},{np.percentile(bw, 97.5):+.3f}] n {len(w)}'
    )


within(E1rows, lambda r: r['box'] == 'head', lambda r: r['box'] == 'body', 'body - head, as built (2%)')
within(E1rows, lambda r: r['sq'], lambda r: not r['sq'], 'body - head, exact square')
# head-box E1 rows by crop rule: head crops vs body_whole / body_pred / body_centre
for cr in ('head', 'body_whole', 'body_pred', 'body_centre'):
    s = image_share([r for r in E1rows if r['crop_rule'] == cr])
    print(f'  crop {cr}: sharp {np.mean(list(s.values())):.3f} n {len(s)}')
# rater x list composition: rater means adjusted for distance band and tone (non-cal bursts)
pb = burst_pb(E1rows)
rows = [(KB[i]['rater'], band(float(KB[i]['fd_m'])), KB[i]['tone'], p) for i, p in pb.items() if i not in CAL]
glob = {b_: np.mean([p for q, b, t, p in rows if b == b_]) for b_ in ('<8', '8-16', '16-40', '>40')}
for q in RATERS:
    x = [(p, glob[b]) for qq, b, t, p in rows if qq == q]
    print(
        f'  {q}: raw {np.mean([a for a, _ in x]):.3f}, expected from its distance mix {np.mean([e for _, e in x]):.3f}, '
        f'residual {np.mean([a - e for a, e in x]):+.3f} (n {len(x)}) bands {dict(Counter(b for qq, b, t, p in rows if qq == q))}'
    )
# permutation test of rater effect on E1 p_b (non-cal), stratified by run
ids = [i for i in pb if i not in CAL]
yv = np.array([pb[i] for i in ids])
rv = np.array([KB[i]['rater'] for i in ids])
ru = np.array([KB[i]['run'] for i in ids])


def F(y_, r_):
    return np.var([y_[r_ == q].mean() for q in RATERS])


obs = F(yv, rv)
rng = np.random.default_rng(8)
nl = []
for _ in range(10000):
    rr = rv.copy()
    for u in np.unique(ru):
        ix = np.where(ru == u)[0]
        rr[ix] = rng.permutation(rv[ix])
    nl.append(F(yv, rr))
print(f'  rater effect on E1 p_b (var of rater means), within-run permutation p {np.mean(np.array(nl) >= obs):.3f}')
# dense clutter lead
cl = np.array([KB[i]['clutter'] for i in pb])
yy = np.array(list(pb.values()))
fdv = np.array([float(KB[i]['fd_m']) for i in pb])
d = yy[cl == 'dense'].mean() - yy[cl != 'dense'].mean()
nl = [(lambda g: yy[g].mean() - yy[~g].mean())(rng.permutation(cl == 'dense')) for _ in range(20000)]
print(
    f'dense - other p_b {d:+.3f} (n {int((cl == "dense").sum())}), permutation p {np.mean(np.abs(nl) >= abs(d)):.3f}; dense bands {dict(Counter(band(x) for x in fdv[cl == "dense"]))} runs {len({KB[i]["run"] for i in pb if KB[i]["clutter"] == "dense"})}'
)
# order-1 bursts
o1 = {r['id'] for r in A if r['order'] == '1'}
print(
    'order-1 bursts',
    len(o1),
    'calibration among them',
    len(o1 & CAL),
    'E1 judged images',
    sum(judged(r) for r in E1rows if r['id'] in o1),
)
# distance-matched perched baseline vs phase-B primary arms
bp = rd(f'{W}/park/phaseB/bursts_primary.csv')
print('phase-B primary cols', list(bp[0].keys())[:30])
pbv = {i: p for i, p in pb.items()}
bands = ('<8', '8-16', '16-40', '>40')
perB = {b_: [p for i, p in pbv.items() if band(float(KB[i]['fd_m'])) == b_] for b_ in bands}
for arm in ('TS-2 AD+2', 'TS+2 AD+2'):
    xs = [r for r in bp if r['set'] == arm]
    mix = Counter(band(float(r['fd_m'])) for r in xs)
    perm_arm = {
        b_: [p for i, p in pbv.items() if band(float(KB[i]['fd_m'])) == b_ and KB[i]['set'] == arm] for b_ in bands
    }
    w = np.array([mix[b_] for b_ in bands], float)
    w /= w.sum()
    m_all = sum(w[k] * np.mean(perB[b_]) for k, b_ in enumerate(bands))
    m_arm = sum(w[k] * (np.mean(perm_arm[b_]) if perm_arm[b_] else np.mean(perB[b_])) for k, b_ in enumerate(bands))
    print(
        f'{arm}: phase-B primary n {len(xs)} mean share {np.mean([float(r["share"]) for r in xs]):.3f}, median fd {np.median([float(r["fd_m"]) for r in xs]):.1f} m, '
        f'bands {dict(mix)}; perched reweighted to this mix: all settings {m_all:.3f}, same arm {m_arm:.3f} '
        f'(arm n per band {[len(perm_arm[b_]) for b_ in bands]})'
    )
