#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-19). merged14 design: score the owner's pair crops once, keep every input.
"""Score every frame of the Pair Rating crops of the sets named, with the runtime's own functions (track.measure on the judged
480 px crop, as field/pairscore.score_burst does), and keep, per frame:

  raw   the Fusion inputs of the RAW Box (fa_p, fa_tile75, sn_ref, es_n50, x_E, airy), the Empty Target state (tg_state),
        Green Detail gd_z and Burst Octaves bl_rel (burst-relative, as pairscore) -- the merged13 input dict
  jpg   the same box readings of the embedded JPEG crop (library p with the Diffraction Correction, its fa_tile75 and
        es_n50): the inputs of J5 and of a JPEG-input variant of the main model
  lum   the a-independent sums of RAW Detail (rawfeat_cpp.lum_features: S_B2, S_REF, n_B2, n_REF, mean, ob, w2), so that
        lum_r2post and lum_z2_log10 can be formed later with any noise slope a (rawfeat.lum_from_sums)
  xs    a radial G1 x G2 cross spectrum of the crop window (numpy, below): per radial bin the sum of the real part of the
        phase-corrected cross power, the sum of the squared imaginary part (a noise-only estimate: for a static scene the
        corrected cross spectrum is real, so Im carries only noise), and the bin count
  reg   the registration shift of the frame (half sensor px), its noise line (a, b)

The RAW Box input is whatever MAGPIE_RAW_BOX_SHRINK says (unset: the shipped wavelet shrink; 0: the crxfast pruned decode).
`--lite` skips Green Detail, Burst Octaves, lum and xs (the second-input run only needs the box readings).

Labels: none are read here except the frame lists of the pick copies (the owner's picks, HUMAN, are read by the eval proto).

usage: m14-score.py --set NAME=picks.csv ... --root [SET=]DIR ... --out scores.json [--lite] [--iso-max N]"""

import argparse
import json
import math
import os
import sys
import time

import numpy as np

REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))
import validate as V  # noqa: E402

from field import rawgate  # noqa: E402

LAST_READ = {}  # the last rawgate._noise_read result (the crop window's mosaic), stashed by the wrapper below
_orig_noise_read = rawgate._noise_read


def _stash_noise_read(path, row, box_read=False, window=None):
    rd = _orig_noise_read(path, row, box_read=box_read, window=window)
    LAST_READ.clear()
    LAST_READ.update(rd)
    return rd


rawgate._noise_read = _stash_noise_read

N_XS = 20  # radial bins of the cross spectrum, 0 .. 0.25 cycles per sensor px (the green-plane Nyquist)


