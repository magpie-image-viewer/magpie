# Configuration

r52 has no configuration file you need to write. Folders, optional libraries and detector settings come from environment variables and command-line options. Nothing in the code is tied to one machine: every folder has either a default relative to the repository or no default at all, in which case the tool that needs it says which variable to set.

The viewer also keeps a few of its own settings (the list of copy folders, the detector mode, the box backend, the recently opened folders, the Neural networks switch `neural_networks`, the experimental subject-parts switch `parts_experimental` and the experimental occluder tile rejection switch `occluder_reject`, the Defocus Cue switch `defocus_cue`, the Rating tools switch `rating_tools`, and the model and backend choices `det_mode`, `det_backend`, `det_model`, `ort_provider`, `ort_threads`, `box_backend`, `parts_person`, `parts_animal` and `nano_variant`, all set in the settings page) in `field/_viewer/config.json`. That file is written by the viewer and is not tracked by git.

`rating_tools` shows or hides the page's tools for rating frames yourself (grade buttons, keys 1 to 7 and Delete, the in-focus mark, the *My ratings* filters and rating chips). Without the key it is `true` when the ratings file (`--ratings`) already holds a rating and `false` otherwise; a saved `true` or `false` wins. The ratings file and the rating API are not changed by it.

`neural_networks` (default `true`) turns every neural network of the viewer on or off: the YOLO subject detector (the YOLO and Hybrid subject sources, and the subject features of the YOLO AF-box band) and the pose models of the subject-parts stage. Off, no model is loaded, the YOLO and Hybrid sources and the parts show as unavailable, and their stored results stay in the journal but are hidden from the bands, the views and the rating snapshots; the Camera source and the box-only bands run on the CPU. It can be switched while the viewer runs. `--detector off`, `R52_DETECTOR=off` and `R52_SUBJECT=0` win over it: with any of them the detector stays off whatever the setting says.

**Settings page and environment.** The viewer's Settings page has a dropdown for each of `R52_DET_MODE`, `R52_DET_BACKEND`, `R52_SUBJECT_MODEL` (Detector model), `R52_ORT_PROVIDERS`, `R52_ORT_THREADS`, `R52_BOX_BACKEND`, `R52_PARTS_PERSON_MODEL`, `R52_PARTS_ANIMAL_MODEL` and `R52_NANO_BACKBONE` / `R52_NANO_HEAD` (NanoTrack model). A choice is saved in `field/_viewer/config.json`. A variable that is set when the viewer starts wins over the saved choice: its dropdown is disabled and names the variable (`--det-mode` and `--box-backend` win over the variables and are saved). `R52_SUBJECT_MODEL` with several names, or a path, is shown as set by the variable. Only the first model name of the variable counts for the results' version.

## Setting a variable

Linux and macOS (bash, zsh), for the session or in your shell profile:

```sh
export R52_DATA=/path/to/r52-data
```

Windows PowerShell, for the session:

```powershell
$env:R52_DATA = "D:\r52-data"
```

Windows, permanently for your user: `setx R52_DATA D:\r52-data` (takes effect in new terminals).

## Folders (`field/paths.py`)

| Variable | Meaning | Default |
|---|---|---|
| `R52_REPO` | The repository root. | The folder above `field/`, found from the code itself. |
| `R52_RAWS` | Root folder of your CR3 raws. The tools only read it. | None. `launch.py` and `viewer.sh` use it when no folder is given (or `R52_ROOTS`). Without either, the viewer shows the folders opened last time, or the page asks for one. |
| `R52_DATA` | Bulk working data: model files, large caches, virtual environments. Keep it outside the repository, on a data drive. | None. |
| `R52_BATCHES` | Folder of new CR3 batches, for the research tools. Read only. | None. |
| `R52_SHARPLIB` | The r52-sharplib checkout, its build folder or the library file. `0` turns the library off. | `<repo>/../r52-sharplib` |
| `R52_CRXFAST` | The fast CR3 decoder of the r52-crxfast checkout: the library file, a folder holding it, or the checkout (its `build` and `build/Release` folders are searched). `0` turns it off and the library view's *RAW* switch uses rawpy. | `<repo>/../r52-crxfast/build` |
| `R52_SCRATCH` | Scratch folder for temporary output. | The system temp folder. |
| `R52_MODELS` | Folder with the detector model files. | `$R52_DATA/_models` when `R52_DATA` is set, else `<repo>/models`. |

