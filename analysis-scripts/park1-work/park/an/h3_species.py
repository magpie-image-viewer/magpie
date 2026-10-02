"""H3: species / tone label per candidate burst, assigned BY EYE by the analyst from park/h3/id_1..7.jpg (first
single-box frame of each burst, colour crop 3 x box) and park/h3/chk_1.jpg (4 frames of uncertain bursts).
Not blind: the analyst had seen the H2 numbers of a few bursts (B0, B17, B126, B204) before labelling.
tone: dark    = black or black-headed birds (hooded crow: head box on the black head; rook / carrion crow; dark feral
                pigeon) and backlit silhouettes (bird against white sky: B2, B97, B196, B242, B245);
      jay     = Eurasian jay (the user's case; pinkish-brown, low-texture body, streaked crown);
      bw      = black-and-white high-contrast (great spotted woodpecker, magpie);
      light   = light or patterned small birds (white wagtail, blue / great tit, tree sparrow, robin, leaf warbler,
                brown thrush-sized bird B55, grey pigeons B123 / B128);
      none    = no bird visible in the checked frames.
flight_sky = 1 for birds only seen flying against the sky. watoff = 1 for the two WAT-off jay bursts B190/B191
(re-admitted for H3 by the user; every other WAT-off burst stays out). Output park/h3/species.csv. Usage: python3 h3_species.py"""

import pandas as pd
from load import P


def rng(a, b):
    return list(range(a, b + 1))


L = {}


def put(bs, sp, tone, sky=0):
    for B in bs:
        L[B] = (sp, tone, sky)


put([0, 1], 'robin', 'light')
put([2], 'crow (flight, sky)', 'dark', 1)
put([3, 4, 6, 7, 8, 9, 11, 15, 16], 'hooded crow', 'dark')
put([5], 'rook', 'dark')
put(rng(17, 26) + rng(27, 52), 'white wagtail', 'light')
put([54], 'hooded crow', 'dark')
put([55], 'brown thrush-sized bird', 'light')
put([56] + rng(60, 66) + rng(68, 73), 'white wagtail', 'light')
put([57, 58, 59, 67, 150], 'leaf warbler', 'light')
put(rng(74, 86) + [92, 115, 116, 117], 'great tit', 'light')
put(
    [87, 88, 89, 90, 93, 106, 107, 113, 114, 130]
    + rng(131, 149)
    + [152]
    + rng(153, 160)
    + [162, 163, 167, 168, 169, 171, 172, 173, 176]
    + rng(178, 188),
    'blue tit',
    'light',
)
put([97], 'wood pigeon (backlit, sky)', 'dark')
put([110, 218], 'none visible', 'none')
put([91], 'blue tit (no subject box)', 'light')
put([94], 'none visible (no subject box)', 'none')
put([118, 119, 120, 121, 122, 129], 'hooded crow', 'dark')
put([123, 128], 'feral pigeon (grey)', 'light')
put([124, 125, 126, 127], 'feral pigeon (dark)', 'dark')
put([161, 164, 165, 166, 170, 174, 175, 177], 'tree sparrow', 'light')
put([189], 'magpie', 'bw')
put([243], 'magpie (flight, sky)', 'bw', 1)
put([193, 232, 233, 234, 235, 236], 'jay', 'jay')
put([196], 'crow (backlit, sky)', 'dark')
put([242, 245], 'corvid (flight, sky)', 'dark', 1)
put(rng(200, 217) + rng(219, 229), 'great spotted woodpecker', 'bw')
put([230] + rng(248, 258) + [261] + rng(265, 277) + [288, 289, 290, 293], 'hooded crow', 'dark')
put([247, 260, 262, 263, 264], 'rook / carrion crow', 'dark')
put([259], 'hooded crow (blurred, foreground)', 'dark')

b = pd.read_csv(P + 'an/bursts_ge10.csv')
# the two WAT-off jay bursts, re-admitted for H3 only by the user (101EOSR5/R52_1170-1182, R52_1183-1220; run 11's span)
b = pd.concat(
    [
        b,
        pd.DataFrame(
            [
                dict(B=190, run=11, set='TS-2 AD+2', first='101EOSR5/R52_1170.CR3', n=13, fd_m=25.2),
                dict(B=191, run=11, set='TS-2 AD+2', first='101EOSR5/R52_1183.CR3', n=38, fd_m=32.4),
            ]
        ),
    ],
    ignore_index=True,
)
put([190, 191], 'jay', 'jay')
miss = sorted(set(b.B) - set(L))
assert not miss, f'unlabelled bursts {miss}'  # ranges may name non-candidate B numbers; those are ignored
s = pd.DataFrame([(B, *L[B]) for B in b.B], columns=['B', 'species', 'tone', 'flight_sky'])
s['watoff'] = s.B.isin([190, 191]).astype(int)
s = s.merge(b[['B', 'run', 'set', 'first', 'n', 'fd_m']], on='B')
s.to_csv(P + 'h3/species.csv', index=False)
print(
    s.groupby(['tone', 'species'])
    .agg(bursts=('B', 'size'), runs=('run', lambda v: ','.join(map(str, sorted(set(v))))))
    .to_string()
)
print(pd.crosstab(s.tone, s.set).to_string())
