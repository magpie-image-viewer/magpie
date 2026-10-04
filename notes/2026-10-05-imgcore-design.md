# imgcore: shared image API, sharplib and crxfast rewrite, magpie polish

Design spec, 2026-10-05. Status: approved in conversation, section by section, awaiting review of this text.

## Goal

Make sharplib and crxfast easier to read and maintain by giving them one shared C image API (`imgcore`), splitting
their large source files into focused modules, and enforcing one code format across all repositories. Bring in
faster C/C++ libraries where measurements justify them. Migrate magpie to the new ABIs and, in the same programme,
polish the viewer's UI.

Out of scope: the RAW decode path in magpie and its gating (left as it is); algorithm redesign; Windows builds
(a separate effort later; code stays portable, but nothing is built or verified on Windows in this programme).

## Decisions taken

- **ABI:** break it. sharplib goes to ABI 4, crxfast to ABI 2. Magpie migrates in the same programme; there is no
  compatibility shim for the old ABIs.
- **Home:** a new small repository, `imgcore`, next to `sharplib` and `crxfast`. No git submodules. The libraries
  pull it with CMake `FetchContent` at a pinned commit; `FETCHCONTENT_SOURCE_DIR_IMGCORE` points a build at a local
  checkout (`../imgcore`) during development. Third-party code is fetched the same way (pinned tag or URL plus
  `URL_HASH SHA256`).
- **Depth:** new shared types at every public boundary, large `.cpp` files split into modules, algorithms kept.
  Changes inside algorithms are limited to renames and comments.
- **Numerics:** the refactor itself keeps every output bit-identical. Swapping a math routine for a faster library
  (FFT, SIMD layer) may change values slightly; that is accepted, provided the difference is measured and reported
  (max abs / rel difference per output, level flips on the magpie test folders).
- **Cache:** `CACHE_V` was reset to a new series (`c1`) on 2026-10-05. It stays `c1` through this programme: magpie
  is not public, so when values change the caches are cleared and rebuilt by hand instead of bumping the version.
  No cache migration scripts are written.
- **Band becomes level:** the sharpness "band" concept is dropped; the focus rating is called a *level* everywhere,
  like the Blur Meter's levels. Same categories and thresholds, renamed throughout: row columns (`fa_band` to
  `fa_level` and the like), API fields, page text and keys, docs, and the library (`sharp_band_name` to
  `sharp_level_name`). This lands with the magpie migration (section 6), since the ABI breaks there anyway.
- **Test data is local:** the test sets are copied to local disk under `$MAGPIE_DATA/testsets/` (`f300`, 300 CR3s
  from the R5 Mark II card; `f100`, links to its first 100), so work continues with the cards and SSDs
  disconnected. The pan bursts are already local in the burst-copies folder. Both stay read only.

## 1. imgcore: core types (approach 1, shared C types passed by pointer)

C header `imgcore/imgcore.h`:

- `ic_image`: `void *data`, `int32_t width`, `int32_t height`, `ptrdiff_t stride` (in elements, negative allowed for
  bottom-up images), `ic_pixel pixel` (`IC_U8`, `IC_U16`, `IC_F32`), `ic_layout layout` (`IC_GREY`, `IC_RGB8`,
  `IC_CFA_RGGB`, …). An image is a view; it never owns its data.
- `ic_box`: `x0, y0, x1, y1`, half-open, everywhere. sharplib's inclusive boxes change to this.
- `ic_status`: `IC_OK`, `IC_E_ARG`, `IC_E_NOMEM`, `IC_E_SMALL`, `IC_E_IO`, `IC_E_FORMAT`, `IC_E_DECODE`,
  `IC_E_INTERNAL`. Every export returns `ic_status` (or a value plus a status out-parameter where a value return
  reads better). Each library exports `<lib>_last_error()`, a per-thread message, built on the shared
  implementation in imgcore.
