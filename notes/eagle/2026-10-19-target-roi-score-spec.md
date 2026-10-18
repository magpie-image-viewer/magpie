# Target ROI, burst terms on the ROI, and the absolute 0-100 score: implementation spec

eagle, 2026-10-19, for magpie (implementation by sparrow). Owner decisions A, B and C of 2026-10-19 (see
`notes/2026-10-18-checkpoint-target-coherence.md`). Line numbers are at main `c8e3c74`.

Labels: the owner's pair picks, near-miss grades (N) and level words are **human**. `u_geo` (the stack blur fitted from the
owner's picks, the anchors and the sweep geometry) is **human-derived**. Main-shoot level shares carry no labels. Detector masks and
Part Stage zones are agent tools, not labels.

## 0. Answer first

1. **ROI.** Subject mode measures one ROI kind per burst: eye, else head, else the whole subject mask. The kind is chosen per
   burst, not per frame, because a per-frame fallback would let a blurred eye fall back to a sharper head. A kind is usable when
   its ROI is at least 160 px a side (the 160 px tile of the box readings) on at least 60 % of the burst's subject frames. It must
   also be readable (not Empty Target, and an edge reading present) on at least max(2, 25 %) of them. Every reading runs on the
   ROI. Tiles count when at least 50 % of their area lies inside the mask dilated by 16 px. No AF box input anywhere in Subject
   scoring (6 call sites, section 1.5).
2. **Green Detail and Burst Octaves stay in the score.** They must read the **registered** ROI: the reference frame's ROI, moved
   onto each frame by the Burst Registration shift, not each frame's own ROI.
   - Tested myself on 1,478 owner pairs in 68 bursts, against the judged 480 crop, Fusion agreement 93.5 %:
     - registered 240 px ROI: -0.9 [-1.7, -0.1];
     - per-frame ROI drifting by ±24 px: -1.5 [-2.5, -0.6];
     - drifting by ±48 px: -3.8 [-5.4, -2.3];
     - each frame's own unregistered AF box: -1.8 [-5.0, +1.5];
     - reference forced to the 1st, 2nd or 3rd frame: -1.5 to -2.7 (CIs touch 0).
   - Within-burst order with another reference: Spearman 1.00.
   - Removing both terms costs -35.4 points.
   - They are burst-invariant for the **ranking**. They are not invariant for an **absolute** level (point 3), so they leave the
     absolute anchor.
