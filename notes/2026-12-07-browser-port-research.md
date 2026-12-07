# Magpie in the browser: research before any design (2026-12-07)

Owner, for this session: "Pick up the handoff and start the research into webasm/webgpu and what it would take for us to port
this project. No questions for me for now, save them up and I'll answer them later." The handoff is
[2026-12-07-browser-port-handoff.md](2026-12-07-browser-port-handoff.md).

**Update, same day:** the owner answered the questions and the compile spike ran; see
[2026-12-07-browser-port-spike.md](2026-12-07-browser-port-spike.md).

**Status: desk research and a code audit only.** Nothing was compiled for the browser. Installing Emscripten (emsdk) was
refused by this session's permission check, so the compile spike of section 10 waits for the owner (question Q0). No
runtime code changed.

Evidence tags: **[code]** read in the tree at the commits below (path:line); **[web]** fetched on 2026-12-07 by an
Explore subagent (URL), of which magpie re-fetched the Linux WebGPU defaults, showDirectoryPicker support and Pyodide's
threading page;
**[handoff]** from the handoff, not re-checked; **[inferred]** reasoning, not measured; **[unverified]** open.
Commits: magpie 9196276, sharplib 52b411f, crxfast 20f8366, imgcore 4bf4aaa.

## 1. Short answer

What a port takes, by part:

1. **The C++ libraries are the easy part.** Every sharplib kernel family has a scalar unit, and on a target that is neither
   x86 nor ARM the dispatch already falls back to it. crxfast's AVX blocks have a plain C++ else-branch. imgcore's cpuid is
   behind an x86 guard. File access in crxfast is a three-function pread layer. So a scalar wasm build should need only build
   flags and a small I/O shim [code, inferred until compiled]. Speed relative to AVX-512 is the unknown that the spike must
   measure.
2. **The score is Python-only, so a browser build needs that Python in some form.** The chain that turns readings into S
   (Level v3, merged, the RAW step, diffraction, optics, Frame Noise, Empty Target, cutoff, cppmodel) is about 1,800 code
   lines of Python, or about 2,400 with its pandas driver and the burst summaries, with no native twin in use [code]. One input to S, the Noise Range Floor, draws numpy random numbers; it can become a constant
   table (section 3.3).
3. **The server becomes the hard part.** af_viewer.py has 9,100 lines with 61 routes, 43 threading sites, a process pool,
   timers, sqlite, subprocesses (exiftool, ffmpeg, git, a folder dialog) and http.server. None of that runs in a browser as
   written, whichever stack is chosen [code].
