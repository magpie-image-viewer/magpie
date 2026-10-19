#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Noise switch: Reference-Exposure Noise (sn_ref) of single files of any body.
"""sn_ref of a CR3 from its own file, the way the runtime computes it when the folder has no Frame Noise chain:

  a     the frame's noise slope, DN per DN (var = a m + b), from framenoise.measure_file (the quincunx residual of G1 against
        its four diagonal G2 neighbours on a 1024-row band through the middle of the crop; green-pair rule, KNOWLEDGE 0)
  b_g   the G1 Dark Strip variance, DN^2 (the masked optical-black columns of the same file)
  full  white level minus the G1 black level, DN (rawcrop.info, from the file)
  sn_ref = K sqrt(a m + b_g) / m at m = SN_REF_FRAC full (field/rawgate.py sn_ref_of; K puts it in rb_sn's 8-bit units)

sn_ref is the per-pixel noise relative to a fixed share (8.26 %) of the clipping level: it reads the sensor state (gain, read
noise, bit depth through full), no image content. With a = g ISO (g: DN per electron per ISO unit, the body's conversion gain)
and b the read variance in DN^2:

  sn_ref(ISO)^2 = K^2 (g ISO m + b(ISO)) / m^2

The crossing ISO of a threshold T (the ISO at which a body reaches T) is solved two ways from one file at ISO_s:
  shot   b neglected:                         ISO* = T^2 m / (K^2 g)
  read   input-referred read noise constant:  b(ISO) = b_s (ISO / ISO_s)^2, the quadratic g ISO m + b_s (ISO/ISO_s)^2 = T^2 m^2 / K^2
'shot' is an upper bound of ISO* (any read noise lowers it); 'read' is right above the body's dual-gain switch and an
over-correction below it when the read noise in electrons falls with ISO (the usual case). Both are inferred, not measured.

Labels: none.
usage: ns-bodies.py --out bodies.json FILE.CR3 ... [--thr 1.70]"""

import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, REPO)


def exif_of(path):
    from field import pairscore

    row = pairscore.frame_row(path)[0]
    return {k: row.get(k) for k in ('iso', 'fnum', 'exp_s', 'img_w', 'img_h', 'sensor_diag')}


def model_of(path):
    """camera model from EXIF (exiftool is a research-only dependency here)"""
    import subprocess

    try:
        out = subprocess.run(['exiftool', '-q', '-s3', '-Model', path], capture_output=True, text=True, timeout=30)
        return out.stdout.strip() or None
    except Exception:
        return None


def sn_ref_file(path):
    """dict of the file's own noise line and sn_ref (NaN when the strip or the slope is missing)"""
    from field import framenoise, rawcrop, rawgate

    inf = rawcrop.info(path)
    full = float(inf['white']) - float(inf['black'][1])
    est = framenoise.measure_file(path, inf)
    a, b = float(est['a']), float(est['b_g'])
    ok = bool(framenoise.own_ok(est))
    sn = rawgate.sn_ref_of(a, b, full)
    m = rawgate.SN_REF_FRAC * full
    return dict(
        a=a,
        a_se=float(est.get('a_se', math.nan)),
        own_ok=ok,
        b_g=b,
        full=full,
        white=float(inf['white']),
        nbits=est.get('nbits'),
        m_ref=m,
        read_share=b / (a * m + b),  # share of the variance at the reference signal that is read noise
        sn_ref=sn,
    )


def crossing_iso(rec, thr):
    """(ISO* shot-only, ISO* with read noise constant in electrons) for one file record"""
    from field import rawgate

    K, m, iso_s = rawgate.SN_REF_K, rec['m_ref'], float(rec['iso'])
    g = rec['a'] / iso_s  # DN per DN per ISO unit
    rhs = (thr * m / K) ** 2  # target total variance at m, DN^2
    shot = rhs / (g * m)
    # b_s (x / iso_s)^2 + g m x - rhs = 0, positive root
    A, B, C = rec['b_g'] / iso_s**2, g * m, -rhs
    read = (-B + math.sqrt(B * B - 4 * A * C)) / (2 * A) if A > 0 else shot
    return shot, read


def selftest():
    """sn_ref_of against the closed form and the crossing solver on a synthetic body (checked numerically)"""
    from field import rawgate

    full = 15000.0
    m = rawgate.SN_REF_FRAC * full
    g, b1 = 0.6 / 1600, 30.0  # a = 0.6 at ISO 1600; read variance 30 DN^2 at ISO 1600
    for iso in (400, 1600, 6400):
        a, b = g * iso, b1 * (iso / 1600) ** 2
        sn = rawgate.sn_ref_of(a, b, full)
        assert abs(sn - rawgate.SN_REF_K * math.sqrt(a * m + b) / m) < 1e-12
    T = rawgate.sn_ref_of(g * 2000, b1 * (2000 / 1600) ** 2, full)
    rec = dict(m_ref=m, iso=1600, a=g * 1600, b_g=b1)
    shot, read = crossing_iso(rec, T)
    assert abs(read - 2000) < 1e-6 and shot > 2000, (shot, read)
    print(f'selftest ok: T {T:.4f} -> read-model ISO* {read:.1f} (true 2000), shot-only {shot:.1f}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('files', nargs='*')
    ap.add_argument('--out')
    ap.add_argument('--thr', type=float, default=1.70)
    a = ap.parse_args()
    selftest()
    out = []
    for p in a.files:
        rec = dict(file=os.path.basename(p), dir=os.path.basename(os.path.dirname(p)), model=model_of(p))
        try:
            rec.update(exif_of(p))
            rec.update(sn_ref_file(p))
            rec['iso_star_shot'], rec['iso_star_read'] = crossing_iso(rec, a.thr)
        except Exception as e:
            rec['error'] = repr(e)
        out.append(rec)
        print(json.dumps({k: (round(v, 4) if isinstance(v, float) else v) for k, v in rec.items()}), flush=True)
    if a.out:
        json.dump(out, open(a.out, 'w'), indent=1)


if __name__ == '__main__':
    main()
