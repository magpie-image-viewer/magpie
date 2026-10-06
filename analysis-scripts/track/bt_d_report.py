# SPDX-License-Identifier: GPL-3.0-or-later
"""Breakthrough push D: report and strips (RESEARCH, THROWAWAY; not imported by the runtime; numpy and PIL only).
Called by bt_d_eval.py (stages report, strips).

Report: per family the LOBO pick (held-out burst gets the config picked on the other seven by pooled hit@3, ties by
hit@1, then median) and the in-sample pick, each with hit@1 / hit@3 [burst bootstrap 95 % CI] / median / box
tolerance, paired differences (hit@3 and hit@1, 2000 burst draws, per-burst signs) against H3, agent B's XFeat pick
XF, agent A's DH and agent C's LF[L] (the DINO reference), survival, never-lost share, recovery, per-burst hit@3.
FR is picked by a nested LOBO: the base config first, then the FR config (or off) on top of it, both on the other
seven bursts. Speed variants (res_d_<tag>.pkl) are compared with the same config on agent B's cache, paired.
All truth is the user's own labels; no agent labels."""

import glob
import os
import pickle

import numpy as np

import bt_b_eval as ev
import bt_c_report as cr

XF_COL, DH_COL = 'XF_r1.5_b1_R0_t', 'DH_DC_s8_p1_dax_R16_c0'
STRIP_JOBS = [('sky-birds-0731', 2), ('crow-ground-0930', 1), ('wagtail-flight-0503', 2), ('soccer-0613', 2)]


def _pk(path):
    if not os.path.exists(path):
        return {}
    with open(path, 'rb') as f:
        return pickle.load(f)


def _sub(src, pred):
    return {k: {c: P for c, P in v.items() if pred(c)} for k, v in src.items()}


def load_all(a, sfx=''):
    import bt_d_eval as de

    bdir = os.environ['BT_BDIR']
    base = os.path.dirname(bdir.rstrip('/'))
    runs = ev.load_runs(a.root3)
    rd = _pk(os.path.join(a.out, 'res_d%s.pkl' % sfx))
    rc = _pk(os.path.join(base, 'c', 'res_c.pkl'))
    ra = _pk(os.path.join(bdir, 'res_anchor.pkl'))
    ch = _pk(os.path.join(base, 'a', 'res_chain.pkl'))
    xf = _pk(os.path.join(bdir, 'res_xfeat.pkl'))
    px = os.path.join(a.out, 'res_d_xro%s.pkl' % sfx)  # the XRO family's own run (added after the first results)
    if os.path.exists(px):
        for k, v in _pk(px).items():
            rd.setdefault(k, {}).update({c: x for c, x in v.items() if c.startswith('XRO_')})
    plain = _sub(rd, lambda c: '#' not in c and '+' not in c)
    fams = {
        'XRO': _sub(plain, lambda c: c.startswith('XRO_')),
        'XRO-nc': _sub(plain, lambda c: c.startswith('XRO_') and de.chain_free(c)),
        'XON': _sub(plain, lambda c: c.startswith('XON_')),
        'XON-nc': _sub(plain, lambda c: c.startswith('XON_') and de.chain_free(c)),
        'XLF': _sub(plain, lambda c: c.startswith('XLF_')),
        'XLF-nc': _sub(plain, lambda c: c.startswith('XLF_') and de.chain_free(c)),
        'LF': _sub(rc, lambda c: c.startswith('LF_')),
        'AAfwd': _sub(ra, lambda c: c.startswith('AA_XF') and c.endswith('_fwd')),
    }
    singles = {
        'XF': {k: v[XF_COL] for k, v in xf.items()},
        'DH': {k: v[DH_COL][0] for k, v in ch.items()},
    }
    return runs, fams, singles, rd


def _EC(runs, rows, res):
    cfgs = sorted({c for v in res.values() for c in v})
    return {c: ev.errors(runs, rows, lambda r, c=c: res.get((r['burst'], r['target']), {}).get(c)) for c in cfgs}


