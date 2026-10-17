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
| `field/native/` | Optional C kernels `focuskern.c` (focus steps and the raw luma of `rawcrop.luma`) and `boxkern.c` with a CMake build. |
| `viewer/` | The viewer page (`index.html`) and the anchor-rating page (`anchor.html`). No vendored JavaScript or CSS. |
| `launch.py` | Setup and launcher: picks or creates the venv, builds `field/native` and sharplib, checks the detector, starts `af_viewer.py` in its best mode. Standard library only. |
| `viewer.sh` | Background manager for Linux and macOS (start/stop/status/log, PID file, log); `start` and `fg` run `launch.py`. |
| `tools/` | `check_imports.py`, `det_export_ncnn.py`. Never imported at runtime. |
| `core/` | Research toolchain. Standalone: it imports nothing from `field/` or the viewer, and the runtime imports nothing from it. |
| `analysis-scripts/` | Research scripts. Shared modules in `analysis-scripts/fieldlib/`. |
| `analysis-scripts/testsets/` | Shared noise-band frames (`noise_bands.json`, loader `fieldlib/testsets.py`) and `rawview/compare_crops.py`, a side-by-side crop tool. Benchmark on these frames; see its `README.md`. |
| `docs/` | User-facing documentation only. Start with `docs/getting-started/` and `docs/viewer/README.md`. |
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

These are hard rules. Do not break them to make a task easier.

1. **CR3 files are read only.** No code, test or script may write, rename, move, touch, copy or delete a raw file, or anything else under a browsed root. If a test needs a changed file, work on a copy in scratch storage outside the repository.
2. **No bulk output in the repository.** `af_field.py --out`, large caches, model files and virtual environments go to `$MAGPIE_DATA` or `<scratch>`, not into the tree.
3. **No absolute paths in tracked files.** Use `field/paths.py` and its environment variables (`MAGPIE_RAWS`, `MAGPIE_DATA`, `MAGPIE_BATCHES`, `MAGPIE_SHARPLIB`, `MAGPIE_SCRATCH`, `MAGPIE_MODELS`), paths relative to the repository, or placeholders such as `<repo>` and `<scratch>` in documentation. Never commit personal data: camera or lens serial numbers, owner names, GPS positions, e-mail addresses.
4. **The ratings file stays local.** `field/_viewer/ratings_user.csv` holds one person's ratings. Do not commit it, and do not read or rewrite someone's ratings file in a test. Tests use `--ratings` with a scratch file, or `--state-dir`.
5. **Agent ratings are not human ground truth.** Some research data sets were rated by Claude agents acting as blind raters. Label them as agent ratings. Never present them as human ratings.
6. **Cross-platform.** The runtime must work on Linux and Windows (and should work on macOS). C code must build with GCC, Clang and MSVC. Use `pathlib` or `os.path`, not hard-coded separators. Nothing may require one GPU vendor: every GPU path has a CPU fallback.
7. **No scipy, no scikit-learn.** Use numpy. New dependencies need a good reason and a license compatible with GPL-3.0-or-later.
8. **Keep runtime and research apart.** `af_viewer.py`, `af_field.py`, `field/` and `viewer/` never import from `core/`, `analysis-scripts/` or `tools/`. `python tools/check_imports.py` must print `OK`.
9. **Numeric changes are deliberate.** A change that alters focus values, levels or detector output must bump `CACHE_V` or `MODEL_V` as described in `docs/viewer/DEVELOPMENT.md`, and say so in the commit message. The C kernels must stay bit-identical to numpy: keep `-ffp-contract=off` (GCC, Clang) and `/fp:precise` (MSVC).
10. **Do not disturb a running viewer.** Test on another port with `--host 127.0.0.1` and a scratch `--state-dir`. Start test viewers with `--owner agent` (or `agent:<session>`); stop them with `python tools/viewers.py stop --owner agent` or by their PID. Never use `pkill -f`.
11. **Keep the algorithm map current.** A change that adds, removes, renames, rewires, enables or disables an algorithm updates `docs/viewer/ALGORITHMS.md` in the same change: its glossary row, the diagrams and the switches table. New algorithms get a two-word name there, marked *(proposed)* until approved.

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
| `MAGPIE_SHARPLIB` | sharplib checkout, build folder or library file; `0` turns it off. |
| `MAGPIE_SCRATCH` | Scratch folder (default: the system temp folder). |
| `MAGPIE_DETECTOR`, `MAGPIE_DET_MODE` | Detector on or off; `fast` or `exact`. |
| `MAGPIE_BOX_BACKEND` | `auto` or `cpp` (both mean the C++ library; `python` and `numpy` are removed and give a warning and `cpp`). |

## Relation to sharplib

sharplib is a separate repository by the same author: a C++17 library with a C ABI. The runtime loads it through ctypes (`field/boxbackend.py`, `field/subject_cpu.py`) from `../sharplib/build` or `MAGPIE_SHARPLIB`. It must report `sharp_abi_version()` 4, and the crxfast library must report `crxfast_abi_version()` 2. Both are built on imgcore (image types and shared kernels), which their CMake builds fetch with FetchContent, pinned to one commit; after the first fetch the configure runs offline, and `-DFETCHCONTENT_SOURCE_DIR_IMGCORE=<imgcore checkout>` (or `MAGPIE_IMGCORE` for `launch.py`) uses a local imgcore. The bindings route every call through `field/imgapi.py` (`IcImage`, `IcBox`, `check`, `check_struct`). It provides the box features of every frame and the CPU subject finder used by the Camera and Hybrid subject sources. sharplib is required: there is no Python or numpy fallback. `af_viewer.py` and `af_field.py` exit at startup with the build commands when the library is missing or has another version, and `MAGPIE_SHARPLIB=0` is an error, not "off". Newer exports are probed with `hasattr`, so an older build of ABI 4 still starts and only the feature that needs the export is greyed out. Changes that need a new library export belong in both repositories.

## Commits

Write commit messages in plain English: a short subject line, then what changed and why. Keep one logical change per commit.
