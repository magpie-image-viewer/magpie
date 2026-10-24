# Card 3: static straight lines (comb, railings), whips and pans vs the smear detectors

eagle, 2026-10-24. Main at `8281cf4` (runtime unchanged since `5257188`, merged26). Scripts and outputs: `<magpie-data>/eagle-card3/`
(a_exif, b_dist, a3_overview, c3_collect, d_levels, m_motion, n_table, o_sheets, p_stats, q_length, r_deq_check, s_picks). Card
read only.

**Labels.** No owner grade on these frames yet. "Camera motion" L_exp below is **agent-derived** (registration of the static scene
between consecutive burst frames, method in section 2); visual verdicts are **eagle's (agent labels)**. The card-2 check in
section 6 uses the **owner's** card-2 grades (human).

## 1. EXIF survey

`<card EOS_DIGITAL>/DCIM/100EOSR5` now holds 313 frames R52_2528..R52_2840, EXIF dated 2026-10-24 23:08:53-23:11:14 (camera
clock; a different card's contents from the earlier 1273-frame card with the same label). All: R5 Mark II, RF70-200 F2.8 Z +
RF1.4x = **280 mm f/4** (one focal length only; the owner's 70 / 135 / 200 mm sweep is not on the card), EFCS, H+ drive, IS on,
C-RAW, AI Servo. Shutter: 1/1000 63, 1/350 85, 1/125 24, 1/90 12, 1/60 47, 1/45 51, 1/8 19, 1/2 12. ISO: < 1600 71, 1600-5000 79,
>= 6400 163 (25600 on 78). AF: Flexible Zone 1 231 (multi-point), AF Point Expansion 82 (single box); a camera AF box exists on 165
frames, 148 have no AF target (section 2: virtual box).

Scenes (agent, from `inspect/overview.jpg`; 22 bursts by capture gap): **comb** ("hair brush": a black comb with thin parallel teeth
at close range, bursts 0-12, 195 frames) and **railings** (vertical bars in a lit window at night, bursts 13-21, 118 frames).
Line orientation is set by camera roll: the electronic-level RollAngle tag reads 0, -35..-45 and -89..-91 deg per sub-burst, so each
scene was shot with horizontal, diagonal and vertical lines in the image. The measured line direction of each box (structure tensor
on the JPEG box, `n_table.py`) follows the roll.

| burst | scene | t | ISO | roll | frames | camera motion L_exp median / max (px) |
|---|---|---|---|---|---|---|
| 0-2 | comb | 1/90 | 1250-1600 | -9 / 15 / -89 | 12 | 1-2 / 4 |
| 3-5 | comb | 1/1000 | 12800-16000 | -1 / -44 / -90 | 12 | 0.2-0.4 / 0.5 (static) |
| 6-7 | comb | 1/45 | 200-1250 | -2 / -45 | 51 | 145-176 / 563 (whipped) |
| 8-9 | comb | 1/1000 | 4000-25600 | -2 | 51 | 8-11 / 38 (whipped) |
| 10-12 | comb | 1/350 | 1600-10000 | -1 / -69 / -89 | 85 | 23-44 / 87 (whipped) |
| 13-15 | railings | 1/60 | 20000-25600 | 0 / -37 / -91 | 47 | 0-4 / 33 |
| 16-18 | railings | 1/125 | 25600 | 0 / -35 / -91 | 24 | 1-2 / 3 |
| 19-20 | railings | 1/2 | 640-1000 | 0 | 12 | no estimate (gap > 0.5 s) |
| 21 | railings | 1/8 | 3200-6400 | 1 | 19 | 135 / 593 (pan / shake, mostly vertical: along the bars) |

**Per-frame gyro / IS data: none usable.** RollAngle and PitchAngle are latched once per sub-burst (the same value on every frame of
a run), so they give orientation only, not motion. The owner's warning holds: 1/1000 is not static here. Bursts 8-9 at 1/1000 carry
8-38 px of whip.

## 2. Method

- Readings per frame, as in card 2 (`c3_collect.py` reuses the card-2 harness): main level / S (merged26 burst_explain, Blur Meter
  off), the box smear rule (`box_mb >= 0.20` and min `box_es_dirs < 0.135`), the Blur Meter as the default pass rates it
  (`blur_px`, direction, capped at exp_s x V_MAX), and RAW Edge Width.
- Box: the camera AF box (165 frames). The 148 no-target frames get a **virtual box**: 384 px (JPEG) centred on the centre of the
  camera's AF zone points. The runtime would leave them unrated, so it is used only as a detector test.
- **Camera-motion estimate L_exp (agent-derived).** The scenes are static, so the global shift between consecutive frames is camera
  motion. Phase correlation runs on the 1/8-scale JPEG of frame k against k-1 and k+1, giving the image speed v = shift / dt (dt from
  SubSec time, ~0.105 s). Then L_exp = |v| t (full-res px) and the direction is that of v.
  - It assumes constant angular speed over the 0.1 s gap, so a reversing whip is under-read.
  - Its floor is ~8 px x t / dt: 0.08 px at 1/1000, 1.8 px at 1/45.
  - Check: on the comb, frames with L_exp across the teeth (2657, 2663, 2678, 2687, 38-50 px at 82-88 deg to the teeth) show
    visible smear. Frames with L_exp along the teeth (2552, 2564, 116-225 px within 4 deg of the teeth) show sharp teeth. The
    estimate's direction is right; its magnitude is approximate.
- Content frames: Empty Target state '' (263 of 313; 50 blank or dark boxes dropped). Classes: quiet L_exp < 2 px, small 2-10,
  clear >= 10, unknown (no estimate).

## 3. Detectors

Counts are content frames (`p_stats.out`).

| class | n | box rule fires | Blur Meter >= 30 | Blur Meter >= 40 | Blur Meter no reading |
|---|---|---|---|---|---|
| quiet (L < 2 px) | 81 | 6 (7 %) | 9 (11 %) | 3 (4 %) | 27 |
| small (2-10) | 45 | 4 (9 %) | 3 (7 %) | 3 | 12 |
| clear (>= 10) | 124 | 11 (9 %) | 36 (29 %) | 30 (24 %) | 67 |
| unknown | 13 | 0 | 1 | 0 | 10 |

**Box smear rule.** It fires at the same rate on quiet and clear frames, so it does not see motion here. Its anisotropy `box_mb`
*falls* with smear on the comb (Spearman -0.26 with L_exp; quiet median 0.15, clear 0.08): parallel lines are anisotropic by
content, and smear across them evens the orientations out. **The eye false cap reproduces on thin parallel lines.** It fires on
sharp, static comb frames with horizontal or diagonal teeth (2536-2538 at 1/90, 2547 at 1/1000; box_mb 0.21-0.27, min es
0.118-0.134), on a blank flat field (2688) and on a horizontal railing bar (2782).

**Blur Meter.**
- **False flags on quiet frames: 9 of 81 at >= 30 px, 3 at >= 40 px.** Six of the nine sit exactly at 30.0 px. These are 1/1000
  frames where the meter measured more and was capped at exp_s x V_MAX = 30 px: 2548-2551 with horizontal teeth, 2609. A >= 30
  threshold therefore fires on every capped 1/1000 frame; >= 40 cannot fire at 1/1000.
- **False length on static lines.** The large false lengths are the defocused diagonal teeth 2532-2534 at 1/90: 214-288 px with
  L_exp 2-3 px. Along a line the image is smooth over its whole length, and a defocused line has no across-line detail to pin the
  ellipse. Meter direction vs line direction on the quiet flags: within 5-18 deg (along the line) on 2532, 2609, 2749, 2790
  (railings, 33-47 px along the bars); ~68 deg off on the capped 2548-2551.
- **Hit rate on clear smear: 36 of 124 (29 %) at >= 30, 30 at >= 40.** On the 57 clear frames with a reading it is 63 %. The
  meter returns no reading on 67 of 124: no edge tiles in the smeared, defocused or dark box.
  - Motion across the lines: 28 of 87 at >= 30. Along the lines: 8 of 37.
  - **Pans along the bars (burst 21, 1/8 s, L_exp 135-529 px vertical along vertical bars): 0 flags.** The bars stay crisp across;
    only the window sill smears (2834: meter 15 px at 87 deg, the right direction but under-read).
- **30 vs 40 px.** 40 removes the capped-1/1000 false flags (9 -> 3 on quiet) and loses 6 of 36 hits on clear frames. On card 2
  the owner tags gave 15 / 25 hits at 30 and 13 / 25 at 40, with 1 owner-sharp flag at either threshold. **Recommend 40**, or
  require blur_meas > blur_cap to count as "at least", never as a hit by itself.

**Thin parallel lines (brush teeth).** Static and sharp, they read like eyes to the box rule (false caps). To the Blur Meter they are
harmless while sharp (2540, 2544: 15-18 px). Defocused, they give the meter its worst false lengths (2532-2534). Main reads none of
the 81 quiet frames Sharp (41 Probably sharp, 40 Soft or Very soft) at 280 mm f/4 with the extender. RAW Edge Width never sits at
its floor on this card. The level on comb close-ups is outside this test.

## 4. Which smear reading is a px length

Spearman rank correlation with L_exp on content frames with an estimate (`q_length.out`; agent-derived reference):

| reading | comb | railings | all |
|---|---|---|---|
| Blur Meter blur_px (capped) | +0.47 (95) | -0.01 (49) | +0.38 (144) |
| Blur Meter blur_meas (uncapped) | +0.43 | -0.01 | +0.37 |
| blur_la (along-length) | +0.45 | +0.12 | +0.38 |
| box_mb (anisotropy) | -0.26 (115) | +0.15 (67) | -0.17 |
| worst-axis edge width 1 / min(box_es_dirs) (px, derived) | +0.45 | +0.27 | +0.51 (182) |

- **box_mb is not a length.** It is a content anisotropy and runs the wrong way on lines.
- **Blur Meter blur_px is the only reading in px of smear length.**
  - Accuracy on clear frames with a reading (56): log2(blur_px / L_exp) median -0.12 (IQR -1.67 to +0.75, a factor ~3 either way).
    blur_px / L_exp is 0.77 at L 10-30 px, 1.25 at 30-80 and 0.31 above 80 px, where tile limits (55-85 px) and the exposure cap
    saturate it.
  - Direction within 30 deg of the motion on 41 %.
  - False length on static lines: median 13 px, q90 30 px on quiet frames, and up to 288 px on defocused parallel lines.
- **The worst-axis edge width** tracks L_exp best overall (+0.51), but it is a width that grows with defocus as much as with smear
  (quiet median 5.4 px, clear 8.3). It is not specific to motion.
- No reading sees smear along the lines (burst 21, 2552, 2564), and none needs to: along-line smear leaves the lines sharp.

## 5. Design: smear on the defocus scale (owner decision 2026-10-24: "drop to soft ... treat smear on the same scale as sharpness")

Proposed rule:
1. Smeared frames never read Sharp.
2. The measured smear length L enters u on the same disc-diameter px scale as defocus: D_tot = sqrt(D_def^2 + D_eq^2),
   u = log2 D_tot.
3. Conversion. A box PSF of length L has variance L^2 / 12 along the smear; a uniform disc of diameter D has D^2 / 16 per axis.
   Equal variance gives **D_eq = 4 L / sqrt 12 = 1.155 L** (derived). Equal MTF50 along the smear (box 0.603 / L, disc 0.7052 / D)
   gives D_eq = 1.17 L (derived). The two agree.
4. Smear blurs one axis only; using it as an isotropic disc overstates blur across the smear. This is the conservative direction
   for "never Sharp".

## 6. CHECK against the owner's card-2 grades (human, 55 frames; not a fit)

`r_deq_check.py`: D_tot = hypot(2^u_abs, k L) with L = the Blur Meter blur_px of each graded card-2 frame and main's own u_abs and
u_lim.

| conversion | owner-sharp (24) | owner-slight with motion (18) | owner-soft with motion (7) |
|---|---|---|---|
| main, no smear term | 16 Sharp, 1 PS, 6 Soft, 1 VS | 14 Sharp, 3 PS, 1 Soft | 6 Sharp, 1 Soft |
| k 1.155 (equal variance) | 0 Sharp, 1 Soft, 23 VS | 1 Sharp, 17 VS | 1 Sharp, 6 VS |
| k 1.0 / 0.5 / 0.25 | 0 / 0 / 2 Sharp | 17 VS at each k | 6 VS at each k |
| k 1.155, Blur Meter floor removed (L' = sqrt(L^2 - 15^2)) | 14 Sharp, 1 PS, 6 Soft, 3 VS | 2 Sharp, 16 VS | 1 Sharp, 6 VS |

(PS = Probably sharp, VS = Very soft.)

**The equal-variance conversion with the Blur Meter length fails the check.**
- Every k from 0.25 to 1.155 puts 17 of 18 owner-slight motion frames at Very soft. The owner graded none Very soft.
- Without removing the meter's floor (3-12 px on sharp frames, up to 41 on one owner-sharp frame), it also sends owner-sharp frames
  to Very soft.

The owner's grades by blur_px:
- Owner-sharp: median 6, max 41.
- Owner-slight with motion: 12-98, median ~41.
- Owner-soft with motion: 24-142, median ~64.
- Soft vs slight AUC 0.77 (6 vs 17 frames).

To keep owner-slight smears inside Probably sharp (D_tot <= ~2 px) the conversion would need k ~0.03-0.05. That is an order of
magnitude below any physical equivalence, while on the comb blur_px matches the registration length within a factor ~1.

**Reading (inference).** A 30-50 px smear on a face keeps its across-smear edges sharp. The owner's tolerance for one-axis smear is
far wider than for isotropic defocus at the same second moment, or the owner judges at a viewing scale rather than 100 %. Either
way, "same scale" cannot mean equal variance in sensor px.

**Recommendation.**
1. Keep "smeared -> never Sharp" (Blur Meter >= 40 px, which passed on card 2).
2. Put Soft at an owner-calibrated smear length (card 2 suggests blur_px ~60-70 as the slight / soft edge), not at D_eq = 1.155 L.
3. Fit that edge only on new owner grades (this card's picks plus more card-2-like frames), held out by scene. Owner decision needed.

## 7. Burst context in the fallback level (for sparrow's ongoing check)

levels.json on card 2 holds both the in-burst S (`s_S`) and the one-frame S (`s_S1`).
- On the RAW Edge Width path they are identical (2399 frames, max difference 0).
- On the stage-B fallback (222 frames), S1 - S has median +0.3 and q10 / q90 -21 / +15: burst context moves the fallback level.
- But on the seven owner-sharp small-box eyes my one-frame S is also low: 1071 20 -> 30, 1733 31 -> 30, 0214 39 -> 28, 1595 34 -> 32,
  1694 39 -> 39, 0392 35 -> 28, 0435 29 -> 24. This is `burst_explain` on a one-frame list at main, not 48-54. If sparrow reads
  48-54 alone, the two "alone" paths differ; worth reconciling.

## 8. Owner grading picks (27; motion yes / no + direction)

- 14 "static?" frames: sharp-looking at fast or medium shutter, including the false flags of both detectors.
- 7 clear whips: 2 of them along the teeth, so the teeth look sharp.
- 3 unclear 1/1000 whips: smear or defocus?
- 1 defocused-line false length (2532).
- 2 pans along the bars.
- 11 of the 27 are virtual-box frames (no camera AF target). For those the owner grades the area at the AF-zone centre, and the
  viewer will show them unrated.

Sheets: `owner_sheet.jpg` (names only, upright, shuffled) and `magpie_sheet.jpg` (labelled). `picks.txt` lists plain paths;
`picks.json` holds card, folder, size and capture time.

| # | file | bytes | captured | t | ISO | box | L_exp px @ deg | Blur Meter px @ deg | box rule | line deg | main S | agent | why |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2540.CR3` | 39639210 | 2026:10:24 23:09:06.17 | 1/1000 | 16000 | camera | 0 @ 128 | 15 @ 74 | - | 83 | 51 | static? | sharp, vertical teeth, 1/1000, registration L 0; no detector fires |
| 2 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2544.CR3` | 39933098 | 2026:10:24 23:09:07.99 | 1/1000 | 16000 | camera | 0 @ 7 | 18 @ 120 | - | 126 | 62 | static? | sharp, diagonal teeth, 1/1000, L 0; no fire |
| 3 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2548.CR3` | 39476394 | 2026:10:24 23:09:10.46 | 1/1000 | 16000 | camera | 0 @ 88 | 30 @ 61 | - | 173 | 58 | static? | sharp, horizontal teeth, 1/1000, L 0; Blur Meter >= 30 (at its exposure cap 30 px) |
| 4 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2550.CR3` | 39130794 | 2026:10:24 23:09:10.64 | 1/1000 | 12800 | camera | 0 @ 32 | 30 @ 62 | - | 173 | 44 | static? | sharp, horizontal teeth, 1/1000, L 0; Blur Meter 30 (capped) |
| 5 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2547.CR3` | 39841450 | 2026:10:24 23:09:08.25 | 1/1000 | 16000 | camera | 0 @ 31 | 13 @ 96 | yes | 126 | 67 | static? | sharp, diagonal teeth, 1/1000; box rule fires (the eye false cap on thin lines) |
| 6 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2536.CR3` | 27266730 | 2026:10:24 23:09:00.25 | 1/90 | 1250 | camera | 1 @ 177 | nan @ nan | yes | 172 | 46 | static? | sharp-ish, horizontal teeth, 1/90, L 1; box rule fires |
| 7 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2654.CR3` | 39052970 | 2026:10:24 23:09:46.82 | 1/350 | 8000 | camera | 6 @ 178 | 8 @ 79 | - | 85 | 47 | static? | sharp, 1/350, L 6; no fire |
| 8 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2669.CR3` | 39471786 | 2026:10:24 23:09:48.11 | 1/350 | 8000 | camera | 0 @ 12 | 8 @ 53 | - | 83 | 53 | static? | sharp, 1/350, L 0; no fire |
| 9 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2672.CR3` | 38859434 | 2026:10:24 23:09:49.97 | 1/350 | 6400 | virtual | 0 @ 6 | 4 @ 142 | - | 85 | 70 | static? | sharp, 1/350, L 0; no fire |
| 10 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2690.CR3` | 39112874 | 2026:10:24 23:09:53.83 | 1/350 | 8000 | camera | 9 @ 94 | 9 @ 77 | - | 84 | 83 | static? | sharp-ish, 1/350, L 9; no fire |
| 11 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2739.CR3` | 37764778 | 2026:10:24 23:10:26.50 | 1/60 | 25600 | camera | 2 @ 179 | 9 @ 0 | - | 90 | 80 | static? | railings 1/60 ISO 25600, L 2, main S 80; no fire |
| 12 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2790.CR3` | 36974762 | 2026:10:24 23:10:43.97 | 1/125 | 25600 | camera | 1 @ 74 | 47 @ 92 | - | 87 | 52 | static? | railings 1/125, L 1; Blur Meter 47 px ALONG the bars |
| 13 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2749.CR3` | 37762218 | 2026:10:24 23:10:29.82 | 1/60 | 25600 | camera | 2 @ 55 | 33 @ 120 | - | 127 | 26 | static? | railings diagonal 1/60, L 1; Blur Meter 33 px along the bars |
| 14 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2782.CR3` | 37832362 | 2026:10:24 23:10:37.91 | 1/60 | 25600 | camera | 0 @ 112 | nan @ nan | yes | 1 | 24 | static? | horizontal bar 1/60, L 0; box rule fires |
| 15 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2657.CR3` | 38532778 | 2026:10:24 23:09:47.09 | 1/350 | 6400 | camera | 38 @ 179 | 39 @ 79 | - | 84 | 13 | smear | comb 1/350, L 38 px across the teeth, Blur Meter 39 |
| 16 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2663.CR3` | 31992490 | 2026:10:24 23:09:47.60 | 1/350 | 3200 | camera | 43 @ 1 | 86 @ 163 | - | 82 | 16 | smear | comb 1/350, L 43, Blur Meter 86 (its tile limit) |
| 17 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2687.CR3` | 39075498 | 2026:10:24 23:09:52.59 | 1/350 | 8000 | virtual | 50 @ 179 | 86 @ 84 | yes | 85 | 6 | smear | comb 1/350, L 50, Blur Meter 86, box rule fires |
| 18 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2678.CR3` | 38505642 | 2026:10:24 23:09:51.83 | 1/350 | 6400 | virtual | 41 @ 177 | 2 @ 90 | - | 85 | 15 | smear | comb 1/350, L 41 across the teeth, Blur Meter 2 (miss) |
| 19 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2564.CR3` | 25153706 | 2026:10:24 23:09:17.31 | 1/45 | 800 | virtual | 116 @ 86 | 65 @ 86 | - | 85 | 42 | smear along lines | comb 1/45, L 116 ALONG the teeth (86 deg): teeth look sharp; Blur Meter 65 |
| 20 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2570.CR3` | 21865642 | 2026:10:24 23:09:17.96 | 1/45 | 400 | virtual | 235 @ 88 | 97 @ 83 | yes | 85 | 12 | smear | comb 1/45, L 235, Blur Meter 97, box rule fires |
| 21 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2552.CR3` | 24757930 | 2026:10:24 23:09:14.90 | 1/45 | 800 | camera | 225 @ 89 | 56 @ 83 | - | 85 | 40 | smear along lines | comb 1/45, L 225 ALONG the teeth (89 deg): teeth look sharp; Blur Meter 56 |
| 22 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2603.CR3` | 41279146 | 2026:10:24 23:09:31.39 | 1/1000 | 25600 | virtual | 7 @ 167 | 7 @ 90 | - | 84 | 98 | unclear | comb 1/1000 whip, L 7, Blur Meter 7, main S 98: smear or not? |
| 23 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2618.CR3` | 40845482 | 2026:10:24 23:09:32.66 | 1/1000 | 25600 | virtual | 35 @ 172 | nan @ nan | - | 87 | 31 | unclear | comb 1/1000 whip, L 35, soft: smear or defocus? (virtual box) |
| 24 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2627.CR3` | 39532202 | 2026:10:24 23:09:38.53 | 1/1000 | 16000 | virtual | 33 @ 2 | 30 @ 87 | - | 85 | 12 | unclear | comb 1/1000 whip, L 33, Blur Meter 30 (cap): smear or defocus? (virtual box) |
| 25 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2532.CR3` | 27353258 | 2026:10:24 23:08:56.30 | 1/90 | 1250 | virtual | 2 @ 62 | 288 @ 54 | - | 68 | 18 | defocus? | diagonal teeth defocused, 1/90, L 2: Blur Meter 288 px false length? (virtual box) |
| 26 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2827.CR3` | 27401898 | 2026:10:24 23:11:13.20 | 1/8 | 3200 | virtual | 221 @ 91 | 2 @ 90 | - | 89 | 17 | pan | railings 1/8 pan, L 221 along the bars, Blur Meter 2 (virtual box) |
| 27 | `<card EOS_DIGITAL>/DCIM/100EOSR5/R52_2834.CR3` | 27388074 | 2026:10:24 23:11:14.65 | 1/8 | 3200 | virtual | 135 @ 88 | 15 @ 87 | - | 91 | 48 | pan | railings 1/8 pan, L 135 along the bars, sill smeared, Blur Meter 15 (virtual box) |