def lobo_fr(rows, ECb, ECall, vis, frs):
    """nested LOBO: base config on the other bursts, then the FR config (or off) on top of it -> (E, picks)"""
    B = rows[0]
    EL = np.full(len(B), np.nan)
    picks = {}
    for b in sorted(set(B)):
        tr = vis & (B != b)
        base = max(ECb, key=lambda c: ev._key(ECb[c], rows, tr))
        opts = [base] + [base + '+' + f for f in frs if base + '+' + f in ECall]
        best = max(opts, key=lambda c: ev._key(ECall[c], rows, tr))
        picks[b] = best
        EL[B == b] = ECall[best][B == b]
    return EL, picks


def stage_report(a):
    import bt_d_eval as de

    sfx = '_' + a.kp if a.kp else ''  # --kp <tag>: the report of a speed-variant cache (res_d_<tag>.pkl)
    runs, fams, singles, rd = load_all(a, sfx)
    rows = ev.rows_of(runs)
    B, RI, FI, T, W, D, V = rows
    vis = V
    eps = ev.episodes(runs, rows)
    path = os.path.join(a.out, 'report_d%s.txt' % sfx)
    out = open(path, 'w')

    def pr(s=''):
        print(s)
        out.write(s + '\n')

    pr(f'rows: {int(vis.sum())} visible, {int((~vis).sum())} occluded; {len(runs)} runs; {len(eps)} occlusion episodes')
    EH = ev.errors(runs, rows, lambda r: r['m'][ev.BASE][0])
    cols = {'H3': EH}
    for n, res in singles.items():
        cols[n] = ev.errors(runs, rows, lambda r, res=res: res.get((r['burst'], r['target'])))
    picks, every = {}, {}
    for f, res in fams.items():
        EC = _EC(runs, rows, res)
        if not EC:
            continue
        EL, pk, ins = ev.lobo(rows, EC, vis)
        cols[f + '[L]'] = EL
        cols[f + '[i]'] = EC[ins]
        picks[f] = (len(EC), ins, pk)
        every[f] = EC
    # Fine Recentre on top of each D family (nested LOBO) and on the in-sample pick
    frs = [de.frname(c) for c in de.fr_grid()]
    allres = _sub(rd, lambda c: '#' not in c)
    for f in ('XON', 'XON-nc', 'XLF', 'XLF-nc'):
        if f not in every or sfx:
            continue
        ECb = every[f]
        ECall = dict(ECb)
        for c in ECb:
            for fr in frs:
                ECall[c + '+' + fr] = ev.errors(
                    runs, rows, lambda r, n=c + '+' + fr: allres.get((r['burst'], r['target']), {}).get(n)
                )
        EL, pk = lobo_fr(rows, ECb, ECall, vis, frs)
        cols[f + '+FR[L]'] = EL
        picks[f + '+FR'] = (len(ECb) * (len(frs) + 1), '(nested)', pk)
        every[f + '+FR(ins base)'] = {
            c: ECall[c] for c in [picks[f][1]] + [picks[f][1] + '+' + fr for fr in frs] if c in ECall
        }
    refs = {'H3': EH, 'XF': cols['XF'], 'DH': cols['DH'], 'LF': cols.get('LF[L]', EH)}
    pr('\n== picks')
    for f, (n, ins, pk) in picks.items():
        pr(f'{f}: {n} configs; in-sample {ins}; LOBO ' + ', '.join(f'{b}:{c}' for b, c in pk.items()))
    pr(
        '\n== visible rows: hit@1 / hit@3 [CI] / median % / boxtol % | paired d hit@3 [CI] signs; d hit@1 [CI] vs H3,'
        ' XF, DH, LF[L] (DINO) | survival median / never-lost % | recovery %'
    )
    for n, E in cols.items():
        pr(cr._line(n, E, rows, vis, refs, runs, eps))
    pr('\n== per burst hit@3 % (visible rows)')
    bursts = sorted(set(B))
    pr(' ' * 40 + ' '.join(f'{b[:10]:>10s}' for b in bursts))
    for n, E in cols.items():
        pr(f'{n:40s} ' + ' '.join(f'{ev._hit(E[vis & (B == b)], 3.0):10.1f}' for b in bursts))
    pr('\n== every config: hit@1 / hit@3 / median | d hit@3 vs XF')
    sx = ev.stats(cols['XF'], rows, vis)['hit3']
    for f, EC in every.items():
        if f in ('LF', 'AAfwd'):
            continue
        pr(f'-- {f} ({len(EC)} configs)')
        for c, E in EC.items():
            s = ev.stats(E, rows, vis)
            pr(f'{c:52s} {s["hit1"]:5.1f} / {s["hit3"]:5.1f} / {s["med"]:5.2f} | {s["hit3"] - sx:+5.1f}')
    # XON accepted-source shares of the in-sample pick
    if 'XON' in picks:
        ins = picks['XON'][1]
        src = np.concatenate([v[ins + '#src'][1:] for v in rd.values() if ins + '#src' in v])
        pr(
            f'\n{ins}: frames accepted match {np.mean(src == 0) * 100:.1f} %, trust {np.mean(src == 1) * 100:.1f} %, '
            f'H3 fill {np.mean(src == 2) * 100:.1f} % of {len(src)}'
        )
    out.close()
    print('->', path)


