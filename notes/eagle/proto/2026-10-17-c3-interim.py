# PROTOTYPE, not runtime code. eagle 2026-10-17, interim look of notes/eagle/2026-10-17-c3-pairfit-design.md (section 9).
"""Interim look at the first new pair stacks (card-2026-10-17 set, the user's own picks, HUMAN).

  fit      runtime pair fit per burst (replay + BT + anchor scale with the D0 mixture, as notes/eagle/proto/
           2026-10-13-r1-weights.py replay/solve): u = log2 D (px), se, c1, D0 per frame -> OUT/frames_u.csv
  extract  every frame of the rated bursts measured by the runtime path (contentmap extract.work: track.measure, with the
           RAW window kept) on two regions: the judged crop (the burst's crop shifted by the frame's registration) and
           the camera's single AF box -> OUT/extract.pkl. The RAW files are only read.
  eval     pair accuracy on the decided frame-frame picks of V0 (merged11y single-frame p: the runtime main model of the
           region, no burst terms) and of C3 / C3i / C2b (the under-rating spike's all-row fits, which are 854-set fits,
           so this is an interim look only), per region; bootstrap over scenes -> OUT/results.md

Run (main checkout, MAGPIE_TOP = the folder above it):
  MAGPIE_TOP=<top> python 2026-10-17-c3-interim.py fit|extract|eval
"""

import csv
import importlib.util
import json
import math
import os
import pickle
import sys
from collections import defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
TOP = os.environ.setdefault('MAGPIE_TOP', os.path.dirname(REPO))
OUT = os.path.join(TOP, 'sparrow-scratch', 'underrate-interim')
PICKS = os.path.join(OUT, 'picks.csv')  # scratch copy of the user's picks (the state file is never opened here)
SET = os.path.join(TOP, 'magpie-data', 'pair-sets', 'card-2026-10-17.json')
SEED = 20261017
NB = 2000
# scenes (eagle, from the crops / AF positions / time; see the design note section 9): burst key prefix -> scene
SCENE = dict(
    **{f'card1016-b{k}': 'A antenna crow on sky' for k in (118, 119, 120, 121, 122)},
    **{f'card1016-b{k}': 'B rook in tree' for k in (223, 224, 225, 226, 227, 228)},
)


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def set_items():
    d = json.load(open(SET))
    out = {}
    for it in d['bursts']:
        p0 = it['frames'][0]['path']
        key = f'{os.path.basename(os.path.dirname(p0))}/{os.path.basename(p0)}+{len(it["frames"])}'
        out[key] = it
    return out


def cmd_fit():
    R1 = load(os.path.join(HERE, '2026-10-13-r1-weights.py'), 'r1w')
    rows = R1.load_rows(PICKS)
    items = set_items()
    keys = sorted({r['burst'] for r in rows if r['burst']})
    lines = []
    with open(os.path.join(OUT, 'frames_u.csv'), 'w', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                'burst',
                'id',
                'iso',
                'frame',
                'u_log2',
                'D_px',
                'se_log2',
                'n_judged',
                'c1',
                'd0_px',
                'd0_sd_log2',
                'base',
            ]
        )
        for k in keys:
            it = items[k]
            names = [os.path.basename(f['path']) for f in it['frames']]
            rp = R1.replay(rows, k, names)
            s = R1.solve(rp, len(names))
            nfp = sum(1 for i, j, _ in rp['comps'] if i < len(names) and j < len(names))
            lines.append(
                f"{it['id']} ISO {it['iso']}: comps {len(rp['comps'])} (frame-frame {nfp}), c1 {s['c1']:.2f}, D0 {s['d0']:.2f} px "
                f"(sd {s['d0_sd']:.2f} log2), base {names[rp['base']] if rp['base'] is not None else None}, part {rp['part']}"
            )
            for i, nm in enumerate(names):
                u = s['u'][i] if s['u'] is not None else float('nan')
                se = s['se'][i] if s['se'] is not None else float('nan')
                w.writerow(
                    [
                        k,
                        it['id'],
                        it['iso'],
                        nm,
                        f'{u:.4f}',
                        f'{2**u:.3f}',
                        f'{se:.4f}',
                        int(s['cnt'][i]),
                        f"{s['c1']:.3f}",
                        f"{s['d0']:.3f}",
                        f"{s['d0_sd']:.3f}",
                        int(i == rp['base']),
                    ]
                )
    open(os.path.join(OUT, 'fit.txt'), 'w').write('\n'.join(lines) + '\n')
    print('\n'.join(lines))


