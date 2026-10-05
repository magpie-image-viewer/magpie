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

**Update, end of 2026-10-05: Phases 3, 4 and 5 are merged.** sharplib main `30deb74` (merge of `imgcore`, ABI 4,
parity 123 OK, layout 29 OK, ctest 26/26), crxfast main `d5d3d3a` (merge of `imgcore`, ABI 2), magpie main `813cb2c`
(merge of `abi4`: Tasks 5.1 to 5.5; f100 frames_diff identical; f300 identical to the old code on this machine, with
`box_lapn` / `ring_lapn` 1.6e-8 relative off the stored baseline on the old code too; viewer, headless Chrome and a
scratch `launch.py --setup-only` run with a real FetchContent fetch all pass). Branches and worktrees removed. The
user must clear the viewer caches by hand and rebuild with `python launch.py`. The text below is the history up to
the merge.

Repositories sit side by side under one parent folder (`<root>`).

- magpie: `main` at `4e568a6` (flicker fix merged on top of the imgcore notes). Untracked and to be left alone:
  `R52_8968_library_edges_points_fine.png` (the user's) and, until committed, these two notes.
- sharplib: `main` at `e59bfbe` (ABI 3, `sharp_version() == 3`). Untracked `.claude/` folder: leave it.
  `<root>/sharplib/build` is the build the user's running viewer loads. **Never rebuild or touch it.**
- crxfast: `main` at `509a3d3` (ABI 1): `r5m2-burst-shot-number` merged on 2026-10-05 (adds
  `crxfast_get_camera_info`, `get_r5m2_meta`, `r5m2_meta_size`, `camera_info_path`, `r5m2_meta_path`); the branch
  and `r5m2-meta` are deleted. The checkout is on `main`. The crxfast reference build (Task 0.2) uses `509a3d3`.
- imgcore: created (Phase 1 done and reviewed), `main` at `bec5728`, 8 commits, local only. Pushed to GitHub;
  consumers pin `bec5728` (open question 2). Test builds: `$MAGPIE_DATA/build/imgcore/{plain,asan,tsan,lead}`, all pass.
- Phase 2 progress (2026-10-05):
  - Task 2.1 done: sharplib main `c6109de` has `tools/parity.py` and `tools/parity_cases.py` (41 cases, every export
    except `sharp_profile_ms`; `layout --include <dir>` checks every struct of `sharp.h` against the ctypes DSL,
    28/28 OK). References recorded from `$MAGPIE_DATA/build/ref/sharplib`; `check --isa all` gives 123 OK.
    Note: the commits landed on sharplib main directly (fast-forward), not through a merge commit.
  - Task 2.2 done: crxfast main `218c26d` (merge of `0376f64`) has `tools/parity.py`; `--tag v3` and `--tag default`
    pass. crxfast's CMake option is `CRXFAST_MARCH` (the plan said `CRXFAST_ARCH`; fixed).
  - Task 2.3 done: `$MAGPIE_DATA/parity/magpie/frames_diff.py` (scratch). frames.csv has both `fa_band` and `band`
    columns, so the Task 5.3 RENAME map needs both (`fa_band` to `fa_level`, `band` to `level`).
  - Task 2.4 done: sharplib main `2bf371b` (merge of `fmt-check`), crxfast main `60e7089` (merge of `fmt`).
- Phase 3 and 4 progress (branches `imgcore` in crxfast and sharplib, worktrees `.claude/worktrees/imgcore`; not
  merged until Tasks 3.5 and 4.7; builds in `$MAGPIE_DATA/build/imgcore-crx/` and `imgcore-sharp/`):
  - crxfast Task 3.1 `a5b7aa0` (FetchContent, pinned), Task 3.2 `274b46d` (split into 10 modules; pure move checked
    by a normalized line diff; parity 8 OK per tag; crxbench within 1 %), Task 3.3 `5dbd2a3` (ABI 2; parity 8 OK per tag at threads 1, 4 and auto; ctmd exports in
    `include/crxfast/ctmd.h`; `crxfast_open` opens the file before LibRaw so a missing file is always `IC_E_IO`).
    ABI 2 threads: 0 means all cores (ABI 1: one thread), so magpie's bindings pass explicit counts.
  - Task 3.4 dropped by its gate: LibRaw's share of `crxfast_open` is about 0.14 ms of 3.8 ms per open. The other
    3.1 ms is crxfast's own mdat header read and parse (`readImageHeaders`), about 3.7 % of a 100 ms window decode:
    a lead for later, not part of this programme.
  - Library merges (Tasks 3.5 and 4.7) are held until Phase 5 is ready: `launch.py` rebuilds `../crxfast/build` and
    `../sharplib/build` incrementally on every start, so ABI 2 or 4 on main would break the user's viewer before
    magpie's bindings move. Merge the three branches together at Task 5.6.
  - sharplib Task 4.1 `d08c61c` (pool, FP helper, ISA from imgcore; `par.h` deleted; ctest 25/25, parity 123 OK;
    1-thread bench +0.9 %, all-cores -24 %). Deviations: the batch is capped at 64 threads; Pan Diff keeps its old
    mapping (auto up to 8, explicit up to 64) instead of the plan's cap 8.
  - sharplib Tasks 4.2 `21990d5` (sharp.cpp split), 4.3 `b03f09a` (subject.cpp split), 4.4 `11d7bbf` (pdiff, klt,
    jpeg_luma split), 4.5 `c764d65` (16 public headers under `include/sharp/`, `sharp.h` is the umbrella; new ctest
    `headers_alone`). Each: pure move checked, parity 123 OK, layout 28 OK, bench within 1 %.
  - sharplib Task 4.6 (ABI 4) PARKED mid-way on 2026-10-05 (session restart). Done on branch `imgcore`: `b233a20`
    (parity ABI 4 adapter skeleton), `b45e4d6` measure, `f09ae64` jpeg, `8ceb1cc` cr3, `b5dddb9` debug (complete
    despite its "WIP" prefix; `sharp_debug_free` renamed `sharp_free_debug`). At `b5dddb9`: parity `--isa all` all
    OK, ctest 26/26; layout not re-run. Tree clean.
    Remaining domains, in order: subject, mask, rawfeat, denoise, track, motion, klt, pdiff, crawl, defocus; then the
    last commit (`sharp_abi_version` = 4, `sharp_struct_size` and its enum, remove `sharp_version`, `SHARP_VERSION`,
    the legacy defines in `tests/abi_compat.h` and the temporary `sharp_abi4_wip` export, `nm -D` list in the body);
    then Step 5 (`python/sharplib.py`, `tools/*.py`, `README.md:185`, `docs/API.md:94-117`).
    Per domain: convert `src/api_*.cpp` and `include/sharp/*.h`; add `SIGS4['<domain>']` and `Abi4` overrides in
    `tools/parity_cases.py`; bump the `sharp_abi4_wip` bitmask in `src/api_measure.cpp` (15 now; 31 next); port
    tests and `cli/sharp_cli.cpp`; build, ctest, `parity.py check --lib <B>/libsharp.so --isa all --case <prefix>`,
    commit "ABI 4: <domain>". Build: `B=$MAGPIE_DATA/build/imgcore-sharp/sharplib`, configure with
    `-DFETCHCONTENT_SOURCE_DIR_IMGCORE=<root>/imgcore`.
    Open audits: mask tile `box[4]` (`src/measure_mask.cpp:420-423`) still unconverted, and mask debug
    (`sharp_measure_mask_debug_u8`) still on the ABI 3 form; box half-open audit left for subject, mask tile and
    crawl; threads meaning of 0 left for `raw_lum_features`, `raw_denoise_grey`, `sharp_pdiff_threads` (the batch
    is unchanged). The final report needs the threads table and the boxes list with file:line.
- Phase 5 progress (magpie branch `abi4`, worktree `magpie/.claude/worktrees/agent-a035a8df1a3b2e10b`):
  - Task 5.1 `2844137` (`field/imgapi.py`), Task 5.3 `a9bf4a8` (band to level in the runtime, page and docs; ratings
    file columns and frequency-band terms unchanged; old caches read through `cachematch` LEGACY_KEYS; f100
    frames_diff identical; headless Chrome grid and viewer checked), Task 5.4 `43837d0` (launch.py clones missing
    sharplib or crxfast from `MAGPIE_SHARPLIB_GIT` / `MAGPIE_CRXFAST_GIT`, passes imgcore FetchContent switches,
    names a failed download). Task 5.2 (bindings) waits for Task 4.6; Task 5.5 (docs) after 5.2. The user paused the programme after Task 4.6 was parked: resume only when asked.
  - imgcore's hook file carries `SPDX-License-Identifier: LGPL-2.1-or-later`; the byte-identical copies in sharplib and crxfast
    keep that line.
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

- **imgcore licence: LGPL-2.1-or-later.** Copyleft, fits crxfast (LGPL-2.1-only) and sharplib (GPL-3.0-or-later).
  The plan's SPDX lines and LICENSE step are updated. The pool code taken from sharplib's `par.h` is relicensed to
  LGPL-2.1-or-later in imgcore by the same author.

- **crxfast branch `r5m2-burst-shot-number`: merge it** (done: crxfast `509a3d3`) into crxfast main before Phase 3 (check `git merge-base`
  first). Task 3.2 then splits its CTMD CameraInfo code into a `ctmd` module (`src/ctmd.cpp`,
  `include/crxfast/ctmd.h`), and its exports (`crxfast_get_camera_info`, `get_r5m2_meta`, `r5m2_meta_size`,
  `camera_info_path`, `r5m2_meta_path`) move to ABI 2 with the rest. Its parity cases go into Task 2.2.
- **Band to level: rename only.** Same categories, same thresholds, same colours; the blur bar chip shows the level.
  Plan Tasks 4.6 rule 10 and 5.3 apply as written.

## Open questions (answer before the named task)

(Question 1, the licence, is answered above.)

2. **GitHub repository for imgcore: answered.** The user created `github.com/magpie-image-viewer/imgcore` and pushed
   `main` (`bec5728`). The user first asked to track `main` unpinned, but the auto-mode permission check blocked commits that fetch
   unpinned remote code, so on 2026-10-05 the user decided: pin `bec5728` for now (`IMGCORE_GIT_TAG`, a cache
   string). Bump the pin when imgcore changes. Local builds still pass
   `-DFETCHCONTENT_SOURCE_DIR_IMGCORE=<root>/imgcore`.
3. **`cam_xyz` without LibRaw** (Task 3.4). LibRaw takes `cam_xyz` from its per-model `adobe_coeff` table, not from
   the file. Dropping LibRaw means copying those rows for the supported Canon models (LGPL notice kept). The go/no-go
   is field-by-field parity of `crxfast_info`; if it fails, or if the open-time microbenchmark shows LibRaw costs
   under 1 ms, Task 3.4 is dropped and LibRaw stays.

## Known defects deferred (not part of this plan; do not lose them)

- imgcore `pool.hpp`: the shared pool is a function-local static whose destructor joins the workers at process exit.
  On Windows, a DLL unloaded or a process exiting under the loader lock can deadlock on that join. sharplib's old
  `par.h` had no static pool. Fix before the Windows effort (for example leak the pool, or join from an explicit
  shutdown call).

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

1. Done: Phases 0 to 5 (merged 2026-10-05).
2. Done: Phase 6 library candidates. 6.2 FFT: no swap (`notes/2026-10-05-fft-spike.md`). 6.4 mimalloc: allocator
   below 1.2 % in every module, no swap (`notes/2026-10-05-mimalloc-profile.md`). 6.3: `sharp_jpeg_decode` merged
   (sharplib `3b3d436`, magpie `9a8de2f`), pixels identical, no duplicate decodes found. 6.1 Highway: stopped after
   the spike (`notes/2026-10-05-highway-spike.md`, sharplib branch `highway`).
3. Done: Phase 7. Task 7.1 design pass and the user's decisions are in
   `notes/2026-10-05-ui-polish-design-draft.md`. Task 7.2 UI polish merged (magpie `5b2c09b`). Unverified: full-screen
   re-entry in a real (non-headless) browser, full screen on Windows and macOS, the mask hatching on bright subjects,
   blind mode in full screen at 1280x800.
4. Deferred: the Windows pool shutdown defect above, before the Windows effort.
