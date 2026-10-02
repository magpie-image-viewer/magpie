"""E1 (A5 main + variants) and E2, re-derived."""

from vcommon import *

E1rows = [r for r in A if r['box'] in ('head', 'body')]
pb = burst_pb(E1rows)
m, ci = boot_mean_bursts(pb)
cir = boot_mean_runs(pb)
runs = {int(KB[i]['run']) for i in pb}
print(
    f'E1 main: bursts {len(pb)} runs {len(runs)} mean p_b {m:.4f} CI bursts [{ci[0]:.3f},{ci[1]:.3f}] runs [{cir[0]:.3f},{cir[1]:.3f}]'
)
ish = image_share(E1rows)
pm, pci = boot_pooled(ish)
_, pcir = boot_pooled(ish, 'run')
print(f'E1 pooled: images {len(ish)} share {pm:.4f} [{pci[0]:.3f},{pci[1]:.3f}] runs [{pcir[0]:.3f},{pcir[1]:.3f}]')
v = np.array(list(pb.values()))
print('bursts 0 sharp', (v == 0).sum(), 'all sharp', (v == 1).sum(), 'SD', v.std(ddof=1).round(3))
# flow
allb = set(KB)
withbox = {r['id'] for r in E1rows}
print('bursts without subject-box image', len(allb - withbox), ' <2 judged', len(withbox - set(pb)))
nj = Counter()
for i in pb:
    if i in CAL:
        continue
    nj[sum(judged(r) for r in E1rows if r['id'] == i)] += 1
print('judged per (non-cal) burst', dict(nj))
cj = Counter(r['reason'] for r in E1rows if r['rating'] == 'cant_judge')
print('E1 cant_judge rows', sum(cj.values()), 'of', len(E1rows), dict(cj))
# each rule for calibration
pbe = {}
by = defaultdict(lambda: defaultdict(list))
for r in E1rows:
    if judged(r):
        by[r['id']][r['rater']].append(r['rating'] == 'sharp')
for i, d in by.items():
    if i in CAL:
        ps = [np.mean(x) for x in d.values() if len(x) >= 2]
        if ps:
            pbe[i] = np.mean(ps)
    elif sum(len(x) for x in d.values()) >= 2:
        pbe[i] = np.mean(sum(d.values(), []))
print('E1 each-rule', len(pbe), round(np.mean(list(pbe.values())), 4))
# by list rater (non-cal)
for q in RATERS:
    x = [p for i, p in pb.items() if i not in CAL and KB[i]['rater'] == q]
    print(f'  {q}: {np.mean(x):.3f} ({len(x)})')
# sensitivity: all judged incl pass-B rescues. Rescue rows join the burst.
resc = [r for r in B if r['kind'] == 'rescue']
allrows = E1rows + [r for r in A if r['box'] == 'none'] + resc
# rescued pass-A images should be replaced by their pass-B row: pass-A row for the same frame was cant_judge anyway
pba = burst_pb(allrows)
m2, ci2 = boot_mean_bursts(pba)
print(
    f'E1 all (A + rescues): {len(pba)} bursts mean {m2:.4f} [{ci2[0]:.3f},{ci2[1]:.3f}]; pooled {np.mean(list(image_share(allrows).values())):.4f} n {len(image_share(allrows))}'
)
pbA = burst_pb(E1rows + [r for r in A if r['box'] == 'none'])
print(f'E1 all pass-A no rescues: {len(pbA)} {np.mean(list(pbA.values())):.4f}')


# E2
def soft_cs(r):
    return r['rating'] == 'soft' and r['clutter_sharp'] == 'yes'


e2 = image_share(E1rows, soft_cs)
a, c = boot_pooled(e2)
_, cr = boot_pooled(e2, 'run')
print(f'E2 soft&cs among judged: {a:.4f} [{c[0]:.3f},{c[1]:.3f}] runs [{cr[0]:.3f},{cr[1]:.3f}]')
soft = image_share(E1rows, lambda r: r['rating'] == 'soft')
# among soft: ratio of sums of image means
num = sum(e2.values())
den = sum(soft.values())
print(
    f'E2 among soft (ratio of image-mean sums): {num / den:.4f}  soft images (fractional) {den:.1f}, images with any soft {sum(1 for v in soft.values() if v > 0)}'
)
# among soft, image-level restricted to images with soft>0: cs|soft per image
cs_given = {
    k: np.mean([r['clutter_sharp'] == 'yes' for r in rs if r['rating'] == 'soft'])
    for k, rs in images(E1rows).items()
    if any(r['rating'] == 'soft' for r in rs)
}
print(
    f'E2 among soft (per soft image, mean over soft-calling raters): {np.mean(list(cs_given.values())):.4f} n {len(cs_given)}'
)
a2, c2 = boot_pooled(cs_given)
print(f'   boot bursts [{c2[0]:.3f},{c2[1]:.3f}]')
print(
    'blur (E1 soft rows)',
    Counter(r['blur'] for r in E1rows if r['rating'] == 'soft'),
    'cs',
    Counter(r['clutter_sharp'] for r in E1rows if r['rating'] == 'soft'),
)
# per-rater clutter-sharp among soft (non-cal)
for q in RATERS:
    x = [r['clutter_sharp'] == 'yes' for r in E1rows if r['rater'] == q and r['rating'] == 'soft' and not r['cal']]
    print(f'  {q} cs|soft {np.mean(x):.2f} n {len(x)}')
