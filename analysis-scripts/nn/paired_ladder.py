# THROWAWAY (nn run 2 eval): paired differences net - X on the ladder (registered crop) pairs, pooled and per ISO band. Imports ladder.py.
import os, sys, numpy as np

sys.path.insert(0, 'analysis-scripts/nn')
import ladder as L


def main():
    N = os.environ['MAGPIE_DATA'] + '/_scratch/nn-design'
    scr = os.environ['MAGPIE_DATA'] + '/_scratch'
    T = L.build_table(scr, scr + '/rgd-spec/golden_P.csv')
    R, lab = L.readings(T)
    R['net'] = L.onnx_reading(T, sys.argv[1], 8)
    R['linear'] = L.onnx_reading(T, N + '/linear/linear.npz', 8)
    burst, u, D, iso = lab['burst'], lab['u'], lab['D'], lab['iso']
    P = L.pair_index(burst, u, D)
    W = list(L.boot_weights(burst, P, 2000))
    bi = iso[P[0]]
    sets = [('pooled', np.ones(len(bi), bool))] + [(n, (bi >= lo) & (bi < hi)) for n, lo, hi in L.BANDS]
    others = [
        'merged11',
        'linear',
        'merged11 + RGD (w 2.19)',
        'Green Detail registered',
        'Green Detail pair crop (circular)',
    ]
    net = R['net']
    print('net pacc pooled', L.pacc(net, P))
    for o in others:
        s = R[o]
        for bn, mb in sets:
            both = mb & np.isfinite(net[P[0]]) & np.isfinite(net[P[1]]) & np.isfinite(s[P[0]]) & np.isfinite(s[P[1]])
            a, b = L.pacc(net, P, both)[0], L.pacc(s, P, both)[0]
            c = L.ci([L.pacc(net, P, both, w)[0] - L.pacc(s, P, both, w)[0] for w in W])
            nb = len(np.unique(burst[P[0]][both]))
            print(
                f'net - {o:34s} {bn:13s} pairs {both.sum():4d} bursts {nb:2d}  net {a:.3f} other {b:.3f}  diff {a - b:+.3f} [{c[0]:+.3f}, {c[1]:+.3f}]'
            )


if __name__ == '__main__':
    main()
