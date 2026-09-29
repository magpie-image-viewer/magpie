# af_field.py: AF analysis of real-life R5 II bursts (2026-09-24)

`af_field.py` reads field CR3s (or in-camera JPGs) with no screen, markers or ground truth. It reports what the AF box did, where the lens was focused, and whether the image inside the box is sharp.

It was run blind on 31,286 screen stills (batches 4–7 and 10–15) and joined with af_bird.py's ground truth afterwards. It was then run on the first real field set (`field_gdrive0924`, 541 CR3s).

## Bottom line

- **Box behaviour and lens data are solid:**
  - head/eye vs body box: 97.7 % correct;
  - bursts: 633 of 640 takeoffs fall in one burst;
  - focus-distance tag: r = 0.99 with the true focus, once shifted by the measured lag;
  - frozen box: recall 0.78, precision 0.64 (0.39 counting frames after the bird left the screen).
- **The focus score works within a burst:**
  - on the screen, in focus vs >2 DOF units off: AUC 0.93 [0.92, 0.94];
  - frames within a single takeoff are ranked with a median AUC of 0.97.
- **It does not work across unrelated single frames.** The first field set is photographer-selected keepers (490 "bursts" for 541 frames, 452 of them single frames). There, a blind eye check found no agreement between the score and visible sharpness (Spearman ≈ 0).
- **What remains unvalidated:**
  - the ring test ("focus pulled to the background") cannot be tested on a flat screen;
  - the motion-blur test was only checked on synthetic blur.
  - Both need real, unculled bursts.
- **Speed:** 65–85 files/s at -j16 (af_bird.py manages about 23). No GPU path beats the CPU here.

## Running it

```
python3 af_field.py <folder(s) or files> --out field/<set> [-j 16] [--jpg] [--gap 0.3] \
        [--fd-lag-cr3 2.5] [--fd-lag-jpg 2.5] [--no-sheets] [--no-plots]
```

- It runs on the system Python (numpy, pandas, PIL, matplotlib), plus exiftool and the system libjpeg-turbo 3 (`libturbojpeg.so.0`, through ctypes). It needs no pip packages and no scipy.
- `.venv/` only holds simplejpeg for the decode benchmark and can be deleted.
- Folders are searched recursively. Raws are only read, never written.
- Per-file results are cached in `OUT/cache.json`. A re-run only decodes new files and recomputes bursts and verdicts in about 5 s.

Outputs in `OUT/`:

| file | content |
|---|---|
| `frames.csv` | One row per frame. Column definitions are in the docstrings of `field/burst.py` and `field/sharp.py`. |
| `bursts.csv`, `summary.txt` | One row per burst: settings, frames, sharp share (all / tracked), first drop, lost / frozen / jumps, head share and head↔body flips per s, focus distance start→end, slope and reversals, verdict counts, `ref_low` flag. |
| `overview.png` | One row per burst, one mark per frame. Colour and shape = verdict, hollow = body box, black ring = frozen. |
| `timelines/burst_N.png` | For bursts of ≥ 3 frames: focus score, ring/box ratio with jumps and freezes, lens focus distance with DOF band and reversals. |
| `sheets/burst_N.jpg`, `sheets/folder_<dir>_NN.jpg` | Contact sheets. Each frame has three panels: the whole frame with the AF box; the box crop; and 1:1 pixels from the most detailed part of the box. Border colour and letter show the verdict. |
| `tiles/` | Small per-frame JPEGs that the sheets are built from. |

Code:

| file | role |
|---|---|
| `af_field.py` | Command line: file finding, cache, worker pool, outputs. |
| `field/meta.py` | Tags (persistent exiftool per worker), focus distance, AF boxes. |
| `field/tjdec.py` | TurboJPEG binding: cropped, grey-only, DCT-scaled decode. |
| `field/frame.py` | Per-file work, run in the workers. |
| `field/sharp.py` | Focus measures. |
| `field/burst.py` | Grouping, box behaviour, normalisation, verdicts. |
| `field/report.py` | Summary text, plots, contact sheets. |
| `analysis-scripts/fieldlib/validate_screen.py` | The screen validation below. |

It reads CR3s with `field/cr3.py` (a copy of `read_cr3` from af_bird.py); `core/` is unchanged.

## Metadata: what the files carry beyond af_bird.py

