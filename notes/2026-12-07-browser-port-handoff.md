# Handoff: Magpie in the browser (WebAssembly / WebGPU or similar)

Written 2026-12-07 for a fresh agent. The next session's focus, in the owner's words: "we'll be converting this project to
webasm/webgpu or something similar so it can be ran fully from the browser".

**Nothing has been designed, prototyped or compiled for the browser yet.** No Emscripten (or other wasm toolchain) build of any
library has been attempted. This document is an inventory and a set of pointers, not a plan. The stack choice is the owner's.

## 0. Where everything lives

Workspace root: `<workspace>` (the folder that holds `magpie/`, `sharplib/`, `crxfast/`, `imgcore/`) (strict boundary: edits only inside it, see `AGENTS.md` there).

| Repository | Role | Main at |
|---|---|---|
| `magpie/` | Python runtime (`af_viewer.py` HTTP server + `field/` package), the one-page viewer (`viewer/index.html`), research scripts | `9196276` |
| `sharplib/` | C++17 library, C ABI 4: every measurement kernel | `52b411f` |
| `crxfast/` | C++ CR3 (CRX) decoder and maker-note reader, ABI 2 | `20f8366` |
| `imgcore/` | Header library under both: image types, ISA detection, thread pool | `4bf4aaa` |

Bulk data, models, caches and builds: `magpie-data/` beside the repositories (`magpie-data/agent-env.sh` sets the `MAGPIE_*`
variables). RAW test sets: `$MAGPIE_RAWS` (read only). The offload SSD path is in `MAGPIE_OFFLOAD` (agent-env.sh); it is needed for
the card rule and part of the N set.

Read first, in this order: `magpie/docs/RULES.md`, `magpie/docs/STATUS.md`, `magpie/CLAUDE.md`, `sharplib/CLAUDE.md`,
`magpie/docs/viewer/ARCHITECTURE.md`.

## 1. Questions the owner has to answer before any design

Listed neutrally; no recommendation is made here.

1. **Target stack.** Options named so far by the owner: "webasm/webgpu or something similar". Candidates to put in front of the
   owner include: the C++ libraries compiled to wasm with the Python orchestration rewritten in JS/TS; Pyodide running the existing
   Python with the libraries compiled as wasm side modules; or a full TS/wasm rewrite. WebGPU for the detector only, or also for
   kernels. Each has different costs; the next agent should lay them out with evidence, not pick one.
2. **Numerical identity.** Must the browser build reproduce the native readings bit for bit, within a tolerance, or only the same
   levels? Today the rules require bit-identical C kernels against numpy (`-ffp-contract=off`, `/fp:precise`, cross-ISA identity
   within tolerances: `sharplib/CLAUDE.md`, "Invariants"), and every stored reading is keyed by `CACHE_V` / `GATE_V` / `MODEL_V`.
   A wasm build that differs must not store values under the same keys (`magpie/CLAUDE.md`, "Relation to sharplib").
3. **Validation.** How does the owner-label gate run against the browser build? Today it is Python only
   (`magpie/.claude/skills/magpie-harness/scripts/mh_truth.py gate`, `analysis-scripts/pairval/validate.py`,
   `analysis-scripts/levelcheck/levelcheck.py`), reading RAWs from disk through the Python runtime.
4. **Does the native app stay?** Is the browser build a replacement, or a second front end beside `af_viewer.py` + `launch.py`
   (the Windows installer target)?
5. **File access.** A browser has no folder tree: File System Access API (Chromium only), drag-and-drop, or something else. The
   viewer's state today lives in `field/_viewer/` and a ratings CSV / database (`ARCHITECTURE.md`, "Files the viewer writes").
6. **Order against the parked sharpness work** (section 6): before, after, or in parallel with the port.
7. **The rawpy paths.** "Fully from the browser" collides with the standing rule that the EOS RP's two-tile CRX layout stays on rawpy
   (LibRaw) and is not ported. rawpy also carries the ORF develop (`field/orf.py`) and the library view's RAW decode switch. Are these
   paths dropped from the browser build, kept on a native build only, or is the rule revisited? Whether a browser build of LibRaw
   exists and fits the license was not checked.

## 2. Inventory of what would have to move (measured 2026-12-07 at the commits above)

Counts are approximate (greps), there to size the job.

- **Python runtime:** 81 modules in `magpie/field/`, about 35,500 lines; `af_viewer.py` 9,100 lines with about 62 `/api/*`
  endpoints (`ARCHITECTURE.md`, "HTTP API", is the reference list); `af_field.py` 700 lines (CLI); `launch.py` 2,300 lines
  (installer / launcher, stdlib only).
