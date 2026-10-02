"""t0-1 vs t0-2 lead: blur type, crop size/cap, REF copies, second-session, per rater."""

exec(open('v_c1.py').read().split("two_group(J, 'C1 main')")[0])
geo = {}
for r in rd(f'{W}/park/phaseB/crops_geometry.csv'):
    geo[(int(r['B']), int(r['frame']), r['kind'])] = r
print('geometry cols', list(next(iter(geo.values())).keys())[:20])
for d in (-2, -1):
    rows = [x for x in pre if x['rel'] == d]
    print(
        f't0{d}: rows {len(rows)} ratings {dict(Counter(x["rating"] for x in rows))} blur(soft) {dict(Counter(x["blur"] for x in rows if x["rating"] == "soft"))} '
        f'reasons {dict(Counter(x["reason"] for x in rows if x["rating"] == "cant_judge"))}'
    )
    mp = [float(geo[(x['B'], x['frame'], 'frame')]['mp']) for x in rows if (x['B'], x['frame'], 'frame') in geo]
    print(f'    crop MP median {np.median(mp):.2f}, share > 1.15 MP {np.mean(np.array(mp) > 1.15):.2f}, n {len(mp)}')
    for q in ('S1', 'S2', 'S3', 'S4'):
        rq = [x for x in rows if x['rater'] == q and x['rating'] in ('sharp', 'soft')]
        if rq:
            print(f'    {q}: sharp {np.mean([x["rating"] == "sharp" for x in rq]):.2f} n {len(rq)}')
