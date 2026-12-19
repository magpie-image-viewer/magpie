# CLAUDE.md

Guidance for Claude Code and other coding agents working in this repository. Read it before you change anything.

## What this is

Magpie rates the focus of Canon CR3 files. It has two parts:

- **Runtime**: a browser viewer (`af_viewer.py`, page in `viewer/`) and a field-shoot analysis CLI (`af_field.py`), both built on the `field/` package. They read the AF data from the CR3 maker notes, measure sharpness inside the AF box or on the subject, and place every frame in a focus level.
- **Research**: `core/` is a standalone toolchain for screen tests of the camera's Servo AF (`af_bird.py`, `af_sim2.py`, `af_compare.py`, `evf_analyze.py`). `analysis-scripts/` holds research, testing and reproducer scripts, kept as a record.

The tools work for any subject, not only birds.

## Layout

| Path | Role |
|---|---|
| `af_viewer.py`, `af_field.py` | Entry points. Run them as files from the repository root; no `PYTHONPATH` is needed. |
| `field/` | Runtime package. `field/paths.py` resolves every folder from environment variables. |
| `field/native/` | Optional C kernels `focuskern.c` (focus steps, the raw luma of `rawcrop.luma` and the demosaic of `rawcrop.demosaic`, the BOX resize of the preview descriptors) and `boxkern.c` with a CMake build. |
| `viewer/` | The viewer page (`index.html`) and the anchor-rating page (`anchor.html`). No vendored JavaScript or CSS. |
| `launch.py` | Setup and launcher: picks or creates the venv, builds `field/native` and sharplib, checks the detector, starts `af_viewer.py` in its best mode. Standard library only. |
| `web/` | The browser version, published on GitHub Pages by `web/release.sh`: `web/build.sh` builds the viewer page with its `/api` answered in the browser and crxfast in WebAssembly. Never imported by the runtime; see `web/README.md`. |
| `viewer.sh` | Background manager for Linux and macOS (start/stop/status/log, PID file, log); `start` and `fg` run `launch.py`. |
| `tools/` | `check_imports.py`, `det_export_ncnn.py`. Never imported at runtime. |
| `core/` | Research toolchain. Standalone: it imports nothing from `field/` or the viewer, and the runtime imports nothing from it. |
| `analysis-scripts/` | Research scripts. Shared modules in `analysis-scripts/fieldlib/`. |
| `analysis-scripts/testsets/` | Shared noise-band frames (`noise_bands.json`, loader `fieldlib/testsets.py`) and `rawview/compare_crops.py`, a side-by-side crop tool. Benchmark on these frames; see its `README.md`. |
| `docs/` | User-facing documentation only. Start with `docs/getting-started/` and `docs/viewer/README.md`. `docs/RULES.md` is the rule set, `docs/STATUS.md` the current state. |
| `notes/` | Working notes: research reports, validations, handoffs, design plans and ideas to explore later. New agent or session notes go here, not in `docs/`. |
| `field/_viewer/` | The viewer's state: caches, settings, the ratings file, the log. Local to each user and ignored by git. |

## Commands

```sh
python af_viewer.py /path/to/cr3s --host 127.0.0.1 --port 8073 --state-dir <scratch>/viewer-state
python af_field.py /path/to/cr3s --out <scratch>/field-out
python tools/check_imports.py
python -m py_compile af_viewer.py af_field.py field/*.py tools/*.py
```

Useful probes (from the repository root):

```sh
python -c "from field import tjdec; print(tjdec.available)"
python -c "from field import native; print(native.check(), native.reason)"
python -c "from field import boxbackend as b; print(b.describe(b.resolve('auto')))"
python -c "from field import subject; print(subject.available())"
python -c "from field import subject_cpu as s; print(s.available(), s.library_status())"
```

Build the optional kernels with `cmake -S field/native -B field/native/build -DCMAKE_BUILD_TYPE=Release` and `cmake --build field/native/build --config Release`. See `docs/getting-started/INSTALL.md`.

## Rules

The rules are in [docs/RULES.md](docs/RULES.md); read them before you change anything. Where things stand today is in [docs/STATUS.md](docs/STATUS.md). The most critical ones:

