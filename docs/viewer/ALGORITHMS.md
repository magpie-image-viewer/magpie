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
| ORF Reader | `field/orf.py` (`read`, `image_jpeg`) | Reads the TIFF and Olympus maker notes of an ORF directly and develops the RAW with rawpy (or takes the embedded preview) to the JPEG bytes the pipeline reads. The develop is fitted to the embedded camera preview: the 16-bit linear RAW is box-downscaled to the preview's size and, per colour channel, a monotone lookup (median preview value per log-spaced bin of develop value) is applied to every pixel, so exposure, contrast curve and colour match the camera's own picture. Display: camera JPEG at every zoom (`af_viewer.display_bytes`); analysis: developed RAW. A pointwise map only: no blur, no denoise. Without a preview the plain 8-bit LibRaw develop is used. Manual-focus frames get `af_mode` none. | Every frame row of an ORF; the Region Decode and everything after it. |
| RAW Decode | `field/rawcrop.py` (`sensor`, `info`): crxfast, else rawpy | Decodes a window of the RAW Bayer mosaic of a CR3. | RAW Detail, Tone Match, Bayer Denoiser. |
| Dark Strip | `field/rawfeat.py` (`ob_measure`, `measure_rows`, `measure_frame`), called by `rawgate.features` on its own read and lazily by `rawcrop.info` | Measures on the frame's own left-margin pixels (about 512 rows: the rows the analysis-window read already decodes plus the rows just above them, the biased first rows below the top margin dropped by a rule measured on the frame's own row profile) where the lit area starts, the dark strip before it (at least 46 columns) and the black level per plane, instead of trusting the file's margin and black tags; falls back to the tags with a logged reason. Always on. | RAW Detail (read-noise strip, black), Tone Match (black), Bayer Denoiser, Noise Gate (a frame with no strip has no RAW features). |
| Sensor Optics *(proposed)* | `field/optics.py` (`sensor`, `pitch_from_diag`, `coc_mm`, `magnification`, `n_eff`, `dof_mm`) | Sensor diagonal from tags only (Olympus maker-note FocalPlaneDiagonal; Canon EXIF focal-plane resolution with its unit tag, times the image size that resolution refers to), pixel pitch as diagonal over image diagonal, circle of confusion 0.03 mm scaled by the diagonal (exactly 0.03 mm at full frame), magnification from the thin lens m = f / (s - f) with the focal length and the focus distance tags, only when s is at least 4 f. No table by camera or lens: a missing tag leaves the value unknown (None), with no default sensor and no magnification of 0. Effective f-number N (1 + m) and depth of field 2 N c (1 + m) / m^2. | The Blur Scale (Airy size, focus miss, mm), Focus Distance (`dof_mm`, `mag`, `coc_mm`), Defocus View and Lens Floor mm readout, the frame info panel. |

### Focus scoring of the AF box

