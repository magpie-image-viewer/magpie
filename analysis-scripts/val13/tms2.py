from load import *
from datetime import datetime


def ct(r):
    return datetime.strptime(r['time'][:22], '%Y:%m:%d %H:%M:%S.%f').timestamp()


for b in ['batch10', 'batch11', 'batch12', 'batch13']:
    T = takeoffs(load(b))
    dts = []
    bad = collections.Counter()
    tot = collections.Counter()
    dcam = []
    for k, s in T.items():
        fly = [r for r in s if int(r['t_ms']) >= 0 and r['bird_in'] == '1']
        ad = fly[0]['AFAccelDecelTracking'] if fly else None
        for i in range(1, len(fly)):
            dc = ct(fly[i]) - ct(fly[i - 1])
            dt = int(fly[i]['t_ms']) - int(fly[i - 1]['t_ms'])
            if dc < 0.2:
                dts.append(dc)
            tot[ad] += 1
            if dt <= 0:
                bad[ad] += 1
                dcam.append((round(dc * 1000), dt, fly[i]['focus_state'], fly[i - 1]['z_head_mm'], fly[i]['z_head_mm']))
    print(
        b,
        'cam dt median ms',
        round(1000 * np.median(dts), 1),
        'fps~',
        round(1 / np.median(dts), 1),
        {a: f'{bad[a]}/{tot[a]}' for a in tot},
    )
    print('   examples (cam dt ms, t_ms dt, state, zh prev, zh):', dcam[:6])
