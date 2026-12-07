# Browser port: Python runtime inventory (agent report, 2026-12-07)

Read-only inventory by an Explore agent for [2026-12-07-browser-port-research.md](2026-12-07-browser-port-research.md),
at magpie 9196276. Counts come from the agent's greps and an AST script; magpie re-read only the lines the research note
cites. Paths are relative to the magpie checkout.

I've built the module table (84 rows) and answered A to E below, with file:line witnesses. Everything was read-only; I modified nothing.

Three findings matter most for sizing the port:
- **More native libraries than the handoff says.** The runtime loads six through ctypes, not three: libsharp, libcrxfast, libfocuskern, libboxkern, the system libturbojpeg, and libc (only for `mallopt`).
- **The score formula is Python-only.** The code that turns readings into the shown score S (level v3, the Fusion Score, and noise, diffraction and Empty Target handling) has no native implementation in use. sharplib does contain a Fusion Score, but at an old model version and not bound (see B).
- **One input to the score uses numpy's random generator.** It sets a per-frame floor that the Box Edges reading depends on. A JS rewrite could not reproduce it without re-implementing numpy's generator (see B).

**How the table was counted**
- **Root:** all paths are under ``.
- **np.:** `grep -c 'np\.'`, so lines that contain `np.`, not occurrences.
- **ctypes:** which native library the module reaches. `via cppbox` means it calls through `cppbox.load()` without importing ctypes itself.
- **Libraries:** taken from real `import` lines, not text mentions.
- **DataFrame API:** some modules use pandas methods (`.to_numpy`, `.iat`, `.groupby`, `to_dict('records')`) without importing pandas. They are marked "DF"; `rawgate.score_frames` is one.
- **Role and numeric work:** from docstrings plus reading the code. Anything I did not trace through the code is marked "inferred".

