#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Own-encode study: how strong is each encoder setting on the pair crops?
"""For a sample of low-ISO pair-crop frames (npz of 2026-10-20-oj-score.py), on the Exposure Tone grey E: bits per pixel of each
codec setting and the rms change it makes to the grey (grey levels), so the agreement curves can be read against a common
strength axis. The camera JPEG is characterised by the rms difference between its grey and E's DCT with Canon's table is
not meaningful (different renderings), so the Canon-table numpy DCT stands in for it (no size: no entropy coder).
usage: oj-strength.py --scores scores.json --npz-dir DIR --n 40 --tmp DIR --out strength.json"""

import argparse
import importlib.util
import io
import json
import os
import subprocess
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


CO = _load('ojcodecs', os.path.join(HERE, '2026-10-20-oj-codecs.py'))
ET = _load('jlexptone', os.path.join(HERE, '2026-10-20-jl-exposure-tone.py'))


def size_jpeg(g, q):
    from PIL import Image

    b = io.BytesIO()
    Image.fromarray(g, 'L').save(b, 'JPEG', quality=q)
    return len(b.getvalue())


def size_cli(g, kind, s, tmp):
    from PIL import Image

    with tempfile.TemporaryDirectory(dir=tmp) as d:
        if kind == 'jxl':
            src, enc = os.path.join(d, 'i.pgm'), os.path.join(d, 'o.jxl')
            CO._pgm(src, g)
            subprocess.run(
                ['cjxl', src, enc, '-d', str(s), '-e', '7', '--num_threads=2', '--quiet'],
                check=True,
                capture_output=True,
                timeout=120,
            )
        else:
            src, enc = os.path.join(d, 'i.png'), os.path.join(d, 'o.avif')
            Image.fromarray(g, 'L').convert('RGB').save(src)
            subprocess.run(
                ['avifenc', '-q', str(s), '-s', '6', '-y', '444', '-j', '2', '-c', 'aom', src, enc],
                check=True,
                capture_output=True,
                timeout=120,
            )
        return os.path.getsize(enc)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scores', required=True)
    ap.add_argument('--npz-dir', required=True)
    ap.add_argument('--n', type=int, default=40)
    ap.add_argument('--tmp', default=None)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    cache = json.load(open(a.scores))
    nms = [
        fr['npz'] for ck, e in cache.items() if not ck.startswith('S|') for fr in e['frames'] if fr and fr.get('npz')
    ]
    rng = np.random.default_rng(1)
    nms = list(rng.choice(nms, min(a.n, len(nms)), replace=False))
    rows = {}
    for nm in nms:
        z = np.load(os.path.join(a.npz_dir, nm))
        E = ET.exposure_tone(z['y_shr'])
        ox, oy = CO.grid_offset(z['rd'])
        px = E.size
        out = {
            'E_dC': (None, CO.dct_quantise(E, CO.CANON_LUMA, ox, oy)),
            'E_st1': (None, CO.dct_soft_threshold(E, 1.0, ox, oy)),
            'E_st2': (None, CO.dct_soft_threshold(E, 2.0, ox, oy)),
        }
        for q in (50, 75, 81, 90, 95):
            out[f'E_pj{q}'] = (8 * size_jpeg(E, q) / px, CO.pillow_jpeg(E, quality=q, ox=ox, oy=oy))
        for d in (0.5, 1, 1.5, 2, 3):
            out[f'E_jx{d}'] = (8 * size_cli(E, 'jxl', d, a.tmp) / px, CO.jxl(E, d, 7, a.tmp))
        for q in (50, 65, 80, 90):
            out[f'E_av{q}'] = (8 * size_cli(E, 'avif', q, a.tmp) / px, CO.avif(E, q, 6, a.tmp))
        for k, (bpp, g) in out.items():
            rms = float(np.sqrt(np.mean((g.astype(float) - E) ** 2)))
            rows.setdefault(k, []).append((bpp, rms))
    summ = {}
    for k, v in rows.items():
        b = [x[0] for x in v if x[0] is not None]
        summ[k] = dict(bpp=float(np.median(b)) if b else None, rms=float(np.median([x[1] for x in v])), n=len(v))
        print(k, summ[k], flush=True)
    json.dump(summ, open(a.out, 'w'), indent=1)


if __name__ == '__main__':
    main()
