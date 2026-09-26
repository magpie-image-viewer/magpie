# Installation

This repository has two parts with separate requirements:

- **Research tools** (`core/`): decoding screen-test batches and analysing them. These need Python, four pip packages and exiftool. See `docs/research/README.md`.
- **AF viewer and field tool** (`af_viewer.py`, `af_field.py`, `field/`, `viewer/`): everything the research tools need, plus libjpeg-turbo. See [docs/viewer/README.md](viewer/README.md) and [docs/VIEWER-HANDOFF.md](VIEWER-HANDOFF.md).

The research tools do not import the viewer or `field/`, so they can be installed and run on their own.

**What was tested.** Everything was tested on Linux (Arch-based, kernel 7.2) with:
- Python 3.14.7;
- exiftool 13.55;
- libjpeg-turbo 3.2.0;
- ffmpeg n9.0.1.

Older Python versions have not been tried. Steps marked *(not yet tested on Windows)* are written from the code and the tools' documentation, not from a run on Windows.

## 1. Python and a virtual environment

Python 3.14 is the tested version. The tools use only the standard library plus the packages in the requirements files. They do not use scipy, so don't add it.

**On this machine, create virtual environments on the external SSD, not in `/home`** (which is about 89 % full). A research environment is small, but the viewer and detector environments are not.

Linux:
```
python3 -m venv $R52_DATA/_venv_research
source $R52_DATA/_venv_research/bin/activate
cd <repo>
python -m pip install -r requirements-research.txt     # research tools only
python -m pip install -r requirements-viewer.txt       # viewer and field tool (includes the research set)
```

Windows, PowerShell *(not yet tested on Windows)*:
```
py -3.14 -m venv D:\venvs\r52
D:\venvs\r52\Scripts\Activate.ps1
cd C:\path\to\r52
python -m pip install -r requirements-research.txt
python -m pip install -r requirements-viewer.txt
```

**Requirements files**
- `requirements-research.txt` sets these minimums: `numpy>=2.5.2`, `Pillow>=12.3.0`, `matplotlib>=3.11.1`, `pandas>=2.3.3`. These are the versions the tools were written and checked with.
- A fresh environment on 2026-09-25 installed pandas 3.0.6. The analysis tools gave the same numbers under it (`docs/research/RUNBOOK-TS-AD.md` §5).
- `simplejpeg` is optional. It makes `af_bird.py` about 15 % faster with pixel-identical output. Install it with `python -m pip install simplejpeg` if a wheel exists for your Python.
- `requirements-viewer.txt` includes the research set. It adds no pip package of its own today. The viewer's extra needs are libjpeg-turbo (section 3) and, optionally, the subject detector (section 6).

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
- **Another exiftool:** the viewer and field tool (`field/meta.py`) run the exiftool named in `R52_EXIFTOOL` when it is set, for example a newer version than the system's. On Windows a Perl script given there is run through `perl`.
- **Without exiftool:** the viewer still reads every CR3. `field/fastmeta.py` reads the maker notes itself and needs exiftool only for values it does not model (PowerShot shutter modes, for example). When exiftool is missing, it reads those files in a partial mode. See [CR3-COMPATIBILITY.md](CR3-COMPATIBILITY.md).

## 3. libjpeg-turbo (viewer and field tool only)

`field/tjdec.py` loads the TurboJPEG library through ctypes to decode JPEG previews at reduced size. It tries two names in order:
1. `libturbojpeg.so.0`;
2. whatever `ctypes.util.find_library('turbojpeg')` returns.

If neither loads, `tjdec.available` is `False`. Thumbnails then fall back to Pillow, but the per-frame analysis (`field/frame.py`: AF overlay, focus bands, bursts) has no fallback yet: every frame becomes an error row. **Treat libjpeg-turbo as required for the viewer and `af_field.py`.**

