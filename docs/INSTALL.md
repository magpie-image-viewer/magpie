# Installation

This repository has two parts with separate requirements:

- **Research tools** (`core/`): decoding screen-test batches and analysing them. These need Python, four pip packages and exiftool. See `docs/research/README.md`.
- **Magpie viewer and field tool** (`af_viewer.py`, `af_field.py`, `field/`, `viewer/`): everything the research tools need, plus libjpeg-turbo. See [docs/viewer/README.md](viewer/README.md) and [notes/VIEWER-HANDOFF.md](../notes/VIEWER-HANDOFF.md).

The research tools do not import the viewer or `field/`, so they can be installed and run on their own.

**Tested versions.** Everything was tested on Linux with:
- Python 3.14.7;
- exiftool 13.55;
- libjpeg-turbo 3.2.0;
- ffmpeg n9.0.1.

Older Python versions have not been tried. Steps marked *(not yet tested on Windows)* are written from the code and the tools' documentation, not from a run on Windows.

## 0. Quick start: `launch.py`

`launch.py` sets up the viewer and starts it in its best mode. It runs on Linux, macOS and Windows and needs only a Python 3.9 or newer to start; the virtual environment it creates needs Python 3.11 or newer (3.14 is tested).

Linux and macOS:
```
python3 launch.py /path/to/cr3s
```
Windows, PowerShell *(not yet tested on Windows)*:
```
py -3.14 launch.py D:\path\to\cr3s
```
Then open `http://127.0.0.1:8052/` in a browser. Ctrl-C stops the viewer.

Each run goes through these steps. A step that is already done costs next to nothing, so run the same command every time:
1. **Python environment.** It uses `MAGPIE_PY` when set, else the first usable virtual environment of `$MAGPIE_DATA/_venv_gpu`, `$MAGPIE_DATA/_venv_det`, `$MAGPIE_DATA/_venv_viewer` and `<repo>/.venv`. With none of them it creates `$MAGPIE_DATA/_venv_viewer` (when `MAGPIE_DATA` is set) or `<repo>/.venv`, and installs `requirements-viewer.txt`, rawpy, onnxruntime and ncnn into it. It never installs into a Python outside a virtual environment, and it never asks a question during the install.
   - **Base Python.** It looks for Python 3.11 or newer: the Python that runs the launcher, `MAGPIE_PY`, then (Windows) the `py` launcher and the python.org folders, then `PATH`. It skips the Microsoft Store stub and 32-bit Python. When none is found, it stops with exit code 10 and a message.
   - **Repair.** An environment that was moved or renamed, whose base Python is gone or has another minor version, that is half made, or that has no pip, is repaired without a question. On Linux and macOS the old folder is first rewritten in place (`bin/` shebang lines, `activate` scripts, `pyvenv.cfg`) and checked with `pip --version`. On Windows the `Scripts\*.exe` launchers embed the path, so the launcher recreates the environment: it renames the old folder to `.venv.old-<time>`, creates a new one, installs the requirements, and then deletes the old folder. When the new one fails, the old folder is put back. A missing pip is added with `ensurepip`. Only the environment the launcher owns is recreated; a hand-made one (for example a GPU one) is rewritten in place at most, and is skipped when it stays broken.
   - **Idempotent.** A stamp file `.magpie-stamp.json` in the environment holds the hash of `requirements-viewer.txt`, the Python version and the folder path. When they match and numpy, PIL and pandas import, the next run does not call pip. A failed pip download is tried once more after 10 seconds. A package with no wheel for your system (for example ncnn) is noted in the stamp and not tried again.
2. **System tools.** It checks libjpeg-turbo (required, section 3), exiftool (recommended, section 2), cmake and a C/C++ compiler. A missing one is installed without a prompt when the system allows it: `winget` on Windows, `brew` on macOS, the system package manager on Linux as root or with passwordless `sudo`. `--no-system-install` turns this off; the launcher then prints the install command. On Windows it finds Visual Studio with `vswhere`, and cmake, libjpeg-turbo and exiftool in their usual folders, and adds them to `PATH` for the run. Without cmake or a compiler nothing compiled is built. The compiled kernels are optional, but sharplib (step 4) is required, so the launcher then needs a libsharp that is already built.
3. **Compiled kernels.** It builds `field/native` (`libfocuskern`, `libboxkern`; section 6a) with cmake. When the build folder's CMake cache was made for another path (the project folder was renamed or moved), it cleans that build folder first.
4. **C++ sharpness library (required).** It builds `sharplib` (section 6b) from `MAGPIE_SHARPLIB` or the sibling checkout `../sharplib`. A missing checkout is cloned first. A missing checkout, a failed build or `MAGPIE_SHARPLIB=0` stops the launcher with exit code 13 and prints the commands that fix it; the viewer has no Python or numpy fallback. It also builds `crxfast` (the CR3 metadata reader and fast decoder, required, section 6c) from the sibling checkout `../crxfast`, or from the checkout `MAGPIE_CANON_CRXFAST` names. A missing checkout, a failed build or `MAGPIE_CANON_CRXFAST=0` stops the launcher with exit code 13 and the commands that fix it. A `MAGPIE_CANON_CRXFAST` that names a library file is used as it is.
5. **Subject detector.** It looks for the model files (section 6) and opens a session the way the viewer does. When no model is found, it asks whether to get one; `--get-models` gets it without asking. Getting the models downloads the YOLO11 weights and exports the ONNX and ncnn files. The export tools (ultralytics and CPU torch, about 1–2 GB) go into their own environment, `$MAGPIE_DATA/_venv_yolo_export` or `<repo>/.venv-yolo-export`, so the viewer's environment stays small. The launcher keeps that environment for later exports.
6. It prints which backend the viewer will use for each part (including crxfast, which is required, and whether rawpy imports), and what to do to get a faster one.
7. It starts `af_viewer.py` with `--det-mode fast`.