| module | lines | role | np. | ctypes (lib) | libs | numeric work done in Python itself |
|---|---|---|---|---|---|---|
| af_viewer.py | 9100 | HTTP/orchestration | 20 | N | PIL, pandas, concurrent.futures, http.server, socket, threading, subprocess (folder dialog) | Mostly glue. Packs masks, samples the AF box over a mask grid (4620-4625), copies RGBA in 16 threads (2023-2034). |
| af_field.py | 707 | HTTP/orchestration (CLI, pool driver) | 1 | N | pandas, multiprocessing, concurrent.futures | None, just glue. |
| field/afring.py | 178 | metadata (display-only AF history) | 0 | Y, crxfast | none | None. |
| field/af_target.py | 56 | cache/state/IO | 0 | N | DF | None. |
| field/aliasmap.py | 178 | numeric-compute (display) | 19 | N (via rawedge/rawfeat_cpp) | none | Half-pixel sinc shift of G2, box means, a least-squares fit (111), per-tile z on RAW windows. Display only. |
| field/anchortrack.py | 352 | tracking | 14 | Y, libsharp | threading, ThreadPool | 2x2 binning of greys, integral-image patch search for the anchor point (229-266). |
| field/bandladder.py | 318 | model/scoring-formula (advisory) | 57 | N | none | Full numpy FFT octave filter bank on a 272x272 green-plane window: `_s_plane` 104, `tile_features` 156, 6 Gaussian responses. This is the live path (see A). |
| field/begate.py | 145 | numeric-compute (feeds Box Edges) | 18 | N | none | `lut_map` 2x2 mean to LUT. `coherent_map` (gradient cross energy) only in non-shipped modes. |
| field/blurmeter.py | 568 | numeric-compute | 56 | N (via cppbox, fastbox) | none | numpy fallback `rate` (increments, lstsq 144). Normally the whole call runs in libsharp (485). |
| field/blurscale.py | 705 | UI-support (rating-scale swatches) | 95 | N (tjdec) | PIL | Disc-blur via rfft2 on RGB swatches (276-295), noise model by FFT of patches (473-554), synthetic noise (604). |
| field/bordertaper.py | 62 | numeric-compute (off by default) | 5 | N | none | Taper window, about 20 lines. |
| field/boxbackend.py | 274 | other (backend selection, glue) | 0 | N (via cppbox) | none | None. |
| field/burst.py | 563 | model/scoring-formula (bursts, verdicts) | 74 | N | pandas | Burst grouping, AF-box geometry and behaviour, focus normalisation over DataFrames. Small vectors. |
| field/cachematch.py | 97 | cache/state/IO | 0 | N | none | None. |
| field/cppbox.py | 953 | other (libsharp binding) | 19 | Y, libsharp | none | Array marshalling only. |
| field/cppmodel.py | 518 | model/scoring-formula | 13 | N | none | Logistic `classify` in float32, mirroring sharp.cpp (127-162), plus level and combine rules. Scalars. |
| field/cpus.py | 24 | other | 0 | N | none | None. |
| field/cr3compat.py | 456 | decode (HDR PQ fallback) | 7 | N | PIL, subprocess (ffmpeg, 311) | PQ to sRGB on a full HEVC frame (288-295), only for HDR PQ files. |
| field/cr3.py | 137 | decode (BMFF container) | 0 | N | struct | None (byte parsing). |
| field/cutofflib.py | 210 | numeric-compute + formula | 8 | Y, libsharp | none | `cut_of` and `coarse_z` on 40 radial bins (160-192). |
| field/debugpack.py | 632 | other (debug zip) | 7 | Y, libsharp + crxfast | PIL, rawpy, subprocess (git, 175) | Minimal. |
| field/defocus.py | 190 | numeric-compute | 6 | Y, libsharp | none | Glue. |
| field/denoise.py | 273 | UI-support (denoised panel) | 6 | Y, libsharp | PIL, threading | Pads the block, interpolates the tone curve (231). |
| field/det_backend.py | 445 | detector/NN | 13 | N | ncnn, multiprocessing (spawn + connection), threading | `decode_raw` meshgrid and exp on YOLO output (75-98). |
| field/diffraction.py | 226 | model/scoring-formula | 20 | N | none | Airy MTF, band integrals, width and steepness corrections. Scalars, about 126 code lines. |
| field/drivespeed.py | 184 | other (/proc/diskstats) | 0 | N | threading | None. |
| field/emptytarget.py | 255 | numeric-compute + formula | 32 | N (via rawfeat_cpp, libsharp) | none | numpy FFT cross-spectrum fallback `measure` (126); the libsharp export is tried first. `decide` (219) reaches unrated/S. |
| field/engines.py | 466 | other (settings catalogue) | 0 | N | onnxruntime (probe) | None. |
| field/fastbox.py | 441 | numeric-compute (binding) | 34 | Y, libboxkern | none | HF SNR FFT (385-409); per-pixel work is in C. |
| field/fastframe.py | 318 | decode/orchestration | 2 | Y, libc mallopt | PIL | None. |
| field/fastmeta.py | 225 | metadata | 0 | Y, crxfast | none | None. |
| field/fastsharp.py | 150 | numeric-compute | 25 | Y, libboxkern | none | Percentile, median and direction-bin statistics on candidate arrays. |
| field/filetypes.py | 46 | other | 0 | N | none | None. |
| field/fitutil.py | 20 | numeric-compute | 5 | N | none | Guarded polyfit slope. |
| field/focus_abs.py | 803 | numeric-compute (legacy reference) | 80 | N (native, libfocuskern) | PIL | Full-crop float blurs, gradients, FFT HF SNR (210-227), subject outline fit. Live for `measure_subject` (frame.py:248) and the focusmap numpy fallback. |
| field/focusmap.py | 228 | numeric-compute (display) | 7 | N (via cppbox) | ThreadPool, PIL | Glue (numpy fallback at 79). |
| field/framenoise.py | 389 | model/scoring-formula (noise chain) | 9 | Y, libsharp | none | `resolve` fallback chain for the noise slope a (268-313), about 98 code lines. |
| field/frame.py | 322 | orchestration (per-file analysis) | 15 | N | PIL | BOX resize fallback, diffs. |
| field/heatlib_box.py | 310 | UI-support | 7 | Y, libsharp | none | Glue. |
| field/heatlib_eg.py | 263 | UI-support | 8 | Y, libsharp | none | Glue. |
| field/imgapi.py | 100 | other (C struct mirrors) | 3 | Y (structs only) | none | None. |
| field/levelv3.py | 516 | model/scoring-formula | 13 | N | none | Grid posterior over 750 u-values (263-292), its own erf (175), level and S (353-398). |
| field/libheat.py | 352 | UI-support | 13 | N | threading | Percentiles and masks on heat maps. |
| field/librows.py | 1010 | UI-support | 0 | N | none | None. |
| field/libview.py | 1220 | UI-support | 55 | N (via cppbox) | PIL, threading | Separable Gaussian blur, band and texture maps on the box crop (310-414), quantiles. |
| field/merged.py | 828 | model/scoring-formula | 28 | N | none | Stage A/B z-scores, burst medians, u_abs/u_lim, score_of, bands (479-760). |
| field/meta.py | 253 | metadata | 0 | N | subprocess (exiftool -stay_open, 111), multiprocessing.util | None. |
| field/motion.py | 1008 | tracking (Pan Diff, view only) | 70 | Y, libsharp | threading | Track chaining and IoU over blob lists. Small arrays. |
| field/native.py | 279 | other (libfocuskern binding + self-test) | 43 | Y, libfocuskern | PIL | Self-test against the numpy references (193-266). |
| field/optics.py | 160 | metadata/formula | 0 | N | PIL | Scalar math (sensor diagonal, pixel pitch). |
| field/orf.py | 517 | decode (Olympus) | 14 | N | rawpy, PIL, threading | Full-frame tone-map LUT via bincount (398-426). |
| field/pairscore.py | 321 | model/scoring (Pair Rating) | 6 | N | threading | Medians; scores through merged/bandladder. |
| field/pairs.py | 3787 | numeric-compute + UI (Pair Rating, "proposed") | 183 | N | PIL, ThreadPool, threading | Heaviest numpy (see A). |
| field/parts.py | 640 | detector/NN (part stage) | 45 | N (via cppbox) | onnxruntime, PIL, threading | Normalising and transposing crops for the ONNX models, decoding pose and face outputs. |
| field/paths.py | 143 | other | 0 | N | none | None. |
| field/precap.py | 264 | metadata | 17 | N | DF | Timestamp gaps and medians. |
| field/ratings_db.py | 495 | cache/state/IO | 0 | N | sqlite3 | None. |
| field/rawcrop.py | 999 | decode + numeric-compute | 81 | Y, crxfast | rawpy, threading | numpy Malvar demosaic `_demosaic` (636); `_luma_np` (764); synthetic noise patches with numpy random generator (937-995); Bayer notch FFT (850-877, display). |
| field/rawedge.py | 513 | numeric-compute | 41 | Y, libsharp | none | numpy reference `read_numpy` (369): separable derivative filters on green planes. Live for mask ROIs and Border Taper (506-513). |
| field/rawfeat_cpp.py | 615 | numeric-compute (binding) | 15 | Y, libsharp | rawpy | Falls back to the rawfeat numpy reference. |
| field/rawfeat.py | 535 | numeric-compute (numpy reference) | 48 | N | rawpy | rfft2 band powers of RAW planes (106-206), optical-black and margin statistics. Fallback plus `plane_offsets`. |
| field/rawgate.py | 1049 | model/scoring-formula + RAW step | 36 | N | DF | `plane_means` and `plane_mask` (478-514); `score_frames` competition rank (904-1049); `merged_inputs` (770). |
| field/rawrender.py | 286 | decode (RAW view) | 28 | Y, crxfast | PIL, threading | Full-frame numpy render fallback in strips (161-196). |
| field/readout.py | 148 | metadata | 0 | N | subprocess (exiftool, 131) | None. |
| field/regdetail.py | 961 | numeric-compute + cache | 64 | N (via rgdlib) | concurrent.futures, DF | Green planes, `apply` burst terms (729-830), self-test synthesis (875-905). |
| field/report.py | 251 | other (CLI plots) | 7 | N | pandas, matplotlib, PIL | Plot data. |
| field/rgdlib.py | 220 | numeric-compute (binding) | 8 | Y, libsharp | none | None. |
| field/roi.py | 214 | UI-support/geometry | 23 | N | none | Mask dilation via cumsum box filter (32-55), polyline simplification (100-131). |
| field/score_target.py | 234 | model/scoring orchestration | 17 | N | pandas | DataFrame rescoring and burst summaries. |
| field/sessionlog.py | 256 | cache/state/IO | 0 | N | threading | None. |
| field/sharp.py | 214 | numeric-compute (legacy reference) | 32 | N (native) | none | 64-row stripe gradients, local range, `_top_ratio`. Fallback for fastsharp. |
| field/stackmap.py | 193 | UI-support | 14 | N | none | nanmax and argmax over chunk maps. |
| field/subject_cpu.py | 510 | numeric-compute (binding) | 27 | Y, libsharp | none | Mask cell grid via reduceat (296), pack and unpack. |
| field/subject.py | 784 | detector/NN | 25 | N | onnxruntime, PIL, threading | Letterbox (468), NMS (452), mask = sigmoid(coef·proto) then resize (597). |
| field/subject_target.py | 147 | cache/state/IO | 4 | N | DF | None. |
| field/submeasure.py | 248 | numeric-compute (binding) | 12 | Y, libsharp | none | None. |
| field/tjdec.py | 154 | decode | 2 | Y, libturbojpeg | threading | None. |
| field/trackjob.py | 98 | orchestration (pool jobs) | 0 | N | none | None. |
| field/track.py | 2264 | tracking | 90 | Y, libsharp | ThreadPool, PIL | Phase correlation `bg_shift` (275-296), colour histograms `_chist` (1117), Lab distances. |
| field/viewer_registry.py | 61 | cache/state/IO | 0 | N | none | None. |
| field/viewpass.py | 196 | numeric-compute (RAW view) | 25 | Y, crxfast | none | numpy fallback `_view_pass_np` (175): guided filters and unsharp mask on full RGB. |
| field/workload.py | 516 | orchestration (ElasticPool) | 0 | N | threading | None. |
| field/__init__.py | 1 | other | 0 | N | none | None. |
| launch.py | 2319 | other (setup) | 0 | Y (probes turbojpeg) | subprocess, socket, ncnn/rawpy probes | None. |

