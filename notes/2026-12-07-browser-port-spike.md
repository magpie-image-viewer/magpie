# Browser port: owner answers and the first compile spike (2026-12-07)

Follows [2026-12-07-browser-port-research.md](2026-12-07-browser-port-research.md) (sections 7 and 12 there hold the
options and the questions). This note records the owner's answers, the compile spike they unlocked, and the answers to
the owner's own questions.

## 1. Owner answers (2026-12-07, verbatim)

| Q | Answer |
|---|---|
| Q0 emsdk | "Q0 - yes" |
| Q1 stack | "Whichever is faster for processing, we're gonna be dealing with huge volumes of data potentially." |
| Q2 parity | "Within tolerances" |
| Q3 gate | "I guess?" (the Node harness plus validate.py on the wasm scores) |
| Q4 native app | "Native app should stay for now" |
| Q5 browsers | "All 3, but focus on the Chromium based for now" |
| Q6 order | "What work? Probably after." (the parked sharpness work comes after the port; section 5.1 says what it is) |
| Q7 rawpy paths | "Drop them, only the new, single pane files supported" (no EOS RP two-tile CRX, no ORF, no Library View rawpy switch) |
| Q8 hosting | "Github io page hosting." |
| Q9 vendoring | "Not sure" (options in 5.2) |
| Q10 v1 scope | "Raw decoder should come first, wired to existing page view (library + focused)" |
| Q11 ratings and state | "Cookies? Local storage? What are the options? Probably local storage folder with a selection and a config in the cookies?" (options in 5.3) |
| Q12 detector | "Detectors can be parked for now. Maybe we'll store them later in the storage folder." |
| Q13 crxfast licence | "Figure out why it's 2.1-only, I think it was because we had a libraw backend that got removed eventually." (5.4) |

What follows from them:
- **Stack, partly settled.** "Whichever is faster" rules out Pyodide, which adds an interpreter on top of the same wasm
  kernels and has no threads. It does not choose where the score formulas go: JavaScript in the browser only (O2), or
  sharplib for both the browser and the native app (O3).
  - O3 is magpie's lean, not a decision. It changes the native app too, so it is the owner's call (section 6).
- **Parity rule.** A browser value counts as the same when it agrees with native within sharplib's cross-ISA tolerances
  (the spike below meets them with room to spare).
- **Hosting.** The page is a static GitHub Pages site. The analysis must not need SharedArrayBuffer, because Pages sets
  no custom headers (5.2).

## 2. What was built

Everything is out of tree in the bulk data folder (browser-port/):
- emsdk: Emscripten latest (5.x, binaryen 134).
- Build scripts: scripts/build_wasm.sh and scripts/build_driver.sh.
- Drivers: spike/spike_frame.cpp and spike/spike_render.cpp.
- Toolchains: emcc 7.0.3 (clang inside). The native comparison builds used the system c++ (GCC) at -O3 with
  -ffp-contract=off, the projects' own CMake flags.
- Comparisons: scripts/compare_spike.py and scripts/compare_render.py.

| Library | Source changes needed for em++ | Result |
|---|---|---|
| crxfast (20f8366) | none: -DCRXFAST_MARCH= (empty) and CRXFAST_JPEG=OFF | Builds. The wasm module of crxfast plus sharplib plus the driver is 306 KB (372 KB with -msimd128). |
| imgcore (4bf4aaa) | none | The cpuid code sits behind its x86 guard. |
| sharplib (52b411f) | Two lines, on sharplib branch **wasm-spike** (af978eb, not merged): (1) under EMSCRIPTEN, add no AVX units (the toolchain reports an x86 processor); (2) rawedge_test.cpp includes cstdlib | Library and tests build. rawcutoff_test does not: std::cyl_bessel_j is not in libc++. |

**Tests under Node** (ctest, rawcutoff excluded):
- Single-thread build: 29 of 35 pass. The 6 that fail (robust_test_threads, pdiff, rawedge, greendetail, bandladder,
  submeasure) start their own std::threads to check thread safety. A build without pthreads cannot.
- -pthread build: 35 of 35 pass. isa_test is among them, but under wasm it can only compare the scalar path with itself.

**Spike driver:**
- It opens a CR3 and decodes a 1536 px window at the visible-area centre (crxfast_decode_window, one thread).
- It makes a 768 px u8 grey from the greens (sqrt tone).
- It runs Box Edges (sharp_measure_tiles_nf, tiles 120 and 240, with no range floor, which the header defines as
  exactly sharp_measure_tiles) and Empty Target (sharp_raw_empty_target2).
  - The grey is the driver's own, not the production RAW Box grey (no shrink, no Malvar luma, no Scoring Tone).
- It fingerprints every output and takes the best of 3 runs.

**Data:** 40 CR3 files (30 usable, 3.1) read in place from the workspace's own sample folders (R5 Mark II, R6 Mark III, R7, M6 Mark II and
other Canon bodies). The owner's RAW drive (r52-raws) was not mounted. So no owner frame and no owner label is involved:
these are decode and kernel parity and speed checks only.

**Machine:** AMD Ryzen AI 7 PRO 350 (Zen 5, 16 threads); one core pinned (taskset -c 2); Node 26.13 (V8). No browser was run yet; V8 in Chrome is
the same engine, but it was not measured.

## 3. Results

### 3.1 Window decode and kernels, one core

```
files 40 usable in every build 30
  not usable: M6II-55-250--LessUsedLens/IMG_8535.CR3 raw_w 7128 iso 6400 {'native-scalar': (-1.0, 0, 0), 'wasm-simd': (-1.0, 0, 0)}
  not usable: M6II-55-250--WellUsedLens/IMG_8533.CR3 raw_w 7128 iso 6400 {'native-scalar': (-1.0, 0, 0), 'wasm-simd': (-1.0, 0, 0)}
  not usable: EF400/M6.48557.CR3 raw_w 7128 iso 3200 {'native-scalar': (-1.0, 0, 0), 'wasm-simd': (-1.0, 0, 0)}
  not usable: EF-M32/IMG_8555.CR3 raw_w 7128 iso 200 {'native-scalar': (-1.0, 0, 0), 'wasm-simd': (-1.0, 0, 0)}
  not usable: M6II-55-250--LessUsedLens/IMG_8536.CR3 raw_w 7128 iso 6400 {'native-scalar': (-1.0, 0, 0), 'wasm-simd': (-1.0, 0, 0)}
  not usable: M6II-55-250--WellUsedLens/IMG_8534.CR3 raw_w 7128 iso 6400 {'native-scalar': (-1.0, 0, 0), 'wasm-simd': (-1.0, 0, 0)}
  not usable: EF400/M6.48558.CR3 raw_w 7128 iso 3200 {'native-scalar': (-1.0, 0, 0), 'wasm-simd': (-1.0, 0, 0)}
  not usable: EF-M32/IMG_8556.CR3 raw_w 7128 iso 200 {'native-scalar': (-1.0, 0, 0), 'wasm-simd': (-1.0, 0, 0)}
  not usable: M6II-55-250--LessUsedLens/IMG_8537.CR3 raw_w 7128 iso 6400 {'native-scalar': (-1.0, 0, 0), 'wasm-simd': (-1.0, 0, 0)}
  not usable: M6II-55-250--WellUsedLens/IMG_8533.CR3 raw_w 7128 iso 6400 {'native-scalar': (-1.0, 0, 0), 'wasm-simd': (-1.0, 0, 0)}
ISO of usable files: <1600 21 | 1600-5000 3 | >=6400 6
bodies (raw_w) of usable files [6188, 7128, 7144, 8480]
timings, median ms over files (min of 3 reps per file), one core
build               open   decode  BoxEdges  EmptyTgt      sum
native-avx512        4.4     90.1       7.7      16.8    118.9
native-avx2          2.6     91.2       8.0      17.1    118.9
native-scalar        2.7     92.1      22.1      17.4    134.3
native0-scalar       2.8     97.3      22.2      17.4    139.8
wasm-scalar          5.7    135.6      37.5      26.0    204.6
wasm-simd            5.7    136.4      35.2      25.3    202.4

ratio of per-file times to native-scalar (median over files)
native-avx512    t_dec 0.98x  t_meas 0.34x  t_et 0.97x
native-avx2      t_dec 0.99x  t_meas 0.36x  t_et 0.98x
native-scalar    t_dec 1.00x  t_meas 1.00x  t_et 1.00x
native0-scalar   t_dec 0.98x  t_meas 0.99x  t_et 0.99x
wasm-scalar      t_dec 1.57x  t_meas 1.70x  t_et 1.49x
wasm-simd        t_dec 1.44x  t_meas 1.60x  t_et 1.45x

parity against native-scalar
native-avx512    files 30: decode identical 30, grey identical 30, Box Edges es identical 30 (max rel 0.0e+00), features identical 2 (194 words differ, max rel 3.9e-06), Empty Target identical 30 (max rel 0.0e+00)
native-avx2      files 30: decode identical 30, grey identical 30, Box Edges es identical 30 (max rel 0.0e+00), features identical 2 (184 words differ, max rel 6.6e-06), Empty Target identical 30 (max rel 0.0e+00)
native-scalar    files 30: decode identical 30, grey identical 30, Box Edges es identical 30 (max rel 0.0e+00), features identical 30 (0 words differ, max rel 0.0e+00), Empty Target identical 30 (max rel 0.0e+00)
native0-scalar   files 30: decode identical 30, grey identical 30, Box Edges es identical 30 (max rel 0.0e+00), features identical 30 (0 words differ, max rel 0.0e+00), Empty Target identical 30 (max rel 0.0e+00)
wasm-scalar      files 30: decode identical 30, grey identical 30, Box Edges es identical 30 (max rel 0.0e+00), features identical 30 (0 words differ, max rel 0.0e+00), Empty Target identical 17 (max rel 3.9e-16)
wasm-simd        files 30: decode identical 30, grey identical 30, Box Edges es identical 30 (max rel 0.0e+00), features identical 30 (0 words differ, max rel 0.0e+00), Empty Target identical 17 (max rel 3.9e-16)
```