**Options**
- `--setup-only` does the whole setup without a prompt and without starting the viewer. Use it from an installer. It implies `--non-interactive` (no question is asked, so the detector models are only fetched with `--get-models`).
- `--check-only` changes nothing: it installs, builds, repairs and downloads nothing, prints the summary, and does not start the viewer.
- `--non-interactive` never asks a question.
- `--no-system-install` never installs system tools.
- `--no-install` and `--no-build` skip the package install and the builds.
- `--clean-build` deletes the CMake build folders of `field/native`, `sharplib` and `crxfast` before building. Only a folder that holds a `CMakeCache.txt` is removed.
- `--portable` builds `field/native` without `-march=native`, for a copy that runs on other CPUs.
- `--get-sharplib` is accepted and ignored: `launch.py` always clones a missing `sharplib` or `crxfast` checkout (remotes `MAGPIE_SHARPLIB_GIT`, `MAGPIE_CRXFAST_GIT`).
- `--get-models` gets the detector models without asking (step 5). `--export-models` is an older name for it.
- `--no-detector` skips the detector: no install, and the viewer starts with `--detector off`.
- `--venv DIR` uses or creates that virtual environment.
- `--host`, `--port` and `--state-dir` are passed to the viewer. `--lan` serves the whole local network (`--host 0.0.0.0`); the default is `127.0.0.1`, this computer only.
- Options after `--` go to `af_viewer.py` and win over the launcher's choices, for example `python3 launch.py /path/to/cr3s -- --det-mode exact -j 8`.

**Exit codes.** The last line the launcher prints is `MAGPIE-LAUNCHER: OK - ...` or `MAGPIE-LAUNCHER: FAILED (exit N, class): reason`. The OK line is printed before the viewer starts.
- 0: OK.
- 2: wrong command line.
- 10: no usable Python.
- 11: virtual environment could not be made or repaired.
- 12: packages could not be installed.
- 13: libsharp is missing, does not build or is not ABI 4 (it is required).
- 14: libjpeg-turbo is missing and could not be installed.
- 15: the detector probe failed.
- 17: the port is in use.
- 70: internal error.
- 130: interrupted.

Paths with spaces or non-ASCII characters work, and you can run the launcher from any folder.

Without folders on the command line it opens `MAGPIE_ROOTS` (separated by `:` on Linux and macOS, `;` on Windows), else `MAGPIE_RAWS`, else the folders you opened last time. When there are none, the page asks you to choose a folder: the *Open folder…* button above the folder tree opens the file manager's folder dialog and adds the folder you pick. A folder inside a folder already shown adds nothing new; a folder that contains shown folders replaces them. After you pick a folder, the viewer opens the first folder at or under it that holds frames.

**Background use (Linux and macOS).** `./viewer.sh start [ROOT ...]` runs the same setup through `launch.py` and keeps the viewer running in the background, with a log and a PID file. `./viewer.sh stop`, `restart`, `status` and `log` manage it; `./viewer.sh fg` runs it in the foreground. `./viewer.sh -h` lists its variables.

The sections below describe each part by hand, for when the launcher cannot do it or you want to know what it does.

## 1. Python and a virtual environment

Python 3.14 is the tested version. The tools use only the standard library plus the packages in the requirements files. They do not use scipy, so don't add it.

A research environment is small, but the viewer and detector environments take several hundred MB to a few GB. Create them on a drive with space to spare, for example under `$MAGPIE_DATA` (section 7).

Linux:
```
python3 -m venv $MAGPIE_DATA/_venv_research
source $MAGPIE_DATA/_venv_research/bin/activate
cd <repo>
python -m pip install -r requirements-research.txt     # research tools only
python -m pip install -r requirements-viewer.txt       # viewer and field tool (includes the research set)
```

Windows, PowerShell *(not yet tested on Windows)*:
```
py -3.14 -m venv D:\venvs\magpie
D:\venvs\magpie\Scripts\Activate.ps1
cd C:\path\to\magpie
python -m pip install -r requirements-research.txt
python -m pip install -r requirements-viewer.txt
```

**Requirements files**
- `requirements-research.txt` sets these minimums: `numpy>=2.5.2`, `Pillow>=12.3.0`, `matplotlib>=3.11.1`, `pandas>=2.3.3`. These are the versions the tools were written and checked with.
- pandas 3 works too: the analysis tools gave the same numbers under pandas 3.0.6 (`docs/research/RUNBOOK-TS-AD.md` §5).
- `simplejpeg` is optional. It makes `af_bird.py` about 15 % faster with pixel-identical output. Install it with `python -m pip install simplejpeg` if a wheel exists for your Python.
- `requirements-viewer.txt` includes the research set. It adds no required pip package of its own. The viewer's extra needs are libjpeg-turbo (section 3) and, optionally, the subject detector (section 6).
- `rawpy` is optional (tested: rawpy 0.27.1 with LibRaw 0.22.1). The Inspector's *RAW* switch decodes the CR3 sensor data (`field/rawcrop.py`) with the crxfast library when it is built (section 6c) and with rawpy otherwise, or for a file crxfast cannot read; without either, the switch says so and the *JPEG* view works as before. `launch.py` installs it; by hand: `python -m pip install rawpy`.

