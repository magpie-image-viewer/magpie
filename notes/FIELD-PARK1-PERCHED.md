# Field test 1 (park, 2026-09-24): perched-bird sharpness baseline, blinded material

**Status 2026-09-25:** ratings complete and frozen, integrity checked, **unblinded**; results in §6–§10 (appended after §5). §1–§5 and the status bullets below are unchanged from before rating.

**Status of this file**
- §1 (pre-declaration) was written on 2026-09-24 at about 20:20 EEST, **before any rating material was built and before any perched frame was rated**. It was fixed from metadata only: frame counts, AF-box geometry, stage-1 burst-level calls (takeoff, bird_judgeable, scene, clutter, notes). No perched sharpness rating exists yet.
- Sections after §1 describe the build and were added after it ran. Nothing in §1 was changed after the build started; any later deviation is listed in §3 as a deviation.
- No setting outcome of any kind has been computed. The perched material does not unblind anything.

**Question.** How often does the camera have the perched bird's head sharp while the AF box is on it? This is the baseline against which the takeoff phase (FIELD-PARK1-ANALYSIS.md §4) is read: if perched heads are sharp only, say, 60 % of the time, a 60 % post-takeoff share is not a tracking loss.

## 1. Pre-declaration (fixed before building)

### 1.1 Sample

- **Bursts:** the park1 candidate bursts (1-s-gap bursts with ≥ 10 frames, whole-area tracking on; FIELD-PARK1-ANALYSIS.md §2.2) whose stage-1 **main** rater called `takeoff = no` and `bird_judgeable = yes`.
  - Main raters: R1 orders 1–62, R2 63–124, R3 125–185, R4 186–238 (`park_blind/ratings_bursts_R{1..4}.csv`, mapped with `park/blind_key.csv`).
  - Count: **124 bursts, 3,043 frames.** By setting: TS −2 / A/D +2 49, TS +2 / A/D +2 52, TS −2 / A/D 0 16, TS 0 / A/D +2 5, TS +2 / A/D 0 2. They come from all 19 runs.
  - WAT-off bursts are excluded (user instruction); they are not among the 238 candidates anyway. The two WAT-off jay bursts re-admitted for H3 are not used.
  - `takeoff = unclear` (8 bursts) and `bird_judgeable = no` (5 no-takeoff bursts) are excluded.
  - "Perched" here means "no takeoff": the stage-1 notes show many of these birds walking or feeding on the ground (wagtails, crows), hopping in place, clambering (tits) or preening. That is the realistic "before takeoff" state and is kept.
- **Frames per burst: K = 5, evenly spaced, first and last included.** For a burst of n frames (0-based index in the 1-s-gap burst), the frames are `j_i = floor(i·(n−1)/4 + 0.5)`, i = 0…4. The rule is deterministic, uses no random number and ignores box state, sharpness and every other outcome. 620 frames in total.
  - **Deviation from the coordinator's example (up to 8 frames):** 124 bursts × (8 + 1 wide sheet) plus a 6-burst calibration set in 4 lists would be ~290 images per rater, over the ~220 cap. With K = 5 it is 6 images per burst, 210–216 per rater. More bursts beat more frames per burst here: the between-burst (scene, bird, distance) spread is what the comparisons in §1.5 need.
- **Box-off frames are sampled, not dropped.** The frame sample ignores box state. Every sampled frame gets a crop.

### 1.2 Box state (objective, from the maker notes; never shown to the rater)

