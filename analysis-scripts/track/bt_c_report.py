# SPDX-License-Identifier: GPL-3.0-or-later
"""Breakthrough push, idea agent C: report, strips and cold timing of round C (RESEARCH, THROWAWAY; not imported by the
runtime; repo venv, numpy and PIL only). Called by bt_c_eval.py (stages report, strips, timing).

Report: per family the LOBO pick (held-out burst gets the config picked on the other seven by pooled hit@3, ties by
hit@1, then median) and the in-sample pick, each with hit@1 / hit@3 [burst bootstrap 95 % CI] / median / box
tolerance, paired differences against H3, against agent B's SM_S2048_T3_R32_g1 and against agent A's DH (hit@3 and
hit@1, 2000 burst draws, per-burst signs), first-loss survival, never-lost share, recovery within 5 frames, per-burst
hit@3; for anchor families the anchor precision (share of anchors on a visible user label within 1 % / 3 % of the
width) and the anchors per target, and the oracle (truth points at the same anchor frames). Every config of every
family is listed as well. All truth is the user's own labels; no agent labels."""

import os
import pickle
import time

import numpy as np

import bt_b_eval as ev

SM_COL, DH_COL = 'SM_S2048_T3_R32_g1', 'DH_DC_s8_p1_dax_R16_c0'
STRIP_JOBS = [
    ('sky-birds-0731', 2),
    ('crow-ground-0930', 1),
    ('soccer-0613', 2),
    ('wagtail-flight-0503', 2),
    ('tern-flight-0807', 2),
]
STEP, HALF = 3, 0.035  # strip frame step and crop half side as a share of the width (as agent B's strips)


def _pk(path):
    if not os.path.exists(path):
        return {}
    with open(path, 'rb') as f:
        return pickle.load(f)


def load_all(a):
    """-> (runs, families {name: {key: {config: P}}}, singles {name: {key: P}}, aux {key: {config: dict}})"""
    bdir = os.environ['BT_BDIR']
    adir = os.path.join(os.path.dirname(bdir.rstrip('/')), 'a')
    runs = ev.load_runs(a.root3)
    dino = _pk(os.path.join(bdir, 'res_dino.pkl'))
    dino6 = _pk(os.path.join(a.out, 'res_dino6.pkl'))
    smf = _pk(os.path.join(a.out, 'res_smf.pkl'))
    rc = _pk(os.path.join(a.out, 'res_c.pkl'))
    aux = _pk(os.path.join(a.out, 'aux_c.pkl'))
    ch = _pk(os.path.join(adir, 'res_chain.pkl'))
    xf = _pk(os.path.join(bdir, 'res_xfeat.pkl'))

    def sub(src, pred):
        return {k: {c: P for c, P in v.items() if pred(c)} for k, v in src.items()}

    fams = {}
    smg = {k: dict(v) for k, v in sub(dino, lambda c: c.startswith('SM_') and '#' not in c).items()}
    for k, v in sub(dino6, lambda c: c.startswith('SM_') and '#' not in c).items():
        smg.setdefault(k, {}).update(v)
    fams['SMg'] = smg
    if smf:
        fams['SMF'] = sub(smf, lambda c: '#' not in c)
    for f, pre in (
        ('RA', 'RA_'),
        ('LF', 'LF_'),
        ('CB', 'CB'),
        ('AA_SM', 'AA_'),
        ('ORA_RA', 'ORA_RA_'),
        ('ORA_LF', 'ORA_LF_'),
    ):
        fams[f] = sub(rc, lambda c, pre=pre: c.startswith(pre))
    singles = {
        'SM': {k: v[SM_COL] for k, v in dino.items()},
        'DH': {k: v[DH_COL][0] for k, v in ch.items()},
        'XF': {k: v['XF_r1.5_b1_R0_t'] for k, v in xf.items()},
    }
    return runs, fams, singles, aux


def anchor_stats(runs, aux, cfg):
    """-> (anchors per target excluding the seed, number of anchors on a visible user label, % within 1 %, % within 3 %)"""
    n, e = [], []
    for r in runs:
        d = aux.get((r['burst'], r['target']), {}).get(cfg)
        if d is None:
            continue
        an = [(j, p) for j, p in d['anchors'] if j > 0]
        n.append(len(an))
        for j, p in an:
            if j < len(r['frames']) and r['lab'][j] and r['vis'][j]:
                e.append(float(np.hypot(*(np.asarray(p) - r['truth'][j]))) / r['w'] * 100)
    e = np.array(e)
    if not n:
        return None
    return (
        float(np.mean(n)),
        len(e),
        float(np.mean(e < 1) * 100) if len(e) else np.nan,
        float(np.mean(e < 3) * 100) if len(e) else np.nan,
    )