## Viewer launcher (`launch.py`, and `viewer.sh` on Linux and macOS)

`viewer.sh start` and `viewer.sh fg` run `launch.py`, so both read the same variables.

| Variable | Meaning | Default |
|---|---|---|
| `R52_PY` | Python interpreter to run the viewer with. | The first virtual environment that exists of `$R52_DATA/_venv_gpu`, `$R52_DATA/_venv_det`, `$R52_DATA/_venv_viewer`, `<repo>/.venv`; without one, `launch.py` creates `$R52_DATA/_venv_viewer` (or `<repo>/.venv` when `R52_DATA` is not set). |
| `R52_ROOTS` | Folders to browse, separated by `:` (`;` on Windows). | `$R52_RAWS`, else none (the page asks for a folder) |
| `R52_HOST` | Address to listen on. | `127.0.0.1` (this computer only). `0.0.0.0` or `--lan` serves the whole network; see the LAN warning in the README. |
| `R52_PORT` | Port. | `8052` |
| `R52_STATE` | Folder for the viewer's state: caches, ratings, settings, and the `viewer.sh` PID file and log. | `field/_viewer` |
| `R52_SSD` | Older name of `R52_DATA`, still accepted by `launch.py`. | |
| `LAUNCH_PY` | `viewer.sh` only: the Python that runs `launch.py` itself. | `python3` |

Options after `--` go to `af_viewer.py` unchanged, for example `./viewer.sh start -- --det-mode exact -j 8` or `python3 launch.py /path/to/cr3s -- --det-mode exact -j 8`.

## External programs

| Variable | Meaning | Default |
|---|---|---|
| `R52_EXIFTOOL` | The exiftool command or its full path. | `exiftool` |
| `R52_FFMPEG` | Full path of ffmpeg. `0` turns it off. | `ffmpeg` on `PATH` |

libjpeg-turbo is found through the normal library search: `libturbojpeg.so.0` on Linux, `turbojpeg.dll` on `PATH` on Windows.

## Compiled code and box backend

