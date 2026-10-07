# THROWAWAY research code (RAW noise spike, reading picker, 2026-10-06). Not runtime code: nothing under field/, the
# viewer or sharplib imports it. Raw files are opened read only.
"""Point re-measure of the picker: the three focus readings of a square box around a point the user clicked.

JPEG    the runtime box path: the embedded JPEG's grey plane over box + 32 px (even origin, as field/fastframe.py),
        cppbox.measure_u8, cppmodel.row_features / lib_level, then the J5 logit. fa_p, fa_tile75, fa_hf, fa_sn and fa_ob
        are the box's own. `es` is the burst focus score (field/burst.py): it needs the whole burst, not a box, so the
        frame's AF-box value is reused (marked approximate).
RAW v1  the sensor window of the same box (rawfeat_cpp.box_window), rawfeat_cpp.lum_features, the merged4 RAW proxy.
        Black level and the four Dark Strip variances are those measured on the AF box rows of the frame (one
        decode of the left margin per frame): approximate for a box at other rows (marked).
RAW v2  rawdetail_v2.compute on that window with the frame's pooled noise a and nf (the values of the AF reading);
        the strip floor also comes from the AF rows (marked).

Ranks of the point values come from the same distributions as the AF readings: j5_logit and raw_proxy against all
frames of the (folder, ISO band) stratum of frames.csv, r2post_v2 against the reference sample of the stratum
(v2.csv). A point reading is a rank of a different box against the AF boxes' distribution: read it as "where this box
would sit among AF boxes".

Cache: prepared frames (embedded JPEG, RAW bundle) in a small LRU, results per (rel, x, y, size).
"""

import csv
import io
import json
import math
import os
import sys
import threading
import zlib
import time
from collections import OrderedDict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(HERE, '..', '..', '..'))
import numpy as np

import readings as RD

RAWS = os.environ.get('MAGPIE_RAWS', '.')
MARGIN = 32  # the library's own margin around the box (field/boxbackend.cpp_box_measure.margin)
MIN_SIZE = 32  # smallest box the library measures
TILE = 8  # noise tile of the RAW noise check, plane pixels (as disagree.py)
KEEP = 5  # prepared frames kept
KEEP_RES = 400  # results kept


def read_csv(p):
    with open(p, newline='') as f:
        return list(csv.DictReader(f))


def pct_rank_in(sample, x):
    """percentile rank of x among sample + x (average rank of ties), in [0, 1]; nan when x is not finite"""
    if x is None or not math.isfinite(x):
        return float('nan')
    v = np.append(np.asarray(sample, float), x)
    lo, hi = (v < x).sum(), (v <= x).sum()
    return float((lo + hi - 1) / 2.0 / (len(v) - 1))


