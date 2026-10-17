"""THROWAWAY prototype (detector validation spike, 2026-10-17). Not part of the runtime.

Describe the validation data set: frames per stratum and ISO band, source folders, focal-length classes, the reference
detector's classes (COCO names) of all detections and of the frames' best detection, the share of frames without any
reference detection, and the largest raw difference of conf / box between ncnn fp32 and the onnxruntime reference.

usage: python dataset_stats.py WORK OUT.json
"""

import collections
import json
import os
import pickle
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from field import subject  # noqa: E402


def main():
    work, out = sys.argv[1:3]
    chunks = {c['id']: c for c in json.load(open(os.path.join(work, 'chunks.json')))}
    strata, folders, cls_all, cls_best = (
        collections.Counter(),
        collections.Counter(),
        collections.Counter(),
        collections.Counter(),
    )
    n = nodet = 0
    ndet = collections.Counter()
    d_conf = d_box = 0.0
    same_n = 0
    for f in sorted(os.listdir(os.path.join(work, 'p1', 'det'))):
        r = pickle.load(open(os.path.join(work, 'p1', 'det', f), 'rb'))
        c = chunks[r['chunk']]
        n += 1
        strata[c['stratum']] += 1
        folders[os.path.basename(c['dir'])] += 1
        ref = r['dets']['ref']
        ndet[min(len(ref), 5)] += 1
        for d in ref:
            cls_all[subject.COCO[d['cls']]] += 1
        if ref:
            cls_best[subject.COCO[max(ref, key=lambda d: d['conf'])['cls']]] += 1
        else:
            nodet += 1
        nc = r['dets'].get('ncnn32')
        if nc is not None and len(nc) == len(ref):
            same_n += 1
            for a, b in zip(sorted(ref, key=lambda d: d['box']), sorted(nc, key=lambda d: d['box'])):
                d_conf = max(d_conf, abs(a['conf'] - b['conf']))
                d_box = max(d_box, max(abs(x - y) for x, y in zip(a['box'], b['box'])))
    res = dict(
        frames=n,
        strata=dict(strata),
        source_folders=dict(folders),
        ref_classes_all=dict(cls_all.most_common()),
        ref_classes_best=dict(cls_best.most_common()),
        frames_without_ref_detection=nodet,
        ref_detections_per_frame=dict(sorted(ndet.items())),
        chunks=len(chunks),
        ncnn32_vs_ref=dict(frames_same_count=same_n, max_conf_diff=d_conf, max_box_diff_px=d_box),
    )
    json.dump(res, open(out, 'w'), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == '__main__':
    main()