All tags were dumped with `exiftool -a -G1 -s -u` on screen and field CR3s and on in-camera JPGs, then varied tags were correlated with the ground truth (`analysis-scripts/field/explore_tags.py`, `explore2.py`).

- **Precise lens focus distance** in the undocumented Canon tag `0x4058`: word 1 is a float32 in mm (817.5 mm where Canon's bracket says 0.80–0.83 m).
  - It updates every frame in ~1 mm steps near 1 m, and is present in CR3 and in-camera JPG.
  - FocusDistanceLower/Upper comes in ~5 % steps; this tag is the better one.
  - Against the dot-strip focus: slope 1.05, offset about −70 mm (as F19 found).
  - Field lens RF100-500: 12.98 m where the bracket said 13.6–15.7 m. Its absolute zero is lens-dependent; use it for trends.
  - Words 2 and 3 are other monotone functions of the same distance. Column `fd_mm`, with `fd_src` = 0x4058 or bracket.
- **The focus-distance tags lag the image by 2.5 stills (~83 ms at 30 fps).** Measured as the within-takeoff correlation of tag[i + k] with the strip focus of still i:

  | tag | lag 0 | 1 | 2 | 2.5 | 3 |
  |---|---|---|---|---|---|
  | 0x4058, batch 14 (CR3) | 0.92 | 0.96 | 0.989 | **0.994** | 0.988 |
  | 0x4058, batch 15 (in-camera M JPG) | 0.94 | 0.97 | 0.992 | **0.995** | 0.989 |
  | 0x4058, batch 7 (CR3) | 0.88 | 0.93 | 0.978 | **0.985** | 0.970 |
  | FocusDistanceLower, batch 15 | 0.91 | 0.95 | 0.968 | **0.979** | 0.961 |

  - The best lag is 2.5 in every batch and file type (`field/validation/screen_validation.txt`).
  - **This contradicts the lead that the lag is 0 in batch15 JPGs and 1 in batch7.** In my measurement the JPGs lag as much as the CR3s.
  - `fd_img` = the tag value 2.5 frames later (interpolated). The lag is a parameter: `--fd-lag-cr3` / `--fd-lag-jpg`.
  - It was measured at 30 fps H+. At another frame rate it may be a fixed time rather than a fixed number of frames.
- **Which AF points were in focus** (`AFPointsInFocus`, text form = point indices).
  - A multi-box frame lists all 1053 points (no subject), and this tag marks the few that reached focus. The tool treats their bounding box as the camera's focus area and measures sharpness there.
  - With a single box it is set in 99.6 % of field frames, so it tells you nothing there.
- **Head/eye box = square.** On the screen, Canon's head/eye box is always square (100 %, 192 px at 8192 wide), and body boxes almost never are (1–3 %). The field boxes behave the same way. The tool uses this instead of relative box size, which failed (42–68 % accuracy in batches 4 and 7).
- **Also read:**
  - RollAngle / PitchAngle (camera level), ImageStabilization, ShutterMode (Electronic vs EFCS), FocusMode, SubjectSwitching;
  - AI Servo 1st/2nd image priority, PictureStyle / Sharpness (they change the edges in the JPEG, see below);
  - RFLensType (includes the extender), SequenceNumber / RawBurstImageNum (always 0).
- **Not found:** a pre-capture marker. No tag changes where the full press would be (0x4037 byte 11 flips at random stills; 0x4039[0] is a scrambled counter). Pre-capture frames cannot be flagged, and `t_ms` counts from the first frame of the burst.
- The CR3 header holds a 1620×1080 preview JPEG (PRVW). It is used for context thumbnails and freeze descriptors and costs 3 ms to decode.

## How each quantity is computed (short; details in the docstrings)

- **Bursts.** A new burst starts after a capture-time gap over 0.3 s, a folder change, or a change of drive/Servo settings. SubSecTime has a 10 ms resolution.
- **Focus score `es` (edge steepness).**
  - At the strongest 10 % of gradient pixels in the box, take |∇| / (local grey range in a ~21 px window). This is about 1/edge width in pixels, so it is independent of exposure and contrast.
  - Edges with a local range under 25 / 40 / 60 grey levels are ignored (`es25/40/60`). That keeps out noise and the monitor pixel grid. Each burst uses the highest floor that ≥ 70 % of its frames support.
  - Only the box region is decoded, at full resolution, grey only.
- **`es_rel` = es / reference.**
  - The reference is the 75th percentile of es over the burst's single-box frames.
  - A burst with fewer than 5 tracked frames uses the 75th percentile of the folder's frames with the same optics (lens + extender, f-number) and rendering (picture style, sharpness), then the same rendering, then the folder (`ref_scope`).
  - `sharp` if es_rel ≥ 0.75.
  - `ref_low` flags a burst whose reference is < 0.8 × the folder's typical reference, i.e. possibly soft throughout.
- **Ring.** The box grown by half its size (≤ 400 px) minus the box.
  - `bg_ratio` = ring es / box es.
  - Verdict `bg` only inside bursts with ≥ 3 sharp frames: ring_rel ≥ 1 (the ring kept its sharpness) and bg_ratio ≥ 1.25 × its value in the burst's sharp frames.
- **Motion vs defocus.**
  - es is computed separately for edges whose gradient points along 0/45/90/135°. Defocus widens edges in all directions; motion blur only along the motion.
  - `box_mb` = 1 − min/max; `box_mb_dir` = the motion direction.
  - Verdict `motion` if mb exceeds the burst's sharp-frame value by ≥ 0.15.
  - `smear_px` (box speed × exposure time) is reported only: on the screen it fires falsely, because the display shows a static image during each exposure.
- **Frozen box.** Box coordinates are identical for ≥ 3 frames, and > 2.5 % of a 32×22 preview grid outside the box changed by > 6 grey levels since the box stopped. In other words, something moves elsewhere while the box stays put.
  - The first idea, "content under the box changes", failed on the screen: a frozen box sits on static background after the bird has left (precision 0.13, recall 0.43).
- **Head↔body flips.** `kind_flip`, a smoothed `box_kind_s`, and flips/s per burst. On the screen the median is 4.7 flips/s in flight, in line with the 4–8/s lead. This is normal behaviour, not an event.
- **Focus-distance reversals** (`fd_rev`). Turning points of `fd_img` with swings of ≥ 0.5 DOF on both sides, ignoring steps under 0.25 DOF.
  - DOF = 2 N c s² / f², c = 0.03 mm; it uses `fd_img`, or `fd_mm` when there is no later frame.

## Speed and GPU (16-thread Zen 5 laptop; other agents' jobs running, load 3–19)

| stage, one thread, warm cache | ms per file |
|---|---|
| read header + embedded JPEG (pread, 4 MB) | 0.6 warm, about 8 cold |
| exiftool on the header (persistent per worker) | 20–22 |
| **box-region grey decode (TurboJPEG crop)** | **16–21** |
| full-frame grey decode (TurboJPEG) | 47–58 |
| full-frame RGB decode with PIL (af_bird.py's path) | 116–129 |
| focus measures | 5–6 |
| preview decode + descriptors | 7 (25 before switching the block means to PIL box resampling) |
| whole per-file work, with tile JPEGs | 64–96 |

- **Cropped decoding is the big win: 2.7× over a full grey decode, 7× over PIL RGB.**
  - Rows below the box are never decoded. Rows above it are entropy-decoded only, since the JPEG has no restart markers. So the cost depends on how low the box sits: 2.5 ms near the top, 32 ms near the bottom.
  - Grey output skips chroma IDCT and colour conversion (2× faster).
  - DCT scaling does not help (1/8 scale still takes 37 ms, because entropy decoding dominates).
- **End to end**, 500-file runs:

  | -j | files/s |
  |---|---|
  | 4 | 44 |
  | 8 | 62–65 |
  | 12 | 71–78 |
  | 16 | 65–70 cold, 79–85 warm |
  | 24 | 68–73 |

  - Full batches ran at 49–103 files/s under load 6–19 (5,653 files in 65 s).
  - At -j16 the machine is 86 % busy, so the run is CPU-bound: about 100 ms of CPU per file under SMT. The biggest remaining cost is the Perl exiftool process. Parsing the maker notes in Python would be the next speed-up, estimated at about 30 %.
- **GPU: none of the paths helps.**
  - **VA-API**: radeonsi on the VCN JPEG engine works. It decodes the 8192×5464 4:2:2 JPEG for real (about 20 ms of CPU per frame), but at 141–149 ms per frame, or 7 frames/s in total, whether or not the frame is kept on the GPU. One CPU thread does a full grey decode in 50 ms and a crop in 18 ms.
  - **OpenCL**: the ocl-icd loader is present, but there is no ICD (no rusticl, no ROCm), and adding one needs system packages.
  - **ROCm**: /dev/kfd exists, but there is no runtime. gfx1152 isn't an official target, and PyTorch-ROCm is several GB. Even then the only stage a GPU could take over is the focus measures, about 6 ms of ~100 ms per file.
  - **Vulkan (RADV)** is present, but the same ≤ 6 % ceiling applies, so nothing was built.
- The benchmark scripts are in `analysis-scripts/field/` (`bench_decode.py`, `bench_vaapi.sh`, `bench_stages.py`, `bench_j.sh`).

## Validation on the screen raws (ground truth from af_bird.py, joined after a blind run)

Scope: 31,286 stills from batches 4–7 and 10–15. Batch 15 is in-camera M JPEG (6000 px); the rest are CR3 (8192 px embedded JPEG). Batches 7 and 10–13 use the edge-fixed ground truth.

The focus rows use single-box stills with the box on the bird and a readable strip: 22,816 stills in 639 takeoffs. The error is measured at the box centre, (z_focus − z_box) / (DOF/2). In focus = |err| ≤ 1; out = |err| > 2. Confidence intervals come from a cluster bootstrap over takeoffs. Full output: `field/validation/screen_validation.txt`.

### Focus score

| group | stills / takeoffs | AUC es_rel [95 % CI] | AUC es (absolute) | AUC lapn (af_bird's measure) | sens / spec at 0.75 |
|---|---|---|---|---|---|
| all | 22,816 / 639 | **0.929 [0.92, 0.94]** | 0.957 | 0.885 | 0.86 / 0.82 |
| head box | 16,675 | 0.955 | 0.979 | 0.891 | 0.89 / 0.82 |
| body box | 6,141 | 0.872 | 0.910 | 0.866 | 0.74 / 0.80 |
| CR3 / in-camera M JPG | 21,196 / 1,620 | 0.925 / 0.989 | 0.955 / 0.991 | | 0.85 / 0.81, 0.97 / 0.86 |
| per batch (10, 11, 12, 13, 14, 15, 7, 4, 5, 6) | | 0.99, 0.96, 0.94, 0.89, 0.94, 0.99, 0.99, 0.85, 0.92, 0.82 | | | |
| f/1.4 / f/1.6 | 21,876 / 940 | 0.932 / 0.87 | | | |

Calibration of es_rel against the focus error (CR3):

| \|err\| (DOF/2 units) | ≤ 0.5 | 0.5–1 | 1–1.5 | 1.5–2 | 2–3 | 3–5 |
|---|---|---|---|---|---|---|
| median es_rel | 0.95 | 0.91 | 0.84 | 0.74 | 0.61 | 0.46 |
| median es (absolute) | 0.244 | 0.227 | 0.211 | 0.185 | 0.152 | 0.110 |
| judged sharp | 87 % | 81 % | 67 % | 46 % | 19 % | 2 % |

- **Within a takeoff** (200 takeoffs that have both classes), es ranks the stills with a median AUC of 0.967 (IQR 0.94–1.00). That is what "when does sharpness drop" relies on.
- **Per takeoff**, the share judged sharp is within a median 8 points of the true in-focus share, 7 points low on average. In the old bird-sim batches 4–6 it is 24–27 points low: 85 % of stills are in focus there and the content varies more.
- **The per-burst reference costs separation on the screen** (pooled AUC 0.93 vs 0.96 absolute). Screen content is identical across bursts, so an absolute scale works there. Field content is not, which is why the relative score is the default.
  - A reference per box kind was worse: body boxes mostly appear in flight, when focus is worse.
  - The 90th percentile was worse than the 75th (0.91): it breaks on bursts with a few very contrasty frames.
- **Moiré does not flatter this score.**
  - With the pixel grid removed first (3×3 box blur, or 2×2 binning), es separates as well or slightly better: AUC 0.945/0.964 vs 0.921/0.961 on the batch 12/14 development sample.
  - The grid energy itself is 48× stronger in focus than at > 3 DOF (confirming the lead) and would give AUC 0.85–0.91 on its own. It is excluded by the local-range floor.
  - A mean-normalised Laplacian (AUC 0.96) did ride on the grid, so it was rejected.
- **Motion vs defocus (synthetic).** In-focus screen crops were blurred with a disk (defocus) or a line (motion, 4 angles) at matched es loss:
  - mb separates motion from defocus with AUC 0.83 / 0.98 / 0.99 for 5 / 9 / 14 px blur;
  - the direction is right for 80 % of 5–9 px blurs and 51 % of 14 px blurs.
  - On real screen stills, which have no motion blur, 1–5 % of CR3 stills are called `motion` (up to 13 % of defocused JPG stills). The first rule, which included predicted smear, called 25–34 % of defocused stills `motion`.
- **Ring: not testable on the screen.**
  - The screen is one plane, so the ring defocuses with the box (ring_rel 1.00 in focus, 0.56 out; bg_ratio AUC 0.50). Only 1–2 % of stills are called `bg`.
  - On the 2,623 stills where the box sat off the bird, the tool calls 54 % sharp: the lens did focus on what the box covered. It cannot know where the bird is. That case is visible only in the contact sheets.

### Box, bursts, lens

| check | result |
|---|---|
| head/eye box (square) vs af_box_rel < 0.8 | 24,051 stills: **97.7 %** (head recall 99.6 %, body 93.4 %); every batch 96.5–99.8 % |
| bursts vs takeoffs | 633 of 640 takeoffs in one burst; 645 of 646 bursts hold one takeoff |
| frozen box vs af_frozen | recall **0.78** (1,038 / 1,324); precision 0.385, or **0.64** without the 1,073 stills after the bird had left the screen (the box really was stuck; there is just no ground truth there). Every takeoff with a ground-truth freeze was flagged (323 / 324), plus 190 others (hover, perched crouch). Naive "box identical": precision 0.15. |
| head↔body flips in flight | median 4.7 / s |
| focus-distance tag vs strip focus | r = 0.98–0.995 at lag 2.5 (0.88–0.94 at lag 0) |
| focus-distance reversals vs strip reversals | per takeoff Spearman 0.63 over 639 takeoffs. The tool counts fewer (1.5 vs 2.3 per takeoff): the strip reading is noisy (±5 mm against a 26 mm DOF). Weak within single batches (0.0–0.6). |

### What transfers to the field and what doesn't

**Transfers:**
- metadata decoding: boxes, head/body, focus distance and its lag, in-focus points;
- burst grouping;
- freeze logic (the camera behaviour is the same);
- the idea that es falls monotonically with defocus;
- the within-burst ranking.

**Doesn't transfer:**
- **Content.** The screen shows the same cartoon bird with clean vector edges and pixel-grid texture in every takeoff. Feathers, fluff, specular eyes, noise and backgrounds at other distances change the absolute es completely (next section).
- **Depth structure.** A flat screen has no background at another distance, so the ring test and "focus pulled off the subject" remain unvalidated.
- **Motion blur.** The screen image doesn't move during an exposure, so motion blur has only the synthetic test.
- **Scene-cut effects.** Panning passes the freeze test as "something changed outside the box"; the contact sheet has to decide.
- **Lens and processing.** Only the RF 50 at f/1.4–1.6 was tested. The field adds extenders, f/11–16 diffraction, other picture styles and ISO 12,800.

## Phase 2: field set `field_gdrive0924` (541 CR3s, Google Drive download)

**Raws:** `$MAGPIE_DATA/field_gdrive0924/<folder>/`
- Unzipped from the 9 zip parts in ~/Downloads (kept); 17 GB; all 541 entries match the zip listings in size.
- The coordinator's parallel copy was checksum-identical and has been deleted.

**Outputs:** `field/gdrive0924/` (47 MB), produced in 8–25 s.

### Inventory

- **The folder number is the capture day** (±1). Folder 5 holds 4–6 Sep and folder 15 holds 14 Sep; the others are single days.

| folder | frames | date(s) | subject detection | Servo setting | lens (+ extender) | f-number | shutter | ISO |
|---|---|---|---|---|---|---|---|---|
| 2 | 57 | 2 Sep, 20:20–21:54 | People | Case Auto Standard | RF70-200 f/2.8 Z (±1.4×) | f/2.8–4 | 1/125–1/750 | 3,200–12,800 |
| 3 | 116 | 3 Sep | Animals | TS +1 A/D +2 | RF100-500 + 2× | f/11–16 | 1/45–1/4000 | 250–12,800 |
| 5 | 73 | 4–6 Sep | Animals / Auto / People | TS +1 A/D +2 (45), Case Auto (28) | RF100-500 (±1.4×) | f/4.5–9.5 | 1/4–1/8000 | 100–12,800 |
| 6 | 35 | 6 Sep | Animals | TS +1 A/D +2 | RF100-500 + 2× | f/11–13 | 1/60–1/4000 | 3,200–12,800 |
| 8 | 55 | 8 Sep | Animals | TS +1 A/D +2 | RF100-500 (±2×) | f/6.7–13 | 1/125–1/4000 | 125–12,800 |
| 9 | 76 | 9 Sep | Animals (43), People (33) | TS +1 A/D +2 (39), Case Auto (33), TS −1 A/D +1 (4) | RF100-500 ±1.4×, RF70-200 | f/2.8–11 | 1/15–1/4000 | 200–12,800 |
| 12 | 120 | 12 Sep | Animals | TS −1 A/D +2 (65), TS +1 A/D +2 (55) | RF100-500 (±2×) | f/5–16 | 1/80–1/2500 | 125–12,800 |
| 15, 16 | 2, 7 | 14 and 16 Sep | Animals | TS −1 A/D +2 | RF100-500 + 1.4× / 2× | f/10–14 | 1/400–1/2000 | 250–2,500 |

Common to all folders:
- **Drive:** H+ (H for 33 frames).
- **Shutter:** electronic, EFCS in 66 frames.
- **Eye detection:** Auto.
- **Whole-area tracking:** on in 75 % (405 / 541).
- **AF area:** mostly Flexible Zone 1/2, Spot and Flexizone Single.
- **Picture style:** Fine Detail with sharpening 4, or Faithful with sharpening 0 (all of folder 3).
- **IS:** on (2).

**Content (from the contact sheets):** bathing and flying ducks, crows against the sky, small passerines (tits, sparrows, flycatchers) in branches, a rodent in grass, night soccer (folder 2, People), a kitesurfer.

**It is a selection of keepers, not whole bursts:**
- 418 of 532 frame-to-frame steps within a folder skip more than 5 file numbers; only 29 are consecutive;
- the 541 frames form 490 "bursts", 452 of them single frames;
- only 8 bursts have ≥ 3 frames, the longest 5 frames over 360 ms, and those also skip frames.

### What can and cannot be said from it

- **Burst-level AF behaviour cannot be studied here:** takeoff sequences, first drop, freezes, focus hunting. There is one frozen frame and zero focus reversals, simply because there are no sequences.
- **Settings can't be compared.** Frames are selected, and settings are confounded with subject and lens: Case Auto was used on people with the 70-200 at f/2.8, the TS presets on birds at 500–1000 mm and f/7–16.
  - Among animals, for the record only, TS +1/A/D +2 vs TS −1/A/D +2: 78 % vs 79 % judged sharp, head box 65 % vs 67 % of tracked frames, lost 2 % vs 1 %.
- **Box behaviour on real birds:**
  - a head/eye box in 65–70 % of tracked animal frames: 70 % with whole-area tracking on, 46 % with it off, 39 % in AF Point Expansion 8;
  - a head box spans a median 2.3 % of the image width, a body box 14.7 %;
  - 28 "lost" (multi-point) frames, 18 of them in folder 5, where subject detection was set to Auto; the camera marked in-focus points in 13 of them.
- **Focus distances:** 3–200 m (median 11 m). The tag was present in 526/541 frames; in the other 15 the tool used the bracket midpoint.

### Re-validating the focus score on real content (blind eye check)

- **Setup:** 40 tracked frames stratified over es_rel quintiles, shown as unlabelled 1:1 box crops. I rated each 2 (sharp) / 1 (marginal) / 0 (soft, or the box on no detail) before unblinding.
  - Sheets: `field/validation/blind_1.jpg`, `blind_2.jpg`.
  - Key and ratings: `analysis-scripts/field/blind_key.csv`, `blind_ratings.txt`.
- **Result: no agreement.** Spearman between my rating and es_rel is −0.06, and 0.07 for absolute es. AUC for sharp vs soft is 0.41 (es_rel) and 0.57 (es). Median es_rel is 0.94 / 0.87 / 0.90 for my ratings 0 / 1 / 2.
- **Why.** Across unrelated frames, absolute es is driven by rendering and optics more than by focus:
  - median es 0.151 with Faithful (sharpening 0) vs 0.203 with Fine Detail (sharpening 4);
  - 0.233 at f/4–8 vs 0.172 at f/12–16 (diffraction with the 2× extender);
  - 0.218 at ISO ≤ 800 vs 0.176 at ISO 6,400+ (noise reduction).
  - Beyond that, it is driven by content: fluffy feathers vs an eye ring; noise edges in a dark night frame score high.
  - The optics/style fallback reference removes the first three effects but not content. In a keeper set, true focus errors are small anyway.
  - My ratings are also coarse (220 px crops, viewed downscaled).
- **Within the few real bursts it looks right.** In burst 198 (a bird on a wall, 4 frames, 130 ms), es_rel 0.85 / 0.79 / 0.69 / 0.70 matches what the 1:1 crops show: a crisp eye ring in the first two, softer in the last two. That is one burst, so anecdotal.
- **The ring on single frames is content, not focus.** Of the 16 frames with the highest ring/box ratio (`field/validation/bg_sheet.jpg`), only 2–3 look like real focus on a twig or branch in front. The rest are faces framed by hair, dark eyes framed by patterned feathers, and silhouettes whose sky edges fall in the ring.
  - This is why `bg` is now only called inside bursts, relative to the burst's sharp frames. On this set it now fires on 0 frames; it fired on 37 before the change.
- **Conclusion for this set.** Use the tool on it for metadata: settings, boxes, head/body, lost points, focus distance, lens and rendering. Use the contact sheets to look at frames. **Do not use `verdict` or `es_rel` to rank or count sharp frames across these single frames.**

## Open issues / next steps

1. **Real validation needs real, unculled bursts.** Shoot takeoffs with the whole burst kept, from pre-capture through to the lost frames: a few sessions of 10–20 takeoffs per setting, same place and bird type.
   - Then the within-burst ranking, the ring (`bg`) and the motion tests can be checked by eye on the contact sheets. Include a background at a clearly different distance, and perches with twigs in front.
   - With `af_field.py` that is cheap to process: about 80 files/s, plus sheets.
2. **Motion blur has only synthetic validation.** A field check would be a panning vs static-camera pair at 1/500 on the same bird.
3. **Pre-capture frames cannot be flagged.** No tag was found. If the user notes the press moment, or keeps the shutter half-pressed for a known time, the offset could be read from box behaviour.
4. **Frozen-box false positives:** hovering birds and in-place movement (precision 0.64 on the screen), and panning. A global-shift estimate on the preview would separate panning from a subject moving elsewhere.
5. **The focus-distance lag** is 2.5 stills at 30 fps H+; at H (15 fps) it may be a fixed time instead. It conflicts with the other analyst's JPG = 0 result, which should be re-checked with the same method.
6. **The absolute es scale** could be calibrated per lens / f-number / picture style from real in-focus frames. Then single keepers could get an absolute verdict, which isn't possible today.
7. **Speed:** parsing the maker notes in Python instead of exiftool would give about 30 %. Not needed at 80 files/s.
8. **Contact sheets:** the 1:1 panel is taken at the part of the box with the most gradient. For silhouettes it can still land on nothing useful.

## Files

- **Tool:** `af_field.py`, `field/{meta,tjdec,frame,sharp,burst,report}.py`, `analysis-scripts/fieldlib/validate_screen.py`.
- **Field outputs:** `field/gdrive0924/` (frames.csv, bursts.csv, summary.txt, overview.png, timelines/, sheets/, tiles/, cache.json).
- **Validation:** `field/validation/screen_validation.txt`, `blind_1.jpg`, `blind_2.jpg`, `bg_sheet.jpg`.
- **Development and benchmark scripts:** `analysis-scripts/field/`. Some hard-code this session's scratchpad paths. The blind runs of the screen batches are in the scratchpad `val/` folder and can be regenerated with `run_val2.sh`, about 7 min.
- **Raws:** `…/r52/field_gdrive0924/` on the SSD.
