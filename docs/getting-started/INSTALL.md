# Install on Linux

This page installs r52 on Linux, step by step. macOS works the same way for the Python parts; it is not tested. For Windows, see [WINDOWS.md](WINDOWS.md). The full reference, with troubleshooting and the research toolchain, is [docs/INSTALL.md](../INSTALL.md).

In the commands below, `<repo>` is your clone of this repository and `$R52_DATA` is a folder for bulk data (see [CONFIGURATION.md](CONFIGURATION.md)). Run every command from the repository root unless it says otherwise.

## 1. System packages

| Package | Arch | Debian, Ubuntu | Needed for |
|---|---|---|---|
| Python 3.14 | `python` | `python3 python3-venv` | everything |
| libjpeg-turbo 3 | `libjpeg-turbo` | `libturbojpeg0` | the viewer and `af_field.py` (effectively required) |
| exiftool | `perl-image-exiftool` | `libimage-exiftool-perl` | the research tools; recommended for the viewer |
| ffmpeg | `ffmpeg` | `ffmpeg` | optional: HDR PQ (HEVC) previews, `core/evf_analyze.py` |
| CMake, a C/C++ compiler | `cmake gcc` | `cmake build-essential` | optional: compiled kernels, r52-sharplib |

Tested versions: Python 3.14.7, libjpeg-turbo 3.2.0, exiftool 13.55, ffmpeg n9.0.1.

The viewer reads the CR3 maker notes itself. Without exiftool it runs in a partial mode, and the research tools do not run.

## 2. Python environment

```sh
cd <repo>
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-viewer.txt
```

- `requirements-research.txt` holds the packages: numpy, Pillow, matplotlib and pandas. `requirements-viewer.txt` includes it.
- `simplejpeg` is optional. It makes `core/af_bird.py` about 15 % faster: `python -m pip install simplejpeg`.
- Do not install scipy or scikit-learn. The code does not use them.
- A viewer environment with the detector is large. You can put it under `$R52_DATA` instead of `.venv`; `launch.py` (and `viewer.sh`, which runs it) looks for `$R52_DATA/_venv_gpu`, `$R52_DATA/_venv_det` and `$R52_DATA/_venv_viewer` first.

Check that libjpeg-turbo loads:

```sh
python -c "from field import tjdec; print(tjdec.available)"
```

It must print `True`.

## 3. First run

```sh
python3 launch.py /path/to/cr3s
```

