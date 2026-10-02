from load import *

for b in ['batch10', 'batch11', 'batch12', 'batch13']:
    T = takeoffs(load(b))
    nfly = 0
    eq = 0
    back = 0
    cascade = 0
    drop_an = 0
    big = []
    for k, s in T.items():
        fly = [r for r in s if int(r['t_ms']) >= 0 and r['bird_in'] == '1']
        nfly += len(fly)
        t = [int(r['t_ms']) for r in fly]
        # analyst rule: keep strictly increasing running max
        last = -1
        kept = 0
        for x in t:
            if x > last:
                kept += 1
                last = x
        drop_an += len(t) - kept
        for i in range(1, len(t)):
            dt = t[i] - t[i - 1]
            if dt == 0:
                eq += 1
            elif dt < 0:
                back += 1
                big.append((k, fly[i]['file'], t[i - 1], t[i]))
    print(b, 'fly', nfly, 'analyst drops', drop_an, 'dt==0', eq, 'dt<0', back)
    for x in big[:8]:
        print('   back', x)