def jobs():
    rows = list(csv.DictReader(open(PICKS)))
    items = set_items()
    reg, crop = {}, {}
    for r in rows:
        if not r['reg'] or r['pick'] not in ('L', 'R', 'T'):
            continue
        crop[r['burst']] = tuple(int(v) for v in r['crop'].split(',')[:2])
        ra, rb = r['reg'].split('/')
        reg[(r['burst'], r['a'])] = tuple(int(v) for v in ra.split(','))
        reg[(r['burst'], r['b'])] = tuple(int(v) for v in rb.split(','))
    out = []
    for k in sorted(crop):
        cx, cy = crop[k]
        for f in items[k]['frames']:
            nm = os.path.basename(f['path'])
            if (k, nm) not in reg:
                continue
            dy, dx = reg[(k, nm)]  # half px (field/pairs.py Burst.reg)
            out.append(
                dict(
                    kind='measure', key=(k, nm, 'crop'), path=f['path'], crop=(cx + 2 * dx, cy + 2 * dy), keep_win=True
                )
            )
            out.append(dict(kind='measure', key=(k, nm, 'af'), path=f['path'], keep_win=True))
    return out


def cmd_extract():
    sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'contentmap'))
    import extract as X  # noqa: E402  (sets the env and the import path)
    import multiprocessing as mp

    J = jobs()
    print(len(J), 'jobs', flush=True)
    with mp.get_context('fork').Pool(6, initializer=X._init) as p:  # fork: the workers inherit sys.path
        res = list(p.imap(X.work, J, chunksize=1))
    pickle.dump(res, open(os.path.join(OUT, 'extract.pkl'), 'wb'))
    print('errors', sum(bool(r['err']) for r in res), [r['err'] for r in res if r['err']][:6])


