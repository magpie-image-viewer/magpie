# Data: where it lives, what the files hold

This page describes the data the screen-test research uses:
- where the raws and the decoded tables are;
- every column of `bird_frames.csv`, read from `core/af_bird.py`;
- the lens-distance CSV;
- the inventory of all batches.

Raws are read-only. Nothing in this project renames, moves or writes a raw file.

## Locations

| What | Where | Tracked in git |
|---|---|---|
| Screen-test raws (CR3 or JPG), one folder per batch, batches 3–15 | `$MAGPIE_DATA/batchN/` | no |
| **New raws from 2026-09-25 on** (screen-test batches and field cards), one folder per batch or shoot | `$MAGPIE_BATCHES/<batch or shoot>/` | no |
| Field shoot 2026-09-25, 16:29–17:01 (3,714 CR3, many against the sky; TS −2 / 0 / +2, A/D 2, ISO 250–12800, RF70-200 F2.8 + 2×) | `$MAGPIE_DATA/field0925/100EOSR5/` | no |
| Decoded tables per batch (`bird_frames.csv`, `bird_summary.txt`, `bird_timeline.png`, `bird_cache.json`, `run.log`) | Main checkout: `cr3/<batch>/` (ignored by git) | no |
| Strip-fix re-decode for batches 7 and 10–13 | `cr3/<batch>/bird_edgefix_*` | no |
| Lens-distance tables made by the field tool for batches 10–15 | `analysis-scripts/field/val/<batch>/frames.csv` in the main checkout (ignored by git; `core/lens_fd.py` regenerates the lens columns) | no |
| Park field session (7,389 CR3) | `$MAGPIE_RAWS/groundtruth/shoots-RN/park1/{100EOSR5,101EOSR5}/` | no |
| Ground truth, validation, calibration, test sets, archive (layout since 2026-11-03: `$MAGPIE_RAWS/ARCHITECTURE.md`) | `$MAGPIE_RAWS/{groundtruth,validation,calibration,testsets,archive}/` | no |

RAW paths written before 2026-11-03 (in notes, `analysis-scripts/`, old manifests) use the old layout (`shoots/...`, `body-samples/`, ...). Re-target them with `python3 $MAGPIE_RAWS/_moves/resolve.py PATH` (or `--rewrite FILE`; see `$MAGPIE_RAWS/_moves/README.md`) before you treat a frame as missing.
| Park working scripts and blind material | `$MAGPIE_RAWS/archive/park1-work/`; blind keys in `$MAGPIE_RAWS/archive/park1-blindkey/` | copies of the scripts only (`analysis-scripts/park1-work/`) |
| Real-life keepers (Drive archive, 2–16 Sep) | `field/gdrive0924/` | no |

Keep bulk raws and anything large, such as venvs and scratch decodes, outside the repository and off the system drive if it is small: new raws under `$MAGPIE_BATCHES`; venvs, models and caches under `$MAGPIE_DATA`.

Canon file names repeat across cards: `field0925/100EOSR5/R52_6464.CR3` and `park1/100EOSR5/R52_6464.CR3` are different shots. Give every card its own folder and identify frames by full path.

Blind-rating keys are CSV files. They must never enter the repo. `.gitignore` excludes every CSV, TSV and JSON under `analysis-scripts/` for that reason.

## Output files of `af_bird.py`

`python3 core/af_bird.py DIR --out cr3/batchN/bird` writes four files:

- **`PREFIX_frames.csv`**: one row per still (columns below).
- **`PREFIX_summary.txt`**: per-series tables (box on bird by time bin, held and first departure, box lag, focus by time bin).
- **`PREFIX_timeline.png`**: one line per takeoff, one marker per still.
- **`PREFIX_cache.json`**: the per-file decode.
  - The key is `v4:<name>:<size>:<mtime>`, so a re-run only decodes new or changed files.
  - A copy that does not keep the modification time looks like a new file and is decoded again.
  - Geometry is always recomputed from the cached decode. A change of `--screen-mm` therefore needs no re-decode.

## `bird_frames.csv` columns

Read the columns by name, never by position:
- Columns appear in the order in which the stills first produce them, so the order differs between batches.
- The set of columns differs too. For example, `af_frozen` exists only when some still froze. `face` / `held_s` / `hover` / `turning` exist only for `bird-sim2.html` pages. `bird2_box` / `af_overlap2` exist only when a second bird is on screen.
- An empty cell means that the value does not apply or could not be measured.

### From the file metadata (exiftool)

