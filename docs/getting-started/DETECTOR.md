# Subject detector (optional)

The detector finds subjects (people, vehicles and animals) with a YOLO11 segmentation model. It runs only when you select a subject with T in the viewer: on the frame at the T press it offers numbered candidates, and on every tracked frame of the burst it cuts out the subject's mask for the Subject Score. It does not run during the analysis of a folder; the stored levels are the AF-box levels. See the [user guide](../viewer/USER-GUIDE.md).

The viewer works without it. Without a detector, T still selects a subject: you drag a box, and the Template Tracker follows it through the burst (a box only, no subject mask). To turn the detector off, use `--detector off` or `MAGPIE_DETECTOR=off`.

## Quick path: the launcher

```sh
python3 launch.py --get-models
```

The launcher does all the steps on this page:
- It installs onnxruntime and ncnn into the viewer's environment.
- It downloads the YOLO11 weights (`yolo11m-seg.pt`) and exports the ONNX and ncnn models into your models folder. It skips a file that already exists.
- It gets the two NanoTrack files of the Nano Tracker (burst tracker, K) into the same folder with `tools/nanotrack_models.py`: `nanotrack_backbone.onnx` and `nanotrack_head.onnx`, a download checked by SHA-256 (1.8 MB together, standard library only, no export). The backbone's input shape is fixed to the search size in the published file; the script makes it accept the smaller template crop too. `MAGPIE_NANO=0` skips them.

The export needs ultralytics and torch (CPU build, about 1–2 GB). The viewer does not need them, so the launcher installs them into a separate environment: `$MAGPIE_DATA/_venv_yolo_export`, or `<repo>/.venv-yolo-export` when `MAGPIE_DATA` is not set. The launcher keeps that environment for later exports. You can delete it when you have the models.

Without `--get-models`, the launcher asks on a terminal whether to get the detector models when it finds none, and asks separately whether to get the NanoTrack models when they are missing ("Get the NanoTrack models for the Nano Tracker now (1.8 MB, checked download)? [y/N]"). Unattended runs, `--non-interactive`, `--no-install` and `--check-only` never download and only print a note.

The weights come from Ultralytics and are not part of this repository. Their license is AGPL-3.0 (or an Ultralytics enterprise license). The NanoTrack code (HonglinChu/SiamTrackers) is Apache-2.0, but its weights carry no licence text of their own and the training data sets listed in its repository are partly research or non-commercial only; treat them as not cleared for commercial use. See [NOTICE](../../NOTICE).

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

No part of Magpie depends on one GPU vendor.

## 2. Get the ONNX model

Make an environment for the export tools. Keep it apart from the viewer's environment, because ultralytics pulls in torch. `.venv-yolo-export` in the repository works; git ignores it:

```sh
python -m venv .venv-yolo-export
.venv-yolo-export/bin/python -m pip install ultralytics
```

On Windows, the programs are in `.venv-yolo-export\Scripts\`, not in `.venv-yolo-export/bin/`.

Go to your models folder and export the model with a dynamic input size:

```sh
cd "$MAGPIE_MODELS"
<repo>/.venv-yolo-export/bin/yolo export model=yolo11m-seg.pt format=onnx imgsz=640 dynamic=True
```

`yolo` downloads `yolo11m-seg.pt` into the current folder on first use and writes `yolo11m-seg.onnx` next to it.

The models folder is `MAGPIE_MODELS`. The default is `$MAGPIE_DATA/_models`, or `<repo>/models` when `MAGPIE_DATA` is not set. Git ignores `models/`.

The detector uses the first file it finds: `yolo11m-seg.onnx`, `yolo11m_dyn640.onnx`, `yolo11m.onnx`. To use another file, set `MAGPIE_SUBJECT_MODEL` to its name or full path.

## 3. Optional: ncnn model for the Vulkan GPU

Run this in the models folder:

```sh
<repo>/.venv-yolo-export/bin/python <repo>/tools/det_export_ncnn.py yolo11m-seg.pt --out .
```

It writes `yolo11m-seg.ncnn.param` and `yolo11m-seg.ncnn.bin` and never overwrites files. CPU torch is enough.

Do not use a plain `yolo export format=ncnn`. That export fixes the input at 640 × 640, but the detector feeds it regions of other shapes.

When the `ncnn` package and the files are in place, the detector uses ncnn (`MAGPIE_DET_BACKEND=auto`, the default). `MAGPIE_DET_BACKEND=ncnn` does the same, and prints on stderr why it falls back to onnxruntime. `MAGPIE_DET_BACKEND=ort` skips ncnn.

## 4. Check

From the repository folder:

```sh
python -c "from field import subject; print(subject.available())"
```

`True` means the detector works. The viewer's start-up log names the backend and the model it uses.

## Detector modes

| Mode | Engine | Notes |
|---|---|---|
| `fast` (default) | ncnn in fp16 on the GPU. Without an ncnn GPU: onnxruntime, with the INT8 model `yolo11m-seg_int8_mmx.onnx` when it is in the models folder. | A few subject masks, and so a few Subject Scores, differ from `exact`. |
| `exact` | ncnn in fp32 on the GPU, or onnxruntime in fp32 on the CPU. | Use it for data you compare with ratings. |

Choose the mode with `--det-mode fast|exact`, `MAGPIE_DET_MODE` or the Settings dialog. The viewer saves the choice. The next subject selection uses it. The mode is part of the subject version (`subject.version()`: `s4` in `exact`, `s4+fast` in `fast`), so the results of the two modes are never mixed: a selection made in the other mode is measured again from its stored boxes the next time its folder is opened. `MAGPIE_NCNN_FP16` (`1` or `0`) and `MAGPIE_SUBJECT_MODEL`, when set, win over the mode.

The GPU session runs in a child process of the viewer, which inherits the mode. Its log line shows what it runs, for example `det server: ncnn-vulkan-fp16 on AMD Radeon 860M Graphics (RADV KRACKAN1), pid 12345, mode fast, use_fp16_packed/storage/arithmetic 1/1/1, threads 1`. `GET /api/engines` reports the backend as `det.backend` (`ncnn-vulkan-fp16` in `fast`, `ncnn-vulkan` in `exact`) once a subject selection has opened the session.

Scripts that use `field/subject.py` directly, outside the viewer, run `exact` unless `MAGPIE_DET_MODE=fast` is set or they call `af_field.det_open('fast')`.

This repository has no script that makes the INT8 model. Without it, `fast` mode on the CPU uses the fp32 model.

## Which subjects

By default the detector looks for these COCO classes: person, the vehicles (bicycle to boat) and the animals (bird to giraffe). To narrow the list, set `MAGPIE_SUBJECT_CLASSES` to COCO class ids or names, separated by commas. Example: `MAGPIE_SUBJECT_CLASSES=bird`.

[CONFIGURATION.md](CONFIGURATION.md#subject-detector) lists all detector variables.

## Windows

The launcher works the same way on Windows:

```powershell
py -3.14 launch.py --get-models D:\photos\cr3
```

For a DirectX 12 GPU, install `onnxruntime-directml` into the viewer's environment before you run the launcher. The launcher installs plain `onnxruntime` only when no onnxruntime package is there.