def speed_acc(a, cfgs):
    """paired accuracy of the speed variants (res_d_<tag>.pkl) against agent B's cache (res_d.pkl), same configs"""
    runs = ev.load_runs(a.root3)
    rows = ev.rows_of(runs)
    vis = rows[6]
    base = _pk(os.path.join(a.out, 'res_d.pkl'))
    lines = []
    for p in sorted(glob.glob(os.path.join(a.out, 'res_d_*.pkl'))):
        tag = os.path.basename(p)[6:-4]
        if 'xro' in tag or tag.startswith(('tit', 'crow', 'reeds', 'sky', 'soccer', 'tern', 'wagtail')):
            continue  # the XRO family run and smoke tests, not speed variants
        var = _pk(p)
        for c in cfgs:
            E0 = ev.errors(runs, rows, lambda r: base.get((r['burst'], r['target']), {}).get(c))
            E1 = ev.errors(runs, rows, lambda r: var.get((r['burst'], r['target']), {}).get(c))
            if np.isnan(E1).all():
                continue
            s0, s1 = ev.stats(E0, rows, vis), ev.stats(E1, rows, vis)
            bp = ev.boot_pairs(rows, E1, E0, vis)
            sg, _ = ev.signs(rows, E1, E0, vis)
            lines.append(
                f'{tag:14s} {c:40s} hit@1 {s1["hit1"]:5.1f} (base {s0["hit1"]:5.1f}) hit@3 {s1["hit3"]:5.1f} (base '
                f'{s0["hit3"]:5.1f}) | d hit@3 {bp["hit3"][0]:+5.1f} [{bp["hit3"][1]:+.1f}, {bp["hit3"][2]:+.1f}] {sg};'
                f' d hit@1 {bp["hit1"][0]:+5.1f} [{bp["hit1"][1]:+.1f}, {bp["hit1"][2]:+.1f}]'
            )
    xro = os.path.join(a.out, 'res_d_xro.pkl')
    if os.path.exists(xro):  # ROI keypoints against the base XON config on the global keypoints
        var = _pk(xro)
        names = sorted({n for d in var.values() for n in d if n.startswith('XRO_') and '#' not in n})
        for n in names:
            c = 'XON_' + n[4:].rsplit('_h', 1)[0]
            E0 = ev.errors(runs, rows, lambda r: base.get((r['burst'], r['target']), {}).get(c))
            E1 = ev.errors(runs, rows, lambda r: var.get((r['burst'], r['target']), {}).get(n))
            s0, s1 = ev.stats(E0, rows, vis), ev.stats(E1, rows, vis)
            bp = ev.boot_pairs(rows, E1, E0, vis)
            sg, _ = ev.signs(rows, E1, E0, vis)
            lines.append(
                f'{n:55s} hit@1 {s1["hit1"]:5.1f} (base {s0["hit1"]:5.1f}) hit@3 {s1["hit3"]:5.1f} (base '
                f'{s0["hit3"]:5.1f}) | d hit@3 {bp["hit3"][0]:+5.1f} [{bp["hit3"][1]:+.1f}, {bp["hit3"][2]:+.1f}] {sg};'
                f' d hit@1 {bp["hit1"][0]:+5.1f} [{bp["hit1"][1]:+.1f}, {bp["hit1"][2]:+.1f}]'
            )
    return lines


SPEED_CFGS = (  # the in-sample picks of the first run (and the XLF source pass)
    'XON_ch3_l0.15_cb1_t1_med',
    'XON_none_cb0_t0_near',
    'XON_none_cb0_t0_med',
    'XLF_ch3_G10_l0.5_A3',
    'XLF_h3_G10_l0.5_A3',
)