## 2. exiftool (required by the research tools, recommended for the viewer)

`core/af_bird.py`, `core/lens_fd.py` and `field/meta.py` run `exiftool` as a subprocess and keep one `-stay_open` process per worker.

- **Linux:**
  - Install your distribution's package: `perl-image-exiftool` on Arch, `libimage-exiftool-perl` on Debian and Ubuntu.
  - Check the install with `exiftool -ver` (tested: 13.55).
  - The maker notes of the R5 Mark II need a recent version, so use 13.x.
- **Windows** *(not yet tested on Windows)*:
  - Download the Windows executable from https://exiftool.org.
  - Unpack it. Rename `exiftool(-k).exe` to `exiftool.exe`. Keep the `exiftool_files` folder next to it.
  - Put that folder on `PATH`. `exiftool -ver` in a new terminal must print the version.
  - Python finds `exiftool.exe` on `PATH` under the plain name `exiftool`.
  - `af_bird.py` passes file names to exiftool as UTF-8 on Windows (`-charset filename=utf8`), so non-ASCII folder names should work.
- **Another exiftool:** the viewer and field tool (`field/meta.py`) run the exiftool named in `MAGPIE_EXIFTOOL` when it is set, for example a newer version than the system's. On Windows a Perl script given there is run through `perl`.
- **Without exiftool:** the viewer still reads every CR3. crxfast (`field/fastmeta.py` is its binding) reads the maker notes itself and needs exiftool only for values it does not model (PowerShot shutter modes, for example). When exiftool is missing, it reads those files in a partial mode. See [CR3-COMPATIBILITY.md](CR3-COMPATIBILITY.md).

## 3. libjpeg-turbo (viewer and field tool only)

`field/tjdec.py` loads the TurboJPEG library through ctypes to decode JPEG previews at reduced size. It tries two names in order:
1. `libturbojpeg.so.0`;
2. whatever `ctypes.util.find_library('turbojpeg')` returns.

If neither loads, `tjdec.available` is `False`. Thumbnails then fall back to Pillow, but the per-frame analysis (`field/frame.py`: AF overlay, focus levels, bursts) has no fallback yet: every frame becomes an error row. **Treat libjpeg-turbo as required for the viewer and `af_field.py`.**

- **Linux:** install `libjpeg-turbo` (Arch) or `libturbojpeg0` (Debian and Ubuntu). Tested with 3.2.0, which provides `/usr/lib/libturbojpeg.so.0`.
- **Windows** *(not yet tested on Windows)*:
  - Install the 64-bit libjpeg-turbo build for Visual C++ from https://libjpeg-turbo.org. Its installer defaults to `C:\libjpeg-turbo64`.
  - Add its `bin` folder, which contains `turbojpeg.dll`, to `PATH`.
  - On Windows, `find_library('turbojpeg')` searches `PATH` for `turbojpeg.dll`. The DLL must match the Python build: 64-bit DLL for 64-bit Python.

Check that the library was found (from the repository root):
```
python -c "from field import tjdec; print(tjdec.available)"
```
It prints `True` when the library is found. `False` means the library was not found: install it before running the viewer.

## 4. ffmpeg (for `core/evf_analyze.py`; optional for the viewer)

The EVF analysis reads video frames with `ffmpeg`, so the `ffmpeg` executable must be on `PATH`.
- Linux: install the `ffmpeg` package (tested: n9.0.1).
- Windows: use a static build from https://ffmpeg.org, with its `bin` folder on `PATH` *(not yet tested on Windows)*.

The viewer uses ffmpeg only for previews of HDR PQ CR3 files, whose embedded images are HEVC instead of JPEG. Without ffmpeg those frames show a placeholder with the reason, and everything else works. `MAGPIE_FFMPEG` can name the executable, and `MAGPIE_FFMPEG=0` turns the decode off. See [CR3-COMPATIBILITY.md](CR3-COMPATIBILITY.md) for which bodies and modes this concerns.

## 5. Running

Run the scripts as files (`python3 core/af_bird.py …`, `python3 af_viewer.py …`), from the repository root or with the full path. The `core/` tools import only each other, and `af_viewer.py` and `af_field.py` add the repository root to `sys.path`, so no `PYTHONPATH` is needed.

**Research tools**, for example decoding a batch and running a test:
```
python3 core/af_bird.py $MAGPIE_DATA/batch15 --out cr3/batch15/bird -j 16
python3 core/af_twig.py cr3/batch15/bird_frames.csv --arms -2,2 --power
```
- Every tool prints its options with `-h`.
- `docs/research/TOOLS.md` describes each tool.
- `docs/research/RUNBOOK-TS-AD.md` gives the full workflow for new tests.
- On Windows, use `python` instead of `python3` and backslashes or quoted paths *(not yet tested on Windows)*.

**Magpie viewer.** `launch.py` (section 0) picks the Python and the options for you. To start the viewer by hand:
```
/path/to/venv/bin/python af_viewer.py /path/to/cr3s [MORE_ROOTS ...] [--port 8052] [--host 127.0.0.1] [-j N]
```
Then open `http://<host>:8052/` in a browser. The analysis rates every frame on its AF box; the subject detector does not run in it. Start the viewer with the detector environment (section 6) to get the detector's candidates and subject masks when you select a subject with T. A Python without the detector packages also works: T then tracks a dragged box with the Template Tracker (a box only, no subject mask). The detector finds people, animals and vehicles (`MAGPIE_SUBJECT_CLASSES`); `--detector off` turns it off.

