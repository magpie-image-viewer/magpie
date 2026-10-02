# Install on Windows

Magpie is written to run on Windows as well as Linux, with the same code paths. The Windows steps below follow the Linux ones, but they have not been tested on Windows yet. Please report what does not work (see [CONTRIBUTING.md](../../CONTRIBUTING.md)).

`viewer.sh` is a bash script for Linux and macOS. On Windows, run `py -3.14 launch.py D:\path\to\cr3s`, which does the whole setup unattended (it finds Python, recreates a moved virtual environment, and installs cmake or a compiler with winget when it can) and starts the viewer in the foreground, or run `af_viewer.py` directly.

The commands are for PowerShell, run from the repository root. `C:\path\to\magpie` stands for your clone.

## 1. Programs

| Program | Where to get it | Notes |
|---|---|---|
| Python 3.14 (64-bit) | python.org installer, or `winget install Python.Python.3.14` | Use the `py` launcher below. |
| libjpeg-turbo 3 (64-bit) | the libjpeg-turbo release page (`libjpeg-turbo-*-vc-x64.exe`) | Put the folder that holds `turbojpeg.dll` (for example `C:\libjpeg-turbo64\bin`) on `PATH`. Effectively required. |
| exiftool | exiftool.org, Windows executable | Rename `exiftool(-k).exe` to `exiftool.exe` and put it on `PATH`, or set `MAGPIE_EXIFTOOL` to its full path. Recommended for the viewer; required by the research tools. |
| ffmpeg | optional | On `PATH`, or set `MAGPIE_FFMPEG`. HDR PQ (HEVC) previews only. |
| Visual Studio 2022 (or 2019 16.10+) with the C++ workload, CMake | required for sharplib, optional for the compiled kernels | sharplib (libsharp) is required; the kernels are optional. |

## 2. Python environment

```powershell
cd C:\path\to\magpie
py -3.14 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-viewer.txt
python -c "from field import tjdec; print(tjdec.available)"
```

The last command must print `True`. If it prints `False`, `turbojpeg.dll` is not on `PATH`, or it is a 32-bit build.

## 3. Run the viewer

```powershell
python af_viewer.py D:\photos\cr3 --host 127.0.0.1 --detector off
```

Open the URL it prints. Ctrl-C stops it. Pass several folders to browse several roots. Without a folder, the viewer shows the folders you opened last time, or asks you to choose one; *Open folder…* in the page shows the Windows folder dialog.

Set environment variables for the session like this:

```powershell
$env:MAGPIE_DATA = "D:\magpie-data"
$env:MAGPIE_MODELS = "D:\magpie-data\_models"
```

See [CONFIGURATION.md](CONFIGURATION.md) for the list.

## 4. Optional: compiled kernels

From an "x64 Native Tools Command Prompt for VS", in the repository root:

```bat
cmake -S field/native -B field/native/build
cmake --build field/native/build --config Release
```

Or without CMake:

```bat
cl /O2 /fp:precise /LD field\native\focuskern.c /Fe:field\native\focuskern.dll
cl /O2 /fp:precise /LD field\native\boxkern.c /Fe:field\native\boxkern.dll
```

Keep `/fp:precise`: it stops the compiler from fusing a multiply and an add, which keeps the results identical to numpy. The DLLs must be 64-bit for a 64-bit Python. The loader looks in `field\native\`, `field\native\build\` and `field\native\build\Release\`.

## 5. sharplib (required)

Clone sharplib next to this repository (`..\sharplib`), then:

```bat
cd ..\sharplib
cmake -S . -B build -DTURBOJPEG_ROOT=C:\libjpeg-turbo64
cmake --build build --config Release
```

- Copy `turbojpeg.dll` next to `build\Release\sharp.dll`. Python does not search `PATH` for the dependencies of a DLL it loads. Or build with `-DSHARP_WITH_TURBOJPEG=OFF`; the viewer does not need the library's JPEG decoder.
- The viewer finds `sharp.dll` (or `libsharp.dll`) in `..\sharplib\build\` or `..\sharplib\build\Release\`. Set `MAGPIE_SHARPLIB` to the DLL or its folder if it is elsewhere.

Check, from the Magpie repository root:

```powershell
python -c "from field import boxbackend as b; print(b.describe(b.resolve('auto')))"
python -c "from field import subject_cpu as s; print(s.available(), s.library_status())"
```

## 6. Optional: subject detector

```powershell
python -m pip install onnxruntime-directml
```

`onnxruntime-directml` runs on any DirectX 12 GPU (AMD, Intel, NVIDIA); plain `onnxruntime` runs on the CPU. Install only one onnxruntime package. The model files and the rest of the setup are in [DETECTOR.md](DETECTOR.md).

## Notes

- Paths in the viewer and in the ratings file are the paths as Windows reports them. A ratings file made on Linux does not match frames opened from a Windows path, and the other way round.
- Keep bulk output (`af_field.py --out`, caches of large shoots) on a data drive, outside the repository.