- **Linux:** install `libjpeg-turbo` (Arch) or `libturbojpeg0` (Debian and Ubuntu). Tested with 3.2.0, which provides `/usr/lib/libturbojpeg.so.0`.
- **Windows** *(not yet tested on Windows)*:
  - Install the 64-bit libjpeg-turbo build for Visual C++ from https://libjpeg-turbo.org. Its installer defaults to `C:\libjpeg-turbo64`.
  - Add its `bin` folder, which contains `turbojpeg.dll`, to `PATH`.
  - On Windows, `find_library('turbojpeg')` searches `PATH` for `turbojpeg.dll`. The DLL must match the Python build: 64-bit DLL for 64-bit Python.

Check that the library was found (from the repository root):
```
python -c "from field import tjdec; print(tjdec.available)"
```
This printed `True` on the tested Linux machine. `False` means the library was not found: install it before running the viewer.

## 4. ffmpeg (for `core/evf_analyze.py`; optional for the viewer)

The EVF analysis reads video frames with `ffmpeg`, so the `ffmpeg` executable must be on `PATH`.
- Linux: install the `ffmpeg` package (tested: n9.0.1).
- Windows: use a static build from https://ffmpeg.org, with its `bin` folder on `PATH` *(not yet tested on Windows)*.

The viewer uses ffmpeg only for previews of HDR PQ CR3 files, whose embedded images are HEVC instead of JPEG. Without ffmpeg those frames show a placeholder with the reason, and everything else works. `R52_FFMPEG` can name the executable, and `R52_FFMPEG=0` turns the decode off. See [CR3-COMPATIBILITY.md](CR3-COMPATIBILITY.md) for which bodies and modes this concerns.

## 5. Running

Run the scripts as files (`python3 core/af_bird.py …`, `python3 af_viewer.py …`), from the repository root or with the full path. The `core/` tools import only each other, and `af_viewer.py` and `af_field.py` add the repository root to `sys.path`, so no `PYTHONPATH` is needed.

**Research tools**, for example decoding a batch and running a test:
```
python3 core/af_bird.py $R52_DATA/batch15 --out cr3/batch15/bird -j 16
python3 core/af_twig.py cr3/batch15/bird_frames.csv --arms -2,2 --power
```
- Every tool prints its options with `-h`.
- `docs/research/TOOLS.md` describes each tool.
- `docs/research/RUNBOOK-TS-AD.md` gives the full workflow for new tests.
- On Windows, use `python` instead of `python3` and backslashes or quoted paths *(not yet tested on Windows)*.

**AF viewer:**
```
$R52_DATA/_venv_gpu/bin/python af_viewer.py \
    $R52_RAWS/park1 [MORE_ROOTS ...] --port 8052 --host 0.0.0.0 [-j N]
```
Then open `http://<this machine>:8052/` in a browser. Start it with the detector environment (`_venv_gpu`, section 6) to get the background detector pass. The system `python3` also works, but then only the box-only analysis runs. The detector's current model looks for birds only; for other subjects pass `--detector off`.

