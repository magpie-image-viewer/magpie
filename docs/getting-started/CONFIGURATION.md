# Configuration

Magpie has no configuration file you need to write. Folders, optional libraries and detector settings come from environment variables and command-line options. Nothing in the code is tied to one machine: every folder has either a default relative to the repository or no default at all, in which case the tool that needs it says which variable to set.

The viewer also keeps a few of its own settings (the list of copy folders, the detector mode, the recently opened folders, the Neural networks switch `neural_networks` and the experimental occluder tile rejection switch `occluder_reject`, the Part Stage switch `part_stage`, the Rating tools switch `rating_tools`, the AutoSubject switch `auto_seed` (default off: only T selects a subject), and the model and backend choices `det_mode`, `det_backend`, `det_model`, `ort_provider` and `ort_threads`, all set in the settings page) in `field/_viewer/config.json`. That file is written by the viewer and is not tracked by git.

`rating_tools` shows or hides the page's tools for rating frames yourself (grade buttons, keys 1 to 7 and Delete, the in-focus mark, the *My ratings* filter section and rating chips). Without the key it is `true` when the ratings file (`--ratings`) already holds a rating and `false` otherwise; a saved `true` or `false` wins. The ratings file and the rating API are not changed by it.

`neural_networks` (default `true`) turns every neural network of the viewer on or off: the YOLO subject detector. The detector never runs in the default pass: it runs only after `t`, to list the candidates on the whole frame and to cut the subject mask of each tracked frame. Off, no model is loaded: `t` takes a dragged box, tracks it with the Template Tracker and measures the box without a mask. It can be switched while the viewer runs. `--detector off`, `MAGPIE_DETECTOR=off` and `MAGPIE_SUBJECT=0` win over it: with any of them the detector stays off whatever the setting says.

**Settings page and environment.** The viewer's Settings page has a dropdown for each of `MAGPIE_DET_MODE`, `MAGPIE_DET_BACKEND`, `MAGPIE_SUBJECT_MODEL` (Detector model), `MAGPIE_ORT_PROVIDERS`, `MAGPIE_ORT_THREADS` and `MAGPIE_TRACK_DET_LONG` (Tracking resolution). A choice is saved in `field/_viewer/config.json`. A variable that is set when the viewer starts wins over the saved choice: its dropdown is disabled and names the variable (`--det-mode` wins over the variable and is saved). `MAGPIE_SUBJECT_MODEL` with several names, or a path, is shown as set by the variable. Only the first model name of the variable counts for the results' version.

**Renamed variables.** Every environment variable now starts with `MAGPIE_`. The old `R52_*` names (from when the project was called r52) are no longer read. If you set one of them in a shell profile or a service file, rename it.

## Setting a variable

Linux and macOS (bash, zsh), for the session or in your shell profile:

```sh
export MAGPIE_DATA=/path/to/magpie-data
```

Windows PowerShell, for the session:

```powershell
$env:MAGPIE_DATA = "D:\magpie-data"
```

Windows, permanently for your user: `setx MAGPIE_DATA D:\magpie-data` (takes effect in new terminals).

## Folders (`field/paths.py`)

| Variable | Meaning | Default |
|---|---|---|
| `MAGPIE_REPO` | The repository root. | The folder above `field/`, found from the code itself. |
| `MAGPIE_RAWS` | Root folder of your CR3 raws. The tools only read it. | None. `launch.py` and `viewer.sh` use it when no folder is given (or `MAGPIE_ROOTS`). Without either, the viewer shows the folders opened last time, or the page asks for one. |
| `MAGPIE_DATA` | Bulk working data: model files, large caches, virtual environments. Keep it outside the repository, on a data drive. | None. |
| `MAGPIE_BATCHES` | Folder of new CR3 batches, for the research tools. Read only. | None. |
| `MAGPIE_SHARPLIB` | The sharplib checkout, its build folder or the library file. Required: `0` is an error (the program stops with the build commands). | `<repo>/../sharplib` |
| `MAGPIE_CANON_CRXFAST` | The crxfast library, which reads the CR3 metadata (maker notes) and decodes the RAW window of the library view's *RAW* switch: the library file, a folder holding it, or the checkout (its `build` and `build/Release` folders are searched). crxfast is required: `0` is an error and the viewer exits at startup with the build commands. `launch.py` builds the checkout when this names one, or the sibling `../crxfast`. | `<repo>/../crxfast/build` |
| `MAGPIE_SHARPLIB_GIT` | `launch.py` only: the git remote it clones sharplib from when `<repo>/../sharplib` is missing. | The project's sharplib repository. |
| `MAGPIE_CRXFAST_GIT` | `launch.py` only: the git remote it clones crxfast from when `<repo>/../crxfast` is missing. A failed clone stops the launcher (exit 13) with the build commands. | The project's crxfast repository. |
| `MAGPIE_IMGCORE` | `launch.py` only: a local imgcore checkout that replaces the FetchContent download in the sharplib and crxfast builds (it passes `-DFETCHCONTENT_SOURCE_DIR_IMGCORE`). A path that is not a folder is a note and imgcore is downloaded. | `<repo>/../imgcore` when that folder exists, else the download. |
| `MAGPIE_SCRATCH` | Scratch folder for temporary output. | The system temp folder. |
| `MAGPIE_VIEWER_OWNER` | Default for the viewer's `--owner` (`user`, `agent` or `agent:<session>`). The registry of running viewers is `<scratch>/magpie-viewers/`. | `user` |
| `MAGPIE_MODELS` | Folder with the detector model files. | `$MAGPIE_DATA/_models` when `MAGPIE_DATA` is set, else `<repo>/models`. |

