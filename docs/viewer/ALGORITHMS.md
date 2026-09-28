# Algorithm map

This page lists every algorithm of the viewer and the field CLI under one short name, shows what feeds into what, and says what turns each one on or off. The other pages ([FOCUS-MODEL.md](FOCUS-MODEL.md), [ARCHITECTURE.md](ARCHITECTURE.md), [USER-GUIDE.md](USER-GUIDE.md)) explain each algorithm in depth; they use the same names next to the code names.

Every algorithm has a two-word name. New algorithms are marked *(proposed)* until their name is approved. The code names (modules, functions, columns) stay as they are.

## Contents

- [Glossary](#glossary)
- [What feeds into what](#what-feeds-into-what)
- [Switches and fallbacks](#switches-and-fallbacks)
- [Keeping this page current](#keeping-this-page-current)

## Glossary

### Inputs and decoding

| Name | Code name | What it does | Output goes to |
|---|---|---|---|
| Maker-note Reader | `field/fastmeta.py` (`fastmeta.get`), `field/meta.py` (exiftool) | Reads the AF area, the AF box, ISO, lens, focus distance and the other EXIF and maker-note tags from the CR3 header. | Every frame row: the AF box for all box measures, ISO for the ISO terms, the AF panel. |
| Region Decode | `field/tjdec.py` (`decode_gray`) | Decodes only the region around the AF box (or a DCT-scaled whole frame) of the embedded full-size JPEG, grey only, with libjpeg-turbo. | The grey crops that every JPEG measure works on; thumbnails and previews. |
| RAW Decode | `field/rawcrop.py` (`sensor`, `info`): crxfast, else rawpy | Decodes a window of the RAW Bayer mosaic of a CR3. | RAW Detail, Tone Match, Bayer Denoiser. |

### Focus scoring of the AF box

| Name | Code name | What it does | Output goes to |
|---|---|---|---|
| Edge Steepness | `es`, `field/sharp.py` (`measures`) | Steepness of the strongest edges in the box (gradient over local grey range, about 1 / edge width in px), at the burst's contrast floor. | Burst Normalisation (`es_rel`), Fusion Score (`es`), the AF panel's "Old" rows. |
| Absolute Focus | `field/focus_abs.py`: box model `fa2` (`p_sharp` from `tile75` and `hf_snr` with an ISO term), bird model `fa4` (`p_bird`) on top when a subject was found; `MODEL_V` `fa4c` | Absolute, noise-robust P(sharp) of the AF box without a burst reference. | `fa_p`, `fa_band` of rows from the `python` and `numpy` box backends; the band and `p_sharp` shown for those rows; the `numpy` Focus Map. |
| Detail Contrast | `field/cppmodel.py` (`classify`, `lib_band`): the library's `SHARP_MODEL_CONTRAST` on the `lib_*` features of the `cpp` box backend; `MODEL_V` `lib3g16c` | P(sharp) from how much steeper the fine detail (`es_c50`) is than the outlines (`es_n50`), plus the outline blur (`ob_q25`). No ISO term (the features are noise-corrected). This is what the code and the page call the "library p". | The box band of `cpp` rows when no Fusion Score exists; the `fa_p` input of the Fusion Score; the `cpp` Focus Map; the Library view's "Library score"; the tracked frames' "Library p". |
| Texture Fallback | `cppmodel.lib_band`, `lib_p_tex`, `lib_tx_ok` (library `SHARP_TEX`) | When a box has no edge tile but holds texture above the grain, scores the texture instead of giving *no edge*. | The Detail Contrast band. |
| RAW Detail | `field/rawfeat_cpp.py` (C++), `field/rawfeat.py` (numpy reference): `lum_r2post`, `lum_z2_log10` | Fine-detail features of the AF box from the RAW Bayer mosaic, measured against the sensor's noise model. | The Fusion Score. |
| Noise Gate | `field/rawgate.py` (`gate`, `add_to_row`), `GATE_V` `g2` | Decides per frame, before any RAW decode, whether RAW Detail is worth computing (JPEG noise `fa_sn` ≥ the Noise Anchor threshold of the frame's camera setting, 2.3 on the labelled R5 Mark II shoot; without a calibration the static rules: R5 Mark II `fa_sn` ≥ 2.3, other bodies ISO-equivalent ≥ 1600; always ISO ≥ 1600). | `raw_gate`, `raw_why`; RAW Detail runs only where it says *on*. |
| Noise Anchor *(proposed)* | `field/rawgate.py` (`calibrate`, `calibration`, `ratio_threshold`), `CAL_V` `na1`; the calibration file `gate_calib.json` | When a folder is opened, before the analysis pass: for each camera setting (EXIF Model, high-ISO noise reduction, picture style, sharpness) not yet calibrated, measures `fa_sn` of up to 24 single-box frames at ISO ≥ 1600 spread across ISO, and sets the Noise Gate threshold to 2.3 × the ratio of their JPEG noise to the labelled shoot's at equal ISO (ratio clamped to 0.4–1.0). No labels. A calibrated setting keeps its entry. | The Noise Gate threshold; `raw_why`; the API's `gate` and the tooltip of the box-backend status. |
| Fusion Score | `field/merged.py` (`score`, `which`), `rawgate.score_frames`; `MODEL_V` `merged2` | Logistic model on five JPEG features (`fa_p`, `es`, `fa_tile75`, `fa_hf`, `fa_ob`) and the two RAW Detail features, with an ISO interaction (`main`); the JPEG-only model `J5` where the RAW features are missing or ISO is below 1600. | `mg_p`, `mg_model`; the AF-box band of `cpp` rows (merged bands 0.90 / 0.70 / 0.40); the "Merged model" row and the Library view headline P(sharp). |
| Outline Blur | `cppmodel._wrongpart`, and the same rule inside `focus_abs.classify` (`OB_SOFT`, `OB_MIN_N`) | A passing box whose major edges (outline, markings) are wide (median outline blur ≥ 3 px on the `cpp` rows, ≥ `OB_SOFT` on the others, from at least 22 edge points) becomes *wrong part sharp*: a crisp twig or grass blade over a soft subject. | The box band. |
| Subject Veto | the subject stage of `focus_abs.classify` and `cppmodel.classify_row` (`p_bird`, `fa_s_*` / `cs_*` / `hs_*`) | With a subject of the active source near the box: `p_bird` < 0.5 turns a passing band into *wrong part sharp*; no subject found near the box caps a passing band at *unsure*. On `python` / `numpy` rows, `p_bird` also sets the band when the subject's outline was measured (the `fa4` bird model); on `cpp` rows it only vetoes. Skipped when the AF box has no measurement of its own (*no edge* / *no data*) and the subject mask covers none of it (`focus_abs.box_off_subject`, `BOX_OFF_COV` 0.0, `fa4c`): the box keeps *no edge* / *no data*, so a subject elsewhere in the frame no longer rates an empty box. Subject and AF+Subject modes are unchanged. | The AF-box band. |

### Subjects

| Name | Code name | What it does | Output goes to |
|---|---|---|---|
| Subject Detector | `field/subject.py` (`find_subject`), `field/det_backend.py`: YOLO11m-seg through ncnn (Vulkan GPU) or onnxruntime | Finds the subject (people, animals, vehicles) near the lagging AF box, with its segmentation mask. | The YOLO source (`fa_s_*`, `fa_z_*`, `subj_box`, `fa_sm_*`); the seed of the Guided Crawler; Parts Finder; Detector Tracker. |
| Region Crawler | Camera source: `field/subject_cpu.py` `camera()`, library `sharp_subject_rgb` | CPU subject finder: grows the subject's mask from the camera's AF box on a colour decode of the search region. No neural network. | The Camera source (`cs_*`, `cs_box`, `cs_sm_*`); the mask Occluder Rejection and the Guided Crawler compare against. |
| Guided Crawler | Hybrid source: `subject_cpu.hybrid()`, library `sharp_subject_rgb_seeded`, and `sharp_subject_rgb_hybrid` when a Camera mask agrees (`HYBRID_V` `h2`) | The same finder seeded with the detector's mask: the detector decides whether there is a subject and where, the finder removes occluders from its mask. Falls back to the detector's mask when the finder separates nothing (`hs_fallback`). | The Hybrid source (`hs_*`, `hs_box`, `hs_sm_*`). |
| Defocus Cue *(proposed)* | `field/subject_cpu.py` `camera()` (`DEFOCUS_CUE`, `CAMERA_V` `c3`), `field/defocus.py` (`region_map`, `make_cue`), library `sharp_subject_dfx_rgb` and `sharp_defocus_cue` | Adds the Defocus Map of the region decode to the Region Crawler: a histogram term on the log blur sigma per cell next to the colour terms, and pairwise weights that drop where the blur changes. Separates a sharp subject from a blurred background of the same colour. Flat cells (sky) carry no evidence; a weak result falls back to colour alone (a ground band in the subject's plane), and when colour finds no subject an unsure cue result is dropped. Runs on region decodes of DCT scale 1 or 2 only. | The Camera source's mask (and through it the Hybrid source and the occluder-exclusion reference). |
| Occluder Rejection | library `sharp_measure_mask_ex_u8` with `SHARP_MASK_REJECT`; `subject_cpu.REJECT`, `subject_cpu.source_exclusion` | Drops the subject tiles that a foreign object in focus (twig, leaf, grass blade, wire) crosses, by following sharp edges that continue from outside the mask into it. | The Subject-mode features (`*sm_*_all`, `sm_tiles_rej`, `sm_rej`); the "Rejected tiles" hatching. |
| Subject Tiles | Subject-mode features: `subject_cpu.mask_features`, library `sharp_measure_mask_ex_u8`; `cppmodel.SUBJECT_VARIANT` | Measures sharpness inside the subject's mask wherever the AF box is: by default over every qualifying tile after Occluder Rejection (`*_all`); the sharpest 3 × 3-tile zone (`*_best`, `sm_zone`) is kept as an option. | Subject Score. |
| Subject Score | `cppmodel.classify_subject`, `SUBJECT_COEF` per source | Logistic P(sharp) and band of the whole subject from the Subject-mode features. | The Subject-mode bands (`sub.camera`, `sub.yolo`, `sub.hybrid`). |
| Parts Finder | `field/parts.py` (`subject_parts`, `part_verdict`): YOLO11-pose for people, RTMPose-m (AP-10K) for animals | Finds eye, head, upper body and body of the detector's subject and measures each with the sharpness library, in Canon's priority order. | `pt_*` columns; the "Subject parts" boxes on the image. |
| Mode Combiner | `cppmodel.combine`, bands `mix.<source>` | The former AF+Subject mode: one band per source from the AF-box, Subject and part bands. The page no longer offers it; the server still computes and stores it. | The `mix.*` band columns of the ratings file only. |

### Bursts

| Name | Code name | What it does | Output goes to |
|---|---|---|---|
| Burst Grouping | `field/burst.py` `group` | Splits a folder into bursts: a new burst after a gap over 0.3 s, a new folder, or a change of drive or Servo settings. | `burst`, `i`, `t_ms`; everything burst-wise below; burst headers and the filmstrip. |
| Burst Normalisation | `burst.focus_scores`, `burst.verdicts` | Edge Steepness at one contrast floor per burst, divided by the burst's 75th percentile (`es_rel`), with fallbacks to optics, style or folder references; the old burst-relative verdict. | `es`, `es_ref`, `es_rel`, `verdict`; the AF panel's "Old" rows; `es` feeds the Fusion Score. |
| Box Behaviour | `burst.box_geometry`, `burst.box_behaviour` | Head or body box, jumps, head/body flips and frozen boxes along the burst. | `box_kind`, `jump`, `kind_flip`, `frozen`; the AF panel, the "Frozen box" filter. |
| Focus Distance | `burst.focus_distance` | The lens focus distance that belongs to each image (the tag lags by 2.5 frames), depth of field, and focus hunting. | `fd_img`, `dof_mm`, `fd_rev`; the focus-distance trace over the filmstrip bars (solid on `fd_img`, dashed where it falls back to the `fd_mm` tag). |
| Burst Ranking | `af_viewer.py` scoring (`rank`, `n_ranked`) | Ranks frames by the active band's p within each burst; *wrong part sharp* frames rank last. | The ★ / ☆ marks, "Best of each burst" and "Top 3 of each burst" filters. |

### Display only

None of these change a stored row, a band or a cache version.

| Name | Code name | What it does | Output goes to |
|---|---|---|---|
| Focus Map | `field/focusmap.py` | Measures every 512 px chunk of the whole frame like an AF box: Detail Contrast p with the library, else the `fa2` box p of Absolute Focus. | The Focus map overlay (G). |
| Defocus Map *(proposed)* | `field/defocus.py` (`defocus_map`, `region_map`, `to_mm`), library `sharp_defocus_map_u8` | Blur sigma in px per 4 px cell, from the range ratio (local max minus min against the gradient peak) on an image pyramid, with the noise measured from the gradients. Cells without evidence stay empty. `to_mm` converts sigma to the distance from the focus plane with the thin-lens model. | The Defocus Cue; Defocus View. |
| Lens Floor *(proposed)* | `field/lensfloor.py` (`calibrate`, `lookup`), `CAL_V` `lf1`; the calibration file `lens_floor.json` | The in-focus blur floor of the Defocus Map per camera, lens, f-number, picture style and sharpness strength. Measured from the opened folders: the median Defocus Map sigma inside the AF box of up to 24 single-box frames that the analysis rates sharp (an analysis band, not a human rating), pooled over the folders opened, never below the diffraction Airy sigma 0.42 × 0.55 µm × N / pitch. Needs 6 measurable frames; until then there is no floor, and the reason is shown. No generic fallback. A set floor stays. | The mm readout of Defocus View. |
| Defocus View *(proposed)* | `field/defocusview.py`, `GET /api/defocus` | The Defocus Map of the AF box plus half its long side on every side, as a colour image (log sigma from 0.5 px, blue, to 16 px, red; cells without evidence stay clear) and the sigma grid; the page converts a cell's sigma to mm from the focus plane with the thin lens (`to_mm`) and the Lens Floor. | The Defocus layer of the library view. |
| Reference Swatches | `field/blurscale.py` (`swatch_png`, `snapshot`); the grade limits are the Blur Scale (`LIMITS_PX`) | A sharp crop of the shoot (or a pattern) blurred with a disc of each Blur Scale grade's size, plus the focus miss each grade means. | The blur-scale panel (R). |
| Noise Matching | `field/blurscale.py` (`noise_model`, `frame_noise`, `add_noise`); `BlurScale.swatch` in `af_viewer.py` | Adds the noise of the frame on screen to each Reference Swatch after the blur: strength from `fa_sn`, grain from the noise spectrum of flat tiles near the AF box, a level curve over brightness, minus the reference noise the blur kept (spectral subtraction). | The blur-scale swatches (display only). |
| Library View | `field/libview.py` (library `sharp_measure_debug_u8`) | Shows what the sharpness library sees in the AF box or the subject: grain, noise blocks, tiles, edges, outline points, and the terms of each score. | The library view panel. |
| Tone Match | `field/rawcrop.py` `grey`, `tone_curve` | Demosaics the RAW window (Malvar-He-Cutler), converts it to linear luma and maps it onto the embedded JPEG's grey levels with a tone curve fitted on the frame itself. | The library view's RAW decode; the Bayer Denoiser's output levels. |
| Bayer Denoiser | `field/denoise.py`, library `sharp_raw_denoise_grey` | Cross-channel Wiener denoiser on the RAW Bayer window of the analysed region. | The denoised RAW panel of the library view. |
| Detector Tracker | `field/track.py`, tracker `combined` | Follows a subject the user marked through its burst: Subject Detector detections near the prediction first, the Template Tracker's match when no detection fits, else the frame is coasted. When the prediction lies less than half inside the frame and nothing in the frame holds the subject, the track ends there (`out`, no box, not measured). After `out` or `lost`, a detector pass on a growing region around the last box takes the subject up again (`reacquired`: same class, confidence at least 0.65, about the last box's size). | The tracked box and the tracked frame's band and "Detail Contrast · library p" (T). |
| Template Tracker | `field/track.py`, tracker `classic`: library `sharp_track_peaks` (`sharp_track_match` is bound for single matches) | Weighted normalised cross-correlation of the subject's grey patch on 1/8-scale decodes, scored against distance, scale change and background motion. Ends the track as `out` when the subject leaves the frame, like the Detector Tracker, but never re-acquires: its template scores as high on background as on a returning subject. | The same as the Detector Tracker; also its fallback inside every frame. |
| Crawl Tracker *(proposed, parked)* | `field/track.py`, tracker `crawl`: library `sharp_crawl_at` (`src/crawl.cpp`, on top of `sharp_subject_rgb_seeded`), `sharp_track_peaks` | Follows the marked subject without a neural network. Every frame, candidate boxes (the Template Tracker's match, the peak of a colour back-projection of the subject's colour histograms, the prediction) are crawled with the Region Crawler's seeded finder on a 1/4-scale colour decode, seeded with the previous frame's subject mask. A crawl holds the subject when its area, size step, overlap with the placed prior, mean Lab colour and colour likelihood stay within limits; its mask re-centres and re-sizes the box and updates the template (masked pixels only), the colour model and the prior. After two coasted frames only crawls that pass the stricter re-acquisition limits count. Ends as `out` or `lost` like the Detector Tracker; after that, NCC peaks and the colour peak in a region that grows for at most two frames are crawled and held to the re-acquisition limits (`reacquired`); large templates are searched on a reduced frame and at most the three strongest NCC peaks are crawled per frame. The Defocus Cue can join the crawls (`sharp_crawl_at_dfx`, `R52_CRAWL_DFX=1`), but it is off: it pulls a crawl to the in-focus plane rather than to the subject (notes/defocus-wire.md). Parked: the code stays, but K offers it only while the experimental *Crawl Tracker* option is on. On the test bursts it follows fewer frames than the Detector Tracker (notes/burst-track.md). | The same as the Detector Tracker, plus the tracked mask outline. |
| Nano Tracker *(proposed)* | `field/track.py`, tracker `nano`; `field/nanotrack.py`: NanoTrackV3 (a Siamese network, about 2 MB) on onnxruntime, CPU | Follows the marked subject with a small tracking network. Every frame, a search crop around the predicted position (twice the box plus context) is decoded straight from the JPEG at the reduced DCT scale that still gives about 255 px; the network scores a grid of cells against the subject's template, and the best cell after a scale and aspect penalty and a centre window gives the new box (`NANO_OK` 0.95 on the cell's object score). Below that score the subject may have jumped or been hidden: the Subject Detector looks near the prediction (association as in the Detector Tracker) and, if it finds the subject, makes a fresh template from the detection; without a detection the Template Tracker's match (the seed's template) is tried; else the frame is coasted. `out`, `lost` and `reacquired` as in the Detector Tracker (a lost subject is taken up again by a detection). The score stays near 1 also when the box has drifted onto part of the subject, so it is a weak drift signal. Opt-in: on the test bursts it agrees with the Detector Tracker about as often, at a fraction of the detector calls (notes/burst-track.md). | The same as the Detector Tracker. |
| Tracked Bands *(proposed)* | `af_viewer.py` `tracked_overlay`, `POST /api/track/apply`, `/api/track/undo`, `GET /api/tracked`; `tracked.json` in the state folder | Applies a burst track (U): the tracked box of each frame is measured in place of the camera's AF box (Detail Contrast p and band), frames without a tracked box get *no subject*, and Burst Ranking reruns on those values. Kept as an overlay per folder and burst; the stored rows and caches are unchanged. Shift+U removes it. | The burst's bands, P(sharp), ranks and burst summary in every rating mode, marked T and "tracked" in the page. |

### Compute backends

These change speed, not the meaning of a score. The `cpp` backend changes which focus model scores a row.

| Name | Code name | What it does | Output goes to |
|---|---|---|---|
| Box Backend | `field/boxbackend.py` (`resolve`): `cpp`, `python`, `numpy` | Picks the code that measures the AF box. `cpp`: the C++ library (`field/cppbox.py`), rows scored by Detail Contrast and Fusion Score. `python`: `field/fastframe.py` with the `r52fb` kernels. `numpy`: `field/frame.py`. `python` and `numpy` rows are scored by Absolute Focus and share one cache family. | `box_backend` of every row. |
| Detector Engine | Settings dropdowns (saved in `config.json`): `det_mode`, `det_backend`, `det_model`, `ort_provider`, `ort_threads`, `parts_person`, `parts_animal`, `nano_variant`; each is overridden by its `R52_*` variable (`R52_DET_MODE`, `R52_DET_BACKEND`, `R52_SUBJECT_MODEL`, `R52_ORT_PROVIDERS`, `R52_ORT_THREADS`, `R52_PARTS_PERSON_MODEL`, `R52_PARTS_ANIMAL_MODEL`, `R52_NANO_BACKBONE` / `R52_NANO_HEAD`). | Options that cannot run are greyed with the reason. A detector model or pose model other than the default is part of the YOLO, Hybrid and parts versions (`frame.source_versions`, `parts_version`), so its results are found again and never mixed with another model’s; mode, backend, provider and threads do not change them (the mode rules of `det_complete` apply). |
| Exact Kernels | `field/native.py`, `field/native/r52fa.c` | Compiled Gaussian blur, local range and run kernels for `focus_abs` and `sharp.py`, bit-identical to numpy (self-tested on load). | Speed of the `numpy` path. |
| Fast Kernels | `field/fastbox.py`, `field/fastsharp.py`, `field/native/r52fb.c` | Whole-feature compiled passes for the `fa_*` and `es` features of the `python` backend. | Speed of the `python` path. |

## What feeds into what

Solid arrows feed a stored score or band. Dashed arrows are display only.

### Focus scoring

```mermaid
flowchart LR
  JPEG["CR3 embedded JPEG"]
  RAW["RAW Bayer"]
  AFBOX["Maker-note AF box"]
  ISO["EXIF ISO"]

  JPEG --> RD["Region Decode"]
  AFBOX --> RD
  RD --> ES["Edge Steepness"]
  RD --> AF["Absolute Focus<br/>python / numpy rows"]
  RD --> DC["Detail Contrast<br/>cpp rows"]
  ISO --> AF
  DC --> NG["Noise Gate"]
  ISO --> NG
  RD --> NA["Noise Anchor<br/>(proposed), per camera setting"]
  ISO --> NA
  NA -- "threshold" --> NG
  NG --> RDT["RAW Detail"]
  RAW --> RDT
  AFBOX --> RDT

  ES --> BN["Burst Normalisation"]
  BG["Burst Grouping"] --> BN
  BN -- "es" --> FS["Fusion Score"]
  DC -- "fa_p" --> FS
  RDT --> FS
  ISO --> FS

  AF --> OB["Outline Blur"]
  DC --> OB
  FS --> OB
  OB --> SV["Subject Veto"]
  SV --> PS(["p_sharp and band"])
  PS --> BR["Burst Ranking"]
  BN -.-> OLD(["Old rows: es_rel"])
```

The Subject Veto reads the subject features from the diagram below. Without a subject the band passes through it unchanged.

### Subjects, tracking and display

```mermaid
flowchart LR
  JPEG["CR3 embedded JPEG"]
  RAW["RAW Bayer"]
  AFBOX["Maker-note AF box"]

  JPEG --> SD["Subject Detector"]
  AFBOX --> SD
  JPEG --> RC["Region Crawler"]
  AFBOX --> RC
  SD --> GC["Guided Crawler"]
  RC --> GC
  SD --> PF["Parts Finder"]

  SD --> OR["Occluder Rejection"]
  RC --> OR
  GC --> OR
  OR --> SZ["Subject Tiles"]
  SZ --> SS["Subject Score"]
  SS --> SB(["Subject band"])
  SD --> SV["Subject Veto"]
  RC --> SV
  GC --> SV
  SV --> AB(["AF-box band"])

  PF -.-> PP(["Parts boxes"])
  JPEG -.-> FM["Focus Map"] -.-> FMO(["Focus map overlay"])
  JPEG --> DFM["Defocus Map (proposed)"] --> DFC["Defocus Cue (proposed)"] --> RC
  DFM -.-> LFL["Lens Floor (proposed)"] -.-> DFV["Defocus View (proposed)"]
  DFM -.-> DFV -.-> DFO(["Library view Defocus layer"])
  SD -.-> DT["Detector Tracker"]
  TT["Template Tracker"] -.-> DT
  JPEG -.-> TT
  DT -.-> TB(["Tracker box"])
  TT -.-> TB
  RC -.-> CT["Crawl Tracker"]
  TT -.-> CT
  JPEG -.-> CT
  CT -.-> TB
  SD -.-> NT["Nano Tracker"]
  TT -.-> NT
  JPEG -.-> NT
  NT -.-> TB
  TB -.-> TBA["Tracked Bands"]
  TBA -.-> BO(["Burst bands overlay"])
  JPEG -.-> RS["Reference Swatches"]
  RS -.-> SW(["Blur-scale swatches"])
  JPEG -.-> NM["Noise Matching"]
  NM -.-> RS
  RAW -.-> TM["Tone Match"] -.-> LV(["Library view panels"])
  RAW -.-> BD["Bayer Denoiser"] -.-> LV
  TM -.-> BD
```

## Switches and fallbacks

"Setting" means a control on the viewer's settings page, saved in `config.json` of the state folder unless noted. Command-line flags belong to `af_viewer.py` and, where they exist there, to `af_field.py`. An environment variable given in a row wins over the saved setting where the row says so.

| Algorithm | What turns it on, off or changes it | When it is off or unavailable |
|---|---|---|
| Maker-note Reader | Automatic: `fastmeta` is used on the fast paths; `R52_EXIFTOOL` names exiftool. | exiftool answers for JPG files, the `numpy` backend and any tag `fastmeta` is unsure of. |
| Region Decode | Automatic: needs the system libjpeg-turbo 3. | PIL decodes instead (slower, same pixels). |
| RAW Decode | `R52_CRXFAST` (library or build folder; `0` turns crxfast off). | rawpy (LibRaw) decodes the whole frame (slower). Without either, RAW Detail, Tone Match and the Bayer Denoiser are unavailable. |
| Edge Steepness | Always on. | – |
| Absolute Focus | Used when the Box Backend is `python` or `numpy` (`--box-backend`, `R52_BOX_BACKEND`, or `auto` without the C++ library). | With the `cpp` backend, Detail Contrast and the Fusion Score score the box instead. |
| Detail Contrast | Used when the Box Backend is `cpp`: `auto` (default) or `cpp` with r52-sharplib loaded (`R52_SHARPLIB`; `R52_SHARPLIB=0` turns the library off). | `auto` and `cpp` fall back to `python` (r52fb built) or `numpy`, scored by Absolute Focus; the log says why. |
| Texture Fallback | Library environment variable `SHARP_TEX=0` turns it off (library and `cppmodel`). | Boxes without an edge tile get *no edge*. |
| Noise Gate | Automatic; only on `cpp` rows. The threshold comes from Noise Anchor, else from the static rules per camera model (`rawgate.CAMERAS`, `DEFAULT`). | – |
| Noise Anchor *(proposed)* | Automatic with the `cpp` box backend, before the analysis pass of a folder with uncached frames. `R52_GATE_CALIB` names the calibration file (default `gate_calib.json` in the state folder, or in `--out` for `af_field.py`); `R52_GATE_CALIB=0` turns it off. Delete the file to calibrate again. | Off, or fewer than 8 measurable frames at ISO ≥ 1600 for a setting: the static rules, and `raw_why` says why. |
| RAW Detail | Runs where the Noise Gate says *on*. C++ in r52-sharplib when it exports the RAW feature API. | The numpy reference `field/rawfeat.py` (same results, slower). Gated off or failed: no RAW features for that frame. |
| Fusion Score | On for `cpp` rows. `R52_RAW_THREADS` sets crxfast threads per worker. | Without RAW features (gated off, ISO below 1600, not a CR3, no RAW decoder) the `J5` JPEG-only model scores the frame. Not computed for `python` / `numpy` rows (`mg_why` says so): Absolute Focus decides. |
| Outline Blur | Always on. | – |
| Subject Veto | On when the active subject source has features for the frame: YOLO and Hybrid need the Subject Detector; Camera needs only the library. Setting *Subject source* (S). Off for an unmeasured AF box that the subject mask does not cover (`fa4c`). | No subject features: the box band stands. |
| Subject Detector | Setting *Neural networks* (`neural_networks`, default on); `--detector on/off`; `R52_DETECTOR=on/off`; `R52_SUBJECT=0`. The flag and the variables win over the setting and lock it. `--det-mode fast/exact` or `R52_DET_MODE` (wins over the saved `det_mode`); `R52_DET_BACKEND` `auto` / `ncnn` / `ort`; `R52_SUBJECT_MODEL`, `R52_SUBJECT_CLASSES`; `--det-jobs 0` stops the detector pass but keeps stored results. | Off or missing onnxruntime / model: box-only bands, no YOLO or Hybrid source, stored detector results hidden (the journal keeps them). No GPU or no ncnn: onnxruntime on the CPU (`R52_ORT_PROVIDERS` picks the providers). |
| Region Crawler | Automatic when r52-sharplib has the Subject-mode calls (`R52_SHARPLIB=0` turns it off). Not affected by *Neural networks*. | No Camera source; the settings page marks it unavailable. |
| Guided Crawler | Needs the Subject Detector and the library. | Off with *Neural networks* off. When the finder separates nothing, the detector's mask is used as it is. |
| Defocus Cue *(proposed)* | Setting *Defocus Cue · Camera finder* (`defocus_cue` in `config.json`, `POST /api/defocus_cue`); default off, `R52_DEFOCUS_CUE=1` sets the default on. Needs r52-sharplib with `sharp_defocus_version()` 2. Region decodes coarser than 1/2 scale always run on colour alone. | Off or the library lacks it: the Region Crawler runs on colour alone (`CAMERA_V` `c1`). |
| Occluder Rejection | Setting *Occluder Rejection · tiles* (experimental, `occluder_reject`, default off). | Every qualifying tile of the subject counts (`SM_V` `m3n`). |
| Subject Tiles | Used by the Subject rating mode (setting *Rating mode*, M). `cppmodel.SUBJECT_VARIANT` (code constant, `all`) picks all tiles or the sharpest zone. | – |
| Subject Score | Setting *Rating mode* Subject (M). | AF box mode shows the AF-box band. |
| Parts Finder | Setting *Subject parts* (experimental, `parts_experimental`, default off); needs *Neural networks* on and the Subject Detector; `R52_PARTS=0` turns it off; `R52_PARTS_PERSON_MODEL`, `R52_PARTS_ANIMAL_MODEL`, `R52_PARTS_PROVIDERS` (default CPU). | No parts; `pt_*` columns stay empty. |
| Mode Combiner | Not offered in the page. | – |
| Burst Grouping | Always on (gap 0.3 s). | – |
| Burst Normalisation | Always on. | – |
| Box Behaviour, Focus Distance | Always on. | – |
| Burst Ranking | Always on; follows the active rating mode and source. | – |
| Focus Map | Focus map button or G; computed on demand. | Without the library: the `numpy` fallback with the `fa2` box p (slower, another scale). |
| Defocus Map *(proposed)* | Computed when the Defocus Cue runs, and on demand for Defocus View and the Lens Floor. Needs r52-sharplib with `sharp_defocus_version()` 2. | `field/defocus.defocus_map()` returns None; no Defocus Cue. |
| Lens Floor *(proposed)* | Automatic, on the first Defocus map request of a camera setting without a floor. `R52_LENS_FLOOR` names the calibration file (default `lens_floor.json` in the state folder); `R52_LENS_FLOOR=0` turns it off. Delete the file to calibrate again. | Off, or fewer than 6 measurable in-focus frames of the setting: no floor and no mm readout; the page says why. |
| Defocus View *(proposed)* | *Defocus* layer button of the library view (off by default, kept in the browser); computed on demand, cached in `defocus_view/` in the state folder (at most 256 files). Needs r52-sharplib with `sharp_defocus_version()` 2. | Without the library: the page shows the reason, no map. |
| Reference Swatches | Blur-scale panel (R): reference `blur_source` (`auto`: a sharp frame of the folder; `pattern`), `blur_pattern`, per-folder `blur_ref`; `blur_limits` in `config.json` overrides the grade limits. | – |
| Noise Matching | Settings, Rating: *Reference noise* Matched (default) / Clean; `blur_noise` in `config.json` (`POST /api/scale/config {noise}`). Pattern references get no noise. | Clean swatches (blurred reference only). |
| Library View | Library view panel; needs r52-sharplib with the debug API. | Unavailable (the page says why). |
| Tone Match | The library view's JPEG / RAW decode switch (RAW). | Not a CR3 or no RAW decoder: the reply says why and stays on the JPEG. |
| Bayer Denoiser | Setting *Bayer Denoiser · RAW panel* (experimental, saved in the browser, default off); needs r52-sharplib with the denoiser and a RAW decoder. | No denoised panel; the page says why. |
| Detector Tracker | Burst tracker (T) with *Neural networks* on; the default tracker then. K cycles the tracker (saved in the browser); `tracker` in `POST /api/track`. | With *Neural networks* off (or the detector turned off) the Template Tracker runs alone. |
| Template Tracker | Burst tracker (T), picked with K; the default with *Neural networks* off; needs r52-sharplib with `sharp_track_peaks`. | The tracker reply is unavailable and says why. |
| Crawl Tracker *(proposed, parked)* | Burst tracker (T), picked with K (`tracker: crawl`) only while the *Crawl Tracker* option under *Show experimental options* in the settings is on (off by default, kept in the browser); never the default. Needs r52-sharplib with `sharp_crawl_at`. Not affected by *Neural networks*. Defocus Cue in its crawls: off; `R52_CRAWL_DFX=1` turns it on (then it also needs the *Defocus Cue* setting on and `sharp_crawl_at_dfx`). | Library without `sharp_crawl_at`: the server runs the default tracker instead, and the reply's note (shown in the page) says so. |
| Nano Tracker *(proposed)* | Burst tracker (T), picked with K (`tracker: nano`); never the default. Needs *Neural networks* on, onnxruntime and the two NanoTrack files in the models folder (`launch.py --get-models`, or `python tools/nanotrack_models.py --out <models folder>`). `R52_NANO=0` turns it off. | *Neural networks* off, the files missing or `R52_NANO=0`: the server runs the default tracker instead, and the reply's note (shown in the page) says so. No NanoTrack model is loaded while *Neural networks* is off. |
| Tracked Bands *(proposed)* | U applies the tracker result shown for the burst; Shift+U removes it. Off until applied. | – |
| Box Backend | `--box-backend auto/cpp/python/numpy`, else `R52_BOX_BACKEND`, else the saved `box_backend`, else `auto`. `R52_BOX_SHARE=0` gives each worker its own backend state. | `auto` picks `cpp`, then `python`, then `numpy`. The Settings dropdown switches it at run time (refused while a folder is being analysed; disabled when `R52_BOX_BACKEND` or `--box-backend` is set). Switching between the `cpp` family and the `python` / `numpy` family re-analyses cached rows in the background. |
| Exact Kernels | `R52_NATIVE` (library path; `0` turns them off). | numpy code, same results, slower. A kernel that fails its self-test disables the library. |
| Fast Kernels | `R52_FASTBOX` (library path; `0` turns them off). | The `python` backend is unavailable and falls back to `numpy`. |

## Keeping this page current

Any change that adds, removes, renames, rewires, enables or disables an algorithm updates this page in the same change: the glossary row, the diagrams and the switches table. A new algorithm gets a two-word name here, marked until it is approved, and the other pages introduce it by that name next to its code name. A change that alters focus values, bands or detector output also follows the version rules in [DEVELOPMENT.md](DEVELOPMENT.md).
