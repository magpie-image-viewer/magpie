#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Download YOLO detector models (yolo11n, yolo11s, etc.) and export them to ONNX.

Usage:
    python tools/download_detector_models.py [yolo11n] [yolo11s] [--dest DIR] [--all]

This downloads the Ultralytics PyTorch weights (.pt) and exports them to dynamic
ONNX models (.onnx) for onnxruntime CPU / GPU detection.
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from field import paths  # noqa: E402 - the models folder the runtime reads (MAGPIE_MODELS, else MAGPIE_DATA/_models, else <repo>/models)

DEFAULT_MODELS = ['yolo11n', 'yolo11s']
ALL_MODELS = ['yolo11n', 'yolo11s', 'yolo11m']


def find_export_python():
    """Locate Python executable with ultralytics and torch installed."""
    candidates = [
        REPO / '.venv-yolo-export' / 'bin' / 'python',
        REPO / '.venv-yolo-export' / 'Scripts' / 'python.exe',
        Path(sys.executable),
    ]
    for c in candidates:
        if c.is_file() and os.access(c, os.X_OK):
            # Check if ultralytics can be imported
            rc = subprocess.run(
                [str(c), '-c', 'import ultralytics, onnx, torch'],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ).returncode
            if rc == 0:
                return str(c)
    return None


def export_model(py_bin, model_name, dest_dir, force=False):
    """Download .pt and export to .onnx."""
    dest = Path(dest_dir).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    onnx_path = dest / f'{model_name}.onnx'
    if onnx_path.exists() and not force:
        print(f'[✓] {onnx_path.name} already exists in {dest}')
        return True

    pt_name = f'{model_name}.pt'
    print(f'[*] Exporting {model_name} to ONNX in {dest}...')
    code = f"""
from pathlib import Path
from ultralytics import YOLO

dest = Path({str(dest)!r})
pt_path = dest / {pt_name!r}
print(f'Loading/downloading {{pt_path}}...')
model = YOLO(str(pt_path) if pt_path.exists() else {pt_name!r})
print(f'Exporting {model_name} to dynamic ONNX (imgsz=640)...')
model.export(format='onnx', imgsz=640, dynamic=True)
exported = Path({pt_name!r}).with_suffix('.onnx')
if exported.exists() and exported.resolve() != (dest / '{model_name}.onnx').resolve():
    exported.replace(dest / '{model_name}.onnx')
if Path('{pt_name}').exists() and not (dest / '{pt_name}').exists():
    Path('{pt_name}').replace(dest / '{pt_name}')
"""
    ret = subprocess.run([py_bin, '-c', code], cwd=str(dest))
    if ret.returncode != 0:
        print(f'[!] Failed to export {model_name} (returncode {ret.returncode})')
        return False
    if onnx_path.exists():
        print(f'[✓] Successfully created {onnx_path} ({onnx_path.stat().st_size / 1e6:.1f} MB)')
        return True
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        'models',
        nargs='*',
        default=[],
        help=f'Model stems to download/export (default: {" ".join(DEFAULT_MODELS)})',
    )
    parser.add_argument(
        '--dest',
        default=str(paths.models()),
        help='Destination directory for models (default: the folder the viewer reads: MAGPIE_MODELS, else MAGPIE_DATA/_models, else <repo>/models; here %(default)s)',
    )
    parser.add_argument(
        '--all',
        action='store_true',
        help='Download all standard models (yolo11n, yolo11s, yolo11m)',
    )
    parser.add_argument(
        '--force',
        action='store_true',
        help='Re-export even if .onnx already exists',
    )
    args = parser.parse_args()

    models = ALL_MODELS if args.all else (args.models or DEFAULT_MODELS)
    py = find_export_python()
    if not py:
        print(
            '[!] Could not find Python environment with ultralytics and torch.\n'
            '    Ensure .venv-yolo-export exists or install ultralytics, onnx, and torch.',
            file=sys.stderr,
        )
        sys.exit(1)

    print(f'Using Python: {py}')
    dest = Path(args.dest)
    dest.mkdir(parents=True, exist_ok=True)

    failed = []
    for m in models:
        stem = m.replace('.onnx', '').replace('.pt', '')
        if not export_model(py, stem, dest, force=args.force):
            failed.append(stem)

    if failed:
        print(f'[!] Failed models: {", ".join(failed)}', file=sys.stderr)
        sys.exit(1)
    print('[✓] All requested models are ready.')


if __name__ == '__main__':
    main()
