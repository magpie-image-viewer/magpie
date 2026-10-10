# THROWAWAY spike code (Smear Ellipse evaluation, 2026-10-11). Not runtime. numpy only. Reads CR3 read only.
"""Runs the Smear Ellipse reading on the AF window of every frame of a set (lab: the 1780 labelled motionfuse frames,
stack: stack0929, b705: burst 705 on the card). One RAW window decode per frame, gate on or off.
Env: SMEAR, MFUSE (scratch folders), RAWS_PARK100, RAWS_PARK101, RAWS_SAMPLES, RAWS_P30, RAWS_STACK, RAWS_B705 (raw folders, read only).
Usage: extract.py SET [N_WORKERS]   Output: $SMEAR/res_SET.pkl (list of dicts, one per frame, in set order)."""

import json
import multiprocessing as mp
import os
import pickle
import sys
import time

import numpy as np

import smearlib as sl

MF = os.environ['MFUSE']  # motionfuse scratch folder
FOLDERS = {
    'park100': os.environ['RAWS_PARK100'],
    'park101': os.environ['RAWS_PARK101'],
    'rawsamples': os.environ['RAWS_SAMPLES'],
    'p30': os.environ['RAWS_P30'],
}


def jobs(name):
    out = []
    if name == 'lab':
        d = np.load(MF + '/data.npz', allow_pickle=True)
        paths = set(d['path'].tolist())
        for k, dr in FOLDERS.items():
            for f in json.load(open(f'{MF}/fall_{k}.json'))['frames']:
                p = dr + '/' + f['file']
                if p in paths:
                    out.append((p, f))
    elif name == 'stack':
        for f in json.load(open(sl.SCR + '/fstack.json'))['frames']:
            out.append((os.environ['RAWS_STACK'] + '/' + f['file'], f))
    elif name == 'b705':
        for f in json.load(open(MF + '/f705.json'))['frames']:
            out.append((os.environ['RAWS_B705'] + '/' + f['file'], f))
    return out


KEEP = ('iso', 'exp_s', 'fl', 'mg_p', 'fa_sn', 'box_size', 'burst', 'fnum', 'af_boxes', 'img_w', 'sensor_mm')


def work(job):
    path, row = job
    r = dict(path=path, **{k: row.get(k) for k in KEEP})
    try:
        G1, G2, a, b, sh, ms = sl.read_frame(path, row)
    except Exception as e:  # noqa: BLE001
        r.update(err=str(e)[:100])
        return r
    t0 = time.perf_counter()
    try:
        q = sl.reading(G1, G2, a, b, sh)
    except Exception as e:  # noqa: BLE001
        r.update(err='est: ' + str(e)[:100])
        return r
    r.update(ms_decode=ms, ms_est=(time.perf_counter() - t0) * 1000, win=G1.shape, a=a, b=b, shift=sh)
    if q is not None:
        r.update(q)
    else:
        r.update(state='none')
    return r


def init():
    sl.init()


if __name__ == '__main__':
    name = sys.argv[1]
    nw = int(sys.argv[2]) if len(sys.argv) > 2 else 12
    J = jobs(name)
    print(name, len(J), 'frames', flush=True)
    t = time.time()
    with mp.get_context('fork').Pool(nw, initializer=init) as pool:
        res = []
        for i, r in enumerate(pool.imap(work, J, chunksize=4)):
            res.append(r)
            if i % 100 == 0:
                print(i, '%.0f s' % (time.time() - t), flush=True)
    pickle.dump(res, open(f'{sl.SCR}/res_{name}.pkl', 'wb'))
    print('done %.0f s' % (time.time() - t), 'errors', sum('err' in r for r in res))