**A. Heavy numpy on images or large arrays**

Live on the normal path:
- **`bandladder.tile_features`** runs per frame on a 272x272 plane pair: rfft2, then six irfft2s (`field/bandladder.py:104-115`, `156-181`). It is called from `field/regdetail.py:120`. `bandladder.py:26-27` and the comment at `regdetail.py:118` say the sharplib export returns zone means only, so numpy is the path in use.
- **`rawcrop.noise_patches`** builds a 128x1152 synthetic mosaic per scored frame, then runs the native shrink, demosaic and tone (`field/rawcrop.py:937-995`).
- **`pairs.py`**, the Pair Rating feature (marked "proposed"):
  - FFT low-pass (`field/pairs.py:419-422`)
  - FFT normalised cross-correlation (`ncc_map`, 439-447)
  - cross spectra (`cross_radial`, 502-552)
  - wavelet Wiener shrink (321-392)
  - anchor blurs plus shaped noise (567-576)
  - develop via demosaic and an einsum matrix (`pairs.py:1783-1795`)
  - Newton fits with `linalg.solve` (627-690)
- **`blurscale.py`**: rfft2 disc blur on RGB (`field/blurscale.py:276-295`) and FFT noise PSD (`473-554`, `584-601`).
- **Detector pre/post-processing**: `field/subject.py:468-486` (letterbox), `subject.py:597-608` (mask matmul and resize), `field/parts.py:185-233`.
- **Tracking**: `field/track.py:275-296` (phase correlation on reduced greys) and `track.py:1117-1139` (4096-bin histograms).
- **Library View display**: `field/libview.py:310-414` (Gaussian band and texture maps); `field/aliasmap.py:95-121` (inferred: not traced in code).
- **Viewer RGBA fill**: `af_viewer.py:2023-2034`, about 134 MB per full RAW frame.
- **Subject Target masked RAW Edge Width**: `field/rawedge.py:369` (`read_numpy`), used whenever a mask is set (`rawedge.py:510`).
- **Subject features**: `focus_abs.measure_subject` (`field/focus_abs.py:733`, via `frame.py:248`); its hot loops go to libsharp via submeasure where available (inferred).

