# Subject detector (optional)

The viewer can find the subject of each frame (people, vehicles and animals) with a YOLO11 segmentation model. The *YOLO* and *Hybrid* subject sources use it; see [USER-GUIDE: Rating mode and subject source](../viewer/USER-GUIDE.md#rating-mode-and-subject-source). Without it, the viewer still works: the *AF box* mode and the *Camera* subject source (which uses r52-sharplib) need no detector.

Turn it off at any time with `--detector off` or `R52_DETECTOR=off`.

## 1. Install a runtime

Into the same Python environment as the viewer:

```sh
python -m pip install -r requirements-viewer.txt onnxruntime
```

That runs the model on the CPU. For a GPU, pick one of these instead of plain `onnxruntime`. Install only one onnxruntime package in an environment: they replace each other.

| Package | Hardware | Notes |
|---|---|---|
| `onnxruntime` | CPU, any platform | Tested. |
| `ncnn` (in addition to `onnxruntime`) | any GPU with a Vulkan driver (Mesa RADV, the AMD, Intel or NVIDIA driver) | Tested on Linux. Needs the ncnn model files (step 3). |
| `onnxruntime-gpu` | NVIDIA (CUDA) | Not tested. |
| `onnxruntime-directml` | Windows, any DirectX 12 GPU | Not tested. |
| `onnxruntime-openvino` | Intel CPUs and GPUs | Not tested. |

The detector is never required. Nothing in r52 depends on one GPU vendor.

## 2. Get the ONNX model

The model weights are not part of this repository. They come from Ultralytics and are licensed under AGPL-3.0 (or an Ultralytics enterprise license); see [NOTICE](../../NOTICE).

`python3 launch.py --export-models` does the steps of this section and the next one for you: it creates an export environment (`$R52_DATA/_venv_yolo_export`, or one in the temporary folder when `R52_DATA` is not set; about 1 to 2 GB, delete it afterwards), installs CPU torch and ultralytics into it and writes the ONNX and ncnn models into your models folder. It skips a model that already exists. The manual steps follow.

Export the model with a dynamic input size. Do this in a separate, throw-away environment, because ultralytics pulls in torch. `<scratch>` is any folder outside the repository:

```sh
python -m venv <scratch>/yolo-export
<scratch>/yolo-export/bin/python -m pip install ultralytics
<scratch>/yolo-export/bin/yolo export model=yolo11m-seg.pt format=onnx imgsz=640 dynamic=True
```

`yolo` downloads `yolo11m-seg.pt` on first use. Put the resulting `yolo11m-seg.onnx` into your models folder: `$R52_MODELS`, which defaults to `$R52_DATA/_models`, or `<repo>/models` when `R52_DATA` is not set. `models/` is ignored by git.

The detector looks for `yolo11m-seg.onnx`, then `yolo11m_dyn640.onnx`, then `yolo11m.onnx`. Set `R52_SUBJECT_MODEL` to use another file name or a full path.

## 3. Optional: ncnn model for the Vulkan GPU path

```sh
<scratch>/yolo-export/bin/python tools/det_export_ncnn.py /path/to/yolo11m-seg.pt --out "$R52_MODELS"
```

It writes `yolo11m-seg.ncnn.param` and `yolo11m-seg.ncnn.bin` next to the ONNX model and never overwrites files. CPU torch is enough. Do not use a plain `yolo export format=ncnn`: that export fixes the input at 640 x 640, and the detector feeds it regions of other shapes.

With the `ncnn` package installed and the files in place, the detector uses ncnn automatically (`R52_DET_BACKEND=auto`). Set `R52_DET_BACKEND=ncnn` to see on stderr why it falls back to onnxruntime, or `R52_DET_BACKEND=ort` to skip ncnn.

## 4. Check

```sh
python -c "from field import subject; print(subject.available())"
```

The viewer's start-up log names the backend and model it uses.

## Detector modes

| Mode | Engine | Notes |
|---|---|---|
| `fast` (default) | ncnn in fp16 on the GPU. Without an ncnn GPU: onnxruntime, with the INT8 model `yolo11m-seg_int8_mmx.onnx` when it is in the models folder. | A few focus bands differ from `exact`. |
| `exact` | ncnn in fp32 on the GPU, or fp32 onnxruntime on the CPU. | Use it for data you compare with ratings. |

Choose the mode with `--det-mode fast|exact` or `R52_DET_MODE`. The viewer saves the choice. Explicit `R52_NCNN_FP16` and `R52_SUBJECT_MODEL` settings win over the mode. This repository contains no script that makes the INT8 model; without it, `fast` mode on the CPU uses the fp32 model.

`--det-jobs N` sets how many detector workers run (default 8 with a shared ncnn GPU session, 2 with ncnn, else the CPU count minus 2). `--det-jobs 0` stops new detector work but keeps stored results.

## Which subjects

By default the detector looks for the COCO classes person, the vehicles (bicycle to boat) and the animals (bird to giraffe). Set `R52_SUBJECT_CLASSES` to a comma-separated list of COCO class ids or names to narrow it, for example `R52_SUBJECT_CLASSES=bird`.

All detector variables are listed in [CONFIGURATION.md](CONFIGURATION.md#subject-detector).

## Windows example

```powershell
py -3.14 -m venv D:\venvs\r52det
D:\venvs\r52det\Scripts\python -m pip install -r requirements-viewer.txt onnxruntime-directml
$env:R52_MODELS = "D:\r52\_models"
D:\venvs\r52det\Scripts\python af_viewer.py D:\photos\cr3 --host 127.0.0.1
```
