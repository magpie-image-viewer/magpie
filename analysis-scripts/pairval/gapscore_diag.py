# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY diagnosis script (not part of the runtime): why do some frames of a Pair Rating burst get no Band Ladder
score in Gap Pairs (pairs.Burst.gap_scores)?

For each burst id of a pair-set json it runs pairs.prepare (content gate, registration) and pairscore.score_burst exactly as
the viewer does, then prints per frame: registered (ok) or the registration verdict (ncc, score, edge, outside), the Band
Ladder features and bl_rel (as scored in the burst), the Fusion logit, the focus distance and the maker-note AF box. For a
frame the registration dropped it also reads Band Ladder on the REFERENCE crop (no registration shift) and ranks it among
the registered frames, to show what the score would have been. One side-by-side image per burst (crops of all frames,
unscored ones framed red) goes to --out.

Run from the repository root with the environment of magpie-data/agent-env.sh:
  python analysis-scripts/pairval/gapscore_diag.py SET.json OUTDIR afp-r0-b531 afp-r0-b208 ...
OUTDIR also holds the pair_parts.json cache and a diag.json with every number. Reads RAW files only."""

import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)

import af_viewer  # noqa: E402
from field import bandladder, framenoise, pairs, pairscore, rawcrop, regdetail  # noqa: E402


FIX_NCC = 0.75  # counterfactual acceptance: ncc at low-pass sigma 4 of the wide-window match


def load_set(path, ids):
    j = json.load(open(path, encoding='utf-8'))
    return [b for b in j['bursts'] if b['id'] in ids]


def reg_verdict(b, k):
    """the registration text of frame k (pairs.Burst.why_reg) and whether it is registered"""
    return bool(b.ok[k]), b.why_reg[k] if k < len(b.why_reg) else ''


def bl_at_ref(b, k, ab):
    """Band Ladder features of frame k read at the reference's crop origin (no registration shift) or None"""
    x0, y0, side = (int(v) for v in b.crop.split(','))
    inf = rawcrop.info(b.paths[k])
    g = regdetail.region_gd(b.paths[k], inf, ab, x0, y0, side=side)
    if g and g.get('bl'):
        v = g['bl']
        return np.asarray(v['E'], float), float(v['mloc']), float(v['m'])
    return None