Fallback only, when an export is missing:
- `rawrender._render_numpy` (`field/rawrender.py:161-196`, a full-frame demosaic)
- `viewpass._view_pass_np` (`field/viewpass.py:175`)
- `emptytarget.measure` FFT (`field/emptytarget.py:126`)
- `blurmeter.rate` (`field/blurmeter.py:485-491`)
- `focusmap._measure_numpy` (`field/focusmap.py:79`)
- `rawfeat.py` (rfft2 at 187-188)
- `sharp.measures`
- `rawcrop.tone_m` numpy branch (`field/rawcrop.py:822-841`)

Live only when the optional focuskern is not built: `rawcrop._luma_np` and `_demosaic` (`field/rawcrop.py:757-761`, `636-670`). That is the RAW Box scoring grey; `native.py` says the C kernel is bit-identical.

Fallback only for HDR PQ files: `cr3compat._pq_to_srgb` on a full frame (`field/cr3compat.py:288-295`). Olympus files: `field/orf.py:398-426`.

**B. Formulas that reach the shown score S and exist only in Python**

The chain is `rawgate.score_frames` (`field/rawgate.py:904`) → `merged.burst_explain` (`field/merged.py:577`) → `levelv3.level_of` (`field/levelv3.py:353`). Sizes are code lines (no blanks, comments or docstrings), counted with a Python AST script. Whole-file numbers are upper bounds.

