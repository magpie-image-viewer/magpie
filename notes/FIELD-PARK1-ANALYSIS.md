# Field test 1 (park, 2026-09-24): analysis, phase A

**Scope.** Phase A covers four things:
- the inventory;
- the exploratory hypothesis H2 (lens hunting with the box on the eye, A/D +2 vs 0);
- the blinded rating material for the primary (FIELD-TEST-1.md §1–2);
- the threats to the primary.

The primary itself (TS −2 vs TS +2, blind head-sharpness ratings) is **not** computed here and nothing has been unblinded. That is phase B, after the ratings exist.

Plan: `FIELD-TEST-1.md`, which is binding. Deviations from it are listed in §2.6.

## 0. Summary

**Phase B (the TS primary, unblinded) is in §8:** +2.6 points [−25, +28], p 0.86, on 18 vs 8 takeoffs (7 vs 3 runs); MDE ≈ 39 points; a low-power null.

**Data and exclusions**
- **7,389 CR3s** in one session, 13:51–16:00 (EXIF local time, +02:00). They form 294 bursts, taking a > 1 s capture gap as the burst boundary.
- **Whole-area tracking (WAT) off:** 730 frames (25 bursts, all fully off; 24 of them TS −2 / A/D +2).
  - These are **excluded everywhere**, on the user's instruction given before any result was seen.
- **Candidates after the exclusion:** 238 bursts with ≥ 10 frames (6,477 frames).

**Settings come in runs, not alternation**
- There are 19 runs of consecutive same-setting bursts, each 2–29 bursts long.
- Candidate bursts per setting:

  | Setting | Bursts | Runs |
  |---|---|---|
  | TS −2 / A/D +2 | 103 | 8 |
  | TS +2 / A/D +2 | 82 | 6 |
  | TS 0 / A/D +2 | 27 | 3 |
  | TS −2 / A/D 0 | 24 | 1 (15:20–15:26) |
  | TS +2 / A/D 0 | 2 | 1 |

- **Every run is a different scene**, so setting is confounded with scene, bird and distance.

**Other features of the data**
- **Burst length:** 114 of 238 bursts have 18–22 frames. This is consistent with a ~0.5 s pre-capture buffer plus a short full press. The buffer length is Canon's figure and was not verified in the files, because no tag marks pre-capture.
- **Distance:** the lens distance is 3–190 m, median 12.6 m for TS −2 and 15.2 m for TS +2.
  - About 36 candidate bursts are at 40–70 m, where the bird is probably too small to judge.

**H2 (exploratory): the lens back-and-forth is real, but no A/D effect shows**
- **The hunting is real lens motion, not a tag quirk.**
  - The sharpness in the AF box follows the lens tag. The fit is best at the integer lag of 2 stills: R² 0.57 against a shuffle null of 0.22, p < 0.001. Lag 2 beats lag 0 by +0.20 [+0.08, +0.33].
  - The contact sheets show heads going sharp and soft as the lens swings, with the eye box sitting still.
- **How common it is:** with a still head box, the lens reverses by ≥ 0.5 DOF about 0.5–0.9 times per second. The median swing is 0.73 DOF, or 173 mm.
- **A/D +2 does not show more hunting than A/D 0.**
  - Head box, TS −2: A/D 0 has 0.93 reversals/s and A/D +2 has 0.51/s. The difference is +0.41 [−0.58, +1.66]/s (permutation p 0.37), which is the opposite direction to the hunch. It stays null in every time-neighbour and distance-matched variant.
  - But A/D 0 is a single 6-minute block (a woodpecker on pines), so no run-level test is possible. The minimum detectable effect is ≈ 1.1–1.7 reversals/s, which is only a 2–3× increase.
  - **This is not evidence of no effect. It is confounded and underpowered.**
- **TS −2 vs +2 at A/D +2: no difference** in the reversal rate.
  - Head box: +0.12 [−0.48, +0.63]/s. Any box: +0.00 [−0.43, +0.44]/s. Exact run-level permutation p 0.72 / 0.99.

**H3 (exploratory, phase A2, §7): dark birds do not hunt more; the wide swings are pulls onto clutter**
- Measured in DOF units, dark birds (crows, dark pigeons) show fewer lens reversals than light ones, not more. They were also 2–5× farther away, and distance accounts for the difference.
- In the 36 bursts with a lens range ≥ 2 DOF:
  - 18 are the bird moving;
  - 14 are the lens jumping to grass, twigs, a bench or gravel at another distance while the box stays on the bird;
  - 3 are small overshoots, and 1 is unclear;
  - 0 are search sweeps.
- The jay: the worst burst (WAT off) is a steady lock on a foreground branch. The jay also had one real sweep onto a bench in front (WAT on).
- The A/B the data point to: clutter at another distance, not plumage (§7.8).

**Blind material: ready**
- Location: `…/scratchpad/park_blind/`, holding 259 sequence sheets, 517 per-frame sheets, `manifest.csv` and `RATING-INSTRUCTIONS.md`.
- The key is in `…/scratchpad/park/blind_key*.csv`.
- **Workload:** about 550–650 images for one rater, plus an optional stage 2 of 1:1 re-crops where the head was visible only in the wide panel.

## 1. Data and processing

**Raws:** `$MAGPIE_RAWS/park1/{100EOSR5,101EOSR5}/`, 3,528 + 3,861 CR3s. They were only read.

**Commands**

The field tool was run from `<repo>`:

```
python3 af_field.py $MAGPIE_RAWS/park1 --out field/park1 -j 16 --fd-lag-cr3 2 > field/park1/run.log 2>&1
```

- It decoded 7,389 files in 109 s (67.7 files/s) with 0 errors. Output: `field/park1/` (698 MB with tiles, sheets and timelines).
- **Lag choice: integer lag 2 for the lens tag.**
  - H2 is about frame-to-frame reversals, and the default interpolated lag of 2.5 averages neighbouring stills and cancels period-2 swings (AF-WOBBLE-VALIDATION §8).
  - The field data support lag 2 on this lens too (§3.2).
  - Consequence: the columns `fd_img`, `dof_mm` and `fd_rev` in `field/park1/frames.csv` use lag 2, not the validated 2.5. The trend columns barely change: r at lag 2 is 0.987–0.989 against 0.992–0.994 at lag 2.5 on the screen.
  - My own analysis does not use `fd_img`. It shifts the raw `fd_mm` by 2 stills inside gap-free segments.

**Scripts:** in the scratchpad `<scratch>/park/an/`, copied to `analysis-scripts/park1/`, with outputs in `analysis-scripts/park1/phaseA/`.
- All of them hard-code the scratchpad paths. Run them from `park/an/`:

```
python3 inv_exif.py > inv_exif.txt          # EXIF inventory from the caller's exif_all.pkl
python3 inv.py > inv.txt                    # burst / run inventory from field/park1/frames.csv
python3 scene_mosaic.py                     # analyst-only scene overview (shows settings; not for the rater)
python3 h2_metrics.py; python3 h2_metrics.py any
python3 h2_visible.py > h2_visible.txt
python3 h2_compare.py > h2_compare.txt; python3 h2_compare.py any > h2_compare_any.txt
python3 h2_extra.py > h2_extra.txt
python3 h2_examples.py 126 0 204 17
python3 blind.py -j 14                      # blind material + key (refuses to run twice)
python3 blind_stage2.py                     # optional stage 2, after ratings exist
```

**Bursts**
- A burst is a run of frames with a capture-time gap ≤ 1 s, as in the caller's inventory. `B` is its index in time order (`load.py`).
- It crosses the 100EOSR5 → 101EOSR5 folder change: R52_9998/9999 → R52_0001 is one burst.
- af_field.py's own bursts are different, 339 of them. It splits at gaps > 0.3 s, at the folder change and at any change of the setting key. Its `burst` ids in `field/park1/` therefore differ from `B`.
- Inside a burst, **segments** are split at gaps > 70 ms. 53 of the 238 candidates have ≥ 1 such gap, usually 0.1–1 s: a release and re-press.
- The lag-2 shift never crosses a segment boundary.