def cmd_eval():
    sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'underrate'))
    sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'contentmap'))
    import ulib as U  # noqa: E402
    import analyse_frames as AF  # noqa: E402
    import evaluate as EV  # noqa: E402
    import data as DA  # noqa: E402

    sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'rawnoise', 'calib'))
    import t4_fusion as T4  # noqa: E402
    from field import merged, rawgate  # noqa: E402

    lines = []

    def say(s=''):
        print(s, flush=True)
        lines.append(s)

    # the spike's all-row fits (854 set: retired as ground truth, used here only to score the interim arms)
    d = pickle.load(open(os.path.join(TOP, 'sparrow-scratch', 'underrate', 'data.pkl'), 'rb'))
    S = d['set']
    sn = np.where(np.isfinite(S['sn']), S['sn'], np.nanmedian(S['sn']))
    y = S['y'].astype(int)
    fr = S['iso'] >= 1600
    c2s, _, prior = EV.c2_feature(S['sums'], S['a'], S['n_eff'], S['pitch'], U.LOW, None)
    c2bs, _, priorb = EV.c2_feature(S['sums'], S['a'], S['n_eff'], S['pitch'], EV.LOWB, None)
    MODELS = [
        'V0r',
        'C1a',
        'C2b',
        'C3',
        'C3i',
    ]  # V0r: V0 refit by the same code (equals merged11 up to the spike's rows)
    full = {}
    for m in MODELS:
        X = EV.design(S['X5'], S['esn'], c2s, c2bs, 'V0' if m == 'V0r' else m)
        full[m] = T4.fit_fus(X, np.zeros((len(y), 0)), sn, S['iso'], y, fr)

    res = [r for r in pickle.load(open(os.path.join(OUT, 'extract.pkl'), 'rb')) if r.get('row')]
    fu = {(r['burst'], r['frame']): r for r in csv.DictReader(open(os.path.join(OUT, 'frames_u.csv')))}
    scores = {}  # (region, model) -> {(burst, frame): logit}
    info = {}
    for region in ('crop', 'af'):
        rr = [r for r in res if r['key'][2] == region]
        by_b = defaultdict(list)
        for r in rr:
            by_b[r['key'][0]].append(r)
        for b, rs in by_b.items():
            A, ST = AF.chain(rs)  # the burst's Frame Noise chain (one group per burst and region)
            for r, a, st in zip(rs, A, ST):
                k = (r['key'][0], r['key'][1])
                row = dict(r['row'], raw_a_used=a, raw_step=int(st))
                rawf = None
                if row.get('raw_gate') == 'on' and math.isfinite(a):
                    rawf, _ = rawgate.stored(row)
                feats, rawf, _ = rawgate.merged_inputs(row, rawf=rawf)
                withheld = rawgate.level_withheld(feats)
                lg0 = merged.logit(feats) if merged.which(feats) == 'main' else float('nan')
                scores.setdefault((region, 'V0'), {})[k] = lg0
                info[(region, k)] = dict(
                    withheld=withheld,
                    which=merged.which(feats),
                    p=1 / (1 + math.exp(-lg0)) if math.isfinite(lg0) else float('nan'),
                    lvl=merged.noedge_level(feats)
                    if withheld
                    else merged.level(1 / (1 + math.exp(-lg0)))
                    if math.isfinite(lg0)
                    else 'none',
                )
                # C-arms: the spike's inputs (data.frame_inputs logic)
                r0 = dict(key=k, row=r['row'])
                fi = DA.frame_inputs(r0, {k: dict(a=a, st=st)}, {k: r} if r.get('ex') else {})
                if fi is None or not np.isfinite(a):
                    continue
                X5 = fi['X5'][None, :]
                c2 = U.c2_post(U.c2_raw(fi['s'], a, fi['n_eff'], fi['pitch'], U.LOW), *prior)
                c2b = U.c2_post(U.c2_raw(fi['s'], a, fi['n_eff'], fi['pitch'], EV.LOWB), *priorb)
                snv = np.array([fi['sn'] if fi['sn'] is not None else np.nanmedian(S['sn'])], float)
                for m in MODELS:
                    Xm = EV.design(
                        X5, np.array([fi['esn']]), np.array([c2]), np.array([c2b]), 'V0' if m == 'V0r' else m
                    )
                    scores.setdefault((region, m), {})[k] = float(full[m].logit(Xm, snv)[0])
                info[(region, k)]['beta12'] = U.c2_raw(fi['s'], a, fi['n_eff'], fi['pitch'], EV.LOWB)['beta']
                info[(region, k)]['beta01'] = U.c2_raw(fi['s'], a, fi['n_eff'], fi['pitch'], U.LOW)['beta']

    # decided frame-frame picks (runtime replay semantics: undo pops; repeats kept)
    rows = list(csv.DictReader(open(PICKS)))
    seq = []
    for r in rows:
        if r['pick'] == 'undo':
            if seq:
                seq.pop()
            continue
        if r['pick'] in ('L', 'R', 'T'):
            seq.append(r)
    dec = [
        (r['burst'], r['a'], r['b'], r['pick'])
        for r in seq
        if not r['a'].startswith('anchor') and not r['b'].startswith('anchor')
    ]
    ties = sum(1 for x in dec if x[3] == 'T')
    dec = [x for x in dec if x[3] != 'T']
    items = set_items()
    say('# Interim: card-2026-10-17 pair picks (HUMAN), single-frame scores, no burst terms')
    say()
    say(f'Decided frame-frame judgements {len(dec)} (ties {ties} not scored), bursts {len({x[0] for x in dec})}.')
    scene_of = {k: SCENE.get(items[k]['id'], items[k]['id']) for k in items}
    say('Scenes: ' + ', '.join(f"{items[k]['id']} -> {scene_of[k]}" for k in sorted({x[0] for x in dec})))
    say()
    rng = np.random.default_rng(SEED)
    for region in ('crop', 'af'):
        say(f'## Region: {"judged crop (480 px, registered)" if region == "crop" else "camera AF box"}')
        arms = ['V0'] + MODELS
        have = [
            i
            for i, (b, a, bb, p) in enumerate(dec)
            if all(
                (b, a) in scores.get((region, m), {})
                and (b, bb) in scores.get((region, m), {})
                and np.isfinite(scores[(region, m)][(b, a)])
                and np.isfinite(scores[(region, m)][(b, bb)])
                for m in arms
            )
        ]
        say(f'pairs scored by every arm: {len(have)} of {len(dec)}')
        acc = {}
        for m in arms:
            sc = scores[(region, m)]
            acc[m] = np.array(
                [
                    (1.0 if (sc[(b, a)] > sc[(b, bb)]) == (p == 'L') else 0.0) if sc[(b, a)] != sc[(b, bb)] else 0.5
                    for (b, a, bb, p) in (dec[i] for i in have)
                ]
            )
        grp = np.array([scene_of[dec[i][0]] for i in have])
        bur = np.array([dec[i][0] for i in have])

        def draws_of(lab):
            gi = [np.where(lab == g)[0] for g in np.unique(lab)]
            return [np.concatenate([gi[j] for j in rng.integers(0, len(gi), len(gi))]) for _ in range(NB)]

        dS, dB = draws_of(grp), draws_of(bur)
        say(
            f'scenes {len(np.unique(grp))}, bursts {len(np.unique(bur))}: the scene bootstrap has too few units to mean much; the burst bootstrap is shown beside it'
        )
        say('| arm | accuracy | [95 % scene boot] | [95 % burst boot] | minus V0 | [scene boot] | [burst boot] |')
        say('|---|---|---|---|---|---|---|')
        for m in arms:
            q = lambda v: (np.percentile(v, 2.5), np.percentile(v, 97.5))  # noqa: E731
            bS = q([acc[m][ix].mean() for ix in dS])
            bB = q([acc[m][ix].mean() for ix in dB])
            eS = q([acc[m][ix].mean() - acc['V0'][ix].mean() for ix in dS])
            eB = q([acc[m][ix].mean() - acc['V0'][ix].mean() for ix in dB])
            say(
                f'| {m} | {acc[m].mean():.3f} | [{bS[0]:.3f}, {bS[1]:.3f}] | [{bB[0]:.3f}, {bB[1]:.3f}] | '
                f'{acc[m].mean() - acc["V0"].mean():+.3f} | [{eS[0]:+.3f}, {eS[1]:+.3f}] | [{eB[0]:+.3f}, {eB[1]:+.3f}] |'
            )
        say()
        say('Per burst (pairs; accuracy V0 / C3 / C3i / C2b):')
        for b in sorted(set(bur)):
            ix = np.where(bur == b)[0]
            say(
                f"- {items[b]['id']} ISO {items[b]['iso']}: {len(ix)}; {acc['V0'][ix].mean():.3f} / {acc['C3'][ix].mean():.3f} / "
                f"{acc['C3i'][ix].mean():.3f} / {acc['C2b'][ix].mean():.3f}"
            )
        say()
    # per-frame table
    say('## Frames: u (pair fit), V0 p and level per region, C3 p (crop), beta bins (0,1) / (1,2) on the crop')
    say('| burst | frame | D px | se log2 | V0 p crop | lvl crop | V0 p af | lvl af | C3 p crop | beta01 | beta12 |')
    say('|---|---|---|---|---|---|---|---|---|---|---|')
    for (b, f), r in sorted(fu.items()):
        ic, ia = info.get(('crop', (b, f)), {}), info.get(('af', (b, f)), {})
        c3 = scores.get(('crop', 'C3'), {}).get((b, f))
        say(
            f"| {items[b]['id']} | {f[:-4]} | {float(r['D_px']):.2f} | {float(r['se_log2']):.2f} | {ic.get('p', float('nan')):.3f} | {ic.get('lvl')} | "
            f"{ia.get('p', float('nan')):.3f} | {ia.get('lvl')} | {(1 / (1 + math.exp(-c3))) if c3 is not None else float('nan'):.3f} | "
            f"{ic.get('beta01', float('nan')):.2f} | {ic.get('beta12', float('nan')):.2f} |"
        )
    open(os.path.join(OUT, 'results.md'), 'w').write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    {'fit': cmd_fit, 'extract': cmd_extract, 'eval': cmd_eval}[sys.argv[1]]()