Reaches S or decides whether a frame is rated:

| file | code lines | what |
|---|---|---|
| `field/levelv3.py` | 351 (whole file) | grid posterior, own erf, limit, S = 100·2^-(u-u_lim) |
| `field/merged.py` | 463 (whole file) | Stage A/B, u_abs, score_of, bands, caps; includes advisory and explanation code |
| `field/rawgate.py` 679-1049 | 284 | `merged_inputs`, `resolve_noise`, `score_frames`, rank |
| `field/diffraction.py` | 126 | Airy disc and corrections |
| `field/framenoise.py` 174-313 | 98 | the slope a chain |
| `field/emptytarget.py` 184-255 | 47 | decide, which unrates a frame |
| `field/cutofflib.py` 160-210 | 34 | `raw_cut`, which enters the posterior |
| `field/optics.py` | 93 | sensor diagonal to pitch to Airy (inferred path) |
| `field/cppmodel.py` | 309 | `classify` is mirrored in C++ (`cppmodel.py:127-162` says "order of src/sharp.cpp classify()"); `scoring_box`, combine and levels are Python only |

Inputs that S reads, computed in Python:
- **Noise Range Floor**: `field/rawcrop.py:937-995` (42 lines) plus `field/begate.py` (79). It sets the per-frame floor that the stored Box Edges reading depends on.
  - It uses `np.random.default_rng(20261027).standard_normal`, numpy's own generator. A JS rewrite cannot match the stored values without porting that generator exactly; Pyodide would match.
