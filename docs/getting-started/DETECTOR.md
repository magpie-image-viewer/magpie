# Subject detector (optional)

The detector finds the subject of each frame (people, vehicles and animals) with a YOLO11 segmentation model. The *YOLO* and *Hybrid* subject sources need it; see [USER-GUIDE: Rating mode and subject source](../viewer/USER-GUIDE.md#rating-mode-and-subject-source).

The viewer works without it. The *AF box* mode and the *Camera* subject source (from r52-sharplib) need no detector. To turn the detector off, use `--detector off` or `R52_DETECTOR=off`.

## Quick path: the launcher

```sh
python3 launch.py --get-models
```

The launcher does all the steps on this page:
- It installs onnxruntime and ncnn into the viewer's environment.
- It downloads the YOLO11 weights (`yolo11m-seg.pt`) and exports the ONNX and ncnn models into your models folder. It skips a file that already exists.
- It gets the two pose models of the subject-parts stage (eye, head, upper body; see [FOCUS-MODEL: Subject parts](../viewer/FOCUS-MODEL.md#subject-parts-eye-head-upper-body-body)) into the same folder with `tools/parts_models.py`: `rtmpose-m_ap10k.onnx` for animals (a download checked by SHA-256, about 55 MB) and `yolo11s-pose.onnx` for people (downloaded and exported with the same export tools, about 41 MB). `R52_PARTS=0` skips them.
- It gets the two NanoTrack files of the Nano Tracker (burst tracker, K) into the same folder with `tools/nanotrack_models.py`: `nanotrack_backbone.onnx` and `nanotrack_head.onnx`, a download checked by SHA-256 (1.8 MB together, standard library only, no export). The backbone's input shape is fixed to the search size in the published file; the script makes it accept the smaller template crop too. `R52_NANO=0` skips them.

The export needs ultralytics and torch (CPU build, about 1–2 GB). The viewer does not need them, so the launcher installs them into a separate environment: `$R52_DATA/_venv_yolo_export`, or `<repo>/.venv-yolo-export` when `R52_DATA` is not set. The launcher keeps that environment for later exports. You can delete it when you have the models.

Without `--get-models`, the launcher asks on a terminal whether to get the models when it finds none. One question covers the detector and the pose models.

The weights come from Ultralytics and are not part of this repository. Their license is AGPL-3.0 (or an Ultralytics enterprise license). The animal pose model comes from OpenMMLab (MMPose, Apache-2.0) and is trained on AP-10K, whose annotations are for non-commercial use. The NanoTrack code (HonglinChu/SiamTrackers) is Apache-2.0, but its weights carry no licence text of their own and the training data sets listed in its repository are partly research or non-commercial only; treat them as not cleared for commercial use. See [NOTICE](../../NOTICE).

The sections below do the same by hand.

## 1. Install a runtime

Install onnxruntime into the viewer's environment:

```sh
python -m pip install -r requirements-viewer.txt onnxruntime
```

This runs the model on the CPU. For a GPU, use one of the packages below. Install only one onnxruntime package per environment, because they replace each other.

| Package | Hardware | Status |
|---|---|---|
| `onnxruntime` | CPU, any platform | Tested. |
| `ncnn` (in addition to `onnxruntime`) | Any GPU with a Vulkan driver (Mesa RADV, or the AMD, Intel or NVIDIA driver) | Tested on Linux. Needs the ncnn model (step 3). |
| `onnxruntime-gpu` | NVIDIA (CUDA) | Not tested. |
| `onnxruntime-directml` | Windows, any DirectX 12 GPU | Not tested. |
| `onnxruntime-openvino` | Intel CPUs and GPUs | Not tested. |

No part of r52 depends on one GPU vendor.

## 2. Get the ONNX model

Make an environment for the export tools. Keep it apart from the viewer's environment, because ultralytics pulls in torch. `.venv-yolo-export` in the repository works; git ignores it:

```sh
python -m venv .venv-yolo-export
.venv-yolo-export/bin/python -m pip install ultralytics
```

On Windows, the programs are in `.venv-yolo-export\Scripts\`, not in `.venv-yolo-export/bin/`.

Go to your models folder and export the model with a dynamic input size:

```sh
cd "$R52_MODELS"
<repo>/.venv-yolo-export/bin/yolo export model=yolo11m-seg.pt format=onnx imgsz=640 dynamic=True
```

`yolo` downloads `yolo11m-seg.pt` into the current folder on first use and writes `yolo11m-seg.onnx` next to it.

The models folder is `R52_MODELS`. The default is `$R52_DATA/_models`, or `<repo>/models` when `R52_DATA` is not set. Git ignores `models/`.

The detector uses the first file it finds: `yolo11m-seg.onnx`, `yolo11m_dyn640.onnx`, `yolo11m.onnx`. To use another file, set `R52_SUBJECT_MODEL` to its name or full path.

## 3. Optional: ncnn model for the Vulkan GPU

Run this in the models folder:

```sh
<repo>/.venv-yolo-export/bin/python <repo>/tools/det_export_ncnn.py yolo11m-seg.pt --out .
```

It writes `yolo11m-seg.ncnn.param` and `yolo11m-seg.ncnn.bin` and never overwrites files. CPU torch is enough.

Do not use a plain `yolo export format=ncnn`. That export fixes the input at 640 × 640, but the detector feeds it regions of other shapes.

When the `ncnn` package and the files are in place, the detector uses ncnn (`R52_DET_BACKEND=auto`, the default). `R52_DET_BACKEND=ncnn` does the same, and prints on stderr why it falls back to onnxruntime. `R52_DET_BACKEND=ort` skips ncnn.

## 4. Check

From the repository folder:

```sh
python -c "from field import subject; print(subject.available())"
```

`True` means the detector works. The viewer's start-up log names the backend and the model it uses.

## Detector modes

| Mode | Engine | Notes |
|---|---|---|
| `fast` (default) | ncnn in fp16 on the GPU. Without an ncnn GPU: onnxruntime, with the INT8 model `yolo11m-seg_int8_mmx.onnx` when it is in the models folder. | A few focus bands differ from `exact`. |
| `exact` | ncnn in fp32 on the GPU, or onnxruntime in fp32 on the CPU. | Use it for data you compare with ratings. |

Choose the mode with `--det-mode fast|exact` or `R52_DET_MODE`. The viewer saves the choice. `R52_NCNN_FP16` and `R52_SUBJECT_MODEL`, when set, win over the mode.

This repository has no script that makes the INT8 model. Without it, `fast` mode on the CPU uses the fp32 model.

`--det-jobs N` sets the number of detector workers. The default is 8 with a shared ncnn GPU session, 2 with ncnn, else the CPU count minus 2. `--det-jobs 0` stops new detector work; the viewer still uses stored results.

## Which subjects

By default the detector looks for these COCO classes: person, the vehicles (bicycle to boat) and the animals (bird to giraffe). To narrow the list, set `R52_SUBJECT_CLASSES` to COCO class ids or names, separated by commas. Example: `R52_SUBJECT_CLASSES=bird`.

[CONFIGURATION.md](CONFIGURATION.md#subject-detector) lists all detector variables.

## Windows

The launcher works the same way on Windows:

```powershell
py -3.14 launch.py --get-models D:\photos\cr3
```

For a DirectX 12 GPU, install `onnxruntime-directml` into the viewer's environment before you run the launcher. The launcher installs plain `onnxruntime` only when no onnxruntime package is there.
