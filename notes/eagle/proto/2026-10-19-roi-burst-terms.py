# PROTOTYPE, not runtime code (eagle 2026-10-19).
"""Green Detail (gd_z) and Burst Octaves (bl) read on a per-frame ROI instead of the registered 480 px crop: burst-invariance and
pair-agreement test on the owner's pair picks (HUMAN labels: the owner's own pair ratings).

Question (owner decision B, 2026-10-19): can the two burst terms read the same ROI as the other algorithms, frame by frame, and stay
burst-invariant? Variants, all per frame of a pair burst (sensor px):

  crop480   the judged, registered 480 px crop (what pairscore and validate.py read today; the reference reading)
  roi240    the middle 240 px of the registered crop (a head-sized ROI, still registered)
  jit24     the registered 480 crop shifted per frame by an independent uniform +-24 px (a ROI that drifts with tracking or a mask)
  jit48     the same with +-48 px
  afbox     the frame's own camera AF box (C and P bursts only: the H stacks have no AF box), a square of side
            max(160, sqrt(w h)) on its centre, NOT registered (AF box mode under decision B)
  ref1..3   the runtime's Burst Registration (regdetail.plan_burst / register_frame) with the reference forced to the 1st, 2nd and
            3rd frame by the AF-box logit (C and P only): the 480 crop on that reference's AF box, registered to every frame

Burst Octaves on a ROI of any size (bo_roi): the ROI square is cut into tiles of TILE_PL plane px (72, as rb1) when it holds 2 x 2 of
them, else one tile of the largest multiple of 8 plane px that fits; the per-tile noise sd scales as in bandladder.tile_x (relsd x
ZONE_PL / tile_pl). Green Detail on any square: sharplib's export through regdetail.region_gd (side = the ROI side).

Outputs (stdout and <out>/roi_terms.json): per variant and set, the in-burst pair agreement of xrel = ln(max(gd_z, 0) + 0.1) and of
bl (burst-relative), and of the Fusion logit with the variant's two terms swapped in (the other inputs are the crop's, from the
validate.py score cache given as --scores); invariance: per burst the Spearman correlation of each variant's reading with crop480's,
and the shift of a frame's reading under the variant relative to the burst's spread (sd of the difference / sd of crop480 over the
burst). Bootstrap unit: the burst (2000 draws).

usage: .venv/bin/python 2026-10-19-roi-burst-terms.py --picks DIR --scores scores.json --out DIR --root H=<ssd> --root C=<ssd>/2026-October-16-card
       --root P=<ssd>/2026-October-16-card --root P=<ssd>
Run from a magpie worktree (imports field/). Read only on the RAWs."""

import argparse
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO', os.getcwd())
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))

import validate as V  # noqa: E402  (read_picks, boot)
from field import bandladder, framenoise, merged, rawcrop, rawfeat_cpp, regdetail  # noqa: E402
from field import pairscore  # noqa: E402

ROOTS = {}  # SET -> [DIR, ...] from --root SET=DIR (scoped roots only: no shared root, so a file number repeated on another card
# can never be picked up; this is how the validate.py card / park1 name collision is avoided)
TILE_PL = bandladder.TILE_PL
MARGIN_PL = bandladder.MARGIN_PL


def find(sname, key, name):
    d = os.path.dirname(key)
    hits = [os.path.join(r, d, name) for r in ROOTS.get(sname, []) if os.path.isfile(os.path.join(r, d, name))]
    return hits[0] if len(hits) == 1 else None