- **Viewer pages:** `magpie/viewer/index.html` (one file, about 17,200 lines, no vendored JS or CSS) and three smaller pages served
  by the same server: `log.html` (Session log), `pairs.html` (Pair Rating, experimental) and `anchor.html` (about 380 lines, the
  anchor-rating page), plus `viewer/icons/`. A grep of `index.html` finds about 88 string literals starting `/api/` and `/icons/` as
  the only other prefix; URLs built at run time were not traced (section 8). The server answers `/`, `/index.html`, `/log.html`,
  `/pairs.html`, the icons and `/api/*` (`af_viewer.py`, `do_GET`, about line 5724).
- **Python dependencies** (`requirements-viewer.txt` -> `requirements-research.txt`): numpy (about 2,560 `np.` call sites in
  `field/`, heaviest `pairs.py`, `rawcrop.py`, `track.py`, `blurscale.py`), Pillow (19 modules), pandas (5), matplotlib (1),
  `concurrent.futures` (7) and `multiprocessing` (1) for the worker pool; optional rawpy (5 modules: the EOS RP two-tile CRX layout,
  ORF, the library-view RAW switch), onnxruntime (3) and ncnn (1) for the subject detector.
- **ctypes bindings:** about 27 to 29 modules in `field/` use ctypes (two greps disagree; examples: `cppbox.py`, `imgapi.py`,
  `rawfeat_cpp.py`, `framenoise.py`, `cutofflib.py`, `rawedge.py`, `fastmeta.py`, `subject_cpu.py`, `tjdec.py`, `native.py`). The
  sharplib and crxfast bindings go through `field/imgapi.py` (`IcImage`, `IcBox`, struct-size checks against `sharp_struct_size`);
  `tjdec.py` (libjpeg-turbo) and `native.py` (`libr52fa`) load their own libraries with `ctypes.CDLL`.
- **Native code:** sharplib about 26,500 lines (C++17, pocketfft, optional libjpeg-turbo); crxfast about 9,700 lines (optional
  libjpeg for its JPEG encoder; LibRaw only for a reference tool); imgcore about 500 lines (headers); `magpie/field/native/`
  (`focuskern.c`, `boxkern.c`, about 1,900 lines, built as `libr52fa`). libjpeg-turbo is also loaded directly by `field/tjdec.py`.
- **SIMD and threads:** sharplib dispatches at run time between scalar, AVX2, AVX-512 and NEON paths (`src/api_measure.cpp`,
  `SHARP_ISA`; kernels written once in `src/kernels_impl.inl` and `src/vecops_impl.inl`). There is no wasm SIMD128 path. Threading
  is `imgcore/include/imgcore/pool.hpp` plus a Python process pool; each worker runs the libraries on one thread.
- **External tools:** exiftool is optional (9 modules mention it); crxfast reads the maker notes natively (`fastmeta.py`).
- **Subject detector:** YOLO11m-seg, ONNX about 87 MB (`yolo11m-seg.onnx`), ncnn fp16 on a Vulkan GPU or INT8 on the CPU. On this
  machine `agent-env.sh` sets `MAGPIE_MODELS` to `magpie/models/` (git-ignored), which holds the ONNX, ncnn and `.pt` files: yolo11m-seg,
  yolo11n, two rtmpose models, a bird eye-pose model, resfilm_nano. (`docs/INSTALL.md` describes `$MAGPIE_DATA/_models` as the
  default when `MAGPIE_MODELS` is unset; that folder here holds only research nets under `nn/`.)

## 3. Rules that will bite a browser build

Each one is in the file named; quote it to the owner if a design breaks it.

- No vendored JavaScript or CSS (`docs/RULES.md`, UI). A CDN or a build step for the page is a decision for the owner.
- Every GPU path needs a CPU fallback; no GPU-vendor dependency (`docs/RULES.md`, Code).
- A fallback must never store other values under the same cache keys; exports whose values reach a stored reading are required, not
  optional (`magpie/CLAUDE.md`, "Relation to sharplib"; `field/cppbox.py` `REQUIRED_EXPORTS`).
- Bit-identical numerics: `-ffp-contract=off`, element-wise results identical across ISA paths, no numeric change without evidence
  (`sharplib/CLAUDE.md`, "Invariants").
- RAW folders, cards and every browsed root are read only (`docs/RULES.md`, Data safety).
- The EOS RP's two-tile CRX layout stays on rawpy; do not port it (standing owner rule).
- Show the owner concept views (an interactive HTML playground) before building any UI; every button's tip names its hotkey; one
  activity area for loading text; blind mode hides scores (`docs/RULES.md`, UI).
- One-shot scoring, rank = shown score, target ROI rules: unchanged by a port (`docs/STATUS.md`, `notes/eagle/KNOWLEDGE.md` 00.3).
- Commits: branch or worktree, never push, explicit `git add`, version bump named in the message (`docs/RULES.md`, Git).

## 4. Prior art a fresh agent will not find on its own