Reading it:
- **Failures:** 10 of the 40 files, all from the EOS M6 Mark II (raw width 7128), fail crxfast_decode_window natively and
  in wasm alike. That is a crxfast question, not a wasm one, and it was not looked into. The other M6 Mark II files
  decode. Everything below is on the 30 files that worked in every build:
  - by ISO: 21 below 1600, 3 at 1600-5000, 6 at 6400 and above;
  - by raw width: 6188, 7128, 7144 and 8480 (R5 Mark II).
- **Parity: the wasm build meets the "within tolerances" bar (Q2) by a wide margin.**
  - The CRX decode is byte-identical to native on 30 of 30.
  - The grey and every Box Edges feature are bit-identical to native scalar on 30 of 30.
  - Empty Target is bit-identical on 17 and differs by at most 3.9e-16 relative (1-2 ulp, library maths) on 13.
  - The shipped native AVX2 and AVX-512 paths are further from native scalar (Box Edges features up to 6.6e-6 relative)
    than wasm is.
- **Speed: wasm costs 1.4x to 1.7x native scalar on the same code.** With -msimd128 (auto-vectorised) the cost is 1.44x
  on decode, 1.60x on Box Edges and 1.45x on Empty Target.
- **The SIMD gap is almost all in Box Edges.**
  - Native AVX-512 runs Box Edges 2.9x faster than native scalar, and AVX2 nearly the same (8.0 against 7.7 ms).
  - Decode and Empty Target gain nothing from AVX (0.97-0.99x). crxfast built for baseline x86-64 decodes about as fast
    as the -march=native build.
- **Against the shipped native build** (AVX-512): Box Edges costs 4.6x in wasm (35.2 against 7.7 ms); decode and Empty
  Target cost 1.5x.

### 3.2 Full-frame RAW render (crxfast_render: decode, demosaic, colour, LUT), 9 files, 6 of them R5 Mark II 45 MP

```
failed in every build: ['M6II-55-250--LessUsedLens/IMG_8535.CR3 (6960x4640, st -5)']
full files 8 sizes [(6000, 4000), (6960, 4640), (8192, 5464)]
  native-t1  median   388.9 ms  45MP median   390.2 ms  identical 8/8  status {0}
  native-t8  median   101.3 ms  45MP median   110.8 ms  identical 8/8  status {0}
  wasm-t1    median   478.6 ms  45MP median   495.6 ms  identical 8/8  status {0}
  wasmmt-t8  median   261.4 ms  45MP median   268.1 ms  identical 8/8  status {0}
failed in every build: ['M6II-55-250--LessUsedLens/IMG_8535.CR3 (6960x4640, st -5)']
prune files 8 sizes [(6000, 4000), (6960, 4640), (8192, 5464)]
  native-t1  median   228.6 ms  45MP median   228.6 ms  identical 8/8  status {0}
  native-t8  median    63.2 ms  45MP median    63.2 ms  identical 8/8  status {0}
  wasm-t1    median   280.4 ms  45MP median   280.4 ms  identical 8/8  status {0}
  wasmmt-t8  median   110.2 ms  45MP median   110.2 ms  identical 8/8  status {0}
```

- **Failures:** one M6 Mark II file fails (-5, IC_E_FORMAT) in every build, native included.
- **The rendered RGB is byte-identical** to native on the other 8 of 8, single- and multi-threaded, full and pruned.
- **Single thread:** 496 ms against 390 ms native for 45 MP, so wasm costs 1.2-1.3x.
- **8 threads (wasm pthreads):**
  - 268 ms against 111 ms native for a full render.
  - 110 ms against 63 ms for the pruned half-detail render.
  - wasm threads scale 1.85x against native's 3.5x. Emscripten warns that pthreads with memory growth run slower; a fixed
    initial memory was not tried.

## 4. The owner's three questions

### 4.1 How optimised are the scalar versions of the two libraries?

- **sharplib's scalar path is the same templated kernel code as the AVX paths, at one lane.**
  - simd.h gives VF::N = 1, 8 or 16; kernels_impl.inl is written once against it.
  - It is compiled -O3 and not hand-tuned for scalar.
  - It only costs much where the kernel is wide-vector work: Box Edges is 2.9x slower than AVX-512.
  - Empty Target (pocketfft) and the other measured stages lose nothing.
- **crxfast's decode is entropy decoding, which is serial bit work.**
  - Its AVX blocks (the dequantisation and the wavelet in linedec.cpp) buy nothing measurable here: a baseline x86-64
    build is as fast.
  - So the decode, a quarter of a frame, is about as optimised in scalar as it gets. In wasm it pays only the 1.4-1.6x of
    the code generation.
- **A wasm SIMD128 path is a known, bounded job.**
  - simd.h already has a 4-lane level for NEON (SHARP_ISA_LEVEL 3).
  - A wasm level (wasm_simd128.h, 4 lanes, no FMA) would make Box Edges and the other kernels_impl families vector code
    in the browser.
  - The rule that element-wise results stay bit-identical across levels carries over. Reductions agree within the
    tolerances, as AVX2 and AVX-512 do today.
  - The gain is not measured. That AVX2 (8 lanes) runs Box Edges as fast as AVX-512 (16) suggests 4 lanes keep a large
    part of the vector speed-up [inferred].
- **Note:** Emscripten can also emulate AVX2 intrinsics on SIMD128, but sharplib's per-ISA units are picked at run time
  through cpuid, which wasm does not have. A proper SIMD128 level in simd.h is the cleaner route [inferred].

### 4.2 Expected performance impact of going to WebAssembly

