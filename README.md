<p align="center"><img src="docs/banner.png" alt="Magpie Image Viewer" width="800"></p>

# Magpie Image Viewer

Focus rating and AF research for camera raw files.

Magpie rates the focus and sharpness of Canon EOS R5 Mark II CR3 bursts, for any subject. It has three parts:

- **A browser viewer** (`af_viewer.py`). It shows every CR3 with the camera's AF boxes drawn on it, a focus level for each frame, bursts, your ratings and culling.
- **A field tool** (`af_field.py`). It analyses folders of bursts on the command line and writes per-frame and per-burst tables and plots.
- **AF research tools** (`core/`, `analysis-scripts/`). They measure Servo AF behaviour on on-screen test targets and on field shoots.

Raw files are only ever read. Nothing in this repository writes, renames or moves a CR3.

![Viewer mode: a frame with the AF box, the focus level and the AF panel](docs/viewer/img/viewer-mode.png)

## Features

- **AF overlay.** The camera's AF area, AF points and subject boxes, read from the maker notes, drawn on the embedded full-size JPEG.
- **Focus levels.** Each frame gets a level (*sharp*, *likely*, *unsure*, *no edge*, *lost*, *no data*) from a no-reference, noise-robust focus measurement. It needs no reference image and works for any subject. See [docs/viewer/FOCUS-MODEL.md](docs/viewer/FOCUS-MODEL.md).
- **Three rating modes and on-demand subject selection.** The *AF box* mode rates the subject inside the camera's AF box. The *Subject* mode rates the whole subject, wherever the box is. The *Auto* mode (the default) uses the subject on every frame that has a Subject reading and the AF box on the others. In Subject mode the subject is the one you select with key T (the detector lists candidates, or you drag a box): the viewer tracks it through the burst, cuts its mask on every frame and applies the result to the burst at once. The neural network never runs in the default pass. Key M cycles the modes and Shift+T undoes a selection. Every thumbnail in the grid and the filmstrip carries a level-coloured circle with a person (Subject) or AF-surround (AF box) glyph, grey with a clock or a crossed box when it has no level yet or no target. A round light next to the help button shows green when idle and yellow while something loads.
- **Bursts.** Frames are grouped into bursts, and the best frame of each burst is marked with a star.
- **Your own ratings.** Rate frames with keys 1 to 7 on a blur-size scale. The ratings go to a local CSV file (see [Ratings stay local](#ratings-stay-local)).
- **Blind rating.** Hide the scores while you rate, so the model does not influence you.
- **Blur-scale panel** (key R). It shows what each grade looks like and which focus miss it means.
- **Library view.** It shows what the sharpness library measured: tiles, masks and the subject outline.
- **EXIF readout** (key E).
- **Culling** (FastStone-style). C opens a list of the folders you copied into last, where you can also create a new folder anywhere; C C within half a second copies the frame straight into the last used folder.
- **Fast analysis.** Analysis runs in worker processes, with the C++ sharpness library ([sharplib](#relation-to-sharplib), required) and optional compiled C kernels.

| Browse grid | Library view |
|---|---|
| ![Browse grid with focus levels on the thumbnails](docs/viewer/img/browse-grid.png) | ![Library view with the measured tiles](docs/viewer/img/library-view.png) |
| **Blur-scale panel** | **EXIF readout** |
| ![Blur-scale panel with the grade swatches](docs/viewer/img/blur-scale.png) | ![EXIF readout of a frame](docs/viewer/img/viewer-exif-readout.png) |

## Requirements

| What | Needed for | Notes |
|---|---|---|
| Python 3.14 | everything | Tested with 3.14.7. Older versions are not tested. |
| numpy, Pillow, pandas, matplotlib | everything | `requirements-research.txt`; `requirements-viewer.txt` includes it. |
| libjpeg-turbo 3 (TurboJPEG) | viewer, `af_field.py` | Loaded through ctypes: `libturbojpeg.so.0` on Linux, `turbojpeg.dll` on `PATH` on Windows. Without it the per-frame analysis fails. |
| exiftool 13.x | research tools; recommended for the viewer | The viewer reads the maker notes itself and falls back to a partial mode without exiftool. |
| ffmpeg | optional | Previews of HDR PQ (HEVC) CR3 files in the viewer; required by `core/evf_analyze.py`. |
| onnxruntime or ncnn, YOLO11 model files | optional | The subject candidates and masks after key T. See [docs/getting-started/DETECTOR.md](docs/getting-started/DETECTOR.md). |
| C compiler, CMake | optional | The compiled kernels in `field/native/`. |
| sharplib (`libsharp`) | required | Measures the box features of every frame, and is the CPU subject finder. `launch.py` builds it. |

No GPU is needed. scipy and scikit-learn are not used.

## Install

Short version for Linux. First install exiftool and libjpeg-turbo from your distribution (Arch: `perl-image-exiftool libjpeg-turbo`; Debian and Ubuntu: `libimage-exiftool-perl libturbojpeg0`). Then:

```sh
git clone <this repository> magpie
cd magpie
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-viewer.txt
python -c "from field import tjdec; print(tjdec.available)"    # must print True
```

- Linux, with the optional parts: [docs/getting-started/INSTALL.md](docs/getting-started/INSTALL.md).
- Windows: [docs/getting-started/WINDOWS.md](docs/getting-started/WINDOWS.md).
- Environment variables and data folders: [docs/getting-started/CONFIGURATION.md](docs/getting-started/CONFIGURATION.md).
- The optional subject detector: [docs/getting-started/DETECTOR.md](docs/getting-started/DETECTOR.md).
- Full reference, troubleshooting and the research toolchain: [docs/INSTALL.md](docs/INSTALL.md).

## Quick start

Set up everything and browse a folder of CR3 files, on this computer only:

```sh
python3 launch.py /path/to/cr3s
```

`launch.py` creates a virtual environment and installs the packages when none exists, builds the compiled parts, checks the subject detector (used only after key T), prints which backends the viewer will use, and starts the viewer in its best mode. Open the URL it prints (`http://127.0.0.1:8052/` with the default port). Without a folder, the viewer shows the folders you opened last time, or asks you to choose one: the *Open folder…* button above the folder tree picks a folder with the file manager. Run the same command next time: finished steps are skipped. `python3 launch.py --check-only` runs the setup without starting the viewer, `--lan` serves the whole local network, and `--no-detector` skips the optional detector (the levels are then box-only). On Windows use `py -3.14 launch.py D:\path\to\cr3s`.

On Linux and macOS, `viewer.sh` runs the same setup and keeps the viewer in the background, with a log and a PID file:

```sh
export MAGPIE_RAWS=/path/to/cr3s          # optional; or pass the folders: ./viewer.sh start /path/a /path/b
./viewer.sh start
./viewer.sh status
./viewer.sh log
./viewer.sh stop
```

Options after `--` go to `af_viewer.py`, for example `./viewer.sh start -- --detector off`.

Without the launcher, with the packages already installed: `python af_viewer.py /path/to/cr3s --host 127.0.0.1 --detector off`.

Analyse a folder of bursts on the command line:

```sh
python af_field.py /path/to/cr3s --out "$MAGPIE_DATA/field/shoot1"
```

It writes `frames.csv`, `bursts.csv`, `summary.txt` and plots under the `--out` prefix, and caches per-file results in `cache.json` there. Keep bulk output outside the repository.

> **LAN access.** When you pass folders, `af_viewer.py` binds to `0.0.0.0` by default; without folders it binds to `127.0.0.1`, and you choose folders in the page. `launch.py` and `viewer.sh` always default to `127.0.0.1`. On `0.0.0.0`, anyone on the local network can read every CR3 and JPG under the browsed folders. The server is read-only but has no access control. Use `--host 127.0.0.1` unless you want LAN access. See [USER-GUIDE: LAN access](docs/viewer/USER-GUIDE.md#lan-access).

### Viewer options

| Option | Default | Meaning |
|---|---|---|
| `ROOT ...` | recent folders | Folders to browse (read only). Without any, the viewer browses the last 4 folders opened with *Open folder…*; when there are none, the page asks you to choose one. |
| `--host` | `0.0.0.0` with `ROOT`, else `127.0.0.1` | Bind address. `127.0.0.1` keeps it local. |
| `--port` | `8052` | TCP port. |
| `--ratings` | `field/_viewer/ratings_user.csv` | CSV file your ratings are appended to. |
| `-j` | CPU count minus 2 | Analysis worker processes. |
| `--det-mode` | `fast` | Detector mode for the run after key T: `fast` or `exact`. Saved. |
| `--detector` | `on` | `off`: no detector; key T then tracks a dragged box with the Template Tracker, box only. |
| `--box-backend` | `auto` | `auto` or `cpp` (the same). `python` and `numpy` are removed: they give a warning and `cpp`. |
| `--state-dir` | `field/_viewer` | Folder for the cache, journal, config and cull log. |

`af_field.py` takes the same `--box-backend` and `--detector` options, and `--no-rgd` (skip Burst Registration, the Registered Green Detail term of the Fusion Score; `MAGPIE_RGD=0` also does). Every script prints its options with `-h`.

## Configuration

Nothing is tied to one machine. Data folders come from environment variables, which `field/paths.py` resolves.

| Variable | Meaning | Default |
|---|---|---|
| `MAGPIE_RAWS` | root folder of your CR3 raws (read only) | none |
| `MAGPIE_DATA` | bulk working data: caches, model files, virtual environments | none |
| `MAGPIE_BATCHES` | folder of new CR3 batches (read only) | none |
| `MAGPIE_MODELS` | detector model folder | `$MAGPIE_DATA/_models`, else `<repo>/models` |
| `MAGPIE_SHARPLIB` | sharplib checkout, library file or build folder; `0` is an error (the library is required) | `../sharplib` next to this repository |
| `MAGPIE_CANON_CRXFAST` | crxfast checkout, library file or build folder (required: CR3 metadata reader and fast decoder of the *RAW* switch); `0` is an error | `../crxfast/build` next to this repository |
| `MAGPIE_SCRATCH` | scratch folder for temporary output | the system temp folder |
| `MAGPIE_REPO` | repository root | found from `field/paths.py` |
| `MAGPIE_ROOTS` | `launch.py`, `viewer.sh`: folders to browse, separated by `:` (`;` on Windows) | `$MAGPIE_RAWS`, else none (the page asks for a folder) |
| `MAGPIE_PY` | `launch.py`, `viewer.sh`: Python to run | a venv under `$MAGPIE_DATA`, else `<repo>/.venv` (created when missing) |
| `MAGPIE_HOST`, `MAGPIE_PORT`, `MAGPIE_STATE` | `launch.py`, `viewer.sh`: bind address, port, state folder | `127.0.0.1`, `8052`, `field/_viewer` |
| `MAGPIE_BOX_BACKEND` | `auto` or `cpp`, when `--box-backend` is not given | the saved setting, else `auto` |
| `MAGPIE_DETECTOR` | `on` or `off` when `--detector` is not given | `on` |
| `MAGPIE_EXIFTOOL`, `MAGPIE_FFMPEG` | exiftool or ffmpeg to run (`MAGPIE_FFMPEG=0` turns HEVC decoding off) | found on `PATH` |

The full list, including the detector and kernel variables, is in [docs/getting-started/CONFIGURATION.md](docs/getting-started/CONFIGURATION.md).

## Rating modes and ratings

- **Rating modes** (key M): *AF box* rates the subject inside the camera's AF box. *Subject* rates the whole subject. *Auto* uses the subject where a frame has a Subject reading, else the AF box. See [USER-GUIDE: Rating mode and subject source](docs/viewer/USER-GUIDE.md#rating-mode-and-subject-source) and [FOCUS-MODEL: Subject mode](docs/viewer/FOCUS-MODEL.md#subject-mode-and-subject-sources).
- **Subject selection** (key T): with the detector, T lists the candidates in the frame; without it, drag a box and the Template Tracker follows it (box only, no mask). The selected subject replaces the AF zone in the levels and the Library View. Shift+T undoes it.
- **Rating scale v2:** keys 1 to 3 set a grade by the blur size at 100 %: Sharp (at most 1.5 px), Slight (1.5 to 3 px), Soft (more than 3 px). Keys 5 to 7 toggle the tags Motion, Wrong part in focus and No subject. Delete clears the rating. See [USER-GUIDE: Rating frames](docs/viewer/USER-GUIDE.md#rating-frames).
- **Hidden scores** for blind rating: [USER-GUIDE: Hidden scores](docs/viewer/USER-GUIDE.md#hidden-scores-blind-rating).
- **Culling** (C, C C): [USER-GUIDE: Culling](docs/viewer/USER-GUIDE.md#culling-c-and-c-c).
- **All keys:** [docs/viewer/KEYS.md](docs/viewer/KEYS.md).

### Ratings stay local

Your ratings go to `field/_viewer/ratings_user.csv`, or to the file given with `--ratings`. The viewer creates the file when you rate your first frame. The file is append-only: the last row for a frame wins. The whole `field/_viewer/` folder (ratings, cache, journal, config, cull log) is ignored by git, so your ratings do not enter the repository. Do not commit them: they hold your local file paths.

Your own ratings are the only human ground truth in this project. The "blind raters" in the research documents are Claude agents; their ratings are agent ratings, not human ratings.

## Repository layout

| Path | What it holds |
|---|---|
| `af_viewer.py` | Browser viewer server (entry point). The page is in `viewer/`. |
| `af_field.py` | Field-shoot analysis CLI (entry point). The viewer also uses it for per-frame analysis. |
| `field/` | Runtime package of the viewer and `af_field.py`: CR3 reading, JPEG decoding, per-frame analysis, box backends, the subject detector, bursts, the rating scale, reports, and `paths.py`. |
| `field/native/` | Optional C kernels (`focuskern.c`, `boxkern.c`) and their CMake build. |
| `viewer/` | Viewer page (`index.html`) and the anchor-rating page (`anchor.html`). |
| `launch.py` | Sets up the backends and starts the viewer in its best mode (Linux, macOS, Windows). |
| `viewer.sh` | Starts, stops and checks the viewer in the background through `launch.py` (Linux, macOS). |
| `tools/` | Setup and check scripts, not imported at runtime: `check_imports.py`, `det_export_ncnn.py`. |
| `core/` | Standalone screen-test research toolchain: `af_bird.py` (CR3 decoding and screen ground truth), `af_sim2.py`, `af_compare.py`, the settings tests and `evf_analyze.py`. It imports nothing from `field/` or the viewer. |
| `test-pages/` | Pages the camera shoots on a monitor for the screen tests. |
| `analysis-scripts/` | Research, testing and reproducer scripts, kept as a record. `analysis-scripts/fieldlib/` holds modules the other scripts import. |
| `parked/` | Investigations put aside for later, each folder with its own README; nothing else imports them. `parked/camera-blur/`: the R5 II's in-camera blur detection. |
| `docs/` | User documentation: install, configuration, the viewer, CR3 compatibility and the research toolchain. |
| `notes/` | Working notes: research reports and validations, handoffs, design plans. Kept as a record; see `notes/README.md`. |
| `.claude/` | Claude Code agents and a skill for this repository. |

Run the scripts as files from the repository root (`python af_viewer.py ...`, `python core/af_bird.py ...`); no `PYTHONPATH` is needed.

The runtime (`af_viewer.py`, `af_field.py`, `field/`, `viewer/`) must not import `core/`, `analysis-scripts/`, `parked/` or `tools/`. `python tools/check_imports.py` checks this.

## Documentation

- [docs/viewer/README.md](docs/viewer/README.md): the viewer documentation index.
- [docs/viewer/USER-GUIDE.md](docs/viewer/USER-GUIDE.md): how to use the viewer.
- [docs/viewer/KEYS.md](docs/viewer/KEYS.md): keyboard reference.
- [docs/viewer/FOCUS-MODEL.md](docs/viewer/FOCUS-MODEL.md): how the focus levels are computed, and how well they agree with ratings.
- [docs/viewer/ARCHITECTURE.md](docs/viewer/ARCHITECTURE.md) and [docs/viewer/DEVELOPMENT.md](docs/viewer/DEVELOPMENT.md): internals and development.
- [docs/CR3-COMPATIBILITY.md](docs/CR3-COMPATIBILITY.md): CR3 files from other Canon bodies.
- [docs/research/README.md](docs/research/README.md): the AF research (method, results, data, tools, runbook).
- [notes/README.md](notes/README.md): working notes (research reports, validations, handoffs), kept as a record.

## Using it with Claude Code

[CLAUDE.md](CLAUDE.md) gives coding agents the layout, the commands and the rules of this repository. `.claude/agents/` holds two agents for the AF research: `af-analyst` analyses a batch of screen-test CR3s, and `af-validator` reviews an analysis adversarially. `.claude/skills/r5ii-cr3-analysis/` is a skill with the CR3 analysis workflow. They are optional; nothing else needs them.

## Relation to sharplib

sharplib is the companion C++17 library, with a C ABI and a Python ctypes binding. It provides the box features of every frame and the CPU region finder. It is required: without it (or with another library version) `af_viewer.py` and `af_field.py` stop at start and print the build commands. Clone it next to this repository, so that `../sharplib` exists, and build it in Release mode, or run `launch.py`, which builds it. Or point `MAGPIE_SHARPLIB` at the library file or its build folder. See [docs/getting-started/INSTALL.md](docs/getting-started/INSTALL.md#c-sharpness-library-sharplib-required).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Magpie is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version. See [LICENSE](LICENSE).

Copyright (C) 2026 Yaraslau Furman

SPDX-License-Identifier: GPL-3.0-or-later

The optional export tool `tools/det_export_ncnn.py` imports Ultralytics (AGPL-3.0). The YOLO11 model weights are under AGPL-3.0 or an Ultralytics enterprise license. Neither is part of this repository. See [NOTICE](NOTICE) for the dependency licenses.

## Credits

Magpie builds on the work of others: ExifTool by Phil Harvey (maker-note tag tables), libjpeg-turbo, NumPy, Pillow, pandas, Matplotlib, ONNX Runtime, ncnn, Ultralytics YOLO11, the COCO dataset class list, and Laurent Clévy's CR3 format documentation. The full list, with licenses, is in [CREDITS.md](CREDITS.md).