4. **The page can stay almost as it is, behind a Service Worker.** It reaches the server through fetch on /api/*, but also
   through image src attributes, link downloads and page navigations (section 2). A Service Worker that answers /api/* from
   a Web Worker engine would keep the 17,200-line page nearly untouched; an in-page fetch router alone would miss the images
   [code for the call sites; inferred for the design].
5. **Threads are not needed for the analysis.** Today each pool worker runs crxfast single-threaded
   (field/rawgate.py:161, MAGPIE_CANON_RAW_THREADS default 1) [code]. N Web Workers, each with its own single-threaded wasm
   instance, reproduce that model without SharedArrayBuffer. Only the multi-threaded onnxruntime-web CPU fallback needs
   cross-origin isolation [web; section 5].
6. **The platform splits by browser.**
   - Folder access with a remembered handle: Chromium only.
   - WebGPU: on by default in Chrome on Windows and macOS. On Linux, by default only for Intel Gen12+ and NVIDIA on
     Wayland, so the owner's AMD iGPU under Linux needs a flag.
   - Memory64 and relaxed SIMD: none in Safari.

   [web; section 5]
7. **Numbers will not be bit-identical to native without extra work.** The element-wise arithmetic can be identical.
   Library maths (exp, log, pow) differs between musl (Emscripten), glibc and MSVC. SIMD reductions differ in order.
   Today's rules already let reductions differ across ISA paths within tolerances, and the cache key carries no ISA tag
   [code; section 6].
8. **The ground-truth gate can run the browser engine.** The wasm engine runs under Node with read-only file access, so a
   parity harness can score the same RAWs as the Python gate and feed validate.py [inferred; section 9].

## 2. The page-to-server seam (measured)

Script: magpie-data/browser-port/scripts/seam.py (not tracked). It lists the /api string literals in af_viewer.py and in
every page, then compares the sets.

- **Server:** 61 distinct /api routes (af_viewer.py do_GET 5660, do_POST 5663). /api/pair/* is a prefix dispatched to
  get_pair / post_pair (af_viewer.py:5757, 6122), with 21 sub-routes used by pairs.html.
- **Pages:** each page's /api literals:

  | Page | /api literals |
  |---|---|
  | index.html | 54 |
  | pairs.html | 22 (21 pair routes and /api) |
  | log.html | 2 |
  | anchor.html | 2 |

  index.html also builds URLs at run time with url(kind, file) for thumb, prvw, full, exif and blur. Its fetch helpers are
  getJSON (index.html:7537) and the POST wrappers at 7972, 12366 and 13387. No EventSource, WebSocket or Worker is used.
  The page polls /api/status every 700 ms (ARCHITECTURE.md, Request flow).
- **Server routes that no page literal names:**
  - libview/atlas and libview/img: inferred to be built at run time, not traced.
  - scale/swatch.
  - root/prepare/cancel.
  - thumb, exif and blur: these go through url().
- **anchor.html calls /api/state, which af_viewer.py does not serve.** It belongs to another server (unverified which).

- **Requests that bypass fetch** [code]:
  - Image src: index.html:8896 (im.src = u), 16832 (img.src = src), 16857 (url('thumb', ...)), the swatch img tags at
    13466, and pairs.html:1188 (im.src = '/api/pair/img?...').
  - Downloads and navigations: index.html:16044 (a.download), 16141 (location.href to pairs.html), 16142
    (window.open('/log.html')), and pairs.html:2020 (location.href to /api/pair/fit?format=csv).

So the contract is about 82 request types over JSON and image bytes. A port can keep it as is, but only a Service Worker
sees the image loads and navigations. A fetch router inside the page would need those call sites rewritten to fetch plus
Blob URLs [inferred].

## 3. The Python runtime: what would have to move

Source: an 84-row module inventory by an Explore agent (read-only, with path:line witnesses), kept in
[2026-12-07-browser-port-python-inventory.md](2026-12-07-browser-port-python-inventory.md). I re-checked the lines that
the conclusions below rest on; the summary follows.

### 3.1 By role

| Role | Main modules | What it does in Python |
|---|---|---|
| HTTP and orchestration | af_viewer.py (9,100), af_field.py, field/workload.py, trackjob.py | Routes, Store, ElasticPool process pool, timers. Glue only. |
| Score chain | levelv3, merged, rawgate (score part), diffraction, framenoise, emptytarget, cutofflib, optics, cppmodel, score_target, burst | Python-only formulas that reach S (3.2). |
| Bindings | cppbox, imgapi, rawfeat_cpp, rgdlib, subject_cpu, submeasure, fastbox, native, tjdec, fastmeta, afring, ... | ctypes marshalling into 6 native libraries: libsharp, libcrxfast, libfocuskern, libboxkern, libturbojpeg, libc (mallopt only). |
| Frame-path numerics still in numpy | rawcrop.noise_patches (Noise Range Floor), rawedge.read_numpy (masked RAW Edge Width), rawgate.plane_means and plane_mask, bandladder (Burst Octaves, advisory) | Live, on the frame path. |
| Feature numerics in numpy | pairs.py (3,787 lines, the heaviest: FFT, NCC, wavelet shrink, Newton fits), track.py, libview.py, blurscale.py, aliasmap.py, motion.py | Pair Rating, tracking, Library View, scale swatches. |
| Detector | subject.py, parts.py, det_backend.py | onnxruntime or ncnn; numpy letterbox, NMS and mask decode. |
| State and IO | ratings_db (sqlite3), sessionlog, cachematch, viewer_registry; cache.json and many JSON or CSV files | Section 3.4. |
| External programs | meta.py and readout.py (exiftool), cr3compat.py (ffmpeg, HDR PQ only), debugpack.py (git), af_viewer.py:1375 (folder dialog) | None can run in a browser. |
| rawpy | orf.py, rawcrop.py, rawfeat.py, rawfeat_cpp.py, debugpack.py | ORF develop, EOS RP two-tile CRX, Library View RAW switch. |

### 3.2 The score chain is Python-only

The chain is field/rawgate.py score_frames (904), then merged.burst_explain (577), then levelv3.level_of (353). Sizes are
code lines from an AST count by the agent [code, counts unverified by me]:

| Module | Code lines |
|---|---|
| levelv3 | 351 |
| merged | 463 |
| rawgate 679-1049 | 284 |
| diffraction | 126 |
| optics | 93 |
| framenoise (slope chain) | 98 |
| emptytarget.decide | 47 |
| cutofflib.raw_cut | 34 |
| cppmodel (classify mirrors sharp.cpp; the rest is Python only) | 309 |
| score_target, a pandas driver | 186 |
| burst | 401 |

sharplib has a sharp_fusion_score_burst, but at merged14 / CADG. It is stale and nothing binds it.

The chain uses library maths: math.exp in cppmodel.py:150 and 417, np.exp in levelv3.py:181 and 290 and in merged.py:551
and 786 [code]. Its own erf (levelv3.py:181) is a polynomial times exp.

### 3.3 The numpy random generator in the Noise Range Floor

field/rawcrop.py:937-995, noise_patches:
- It seeds np.random.default_rng(20261027).
- It draws standard_normal(float32) in a fixed order of shapes: per level of NRF_V, per Bayer plane.
- It scales each draw by the frame's own noise sd.

The floor feeds the stored Box Edges reading through cppbox.measure_u8_2p range_floor [code]. Because the seed, the shapes
and the order never change, **the unit-normal field is the same for every frame**. It can ship as a constant float32 table,
dumped once from numpy, and stay bit-identical to numpy draws without porting numpy's PCG64 and ziggurat [inferred from
the code; check by dumping and comparing].

### 3.4 Files and state the browser must replace

- **Reads by path:**
  - CR3 headers via os.pread (field/cr3.py:23-60).
  - The RAW via crxfast_open(path) (rawcrop.py:359).
  - Metadata via crxfast_read_meta_path (fastmeta.py:145). A _buf variant exists at :149.
  - The AF ring via crxfast_af_history_path.
  - Folder scans via os.scandir and os.walk.

  [code]
- **Writes, all under the state folder:**
  - cache.json, regdetail-*.json, tracked.json.
  - ratings_user.csv, ratings_user.sqlite and its backups.
  - culls.csv, marks.json, motion_anchors.json, workers.json, config.json, picks.csv.
  - Session logs, the motion and pairscore caches, the pairs .npz, the ORF preview cache, the debug zip, prepared previews.

  Cull copies are written to a user-chosen copy folder (af_viewer.py:1701, exclusive create) [code].
- **Cache key:** CACHE_V:ABSPATH:SIZE:MTIME (af_viewer.py:551). CACHE_V is 'c32' plus the shrink, Box Edges gate and
  Border Taper tags (af_field.py:67-69), with no library, ABI or ISA tag [code]. A browser has no absolute path for a picked
  file. The key would become a root-relative path plus size and lastModified, or a content hash [inferred].

## 4. The native libraries under WebAssembly (static scan, not compiled)

Each item is from a read-only scan by code-io, with the lines a conclusion rests on re-read by me.

- **Scalar paths exist everywhere.**
  - sharplib's seven per-ISA families (kernels, vecops, denoise, ptrack_ops, rawcross, rawedge, rawfeat) each have a
    *_scalar.cpp unit.
  - The dispatch (api_measure.cpp:65-68, denoise.cpp:19-25, rawedge.cpp:236-242) picks AVX only under SHARP_HAVE_X86, which
    CMake sets (CMakeLists.txt:85), and otherwise uses the scalar table.
  - simd.h defaults SHARP_ISA_LEVEL to 0 (simd.h:22-23).
- **crxfast SIMD:** linedec.cpp guards its AVX2 and AVX-512 blocks with #if __AVX2__ / __AVX512F__ and has #else branches
  (linedec.cpp:422-472, 773-854) [code, re-read]. cpucheck.cpp uses __builtin_cpu_supports [code], which needs an x86
  guard or a stub on wasm [inferred]. The CMake default -march=native (CMakeLists.txt:111-133) must be off for wasm.
- **imgcore:** cpuid and xgetbv sit behind an x86 guard (isa.hpp:6-11, 43). pool.hpp uses std::thread and
  condition_variable (pool.hpp:22-63) and is used by sharplib (api_measure.cpp:683) and crxfast (viewpass.cpp:382 and
  others). A build without -pthread needs pool size 1, or a compile switch that runs parallel_for inline [inferred].
- **pocketfft** (vendored, header-only) includes pthread.h and uses std::thread and pthread_atfork
  (pocketfft_hdronly.h:90, 808, 957). Its upstream switch POCKETFFT_NO_MULTITHREADING removes these [unverified that the
  vendored copy has it].
- **File I/O:** crxfast reads through crx_fopen, crx_fsize and crx_pread (crxfast/src/io.cpp, POSIX and Win32 variants)
  [code, re-read]. A wasm variant can read an Emscripten FS mount (WORKERFS over a File, read-only, no full copy [web]) or a
  JS callback. Every public crxfast entry point takes a path (crxfast.h:119, ctmd.h:83-85, afring.h:173, meta.h:65), except
  the meta _buf variant used by fastmeta.py:149. sharplib's cr3_read_jpeg uses fopen (cr3.cpp:160-162). Its JPEG front end
  decodes from memory (jpeg.cpp:64).
- **Exceptions:** crxfast throws inside and catches at the C ABI through crx_api, which is noexcept (internal.h:81).
  Emscripten needs wasm exception handling (-fwasm-exceptions) [inferred].
- **setjmp/longjmp:** crxfast/src/jpeg.cpp:126 and 163 use them for libjpeg errors (Emscripten supports these with wasm
  exception handling) [inferred].
- **Dependencies:**
  - libjpeg-turbo: sharplib's JPEG and CR3 front ends; crxfast's optional JPEG encoder; field/tjdec.py.
  - LibRaw only for crxfast's reference tool.
  - Two more native libraries in magpie: field/native libfocuskern and libboxkern.

  A browser build needs libjpeg-turbo compiled to wasm, or the browser's own decoder (section 5).
- **Licences:** crxfast is LGPL-2.1-only, derived from LibRaw's crx.cpp (crxfast/NOTICE.md). sharplib and magpie are
  GPL-3.0-or-later. Linking all of it into one wasm module raises the LGPL relinking terms; keeping crxfast as its own wasm
  module avoids the question [inferred; not legal advice].
- **The earlier one-library attempt was reverted.** The facade and monolib saved about 0 ms a frame, LTO saved nothing, and
  the owner reverted it as "not worth it to keep the extra complexity" (magpie-data/native-port/LEDGER.md:91-92). A wasm
  build can still link the libraries as separate modules or as one static link. It is a build choice, not a return of the
  facade API.
- **field/native** (libfocuskern, libboxkern; the RAW Box luma runs in fk_luma_mhc_u16) has no intrinsics, threads or
  OpenMP. Its CMake option FOCUSKERN_NATIVE defaults to -march=native (field/native/CMakeLists.txt:12, 24) and must be off
  for wasm [code].
- **Measured native speed.** All figures are on the bif set (116 frames, taskset -c 0-3). None was re-measured at today's
  c32 / merged38.
  - 123.7 ms/frame at 1432c6f (LEDGER.md:56-58).
  - 120.4 ms/frame after the JPEG route was retired (c30, 2026-10-27; STATUS.md Speed).
  - 10.70 s for the folder with -j 4; about 4.9 s on all 32 CPUs (2026-10-29; STATUS.md Speed).
  - About 94 % of the first pass runs inside the native libraries (py-spy, 2026-10-26).
  - Shares by py-spy: Box Edges 36 %, the RAW window decode 25 %, the JPEG decode 10 %. STATUS.md also calls the CR3 decode
    "about 36 % of cycles". The two are separate measurements and are not reconciled here.
  - Each pool worker holds about 280 MB (STATUS.md Speed).

## 5. Browser platform facts (fetched 2026-12-07)

| Topic | Fact | Source |
|---|---|---|
| Threads | SharedArrayBuffer needs a secure context and cross-origin isolation (COOP and COEP headers); localhost is a secure context but still needs the headers; file:// gets no isolation (Firefox bug, unconfirmed for Chrome) | developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Global_Objects/SharedArrayBuffer; .../Web/Security/Secure_Contexts; bugzilla.mozilla.org/show_bug.cgi?id=1871765 |
| SIMD128 | Chrome and Edge 91, Firefox 89, Safari 16.4 | caniuse.com/wasm-simd |
| Relaxed SIMD | Chrome 114+, Firefox 146+, no Safari | caniuse.com/wf-wasm-simd-relaxed |
| Intrinsics | Emscripten emulates SSE to AVX2 on SIMD128, with 256-bit operations as two 128-bit ones; no AVX-512; NEON only the 128-bit q forms cleanly; FMA becomes multiply plus add without relaxed SIMD | emscripten.org/docs/porting/simd.html |
| Memory | wasm32 maximum 4 GB, Emscripten default 2 GB; memory64 in Chrome 133+ and Firefox 134+, not Safari; memory64 costs 10 % to over 100 % | v8.dev/blog/4gb-wasm-memory; caniuse.com/wf-wasm-memory64; spidermonkey.dev/blog/2025/01/15/is-memory64-actually-worth-using.html |
| Folder access | showDirectoryPicker in Chrome and Edge 86+ only (not Firefox, not Safari); read mode is the default; handles persist in IndexedDB with "Allow on every visit" since Chrome 122; webkitdirectory input works everywhere but gives a one-shot file list | caniuse.com/mdn-api_window_showdirectorypicker; developer.chrome.com/blog/persistent-permissions-for-the-file-system-access-api; caniuse.com/input-file-directory |
| Private storage | OPFS is Baseline; quotas: Chrome up to 60 % of disk, Firefox 10 % or 10 GiB best effort, Safari about 60 % with 7-day eviction of script-written data without user interaction | developer.mozilla.org/en-US/docs/Web/API/Storage_API/Storage_quotas_and_eviction_criteria |
| Large files | WORKERFS reads File slices through FileReaderSync in a worker, without copying the whole file | emscripten.org/docs/api_reference/Filesystem-API.html |
| Pyodide | 314.0.8 (2026-11-13), Python 3.14, numpy 2.4.6, Pillow, pandas, scipy; threading and multiprocessing do not work; ctypes into an Emscripten side module is documented only in a blog post | pyodide.org/en/stable/project/changelog.html; pyodide.org/en/stable/usage/wasm-constraints.html; yosefk.com/blog/enabling-c-threads-in-a-python-wasm-environment.html |
| onnxruntime-web | WebGPU EP is the recommended path since 1.29 (WebGL deprecated); the wasm CPU EP is multi-threaded only when crossOriginIsolated; model limit 2 GB per protobuf; caching via the Cache API, OPFS or IndexedDB | newreleases.io/project/npm/onnxruntime-web/release/1.29.0; onnxruntime.ai/docs/tutorials/web/env-flags-and-session-options.html; onnxruntime.ai/docs/tutorials/web/large-models.html |
| YOLO in browser | on an Apple M4: YOLO11n-seg 19.8 ms with WebGPU, 66 ms on the wasm CPU EP; YOLO26x-seg 285 ms and 1,699 ms; no figure for yolo11m-seg | unpkg.com/@ultralytics/yolo/README.md |
| WebGPU | Chromium on Windows, macOS and ChromeOS since 113, Android since 121; Linux only Intel Gen12+ (144) and NVIDIA on Wayland (147-148) by default, others behind a flag; Firefox on Windows 141, Apple Silicon 145; Safari 26 | github.com/gpuweb/gpuweb/wiki/Implementation-Status (edited 2026-10-02) |
| WebNN | origin trial ended 2026-08-11, behind a flag, no intent to ship | github.com/webmachinelearning/webnn/issues/964 |
| RAW in wasm | LibRaw (LGPL-2.1 or CDDL-1.0) supports CR3 and the EOS RP; wasm wrappers exist (libraw-wasm, @colorhythm/libraw-wasm) but CR3 is unconfirmed; FlashRaw (Rust, MIT/Apache) claims CR3 including C-RAW | libraw.org/supported-cameras; github.com/ybouane/libraw-wasm; github.com/ybouane/flashraw |
| YOLO licence | Ultralytics: trained models are AGPL-3.0 by default; GNU FAQ: GPLv3 and AGPLv3 modules may be combined, with the AGPL network-source duty on the whole | ultralytics.com/license; gnu.org/licenses/gpl-faq.html |
| JPEG | ImageDecoder in Chrome 94 and Firefox 133, Safari only in a Technology Preview; createImageBitmap with a crop rectangle is Baseline (whether it avoids a full decode is unconfirmed) | caniuse.com/mdn-api_imagedecoder; developer.mozilla.org/en-US/docs/Web/API/Window/createImageBitmap |
| Libm | worst-case error of exp, log and pow: glibc and musl about 0.51 ulp each (pow 0.523 against 0.525); MSVC pow 91 ulp | homepages.loria.fr/PZimmermann/papers/glibc242.pdf |

No published benchmark of wasm SIMD against AVX2 or AVX-512 was found. The general study found wasm 45-55 % slower than
native on SPEC, with peaks of 2-2.5x (arxiv.org/abs/1901.09056, 2019). The spike has to measure our kernels.

## 6. Numerical identity: what can match and what cannot

- **Element-wise float arithmetic** (+, -, *, /, sqrt) is IEEE in wasm, so it can match native scalar bit for bit. This
  needs -ffp-contract=off kept and no relaxed SIMD [web: WebAssembly design Nondeterminism.md; inferred for our code].
- **CRX decode is integer work**, so it should be bit-identical. That is the first check of the spike.
- **Library maths:** Emscripten uses musl. Native Linux uses glibc, and Windows uses MSVC's CRT, whose pow is far less
  exact. Equal worst cases do not prove equal output, so expect last-ulp differences in exp, log and pow [web]. These
  already exist between the Linux and Windows builds today [inferred].
- **SIMD reductions:** sharplib's rule makes element-wise results bit-identical across ISA paths and lets reductions differ
  within tolerances: isa_test.cpp:8 says bit for bit except correlations (1e-4 relative); sharp_test.cpp uses 1e-3 to 1e-6
  [code]. A SIMD128 path, or Emscripten's AVX2 emulation, would be one more ISA path under the same rule.
- **The cache key holds no ISA tag** (CACHE_V:ABSPATH:SIZE:MTIME), so caches made on AVX2 and AVX-512 machines already
  store values that differ within tolerance under one key [code].
- **Python formulas** rewritten in TS or C++ meet two differences:
  - JS Math.exp and Math.pow are not glibc's.
  - numpy sums pairwise.

  A rewrite needs a parity rule (bit-identical, within a tolerance, or same level), not an assumption [inferred].
- **Threshold amplification:** small drifts matter where a reading crosses a threshold:
  - the Noise Range Floor gate per pixel;
  - the 0.40 px RAW Edge Width floor;
  - the PIN guard, at c_zc < 0.5;
  - the level band edges.

  A parity run must report the frames that change level, not only the mean difference [inferred].

## 7. Stack options (laid out; the choice is the owner's)

| | O1 Pyodide | O2 TS + wasm C++ | O3 C++ engine first, then TS shell | O4 Keep a local engine |
|---|---|---|---|---|
| What runs in the browser | Python runtime in Pyodide (one per Web Worker); libraries as wasm side modules through ctypes | The page plus a TS (or plain JS) engine; the libraries in wasm; score chain and orchestration rewritten in TS | Score chain, Noise Range Floor, masked RAW Edge Width and frame orchestration moved into sharplib, used by the native app too; the browser gets a thin JS shell | Page in the browser, af_viewer.py as now (Tauri or Electron packaging optional) |
| Rewrite | af_viewer server, threads, pool, sqlite and subprocesses reworked for Pyodide; the numerics stay | Server logic (about 9k lines) plus the score chain (about 1.8k to 2.4k) plus the features chosen for v1, in TS | About 1.8k lines of Python formulas to C++ (checked natively with the existing gate), then the JS shell and router | None |
| Score parity | numpy kept, libm differs; closest to native | New implementation; needs a parity rule and harness | Proven natively first, with the existing Python gate, before any browser work | Same as today |
| Speed | Pyodide glue 3-5x slower (undated claim); several Pyodide copies in memory; ctypes into wasm side modules is not officially supported | Best | Best; native gains too (fewer ctypes round trips) | Native |
| Risks | Unofficial ctypes path; no threads; size and start-up; still needs a big server rewrite | Two implementations of the score until the native app goes; drift | Close to the reverted monolib in spirit (owner: "not worth the extra complexity"); the reason now is portability, not speed | Not "fully from the browser" |
| Fits "as little Python as possible" (owner, 2026-10-26) | No | Yes | Yes | No |

**My lean (magpie's, not a decision):** O3, then O2's shell.
- Moving the frame-path formulas into sharplib lets the existing Python gate prove parity on the native app before any
  browser work.
- The browser then needs only orchestration and UI glue.
- Pyodide fails on threads and ctypes, and still needs most of the server rewrite.

Under O3, a numeric change to the score lands in C++ (sharplib) with a Python mirror until the native app switches over.
That doubles the review load for a while.

## 8. Design points that hold for any browser stack

- **Workers:** N dedicated Web Workers, each with one single-threaded wasm instance and one frame at a time. A File (from a
  directory handle) can be sent to a worker. This needs no COOP/COEP [inferred, matches today's one-thread workers].
  Memory per worker is about 280 MB native today; whether 6-8 such workers fit in one tab is unverified.
- **Engine boundary:** keep the /api/* contract and answer it with a Service Worker, which also sees the image src loads and
  navigations of section 2. This keeps index.html and pairs.html nearly unchanged and lets the native server and the
  browser engine share the page. A Service Worker needs a secure context (localhost or HTTPS) and is not available on
  file:// [inferred; unverified on file://].
- **Folder access:** showDirectoryPicker in read mode (Chromium), with handles kept in IndexedDB. Other browsers fall back
  to a webkitdirectory pick each session. The read-only rule holds by construction in read mode. Cull copies need a
  separate readwrite handle on the copy folder only.
- **State:** OPFS or IndexedDB in the browser (cache rows, tracked boxes, marks), with an export and import of the ratings
  CSV. Ratings are the owner's ground truth, so the page must ask for persistent storage (navigator.storage.persist) and
  offer export. Safari's 7-day eviction of script-written data is a risk [web].
- **Detector:**
  - Run it through onnxruntime-web, WebGPU first, with the wasm CPU EP as the fallback the rules require.
  - The 87 MB model is fetched once and cached (Cache API or OPFS).
  - On the owner's Linux AMD machine, WebGPU is behind a Chrome flag today [web].
  - A smaller detector would change masks, and so levels: an owner decision.
- **Image decode:** the embedded JPEG crop decode (10 % of a frame) can go through libjpeg-turbo in wasm, through sharplib's
  own crop-only luma decoder (jpeg_luma_core.cpp), or through createImageBitmap. Only the first two keep today's pixels
  [inferred].
- **External programs:** exiftool is optional (crxfast reads maker notes). ffmpeg (HDR PQ fallback), git (debug zip) and
  the folder dialog drop out or get browser equivalents.

## 9. Validating a browser build against the owner's labels

The gate today is Python: mh_truth.py gate, analysis-scripts/pairval/validate.py and levelcheck. A proposal [inferred]:

1. **Node parity harness:**
   - The wasm engine runs under Node with the RAW roots mounted read-only (NODEFS).
   - It scores the same frame lists as the native runtime at the same commit.
   - It writes one row per frame.
   - A script compares the rows with the native rows: decode bit-identical, readings within the isa_test tolerances, S
     differences, and every level change listed.
2. **Gate on the browser scores:** validate.py takes the wasm engine's scores, recomputed from the RAWs at the commit under
   test (not a frozen file), and fills in the Order Stability table, the level checks and the diagnostic cases as now.
3. **Browser check:** woodpecker runs headless Chrome on a small set, to show that the browser and Node give the same rows.
   This catches worker, file and storage bugs that Node cannot see.

## 10. The compile spike (pre-registered; waits for Q0)

- **Question:** does the scalar wasm build of crxfast, imgcore and sharplib compile with build-flag changes only, decode
  CR3 bit-identically, and give readings within the isa_test tolerances? What does a frame cost against native?
- **Setup:**
  - emsdk under magpie-data/browser-port/emsdk; builds in magpie-data/browser-port/build-*.
  - No pthreads. -fwasm-exceptions. -ffp-contract=off. No libjpeg-turbo at first (JPEG front end off).
  - Run in Node 26 with read-only NODEFS mounts.
- **Data:** a sample of RAW-box frames across the three ISO bands (<1600, 1600-5000, >=6400), from the diag and bif presets,
  resolved by path.
- **Measures:**
  1. Window decode: wasm against native, byte for byte.
  2. The heaviest exports on identical inputs dumped from the native run: sharp_measure_tiles_nf / measure_u8_2p (Box
     Edges), Empty Target, RAW Edge Width. Compared element-wise with native SHARP_ISA=scalar, and reductions against the
     isa_test tolerances.
  3. Single-thread ms per frame: wasm scalar against native scalar and native AVX-512. A second build with Emscripten's AVX2
     emulation (-msimd128 -mavx2 on the AVX2 units) goes in the same table.
- **Kill or redirect:**
  - A decode that is not bit-identical is a bug: stop and find it.
  - wasm scalar more than 3x slower than native scalar on the same frames: compiler or ISA trouble; look at the code
    generation before any SIMD128 work.
  - Readings outside the isa_test tolerances: name the kernel and the libm call before going on.
- **Not decided by the spike:** the stack (Q1) and the parity rule (Q2).

## 11. Rules a browser build runs into

| Rule (source) | Collision |
|---|---|
| Vendor no JavaScript or CSS (docs/RULES.md, UI) | Emscripten writes a JS loader per module; onnxruntime-web is a JS and wasm package. Either a build step makes them, or a CDN serves them (Q9). |
| Every GPU path has a CPU fallback; no GPU vendor (RULES.md, Code) | The onnxruntime-web wasm EP is the fallback. It is slow for yolo11m-seg (unmeasured) and multi-threaded only under COOP/COEP. |
| A fallback never stores other values under the same cache keys (CLAUDE.md, Relation to sharplib) | A wasm engine that differs beyond tolerance needs its own cache namespace (Q2). |
| C kernels bit-identical to numpy; -ffp-contract=off (RULES.md, sharplib CLAUDE.md) | Kept in wasm; library maths differs (section 6). |
| RAW folders and browsed roots read only (RULES.md, Data safety) | A read-mode directory handle enforces it; cull copies need a second, readwrite handle. |
| EOS RP two-tile CRX stays on rawpy (owner rule) | rawpy cannot run in a browser (Q7). |
| Camera and lens parameters from EXIF and maker notes (RULES.md) | Unchanged: crxfast reads them in wasm. |
| Concept views before any UI (RULES.md, UI) | The folder picker, storage and export UI are new: concept views first. |
| Cross-platform C (GCC, Clang, MSVC) | Emscripten (Clang) is one more compiler to keep green. |

## 12. Questions saved for the owner

- **Q0. Permission to install Emscripten.** It would be a git clone of emsdk into magpie-data/browser-port/emsdk, then
  emsdk install latest and emsdk activate latest (about 1 GB, downloaded from github.com and the Emscripten CDN). It is
  needed for the spike in section 10; the session's permission check refused it.
- **Q1. Stack:** O1 Pyodide, O2 TS plus wasm C++, O3 C++ engine first then a JS shell, or O4 keep a local engine (section 7).
- **Q2. Parity:** must browser numbers match native bit for bit, within the cross-ISA tolerances sharplib already allows,
  or only give the same level? Does a wasm engine get its own cache namespace?
- **Q3. Gate:** is the Node parity harness plus validate.py on the wasm scores (section 9) an acceptable gate for the
  browser build?
- **Q4. Native app:** does the native app (af_viewer.py, launch.py, the Windows installer) stay beside the browser build,
  or does the browser build replace it?
- **Q5. Browsers:** Chromium only (remembered folder handles, WebGPU on Windows and macOS), or also Firefox and Safari with a
  folder pick per session and no memory64?
- **Q6. Order:** the parked sharpness work (STATUS items 16 and 17, the Box Edges range correction, frame_noise2) before,
  after or alongside the port? A parity gate is easiest against a frozen model.
- **Q7. rawpy paths** (EOS RP two-tile CRX, ORF, the Library View RAW switch): drop them in the browser, keep them native
  only, or revisit the rule (LibRaw in wasm, LGPL or CDDL)?
- **Q8. Hosting:**
  - Options: a public static site, a local static server, or an installable PWA.
  - Threads for the detector's CPU fallback need COOP/COEP headers from the host.
  - Public hosting brings the YOLO weights' AGPL network clause.
- **Q9. The vendoring rule:** may the browser build use a build step (Emscripten glue, onnxruntime-web, a bundler or
  TypeScript), or a CDN?
- **Q10. v1 scope:** which features must the first browser build have? Candidates:
  - first pass and scoring;
  - the subject detector;
  - tracking;
  - Pair Rating (the ground-truth tool);
  - Library View;
  - motion;
  - the AF ring;
  - the debug package;
  - cull copies;
  - session logs.
- **Q11. Ratings in the browser:** browser storage with a CSV export and import, or ratings stay a file the user picks?
  Should existing native ratings be imported?
- **Q12. Detector size:** keep yolo11m-seg (87 MB download, slow without WebGPU), or test a smaller model? A smaller model
  changes masks, and so levels.
- **Q13. crxfast licence (LGPL-2.1-only)** inside a GPL-3 web app: keep it as its own wasm module? (No legal review was
  done.)

## 13. Not verified

- Nothing was compiled. Whether pocketfft, the CRX decoder and the dispatch build under Emscripten is unknown until Q0.
- wasm speed against AVX-512 on our kernels; per-tab memory limits with several workers; File.slice speed on 30-60 MB
  CR3s; how fast yolo11m-seg runs with onnxruntime-web on this machine.
- The 84-row module inventory, kept in [2026-12-07-browser-port-python-inventory.md](2026-12-07-browser-port-python-inventory.md)
  (counts by an agent's greps and AST script). I re-read only the lines cited in 3.2, 3.3 and section 4. The other agent
  reports (native scan, web facts, architecture summary) are kept with the bulk data in browser-port/agent-*.md.
- Which server serves anchor.html's /api/state; the run-time URLs of libview/atlas and libview/img.
- Whether the vendored pocketfft honours POCKETFFT_NO_MULTITHREADING.
- The 13 AF-ring commits on main since the 2026-11-12 handoff (2026-11-18 to 11-24) are still unreviewed. By their messages
  they are display only, and the handoff checked that no version constant moved.