def cross_spectrum(win, ph, origin, black):
    """radial G1 x G2 cross spectrum of a mosaic window (the green-pair rule, KNOWLEDGE section 0).

    G1 and G2 see the same scene one sensor px apart on the diagonal, with independent noise. With numpy's FFT convention
    (F(f) = sum x[n] exp(-i 2 pi f n)), if plane G2 sits d = (o2 - o1) / 2 plane px from G1, F2 = F1 exp(+i 2 pi f.d) for the
    shared scene, so F1 conj(F2) exp(+i 2 pi f.d) is real and positive for the signal; the noise term has zero mean in
    both the real and the imaginary part, with equal variance. So per bin: S = sum Re (signal + zero-mean noise) and
    N = sum Im^2 (noise power only; its sqrt is the sd of S under noise alone). Frequencies in cycles per sensor px
    (plane frequency / 2). Each plane is detrended (a plane fit) and Tukey-0.25 windowed as the Empty Target reading.
    -> dict(re (N_XS,), im2 (N_XS,), n (N_XS,), side) or None for a window under 32 plane px"""
    from field import rawfeat

    offs = rawfeat.plane_offsets(ph, origin)
    (r1, c1), (r2, c2) = offs[1], offs[2]
    g1 = win[r1::2, c1::2].astype(float) - float(black[1])
    g2 = win[r2::2, c2::2].astype(float) - float(black[2])
    h, w = min(g1.shape[0], g2.shape[0]), min(g1.shape[1], g2.shape[1])
    if h < 32 or w < 32:
        return None
    g1, g2 = g1[:h, :w], g2[:h, :w]

    def prep(g):
        yy, xx = np.mgrid[0:h, 0:w]
        A = np.column_stack([np.ones(h * w), yy.ravel(), xx.ravel()])
        coef = np.linalg.lstsq(A, g.ravel(), rcond=None)[0]
        return g - (A @ coef).reshape(h, w)

    def tukey(n, alpha=0.25):
        x = np.linspace(0, 1, n)
        t = np.ones(n)
        lo, hi = x < alpha / 2, x > 1 - alpha / 2
        t[lo] = 0.5 * (1 + np.cos(2 * np.pi / alpha * (x[lo] - alpha / 2)))
        t[hi] = 0.5 * (1 + np.cos(2 * np.pi / alpha * (x[hi] - 1 + alpha / 2)))
        return t

    wwin = np.outer(tukey(h), tukey(w))
    F1, F2 = np.fft.fft2(prep(g1) * wwin), np.fft.fft2(prep(g2) * wwin)
    fy, fx = np.fft.fftfreq(h)[:, None], np.fft.fftfreq(w)[None, :]
    dy, dx = (r2 - r1) / 2.0, (c2 - c1) / 2.0  # plane px from G1 to G2
    X = F1 * np.conj(F2) * np.exp(2j * np.pi * (fy * dy + fx * dx))
    f = np.hypot(fy, fx) / 2.0  # cycles per sensor px
    keep = (fy != 0) & (fx != 0)  # the axis lines carry row / column pattern noise (shared by G1 and G2): left out
    k = np.minimum((f / 0.25 * N_XS).astype(int), N_XS - 1)
    m = keep & (f <= 0.25)
    re = np.bincount(k[m], weights=X.real[m], minlength=N_XS)
    im2 = np.bincount(k[m], weights=(X.imag[m]) ** 2, minlength=N_XS)
    n = np.bincount(k[m], minlength=N_XS)
    return dict(re=re.tolist(), im2=im2.tolist(), n=n.tolist(), side=[h, w])