**Options**
- `-j` sets the analysis worker processes. The default is the CPU count minus 2.
- `--ratings` sets the CSV that the user's frame ratings go to. The default is `field/_viewer/ratings_user.csv`.
- `--det-mode fast|exact` picks the detector pass: `fast` (the default: ncnn fp16 on the GPU, else the INT8 model on the CPU) or `exact` (fp32, the backfill's results). It is saved in `field/_viewer/config.json`.
- `--det-jobs N` sets the detector worker processes; `0` stops the detector pass (stored results are still used).
- `--detector on|off` turns the subject detector stage on (the default, when it is installed) or off (box-only bands for any subject; stored detector results are ignored). `R52_DETECTOR=off` and `R52_SUBJECT=0` do the same.
- `--box-backend auto|cpp|python|numpy` picks the implementation of the box features: `cpp` needs the C++ sharpness library `libsharp` (section 6b), `python` needs the compiled `r52fb` library (section 6a), `numpy` runs everywhere. `auto`, the default, takes the fastest one that loads (`cpp`, then `python`, then `numpy`) and prints why. It is saved in `field/_viewer/config.json`; `R52_BOX_BACKEND` overrides the saved value. `af_field.py` takes the same `--box-backend` and `--detector` options.
- `--state-dir DIR` moves the viewer's own files (cache, journal, config, cull log, ratings) to `DIR`. Use a scratch folder for tests.

**LAN exposure.** `--host 0.0.0.0` is the default. With it, **every file under the given roots can be read by anyone on the local network** (the server is read-only, but not access-controlled). Use `--host 127.0.0.1` to keep the viewer on this machine. The same applies to `core/anchor_rate.py`.

**Viewer on Windows** *(not yet tested on Windows)*. `af_viewer.py` reads CR3 headers with the same fallback as the research tools: `os.posix_fadvise` is skipped where it does not exist, and `os.pread` is replaced by seek + read (`field/cr3._pread`, a copy of `core/af_bird._pread`; tested on Linux with `os.pread` removed). `turbojpeg.dll` must be on `PATH` (section 3): without it only thumbnails work, and every frame's analysis fails.

## 6. Optional: subject detector (onnxruntime)

`field/subject.py` finds the subject (a person, animal or vehicle; see `R52_SUBJECT_CLASSES`) near a lagging AF box with a YOLO11 model through onnxruntime ([FOCUS-MODEL.md](viewer/FOCUS-MODEL.md#subject-detection-af-box-lag--wrong-part-sharp)). It is optional:
- Without onnxruntime or without a model file, `find_subject` returns None and every frame gets the box-only band.
- The viewer runs the detector as a background pass when its Python has ncnn or onnxruntime and a model file (see [docs/viewer/USER-GUIDE.md](viewer/USER-GUIDE.md#first-load-of-a-folder)). Without them it still rescores the subject features stored in its caches, and frames it analyses itself get the box-only band.

**Install** onnxruntime in its own virtual environment on the SSD (tested: onnxruntime 1.30.0, CPU provider, Python 3.14):
```
python3 -m venv $R52_DATA/_venv_det
$R52_DATA/_venv_det/bin/python -m pip install -r requirements-viewer.txt onnxruntime
```

**Hardware acceleration** is picked up automatically when the matching package replaces `onnxruntime` in the environment. Install only one of them:

| Package | Hardware | OS |
|---|---|---|
| `onnxruntime` | CPU (baseline) | Linux, Windows |
| `onnxruntime-gpu` | NVIDIA (CUDA) | Linux, Windows |
| `onnxruntime-directml` | any DirectX 12 GPU: AMD, Intel, NVIDIA | Windows |
| `onnxruntime-openvino` | Intel CPU, GPU, NPU | Linux, Windows |
| ROCm / MIGraphX builds | AMD on Linux (fragile on integrated GPUs) | Linux |

Of these only the CPU provider was tested. A provider that fails to initialise falls back to CPU. The detector does not need a GPU; one helps only for large backfills.

**GPU backend: ncnn + Vulkan** (`field/det_backend.py`). This is the tested GPU path. It runs the same YOLO11m-seg weights through [ncnn](https://github.com/Tencent/ncnn) on any Vulkan GPU, AMD integrated GPUs included, with no ROCm or CUDA install. It needs three things:
1. The `ncnn` pip package in the detector environment. Keep `onnxruntime` installed too: it is the fallback.
2. A working Vulkan driver. On Linux that is Mesa RADV for AMD (packages `vulkan-radeon` and `vulkan-icd-loader` on Arch), or the vendor driver for other GPUs.
3. The ncnn model files next to the ONNX model: `yolo11m-seg.ncnn.param` and `yolo11m-seg.ncnn.bin` in the models folder (`R52_MODELS`).

```
python3 -m venv $R52_DATA/_venv_gpu
$R52_DATA/_venv_gpu/bin/python -m pip install -r requirements-viewer.txt onnxruntime ncnn
```

To make the ncnn model files, run `tools/det_export_ncnn.py` with a Python that has `ultralytics` and `torch` (CPU is enough). It writes `<stem>.ncnn.param` and `<stem>.ncnn.bin` and never overwrites existing files:
```
python tools/det_export_ncnn.py /path/to/yolo11m-seg.pt --out $R52_DATA/_models
```
Do not use a plain `yolo export format=ncnn` model. It fixes the input at 640 × 640, but the detector feeds regions whose short side varies. The script exports with a dynamic input size and cuts the anchor decode out of the graph; `det_backend.py` redoes that decode in numpy.

Backend selection, per process:
- `R52_DET_BACKEND=auto` (the default) uses ncnn when the package, a Vulkan GPU and the `.ncnn` files are all present. Otherwise it uses onnxruntime with the providers above.
- `R52_DET_BACKEND=ncnn` does the same, but prints on stderr why it fell back to onnxruntime.
- `R52_DET_BACKEND=ort` uses onnxruntime only.
- The detector runs in fp32 by default. `R52_NCNN_FP16=1` (fp16 on the GPU) is about 1.7 times faster, but it changed the final band of 5 of the 218 rated park1 frames, so do not use it for data that gets compared with ratings. The viewer's default `fast` mode uses it; `--det-mode exact` does not.
- `subject._info['providers']` reports the backend in use: `['ncnn-vulkan']` or the onnxruntime providers. `subject_park1.py` prints it at start.
- Worker processes share one GPU session. `subject_park1.py` opens the ncnn session in the main process and serves it to its workers over a private local socket (`det_backend.serve_in_thread`). The workers send the prepared image and decode the result themselves; their providers read `['ncnn-vulkan', 'shared']`. Each ncnn session holds about 450 MiB of GPU memory, so sharing one roughly halves the GPU memory at 4 workers, at the same speed. `R52_DET_SHARE=0` gives every worker its own session instead. Other scripts with a process pool can do the same by calling `det_backend.serve_in_thread(subject.session())` before they create the pool. The ncnn binding holds the GIL during inference, so a script that does other Python work while its workers run the detector should call `det_backend.serve_in_process()` instead: it hosts the session in a child process. The viewer does this.

*Tested* on 2026-09-25: AMD Radeon 860M iGPU (Krackan, RDNA 3.5), Linux 7.2, Mesa 26.2.2 RADV, Python 3.14.7, ncnn 1.0.20260526, pnnx 20260526, ultralytics 8.4.162. On the 218 rated park1 frames, ncnn fp32 found the same birds as CPU onnxruntime 1.30 fp32. Boxes, masks, `fa_s_bb` and the final bands were identical. With 4 workers, `subject_park1.py`'s per-frame work ran at about 2.4 frames/s on ncnn and 1.0–1.6 frames/s on CPU onnxruntime (2 threads per worker), on a machine shared with other CPU-heavy jobs. The shared session and one session per worker were equally fast (2.41–2.42 against 2.43–2.46 frames/s). The shared session added about 1.1 GiB of GPU memory (VRAM plus GTT), against about 2.0 GiB for four sessions. With 4 workers a full park1 backfill (6879 frames) takes about 48 minutes on ncnn. Windows (Vulkan) and other GPUs (NVIDIA, Intel) are *not yet tested*; `ncnn` has Windows wheels, and the same steps should apply.

Other GPU options measured on this machine and not used:
- `onnxruntime-webgpu` (WebGPU provider, Vulkan on Linux, D3D12 on Windows) works with the unchanged ONNX model. Every compute node runs on the GPU, but it took about 200 ms per 640 × 640 inference against about 165 ms for ncnn. `subject.py` picks the WebGPU provider automatically when that package replaces `onnxruntime` and ncnn is not in use.
- ROCm / MIGraphX (`onnxruntime-migraphx`) needs the ROCm system libraries (`/opt/rocm`, HIP runtime). They cannot be installed from pip, so it was not tried.

**Models.** The model files live in the models folder: `R52_MODELS`, by default `$R52_DATA/_models` when `R52_DATA` is set, else `<repo>/models`. They are not in the repository (`.gitignore` excludes them).
- The default is `yolo11m-seg.onnx`, the segmentation model. `yolo11m_dyn640.onnx` and `yolo11m.onnx` (detection only, no mask) are the fallbacks, used in that order.
- To export a model on another machine: `pip install ultralytics`, then `yolo export model=yolo11m-seg.pt format=onnx imgsz=640 dynamic=True`. Put the `.onnx` file in the models folder.

**Environment variables**

| Variable | Effect |
|---|---|
| `R52_MODELS` | model folder (default: `$R52_DATA/_models` when `R52_DATA` is set, else `<repo>/models`) |
| `R52_SUBJECT_MODEL` | model file name(s), comma-separated, first found wins |
| `R52_ORT_PROVIDERS` | providers in order of preference, e.g. `DmlExecutionProvider,CPUExecutionProvider` |
| `R52_ORT_THREADS` | threads per onnxruntime session; use 1–2 when many worker processes each hold a session |
| `R52_DET_BACKEND` | `auto` (default), `ncnn` or `ort`, see *GPU backend* above |
| `R52_NCNN_MODEL` | path of the `.ncnn.param` file (default: the ONNX model's name with `.ncnn.param`); the `.bin` must be next to it |
| `R52_NCNN_FP16` | `1`: fp16 on the GPU (default `0`, fp32) |
| `R52_NCNN_GPU` | Vulkan device index when there are several GPUs |
| `R52_DET_SHARE=0` | every worker opens its own ncnn GPU session instead of sharing one |
| `R52_DET_MODE` | the viewer's detector mode, `fast` or `exact`, when `--det-mode` is not given (overrides the saved one) |
| `R52_SUBJECT=0` | disables the detector |
| `R52_DETECTOR` | `on` or `off`: the detector stage of `af_viewer.py` and `af_field.py` when `--detector` is not given |

Windows, PowerShell *(not yet tested on Windows)*:
```
py -3.14 -m venv D:\venvs\r52det
D:\venvs\r52det\Scripts\python -m pip install -r requirements-viewer.txt onnxruntime-directml
$env:R52_MODELS = "D:\r52\_models"
```

Check that the detector loads (from the repository root):
```
$R52_DATA/_venv_det/bin/python -c "from field import subject; print(subject.available())"
```

## 6a. Optional: compiled focus kernels (`field/native`)

`field/native/r52fa.c` holds C versions of the three slowest numpy steps of the focus measurement: the Gaussian blur of `focus_abs._gblur`, `sharp.local_range`, and the uint8 running min/max of `focus_abs._morph`. `field/native.py` loads the library through ctypes. It is optional:
- Without the library, the pure-numpy code runs, with the same results.
- With it, `focus_abs.measure` and `measure_subject` run about 3 to 5 times faster.

Each kernel repeats numpy's operations in numpy's order, so the results are bit-identical. On the first use in each process, `field/native.py` runs a self-test that compares every kernel with the numpy code on random arrays. On any mismatch it uses numpy and records the reason. A build with fused multiply-add fails this test, for example.

**Linux / macOS** (gcc or clang; from the repository root):
```
cc -O3 -march=native -shared -fPIC -ffp-contract=off -o field/native/libr52fa.so field/native/r52fa.c
```
- Name the file `libr52fa.dylib` on macOS.
- Never drop `-ffp-contract=off`: with it off, `a * b + c` is not fused, which keeps the results identical to numpy.
- `-march=native` is optional. Leave it out when the library is used on other CPUs.

**Windows (MSVC)**, from a "x64 Native Tools Command Prompt" in the repository root *(not yet tested on Windows)*:
```
cl /O2 /fp:precise /LD field\native\r52fa.c /Fe:field\native\r52fa.dll
```
`/fp:precise` does not contract a multiply and an add into one fused operation. The DLL must match the Python build: use a 64-bit DLL for 64-bit Python.

**CMake** (any platform):
```
cmake -S field/native -B field/native/build -DCMAKE_BUILD_TYPE=Release
cmake --build field/native/build --config Release
```
- Add `-DR52FA_NATIVE=OFF` for a portable build without `-march=native` (gcc and clang only).
- The build output lands in `field/native/build/`, or in `build/Release/` with Visual Studio. `field/native.py` looks in both.

**Where it is found.**
- `field/native.py` looks for `libr52fa.so`, `libr52fa.dylib` or `r52fa.dll` in `field/native/`, `field/native/build/` and `field/native/build/Release/`.
- The `R52_NATIVE` environment variable overrides this:
  - `R52_NATIVE=/path/to/lib` loads that file;
  - `R52_NATIVE=0` turns the library off.

**Check** (from the repository root):
```
python -c "from field import native; print(native.check(), native.reason)"
```
- `True` and the library path: the library loaded and passed the self-test.
- `False not built`: no library was found.
- `False self-test failed ...`: the build does not match numpy (for example, it uses fused multiply-add). The numpy path is used.

The built files are not tracked by git (`.gitignore`). Rebuild after changing `r52fa.c`.

### r52fb: the `python` box backend

`field/native/r52fb.c` holds the per-pixel passes of `field/fastbox.py` and `field/fastsharp.py`, which `field/fastframe.py` uses for the `python` box backend (`--box-backend`, see [USER-GUIDE.md](viewer/USER-GUIDE.md#box-backend)). Without it, the `numpy` backend (`field/frame.py`) runs, which gives the same rows (within about 1e-8 relative) at roughly half the speed.

The CMake build above builds both libraries. By hand, on Linux / macOS:
```
cc -O3 -march=native -shared -fPIC -ffp-contract=off -o field/native/libr52fb.so field/native/r52fb.c -lm
```
On Windows (MSVC, *not yet tested on Windows*):
```
cl /O2 /fp:precise /LD field\native\r52fb.c /Fe:field\native\r52fb.dll
```
The same rules apply as for `r52fa`: keep `-ffp-contract=off` (or `/fp:precise`), and match the Python's bitness.

`field/fastbox.py` looks for `libr52fb.so`, `libr52fb.dylib` or `r52fb.dll` in `field/native/`, `field/native/build/` and `field/native/build/Release/`. `R52_FASTBOX=/path/to/lib` loads that file, and `R52_FASTBOX=0` turns it off (the `auto` backend then falls back to `numpy`).

**Check** (from the repository root):
```
python -c "from field import boxbackend as b; print(b.describe(b.resolve('auto')))"
```
It prints the backend `auto` picks and why, for example `box backend: python (requested auto): r52fb loaded from .../libr52fb.so; C++ library not found (...)`.

## 6b. Optional: C++ sharpness library (`libsharp`)

The `cpp` box backend measures the AF box with `libsharp` from the `r52-sharplib` repository (library version 3) and rates it with its own focus model (`field/cppmodel.py`; see [viewer/FOCUS-MODEL.md](viewer/FOCUS-MODEL.md#cpp-box-backend)). It is the fastest backend. It is optional: without the library, `auto` picks `python` or `numpy` and says why at startup.

**Build** (the library's README has the details). Check the repository out next to this one, so that `../r52-sharplib` exists, and build it in Release mode. It needs CMake 3.16+, a C++17 compiler and libjpeg-turbo 3 (for its own JPEG and CR3 front ends; the viewer only calls `sharp_measure_u8` on pixels it decoded itself, so a build with `-DSHARP_WITH_TURBOJPEG=OFF` also works).

Linux:
```
cd ../r52-sharplib
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j
./build/sharp_test
```

Windows (Visual Studio 2019 16.10+ or 2022; not tested on Windows yet):
```
cd ..\r52-sharplib
cmake -S . -B build -DTURBOJPEG_ROOT=C:\libjpeg-turbo64
cmake --build build --config Release
```

On Windows, copy `turbojpeg.dll` next to `build\Release\sharp.dll` (Python does not search `PATH` for the dependencies of a DLL it loads), or build with `-DSHARP_WITH_TURBOJPEG=OFF`, which the viewer does not need.

The library picks its SIMD path (AVX-512, AVX2 or scalar) at run time, so one build runs on any x86-64 CPU. Build it for the same bitness as the Python (64-bit).

**Where it is found** (`field/boxbackend.py`, `sharplib_candidates`), first match wins:

1. `R52_SHARPLIB`: the library file, or the folder that holds it. `R52_SHARPLIB=0` turns the `cpp` backend off.
2. `../r52-sharplib/build/` and `../r52-sharplib/build/Release/` next to this repository.

The file name is `libsharp.so` on Linux, `sharp.dll` (or `libsharp.dll`) on Windows and `libsharp.dylib` on macOS. A library whose `sharp_version()` is not 3 is refused with a message. After the library changes, cached cpp rows from the older library are re-analysed when their folder opens (`cppmodel.MODEL_V`, stored as `lib_model`).

**Check** (from the repository root):
```
python -c "from field import boxbackend as b; print(b.describe(b.resolve('auto')))"
```
With the library it prints, for example, `box backend: cpp (requested auto): found .../r52-sharplib/build/libsharp.so (version 3, avx512)`. `analysis-scripts/viewer/cpp_equiv.py` compares the viewer's cpp rows with the library's own measurement on the evaluation manifest.

**Subject sources.** The viewer's *Camera* subject source and the Subject rating mode's features need a library build that also exports the Subject-mode calls (`sharp_subject_rgb_seeded`, `sharp_measure_mask_u8`; `r52-sharplib` branch `subject-mode`, still library version 3). They run on the CPU and need neither a GPU nor onnxruntime. With an older build, the `cpp` backend works as before and the page greys out Camera and Hybrid with the reason. Check:
```
python -c "from field import subject_cpu as s; print(s.available(), s.library_status())"
```

## 7. Data locations (this machine)

| What | Where | Notes |
|---|---|---|
| Screen-test raws, batches 3–15 | `$R52_DATA/batchN/` (first SSD) | Read-only. Never rename, move or write raws |
| New raws from 2026-09-25 on (batches, field cards) | `$R52_BATCHES/` (second SSD) | Read-only, one folder per batch or card |
| Field shoot 2026-09-25 | `$R52_DATA/field0925/100EOSR5/` | Read-only |
| Decoded batch CSVs | `cr3/batchN/` in the repository | Not tracked by git |
| Park field raws | `$R52_RAWS/park1` | Read-only |
| Viewer ratings | `field/_viewer/ratings_user.csv` | The user's own ratings, tracked |
| Model files, SSD caches, backups | `r52/` on the first SSD (`_models/`, `_sharp2_cache/`, `cache_backup/`, …) | Not in the repository |

`docs/research/DATA.md` lists every batch and its contents.

- Keep bulk copies and virtual environments on the SSD.
- On Windows or another machine, the paths differ. Every tool takes its data paths as arguments, so nothing needs editing.

## 8. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `FileNotFoundError: 'exiftool'`, or `lens_fd.py` says exiftool is missing | exiftool is not on `PATH`. Install it (section 2) and open a new terminal |
| `af_bird.py` gives rows with empty settings columns, or `status` not `ok` for most stills | Empty settings: old exiftool, or files not from the R5 Mark II. Check `exiftool -ver` and `exiftool -AFTrackingSensitivity FILE`. Bad status: markers or barcode not visible (see `docs/research/DATA.md`, `status`) |
| `ModuleNotFoundError: No module named 'core'` or `'field'` | A module was imported from outside the repository (for example `python -c` in another folder). Run from the repository root, or run the scripts as files |
| Every frame shows an error, no bands or AF overlay | `tjdec.available` is `False`: libjpeg-turbo is not found (section 3). On Windows, check that the libjpeg-turbo `bin` folder is on `PATH` and that the DLL is 64-bit |
| `af_bird.py` on Windows with more than 61 CPUs | The worker pool is capped at 61 on Windows because of a Windows limit; this is expected |
| `evf_analyze.py` fails immediately | `ffmpeg` is not on `PATH` (section 4) |
| Numbers differ slightly from a report | Check the seed (`--seed`, default = the report's seed) and that you used the same CSV. For example, batch 13 has both `bird_frames.csv` and `bird_edgefix_frames.csv`. `docs/research/TOOLS.md` gives the reproduction commands |
| `pip` tries to build numpy or Pillow from source | No wheel for your Python version yet. Use Python 3.14, which is tested |
| `/home` fills up | Virtual environments or batch copies landed in `/home`. Move them to the SSD |