def raw_noise(win, ph, black, obv, iso, origin):
    """RAW-measured noise of a window from G1 - G2 (disagree.py _noise): (sigma, predicted sigma) in DN or nan"""
    from field import rawfeat

    offs = rawfeat.plane_offsets(ph, origin)
    (r1, c1), (r2, c2) = offs[1], offs[2]
    H, W = (win.shape[0] // 2) * 2, (win.shape[1] // 2) * 2
    g1 = win[r1:H:2, c1:W:2].astype(np.float32) - np.float32(black[1])
    g2 = win[r2:H:2, c2:W:2].astype(np.float32) - np.float32(black[2])
    h, w = (g1.shape[0] // TILE) * TILE, (g1.shape[1] // TILE) * TILE
    if h < TILE or w < TILE:
        return float('nan'), float('nan')
    d = (g1[:h, :w] - g2[:h, :w]).reshape(h // TILE, TILE, w // TILE, TILE)
    m = ((g1[:h, :w] + g2[:h, :w]) * 0.5).reshape(h // TILE, TILE, w // TILE, TILE).mean((1, 3))
    n = TILE * TILE
    est = d.var((1, 3), dtype=np.float64) * n / (n - 1) / 2.0
    pred = rawfeat.noise_a(iso) * np.maximum(m, 0.0) + 0.5 * (obv[1] + obv[2])
    ok = pred > 0
    if not ok.any():
        return float('nan'), float('nan')
    return float(np.sqrt(np.median(est[ok]))), float(np.sqrt(np.median(pred[ok])))


class Measurer:
    def __init__(self, pick_dir, base_dir):
        self.items = {it['rel']: it for it in json.load(open(os.path.join(pick_dir, 'items.json')))}
        self.v2 = {r['rel']: r for r in read_csv(os.path.join(pick_dir, 'v2.csv'))}
        frames = read_csv(os.path.join(base_dir, 'frames.csv'))
        self.frame = {r['rel']: r for r in frames}
        self.dist_j = {}
        self.dist_r = {}
        for r in frames:
            for key, col, dist in (('j', 'j5_logit', self.dist_j), ('r', 'raw_proxy', self.dist_r)):
                try:
                    v = float(r[col])
                except (TypeError, ValueError):
                    continue
                if math.isfinite(v):
                    dist.setdefault(r['stratum'], []).append(v)
        self.dist_v2 = {}
        for r in self.v2.values():
            if r['role_v2'] == 'ref' and r['r2post_v2'] not in ('', 'nan'):
                self.dist_v2.setdefault(r['stratum'], []).append(float(r['r2post_v2']))
        self.crop_dir = os.path.join(pick_dir, 'pcrops')
        os.makedirs(self.crop_dir, exist_ok=True)
        self.prepared = OrderedDict()
        self.results = OrderedDict()
        self.lock = threading.Lock()
        self.mlock = threading.Lock()
        self.locks = {}

    # ------------------------------------------------------------ frame preparation
    def path_of(self, rel):
        it = self.items[rel]
        for p in (os.path.join(RAWS, rel), os.path.join(RAWS, it['folder'], it['file'])):
            if os.path.isfile(p):
                return p
        raise FileNotFoundError(rel)

    def prep(self, rel):
        """the frame's embedded JPEG and RAW bundle (built once, kept in an LRU)"""
        with self.lock:
            lk = self.locks.setdefault(rel, threading.Lock())
        with lk:
            with self.lock:
                if rel in self.prepared:
                    self.prepared.move_to_end(rel)
                    return self.prepared[rel]
            import rawdetail_v2 as R
            from PIL import Image
            from field import cr3

            path = self.path_of(rel)
            t0 = time.perf_counter()
            _, jpg = cr3.read_cr3(path)
            W, H = Image.open(io.BytesIO(jpg)).size
            b = R.prepare(path, tuple(self.items[rel]['af']))
            p = dict(path=path, jpg=jpg, W=W, H=H, bundle=b, ms=1e3 * (time.perf_counter() - t0))
            with self.lock:
                self.prepared[rel] = p
                while len(self.prepared) > KEEP:
                    self.prepared.popitem(last=False)
            return p

    # ------------------------------------------------------------ one box
    def box_around(self, rel, x, y, size):
        p = self.prep(rel)
        size = int(max(MIN_SIZE, min(size, p['W'], p['H'])))
        x0 = int(min(max(round(x - size / 2), 0), p['W'] - size))
        y0 = int(min(max(round(y - size / 2), 0), p['H'] - size))
        return (x0, y0, x0 + size, y0 + size)

    def measure_box(self, rel, box):
        """the three readings of box (embedded-JPEG px) of frame rel -> dict(box, ms, readings=[...])"""
        from field import cppbox, cppmodel, tjdec, rawcrop, rawfeat_cpp
        import rawdetail_v2 as R

        it, p = self.items[rel], self.prep(rel)
        st = it['stratum']
        iso = it['iso']
        base = self.frame[rel]
        t = {}
        t0 = time.perf_counter()
        # ---- JPEG
        W, H = p['W'], p['H']
        Rd = (
            max(0, box[0] - MARGIN) & ~1,
            max(0, box[1] - MARGIN) & ~1,
            min(W, box[2] + MARGIN),
            min(H, box[3] + MARGIN),
        )
        crop = cppbox.jpeg_luma_u8(p['jpg'], Rd)
        if crop is None:
            crop = tjdec.decode_gray(p['jpg'], Rd)
        rc, f = cppbox.measure_u8(crop, (box[0] - Rd[0], box[1] - Rd[1], box[2] - Rd[0], box[3] - Rd[1]), iso)
        row = cppmodel.row_features(f.as_dict() if rc == 0 else {})
        row['fa_p'], _ = cppmodel.lib_level(row)
        t['jpeg'] = time.perf_counter() - t0
        feat = dict(fa_p=row['fa_p'], es=RD.fnum(base['es']), fa_tile75=row['fa_tile75'], fa_hf=row['fa_hf'],
                    fa_ob=row['fa_ob'], fa_sn=row['fa_sn'])  # fmt: skip
        tot1, rows1 = RD.j5(feat, approx=('es',))
        rk1 = pct_rank_in(self.dist_j.get(st, []), tot1)
        jr = RD.reading('JPEG', rk1, tot1, rows1, [], p=1 / (1 + math.exp(-tot1)))
        # ---- RAW window of the same box
        t1 = time.perf_counter()
        b = p['bundle']
        (sx0, sy0, sx1, sy1), _ = rawfeat_cpp.box_window(
            box, b['crop'][0], b['crop'][1], b['sensor'][0], b['sensor'][1]
        )
        win = np.ascontiguousarray(rawcrop.sensor(p['path'], sx0, sy0, sx1, sy1))
        t['decode'] = time.perf_counter() - t1
        t1 = time.perf_counter()
        # the fifth argument is the frame's noise slope a (since Frame Noise; it was the ISO before): a caller sets b['a_lum']
        # (round 5 does); a bundle without it keeps the ISO, right only for a library from before Frame Noise
        lf = rawfeat_cpp.lum_features(win, b['ph'], b['black'], b['obv'], b.get('a_lum', b['iso']), origin=(sx0, sy0), threads=1)  # fmt: skip
        f1 = dict(feat, lum_r2post=float(lf['lum_r2post']), lum_z2_log10=float(lf['lum_z2_log10']))
        tot2, L, rows2 = RD.v1(f1)
        sig, pred = raw_noise(win, b['ph'], b['black'], b['obv'], b['iso'], (sx0, sy0))
        info2 = RD.v1_info(sig, pred, sig / pred if pred else float('nan'), float(lf['z_B2']), float(lf['z_REF']), feat['fa_sn'], L)  # fmt: skip
        info2.append(dict(k='black level, Dark Strip variances', v='from the AF box rows', ap=True))
        rr = RD.reading('RAW v1', pct_rank_in(self.dist_r.get(st, []), tot2), tot2, rows2, info2)
        t['v1'] = time.perf_counter() - t1
        # ---- v2 on the same window with the frame's pooled noise
        t1 = time.perf_counter()
        sb = dict(b)
        sb.update(win=win, origin=(sx0, sy0))
        pooled = self.v2[rel]
        o = R.compute(sb, a=float(pooled['noise_a']), nf=float(pooled['noise_nf']))
        v2 = dict(o, a_frame=b['a_frame'])
        r2post = o.get('r2post_v2')
        info3 = RD.v2_info(v2)
        info3.append(dict(k='strip floor, a, nf', v='frame values (AF rows / pooled)', ap=True))
        r2v = float(r2post) if r2post is not None else float('nan')
        rv = RD.reading('RAW v2', pct_rank_in(self.dist_v2.get(st, []), r2v), r2v, [], info3, state=o.get('state'))
        t['v2'] = time.perf_counter() - t1
        return dict(box=list(box), readings=[jr, rr, rv], fa_tile75=row['fa_tile75'], ms={k: round(1e3 * v, 1) for k, v in t.items()})  # fmt: skip

    def crops(self, rel, box):
        """JPEG and RAW crops of the point box plus the AF view's relative margin, saved as PNGs in the pcrops folder
        (name from the box, so a repeat is a file hit) -> dict(j, r, region, size). Same pixels and exposure rule as the
        AF crops of build_picker.py: embedded JPEG colour decode, RAW demosaic matched to the JPEG's mean linear luma."""
        import build_picker as BP
        from PIL import Image
        from field import rawcrop, tjdec

        p = self.prep(rel)
        info = rawcrop._measure(rawcrop._frame(p['path']))
        cw, chh = info['crop'][2], info['crop'][3]
        pad = rawcrop.PAD
        bw, bh = box[2] - box[0], box[3] - box[1]
        m = max(BP.MARGIN_MIN, int(BP.MARGIN_FRAC * max(bw, bh)))
        R = (max(pad, box[0] - m), max(pad, box[1] - m), min(cw - pad, box[2] + m), min(chh - pad, box[3] + m))
        name = f'{zlib.crc32(rel.encode())}_{box[0]}_{box[1]}_{bw}'
        pj, pr = os.path.join(self.crop_dir, name + '_j.png'), os.path.join(self.crop_dir, name + '_r.png')
        if not (os.path.isfile(pj) and os.path.isfile(pr)):
            jc = np.ascontiguousarray(tjdec.decode(p['jpg'], R, gray=False))
            target = float(BP.lin_luma(BP.srgb_dec(jc / 255.0)).mean())
            Image.fromarray(jc).save(pj, compress_level=1)
            Image.fromarray(BP.raw_rgb(p['path'], R, target)).save(pr, compress_level=1)
        return dict(j=name + '_j.png', r=name + '_r.png', region=list(R), size=[R[2] - R[0], R[3] - R[1]])

    # ------------------------------------------------------------ API
    def measure(self, rel, x, y, size):
        """point reading and crops with a cache -> JSON-safe dict (cached: True when it came from the cache)"""
        key = (rel, int(round(x)), int(round(y)), int(size))
        with self.lock:
            if key in self.results:
                self.results.move_to_end(key)
                return dict(self.results[key], cached=True)
        t0 = time.perf_counter()
        with self.mlock:  # the decoders and the library calls run one at a time
            box = self.box_around(rel, x, y, size)
            out = RD.clean(self.measure_box(rel, box))
            t1 = time.perf_counter()
            out['crop'] = self.crops(rel, box)
            out['ms']['crop'] = round(1e3 * (time.perf_counter() - t1), 1)
        out['total_ms'] = round(1e3 * (time.perf_counter() - t0), 1)
        with self.lock:
            self.results[key] = out
            while len(self.results) > KEEP_RES:
                self.results.popitem(last=False)
        return dict(out, cached=False)