- **Per core today: about 2.6x the shipped native time.** The measured ratios against AVX-512 are weighted by the first
  pass's py-spy shares (Box Edges 36 %, the RAW decode 25 %, the JPEG decode 10 %, Empty Target 5.5 %, the rest of the
  native work and Python about 23 %). That is 0.36 x 4.6 for Box Edges plus 0.64 x 1.5 for everything else, assuming
  the unmeasured stages behave like decode and Empty Target [inferred].
  - The driver's own stage mix would give 1.7x. It understates Box Edges because of its smaller grey.
- **With a SIMD128 path for the kernels_impl families,** about 1.7x to 2x, if 4 lanes bring Box Edges within about 2x of
  AVX-512. That gain is not measured [inferred].
- **Across cores:** the browser engine runs one Web Worker per frame, each with its own single-threaded wasm instance, as
  the native pool does with processes today. Throughput should then scale with cores like the native pool [inferred; not
  run in a browser].
  - This needs no SharedArrayBuffer, so it works on GitHub Pages.
  - wasm pthreads inside one decode scaled poorly (1.85x on 8 threads); they are for the single focused-view render, not
    for bulk work.
- **For a 7,000-frame shoot,** this means about 2.6x the native processing time on the same machine as things stand, and
  roughly 1.7x to 2x once the SIMD128 path exists [inferred from the per-core numbers above]. The rest of the browser cost is file reading through
  the File System Access API, which was not measured.

### 4.3 What do we need WebGPU for?

- **The subject detector:** onnxruntime-web on WebGPU, with the wasm CPU fallback. The owner has parked it (Q12), so
  nothing needs WebGPU for now.
- **Display-only image work** (the focused-view render, zoom, heat maps): possible later, not needed. The wasm render
  above already gives 45 MP in about 270 ms on 8 threads.
- **Porting the sharpness kernels to WebGPU is not advised:**
  - WGSL has no 64-bit float: f32, and f16 by an extension only. This rests on a search summary of the W3C public-gpu
    list (2022-04); the current WGSL spec was not opened.
    Empty Target, Frame Noise and the band sums run in double.
  - GPU arithmetic gives no IEEE-exact guarantees, so readings could leave the parity tolerance.
  - The decode, the biggest share, is serial entropy decoding that a GPU does not help.
  - The rules want a CPU path for every GPU path anyway, so WebGPU would be a second implementation to keep in step.
  - On the owner's Linux AMD machine, Chrome's WebGPU is behind a flag (gpuweb wiki, 2026-10-02).

## 5. Answers to the open replies

### 5.1 Q6: what the parked work is

These are the open sharpness items from the 2026-11-12 handoff and STATUS.md open items 16 and 17:
- the Box Edges range correction (a contrast-dependent under-read at high ISO seen on synthetic edges);
- switching on the refined Frame Noise slope (sharp_raw_noise_frame2 is in sharplib but not used);
- a Box Edges line refit;
- one Airy definition across the code;
- two owner decisions:
  - the gated cutoff content term G06, whose cost is the owner-sharp eye R52_1018;
  - the missing level-share frames (card-101 is on neither drive, and 186 frames of card-100 are missing).

All of them move S. Doing them after the port means the port's parity gate runs against a frozen model.

### 5.2 Q9: the "vendor no JavaScript or CSS" rule, and GitHub Pages

- **The wasm loader is build output, not vendored code.** Emscripten writes it from our own C++. A GitHub Action can
  build the libraries with Emscripten and publish the page, the loader and the .wasm to Pages, with nothing generated
  committed. The page itself stays hand-written JavaScript: no bundler, no TypeScript, no third-party library. On this
  reading the rule holds as it is. It needs the owner's yes.