Per sampled frame, from `field/park1/frames.csv`:
- `head`: a single subject box that is square (Canon's head/eye box);
- `body`: a single subject box that is not square;
- `none`: no subject box: multi-point frame (the camera had no subject; it lists in-focus points instead), or a degenerate `0,0,0,0` box. In the 620 sampled frames: 406 head, 185 body, 29 none.

**Why only `none` is objective:** a rule that calls a subject box "off the bird" when its centre leaves the local track (> 1–3 head sizes from the median of ±8 neighbouring subject boxes) was checked against the stage-1 raters' `box_on_bird` calls on the pre-takeoff (perched) frames of takeoff bursts (182 frames; `perched/explore_box.py`). It found 0 of the raters' 4 "box not on the bird" frames at any threshold, while `none` matched the raters' `none` 8/8. So a subject box on another bird or object can't be detected from metadata. Such frames are identified by the rater instead (§1.3: the crop, placed at the box, doesn't show the target: `not_in_crop` / `which_bird`) and are counted, but their head sharpness can't be rated from this material.

### 1.3 Material

**Crops (rated), true 1:1 pixels, no AF box drawn, from the full-size embedded JPEG:**
- `head` frame: centred on the head box; side = clip(1.5 × box size, 768, 1024) px.
- `body` frame, box ≤ 890 px: centred on the body box; side = clip(1.15 × box size, 768, 1024), so the whole box (and so the head) is inside.
- `body` frame, box > 890 px: side 1024, centred on the predicted head: the nearest head-box frame h within ±15 frames gives the head's relative position inside the body box of the body-box frame nearest to h (≤ 3 frames from h), applied to this frame's body box (blind.py's rule, window widened from ±5 to ±15 because a perched bird's pose is stable). Without such an h, the body-box centre.
- `none` frame: at the **last box position**: the crop centre and side of the previous frame with a subject box; if there is none before it, the next one.
- The side is capped at 1024 px so that a crop plus its 20-px label stays under ~1.15 MP. Larger images are downscaled before an agent rater sees them (documented vision-input limit; not tested here), which would undo the 1:1.
  - Consequence, fixed now: for head boxes > 682 px (19 sampled frames, very close birds) the crop shows the central 1024 px of the head, not all of it; for body boxes > 1024 px without a head prediction (about 20 frames) the head may be outside or cut.
- Crops are clamped inside the image (the crop keeps its size and shifts inward).
- **Image order within a burst is random** and the images are labelled only `<ID>  image k` (k = 1…5). No frame index, time or burst length reaches the rater, so a rater can't expect "first frame soft" or "last frame settled".
- JPEG quality 95, 4:4:4 chroma, written by PIL from decoded pixels (no EXIF, no maker notes).

**Wide view (not rated), one sheet per burst, ≤ 1080 × ~820 px:**
- Top: the **target panel**, a downscaled region (2:1) around the target bird with a cyan ring around it. The **target** is defined as the bird under the burst's first subject box (earliest frame with a single, non-degenerate box). Region width = clip(10 × box size for a head box, 4 × box size for a body box; 2048–8192 px).
- Bottom: one small panel per crop, labelled `image k`: a region 3 × the crop side around the crop, with the crop's outline in yellow. No AF box is drawn anywhere. The panels let the rater see where each crop sits and which bird it shows.
- Because `none` crops sit at the last box position, their panels look the same as box-on panels. The rater therefore can't tell a no-box frame from a box-on frame, so the `none` vs box-on comparison (E3) is not exposed to rater expectation.

**No REF image.** af_field's `es_rel` is not a head-sharpness score in the field (FIELD-PARK1-ANALYSIS.md §1, issue 3: it rates back-focused frames ≥ 1 because the box holds a sharp background). A REF picked by it would sometimes show a back-focused frame as "the best". Instead the rater looks through the burst's 5 crops first (same bird, same place) and then rates each crop **in absolute terms**: if none of them is crisp, none is `sharp`.

### 1.4 Rating (per image)

Reusing STAGE2-INSTRUCTIONS.md wording, adapted:
- `rating`: `sharp` / `soft` / `cant_judge`, about the target bird's head (eye, eye rim, face, crown).
- `blur` (for `soft`): `defocus` / `motion` / `unclear`.
- `clutter_sharp` (required for `soft`, optional for `cant_judge`, empty for `sharp`): `yes` if something at another distance than the bird (twig, leaf, grass, ground, background, another bird) is visibly crisper than the head in the crop, else `no`.
- `reason` (for `cant_judge`): `not_in_crop`, `cut_off`, `hidden`, `from_behind`, `which_bird`, `too_small`, `other`. (`too_small` is added for far birds at 1:1.)
- One CSV per rater: `park_blind2/perched_ratings_Q<k>.csv`, columns `rater,order,id,image,rating,blur,clutter_sharp,reason,notes`.

### 1.5 Endpoints, comparisons, exclusions (fixed now, before any rating)

"Judged" = `sharp` or `soft`. `cant_judge` images are dropped from every share and reported by reason and box state.

**Endpoints**
- **E1, perched head-sharp share.** Per burst: p_b = sharp / judged, for bursts with ≥ 2 judged images. Reported as the mean over bursts with a 95 % bootstrap CI over bursts (10,000 resamples) and a cluster bootstrap over runs (resample runs, keep all their bursts). Also the pooled frame-level share (cluster bootstrap over bursts) and the share of bursts with 0 / all images sharp.
- **E2, clutter-sharp share.** Pooled over judged images: the share that is `soft` with `clutter_sharp = yes` (focus on something else); and the same among `soft` images. Per burst as a sensitivity. Same CIs as E1.
- **E3, box-off frames.** Share sharp among judged `none` images (no subject box) vs among judged subject-box images: pooled difference with a cluster bootstrap over bursts, and the within-burst paired difference over bursts with both kinds. Also reported: `head` vs `body` box images (descriptive), and the count and share of subject-box images the rater marks `not_in_crop` or `which_bird` (the box, and so the crop, on something other than the target; an upper bound because a body-box crop can also miss the head).

**Rater handling**
- Calibration bursts (rated by all 4 raters): agreement on the 30 shared images (raw agreement, Fleiss κ for sharp / soft / cant_judge, and for sharp vs soft among images all four judged), and the spread of per-burst shares across raters. In every endpoint a calibration burst's p_b is the mean of the raters' p_b; for frame-level pooling each image contributes the mean of the judging raters' sharp indicators.
- Rater sensitivity: permutation tests stratified by rater, and p_b centred on each rater's mean over their own (non-calibration) bursts. The lists are balanced over runs (§1.6), so rater strictness cannot masquerade as a run/setting effect.

**Comparisons** (all exploratory; settings were shot in runs, so setting ≡ run ≡ scene)
- **C1, perched baseline vs the takeoff pre-t0 phase,** when the stage-2 ratings (`park_blind/stage2/stage2_ratings_S{1..4}.csv`) are complete: stage-2 images of kind `frame` at t0−2 and t0−1 (the REF is excluded: it was selected as the best frame), judged sharp/soft, each burst by its assigned stage-2 rater (calibration bursts: mean of raters).
  - Main contrast: perched subject-box images (to match stage 2's `af_on_bird_pre = yes` scope) vs pre-t0 images, pooled share difference with a cluster bootstrap over bursts. Sensitivities: all perched images; restricted to runs holding both kinds, with burst labels permuted within run.
  - Known non-comparabilities, to be reported with the result: different raters (S vs Q), stage 2 had a REF and crops placed from stage-1 head zones (768–1400 px, 245 of 737 images > 1.15 MP), and pre-t0 frames are the last frames before a takeoff (crouch, head movement).
- **C2, species darkness:** `tone` from `analysis-scripts/park1/phaseA2/species.csv` (analyst labels from H3, made by eye before any sharpness rating, not blind to settings; species is not an outcome). Main: dark vs light, per-burst shares, **restricted to 8–40 m and stratified by distance band (8–16, 16–40 m)**, because darkness is confounded with distance (dark birds are 30/36 at ≥ 16 m, light birds 59/66 at < 16 m). Test: permutation of tone labels within band; cluster (run) bootstrap CI. Jay (6) and black-and-white (woodpecker/magpie, 16) are reported descriptively.
- **C3, clutter:** the stage-1 main rater's `clutter` (clear / some / dense). Trend test: permutation of the Spearman correlation between clutter rank and p_b; sensitivity stratified by distance band. Plus E2 by clutter level.
- **C4, distance:** Spearman of p_b with log lens distance (burst median `fd_m`), permutation p; shares by band (< 8, 8–16, 16–40, > 40 m); the same with DOF.
- **C5, settings (exploratory; perched frames are not what the settings are for):** TS −2 / A/D +2 vs TS +2 / A/D +2, difference in mean p_b. Tests: exact run-level permutation of run means (8 vs 6 runs, C(14,6) = 3,003 relabellings); burst permutation stratified by time block (FIELD-PARK1-ANALYSIS §2.5) and by distance band. TS −2 / A/D 0 (one run, woodpecker) and the TS 0 / TS +2 A/D 0 bursts: descriptive only.
- **Multiplicity:** the four main tests (C2 within-band, C3 trend, C4 Spearman, C5 run-level) are Holm-corrected together. Everything else is descriptive or a sensitivity, and labelled so.
- **Power (assumption, not measured):** with a per-burst SD of p_b of 0.30, E1's 95 % CI half-width is about ±6 points over ~110 bursts (±8 with a run design effect of 2). For two groups of ~50 bursts the MDE (80 % power, two-sided α 0.05) is ≈ 17 points, ≈ 24 with the run design effect. The run-level TS test is weaker still (8 vs 6 runs).

**Exclusions** (complete list)
- bursts outside §1.1;
- `cant_judge` images (from shares only);
- bursts with < 2 judged images (from per-burst means only; they stay in the pooled frame-level shares);
- if a rater's list is incomplete, the completed bursts are used and the gap is reported.

### 1.6 Blinding, lists and randomisation

- **IDs:** 5 random letters (alphabet `ACDEFGHJKLMNPQRTUVWXY`), none equal to a stage-1 ID, from Python `secrets`. The image order within a burst and the burst order within each list also come from a `secrets`-drawn seed. That seed and the mapping live **only in the key** (§2), on purpose: the repo will hold the scripts and this report, and a published seed for these would let anyone with repo access regenerate the key.
- **Public seed 20260925** (numpy `default_rng`) fixes the calibration choice and the list assignment, which are reproducible and reveal nothing per ID.
- **Calibration set:** 6 bursts from 6 different runs: 2 TS −2 / A/D +2, 2 TS +2 / A/D +2, 1 TS −2 / A/D 0, 1 TS 0 / A/D +2 or TS +2 / A/D 0; random within stratum. Every rater rates them.
- **Four lists Q1–Q4:** the other 118 bursts are dealt within each run (runs in time order, bursts shuffled) to the allowed rater with the fewest bursts so far (ties: fewest bursts of that setting, then random). **No burst goes to Qk if stage-1 rater Rk handled it** (as stage 2 did), in case the same agents are reused; the calibration bursts are the exception. Each list is in random order with the calibration bursts interleaved. Target load: 35–36 bursts, 210–216 images per rater.
- **The folder `park_blind2/` holds only rater material:** the burst folders, `RATING-INSTRUCTIONS.md`, `ASSIGNMENT.csv`. The key and the scripts stay in `scratchpad/perched/`. exiftool must find no EXIF / maker notes in any image.

### 1.7 Amendments after a 6-burst geometry test, before the real build and before any rating (2026-09-24, about 20:25; the first real build ran at 20:28, the final one at 20:31)

A test build of the first 6 bursts (B0, B5–B9, into `perched/test_out/`, not given to anyone) was inspected for geometry only: whether the target's head lies inside the crops and whether the wide sheet identifies the target. No rating was made or recorded. The analyst saw these images, and the two no-box bursts' frames at 1/8 scale (A3), in doing so. Changes:

- **A1, every crop is 1024 px** (was 768–1024 by box size). In B6 the camera's head box sat on a second crow for 16 of 19 frames and, in other frames, a few hundred px off the head: bigger crops keep the head inside more often at no cost in scale. Still < 1.15 MP with the label.
- **A2, pass B rescues box-off frames.** In B6 the box left the target (the ringed hooded crow) for another crow, so a crop at the box can't show the target. The §1.2 plan (count such frames, don't rate them) would drop them, against the coordinator's instruction. So:
  - the wide sheet's small panels show a 3 × 3 grid of crop-sized cells around each crop (crop = centre cell `C`, yellow), plus a legend;
  - for `cant_judge` with reason `not_in_crop`, `other_bird` (new reason: the crop shows a different bird), `which_bird` or `cut_off`, the rater gives `target_zone`: the cell of that image's panel holding the target's head (`TL T TR L R BL B BR`), or `out`;
  - **pass B** (after all pass-A lists are complete; script `perched/build_b.py`, tested on fake ratings): each such image gets a new 1024-px 1:1 crop shifted by one cell (`not_in_crop`, `other_bird`, `which_bird`) or half a cell (`cut_off`) toward the zone. For calibration bursts an image is rescued if ≥ 2 of the 4 raters gave a zone (the modal zone; ties → lowest rater number);
  - **controls against expectation bias:** as many control crops as rescues, drawn with the public seed 20260926 from pass-A images judged sharp/soft by the same list's rater (same burst if possible, else same list), re-cropped at a random offset of ±0.3 × side so that their head is off-centre too. Rescues and controls are mixed, renumbered `b<m>` at random, and rated by a **different** rater (Q(k mod 4)+1; calibration bursts: the rater with the fewest pass-B images), who is not told which is which;
  - pass-A output columns become `rater,order,id,image,rating,blur,clutter_sharp,reason,target_zone,notes`; pass-B output `passB_ratings_Q<k>.csv` has the same columns with `target_zone` empty;
  - control agreement (pass B vs pass A on the same frames) is reported. If it is below 0.7 on sharp vs soft, the rescued part of E3 is flagged as unreliable.
- **A3, two bursts have no subject box in any frame** (B31 wagtail, B91 blue tit; every frame multi-point), so no "last box position" exists. The analyst located the head by eye on 1/8-scale full frames (position only; `perched/locate/`; B91's two in-between frames interpolated linearly), and crops are placed there (`crop_rule = manual`). Their 10 images are all `none` frames.
- **A4, the wide sheet's target panel is wide** (clip(24 × head box or 6 × body box, 4096, 8192) px shown at 1076 × 380): the first version (≥ 2048 px) showed the target frame at ~1/2 scale, i.e. that frame's sharpness, which could anchor the rating of the same frame.
- **A5, E1 is restricted to "box on the bird" images, as the question asks.** E1 (main) = pass-A images of frames with a subject box whose crop shows the target and was judged: the box is on or next to the target by construction. `none` frames and pass-B rescued frames go to E3 (box off the bird). E1 over all judged images (pass A + pass B) is a sensitivity. A box on a twig within ~400 px of the head still counts as "on the bird" here (limitation).
- **E3 box-off definition, updated for A2:** box-off = `none` frames (judged in pass A, or rescued in pass B) plus subject-box frames rescued in pass B (the box was on another bird or object). Compared with E1's images: pooled difference, cluster bootstrap over bursts; within-burst paired over bursts with both.
- **A6, list assignment: run balance first.** The §1.6 rule (never Qk for Rk's bursts, then fewest bursts) put all four jay bursts of run 13 and none of run 12 in Q4's list, because R4 had handled every exploratory-setting burst. The rule is now, per burst within each run (runs in time order, bursts shuffled with the public seed): (1) the rater with the fewest bursts of this run so far; (2) among those, prefer a rater other than the burst's stage-1 rater; (3) fewest bursts overall; (4) random. Result: every rater gets a near-equal share of every run; 9 bursts go to the Qk whose stage-1 counterpart Rk handled them (they matter only if the same agent instances are reused).

## 2. Build (after §1; nothing rated)

**Commands** (scratchpad `…/scratchpad/perched/`, raws only read):

```
python3 explore_box.py > explore_box.txt        # §1.2 box-state check (metadata + stage-1 box_on_bird only)
python3 build.py --test 6 --out perched/test_out -j 6   # geometry test behind §1.7 (deleted afterwards)
python3 build.py -j 12 > build.log              # the material and the key (refuses to run twice)
python3 check_blind.py > check_blind.txt        # verification (analyst-side output, never in park_blind2/)
python3 build_b.py --ratings test_passB/fake --out test_passB/out --key-out test_passB/key_passB_test.csv
                                                # pass-B test on fake ratings (outputs deleted afterwards)
```

**Rebuild before any rating.** The first real build was discarded unseen by any rater: one new ID (`RYFDF`) contained a stage-1 ID (`YFDF`, a different burst). `build.py` now rejects any new ID that contains a stage-1 ID, and the material was rebuilt. IDs and orders changed; the calibration set and the list assignment (public seed) are identical in both builds.

**Output folder** `…/scratchpad/park_blind2/` (272 MB, 746 files): 124 burst folders, each with `<ID>_wide.jpg` (1080 × 1058) and `<ID>_i1…i5.jpg` (1024 × 1044: 1024 × 1024 of 1:1 pixels plus a 20-px label), `ASSIGNMENT.csv`, `RATING-INSTRUCTIONS.md`. Nothing else.

**What was sampled** (`key_images.csv`; `check_blind.txt`):

| Box state | TS −2 / A/D +2 | TS +2 / A/D +2 | TS −2 / A/D 0 | TS 0 / A/D +2 | TS +2 / A/D 0 | All |
|---|---|---|---|---|---|---|
| head | 165 | 175 | 55 | 7 | 4 | 406 |
| body | 68 | 72 | 25 | 14 | 6 | 185 |
| none | 12 | 13 | 0 | 4 | 0 | 29 |

- Crop placement: head-box centre 406; whole body box inside 116; predicted head (±15 frames) 49; body-box centre (large body box, no head prediction) 20; last box position 17; next box position 2; analyst-located (A3) 10.
- The 29 `none` images come from 10 bursts; B31 and B91 (no box in any frame) supply 10 of them.
- Target panel from the first subject box: head box in 85 bursts, body box in 37, analyst-located in 2.

**Lists** (`ASSIGNMENT.csv`):

| Rater | Bursts | Images (5 rated + 1 wide per burst) | Of which calibration |
|---|---|---|---|
| Q1 | 35 | 210 | 6 bursts, 36 images |
| Q2 | 36 | 216 | 6 / 36 |
| Q3 | 36 | 216 | 6 / 36 |
| Q4 | 35 | 210 | 6 / 36 |

- **Calibration set:** 6 bursts from 6 different runs: 2 TS −2 / A/D +2, 2 TS +2 / A/D +2, 1 TS −2 / A/D 0, 1 TS 0 / A/D +2. Which bursts they are, with species and distance, is in the key only (`check_blind.txt`): listing them here would let a reader of the repo attach settings to the calibration IDs by content.
- **Balance of the 118 non-calibration bursts** (counts per rater):

  | | TS −2 / A/D +2 | TS +2 / A/D +2 | TS −2 / A/D 0 | TS 0 / A/D +2 | TS +2 / A/D 0 | block 1 / 2 / 3 / 4 | dark / light / jay / b-w | < 8 / 8–16 / 16–40 / > 40 m |
  |---|---|---|---|---|---|---|---|---|
  | Q1 | 11 | 11 | 4 | 2 | 1 | 13 / 5 / 8 / 3 | 8 / 16 / 1 / 4 | 6 / 12 / 9 / 2 |
  | Q2 | 11 | 14 | 4 | 1 | 0 | 13 / 5 / 8 / 4 | 7 / 18 / 1 / 4 | 6 / 14 / 6 / 4 |
  | Q3 | 11 | 13 | 4 | 1 | 1 | 13 / 5 / 8 / 4 | 8 / 17 / 1 / 4 | 4 / 15 / 8 / 3 |
  | Q4 | 14 | 12 | 3 | 0 | 0 | 13 / 4 / 8 / 4 | 10 / 13 / 3 / 3 | 2 / 14 / 9 / 4 |

  Every run is split as evenly as four lists allow: per run, the raters' counts differ by at most 1 (per-run table in `check_blind.txt`). 9 bursts sit with the Qk whose stage-1 counterpart Rk handled them (A6).

### 2.1 Verification (`check_blind.py` → `check_blind.txt`: ALL CHECKS PASSED)

- Folder content: only the 124 ID folders (6 images each), `ASSIGNMENT.csv`, `RATING-INSTRUCTIONS.md`.
- **Metadata:** exiftool (`-G1 -a`) finds only the System, File, JFIF, Composite and ExifTool groups in all 744 images: no EXIF, no maker notes, no XMP.
- Largest image 1.143 MP (limit 1.15).
- Text scan of `ASSIGNMENT.csv` and the instructions for settings, file names, capture times, lens / ISO values and stage-1 IDs: none.
- Key: 620 image rows, 5 per burst, image numbers a permutation of 1–5; the sampled frames equal the §1.1 rule in every burst; within-burst correlation between frame rank and image number +0.01 (random).
- **Key ↔ pixels:** 8 random images match a fresh 1:1 crop of their keyed raw frame with r = 0.998–1.000 (mean |difference| 0.4–1.0 grey levels, JPEG re-encoding). The same crop window on another frame of the same burst gives r = −0.04 to 0.44, so the test discriminates.
- Lists: each non-calibration burst in exactly one list, calibration bursts in all four. Burst order vs capture order per list: Spearman 0.33 / 0.03 / −0.04 / 0.15 (random permutations of 35–36 bursts; SD ≈ 0.17).
- **File-system leaks, found and fixed after the build:** the files had been written in capture order, so their modification times and inode numbers followed capture time (Spearman 0.995 with the burst index). The folder was re-copied file by file in a random order (`diff -r` identical) and every mtime set to one constant. After the fix: inode vs burst index Spearman −0.11 to +0.02, one distinct mtime. `build_b.py` writes pass B in random order with constant mtimes (checked on the fake-ratings test: rescue/control alternation in inode order, lag-1 autocorrelation 0.02).

### 2.2 Key

| File (outside `park_blind2/`) | Content | sha256 |
|---|---|---|
| `…/scratchpad/perched/key_bursts.csv` | ID → B, stage-1 ID and rater, setting, run, block, distance, DOF, lens, species, tone, scene, clutter, target frame, list, calibration flag, secret and public seeds | `b2e6cc99c30a1635319474c5e98389769514acb971ea23503e47fd65240e2d86` |
| `…/scratchpad/perched/key_images.csv` | ID, image → frame, dir/file, box state, AF box, crop rule and window | `a7508f76c44b23278e11607df3500d654113f2c089f926d96ab08eddb1e252fd` |

- Rater files: `ASSIGNMENT.csv` `4f70448119e4bd2da01c0b17918bc5092acb3f02b8c4d408d0446413ba64a8a7`, `RATING-INSTRUCTIONS.md` `1ceedce9662f6ec6fd314a713cbef04d59ecddf6d1fdc1ef882f26c8b60daa3b`.
- `check_blind.txt` holds the calibration IDs with their settings: it is part of the key and stays in the scratchpad.
- The key lives only in the session scratchpad (tmpfs). If it is lost, IDs can be recovered by pixel-matching crops to raws (§2.1 method). Back it up after rating, not into the repo before.
- `build.py` refuses to run again once `key_bursts.csv` exists (a re-run mints new IDs); `build_b.py` refuses to overwrite `passB/`.

## 3. Deviations from §1 (complete list)

| Item | §1 said | Done | Why / when |
|---|---|---|---|
| Frames per burst | coordinator's example: up to 8 | 5 | image cap (§1.1), fixed before building |
| Crop side | 768–1024 by box size | 1024 always (A1) | geometry test, before the real build |
| Box on another object | counted, not rated | rescued in pass B with controls (A2) | geometry test (B6), before the real build |
| Bursts without any box | not foreseen | analyst-located heads, B31 / B91 (A3) | first test run crashed on them, before the real build |
| Target panel | ≥ 2048 px wide, 2:1 | ≥ 4096 px, 1076 × 380 (A4) | it showed the target frame's sharpness, before the real build |
| E1 | all judged images | box-on-bird images; all images as a sensitivity (A5) | the question is "while the box is on it"; before the real build |
| List rule | never Qk for Rk's bursts first | run balance first (A6) | one list took all jay bursts; before the real build |
| IDs | not equal to a stage-1 ID | never containing one | first build discarded, before any rating |
| File times / inodes | not foreseen | randomised / constant | leak found after the build, before any rating |
| Wide sheet size | ≤ 1080 × ~820 | 1080 × 1058 (grid + legend) | A2 / A4 |

## 4. Threats to the measurement

1. **Which bird is "the target".** It is the bird under the burst's first subject box. In B6 the box then sat on a second crow for 16 of 19 frames, and in flocks (crows, pigeons, sparrows) the first box need not be the photographer's bird. Those images become `other_bird` / `which_bird` and depend on pass B.
2. **"Box on the bird" is inferred, not measured** (A5). A judged crop at the box means the box was on or near the target; a box on a twig within ~400 px of the head counts as "on". The metadata cannot tell a box on a second bird (§1.2: 0 of 4 found).
3. **Box-off evidence is thin.** Only 29 sampled images have no subject box (10 bursts, 10 of them from the two analyst-located bursts), plus whatever pass B rescues. E3's CI will be wide; treat it as descriptive unless pass B adds substantially.
4. **Crop misses.** 20 body-box images are centred on the body (no head prediction) and 19 last/next-box images sit where the bird was, not where it is (walking wagtails and crows, turning tits). Head boxes > 682 px (19 images) don't fit whole. These produce `cut_off` / `not_in_crop`, handled by pass B only if the rater gives a zone.
5. **Comparison with the takeoff pre-t0 phase (C1) is not like for like.** Stage 2 had a REF, crops of 768–1400 px placed from stage-1 head zones, and a different rater pool (S1–S4). **245 of stage 2's 737 images exceed ~1.15 MP** and are likely downscaled before an agent rater sees them (documented vision-input limit, not verified here); downscaling hides blur, which would make stage 2 look sharper than 1:1. Here every rated image is ≤ 1.07 MP.
6. **Absolute criterion without a REF.** Raters judge "clearly crisp in absolute terms". Stage 1 showed large rater differences (sharp counts 77 / 134 / 8 / 27 between R1–R4); the lists are balanced over runs, and the calibration set (30 shared rated images) measures agreement, but 30 images give a wide κ interval.
7. **Distance and species are confounded.** Dark birds are mostly ≥ 16 m, light birds mostly < 16 m (§1.5, C2). Far bursts (> 40 m: 14, all dark) will be `too_small` or soft at 1:1 whatever the AF did. C2 is therefore restricted to 8–40 m, where only 21 dark bursts remain (5 at 8–16 m).
8. **Setting ≡ run ≡ scene** (FIELD-PARK1-ANALYSIS §5.1). C5 is exploratory and weak (8 vs 6 runs), and perched frames are not where TS is supposed to act.
9. **Selection by stage-1 raters.** "takeoff = no" and "bird_judgeable = yes" are stage-1 main-rater calls, and the raters differed in strictness. R4's range held all the exploratory-setting bursts, so the selection rule differs by setting group. "No takeoff" includes walking, hopping, preening and bursts in which a second bird flies.
10. **Few frames per burst.** K = 5 makes per-burst shares coarse (steps of 0.2–0.25 after exclusions). The pooled frame-level share with a burst-cluster bootstrap is the stable estimate.
11. **Analyst exposure.** The analyst (who holds the key) looked at, for geometry only: the wide sheets of 3 test bursts (B0, B6, B8) and one crop of B6; the two no-box bursts at 1/8 scale; 2 final wide sheets (B77, B91); and 2 pass-B test crops of B77. The analyst also read the stage-1 notes, a few of which mention sharpness. No rating was made or recorded, and every rule was fixed before, or changed only for geometry reasons (§3).
12. **Leak paths outside the folder.** The repo holds per-burst settings (`field/park1/*.csv`, `analysis-scripts/park1/phaseA/*.csv`), and FIELD-PARK1-ANALYSIS.md §2.3 ties scenes and species to runs (for example the woodpecker bursts are all TS −2 / A/D 0). A rater who reads the repo could guess settings from content. Frame counts no longer help: each burst shows exactly 5 images in random order. The build scripts in the repo carry only the public seed; the ID mapping needs the secret seed in the key. **Give raters access to `park_blind2/` only.**
13. **Agent image limits.** Rated images are ≤ 1.07 MP, which should reach an agent rater at 1:1 (documented limit ~1.15 MP; not tested in the raters' harness).
14. **Reused raters.** If the Q raters are the stage-1 agents, map Rk's agent to Qk: then 9 bursts are re-seen by their stage-1 rater (A6).

## 5. Files

- **Report:** `<repo>/FIELD-PARK1-PERCHED.md`.
- **Rater folder:** `<scratch>/park_blind2/` (`RATING-INSTRUCTIONS.md`, `ASSIGNMENT.csv`, 124 `<ID>/` folders). Rater outputs go there: `perched_ratings_Q{1..4}.csv`, later `passB_ratings_Q{1..4}.csv`.
- **Key and working files:** `…/scratchpad/perched/` (`key_bursts.csv`, `key_images.csv`, `check_blind.txt`, `build.log`, `explore_box.txt`, `locate/`, `test_passB/fake/`, `superseded/check_blind_v1.txt` of the discarded first build).
- **Scripts:** `<repo>/analysis-scripts/park1-perched/` (`build.py`, `build_b.py`, `check_blind.py`, `explore_box.py`, plus `explore_box.txt`, `build.log`, `locate/` and `RATING-INSTRUCTIONS.copy.md`, a reference copy of the rater instructions). They hard-code the scratchpad paths, import `analysis-scripts/park1/{blind,load}.py`, and read `park_blind/` (stage 1, read only) and `park/blind_key.csv`. No key file is in the repo.
- **Not touched:** af_bird.py, af_compare.py, af_sim2.py, af_field.py, field/*.py, `park_blind/` (read only).
- **Next steps:** (1) raters Q1–Q4 rate `park_blind2/`; (2) `python3 build_b.py -j 12` once all four pass-A files are complete, then pass-B rating; (3) the §1.5 / §1.7 analysis, with C1 once stage 2 is complete.

## 6. Results (unblinded)

**Written 2026-09-25, 00:04–00:35 EEST,** after both rating passes were complete and frozen (pass A at 2026-09-24 23:50:29, pass B at 23:59:42). §1, with the §1.7 amendments, is binding and unchanged. Anything §1 did not fix is labelled *not declared* (a choice I had to make, listed in §9) or *post hoc* (an extra check).

**Scripts and outputs.** They are in `$MAGPIE_RAWS/park1-work/perched/analysis/` and copied to `analysis-scripts/park1-perched/analysis/`. They hard-code the `park1-work` paths and only read `park_blind2/`, `park_blind/`, the keys and `field/park1/frames.csv`. Commands, run in that folder in this order:

```
python3 integrity.py > integrity.txt             # before any outcome is joined to the key (first run kept as integrity_run1.txt)
python3 rules.py > ../analysis_keyed/rules.txt   # rules from the rater notes, before any outcome by group (ID-level: not in the repo)
python3 inventory.py > inventory.txt             # §6.3
python3 endpoints.py > endpoints.txt             # E1, E2, E3, pass-B controls, calibration agreement; bursts_e1.csv, bursts_e1_all.csv
python3 compare.py > compare.txt                 # C2-C5, Holm, rater variants, E2 by clutter
python3 sens.py > sens.txt                       # sensitivity table
python3 c1.py > c1.txt                           # C1 and the stage-2 post hoc checks
python3 posthoc.py > posthoc.txt                 # post hoc checks
python3 verify.py > verify.txt                   # independent re-derivation (plain Python, no numpy/pandas)
```

- `common.py` holds the loader and the statistics; `ctests.py` holds the C2–C5 tests.
- Outputs in the repo copy are keyed by burst `B` only. They hold no blind ID, no rater code and no calibration marker per burst.
- Outputs with blind IDs (`rules.txt`, `rules_flags.csv`, `*_keyed.csv`) stay in `$MAGPIE_RAWS/park1-work/perched/analysis_keyed/` and are **not** in the repo.
- **Conventions:**
  - shares are 0–1 and differences are in points of share;
  - C1 = stage 2 minus perched; C2 = dark minus light; C5 = TS +2 minus TS −2 (at A/D +2); E3 = box off minus box on;
  - bootstrap = 10,000 percentile resamples; permutation = 20,000 relabellings; C5's run test is exact (3,003 splits).

### 6.0 Result in brief

- **E1 (main, pre-declared): with the AF box on the bird, the perched bird's head was sharp in 73 % of judged frames.**
  - The mean over 114 bursts is **0.727 [0.676, 0.775]**, and **[0.672, 0.781]** with a cluster bootstrap over 18 runs.
  - Pooled over 531 judged images it is 0.717 [0.667, 0.767].
  - 3 bursts (0.03) had no sharp image; 43 (0.38) had every image sharp.
- **E2: most soft perched frames have something else in focus.**
  - 0.196 [0.153, 0.241] of judged images are soft with clutter at another distance crisper.
  - That is **0.694 [0.597, 0.785] of the soft images.** Raters called 152 of 163 soft rows defocus and 4 motion.
- **E3: with the box off the bird, the head is rarely sharp.**
  - Box off: 0.357 (42 images, 20 bursts). Box on: 0.717. The pooled difference is **−36 points [−53, −14]**.
  - Within burst it is −36 points [−55, −16], sign-flip p 0.005 (17 bursts).
  - Pass-B control agreement is **0.875 [0.75, 1.00]** (Cohen κ 0.73). That is ≥ 0.7, so the rescued part of E3 is **not** flagged unreliable.
  - E3 is thin: its MDE is about 28 points. Without Q3 it is −27 [−45, −8]. Without the two analyst-located bursts it is −25 [−44, −6] (post hoc).
- **Calibration agreement:**
  - Fleiss κ **0.76 [0.49, 0.93]** over 30 images and 3 categories;
  - κ **0.60 [0.19, 0.87]** for sharp vs soft over the 27 images all four judged;
  - 5 of the 6 calibration bursts got the same share from every rater.
- **C2–C5 are all null.** Every Holm-adjusted p is ≥ 0.76.
  - C5 (TS +2 vs TS −2, exploratory) at run level: **−4.7 points [−18.4, +10.1]**, exact p 0.58.
  - Its MDE is ≈ 23 points at run level and ≈ 16 at burst level.
- **C1 (declared): the stage-2 pre-t0 images were sharp in 0.664, against 0.717 perched: −5.3 points [−15.5, +5.0].**
  - Post hoc variants of the full pre-t0 set range from −13 points (REF-frame copies dropped) to +1 (crops ≤ 1.15 MP only) (§6.10).
  - The last frame before takeoff, t0−1, is lower on its own: −15 points, or −28 without REF copies.
- **Sensitivities:** E1 stays between 0.725 and 0.745 in every declared or coordinator variant, and no test changes its verdict.
- **For the takeoff results (§7):** the phase-B primary (0.66 at TS −2, 0.69 at TS +2, head sharp when located) sits 4–7 points below this perched baseline.
  - That gap is within the non-comparabilities, and within the same raters stage 2 shows no drop from pre-t0 to the window (post hoc).
  - So, once the bird is located, post-takeoff sharpness is about the perched level. The tracking loss after takeoff is in locating the bird (box off, bird out of the panel), and the phase-B primary excludes those frames.

### 6.1 Integrity before unblinding

`integrity.py` → `integrity.txt`: ALL INTEGRITY CHECKS PASSED. The first run, before any outcome was joined to the key, is kept as `integrity_run1.txt`. A later run added the stage-2 checks (row 2) for C1; its other lines are identical to the first run.

| Check | Result |
|---|---|
| 1. Working pass-A files vs the frozen copy `park1-blindkey/perched_passA_final/` (FROZEN_AT 2026-09-24T23:50:29+03:00) | sha256 equal to `SHA256SUMS` and byte-identical for all four: Q1 `591a2faf…`, Q2 `904866f0…`, Q3 `412de03a…`, Q4 `5d015356…` |
| 1. Working pass-B files and `ASSIGNMENT_B.csv` vs `perched_passB_final/` (FROZEN_AT 23:59:42) | equal: Q1 `5587360e…`, Q2 `89a57a08…`, Q3 `8853668c…`, Q4 `fc6e303f…`, ASSIGNMENT_B `4353b19d…` |
| 2. Stage-2 ratings used by C1 vs `stage2_ratings_final/`; `park/stage2_key.csv`, `blind_key.csv`, `blind_key_frames.csv` vs `park1-blindkey/` | equal (S1 `b101bd24…`, S2 `2c1721f7…`, S3 `f0952f42…`, S4 `e998c3ae…`, as in FIELD-PARK1-ANALYSIS §8.1) |
| 3. `ASSIGNMENT.csv`, `RATING-INSTRUCTIONS.md`, `key_bursts.csv`, `key_images.csv` | sha256 as recorded in §2.2 |
| 3. Key location | The key moved from the session tmpfs named in §2.2 / §5 to `$MAGPIE_RAWS/park1-work/perched/`. Its hashes still equal §2.2, and the backups in `park1-blindkey/perched/` (`key_bursts`, `key_images`, `key_passB`, `check_blind.txt`) are byte-identical. `key_passB.csv` sha256 is `7e81f510…` |
| 4. Completeness | Pass A has Q1 175, Q2 180, Q3 180 and Q4 175 rows, which is 5 × the listed bursts. (order, ID, image) equals the list, with no duplicate and none missing. Every level and conditional field is valid (blur and clutter_sharp for soft, reason for cant_judge, target_zone exactly where asked). The 124 key IDs are all covered |
| 4. Pass B | 12 / 12 / 26 / 12 rows, equal to `ASSIGNMENT_B`. ASSIGNMENT_B equals `key_passB` (31 rescues, 31 controls), and `passB/` holds exactly the 62 keyed images. The pass-B rater differs from the list rater for every non-calibration image |
| 4. Pass-B rescues | Re-derived from the frozen pass-A files with `build_b.py`'s rule: 31, equal to the key. Every control is a pass-A image judged sharp or soft, and none is also a rescue |
| 5. Time order | Last pass-A write 23:49:52 ≤ pass-A freeze 23:50:29 < pass-B key 23:50:38 ≤ first pass-B write. Last pass-B write 23:59:21 ≤ pass-B freeze 23:59:42 |
| 6. Settings | TS and A/D of all 620 sampled frames and 62 pass-B frames, read from the maker notes (`field/park1/frames.csv`, exiftool), equal the key's setting. No sampled frame has WAT off |

**Two rater facts I can't verify from the files; both come from the coordinator:**
- **Rater sessions.** For every Q rater, order 1 of pass A was rated by a first agent session. Orders 2+ and all of pass B were rated by a second session under the same code, after the first was interrupted.
  - The four order-1 bursts are all non-calibration bursts, with 17 judged E1 images between them (`sens.txt`).
- **Q3's cross-check.** Q3 said it used a simple gradient-sharpness measure on the crops as a cross-check in pass A, with the ratings themselves made visually.
  - The Q3 rating file doesn't mention it (no note contains "gradient" or a similar word).

### 6.2 Rules taken from the rater notes (fixed before any outcome by group)

`rules.py` → `analysis_keyed/rules.txt` and `rules_flags.csv`. They are ID-level, so they stay outside the repo. The script ran at 00:07:27, after `integrity.py` and before any outcome was computed by setting, tone, clutter, distance or box state. It reads only the rating files, not the key.
- **Later repo hygiene.** The hand classification per ID quotes species and calibration status, which would narrow blind IDs to bursts. After the first run it was moved from the script into `analysis_keyed/rules_ids.json`, which stays outside the repo.
  - The re-run output equals the first run (`rules_run1.txt`) except for the timestamp line.
  - Every other output was re-run after the move and is byte-identical.

**Target-ambiguous bursts (sensitivity S-amb).**
- **Screen:** every row with reason `which_bird` or `other_bird`, or with a note matching a second-bird / target pattern. That gives 28 rows in 10 bursts.
- **Rule, applied by hand to the screened bursts:** a burst is flagged if a rater could not tell which bird was the ringed target, or picked one of several similar birds, or raters took different birds, or another bird overlaps the target. In each case the head that was rated may not be the target's.
  - Not flagged: another bird present that the rater identified as not the target and that doesn't overlap it.
- **Flagged: UXJHE, VNNRU, LLRWR, ENKQC.** This is exactly the coordinator's list.
  - UXJHE: Q1 took the lying crow in pass A (3 × `which_bird`); Q2 in pass B took "a pale-faced rook" as the ringed bird.
  - VNNRU: the target crow is behind a rook (4 × `other_bird`).
  - LLRWR: "left crow" in every row.
  - ENKQC: "a second crow landing on it".
- **Not flagged:**
  - one burst where another bird is crisper elsewhere in the crop but every rater identified the target;
  - one burst where a second bird's head shows in one crop but the rater located the target elsewhere in the panel;
  - four hits on "eye ring".
- 2 of the 4 flagged bursts enter E1 main, with 6 judged images. 1 pass-B rescue is among them (`sens.txt`).

**Judged heads seen from behind (sensitivity S-fb).** These are rows rated sharp or soft whose note says the head was seen from behind.
- **FB1 (strict):** from behind, rear view, rear three-quarter, back to camera. This matches 34 pass-A rows and 2 pass-B rows.
- **FB2 (broad):** FB1, plus a head turned, facing or angled away, "no eye" or "eye not visible". This matches 85 pass-A rows (80 of them E1 rows) and 5 pass-B rows.
- **The raters were inconsistent** (`sens.txt`, share of each rater's judged E1 rows):

  | Rater | Judged E1 rows | FB1 | FB2 | `from_behind` cant_judge rows |
  |---|---|---|---|---|
  | Q1 | 151 | 17 (0.113) | 25 (0.166) | 5 |
  | Q2 | 146 | 1 (0.007) | 15 (0.103) | 9 |
  | Q3 | 159 | 8 (0.050) | 26 (0.164) | 0 |
  | Q4 | 156 | 8 (0.051) | 14 (0.090) | 1 |

  - Q2 mostly used `cant_judge / from_behind` where Q1 rated crown and nape detail.
  - Flagged rows were called sharp less often than the rest: FB1 0.618 and FB2 0.650, against 0.746 for unflagged rows.

### 6.3 Inventory

`inventory.py` → `inventory.txt`. Settings come from the maker notes. All 620 sampled frames are Servo Case Manual, WAT on, subject Animals, eye detection Auto. The AF area (Flexible Zone 1 for 365 frames, Spot for 255) only affects the first acquisition with WAT on, so it isn't a confound.

| Setting | Bursts | Runs | Blocks | Lens distance, median [IQR] | DOF median | 1.4× | Dark / light / jay / b-w | Clear / some / dense | Images head / body / none (as built) |
|---|---|---|---|---|---|---|---|---|---|
| TS −2 / A/D +2 | 49 | 8 (1, 3, 5, 7, 11, 14, 16, 19) | 1–4 | 10.7 m [9.2–20.1] | 203 mm | 4 | 16 / 31 / 2 / 0 | 9 / 32 / 8 | 165 / 68 / 12 |
| TS +2 / A/D +2 | 52 | 6 (2, 4, 6, 9, 13, 18) | 1–4 | 13.1 m [9.8–20.6] | 368 mm | 7 | 16 / 32 / 4 / 0 | 13 / 31 / 8 | 175 / 72 / 13 |
| TS −2 / A/D 0 | 16 | 1 (12) | 3 | 12.6 m [12.4–18.1] | 284 mm | 0 | 0 / 0 / 0 / 16 | 3 / 13 / 0 | 55 / 25 / 0 |
| TS 0 / A/D +2 | 5 | 3 (8, 10, 15) | 2, 4 | 9.3 m [8.6–44.8] | 147 mm | 0 | 2 / 3 / 0 / 0 | 1 / 2 / 2 | 7 / 14 / 4 |
| TS +2 / A/D 0 | 2 | 1 (17) | 4 | 39.9 m [39.5–40.2] | 2,732 mm | 0 | 2 / 0 / 0 / 0 | 1 / 1 / 0 | 4 / 6 / 0 |

- **Time order:** block 1 is runs 1–4, block 2 runs 5–10, block 3 runs 11–14, block 4 runs 15–19.
  - The far birds (> 40 m, 14 bursts, all dark crows and rooks, 41–82 m, median 61 m) are all in block 4 (runs 15–19).
  - Per-run distance and species are in `inventory.txt`.
- **Box rule of the material.** `build.py` calls a subject box `head` when |w − h| ≤ 2 % of the larger side, the same rule as af_field's `box_kind`. The box validation found that Canon's head/eye box is exactly square, and that the 2 % rule also admits near-square body boxes.
  - In the 620 sampled frames, **13 "head" frames are near-square body boxes** (462–1,492 px, median 774 px, against a median of 192 px for exactly square boxes).
  - Head vs body is therefore reported both ways below: **as built**, and with **head = exactly square**.
  - E1 main (all subject-box images) and the `none` part of E3 don't depend on the rule.
- **Ratings, not grouped:**
  - pass A: Q1 116 sharp / 37 soft / 22 cant_judge; Q2 107 / 44 / 29; Q3 109 / 60 / 11; Q4 120 / 39 / 16;
  - pass B: rescues 12 / 10 / 9, controls 15 / 9 / 7.
- **Pass-A cant_judge rows by box state** (rater × image):
  - head: cut_off 7, from_behind 4, hidden 4, not_in_crop 5, other_bird 4;
  - body: cut_off 8, from_behind 11, hidden 9, not_in_crop 7, other_bird 1, which_bird 3;
  - none: cut_off 8, hidden 3, not_in_crop 4.

### 6.4 E1: perched head-sharp share

`endpoints.py` → `endpoints.txt`, per burst in `bursts_e1.csv` (main) and `bursts_e1_all.csv`.

| Variant | Bursts (runs) | Judged images | Mean p_b [bursts] [runs] | Pooled image share [bursts] [runs] | Bursts 0 sharp | Bursts all sharp |
|---|---|---|---|---|---|---|
| **E1 main (A5): pass A, subject-box images** | **114 (18)** | 531 | **0.727 [0.676, 0.775] [0.672, 0.781]** | 0.717 [0.667, 0.767] [0.658, 0.774] | 3 (0.026) | 43 (0.377 [0.289, 0.465]) |
| E1 main, calibration rule "each" (§9) | 114 (18) | 531 | 0.727 (identical) | 0.717 | 3 | 43 |
| **Sensitivity (A5): all judged images, pass A + pass-B rescues** | 120 (19) | 573 | 0.695 [0.643, 0.743] [0.651, 0.737] | 0.691 [0.638, 0.741] [0.643, 0.735] | 6 (0.050) | 38 (0.317) |
| Descriptive: all pass-A images, no rescues | 119 (19) | 551 | 0.705 [0.651, 0.756] [0.659, 0.751] | 0.696 [0.642, 0.748] | 6 | 42 |

- **Sample flow:**
  - 124 bursts in the sample;
  - 2 have no subject-box frame (the analyst-located bursts, A3);
  - 8 have < 2 judged subject-box images (0 judged in 3, 1 in 5);
  - **114 remain.** Judged images per burst: 5 in 87 bursts, 4 in 16, 3 in 5, 2 in 6.
- **cant_judge** is 63 of the 675 E1 rater × image rows (0.093): cut_off 15, from_behind 15, hidden 13, not_in_crop 12, other_bird 5, which_bird 3.
- **By list rater** (non-calibration bursts, descriptive): Q1 0.722 (26 bursts), Q2 0.740 (26), Q3 0.675 (28), Q4 0.743 (28). Q3 is the strictest rater, and also the one who reported the gradient cross-check.
- **Power, as planned:** the planned SD of p_b was 0.30, and it came out at 0.271. The planned CI half-width was ±6 points, and it came out at ±5.0 over bursts (±5.5 over runs).
- **Limitation (A5):** "box on the bird" is inferred. A subject box whose crop shows the target counts as "on". A box on a twig within ~400 px of the head is therefore counted as on.

### 6.5 E2: clutter-sharp share

`endpoints.py` → `endpoints.txt`; by clutter level in `compare.py` → `compare.txt`; by rater in `posthoc.py` → `posthoc.txt`.

| Images | Soft & clutter-sharp among judged [bursts] [runs] | Clutter-sharp among soft [bursts] [runs] | Per burst: soft & clutter-sharp (n) | Per burst: among soft (n) |
|---|---|---|---|---|
| **E1 main (531)** | **0.196 [0.153, 0.241] [0.141, 0.257]** | **0.694 [0.597, 0.785] [0.568, 0.808]** (150 soft images) | 0.192 [0.149, 0.237] (114) | 0.660 [0.562, 0.755] (73) |
| All, pass A + rescues (573) | 0.213 [0.169, 0.259] [0.164, 0.268] | 0.690 [0.594, 0.778] [0.582, 0.792] | 0.211 [0.169, 0.257] (120) | 0.666 [0.574, 0.753] (83) |

- **Blur type**, E1 soft rater rows: defocus 152, unclear 7, motion 4. clutter_sharp: yes 111, no 52.
- **By clutter level** (stage-1 main rater, E1 images, descriptive):

  | Clutter | Images | Bursts | Sharp | Soft & clutter-sharp | Clutter-sharp among soft |
  |---|---|---|---|---|---|
  | clear | 120 | 26 | 0.683 | 0.200 [0.116, 0.292] | 0.632 [0.438, 0.809] |
  | some | 345 | 76 | 0.756 | 0.169 [0.120, 0.220] | 0.691 [0.552, 0.818] |
  | dense | 66 | 17 | 0.576 | 0.333 [0.167, 0.500] | 0.786 [0.600, 0.929] |

  - The per-burst clutter-sharp share against clutter rank has Spearman +0.07, permutation p 0.48.
- **By rater**, clutter-sharp among soft (non-calibration): Q1 0.77, Q2 0.72, Q3 0.76, Q4 0.54. The `clutter_sharp` call is a judgement too, and Q4 makes it less often.

### 6.6 E3: box off the bird, and pass B

`endpoints.py` → `endpoints.txt`; post hoc variants in `posthoc.txt`.

| Box-off component | Judged / sampled images | Bursts | Sharp share |
|---|---|---|---|
| Pass-A `none` frames (no subject box) | 20 / 29 | 7 | 0.150 |
| Pass-B rescues of `none` frames | 3 / 6 | 2 | 0.667 |
| Pass-B rescues of subject-box frames (box on another bird or object) | 19 / 25 | 13 | 0.526 |
| **All box-off** | **42** | **20** | **0.357** |
| Box on (E1 main) | 531 | 119 | 0.717 |

| Contrast (box off minus box on) | Difference | 95 % CI | p |
|---|---|---|---|
| **Pooled (declared), cluster bootstrap over bursts** | **−0.360** | [−0.532, −0.142] | – |
| **Within burst, paired (declared), 17 bursts with both** | **−0.363** | [−0.554, −0.162] | sign-flip 0.005 |
| `none` frames only (pass A) | −0.567 | [−0.720, −0.226] | – |
| Rescued `none` frames (n 3) | −0.050 | [−0.250, +0.317] | – |
| Rescued subject-box frames (n 19) | −0.191 | [−0.458, +0.021] | – |
| *Post hoc:* rater-stratified (each rater's box-off rows vs their own box-on rows) | −0.360 | [−0.538, −0.150] (2,000 resamples) | – |
| *Post hoc:* without the two analyst-located bursts (A3) | −0.248 | [−0.437, −0.056] | – |
| *Post hoc:* rescues limited to not_in_crop / other_bird (cut_off rescues out) | −0.373 | [−0.574, −0.072] | – |

- **The within-burst differences** are: −1.0, −1.0, −0.75, −0.67, −0.67, −0.5 (×5), −0.33, 0 (×4), +0.25, +0.5.
  - They are negative in every time block and every distance band, with 2–8 bursts per cell (`posthoc.txt` f).
- **The two analyst-located bursts** have no subject box in any frame. All 10 of their judged images were soft.
- **Rater composition:**
  - Q3 rated 21 of the 42 box-off rows (10 in pass A, 11 in pass B) and Q4 rated 9.
  - Box-off rows were sharp in Q1 0.25, Q2 0.25, Q3 0.24 and Q4 0.78 of cases.
  - Dropping Q3 therefore halves the box-off sample and shifts its weight to Q4, which moves E3 to −0.27 [−0.45, −0.08]; dropping Q3 in pass B as well gives −0.26 [−0.52, +0.02] (§6.9).
  - Within each rater the difference is still −0.36.
- **MDE ≈ 28 points** (2.8 × the bootstrap SE of 0.10). E3 detects only a large effect; this one is large.
- **Box on something other than the target** (declared upper bound):
  - 20 of 591 subject-box images (0.034) are `not_in_crop`, `which_bird` or `other_bird`. As built that is 11 of 185 body and 9 of 406 head; with the exact-square rule, 11 of 198 and 9 of 393.
  - Another 12 (0.020) are `cut_off`.
- **Head vs body box** (declared descriptive), both rules:

  | Rule | Head images, sharp | Body images, sharp | Body − head, pooled | Within burst (n) |
  |---|---|---|---|---|
  | As built (\|w−h\| ≤ 2 %) | 0.770 (385) | 0.577 (146) | −0.193 [−0.312, −0.075] | −0.212 [−0.336, −0.090] (46) |
  | Head = exactly square | 0.770 (376) | 0.589 (155) | −0.181 [−0.297, −0.065] | −0.214 [−0.332, −0.095] (50) |

  - 9 judged images change class under the exact rule; 0.78 of them are sharp.
  - Body-box frames are confounded with pose and crop placement (`posthoc.txt` c):
    - 30 % of judged body-box rows carry an FB2 "from behind / turned away / no eye" note, against 7 % of head-box rows;
    - cant_judge is 0.19–0.20 for body boxes against 0.04–0.05 for head boxes;
    - "whole body box inside" crops were sharp in 0.49, predicted-head crops in 0.67.
  - So this is descriptive, not a box effect.

**Pass B** (§1.7 A2):
- **31 rescues.**
  - Pass-A reason: not_in_crop 16, cut_off 14, other_bird 1.
  - Box: none 6, head 9, body 16 as built (head 8, body 17 with the exact-square rule).
  - **22 of 31 became judgeable** (12 sharp, 10 soft). The other 9 stayed cant_judge: hidden 4, from_behind 2, cut_off 2, not_in_crop 1.
  - Sharp share among the judged rescues: 0.67 for not_in_crop, 0.40 for cut_off.
- **31 controls** (3 of them from calibration bursts).
  - Pass B called them 15 sharp, 9 soft and 7 cant_judge. In those 7 the off-centre re-crop cut the head (4) or left it outside the crop (3).
  - 24 were judged in both passes:

    | Pass A (majority) \ Pass B | sharp | soft |
    |---|---|---|
    | sharp | 14 | 2 |
    | soft | 1 | 7 |

  - **Agreement on sharp vs soft is 0.875 [0.750, 1.000]**; for calibration controls it is the mean over the judging pass-A raters. Cohen κ 0.727.
  - **The declared threshold of 0.7 is met, so the rescued part of E3 is not flagged.** The CI's lower end (0.75) is also above 0.7.
  - The sharp share on these 24 was 0.667 in pass A and 0.625 in pass B, so pass B was no more lenient than pass A.

### 6.7 Calibration agreement

`endpoints.py` → `endpoints.txt`. 6 bursts × 5 images, rated by all four Q raters in pass A. No order-1 (first-session) burst is a calibration burst.

| Set | Images | Fleiss κ [bootstrap over images] | All four agree | Mean pairwise agreement |
|---|---|---|---|---|
| sharp / soft / cant_judge | 30 | **0.761 [0.493, 0.930]** | 0.833 | 0.906 |
| sharp vs soft, images all four judged | 27 | **0.604 [0.190, 0.867]** | 0.815 | – |

- **Pairwise Cohen κ** (3 categories | sharp vs soft):

  | Pair | κ |
  |---|---|
  | Q1–Q2 | 0.60 \| 0.37 |
  | Q1–Q3 | 0.73 \| 0.52 |
  | Q1–Q4 | 0.90 \| 0.78 |
  | Q2–Q3 | 0.86 \| 0.79 |
  | Q2–Q4 | 0.69 \| 0.53 |
  | Q3–Q4 | 0.83 \| 0.71 |

- **Sharp calls** on the 30 images: Q1 25, Q2 20, Q3 22, Q4 24. Each rater gave 3 cant_judge.
- **Per-burst share spread across raters:**
  - 5 of the 6 bursts got identical shares from all four raters (three at 1.0, two at 0.8);
  - the sixth, a burst whose head was tucked with no eye visible, got 1.0 / 0.0 / 0.4 / 0.8 (range 1.0);
  - median range 0, mean SD 0.07.
- **Reading:**
  - Agreement is better than stage 2's (κ 0.56 over all 31 images, 0.25 in the post-takeoff window; FIELD-PARK1-ANALYSIS §8.7).
  - But 5 of the 6 calibration bursts are easy (mostly sharp), and 30 images give a wide interval.
  - The single hard burst shows the raters can split completely when there's no eye to judge.

### 6.8 Comparisons C2–C5 (exploratory, declared tests) and Holm

`compare.py` / `ctests.py` → `compare.txt`. The outcome is E1-main p_b (114 bursts, 18 runs).

| Test | Estimate | 95 % CI | p (declared) | Holm | Rater-stratified p | Rater-centred estimate, p | n | MDE |
|---|---|---|---|---|---|---|---|---|
| **C2** dark − light, 8–40 m, band-weighted (8–16, 16–40 m), permuted within band | −0.057 | runs [−0.256, +0.357]; bursts within band [−0.282, +0.166] | 0.589 | 1.000 | 0.575 | −0.069, 0.499 | 18 dark / 44 light, 10 runs | 0.21 (bursts) |
| **C3** Spearman(clutter rank, p_b) | +0.002 | bursts [−0.193, +0.201]; runs [−0.300, +0.301] | 0.983 | 1.000 | 0.983 | −0.003, 0.976 | 114 | \|ρ\| ≈ 0.26 |
| **C4** Spearman(log lens distance, p_b) | −0.125 | bursts [−0.300, +0.061]; runs [−0.336, +0.067] | 0.189 | 0.757 | 0.185 | −0.108, 0.254 | 114 | \|ρ\| ≈ 0.26 |
| **C5** TS +2 − TS −2 at A/D +2, run level, exact | −0.047 | runs [−0.184, +0.101] | 0.575 (3,003 splits) | 1.000 | 0.940 (burst level, within rater) | −0.042, 0.604 | 44 / 49 bursts, 8 / 6 runs | 0.23 (runs); 0.16 (bursts); 0.18 (design effect 1.26) |

- **C2:**
  - 8–16 m: dark 0.600 (5 bursts), light 0.704 (38). 16–40 m: dark 0.796 (13), light 0.747 (6). The plain 8–40 m difference is +0.031.
  - The run bootstrap CI is unstable, because only 5 dark bursts from few runs sit in 8–16 m.
  - Descriptive: jay 0.700 (6 bursts, 3 runs); black-and-white woodpecker 0.742 (16 bursts, 1 run).
- **C3:**
  - Mean p_b: clear 0.699 (26), some 0.759 (74), dense 0.611 (14).
  - Within distance band (weighted within-band ρ) −0.028, p 0.76.
- **C4:**
  - By band: < 8 m 0.806 [0.700, 0.906] (16 bursts, 6 runs); 8–16 m 0.714 [0.639, 0.785] (54, 10); 16–40 m 0.737 [0.633, 0.831] (30, 9); > 40 m 0.665 [0.511, 0.811] (14, 5).
  - Against DOF: ρ −0.123, p 0.19.
- **C5:**
  - Mean p_b: TS −2 0.738 (44 bursts), TS +2 0.733 (49). Burst-level difference −0.005 [−0.115, +0.105]; with a run-cluster bootstrap [−0.161, +0.112].
  - Mean of run means: 0.814 (8 runs) against 0.767 (6 runs).
  - Stratified tests: within time block +0.003, p 0.96; within distance band −0.014, p 0.80.
  - Per block (TS +2 − TS −2; bursts TS +2 / TS −2): block 1 +0.094 (29 / 22), block 2 −0.271 (9 / 5), block 3 −0.156 (4 / 12), block 4 +0.146 (7 / 5).
  - Descriptive: TS −2 / A/D 0 0.742 (16 bursts, run 12); TS 0 / A/D +2 0.554 (4); TS +2 / A/D 0 0.400 (1).
- **Holm across the four main tests:** the smallest adjusted p is 0.757 (C4). **No comparison is a finding, and none is a lead.**
- The perched frames are not where TS is meant to act (§1.5), and settings are confounded with runs and scenes. C5 says only that **the perched baseline doesn't differ between the TS arms by more than about 11 points at burst level ([−11.5, +10.5]) or 18 points at run level ([−18.4, +10.1]).**

### 6.9 Sensitivities

`sens.py` → `sens.txt`. The variants and their rules are in §6.2 and §9. The E1 CI is over bursts; the tests are the declared ones.

| Variant | Bursts (runs) | E1 mean p_b [bursts] | E1 pooled | E1 all images | E3 off − on [CI] | C2 est, p | C3 ρ, p | C4 ρ, p | C5 run, exact p | Min Holm |
|---|---|---|---|---|---|---|---|---|---|---|
| Declared | 114 (18) | 0.727 [0.676, 0.775] | 0.717 | 0.695 | −0.360 [−0.532, −0.142] | −0.057, 0.589 | +0.002, 0.983 | −0.125, 0.189 | −0.047, 0.575 | 0.757 |
| Calibration rule "each" | 114 (18) | 0.727 | 0.717 | 0.695 | −0.360 | same | same | same | same | 0.757 |
| **S-sess:** drop order 1 (first session) | 110 (18) | 0.725 [0.674, 0.775] | 0.715 | 0.695 | −0.358 [−0.535, −0.140] | −0.055, 0.593 | +0.002, 0.981 | −0.126, 0.180 | −0.061, 0.474 | 0.722 |
| **S-noQ3:** drop Q3 in pass A (calibration = Q1, Q2, Q4) | 86 (17) | 0.745 [0.687, 0.798] | 0.737 | 0.720 | −0.268 [−0.450, −0.076] | −0.044, 0.701 | +0.078, 0.471 | −0.121, 0.271 | −0.055, 0.526 | 1.000 |
| S-noQ3, also Q3's pass-B ratings | 86 (17) | 0.745 | 0.737 | 0.726 | −0.261 [−0.517, +0.020] | same | same | same | same | 1.000 |
| **S-amb:** drop the 4 target-ambiguous bursts | 112 (18) | 0.725 [0.674, 0.775] | 0.718 | 0.693 | −0.376 [−0.545, −0.168] | −0.057, 0.589 | +0.013, 0.897 | −0.144, 0.130 | −0.054, 0.520 | 0.518 |
| **S-fb1:** judged from-behind heads → cant_judge (strict) | 110 (18) | 0.734 [0.683, 0.782] | 0.724 | 0.702 | −0.358 [−0.535, −0.132] | −0.071, 0.468 | +0.031, 0.747 | −0.140, 0.145 | −0.042, 0.609 | 0.580 |
| **S-fb2:** the same, broad pattern | 108 (18) | 0.734 [0.683, 0.785] | 0.727 | 0.711 | −0.315 [−0.522, −0.062] | −0.061, 0.564 | +0.022, 0.822 | −0.156, 0.105 | −0.043, 0.609 | 0.419 |

- **E1 moves by at most 1.8 points,** and no test changes its verdict.
- **The from-behind reclassification raises E1 by 0.7 points** (FB1 and FB2 alike). By rater, under S-fb1 Q1 goes from 0.722 to 0.751 and the others move ≤ 0.011.
  - So the raters' inconsistency about heads seen from behind does **not** move E1 materially.
- **Without Q3,** E1 rises by 1.8 points (Q3 is the strictest rater, §6.4) and E3 shrinks (§6.6).

### 6.10 C1: perched baseline vs the takeoff pre-t0 phase

`c1.py` → `c1.txt`. Stage-2 loaders come from `park/phaseB/common.py`, read only.
- **Pre-t0** is the stage-2 images of kind `frame` at t0−2 and t0−1, with the REF images excluded.
  - Stage 2 has 86 bursts with frames; 80 of them have a pre-t0 image, 151 images (187 rater rows).
  - 137 images in 75 bursts and 14 runs were judged: sharp 115 and soft 56 rater rows, cant_judge 16.
  - All 80 bursts have `af_on_bird_pre = yes`; 78 are takeoff = yes and 2 unclear. Every setting is included.

| Variant | Stage 2 (images, bursts) | Perched | Difference (stage 2 − perched) | 95 % CI (bursts) | p |
|---|---|---|---|---|---|
| **Main (declared): pre-t0 vs perched subject-box images** | **0.664 (137, 75)** | **0.717 (531, 119)** | **−0.053** | **[−0.155, +0.050]** | burst-label permutation 0.26 (not declared) |
| Declared sensitivity: all perched images | 0.664 | 0.691 (573, 122) | −0.026 | [−0.130, +0.079] | – |
| Declared sensitivity: the 14 runs holding both kinds, labels permuted within run | 0.664 (137, 75) | 0.721 (377, 87) | −0.057 | [−0.163, +0.051] | within run 0.331 |

- **The runs holding both kinds** are runs 1, 3, 4, 5, 7, 8, 9, 10, 11, 12, 15, 16, 18 and 19.
  - The run-weighted mean of within-run differences is −0.106 (descriptive). Per-run differences range from −0.42 to +0.45.

**Post hoc** (not declared; they probe the non-comparabilities):

| Variant | Pre-t0 | Difference | 95 % CI |
|---|---|---|---|
| Drop pre-t0 images that are also the burst's REF frame (49 of 151) | 0.591 (93, 66) | −0.126 | [−0.243, −0.009] |
| Crops ≤ 1.15 MP only (112 of 151 are) | 0.731 (104, 59) | +0.014 | [−0.093, +0.116] |
| Uncapped crops only (side < 1,400) | 0.680 (128, 72) | −0.037 | [−0.137, +0.062] |
| Bursts whose REF missed the head dropped (§8.8 a1 + a2) | 0.689 (103, 56) | −0.028 | [−0.142, +0.081] |
| Stage-2 second-session ratings dropped | 0.651 (131, 72) | −0.066 | [−0.173, +0.038] |
| Takeoff = yes only | 0.684 (133, 73) | −0.033 | [−0.137, +0.071] |
| TS ±2 at A/D +2 on both sides | 0.615 (96, 52) vs 0.723 | −0.109 | [−0.230, +0.009] |
| within TS −2 / A/D +2 | 0.632 (57, 32) vs 0.723 | −0.092 | [−0.248, +0.065] |
| within TS +2 / A/D +2 | 0.590 (39, 20) vs 0.723 | −0.133 | [−0.318, +0.049] |
| t0−1 only / t0−2 only | 0.572 / 0.757 | −0.145 / +0.040 | [−0.272, −0.019] / [−0.075, +0.150] |
| t0−1 / t0−2, REF frames dropped | 0.440 / 0.716 | −0.277 / −0.001 | [−0.429, −0.119] / [−0.136, +0.124] |
| Distance-band weighted (4 bands) | – | −0.048 | – |

- **The REF-frame overlap is the main non-comparability found here.**
  - The stage-2 REF is the stage-1 main rater's latest 1:1 "sharp" frame in t0−8…t0−1 (or the highest `es_rel`), and it often *is* t0−1 or t0−2: 49 of the 151 pre-t0 images, 30 of them at t0−1.
  - Those frames were chosen for being sharp, and the stage-2 rater saw the same frame as the REF.
  - Keeping them biases the pre-t0 share up; dropping them biases it down. **So the pre-t0 share lies between about 0.59 and 0.66, against 0.72 perched.**
- **Within stage 2 (same raters, same protocol), t0−1 is less often sharp than t0−2** (post hoc):
  - with every image: −0.194 [−0.323, −0.065], sign-flip p 0.007 (62 bursts with both);
  - without REF frames: −0.259 [−0.481, −0.037], p 0.07 (27 bursts).
  - t0−1 is the last frame before "visibly left the perch" (stage-1 definition), which usually means the push-off. This is a **lead**, not a finding.
- **Distance:**
  - Pre-t0 bursts: median 9.8 m [8.2–15.6]. Perched E1 bursts: 12.6 m [9.4–20.1].
  - By band, pre-t0 vs perched: < 8 m 0.621 vs 0.808; 8–16 m 0.667 vs 0.710; 16–40 m 0.692 vs 0.713; > 40 m 0.706 vs 0.647.
- **Declared non-comparabilities (§1.5), now quantified:**
  - Different raters (S1–S4 against Q1–Q4).
  - Stage 2 judged "comparable to the REF, or clearly crisp in absolute terms"; this material was absolute only.
  - Stage-2 crops were 768–1,400 px, placed from the stage-1 head zones: **39 of the 151 pre-t0 crops exceed 1.15 MP** and 10 hit the 1,400 px cap. Here every crop is 1024 px at ≤ 1.14 MP.
  - Stage-2 frames exist only where a stage-1 rater marked a head, so they are located heads. Here crops sit at the AF box.
  - **Stage-2 material defects (FIELD-PARK1-ANALYSIS §8.8–8.9):**
    - REF centring offsets: 22 of 86 REFs missed the rater-marked head;
    - the 1,400 px cap: 18.5 % head misses when capped.
    - Here, dropping the REF-miss bursts moves C1 to −0.028 and dropping capped crops to −0.037.
  - Stage-2 κ was 0.56, against 0.76 here.

### 6.11 Post hoc checks: other (not declared)

`posthoc.py` → `posthoc.txt`. This section covers the rater-stratified E3, E3 without the analyst-located bursts, head vs body by crop rule (§6.6), E2 by rater (§6.5) and the MDEs.
- **Stability by time block** (E1 mean p_b): block 1 0.710 (51 bursts, 4 runs), block 2 0.750 (16, 5), block 3 0.779 (32, 4), block 4 0.648 (15, 5).
  - Block 4 is the far-bird block (C4: > 40 m 0.665).

### 6.12 Independent verification

`verify.py` → `verify.txt` re-derives the headline numbers in plain Python, reading the CSV files directly, with no numpy, pandas or `common.py`. It reproduces:
- E1 main: 114 bursts, mean p_b 0.727047 (equal to `bursts_e1.csv` to 1e-9), pooled 0.7170;
- E3: 0.3571 − 0.7170 = −0.3599;
- calibration Fleiss κ 0.7608 and control agreement 0.8750 over 24;
- C4 ρ −0.1247;
- C5: −0.0466, exact p 0.5754 over 3,003 splits.

All of these match `endpoints.txt` and `compare.txt`.

## 7. What this means for the takeoff results

**The numbers side by side** (head sharp when located, share of judged frames):

| Quantity | Value | Raters / protocol | Source |
|---|---|---|---|
| Perched, box on bird (E1 main), all settings | 0.727 [0.676, 0.775] per burst; 0.717 pooled | Q1–Q4, absolute, 1:1 crops at the AF box, ≤ 1.14 MP | §6.4 |
| Perched, TS −2 / A/D +2 · TS +2 / A/D +2 | 0.738 (44 bursts, 8 runs) · 0.733 (49, 6) | same | `compare.txt` C5 |
| Stage-2 pre-t0 (t0−2, t0−1) | 0.664 (137 images, 75 bursts); 0.59 without REF-frame copies | S1–S4, REF-relative, 768–1,400 px crops at stage-1 head zones | §6.10 |
| Phase-B primary, t0…t0+14, per-takeoff mean, ≥ 5 judged | 0.662 TS −2 (18 takeoffs, 7 runs) · 0.688 TS +2 (8, 3) | S1–S4 | FIELD-PARK1-ANALYSIS §8.3 |
| *Post hoc:* stage-2 window t0…t0+14, pooled, all 66 bursts | 0.658 (401 images); minus pre-t0 −0.006 [−0.119, +0.101]; minus perched −0.059 [−0.162, +0.035] | S1–S4 | `c1.txt` |
| *Post hoc:* stage-2 by time | t0…t0+4 0.599 (61 bursts); t0+5…t0+9 0.698 (34); t0+10…t0+14 0.705 (27) | S1–S4 | `c1.txt` |

**Reading.**
1. **The camera's perched ceiling in this park is about 0.72, not 1.0.**
   - With the box on a bird that isn't flying, about 1 frame in 4 has a soft head.
   - Soft perched frames are almost all defocus (152 of 163 soft rows), and 0.69 of them have clutter at another distance in focus (E2). The lens sits on grass, twigs or the background while the box stays on the bird.
   - So a soft frame after takeoff is not automatically a tracking loss.
2. **The phase-B primary (0.66 / 0.69) is 4–7 points below the perched baseline (0.73 / 0.73 in the same arms).** That gap is within the non-comparabilities below.
   - The one like-for-like comparison, stage 2 against stage 2 (same raters, same REF protocol), shows no drop from pre-t0 to the post-takeoff window (−0.6 points [−12, +10]).
   - So: **once the bird is located after takeoff, its head is sharp about as often as a perched bird's.**
   - The data don't exclude a post-takeoff penalty of up to ~15 points given the CIs. Nor do they show one.
3. **The takeoff loss is in locating, not in focus on a located bird.**
   - The phase-B primary is conditional on location. Only 51 % (TS −2) and 36 % (TS +2) of window frames were locatable, and the box was on the bird after takeoff in 0.60 and 0.42 of frames (0.58 and 0.59 on the bare lens; FIELD-PARK1-ANALYSIS §8.5–8.6).
   - E3 shows what the box leaving the bird costs on a perched bird: the head is sharp in about 0.36 of such frames, against 0.72.
   - Box holding, not Servo focus on the box, is where the takeoff results are limited. This matches F1 and F3 from the screen tests.
4. **The perched baseline doesn't differ between the TS arms** (C5 −0.5 points at burst level [−11.5, +10.5]; run level −4.7, p 0.58). So the phase-B TS null isn't a baseline artefact in either direction.
   - C5's MDE is 16–23 points, and phase B's was 39.
5. **Last frame before takeoff (lead).** Within stage 2, t0−1 is less often sharp than t0−2 (−19 points [−32, −7], post hoc). For a pre-capture keeper the frames just before push-off are the safer ones, but this needs its own test.

**Non-comparabilities between the perched baseline and the takeoff numbers.** Each one could move the gap by several points:
- different raters (Q vs S) and κ (0.76 vs 0.56 overall, 0.25 in the stage-2 window);
- different criterion (absolute vs REF-relative);
- different crops (1024 px at ≤ 1.14 MP at the AF box, against 768–1,400 px at stage-1 head zones, 37 % of stage-2 images > 1.15 MP, where downscaling can hide blur; FIELD-PARK1-ANALYSIS §8.8 c found no sign that large crops were called sharper);
- stage-2 defects (REF centring, the 1,400 px cap, REF-frame copies in the pre-t0 frames);
- selection:
  - the phase-B primary needs ≥ 5 judged frames per takeoff;
  - stage-2 frames are heads a stage-1 rater could locate;
  - perched frames need a subject box;
- distance mix: the phase-B TS +2 arm had a median of 40 m, against 12.6 m for the perched E1 bursts.

## 8. Findings, leads, open issues

**Findings** (pre-declared, blinded, tested):
1. **Perched head-sharp share with the box on the bird: 0.727 [0.676, 0.775]** (114 bursts, 18 runs). It is stable within 1.8 points under every sensitivity: sessions, Q3, target ambiguity, from-behind heads, calibration rule.
2. **Perched softness is mostly focus on something else:** 0.69 [0.60, 0.79] of soft images have clutter at another distance crisper, and defocus is 93 % of the soft rows.
3. **Box off the bird → head sharp less often: −36 points [−53, −14], within burst −36 [−55, −16], p 0.005.**
   - It is thin (42 images, 20 bursts; MDE ≈ 28), rater-dependent in magnitude (−27 without Q3) and partly driven by the two bursts with no box at all (−25 without them).
   - Its direction holds in every variant, block and band.
4. **No difference by tone, clutter, distance or TS** in the perched share (C2–C5; Holm min 0.76). They are low-power nulls: MDE 21 points for tone, |ρ| 0.26 for clutter and distance, and 16–23 points for TS.
5. **Perched vs pre-t0 (C1): −5.3 points [−15.5, +5.0], not significant.** Post hoc variants of the full pre-t0 set range from −13 to +1 points; t0−1 alone is lower (a lead, below).
6. **Pass-B controls agree (0.875 ≥ 0.7), and calibration κ is 0.76.**

**Leads** (post hoc or descriptive; not tested as hypotheses):
- **t0−1 is less often sharp than t0−2 within stage 2** (−19 points [−32, −7], p 0.007; −26 without REF-frame copies, p 0.07).
- **Body-box frames are less often sharp than head-box frames** (−21 points within burst under both box rules). This is confounded with pose (heads turned away) and crop placement, so it is not a box effect.
- **Dense clutter:** lower p_b (0.61) and more clutter-sharp softness (0.33 of judged images). The declared trend test is null.

**Open issues for the validator:**
1. **REF-frame copies in the stage-2 pre-t0 images** (49 / 151). C1's declared estimate includes them. I report the bracket 0.59–0.66; say whether one side should be primary for future reads.
2. **E3's rater composition:** Q3 contributed half the box-off rows, Q4 called box-off frames sharp 0.78 of the time, and without Q3 in both passes the CI reaches +0.02.
3. **The rater-session and Q3 gradient facts rest on the coordinator's report**; the files carry no trace of either. Both sensitivities are null for E1.
4. **Calibration is easy:** 5 of 6 bursts were mostly sharp, and κ's CI is 0.49–0.93. The one hard burst split 1.0 / 0.0 / 0.4 / 0.8.
5. **The target-ambiguity rule was applied by hand to 10 screened bursts** (the reasons are in `analysis_keyed/rules_ids.json`). It reproduced the coordinator's list exactly. One unflagged burst (a second bird's head in one crop, with the target located elsewhere) is arguable; either way it is 1 burst.
6. **The head/body box rule of the material is the 2 % rule** (13 near-square body boxes called head). Every head-vs-body number is given both ways. The crops of those 13 frames were placed as head crops (centred on the box). E1 main and E3's `none` part don't depend on it.
7. **C2's run bootstrap is unstable** (few dark bursts at 8–16 m); read the within-band burst CI.
8. **E1's "box on the bird" is inferred from a judged crop at the box** (A5), so a box on nearby clutter counts as on.

## 9. Choices made here that §1 left open

| Point | Choice | Does it matter? |
|---|---|---|
| The ≥ 2 judged rule for calibration bursts | Mean of the four raters' judged counts. p_b = mean over raters with ≥ 1 judged | No: the "each" rule (only raters with ≥ 2) gives identical E1 |
| A pass-B rescue in a calibration burst (rated by one rater) | Its row joins every pass-A rater's set for that burst | Affects only E1-all and E3, in 1–2 images |
| E2 image set | E1-main images; all images as a second row | Both given; 0.694 vs 0.690 |
| E3 pooled bootstrap | Bursts resampled from the union; a burst can contribute to both sides | – |
| E3 within burst | Image-mean shares; bursts with ≥ 1 judged of each kind; sign-flip permutation | – |
| Control agreement in calibration bursts | Mean agreement over the judging pass-A raters; κ against the pass-A majority | 3 of 24 controls |
| C2 statistic and bands | Band-weighted difference (weights = bursts in band); bands [8, 16) and [16, 40) m, on the burst median lens distance | – |
| C3 distance-stratified sensitivity | Weighted mean of within-band Spearman over the 4 bands (bands with ≥ 3 bursts), permuted within band | – |
| C5 block / band strata | Stratum-weighted difference; the 4 distance bands | – |
| Rater-stratified permutation | Calibration bursts form their own stratum. For C5 it is a burst-level test within rater (the run test has no rater stratum) | – |
| Rater centring | The rater's mean E1 p_b over their own non-calibration bursts. For calibration bursts, p_b minus the mean of the four rater means (equal to the mean of p_r − μ_r, since all four judged every calibration burst) | – |
| C1 pre-t0 sample | All stage-2 bursts with a judged t0−2 / t0−1 image: every setting, takeoff yes and unclear. Groups disjoint, bootstrapped independently. The within-run permutation uses the pooled difference | takeoff-yes-only and TS-only variants in §6.10 |
| S-amb, S-fb | Rules in `rules.py`, fixed before any outcome by group (§6.2) | E1 ±0.7 points |
| S-noQ3 scope | Q3's pass-A ratings (the stated scope), with a second row dropping pass B too | Both given |
| Head vs body box | Reported as built (2 % rule) and with head = exactly square (coordinator note from the box validation) | Descriptive only |

## 10. Files (results)

- **Scripts:** `$MAGPIE_RAWS/park1-work/perched/analysis/{common,ctests,integrity,rules,inventory,endpoints,compare,sens,c1,posthoc,verify}.py`, copied to `<repo>/analysis-scripts/park1-perched/analysis/`.
- **Outputs, keyed by B, no blind IDs** (same folders): `integrity.txt`, `integrity_run1.txt`, `inventory.txt`, `endpoints.txt`, `compare.txt`, `sens.txt`, `c1.txt`, `posthoc.txt`, `verify.txt`, `bursts_e1.csv`, `bursts_e1_all.csv`.
- **ID-level outputs, outside the repo:** `$MAGPIE_RAWS/park1-work/perched/analysis_keyed/`
  - `rules.txt`, `rules_run1.txt`, `rules_flags.csv`, `rules_ids.json` (the per-ID classification that `rules.py` and `common.py` read);
  - `bursts_e1_keyed.csv`, `bursts_e1_all_keyed.csv` (ID, B, rater, calibration);
  - `controls_keyed.csv`, `calib_spread_*_keyed.csv`.
- **Inputs, read only:**
  - `park_blind2/{perched,passB}_ratings_Q{1..4}.csv`, `park_blind2/ASSIGNMENT.csv`, `park_blind2/passB/ASSIGNMENT_B.csv`;
  - `perched/key_{bursts,images,passB}.csv`;
  - `park_blind/stage2/*`, `park/{blind_key,stage2_key}.csv`, `park/phaseB/{common.py,crops_geometry.csv}`, `park/phaseB_keyed/posthoc_flags_keyed.csv`;
  - `field/park1/frames.csv`;
  - the frozen copies in `$MAGPIE_RAWS/park1-blindkey/`.
- **Not touched:** af_*.py, field/*.py, §1–§5 of this report, `park_blind/`, `park_blind2/`, `stage2/`.