**Options**
- `-j` sets the analysis worker processes. The default is the CPU count minus 2.
- `--ratings` sets the CSV that the user's frame ratings go to. The default is `field/_viewer/ratings_user.csv`.
- `--det-mode fast|exact` picks the detector's precision for the subject selection: `fast` (the default: ncnn fp16 on the GPU, else the INT8 model on the CPU) or `exact` (fp32). It is saved in `field/_viewer/config.json`.
- `--detector on|off` turns the subject networks on (the default, when they are installed) or off (T then tracks a dragged box with the Template Tracker, with no subject mask). `MAGPIE_DETECTOR=off` and `MAGPIE_SUBJECT=0` do the same.
- `--box-backend auto|cpp` is kept for old command lines: both mean the C++ sharpness library `libsharp` (section 6b), the only box backend. `python` and `numpy` were removed; they print a warning and mean `cpp`. The viewer exits at start with the build commands when `libsharp` is missing. `af_field.py` takes the same `--box-backend` and `--detector` options.
- `--state-dir DIR` moves the viewer's own files (cache, config, cull log, tracks, ratings) to `DIR`. Use a scratch folder for tests.

**LAN exposure.** `af_viewer.py` binds to `0.0.0.0` by default. With it, **every file under the given roots can be read by anyone on the local network** (the server is read-only, but not access-controlled). Use `--host 127.0.0.1` to keep the viewer on this computer. `launch.py` and `viewer.sh` default to `127.0.0.1`; pass `--lan` or set `MAGPIE_HOST=0.0.0.0` to serve the network. The same applies to `core/anchor_rate.py`, which also defaults to `0.0.0.0`.

**Viewer on Windows** *(not yet tested on Windows)*. `af_viewer.py` reads CR3 headers with the same fallback as the research tools: `os.posix_fadvise` is skipped where it does not exist, and `os.pread` is replaced by seek + read (`field/cr3._pread`, a copy of `core/af_bird._pread`; tested on Linux with `os.pread` removed). `turbojpeg.dll` must be on `PATH` (section 3): without it only thumbnails work, and every frame's analysis fails.

## 6. Optional: subject detector (onnxruntime)

`field/subject.py` runs a YOLO11 segmentation model (people, animals and vehicles; see `MAGPIE_SUBJECT_CLASSES`) through onnxruntime or ncnn. The viewer uses it only for the subject selection (T): it offers numbered candidates on the frame at the T press, the Detector Tracker follows the subject through the burst, and `subject.segment_box` cuts out the subject's mask on a tight crop around every tracked box for the Subject Score. It never runs in the analysis of a folder, and the stored rows carry no subject features. It is optional:
- Without onnxruntime or without a model file, T still works: you drag a box, the Template Tracker follows it, and the frames keep the tracked box's level (no mask).
- The viewer opens the detector session at the first T press, when its Python has ncnn or onnxruntime and a model file.

**Install** onnxruntime in a virtual environment (tested: onnxruntime 1.30.0, CPU provider, Python 3.14). `launch.py` does this for you. By hand:
```
python3 -m venv $MAGPIE_DATA/_venv_det
$MAGPIE_DATA/_venv_det/bin/python -m pip install -r requirements-viewer.txt onnxruntime
```

**Hardware acceleration** is picked up automatically when the matching package replaces `onnxruntime` in the environment. Install only one of them:

| Package | Hardware | OS |
|---|---|---|
| `onnxruntime` | CPU (baseline) | Linux, Windows |
| `onnxruntime-gpu` | NVIDIA (CUDA) | Linux, Windows |
| `onnxruntime-directml` | any DirectX 12 GPU: AMD, Intel, NVIDIA | Windows |
| `onnxruntime-openvino` | Intel CPU, GPU, NPU | Linux, Windows |
| ROCm / MIGraphX builds | AMD on Linux (fragile on integrated GPUs) | Linux |

Of these only the CPU provider was tested. A provider that fails to initialise falls back to CPU. The detector does not need a GPU; it runs only on the frames of one burst per subject selection.

