#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Fetch the two pose models the subject-parts stage (field/parts.py) loads.

    python tools/parts_models.py --out <model folder> [--person-only | --animal-only]

<model folder> is the folder field/paths.models() resolves (R52_MODELS, or $R52_DATA/_models).

  yolo11s-pose.onnx      person keypoints (COCO 17). Downloads yolo11s-pose.pt from the Ultralytics
                         assets release and exports it to ONNX with a dynamic input size (opset 17,
                         simplified). The export needs a Python with ultralytics and torch (CPU is
                         enough); run this script with that Python, or pass --pt with an existing .pt.
                         Licence: AGPL-3.0 (Ultralytics), same as the YOLO11-seg subject detector.
  rtmpose-m_ap10k.onnx   animal keypoints (AP-10K 17). Downloads the RTMPose-m AP-10K ONNX SDK zip
                         from OpenMMLab, checks its SHA-256 and extracts end2end.onnx. Needs only the
                         standard library. Licence: MMPose code Apache-2.0; the AP-10K annotations are
                         CC-BY-4.0 on their GitHub page but listed as non-commercial in the MMPose
                         docs, so treat the weights as not cleared for commercial use.

Existing output files are kept (delete them to fetch again).
"""
import argparse
import hashlib
import os
import shutil
import sys
import tempfile
import urllib.request
import zipfile

YOLO_PT_URL = 'https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11s-pose.pt'
YOLO_PT_SHA256 = '1060bda4a27012060eca246f9b2adeea22eabb045a1e58f8d229be29b7ebc2ba'
RTM_NAME = 'rtmpose-m_simcc-ap10k_pt-aic-coco_210e-256x256-7a041aa1_20230206'
RTM_URL = f'https://download.openmmlab.com/mmpose/v1/projects/rtmposev1/onnx_sdk/{RTM_NAME}.zip'
RTM_ZIP_SHA256 = '2d75445331cf2f21d6e164430f96ffa765cd874872965ae1736932dda03987f0'
RTM_ONNX_SHA256 = '1cfd1c86e0d9e5d5f95178bcd95ee9a4e8386a624cd3c57519f27ff58cac7f28'
PERSON_OUT = 'yolo11s-pose.onnx'          # field/parts.py PERSON_MODEL
ANIMAL_OUT = 'rtmpose-m_ap10k.onnx'       # field/parts.py ANIMAL_MODEL


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for b in iter(lambda: fh.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def download(url, dst, want):
    """url to dst (via a temporary file next to it), checked against the SHA-256 want"""
    print(f'download {url}', flush=True)
    tmp = dst + '.part'
    with urllib.request.urlopen(url, timeout=60) as r, open(tmp, 'wb') as fh:
        shutil.copyfileobj(r, fh, 1 << 20)
    got = sha256(tmp)
    if got != want:
        os.remove(tmp)
        sys.exit(f'{url}: SHA-256 {got}, expected {want}')
    os.replace(tmp, dst)


def fetch_animal(out):
    dst = os.path.join(out, ANIMAL_OUT)
    if os.path.exists(dst):
        print(f'{dst} exists, kept')
        return
    with tempfile.TemporaryDirectory(dir=out) as work:
        z = os.path.join(work, RTM_NAME + '.zip')
        download(RTM_URL, z, RTM_ZIP_SHA256)
        with zipfile.ZipFile(z) as zf:
            names = [n for n in zf.namelist() if n.endswith('/end2end.onnx')]
            if len(names) != 1:
                sys.exit(f'{RTM_URL}: expected one end2end.onnx in the zip, found {names}')
            tmp = os.path.join(work, 'end2end.onnx')
            with zf.open(names[0]) as src, open(tmp, 'wb') as fh:
                shutil.copyfileobj(src, fh, 1 << 20)
        if sha256(tmp) != RTM_ONNX_SHA256:
            sys.exit(f'{names[0]}: unexpected SHA-256')
        shutil.move(tmp, dst)
    print(f'wrote {dst}')


def fetch_person(out, pt=None):
    dst = os.path.join(out, PERSON_OUT)
    if os.path.exists(dst):
        print(f'{dst} exists, kept')
        return
    try:
        from ultralytics import YOLO
    except ImportError:
        sys.exit('the person model export needs ultralytics and torch: pip install ultralytics, '
                 'or run with --animal-only')
    with tempfile.TemporaryDirectory(dir=out) as work:
        if pt is None:
            pt = os.path.join(work, 'yolo11s-pose.pt')
            download(YOLO_PT_URL, pt, YOLO_PT_SHA256)
        else:
            src, pt = pt, os.path.join(work, 'yolo11s-pose.pt')
            shutil.copyfile(src, pt)
        # dynamic input size: parts.py letterboxes crops to POSE_LONG on the long side, short side varies
        onnx = YOLO(pt).export(format='onnx', dynamic=True, simplify=True, opset=17, imgsz=640)
        shutil.move(str(onnx), dst)
    print(f'wrote {dst}')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', required=True, help='model folder (R52_MODELS or $R52_DATA/_models)')
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--person-only', action='store_true')
    g.add_argument('--animal-only', action='store_true')
    ap.add_argument('--pt', help='existing yolo11s-pose.pt to export instead of downloading it')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    if not a.person_only:
        fetch_animal(a.out)
    if not a.animal_only:
        fetch_person(a.out, a.pt)


if __name__ == '__main__':
    main()