| Column | Meaning |
|---|---|
| `file` | File name, for example `R52_8297.CR3`. |
| `setting` | Series key built from the settings: `Manual TS 0 AD -2 \| Flexible Zone AF 1 \| subj Animals eye Auto WAT On \| Continuous, High+`. Case Auto gives `CaseAuto <setting>` instead of the TS/AD part. |
| `time` | `SubSecDateTimeOriginal`, camera time with sub-seconds and zone, for example `2026:09:24 03:50:26.92+02:00`. |
| `n_af` | `ValidAFPoints`: number of valid AF areas. |
| `fd_lo`, `fd_hi` | `FocusDistanceLower` / `FocusDistanceUpper` in metres: the lens-reported focus bracket. It lags the image by about 2.0 stills. |
| `fl` | Focal length, mm. |
| `fnum` | F-number. |
| `img_w`, `img_h` | Size of the analysed image in pixels: the full-size JPEG embedded in the CR3, or the in-camera JPEG. |
| `ServoAFCharacteristics`, `CaseAutoSetting`, `AFTrackingSensitivity`, `AFAccelDecelTracking`, `AFAreaMode`, `SubjectToDetect`, `EyeDetection`, `WholeAreaTracking`, `ContinuousDrive` | The camera settings as exiftool prints them. `AFTrackingSensitivity` (TS) and `AFAccelDecelTracking` (A/D) are the usual comparison arms. |
| `af_boxes` | AF areas in image pixels, `x0,y0,x1,y1`, joined with `;`. Canon stores them relative to the image centre in `AFImageWidth × AFImageHeight`; they are scaled to the analysed image. |
| `af_mode` | `none` (no AF area), `single` (one box: a tracked subject) or `multi` (many small boxes: no subject). |

### From the screen image

| Column | Meaning |
|---|---|
| `sharp_screen` | Sharpness of the barcode band: Laplacian RMS divided by the band's standard deviation. It measures focus on the screen plane. |
| `status` | `ok` (decoded); `no screen` (corner markers not found); `no code` (barcode unreadable, or an ambiguous old-format decode that neighbouring stills could not resolve). |
| `rep` | Takeoff counter from the page, 5 bits (0–31, wraps). |
| `scen` | Takeoff or flight type: 1 slow, 2 medium, 3 fast, 4 looks away + medium, 5 fast + turns away (`bird-sim.html`); 11 wander, 12 zigzag, 13 stop-go, 14 dart, 15 hover, 16 straight (`bird-sim2.html`, stored as 10 + type). |
| `t_ms` | Milliseconds since takeoff in 4 ms steps. Negative while the bird is perched. |
| `eye_visible` | Barcode eye bit: 1 when the drawn eye faces the camera. |
| `aspect` | Aspect ratio of the located screen (width / height). |
| `code_fmt` | Barcode format: 1 oldest 2-row binary with checksum; 2 two-row Gray code; 3 flat 3-row layout (sync 1110); 4 depth layout with focus strip (sync 1100, or 1001 mirrored); 5 `bird-sim2.html` (sync 1010, or 1000 mirrored). |
| `occl` | Share of the bird covered by a twig, 0 to 3/7 in steps of 1/7 (rounded to 2 decimals). |
| `bird2` | 1 when the second bird is visible (formats 3 and 4). |
| `mirror` | 1 when the page is mirrored (`flip=1` or key `x`). From batch 5 on every batch is mirrored, so the bird recedes at takeoff. |
| `face` | `bird-sim2.html` only: +1 when the bird faces right on screen, −1 when it faces left. |
| `held_s` | `bird-sim2.html` only: seconds perched before this takeoff (hold mode). |
| `hold_mode` | `bird-sim2.html` only: 1 on a `mode=hold` page. |
| `hover` | `bird-sim2.html` only: 1 while the bird is stopped or hovering in the air. |
| `turning` | `bird-sim2.html` only: 1 while the bird turns round. |
| `bird2_box` | Second bird's box in image pixels, `x0,y0,x1,y1`. |
| `af_overlap2` | Share of the first AF box's area that lies on the second bird. |
| `bird` | 1 when the main bird is on screen (size > 0), 0 when it is not. |
| `bird_in` | 1 when the whole bird box (body, head, tail and raised wings) is on screen above the barcode band. Most metrics use only `bird_in == 1` stills. |
| `eye_x`, `eye_y` | Eye position in image pixels. |
| `bird_px` | Bird body height in image pixels. |
| `bird_box` | Bird box in image pixels, `x0,y0,x1,y1`. |

### AF box against the bird