- **Threads:** a `threads` argument means 0 = automatic (all cores, capped where a call caps today), 1 = caller
  thread only, n = up to n. One pool implementation (today's `par.h`) for both libraries, deployed as a persistent
  pool per process: created on first use, its workers kept and reused by every call instead of threads started per
  call.
- **Versioning:** `<lib>_abi_version()` (sharplib 4, crxfast 2) and `<lib>_struct_size(id)` for every public
  struct. The eight per-module version functions of sharplib go. Optional features are still probed by symbol
  presence (`hasattr` in magpie).
- **Ownership:** the caller allocates outputs whose size is known in advance. Data-dependent outputs come back in a
  result handle released by one `<lib>_free_*` function; no bare `malloc` pointers cross the ABI.

Header-only C++ layer `imgcore/imgcore.hpp`: `ImageView<T>` (typed view over `ic_image`, bounds-checked in debug
builds), `Box`, the thread pool, ISA dispatch helpers, and `api_guard` (catches exceptions at the C boundary, sets
`last_error`, returns a status).

CMake: an `INTERFACE` target `imgcore::imgcore` and a function `imgcore_strict_fp(target)` that sets
`-ffp-contract=off` (GCC, Clang) or `/fp:precise` (MSVC). Consumers get it with `FetchContent_Declare(imgcore
GIT_REPOSITORY ... GIT_TAG <commit>)` and `FetchContent_MakeAvailable(imgcore)`.

## 2. Module layout

Splits follow the existing section comments. Each public domain gets a small header; the umbrella header includes
them all.

**crxfast** (`src/crxfast.cpp`, 3237 lines) becomes:

- `io` (file access, read-ahead), `bitstream`, `linedec` (Golomb and line decoders), `wavelet` (inverse 5/3, kept
  as derived from LibRaw with its notice), `qstep`, `header` (image and subband descriptors), `plane` (per-plane
  jobs, prefetch), `api` (exports only).

**sharplib:**

- `sharp.cpp` (1748) into `measure` (box features), `model` (classify, levels), `cr3`, `api`.
- `subject.cpp` (1981) into `finder`, `seeded`, `hybrid`, `dfx`.
- `pdiff.cpp` (1130), `klt.cpp` (1077), `jpeg_luma.cpp` (1043): each into a core and an API wrapper.
- Public headers `include/sharp/<domain>.h`; `sharp.h` includes them.
- Every export is a thin wrapper: convert `ic_*` arguments, call the core inside `api_guard`.

## 3. Code formatting

- `imgcore` holds the canonical `.clang-format` (today's sharplib style: 4-space indent, 120 columns, function
  braces on their own line). sharplib and crxfast carry a copy; the hook fails if the copy differs. crxfast gets a
  formatter for the first time. Vendored or upstream-derived code (`third_party`, the LibRaw-derived wavelet if its
  layout must stay comparable) carries `DisableFormat: true`.
- The pre-commit hook (the Python hook from sharplib and magpie) goes into all three repositories. It checks the
  staged files only and blocks an unformatted commit, printing the fix command. The user enables it with
  `python tools/install_hooks.py`; agents never change git config.
- Agents run the formatters on changed files before every commit.
- The first commit in each library repository is a format-only commit with no logic change, verified by the parity
  checks (section 5).

## 4. Faster libraries

Each candidate is measured with microbenchmarks (minutes, not hours) and then run through the parity checks. It goes
in when it is clearly faster or makes the code simpler. A value-changing candidate goes in with its measured
difference; caches are cleared by hand (see Decisions).

- **Drop LibRaw from crxfast.** LibRaw is used only to parse the CR3 container (about 3 ms per open, plus a full
  LibRaw build). A small CR3 box parser in `header` replaces it. Pixels stay identical; open gets faster and the
  build smaller.
- **Google Highway** (Apache-2.0) replaces the hand-written vector type `VF`, the per-ISA source files
  (`kernels_*`, `denoise_*`, `rawfeat_*`, `vecops_*`) and the dispatch code. It provides runtime dispatch over
  scalar, AVX2, AVX-512 and NEON. The per-lane arithmetic stays the same, so bit-identity is expected; any
  difference is measured. Largest readability gain.
- **FFT:** pocketfft against DUCC0 (its successor, GPL-2.0-or-later) and PFFFT (BSD). Used by RAW features, motion
  and defocus. Last-bit differences are expected and accepted per the Decisions.
- **JPEG:** turbojpeg stays. Magpie's separate `tjdec` decode moves into sharplib so a preview is decoded once per
  frame and shared.
- **mimalloc** (MIT): only if a profile shows allocation cost in KLT, Pan Diff or the subject finder.
- **Kept:** the thread pool (`par.h`) and `maxflow.h`.

## 5. Parity checks

- **Reference outputs first.** Before any refactor commit, a small input set drawn from the local test sets
  (`$MAGPIE_DATA/testsets/`, plus a few JPEGs) is run through every export of the current sharplib and crxfast.
  Hashes and small result files go to `$MAGPIE_DATA/parity/`, never into a repository.
- **`tools/parity.py` in each library** re-runs the set on a new build and compares byte for byte: sharplib
  features, debug maps, masks, KLT, Pan Diff, defocus; crxfast window and full decodes. It runs at every ISA level
  (scalar, AVX2, AVX-512). It builds on `tools/pdiff_parity.py` (sharplib) and `tools/compare_crops.py`,
  `tools/window_all.py` (crxfast).
- **Existing tests** (`sharplib/tests/*.cpp`) move to the new API and must pass.
- **Magpie end to end:** `af_field.py` on `$MAGPIE_DATA/testsets/f100` before and after; `frames.csv` identical
  except the timing columns (`raw_ms`, `lib_ms`) and, after the rename, the band-to-level column names.
- Every refactor commit passes these checks. A library swap that changes values reports its difference instead and
  lands on its own branch.

## 6. Magpie migration

- New `field/imgapi.py`: ctypes mirrors of `ic_image`, `ic_box`, `ic_status`, a `view(ndarray)` helper, the
  `last_error` lookup and the struct-size checks.
- The bindings move onto it: `cppbox.py`, `fastbox.py`, `denoise.py`, `defocus.py`, `rawfeat_cpp.py`,
  `rawcrop.py` (the crxfast binding), `motion.py`, `subject_cpu.py`, `track.py`, and `crxfast/python/crxfast.py`
  in the crxfast repository. Hand-copied struct mirrors go; size checks stay.
- Startup checks `sharp_abi_version() == 4` and `crxfast_abi_version() == 2`; the error and build commands are
  updated.
- The band-to-level rename (see Decisions) in the same change.
- **`launch.py` downloads everything required.** When `sharplib` or `crxfast` is missing next to magpie, it clones
  it from its git remote (configurable); CMake's `FetchContent` then pulls imgcore and every third-party dependency
  at pinned versions. Once fetched, builds run offline (`FETCHCONTENT_UPDATES_DISCONNECTED`). No submodules
  anywhere.
- Docs updated in the same change: CLAUDE.md "Relation to sharplib" and the probes, `docs/getting-started/INSTALL.md`,
  `CONFIGURATION.md`, `docs/viewer/ALGORITHMS.md` (names and switches only).

## 7. Viewer UI polish

Part of the magpie side of the programme, on its own branch after the migration, so UI changes never mix with ABI
changes. Goals:

- **Less clutter:** hide controls and readouts that are not needed for rating; keep them reachable (settings, a
  details panel, or a key). Default view shows the image, the level and the rating controls.
- **Icons where possible:** text labels and badges become icons with a tooltip wherever an icon reads at a glance.
- **Boxes and outlines:** one consistent drawing style for the AF box, subject box, tracker box and mask outline
  (stroke width, colour per kind, visibility rules at fit and zoomed), smooth transitions between frames.
- **No flicker:** the open image must not flicker while rows update or subject detection and tracking run. Today it
  does; this one is fixed now, ahead of the programme, on its own branch (`no-flicker`).
- **Full-screen mode:** the browser Fullscreen API, toggled by a key and a button; the image fills the screen and
  the overlays reduce to the essentials.
- Behaviour polish found along the way (hover states, focus handling, consistent key hints).

The detailed UI design (what is hidden, what each overlay looks like) gets its own short design pass with mockups
before implementation, because it is visual and the choices are the user's.

## 8. Rollout

One branch per step; each merges only after its checks pass.

1. Create `imgcore`: header, C++ layer, CMake target, `.clang-format`, hook.
2. Format-only commits in sharplib and crxfast; record the reference outputs.
3. crxfast on imgcore, split, ABI 2. Replacing LibRaw's container parsing is a separate commit.
4. sharplib on imgcore, split, ABI 4.
5. Magpie migration onto both (CR3 decode, viewer, field CLI).
6. Library candidates (Highway, FFT, mimalloc), one branch each, with measured speed and value differences.
7. Viewer UI polish (section 7), after its design pass.

Steps 3 and 4 can run in parallel. Magpie keeps working against the old library builds until step 5.

## Risks

- **Highway bit-identity:** if Highway's operations do not reproduce today's lane arithmetic exactly, the
  difference is measured and accepted per the Decisions; `CACHE_V` stays `c1`.
- **Windows:** out of scope for now. Code keeps portable constructs (`imgcore_strict_fp` keeps its MSVC branch),
  but nothing is built or verified on Windows; that is a separate effort.
- **Downloads:** first builds need network access for `git clone` and `FetchContent`; `launch.py` reports which
  download failed and how to retry.