def speed_lobo(a):
    """family LOBO (XON, XLF) on each speed-variant cache, paired against the family LOBO on agent B's cache"""
    runs = ev.load_runs(a.root3)
    rows = ev.rows_of(runs)
    vis = rows[6]
    base = _pk(os.path.join(a.out, 'res_d.pkl'))
    lines = []
    for fam in ('XON_', 'XLF_'):
        E0, _, _ = ev.lobo(
            rows,
            _EC(runs, rows, _sub(base, lambda c, fam=fam: c.startswith(fam) and '+' not in c and '#' not in c)),
            vis,
        )
        for tag in ('onnx', 'prvw', 's8', 'k2048', 'k1024', 'skip2'):
            var = _pk(os.path.join(a.out, 'res_d_%s.pkl' % tag))
            EC = _EC(runs, rows, _sub(var, lambda c, fam=fam: c.startswith(fam) and '+' not in c and '#' not in c))
            if not EC:
                continue
            E1, pk, ins = ev.lobo(rows, EC, vis)
            s0, s1 = ev.stats(E0, rows, vis), ev.stats(E1, rows, vis)
            bp = ev.boot_pairs(rows, E1, E0, vis)
            sg, _ = ev.signs(rows, E1, E0, vis)
            lines.append(
                f'{tag:6s} {fam[:-1]}[L] ({len(EC)} configs) hit@1 {s1["hit1"]:5.1f} (base {s0["hit1"]:5.1f}) hit@3 '
                f'{s1["hit3"]:5.1f} (base {s0["hit3"]:5.1f}) med {s1["med"]:.2f} | d hit@3 {bp["hit3"][0]:+5.1f} '
                f'[{bp["hit3"][1]:+.1f}, {bp["hit3"][2]:+.1f}] {sg}; d hit@1 {bp["hit1"][0]:+5.1f} '
                f'[{bp["hit1"][1]:+.1f}, {bp["hit1"][2]:+.1f}]; in-sample {ins} {ev.stats(EC[ins], rows, vis)["hit3"]:.1f}'
            )
    return lines


def stage_speed(a):
    lines = (
        speed_acc(a, SPEED_CFGS)
        + ['', 'family LOBO per cache, paired vs the family LOBO on agent B cache']
        + speed_lobo(a)
    )
    txt = '\n'.join(
        ['paired vs the same config on agent B torch cache (res_d.pkl); visible rows, burst bootstrap'] + lines
    )
    print(txt)
    with open(os.path.join(a.out, 'speed_acc.txt'), 'w') as f:
        f.write(txt + '\n')


def stage_strips(a):
    """--best cfg: green user label, blue H3, red XF, orange the config (any res_d column)"""
    from PIL import Image, ImageDraw

    runs, fams, singles, rd = load_all(a)
    name = a.best
    bdir = os.environ['BT_BDIR']
    os.makedirs(os.path.join(a.out, 'strips'), exist_ok=True)
    for r in runs:
        key = (r['burst'], r['target'])
        if key not in STRIP_JOBS:
            continue
        rgb = np.load(os.path.join(bdir, 'cache', r['burst'], 'rgb2.npy'), mmap_mode='r')
        sc = r['w'] / rgb.shape[2]
        half = int(cr.HALF * r['w'] / sc)
        side = 2 * half
        frames = list(range(0, len(r['frames']), cr.STEP))
        ncol = 10
        sheet = Image.new('RGB', (ncol * side, ((len(frames) + ncol - 1) // ncol) * (side + 14)), (20, 20, 20))
        d = ImageDraw.Draw(sheet)
        PH = r['m'][ev.BASE][0]
        meths = [(singles['XF'].get(key), (255, 40, 40)), (rd.get(key, {}).get(name), (255, 160, 0))]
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
            ox, oy = (i % ncol) * side, (i // ncol) * (side + 14)
            sheet.paste(tile, (ox, oy))
            d.text(
                (ox + 2, oy + side), f'f{k}' + ('' if r['vis'][j] or not r['lab'][j] else ' occ'), fill=(230, 230, 230)
            )
        p = os.path.join(a.out, 'strips', f'{r["burst"]}_t{r["target"]}.png')
        sheet.save(p)
        print(p, f'green user, blue H3, red XF, orange {name}')