- **Masked RAW Edge Width**: `rawedge.read_numpy`.
- **Plane means and masks**: `rawgate.plane_means` and `plane_mask`.

Advisory only (shown, no weight in S since merged14, per `field/merged.py:13` and `:490`):
- Burst Octaves: `field/bandladder.py:196-295`, 60 lines.
- Green Detail: `field/regdetail.py:729-830` (`apply` and its terms), 77 lines.

Also in the scoring chain:
- `field/score_target.py`: 186 lines, a DataFrame driver.
- `field/burst.py`: 401 lines, verdicts and burst summaries.

Evidence for "Python only": no `sharp_fusion` binding anywhere under `field/`, `af_viewer.py`, `af_field.py` or `launch.py`. sharplib does have `include/sharp/fusion.h` and `src/fusion.cpp` (`sharp_fusion_score_burst`), but its header says "merged14 / CADG". It has no level v3 and is not used.

One more cross-platform risk: `cppmodel.py:151-153` relies on glibc's correctly rounded `expf`. A browser runtime (Pyodide's or JS's math library) may differ by an ulp (inferred).

**C. Parallelism**

Process pools:
- **Viewer analysis pool**: `workload.ElasticPool`, sharded `ProcessPoolExecutor` (`af_viewer.py:2788-2805`, `field/workload.py:162-231`).
  - Initializer: `af_field.init_tracked` → `_init_box`, which loads libsharp per worker.
  - Task: `af_field.tracked_work` or `timed_work`, which runs `cr3compat.work` → `af_field._work` → `boxbackend.analyse` (`af_field.py:176-187`, `cr3compat.py:407`). That is the fastframe JPEG crop decode, the libsharp box features and the RAW step `rawgate.add_to_row`.
  - Per-worker state lives in shared memory (`multiprocessing.Array`, `af_field.py:190-208`).
  - Re-analysis uses `pool.map(cr3compat.work …)` (`af_viewer.py:3550-3557`).
  - Burst tracking submits `trackjob.measure_box`, `subject_cpu` and `roi_job` (`af_viewer.py:5097`, `5220-5227`).
- **af_field CLI**: `ProcessPoolExecutor(a.j, initializer=_init)` running `_work` (`af_field.py:643`). Burst Registration uses `ProcessPoolExecutor(jobs, initializer=regdetail.worker_init)` (`af_field.py:451`), with tasks `regdetail.plan_task` and `frame_task` (`field/regdetail.py:596-650`).
- **GPU detector child**: `mp.get_context('spawn')` (`field/det_backend.py:313`), talking over a `multiprocessing.connection` Listener/Client socket (`det_backend.py:171`, `208`, `340`).
- **Start method**: nothing in the repo calls `set_start_method`. Comments (`af_field.py:51`, `af_viewer.py:75`) and ARCHITECTURE.md:56 say forkserver on Linux. Inferred: this relies on Python 3.14's default.

Thread pools:
- `focusmap` executor (`field/focusmap.py:43`)
- `track._Ahead` look-ahead decodes (`field/track.py:635`)
- `anchortrack` prep and run (`field/anchortrack.py:300`, `319`)
- `pairs.Manager` three single-worker pools (`field/pairs.py:2330-2332`)
- viewer measurement and motion pools (`af_viewer.py:2673`, `2716`, `5276`, `5342`, `6758`)
- RGBA fill (`af_viewer.py:2033`)
- many daemon threads (`af_viewer.py:2181-2182`, `3239`, `3337`, …)

Native threads (`THREADS`, `JPEG_THREADS`): crxfast decode and render (`field/rawcrop.py:401`, `field/rawrender.py:61`).

**D. File I/O**

