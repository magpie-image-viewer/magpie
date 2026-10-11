#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Download the eye-pose-v0 bird eye model and export it to the ONNX file field/parts.py loads.

    python tools/export_bird_eye.py [--out DIR]

Run it with a Python that has ultralytics and torch (CPU is enough), for example the virtual environment that
launch.py --get-models builds for the detector export; ultralytics is never a runtime dependency of the viewer. The script
downloads eye_pose_v0.pt from Hugging Face (synthet/eye-pose-v0, pinned to one revision and checked against its SHA-256),
exports it as ONNX at 320 px input (opset 17, simplified) and writes DIR/bird_eye_pose_v0_320.onnx. DIR defaults to the
viewer's models folder (field/paths.py: MAGPIE_MODELS, else $MAGPIE_DATA/_models). An existing output is never overwritten.

The Hugging Face repository ships only the .pt file, so the project cannot host an ONNX file; every user exports it
once. Licences: the model card says MIT. The model is YOLO11n-pose (Ultralytics, AGPL-3.0) fine-tuned on CUB-200-2011,
whose images carry non-commercial terms. Magpie is a non-commercial project and each user downloads the weights
themselves; see NOTICE. Running this script together with ultralytics is subject to AGPL-3.0 (see NOTICE).
"""

import argparse
import hashlib
import os
import shutil
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

REVISION = (
    '6e7bd361ba84b17d81f0fb4315a44a868df5b692'  # the Hugging Face commit of synthet/eye-pose-v0 this was measured with
)
URL = f'https://huggingface.co/synthet/eye-pose-v0/resolve/{REVISION}/eye_pose_v0.pt'
PT_SHA256 = 'ec9e4b80a93eb6e2b21633e2ff2df30c49faa1eb7919dd24345c7dc295b2d1be'  # of eye_pose_v0.pt
IMGSZ = 320  # the input side field/parts.py feeds (parts.BIRD_SIZE); the model is fixed-size
OUT_NAME = 'bird_eye_pose_v0_320.onnx'  # parts.FILES['bird']


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--out', help='output folder (default: the viewer models folder)')
    ap.add_argument(
        '--pt', help='use this local eye_pose_v0.pt instead of downloading (still checked against its SHA-256)'
    )
    a = ap.parse_args()
    if a.out:
        out = Path(a.out)
    else:
        from field import paths

        out = Path(paths.models())
    dst = out / OUT_NAME
    if dst.exists():
        raise SystemExit(f'{dst} exists; not overwriting')
    out.mkdir(parents=True, exist_ok=True)
    try:
        from ultralytics import YOLO
    except ImportError:
        raise SystemExit('ultralytics is not installed; run this script with a Python that has ultralytics and torch')
    with tempfile.TemporaryDirectory(dir=out) as work:
        pt = Path(a.pt) if a.pt else Path(work) / 'eye_pose_v0.pt'
        if not a.pt:
            print(f'downloading {URL}')
            with urllib.request.urlopen(URL, timeout=120) as r, open(pt, 'wb') as f:
                shutil.copyfileobj(r, f)
        if sha256(pt) != PT_SHA256:
            raise SystemExit(f'{pt} does not match its SHA-256 {PT_SHA256}')
        local = Path(work) / 'eye_pose_v0.pt'
        if pt != local:
            shutil.copy2(pt, local)
        got = YOLO(str(local)).export(format='onnx', imgsz=IMGSZ, simplify=True, opset=17)
        shutil.move(str(got), str(dst))
    print(f'wrote {dst}')


if __name__ == '__main__':
    main()