## Viewer launcher (`launch.py`, and `viewer.sh` on Linux and macOS)

`viewer.sh start` and `viewer.sh fg` run `launch.py`, so both read the same variables.

| Variable | Meaning | Default |
|---|---|---|
| `MAGPIE_PY` | Python interpreter to run the viewer with. | The first virtual environment that exists of `$MAGPIE_DATA/_venv_gpu`, `$MAGPIE_DATA/_venv_det`, `$MAGPIE_DATA/_venv_viewer`, `<repo>/.venv`; without one, `launch.py` creates `$MAGPIE_DATA/_venv_viewer` (or `<repo>/.venv` when `MAGPIE_DATA` is not set). |
| `MAGPIE_ROOTS` | Folders to browse, separated by `:` (`;` on Windows). | `$MAGPIE_RAWS`, else none (the page asks for a folder) |
| `MAGPIE_HOST` | Address to listen on. | `127.0.0.1` (this computer only). `0.0.0.0` or `--lan` serves the whole network; see the LAN warning in the README. |
| `MAGPIE_PORT` | Port. | `8052` |
| `MAGPIE_STATE` | Folder for the viewer's state: caches, ratings, settings, and the `viewer.sh` PID file and log. | `field/_viewer` |
| `MAGPIE_RATINGS_DB` | `0` turns off the SQLite copy of the ratings file (`ratings_user.sqlite`); the CSV is written as always. | on |
| `LAUNCH_PY` | `viewer.sh` only: the Python that runs `launch.py` itself. | `python3` |

