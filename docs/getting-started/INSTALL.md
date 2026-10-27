# Install on Linux

This page installs Magpie on Linux, step by step. macOS works the same way for the Python parts; it is not tested. For Windows, see [WINDOWS.md](WINDOWS.md). The full reference, with troubleshooting and the research toolchain, is [docs/INSTALL.md](../INSTALL.md).

In the commands below, `<repo>` is your clone of this repository and `$MAGPIE_DATA` is a folder for bulk data (see [CONFIGURATION.md](CONFIGURATION.md)). Run every command from the repository root unless it says otherwise.

## 1. System packages

| Package | Arch | Debian, Ubuntu | Needed for |
|---|---|---|---|
| Python 3.14 | `python` | `python3 python3-venv` | everything |
| libjpeg-turbo 3 | `libjpeg-turbo` | `libturbojpeg0` | the viewer and `af_field.py` (effectively required) |
| exiftool | `perl-image-exiftool` | `libimage-exiftool-perl` | the research tools; recommended for the viewer |
| ffmpeg | `ffmpeg` | `ffmpeg` | optional: HDR PQ (HEVC) previews, `core/evf_analyze.py` |
| CMake, a C/C++ compiler | `cmake gcc` | `cmake build-essential` | sharplib (required); optional: compiled kernels |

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
- A viewer environment with the detector is large. You can put it under `$MAGPIE_DATA` instead of `.venv`; `launch.py` (and `viewer.sh`, which runs it) looks for `$MAGPIE_DATA/_venv_gpu`, `$MAGPIE_DATA/_venv_det` and `$MAGPIE_DATA/_venv_viewer` first.

Check that libjpeg-turbo loads:

```sh
python -c "from field import tjdec; print(tjdec.available)"
```

It must print `True`.

## 3. First run

```sh
python3 launch.py /path/to/cr3s
```