Reads:
- **CR3 header and embedded JPEG**: `os.open` + `os.pread` + `posix_fadvise` (`field/cr3.py:23-60`, `read_head` 116-122). Also `field/precap.py:107` (pread) and `field/fastframe.py:70` (`open('rb')`).
- **CR3 RAW**: the C library opens the file by path itself. `crxfast_open(os.fsencode(path))` (`field/rawcrop.py:359`), `crxfast_read_meta_path` (`field/fastmeta.py:145`, with a `_buf` variant at 149), `crxfast_af_history_path` (`field/afring.py:143`). The rawpy fallback also reads by path. All of these assume a filesystem.
- **JPEG decode**: from bytes in memory (`field/tjdec.py`). Full JPGs are read with `open().read()` (`af_viewer.py:1926`, `1998`).
- **Metadata**: exiftool by path, or by a header copied to a temp file in /dev/shm (`field/meta.py:111-125`). Also `exiftool -` on stdin (`field/readout.py:131`).
- **XMP / sidecars**: none found. The only grep hit is `field/cr3.py:9`, which mentions the XMP uuid box inside the CR3.
- **Ratings**: `csv.DictReader` (`af_viewer.py:622`, `1503`) and `sqlite3.connect` (`field/ratings_db.py:140`).
- **Caches**:
  - `json.load` of `cache.json` (`af_viewer.py:2308`, `af_field.py:600`)
  - `regdetail` (`field/regdetail.py:277`)
  - `motion` (`field/motion.py:976`), `pairscore` (`field/pairscore.py:302`)
  - `pairs` npz (`field/pairs.py:2239`) and picks CSV (`pairs.py:2346`)
  - config, marks and tracked state (`af_viewer.py:1243`, `4075`, `4355`, `4377`)
- **Folder scan**: `os.scandir` (`af_viewer.py:2381`, `2416`, `1533`); `os.walk` (`af_field.py:101`).
- **mmap**: not used. The "mmap" hits in `fastframe.py` are glibc `mallopt` tuning.

Writes: everything in ARCHITECTURE.md lines 296-314 (cache.json, regdetail-*.json, tracked.json, ratings csv/sqlite/bak, culls.csv, marks.json, motion_anchors.json, workers.json, config.json, picks.csv), mostly atomic tmp-then-`os.replace`. Writes not in that table:
- session logs (`field/sessionlog.py:148`)
- motion cache (`field/motion.py:991`) and pairscore cache (`field/pairscore.py:319`)
- pairs `.npz` (`field/pairs.py:2216`)
- ORF preview cache (`field/orf.py:508`)
- debug zip (`field/debugpack.py:628`)
- viewer registry, under the scratch folder (`field/viewer_registry.py:48`)
- exiftool temp heads in /dev/shm (`field/meta.py:124`)
- prepared previews in `CACHE_DIR/previews` (`af_viewer.py:3880-3906`)
- **Cull copies** go to the user's copy folder, which may be outside the state folder (`af_viewer.py:1701`, opened with `'xb'`).

**E. System facilities**

| facility | where |
|---|---|
| sqlite3 | `field/ratings_db.py` only |
| threading | 43 matching lines in `af_viewer.py`, plus about 15 field modules (table) |
| socket | `af_viewer.py:6339` (MSG_PEEK) and `:8858` (UDP, local-IP probe); `launch.py:1943` |
| http.server | `ThreadingHTTPServer` (`af_viewer.py:63`, `9046`) |
| subprocess | exiftool (`meta.py:111`, `readout.py:131`), ffmpeg (`cr3compat.py:311`), git (`debugpack.py:175`), folder-picker dialog (`af_viewer.py:1375`), launch.py |
| os.fork | no hits; process pools start workers implicitly (forkserver or spawn) |

**Not checked:** the internals of `merged.burst_explain` and `motion_smear` beyond lines 600-700. Whether every libsharp fallback in A is reachable on a current sharplib build. The HTTP request handler beyond the lines cited.