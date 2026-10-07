# THROWAWAY spike code (Subject-mode Diffraction Correction check, 2026-10-07). Not runtime. numpy only.
"""Subject features of the study frames, measured once so t6_subject_auc.py can score them with and without the
Diffraction Correction.

For every frame of dlib.load() (the 854 set of the diffraction spike) the frame row comes from fastframe.analyse
(the viewer's own first pass: AF box, aperture, focus distance, sensor size), the subject from the network on the AF box
(subject.segment_box, the Box Ellipse stands in when the network finds nothing, as af_viewer.track_subject does) and
the Subject-mode features from frame.subject_sources. The columns the Subject Score reads (fa_s_conf, subj_box,
fa_sm_*) and the Diffraction Correction inputs are written to a CSV; the Subject Score itself is computed later.

Output: $MAGPIE_SCRATCH/rawnoise/subjdiffr/subj_feat.csv (resumable: frames already in the file are skipped).
Usage: MAGPIE_MODELS=<models> MAGPIE_SHARPLIB=<sharplib build> python t6_subject_extract.py [--n N]
"""

import csv
import math
import os
import sys
import time

import dlib as DL

from field import boxbackend, cr3, diffraction, fastframe, frame, subject, tjdec

OUTDIR = os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'rawnoise', 'subjdiffr')
CSV = os.path.join(OUTDIR, 'subj_feat.csv')


def main():
    n = int(sys.argv[sys.argv.index('--n') + 1]) if '--n' in sys.argv else 10**9
    os.makedirs(OUTDIR, exist_ok=True)
    D = DL.load()
    done = set()
    if os.path.exists(CSV):
        done = {r['path'] for r in csv.DictReader(open(CSV))}
    new = not os.path.exists(CSV)
    f = open(CSV, 'a', newline='')
    w = None
    t0 = time.time()
    for i, p in enumerate(D['path'][:n]):
        if p in done:
            continue
        try:
            row = fastframe.analyse(p, box_measure=boxbackend.cpp_box_measure)
            jpg = cr3.read_cr3(p)[1]
            W, H, _ = tjdec.header(jpg)
            box = [float(v) for v in row['mbox'].split(',')]
            seg = subject.segment_box(jpg, box, W, H, None) if subject.available() else None
            src = 'mask'
            if seg is None or seg.get('mask') is None:
                seg, src = subject.box_ellipse(box, W, H), 'ellipse'
            if seg is None:
                continue
            cols = frame.subject_sources(jpg, box, seg, W, H, float(row.get('iso') or math.nan))
        except Exception as e:  # noqa: BLE001
            print('skip', p, type(e).__name__, e, flush=True)
            continue
        out = dict(cols, path=p, src=src, **{k: row.get(k) for k in diffraction.INPUTS})
        if w is None:
            skip = ('path', 'src', 'masks', 'sources', 'src_v', 'ms')
            fields = ['path', 'src'] + sorted(k for k in out if k not in skip)
            w = csv.DictWriter(f, fields, extrasaction='ignore')
            if new:
                w.writeheader()
        w.writerow(out)
        f.flush()
        if i % 25 == 0:
            print(i, len(D['path']), '%.0fs' % (time.time() - t0), flush=True)
    f.close()


if __name__ == '__main__':
    main()
