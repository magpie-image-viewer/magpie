"""C1 post hoc variants: crops <= 1.15 MP only; uncapped (side < 1400) only."""

exec(open('v_c1.py').read().split("two_group(J, 'C1 main')")[0])
geo = {(int(r['B']), int(r['frame']), r['kind']): r for r in rd(f'{W}/park/phaseB/crops_geometry.csv')}
mp = {k: float(geo[(k[0], k[1], 'frame')]['mp']) for k in J if (k[0], k[1], 'frame') in geo}
side = {
    k: max(
        int(geo[(k[0], k[1], 'frame')]['x1']) - int(geo[(k[0], k[1], 'frame')]['x0']),
        int(geo[(k[0], k[1], 'frame')]['y1']) - int(geo[(k[0], k[1], 'frame')]['y0']),
    )
    for k in J
    if (k[0], k[1], 'frame') in geo
}
print(
    'pre-t0 judged images with geometry',
    len(mp),
    'of',
    len(J),
    '; > 1.15 MP',
    sum(v > 1.15 for v in mp.values()),
    '; side >= 1400',
    sum(v >= 1400 for v in side.values()),
)
two_group({k: v for k, v in J.items() if mp.get(k, 9) <= 1.15}, 'C1 crops <= 1.15 MP')
two_group({k: v for k, v in J.items() if side.get(k, 9999) < 1400}, 'C1 side < 1400')
two_group({k: v for k, v in J.items() if mp.get(k, 0) > 1.15}, 'C1 crops > 1.15 MP only')