Launcher options for unattended use: `--setup-only` (set up and exit, no prompt), `--check-only` (report only, changes nothing), `--non-interactive` (never ask) and `--no-system-install` (never install system tools). Exit codes and the final `MAGPIE-LAUNCHER:` line are in [INSTALL.md section 0](../INSTALL.md#0-quick-start-launchpy).

Options after `--` go to `af_viewer.py` unchanged, for example `./viewer.sh start -- --det-mode exact -j 8` or `python3 launch.py /path/to/cr3s -- --det-mode exact -j 8`.

## External programs

| Variable | Meaning | Default |
|---|---|---|
| `MAGPIE_EXIFTOOL` | The exiftool command or its full path. | `exiftool` |
| `MAGPIE_FFMPEG` | Full path of ffmpeg. `0` turns it off. | `ffmpeg` on `PATH` |

libjpeg-turbo is found through the normal library search: `libturbojpeg.so.0` on Linux, `turbojpeg.dll` on `PATH` on Windows.

## Compiled code and the box backend

| Variable | Meaning | Default |
|---|---|---|
| `MAGPIE_BOX_BACKEND` | `auto` or `cpp`: both use the C++ library, the only box backend. The removed values `python` and `numpy` (here, in `--box-backend` or in a saved setting) print a warning and mean `cpp`. Order of precedence: the `--box-backend` option, this variable, the viewer's saved setting, then `auto`. | `auto` |
| `MAGPIE_NATIVE` | Path of the `focuskern` kernel library, or `0` to use numpy. | Looked up in `field/native/`, `field/native/build/`, `field/native/build/Release/` |
| `MAGPIE_FASTBOX` | Path of the `boxkern` kernel library, or `0`. | Same folders as `MAGPIE_NATIVE` |
| `MAGPIE_SHARPLIB` | See the folder table above. The library is required and must report `sharp_abi_version()` 4. | |
| `MAGPIE_ORF_SOURCE` | Image the analysis measures for an Olympus ORF: `raw` (the RAW developed with rawpy to the full crop size, neutral and deterministic) or `preview` (the 3200 x 2400 JPEG embedded in the file). Without rawpy, `raw` falls back to `preview` and the viewer says so in the activity area tip and the log. | `raw` |
| `MAGPIE_DIFFRACTION` | `0` (or `off`, `no`, `false`) turns the Diffraction Correction off: the readings stay uncorrected and each frame's `diff` column reads `off`. Read when the viewer or `af_field.py` starts. Rows already in the cache keep the values they were analysed with (`CACHE_V`); clear the cache to analyse them again. | on |
| `MAGPIE_LEVEL` | Unset (default): Level v3 with all its parts on (Level Posterior in `docs/viewer/ALGORITHMS.md`). `off`: the old `merged27` level, a debug fallback only. Any other value is an error. Read when the process starts. The value is part of the model version, so cached scores of the two never mix. In both modes the burst rank is the order of the shown score S. |
| `MAGPIE_LEVEL_PARTS` | With Level v3: a comma list of the parts that run, from `split,content,ew,smear,unmeas,diffr,rd` (default all seven since `merged38`; leave `rd` out to keep RAW Detail out of the level, where it is read on plain targets only). |
| `MAGPIE_ORF_CACHE` | Folder for the developed ORF images (JPEG, quality 93). The viewer sets it to `<state-dir>/orf`; `af_field.py` keeps them in memory unless it is set. | |
| `MAGPIE_CANON_CRXFAST` | See the folder table above. The library must report `crxfast_abi_version()` 2. | |
| `MAGPIE_GATE_CALIB` | Retired (2026-10-11, `GATE_V` `g8`): the noise gate and its Noise Anchor calibration are gone, so the variable and an old `gate_calib.json` are ignored. | – |
| `MAGPIE_TASK_TIMEOUT` | Seconds one frame may take in an analysis worker before the worker is ended and the frame becomes an error row ("timed out reading the file"; it is tried again the next time the folder is opened). It catches a read that never returns (stalled storage, a pipe named like a frame). A frame that crashes its worker is also an error row ("the decoder crashed on this file"); the other frames are scored either way. | `90` |
| `MAGPIE_TEST_CRASH_ON`, `MAGPIE_TEST_HANG_ON` | Test hooks of `tools/check_bad_files.py`, never set in normal use: the analysis worker ends itself with SIGSEGV (crash) or sleeps for ever (hang) on the frame with this file name (`crash_me.CR3`, `hang_me.CR3` in the check). | unset |
| `MAGPIE_CANON_RAW_THREADS` | crxfast threads per RAW window decode in each analysis worker (the merged model's RAW features, `field/rawgate.py`). The worker pool already fills the cores, so more than 1 rarely helps. | `1` |

## Subject detector

See [DETECTOR.md](DETECTOR.md) for the setup.

| Variable | Meaning | Default |
|---|---|---|
| `MAGPIE_DEFOCUS_CUE` | `1` or `on`: the Crawl Tracker's region finder runs with the Defocus Cue (proposed; unset: colour alone). | off |
| `MAGPIE_CRAWL_DFX` | `1` or `on`: the Crawl Tracker also uses the Defocus Cue in its crawls (only while `MAGPIE_DEFOCUS_CUE` is on). Measured worse on the test bursts, so off by default. | off |
| `MAGPIE_DETECTOR` | `on` or `off`, the same as the `--detector` option. | `on` |
| `MAGPIE_SUBJECT` | `0` turns the detector off. | |

`--detector off`, `MAGPIE_DETECTOR=off` and `MAGPIE_SUBJECT=0` override the viewer's *Neural networks* setting (`neural_networks` in `config.json`); `--detector on` does not switch the setting on.
| `MAGPIE_DET_MODE` | `fast` or `exact`. Overrides the viewer's saved setting (the *Detector mode* dropdown is then disabled). Scripts that use `field/subject.py` outside the viewer run `exact` unless it is `fast`. | `fast` (viewer) |
| `MAGPIE_DET_BACKEND` | `auto`, `ncnn` or `ort` (onnxruntime). | `auto`: ncnn on a Vulkan GPU when the ncnn package, a GPU and the ncnn model files are there, else onnxruntime |
| `MAGPIE_DET_SHARE` | `0` gives every worker its own detector session instead of one shared session. | `1` |
| `MAGPIE_DET_SESSIONS` | `1` keeps one detector session. With the default `2`, a burst track opens a second ncnn GPU session in its own child process for the measuring threads, so their model calls run in parallel with the tracker's (about 450 MiB more GPU memory). Used only with the shared Vulkan session; CPU backends always run one. | `2` |
| `MAGPIE_TRACK_POOL` | `0` measures the frames of a burst track on threads in the viewer process. By default each frame's CPU measurement (box measurement, Subject-mode features, Subject Score, Subject Fusion) runs as a job in the analysis worker pool, up to 8 frames at a time, while the detector calls stay in the viewer; a pool failure falls back to the threads. The results are the same either way. | `1` |
| `MAGPIE_DET_WARM` | `0` turns the detector warm-up off. By default the viewer opens the detector in the background once a folder's analysis is done (the ncnn child process, the model, one throwaway inference), so the first subject selection does not wait for it; the cost is the detector's memory (about 450 MiB of GPU memory with ncnn) and its process while the viewer is idle. | `1` |
| `MAGPIE_SUBJECT_MODEL` | ONNX model file names or paths, comma-separated; the first that exists is used. | `yolo11m-seg.onnx`, `yolo11m_dyn640.onnx`, `yolo11m.onnx` in `MAGPIE_MODELS` |
| `MAGPIE_SUBJECT_MODEL1` | A different model for the first (whole-frame) pass. | the same model |
| `MAGPIE_SUBJECT_CLASSES` | COCO class ids or names to look for, comma-separated. `bird` gives a bird-only detector. | people, vehicles and animals (COCO ids 0 to 8 and 14 to 23) |
| `MAGPIE_DET_LONG` | Long side of the first-pass input, in pixels. | `640` |
| `MAGPIE_TRACK_DET_LONG` | Long side of the detector input of the Detector Tracker's searches (the region around the subject on every frame, the whole-frame search after a loss, Seed Merge), in pixels: a multiple of 32 from 320 to 4096; anything else counts as unset. Not the masks (`MAGPIE_REFINE_LONG`) and not the T candidates. A value other than `MAGPIE_DET_LONG` adds `+d<px>` to the track's version and keys, so tracks made at two sizes never mix. The YOLO11 ONNX models take any input size (dynamic height and width); a model with a fixed input caps it at that size. Settings: *Tracking resolution*. | `MAGPIE_DET_LONG` (640) |
| `MAGPIE_REFINE_LONG` | Long side of the refine-pass input, in pixels. | `640` |
| `MAGPIE_ORT_PROVIDERS` | onnxruntime execution providers, comma-separated, in order of preference. | CUDA, ROCm, MIGraphX, DirectML, OpenVINO, WebGPU, then CPU, whichever are installed |
| `MAGPIE_ORT_THREADS` | Threads per onnxruntime session. Idle threads do not spin. | one per usable CPU, at most 8 (`af_field.py`: 1 per worker) |
| `MAGPIE_NCNN_MODEL` | Path of the `.ncnn.param` file; the `.bin` file must be next to it. | the ONNX model's name with `.ncnn.param` / `.ncnn.bin`, in the same folder |
| `MAGPIE_NCNN_GPU` | Vulkan device index for ncnn. | ncnn's default device |
| `MAGPIE_NCNN_THREADS` | CPU threads per ncnn session. | `1` |
| `MAGPIE_NCNN_FP16` | `1` runs ncnn in fp16, `0` in fp32; either wins over the detector mode. Unset: fp16 in `fast` mode, fp32 in `exact` mode. | unset |

`MAGPIE_DET_SERVER` and `MAGPIE_DET_AUTHKEY` are set by the program itself for its worker processes. Do not set them.

## Pan Diff overlay

The Pan Diff overlay (key N) is experimental and off by default: switch it on in the viewer's Settings, *Experimental*, *Pan Diff overlay*. The variables below act only once it is on. See [USER-GUIDE.md](../viewer/USER-GUIDE.md#the-motion-overlay).

| Variable | Meaning | Default |
|---|---|---|
| `MAGPIE_MOTION_ANCHOR` | `0` turns the Detector Anchor of the Pan Diff overlay off: the target is the library's own track. User Anchors still apply. | `1` |
| `MAGPIE_MOTION_WBSEED` | `0` turns the Motion Seed of the Pan Diff overlay off: a burst with no selection, subject seed, user anchor or detector chain gets the library's automatic seed (the largest blob of the first frames) instead of the blob that moves most against the background over the whole burst. | `1` |
| `MAGPIE_MOTION_ANCHOR_SIZE` | `1`: boxes carried by Pan Diff motion take the size of the chain's detector boxes. | `0` |

## RAW features

| Variable | Meaning | Default |
|---|---|---|
| `MAGPIE_WRONGPART` | `1` (also `on`, `true`, `yes`) turns the automatic *wrong part sharp* level back on (the Outline Blur rule and the Subject Veto's demotion; the AF+Subject case `offsub`). Off by default since 2026-10-10: a box keeps the level of its p and the page hides the level. The switch sets `focus_abs.MODEL_V` to `fa4g` (on) or `fa4h` (off); no cache key changes, the levels are recomputed from the stored features at every folder build. Not in the Settings page. | off |
| `MAGPIE_PAIR_SET` | A JSON set file for the Pair Rating page's burst list: `near_miss.bursts` (or `bursts`), each `{id, folder, frames: [{path, es_rel}]}` with paths relative to `MAGPIE_RAWS`. Default: `analysis-scripts/testsets/noise_bands.json` in the repository. The file is read as data, and its bursts bypass the root check. | the repository's set |
| `MAGPIE_PAIR_LOCAL` | A folder written by `analysis-scripts/pairs_export_local.py` (`index.json` and one `burst.npz` per burst) for the Pair Rating page: its bursts are listed and rated from the stored pictures, with no CR3 read, so the RAW drive can stay unmounted. The default set is not probed while it is set. |
| `MAGPIE_BORDER_TAPER` | `on` turns on the Border Taper *(proposed, experimental)*: Box Edges and RAW Edge Width lean to the box centre (`field/bordertaper.py`). Unvalidated on moving subjects; it failed the eye check when on. Needs a sharplib with `sharp_measure_tiles_tp`; adds `+tp` to `GATE_V` and `af_field.CACHE_V`, and reads RAW Edge Width through the slower numpy reference. | off |
| `MAGPIE_RAW_BOX_SHRINK` | The strength `k` of the RAW Box shrink (Box Shrink: the RAW Box grey from the full decode with the finest wavelet level shrunk by the noise model). Unset is `1`, the shipped value the Fusion Score (`merged11`) is fitted on. `0` is the pruned decode and another positive number another strength: study use only. Any value other than `1` adds `+k<k>` to `GATE_V` (`field/rawgate.py`) and `af_field.CACHE_V`, so every cache key changes and the folder is analysed again; the scores then read through constants fitted on another grey. It needs a crxfast build with `crxfast_shrink_hf`; without it a frame gets no RAW reading (J5) and the reason says to rebuild crxfast. | `1` |
| `MAGPIE_BL` | `0` turns Burst Octaves off (read at call time): the reading and its columns are off, the pass stores no features, and the burst term is not added. Unset it is on. | on |
| `MAGPIE_SUBMEASURE` | `0` turns off the C++ Subject Measure kernels of sharplib (`field/submeasure.py`): the subject measurement runs in numpy with the same numbers, slower. Unset it is on when the library has the exports. | on |
| `MAGPIE_RGD` | `0` turns Burst Registration off (read at call time): no registration pass, no Registered Green Detail term, the Fusion Score alone. Unset it is on; a sharplib build without `sharp_raw_mosaic_green_detail` or `sharp_match_part` switches it off for the run and the log says why. `af_field.py --no-rgd` does the same for one run. | on |
| `MAGPIE_TRACE` | A file path. Every session-log record is also appended there (outside the state folder), every HTTP request is logged with its duration, and the loader's phases and image timings are traced (`tr_*` records: folder open, first-pass rows, burst build, thumbnail and preview fetches, select-to-paint latency, long tasks). For load-time analysis; display and diagnostics only, no stored value changes. | off |

## Command-line options

The main options of `af_viewer.py` are in the [README](../../README.md#viewer-options) and in `python af_viewer.py -h`. For `af_field.py`, run `python af_field.py -h`.