**GPU backend: ncnn + Vulkan** (`field/det_backend.py`). This is the tested GPU path. It runs the same YOLO11m-seg weights through [ncnn](https://github.com/Tencent/ncnn) on any Vulkan GPU, AMD integrated GPUs included, with no ROCm or CUDA install. It needs three things:
1. The `ncnn` pip package in the detector environment. Keep `onnxruntime` installed too: it is the fallback.
2. A working Vulkan driver. On Linux that is Mesa RADV for AMD (packages `vulkan-radeon` and `vulkan-icd-loader` on Arch), or the vendor driver for other GPUs.
3. The ncnn model files next to the ONNX model: `yolo11m-seg.ncnn.param` and `yolo11m-seg.ncnn.bin` in the models folder (`MAGPIE_MODELS`).

```
python3 -m venv $MAGPIE_DATA/_venv_gpu
$MAGPIE_DATA/_venv_gpu/bin/python -m pip install -r requirements-viewer.txt onnxruntime ncnn
```

To make the ncnn model files, run `tools/det_export_ncnn.py` with a Python that has `ultralytics` and `torch` (CPU is enough). It writes `<stem>.ncnn.param` and `<stem>.ncnn.bin` and never overwrites existing files:
```
python tools/det_export_ncnn.py /path/to/yolo11m-seg.pt --out $MAGPIE_DATA/_models
```
Do not use a plain `yolo export format=ncnn` model. It fixes the input at 640 × 640, but the detector feeds regions whose short side varies. The script exports with a dynamic input size and cuts the anchor decode out of the graph; `det_backend.py` redoes that decode in numpy.

Backend selection, per process:
- `MAGPIE_DET_BACKEND=auto` (the default) uses ncnn when the package, a Vulkan GPU and the `.ncnn` files are all present. Otherwise it uses onnxruntime with the providers above.
- `MAGPIE_DET_BACKEND=ncnn` does the same, but prints on stderr why it fell back to onnxruntime.
- `MAGPIE_DET_BACKEND=ort` uses onnxruntime only.
- The viewer's default `fast` mode runs the detector in fp16 on the GPU; `--det-mode exact` runs fp32. Scripts that use `field/subject.py` directly run fp32 unless `MAGPIE_DET_MODE=fast` or `MAGPIE_NCNN_FP16=1` is set. fp16 is faster, but it changed the final level of about 2 % of the frames in a rated test set, so use `exact` for data that gets compared with ratings.
- `subject._info['providers']` reports the backend in use: `['ncnn-vulkan']` or the onnxruntime providers.
- Worker processes share one GPU session. A script with a process pool opens the ncnn session in the main process and serves it to its workers over a private local socket (`det_backend.serve_in_thread`). The workers send the prepared image and decode the result themselves; their providers read `['ncnn-vulkan', 'shared']`. Each ncnn session holds about 450 MiB of GPU memory, so sharing one roughly halves the GPU memory at 4 workers, at the same speed. `MAGPIE_DET_SHARE=0` gives every worker its own session instead. Other scripts with a process pool can do the same by calling `det_backend.serve_in_thread(subject.session())` before they create the pool. The ncnn binding holds the GIL during inference, so a script that does other Python work while its workers run the detector should call `det_backend.serve_in_process()` instead: it hosts the session in a child process. The viewer does this.

*Tested* with an AMD RDNA 3.5 integrated GPU on Linux (Mesa RADV), Python 3.14.7, ncnn 1.0.20260526, pnnx 20260526 and ultralytics 8.4.162. On a rated test set of 218 frames, ncnn fp32 found the same subjects as CPU onnxruntime 1.30 fp32; boxes, masks, `fa_s_bb` and the final levels were identical. With 4 workers the per-frame detector work ran at about 2.4 frames/s on ncnn and 1.0–1.6 frames/s on CPU onnxruntime (2 threads per worker). The shared session and one session per worker were equally fast. The shared session used about 1.1 GiB of GPU memory, against about 2.0 GiB for four sessions. Windows (Vulkan) and other GPUs (NVIDIA, Intel) are *not yet tested*; `ncnn` has Windows wheels, and the same steps should apply.

Other GPU options measured and not used:
- `onnxruntime-webgpu` (WebGPU provider, Vulkan on Linux, D3D12 on Windows) works with the unchanged ONNX model. Every compute node runs on the GPU, but it took about 200 ms per 640 × 640 inference against about 165 ms for ncnn. `subject.py` picks the WebGPU provider automatically when that package replaces `onnxruntime` and ncnn is not in use.
- ROCm / MIGraphX (`onnxruntime-migraphx`) needs the ROCm system libraries (`/opt/rocm`, HIP runtime). They cannot be installed from pip, so it was not tried.

**Models.** The model files live in the models folder: `MAGPIE_MODELS`, by default `$MAGPIE_DATA/_models` when `MAGPIE_DATA` is set, else `<repo>/models`. They are not in the repository (`.gitignore` excludes them).
- The default is `yolo11m-seg.onnx`, the segmentation model. `yolo11m_dyn640.onnx` and `yolo11m.onnx` (detection only, no mask) are the fallbacks, used in that order.
- `python3 launch.py --get-models` downloads the weights and exports the missing ONNX and ncnn models into the models folder (section 0, step 5).
- To export a model by hand: `pip install ultralytics`, then `yolo export model=yolo11m-seg.pt format=onnx imgsz=640 dynamic=True`. Put the `.onnx` file in the models folder.

**Environment variables**

| Variable | Effect |
|---|---|
| `MAGPIE_MODELS` | model folder (default: `$MAGPIE_DATA/_models` when `MAGPIE_DATA` is set, else `<repo>/models`) |
| `MAGPIE_SUBJECT_MODEL` | model file name(s), comma-separated, first found wins |
| `MAGPIE_ORT_PROVIDERS` | providers in order of preference, e.g. `DmlExecutionProvider,CPUExecutionProvider` |
| `MAGPIE_ORT_THREADS` | threads per onnxruntime session (default one per usable CPU, at most 8); use 1–2 when many worker processes each hold a session |
| `MAGPIE_DET_BACKEND` | `auto` (default), `ncnn` or `ort`, see *GPU backend* above |
| `MAGPIE_NCNN_MODEL` | path of the `.ncnn.param` file (default: the ONNX model's name with `.ncnn.param`); the `.bin` must be next to it |
| `MAGPIE_NCNN_FP16` | `1`: fp16 on the GPU; `0`: fp32. Unset: fp16 when `MAGPIE_DET_MODE` is `fast` (the viewer's default), else fp32 |
| `MAGPIE_NCNN_GPU` | Vulkan device index when there are several GPUs |
| `MAGPIE_DET_SHARE=0` | every worker opens its own ncnn GPU session instead of sharing one |
| `MAGPIE_DET_MODE` | the viewer's detector mode, `fast` or `exact`, when `--det-mode` is not given (overrides the saved one) |
| `MAGPIE_SUBJECT=0` | disables the detector |
| `MAGPIE_DETECTOR` | `on` or `off`: the detector stage of `af_viewer.py` and `af_field.py` when `--detector` is not given |

Windows, PowerShell *(not yet tested on Windows)*:
```
py -3.14 -m venv D:\venvs\magpiedet
D:\venvs\magpiedet\Scripts\python -m pip install -r requirements-viewer.txt onnxruntime-directml
$env:MAGPIE_MODELS = "D:\magpie\_models"
```

Check that the detector loads (from the repository root):
```
$MAGPIE_DATA/_venv_det/bin/python -c "from field import subject; print(subject.available())"
```

## 6a. Optional: compiled focus kernels (`field/native`)

`field/native/focuskern.c` holds C versions of the slowest numpy steps of the focus measurement: the Gaussian blur of `focus_abs._gblur`, `sharp.local_range`, and the uint8 running min/max of `focus_abs._morph`. It also holds `fk_luma_mhc_u16`, which does the float work of `rawcrop.luma` (black subtraction, clamp and gain, the Malvar-He-Cutler demosaic and the luma weights) in one pass from the uint16 window; an older build without that export keeps the numpy code for `rawcrop.luma`. `field/native.py` loads the library through ctypes. It is optional:
- Without the library, the pure-numpy code runs, with the same results.
- With it, `focus_abs.measure` and `measure_subject` run about 3 to 5 times faster.

Each kernel repeats numpy's operations in numpy's order, so the results are bit-identical. On the first use in each process, `field/native.py` runs a self-test that compares every kernel with the numpy code on random arrays. On a mismatch it turns that kernel off (the focus steps, the RAW luma, the BOX resize of the preview descriptors or the demosaic; the others stay on), uses numpy or PIL for it and records the reason. A build with fused multiply-add fails this test, for example. The BOX resize follows Pillow 13's pass order (the vertical pass first when the height shrinks more than twice as much as the width), so with Pillow 12 or older that one kernel is off.

**Linux / macOS** (gcc or clang; from the repository root):
```
cc -O3 -march=native -shared -fPIC -ffp-contract=off -o field/native/libfocuskern.so field/native/focuskern.c
```
- Name the file `libfocuskern.dylib` on macOS.
- Never drop `-ffp-contract=off`: with it off, `a * b + c` is not fused, which keeps the results identical to numpy.
- `-march=native` is optional. Leave it out when the library is used on other CPUs.

**Windows (MSVC)**, from a "x64 Native Tools Command Prompt" in the repository root *(not yet tested on Windows)*:
```
cl /O2 /fp:precise /LD field\native\focuskern.c /Fe:field\native\focuskern.dll
```
`/fp:precise` does not contract a multiply and an add into one fused operation. The DLL must match the Python build: use a 64-bit DLL for 64-bit Python.

**CMake** (any platform; `launch.py` runs these two commands for you):
```
cmake -S field/native -B field/native/build -DCMAKE_BUILD_TYPE=Release
cmake --build field/native/build --config Release
```
- Add `-DFOCUSKERN_NATIVE=OFF` for a portable build without `-march=native` (gcc and clang only).
- The build output lands in `field/native/build/`, or in `build/Release/` with Visual Studio. `field/native.py` looks in both.

**Where it is found.**
- `field/native.py` looks for `libfocuskern.so`, `libfocuskern.dylib` or `focuskern.dll` in `field/native/`, `field/native/build/` and `field/native/build/Release/`.
- The `MAGPIE_NATIVE` environment variable overrides this:
  - `MAGPIE_NATIVE=/path/to/lib` loads that file;
  - `MAGPIE_NATIVE=0` turns the library off.

**Check** (from the repository root):
```
python -c "from field import native; print(native.check(), native.reason)"
```
- `True` and the library path: the library loaded and passed the self-test.
- `False not built`: no library was found.
- `False self-test failed ...`: the build does not match numpy (for example, it uses fused multiply-add). The numpy path is used.

The built files are not tracked by git (`.gitignore`). Rebuild after changing `focuskern.c`.

### boxkern: the sharpness pass of the preview

`field/native/boxkern.c` holds the per-pixel passes of `field/fastbox.py` and `field/fastsharp.py`. `field/fastframe.py` uses them for the sharpness pass of the preview, next to the C++ library (the `python` box backend that used them for the box features was removed). Without it the same passes run in numpy, which gives the same values (within about 1e-8 relative) at roughly half the speed.

The CMake build above builds both libraries. By hand, on Linux / macOS:
```
cc -O3 -march=native -shared -fPIC -ffp-contract=off -o field/native/libboxkern.so field/native/boxkern.c -lm
```
On Windows (MSVC, *not yet tested on Windows*):
```
cl /O2 /fp:precise /LD field\native\boxkern.c /Fe:field\native\boxkern.dll
```
The same rules apply as for `focuskern`: keep `-ffp-contract=off` (or `/fp:precise`), and match the Python's bitness.

`field/fastbox.py` looks for `libboxkern.so`, `libboxkern.dylib` or `boxkern.dll` in `field/native/`, `field/native/build/` and `field/native/build/Release/`. `MAGPIE_FASTBOX=/path/to/lib` loads that file, and `MAGPIE_FASTBOX=0` turns it off (the preview passes then run in numpy).

**Check** (from the repository root):
```
python -c "from field import fastbox; print(fastbox.available)"
```
It prints `True` when `libboxkern` loaded.

## 6b. C++ sharpness library (`libsharp`, required)

The `cpp` box backend measures the AF box with `libsharp` from the `sharplib` repository (library ABI 4) and rates it with its own focus model (`field/cppmodel.py`; see [viewer/FOCUS-MODEL.md](viewer/FOCUS-MODEL.md#cpp-box-backend)). It is the only box backend and it is required: `af_viewer.py` and `af_field.py` exit at start, with the build commands, when the library is missing or is not ABI 4. There is no Python or numpy fallback. `MAGPIE_SHARPLIB=0` is an error, not "off".

**Build** (the library's README has the details). `launch.py` clones the checkout when it is missing, then builds it. The build fetches imgcore with CMake FetchContent (a pinned commit; offline after the first fetch; `MAGPIE_IMGCORE` or `-DFETCHCONTENT_SOURCE_DIR_IMGCORE=<imgcore checkout>` uses a local imgcore, see [getting-started/INSTALL.md](getting-started/INSTALL.md)). By hand: check the repository out next to this one, so that `../sharplib` exists, and build it in Release mode. It needs CMake 3.16+, a C++17 compiler and libjpeg-turbo 3 (for its own JPEG and CR3 front ends; the viewer only calls `sharp_measure_u8` on pixels it decoded itself, so a build with `-DSHARP_WITH_TURBOJPEG=OFF` also works).

Linux:
```
cd ../sharplib
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j
./build/sharp_test
```

Windows (Visual Studio 2019 16.10+ or 2022; not tested on Windows yet):
```
cd ..\sharplib
cmake -S . -B build -DTURBOJPEG_ROOT=C:\libjpeg-turbo64
cmake --build build --config Release
```

On Windows, copy `turbojpeg.dll` next to `build\Release\sharp.dll` (Python does not search `PATH` for the dependencies of a DLL it loads), or build with `-DSHARP_WITH_TURBOJPEG=OFF`, which the viewer does not need.

The library picks its SIMD path (AVX-512, AVX2 or scalar) at run time, so one build runs on any x86-64 CPU. Build it for the same bitness as the Python (64-bit).

**Where it is found** (`field/boxbackend.py`, `sharplib_candidates`), first match wins:

1. `MAGPIE_SHARPLIB`: the library file, or the folder that holds it. `MAGPIE_SHARPLIB=0` is an error (the library is required).
2. `../sharplib/build/` and `../sharplib/build/Release/` next to this repository.

The file name is `libsharp.so` on Linux, `sharp.dll` (or `libsharp.dll`) on Windows and `libsharp.dylib` on macOS. A library whose `sharp_abi_version()` is not 4 is refused with a message. After the library changes, cached cpp rows from the older library are re-analysed when their folder opens (`cppmodel.MODEL_V`, stored as `lib_model`).

**Check** (from the repository root):
```
python -c "from field import boxbackend as b; print(b.describe(b.resolve('auto')))"
```
With the library it prints, for example, `box backend: cpp (requested auto): found .../sharplib/build/libsharp.so (ABI 4, avx512)`. `analysis-scripts/viewer/cpp_equiv.py` compares the viewer's cpp rows with the library's own measurement on the evaluation manifest.

**Subject-mode measurement.** The Subject Score of a selected subject (T) and the Inspector of its mask need a library build that also exports the Subject-mode calls (`sharp_subject_rgb`, `sharp_measure_mask`, `sharp_mask_debug`, `sharp_mask_ex`; current `sharplib` builds do, ABI 4). The Template Tracker uses `sharp_subject_rgb` for the mask that weights its template. They run on the CPU and need neither a GPU nor onnxruntime. With an older build, the box features work as before, and a selected subject keeps the tracked box's level. Check:
```
python -c "from field import subject_cpu as s; print(s.available(), s.library_status())"
```

## 6c. CR3 metadata reader and fast decoder (`libcrxfast`, required)

`libcrxfast` from the `crxfast` repository (LGPL-2.1-only) reads the CR3 maker notes of every frame (`field/fastmeta.py`, the exports `crxfast_read_meta_buf` and `crxfast_read_meta_path`; the Python parser is gone) and is required: `af_viewer.py` and `af_field.py` exit at startup with the build commands when it is missing, has another ABI or lacks those exports. The Inspector's *RAW* switch (`field/rawcrop.py`) decodes the sensor window of the analysed region with `libcrxfast` from the `crxfast` repository (LGPL-2.1-only). It decodes only the rows down to the bottom of the window, on up to 8 threads, and gives the same pixels as LibRaw. Where crxfast cannot decode a file, `rawcrop` uses rawpy, which unpacks the whole frame. On a Zen 5, the first RAW request of a frame (`/api/libview?...&dec=raw`, AF-box view) took a median 89 ms with crxfast against 348 ms with rawpy (20 park1 frames).

**Build.** Check the repository out next to this one, so that `../crxfast` exists. It needs CMake 3.16+ and a C++17 compiler; LibRaw is no longer needed (crxfast opens CR3 files itself since 2026-10-26). `-DCRXFAST_LIBRAW_REFERENCE=ON` fetches LibRaw 0.22.1 only to build the `crxbench` reference tool.

Linux:
```
cd ../crxfast
cmake -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j
```

Windows (Visual Studio; not tested on Windows yet):
```
cd ..\crxfast
cmake -B build
cmake --build build --config Release
```

The default build uses `-march=native` on GCC and Clang; `-DCRXFAST_MARCH=generic` builds a library for any x86-64 CPU. On Windows, file paths go through the ANSI code page, so a CR3 whose path has characters outside it cannot be opened by crxfast and is handed to rawpy (not tested).

**Where it is found** (`field/paths.py`, `crxfast_candidates`), first match wins:

1. `MAGPIE_CANON_CRXFAST`: the library file, or a folder (searched itself and in `build/` and `build/Release/`). `MAGPIE_CANON_CRXFAST=0` is an error.
2. `../crxfast/build/` and `../crxfast/build/Release/` next to this repository.

The file name is `libcrxfast.so` on Linux, `crxfast.dll` (or `libcrxfast.dll`) on Windows and `libcrxfast.dylib` on macOS. A library whose `crxfast_abi_version()` is not 2 is refused with a message and the program exits.

**Differences from rawpy.** The pixels, white balance, colour matrix, crop and white level are the same. The black level can differ: crxfast gives the camera's per-channel black level, LibRaw the mean of the optical-black strip. On 765 R5 II frames they agree on 701 and differ by 1 DN in one or two channels on 64; on those frames the RAW grey crop differs by at most 1 grey level on at most 0.5 % of its pixels and the library's `p_sharp` by at most 0.010, with the same level on all 765 frames. Multi-tile CRX files (not written by the R5 II) are read with rawpy.

**Check** (from the repository root):
```
python -c "from field import rawcrop; print(rawcrop.available())"
```

## 7. Data locations and `MAGPIE_*` variables

No tool has a data path built in. Every tool takes its folders as arguments, and the defaults come from these environment variables:

| Variable | What it points to |
|---|---|
| `MAGPIE_DATA` | a folder with room for bulk data: virtual environments (`_venv_*`), models (`_models`), caches |
| `MAGPIE_RAWS` | the folder of CR3 files the viewer opens when no folder is given |
| `MAGPIE_ROOTS` | several viewer folders, separated by `:` (`;` on Windows); wins over `MAGPIE_RAWS` |
| `MAGPIE_MODELS` | the detector model folder (default `$MAGPIE_DATA/_models`, else `<repo>/models`) |
| `MAGPIE_STATE` | the viewer's state folder (default `field/_viewer`) |
| `MAGPIE_PY` | the Python that `launch.py` and `viewer.sh` use |
| `MAGPIE_HOST`, `MAGPIE_PORT` | the bind address and port of `launch.py` and `viewer.sh` (default `127.0.0.1`, `8052`) |
| `MAGPIE_SHARPLIB` | the `sharplib` library file or folder (section 6b) |
| `MAGPIE_CANON_CRXFAST` | the `crxfast` library file or folder (section 6c) |

`docs/getting-started/CONFIGURATION.md` lists the rest.

What the tools write:

| What | Where | Notes |
|---|---|---|
| Decoded batch CSVs | `cr3/batchN/` in the repository | Not tracked by git |
| Viewer state: cache, ratings, config, cull log | `field/_viewer/` or `MAGPIE_STATE` | Not tracked by git. `ratings_user.csv` holds your own ratings: back it up |
| Compiled libraries | `field/native/build/`, `../sharplib/build/`, `../crxfast/build/` | Not tracked by git |
| Virtual environments, models | `$MAGPIE_DATA` or the repository (`.venv`, `models/`) | Not tracked by git |

The tools only read raw files. They never rename, move or write them.

`docs/research/DATA.md` lists the screen-test batches and their contents.

## 8. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `FileNotFoundError: 'exiftool'`, or `lens_fd.py` says exiftool is missing | exiftool is not on `PATH`. Install it (section 2) and open a new terminal |
| `af_bird.py` gives rows with empty settings columns, or `status` not `ok` for most stills | Empty settings: old exiftool, or files not from the R5 Mark II. Check `exiftool -ver` and `exiftool -AFTrackingSensitivity FILE`. Bad status: markers or barcode not visible (see `docs/research/DATA.md`, `status`) |
| `ModuleNotFoundError: No module named 'core'` or `'field'` | A module was imported from outside the repository (for example `python -c` in another folder). Run from the repository root, or run the scripts as files |
| Every frame shows an error, no levels or AF overlay | `tjdec.available` is `False`: libjpeg-turbo is not found (section 3). On Windows, check that the libjpeg-turbo `bin` folder is on `PATH` and that the DLL is 64-bit |
| `af_bird.py` on Windows with more than 61 CPUs | The worker pool is capped at 61 on Windows because of a Windows limit; this is expected |
| `evf_analyze.py` fails immediately | `ffmpeg` is not on `PATH` (section 4) |
| Numbers differ slightly from a report | Check the seed (`--seed`, default = the report's seed) and that you used the same CSV. For example, batch 13 has both `bird_frames.csv` and `bird_edgefix_frames.csv`. `docs/research/TOOLS.md` gives the reproduction commands |
| `pip` tries to build numpy or Pillow from source | No wheel for your Python version yet. Use Python 3.14, which is tested |
| The disk fills up | Virtual environments, models and caches are large. Set `MAGPIE_DATA` to a folder on a bigger drive (section 7) and delete the old copies |
| `launch.py` says a part is missing | It prints the command that installs or builds it. `python3 launch.py --check-only` repeats the check without starting the viewer |