| Name | Code name | What it does | Output goes to |
|---|---|---|---|
| Edge Steepness | `es`, `field/sharp.py` (`measures`) | Steepness of the strongest edges in the box (gradient over local grey range, about 1 / edge width in px), at the burst's contrast floor. | Burst Normalisation (`es_rel`), Fusion Score (`es`), the AF panel's "Old" rows. |
| Absolute Focus | `field/focus_abs.py`: box model `fa2` (`p_sharp` from `tile75` and `hf_snr` with an ISO term), bird model `fa4` (`p_bird`) on top when a subject was found; `MODEL_V` `fa4c` | Absolute, noise-robust P(sharp) of the AF box without a burst reference. | The subject stage that Detail Contrast puts on top of its band (`cppmodel.classify_row` calls `focus_abs.classify`); the band of stale cached rows of the removed `python` and `numpy` box backends until they are analysed again; the `numpy` Focus Map. No longer a box backend of its own. |
| Detail Contrast | `field/cppmodel.py` (`classify`, `lib_band`): the library's `SHARP_MODEL_CONTRAST` on the `lib_*` features of the `cpp` box backend; `MODEL_V` `lib3g16c` | P(sharp) from how much steeper the fine detail (`es_c50`) is than the outlines (`es_n50`), plus the outline blur (`ob_q25`). No ISO term (the features are noise-corrected). This is what the code and the page call the "library p". | The box band of `cpp` rows when no Fusion Score exists; the `fa_p` input of the Fusion Score; the `cpp` Focus Map; the Library view's "Library score"; the tracked frames' "Library p". |
| Texture Fallback | `cppmodel.lib_band`, `lib_p_tex`, `lib_tx_ok` (library `SHARP_TEX`) | When a box has no edge tile but holds texture above the grain, scores the texture instead of giving *no edge*. | The Detail Contrast band. |
| RAW Detail | `field/rawfeat_cpp.py` (C++), `field/rawfeat.py` (numpy reference): `lum_r2post`, `lum_z2_log10` | Fine-detail features of the AF box from the RAW Bayer mosaic, measured against the sensor's noise model. | The Fusion Score. |
| Noise Gate | `field/rawgate.py` (`gate`, `add_to_row`), `GATE_V` `g5` | Decides per frame, before any RAW decode, whether RAW Detail is worth computing (JPEG noise `fa_sn` ≥ the Noise Anchor threshold of the frame's camera setting, 2.3 on the labelled R5 Mark II shoot; without a calibration `fa_sn` ≥ 2.3, the anchor and the highest threshold calibration can give; without an `fa_sn` measurement off; no ISO floor). No table keyed by camera or lens model. | `raw_gate`, `raw_why`; RAW Detail runs only where it says *on*. |
| Noise Anchor *(proposed)* | `field/rawgate.py` (`calibrate`, `calibration`, `ratio_threshold`), `CAL_V` `na1`; the calibration file `gate_calib.json` | When a folder is opened, before the analysis pass: for each camera setting (EXIF Model, high-ISO noise reduction, picture style, sharpness) not yet calibrated, measures `fa_sn` of up to 24 single-box frames at ISO ≥ 1600 spread across ISO, and sets the Noise Gate threshold to 2.3 × the ratio of their JPEG noise to the labelled shoot's at equal ISO (ratio clamped to 0.4–1.0). No labels. A calibrated setting keeps its entry. | The Noise Gate threshold; `raw_why`; the API's `gate` and the tooltip of the box-backend status. |
| Fusion Score | `field/merged.py` (`score`, `which`), `rawgate.score_frames`; `MODEL_V` `merged4` | Logistic model on five JPEG features (`fa_p`, `es`, `fa_tile75`, `fa_hf`, `fa_ob`) and the two RAW Detail features, with a measured-noise interaction, `Ln = clip(log2(fa_sn / s0), lo, hi)` (`main`); the JPEG-only model `J5` where the RAW features are missing, the gate is off or `fa_sn` is unknown (no ISO floor). No-Edge Rule: a box with no measurable edge tile (`fa_tile75` missing) gets no p and the *noedge* band, so it ranks last (`merged.no_edge`). | `mg_p`, `mg_model`; the AF-box band of `cpp` rows (merged bands 0.90 / 0.70 / 0.40); the "Merged model" row and the Library view headline P(sharp). |
| Outline Blur | `cppmodel._wrongpart`, and the same rule inside `focus_abs.classify` (`OB_SOFT`, `OB_MIN_N`) | A passing box whose major edges (outline, markings) are wide (median outline blur ≥ 3 px on the `cpp` rows, ≥ `OB_SOFT` on the others, from at least 22 edge points) becomes *wrong part sharp*: a crisp twig or grass blade over a soft subject. | The box band. |
| Subject Veto | the subject stage of `focus_abs.classify` and `cppmodel.classify_row` (`p_bird`, `fa_s_*` / `cs_*` / `hs_*`) | With a subject of the active source near the box: `p_bird` < 0.5 turns a passing band into *wrong part sharp*; no subject found near the box caps a passing band at *unsure*. On `python` / `numpy` rows, `p_bird` also sets the band when the subject's outline was measured (the `fa4` bird model); on `cpp` rows it only vetoes. Skipped when the AF box has no measurement of its own (*no edge* / *no data*) and the subject mask covers none of it (`focus_abs.box_off_subject`, `BOX_OFF_COV` 0.0, `fa4c`): the box keeps *no edge* / *no data*, so a subject elsewhere in the frame no longer rates an empty box. Subject and AF+Subject modes are unchanged. | The AF-box band. |

### Subjects

| Name | Code name | What it does | Output goes to |
|---|---|---|---|
| Subject Detector | `field/subject.py` (`find_subject`, `segment_box`; `MODEL_V` `s3`), `field/det_backend.py`: YOLO11m-seg through ncnn (Vulkan GPU) or onnxruntime | Runs only on demand, never in the default pass. At the T press it finds the candidate subjects in the whole frame (`/api/trackcands`); for a selected burst, `segment_box` makes one mask per tracked frame on a tight crop around the tracked box, preferring the class of the selected subject (an overlapping detection of another class only when none of the subject's class overlaps). Non-maximum suppression runs per class, so a cat on a car keeps both boxes. | The selection candidates; the subject mask of each tracked frame (`fa_s_*`, `fa_sm_*` measured by `frame.subject_sources`); the seed of the Detector Tracker and Nano Tracker. |
| Auto Seed | `af_viewer.py` `post_autoseed`, `autoseed_pick`, `track_candidates`; page `AS` queue (`asKick`, `asRun`, `asOne`) | Picks the detected subject closest to the burst's AF box on a seed frame (the AF-box frame first; when the detector finds nothing there, further frames spread evenly through the burst, up to ceil(30%) of its frames, `autoseed_order`; the first frame with a detection is the seed; a burst where none has one is marked *no subject found*). The pick: with a segmentation model, the candidate whose instance mask covers most of the AF box, when one covers at least `AUTOSEED_COVER_MIN` = 0.25 of it (candidates within `AUTOSEED_COVER_TIE` = 0.1 of the best tie and go to the box rule); else, among the candidates holding the AF centre, the most confident after dropping any that has a smaller holder mostly inside it (`AUTOSEED_NEST` = 0.8 of its area: the subject nested in a scene box wins, overlapping neighbours go by confidence); with none holding it, the nearest by normalised centre distance), detects and measures it on a seed frame alone, then hands its box to the tracker as if the user had pressed T. T itself uses the same seed-first route: the picked box is measured on its frame at once (`post_autoseed` with a box), then the burst track replaces it. | The seed frame's Subject band (shown at once), then the burst's overlay (Tracked Bands, `auto` flag). Its burst track runs with Seed Merge. |
| Region Crawler | `field/subject_cpu.py` `finder()`, library `sharp_subject_rgb` | CPU subject finder: grows a mask from a seed box on a colour decode of the search region. No neural network. No longer a subject source; only the Crawl Tracker uses it. | The Crawl Tracker. |
| Defocus Cue *(proposed)* | `field/subject_cpu.py` (`DEFOCUS_CUE`, `cue_live`), `field/defocus.py` (`region_map`, `make_cue`), library `sharp_subject_dfx_rgb` and `sharp_defocus_cue` | Adds the Defocus Map of the region decode to the Region Crawler's crawls (Crawl Tracker only): a histogram term on the log blur sigma per cell, and pairwise weights that drop where the blur changes. Off by default (`MAGPIE_DEFOCUS_CUE=1`); it pulls a crawl to the in-focus plane rather than to the subject. | The Crawl Tracker's crawls. |
| Occluder Rejection | library `sharp_measure_mask_ex_u8` with `SHARP_MASK_REJECT`; `subject_cpu.REJECT` | Drops the subject tiles that a foreign object in focus (twig, leaf, grass blade, wire) crosses, by following sharp edges that continue from outside the mask into it. | The Subject-mode features (`*sm_*_all`, `sm_tiles_rej`, `sm_rej`); the "Rejected tiles" hatching. |
| Subject Tiles | Subject-mode features: `subject_cpu.mask_features`, library `sharp_measure_mask_ex_u8`; `cppmodel.SUBJECT_VARIANT` | Measures sharpness inside the subject's mask wherever the AF box is, on the mask's whole bounding box plus a margin, clipped to the image (no size cap since `SM_V` `m4`; earlier the crop was cut to 2048 px around the mask's centroid): by default over the sharpest 3 × 3-tile zone (`*_best`, `sm_zone`); every qualifying tile after Occluder Rejection (`*_all`) is kept as an option (set `cppmodel.SUBJECT_VARIANT = 'all'`). The mask is the detector's, or Box Ellipse when the detector gives none. | Subject Score. |
| Subject Fusion *(proposed)* | `field/track.py` `measure_zone`, `af_viewer.py` `track_burst` / `tracked_overlay`; columns `fa_sm_*` in the overlay's `fusion` dict; `SM_V` `m6` | Scores the zone of Subject Tiles (`sm_zone`; Anchor Zone picks it) with the Fusion Score, the same model and coefficients as the AF box (`merged.MODEL_V` `merged4`), fitted on AF-box frames and not refitted on the zone. The zone is measured like the AF box: J5 JPEG features, `es`, RAW Detail (a second RAW decode on the zone), the Noise Gate with the zone's JPEG noise, and the J5 fallback. Where the zone has no Fusion inputs (no zone, too small, no features) the Subject Score stands and the row says so (`how_p`). | The Subject-mode headline P(sharp), band (merged bands 0.90 / 0.70 / 0.40) and burst ranking; the Subject Score stays beside it as *secondary*. |
| Mask Check *(proposed)* | `field/subject.py` `mask_covers`, `ANCHOR_R`; `af_viewer.py` `anchor_of`, `track_subject`; `field/track.py` `VERSION` `t9` | Rejects a detector mask that does not cover the anchor and lets Box Ellipse stand in. The anchor is the frame's single AF box when its centre lies inside the tracked box (where the camera aimed: the eye or head), else the tracked box. The mask covers it when a mask pixel lies within 1/8 of the anchor box's short side (`ANCHOR_R` 0.125) of the anchor's centre. Runs only when the frame has exactly one AF box; with several AF boxes or none it does nothing. No size or confidence rule: a low-confidence mask that covers the anchor is kept. | Box Ellipse, for frames whose detector mask misses the anchor (a body-and-table mask on a cat whose eye the AF box marks). |
| Anchor Zone *(proposed)* | `field/subject_cpu.py` `anchor_zone`, `mask_features(anchor=)`; `af_viewer.py` `track_subject`; `SM_V` `m6` | Picks the Subject Fusion zone of a tracked frame: the sharpest 3 × 3-tile block of Subject Tiles whose rectangle overlaps the anchor box (the frame's single AF box, as in Mask Check), else the sharpest block of all (the library's zone). The search repeats the library's (`src/sharp.cpp`: per grid the block with the best median `es_c`, the best grid wins) in numpy because the library returns only its global best; with no anchor it gives the library's zone exactly. The Subject Score's `*_best` features stay the library's zone's. | Subject Fusion (its zone), so the Fusion Score reads the detail where the camera aimed (an eye) and not an ear or paw that is sharper elsewhere on the subject. |
| Box Ellipse | `field/subject.py` `box_ellipse`, used by `af_viewer.py` `track_subject` | Stands in for the subject mask when a tracked box has no detector mask (no detection at the detector's confidence floor, which a noisy or soft frame at high ISO often misses, or a detection without a mask): the ellipse inscribed in the tracked box goes through the same Subject Tiles path. A detector mask is kept whenever one exists and Mask Check passes it. The source is recorded as `ellipse` (`tracked.json`, the Library View note, the page's Selected subject line). A box whose ellipse gives no band (`noedge`) keeps the box measurement. | Subject Tiles, for tracked frames without a detector mask, or whose mask Mask Check rejected. |
| Subject Score | `cppmodel.classify_subject`, `SUBJECT_COEF` | Logistic P(sharp) and band of the whole subject from the Subject-mode features of the sharpest zone (`SUBJECT_VARIANT` `best`; coefficients refitted on the rated frames plus 7 high-ISO stacks, `SUBJECT_COEF`). The band `noedge` is unchanged: no tile of the zone qualified. | The Subject-mode band (`sub.yolo`) of the selected subject when Subject Fusion gives none; the secondary row of the Burst track panel. |
| Mode Combiner | `cppmodel.combine`, bands `mix.<source>` | The former AF+Subject mode: one band from the AF-box and Subject bands. The page no longer offers it; the server still computes and stores it. | The `mix.*` band columns of the ratings file only. |

### Bursts

| Name | Code name | What it does | Output goes to |
|---|---|---|---|
| Burst Grouping | `field/burst.py` `group` | Splits a folder into bursts: a new burst after a gap over 0.3 s, a new folder, or a change of drive or Servo settings. | `burst`, `i`, `t_ms`; everything burst-wise below; burst headers and the filmstrip. |
| Burst Normalisation | `burst.focus_scores`, `burst.verdicts` | Edge Steepness at one contrast floor per burst, divided by the burst's 75th percentile (`es_rel`), with fallbacks to optics, style or folder references; the old burst-relative verdict. | `es`, `es_ref`, `es_rel`, `verdict`; the AF panel's "Old" rows; `es` feeds the Fusion Score. |
| Box Behaviour | `burst.box_geometry`, `burst.box_behaviour` | Head or body box, jumps, head/body flips and frozen boxes along the burst. | `box_kind`, `jump`, `kind_flip`, `frozen`; the AF panel, the "Frozen box" filter. |
| Focus Distance | `burst.focus_distance` | The lens focus distance that belongs to each image (the tag lags by 2.5 frames), depth of field (Sensor Optics: sensor-aware circle of confusion and magnification), and focus hunting. | `fd_img`, `dof_mm`, `fd_rev`; the focus-distance trace over the filmstrip bars (solid on `fd_img`, dashed where it falls back to the `fd_mm` tag). |
| Burst Ranking | `af_viewer.py` scoring (`rank`, `n_ranked`) | Ranks frames by the active band's p within each burst; *wrong part sharp* frames rank last. | The ★ / ☆ marks, "Best of each burst" and "Top 3 of each burst" filters. |

### Display only

None of these change a stored row, a band or a cache version.

| Name | Code name | What it does | Output goes to |
|---|---|---|---|
| Focus Map | `field/focusmap.py` | Measures every chunk (512 px at 8192 px wide, scaled with the width) of the whole frame like an AF box: Detail Contrast p with the library, else the `fa2` box p of Absolute Focus. | The Focus map overlay (G). |
| Defocus Map *(proposed)* | `field/defocus.py` (`defocus_map`, `region_map`, `to_mm`), library `sharp_defocus_map_u8` | Blur sigma in px per 4 px cell, from the range ratio (local max minus min against the gradient peak) on an image pyramid, with the noise measured from the gradients. Cells without evidence stay empty. `to_mm` converts sigma to the distance from the focus plane with the thin-lens model. | The Defocus Cue; Defocus View. |
| Lens Floor *(proposed)* | `field/lensfloor.py` (`calibrate`, `lookup`), `CAL_V` `lf2`; the calibration file `lens_floor.json` | The in-focus blur floor of the Defocus Map per camera, lens, f-number, picture style and sharpness strength. Measured from the opened folders: the median Defocus Map sigma inside the AF box of up to 24 single-box frames that the analysis rates sharp (an analysis band, not a human rating), pooled over the folders opened, never below the diffraction Airy sigma 0.42 × 0.55 µm × N (1 + m) / pitch, with the effective f-number of the measured frames (median) from their magnification m; a setting whose frames have no known magnification gets no Airy term. Needs 6 measurable frames; until then there is no floor, and the reason is shown. No generic fallback. A set floor stays. | The mm readout of Defocus View. |
| Defocus View *(proposed)* | `field/defocusview.py`, `GET /api/defocus` | The Defocus Map of the AF box plus half its long side on every side (with a subject selected in the burst: of the subject's box, its mask's box else its tracked box, plus 5 % of its long side), as a colour image (log sigma from 0.5 px, blue, to 16 px, red; cells without evidence stay clear) and the sigma grid. The map is coarse: each cell of the Defocus Map is first checked (`verify`, `GATE_RATIO` 1.35, `GATE_SNR2` 10): the blur is measured again in a window of three sigma around the cell, on the pyramid level nearest to it, and the cell stays only if that window holds an edge above the noise measured from the image and the two blurs agree within 1.35 times. Faint shading next to a real edge, which the library's strongest-gradient carry reads as heavy blur, becomes clear. The cells that pass are then grouped into square blocks (`block_size`, `block_map`), sized to the region so that its long side holds about 16 blocks (`BLOCKS_ACROSS`), between 16 and 48 px (`BLOCK_MIN_PX`, `BLOCK_MAX_PX`; 24 px for an AF box of 192 px plus margin), and each block takes the median sigma of its passing cells; a block with fewer than 3 such cells or fewer than 10 % of its cells (`BLOCK_MIN_CELLS`, `BLOCK_MIN_FRAC`) has no evidence. The median keeps a defocused frame blurred where a low percentile would pull it toward sharp; the box value (`box_p50`) is the median of the blocks centred in the box. The page converts a block's sigma to mm from the focus plane with the thin lens (`to_mm`) and the Lens Floor. Blocks at or above `RANGE_PX` (28 px, the Defocus Map's measuring limit) or where the blur circle reaches half of the infinity-focus one read "beyond range" with the mm as a lower bound. | The Defocus layer of the library view. |
| Band Detail *(proposed)* | `field/libview.py` (`band_detail_map`, `gauss_blur`), `GET /api/libview/img?l=band` | Display only, the viewer's own numpy computation, not a library output. For each 16 px block of the crop, counted from the AF box's corner, the energy of the band-pass image (G0.5 minus G1 of the crop, Gaussians of radius ceil(3 sigma) as in the library) minus the grain energy the library expects there: the library's grain energy for that operator (`grain_energy`) scaled by the block's mean relative grain variance from the noise model. It follows the definition of the feature `hf_n` (ln of band energy minus expected grain, floor 0.05) block by block. Blocks whose excess is under 0.4 times the expected grain (`GRAIN_K`, about twice the 98th percentile of the block scatter of white grain) read "grain dominates" and are grey; the others are coloured by ln(excess), dark purple little to pale yellow a lot. | The Band detail layer of the library view. |
| Texture Map *(proposed)* | `field/libview.py` (`texture_map`), `GET /api/libview/img?l=tex2` and `tex3` | Display only, the viewer's own numpy computation. For each 32 px block, the two texture bands of the library's `tx` feature: fine `b2` (G1 minus G2 of Y) and coarse `b3` (G1 minus G2 of the 2 x 2 binned image), each minus 1.1 times the box's expected grain (`tex_grain`, times `tx_s`), scaled per block by the block's grain variance. Grey where the excess is under `GRAIN_K` (0.5 for b2, 1.0 for b3) times the expected grain. Shown always, not only when the library falls back to texture. | The Texture layer of the library view. |
| Grain Budget *(proposed)* | `field/libview.py` `info()` (`noise.grain_measured`, `grain_limit`, `grain_energy`, `tex_grain`, `tex_energy`) | Display only. Lists, for the five operators the library subtracts grain from (high-pass Y-G1, band-pass G0.5-G1, gradient of Y, of G2, of G0.5), the grain energy measured in the flat blocks, the limit set by the noise model and the energy actually used (the measured one, capped at the limit), and the texture bands' expected grain against the box's energy. A capped operator means the flat blocks held detail. | The Grain budget and Features sections of the explanation column. |
| Reference Swatches | `field/blurscale.py` (`swatch_png`, `snapshot`); the grade limits are the Blur Scale (`LIMITS_PX`) | A sharp crop of the shoot (or a pattern) blurred with a disc of each Blur Scale grade's size, plus the focus miss each grade means. With a subject selected with T in the burst, the crop is the sharpest part of that subject's mask on its best frame (`subject_ref`, `crop_reference(mask=)`), else the AF-box area of a sharp frame. | The blur-scale panel (R). |
| Noise Matching | `field/blurscale.py` (`noise_model`, `frame_noise`, `add_noise`); `BlurScale.swatch` in `af_viewer.py` | Adds the noise of the frame on screen to each Reference Swatch after the blur: strength from `fa_sn`, grain from the noise spectrum of flat tiles near the AF box, a level curve over brightness, minus the reference noise the blur kept (spectral subtraction). | The blur-scale swatches (display only). |
| Library View | `field/libview.py` (library `sharp_measure_debug_u8`) | Shows what the sharpness library sees in the AF box, or in the selected subject once T has selected one (the subject's mask, or its tracked box without a mask): grain, noise blocks, tiles, edges, outline points, and the terms of each score. | The library view panel. |
| Tone Match | `field/rawcrop.py` `grey`, `tone_curve` | Demosaics the RAW window (Malvar-He-Cutler), converts it to linear luma and maps it onto the embedded JPEG's grey levels with a tone curve fitted on the frame itself. | The library view's RAW decode; the Bayer Denoiser's output levels. |
| Bayer Denoiser | `field/denoise.py`, library `sharp_raw_denoise_grey` | Cross-channel Wiener denoiser on the RAW Bayer window of the analysed region. | The denoised RAW panel of the library view. |
| Detector Tracker | `field/track.py`, tracker `combined` | Follows a subject the user marked through its burst: Subject Detector detections near the prediction first (while the subject's velocity is unknown, on the first step after the seed or a re-acquisition, a search that finds nothing is repeated once with the region and the distance gate widened as if one more frame had been coasted, `VEL_UNKNOWN_COAST`, so a fast subject that moves most of a box side between the first two frames is still found; the Nano Tracker's detector step does the same), the Template Tracker's match when no detection fits, else the frame is coasted. When the prediction lies less than half inside the frame and nothing in the frame holds the subject, the track ends there (`out`, no box, not measured). After `out` or `lost`, a detector pass on a growing region around the last box takes the subject up again (`reacquired`: same class, confidence at least 0.65, about the last box's size). | The tracked box and the tracked frame's band and "Detail Contrast · library p" (T); Seed Merge's first track. |
| Template Tracker | `field/track.py`, tracker `classic`: library `sharp_track_peaks` (`sharp_track_match` is bound for single matches) | Weighted normalised cross-correlation of the subject's grey patch on 1/8-scale decodes, scored against distance, scale change and background motion. Ends the track as `out` when the subject leaves the frame, like the Detector Tracker, but never re-acquires: its template scores as high on background as on a returning subject. | The same as the Detector Tracker; also its fallback inside every frame. |
| Crawl Tracker *(deprecated, hidden)* | `field/track.py`, tracker `crawl` (code kept; `POST /api/track` still accepts it): library `sharp_crawl_at` (`src/crawl.cpp`, on top of `sharp_subject_rgb_seeded`), `sharp_track_peaks` | Follows the marked subject without a neural network. Every frame, candidate boxes (the Template Tracker's match, the peak of a colour back-projection of the subject's colour histograms, the prediction) are crawled with the Region Crawler's seeded finder on a 1/4-scale colour decode, seeded with the previous frame's subject mask. A crawl holds the subject when its area, size step, overlap with the placed prior, mean Lab colour and colour likelihood stay within limits; its mask re-centres and re-sizes the box and updates the template (masked pixels only), the colour model and the prior. After two coasted frames only crawls that pass the stricter re-acquisition limits count. Ends as `out` or `lost` like the Detector Tracker; after that, NCC peaks and the colour peak in a region that grows for at most two frames are crawled and held to the re-acquisition limits (`reacquired`); large templates are searched on a reduced frame and at most the three strongest NCC peaks are crawled per frame. The Defocus Cue can join the crawls (`sharp_crawl_at_dfx`, `MAGPIE_CRAWL_DFX=1`), but it is off: it pulls a crawl to the in-focus plane rather than to the subject (notes/defocus-wire.md). Deprecated: it is not in the *Burst tracker* dropdown, the settings switches or the K cycle, and the page maps a stored `crawl` choice to Automatic; only an explicit API call runs it. Its mask (`mask`, a 64 x 64 grid over `crawl_box` in full-resolution image pixels) is stored with the track (`cmask`, the packed form of `subject_cpu.pack_mask`) and served by `GET /api/subject` as `crawl_outline`; the page draws it as the tracker's outline in the track colour (*Subject display*: Outline or Box). On the test bursts it follows fewer frames than the Detector Tracker (notes/burst-track.md). | The same as the Detector Tracker, plus the tracked mask outline. |
| Nano Tracker *(proposed)* | `field/track.py`, tracker `nano`; `field/nanotrack.py`: NanoTrackV3 (a Siamese network, about 2 MB) on onnxruntime, CPU | Follows the marked subject with a small tracking network. Every frame, a search crop around the predicted position (twice the box plus context) is decoded straight from the JPEG at the reduced DCT scale that still gives about 255 px; the network scores a grid of cells against the subject's template, and the best cell after a scale and aspect penalty and a centre window gives the new box (`NANO_OK` 0.95 on the cell's object score). Below that score the subject may have jumped or been hidden: the Subject Detector looks near the prediction (association as in the Detector Tracker) and, if it finds the subject, makes a fresh template from the detection; without a detection the Template Tracker's match (the seed's template) is tried; else the frame is coasted. `out`, `lost` and `reacquired` as in the Detector Tracker (a lost subject is taken up again by a detection). The score stays near 1 also when the box has drifted onto part of the subject, so it is a weak drift signal. Opt-in: on the test bursts it agrees with the Detector Tracker about as often, at a fraction of the detector calls (notes/burst-track.md). | The same as the Detector Tracker. |
| Seed Merge *(proposed)* | `field/track.py` `_merge_ends`, `track(merge=True)`; `post_track` sets it for `auto` requests with the Detector Tracker | Auto Seed seeds one frame, so a subject that is found again only by chance after a coast is lost for the rest of the burst. Seed Merge runs a second Detector Tracker track from the frame farthest from the seed (the far end of the burst) back towards the seed. Its seed is a detection on that frame: same class as the subject, confidence at least 0.65, about the subject's size, in a region around the box the first track holds on the frame nearest to that end, and the one the detector association prefers against that box (gate widened by the frames between); with no such detection the first track stands alone. Per frame the better link wins: detection (`yolo`, `reacquired`) over `ncc` over `coast`; `out` and `lost` lose to any box; on a tie of kind the track whose seed is nearer in frame index wins (the first track on equal distance). When the first track holds every frame by detection the second track is not run. A seed the user drew (T with a box) keeps the single track. At most twice the tracker time. | The same tracked box list as the Detector Tracker (per frame the merged winner). |
| Tracked Bands *(proposed)* | `af_viewer.py` `track_burst`, `track_subject`, `tracked_overlay`, `POST /api/track` (applies at once), `/api/track/undo`, `GET /api/tracked`; `tracked.json` in the state folder | Subject selection (T). Tracks the burst, makes a YOLO11m-seg mask per tracked frame on a tight crop, measures it with the Subject-mode features and scores it with the Subject Score. The result is applied when the run ends: the bands, P(sharp), ranks, best frame and counts of the burst come from the selected subject. A frame with no detector mask is scored on the Box Ellipse of its tracked box; a frame whose ellipse gives no band (`noedge`) is measured on the tracked box (Detail Contrast); a frame without a tracked box gets *no subject*. Without the neural network the Template Tracker gives a box and no mask. Kept as an overlay per folder and burst, placed by each frame's file name and capture time; measured again from the stored boxes when a version in its stamp changes. The stored rows and caches are unchanged. Shift+T removes it (there is no apply key; `u` is gone). | The burst's bands, P(sharp), ranks and burst summary in every rating mode, the Library View and the main-view outline, marked T and "tracked" in the page. |
| Pan Diff *(proposed)* | The overlay of the main image: N, the toolbar's *Motion* button or the Settings row; Shift+N adds the residual map. View-only. | Needs sharplib with `sharp_pdiff_open` (rebuild sharplib from main if it is older); without it the overlay says "rebuild sharplib" and the viewer works as before; a library with `sharp_pdiff_version()` 1 runs the old rules (no min3 residual, neighbour gate, size cap or edge exit). |
| Detector Anchor *(proposed)* | On in the Motion overlay when the burst has a chain of detector boxes (the tracked selection, else the per-frame subject boxes) covering at least a quarter of the window (`MAGPIE_MOTION_ANCHOR`, default 1). `MAGPIE_MOTION_ANCHOR_SIZE=1` also gives the carried boxes the chain's size (default off). | `MAGPIE_MOTION_ANCHOR=0`, no chain or a thin chain: the target is the library's own track (Pan Diff v2, seeded by the first frame's subject box, else the automatic seed). |
| User Anchor *(proposed)* | Ctrl+click or Ctrl+drag on any frame while the Motion overlay is on; `u` removes the anchor of the frame, Shift+U all of the burst. Stored in `motion_anchors.json` in the state folder. Applies even with `MAGPIE_MOTION_ANCHOR=0`. | No anchors: the Detector Anchor, else the library track. |
| Stack Map *(proposed)* | `field/stackmap.py`; `af_viewer.py` `stack_of` | For a burst of manual-focus frames (no AF box): groups frames into shots by focus distance, numbers them by object distance (depth index), compares the object-distance step with the depth of field (Sensor Optics) and reads, per chunk of the Focus Map, which shot is sharpest. Where magnification or depth of field is unknown, the per-chunk sharpest shot stays and the gap and coverage are hidden. | The Focus Map overlay of a no-AF frame (depth index per chunk, outline where this shot is sharpest) and its status line. Display only. |
| Pan Diff *(proposed)* | `field/motion.py` (`track`, `window`), library `sharp_pdiff_*` (pan-compensated differencing), `af_viewer.py` `get_motion` (`GET /api/motion`), page `mv*` functions | Pan-compensated differencing over a burst, for the Motion overlay only. The embedded JPEGs are decoded once at 1/4 scale in grey and fed to the library without chroma. Per frame step the library measures the pan by phase correlation, shifts the neighbouring frames onto the current one and takes a gradient-normalised residual, the pixel-wise minimum of the residual against the warped previous and the warped next frame (min3 residual: the ghost a moving object leaves in a single neighbour drops out; one frame of latency; one-sided where a warp is invalid and at the burst ends); its MAD is the level, and cells above it group into blobs with stable ids, a box, an area, a mean residual, a velocity and an age. Targets are seeded in this order: the cached subject box of the first frame of the window (the tracked selection, else the frame's subject box; no detection is started for it; up to 4 boxes), else the library's automatic seed on the first step, else none. Each target has a box and a state per frame (ok, held, lost, reacq). Three rules shape the box: a neighbour blob joins the best blob only if its area times mean residual is at least 0.25 of the best blob's (neighbour gate), the box is at most 3 times the seed size unless the best blob alone is larger (size cap), and the track ends when its box leaves the frame (edge exit; a re-acquisition must then start near the edge it left). These are the library's `min3`, `nmin`, `size_cap`, `exit_x`, `exit_tol`, `exit_reacq` parameters (sharplib `sharp_pdiff_version()` 2); against an older library (version 1) the viewer fills the old parameter struct and gets the previous behaviour. The answer records the seed kind (`subject`, `auto`, `none`) and, per frame, a 16-level residual-map thumbnail (about 8.6 KB base64 each). Results are cached as JSON (`MOTION_V` 5) under the state folder, keyed by the files and the seed boxes. A burst of up to 48 frames is processed whole, a longer one in aligned blocks of 32 frames with 8 frames of context. View-only: no tracker, focus value or band reads it. | The Motion overlay (key N). |
| Detector Anchor *(proposed)* | `field/motion.py` `anchor`, `_chain_tracks`, `_drop_jumps`, `_Track`; `af_viewer.py` `H.motion_cands`, `H.motion_anchored` | The target track of the Motion overlay follows the burst's chain of detector boxes instead of the library's own single-seed track. The chain is, per frame, the burst's tracked selection (T or Auto Seed, `tracked.json`), else the first valid box of the frame's `subj_box` column; no detection is run for it. Of the Pan Diff blob-id tracks the one with the best S2path overlap with the detector boxes is taken, and a chain box farther than `JUMP_K` (1.0) box sides from its neighbours' world median is dropped. From each chain box the box runs both ways with the v2 rules: a chain box is kept as it is; between chain frames a blob box is accepted while its centre is within `DOMDIAG` (1.0) chain diagonals of the chain position, else the last chain or motion box, moved by the pan since that frame, is held for `LOST_N` (2) frames, then lost; a re-acquisition gets a new id. A chain below `CHAIN_SHARE` (0.25) of the window is not used (the v2 track runs). On the test bursts (detector reference, not human) burst 0489 goes from 26 of 38 frames on the bird (v2) to 37 of 38, and 0730 from 16 to 22 of 23 on the human eye labels. View only. | The Motion overlay (key N), the HUD line `anchor: detector (source)`. |
| User Anchor *(proposed)* | `af_viewer.py` `POST /api/motion/anchor`, `manchors_*`; `field/motion.py` `_with_user`; page `mvAnchor*` | A box or point the user places on a frame in the Motion overlay (Ctrl+click, Ctrl+drag). A click snaps to the smallest Pan Diff blob containing it, else the subject box under it, else a default box of a twelfth of the frame width. A user anchor is a hard chain entry: it is kept as placed, the track runs both ways from it, and `CHAIN_SHARE` does not apply. When a user box overlaps the detector chain box on its frame (or the nearest one, moved by the pan), the whole chain stays; otherwise a detector chain box is kept only where it overlaps the track that runs from the user boxes (where that track holds nothing, the world-centre rule of the Detector Anchor decides). Precedence: user anchors, detector chain, tracked selection or subject box seed (library track), the library's automatic seed. Stored per folder in `motion_anchors.json` (frame id and box), never in the ratings file. View only. | The Motion overlay: a magenta dashed box and `user anchor` on anchored frames, the HUD line `anchor: user x N`. |

### Compute backends

These change speed, not the meaning of a score. The `cpp` backend changes which focus model scores a row.

| Name | Code name | What it does | Output goes to |
|---|---|---|---|
| Box Backend | `field/boxbackend.py` (`resolve`, `require`): `cpp`, the only one | Runs the code that measures the AF box: the C++ library `libsharp` (`field/cppbox.py`) through `field/fastframe.py`, rows scored by Detail Contrast and Fusion Score. Required: without the library the programs exit at start with the build commands. The `python` backend (`boxkern` box features) and the `numpy` backend (`field/frame.py`) were removed. | `box_backend` of every row (`cpp`); a cached row of another value is stale and analysed again. |
| Detector Engine | Settings dropdowns (saved in `config.json`): `det_mode`, `det_backend`, `det_model`, `ort_provider`, `ort_threads`, `nano_variant`; each is overridden by its `MAGPIE_*` variable (`MAGPIE_DET_MODE`, `MAGPIE_DET_BACKEND`, `MAGPIE_SUBJECT_MODEL`, `MAGPIE_ORT_PROVIDERS`, `MAGPIE_ORT_THREADS`, `MAGPIE_NANO_BACKBONE` / `MAGPIE_NANO_HEAD`). | Options that cannot run are greyed with the reason. A detector model other than the default is part of the YOLO version (`frame.source_versions`), so its results are found again and never mixed with another model’s; mode, backend, provider and threads do not change them (the mode rules of `det_complete` apply). |
| Exact Kernels | `field/native.py`, `field/native/focuskern.c` | Compiled Gaussian blur, local range and run kernels for `focus_abs` and `sharp.py`, bit-identical to numpy (self-tested on load). | Speed of the `numpy` path. |
| Fast Kernels | `field/fastbox.py`, `field/fastsharp.py`, `field/native/boxkern.c` | Whole-feature compiled passes for the `fa_*` and `es` features of the preview and the contact-sheet path (the box features themselves come from the library). | Speed of those passes. |

## What feeds into what

Solid arrows feed a stored score or band. Dashed arrows are display only.

### Focus scoring

```mermaid
flowchart LR
  JPEG["CR3 embedded JPEG"]
  RAW["RAW Bayer"]
  AFBOX["Maker-note AF box"]
  ISO["EXIF ISO"]
  META["Maker notes: sensor, lens, focus distance"]
  META --> SO["Sensor Optics<br/>(proposed)"]
  SO -.-> OPT(["dof_mm, mag, N_eff, pitch"])

  JPEG --> RD["Region Decode"]
  AFBOX --> RD
  RD --> ES["Edge Steepness"]
  RD --> AF["Absolute Focus<br/>subject stage, stale rows"]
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
  SEL(["T selection: tracked box"]) --> SD
  SEL --> BE["Box Ellipse"]
  SD --> MC["Mask Check (proposed)"]
  AFBOX --> MC
  SEL --> MC
  MC -->|mask misses the anchor| BE
  AFBOX --> AS["Auto Seed"]
  SD --> AS
  AS --> SM["Seed measure: one frame"]
  AS -.-> SEL

  BE -->|no detector mask| SZ
  MC -->|mask covers the anchor| OR["Occluder Rejection"]
  OR --> SZ["Subject Tiles"]
  SZ --> SS["Subject Score"]
  SZ --> AZ["Anchor Zone (proposed)"]
  AZ --> SF["Subject Fusion"]
  FS["Fusion Score"] --> SF
  SF --> SB(["Subject band"])
  SS -.->|fallback, secondary| SB
  SD --> SV["Subject Veto"]
  SV --> AB(["AF-box band"])

  JPEG -.-> FM["Focus Map"] -.-> FMO(["Focus map overlay"])
  FM -.-> SMP["Stack Map (proposed)<br/>no-AF bursts"] -.-> FMO
  JPEG --> DFM["Defocus Map (proposed)"] --> DFC["Defocus Cue (proposed)"] --> RC["Region Crawler"]
  DFM -.-> LFL["Lens Floor (proposed)"] -.-> DFV["Defocus View (proposed)"]
  DFM -.-> DFV -.-> DFO(["Library view Defocus layer"])
  JPEG -.-> BDM["Band Detail (proposed)"] -.-> BDO(["Library view Band detail layer"])
  JPEG -.-> TXM["Texture Map (proposed)"] -.-> TXO(["Library view Texture layer"])
  JPEG -.-> GBD["Grain Budget (proposed)"] -.-> GBO(["Library view Grain budget"])
  SD -.-> DT["Detector Tracker"]
  DT -.-> SMG["Seed Merge (proposed)"]
  SD -.-> SMG
  AS -.-> SMG
  TT["Template Tracker"] -.-> DT
  JPEG -.-> TT
  DT -.-> TB(["Tracker box"])
  SMG -.-> TB
  TT -.-> TB
  RC -.-> CT["Crawl Tracker (deprecated, hidden)"]
  TT -.-> CT
  JPEG -.-> CT
  CT -.-> TB
  CT -.-> TO(["Tracker outline"])
  SD -.-> NT["Nano Tracker"]
  TT -.-> NT
  JPEG -.-> NT
  NT -.-> TB
  TB -.-> TBA["Tracked Bands"]
  TBA -.-> BO(["Burst bands overlay"])
  JPEG -.-> RS["Reference Swatches"]
  TBA -.-> RS
  TBA -.-> DFV
  RS -.-> SW(["Blur-scale swatches"])
  JPEG -.-> NM["Noise Matching"]
  NM -.-> RS
  RAW -.-> TM["Tone Match"] -.-> LV(["Library view panels"])
  RAW -.-> BD["Bayer Denoiser"] -.-> LV
  TM -.-> BD
```

### Pan Diff (view only)

```mermaid
flowchart LR
  JPEG["CR3 embedded JPEGs of one burst"] --> G["1/4 grey decode, once per frame"]
  G --> PD["Pan Diff: phase-correlation pan, shift, min3 residual (previous and next frame), MAD level"]
  PD --> BL["blobs: cells above the level, stable ids"]
  SUB["cached subject box of the first frame"] -->|seed 1, fallback| TG["target track: ok, held, lost, reacq"]
  CH["Detector Anchor: chain of detector boxes, best blob-id track"] --> TG
  UA["User Anchor: Ctrl+click or Ctrl+drag, motion_anchors.json"] -->|hard entries, both ways| TG
  BL --> CH
  PD -->|no cached box: automatic seed| TG
  BL -->|neighbour gate, size cap, edge exit| TG
  BL --> OV(["Motion overlay (key N)"])
  TG --> OV
  PD -->|residual map thumbnail| OV
```

Nothing downstream reads Pan Diff: the tracker, the subject finder, the focus values and the bands are unaffected.

## Switches and fallbacks

"Setting" means a control on the viewer's settings page, saved in `config.json` of the state folder unless noted. Command-line flags belong to `af_viewer.py` and, where they exist there, to `af_field.py`. An environment variable given in a row wins over the saved setting where the row says so.

| Algorithm | What turns it on, off or changes it | When it is off or unavailable |
|---|---|---|
| Maker-note Reader | Automatic: `fastmeta` is used on the fast paths; `MAGPIE_EXIFTOOL` names exiftool. | exiftool answers for JPG files and any tag `fastmeta` is unsure of. |
| Region Decode | Automatic: needs the system libjpeg-turbo 3. | PIL decodes instead (slower, same pixels). |
| RAW Decode | `MAGPIE_CANON_CRXFAST` (library or build folder; `0` turns crxfast off). | rawpy (LibRaw) decodes the whole frame (slower). Without either, RAW Detail, Tone Match and the Bayer Denoiser are unavailable. |
| ORF Reader | Automatic for `.orf` files. `MAGPIE_ORF_SOURCE` `raw` (default) or `preview`; `MAGPIE_ORF_CACHE` for the developed images. | Without rawpy, `raw` falls back to the embedded preview and the activity area says so. |
| Sensor Optics *(proposed)* | Automatic, from EXIF and maker-note tags only. | No sensor size tag: pitch and circle of confusion are unknown. No focal length or focus distance, or a distance below 4 f (outside the thin-lens limit): magnification and depth of field are unknown, the Airy floor is skipped (non-diffractive sharpness measures only), and the info panel says "unknown" or "unknown (closer than thin-lens limit)". | No sensor diagonal and no known model: 36 mm width assumed (the info panel says so). No magnification (no focal length or focus distance, or a distance below the thin-lens limit): the depth of field and the Blur Scale mm readout are unavailable and the reason is given. |
| Edge Steepness | Always on. | – |
| Absolute Focus | Always the subject stage of `cppmodel.classify_row` when a subject is selected; also the band of stale `python` / `numpy` rows until they are analysed again. | It no longer scores new box rows: Detail Contrast and the Fusion Score do. |
| Detail Contrast | Always: the box rating of every new row. Needs sharplib (`MAGPIE_SHARPLIB`; `MAGPIE_SHARPLIB=0` is an error). | None: without sharplib `af_viewer.py` and `af_field.py` exit at start. |
| Texture Fallback | Library environment variable `SHARP_TEX=0` turns it off (library and `cppmodel`). | Boxes without an edge tile get *no edge*. |
| Noise Gate | Automatic; only on `cpp` rows. The threshold comes from Noise Anchor; else `fa_sn` ≥ `ANCHOR_T` (`raw_why`: *uncalibrated: anchor threshold*); else, with no `fa_sn`, off and J5 scores the frame (*no JPEG noise measurement (fa_sn)*). No ISO floor. | – |
| Noise Anchor *(proposed)* | Automatic with the `cpp` box backend, before the analysis pass of a folder with uncached frames. `MAGPIE_GATE_CALIB` names the calibration file (default `gate_calib.json` in the state folder, or in `--out` for `af_field.py`); `MAGPIE_GATE_CALIB=0` turns it off. Delete the file to calibrate again. | Off, or fewer than 8 measurable frames at ISO ≥ 1600 for a setting: the anchor threshold, and `raw_why` says why. The partial measurements stay in the calibration file and later folders add to them until 8 are reached. |
| RAW Detail | Runs where the Noise Gate says *on*. C++ in sharplib when it exports the RAW feature API. | The numpy reference `field/rawfeat.py` (same results, slower). Gated off or failed: no RAW features for that frame. |
| Fusion Score | On for `cpp` rows. `MAGPIE_CANON_RAW_THREADS` sets crxfast threads per worker. | Without RAW features (gated off, no `fa_sn`, not a CR3, no RAW decoder) the `J5` JPEG-only model scores the frame. Not computed for `python` / `numpy` rows (`mg_why` says so): Absolute Focus decides. A box with no measurable edge tile has no p (`mg_why` says so) and the *noedge* band; other missing inputs still fall back to J5. |
| Outline Blur | Always on. | – |
| Subject Veto | On when the frame has Subject features, which the default pass never has: only the selected subject's measurement uses it. Off for an unmeasured AF box that the subject mask does not cover (`fa4c`). | No subject features: the box band stands (always so in the default pass). |
| Subject Detector | Setting *Neural networks* (`neural_networks`, default on); `--detector on/off`; `MAGPIE_DETECTOR=on/off`; `MAGPIE_SUBJECT=0`. The flag and the variables win over the setting and lock it. `--det-mode fast/exact` or `MAGPIE_DET_MODE` (wins over the saved `det_mode`); `MAGPIE_DET_BACKEND` `auto` / `ncnn` / `ort`; `MAGPIE_SUBJECT_MODEL`, `MAGPIE_SUBJECT_CLASSES`. | Off or missing onnxruntime / model: no candidates at T (drag a box instead), no subject mask (the Template Tracker's box is measured). No GPU or no ncnn: onnxruntime on the CPU (`MAGPIE_ORT_PROVIDERS` picks the providers). |
| Region Crawler | `field/subject_cpu.py` `finder()`, library `sharp_subject_rgb` | CPU subject finder: grows a mask from a seed box on a colour decode of the search region. No neural network. No longer a subject source; only the Crawl Tracker uses it. | The Crawl Tracker. |
| Defocus Cue *(proposed)* | `MAGPIE_DEFOCUS_CUE=1`; the setting *Defocus Cue* is gone. Needs sharplib with `sharp_defocus_version()` 2. | Off: the Crawl Tracker's crawls run on colour alone. |
| Auto Seed | Automatic in the Subject mode (M) with the neural networks on; cancelled by switching to AF box or opening another folder. A manual T selection is never replaced; a burst cleared with Shift+T stays empty (the status line and the AF panel say *subject cleared*) until T selects one or you switch the rating mode to Subject again, which seeds it anew. A burst marked *no subject found* (30% of its frames tried) is not tried again until T, the neural networks switching on, or the folder being opened again. | Subject mode shows the T selection only; bursts without one show *no subject*. |
| Occluder Rejection | Setting *Occluder Rejection · tiles* (experimental, `occluder_reject`, default off). | Every qualifying tile of the subject counts (`SM_V` `m4n`). |
| Subject Tiles | Used by the Subject rating mode (setting *Rating*, M). `cppmodel.SUBJECT_VARIANT` (code constant, `best`) picks the sharpest zone or all tiles (`all`). | – |
| Mask Check *(proposed)* | On for every tracked frame with a detector mask and exactly one AF box (needs the Subject mode selection, T). No switch. | The detector mask is kept as the network gave it (`track.VERSION` `t8` behaviour). |
| Box Ellipse | On for every tracked frame the detector gives no mask for, or whose mask Mask Check rejected (needs the Subject mode selection, T). No switch. | The frame keeps the box measurement (Detail Contrast). |
| Subject Score | Setting *Rating* Subject (M). | AF box mode shows the AF-box band. Secondary to Subject Fusion in Subject mode. |
| Anchor Zone *(proposed)* | On for every tracked frame with a selected subject and exactly one AF box (needs the Subject mode selection, T). No switch. | The zone is the library's sharpest block of all (`SM_V` `m5` behaviour). |
| Subject Fusion *(proposed)* | Setting *Rating* Subject (M), with a selected subject; on whenever the zone has Fusion inputs. No switch. | The Subject Score is the headline and the row says *none: reason*. AF-box mode is unchanged. |
| Mode Combiner | Not offered in the page. | – |
| Burst Grouping | Always on (gap 0.3 s). | – |
| Burst Normalisation | Always on. | – |
| Box Behaviour, Focus Distance | Always on. | – |
| Burst Ranking | Always on; follows the active rating mode and source. | – |
| Stack Map *(proposed)* | Automatic on a frame with no AF data: the Focus Map opens by itself and shows it. The Focus map button or G switches it off (then it stays off for no-AF frames until switched on again). The chunk of every Focus Map scales with the image width (512 px at 8192 px). | One shot in the burst, or AF data present: the plain Focus Map. |
| Focus Map | Focus map button or G; computed on demand. | Without the library: the `numpy` fallback with the `fa2` box p (slower, another scale). |
| Defocus Map *(proposed)* | Computed when the Defocus Cue runs, and on demand for Defocus View and the Lens Floor. Needs sharplib with `sharp_defocus_version()` 2. | `field/defocus.defocus_map()` returns None; no Defocus Cue. |
| Lens Floor *(proposed)* | Automatic, on the first Defocus map request of a camera setting without a floor. `MAGPIE_LENS_FLOOR` names the calibration file (default `lens_floor.json` in the state folder); `MAGPIE_LENS_FLOOR=0` turns it off. Delete the file to calibrate again. | Off, or fewer than 6 measurable in-focus frames of the setting: no floor and no mm readout; the page says why. |
| Defocus View *(proposed)* | *Defocus* layer button of the library view (off by default, kept in the browser); computed on demand, cached in `defocus_view/` in the state folder (at most 256 files). Needs sharplib with `sharp_defocus_version()` 2. The per-cell check and the block grouping have no switch (block size: `BLOCKS_ACROSS`, `BLOCK_MIN_PX`, `BLOCK_MAX_PX`, `BLOCK_MIN_CELLS`, `BLOCK_MIN_FRAC` in `field/defocusview.py`); they change the cached grid, so the cache version `DV_V` is `dv4` (blocks; `dv3` was the 4 px cell grid). | Without the library: the page shows the reason, no map. |
| Band Detail *(proposed)* | *Band detail* layer button of the library view (off by default, kept in the browser); computed on demand from the crop the library view already holds, nothing cached. Clicking hf_n or hp_n in Features turns it on. | The layer stays clear; no map without a measured grain. |
| Texture Map *(proposed)* | *Texture* layer button of the library view (off by default, kept in the browser), with the fine b2 / coarse b3 switch in the legend; computed on demand, nothing cached. Clicking tx, tx_ok, tx_s or p_tex in Features turns it on. | The layer stays clear; no map without a measured texture grain. |
| Grain Budget *(proposed)* | Always shown in the explanation column of the library view (hidden with the view while scores are hidden). | No grain energy in the library reply: the section is left out. |
| Reference Swatches | Blur-scale panel (R): reference `blur_source` (`auto`: the selected subject's sharpest part when the burst has a selection, else a sharp frame of the folder; `pattern`), `blur_pattern`, per-folder `blur_ref`; `blur_limits` in `config.json` overrides the grade limits. | – |
| Noise Matching | Settings, Rating: *Reference noise* Matched (default) / Clean; `blur_noise` in `config.json` (`POST /api/scale/config {noise}`). Pattern references get no noise. | Clean swatches (blurred reference only). |
| Library View | Library view panel; needs sharplib with the debug API. | Unavailable (the page says why). |
| Tone Match | The library view's JPEG / RAW decode switch (RAW). | Not a CR3 or no RAW decoder: the reply says why and stays on the JPEG. |
| Bayer Denoiser | Setting *Bayer Denoiser · RAW panel* (experimental, saved in the browser, default off); needs sharplib with the denoiser and a RAW decoder. | No denoised panel; the page says why. |
| Detector Tracker | Burst tracker (T) with *Neural networks* on; the default tracker then. K cycles the tracker (saved in the browser); `tracker` in `POST /api/track`. | With *Neural networks* off (or the detector turned off) the Template Tracker runs alone. |
| Template Tracker | Burst tracker (T), picked with K; the default with *Neural networks* off; needs sharplib with `sharp_track_peaks`. | The tracker reply is unavailable and says why. |
| Crawl Tracker *(deprecated, hidden)* | No page switch: not in the *Burst tracker* dropdown, the tracker switches or the K cycle; only `POST /api/track` with `tracker: crawl` runs it, and a stored `crawl` choice in the browser becomes Automatic. Needs sharplib with `sharp_crawl_at`. Not affected by *Neural networks*. Defocus Cue in its crawls: off; `MAGPIE_CRAWL_DFX=1` turns it on (then it also needs the *Defocus Cue* setting on and `sharp_crawl_at_dfx`). | Library without `sharp_crawl_at`: the server runs the default tracker instead, and the reply's note (shown in the page) says so. |
| Tracker switches | *Detector Tracker*, *Template Tracker*, *Nano Tracker* on/off in the *Burst tracker* card of the settings (kept in the browser, `afv.tkoff`); K and the dropdown use only the ones left on, at least one stays on. Automatic then names the first tracker left on, in the order Detector, Template, Nano, and the page sends it by name. | All three on: the server's Automatic (Detector Tracker with neural networks on, else Template Tracker). |
| Nano Tracker *(proposed)* | Burst tracker (T), picked with K (`tracker: nano`); never the default. Needs *Neural networks* on, onnxruntime and the two NanoTrack files in the models folder (`launch.py --get-models`, or `python tools/nanotrack_models.py --out <models folder>`). `MAGPIE_NANO=0` turns it off. | *Neural networks* off, the files missing or `MAGPIE_NANO=0`: the server runs the default tracker instead, and the reply's note (shown in the page) says so. No NanoTrack model is loaded while *Neural networks* is off. |
| Seed Merge *(proposed)* | Automatic for Auto Seed's picks with the Detector Tracker (`auto` in `POST /api/track`); no setting. | A seed the user drew, another tracker or *Neural networks* off: the single track from the seed. |
| Tracked Bands *(proposed)* | T selects the subject and applies at once; Shift+T removes it. Needs the neural network for the mask; without it the Template Tracker's box is measured. Off until selected. | – |
| Box Backend | `--box-backend auto/cpp` (both mean `cpp`), else `MAGPIE_BOX_BACKEND`. `python` and `numpy` (CLI, variable or an old saved `box_backend`) print a warning and mean `cpp`. | No switch: sharplib is required. The Settings dropdown and the saved `box_backend` are gone. |
| Exact Kernels | `MAGPIE_NATIVE` (library path; `0` turns them off). | numpy code, same results, slower. A kernel that fails its self-test disables the library. |
| Fast Kernels | `MAGPIE_FASTBOX` (library path; `0` turns them off). | The preview passes run in numpy; `cpp` rows are unchanged. |

## Keeping this page current

Any change that adds, removes, renames, rewires, enables or disables an algorithm updates this page in the same change: the glossary row, the diagrams and the switches table. A new algorithm gets a two-word name here, marked until it is approved, and the other pages introduce it by that name next to its code name. A change that alters focus values, bands or detector output also follows the version rules in [DEVELOPMENT.md](DEVELOPMENT.md).