def _num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def score_burst(paths, crop, reg, lite):
    """per-frame records of one burst on its pair crop (see the module docstring)"""
    from field import bandladder, cppmodel, diffraction, framenoise, pairscore, rawcrop, rawfeat_cpp, regdetail

    x0, y0, side = (int(v) for v in crop.split(','))
    own = []
    for p in paths:  # the noise line of every frame, the burst's median where a frame has none (as pairscore)
        try:
            r = framenoise.measure_file(p, rawcrop.info(p))
            own.append((float(r['a']), float(r['b_g'])) if r['status'] == 0 and math.isfinite(r['a']) else None)
        except Exception:
            own.append(None)
    got = [v for v in own if v]
    fill = (float(np.median([v[0] for v in got])), float(np.median([v[1] for v in got]))) if got else None
    noise = [v or fill for v in own]
    out, bl = [], []
    for k, p in enumerate(paths):
        rec = dict(reg=list(reg[k]), noise=noise[k], raw=None, jpg=None, lum=None, xs=None, gd_z=None)
        out.append(rec)
        bl.append(None)
        try:
            row, jpg, _af, (cl, ct) = pairscore.frame_row(p)
        except Exception:
            continue
        rec['exif'] = dict(
            iso=row.get('iso'), fnum=row.get('fnum'), fl=row.get('fl'), exp_s=row.get('exp_s'), fd_mm=row.get('fd_mm')
        )
        dy, dx = reg[k]
        sx, sy = x0 + 2 * int(dx), y0 + 2 * int(dy)
        ro = {}
        LAST_READ.clear()
        m = pairscore._read(p, jpg, row, (sx - cl, sy - ct, sx - cl + side, sy - ct + side), ro)
        if m is None:
            continue
        sn_ref = _num(m.get('sn_ref'))
        if sn_ref is None and noise[k] is not None:  # as pairscore: the frame's (or the burst's) line
            b_g = _num(ro.get('raw_bg'))
            sn_ref = _num(rawgate.sn_ref_of(noise[k][0], noise[k][1] if b_g is None else b_g, ro.get('raw_full')))
        tg, tl, _tu = m.get('tg_state') or '', _num(m.get('tg_l')), _num(m.get('tg_u'))
        if tl is None and noise[k] is not None:
            tg = rawgate.target_state(ro, noise[k][0])[0]
        rec['raw'] = dict(
            fa_p=_num(m.get('lib_p')),
            fa_tile75=_num(m.get('fa_tile75')),
            sn_ref=sn_ref,
            es_n50=_num(m.get('es_n50')),
            x_E=_num(m.get('x_E')),
            airy=_num(m.get('airy')) or 0.0,
            rb_sn=_num(m.get('rb_sn')),
            has_rb=bool(cppmodel.has_raw_box(ro)),
            td=ro.get('raw_td') or None,  # the Empty Target reading (emptytarget.pack): G1 x G2 band sums of the window
            bg=_num(ro.get('raw_bg')),
        )
        rec['tg_state'] = tg
        full = dict(row, **ro)
        try:
            jp, _lv = cppmodel.lib_level(full)
            rec['jpg'] = dict(
                fa_p=_num(jp),
                fa_tile75=_num(diffraction.tile75(full)),
                es_n50=_num(ro.get('lib_es_n50')),
                fa_sn=_num(ro.get('fa_sn')),
            )
        except Exception as e:
            rec['jpg'] = dict(error=str(e))
        if lite:
            continue
        rd = dict(LAST_READ)
        if rd.get('win') is not None:
            inf = rd['inf']
            sx0, sy0 = rd['window'][:2]
            try:
                f = rawfeat_cpp.lum_features(rd['win'], inf['ph'], inf['black'], rd['obv'], 1.0, origin=(sx0, sy0))
                rec['lum'] = {kk: f[kk] for kk in ('S_B2', 'S_REF', 'n_B2', 'n_REF', 'mean', 'ob', 'w2')}
                rec['lum']['a_own'] = _num(rd['est'].get('a'))
                rec['lum']['own_ok'] = bool(
                    framenoise.own_ok(
                        dict(
                            iso=row.get('iso'),
                            a=rd['est']['a'],
                            a_se=rd['est']['a_se'],
                            n_bins=rd['est']['n_bins'],
                            m_w=0.5 * (f['mean'][1] + f['mean'][2]),
                            b_g=rd['est']['b_g'],
                            contam=rd['est']['contam'],
                        )
                    )
                )
                rec['lum']['dr2'] = _num(diffraction.r2_shift(full))
            except Exception as e:
                rec['lum'] = dict(error=str(e))
            try:
                rec['xs'] = cross_spectrum(rd['win'], inf['ph'], (sx0, sy0), inf['black'])
            except Exception as e:
                rec['xs'] = dict(error=str(e))
        try:  # Green Detail and the Burst Octaves features on the same crop (as pairscore)
            ab = noise[k]
            if ab is not None:
                g = regdetail.region_gd(p, rawcrop.info(p), ab, sx, sy, side=side)
                if g:
                    rec['gd_z'] = _num(g.get('gd_z'))
                    if g.get('bl'):
                        b = g['bl']
                        bl[k] = (np.asarray(b['E'], float), np.asarray(b['mloc'], float), np.asarray(b['m'], float), ab)
        except Exception:
            pass
    for rec in out:
        rec['bl_rel'] = None
    have = [k for k in range(len(paths)) if bl[k] is not None]
    if have:
        ab = bandladder.pool_noise(
            np.array([bl[k][3][0] for k in have], float), np.array([bl[k][3][1] for k in have], float)
        )
        if ab is not None and len(have) >= bandladder.MIN_BURST:
            _x, rel = bandladder.burst_scores(
                np.array([bl[k][0] for k in have]),
                np.array([bl[k][1] for k in have]),
                np.array([bl[k][2] for k in have]),
                ab[0],
                ab[1],
            )
            for k, v in zip(have, rel):
                out[k]['bl_rel'] = _num(v)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--set', action='append', default=[])
    ap.add_argument('--root', action='append', default=[])
    ap.add_argument('--out', required=True)
    ap.add_argument('--lite', action='store_true')
    ap.add_argument('--iso-max', type=float, default=None)
    ap.add_argument('--iso-from', default=None, help='a score cache whose iso decides --iso-max (skips the EXIF read)')
    ap.add_argument(
        '--sweeps', default=None, help='sweeps.json of 2026-10-19-m14-sweeps.py: score whole sweeps (set S)'
    )
    ap.add_argument('--sweep-root', default=None, help='the DCIM folder the sweep frames are read from (read only)')
    a = ap.parse_args()
    from field import pairscore, rawcrop

    cache = json.load(open(a.out)) if os.path.isfile(a.out) else {}
    isos = json.load(open(a.iso_from)) if a.iso_from else {}
    tag = f'{pairscore.version()}|shrink{rawcrop.BOX_SHRINK:g}|{"lite" if a.lite else "full"}'
    if a.sweeps:
        for sw in json.load(open(a.sweeps))['sweeps']:
            if sw['c0'] is None or not math.isfinite(sw['c0']):
                continue
            ck = f'S|{sw["key"]}|{sw["crop"]}'
            if ck in cache and cache[ck].get('v') == tag:
                continue
            folder = sw['key'].split('/')[0]
            paths = [os.path.join(a.sweep_root, folder, n) for n in sw['names']]
            if not all(os.path.isfile(p) for p in paths):
                print('missing frames, sweep left out:', ck, flush=True)
                continue
            t0 = time.perf_counter()
            fr = score_burst(paths, sw['crop'], sw['reg'], a.lite)
            cache[ck] = dict(v=tag, iso=sw['iso'], names=sw['names'], paths=sw['names'], frames=fr)
            print(f'scored {ck}: {len(paths)} frames, {time.perf_counter() - t0:.0f} s, iso {sw["iso"]}', flush=True)
            with open(a.out + '.new', 'w', encoding='utf-8') as f:
                json.dump(cache, f)
            os.replace(a.out + '.new', a.out)
    for spec in a.set:
        sname, path = spec.split('=', 1)
        groups = V.read_picks(path, sname)
        for (key, crop), g in groups.items():
            ck = f'{sname}|{key}|{crop}'
            if ck in cache and cache[ck].get('v') == tag:
                continue
            if a.iso_max is not None and ck in isos and (isos[ck].get('iso') or 1e9) > a.iso_max:
                continue
            names = g['names']
            paths = [V.find(a.root, key, n, sname) for n in names]
            if any(p is None for p in paths):
                print(
                    'missing frames, burst left out:',
                    ck,
                    [n for n, p in zip(names, paths) if p is None][:3],
                    flush=True,
                )
                continue
            iso = None
            try:
                iso = pairscore.frame_row(paths[0])[0].get('iso')
            except Exception:
                pass
            if a.iso_max is not None and iso is not None and iso > a.iso_max:
                continue
            t0 = time.perf_counter()
            fr = score_burst(paths, crop, [g['reg'][n] for n in names], a.lite)
            cache[ck] = dict(v=tag, iso=iso, names=names, paths=[os.path.basename(p) for p in paths], frames=fr)
            print(f'scored {ck}: {len(names)} frames, {time.perf_counter() - t0:.0f} s, iso {iso}', flush=True)
            with open(a.out + '.new', 'w', encoding='utf-8') as f:
                json.dump(cache, f)
            os.replace(a.out + '.new', a.out)


if __name__ == '__main__':
    main()