def _line(name, E, rows, vis, refs, runs, eps):
    s = ev.stats(E, rows, vis)
    h3 = ev.boot_ci(rows, E, vis)
    out = (
        f'{name:40s} {s["hit1"]:5.1f} / {h3[0]:5.1f} [{h3[1]:.1f}, {h3[2]:.1f}] / {s["med"]:5.2f} / {s["boxtol"]:5.1f}'
    )
    for rn, ER in refs.items():
        if ER is E:
            out += f' | vs {rn}: ' + '-' * 10
            continue
        bp = ev.boot_pairs(rows, E, ER, vis)
        sg, _ = ev.signs(rows, E, ER, vis)
        out += (
            f' | vs {rn}: {bp["hit3"][0]:+5.1f} [{bp["hit3"][1]:+.1f}, {bp["hit3"][2]:+.1f}] {sg};'
            f' {bp["hit1"][0]:+5.1f} [{bp["hit1"][1]:+.1f}, {bp["hit1"][2]:+.1f}]'
        )
    sv = ev.survival(runs, rows, E)
    rc = ev.recovery(runs, rows, E, eps)
    return out + f' | {sv[0]:4.1f} / {sv[1]:4.1f} | {rc[0]:4.1f}'


def stage_report(a):
    runs, fams, singles, aux = load_all(a)
    rows = ev.rows_of(runs)
    B, RI, FI, T, W, D, V = rows
    vis = V
    eps = ev.episodes(runs, rows)
    path = os.path.join(a.out, 'report_c.txt')
    out = open(path, 'w')

    def pr(s=''):
        print(s)
        out.write(s + '\n')

    pr(f'rows: {int(vis.sum())} visible, {int((~vis).sum())} occluded; {len(runs)} runs; {len(eps)} occlusion episodes')
    EH = ev.errors(runs, rows, lambda r: r['m'][ev.BASE][0])
    cols = {'H3': EH}
    for n, res in singles.items():
        cols[n] = ev.errors(runs, rows, lambda r, res=res: res.get((r['burst'], r['target'])))
    refs = {'H3': EH, 'SM': cols['SM'], 'DH': cols['DH']}
    picks = {}
    every = {}
    for f, res in fams.items():
        cfgs = sorted({c for v in res.values() for c in v})
        if not cfgs:
            continue
        EC = {c: ev.errors(runs, rows, lambda r, c=c: res.get((r['burst'], r['target']), {}).get(c)) for c in cfgs}
        EL, pk, ins = ev.lobo(rows, EC, vis)
        cols[f + '[L]'] = EL
        cols[f + '[i]'] = EC[ins]
        picks[f] = (len(cfgs), ins, pk)
        every[f] = EC
    pr('\n== picks')
    for f, (n, ins, pk) in picks.items():
        pr(f'{f}: {n} configs; in-sample {ins}; LOBO ' + ', '.join(f'{b}:{c}' for b, c in pk.items()))
    pr(
        '\n== visible rows: hit@1 / hit@3 [CI] / median % / boxtol % | paired d hit@3 [CI] signs; d hit@1 [CI] vs H3,'
        ' SM, DH | survival median / never-lost % | recovery %'
    )
    for n, E in cols.items():
        pr(_line(n, E, rows, vis, refs, runs, eps))
    pr('\n== per burst hit@3 % (visible rows)')
    bursts = sorted(set(B))
    pr(' ' * 40 + ' '.join(f'{b[:10]:>10s}' for b in bursts))
    for n, E in cols.items():
        pr(f'{n:40s} ' + ' '.join(f'{ev._hit(E[vis & (B == b)], 3.0):10.1f}' for b in bursts))
    pr(
        '\n== anchors of the in-sample picks: anchors per target (excluding the seed) / anchors on visible labels / within 1 % / within 3 %'
    )
    for f, (n, ins, pk) in picks.items():
        st = anchor_stats(runs, aux, ins)
        if st:
            pr(f'{f:8s} {ins:40s} {st[0]:6.1f} / {st[1]:4d} / {st[2]:5.1f} / {st[3]:5.1f}')
    pr(
        '\n== every config: hit@1 / hit@3 / median | d hit@3 vs SM | anchors per target / anchor within 1 % / within 3 %'
    )
    for f, EC in every.items():
        pr(f'-- {f} ({len(EC)} configs)')
        for c, E in EC.items():
            s = ev.stats(E, rows, vis)
            d = s['hit3'] - ev.stats(cols['SM'], rows, vis)['hit3']
            st = anchor_stats(runs, aux, c)
            ex = f' | {st[0]:5.1f} / {st[2]:5.1f} / {st[3]:5.1f}' if st else ''
            pr(f'{c:44s} {s["hit1"]:5.1f} / {s["hit3"]:5.1f} / {s["med"]:5.2f} | {d:+5.1f}{ex}')
    out.close()
    print('->', path)


