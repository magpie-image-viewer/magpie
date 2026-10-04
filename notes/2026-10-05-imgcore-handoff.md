# imgcore programme: handoff

Date: 2026-10-05. Read this first, then the spec (`notes/2026-10-05-imgcore-design.md`), then the plan
(`notes/2026-10-05-imgcore-plan.md`). The plan has the tasks; this note has the state, the decisions behind them and
what is still open.

## What the programme does, in one paragraph

A new header-only repository, **imgcore**, defines the C image types (`ic_image`, `ic_box`, `ic_status`), a C++
layer (error guard, typed views, one persistent thread pool, ISA detection), CMake helpers and the canonical
`.clang-format`. **sharplib** (ABI 3 to 4) and **crxfast** (ABI 1 to 2) pull it with CMake `FetchContent`, split their
large source files into modules without changing results, and put every export on the imgcore types. **magpie**
moves its ctypes bindings onto one shared mirror (`field/imgapi.py`), renames the focus "band" to "level", and
`launch.py` learns to download what is missing. After that come measured library swaps (Highway, FFT, JPEG decode,
mimalloc) and a UI polish pass.

## Repository state at handoff

Repositories sit side by side under one parent folder (`<root>`).

- magpie: `main` at `4e568a6` (flicker fix merged on top of the imgcore notes). Untracked and to be left alone:
  `R52_8968_library_edges_points_fine.png` (the user's) and, until committed, these two notes.
- sharplib: `main` at `e59bfbe` (ABI 3, `sharp_version() == 3`). Untracked `.claude/` folder: leave it.
  `<root>/sharplib/build` is the build the user's running viewer loads. **Never rebuild or touch it.**
- crxfast: `main` at `001d3ba` (ABI 1). The checkout is on branch **`r5m2-burst-shot-number`**, four commits ahead of
  main and not merged (it adds `crxfast_get_camera_info`, `get_r5m2_meta`, `r5m2_meta_size`, `camera_info_path`,
  `r5m2_meta_path`). See open question 2.
- imgcore: does not exist yet. Task 1.1 creates `<root>/imgcore`.
- Other folders under `<root>` (`exiftool`, `r5m2dec`, `sharplib-klt`, `EXIF-DECODING-HANDOFF.md`) are not part of
  this programme. Do not modify the exiftool repository.
- magpie worktrees:
  - `magpie/.claude/worktrees/agent-aca7d3f2f2c47e8af` (branch `pdiff-seed`): keep it; the user wants it kept.

## Decisions (made by the user; do not reopen)

- **No git submodules.** "please no submodules, horrible to support. Use cmake's tooling instead." imgcore and every
  third-party dependency come through `FetchContent` at a pinned commit or hashed URL.
- **Breaking ABIs are fine:** sharplib 4, crxfast 2, no compatibility shims. Magpie keeps running on the old builds
  until its migration branch merges.
- **Refactors are bit-identical.** Module splits, renames, API changes and formatting must pass the parity tools byte
  for byte.
- **Math-library swaps may change values slightly** ("Minor value differences are acceptable if we're changing math
  routines"). Measure and report the difference; no separate approval needed.
- **`CACHE_V` stays `'c1'`** ("no bump required for now, we're on version c1"). It was reset to the new `c` series in
  `7c38246`. Caches are cleared by hand; the project is not public.
- **Band becomes level.** "Get rid of the sharpness band concept, use level instead." Plan interpretation: a rename of
  the focus-rating category everywhere in the runtime and libraries, same categories and thresholds. Frequency bands
  keep their name. See open question 3.
- **Threads:** "deploy a pool and use them for the workers." One persistent pool per library per process.
- **Test data local:** "Have a local copy so you can keep working even if I disconnect the SSDs or memory cards."
  Done: see "Test data".
- **UI polish is part of the rewrite:** hide what is not needed, polish boxes and outlines, use icons where possible,
  less visual clutter, a full-screen mode. Fix the image flicker during subject detection (running now).
- **Windows: skipped for now** ("Will be a separate effort"). Keep the code portable; verify on Linux only.
- **`launch.py` must download everything it needs** (sharplib, crxfast, imgcore through CMake), and must build
  offline once the sources are there.

## Test data

All read only. Never write, rename or touch anything in these folders.

- `$MAGPIE_DATA` is **not set** in the user's shell today. The data lives in `~/magpie-data`; export
  `MAGPIE_DATA=~/magpie-data` in every shell that runs plan tasks (Task 0.1).
- `$MAGPIE_DATA/testsets/f300`: 300 CR3 files, 9.5 GB, local copies (verified: 300 files).
- `$MAGPIE_DATA/testsets/f100`: 100 relative symbolic links to the first 100 files of f300 (verified: 100).
- Pan bursts (`<burst-copies>` in the plan): `~/r52-burst-copies/101EOSR5`, 338 CR3 files, local copies of the
  memory card's `101EOSR5` folder. The bursts used in earlier work start at R52_0142 (two pigeons), R52_0340,
  R52_0687 and R52_0730.
- Other raws that may be mounted (`/run/media/...`, `~/r52-raws`) are read only and not needed by the plan.
- Parity references and agent builds go to `$MAGPIE_DATA/parity/` and `$MAGPIE_DATA/build/` (plan, "Shared
  definitions"), never into a repository.

## Running work

None. The flicker fix (branch `no-flicker`) is merged into main (`4e568a6`). The open frame's subject cache was wiped
by `taRefresh`, `applyDelta` and `taPoll` (the `/api/tracked` poll during detection); now only the changed bursts'
frames are marked stale (`subjStale()`), and the open frame keeps its subject on screen while `subjFetch(fr, true)`
refetches in place. Not verified with a real detector run (onnxruntime was not installed in the agent's environment):
the user should confirm on a real Auto Seed run.

## Answered on 2026-10-05

- **crxfast branch `r5m2-burst-shot-number`: merge it** into crxfast main before Phase 3 (check `git merge-base`
  first). Task 3.2 then splits its CTMD CameraInfo code into a `ctmd` module (`src/ctmd.cpp`,
  `include/crxfast/ctmd.h`), and its exports (`crxfast_get_camera_info`, `get_r5m2_meta`, `r5m2_meta_size`,
  `camera_info_path`, `r5m2_meta_path`) move to ABI 2 with the rest. Its parity cases go into Task 2.2.
- **Band to level: rename only.** Same categories, same thresholds, same colours; the blur bar chip shows the level.
  Plan Tasks 4.6 rule 10 and 5.3 apply as written.

## Open questions (answer before the named task)

1. **imgcore licence** (before Task 1.1). The user answered "same licences as before, GPL 3 or something", but that
   has a catch, so confirm the exact choice first. imgcore code is compiled into both libraries: sharplib
   (GPL-3.0-or-later) and crxfast (**LGPL-2.1-only**, because of the LibRaw-derived code). GPL-3.0 imgcore inside
   crxfast would make crxfast's binary GPL-3.0 as a whole, and crxfast's own LGPL-2.1-only code cannot be relicensed
   while it holds LibRaw-derived parts. Choices:
   - **LGPL-2.1-or-later** (recommended, closest to "same as before"): copyleft like the existing libraries, goes into
     crxfast unchanged and into sharplib (LGPL-2.1+ can be used in GPL-3.0 code).
   - GPL-3.0-or-later: matches sharplib and magpie; only possible once Task 3.4 removes LibRaw from crxfast *and* the
     LibRaw-derived wavelet code there is rewritten, which is out of scope. Not recommended.
   - MIT: fits everything; not copyleft.
   The plan's code blocks say `SPDX-License-Identifier: MIT`; replace that with the chosen identifier in every
   imgcore file (Tasks 1.1 to 1.5) and in the plan's Global Constraints line.
   The pool code comes from sharplib's `par.h` (GPL-3.0-or-later), which the same author may relicense.
2. **GitHub repository for imgcore** (after Task 1.5). Agents never push. The user creates
   `github.com/magpie-image-viewer/imgcore` and pushes `main`; then the commit to pin goes into this note and every
   consumer's `IMGCORE_GIT_TAG`. Until then builds use `-DFETCHCONTENT_SOURCE_DIR_IMGCORE=<root>/imgcore`.
3. **`cam_xyz` without LibRaw** (Task 3.4). LibRaw takes `cam_xyz` from its per-model `adobe_coeff` table, not from
   the file. Dropping LibRaw means copying those rows for the supported Canon models (LGPL notice kept). The go/no-go
   is field-by-field parity of `crxfast_info`; if it fails, or if the open-time microbenchmark shows LibRaw costs
   under 1 ms, Task 3.4 is dropped and LibRaw stays.

## Known defects deferred (not part of this plan; do not lose them)

- Detector in fp16 mode: `_box_pool` worker processes stay alive while idle.
- `model_tag` shows `+fast` even when the INT8 model is missing (the fast path is not actually in use).

## Rules that bite on this programme

- CLAUDE.md hard rules 1 to 11. In particular: raws read only (rule 1), no bulk output in a repository (2), no
  absolute paths or personal data in tracked files (3), never touch `field/_viewer/` or a ratings file (4), no scipy
  or scikit-learn (7), runtime never imports research code (8), algorithm map current (11).
- Test viewers: `--host 127.0.0.1`, ports 8102 to 8119 (8101 is the user's), scratch `--state-dir` and `--ratings`,
  `--owner agent:<name>`. Stop by PID or `python tools/viewers.py stop --owner agent`. **Never `pkill -f`.**
- Git: never push, never change git config, `git add` explicit paths, check `git merge-base` before merging, one
  logical change per commit. Commit trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; agents keep
  the trailer of the model they ran as.
- Hooks: agents never run `tools/install_hooks.py`; the user does, in each repository.
- Benchmarks: microbenchmarks first; any sweep under about 15 minutes.
- Clean up: stop your own scratch viewers and remove finished worktrees without asking.
- Agents briefed from the main session get "use Skill `caveman` at ultra level" in every prompt.

## How to verify each stage

- imgcore: `ctest` in its build folder (plain, ASan/UBSan, TSan builds).
- sharplib / crxfast refactor commits: `ctest`, `python tools/parity.py check --lib <build>/lib... --isa all` (sharplib)
  or `--tag v3|default` (crxfast): only `OK` lines. `tools/bench.sh` / `crxbench` within 2 %.
- ABI commits: the same, through the new adapter; `nm -D --defined-only` export list in the commit body.
- Magpie migration: `frames_diff.py` on f100 and f300 prints `identical` (timing columns dropped, renames mapped);
  headless viewer check per CLAUDE.md "Testing" step 3; `py_compile`, `tools/check_imports.py`, `node --check`.
- Library swaps: parity differences reported (max abs, max rel per output), level flips on f100 and f300 by file.

## Next steps, in order

1. Confirm the imgcore licence (open question 1) with the user before Task 1.1. Merge crxfast's
   `r5m2-burst-shot-number` into crxfast main (answered above) before Phase 2's crxfast tasks.
2. Plan Phase 0 (environment, reference builds), Phase 1 (imgcore), Phase 2 (parity tools, reference outputs,
   format commits).
3. Phases 3 and 4 in parallel (crxfast and sharplib), then Phase 5 (magpie), then 6 and 7.
4. Execution: subagent-driven (one `sparrow` per task, review between tasks) is the recommended mode.
