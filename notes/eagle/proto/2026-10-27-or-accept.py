#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-27). Own Render spike: acceptance frames on their camera AF box (no tuning).
"""Each frame named on the command line is measured on its own AF box (pairscore.frame_row's box) through the same hooked
track.measure as 2026-10-27-or-extract.py; prints per arm the Box Edges value, the tile status, the clip share, and the level v3 S
with that arm as Box Edges (RAW line; J with the JPEG line). Acceptance only: R52_2706 (owner: sharp, underexposed 6.5 stops).

usage: 2026-10-27-or-accept.py FILE.CR3 [...]"""

import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('orx', os.path.join(HERE, '2026-10-27-or-extract.py'))
X = importlib.util.module_from_spec(spec)
spec.loader.exec_module(X)


def main():
    from field import diffraction, merged, pairscore

    X.init()
    for p in sys.argv[1:]:
        row, jpg, af, _co = pairscore.frame_row(p)
        fr = dict(name=os.path.basename(p))
        X._CTX.update(jpg=jpg, sa=diffraction.terms(row)['sa'], out=fr)
        ro = {}
        m = pairscore._read(p, jpg, row, af, ro)
        num = pairscore._num
        from field import rawgate

        from field import framenoise, rawcrop

        nl = framenoise.measure_file(p, rawcrop.info(p))  # the frame's own noise line, as pairscore falls back to
        a_, b_ = float(nl['a']), float(nl['b_g'])
        sn = num(m.get('sn_ref'))
        if sn is None:
            b_g = num(ro.get('raw_bg'))
            sn = num(rawgate.sn_ref_of(a_, b_ if b_g is None else b_g, ro.get('raw_full')))
        m['sn_ref'] = sn
        tdm, tdf = (num(v) for v in rawgate.detail_snr_of(ro, a_, b_))
        feats = dict(
            fa_tile75=num(m.get('in_fa_tile75')),
            sn_ref=num(m.get('sn_ref')),
            tdm=tdm,
            tdf=tdf,
            box_src=m.get('box_src'),
            airy=num(m.get('airy')) or 0.0,
            box_mb=num(ro.get('box_mb')),
            box_mb_dir=num(ro.get('box_mb_dir')),
            box_es_dirs=ro.get('box_es_dirs'),
            fa_p=num(m.get('in_fa_p')),
            es_n50=num(m.get('es_n50')),
            x_E=num(m.get('x_E')),
        )
        feats.update(rawgate.parity_inputs(ro))
        sa = X._CTX['sa']
        fix = lambda v: float(diffraction.es_fix(v, sa)) if v is not None and v == v and v > 0 else None  # noqa: E731
        fr['arm_J'] = dict(v=fix(num(ro.get('lib_es_q75_2p'))), rc=None, clip=None)
        fr['arm_S'] = dict(v=fix(num(ro.get('rb_es_q75_2p'))), rc=None, clip=None)
        print(
            f'{fr["name"]}: iso {row.get("iso")} sn_ref {feats["sn_ref"]:.2f} box {af} runtime src {feats["box_src"]} '
            f'jpeg_reject "{m.get("jpeg_reject")}" median y {fr.get("med_y"):.5f} p99.9 {fr.get("p999_y"):.4f} anchor gain {fr.get("gain_a"):.1f} JPEG p1/50/99 {fr.get("jp")}'
        )
        base = merged.burst_explain([dict(feats, gd_z=None, bl_rel=None)])[0]
        print(f'  runtime S {base.get("score")} level {base.get("level")}')
        for a in ('J', 'S', 'Hc', 'E', 'Ea', 'Ea0', 'Ea2', 'S2', 'O'):
            d = fr.get('arm_' + a) or {}
            src = 'jpeg' if a == 'J' else 'raw'
            e = merged.burst_explain([dict(feats, fa_tile75=d.get('v'), box_src=src, gd_z=None, bl_rel=None)])[0]
            print(
                f'  {a:4s} BE {d.get("v")} rc {d.get("rc")} clip {d.get("clip")} -> S {e.get("score")} {e.get("level")}'
            )


if __name__ == '__main__':
    main()