`launch.py` does the setup of this page for you: it finds or creates the virtual environment, installs the packages, builds the compiled parts in `field/native` and, when it finds it, r52-sharplib, checks the subject detector, prints which backends the viewer will use, and starts the viewer on `127.0.0.1`. `--check-only` stops after the checks, `--no-detector` skips the detector, `--lan` serves the local network. [INSTALL.md section 0](../INSTALL.md#0-quick-start-launchpy) lists every option.

Without the launcher, in the environment from section 2:

```sh
python af_viewer.py /path/to/cr3s --host 127.0.0.1 --detector off
```

Open the URL it prints. The first load of a folder analyses every frame in the background; later loads come from the cache in `field/_viewer/`. See [USER-GUIDE: Starting the viewer](../viewer/USER-GUIDE.md#starting-the-viewer).

To run it in the background with a log (Linux and macOS):

```sh
export R52_RAWS=/path/to/cr3s
./viewer.sh start -- --detector off
./viewer.sh status
./viewer.sh stop
```

## 4. Optional: compiled kernels (`field/native`)

C versions of the slowest numpy steps. The results are the same as numpy's; the focus measurement runs about 3 to 5 times faster. `r52fb` also enables the `python` box backend.

```sh
cmake -S field/native -B field/native/build -DCMAKE_BUILD_TYPE=Release
cmake --build field/native/build --config Release
```

- Add `-DR52FA_NATIVE=OFF` for a portable build without `-march=native`.
- Without CMake:
  ```sh
  cc -O3 -march=native -shared -fPIC -ffp-contract=off -o field/native/libr52fa.so field/native/r52fa.c
  cc -O3 -march=native -shared -fPIC -ffp-contract=off -o field/native/libr52fb.so field/native/r52fb.c -lm
  ```
  Keep `-ffp-contract=off`. A build with fused multiply-add fails the self-test, and the numpy code runs instead.

Check:

```sh
python -c "from field import native; print(native.check(), native.reason)"
python -c "from field import boxbackend as b; print(b.describe(b.resolve('auto')))"
```

Details: [docs/INSTALL.md section 6a](../INSTALL.md#6a-optional-compiled-focus-kernels-fieldnative).

## Optional: C++ sharpness library (r52-sharplib)

r52-sharplib provides the fastest box backend (`cpp`) and the Subject-mode measurement of a selected subject (T in the viewer). Clone it next to this repository, so that `<repo>/../r52-sharplib` exists, then build it in Release mode:

```sh
cd ../r52-sharplib
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j
./build/sharp_test
cd <repo>
```

- It needs CMake 3.16 or later, a C++17 compiler and libjpeg-turbo 3. The viewer does not use the library's own JPEG decoder, so `-DSHARP_WITH_TURBOJPEG=OFF` also works.
- The library picks its SIMD path at run time, so one build runs on any x86-64 CPU.
- If the library is somewhere else, set `R52_SHARPLIB` to the library file or its build folder. `R52_SHARPLIB=0` turns it off.
- The library must report version 3 (`sharp_version()`). The Subject-mode measurement also needs the exports `sharp_subject_rgb`, `sharp_measure_mask_u8`, `sharp_measure_mask_debug_u8` and `sharp_measure_mask_ex_u8`.

Check:

```sh
python -c "from field import boxbackend as b; print(b.describe(b.resolve('auto')))"
python -c "from field import subject_cpu as s; print(s.available(), s.library_status())"
```

Details: [docs/INSTALL.md section 6b](../INSTALL.md#6b-optional-c-sharpness-library-libsharp).

## Optional: fast CR3 decoder (r52-crxfast)

r52-crxfast decodes a window of a CR3's sensor data, with the same pixels as LibRaw, several times faster than rawpy's whole-frame unpack. The library view's *RAW* switch uses it when it is there and falls back to rawpy when it is not. Clone it next to this repository, so that `<repo>/../r52-crxfast` exists, then build it:

```sh
cd ../r52-crxfast
cmake -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j
cd <repo>
```

- It needs CMake 3.16 or later and a C++17 compiler. The first configure downloads the LibRaw 0.22.1 release (checked against its SHA-256 hash) and compiles it into the library; `-DLIBRAW_DIR=<LibRaw source tree>` uses a local LibRaw tree instead, and `-DFETCHCONTENT_BASE_DIR=<folder>` puts the download outside the checkout.
- The default build is tuned for the CPU it is built on (`-march=native`). Use `-DCRXFAST_MARCH=generic` for a library that runs on any x86-64 CPU.
- If the library is somewhere else, set `R52_CRXFAST` to the library file, its folder or the checkout. `R52_CRXFAST=0` turns it off.
- r52-crxfast is licensed under the LGPL 2.1 only; it contains LibRaw.

Check:

```sh
python -c "from field import rawcrop; print(rawcrop.available())"
```

With the library it prints, for example, `(True, 'crxfast 0.1.0 (znver5, 8 threads) from .../r52-crxfast/build/libcrxfast.so')`; without it, the rawpy version and the reason.

## 5. Optional: subject detector

The subject selection (T in the viewer) uses onnxruntime (or ncnn) and a YOLO11 segmentation model to offer candidates and to cut out the subject's mask. Without them T still works with a dragged box. See [DETECTOR.md](DETECTOR.md).

## 6. Check the install

```sh
python tools/check_imports.py
python af_viewer.py -h
python af_field.py -h
```

`tools/check_imports.py` prints `OK: nothing from core/, analysis-scripts/ or tools/` when the runtime imports are clean.