def stage_timing(a):
    """cold timing: the in-sample picks (or --best a,b) re-run on every target with an empty carry cache"""
    import bt_c_eval as ce
    import point_eval3 as pe3

    names = [n for n in a.best.split(',') if n]
    dino, xf, chain = ce.load_inputs()
    cf = {ce.cname(c): c for c in ce.ra_grid() + ce.lf_grid() + ce.cb_grid()}
    lines = []
    tot = {n: [0.0, 0] for n in names}
    for b in sorted({r['burst'] for r in ev.load_runs(a.root3)}):
        runs = [r for r in ev.load_runs(a.root3) if r['burst'] == b]
        ctx = pe3.Ctx3(a.root, a.root3, b)
        for r in runs:
            key = (r['burst'], r['target'])
            for n in names:
                t0 = time.perf_counter()
                t = ce.Tgt(ctx, r, dino[key], xf[key], chain[key])
                c = cf[n]
                if c['fam'] == 'RA':
                    ce.run_ra(t, c)
                elif c['fam'] == 'LF':
                    ce.run_lf(t, c)
                else:
                    ce.run_cb(t, c)
                tot[n][0] += time.perf_counter() - t0
                tot[n][1] += t.m - 1
    for n, (s, m) in tot.items():
        lines.append(
            f'{n}: {s / m * 1e3:.1f} ms per frame cold (perf_counter, one process, OMP 1, {m} frames; on top of the'
            ' cached SM run, the cached KLT / affine of rounds 2-3 and the cached chain)'
        )
    with open(os.path.join(a.out, 'timing_c.txt'), 'a') as f:
        for ln in lines:
            print(ln)
            f.write(ln + '\n')


def stage_strips(a):
    """--best cfg[,cfg2]: green user label, blue H3, red SM, orange the first config, magenta the second; yellow
    square: an anchor of the first config at this frame"""
    from PIL import Image, ImageDraw

    runs, fams, singles, aux = load_all(a)
    names = [n for n in a.best.split(',') if n]
    allc = {}
    for res in fams.values():
        for k, v in res.items():
            allc.setdefault(k, {}).update(v)
    bdir = os.environ['BT_BDIR']
    os.makedirs(os.path.join(a.out, 'strips'), exist_ok=True)
    for r in runs:
        key = (r['burst'], r['target'])
        if key not in STRIP_JOBS:
            continue
        rgb = np.load(os.path.join(bdir, 'cache', r['burst'], 'rgb2.npy'), mmap_mode='r')
        sc = r['w'] / rgb.shape[2]
        half = int(HALF * r['w'] / sc)
        side = 2 * half
        frames = list(range(0, len(r['frames']), STEP))
        ncol = 10
        sheet = Image.new('RGB', (ncol * side, ((len(frames) + ncol - 1) // ncol) * (side + 14)), (20, 20, 20))
        d = ImageDraw.Draw(sheet)
        PH = r['m'][ev.BASE][0]
        meths = [(singles['SM'].get(key), (255, 40, 40))] + [
            (allc.get(key, {}).get(n), col) for n, col in zip(names, [(255, 160, 0), (255, 0, 255)])
        ]
        anc = {j for j, _ in aux.get(key, {}).get(names[0], {}).get('anchors', [])} if names else set()
        for i, j in enumerate(frames):
            k = r['frames'][j]
            c = (
                r['truth'][j]
                if np.isfinite(r['truth'][j]).all()
                else (PH[j] if np.isfinite(PH[j]).all() else r['truth'][0])
            )
            cx, cy = int(c[0] / sc), int(c[1] / sc)
            x0 = min(max(cx - half, 0), rgb.shape[2] - side)
            y0 = min(max(cy - half, 0), rgb.shape[1] - side)
            tile = Image.fromarray(np.ascontiguousarray(rgb[k, y0 : y0 + side, x0 : x0 + side]))
            td = ImageDraw.Draw(tile)

            def mark(p, col, rad=6, kind='x'):
                if p is None or not np.isfinite(p).all():
                    return
                x, y = p[0] / sc - x0, p[1] / sc - y0
                if kind == 'o':
                    td.ellipse([x - rad, y - rad, x + rad, y + rad], outline=col, width=2)
                else:
                    td.line([x - rad, y - rad, x + rad, y + rad], fill=col, width=2)
                    td.line([x - rad, y + rad, x + rad, y - rad], fill=col, width=2)

            if r['lab'][j] and r['vis'][j]:
                mark(r['truth'][j], (0, 255, 0) if r['src'][j] == 'user' else (0, 140, 0), 8, 'o')
            mark(PH[j], (60, 120, 255))
            for P, col in meths:
                if P is not None:
                    mark(P[j], col)
            if j in anc:
                td.rectangle([1, 1, side - 2, side - 2], outline=(255, 230, 0), width=2)
            ox, oy = (i % ncol) * side, (i // ncol) * (side + 14)
            sheet.paste(tile, (ox, oy))
            d.text(
                (ox + 2, oy + side), f'f{k}' + ('' if r['vis'][j] or not r['lab'][j] else ' occ'), fill=(230, 230, 230)
            )
        p = os.path.join(a.out, 'strips', f'{r["burst"]}_t{r["target"]}.png')
        sheet.save(p)
        print(p, 'green user, blue H3, red SM, ' + ', '.join(f'{c} {n}' for c, n in zip(['orange', 'magenta'], names)))