- **onnxruntime-web is a third-party JS and wasm package.** The question comes back only when the detector is unparked.
- **GitHub Pages sets no custom response headers,** so no COOP/COEP and no SharedArrayBuffer (community discussion 13309).
  The usual workaround is a Service Worker that adds the headers (coi-serviceworker). The engine needs a Service Worker
  anyway, to answer /api/* (research note, section 2).
  - The bulk analysis needs no shared memory (one Worker per frame).
  - The multi-threaded focused-view render does need it, through that Service Worker.
  - Without it, the render falls back to one thread: 496 ms for 45 MP, or about 280 ms pruned.
- **Size limits** (from memory, not fetched): Pages caps a published site at about 1 GB and a file at 100 MB. The wasm is
  under 0.5 MB.

### 5.3 Q11: where ratings, state and settings can live in a browser

| Place | What it is | Good for | Not for |
|---|---|---|---|
| Cookies | About 4 KB of strings, sent to the server with every request | Nothing here: there is no server, and GitHub Pages would receive them | Settings, ratings |
| localStorage | About 5-10 MB of strings per site, synchronous, main thread only | Small settings: theme, toggles, last view | Ratings (eviction risk, no worker access, size) |
| IndexedDB | Structured storage, large, async, works in workers | Folder handles (the only place a directory handle can be kept between visits), the cache rows | Something the user must see or back up |
| OPFS (Origin Private File System) | A private file system of the site, fast, works in workers | Disposable caches (rendered previews, decoded tiles) | The only copy of ratings: clearing site data wipes it |
| A state folder the user picks (File System Access, readwrite) | Real files on disk, chosen once, remembered through IndexedDB with "Allow on every visit" (Chrome 122+) | Ratings CSV/sqlite, cache.json, tracked boxes, config: the same files the native app keeps in its state folder | Firefox and Safari, which have no directory picker |

**My lean:**
- The owner's "local storage folder with a selection" is the right shape for Chromium. The user picks a state folder
  once; ratings and caches are written there as files, so they outlive cleared browser data and can be shared with the
  native app.
- The config goes in localStorage, not cookies.
- Firefox and Safari keep the state in OPFS and IndexedDB, with Export and Import buttons for the ratings.
- The photo folders stay read-only: picked in read mode, a separate handle from the state folder.

### 5.4 Q13: why crxfast is LGPL-2.1-only

The owner's guess is half right.
- **The backend did go.** crxfast linked LibRaw until "Open CR3 files natively and drop LibRaw from the library"
  (crxfast cec00bb), and crxfast/notes/2026-10-26-libraw-removed.md records it.
- **But the licence never came from the link.** It comes from source derived from LibRaw, which is still there:
  - the CRX decoder (bitstream.cpp, header.cpp, linedec.cpp, plane.cpp, qstep.cpp, wavelet.cpp), from LibRaw's
    src/decoders/crx.cpp;
  - the CR3 container walk, the Canon maker-note tags and the Canon tables (cr3open.cpp, cr3open_data.h), ported from
    LibRaw 0.22.1.

  The source is crxfast/NOTICE.md.
- **Why 2.1-only:** LibRaw offers its code under LGPL-2.1 or CDDL-1.0, and crxfast took the LGPL 2.1 (NOTICE.md). Whether
  LibRaw's grant says "or later" was not checked; "only" matches a 2.1-only grant [unverified].
- **What it means for the browser:**
  - Nothing blocks the port. LGPL-2.1 code may be combined into a GPL work: section 3 of the LGPL 2.1 lets a copy be
    taken under the GPL v2 or a later version instead.
  - The whole source is public, so a static link into one wasm module leaves users able to relink.
  - Keeping crxfast a separate .wasm module also stays open.
  - This is a reading of the licence texts, not legal advice.

## 6. Next steps

Still owed by the owner:
- O2 or O3: where the score formulas go (section 1).
- A yes on 5.2: the GitHub Action builds the wasm and the page stays hand-written.
- A pick on 5.3: where the state lives.
- A firm yes on the gate of the research note, section 9 (Q3).


1. **Merge the two sharplib build lines** (branch wasm-spike, af978eb) after review. They change nothing natively.
2. **The browser frame (owner's Q10): the RAW decoder wired to the existing page, Library View and Focused View.** Pieces
   [inferred design, to check against the page's real requests]:
   - a static Pages build: page, Service Worker, one engine Worker per core, and crxfast compiled to wasm;
   - folder access through showDirectoryPicker (read mode), handles kept in IndexedDB;
   - the CR3 container walk for the embedded PRVW and THMB JPEGs in JS or wasm, decoded by the browser
     (createImageBitmap) for the grid;
   - the Focused View's RAW through crxfast_render in the Worker, encoded to a Blob by OffscreenCanvas;
   - EXIF and maker notes through crxfast's metadata reader (the _buf variant exists);
   - the /api routes the two views need (tree, folder, status, thumb, prvw, full, exif), answered by the Service Worker,
     with scores absent.

   UI pieces that are new (folder and state pickers) need concept views first (docs/RULES.md, UI).
3. **A SIMD128 level in simd.h** for the kernels_impl families, measured against this spike's numbers. It comes before the
   scoring lands in the browser.
4. **If the owner picks O3,** move the score chain into C++, parity-checked on the native app with the existing gate (mh_truth.py gate),
   before the browser scores anything.

## 7. Not verified

- **Nothing ran in a browser.** All numbers are Node 26 on one machine, and Chrome's own V8 may differ a little.
- **The pre-registered spike was only partly run** (research note, section 10):
  - no owner frames per ISO band (the drive was not mounted); the workspace samples were used instead;
  - no inputs dumped from the native Python run; the driver makes its own grey;
  - no RAW Edge Width;
  - no AVX2-emulation build; a -msimd128 auto-vectorised build was run instead.

  The kill criteria were not hit: decode is bit-identical, and wasm costs at most 1.7x native scalar against the 3x
  limit.
- **No owner frames:** the RAW drive was not mounted. The 40-file sample covers several Canon bodies, but it is no
  stand-in for the owner's ISO bands.
- **Coverage:** only the window decode, Box Edges, Empty Target and the full render were measured. RAW Edge Width, the
  cutoff, Detail SNR, Frame Noise and the JPEG side were not.
- **M6 Mark II failures:** why 10 window decodes and one render fail on the M6 Mark II samples, natively as well, was not
  looked into. They are not the owner's body; it is a crxfast question.
- **wasm memory** per worker, and the number of workers a tab holds, are not measured.
- **SIMD128 gain** is not measured (4.1).

## 8. Owner answers, round 2 (2026-12-07)

- **Q6:** "Q6 agreed, keep parked, will rework later."
- **Q9:** "Okay, sounds like what we need then?" A GitHub Action builds the wasm; the page stays hand-written JavaScript.
- **Q11:** "Sounds good". Chromium uses a user-picked state folder, config in localStorage and handles in IndexedDB;
  Firefox and Safari use OPFS and IndexedDB with export and import.
- **Q13:** "Excellent, let's go with that then". crxfast stays LGPL-2.1 and is combined under LGPL 2.1 section 3.
- **Hosting stays on GitHub.** Pages cannot send COOP/COEP headers. The page's own Service Worker can add them
  (coi-serviceworker pattern; the first visit needs one reload), and the bulk analysis needs no shared memory anyway.
  Cloudflare Pages or Netlify (custom headers through a _headers file, deployed from the same GitHub repo) remain the
  fallback if the Service Worker route fails [unverified in practice].

### 8.1 Owner question: GitHub Pages front end, native libraries on the host?

Owner: "Would a gh pages frontend with our current cpp libs be possible btw? Download the libs when the page is opened,
and then we use them for scoring, running them on the host. Or webasm is the only way? I don't want to lose so many
optimizations that were done."

- **A web page cannot load or run a native library.** NPAPI and (P)NaCl are gone, so WebAssembly is the only code a page
  can run itself.
- **What wasm keeps.** wasm is the same C++ source, so every algorithmic optimisation carries over:
  - windowed decode and subband pruning;
  - Box Shrink and binning;
  - the one-call measure_tiles;
  - the packed FFT.

  What it loses is only the instruction-set level: AVX-512 and AVX2. Measured in this note, that costs much only in Box
  Edges (4.6x), and a SIMD128 level can win part of that back.
- **Hybrid option (native speed with a GitHub Pages front end):**
  - The user installs a small local engine once: today's af_viewer or launch.py, serving the /api routes on 127.0.0.1.
  - The page on GitHub Pages detects it and sends work there; without it, the page runs the wasm engine.
  - The page's code is the same either way, because both answer the same /api contract.
  - Browser limits:
    - Chrome 142+ asks the user once for Local Network Access (from Chrome 145 the loopback-network permission) before a
      public site may call localhost (developer.chrome.com/blog/local-network-access, via search summary).
    - Firefox allows https to http://127.0.0.1.
    - Safari has blocked it in reports.
    - The engine must answer CORS (including preflight) for the Pages origin only.
  - It is not "fully in the browser", but it keeps the native AVX-512 speed for big shoots.

## 9. Owner answers, round 3 (2026-12-07)

Owner: "1. Q3 yes. 2. Sharplib 3. Webassembly + SIMD."

- **Gate (Q3): yes.** The Node parity harness plus validate.py on the wasm scores, and a headless-Chrome check on a
  small set (research note, section 9).
- **Score formulas: sharplib (O3).** The Python score chain moves into C++ and is shared by the native app and the
  browser. It is parity-checked on the native app with the existing gate before the browser scores anything.
- **Engine: WebAssembly plus a SIMD128 path.** No local native engine (the hybrid of 8.1 is dropped).

Order of work:
1. Concept views of the folder and state-folder screens.
2. The RAW decoder wired to the Library and Focused views on a static GitHub Pages build.
3. The SIMD128 level in sharplib's simd.h.
4. The score chain in sharplib.
5. Browser scoring under the gate.

## 10. Folder screens: owner picks (2026-12-08)

Concept page: a private artifact, "Magpie browser folders". Owner: "You can stop adding "read only" everywhere. 1: A 2: C
3. Top bar chip 4. Are these mutually exclusive really? We can have both I think?"

| Element | Pick |
|---|---|
| First visit | A: one two-step card. First the photos folder, then the library folder, or "Keep in this browser for now". |
| Return visit (Chrome) | C: a reconnect sheet listing the remembered folders with ticks. Reconnect allows the ticked ones, one browser prompt each. |
| Library folder | C: a top-bar chip beside the activity area, with a status dot; click to change. |
| Firefox / Safari | A + B: a drop zone and the Open folder button together, plus a note that state stays in the browser, with Export ratings. Chrome takes a dropped folder too (a persistent handle). |

UI copy rule: photo folders are opened read-only in code, but the text does not say "read only" (owner, above).

## 11. Screen names (owner, 2026-12-08)

Owner: "let's come up with proper names for all of the screens. At the moment, we have the 2 view variants in the main browser
(Stacks and the other), these are the library view. And then we also have the Image view, where you start culling, right?"
Then, on the proposal: "Motion and pan diff - do not port them. Q14: Inspector Q15 Grid Q16 Native only for now, but we'll have
a hill-climbing comparison tool later on to pick the best shot from the burst."

| Old name (docs, page) | New name | What it is |
|---|---|---|
| Browse mode | **Library** | The folder browser, two layouts |
| Stacks | **Stacks** layout | One card per burst (default) |
| Sections | **Grid** layout | Thumbnails under burst headers |
| Left column | **Folders** and **Burst preview** | Panes beside the Library |
| Viewer mode | **Image view** | One frame; culling starts here (marks and Copy also work on the Library selection) |
| AF panel | **Info panel** (I) | Right-hand panel of the Image view |
| Image-control bar | **Tools bar** (Y) | Left icon bar of the Image view |
| Split Compare | **Compare** (Q) | Split image |
| Library view (V) | **Inspector** (V) | Score breakdown, algorithm rows, display maps |
| Dock | **Cull dock** (Shift+D) | Pick, Reject, Hero, Copy |
| pairs.html, log.html, anchor.html | **Pair Rating**, **Session log**, **Anchor Rating** | Separate pages |

Scope of the rename: user-visible strings, USER-GUIDE.md, KEYS.md and the other docs. Code identifiers (`browse`, `afPanel`,
`lvToggle`) stay. Display only; no version moves.

Browser port consequences:

- First build: Library (Stacks and Grid) and the Image view with Filmstrip, zoom and Compare. The Info panel, Inspector and
  level colours come with the scoring step. The AF box overlay needs the CR3 maker-note reader ported (today Python only);
  it is in the first build because a Stacks card shows the AF box.
- Not ported: the Motion overlay (D) and the Pan Diff overlay (owner, above).
- Native only for now: Pair Rating, Anchor Rating (Q16). Session log follows the scoring step.
- Later: a hill-climbing comparison tool to pick the best shot of a burst (owner, above; parked plan in
  `notes/2026-12-08-burst-hill-climb-plan.md`).
- Name clash left: the "library folder" of section 10 (where ratings, caches and settings live) now collides with the Library
  screen. Proposal: call it the **Magpie folder** (chip label "Magpie folder"); owner to confirm (Q17).

- **Q17 (2026-12-08):** "Q17 Magpie folder is fine, go ahead with the build". The state folder (ratings, caches,
  settings) is the **Magpie folder**; its top-bar chip is labelled so.

### 11.1 First build, slice 1: the engine (2026-12-08)

`web/` holds the browser build. Slice 1 is the engine worker: crxfast compiled to WebAssembly (240 KB, SIMD128
auto-vectorised, single thread) behind a small C shim, the RAW view parameters ported from `field/rawrender.py`, and the
CR3 container reader. Checked against the native code on the 40 sample CR3s (10 bodies, 30 crxfast-readable):

- metadata JSON equal to native on 40/40;
- RAW view pixels byte-identical to native `crxfast_render` with the same parameters on 30/30 (the 10 two-tile
  files are rawpy-only natively; the browser shows their camera JPEG);
- PRVW and full-size JPEG bytes equal on 40/40, in headless Chrome as in Node;
- RAW view of a 45 MP frame: median 540 ms in one Chrome worker.

Two bugs the parity check caught: floats printed with 9 digits must be rounded back to float32 in JavaScript, and the
inverse must follow numpy's LU order. Next: slice 2, the `/api` contract checked against native replies.

### 11.2 First build, slice 2: the page on the engine (2026-12-08)

The site (`web/build.sh OUT`) is the viewer page itself, started behind a Service Worker that hands every `/api`
request to a backend running in the page (`web/app/`). Checked:

- frame rows and bursts against native `/api/folder` replies on two folders (17 R5 Mark II frames in 6 bursts, 3 R7
  frames in 3 bursts): 79 row keys equal, 0 mismatches; the 143 score and analysis keys are not produced yet;
- every route the page calls on load answers with the native reply's keys; the marks follow `post_marks` (pick
  clears reject, both at once is refused, clearing all removes the entry); files outside the opened folders get 403;
- in headless Chrome under `/magpie/` (as GitHub Pages serves a project site): the page starts in about 0.3 s, the
  Library fills with 405 px thumbnails, Enter opens the Image view on the camera JPEG, Shift+S switches to the RAW view
  ("RAW · Exposure Tone"), no page errors, no failed `/api` reply;
- the uncompressed RAW view (Lossless full view, 8192 x 5464 RGBA, 179 MB) passes the Service Worker relay in 0.9 s,
  the same time as the JPEG form, so the relay is not the bottleneck.

Folders are added by `magpieWeb.addFiles` for now. Not yet: the folder screens (welcome card, reconnect sheet,
Magpie folder chip, drop zone), marks kept past a reload, the GitHub Pages workflow.

### 11.3 Real files (2026-12-08)

The owner's test drive (read only): 1,125 CR3 files across 8 bodies (R1, R3, R5, R5 Mark II, R6 Mark II, R10, R50,
R100) and four real shoots (bird in flight, card2 bursts, the diag set, a 300-frame folder).

- Engine against native: metadata equal on 1,125/1,125. The RAW view is byte-identical on every frame crxfast reads;
  46 body files have no browser RAW view (all 35 R100 frames, 9 others in the bodies folder, and 2 early R5 files
  crxfast refuses with "unsupported frame geometry"; native uses rawpy for all of them). The 2 R5 files first lost
  their metadata in the browser; the engine now reads it from the header alone, as field/fastmeta.py does.
- Rows and bursts against a native scratch viewer: 619 frames in 96 bursts, 79 row keys equal, 0 mismatches.
- In headless Chrome the whole bodies folder (506 files) passes; one R10 HDR PQ file (HEVC previews, no JPEG) had no
  thumbnail, and now gets its preview from the RAW view.
- The site in headless Chrome on the 300-frame folder (external USB SSD): the metadata of all 300 frames read in
  4.2 s, thumbnails, Image view, RAW view (2.0 s for a 45 MP frame in the backend while thumbnails load), the
  uncompressed RAW view through the relay in 1.3 s, no page errors.

## 12. Opening folders and copying picks: owner picks (2026-12-08)

Concept page: a private artifact, "Magpie browser folders and copying picks". Owner: "Unported items - gray for now"
(done, web/app/unported.js); "Agreed on the recs"; "I selected B for both options"; on the copy: "Too long, too
descriptive. We need something shorter and more straightforward. Open folder via Upload, and the description is like
'Open this folder in an isolated environment of a local upload, files are not sent anywhere'. And a ? button with a
longer description of this method and why it's used."

| Element | Pick |
|---|---|
| Ways in | Two: **Open folder via Upload** (folder input; every browser, any folder; not kept after a reload) and **Open folder** (File System Access, Chromium; remembered; refused under /run and for the home, Desktop, Documents, Downloads folders themselves). |
| Default | Upload on Linux (USB drives mount under /run) and in Firefox / Safari; Open folder on Windows and macOS in Chromium. |
| Buttons | B: one split button with the default; the other way in its menu and on Shift+click. |
| Copy | "Open folder via Upload"; line: "Open this folder as a local upload in an isolated environment. Files are not sent anywhere." plus a ? button with the longer text (what Upload is, why it is there, what it costs). |
| Picks after a reload | Kept by folder name and file name, size and date, so they come back when the same folder is opened again by either way. |
| Shift+P | B: one button for the best way, the other two under "Other ways". Ways: Copy into a folder (Chromium; destination not under /run), Download (separate files or one uncompressed .zip), Pick list (names .txt, a copy script, XMP sidecars). Copy first in Chromium; Download first in Firefox / Safari, where Copy is greyed ("Needs Chrome or Edge"). |
| Kept from section 10 | the two-step welcome card, the reconnect sheet, the Magpie folder chip in the top bar, the drop zone. |

### 12.1 Slice 4a: the ways in and picks after a reload (2026-12-08)

Built as picked (web/app/folders.js, store.js): the split button (default way, ▾ menu and Shift+click for the other),
the welcome card while no folder is open (line, ? help, both ways, drop zone), folder drops anywhere on the page, the
tree's own "Open folder…" button relabelled to the default way. Marks go to IndexedDB under the folder path, keyed
by file name with the file's size and date (R52_xxxx names repeat across cards, so two cards opened under the same
folder name keep separate marks); a mark shows only on a file with the same name, size and date. Each mark is
changed in one IndexedDB transaction: before that fix, ten marks posted at once kept 2 (page_check shows it).
The ? help text is a placeholder: owner, "The help text is still quite contrived. Cont with the work, will fix it later."

Checks: api_check on f300 (24 frames) passes, with three new ones: the signature is stored and left out of the reply, a mark of another
file of the same name is not shown, nor merged. page_check (24 frames of f300 on the test drive) passes: welcome card
shown then hidden, the tree button label, default way (upload on Linux) and the other on Shift+click and in the menu,
a pick back after a hard reload and the same files added again, ten marks posted at once all kept, the drop walker
reading a 251-file folder in batches of 100 (fake entries), Open folder via Upload with files (the input stubbed to
hand them over) opening them in the Library, 0 page errors.
Not verified: a real folder dialog and a real drop (headless Chrome has neither; both are stubbed or untested),
Windows and macOS defaults, Firefox and Safari.

### 12.2 Slice 4b: the Magpie folder (2026-12-08)

Owner on 4a: "Hell yeah, seems to look great. Go with next steps." Built as picked in section 10 (web/app/magpiefolder.js):
- **Top-bar chip** "Magpie folder" before the activity area: green dot and the folder name, amber "<name> (reconnect)",
  grey "In this browser". Menu: Choose / Change Magpie folder…, Reconnect <name>, Keep picks in this browser, Export
  picks…, Import picks… (Firefox / Safari: a note that picks stay in the browser, plus Export and Import).
- **Welcome card**: "Step 1 of 2" on the first card; after the first photos open, step 2 "Where to keep your picks" with
  Choose Magpie folder… and Keep in this browser for now (asked once; localStorage).
- **Remembered folders** (IndexedDB 'handles'): photo folders opened with folder access or dropped in Chromium (as a
  directory handle), at most 12, and the Magpie folder. Those the browser still allows open at start before the page's
  first request; the others wait for the **reconnect sheet** (ticks, × to forget, Reconnect asks once per ticked folder,
  Not now).
- **Store**: the Magpie folder's file web-marks.json ({format: magpie-web-marks/1, folders}), never the native
  marks.json. Switching moves the entries: into a folder they leave IndexedDB (so an old browser copy cannot come back
  over a later change), back to the browser the folder's file stays. Writes are serialised. A folder that is an open
  photo folder, sits inside one or holds one (open or remembered; FileSystemHandle.resolve both ways), or holds CR3 files
  at its top level is refused as the Magpie folder. Each change of the folder's file re-reads, changes and writes it
  under one Web Lock, so two tabs on one folder keep both marks. Marks are stored under the folder's own name, so
  '/100CANON' and '/100CANON (2)' (two folders of one name, opened in either order) keep theirs; the key's size and
  date tell their files apart. A remembered folder that is gone is listed as not found; Reconnect asks only for a
  folder the browser does not allow yet and says which were not reconnected. The IndexedDB upgrade to version 2 says
  "close the other Magpie tabs" when an older tab blocks it (not tested). A drop is read as a directory handle only
  where folder access is the default (not on Linux).

Checks: mf_check (new; OPFS folders stand in for the dialogs, so remembering, writing and reopening are real) passes:
both steps, the move into the folder, a photo folder refused with nothing written into it, a reload reopening both,
a "restart" (permission prompt stubbed) with the sheet and one request per folder, export, import, back to the
browser, a folder inside a photo folder refused, two stores on one folder keeping both marks, imported marks shown
at once, a remembered folder gone. api_check: a mark made in '/f300 (2)' shows in '/f300'. page_check passes. Not verified: real dialogs and permission prompts (Chrome on Windows / macOS
and Linux outside /run), a real directory-handle drop, Firefox / Safari.

### 12.3 Slice 4c: Copy picks, Shift+P (2026-12-08)

Built as picked in section 12 (layout B; web/app/copypicks.js): the dialog "Copy N picks" with the best way first (Copy
into a folder… in Chromium, Download as one .zip elsewhere, where Copy is greyed "Needs Chrome or Edge") and Other ways:
Copy into a folder; Download separate files or one .zip (stored, not compressed; ZIP64 when it passes 4 GB; the Blob
references the files, nothing is copied in memory); Pick list: names (.txt), a copy script (.sh, .cmd on Windows), XMP
sidecars (a .zip of NAME.xmp with xmp:Rating 1 for a pick, 2 for a picked hero: a convention to confirm with the owner).
Copy skips a file already there with the same size and gives another file of that name a numbered name, as native;
it refuses a destination that is, holds or sits inside an open photo folder. Progress goes to the page's activity area
(act.set), the result to its idle text and a toast; Esc cancels. C (Copy to folder, one frame) stays greyed.

Checks: copy_check (new) and zip_check (new: unzip -t and byte-identical extraction, plain and ZIP64) pass; page_check
and mf_check pass. Not verified: a real folder dialog, the browser's own download prompts, Firefox / Safari, a zip past 4 GB.

Owner, 2026-12-08, after 4b: "Go with the full port of the functionality, with exclusions that we agreed on earlier."
Exclusions: Motion overlay and Pan Diff (not ported), Pair Rating and Anchor Rating (native only). Plan: section 13.

## 13. Full port: plan (2026-12-08)

Owner: "Go with the full port of the functionality, with exclusions that we agreed on earlier." Excluded: the Motion
overlay and Pan Diff (not ported, section 11), Pair Rating and Anchor Rating (native only, Q16). Not portable and
already listed as known differences: the bodies crxfast cannot decode (two-tile CRX of the EOS RP and M6 Mark II, the
R100, some early R5 files; native uses rawpy) and the HEVC previews of HDR PQ files.

Inventory (2026-12-08, two read-only sweeps, kept verbatim in notes/2026-12-08-browser-port-inventory.md; re-check
before each step):
- Routes: of the native /api routes the browser answers 8 for real and 15 with stubs; about 35 are missing, nearly all
  scoring and analysis (libview*, focusmap, blur, scale, subject, trackcands, track, autoseed, lineup, debug package,
  afring), plus Copy to folder (cull, cull/batch), root management and the engine / worker / nn settings.
- Score chain: the per-frame worker pass (fastframe.analyse -> rawgate.add_to_row -> boxbackend.finish_box) is mostly
  sharplib already (sharp_measure_tiles_nf, sharp_raw_* exports), with four other compiled parts that reach S: crxfast
  (decode window, shrink, metadata; already in wasm), field/native boxkern.c (bk_sharp_pass: box_mb, box_es_dirs, which
  feed the smear cap), focuskern.c (luma / demosaic, resample, gblur, run_u8), turbojpeg (sharp_jpeg_* covers it), and
  the YOLO detector (onnxruntime / ncnn). The score-time pass (score_target -> rawgate.score_frames -> merged.burst_explain,
  levelv3, cppmodel, diffraction, framenoise.resolve, regdetail, burst.analyse) is Python / pandas, about 1,100 lines of
  math plus about 700 of RAW-step glue. framenoise.resolve pools frames of the same settings (existing behaviour).
- The Noise Range Floor (rawcrop.noise_range_floor / noise_patches) draws seeded numpy random patches and feeds the
  stored rb_es_q75_2p. Read 2026-12-08 (rawcrop.py:937-982): the seed (NRF_SEED) and the draw shapes (NRF_V levels x
  4 planes x NRF_PATCH/2 squared) are fixed; the frame only scales the draws (sd from its noise line a, read variances
  obv, black levels, white balance, gain). So the standard-normal draws are the same for every frame. Done
  2026-12-08: web/engine/nrfdraws.h generates them with numpy's PCG64 and float32 ziggurat (bit-equal, 147,456 draws;
  web/tests/nrf_canary.py fails when a numpy update changes them): values unchanged, no owner decision.
- sharplib's sharp_fusion_* export is merged14 (no level v3, missing inputs) and unused: it cannot stand in for merged38.
- sharplib: CMake, C++17, ABI 4, 108 exports, simd.h with scalar / AVX2 / AVX-512 / NEON levels compiled per ISA unit,
  imgcore's std::thread pool and find_package(Threads) unconditional (no Emscripten guard), pocketfft vendored.

Order (sections 9 and 10 unchanged; each step one branch, its own gate):

1. **SIMD128 level and a wasm build of sharplib.** First the precedents: how crxfast's wasm build copes with imgcore's
   pool, and the spike's sharplib wasm timing (section 4: Box Edges 4.6x slower than native). Measure each kernel in
   the scalar wasm build with -msimd128 auto-vectorisation before writing a hand level. Prefer selecting a WASM128 VF
   (N=4, NEON as the template) inside sharplib's Emscripten branch with no new imgcore ISA id (an imgcore change means a
   pin bump in sharplib and crxfast and both rebuilt); the imgcore pool runs inline without threads in wasm (one engine worker per core does the parallel work,
   so no SharedArrayBuffer is needed on GitHub Pages); web/build.sh links crxfast + sharplib into one module. Gate:
   native outputs equal from two fresh builds (base and branch) in scratch build folders, never sharplib/build; parity
   in two stages, wasm scalar against native with SHARP_ISA=scalar, then wasm SIMD128 against wasm scalar (reduction
   order may differ: explain each difference), on the f300, diag and bodies frames; speed per frame.
2. **The worker pass in C++.** boxkern and focuskern kernels into sharplib (or imgcore) with exports; the Noise Range
   Floor draws reproduced from numpy's generator (values unchanged); one export per frame that returns
   the stored row columns. boxkern.c and focuskern.c are C: first try linking them into the wasm module as they are.
   Eagle reviews this step too (it writes stored readings).
   Native switches to it only when its rows are identical on every test set (CACHE_V unchanged if identical).
3. **The score-time math in C++.** merged.burst_explain, levelv3, cppmodel, diffraction, framenoise.resolve, the rank,
   regdetail's advisory, behind sharp_score_* (the stale sharp_fusion_* retired). Before shaping the export, read
   burst_explain and framenoise.resolve: the reader says the score reads other frames (a noise pool of the same settings,
   a burst rank), which meets the one-shot rule; a cross-frame noise resolve stays its own export, and if S itself reads
   burst neighbours that is reported to the owner, not ported or fixed silently. Native switches only when S, the level,
   the caps and the rank are identical on all frames of the test sets and the Ground Truth Fusion Order Stability table
   (validate.py, recomputed) shows 0 flips; eagle reviews (measurement code), MODEL_V unchanged when identical.
4. **Browser scoring.** The worker runs the per-frame export, the backend the score export; rows cached in the Magpie
   folder (or IndexedDB) under CACHE_V / MODEL_V. validate.py recomputes through the wasm engine at the commit under
   test, with one negative control (a constant perturbed: the table must move). Gate (Q3): a Node parity harness of browser rows and scores against
   native on the test sets, validate.py on the browser scores (the table above, 0 flips), the diagnostic cases, a
   headless-Chrome check on a small set, speed on 300 frames.
5. **Subject.** The detector in the browser (onnxruntime-web, wasm backend; WebGPU only as an option, no vendor
   dependency); its pre / post-processing and the subject measurement (focus_abs.measure_subject numpy parts, mask
   features) in C++; same parity gate on the Subject target table.
6. **The screens on top**, each with woodpecker QA: Info panel and level colours, Inspector (libview rows, maps),
   Focus map, Blur Meter and Blur scale, subject selection and AutoSubject, tracking and Follow: Registered (burst
   registration pass), Copy to folder (C), Debug package (a download), Session log, the engine / worker / nn settings,
   the AF ring overlay (crxfast export), caches.

Owner answers (2026-12-08): "5. Subject detection in the browser. - skipped for now, no need to download the models.
They never worked at satisfying speeds. The restart test seems to work fine."
- Step 5 is skipped: no detector in the browser and no model download. The subject screens of step 6 that need the
  detector (subject selection, AutoSubject, the Subject target) stay greyed; a user-drawn box or mask, if ported, needs
  no detector.
- The Magpie folder reconnect after a real Chrome restart works (owner's own run).

### 13.1 Step 1: sharplib in the engine module (2026-12-08)

- Precedents read: imgcore's pool (pool.hpp) catches a thread that cannot start and carries on with the threads that
  did, so in a wasm build without pthreads every task runs on the caller: no imgcore change. sharplib main (9156858)
  is the spike's source plus its two Emscripten lines and nothing since, so the spike's parity (section 3.1: grey, Box
  Edges and features bit-identical to native scalar on 30 of 30 frames; Empty Target within 3.9e-16) holds for it.
- web/build.sh builds sharplib for wasm32 (-msimd128 auto-vectorisation, POCKETFFT_NO_MULTITHREADING, no turbojpeg,
  no CLI or tests) and links it with crxfast into one module: 460 KB of wasm. sharp_smoke passes (ABI 4, 56 struct
  sizes); engine_check on f300: 300 files, 0 mismatches (crxfast unchanged).
- The hand-written SIMD128 level waits for a measurement on the production per-frame pass (step 2): in the spike a
  wasm frame took about 200 ms on one core, decode 136 ms of it and Box Edges 35 ms (7.7 ms native AVX-512), so a
  SIMD128 Box Edges saves at most about a tenth of a frame. Decided on that measurement, not before.

### 13.2 Step 2: the per-frame pass, in three parts (2026-12-08)

Read: fastframe.analyse (field/fastframe.py:194-318). The row of one frame has a JPEG half and a RAW half; each part is
one branch with its own parity gate (browser rows against native rows of the same files, every column equal; any
difference explained before it merges), and native moves to the C++ code of a part only when its rows are identical.

- **2a, the JPEG columns** (from the embedded full-size JPEG and the PRVW): the AF box crop (sharp.region, the box
  margin of box_measure), fastsharp.measures (box_es*, ring_es*, box_mb, box_mb_dir, box_es_dirs: field/native boxkern.c
  plus Python statistics), the Blur Meter (sharp_blur_region; blur_* or the fast-exposure columns), gdesc / bdesc
  (focuskern box resample of the PRVW grey). The crop decode is sharplib's own sharp_jpeg_luma (libjpeg's islow IDCT,
  pixels equal to turbojpeg; the native viewer already decodes with it), so the browser needs no turbojpeg; the PRVW
  grey for the descriptors is checked against tjdec.decode(gray=True) first.
- **2b, the RAW columns** (rawgate.add_to_row): window decode and shrink (crxfast, already in wasm), Dark Strip and read
  variances, Frame Noise, the RAW Box grey (focuskern luma, sharp_tone_m), the Noise Range Floor (its standard-normal
  draws from numpy's generator, web/engine/nrfdraws.h), two-pass Box Edges (sharp_measure_tiles_nf), lum features, Empty Target, cutoff, RAW Edge
  Width (sharp_raw_mosaic_edge_width; the numpy path for a mask ROI is not needed: no subject in the browser).
- **2c, finish_box and the per-frame classification**: fa_* from the RAW Box (cppmodel.raw_fa), classify_row,
  diffraction.row_cols. This is score math and joins step 3 if it is cleaner there.

Revision (2026-12-08, before any step-2 code): field/native boxkern.c and focuskern.c compile with emcc unchanged (both
GPL-3.0, as sharplib), so step 2 links them into the engine module as they are and ports only the thin per-frame glue to
JavaScript, the way web/app/rows.js already ports the metadata columns (rows_check is its parity check). The native
viewer does not change in step 2, so its stored values cannot move. The score math (step 3) still goes into sharplib,
shared by both. 2a in detail:
- engine exports: bk_sharp_pass, bk_top_ratios, bk_dir_medians, bk_sums (boxkern), fk_box_resample_u8 (focuskern),
  sharp_jpeg_luma, sharp_blur_region.
- glue (a worker op on the frame's File): the AF mode, boxes and mbox from rows.js; sharp.region (MAX_BOX, RING, RING_PX)
  and the box_measure margin; the crop decode; fastsharp.measures (stripes of 64 rows within 600,000 px, FLOORS 25 / 40
  / 60, K_RANGE 21, TOP 0.10, MIN_EDGES 30; ring_* NaN for a multi frame); blurmeter.rate_crop / row_cols / fast_cols;
  gdesc (32 x 22) and bdesc (12 x 12) of the PRVW grey by fk_box_resample_u8, rounded to 0.1.
- reference: web/tests/ref_frame.py runs the native first-pass worker on each file and writes its row; frame_check.mjs
  compares every 2a column (equal, or explained).

### 13.3 Step 2a: the JPEG columns (2026-12-08)

Done on branch web-frame-2a. The glue is C++ (web/engine/frame.cpp) rather than JavaScript: the crop, the float32 sums
and Python's rounding stay in one place inside the module, and no crop crosses the JS / wasm boundary. It links
field/native boxkern.c and focuskern.c and sharplib unchanged and returns the columns as JSON; engine.js frameJpeg calls
it, the worker's meta op runs it when the backend asks (frame: true), rows.js measuredBox is fastframe._use_box.

Parity (every 2a column identical, the same doubles; NaN as null on both sides):
- Node (frame_check.mjs): 24/24 f300 files (648 columns) and 80/80 mixed files (2,030 columns: 8 bodies R1, R3, R5,
  R5 Mark II, R6 Mark II, R10, R50, R100 plus the bodies folder, 25 diag-2026-10 frames, card3-lines, n-plain; single,
  multi and no-box frames; box and ring Blur Meter regions; the fast-exposure columns). Negative control (--shift, each
  file against the next file's row): every file fails.
- Chrome (browser_frame_check.mjs, the real worker): 80/80 and 24/24 identical; median 44-66 ms a file per worker for
  the metadata plus the columns (Node: 31-44 ms a frame for the columns).
- The backend (api_check.mjs) against the native viewer's own /api/folder reply of f300: the 11 columns that reply
  carries (box_mb and the Blur Meter columns, empty there: Motion switch off) equal for all 300 frames. The other
  first-pass columns (box_es*, ring_*, box_es_dirs, box_lapn, box_mean, box_std, box_px, mbox, gdesc, bdesc) stay in
  the stored row for 2b / 2c and are left out of the page's rows, as native leaves them out of its reply (gdesc alone
  is 704 numbers a frame); api_check asserts no frame-row key the native reply lacks.
- Branches the 105 reference frames reach (f300, mixed, one border frame found in a scan of 6,680 files): 86 single,
  15 multi, 3 none (no mbox 5); box_es_dirs with a NaN direction 3 (Python writes "nan"; the glue writes "nan" whatever
  the sign bit, where printf could write "-nan"); box_es40 finite with fewer than 3 directions 3; box_es40 NaN 3;
  ring_lapn empty 13; fast-exposure columns 30; the cap clamp (blur_meas > blur_cap) 1; 1-2 Blur Meter tiles (no
  level) 9; ring region 8; boxes over 1,200 px 24; mbox on the image border 1. Not reached: the measures early exit
  (a box under 16 px after the clamp: the crop always carries its margin), a frame without ExposureTime (none in the
  6,680), an empty bdesc (a measured box is at least 16 px, over 3 preview px).

What it took (each is a finding, not a tuning):
- numpy's float32 order for box_mean / box_std: yb.mean() of the strided box view sums blocks of max(1, 8192 // w)
  whole rows, each pairwise, into a float32 accumulator (the buffered reduction); the variance sums the contiguous
  squared deviations pairwise in one run. Checked on numpy 2.5 (8/8 random views exact, then 104/104 frames).
- Python's round(x, 1) is printf's correctly rounded "%.1f" (ties to even) parsed back; numpy's float32 .round(1) is
  rint(x * 10) / 10 in float32.
- The reference must be made with field/native built (cmake -S field/native -B field/native/build): in a worktree
  without it, fastsharp falls back to numpy, whose Laplacian sums are float32 (box_lapn, ring_lapn differ at 1e-8).
- sharplib's luma decoder refused complete streams whose last MCUs are smaller than its 7-byte read-ahead (34 of 560
  crops of the 80 files: whole PRVWs and bottom crops). Native fell back to turbojpeg (same pixels, slower); the wasm
  build has no turbojpeg. Fixed in sharplib afbbb53 (merge 0e83117): the end test is on the bits consumed. 560/560 crops
  then decode, 0 pixels different from turbojpeg; ctest 43/43; the native library is rebuilt. No numeric change.
- The Motion switch (blur_meter in the viewer's config) is off by default natively: the first pass then skips the
  Blur Meter (blur_skip) and the reply carries the columns empty. The browser does the same (Backend blurMeter =
  false); the switch-on path is the one frame_check and browser_frame_check test. A control for the switch is not
  ported yet.

Found on the way, not changed here (native):
- focuskern's self-test fails with Pillow 13 ("box_resample (64, 21) (12, 12)"), so field/native is turned off as a
  whole on this machine and the native viewer runs the numpy paths of every focuskern kernel. Cause: Pillow 13's
  ImagingResampleInner runs the vertical pass first when the height shrinks more than twice as much as the width
  (horizontal_first); focuskern always runs the horizontal pass first (1 float32 ulp in 26 of 144 cells of the test
  shape). The real descriptors (a 1620 x 1080 preview to 32 x 22 or 12 x 12, either orientation) always take the
  horizontal pass first, so their values agree, and the browser matches the native rows. A bounded fix: the same
  order rule in fk_box_resample_u8 (it then matches Pillow 13, and an older Pillow fails the self-test and keeps PIL).
- page_check's last step expected '/Photos' for a second upload of the same folder; since 4b (62b7a27) a second source
  of the same name is '/Photos (2)' (marks follow the base name). The test is updated; it failed on main too.

Review (eagle, 2026-12-08): PASS for 2a; keep the sharplib fix (the 8p - n accounting holds in every refill state,
seek and restart; urun and skip_prefix test the exact bit position and have no such flaw). Taken in: a failed
sharp_blur_region other than IC_E_SMALL is an error, not "not rated"; ref_frame.py writes the unrounded measured box
and frame_check requires rows.js measuredBox to give the same doubles (105/105); numpy_order_check.py is a canary for
numpy's float32 order (removed with the next change). Done after the review (branch box-exact): box_mean / box_std
come from the exact integer sums in both runtimes (field/sharp.exact_mean_std, frame.cpp exact_mean_std: mean = b1 / n,
SD = sqrt(n b2 - b1^2) / n with an integer numerator), so no summation order is reproduced any more and
numpy_order_check.py is gone. Native rows move by ~1e-7 relative in box_mean, box_std and box_lapn only (75 of 80 mixed
rows; no other column; the score reads none of them); native and browser stay identical (frame_check 300/300 f300,
80/80 mixed, 1/1 edge; Chrome 80/80; the old refs fail as they should). No cache-key bump: owner, 2026-12-08, "Forget
the cache keys for now, pointless. We're probably not gonna use the native app that much anymore."; libm differences (musl vs glibc hypotf, atan2f, log, exp) are not ruled out by
design, so frame_check runs on every new body or test set. Before 2b: the native self-test turns off focuskern kernels
one at a time (today the box resample failure turns off luma and demosaic too, and the demosaic is never tested), then
the Pillow pass order in fk_box_resample_u8 (eagle: 2400 x 1080 sources differ, 1620 x 1080 either way never), and
focuskern luma and demosaic proven bit-equal to numpy on real RAW windows.

Not covered: a CR3 without a PRVW (native then makes the descriptors from the full JPEG at 1/4 scale with PIL's RGB to
L; the browser leaves them out) and a truncated PRVW (turbojpeg decodes it with zeros, sharplib refuses it).

### 13.4 The Blur Meter left out of the browser (2026-12-08)

Owner: "Motion blur - let's not bother with porting or exposing it at all at the moment. It needs more work on a
fundamental level". Branch web-no-blur: frame.cpp drops the Blur Meter glue (sharp_blur_region, rate_crop, row_cols,
fast_cols) and its arguments; the wasm shrinks from 600,435 to 564,556 bytes. The frame rows carry the blur_* columns
empty, as the native reply does with its Motion switch off (the default), and /api/blurmeter answers off, so the page
hides the Motion view buttons and ignores D; web/app/unported.js hides the Motion measurements switch in Settings,
Experimental (no longer greyed: it is not coming). Kept: box_mb, box_mb_dir and box_es_dirs, the inputs of the score's
smear detector (merged.motion_smear), which is not the Blur Meter; its blur_px >= 30 px branch reads nothing, as
natively with the switch off. Checks: frame_check 300/300, 80/80, 1/1 (the blur_* columns no longer compared), --shift
0/300; Chrome 80/80; engine, smoke, rows, api and page checks pass.