def probe(b, k, win_side=1200, sigmas=(2.0, 4.0, 8.0)):
    """match the reference's 360 px template (centre of the reference crop) in a wide window (win_side sensor px, centred
    on the crop centre) of frame k at several low-pass widths. Returns per sigma dict(dx, dy (sensor px shift of the match
    against the reference, positive right / down), ncc, edge) so a failed registration can be told apart: a defocus miss
    keeps a stable shift that agrees with the neighbours at a coarse sigma, a scene motion beyond the search shows an edge"""
    from field import rawfeat_cpp

    x0, y0, side = (int(v) for v in b.crop.split(','))
    off = b.meta['offs'][1]
    G = b.mos[b.ref][off[0] :: 2, off[1] :: 2]
    m = (side + 2 * pairs.PAD - pairs.TMPL) // 4  # plane px of the template's top-left in the block
    T = G[m : m + pairs.TMPL // 2, m : m + pairs.TMPL // 2].astype(np.float64)
    tx, ty = x0 - pairs.PAD + 2 * m, y0 - pairs.PAD + 2 * m  # template top-left on the sensor, approx
    inf = rawcrop.info(b.paths[k])
    cl, ct, cw, ch = inf['crop']
    wx = min(max((x0 + side // 2 - win_side // 2) & ~1, cl), cl + cw - win_side)
    wy = min(max((y0 + side // 2 - win_side // 2) & ~1, ct), ct + ch - win_side)
    win = regdetail.window(b.paths[k], wx, wy, win_side)
    S = regdetail.g1_plane(win, inf, (wx, wy))
    out = {}
    for sg in sigmas:
        A, Bl = pairs._lp0(T, sg), pairs._lp0(S, sg)
        M = pairs.ncc_map(A, Bl)
        iy, ix = np.unravel_index(np.argmax(M), M.shape)
        g1 = rawfeat_cpp.plane_offsets(inf['ph'], (wx, wy))[1]
        px, py = wx + g1[1] + 2 * int(ix), wy + g1[0] + 2 * int(iy)
        edge = iy in (0, M.shape[0] - 1) or ix in (0, M.shape[1] - 1)
        out[sg] = dict(dx=int(px - tx), dy=int(py - ty), ncc=round(float(M[iy, ix]), 3), edge=bool(edge))
    return out


def tile(b, k):
    """uint8 (CS, CS, 3) picture of frame k: its registered mosaic block when registered, else the window at the reference
    crop origin (the same development, no equalisation and no shrink: a diagnostic view)"""
    from field import rawedge  # noqa: F401

    if b.ok[k]:
        blk = b.mos[k]
    else:
        x0, y0, side = (int(v) for v in b.crop.split(','))
        bx, by = x0 - pairs.PAD, y0 - pairs.PAD
        win = rawcrop.sensor(b.paths[k], bx, by, bx + side + 2 * pairs.PAD, by + side + 2 * pairs.PAD)
        inf = rawcrop.info(b.paths[k])
        blk = win.astype(np.float32)
        from field import rawfeat_cpp

        for q, (oy, ox) in enumerate(rawfeat_cpp.plane_offsets(inf['ph'], (bx, by))):
            blk[oy::2, ox::2] -= float(inf['black'][q])
    m_t = max(float(b.mos[b.ref].mean()), 1e-6)
    blk = blk * (m_t / max(float(blk.mean()), 1e-6))
    lin = b.develop(blk, getattr(b, 'gain', 1.0))
    return b.tone(lin, False)[pairs.PAD : pairs.PAD + pairs.CS, pairs.PAD : pairs.PAD + pairs.CS]


def sheet(b, tiles, scored, path):
    from PIL import Image, ImageDraw

    n = len(tiles)
    cols = 6
    rows = (n + cols - 1) // cols
    s = 240
    im = Image.new('RGB', (cols * s, rows * (s + 18)), (30, 30, 30))
    d = ImageDraw.Draw(im)
    for k, t in enumerate(tiles):
        x, y = (k % cols) * s, (k // cols) * (s + 18)
        pic = Image.fromarray(t).resize((s - 4, s - 4), Image.LANCZOS)
        im.paste(pic, (x + 2, y + 18))
        col = (60, 200, 60) if scored[k] else (230, 40, 40)
        d.rectangle([x, y + 16, x + s - 1, y + s + 17], outline=col, width=2)
        d.text((x + 4, y + 3), f'{k} {b.names[k]} {"BL" if scored[k] else "no BL"}', fill=col)
    im.save(path)


def main():
    set_path, out, ids = sys.argv[1], sys.argv[2], sys.argv[3:]
    os.makedirs(out, exist_ok=True)
    af_viewer.CACHE_DIR = out
    res = {}
    for it in load_set(set_path, ids):
        files = [x['path'] for x in it['frames']]
        es = [x.get('es_rel') or 0 for x in it['frames']]
        ref = int(max(range(len(files)), key=lambda i: es[i]))
        key = af_viewer.pair_key(files)
        b = pairs.Burst(key, it['id'], files)
        pairs.prepare(b, ref, af_viewer.pair_cands)
        nf = b.nf
        reg, ok = list(b.reg[:nf]), list(b.ok[:nf])
        sc = pairscore.score_burst(b.paths, b.crop, reg, ok, b.noise[:nf])
        b.scores, b.score_state = sc, 'ready'
        gs = b.gap_scores()
        # Band Ladder at the reference crop for every frame, ranked with the burst's own pooled noise
        feats = [bl_at_ref(b, k, b.noise[k]) for k in range(nf)]
        have = [k for k in range(nf) if feats[k] is not None]
        ab = bandladder.pool_noise(
            np.array([b.noise[k][0] for k in have], float), np.array([b.noise[k][1] for k in have], float)
        )
        x_all, rel_all = bandladder.burst_scores(
            np.array([feats[k][0] for k in have]),
            np.array([feats[k][1] for k in have]),
            np.array([feats[k][2] for k in have]),
            ab[0],
            ab[1],
        )
        relmap = dict(zip(have, rel_all))
        # counterfactual: wide-window match at low-pass sigma 4 accepted at ncc >= FIX_NCC and not at the window edge; Band
        # Ladder read at the shifted crop of such a frame, at the registered crop of a registered one
        x0c, y0c, side_c = (int(v) for v in b.crop.split(','))
        prb = [probe(b, k) for k in range(nf)]
        fixf = [None] * nf
        fixpos = [None] * nf
        for k in range(nf):
            if b.ok[k]:
                sx, sy = x0c + 2 * int(b.reg[k][1]), y0c + 2 * int(b.reg[k][0])
            else:
                pr = prb[k][4.0]
                if pr['edge'] or pr['ncc'] < FIX_NCC:
                    continue
                sx, sy = x0c + (pr['dx'] & ~1), y0c + (pr['dy'] & ~1)
            fixpos[k] = (sx - x0c, sy - y0c)
            inf = rawcrop.info(b.paths[k])
            g = regdetail.region_gd(b.paths[k], inf, b.noise[k], sx, sy, side=side_c)
            if g and g.get('bl'):
                v = g['bl']
                fixf[k] = (np.asarray(v['E'], float), float(v['mloc']), float(v['m']))
        hv = [k for k in range(nf) if fixf[k] is not None]
        abf = bandladder.pool_noise(
            np.array([b.noise[k][0] for k in hv], float), np.array([b.noise[k][1] for k in hv], float)
        )
        _x, relf = bandladder.burst_scores(
            np.array([fixf[k][0] for k in hv]),
            np.array([fixf[k][1] for k in hv]),
            np.array([fixf[k][2] for k in hv]),
            abf[0],
            abf[1],
        )
        fixmap = dict(zip(hv, relf))
        afd = []
        _r0, _j0, af0, (cl0, ct0) = pairscore.frame_row(b.paths[b.ref])
        for k in range(nf):
            _r, _j, af_k, (cl_k, ct_k) = pairscore.frame_row(b.paths[k])
            afd.append(
                None
                if af_k is None or af0 is None
                else (
                    round((af_k[0] + af_k[2]) / 2 + cl_k - (af0[0] + af0[2]) / 2 - cl0),
                    round((af_k[1] + af_k[3]) / 2 + ct_k - (af0[1] + af0[3]) / 2 - ct0),
                )
            )
        rows = []
        for k in range(nf):
            row, _jpg, af, _c = pairscore.frame_row(b.paths[k])
            fr = sc['frames'][k]
            rows.append(
                dict(
                    k=k,
                    name=b.names[k],
                    ok=bool(b.ok[k]),
                    why_reg=b.why_reg[k] if k < len(b.why_reg) else '',
                    bl_rel=gs[k],
                    logit_crop=fr.get('logit_crop'),
                    logit_af=fr.get('logit_af'),
                    gd_z=fr.get('gd_z'),
                    rb_sn=fr.get('rb_sn'),
                    fd_mm=row.get('fd_mm'),
                    af_box=None if af is None else [round(float(v)) for v in af],
                    mach=b.mach[k],
                    bl_at_ref_crop=None if k not in relmap else round(float(relmap[k]), 3),
                    m_at_ref=None if feats[k] is None else round(feats[k][2], 2),
                )
            )
        for r in rows:
            r['probe'] = prb[r['k']]
            r['bl_fix'] = None if r['k'] not in fixmap else round(float(fixmap[r['k']]), 3)
            r['fix_shift'] = fixpos[r['k']]
            r['af_delta'] = afd[r['k']]
        res[it['id']] = dict(
            key=key, ref=b.ref, part=b.part, gate=b.gate, gate_how=b.gate_how, crop=b.crop, iso=b.meta['iso'], rows=rows
        )
        print(it['id'], key, 'ref', b.ref, 'part', b.part, 'gate', b.gate_how, b.gate)
        for r in rows:
            print(
                '  %2d %s ok=%d bl=%s atref=%s logit_crop=%s fd=%s | %s'
                % (
                    r['k'],
                    r['name'],
                    r['ok'],
                    None if r['bl_rel'] is None else round(r['bl_rel'], 3),
                    r['bl_at_ref_crop'],
                    None if r['logit_crop'] is None else round(r['logit_crop'], 2),
                    r['fd_mm'],
                    r['why_reg'],
                )
                + ' afd %s fix %s bl_fix %s probe ' % (r['af_delta'], r['fix_shift'], r['bl_fix'])
                + ' '.join(
                    's%g:(%d,%d)%.2f%s' % (sg, v['dx'], v['dy'], v['ncc'], 'E' if v['edge'] else '')
                    for sg, v in r['probe'].items()
                )
            )
        sheet(b, [tile(b, k) for k in range(nf)], [v is not None for v in gs], os.path.join(out, f'{it["id"]}.png'))
    with open(os.path.join(out, 'diag.json'), 'w', encoding='utf-8') as f:
        json.dump(res, f, indent=1, default=str)


if __name__ == '__main__':
    main()