| Variable | Meaning | Default |
|---|---|---|
| `R52_BOX_BACKEND` | Box backend: `auto`, `cpp`, `python` or `numpy`. Order of precedence: the `--box-backend` option, this variable, the viewer's saved setting, then `auto`. | `auto` (the fastest one available) |
| `R52_BOX_SHARE` | `0` gives every worker process its own box backend instead of a shared one. | `1` |
| `R52_NATIVE` | Path of the `r52fa` kernel library, or `0` to use numpy. | Looked up in `field/native/`, `field/native/build/`, `field/native/build/Release/` |
| `R52_FASTBOX` | Path of the `r52fb` kernel library, or `0`. | Same folders as `R52_NATIVE` |
| `R52_SHARPLIB` | See the folder table above. The library must report `sharp_version()` 3. | |
| `R52_CRXFAST` | See the folder table above. The library must report `crxfast_abi_version()` 1. | |
| `R52_GATE_CALIB` | The noise gate's calibration file (Noise Anchor, `field/rawgate.py`): one threshold per camera setting, measured when a folder is first analysed. `0` or `off` turns the calibration off and the static rules gate every frame. Delete the file to calibrate again (cached rows keep their gate result until the cache is cleared). | `gate_calib.json` in the viewer's state folder; in `--out` for `af_field.py` |
| `R52_LENS_FLOOR` | The Lens Floor calibration file (`field/lensfloor.py`): the in-focus blur floor of the Defocus map per camera, lens, f-number and picture style, measured from frames the analysis rates sharp in the folders opened. `0` or `off` turns it off; the Defocus map then shows no mm readout. Delete the file to calibrate again. | `lens_floor.json` in the viewer's state folder |
| `R52_RAW_THREADS` | crxfast threads per RAW window decode in each analysis worker (the merged model's RAW features, `field/rawgate.py`). The worker pool already fills the cores, so more than 1 rarely helps. | `1` |

## Subject detector

See [DETECTOR.md](DETECTOR.md) for the setup.

| Variable | Meaning | Default |
|---|---|---|
| `R52_DEFOCUS_CUE` | `1` or `on`: the Camera subject finder runs with the Defocus Cue (proposed; unset: colour alone). In the viewer it sets the default of the *Defocus Cue* setting; once the setting is saved in `config.json` (`defocus_cue`), the setting wins. `af_field.py` follows the variable. | off |
| `R52_CRAWL_DFX` | `1` or `on`: the Crawl Tracker also uses the Defocus Cue in its crawls (only while the Camera finder's Defocus Cue is on). Measured worse on the test bursts, so off by default. | off |
| `R52_DETECTOR` | `on` or `off`, the same as the `--detector` option. | `on` |
| `R52_SUBJECT` | `0` turns the detector off. | |

`--detector off`, `R52_DETECTOR=off` and `R52_SUBJECT=0` override the viewer's *Neural networks* setting (`neural_networks` in `config.json`); `--detector on` does not switch the setting on.
| `R52_DET_MODE` | `fast` or `exact`. Overrides the viewer's saved setting (the *Detector mode* dropdown is then disabled). | `fast` |
| `R52_DET_BACKEND` | `auto`, `ncnn` or `ort` (onnxruntime). | `auto`: ncnn on a Vulkan GPU when the ncnn package, a GPU and the ncnn model files are there, else onnxruntime |
| `R52_DET_SHARE` | `0` gives every worker its own detector session instead of one shared session. | `1` |
| `R52_SUBJECT_MODEL` | ONNX model file names or paths, comma-separated; the first that exists is used. | `yolo11m-seg.onnx`, `yolo11m_dyn640.onnx`, `yolo11m.onnx` in `R52_MODELS` |
| `R52_SUBJECT_MODEL1` | A different model for the first (whole-frame) pass. | the same model |
| `R52_SUBJECT_CLASSES` | COCO class ids or names to look for, comma-separated. `bird` gives a bird-only detector. | people, vehicles and animals (COCO ids 0 to 8 and 14 to 23) |
| `R52_DET_LONG` | Long side of the first-pass input, in pixels. | `640` |
| `R52_REFINE_LONG` | Long side of the refine-pass input, in pixels. | `640` |
| `R52_ORT_PROVIDERS` | onnxruntime execution providers, comma-separated, in order of preference. | CUDA, ROCm, MIGraphX, DirectML, OpenVINO, WebGPU, then CPU, whichever are installed |
| `R52_ORT_THREADS` | Threads per onnxruntime session. | onnxruntime's default |
| `R52_PARTS` | `0` turns off the subject-parts stage (eye, head, upper body; `field/parts.py`), and `launch.py` then does not fetch the pose models. The stage is experimental and also needs *Subject parts* switched on in the viewer's settings page (off by default). | `1` |
| `R52_PARTS_PERSON_MODEL` | Person pose model: a file name in `R52_MODELS`, or an absolute path. | `yolo11s-pose.onnx` |
| `R52_PARTS_ANIMAL_MODEL` | Animal pose model: a file name in `R52_MODELS`, or an absolute path. | `rtmpose-m_ap10k.onnx` |
| `R52_PARTS_PROVIDERS` | onnxruntime providers for the pose models, comma-separated; CPU is always added last. | CPU only |
| `R52_NANO` | `0` turns off the Nano Tracker (`field/nanotrack.py`); `launch.py` then does not fetch its models. | on |
| `R52_NANO_BACKBONE`, `R52_NANO_HEAD` | NanoTrack model file names in `R52_MODELS`. | `nanotrack_backbone.onnx`, `nanotrack_head.onnx` |
| `R52_NANO_THREADS` | Threads of the NanoTrack sessions. | `2` |
| `R52_NCNN_MODEL` | Path of the `.ncnn.param` file; the `.bin` file must be next to it. | the ONNX model's name with `.ncnn.param` / `.ncnn.bin`, in the same folder |
| `R52_NCNN_GPU` | Vulkan device index for ncnn. | ncnn's default device |
| `R52_NCNN_THREADS` | CPU threads per ncnn session. | `1` |
| `R52_NCNN_FP16` | `1` runs ncnn in fp16. Fast mode sets it to `1` unless you set it. | `0` |

`R52_DET_SERVER` and `R52_DET_AUTHKEY` are set by the program itself for its worker processes. Do not set them.

## Command-line options

The main options of `af_viewer.py` are in the [README](../../README.md#viewer-options) and in `python af_viewer.py -h`. For `af_field.py`, run `python af_field.py -h`.