**Tool issues found.** None blocked the work, and none of af_field.py or field/*.py was edited.
1. Nine frames have a degenerate AF box `0,0,0,0`, which af_field calls a "head" box because it is square. My scripts treat these frames as having no box.
2. af_field splits bursts at a folder change (see above).
3. **`es_rel` is not a head-sharpness score in the field.**
   - In B17 the whole burst is soft, and `es_rel` is still 0.9 on mush. The burst is flagged `REF-LOW`.
   - In B126 and B0 the box holds a sharp background or twig while the head is soft, so `es_rel` is ≥ 1 there.
   - It is useful within a burst to follow lens moves (§3.2), not as a per-frame verdict. Phase B's ratings will quantify this.

## 2. Inventory

### 2.1 Frames: setting × lens × AF area × WAT (all 7,389)

From EXIF via the caller's exiftool dump (`inv_exif.txt`).

| TS / A/D | Lens | AF area | WAT on | WAT off |
|---|---|---|---|---|
| −2 / +2 | bare | Flexible Zone 1 | 1,333 | 144 |
| −2 / +2 | bare | Spot | 1,059 | 222 |
| −2 / +2 | 1.4× | Flexible Zone 1 | 193 | 232 |
| −2 / +2 | 1.4× | Spot | 237 | 110 |
| +2 / +2 | bare | Flexible Zone 1 | 680 | 0 |
| +2 / +2 | bare | Spot | 1,147 | 0 |
| +2 / +2 | 1.4× | Spot | 652 | 0 |
| 0 / +2 | bare | Flexible Zone 1 | 309 | 22 |
| 0 / +2 | bare | Spot | 423 | 0 |
| −2 / 0 | bare | Flexible Zone 1 | 394 | 0 |
| −2 / 0 | bare | Spot | 186 | 0 |
| +2 / 0 | bare | Spot | 46 | 0 |

**Common to every frame:** Case Manual, Animals, eye detection Auto, electronic shutter, H+ (30 fps), Fine Detail (sharpening 4), AI Servo first/second image Equal Priority, IS on.

**Lens:** RF100-500 (5,965 frames) and RF100-500 + RF1.4× (1,424). EXIF FocalLength includes the extender (700 mm) and so does FNumber (f/10).

**Exposure:** mostly 1/1600 s, f/5–10, ISO 100–12,800.

**WAT-off bursts** (excluded; `inv_exif` / `analysis-scripts/park1/phaseA/inv_exif.txt`):
- 14:22–14:24: 6 bursts, 1.4×;
- 14:31: 2;
- 15:14: 2;
- 15:36–15:38: 5;
- 15:42: 1 (TS 0);
- 15:57: 7;
- 15:59: 2 (1.4×).

No burst is partly WAT-off.

### 2.2 Candidate bursts (≥ 10 frames, WAT on): 238 bursts, 6,477 frames

From `inv.txt`. The per-burst table is in `phaseA/bursts_ge10.csv`, with first/last file, setting, lens, area, focal length, f-number, ISO, lens distance, DOF, head-box size and head share. Values are median [IQR] over bursts.

| TS / A/D | Bursts | Runs | Frames | Frames/burst | Lens distance (m) | DOF (mm, c = 0.03) | Head box (px at 8,192 wide) | Head-box share of tracked frames | 1.4× bursts |
|---|---|---|---|---|---|---|---|---|---|
| −2 / +2 | 103 | 8 | 2,718 | 22 | 12.6 [8.7–24.7] | 220 [138–1,045] | 206 [192–304] | 0.5 [0.2–0.9] | 11 |
| +2 / +2 | 82 | 6 | 2,456 | 21 | 15.2 [11.0–20.2] | 300 [182–708] | 192 [192–268] | 0.7 [0.2–1.0] | 21 |
| 0 / +2 | 27 | 3 | 732 | 22 | 7.7 [7.4–9.2] | 104 [94–146] | 294 [236–573] | 0.3 [0.1–0.4] | 0 |
| −2 / 0 | 24 | 1 | 525 | 19 | 12.7 [12.3–18.0] | 280 [263–555] | 233 [192–413] | 0.8 [0.4–1.0] | 0 |
| +2 / 0 | 2 | 1 | 46 | 23 | 39.9 | 2,732 | 192 | 0.5 | 0 |

- **Subject size:** Canon's eye/head box is 192 px (2.3 % of the width) in 51 % of head-box frames.
  - Larger square boxes (up to ~900 px) appear on close birds: tits at 7–9 m, the woodpecker.
  - Body boxes have a median of 810 px.
- **Distance × setting**, bursts per band (m):

  | TS / A/D | < 8 | 8–12 | 12–16 | 16–25 | 25–40 | > 40 |
  |---|---|---|---|---|---|---|
  | −2 / +2 | 14 | 35 | 16 | 13 | 5 | 20 |
  | +2 / +2 | 13 | 12 | 25 | 20 | 0 | 12 |
  | 0 / +2 | 14 | 9 | 0 | 0 | 0 | 4 |
  | −2 / 0 | 0 | 4 | 13 | 6 | 1 | 0 |

### 2.3 Run structure over time (bursts ≥ 10 frames, WAT on)

A run is a maximal sequence of consecutive candidate bursts with the same TS/A/D. The scene column comes from the analyst-only mosaic (`phaseA/scene_mosaic_{1,2}.jpg`, labelled with the settings; never shown to the rater).

| Run | Setting | Time | Bursts | Lens | Area | Median distance (m) | Median DOF (mm) | Head share | Scene (analyst's view) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | TS −2 / A/D +2 | 13:51–14:02 | 23 | bare 500 | FZ1 | 14.4 | 352 | 0.84 | robin in foliage, hooded crows on grass, a wagtail on grass |
| 2 | TS +2 / A/D +2 | 14:03–14:06 | 20 | bare 500 | FZ1 | 8.6 | 127 | 1.00 | wagtail on grass / soil |
| 3 | TS −2 / A/D +2 | 14:07–14:12 | 11 | bare 500 | FZ1/Spot | 13.0 | 286 | 0.75 | wagtail on soil, bird in a tree |
| 4 | TS +2 / A/D +2 | 14:13–14:20 | 29 | **1.4× 700** / bare | Spot | 15.4 | 292 | 0.52 | grass, then small birds in a chestnut tree |
| 5 | TS −2 / A/D +2 | 14:21–14:43 | 15 | bare (1.4× in the excluded WAT-off part) | FZ1/Spot | 6.8 | 98 | 0.50 | small birds in branches and foliage |
| 6 | TS +2 / A/D +2 | 14:47–14:54 | 10 | bare | FZ1/Spot | 18.8 | 692 | 0.89 | hooded crows and dark feral pigeons on a gravel path, a pigeon at a bench (corrected in phase A2 from "jackdaw"; §7.1) |
| 7 | TS −2 / A/D +2 | 14:55–14:58 | 6 | bare | FZ1 | 9.7 | 161 | 0.45 | crow, sparrows in a bush |
| 8 | TS 0 / A/D +2 | 14:58–15:00 | 12 | bare | FZ1/Spot | 7.4 | 93 | 0.31 | tits in a dense bush |
| 9 | TS +2 / A/D +2 | 15:00–15:01 | 6 | bare | Spot | 7.7 | 99 | 0.23 | tits in a dense bush |
| 10 | TS 0 / A/D +2 | 15:02–15:05 | 11 | bare | Spot | 8.6 | 126 | 0.26 | tits in a dense bush |
| 11 | TS −2 / A/D +2 | 15:06–15:15 | 28 | bare | FZ1/Spot | 9.2 | 143 | 0.36 | tits and sparrows in a dense bush, a bird on a path |
| 12 | **TS −2 / A/D 0** | 15:20–15:26 | 24 | bare 400–500 | FZ1/Spot | 12.7 | 280 | 0.76 | great spotted woodpecker on a pine / branch, small bird in pines |
| 13 | TS +2 / A/D +2 | 15:31–15:35 | 5 | bare | FZ1 | 20.6 | 724 | 0.95 | bird at a bench |
| 14 | TS −2 / A/D +2 | 15:35–15:39 | 4 | bare | FZ1 | 65.9 | 7,548 | 0.31 | birds against the sky, far |
| 15 | TS 0 / A/D +2 | 15:46–15:47 | 4 | bare | FZ1 | 50.4 | 4,321 | 0.26 | crows on a lawn, far |
| 16 | TS −2 / A/D +2 | 15:47–15:52 | 12 | bare | FZ1/Spot | 56.7 | 5,414 | 0.40 | crows on a lawn, far |
| 17 | TS +2 / A/D 0 | 15:52 | 2 | bare | Spot | 39.9 | 2,732 | 0.45 | crows on a lawn |
| 18 | TS +2 / A/D +2 | 15:54–15:56 | 12 | bare | Spot | 64.2 | 7,011 | 0.00 | lawn and trees, far |
| 19 | TS −2 / A/D +2 | 15:59–16:00 | 4 | 1.4× 700 | Spot | 49.4 | 2,986 | 0.48 | lawn, far |

- **TS −2 and TS +2 do alternate in runs** through the whole session, with 8 and 6 runs. Every run is a different scene and species mix.
- **Distance and DOF differ by 5–70× between runs**, far more than between settings.
- **The A/D 0 block (run 12) has no scene match:** it is the only woodpecker / pine run.
  - Its time neighbours are run 11 (dense bush, 9 m) and runs 14 and 16 (far birds, 57–66 m).

### 2.4 Burst length and pre-capture

**Length distribution of the 238 candidates:**

| Frames | 10–14 | 15–18 | 19–22 | 23–25 | 26–30 | 31–40 | 41–60 | 61–100 | > 100 |
|---|---|---|---|---|---|---|---|---|---|
| Bursts | 15 | 13 | **114** | 27 | 23 | 18 | 16 | 6 | 6 |

- The median is 21–22 frames at TS ±2 / A/D +2 and TS 0 (19 in the A/D 0 run); 46–59 % of bursts are 18–23 frames.
- **Most likely explanation, a lead:** pre-capture holds about 0.5 s (≈ 15 frames at 30 fps; Canon's specification, not verified here), and the user pressed fully at or after takeoff and released 4–6 frames later.
- **Evidence** (`inv.py` session, frame-index profile of the 18–23-frame bursts):
  - there is no timing marker; the frame interval is 30/40 ms throughout;
  - box motion peaks at frames 7–13;
  - "lost" (multi-point) frames rise from ≤ 6 % (frames 0–10) to 11–17 % (frames 12–19).

  That fits takeoffs inside the pre-capture part, around frames 6–14, which the rater's t0 values will confirm or refute.
- **Consequence for the primary:** if t0 ≈ 8–12 in a 20-frame burst, only 8–12 frames exist after t0. The rated window t0…t0+14 is truncated; the ≥ 5 judgeable frames rule still applies.

### 2.5 Time order, session, distance

- **One visit, one day.** The plan's "stratify by visit/day" is therefore a single stratum.
- **Time blocks** used for stratification here, and proposed for phase B:

  | Block | Runs | Time |
  |---|---|---|
  | 1 | 1–4 | 13:51–14:20 |
  | 2 | 5–10 | 14:21–15:05 |
  | 3 | 11–14 | 15:06–15:39 |
  | 4 | 15–19 | 15:46–16:00 |

- Each block holds both TS −2 and TS +2 runs.

### 2.6 Deviations from FIELD-TEST-1.md

| Plan | What happened | Handling |
|---|---|---|
| Flip C1 ↔ C2 after every takeoff | Runs of 2–29 bursts; also TS 0 / A/D +2 (27 bursts), TS −2 / A/D 0 (24), TS +2 / A/D 0 (2) | Exploratory series only. The primary uses TS ±2 / A/D +2, unpaired, stratified by time block, as a sensitivity. The effective sample is closer to 14 runs than to 185 bursts |
| "Everything else identical" (lens, aperture, ISO…) | 1.4× on 21 TS +2 and 11 TS −2 candidate bursts; focal length 200–700 mm; f/5–10; ISO 100–12,800; AF area Spot / FZ1 varies by run | Stratify / adjust for extender and distance in phase B. The AF area is not a confound with WAT on (user ruling) |
| WAT on | Off in 730 frames / 25 bursts | Excluded entirely (user instruction 2026-09-24, before results) |
| Two visits allowed | One visit | Exclude the first 2 takeoffs of the session (both in run 1, TS −2) |
| 40+ takeoffs per setting | 103 / 82 candidate bursts at TS −2 / +2; takeoffs unknown until rated | Phase B |
| H2 | Came from watching the same bursts; settings not randomised | Treated as exploratory throughout |

## 3. H2 (exploratory): lens back-and-forth with the box on the head/eye

### 3.1 Definitions

These were fixed in `h2_metrics.py` before any setting contrast was run.

- **Lens trace:**
  - `fd2` = tag 0x4058 two stills later, inside a gap-free segment.
  - DOF = 2·N·c·s²/f² at s = fd2, with c = 0.03 mm and f, N from EXIF (700 mm and f/10 with the 1.4×).
  - This DOF is the conventional one; the pixel-level DOF at 45 MP is about 1/3 of it.
- **Eligible frame:**
  - a single AF box that is square (head/eye) with size > 0;
  - no box jump (centre moved ≤ 1 box size);
  - not frozen;
  - fd2 defined.
- **Sensitivity variant `any`:** head or body box, otherwise the same rules.
- **Step state:**
  - **P** ("perched-looking"): the box centre moved ≤ 0.35 box sizes and the box size ratio is 0.8–1.25;
  - **M:** any other eligible step.
- **Reversal:** a turning point of fd2 inside a run of consecutive eligible frames.
  - The swings on both sides must be ≥ 0.5 DOF, and moves < 0.25 DOF are ignored. This is af_field's rule; a 1.0 DOF version is a sensitivity.
  - A reversal counts as P if both adjacent steps are P.
- **Other measures:**
  - zig-zag: two consecutive opposite steps, both ≥ 0.25 (or 0.5) DOF;
  - travel: Σ|Δfd2| / DOF per second of P.
- **Unit and rate:** the unit is the burst. Bursts enter if they have ≥ 0.2 s of P steps: 106 bursts (head) or 203 (any). Rates are pooled: Σ events / Σ P-time.
- **Statistics:**
  - bootstrap over bursts, and over runs where the group has ≥ 2 runs;
  - permutation of the setting label over bursts inside strata (distance band, and time block × band for TS);
  - exact run-level permutation for TS −2 vs +2;
  - MDE = 2.8 × bootstrap SE.

**Exposure:** of 6,477 candidate frames, 2,390 are eligible (head). There are 1,585 P steps (52.8 s) and 348 M steps (11.6 s). The `any` variant has 4,940 eligible frames, with 3,708 P and 733 M steps.

### 3.2 Is the back-and-forth real and visible?

`h2_visible.py` → `h2_visible.txt`.

**V1: the box sharpness follows the lens, best at lag 2.**
- Data: 16 still-head-box stretches (14 bursts, 186 frames) with ≥ 6 frames and a lens range ≥ 1 DOF.
- Per stretch I fitted es_rel ~ quadratic(fd at lag L); the table gives the mean R².

  | Lag L | 0 | 1 | **2** | 3 | 4 | 5 |
  |---|---|---|---|---|---|---|
  | Mean R² | 0.39 | 0.32 | **0.57** | 0.48 | 0.35 | 0.46 |

- Shuffle null: 0.22 (95th percentile 0.29, 99.9th 0.37), p < 0.0005.
- Lag 2 − lag 0 = +0.20 [+0.08, +0.33]; lag 2 − lag 1 = +0.25 [+0.10, +0.38]; lag 2 − lag 3 = +0.10 [−0.04, +0.23].
- **So the 2–2.5-still lag measured on the screen also holds for the RF100-500 at 30 fps, and integer lag 2 is appropriate.**

**V3: the size of the image change scales with the lens step.** Median |Δes_rel| per P step, by the lens step |Δfd2|/DOF:

| Lens step (DOF) | < 0.05 | 0.05–0.1 | 0.1–0.25 | 0.25–0.5 | 0.5–1 | > 1 |
|---|---|---|---|---|---|---|
| Median \|Δes_rel\| | 0.026 | 0.043 | 0.057 | 0.108 | 0.126 | 0.149 |
| Steps | 648 | 239 | 451 | 159 | 62 | 23 |

**V2: the direction of single zig-zags can't be read from es.**
- At lens zig-zags ≥ 0.25 DOF (34 triplets), es_rel reverses in 0.68 [0.53, 0.82] of cases, against 0.54 with a steady lens. Noise alone gives 0.67.
- The es step there is 4× larger (0.102 vs 0.026).
- So the size of the image change tracks the lens, but single-frame alternation can't be told apart from noise with es.

**By eye** (§3.8 examples):
- In B126 the head is sharp only in the frames where the swinging lens crosses the bird's distance, and the path behind the bird is sharp while the lens sits behind it.
- In B17 only one frame is sharp as the lens sweeps from 15 m to 10 m through a wagtail at ~13 m.
- The back-and-forth is visible in the images. It is not a metadata quirk.

### 3.3 How often, how large

Sources: `h2_compare.txt`, `h2_compare_any.txt`, `h2_extra.txt`.

**Pooled rates (still box):**

| TS / A/D | Head: bursts | Head: P-time (s) | Head: reversals ≥ 0.5 DOF | Head: /s | Any: bursts | Any: /s | Head: travel (DOF/s) |
|---|---|---|---|---|---|---|---|
| −2 / +2 | 47 | 19.5 | 10 | 0.51 | 84 | 0.69 | 4.8 |
| +2 / +2 | 41 | 20.4 | 13 | 0.64 | 72 | 0.69 | 4.3 |
| −2 / 0 | 14 | 5.4 | 5 | 0.93 | 21 | 0.77 | 3.7 |
| 0 / +2 | 3 | 0.8 | 0 | – | 24 | 0.76 | 2.8 |

- **Reversal size** (head, P, n = 28): median 0.73 DOF = 173 mm, IQR 112–275 mm, maximum 681 mm.
- **Share of bursts with ≥ 1 P reversal:** 13–22 % (head) or 24–33 % (any).
- **"Pull through focus":** a lens range ≥ 2 DOF inside one still-head-box stretch, which is what the user most likely saw in the EVF.

  | TS / A/D | Bursts with a pull | Share |
  |---|---|---|
  | −2 / +2 | 2 / 43 | 5 % |
  | +2 / +2 | 3 / 41 | 7 % |
  | −2 / 0 | 1 / 14 | 7 % |

  - The largest pull is B17: 13.6 DOF (4.7 m).
- **Limit:** the files only hold the last ~0.5 s before the full press, plus the burst. Hunting during longer half-press waits is not recorded.

### 3.4 A/D +2 vs A/D 0, within TS −2

The effect is the A/D 0 rate minus the A/D +2 rate, in reversals per second of still-box time. p is the burst-permutation p-value stratified by distance band.

| Contrast | A/D +2 group | Head: Δ [95 % CI], p | Any: Δ [95 % CI], p |
|---|---|---|---|
| C1a all TS −2 / A/D +2 | 47 / 84 bursts, 8 runs | +0.41 [−0.58, +1.66], 0.37 | +0.09 [−0.58, +0.89], 0.79 |
| C1b time neighbours (runs 11, 14, 16) | 14 / 37 | +0.74 [−0.22, +1.94], 0.10 | +0.21 [−0.46, +1.03], 0.45 |
| C1c just before (run 11) | 8 / 21 | +0.57 [−0.72, +1.83], 0.60 | −0.05 [−0.85, +0.90], 0.93 |
| C1d distance-matched (8.8–18.4 m), bare lens | 17 / 25 | +0.47 [−0.64, +1.75], 0.45 | +0.13 [−0.63, +1.02], 0.81 |
| C1e as C1d, eye box ≤ 250 px | 15 / 19 | +0.07 [−0.95, +0.89], 0.87 | −0.17 [−0.81, +0.47], 0.68 |

- **MDE:** 1.6 reversals/s (head) and 1.1 (any), against baselines of 0.5–0.7/s. Only a ≥ 2–3× increase could be seen.
- **Run level:** the A/D 0 run ranks 7th of 8 (head) and 6th of 9 (any) among the TS −2 / A/D +2 runs.
  - The A/D +2 run rates spread from 0 to 2.1/s, so the run-to-run spread covers the whole A/D difference.
  - With one A/D 0 run no run-level p-value can be made. The best possible two-sided value would be ≈ 0.2.
- **Secondary metrics:**
  - Large reversals (≥ 1 DOF): 2–3 at A/D 0 against 0–2 at A/D +2, permutation p 0.001–0.03. This is the *opposite* direction to H2.
  - Zig-zags ≥ 0.5 DOF: 0 at A/D 0 against 5–11 at A/D +2. This is H2's direction.
  - Travel: −1.1 to +0.7 DOF/s, all CIs span 0.
  - The metrics disagree in sign, and about 100 tests were run in total (2 variants × 8 contrasts × 6 metrics, plus run-level tests). None survives a Bonferroni correction (0.0005).
- **Verdict on H2: not supported.**
  - The data show no more hunting at A/D +2 than at A/D 0, but they can't exclude an effect smaller than about a doubling.
  - The contrast is fully confounded with one 6-minute block: a woodpecker on pines, 9–18 m, larger square boxes. Matching by distance or time does not remove that confound.
  - Status: lead, no finding.

### 3.5 TS at A/D +2

| Contrast (B − A) | Head: Δ [CI bursts] [CI runs], p | Any: Δ [CI bursts] [CI runs], p |
|---|---|---|
| C2a TS +2 − TS −2, all; strata = block × band | +0.12 [−0.48, +0.63] [−0.58, +0.62], 0.70; exact run permutation 0.72 | +0.00 [−0.43, +0.44] [−0.61, +0.57], 0.98; exact run permutation 0.99 |
| C2b same, 6–25 m only | +0.00 [−0.76, +0.60], 0.99 | +0.13 [−0.44, +0.67], 0.64 |
| C2c TS 0 − TS −2 | 3 bursts only (n/a) | +0.07 [−0.47, +0.68], 0.81 |

- **Zig-zags ≥ 0.25 DOF** are more frequent at TS −2: 0.92 vs 0.34/s (head), −0.58 [−1.33, +0.09], p 0.08. In the `any` variant it is −0.47 [−0.97, +0.02], p 0.13.
  - This is a weak lead at best, it is not significant, and the direction is the reverse of "higher TS is jumpier".
- **MDE:** 0.6–0.8 reversals/s.
- **Verdict: no TS effect** on still-box hunting, within a factor of about 2.

### 3.6 Moving-box stretches (M)

The data are too thin to compare. Head box: 4.4–4.5 s per TS setting. Any box: 8–10 s.

| TS / A/D | Head: reversals /s [CI] | Any: reversals /s |
|---|---|---|
| −2 / +2 | 1.12 [0.22, 2.16] | 1.24 |
| +2 / +2 | 0.45 [0, 1.01] | 1.08 |
| −2 / 0 | 3.3 (0.6 s) | 2.6 (1.2 s) |

- In flight, reversals can come from the subject's real depth changes, so M is not a clean hunting measure.

### 3.7 How confounded is H2?

- **Setting = run = scene.** Species, perch type, clutter, light (ISO 100–12,800) and distance (DOF 0.1–7.5 m) all change with the run.
- DOF units remove the distance scaling of the threshold, but they don't make scenes comparable.
- The A/D contrast rests on a single run. The TS contrast has 8 against 6 runs, and its run-level test agrees with the burst-level one.
- H2 was formed after watching these very bursts.

### 3.8 Examples

Files are in `analysis-scripts/park1/phaseA/examples/`: `ex_B<B>.png` is the timeline (lens at lag 2 with a ±DOF/2 band, box kind, P frames shaded, reversals marked, es_rel), and `ex_B<B>_strip.jpg` shows the per-frame context and 1:1 tiles. The af_field sheets and timelines are in `field/park1/sheets|timelines/burst_NNNN.png`, under af_field's burst number.

| B (af_field burst) | Files | Setting | What happens |
|---|---|---|---|
| 126 (#143) | 100EOSR5/R52_9577–9596 | TS +2 / A/D +2 | Dark feral pigeon on a gravel path at ~13 m (first labelled "jackdaw"; corrected in §7.1), eye box still throughout. The lens sits behind the bird (14.5–14.8 m, path sharp, head soft) and zig-zags there. It then swings to 11.8 m (head soft), back through 13 m (R52_9585 sharp) and on to 15.4 m. es_rel says "sharp" in the back-focused frames because the box holds the sharp path |
| 0 (#1) | 100EOSR5/R52_6464–6484 | TS −2 / A/D +2 | Robin in foliage at ~14 m. The lens zig-zags 13.0/12.8/13.3/13.2 m (≈ 1–2 DOF), then settles at 14.4 m. Frames 0–5 are soft and 6+ sharp by eye |
| 204 (#232) | 101EOSR5/R52_1330–1350 | TS −2 / A/D 0 | Woodpecker at 9.4 m with a large square box. The lens swings 9.31 → 9.59 → 9.27 → 9.39 m (up to 1.7 DOF). The head is soft in R52_1334–1336 (lens 9.43 → 9.59 m) and sharp in R52_1337–1340 (9.52 → 9.36 m). R52_1334 and R52_1338 have the same lens distance but differ, so part of that blur is head motion |
| 17 (#21) | 100EOSR5/R52_6823–6841 | TS −2 / A/D +2 | Small bird in grass at ~13 m, eye box on the head. The lens pulls monotonically from 15.2 m to 10.0 m (13.6 DOF). Only R52_6832 (lens at 13.15 m) is sharp. This is a "pull through focus", with grass in front |

## 4. Blinded rating material for the primary

**Folder:** `<scratch>/park_blind/`, 778 files, 346 MB:

| Item | Count | Content |
|---|---|---|
| `seq/<ID>_seq<k>.jpg` | 259 | Sequence view: ≤ 48 frames per sheet (6 × 8, 1,560 px wide) |
| `frames/<ID>_f<a>-<b>.jpg` | 517 | Per-frame view: 18 frames per sheet (6 × 3, 1,560 × ≤ 1,594 px) |
| `manifest.csv` | 1 | order, ID, frames, sheet names, gap frames |
| `RATING-INSTRUCTIONS.md` | 1 | Rater instructions |

The tmpfs `/tmp` had 4.5 GB free after writing.

**Sequence view**
- A fixed region around the perch: 8 × the median early box size, 1,536–8,192 px wide, reduced ~6×.
- Red = subject AF box; orange = in-focus points when the camera shows no subject box.
- Frame numbers are 0-based within the burst. `gap` marks a capture gap > 70 ms.

**Per-frame view**
- **Top:** 256 × 256 px of 1:1 pixels, centred on the AF box. For a body box, the centre is the head position predicted from the nearest head-box frame.
- **Bottom:** a wider area, max(768, 1.3 × box) px square, centred on the AF box and shown at its printed scale (1/3 to about 1/7). It lets the rater find the head when the box lags or leaves the bird.

**Blinding**
- The IDs are 4 random letters, generated from `secrets` and stored only in the key. No file name, time, setting, lens, ISO or focal length is printed.
- The images are written by PIL from decoded pixels. exiftool finds only File / JFIF / Composite groups: no EXIF, no maker notes.
- **Order:** the 185 primary bursts (TS ±2 / A/D +2) come first, randomly and proportionally interleaved; any prefix is within 1.5 bursts of the 103 : 82 ratio. The 53 exploratory bursts follow in random order. The rater is not told this, and scene continuity is broken by the random order.
- **Key mapping check:** for 6 random (ID, frame) pairs, the sheet's 1:1 panel matches a fresh crop of the keyed raw with r = 0.994–1.000.

**Key** (outside the folder):

| File | Content | sha256 |
|---|---|---|
| `…/scratchpad/park/blind_key.csv` | order, ID, B, files, settings, lens, distance…, seed | `7171b49b…` |
| `…/scratchpad/park/blind_key_frames.csv` | ID, frame → dir/file, setting | `b0ac8add…` |

- `manifest.csv` has sha256 `509b1ca5…`.
- `blind.py` refuses to run again once the key exists, because a re-run would mint new IDs.
- **The key lives only in the session scratchpad.** If it is lost, the IDs can be recovered by pixel-matching panels to raws (the method above). Back it up after rating, not into the repo before rating.
- **Leak path:** the repo's `field/park1/*.csv` and `analysis-scripts/park1/phaseA/*.csv` hold setting and frame count per burst. A rater who reads them could match bursts by frame count and gap pattern. **Give the rater access to `park_blind/` only.**

**Rater task** (`RATING-INSTRUCTIONS.md`):
- Per burst:
  - takeoff yes/no/unclear, and fly or hop;
  - t0 (first frame visibly off the perch);
  - `af_on_bird_pre` at t0−1;
  - `bird_judgeable`;
  - `scene` (ground / foliage / branch / open / other);
  - `clutter` (clear / some / dense).
- Per frame, for t0−2 … t0+14:
  - sharp / soft / cant_judge, plus a reason (`out_of_frame`, `cut_off`, `hidden`, `too_small`, `not_in_view`, `motion`, `other`);
  - `source` (1to1 / wide / seq);
  - `head_zone` (3 × 3 cell of the wide panel when the head isn't at 1:1);
  - `box_on_bird`.
- Output: `ratings_bursts.csv`, `ratings_frames.csv`, and a repeatability re-rating of orders 1–10 (`repeat_*.csv`).

**Optional stage 2**
- `blind_stage2.py` makes 512 × 512 1:1 crops at the marked head zones (9 per sheet) into `park_blind/stage2/`, for re-rating into `ratings_stage2.csv`.
- It was tested on a fake ratings file outside the folder.
- It is needed because in flight the AF box often lags the bird. In the blue tit bursts the head is only in the wide panel for many post-t0 frames.

**Workload**
- **Stage 1:** 259 sequence sheets, plus usually 2 per-frame sheets per takeoff, plus about 25 for the repeat. That is ≈ 550–650 images if 60–80 % of the bursts contain a takeoff.
- **Stage 2:** about 1 sheet per takeoff, if used.
- **Sampling if that is too much** (pre-declared): rate in manifest order and stop at a burst boundary. Because the primary bursts come first and are proportionally interleaved, any prefix is a random, balanced sample.
  - Example: the first 120 bursts ≈ 120 sequence sheets + ~200 per-frame sheets ≈ 320 images, giving ~45–50 takeoffs per arm if about 80 % of bursts hold a takeoff.

**Operational details fixed now for phase B**, before any rating. They fill gaps the plan leaves open:
- **Takeoffs:** only the first takeoff per burst. Fly and hop both count; fly-only is a sensitivity.
- **Primary window:** t0 … t0+14. t0−2 and t0−1 are rated as a within-burst reference and for tool validation only.
- **Exclusions:**
  - `af_on_bird_pre` = no;
  - the first 2 takeoffs of the session in time order;
  - takeoffs with < 5 judgeable frames;
  - `cant_judge` frames dropped from the share.
- **Test:** unpaired permutation over takeoffs (single visit), with time block (§2.5) as the sensitivity stratum.
- **Further sensitivities:**
  - 1:1-only ratings (`source` = 1to1, or stage 2);
  - adjustment for distance band, extender and scene/clutter;
  - a run-level (cluster) analysis;
  - with stage 2, the stage-2 1:1 rating replaces the stage-1 wide-panel rating for that frame.

### 4.1 Stage 1 done, stage 2 built; pre-declaration

**Fixed 2026-09-24, after stage 1 and before any stage-2 rating.** Nothing is unblinded. The balancing below used the setting key, but no outcome by setting has been computed.

**Stage 1 (4 raters)**
- Ranges: R1 orders 1–62, R2 63–124, R3 125–185, R4 186–238. All four rated orders 1–8 for calibration (`overlap_*`), and R1 repeated orders 1–5.
- 101 takeoff = yes and 2 unclear with a t0. 87 of the bursts with a t0 have `af_on_bird_pre` = yes.
- **Calibration agreement** (`stage1_agree.py` → `park/stage1_agree.txt`). Orders 1–8 hold only 3 takeoffs:
  - takeoff calls and `af_on_bird_pre` identical across raters;
  - t0 identical in 2 bursts and within 1 frame in the third;
  - `box_on_bird` in t0…t0+14: 25 frames rated by all four, agreement 0.96–1.00, Fleiss κ 0.96. The per-burst share of box-on-bird frames differs between raters by at most 0.17;
  - R1's repeat: identical takeoff, t0 and `af_on_bird_pre` calls, and 27/27 identical frame ratings.
- **Stage-1 sharp/soft calls aren't comparable across raters.**
  - R1 and R2 judged heads in the wide panel at 1/3–1/3.5; R3 and R4 called the same frames `too_small`.
  - Sharp counts: R1 77, R2 134, R3 8, R4 27. This is the coordinator's summary.
- **Head locatability.** In t0…t0+14 of the 87 bursts, the head was locatable (a head_zone given, or source 1to1) in 483 of 1,193 frames.
  - The rest: `not_in_view` 594, `out_of_frame` 59, `too_small` 37, `hidden` 13, `cut_off` 5.
  - After takeoff the box usually stays on the perch, so the bird leaves both panels.
  - **Only 38 of the 87 bursts have ≥ 5 locatable frames.** This is threat 9 in §5.

**Stage 2 material** (`stage2.py` → `park_blind/stage2/`)
- **Scope:** the 87 bursts with a t0 and `af_on_bird_pre` = yes.
  - The primary excludes the others anyway. Scoping them out keeps each rater at ≤ ~220 images.
  - Frames t0−2…t0+14 are included where any stage-1 rater gave a head_zone or source 1to1: 635 frames.
- **One REF per burst** (87): the best pre-takeoff frame among t0−8…t0−1.
  - It is the stage-1 main rater's latest 1:1 "sharp" frame there, otherwise the frame with the highest af_field `es_rel`.
  - It is cropped 768 px around the head.
- **Crops:** true 1:1, 768–1,400 px (median 923). Each covers the marked cell(s) of the stage-1 wide panel grown by one cell each side, because a test showed the raters' cell calls are often off by one.
  - The wide-panel geometry was recomputed and checked against the sheets (r = 0.97).
  - No AF box is drawn, and exiftool finds no EXIF or maker notes.
- **Assignment** (`stage2/ASSIGNMENT.csv`):

  | Rater | Bursts | Images |
  |---|---|---|
  | S1 | 29 | 217 |
  | S2 | 28 | 218 |
  | S3 | 28 | 217 |
  | S4 | 20 | 163 |

  - Each list includes a shared 6-burst calibration set (3 TS −2 / A/D +2 and 3 TS +2 / A/D +2; 31 images).
  - The rest is assigned greedily within setting strata. Every rater gets 9 TS −2 / A/D +2 and 5–6 TS +2 / A/D +2 bursts of their own.
  - No burst goes to S_k if R_k handled it in stage 1. S4 is lighter because R4's range (orders 186–238) held all the exploratory-setting bursts.
- **Files:**
  - `stage2/STAGE2-INSTRUCTIONS.md`;
  - `manifest_stage2.csv` (sha256 `0eed8d5c…`);
  - `ASSIGNMENT.csv` (`935c195e…`);
  - the analyst-side key `park/stage2_key.csv` (`07dc777b…`, outside `park_blind/`).

**Pre-declared analysis for phase B.** It supersedes the stage-1 sharp/soft use in §4:
1. **Stage-2 ratings replace stage-1 sharp/soft for the primary.**
   - Stage 1 is used only for takeoff, t0, `af_on_bird_pre`, `bird_judgeable` and takeoff type.
   - Each burst takes the values of its own stage-1 main rater (the ranges above). The calibration set's agreement is reported as above.
2. **Primary.** Everything else stays as declared in §4 and FIELD-TEST-1.md §1–2.
   - Sample: TS −2 / A/D +2 vs TS +2 / A/D +2 bursts with takeoff = yes (unclear only as a sensitivity) and `af_on_bird_pre` = yes. This excludes t0 = 0 ("na"), where the pre-takeoff check is impossible.
   - Drop the session's first 2 takeoffs in time order.
   - Outcome per takeoff: sharp / (sharp + soft) over stage-2-rated frames t0…t0+14. REF, t0−2 and t0−1 are not in the share.
   - A frame not in stage 2 (head not locatable), or `cant_judge`, is dropped.
   - A takeoff needs ≥ 5 judged frames.
   - Test: unpaired two-sided permutation over takeoffs, α 0.05.
3. **Calibration bursts:** each of the four stage-2 raters' per-burst shares is computed, and their mean is used.
4. **Rater effect.** Raters differed strongly in stage 1, so there are two sensitivities:
   - the permutation stratified by stage-2 rater;
   - the outcome centred on each rater's mean share.
   - The assignment is balanced by setting, so rater strictness can't masquerade as a setting effect.
5. **Other sensitivities** (as in §4):
   - ≥ 3 instead of ≥ 5 judged frames;
   - time-block stratum;
   - fly-only;
   - distance / extender / clutter (the rater's `clutter`);
   - run-level cluster analysis.
6. **Secondary objective endpoint.** Share of frames t0…t0+14 with the box on the bird, from the stage-1 main rater's `box_on_bird`: yes = 1, no or none = 0, unclear dropped.
   - Same sample, test and exclusions, with "≥ 5 frames with a box_on_bird call" in place of the judged-frame rule.
   - Its calibration agreement is κ 0.96 on 25 frames (3 bursts), which is thin. The stage-2 calibration bursts don't re-rate it.


**Coordinator decision, recorded before any stage-2 rating (2026-09-24):**
- **No stage 2b "locator" pass.** Frames where the bird isn't locatable (it has left both stage-1 panels, usually because the AF box stayed on the perch) stay out of the primary.
- **So the primary is read as a conditional endpoint:** head sharpness *when the bird was located in the stage-1 panels*.
- **Box tracking has its own endpoint:** whether the AF box stays on the bird at all is covered by the secondary box_on_bird endpoint, over all frames t0…t0+14.
- **Reported alongside:** the locatable-frame counts per setting and per burst, so any selection shows.
- **Why:** settings were shot in runs (effective n ≈ runs), so the extra ~680 images wouldn't remove the main confound. The objective box endpoint already answers the tracking side.

## 5. Threats to the primary

1. **Setting ≡ run ≡ scene.** Only 14 TS ±2 runs exist, each a different habitat and species mix (§2.3).
   - Takeoff type dominates everything (AF-FINDINGS F6), so a between-scene difference can masquerade as a TS effect.
   - Run-level and time-block-stratified analyses are essential. The rater's `scene` and `clutter` fields allow stratification.
2. **Distance and DOF differ between settings:** median 15.2 m and 300 mm at TS +2, against 12.6 m and 220 mm at TS −2. More DOF makes "head sharp" easier. The 1.4× (700 mm f/10) is on 21 TS +2 bursts against 11 TS −2.
3. **Far and small birds:** ~36 candidates at 40–70 m, about 20 TS −2 and 12 TS +2, mostly `too_small`. The ≥ 5 judgeable frames rule will drop them, unevenly across runs.
4. **Truncated windows:** with ~20-frame bursts and takeoffs in the pre-capture part, t0+14 often lies beyond the burst. The share is then computed on 5–12 frames.
5. **Rater resolution:**
   - In flight the head is often only in the wide panel (1/3–1/7), where only misses of ≳ 1 DOF (c = 0.03) are visible.
   - If one setting produces more box lag or body boxes, wide-panel ratings differ between the settings. Check `source` × setting, or use stage 2.
6. **One rater, an agent.** Intra-rater repeatability is measured (repeat of orders 1–10); inter-rater reliability is not.
7. **Power.** Assume 50–80 takeoffs per arm and a per-takeoff SD of the share sharp of 0.25–0.35 (an assumption; the field SD is unknown).
   - Without clustering, the MDE is ≈ 12–18 points. With the run design effect (≈ 1.5–2), it is ≈ 17–25 points.
   - This is in line with the plan's "about 20 points".
8. **Key custody:** the key lives only in the scratchpad (§4).
9. **Head not locatable after takeoff** (added after stage 1, before stage 2).
   - In t0…t0+14, 594 of 1,193 frames are `not_in_view`: the bird had left both panels because the box stayed on the perch. Only 38 of 87 bursts reach ≥ 5 locatable frames.
   - The primary is therefore conditioned on the box following the bird. That selects the takeoffs where AF worked and can mask a TS effect on keeping the bird.
   - **Mitigations:**
     - the secondary box-on-bird endpoint (§4.1 item 6), which uses every frame;
     - report locatable frames per setting;
     - optionally a stage 2b "locator": raters mark the head on a full-frame 1/16 grid view (≈ 6 frames per sheet, ≈ 100 sheets), followed by 1:1 crops (≈ 590). That is about 170 extra images per rater. Not built: it needs the coordinator's go-ahead.

## 6. Files

- **Report:** `<repo>/FIELD-PARK1-ANALYSIS.md`.
- **af_field output:** `<repo>/field/park1/` (`frames.csv`, `bursts.csv`, `summary.txt`, `overview.png`, `timelines/`, `sheets/`, `tiles/`, `cache.json`, `run.log`).
- **Scripts:** `<repo>/analysis-scripts/park1/*.py` (the scratchpad originals are in `park/an/`).
- **Phase A outputs:** `<repo>/analysis-scripts/park1/phaseA/`:
  - `inv_exif.txt`, `inv.txt`, `bursts_ge10.csv`;
  - `h2_*.txt` / `h2_*.csv`;
  - `examples/`;
  - `scene_mosaic_{1,2}.jpg` (analyst-only, shows settings);
  - `fake_ratings.csv` (stage-2 test input).
- **Phase A2 outputs (H3, stage 2):** `<repo>/analysis-scripts/park1/phaseA2/`:
  - `species.csv`, `species_by_run.txt`, `id_1..7.jpg` (the by-eye ID sheets, analyst-only);
  - `h3_metrics*.txt`, `h3_bursts_*.csv`, `h3_lost.txt`;
  - `extremes_1..5.jpg`, `extremes_labels.{csv,txt}`;
  - `view/` (burst views and timelines);
  - `stage1_agree.txt`, `stage2_run.log`.
- **Blind material:** `<scratch>/park_blind/` (with `stage2/`).
- **Keys:** `<scratch>/park/blind_key.csv`, `blind_key_frames.csv` and `stage2_key.csv`.

## 7. H3 (exploratory): dark birds

**The user's observation**, recorded before this analysis (FIELD-TEST-1.md §3):
- "It seems to hunt more on darker birds, like crows. The jay also pulsed like crazy: recognition picked up the target and drew the square, but the lens didn't focus on it."
- "Hunting in grass is fine-ish, it's understandable. The hunting on the jay and crows was extremely concerning."

**Data handling**
- **The two WAT-off jay bursts are in**, because the user said the Flexible Zone held the whole bird. They are 101EOSR5/R52_1170–1182 (B190) and R52_1183–1220 (B191).
  - They are flagged `watoff`, and every H3 result is also given without them (§7.6).
  - Every other WAT-off burst stays excluded, and the TS primary is unchanged.
- **The unit is the burst, clustered by run.**
- **Hunting metrics are those of §3.1:** lens tag at integer lag 2, in DOF units (c = 0.03 mm), in still-box ("P") stretches. There are two variants: a head/eye box, or any single subject box.

**Scripts** (in `park/an/`, copied to `analysis-scripts/park1/`):

| Script | Does |
|---|---|
| `exif_h3.sh` | AF/exposure tags of all 7,389 files |
| `h3_lum.py` | Frame luminance |
| `h3_idsheet.py` | ID sheets |
| `h3_species.py` | Labels |
| `h2_metrics.py [any] h3` | Metrics including B190/B191 |
| `h3_metrics.py [any] [nowatoff]` | Contrasts, covariates, regression |
| `h3_lost.py` | Box state |
| `h3_view.py` | Burst views |
| `h3_extremes.py`, `h3_extremes_labels.py` | By-eye check |

### 7.1 Species, identified by eye

**Method**
- I labelled every candidate burst, plus B190/B191, from a colour crop of 3 × the box around its first single-box frame (`phaseA2/id_1..7.jpg`). Uncertain bursts got 4 frames each (`phaseA2/chk_1.jpg`).
- This was not blind: I had seen H2 numbers for B0, B17, B126 and B204.
- **Correction:** B126 was called a "jackdaw" in §3.8 and §2.3. It is a dark feral pigeon (§2.3 and §3.8 have been fixed).

| Tone | Species (bursts) | Bursts | Runs | Median distance | Example files |
|---|---|---|---|---|---|
| **dark** | hooded crow 46 (head box on the black head), rook / carrion crow 6, dark feral pigeon 4, backlit or sky silhouettes 5 (B2, B97, B196, B242, B245) | 61 | 1, 3, 5–7, 11, 13–19 | 45 m | crow 100EOSR5/R52_6544–6571 (B3), R52_9404–9423 (B119); pigeon R52_9577–9596 (B126) |
| **jay** | Eurasian jay | 8 | 11, 13, 14 | 21 m | 101EOSR5/R52_1170–1256 (B190, B191, B193), R52_1910–2033 (B232–B236) |
| **bw** (black and white) | great spotted woodpecker 23, magpie 2 | 25 | 11, 12, 14 | 13 m | 101EOSR5/R52_1295–1839 (run 12) |
| **light / patterned** | blue tit 59, white wagtail 49, great tit 17, tree sparrow 8, leaf warbler 5, robin 2, grey feral pigeon 2, a brown thrush-sized bird 1 | 143 | 1–11 | 10 m | wagtail 100EOSR5/R52_6823–6841 (B17), tits 100EOSR5/R52_9765–0040 (runs 8–9) |
| none visible | – | 3 | 5, 12 | – | – |

**Tone is almost a time block, so tone ≡ run ≡ scene ≡ distance.**
- Runs 1–11 are mostly light birds in bushes and on grass at 7–15 m.
- Runs 13–19 are crows on lawns at 40–80 m.
- Dark and light share only 3–4 runs.

The per-run mix is in `phaseA2/species_by_run.txt`. Bursts per setting:

| Tone | TS −2 / A/D +2 | TS +2 / A/D +2 | TS 0 / A/D +2 | TS −2 / A/D 0 | TS +2 / A/D 0 |
|---|---|---|---|---|---|
| dark | 33 | 22 | 4 | 0 | 2 |
| jay | 4 | 4 | 0 | 0 | 0 |
| bw | 2 | 0 | 0 | 23 | 0 |
| light | 64 | 56 | 23 | 0 | 0 |

### 7.2 Hunting: dark vs light

Sources: `h3_metrics.txt` (head box) and `h3_metrics_any.txt` (any box). Rates are pooled per second of still box. The CIs come from a bootstrap over runs.

| Tone | Head: bursts | Head: reversals ≥ 0.5 DOF /s | Head: ≥ 1 DOF /s | Head: travel (DOF/s) | Head: pull ≥ 2 DOF | Head: bimodal toggle | Any: bursts | Any: reversals ≥ 0.5 DOF /s | Any: travel | Any: pull ≥ 2 DOF |
|---|---|---|---|---|---|---|---|---|---|---|
| dark | 28 | 0.50 | 0.08 | 3.3 | 4 % | 8 % | 57 | 0.30 | 2.7 | 9 % |
| jay | 6 | 0.29 | 0.29 | 3.0 | 17 % | 0 % | 8 | 0.97 | 5.3 | 25 % |
| bw | 15 | 0.89 | 0.36 | 3.6 | 7 % | 0 % | 23 | 0.81 | 4.4 | 9 % |
| light | 57 | 0.66 | 0.08 | 5.3 | 7 % | 4 % | 116 | 0.99 | 5.9 | 16 % |

- **The toggle criterion:** a 2-means split of the lens distance with separation ≥ 1 DOF, Ashman D ≥ 2, and ≥ 2 switches between the two levels.

**Dark − light** [95 % CI, run bootstrap]:

| Contrast | Head box | Any box |
|---|---|---|
| Reversals ≥ 0.5 DOF /s | −0.15 [−0.91, +0.67], MDE 1.1 | −0.69 [−0.97, −0.31], MDE 0.5 |
| Travel (DOF/s) | −2.0 [−5.3, +0.8] | −3.2 [−5.2, −1.3] |
| Pull ≥ 2 DOF | −3 points [−12, +6] | −7 [−19, +3] |
| Toggle | +4 [−7, +18] | +1 [−5, +9] |
| Only 6–25 m, reversals | +0.24 [−0.88, +3.1] | −0.10 [−0.51, +2.2] |
| Only 6–25 m, toggle | +11 [−7, +26], band permutation p 0.05 | +11 [−5, +18], p 0.09 |

- **Within-run permutation:** only 3–4 runs hold both tones, p 0.08–0.9.

**Poisson regression** of reversal counts with log still-box time as offset, any box (76 events, 173 bursts):

| Model | Rate ratio dark vs light [run-bootstrap CI] |
|---|---|
| dark only | 0.30 [0.12, 0.65] |
| + log distance | 0.83 [0.15, 3.1], with log distance 0.47 [0.19, 1.10] |
| + eye box | 0.30 |
| + ISO | 0.27 |
| + MeasuredEV | 0.29 |
| + Spot vs FZ1 | 0.30 |
| + box texture | 0.30 |
| + TS | 0.30 |

- The head-box model has 23 events and gives no usable CIs, from 0 to 3.5.
- **Reading:**
  - Dark birds do not hunt more than light ones.
  - The any-box "less" comes from distance. Dark birds were a median 24 m (head) or 45 m (any) away, against 10 m, so their DOF was 1.0–3.0 m against 0.16–0.19 m. The same lens noise in mm is then a smaller fraction of the DOF.
  - Once distance is in the model, no difference is left, and the CI allows anything from 0.15× to 3×.

### 7.3 Covariates

Median over the bursts entering the head-box variant, with the any-box variant in brackets.

| | Dark | Light | Jay | bw |
|---|---|---|---|---|
| Lens distance (m) | 24 (45) | 11 (10) | 21 | 13 |
| DOF (mm) | 1,020 (3,020) | 191 (159) | 728 | 277 |
| Head box (px) | 192 | 192 | 192 | 192 |
| Box grey mean (0–255) | 78 (91) | 119 (118) | 104 | 104 |
| Box / frame luminance | 0.65 (0.90) | 1.19 (1.24) | 1.18 | 1.10 |
| Box grey SD (`box_std`) | 49 (47) | 36 (43) | 49 | 62 |
| MeasuredEV | 11.8 (11.9) | 11.5 (11.1) | 10.9 | 10.2 |
| ISO | 2,500 (2,000) | 2,500 (4,000) | 4,000 | 6,400 |
| Frames with a single subject box | 97 % | 91 % | 99 % | 97 % |
| Median lens step per frame, head box (DOF) | 0.05 | 0.11 | 0.07 | 0.05 |

Source for the box-state and lens-step rows: `h3_lost.txt`.

**Reading the covariates**
- **Dark birds were not in lower light.** MeasuredEV and ISO are the same or better.
- They were farther away and darker in the box, but the box did not hold less texture: `box_std` is higher, because the dark head sits against bright surroundings and beak.
- They kept a subject box more often.
- **Constant tags,** checked in all 7,389 files (`exif_h3.tsv`):

  | Tag | Value |
  |---|---|
  | LensDriveWhenAFImpossible | Continue Focus Search, every file |
  | ExposureCompensation | 0 |
  | Exposure mode | Manual + Auto ISO in 7,098 files, Program AE in 291 |
  | AutoISO tag | 100 (uninformative) |
  | BaseISO | follows the ISO |

  - So neither focus search nor exposure compensation can be contrasted inside this data.
- **Background signal:** `rho_bg`, the Spearman correlation of lens distance with ring/box sharpness in bursts with a lens range ≥ 1 DOF, has a median of +0.16 for dark (n = 5) and −0.01 for light (n = 19). This is uninformative.

### 7.4 What the wide swings are, by eye

**Method**
- All 36 bursts with a lens range ≥ 2 DOF inside a stretch of ≥ 6 eligible single-box frames.
- For each, the nearest-lens and farthest-lens frames are shown side by side, 1,200 px around the AF box at 1/3 (`phaseA2/extremes_1..5.jpg`).
- I classified them unblinded (`extremes_labels.txt`).

| Class | Dark | Jay | bw | Light | All |
|---|---|---|---|---|---|
| **OBJ:** an object at another distance is sharp at one extreme while the bird is soft | 3 | 2 | 0 | 9 | **14** |
| MOVE: bird moved, took off or left; the box then sat on foliage | 5 | 0 | 1 | 12 | 18 |
| BIRD: overshoot of ~1–1.5 DOF, with nothing sharp at the far extreme | 0 | 1 | 1 | 1 | 3 |
| Unclear | 0 | 0 | 0 | 1 | 1 |
| **Search sweep** (far beyond both bird and background, everything soft) | 0 | 0 | 0 | 0 | **0** |

**The OBJ cases**
- The pull is roughly half to the front, half to the back:
  - **In front (8):** grass, twigs, a leaf, a bench.
  - **Behind (7):** grass, gravel, bushes.
  - B233 goes both ways.
- Dark cases: B126 pigeon (gravel behind), B3 crow (grass in front), B256 crow (bushes over 100 m behind, large body box).
- Jay cases: B233 and B234.
- The share of OBJ is similar for dark and light birds (3/8 and 9/23), so the pull is not dark-specific.

**Smaller moves**
- At 1:1 the head already softens visibly at about 0.5 DOF (c = 0.03). B193 (below) softens at a creep of 0.55 DOF.
- So swings of 0.5–1 DOF, which never enter this ≥ 2 DOF list, are already visible as "pulsing" in the files.

**Reading:** the "pulsing" is the lens toggling onto textured clutter at another distance while the AF box stays on the bird, plus small creeps. It is not a blind focus search, and it is not tag noise.

### 7.5 The jay, burst by burst

Views are in `phaseA2/view/`: `B<B>_<k>.jpg` holds 1:1 crops at the top and a wider view below, with the box and the lag-2 lens distance printed; `B<B>_tl.png` is the timeline; `jay_tl_2.png` holds B232–B236.

The jay sat at about 32 m in the willow at 15:14 and at about 20.6 m on the grass by a bench at 15:35.

| Burst | Files (101EOSR5) | Setting / conditions | What the lens did |
|---|---|---|---|
| B190 | R52_1170–1182 (13) | TS −2 / A/D +2, **WAT off**, FZ1, ISO 3,200, 1/1600 | Body box on the jay, but the lens sat steadily at 24.0–25.6 m on a mossy branch crossing the zone in front of the bird (≈ 7 m in front, ≈ 4 DOF). The jay is blurred in every frame; the branch is sharp (`jay_1176_vs_1197.jpg`, R52_1176 against the sharp R52_1197). **This is a steady front lock, not hunting.** It is the "box drawn, lens not on it" case |
| B191 | R52_1183–1220 (38) | same, WAT off, the user had reframed | Eye box on the jay. The lens starts behind it at 35.8 m (+1.5 DOF, head soft in R52_1183–1187), comes forward to 30.8 m within 0.2 s (one reversal of 1.9 m = 1.2 DOF), then settles at 32–33 m (±0.3 DOF). The head is sharp from R52_1188 on |
| B193 | R52_1227–1256 (30) | TS −2 / A/D +2, WAT on, ISO 640, **1/250 s** | Eye box. The lens creeps from 32.0 to 33.0 m (0.55 DOF behind); the crown is sharp in R52_1227–1230 and softens through R52_1235–1240. It snaps back to 31.6 m (sharp, R52_1241–1244), then creeps again. The bird is perched and the blur tracks the lens, so this is defocus, not motion |
| B232 | R52_1910–1929 | TS +2 / A/D +2, WAT on, 1/1600 | Steady at 20.5–20.8 m (±0.2 DOF). Sharp |
| B233 | R52_1930–1950 | TS +2 / A/D +2 | Box on the jay throughout. The lens runs from 21.5 m (behind, grass behind the bird sharp) forward through the bird to 17.4 m (≈ 4 DOF in front, onto the bench and grass), then back to about 19 m. The head is soft at 1:1 through R52_1936–1947. **This is the real sweep, onto an object in front** |
| B234 | R52_1951–1994 | TS +2 / A/D +2 | Starts at 18.8–19.5 m on the grass in front (jay soft), then 20.6–21.0 m, sharp and steady |
| B235 | R52_1995–2014 | TS +2 / A/D +2 | Steady, sharp |
| B236 | R52_2015–2033 | TS −2 / A/D +2 | Steady, sharp |

- **The jay's "pulsing" is not frequent reversal.** Its reversal rate is at or below that of light birds (§7.6).
- It is a few large pulls onto clutter:
  - a steady lock on a branch in front (B190, WAT off);
  - a start behind the bird (B191);
  - a sweep onto the bench in front (B233);
  - a start on the grass in front (B234).
- In 3 of 8 bursts the lens range is ≥ 2 DOF, the highest share of any group. That rests on 2 scenes and 8 bursts.

**Zone check (B190 / B191)**
- R52_1181–1182 have no subject box and list the zone's 35 AF points (180 px each). The Flexible Zone AF 1 area spans x 3502–4882, y 2358–3298 px: 1,380 × 940 px, 17 % × 17 % of the frame.
- The jay's body box in R52_1170–1180 (x 3800–4468, y 2238–2848) lies inside the zone except its top 14–120 px. B191's eye boxes lie inside it too.
- **So the whole bird was essentially in the zone, as the user said.** The foreground branch was inside it as well.
- The maker notes carry only the drawn subject box (plus, in no-subject frames, the zone points and AFPointsInFocus). They cannot show which zone points drove focus in the frames with a box.
- **Assumption:** the zone did not move between the frames. It is read from R52_1181–1182 only.

### 7.6 Crows, pigeon B126, and the WAT-off check

**Crows and pigeon.** Lens distances are the tag at lag 2.

| Burst | Files | Setting | Box | What the lens did |
|---|---|---|---|---|
| B119 | 100EOSR5/R52_9404–9423 | TS +2 | eye box on a black face (box grey mean 13, 0.12 × the frame), gravel behind | Steady, 24.24–24.60 m (range 0.35 DOF). No hunting. The face is too dark to judge detail at 1:1 |
| B3 | 100EOSR5/R52_6544–6571 | TS −2 | body box, crow in grass | Frames 0–5 at 23.1–23.5 m (1.5–2 DOF in front of where it settles): grass blades inside the box sharp, crow soft. The lens then follows the crow out as it takes off. **OBJ, in front** |
| B121 | 100EOSR5/R52_9444–9500 | TS +2 | crow on gravel | Drift within about 1 DOF (24.1–25.3 m). Not a swing |
| B124 | 100EOSR5/R52_9538–9557 | TS +2 | dark pigeon | 14.3 → 14.7 → 13.0 m (pull ≈ 2 DOF), then steady |
| **B126** | 100EOSR5/R52_9577–9596 | TS +2 | dark feral pigeon on gravel, eye box throughout | **R52_9577 at 14.53 m:** gravel behind sharp, head soft. **R52_9585 at 12.95 m:** sharp. **R52_9590 at 12.30 m:** everything soft. Range 11.8–15.4 m (4.6 DOF); the only dark burst flagged as a bimodal toggle. **OBJ, behind** |

- **Note on B126:** the coordinator's figures of 13.9 / 14.6 / 11.9 m are the raw tag values at lag 0. The lag-2 values are 14.53 / 12.95 / 12.30 m, which match the image: back-focus, then sharp, then front miss.
- Timelines: `view/crow_tl_a.png` (B8, B16, B119, B121, B122, B124) and `crow_tl_b.png` (B129, B230, B262, B260, B289, B61). Most crow bursts are steady within ±0.3 DOF; B262 and B289 drift by about 1 DOF.

**WAT-off sensitivity** (`h3_metrics_nowatoff.txt`, `h3_metrics_any_nowatoff.txt`)
- **Dark and light are unchanged,** because B190/B191 are jay bursts.
- **The jay group changes:**

  | Jay group | Head box: reversals /s | Any box: reversals /s | Pull ≥ 2 DOF (any box) |
  |---|---|---|---|
  | With B190/B191 | 0.29 | 0.97 | 25 % |
  | Without | 0 | 0 | 17 % (B233) |

  - Every jay reversal is in the WAT-off bursts.
- **Jay − light without B190/B191** (any box):
  - reversals −0.99 [−1.18, −0.74];
  - pull +1 point [−22, +12].
  - The jay does not reverse more, and pulls about as often per burst.

### 7.7 What could help, from the data

| Lever | What the data say |
|---|---|
| Box size (eye vs body) | Rate ratio for eye box 0.97 [0.54, 1.87] (any box). Pulls happen with eye boxes too (B126, B191, B193). **No lever** |
| Distance / DOF | More hunting in DOF units at short range (log-distance rate ratio 0.47 [0.19, 1.10]). A given lens excursion costs more at close range. Stopping down (f/7.1 → f/10 is 1.4× the DOF) would cut the excursion in DOF units, **if** excursions don't scale with DOF. **Untested** |
| Exposure (MeasuredEV, ISO) | Rate ratios 1.04 [0.70, 1.36] per EV and 0.87 [0.57, 1.68] per log ISO. Dark birds weren't in lower light. **Nothing points to exposure** |
| AF area, WAT on (Spot vs FZ1) | 0.88 [0.38, 1.52]. **No lever with WAT on** |
| AF area, WAT off (B190) | The zone held both the bird and a foreground branch, and the lens locked on the branch. One case: supports using WAT on, or a smaller area, when WAT is off |
| Focus search (Continue) | Constant in every file. 0 of 36 wide swings are search sweeps. **Predicted null** for Stop focus search |
| TS −2 vs +2 | No difference in reversal rate at A/D +2 (§3.5), but that measure mixes small reversals with the pulls onto clutter. **Untested for pulls** |

### 7.8 The A/B the data point to

The mechanism the files show is a pull onto an object at another distance: grass, twigs, bench or gravel in front of or behind a bird that the AF box is still on. It happens on light and dark birds alike. Canon's control for "an obstacle at another distance takes focus" is tracking sensitivity. This matches recommendation 1 of AF-FINDINGS, which is untested on the screen.

**Recommended test (cheap, field)**
- **Setting:** TS −2 vs TS +2 (A/D +2 at both), switched every burst.
- **Subjects:** perched birds with clutter within about 2 DOF in front of or behind them: grass, twigs, fences, gravel. Include crows and a jay if available.
- **Primary metric, fixed beforehand:** per burst, the number of lens excursions ≥ 1 DOF (lag 2) while a single box sits still on the perched bird, over the pre-capture part.
- **Plus** a blind "bird sharp / clutter sharp / neither" rating at the excursion extremes.
- **About 40 bursts per arm.** This overlaps the running primary's TS question, but measures the pull directly.

**Add-on arm, cheap:** LensDriveWhenAFImpossible Stop vs Continue in the same scenes. The data predict no difference (no search sweeps). It's cheap, and it tests the user's worry directly.

**Not pointed to by the data:**
- exposure compensation (no light effect, and never varied);
- eye detection off (pulls happen with eye boxes too);
- subject Auto (untested);
- a smaller AF area with WAT on (no Spot vs FZ1 difference).

### 7.9 Leads vs findings

**Finding (descriptive, unblinded, n = 36 bursts): wide lens swings with a box on a perched bird are pulls onto clutter at another distance, not focus-search sweeps.**
- 14 of the 18 perched-bird cases are pulls; 0 are sweeps.
- The classification was by the analyst, who knew the settings. Generalising it needs a blind re-rating of `extremes_*.jpg`.

**Not supported: "hunts more on dark birds."**
- In DOF units dark birds have equal or fewer reversals, pulls and toggles.
- The one significant difference (fewer reversals on dark birds, any box) is explained by distance.
- **But** this is confounded: tone ≡ run ≡ scene ≡ distance, with only 3–4 shared runs. An effect of up to about 3× (head box) can't be excluded.

**Leads, not findings:**
- The jay: pulled in 3 of 8 bursts, across 2 scenes, one of them WAT off.
- The dark toggle: 8 % vs 4 %; at 6–25 m +11 points [−7, +26], band permutation p 0.05, among about 50 H3 tests.
- Stopping down as mitigation: arithmetic only.

**Why the user may have seen more on crows and the jay: lead only, untested.**
- The birds the user named sat in grass, gravel and branches, where the pulls happen.
- A blurred black head may also read as "lost" more readily in the EVF.
- H3 came from watching these bursts, and the species labels are unblinded.

## 8. Phase B: TS primary, unblinded

**Written 2026-09-24, after all four stage-2 rating files were complete and frozen (23:26).** This section unblinds the stage-2 head-sharpness ratings and runs the analysis pre-declared in §4.1. §4.1 is unchanged. Anything not in §4.1 is labelled *post hoc* or *not declared*.

**Scripts and outputs.** They live in `$MAGPIE_RAWS/park1-work/park/phaseB/` and are copied to `analysis-scripts/park1/phaseB/`. They hard-code the `park1-work` paths and only read `park_blind/` and the keys.

```
cd $MAGPIE_RAWS/park1-work/park/phaseB
python3 integrity.py > integrity.txt   # hashes, frozen copy, completeness (run before any outcome by setting)
python3 primary.py   > primary.txt     # primary, pre-declared sensitivities, secondary, locatable frames
python3 calib.py     > calib.txt       # stage-2 calibration agreement
python3 posthoc.py   > posthoc.txt     # post hoc checks a-c (REF crops, misplaced crops, crop size)
python3 verify.py    > verify.txt      # independent re-derivation of the primary, exact permutation
```

- `common.py` is the shared loader and statistics code. Every repo-side output is keyed by burst `B`, never by blind ID.
- Outputs that pair blind IDs with settings are in `$MAGPIE_RAWS/park1-work/park/phaseB_keyed/` and are **not** copied to the repo: `bursts_primary_keyed.csv`, `posthoc_flags_keyed.csv`, `ref_miss_notes_keyed.csv`, `misplaced_flags_keyed.csv`.
- **Sign convention:** difference = TS +2 / A/D +2 minus TS −2 / A/D +2, in points of "share of judged frames sharp". Positive means TS +2 sharper.

### 8.0 Result in brief

- **Primary (pre-declared): no TS difference found.**
  - TS −2: 0.66 (18 takeoffs, 7 runs). TS +2: 0.69 (8 takeoffs, 3 runs).
  - Difference **+2.6 points [−24.9, +27.8]**, permutation p 0.86 (exact p 0.854).
  - Run level: +7.4 points [−20.8, +34.1], exact run permutation p 0.64.
  - **MDE ≈ 39 points**, twice the plan's 20, because only 26 of 61 eligible takeoffs had ≥ 5 judged frames.
- **Every pre-declared sensitivity is null** (p 0.27–0.98). So are the rater-session sensitivity and the post hoc checks a–c.
- **Secondary (box on the bird after takeoff):** −17.9 points [−37.2, +1.8], p 0.08 at burst level. This comes from one TS +2 run shot on the 1.4× extender: on the bare lens the difference is +1.1 points [−25.9, +27.9]. At run level it is −12.8 points, exact p 0.53. **Not a TS effect.**
- **Locatable frames:** 36 % of window frames at TS +2 and 51 % at TS −2 (−12.0 points [−30.2, +6.4], p 0.21).
- **Stage-2 agreement is moderate:** Fleiss κ 0.56 on the 31 calibration images, but only 0.25 on the 13 images in the post-takeoff window.
- **Reading:** setting ≡ run ≡ scene. The TS +2 arm is 3 runs, half of it far birds at about 64 m. This is a low-power null, not evidence of no effect (§8.10).

### 8.1 Integrity before unblinding

`integrity.py` → `integrity.txt`. The script ran before any outcome by setting was computed, and printed ALL INTEGRITY CHECKS PASSED.

| Check | Result |
|---|---|
| Working `stage2_ratings_S{1..4}.csv` vs the frozen copy `$MAGPIE_RAWS/park1-blindkey/stage2_ratings_final/` (FROZEN_AT 2026-09-24T23:26:03+03:00) | sha256 equal to `SHA256SUMS`, and byte-identical, for all four (S1 `b101bd24…`, S2 `2c1721f7…`, S3 `f0952f42…`, S4 `e998c3ae…`) |
| `stage2_key.csv` / `ASSIGNMENT.csv` / `manifest_stage2.csv` | `07dc777b…` / `935c195e…` / `0eed8d5c…`, as recorded in §4.1 |
| `blind_key.csv` / `blind_key_frames.csv` / `manifest.csv` | `7171b49b…` / `b0ac8add…` / `509b1ca5…`, as in §4. The backups in `park1-blindkey/` are identical |
| Completeness | S1 217, S2 218, S3 217, S4 163 rows, equal to the assignment. 0 missing, 0 extra, 0 duplicate images; only valid levels; order/ID pairs match `ASSIGNMENT.csv` |
| Key consistency | `stage2_key` rater = ASSIGNMENT (calibration = "all"); (B, setting) = `blind_key`; the same 87 IDs in the key, manifest and ASSIGNMENT |
| Stage-1 files | All modified before the stage-2 build (20:01:26) |

**Rater sessions.**
- S1 order 29 and S2 orders 24–28 were rated by a second agent session under the same rater code, after the first session was interrupted.
- They cover B141 (TS 0), B169 (TS −2, in the primary), B248 (TS 0), and the calibration bursts B180, B171 and B88 (from `primary.txt`).
- The sensitivity that drops them is in §8.4.

### 8.2 Sample flow

`primary.py` → `primary.txt` (sample flow; locatable table). Stage-1 values come from each burst's main rater.

| | TS −2 / A/D +2 | TS +2 / A/D +2 |
|---|---|---|
| Candidate bursts (≥ 10 frames, WAT on) | 103 (8 runs) | 82 (6 runs) |
| takeoff = yes (unclear) | 50 (2) | 25 (4) |
| … of which t0 = 0 (airborne at frame 0, af_pre = na) | 9 | 1 |
| … af_on_bird_pre = yes | 38 | 24 |
| First 2 takeoffs of the session dropped (B1, B2; only B1 was eligible) | −1 | 0 |
| **Eligible takeoffs** | **37** | **24** |
| Window frames t0…t0+14 inside the burst | 498 | 346 |
| Locatable (a stage-2 crop exists) | 255 (51 %) | 126 (36 %) |
| Judged (sharp/soft; a calibration burst counts the raters' mean) | 209 | 97.5 |
| Takeoffs with ≥ 5 locatable frames | 21 | 10 |
| **Takeoffs with ≥ 5 judged frames = primary n** | **18 (7 runs)** | **8 (3 runs)** |

- The TS +2 runs held fewer takeoffs per burst (25/82 against 50/103). That is the scenes and the birds, not an AF measure, and it is not tested.
- **None of the 6 stage-2 calibration bursts reaches 5 judged frames in the window,** because they were drawn among bursts with 4–10 images. The calibration rule of §4.1 item 3 therefore affects only the ≥ 3 sensitivity.
  - How the ≥ 5 rule applies to a calibration burst wasn't declared. I used the mean of the four raters' judged counts. The alternative, counting only raters with ≥ 5 (or ≥ 3), gives the same sample (5a′ in §8.4).
- **The primary sample's covariates:**

  | | TS −2 (18) | TS +2 (8) |
  |---|---|---|
  | Runs | 1, 3, 5, 7, 11, 16, 19 | 4, 9, 18 |
  | Fly / hop | 4 / 14 | 2 / 6 |
  | Scene: foliage / ground / branch | 11 / 6 / 1 | 5 / 2 / 1 |
  | Clutter: clear / some / dense | 5 / 10 / 3 | 1 / 5 / 2 |
  | 1.4× extender | 2 | 3 |
  | Lens distance, median [IQR] | 9.9 m [8.5–21.0] | **40.2 m [15.6–63.6]** |
  | DOF, median (c = 0.03) | 0.17 m | **3.6 m** |
  | Stage-2 rater S1 / S2 / S3 / S4 | 5 / 5 / 4 / 4 | 2 / 2 / 3 / 1 |

  - Half the TS +2 sample is run 18: birds on a lawn at about 64 m, with more than 20× the DOF of the typical TS −2 burst. This is threat 2 of §5, realised.

### 8.3 Primary (§4.1 items 1–3)

`primary.py` → `primary.txt`; per-burst values in `bursts_primary.csv`; independent check `verify.py` → `verify.txt`.

| | n (takeoffs) | Runs | Mean share sharp | Median | SD |
|---|---|---|---|---|---|
| TS −2 / A/D +2 | 18 | 7 | 0.662 | 0.714 | 0.315 |
| TS +2 / A/D +2 | 8 | 3 | 0.688 | 0.838 | 0.346 |

- **Difference TS +2 − TS −2: +0.026**, bootstrap 95 % CI **[−0.249, +0.278]**.
- **Two-sided permutation p 0.857** (50,000 permutations). Exact over all 1,562,275 splits: p 0.854 (`verify.txt`).

- **MDE** (α 0.05 two-sided, 80 % power):
  - 0.386 from the normal approximation with the pooled SD 0.324;
  - 0.374 from the permutation null;
  - 0.39–0.45 at run level (7 vs 3 runs; SD of run means 0.20; normal or t with 8 df).
- **Run level (§4.1 item 5, cluster analysis):**
  - The means of run means are 0.673 (TS −2) and 0.747 (TS +2): +0.074, bootstrap over runs [−0.208, +0.341].
  - **Exact run permutation p 0.642** over 120 splits.
  - The burst-level difference with a cluster bootstrap (runs within arm) is [−0.198, +0.324].
  - The ICC by run is negative (−0.27), so the design effect is 1. With 1–7 bursts per run it is poorly estimated, and the run-level test is the honest one.

  | Run | Setting | Block | Bursts | Mean share |
  |---|---|---|---|---|
  | 1 | TS −2 | 1 | 1 | 1.000 |
  | 3 | TS −2 | 1 | 2 | 0.438 |
  | 4 | TS +2 (1.4×) | 1 | 3 | 0.458 |
  | 5 | TS −2 | 2 | 2 | 0.732 |
  | 7 | TS −2 | 2 | 2 | 0.607 |
  | 9 | TS +2 | 2 | 1 | 1.000 |
  | 11 | TS −2 | 3 | 7 | 0.682 |
  | 16 | TS −2 | 4 | 3 | 0.671 |
  | 18 | TS +2 | 4 | 4 | 0.782 |
  | 19 | TS −2 (1.4×) | 4 | 1 | 0.583 |

- **Per time block** (TS +2 − TS −2):
  - block 1: −0.167 (3 vs 3);
  - block 2: +0.330 (4 vs 1);
  - block 3: TS −2 only (7);
  - block 4: +0.134 (4 vs 4).
- **Per burst** (`bursts_primary.csv`):

  | B | Setting | Run | Rater | Judged | Share | Type | Scene / clutter | Distance (m) | Lens |
  |---|---|---|---|---|---|---|---|---|---|
  | 21 | TS −2 | 1 | S1 | 15 | 1.000 | hop | ground / some | 10.2 | bare |
  | 55 | TS −2 | 3 | S2 | 5 | 0.000 | fly | ground / dense | 20.7 | bare |
  | 58 | TS −2 | 3 | S2 | 8 | 0.875 | hop | foliage / dense | 21.0 | bare |
  | 73 | TS +2 | 4 | S2 | 6 | 0.500 | fly | ground / some | 15.7 | 1.4× |
  | 80 | TS +2 | 4 | S2 | 8 | 0.875 | hop | foliage / some | 17.0 | 1.4× |
  | 82 | TS +2 | 4 | S1 | 5 | 0.000 | hop | foliage / some | 15.4 | 1.4× |
  | 89 | TS −2 | 5 | S1 | 8 | 0.750 | hop | foliage / some | 14.2 | 1.4× |
  | 106 | TS −2 | 5 | S4 | 14 | 0.714 | hop | foliage / some | 6.8 | bare |
  | 130 | TS −2 | 7 | S4 | 7 | 0.714 | hop | foliage / some | 9.7 | bare |
  | 131 | TS −2 | 7 | S3 | 8 | 0.500 | hop | branch / clear | 9.7 | bare |
  | 146 | TS +2 | 9 | S3 | 10 | 1.000 | hop | branch / some | 7.9 | bare |
  | 167 | TS −2 | 11 | S3 | 12 | 0.500 | hop | foliage / some | 8.6 | bare |
  | 169 | TS −2 | 11 | S2 | 11 | 0.455 | fly | foliage / some | 8.5 | bare |
  | 172 | TS −2 | 11 | S4 | 14 | 1.000 | hop | foliage / some | 12.6 | bare |
  | 176 | TS −2 | 11 | S1 | 6 | 1.000 | fly | foliage / some | 8.5 | bare |
  | 185 | TS −2 | 11 | S1 | 5 | 0.000 | hop | foliage / dense | 8.1 | bare |
  | 187 | TS −2 | 11 | S2 | 11 | 0.818 | hop | foliage / some | 8.5 | bare |
  | 188 | TS −2 | 11 | S2 | 15 | 1.000 | hop | foliage / some | 8.6 | bare |
  | 251 | TS −2 | 16 | S1 | 15 | 0.467 | hop | ground / clear | 44.7 | bare |
  | 252 | TS −2 | 16 | S3 | 8 | 1.000 | hop | ground / clear | 45.4 | bare |
  | 257 | TS −2 | 16 | S4 | 11 | 0.545 | fly | ground / clear | 62.0 | bare |
  | 266 | TS +2 | 18 | S4 | 14 | 0.857 | hop | ground / clear | 76.2 | bare |
  | 270 | TS +2 | 18 | S1 | 14 | 1.000 | hop | foliage / dense | 63.9 | bare |
  | 273 | TS +2 | 18 | S3 | 11 | 0.818 | fly | foliage / dense | 63.3 | bare |
  | 277 | TS +2 | 18 | S3 | 11 | 0.455 | hop | foliage / some | 63.5 | bare |
  | 290 | TS −2 | 19 | S3 | 12 | 0.583 | hop | ground / clear | 47.7 | 1.4× |

### 8.4 Pre-declared sensitivities (§4.1 items 4–5) and the rater-session check

`primary.py` → `primary.txt`. Bootstrap CIs are over bursts. For a stratified row the statistic is the stratum-weighted difference over strata that hold both arms, and the labels are permuted within strata.

| Variant | n TS −2 / TS +2 | Difference | 95 % CI | p |
|---|---|---|---|---|
| Primary | 18 / 8 | +0.026 | [−0.249, +0.278] | 0.857 |
| 4a Rater-stratified permutation (S1–S4) | 18 / 8 | +0.026 | – | 0.858 |
| 4b Rater-centred outcome: rater mean over all their stage-2 bursts (S1 0.48, S2 0.44, S3 0.42, S4 0.32) | 18 / 8 | +0.018 | [−0.274, +0.281] | 0.902 |
| 4b′ Rater-centred, rater mean within the analysis sample | 18 / 8 | +0.029 | [−0.234, +0.275] | 0.834 |
| 5a ≥ 3 judged frames | 20 / 11 | +0.003 | [−0.250, +0.246] | 0.980 |
| 5a ≥ 3, run level (7 / 3 runs) | | +0.140 | [−0.118, +0.382] (runs) | exact 0.267 |
| 5a′ ≥ 3; calibration bursts: only raters with ≥ 3 judged | 20 / 11 | +0.003 | [−0.250, +0.246] | 0.980 |
| 5b Time-block stratum, plain difference | 18 / 8 | +0.026 | – | 0.826 |
| 5b′ Time-block stratum, stratum-weighted (blocks 1, 2 and 4; 19 bursts) | 18 / 8 | +0.091 | – | 0.531 |
| 5c Fly-only | 4 / 2 | +0.159 | [−0.250, +0.568] | 0.669 (run level exact 0.60, 3 / 2 runs) |
| 5c′ Hop-only (not declared) | 14 / 6 | −0.011 | [−0.356, +0.285] | 0.947 |
| 5d Distance band (< 12, 12–25, > 25 m), stratum-weighted | 18 / 8 | +0.127 | – | 0.463 |
| 5d Distance matched, 6–25 m only | 14 / 4 | −0.072 | [−0.509, +0.319] | 0.751 |
| 5d Bare lens only | 16 / 5 | +0.164 | [−0.080, +0.393] | 0.330 |
| 5d Extender stratum-weighted | 18 / 8 | +0.093 | – | 0.535 |
| 5d Clutter (rater's clear / some / dense), stratum-weighted | 18 / 8 | +0.041 | – | 0.769 |
| 5d Scene (rater's), stratum-weighted (§4) | 18 / 8 | +0.012 | – | 0.934 |
| 5d Distance × extender × clutter cells (17 bursts in mixed cells) | 18 / 8 | +0.094 | – | 0.605 |
| 5d Regression share ~ arm + log distance + extender + clutter | 26 | arm +0.010 | – | Freedman–Lane 0.953 |
| 5e Run-level cluster analysis | 7 / 3 runs | +0.074 | [−0.208, +0.341] | exact 0.642 |
| Item 2: takeoff yes + unclear | 18 / 8 | +0.026 | [−0.249, +0.278] | 0.857 (no unclear takeoff reaches 5 judged frames) |
| Not declared: first-2 rule = first 2 *eligible* takeoffs, or no first-2 exclusion | 18 / 8 | +0.026 | | 0.857 (B1 and B3 have < 5 judged frames) |
| Not declared: `bird_judgeable` = yes only | 16 / 8 | −0.028 | [−0.303, +0.220] | 0.837 |
| **Rater session:** drop the second-session bursts (B169 leaves the primary; the calibration bursts use the remaining raters) | 17 / 8 | +0.014 | [−0.266, +0.268] | 0.922 |
| Rater session, ≥ 3 judged | 19 / 11 | +0.004 | [−0.247, +0.249] | 0.977 |

- **The distance bands and the 6–25 m window** were chosen when I wrote `primary.py`, after a first look at the per-burst table:
  - the bands collapse §2.2's six bands into three;
  - the 6–25 m window is the H3 convention of §7.2.
  - All distance variants are null.
- **No variant approaches significance.** The point estimates range from −0.07 to +0.16. That spread is what n = 26 in 10 runs produces.

### 8.5 Secondary endpoint: box on the bird (§4.1 item 6)

`primary.py` → `primary.txt`, per-burst values in `bursts_box.csv`.
- **Outcome:** share of frames t0…t0+14 with the stage-1 main rater's `box_on_bird` = yes (no or none = 0, unclear dropped), requiring ≥ 5 calls.
- **Sample:** the same exclusions as the primary. 2 bursts have < 5 calls.

| Variant | n TS −2 / TS +2 | TS −2 | TS +2 | Difference | 95 % CI | p |
|---|---|---|---|---|---|---|
| **As declared** | 35 / 24 | 0.595 | 0.416 | **−0.179** | [−0.372, +0.018] | **0.081** |
| Run level (7 / 4 runs) | | 0.671 | 0.543 | −0.128 | [−0.444, +0.219] (runs); burst level with cluster bootstrap [−0.450, +0.318] | exact 0.527 (330 splits) |
| Time-block stratum, weighted | 35 / 24 | | | −0.109 | – | 0.374 |
| Stage-1 rater stratum (R1–R4), weighted | 35 / 24 | | | −0.190 | – | 0.065 |
| Distance band, weighted | 35 / 24 | | | −0.132 | – | 0.161 |
| Clutter, weighted | 35 / 24 | | | −0.111 | – | 0.223 |
| Fly-only | 14 / 11 | 0.409 | 0.315 | −0.094 | [−0.320, +0.135] | 0.441 |
| **Bare lens only** | 30 / 11 | 0.581 | 0.592 | **+0.011** | [−0.259, +0.279] | 0.938 |
| Only the 26 primary bursts | 18 / 8 | 0.801 | 0.828 | +0.027 | [−0.267, +0.267] | 0.847 |

- **Where the burst-level −18 points comes from:** run 4, 14 TS +2 bursts, 13 of them on the 1.4× extender at 700 mm, with the box on the bird in 0.25 of frames.
  - 1.4× bursts: TS −2 0.68 (5 bursts, runs 5 and 19) against TS +2 0.27 (13, all run 4).
  - Bare lens: 0.58 against 0.59.
  - At 700 mm the frame is 1.4× narrower, so a flying bird leaves it sooner. Extender, run and scene can't be separated from TS here.
- **The ICC by run is 0.39** (design effect 2.71). The MDE is 0.28 unclustered, 0.47 with the design effect, and 0.54 at run level.
- **Reading:** not evidence that TS +2 loses the bird more. The burst-level trend is one run.

### 8.6 Locatable frames (coordinator decision in §4.1)

`primary.py` → `primary.txt`, per burst in `locatable_bursts.csv` (B, setting, run, frames in the window, locatable, judged, box calls, box share). All 61 eligible takeoffs, before the judged-frame rule:

| | Takeoffs | Window frames | Locatable | Judged | Median locatable per takeoff | ≥ 5 locatable | ≥ 5 judged |
|---|---|---|---|---|---|---|---|
| TS −2 | 37 | 498 | 255 (0.51) | 209 | 5 | 21 | 18 |
| TS +2 | 24 | 346 | 126 (0.36) | 98 | 2.5 | 10 | 8 |

| Per-takeoff contrast (TS +2 − TS −2) | Difference | 95 % CI | p |
|---|---|---|---|
| Locatable share of window frames | −0.120 | [−0.302, +0.064] | 0.205 (run level −0.179, exact 0.258) |
| Judged share of window frames | −0.103 | [−0.276, +0.076] | 0.270 |
| Enters the primary (≥ 5 judged) | −0.153 | [−0.399, +0.095] | 0.293 |

- **The selection leans against TS +2 but isn't significant.** Two things contribute: run 4 (1.4×) lost the bird from both stage-1 panels most often, and the crop-cap defect in §8.8 b hit run 4.
- **The primary is conditional:** "head sharp, given that the bird was located." More TS +2 takeoffs are missing from it, which can hide a TS +2 cost in keeping the bird.

### 8.7 Stage-2 calibration agreement (§4.1 item 3)

`calib.py` → `calib.txt`. Six shared bursts (B59, B171, B180 at TS −2; B78, B88, B149 at TS +2), 31 images, 4 raters.

| Set of images | Images | Fleiss κ, sharp / soft / cant_judge | All 4 agree | κ sharp vs soft (images all 4 judged) |
|---|---|---|---|---|
| All (REF + frames) | 31 | **0.56** | 0.61 | 0.60 (29 images) |
| Frames only | 25 | 0.52 | 0.56 | 0.57 (23) |
| Primary window t0…t0+14 | 13 | **0.25** | 0.38 | 0.26 (12) |
| Without S2's second session (S1 / S3 / S4), all | 31 | 0.55 | 0.65 | 0.57 |
| Without S2's second session, window | 13 | 0.24 | 0.46 | 0.21 |

- **Pairwise Cohen κ:** 0.41–0.82. S2–S4 is highest at 0.82; S1–S2 is lowest at 0.41.
- **Sharp calls on the 31 images:** S1 21, S2 16, S3 18, S4 14.
- **Per-burst share spread across S1–S4 in the window:**
  - median range 0.42, max 1.00, mean SD 0.24, on 1–3 judged frames per rater;
  - over all frames: median range 0.23, mean SD 0.17.
- **The two bursts behind most of the disagreement:**
  - B88 is a dark, noisy scene. S1 called it 1.00 sharp and S3 0.33, while S2 and S4 called it 0.00.
  - In B149, S2 called both window frames sharp and S1 called both soft; S3 and S4 called one soft and couldn't judge the other.
- **Rater strictness differs:** the mean share over each rater's own stage-2 bursts runs from S4 0.32 to S1 0.48.
  - Pooled over the window frames of each rater's own bursts, the sharp rates at TS −2 / TS +2 were S1 0.68 / 0.75, S2 0.66 / 0.78, S3 0.63 / 0.75 and S4 0.68 / 0.60. These are frame-pooled and include bursts with < 5 judged frames.
  - The rater-stratified and rater-centred variants (4a, 4b) are null.
- **Consequence:** the rating noise is large. A per-takeoff share over 5–15 frames with κ ≈ 0.25–0.56 adds variance and so widens the MDE. That doesn't bias the contrast, because the assignment is balanced by setting.

### 8.8 Post hoc checks (coordinator; not part of the primary)

`posthoc.py` → `posthoc.txt`, crop rectangles in `crops_geometry.csv`.

**Geometry recomputation.**
- Every stage-2 crop rectangle was recomputed with `stage2.py`'s own code path, read-only. It matches the 722 manifest images one to one.
- The rect side equals the JPEG width in 722/722, and the height equals the side + 20 px label in 722/722.
- Fresh crops of 24 random raws at the recomputed rects correlate r ≥ 0.998 with the stage-2 JPEGs.

**a. REF crops that missed the head**

- **What `stage2.py` does:**
  - The REF is cut 768 px around the stage-1 1:1-panel centre, `cs[k]`. For a head box that is the box centre; for a body box it is the head position predicted from a nearby head-box frame.
  - Ordinary crops are cut around the stage-1 rater's marked head cells, grown by one cell.
  - So when the REF frame is also an ordinary frame, the two crops can sit in different places. This is a centring choice, not a coordinate error: the REF ignores where the rater saw the head.
- **How often, and how far:**
  - **In 49 of 87 bursts** the REF frame is also an ordinary stage-2 image.
  - The centre offset between the two crops is a median 0 px (IQR 0–303, max 739, at 8,192 px wide). It exceeds 100 px in 19/49 and 384 px (half a REF side) in 7/49.
  - The REF's overlap with the ordinary crop is < 50 % in 4/49.
  - The overlap was verified on the JPEGs themselves: REF vs ordinary pixels at the predicted overlap give r median 1.000, min 0.998.
- **Does the REF contain the rater-marked head?**
  - Same frame: 42/49.
  - Otherwise, using the nearest ordinary frame (a median 3 frames away) as the proxy: 22/37.
  - In total, **22 of 86 REF crops miss the marked head:** 17/46 when the REF frame had a body box, 5/40 with a head box.
- **The raters' notes:**
  - **20 of 87 bursts** have a rater calling the REF `cant_judge` because the head is `not_in_crop` or `cut_off`, or a note saying the crop shows no bird, only leaves or stems, or "misplaced". The 20 notes are listed in `posthoc.txt`.
  - Geometry and notes agree on 14 bursts. 8 are geometry-only and 5 notes-only.
  - None of the 6 calibration bursts is affected.
  - Several raters wrote "frames judged in absolute terms", which the instructions allow when the REF is unusable.
- **Primary re-runs** (≥ 5 judged; run level = exact run permutation):

  | Variant | n | Difference | 95 % CI | p | Run level |
  |---|---|---|---|---|---|
  | Primary | 18 / 8 | +0.026 | [−0.249, +0.278] | 0.857 | +0.074, p 0.642 |
  | a1 Drop REF misses by notes (1 TS −2, 2 TS +2) | 17 / 6 | −0.096 | [−0.401, +0.187] | 0.513 | −0.173, p 0.389 |
  | a2 Drop REF misses by geometry (2 / 3) | 16 / 5 | −0.035 | [−0.412, +0.296] | 0.848 | −0.027, p 0.861 |
  | a1 + a2 | 15 / 4 | −0.138 | [−0.553, +0.235] | 0.472 | −0.147, p 0.500 |

**b. Misplaced ordinary crops**

- **How common:** `not_in_crop` + `cut_off` in 33 of 710 ordinary rater-images (4.6 %). By rater: S1 4.3 %, S2 5.8 %, S3 1.6 %, S4 7.7 %.
- **Flagged bursts** (≥ 3 such images, or ≥ 30 % with ≥ 2): **B85** (the coordinator's example; S4, 8 of 12 images), **B84** (S2, 7 of 13) and **B82** (S1, 4 of 11).
  - All three are TS +2, run 4, 1.4× extender, 11.8–15.4 m.
  - Two more bursts (B213, B224) have one image each with a crop note; they are below the rule.
- **The cause is the 1,400 px cap in `stage2.py`:**
  - A crop is meant to be the marked cell(s) plus one cell on each side. With a large wide panel (large AF box, close bird, 1.4×) the cell is 600+ px wide, the wanted side exceeds 1,400 px, and the crop is cut to 1,400 px around the cell centre. The safety margin is lost, and a cell call that is off by one puts the head outside.
  - Capped crops miss in 24/130 images (18.5 %); uncapped ones in 9/580 (1.6 %). With cells > 600 px the rate is 31.5 %, against 1.5–3.3 % below that.
  - 82–92 % of the flagged bursts' images were capped. The rate is 12.2 % on 1.4× bursts and 2.5 % on bare-lens bursts.
- **By arm:** the per-burst share of window images `not_in_crop` / `cut_off` is 0.072 at TS −2 and 0.132 at TS +2 (p 0.41).
- **In the primary sample only B82 is flagged** (share 0.00 on 5 judged frames).
  - B84 (4 judged, all sharp) and B85 (2 judged) would probably have entered the primary with correctly placed crops. Their shares can't be known.

| Variant | n | Difference | 95 % CI | p | Run level |
|---|---|---|---|---|---|
| b Drop the misplaced-crop bursts | 18 / 7 | +0.124 | [−0.085, +0.325] | 0.356 | +0.150, p 0.208 |
| a1 + a2 + b | 15 / 3 | +0.058 | [−0.228, +0.316] | 0.754 | −0.022, p 0.944 |

**c. Sharp rate against crop size** (images > ~1.15 MP may have been downscaled before an agent rater saw them)

- **Crop sizes:** 768–1,401 px square plus the 20 px label. 36.9 % of the 710 ordinary rater-images exceed 1.15 MP (median side 851 px, MP quartiles 0.61 / 0.74 / 1.63). All REFs are 0.61 MP.
- **Raw bands, all stage-2 bursts, frames t0−2…t0+14:**

  | MP | ≤ 0.7 | 0.7–0.9 | 0.9–1.15 | 1.15–1.5 | 1.5–2.1 |
  |---|---|---|---|---|---|
  | Judged images | 314 | 37 | 57 | 50 | 151 |
  | Sharp share | 0.69 | 0.78 | 0.56 | 0.62 | 0.53 |

  - Large crops come with the head far from the AF box, which mostly means flight frames. Hence the raw fall with size.
- **Within (burst, rater) strata**, which removes the scene and the rater:
  - large minus small −0.028 (34 strata, 302 images), permutation p 0.60;
  - within (burst, rater, phase): +0.030, p 0.69;
  - within-stratum slope −0.046 per MP, p 0.39.
  - **No sign that large crops were called sharper.**
- **Crop size by arm:**
  - primary sample: mean 1.13 MP (TS −2) vs 1.01 (TS +2), p 0.54; share > 1.15 MP 0.38 vs 0.31, p 0.64;
  - all 61 eligible takeoffs: 1.13 vs 1.28 MP, p 0.32.
  - The arms don't differ.
- **Primary on crops ≤ 1.15 MP only:**
  - ≥ 5 judged: 12 / 5, +0.131 [−0.130, +0.382], p 0.45 (run level p 0.46);
  - ≥ 3 judged: 15 / 7, +0.007, p 0.96.
- **Primary on crops > 1.15 MP only, ≥ 3 judged:** 11 / 5, −0.014, p 0.95.

### 8.9 Stage-2 material defects for future blind builds

These are descriptive, from §8.8.
1. **Centre the REF on the stage-1 rater's head target** (the same cells as the ordinary crop), not on the AF-box / predicted-head centre. 22 of 86 REFs missed the head, and 17 of those were body-box frames.
2. **Don't truncate the one-cell margin at the 1,400 px cap.** Split a large target into two ≤ 1,072 px crops, which also keeps every image under 1.15 MP, or shrink by resampling and say so. Capped crops missed the head 12× as often.

### 8.10 Reading

**Design.**
- Setting ≡ run ≡ scene. The primary rests on 10 runs, 7 at TS −2 and 3 at TS +2.
- The 3 TS +2 runs are:
  - run 4: 1.4× at 700 mm, grass and small birds in a chestnut tree, 15 m;
  - run 9: tits in a dense bush, 8 m;
  - run 18: lawn and trees, about 64 m.
- The TS −2 runs are mostly bushes and foliage at 8–21 m, plus far lawn birds (runs 16 and 19).
- The effective n is the runs, so any scene or distance difference between runs can pose as a TS effect, or hide one. The distance gap is large: a median 40 m against 10 m, and 3.6 m against 0.17 m of DOF.

**Findings** (pre-declared, blinded, tested):
1. **No difference in head sharpness after takeoff between TS −2 and TS +2 at A/D +2, when the bird was located:** +2.6 points [−24.9, +27.8], p 0.86; run level exact p 0.64.
   - This is a low-power null: the MDE is about 39 points. Differences of about 25–35 points in either direction are not excluded, and it is not evidence of equivalence.
   - Every declared sensitivity agrees, as do the rater-session variant and the post hoc checks a–c.
2. **Box on the bird after takeoff: no TS effect once the extender run is separated.** Bare lens +1.1 points [−25.9, +27.9]; run level p 0.53. The burst-level −17.9 (p 0.08) sits in run 4 (1.4×).
3. **Rating reliability is moderate to poor where it matters:** κ 0.56 overall, 0.25 in the post-takeoff window, which rests on only 13 images.
4. **Stage-2 material defects are real and quantified:** the REF centring (22/86 REFs miss the head) and the 1,400 px cap (18.5 % misses when capped). Neither changes the primary.
5. **Crop size and possible downscaling did not inflate sharp calls,** and crop size doesn't differ by arm.

**Leads:** none for TS. The fly-only (+16 points, n 4/2) and bare-lens (+16 points, p 0.33) primary estimates are noise-level and aren't leads.

**Not tested:** whether TS changes the pull of focus onto clutter at another distance while the box stays on the bird, as a direct measure. The primary includes such frames as "soft" but cannot separate them. `FIELD-PARK1-LENS.md` §8 found no TS effect on excursions either, with an MDE of about a doubling.

**What would answer the question:** the §7.8 design.
- Switch C1/C2 after every takeoff, and aim for 40+ located takeoffs per arm. At the observed SD of 0.32 that gives an MDE of about 20 points.
- Get more takeoffs located: the box endpoint and the locator pass rejected in §4.1.
- Build the crops with the fixes in §8.9.

### 8.11 Proposed AF-FINDINGS text (not applied)

**New entry after F29:**

> - **F30 ~ (field, underpowered, confounded). In a real park, TS −2 and TS +2 (A/D +2) gave the same head sharpness after takeoff** (park field test 1, `FIELD-PARK1-ANALYSIS.md` §8; blind 1:1 ratings by 4 agent raters, analysis pre-declared in §4.1).
>   - Share of frames t0…t0+14 with the head sharp, when the bird was located: TS −2 0.66 (18 takeoffs, 7 runs), TS +2 0.69 (8 takeoffs, 3 runs). Difference +2.6 points [−25, +28], permutation p 0.86; run level +7 points, exact p 0.64. Every pre-declared sensitivity is null.
>   - Box on the bird after takeoff: −18 points [−37, +2], p 0.08, all from one TS +2 run on the 1.4× extender. Bare lens +1 point [−26, +28]; run level p 0.53.
>   - **Limits:**
>     - settings were shot in runs, so setting ≡ run ≡ scene, and half the TS +2 takeoffs were far birds (about 64 m);
>     - only 26 of 61 eligible takeoffs had ≥ 5 judgeable frames, so the MDE is ≈ 39 points;
>     - rater agreement was κ 0.56 (0.25 in the post-takeoff window).
>   - Only a large TS effect is excluded.

**F25**, replace the "Limit" bullet with:

> - Limit: the screen twigs are drawn in the same plane as the bird. TS's documented use, an obstacle at a different distance pulling focus, is untested on the screen. The park field test (F30) found no TS difference in head sharpness or box holding after takeoff in real clutter, but it could only have detected differences of about 40 points.

**F13**, add a bullet:

> - Park field test (F30): box on the bird after takeoff was lower at TS +2 at burst level (−18 points, p 0.08), the F13 direction. That is one TS +2 run on the 1.4× extender; on the bare lens it's +1 point. No support for F13.

**Limits, "Few differences survive"**, end the bullet with:

> … so as of 2026-09-24 no setting contrast is established, on the screen or in the park field test (F30).

**Recommendation 1**, first line:

> **Tracking sensitivity: no preference from the screen tests or the park field test (F25, F30)** (revised 2026-09-24).

### 8.12 Choices made in phase B that §4.1 left open

| Point | Choice | Does it matter? |
|---|---|---|
| "First 2 takeoffs of the session" | The first 2 bursts in time order whose main rater said takeoff = yes (B1, B2). B2 has t0 = 0, so only B1 was eligible | No: the first-2-eligible and no-exclusion variants give the same sample, because B1 and B3 have < 5 judged frames |
| The ≥ 5 rule for calibration bursts | Mean of the four raters' judged counts | No: no calibration burst reaches 5. At ≥ 3 both rules give the same sample |
| Rater centring (4b) | The rater's mean over all their stage-2 bursts, with the within-sample mean as a second variant | Both null |
| Distance bands | < 12 / 12–25 / > 25 m, plus a 6–25 m match. Chosen after a first look at the per-burst table | All null |
| Stratified statistic | Stratum-weighted difference over strata with both arms, with a within-stratum permutation | – |

### 8.13 Files

- **Scripts:** `$MAGPIE_RAWS/park1-work/park/phaseB/{common,integrity,primary,calib,posthoc,verify}.py`, copied to `<repo>/analysis-scripts/park1/phaseB/`.
- **Outputs** (same folders): `integrity.txt`, `primary.txt`, `calib.txt`, `posthoc.txt`, `verify.txt`, `bursts_primary.csv`, `bursts_box.csv`, `locatable_bursts.csv` and `crops_geometry.csv`. All are keyed by B, with no blind IDs.
- **Keyed outputs, outside the repo:** `$MAGPIE_RAWS/park1-work/park/phaseB_keyed/`.
- **Inputs, read only:**
  - `park_blind/ratings_*_R{1..4}.csv` and `park_blind/stage2/{ASSIGNMENT,manifest_stage2,stage2_ratings_S1..4}.csv`;
  - `park/blind_key.csv` and `park/stage2_key.csv`;
  - the frozen copy in `$MAGPIE_RAWS/park1-blindkey/stage2_ratings_final/`.
- **Nothing was written** into `park_blind/` or `park_blind2/`, and no key was copied into the repo.