- CR3 files, cards and every browsed root are read only.
- Never read or write the viewer state (`field/_viewer/`) or a ratings file; tests use a scratch `--state-dir` and `--ratings`.
- No absolute paths and no personal data in tracked files.
- `python tools/check_imports.py` must print `OK`.

## Testing

There is no unit-test suite. Before you commit:

0. Code is formatted (ruff, clang-format, `tools/htmlfmt`; see `CONTRIBUTING.md`, "Code style"). `python tools/install_hooks.py` turns on the pre-commit hook that blocks an unformatted commit.
1. `python -m py_compile` on every Python file you changed.
2. `python tools/check_imports.py`.
3. For runtime changes, a headless viewer check: start a test server on a spare port with a scratch `--state-dir` and `--ratings`, on a small folder of CR3s (a folder of symbolic links is fine), wait for the first pass to finish, and query the API with curl, for example `curl -s http://127.0.0.1:8073/api/tree`. Then stop the server by PID and delete the scratch state. `docs/viewer/DEVELOPMENT.md` lists more checks (box backends, blur scale, culling, headless Chrome).
4. For changes to `field/native/` or sharplib, check that the self-tests pass: `native.check()` and the `box backend: cpp ...` line in the log.

## Environment variables

The full list is in `docs/getting-started/CONFIGURATION.md`. The most common:

| Variable | Meaning |
|---|---|
| `MAGPIE_RAWS` | Root folder of the CR3 raws (read only). Layout: `shoots/<shoot>/` (park1, park30sep, cam0929-card1, stack0929), `testsets/`, `body-samples/`; `park1-work/`, `park1-blindkey/` and `checkpoints/` stay at the root. |
| `MAGPIE_DATA` | Bulk data: models, caches, virtual environments. |
| `MAGPIE_MODELS` | Detector model folder (default `$MAGPIE_DATA/_models`, else `<repo>/models`). |
| `MAGPIE_SHARPLIB` | sharplib checkout, build folder or library file; `0` is an error (the library is required). |
| `MAGPIE_SCRATCH` | Scratch folder (default: the system temp folder). |
| `MAGPIE_DETECTOR`, `MAGPIE_DET_MODE` | Detector on or off; `fast` or `exact`. |
| `MAGPIE_BOX_BACKEND` | `auto` or `cpp` (both mean the C++ library; `python` and `numpy` are removed and give a warning and `cpp`). |

## Relation to sharplib

sharplib is a separate repository by the same author: a C++17 library with a C ABI. The runtime loads it through ctypes (`field/boxbackend.py`, `field/subject_cpu.py`) from `../sharplib/build` or `MAGPIE_SHARPLIB`. It must report `sharp_abi_version()` 4, and the crxfast library must report `crxfast_abi_version()` 2. Both are built on imgcore (image types and shared kernels), which their CMake builds fetch with FetchContent, pinned to one commit; after the first fetch the configure runs offline, and `-DFETCHCONTENT_SOURCE_DIR_IMGCORE=<imgcore checkout>` (or `MAGPIE_IMGCORE` for `launch.py`) uses a local imgcore. The bindings route every call through `field/imgapi.py` (`IcImage`, `IcBox`, `check`, `check_struct`). It provides the box features of every frame, the RAW readings and the subject measurement kernels. sharplib is required: there is no Python or numpy fallback. `af_viewer.py` and `af_field.py` exit at startup with the build commands when the library is missing or has another version, and `MAGPIE_SHARPLIB=0` is an error, not "off". Newer exports that only speed a step up or add a debug view are probed with `hasattr`, so an older build of ABI 4 still starts and only that feature is greyed out. Exports whose values reach a stored reading or the score are listed in `field/cppbox.py` `REQUIRED_EXPORTS` (today `sharp_measure_tile`, the two-pass Box Edges, and `sharp_measure_tiles_nf`, its Noise Range Floor): a build without one is refused at start with the build commands, because a fallback would store other values under the same cache keys. Changes that need a new library export belong in both repositories.

## Commits

Write commit messages in plain English: a short subject line, then what changed and why. Keep one logical change per commit.