| Column | Meaning |
|---|---|
| `af_on_bird` | Share of AF box centres that lie inside the bird box. |
| `af_overlap` | Share of the first AF box's area inside the bird box. **"Box on the bird" everywhere in the reports means `af_overlap ≥ 0.25`,** usually also `af_frozen != 1` and, for batch 15 and the reversal tool, `af_mode == 'single'`. |
| `af_eye_dist` | Distance from the nearest AF box centre to the eye, in bird body heights. |
| `af_box_rel` | The first AF box's longer side divided by the body height. Below 0.8 counts as a head or eye box; otherwise it is a body box. |
| `af_lag_ms` | Box lag: how many ms ago the bird's head was where the box centre is now. The search grid runs from −60 to +200 ms (fitted flights) or +400 ms (free flights) in 2 ms steps. The value is removed on frozen stills. |
| `af_frozen` | 1 when the box is frozen: a run of at least 3 stills after takeoff with a pixel-identical single box, while the bird has moved more than half a body height from where the box last moved. The camera has lost the bird and left the box where it last had it. |

### Depth and focus (turned-monitor pages, formats 4 and 5)

| Column | Meaning |
|---|---|
| `screen_turn` | Screen turn in degrees; + means the right side is farther. It comes from the homography, the focal length and the screen width (`--screen-mm`, default 597 mm for a 27" 16:9 panel). |
| `z_head_mm` | Distance from the camera to the bird's head, mm. |
| `z_box_mm` | Distance to the screen point under the single AF box's centre, mm. |
| `focus_state` | Focus-strip reading: `ok`; `edge` (the sharpest bin is at an end of the strip, so the true focus may lie beyond it); `flat` (no clear peak: all sharp or all soft). |
| `focus_u` | Position of the sharpest point of the random-dot strip, as a fraction of the screen width. |
| `z_focus_mm` | Distance of that point: where the lens focused, mm. |
| `focus_err_mm` | `z_focus_mm − z_head_mm`. + means focus is behind the bird (farther from the camera). |
| `dof_mm` | Depth of field: 2·N·c·z²/f², with c = 0.03 mm, z = head distance, f = focal length. |
| `focus_err_dof` | `focus_err_mm / (dof_mm / 2)`. A magnitude ≤ 1 means the head is within the depth of field. |
| `focus_lag_ms` | How many ms ago the head was at the focused distance. On free flights it is the smallest lag that fits. |

### Per takeoff

| Column | Meaning |
|---|---|
| `takeoff` | Takeoff id. Consecutive decoded stills with the same (`rep`, `scen`, `setting`) less than 3 s apart form one takeoff. Ids are numbered after sorting by setting and then time, so they are not in time order across settings. They also depend on which files were decoded: a subset decode gives other ids for the same flights. |
| `speed` | Fitted on-screen speed factor (`bird-sim.html` flights and `bird-sim2.html` straight flights). |
| `pos_fitted` | 1 when the decoded bird position strayed from the fitted flight path (a still caught mid-refresh) and was replaced by the fit. |

### Known defects of stored tables

- **Strip near-end clip (fixed).** Before the fix, `focus_on_ruler` could not flag a peak at the near end of the strip as `edge`. Clipped readings were stored as `ok` with a floor error; in batch 13, 84 of 5,018 stills were `ok` with u ≥ 0.94 (`../../notes/AF-BATCH13-VALIDATION.md` §6).
  - The current `af_bird.py` has the fix.
  - `bird_edgefix_frames.csv` is the fixed re-decode for batches 7 and 10–13.
  - `bird_frames.csv` of those batches is the original decode.
  - Batches 14 and 15 were decoded after the fix.
- **t_ms glitches.** In batch 13, 109 of 12,265 flight stills have a `t_ms` that does not advance: the barcode is one refresh stale (`../../notes/AF-BATCH13-VALIDATION.md` §3). The analysis tools drop such stills.

## Lens-distance CSV (`core/lens_fd.py`)

| Column | Meaning |
|---|---|
| `file` | File name; matches `file` in `bird_frames.csv`. |
| `time` | `SubSecDateTimeOriginal`. |
| `fd_mm` | Lens focus distance in mm: float32 of Canon maker-note tag 0x4058, word 1 (about 1 mm steps near 1 m). Falls back to the midpoint of the `FocusDistanceLower/Upper` bracket. |
| `fd_src` | `0x4058`, `bracket` or `none`. |
| `fd_lo`, `fd_hi` | `FocusDistanceLower` / `FocusDistanceUpper`, metres. |

The tag describes the lens about 2.5 stills after the image was exposed; the bracket lags by about 2.0 (`../../notes/AF-WOBBLE-VALIDATION.md` §8). Shift the tag before comparing it with the image: `af_reversal.py --metric lens` fits the lag per batch.

## Batch inventory

The early batches have two numbering schemes: the `cr3/` folder names used here and in `../../notes/AF-FINDINGS.md`, and the batch numbers in the working notes (`../../notes/AF-THEORIES.md`). `cr3/batch3`, for example, is "batch 4" in `../../notes/AF-THEORIES.md`. Stills and takeoffs below come from the reports named in the last column.

| Folder | Page and setup | Settings compared | Stills | Takeoffs | Distance, turn | Source |
|---|---|---|---|---|---|---|
| batch 2 (not on disk) | Flat screen, hopping second bird, twigs | Many TS/A-D combinations, Auto | 3,640 | 164 | flat | `../../notes/AF-THEORIES.md` |
| R52_4860–6525 (not on disk) | Flat, pinned second bird | M 0/0 (27), Case Auto Std (35) | – | 62 | flat | `../../notes/AF-THEORIES.md`, `../../notes/AF-VALIDATION.md` |
| `cr3/batch3` | Flat, pinned second bird, twigs | TS −1/A/D +1 (40), TS +1/A/D +2 (35) | 2,185 | 75 | flat | `../../notes/AF-FINDINGS.md`, `../../notes/AF-VALIDATION.md` |
| `cr3/batch_tmp_displaytilt` | First turned-monitor trial, old layout, twigs, approaching | Mixed, including TS +2/+2 at speed 0.35 | 1,516 | 55 | ~27°, ~0.9 m | `../../notes/AF-THEORIES.md` |
| `cr3/batch4` | Turned −25°, current layout, twigs off; approaching, then R52_2714–3816 receding | TS −1/+1, TS +1/+2, Case Auto Std | 3,589 | – | −25° | `../../notes/AF-FINDINGS.md` |
| `cr3/batch4_more_tilt` | Receding | Case Auto Std | 258 | 10 | −38° | `../../notes/AF-THEORIES.md` |
| `cr3/batch5` | Receding | TS −1/A/D +1 (25), TS +1/A/D +2 (24) | 1,332 | 49 | ~−26° | `../../notes/AF-THEORIES.md` |
| `cr3/batch6` | Receding | TS −1/A/D +2 | 584 | 21 | ~−27° | `../../notes/AF-THEORIES.md` |
| `cr3/batch7` | Receding. A/D sweep without twigs, then TS sweep with twigs, in time order | TS 0 with A/D −2/0/+2; A/D 0 with TS −2/0/+2 | 2,947 | 107 | 930–964 mm, −25° to −32° | `../../notes/AF-VALIDATION.md`, `../../notes/AF-WOBBLE-OUTLIERS.md` §2 |
| `cr3/batch10` | `bird-sim2.html` erratic, TS 0 | A/D −2 | 1,689 | 18 | 1,043 mm, −34.6° | `../../notes/AF-THEORIES.md`, `../../notes/AF-WOBBLE-OUTLIERS.md` §2 |
| `cr3/batch11` | Erratic | A/D 0 (42), +2 (9) | 4,781 | 51 | 967 / 954 mm, −33.9° | same |
| `cr3/batch12` | Erratic | A/D +2 | 3,124 | 33 | 894 mm, −32.4° | same |
| `cr3/batch13` | Erratic, interleaved blocks | A/D −2 / 0 / +2 = 26 / 11 / 18 | 5,100 | 55 | ~910 mm, −27.4° | `../../notes/AF-BATCH13-ANALYSIS.md` §2 |
| `cr3/batch14` | `?test=dart`, 2 sessions, 18 blocks of 5 | A/D −2 (44) vs +2 (45) | 5,653 | 89 analysed | 887 / 892 mm, −37.5° | `../../notes/AF-BATCH14-ANALYSIS.md` §3 |
| `cr3/batch15` | `bird-sim.html`, twigs, second bird; slow and medium alternating; **M JPEG** | TS −2 (40) vs +2 (44), A/D 0 | 2,484 | 84 (80 after 4 warm-up) | 808 / 812 mm, −36.6° | `../../notes/AF-BATCH15-ANALYSIS.md` §2 |
| `field/gdrive0924` | Real-life keepers | – | 541 | – | – | `../../notes/AF-FINDINGS.md` |
| `$MAGPIE_RAWS/groundtruth/shoots-RN/park1` | One park session, RF100-500 ± 1.4× | TS −2 vs +2 (A/D +2), plus A/D 0 runs | 7,389 | 294 bursts | 3–190 m | `../../notes/FIELD-PARK1-ANALYSIS.md` §0–§2 |

Notes:
- Batches 8 and 9 are not mentioned in any report.
- Batch 7 has 107 real takeoffs, not the 112 first claimed (`../../notes/AF-VALIDATION.md`, Data integrity).
- Exposure: batches 14 and 15 used 1/1250 s at ISO 1600; batch 7 used 1/1250 s at ISO 800.
- Batch 14 CR3s are about 25.1 MB each. The batch 15 M JPEGs are about 6.9 MB each (`../../notes/AF-BATCH15-VALIDATION.md`).