# ------------------------------------------------------------------------------------------------------------------
# Burst Octaves on an arbitrary square ROI
# ------------------------------------------------------------------------------------------------------------------
def bo_tiles(path, inf, x0, y0, side):
    """Burst Octaves tile features of the sensor square [x0, x0 + side)^2: decode the square plus MARGIN_PL plane px (the coarse
    octaves' reach) on every side, cut the two green planes, band-pass by the rb1 octaves over the whole window, tile the ROI.
    Returns (E (nt*nt, 5), mloc, m, tile_pl) or None"""
    x0, y0 = int(x0) & ~1, int(y0) & ~1
    zpl = side // 2  # ROI side in plane px
    if zpl >= 2 * TILE_PL:
        tpl = TILE_PL
    else:
        tpl = max(8, (zpl // 8) * 8)  # one tile covering most of a small ROI
    nt = max(1, zpl // tpl)
    zone = nt * tpl  # plane px actually tiled (centred in the ROI)
    off = (zpl - zone) // 2
    wpl = zone + 2 * MARGIN_PL
    wx = x0 + 2 * (off - MARGIN_PL)
    wy = y0 + 2 * (off - MARGIN_PL)
    try:
        win = rawcrop.sensor(path, wx, wy, wx + 2 * wpl + 2, wy + 2 * wpl + 2, plane_mask=regdetail.GREEN_MASK)
    except Exception:
        return None
    offs = rawfeat_cpp.plane_offsets(inf['ph'], (wx, wy))
    (r1, c1), (r2, c2) = offs[1], offs[2]
    g1 = win[r1 : r1 + 2 * wpl : 2, c1 : c1 + 2 * wpl : 2].astype(np.float64) - float(inf['black'][1])
    g2 = win[r2 : r2 + 2 * wpl : 2, c2 : c2 + 2 * wpl : 2].astype(np.float64) - float(inf['black'][2])
    if g1.shape != (wpl, wpl) or g2.shape != (wpl, wpl):
        return None
    s = bandladder._s_plane(g1, g2, ((r2 - r1) / 2.0, (c2 - c1) / 2.0))
    n0, n1 = s.shape
    r0_, r1_ = bandladder._resp(n0), bandladder._resp(n1)
    sh = np.fft.rfft2(s)
    cut = slice(MARGIN_PL, MARGIN_PL + zone)
    lv = [
        np.fft.irfft2(sh * (r0_[i][:, None] * r1_[i][None, : n1 // 2 + 1]), s=s.shape)[cut, cut]
        for i in range(len(bandladder.SIGMAS))
    ]

    def tile_mean(a):
        return a.reshape(nt, tpl, nt, tpl).mean(axis=(1, 3)).reshape(-1)

    E = np.stack([tile_mean((lv[k] - lv[k + 1]) ** 2) for k in range(bandladder.NOCT)], axis=1)
    h = bandladder.MLOC // 2
    ml = np.maximum(bandladder._box_mean(s / 2.0, bandladder.MLOC), 0.0)[
        MARGIN_PL - h : MARGIN_PL + zone - h, MARGIN_PL - h : MARGIN_PL + zone - h
    ]
    return E, tile_mean(ml), tile_mean(s[cut, cut] / 2.0), tpl


def bo_x(E, mloc, m, a, b, tpl):
    """the Region-Balanced reading of one frame's ROI tiles (bandladder.tile_x with the tile size's noise sd)"""
    g = np.asarray(bandladder.G_CAL, float)
    relsd = np.asarray(bandladder.RELSD_CAL, float) * (bandladder.ZONE_PL / tpl)
    v = 2.0 * (a * mloc + b)
    noise = g[None, :] * v[:, None]
    m2 = (np.maximum(m, 1e-6) ** 2)[:, None]
    P = (E - noise) / m2
    sd = noise * relsd[None, :] / m2
    x = np.log(np.maximum(np.maximum(P, 2.0 * sd), 1e-12)).sum(axis=1)
    use = m > bandladder.M_MIN
    return float(x[use].mean()) if use.any() else math.nan


# ------------------------------------------------------------------------------------------------------------------
def read_square(path, inf, ab, x0, y0, side):
    """(gd_z, bo tile tuple) of the sensor square"""
    gd, rb = None, None
    try:
        g = regdetail.region_gd(path, inf, ab, x0, y0, side=side)
        gd = None if not g else g.get('gd_z')
        rb = None if not g else g.get('bl')  # the runtime's 2 x 2 tiles of the middle 288 px (side 480 only)
    except Exception:
        pass
    return gd, bo_tiles(path, inf, x0, y0, side), rb


def spearman(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    ok = np.isfinite(a) & np.isfinite(b)
    if ok.sum() < 3:
        return math.nan
    ra, rb = np.argsort(np.argsort(a[ok])), np.argsort(np.argsort(b[ok]))
    return float(np.corrcoef(ra, rb)[0, 1])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--picks', required=True)
    ap.add_argument('--scores', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--sets', default='H,C,P')
    ap.add_argument(
        '--root', action='append', default=[], help='SET=DIR, tried in order; a frame must resolve under exactly one'
    )
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    for r in a.root:
        k, d = r.split('=', 1)
        ROOTS.setdefault(k, []).append(d)
    cache_path = os.path.join(a.out, 'roi_terms.json')
    res = json.load(open(cache_path)) if os.path.isfile(cache_path) else {}
    scores = json.load(open(a.scores))
    rng = np.random.default_rng(19)
    for sname in a.sets.split(','):
        groups = V.read_picks(os.path.join(a.picks, f'{sname}.csv'), sname)
        for (key, crop), g in groups.items():
            ck = f'{sname}|{key}|{crop}'
            if ck in res:
                continue
            names = g['names']
            paths = [find(sname, key, n) for n in names]
            if any(p is None for p in paths):
                print('unresolved, left out:', ck, flush=True)
                continue
            x0, y0, side = (int(v) for v in crop.split(','))
            fr = []
            for n, p in zip(names, paths):
                inf = rawcrop.info(p)
                try:
                    r = framenoise.measure_file(p, inf)
                    ab = (float(r['a']), float(r['b_g'])) if r['status'] == 0 and math.isfinite(r['a']) else None
                except Exception:
                    ab = None
                dy, dx = g['reg'][n]
                sx, sy = x0 + 2 * int(dx), y0 + 2 * int(dy)
                af = None
                try:
                    row, jpg, box, (cl, ct) = pairscore.frame_row(p)
                    if box is not None:
                        af = (box[0] + cl, box[1] + ct, box[2] + cl, box[3] + ct)  # sensor px
                except Exception:
                    pass
                fr.append(dict(name=n, path=p, inf=inf, ab=ab, sx=sx, sy=sy, af=af))
            ok_ab = [f['ab'] for f in fr if f['ab']]
            if not ok_ab:
                continue
            fill = (float(np.median([v[0] for v in ok_ab])), float(np.median([v[1] for v in ok_ab])))
            for f in fr:
                f['ab'] = f['ab'] or fill
            out = dict(names=names, var={})
            jit = {J: rng.integers(-J // 2, J // 2 + 1, size=(len(fr), 2)) * 2 for J in (24, 48)}  # even px, +-J
            specs = {
                'crop480': [(f['sx'], f['sy'], side) for f in fr],
                'roi240': [(f['sx'] + 120, f['sy'] + 120, 240) for f in fr],
            }
            for J in (24, 48):
                specs[f'jit{J}'] = [
                    (f['sx'] + int(jit[J][k, 0]), f['sy'] + int(jit[J][k, 1]), side) for k, f in enumerate(fr)
                ]
            if all(f['af'] for f in fr) and sname in ('C', 'P'):
                sq = []
                for f in fr:
                    bx = f['af']
                    s_ = int(max(160, math.sqrt(max(1.0, (bx[2] - bx[0]) * (bx[3] - bx[1])))) // 16 * 16)
                    sq.append((int((bx[0] + bx[2]) / 2 - s_ / 2), int((bx[1] + bx[3]) / 2 - s_ / 2), s_))
                specs['afbox'] = sq
            for vname, sp in specs.items():
                gd, bo, rbs = [], [], []
                for f, (qx, qy, qs) in zip(fr, sp):
                    gz, t, rb = read_square(f['path'], f['inf'], f['ab'], qx, qy, qs)
                    gd.append(gz)
                    bo.append(t)
                    rbs.append(rb)
                pa = bandladder.pool_noise(np.array([f['ab'][0] for f in fr]), np.array([f['ab'][1] for f in fr]))
                bx = [bo_x(t[0], t[1], t[2], pa[0], pa[1], t[3]) if t is not None else math.nan for t in bo]
                rx = [
                    float(
                        bandladder.rb_x(
                            np.asarray(b_['E'])[None],
                            np.asarray(b_['mloc'])[None],
                            np.asarray(b_['m'])[None],
                            pa[0],
                            pa[1],
                        )[0]
                    )
                    if b_
                    else math.nan
                    for b_ in rbs
                ]
                out['var'][vname] = dict(gd=gd, bx=bx, rx=rx, side=[q[2] for q in sp])
            # runtime Burst Registration with the reference forced (C, P: frames with an AF box)
            if sname in ('C', 'P') and all(f['af'] for f in fr):
                e = scores.get(ck)
                la = {n: (e['frames'][i].get('logit_af') if e else None) for i, n in enumerate(e['names'])} if e else {}
                order = sorted(
                    range(len(fr)), key=lambda k: -(la.get(fr[k]['name']) if la.get(fr[k]['name']) is not None else -99)
                )
                frames = [
                    dict(
                        path=f['path'],
                        inf=f['inf'],
                        ab=f['ab'],
                        box=((f['af'][0] + f['af'][2]) / 2, (f['af'][1] + f['af'][3]) / 2),
                        p=0.0,
                    )
                    for f in fr
                ]
                for j, rk in enumerate(order[:3]):
                    try:
                        plan = regdetail.plan_burst(frames, ref=rk)
                        rr = [regdetail.register_frame(plan, f, k == rk) for k, f in enumerate(frames)]
                        gd = [(r_['gd'] or {}).get('gd_z') if r_.get('ok') else None for r_ in rr]
                        bls = [(r_['gd'] or {}).get('bl') if r_.get('ok') else None for r_ in rr]
                        pa = bandladder.pool_noise(
                            np.array([f['ab'][0] for f in fr]), np.array([f['ab'][1] for f in fr])
                        )
                        bx = [
                            float(
                                bandladder.rb_x(
                                    np.asarray(b_['E'])[None],
                                    np.asarray(b_['mloc'])[None],
                                    np.asarray(b_['m'])[None],
                                    pa[0],
                                    pa[1],
                                )[0]
                            )
                            if b_
                            else math.nan
                            for b_ in bls
                        ]
                        out['var'][f'ref{j + 1}'] = dict(
                            gd=gd, bx=bx, ref=fr[rk]['name'], origin=[plan['x0'], plan['y0']]
                        )
                    except Exception as ex:
                        out['var'][f'ref{j + 1}'] = dict(error=str(ex))
            res[ck] = out
            json.dump(res, open(cache_path + '.new', 'w'))
            os.replace(cache_path + '.new', cache_path)
            print('done', ck, len(fr), 'frames', list(out['var']), flush=True)


if __name__ == '__main__':
    main()