`launch.py` does the setup of this page for you: it finds or creates the virtual environment, installs the packages, repairs or recreates a virtual environment whose folder was moved or renamed (or whose Python is gone), installs missing system tools when it can without a prompt, builds the compiled parts in `field/native`, sharplib and crxfast (the CR3 metadata reader and fast decoder; both required), checks the subject detector, prints which backends the viewer will use, and starts the viewer on `127.0.0.1`. `--setup-only` does the setup without a prompt and exits (for an installer; the last line is `MAGPIE-LAUNCHER: OK` or `FAILED (exit N, class)`), `--check-only` only reports and changes nothing, `--no-detector` skips the detector, `--lan` serves the local network. [INSTALL.md section 0](../INSTALL.md#0-quick-start-launchpy) lists every option.

Without the launcher, in the environment from section 2:

```sh
python af_viewer.py /path/to/cr3s --host 127.0.0.1 --detector off
```

Give it a folder on a local disk or a card reader. A camera connected as a PTP or MTP mount (the camera shown in the file manager, a `gvfs` folder under `/run/user/<uid>`) is refused as too slow to browse; copy the files off the camera first.

Open the URL it prints. The first load of a folder analyses every frame in the background; later loads come from the cache in `field/_viewer/`. See [USER-GUIDE: Starting the viewer](../viewer/USER-GUIDE.md#starting-the-viewer).

To run it in the background with a log (Linux and macOS):

```sh
export MAGPIE_RAWS=/path/to/cr3s
./viewer.sh start -- --detector off
./viewer.sh status
./viewer.sh stop
```

## 4. Optional: compiled kernels (`field/native`)

C versions of the slowest numpy steps (including the raw luma of `rawcrop.luma`). The results are the same as numpy's; the focus measurement runs about 3 to 5 times faster. `boxkern` speeds up the preview pass; the box features themselves come from sharplib.

```sh
cmake -S field/native -B field/native/build -DCMAKE_BUILD_TYPE=Release
cmake --build field/native/build --config Release
```

- Add `-DFOCUSKERN_NATIVE=OFF` for a portable build without `-march=native`.
- Without CMake:
  ```sh
  cc -O3 -march=native -shared -fPIC -ffp-contract=off -o field/native/libfocuskern.so field/native/focuskern.c
  cc -O3 -march=native -shared -fPIC -ffp-contract=off -o field/native/libboxkern.so field/native/boxkern.c -lm
  ```
  Keep `-ffp-contract=off`. A build with fused multiply-add fails the self-test, and the numpy code runs instead.

Check:

```sh
python -c "from field import native; print(native.check(), native.reason)"
python -c "from field import boxbackend as b; print(b.describe(b.resolve('auto')))"
```

Details: [docs/INSTALL.md section 6a](../INSTALL.md#6a-optional-compiled-focus-kernels-fieldnative).

## C++ sharpness library (sharplib, required)

sharplib is required: it measures the box features of every frame (the `cpp` box backend, the only one) and the Subject-mode measurement of a selected subject (T in the viewer). `af_viewer.py` and `af_field.py` exit at start with these build commands when it is missing or not ABI 4; there is no Python or numpy fallback. `launch.py` builds it for you and stops with the same commands when it cannot. When `../sharplib` is missing, `launch.py` first clones it (`git clone --depth 1`; the remote is `MAGPIE_SHARPLIB_GIT`, default the project's sharplib repository). To do it by hand, clone it next to this repository, so that `<repo>/../sharplib` exists, then build it in Release mode:

```sh
cd ../sharplib
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j
./build/sharp_test
cd <repo>
```

- It needs CMake 3.16 or later, a C++17 compiler and libjpeg-turbo 3. The viewer does not use the library's own JPEG decoder, so `-DSHARP_WITH_TURBOJPEG=OFF` also works.
- sharplib builds on imgcore. The first configure downloads imgcore with CMake FetchContent (a pinned commit) into `build/_deps`, so it needs `git` and a network once. A later configure in the same build folder runs offline when you add `-DFETCHCONTENT_UPDATES_DISCONNECTED=ON` (`launch.py` adds it for you once `build/_deps/imgcore-src` exists). To build against a local imgcore checkout instead, add `-DFETCHCONTENT_SOURCE_DIR_IMGCORE=<imgcore checkout>`; `launch.py` does this by itself for `MAGPIE_IMGCORE` or a folder `imgcore` next to this repository.
- The library picks its SIMD path at run time, so one build runs on any x86-64 CPU.
- If the library is somewhere else, set `MAGPIE_SHARPLIB` to the library file or its build folder. `MAGPIE_SHARPLIB=0` is an error, not "off".
- The library must report ABI 4 (`sharp_abi_version()`); the crxfast library must report ABI 2 (`crxfast_abi_version()`). The Subject-mode measurement also needs the exports `sharp_subject_rgb`, `sharp_measure_mask`, `sharp_mask_debug` and `sharp_mask_ex`.

Check:

```sh
python -c "from field import boxbackend as b; print(b.describe(b.resolve('auto')))"
python -c "from field import subject_cpu as s; print(s.available(), s.library_status())"
```

Details: [docs/INSTALL.md section 6b](../INSTALL.md#6b-c-sharpness-library-libsharp-required).

## Required: CR3 metadata reader and fast decoder (crxfast)

crxfast reads the CR3 maker notes (the `crxfast_read_meta` exports, about 0.1 ms per frame; there is no Python parser) and decodes a window of a CR3's sensor data, with the same pixels as LibRaw, several times faster than rawpy's whole-frame unpack. The viewer and `af_field.py` exit at startup with the build commands when it is missing or lacks the metadata exports; only the library view's *RAW* switch keeps a rawpy fallback. Clone it next to this repository, so that `<repo>/../crxfast` exists (`launch.py` clones it when it is missing; the remote is `MAGPIE_CRXFAST_GIT`), then build it:

```sh
cd ../crxfast
cmake -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j
cd <repo>
```

- It needs CMake 3.16 or later and a C++17 compiler. Like sharplib it fetches imgcore with FetchContent (same switches as above). It opens CR3 files itself and does not need LibRaw (`-DCRXFAST_LIBRAW_REFERENCE=ON` fetches LibRaw 0.22.1 only for the `crxbench` reference tool); `-DFETCHCONTENT_BASE_DIR=<folder>` puts the imgcore download outside the checkout.
- The default build is tuned for the CPU it is built on (`-march=native`) and runs only on that CPU's class: a library built on an AVX-512 machine does not run on a CPU without AVX-512. The library checks the CPU at its first call and returns the error `this crxfast build needs ...; rebuild with CRXFAST_MARCH=x86-64-v3 or native on this machine` instead of crashing; the viewer then reports it at startup.
- `python3 launch.py --portable` builds crxfast with `-DCRXFAST_MARCH=x86-64-v3` (AVX2, BMI2, FMA: Intel Skylake and AMD Zen 1 and later) and field/native without `-march=native`. By hand, pass `-DCRXFAST_MARCH=x86-64-v3`. `-DCRXFAST_MARCH=generic` gives a library that runs on any x86-64 CPU, but slower. When you switch between `--portable` and the default, add `--clean-build`.
- If the library is somewhere else, set `MAGPIE_CANON_CRXFAST` to the library file, its folder or the checkout. `MAGPIE_CANON_CRXFAST=0` is an error.
- crxfast is licensed under the LGPL 2.1 only; its CR3 decoder and open code derive from LibRaw (credited in its `NOTICE.md`).

Check:

```sh
python -c "from field import rawcrop; print(rawcrop.available())"
```

With the library it prints, for example, `(True, 'crxfast 0.3.0 (znver5, 8 threads) from .../crxfast/build/libcrxfast.so')`; without it, the reason (the viewer does not start).

## Optional: the imgcore facade (one library over sharplib and crxfast)

The facade (`libimgcore_facade`, the `facade/` folder of the imgcore checkout) serves the first pass's RAW read and JPEG box read in single calls and keeps a frame's decodes, so a re-rate of the same frame (a new box, a Subject mask) decodes nothing again. Without it the viewer reads through the separate libraries with the same numbers. `launch.py` builds it when an imgcore checkout is next to this repository (`<repo>/../imgcore`) or named by `MAGPIE_IMGCORE`. By hand:

```sh
cmake -S ../imgcore/facade -B ../imgcore/facade/build -DCMAKE_BUILD_TYPE=Release -DIMC_SHARPLIB_DIR=$PWD/../sharplib -DIMC_CRXFAST_DIR=$PWD/../crxfast -DIMC_BUILD_TESTS=OFF
cmake --build ../imgcore/facade/build --config Release
```

- It builds sharplib and crxfast again inside its build folder. At run time the viewer loads its own sharplib and crxfast first, and the facade uses those same libraries: `field/facade.py` checks that, and turns the facade off when they differ.
- `MAGPIE_FACADE` names another build (a library file or a build folder); `0` turns it off. Check: `python -c "from field import facade; print(facade.available(), facade.reason)"`.

## 5. Optional: subject detector

The subject selection (T in the viewer) uses onnxruntime (or ncnn) and a YOLO11 segmentation model to offer candidates and to cut out the subject's mask. Without them T still works with a dragged box. See [DETECTOR.md](DETECTOR.md).

## 6. Check the install

```sh
python tools/check_imports.py
python af_viewer.py -h
python af_field.py -h
```

`tools/check_imports.py` prints `OK: nothing from core/, analysis-scripts/ or tools/` when the runtime imports are clean.