- **"UI controller" direction:** owner, 2026-10-26: "Let's port everything, I want as little done in python as possible, it should
  be a UI controller." The record of what moved into native code, with timings and parity checks, is `docs/STATUS.md`, section Speed
  (line about 222), and the ledger `magpie-data/native-port/LEDGER.md`. 94 % of the first pass already runs in the native libraries
  (py-spy, 2026-10-26); the largest shares are Box Edges, the RAW window decode and the JPEG decode.
- **A one-library facade was tried and reverted:** `notes/2026-10-26-imgcore-facade.md`, `notes/2026-10-27-monolib-design.md`,
  `notes/2026-10-27-monolib-dropped.md`; imgcore commits before `5ae9457` hold the removed `facade/` code. Owner: "not worth it to
  keep the extra complexity". Read why before proposing one wasm module over all three libraries.
- **WebGPU detector numbers exist, but not from a browser:** `docs/INSTALL.md` line about 239 measured the Python onnxruntime
  WebGPU provider (Vulkan on Linux): about 200 ms per 640 x 640 inference against 165 ms for ncnn. Also `notes/2026-10-06-tapir-parked.md`
  (ORT WebGPU on the iGPU, 127 ms per step). Neither is onnxruntime-web in a browser.
- **Performance work and its pitfalls:** `notes/2026-10-30-performance-handoff.md`, `notes/2026-10-29-viewer-performance-review.md`.
- **Request flow, caches, security and platform notes:** `docs/viewer/ARCHITECTURE.md` sections "Request flow", "Cache", "HTTP API",
  "Security model", "Cross-platform notes".
- **CR3 format and body differences:** `docs/CR3-COMPATIBILITY.md`; crxfast `docs/`.

## 5. State of the repositories and what this session did not review

- The last session (2026-11-11 and 12) shipped the noise-only SD fix (`GATE_V` g27, `CACHE_V` c32, track `VERSION` t37; magpie merge
  `703918d`, sharplib merge `52b411f`) and wrote `magpie/notes/2026-11-12-session-handoff.md`.
- 13 commits landed on magpie main after that handoff (2026-11-18 to 11-24, AF ring work for the R7 and R5 Mark II, display only by
  their messages), and matching crxfast commits up to `20f8366`. **Not reviewed by this session.** Checked: no version constant moved
  (`tools/check_status.py` prints OK; no `CACHE_V`, `GATE_V`, `MODEL_V` or `VERSION` line in `git diff 6c40e14..HEAD` of the scoring
  modules).
- Working trees are clean except an untracked `magpie/.github/` that this session did not create (leave it alone).

## 6. Parked sharpness work (do not lose it)

Everything is in `magpie/notes/2026-11-12-session-handoff.md` and `docs/STATUS.md` open items 16 and 17: the Box Edges range
correction (synthetic evidence of a contrast-dependent under-read at high ISO), the refined Frame Noise slope (already in sharplib as
`sharp_raw_noise_frame2`, not switched on), a Box Edges line refit and one Airy definition. Two owner decisions are still open: the
gated cutoff content term G06 (its cost is the owner-sharp eye R52_1018) and the missing level-share frames (card-101 is on neither
drive, 186 frames of card-100 are missing). Whether this lands before or after the port is question 6 above.

## 7. Suggested skills

Call these with the Skill tool. The project skills load only when the session starts inside `magpie/`.

- `magpie-change` (project): the change procedure for any code in magpie, sharplib or crxfast: worktree, checks, version bumps, docs,
  second eyes, merge.
- `magpie-harness` (project): the owner-label gate and frame scoring; the reference the browser build must be validated against.
- `checkpoint` (project): a coherence review after a run of merges.
- `grill-with-docs` or `grilling`: to settle section 1 with the owner.
- `research`: for a sourced comparison of wasm toolchains, Pyodide, onnxruntime-web / WebGPU limits, File System Access support.
- `prototype`: for a throwaway spike (for example one sharplib kernel built with Emscripten and compared against native output).
- `to-spec` and then `to-tickets`: once the owner has chosen the stack.
- `frontend-design`: for the concept views the rules require before any UI change.
- `writing-for-agents`: if the port needs new agent briefs or updates to the `CLAUDE.md` files.

## 8. Not verified by this handoff

- No wasm build of any library; whether pocketfft, the CRX decoder and the AVX/NEON dispatch compile under Emscripten is unknown.
- Endpoint, module and call-site counts are greps, not an API audit.
- Whether every `/api/*` endpoint is reachable from the page (some may serve tools or tests only), and every URL the page builds at
  run time: the page-to-server seam was sized by grep, not traced.
- Whether a browser build of LibRaw / rawpy exists (question 7).
- The 13 later magpie commits and the crxfast AF ring commits were not reviewed.