3. **The absolute score needs a new anchor.**
   - The shipped `u_hat` moves the best frame of a stack by +1.73 log2 px (median, 21 stacks) when the stack is cut to its
     near-focus frames. Random halves move it by 0.25 log2. The cause is the median centring of C with the heavy GD/BO weights.
   - Fix: anchor each burst at its best frame scored **alone without GD/BO**, `u_one(b)`, and keep the in-burst spread:
     `u_abs = u_one(b) + (u_hat - u_hat(b))`. This is exactly invariant to the other frames.
   - Cross-stack agreement vs `u_geo`: 85.8 [79.6, 91.8], against 85.6 for c43ddaa (+0.3 [-3.7, +3.7]).
   - In-burst order is the shipped order by construction (H 93.4 %, all 93.5 % on this run's pairs; c43ddaa: H 93.6).
4. **Score.**
   - `S = 100 x 2^-max(0, e)`, `e = u_abs - log2 hypot(0.9 px, airy) - 0.12 Ln`.
   - 100 means at or past the system limit, 50 means twice the limit blur.
5. **Bands: the owner's two instructions conflict.**
   - Bands fitted on the owner's own labels: Sharp ≥ 74, Likely ≥ 45, Soft ≥ 28.
     - Owner's level words on stack 9641-9670: 6/6.
     - Near-miss grades: sharp-grade balanced accuracy 0.704; 89 % of the frames he graded sharp land Sharp or Likely.
     - Main-shoot shares (park1 + park30sep, 7,958 frames): **30 / 41 / 14 / 15 %**.
   - The owner's share guidance (~5 / 15 / 35 / 45 %) can be met, but only by putting 100 at 0.68x the physical limit.
     - Then 19 % of the frames he graded sharp land Sharp, and 19 % land Very soft.
     - His Sharp stack frames 9655 / 56 become Soft.
   - My recommendation is the label-fitted bands. The owner should confirm (section 3.5).
6. **The absolute level is reliable on field AF boxes, not everywhere.**
   - On the judged 480 crops of the C stacks it agrees: 9655 scores 78 on the crop and 83 on its AF box.
   - The H stacks (indoor, ISO ≥ 6400) score only 24-47 at focus.
   - Two ISO 25600 C stacks score 100, although their best frames are 8.3 and 3.9 px (`u_geo`).
   - The bands are calibrated on AF boxes of field bursts. Subject ROIs (eye / head / mask) need their own acceptance check
     before their levels are trusted (section 4).

## 1. Mask-ROI scoring (decision A)

### 1.1 What exists

- **Detector mask.** `subject.segment_box` (`field/subject.py:694`) returns a bool mask over the detection box. `subject_cpu`
  packs it as `(x0, y0, x1, y1, full-res bool)` (`pack_mask`, `sm_region`, `field/subject_cpu.py:282-342`).
- **Part Stage.** `parts.zones` (`field/parts.py:594`) gives eye, head and body boxes, full-res px. Confidence floors:
  `EYE_CONF` 0.5, `HEAD_CONF` 0.4, `BODY_CONF` 0.3 (`parts.py:54-56`). Minimum 32 px a side. Off by default (`parts.ENABLED`).
- **Today's zone.**
  - The Subject zone is the sharpest 3x3 block of 160 px tiles that overlaps the camera AF box (`anchor_zone`,
    `subject_cpu.py:404`, called at `:587`).
  - `track.measure_zone` (`field/track.py:2100`) scores the block's rectangle as a box.
  - Choosing the sharpest block is itself a sharp-biased selection.
- **The measurement takes rectangles only.**
  - `track.measure` (`track.py:1957`), `rawgate.box_features` (`rawgate.py:337`), `rawedge.read` (`rawedge.py:465`) and
    `emptytarget.measure` (`emptytarget.py:83`) take a box or window, no mask.
  - `blurmeter.rate_region(g, mask=)` (`blurmeter.py:353`) accepts a mask, but `track.py:1997` calls it without one.

### 1.2 The three ROI kinds (full-res sensor px)

`Md` is the subject mask dilated by `ROI_DILATE` = 16 px. The dilation keeps both sides of the outline edge: the subject's
strongest edge against the background must not be cut in half. 16 px holds the profile of a blur disc up to about 10 px.

| kind | ROI | geometric minimum |
|---|---|---|
| eye | the square of side `max(160, 3 x eye long side)` centred on the eye zone, intersected with `Md` | ROI bounding box ≥ 160 px a side, and mask-covered area ≥ 0.5 x 160² |
| head | the Part Stage head box intersected with `Md` | head box ≥ 160 px a side, and covered area ≥ 0.5 x 160² |
| subject | `Md` | covered area ≥ 160² px |

Why 160 px: the box readings fa_tile75 (`es_q75`) and es_n50 are quantiles over 160 px tiles at four grid offsets
(`sharplib include/sharp/model.h:28-61`). Below one tile they are missing, and the frame falls under the No-Edge cap. This also
covers the floors of the other readings: x_E needs 20 core px in at least four 16 px blocks (`rawedge.py:47-48`), Empty Target
needs 32 green-plane px (`emptytarget.py:35`), and Green Detail needs four 16-plane-px tiles.

### 1.3 Choosing the kind per burst

For each selected subject burst, take the kinds in the order eye, head, subject. Take the first kind that meets both rules:

1. **Geometry.** Its ROI meets the minimum on at least `ROI_GEOM_SHARE` = 60 % of the burst's frames that hold the subject.
2. **Readability.** On at least max(2, 25 %) of those frames, the ROI is readable:
   - Empty Target state is `''` (not empty, not noisy);
   - and an edge reading exists: fa_tile75 present, or x_E state `edge` or `texture`.

   Readability needs only a quarter of the frames because a defocused frame's eye *should* read soft. Its blur is the
   information, not a reason to change the ROI.

Then build each frame's ROI:

- A subject frame where the burst's kind fails the geometric minimum (the eye is not found, too small, or closed) gets the ROI
  of the nearest frame that has it. That ROI is moved by the change of the tracked subject box between the two frames (centre
  shift). Its scale is not changed.
- Readability is never tested per frame.
- No kind passes: the burst has no Subject target, and its frames stay unrated (`NO_TARGET_WHY`).
- Store `roi_kind` and `roi_src` per frame (`own` or `moved from <file>`) in the Subject row.

All frames of a burst share one kind, so the burst-centred term C compares like with like.

**AutoSubject** picks the candidate with the highest detector confidence (owner decision A):

- `autoseed_pick` (`af_viewer.py:3964`) loses its three AF-box rules: it always takes the `af is None` branch (most confident;
  ties to the lower id).
- Its caller (`af_viewer.py:5922`) passes `af=None`.
- `track_candidates(sp, nn, af)` (`:5920`) gets `None` for the cover test.

### 1.4 Every reading on a mask ROI

Mask rule for tiles: a tile or block counts when at least `TILE_COVER` = 0.5 of its area lies in the ROI (the ROI being `Md` for
the subject kind, `Md` ∩ eye or head square otherwise). The bounding box is what gets decoded.

| reading | today | on a mask ROI | change |
|---|---|---|---|
| fa_p (lib_p), fa_tile75 (es_q75), es_n50 | sharplib box features on the RAW grey of the rectangle (`rawgate.box_features` `:337`, `cppbox.measure_u8`) | the same features over the ROI bounding box; a 160 px tile (each of the 4 grid offsets) counts only at cover ≥ 0.5; quantiles over the counted tiles | **sharplib export** `sharp_box_measure_masked(img, box, mask_u8, cover_min)`, probed with `hasattr` (ABI stays 4). `measure_mask.cpp` already tiles a mask: reuse its tile walk. Interim, without the export: score the bounding box (today's behaviour) and mark the row `roi_mask=0` |
| x_E (RAW Edge Width) | `rawedge.read` on the box window (`rawgate.py:486`) | confirmed core px only inside the ROI; a 16 px jackknife block counts at cover ≥ 0.5; `MIN_CORE`, `MIN_BLOCKS` unchanged | `rawedge.read(..., mask=None)`: AND the mask into the core mask (`edge_mask`, `rawedge.py:183`) and into the block selection; numpy and `read_cpp` both |
| Empty Target (`raw_td`) | Tukey(0.25) window over the box (`emptytarget.measure`, `:83`) | window `w = Tukey x m_s`, with `m_s` the ROI mask blurred by a 4-plane-px box; the noise-only SD uses the actual window: `kappa = sqrt(N sum w^4) / sum w^2` (the formula of 5aj, now for the actual window) | `measure(win, ph, origin, black, mask=None)`; `MIN_PLANE` stays 32 on the box, plus a covered area of at least 32² plane px |
| noise (`sn_ref`, Ln) | frame level: the Frame Noise line at the reference exposure; slope `a` from the target's window | unchanged: the slope from the ROI bounding-box window | none |
| Blur Meter | `rate_region(crop[box])` (`track.py:1997`) | `rate_region(crop[box], mask=roi_mask)`, already supported | pass the mask |
| Green Detail, Burst Octaves | 480 px crop on the reference AF box (`regdetail.py:145-169`) | the registered reference ROI (section 2) | section 2 |
| `u_hat`, levels, S | `merged.burst_explain` over the frames' inputs | unchanged inputs and order; S per section 3 | section 3 |

`track.measure(path, jpg, row, box, row_out=None, mask=None)` passes `mask` down to `rawgate.add_to_row` / `features` and to the
Blur Meter. The mask is full-res `(x0, y0, x1, y1, bool)`; `features` cuts it to the decoded window.

### 1.5 AF box inputs removed from Subject scoring

| site (`c8e3c74`) | today | change |
|---|---|---|
| `af_viewer.py:4268` `anchor_of` | the single AF box when its centre is inside the tracked box | not called on the Subject path; Nearest Subject uses the tracked box itself |
| `af_viewer.py:4294` `segment_box(..., anchor=anchor[0])` in `track_detect` | the AF box picks among candidates | `anchor=None`: the most overlap with the tracked box, then confidence (`subject.py:718`) |
| `af_viewer.py:4353`, `:4360`, `:4376` | `anchor_of` in the track cache key, `track_subject` and the loop | drop it from the key (the key still changes, so old track entries recompute); `track_subject(..., anchor=None)` |
| `af_viewer.py:4736-4737` Part Stage path | `segment_box(..., anchor=anchor[0])` | `anchor=None` |
| `subject_cpu.py:404`, `:587` `anchor_zone` | sharpest 3x3 block overlapping the anchor | removed from scoring; `mask_features` returns the tiles; the ROI builder of 1.3 makes the zone. `anchor_zone` may stay for a debug view |
| `af_viewer.py:3964`, `:5922` | `autoseed_pick(cands, af)` | confidence only |

AF box mode is untouched: it keeps measuring the camera AF box. The camera AF box may still be drawn thin beside a subject target
(`cam_box`, `subject_target.py`); it is display only.

## 2. Green Detail and Burst Octaves on the ROI (decision B)

### 2.1 Method: registered reference ROI

1. **Reference.**
   - Box mode: as today, the candidate with the best `mg_rank`.
   - Subject mode: the frame with the best `mg_rank` among frames whose ROI is their own (`roi_src = own`).
2. **Registration.** As today (360 px template, 600 px search, `SCORE_MIN`, `NCC_MIN`), centred on the reference ROI's centre
   instead of its AF box centre:
   - `plan_burst` frame dicts get `box = ROI centre` (`regdetail.py:145-169`, `pass_jobs` `:444-507`, which today reads
     `box_cx` / `box_cy`; in Subject mode these already hold the zone centre via `subject_target.rows`).
   - The registration window may be larger than the ROI: it only finds the scene shift.
3. **Reading region.** The reference ROI (bounding box and mask), moved by each frame's match displacement (even sensor px).
   - Not the frame's own ROI: the test below shows a per-frame ROI costs 1.5-3.8 points.
   - A frame that does not register has no reading (0 contribution), as today.
4. **Green Detail.** `rgdlib.green_detail` over the moved ROI's bounding box (side = the box, at least 160 px), with a tile mask:
   a 16x16 plane-px tile counts when it is clean (as today) and its ROI cover is ≥ 0.5. Needs the sharplib export to take a tile
   mask (`sharp_raw_mosaic_green_detail` + mask), or the numpy reference `notes/eagle/proto/2026-10-15-rgd-reference.py` with the
   mask.
5. **Burst Octaves.** Tiles of 72 plane px (144 sensor px) over the ROI's bounding box. When the box holds fewer than 2 x 2 of
   them, use one tile of the largest multiple of 8 plane px that fits.
   - A tile counts at cover ≥ 0.5.
   - The per-tile noise floor uses `RELSD_CAL x ZONE_PL / tile_pl`, as `bandladder.tile_x`.
   - `bl_x` is the mean over the counted tiles. Prototype `bo_tiles` and `bo_x` in
     `notes/eagle/proto/2026-10-19-roi-burst-terms.py`.
   - The decode adds `MARGIN_PL` (64 plane px) on every side for the coarse octaves.
6. **Detail-above-noise tile gate.** The tile set is the same for every frame of the burst. Decide it once per burst: a tile is
   kept when, in at least one registered frame, one of octaves 0-2 has `P > 2 sd` (above its noise floor). A tile flat in every
   frame (sky, a blank wall) is dropped from every frame. A per-frame gate would make the reading depend on the frame's own
   noise. Green Detail needs no extra gate: a flat tile adds zero-mean noise, and the `ln(max(gd_z, 0) + 0.1)` floor holds it.
   Empty Target already removes frames with no detail at all.
7. **Guard clip before C.**
   - At `merged.py:451-452` (`_inputs`) and `centre` (`:470`), after the burst centring:
     - `xrel - median` is clipped to [-4.0, +3.0];
     - `bl_rel` to [-16, +14] before the division by 5 (so `bl` and `Lx_bl` see the clipped value).
   - On the owner's pair bursts (846 crop readings) the centred ranges were:

     | | p0.5 | p99.5 | min | max |
     |---|---|---|---|---|
     | `xrel - median` | -3.2 | +2.4 | -3.8 | +2.6 |
     | `bl_rel` | -12.4 | +11.9 | -16.4 | +13.6 |

   - So the guard never binds on validated data; pair numbers stay put.
   - It only stops a misregistered frame from moving C beyond anything ever seen.
   - A tighter clip is not an option: earlier, the bl clip alone cost H about 11 points (5af).

### 2.2 Burst-invariance test (run in this job)

Protocol:

- **Data and runs.** Owner pair picks, sets H, C and P, 68 bursts, 1,478 decided pairs. Each frame of the pair bursts was read
  by `notes/eagle/proto/2026-10-19-roi-burst-terms.py` and scored by `2026-10-19-roi-burst-terms-eval.py`.
- **Fusion term swap.** Each variant's two terms were swapped into the Fusion Score; the other inputs come from the judged crop
  (validate.py cache).
- **Parity.** The crop480 arm reproduces the shipped logit_crop exactly (93.5 = 93.5).
- **Bootstrap.** The unit is the burst, 2,000 draws.

| variant | GD xrel | BO (ROI tiling) | Fusion | Fusion vs crop480 |
|---|---|---|---|---|
| crop480 (judged, registered) | 86.9 | 92.7 | 93.5 [92.3, 94.7] | - |
| roi240 (middle 240 px, registered) | 83.3 | 92.9 | 92.6 | -0.9 [-1.7, -0.1] |
| jit24 (per-frame ROI drift ±24 px) | 85.7 | 91.4 | 91.9 | -1.5 [-2.5, -0.6] |
| jit48 (±48 px) | 85.4 | 86.7 | 89.7 | -3.8 [-5.4, -2.3] |
| afbox (each frame's own AF box, not registered; C+P) | 89.2 | 89.6 | 91.7 | -1.8 [-5.0, +1.5] |
| ref1 / ref2 / ref3 (runtime registration, reference forced; C+P) | 91.9 / 92.5 / 91.9 | 89.1 / 89.4 / 88.4 | 90.9 / 92.0 / 91.1 | -2.7 [-6.1, 0.0] / -1.5 [-3.6, +0.3] / -2.4 [-5.3, 0.0] |
| no GD, no BO | - | - | 58.1 | -35.4 [-40.5, -29.0] |

H alone (1,108 pairs, 21 bursts): roi240 -1.2 [-2.1, -0.3] (GD -4.5: the smaller ROI loses the stacks' coarse detail), jit24
-1.1 [-2.0, -0.2].

Within-burst Spearman with crop480, median over bursts:

| variant | GD | BO |
|---|---|---|
| reference changed (ref1-3) | 1.00 | 1.00 |
| jit24 | 1.00 | 0.99 |
| jit48 | 0.99 | 0.94 |
| roi240 | 0.94 | 1.00 |

The sd of a frame's change, relative to the burst's spread:

| variant | GD | BO |
|---|---|---|
| reference changed | 0.07-0.09 | 0.19-0.20 |
| jit48 | 0.08 | 0.17 |

Shuffling the frames changes nothing: the readings are per frame. The only coupling is the pooled noise line of Burst Octaves
and the median.

**Dropping frames.** On the ranking, dropping frames has no effect: C differences cancel the burst median. On the absolute level
the effect is large (section 3.1).

**Verdict: in the score**, read on the registered ROI. Out of the absolute anchor (section 3.2).

## 3. Absolute 0-100 score (decision C)

### 3.1 Why `u_hat` cannot be the absolute level as it is

In merged12, `u_hat = b0 + b_Ln Ln + b_C C + burst-median terms`. C is centred on the burst median, and Green Detail and Burst
Octaves carry the largest weights (2.90, 3.94). In a focus stack the median frame is far from focus, so the best frame gets a
huge C. Cut the same stack to its near-focus frames and it does not.

Test (`2026-10-19-abs-anchored.py`, `-compo.py`; crops of the H, C and P pair bursts): change of the best frame's `u_hat`.

| subset | shipped `u_hat` | without GD/BO | anchored `u_abs` (below) |
|---|---|---|---|
| near-focus frames only (within 1 log2 of the best `u_geo`, 21 stacks) | +1.73 (p10 +0.21, p90 +2.87) | -0.22 | **0.00** |
| random halves that keep the best frame (1,347) | median abs 0.25, p90 0.81 | 0.07 | **0.00** |

Every absolute rule, shipped or new, must therefore not read the burst through GD/BO medians.

Across stacks, no single reading tracks the best frame's absolute blur (Spearman with `u_geo` over 26 stack-best frames):

| reading | Spearman |
|---|---|
| `u_hat` | 0.31 |
| es_n50 | -0.33 |
| x_E | -0.08 |
| fa_tile75 | -0.21 |

Read this as follows:

- Detecting a stack that never reaches focus is weak. 8 H stacks have a fitted floor of 4-12 px. Some of those floors may be
  fit artefacts; for example, the "HOGY VA" stack at ISO 12800 has F 9.8, while the same scene at ISO 6400 and 25600 has F 0.9.
- The anchored score fixes the composition dependence, not this.

### 3.2 Formula

Per burst of main-model frames (`merged.burst_explain` input dicts):

```
u_full(f) = burst_explain(feats)[f].uhat                          # shipped, ranking (mg_rank stays p_blur3 of it)
b         = argmin_f u_full(f)                                    # best frame (ties: first)
u_one     = explain(dict(feats[b], gd_z=None, bl_rel=None)).uhat  # b alone: C = 0, its own z for the medians, no burst terms
u_abs(f)  = u_one + (u_full(f) - u_full(b))
u_lim(f)  = log2 hypot(D_PIX, airy_f) + BETA * Ln_f               # airy_f = merged.airy_px (EXIF N, pitch); Ln_f = noise_term
e(f)      = u_abs(f) - u_lim(f)
S(f)      = 100 * 2 ** -max(0, e(f))                              # shown rounded; 100 = at or past the limit
level     = sharp S >= 74, likely >= 45, soft >= 28, else verysoft;  capped frames (No-Edge, Noise Ceiling) at most likely
```

- **Monotone.** Within a burst, S is non-increasing in `u_full`. The ranking stays on `mg_rank`; frames tied at 100 keep their
  order.
- **Relative rule gone.** The du rule and the caps of `LEVEL_SETS` are removed: a burst that never reaches the limit has no Sharp
  frame.
- **Single-frame burst.** `u_abs = u_one(f)`.
- **J5 frames.** No S; level from `J5_CUTS` as today.
- **The p shown.** It becomes S. Optionally keep `p_level` as an internal chance of Sharp:
  `sigmoid(K_SLOPE x (log2(100 / 74) - e))`.
- **Reference code:** `burst_scores` in `notes/eagle/proto/2026-10-19-abs-score.py`.
  - Its self-test passes.
  - S never increases down the ranking.
  - Synthetic stack: the best frame's `u_abs` moves 0.000 log2 when the stack is cut to near focus; the shipped `u_hat` moves
    +1.525 there.
  - 100 at the limit, 50 at twice.

### 3.3 The system limit

- **`D_PIX` = 0.9 sensor px.** The pixel aperture, low-pass filter and lens at focus, as an equal-disc diameter.
  - Source: the median fitted floor F of the owner's stacks that reach focus (F 0.66-0.99 on 17 of 26 stacks, `ugeo.json`;
    **human-derived**).
  - The pixel box alone is about 1.15 px (disc equivalent of sigma 0.29 px). D_PIX is in the camera's own px, so a 20 MP body's
    limit is set in its larger px automatically. No body table.
- **`airy`.** `merged.AIRY_UM` 0.958 um x N / pitch: EXIF f-number (the extender is included), pitch from the focal-plane tags.
  Already computed per frame (`rawgate.py:675`). Examples: 1.22 px at f/5.6 and 1.55 px at f/7.1 on 4.39 um; 0.89 px at f/5.6 on
  the R1's 6.0 um.
- **`BETA` = 0.12 [0.04, 0.21] log2 per Ln unit.**
  - The slope of the best frame of each burst, `u_one - log2 hypot(0.9, airy)`, on Ln. 507 bursts of park1 and park30sep, burst
    bootstrap, no labels.
  - The model's own `b_Ln` (0.457) is already inside `u_one`; BETA is what is left. At focus the stacks gave 0.24, confounded with
    content.
  - Effect: at Ln = 2 (ISO about 25600) the limit is 1.18x wider.
  - Full cancellation (BETA = b_Ln) over-corrects: ISO ≥ 6400 then gets 2-3x the Sharp share of ISO < 1600.

### 3.4 Bands and how they were fitted

Fixed S bands. Three human sources plus the owner's share guidance. Data: AF-box runtime readings (af_field on scratch, read only,
worktree at `afa8bd1`).

- **Stack 9641-9670** (R5 II, ISO 2000, f/5.6, AF box). The owner's words: 9655 / 56 sharp, 9654 likely, 9657 soft, 9653 / 58 very
  soft. S: 83.0, 74.5, 46.1, 30.0, 26.1, 20.2.
- **Near-miss grades N** (188 of 200 frames resolved on the offload SSD, 13 bursts; AF-box reading).
  - Region caveat: the owner graded head / eye in 7 bursts.
  - Sharp-vs-rest AUC: 0.765 for `e`, 0.741 for the shipped `u_hat` (pooled across bursts).
- **Shares** on park1 (6,811 frames, 349 bursts) and park30sep (1,147, 158), no labels.

| band set (Sharp / Likely / Soft cut on S) | main-shoot shares S / L / So / VS % | bursts with a Sharp frame | owner's words | N sharp -> S / L / So / VS % | N sharp BA |
|---|---|---|---|---|---|
| **H: 74 / 45 / 28 (recommended)** | **30.3 / 40.7 / 13.6 / 15.3** | 66 % | **6 / 6** | 54 / 35 / 10 / 1 | **0.704** |
| 80 / 55 / 35 | 24.3 / 33.6 / 21.7 / 20.4 | 57 % | 3 / 6 | 46 / 38 / 12 / 4 | 0.678 |
| 90 / 60 / 40 | 18.2 / 32.2 / 24.9 / 24.6 | 41 % | 2 / 6 | 41 / 40 / 12 / 7 | 0.663 |
| G: owner's shares 5 / 15 / 35 / 45 (needs the limit moved to 0.68x physical: `E0` = -0.56, bands 90 / 60 / 40) | 4.7 / 13.9 / 32.4 / 49.0 (park1); 6.8 / 14.0 / 35.2 / 43.9 (park30sep) | 12-19 % | 2 / 6 (9655 / 56 Soft) | 19 / 22 / 40 / 19 | 0.58 |
| shipped merged12p (relative + caps) | 12.0 / 40.2 / 32.5 / 15.4 (park1) | - | 5 / 6 (9654 Soft, at the knife edge) | - | - |

Notes on the table:

- N's slight grades under H: 15 / 56 / 27 / 2 %.
- G puts the bar below the physical floor: Sharp would mean an estimated blur under 0.68 x hypot(0.9, airy).
- The two owner instructions disagree by a factor of about 6 in the Sharp share. The owner's own labels (grades and words) put
  his sharp/slight line near S 74.

**Recommendation: H.** The pair and grade labels are the ground truth (RULES, Evaluation). The share guidance is a prior. Put the
conflict to the owner with this table. The constants are three numbers, so a change is a one-line bump.

H by ISO band (main shoots):

| ISO band | frames | Sharp / Likely / Soft / Very soft % |
|---|---|---|
| < 1600 | 994 | 26.4 / 34.5 / 10.9 / 28.3 |
| 1600-5000 | 4,188 | 27.1 / 44.3 / 13.2 / 15.5 |
| ≥ 6400 | 2,776 | 36.6 / 37.6 / 15.4 / 10.4 |

The high-ISO band is not penalised. Its higher Sharp share may be real (many of these are 700 mm bursts on a static perch) or a
residual noise bias; BETA's CI (0.04-0.21) covers both.

Bodies: only 13 RAW body samples, not focus-checked, one per scene.

| body | S | levels at H |
|---|---|---|
| R1 | 68, 68, 32, 64, 43 | 3 Likely, 2 Soft |
| R5 | 66, 21, 47, 40, 81 | 1 Sharp, 2 Likely, 1 Soft, 1 Very soft |
| R5 II samples | 60, 53, 98 | 2 Likely, 1 Sharp |

No body is pushed to soft as a whole, but this cannot validate body scaling. The 20 MP case (R6) has no files. Body scaling is
derived (the limit is in the body's own px), not measured.

### 3.5 Pair accuracy (owner pairs)

- **In-burst.** Unchanged by construction: the order is `u_full`'s.
  - This run: H 93.4 [92.1, 94.7] (1,108 pairs), all sets 93.5 [92.3, 94.7] (1,478 pairs, 68 bursts).
  - The validate.py c43ddaa number was H 93.6 on its pair set.
  - S itself ties frames at 100. Rank by `e` (unsaturated) or `mg_rank`, never by the rounded S.
- **Cross-stack** (26 stacks: 20 H, 6 C; 633 frames; 149,326 cross-stack pairs with |du_geo| ≥ 0.5; stack bootstrap 2,000 draws;
  against `u_geo`, human-derived):

  | score | cross-stack agreement | vs p_lvl |
  |---|---|---|
  | p_lvl (c43ddaa) | 85.6 [79.6, 91.1] | - |
  | -e (this spec) | 85.8 [79.6, 91.8] | +0.3 [-3.7, +3.7] |
  | `u_abs` without the noise term | 87.2 | +1.6 [-1.7, +4.8] |
  | shipped `u_hat` | 80.6 | -4.9 [-11.0, +1.5] |

- **At-focus calibration** (in-focus frames of the 17 stacks that reach focus): the sd of `e` is 0.62 log2 against 0.94 for the
  shipped `u_hat`.
- **Crop vs AF box** (the ROI caveat). Physical anchor, BETA 0.12:
  - C stack crops' best frames: S 78, 59, 77, 100, 100, 39 (9655's crop 78, its AF box 83).
  - The two scoring 100 are ISO 25600 stacks whose best frames are 8.3 and 3.9 px (`u_geo`): a high-noise blind spot of the
    absolute level.
  - H stacks that reach focus score 24-47. The absolute stage under-rates these indoor ISO ≥ 6400 scenes by about 1-1.5 log2.
  - The bands are calibrated on AF boxes of field bursts.
- **Not run.**
  - Set R (field pairs, park1 / park30sep): not rescored here. Its frames now resolve on the offload SSD; see 3.6.
  - The held-out validation pairs (V): not used for fitting. In-burst order cannot change, so V is an acceptance item.

### 3.6 Resolving frames (the validate.py collision bug)

`validate.find` tries `<root>/<folder>/<name>` over every shared root. It also adds `MAGPIE_RAWS`. File numbers repeat across
cards, so `100EOSR5/R52_xxxx` of park1 resolves to the 2026-10-16 card frame of the same name whenever the card root comes first
or park1 is not mounted.

How this run resolved frames:

- Only scoped roots (`SET=DIR`), with `MAGPIE_RAWS` unset:
  - H: the 6AF8 SSD;
  - C and P: `<ssd>/2026-October-16-card`, plus the SSD root for P's `2026-October-13-14` bursts;
  - N and R: `<offload>/shoots/park1` and `/park30sep`.
- A frame must resolve under exactly one root.
- N frames checked by EXIF `DateTimeOriginal`: all 2026:09:24 / 2026:09:30 (park1 / park30sep), none from October.

Fix for validate.py (sparrow, small):

1. Drop the automatic `MAGPIE_RAWS` root.
2. When a set has scoped roots, never fall back to shared ones.
3. Resolve from the pair-set JSON's `frames[].path` when given (`--pairset SET=json`).
4. Print the capture-date range per set.

## 4. Versions and acceptance

### Version bumps (RULES, "Numbers and models")

| constant | value | why |
|---|---|---|
| `MODEL_V` (`field/merged.py`) | `merged13` | anchored absolute score S, fixed bands, relative rule and caps retired, guard clip in C |
| `SM_V` (`field/subject_cpu.py`) | `m7` | ROI kinds replace Anchor Zone |
| track `VERSION` (`field/track.py`) | `t26` | AF box anchor out of the track key and of Nearest Subject; `measure` takes a mask |
| `GATE_V` (`field/rawgate.py`) | `g19` | mask inputs to the RAW step (x_E, Empty Target) |
| `CACHE_V` (`af_field.py`) | `c19` | rows carry `roi_kind`, `roi_src`, `roi_mask` |
| `RGD_V` (`field/regdetail.py`) | `rgd8` | registration centred on the ROI, reading on the moved ROI, tile mask |
| `BL_V` (`field/bandladder.py`) | `rb2` | ROI tiling, burst tile gate |
| pairscore `SCORE_V` | `ps8` | new columns `S`, `e`, `u_abs` |
| sharplib | ABI 4 + new export `sharp_box_measure_masked` (probed); both repositories | |

### Acceptance before merge

The merge is one branch with box mode first, then Subject mode. Kill rule: any check fails.

1. **Parity.**
   - `burst_scores` of the prototype equals the runtime S to 1e-12 on the validation set.
   - Box-mode `u_full` is unchanged against merged12p (max abs diff below 1e-9) where no ROI change applies.
2. **In-burst pairs.**
   - Run validate.py (scoped roots) on H, C-full, C-gap, P and R (rescored on the offload SSD).
   - Paired against merged12p on the same pairs, per set and ISO band.
   - No 95 % CI entirely below 0. The expected difference is 0, since GD/BO on the ROI change the box-mode crop reading only
     through the tile gate and clip.
3. **Cross-stack.** -e vs `u_geo` on the 26 stacks: no CI entirely below 0 against p_lvl (here +0.3 [-3.7, +3.7]).
4. **Composition.** Cut each stack to its near-focus frames: the best frame's S changes by 0 (by construction).
5. **Levels.**
   - The owner's words on 9641-9670: 6 / 6.
   - Main-shoot shares (park1, park30sep, validation) within ±3 points of section 3.4 for the chosen band set.
   - N Sharp balanced accuracy at least 0.68.
6. **Subject ROIs.** New, and needed before the Subject levels count as calibrated:
   - Report the S distribution of eye / head / subject ROIs against the AF box of the same frames, on a subject-tracked folder
     (`park1` birds).
   - If the median shift exceeds 0.3 log2, the ROI kind gets its own offset in `u_lim`, fitted on the owner's level words or
     pairs judged on that ROI (a pair set with part = eye / head exists in the picks' `part` column).
   - Until then the Subject level shows "provisional".
7. **Held-out validation pairs** (`validation-2026-10-18`, set V): in-burst agreement reported, paired vs merged12p, no CI
   entirely below 0. This is the existing provisional-model kill rule.
8. **Empty Target, J5 and No-Edge frames.** Unchanged counts on H / C / P.

## 5. Files

- **Spec.** This note.
- **Prototypes** (`notes/eagle/proto/`; paths through `MAGPIE_SCRATCH` and `MAGPIE_REPO`):
  - `2026-10-19-abs-score.py`: the score, with a synthetic self-test.
  - `2026-10-19-roi-burst-terms.py`: the ROI variants reader, with `bo_tiles` / `bo_x` for Burst Octaves on any ROI.
  - `2026-10-19-roi-burst-terms-eval.py`: section 2.2.
  - `2026-10-19-abs-runtime_us.py`: `u_abs` on af_field tables.
  - `-abs-anchored.py`, `-abs-compo.py`: composition and cross-stack tests.
  - `-abs-final.py`, `-abs-phys.py`: bands, shares, N and the owner's words.
  - `-abs-n_us.py`: N matching with the date check.
  - `-abs-stacks2.py`: readings vs `u_geo` across stacks.
- **Scratch data:** `<scratch>/eagle-roi/` (af_field outputs of validation, park1, park30sep, body samples, stack 9641-9672;
  `roi/roi_terms.json`; `ana/*_us.csv`, `final_constants.json`).
