"""C1 REF copies: how the REF was chosen (stage-1 main rater 1:1 'sharp' vs fallback) and the stage-2 sharp share of
REF copies by source; implied pre-t0 share if REF copies had the true share implied by their source."""

exec(open('v_c1.py').read().split("two_group(J, 'C1 main')")[0])
bk2 = {(int(r['order']), r['id']): r for r in rd(f'{W}/park/blind_key.csv')}
s1f = {}
for R, (lo, hi) in RANGES.items():
    for r in rd(f'{W}/park_blind/ratings_frames_{R}.csv'):
        # frame rows carry only id; map id->B through the main-rater burst rows
        pass
idB = {}
for R, (lo, hi) in RANGES.items():
    for r in rd(f'{W}/park_blind/ratings_bursts_{R}.csv'):
        o = int(r['order'])
        if lo <= o <= hi:
            idB[(R, r['id'])] = int(bk2[(o, r['id'])]['B'])
for R in RANGES:
    for r in rd(f'{W}/park_blind/ratings_frames_{R}.csv'):
        if (R, r['id']) in idB:
            s1f[(idB[(R, r['id'])], int(r['frame']))] = r
isref = {k: any(x['isref'] for x in imgs[k]) for k in imgs}
src = Counter()
byq = defaultdict(list)
for k, v in imgs.items():
    if not isref[k]:
        continue
    f = s1f.get(k)
    s = (f['rating'], f['source']) if f else ('not rated', '')
    src[s] += 1
    if k in J:
        byq[s].append(J[k])
print('REF-copy frames by stage-1 main-rater call on that frame:', dict(src))
for s, v in byq.items():
    print(f'   {s}: stage-2 sharp share {np.mean(v):.2f} n {len(v)}')
# stage-1 main-rater 1:1 calls on non-REF pre-t0 frames
c = Counter()
for k in imgs:
    if isref[k]:
        continue
    f = s1f.get(k)
    c[(f['rating'], f['source']) if f else ('not rated', '')] += 1
print('non-REF pre-t0 frames by stage-1 call:', dict(c))
