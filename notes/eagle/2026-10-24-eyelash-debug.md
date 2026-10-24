# Why the eyelashes of R52_0491 read soft (eagle, 2026-10-24)

Labels: R52_0491 "absolutely, definitively sharp" and the other CASES.txt verdicts are **human** (owner). Everything else is
agent measurement from the code's own readings. The diag frames are checks here, never tuning targets: no constant below was
set from them. Recomputed from the RAWs in detached worktrees of 5659309 and HEAD 90883a9 (removed after the run); scripts,
tables and images in `magpie-data/eagle-eyelash/` (`stage_table.py`, `compact.py`, `lash_map.py`, `zoom.py`,
`real_lines.py`, `run_*.sh`; `table-{old,head-k1,head}.json`, `replay-*/`, `maps/`, `maps2/`). Prototype:
`notes/eagle/proto/2026-10-24-line-width.py`.

## 1. Plain answer

1. **Nothing in the measurement of the lashes went wrong first. The level model did.** At 5659309 a frame alone (0491 is a
   burst of one) gets its absolute blur from the stage-B prior: u = 1.470 + 0.435 Ln - 0.348 z_fa_tile75 - 0.263 z_x_E
   (log2 px). The intercept alone (a 2.8 px disc, the average frame of the fit) puts any frame 1.27 octaves above the
   f/2.8 limit (S 41); the ISO 5000 noise adds 0.29 octave; a normal eye-box tile steepness adds 0.18. S 29.7, soft.
   The readings that do see the eye's fine structure (Detail SNR tdf 1.51 / tdm 2.20) sit only in stage A, which is
   burst-centred: for a lone frame they weigh exactly 0.
2. **It is not lash-specific.** At 5659309 every owner-sharp eye / face frame of the diag set reads soft or very soft one-shot:
   0031 S 25, 0032 38, 0348 30, 0491 30, 1145 28, 1343 30 alone (13.5 in its burst), 2193 46 alone (36 in its burst). Only
   high-contrast hair (0518, fa_tile75 0.39) and 1969 reach Sharp. The model regresses a single frame to the population mean.
3. **At HEAD 0491 reads Sharp for the wrong reason.** merged26 takes S from RAW Edge Width: u_abs = log2 max(0.9, airy,
   ew_s 2^-min(se, 0.5)). 0491's ew_s is pinned at the 0.40 px floor (no sharpness proof, KB 5bf), and a Gaussian sd of
   0.40 is compared with a 0.9 px disc diameter: S 100. Any frame with ew_s 2^-se below about 1.3 px sd (a 5 px disc) is
   Sharp. The owner's "kinda soft" 0522 reads 100; the owner-soft Case 3 frame **R52_0805 reads 98.6 Sharp at k 1** and
   passes at HEAD only because the Gemini Box Shrink law leaves it with no edge tile (then the stage-B prior gives S 18).
   **Reverting Box Shrink to k 1 (my Wiener review) at merged26 fails Case 3**: the revert must ship with the level fix.
4. **What would see the lashes:** a reading of the thinnest features, not a box-pooled one. The lashes are 1-2 px dark lines
   at a per-pixel peak / noise of about 1; integrated along their length they are detected and read sigma 0.9-1.1 px; the
   unclipped catchlights read 0.5-0.7 px (the system limit). A thin-line width (q10 over detected lines) puts 0491 at 1.04
   px, among the thinnest owner-sharp eye frames, the owner-soft 0805 at 2.39, and orders all six owner in-burst checks right.
   It is a candidate input for the Joint Level re-tune, not a fix by itself (section 6).

## 2. Target (Q1)

- Scored ROI = the camera's single AF box (Flexible Zone AF 1, eye detection on): JPEG px (4444, 2412)-(4728, 2696),
  284 x 284 (sensor 4716-5000 x 2588-2872). The owner's debug package (cut at c58c40c, merged17) has target kind `box`,
  `cam_box` identical, subject source `af_box`: the same ROI.
- Camera eye area (maker note AFTrackingArea) 4551, 2504, 135 x 135: inside the box, 22.6 % of its area. The lashes (the
  diagonal dark lines across the upper-lid band, plus the curled lashes at the outer corner) cover about 4 % of the box
  (estimated from the line map, agent estimate). The rest: smooth cheek / temple skin (lower half and left; no Box Edges
  tile qualifies there), lid crease, iris rim, sclera with a column of unclipped catchlights (max 8127 DN, white 16383).
- Images looked at: `pkg/images/target_crop_display.png` (the owner's crop), `replay-head-k1/images/tile-heat.png`,
  `edge-map.png`, `noise-residual.png`, `dark-strip.png`, `maps/zoom-0491-lash.png` (JPEG vs full-res RAW green vs 3 x 3
  mean, 5x), `maps/R52_0491.png` (24-plane-px block G1 x G2 fine/mid ratio), `maps/lines-R52_0491.png`,
  `lines-R52_0031.png`, `lines-R52_0805.png`, `eagle-wiener/sheet-R52_0491-sub.png`.

## 3. Stage replay (image-debug skill, rules ignored)

`tools/debug_replay.py` on the owner's package: at 5659309 every reading matches the package exactly (fusion p 0.29639,
level soft, rb_* exact; the package's c58c40c rows were made at k 1). At HEAD with the shipped law the box readings move (k
0.51: fa_tile75 0.219, 14 tiles) and S is 100; at HEAD k 1 the box readings match the package again and S is still 100.

| stage | verdict | evidence |
|---|---|---|
| 01 decode | pass | crxfast, 14 bit, black 2048, white 16383, crop 272 / 176 |
| 02 dark strip / noise | pass, note | strip flat noise (a level step between the two strip column groups, no stripes); own line a 13.59 +- 0.32, **own_ok false: contam 0.968 < 0.97** (eye texture in the window); runtime used the folder pool a 13.19 (3 % off: negligible) |
| 03 noise | pass | sn_ref 3.35 (Ln 0.67), ceiling 13.11 |
| 04 box features | pass | box = camera box; 22 of 49 tiles (160 px) qualify, all on the eye, skin tiles rejected (c 12-252, n 0); q75 0.180 sits at the eye-centre tiles [4524,2452] 0.181 / [4484,2452] 0.185; best tiles 0.206 / 0.202 (iris, catchlights); the lash-band tiles 0.157-0.193, not above the rest; noise residual is noise with the lash, iris and catchlight structure in it |
| 05 Detail Contrast / Edge Width | suspect (not the cause) | fa_p 0.003 (outline width ob_q25 3.14 px of natural soft outlines, es_c50 on 4 tiles); weight 0 in stage B, 0 in stage A for one frame. x_E: 5659309 none (own_ok gate, step 02), HEAD 0.222 with ew_s pinned at 0.40 floor, ew_se 0.83 (heterogeneous box) |
| 08 Fusion Score | **first wrong** | 5659309: one-frame stage-B prior, S 29.7. HEAD: S 100 from ew_s floor vs D_PIX floor (unit mismatch) |
| 09 level | follows 08 | no cap at either commit |

## 4. Readings and the stage A / B split (Q2), camera AF box, folder pipeline (`af_field.py` on the diag folder)

0491 is a burst of one in the owner's viewer (burst 315, n 1) and in the diag folder: no burst centring, C = 0, the burst
medians are its own z. Logit of p_blur3 = 2.522 (log2 3 - u_hat).

| arm | fa_p | fa_tile75 (tiles) | es_n50 | x_E | ew_s / se / state | tdf / tdm | raw_cut | sn_ref | u_hat | u_abs | u_lim | S | level |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 5659309 | 0.003 | 0.180 (22) | 0.154 | none | none | 1.51 / 2.20 | 0.218 | 3.34 | 1.953 | 1.953 | 0.200 | 29.7 | soft |
| HEAD k 1 | 0.003 | 0.180 (22) | 0.154 | 0.222 | 0.40 / 0.83 / edge | 1.51 / 2.20 | 0.218 | 3.34 | 1.662 | -0.152 | -0.072 | 100 | sharp |
| HEAD shipped (k 0.51) | 0.007 | 0.219 (14) | 0.166 | 0.222 | 0.40 / 0.83 / edge | 1.51 / 2.20 | 0.218 | 3.34 | 1.377 | -0.152 | -0.072 | 100 | sharp |

5659309 split of u_hat (octaves) and of the logit: intercept 1.470 (logit +0.289), Ln +0.291 (-0.734), med z_fa_tile75
(-0.511) +0.178 (-0.448), med z_x_E (missing, median) +0.015 (-0.037), C 0 (Detail SNR, es_n50, fa_p: 0). Total logit -0.93,
p_blur3 0.28. Counterfactuals (from the formula): x_E read at 0.222 -> u 1.662, S 36; Sharp (u <= 0.634) needs fa_tile75
about 0.36 (z +3.2) with x_E at the median; owner-sharp eye frames at ISO 3200-6400 read 0.16-0.21.

Comparison frames (same table, full set in `table-*.json`; S in-burst / one-shot):

| frame (owner) | ISO | fa_tile75 | x_E | tdf / tdm | S 5659309 | S HEAD k 1 | S HEAD shipped | thin-line q10 (px) |
|---|---|---|---|---|---|---|---|---|
| 0491 sharp | 5000 | 0.180 | 0.22 | 1.51 / 2.20 | 29.7 / 29.7 | 100 | 100 | 1.04 |
| 0031 sharp | 6400 | 0.166 | -0.52 | 1.05 / 1.85 | 25.2 / 25.2 | 77.4 | 77.4 | 1.12 |
| 0032 sharp | 6400 | 0.212 | -0.01 | 0.85 / 1.72 | 37.7 / 37.7 | 100 | 100 | 1.39 |
| 0348 sharp | 3200 | 0.162 | -0.32 | 1.60 / 2.60 | 30.2 / 30.2 | 87.1 | 87.1 | 1.05 |
| 1145 sharp | 4000 | 0.190 | -0.81 | 0.93 / 2.12 | 28.2 / 28.2 | 61.3 | 61.3 | 1.13 |
| 1343 sharp | 4000 | 0.170 | -0.26 | 1.27 / 2.55 | 13.5 / 30.4 | 100 | 100 | 1.38 |
| 2193 sharp | 16000 | 0.255 | -0.32 | 1.15 / 2.31 | 36.1 / 46.5 | 100 | 100 | 1.37 |
| 0518 sharp (hair) | 6400 | 0.394 | 1.32 | 1.82 / 2.10 | 100 / 100 | 100 | 100 | 0.83 |
| 0522 "kinda soft" | 6400 | 0.190 | 0.13 | 1.25 / 1.99 | 38.5 / 35.2 | 100 | 100 | 1.38 |
| 0805 soft | 6400 | 0.151 | -0.42 | 0.33 / 1.55 | 0.6 / 24.4 | **98.6** | 18.0 | 2.39 |

Reading: 0491's box readings are typical of owner-sharp eye boxes; its Detail SNR is in the upper half. The 5659309 soft
verdicts of the whole column come from the same stage-B prior. HEAD's column is 100 almost everywhere, owner-soft included.

## 5. Why each reading is low (Q3)

- **Contrast scaling.** Box Edges steepness is |grad| / local range: contrast-free for a clean line, but the lashes have a
  per-pixel peak / noise of about 1 (depth about 10-15 % of the level by eye on the zoom, noise 11 % per px at m 1195 DN, a 13.1, b 1432), so they
  do not reach the top-10 % gradient pixels of a tile; Detail SNR is contrast- and area-scaled but has no one-frame weight.
- **Tile selection / q75 pooling.** 160 px tiles; the lash band is about 25 px wide, so at most about 15 % of a tile; the
  lash tiles (0.157-0.193) are not above the iris / lid tiles; the q75 over 22 eye tiles (0.180) dilutes a 4 % region.
- **C-RAW.** At ISO 5000 the L0 HL step is about 20 DN (KB 5w) against an HL noise sd of about 136 DN: step / sd 0.15, no
  measurable loss (derived from recorded steps, not re-measured on this frame).
- **Box Shrink.** k 1 keeps the lash lines (Wiener sheet); a line at c / sigma 1-2 keeps 20-30 % of its L0 energy, so the
  scored grey is softer on the lashes, but fa_p is <= 0.018 at every k including k 0: not the cause.
- **Green sampling.** The lashes are resolved in the full-res green (sigma 0.9-1.1 px with the R/B-site interpolation);
  a single green plane (sigma 0.5 plane px) undersamples them. The Detail SNR fine band reaches 0.25 cy/px: fine.
- **Burst centring.** None (a burst of one).
- **Noise model.** Ln 0.67 is the second-largest pull (+0.29 octave on u_hat, -0.73 logit), offset by +0.08 in u_lim; the
  pool slope instead of the own slope changes sn_ref by 1.5 %.
- **Small-block spectral max** (`maps/R52_0491.png`, G1 x G2 fine/mid ratio per 48 px block): the top blocks sit on the
  catchlights (point sources: flat spectrum), the lash blocks read low (lid shading carries mid-band energy). A max-block
  spectral reading reads glints, not lashes.

## 6. What would see the lashes, and a note for the re-tune (`notes/eagle/2026-10-24-protocol-audit.md`)

Line Width *(proposed)*, prototype `notes/eagle/proto/2026-10-24-line-width.py`: an oriented second-derivative line filter
(across sd sigma, along sd 3 px, 12 orientations, 11 scales 0.45-3 px), gamma 3/4 scale selection (sigma_sel = line sd,
derived), z against the frame's noise line, line pixels = local maxima with z >= 5; reading = q10 of sigma_sel and the count.
- Synthetic (checked, ISO 5000 noise line, lines of fixed area): noiseless sd 0.5 / 1.2 read 0.53 / 1.24 (expected 0.58 /
  1.23); at peak / noise 3.65 q25 0.45 / 0.89 / 1.19 for sd 0.5 / 0.8 / 1.2; noise only: 0 line pixels; at peak / noise
  <= 1.8 few or no lines (a blurred faint line is not detected: the count carries that).
- Diag frames (agent measurement; owner verdicts as checks): q10 0491 1.04, 0031 1.12, 0348 1.05, 1145 1.13, 0032 1.39,
  1343 1.38, 2193 1.37; owner-soft 0805 2.39; in-burst owner orders all right: 0609 0.96 < 0608 1.16, 1262 1.14 < 1261 1.48,
  1969 0.85 < 1966 0.98, 0518 0.83 < 0517 1.03 < 0522 1.38, 0801 1.19 < 0805 2.39, 1343 1.38 < 1342 1.75 / 1344 1.73.
  Absolute values sit near 1 px sd in focus (feature width, interpolation): the level needs calibration, not a raw cut.

For the re-tune job:
1. The first wrong stage is the absolute level, in both versions: the one-frame stage-B prior regresses to the mean (all
   owner-sharp eye frames soft at 5659309), and merged26's ew_s path compares an sd with a disc diameter and credits se
   (all frames sharp, Case 3 included at k 1). Neither may carry S. Use the Joint Level one-shot fit (5bf), with the units
   fixed (sd x 4 = disc for a uniform disc, or fit in sd units throughout).
2. Box Shrink k 1 and the level fix must ship together (Case 3 flips at merged26 + k 1).
3. Add thin-feature readings as Joint Level candidates: Line Width q10 + count (and point-source width from unclipped
   catchlights). Test: cross-stack in-focus floor spread on the u_geo stacks (beat fa_tile75 0.64 octave), hard AUC D < 2 vs
   D 3-8 px (beat 0.866 with a CI), N grades (sharp vs rest), pairs per set and ISO band (validate.py, scene bootstrap,
   recomputed). Kill: no hard-AUC gain over the Joint Level without it (paired CI not above 0) or floor spread >= 0.64.
4. Predicted wins: lashes, whiskers, hair strands, feather barbs, catchlights on otherwise smooth boxes; predicted losses:
   smooth content with no lines (no reading: fall back), ISO >= 12800 (fewer detections; the max over scales favours small
   sigma at low z), motion parallel to a line (the line stays thin: keep the Smear Check), clipped glints (exclude).

## 7. Checked, derived, inferred

- Checked numerically: the replay matches the owner's package exactly at 5659309; every table value (worktree code on the
  RAWs); the u_hat split reproduces u_hat to 0.002; synthetic line-width recovery; catchlights unclipped.
- Derived: sigma_sel = s for gamma 3/4; the S = 100 condition at HEAD (s_eff <= 0.9 x 2^(0.434 + 0.12 Ln)); C-RAW step / sd
  (from KB 5w steps); the lash image width (0.1 mm lash, 85 mm, 3.69 m: 2.4 um, 0.55 px; lash diameter assumed).
- Inferred: the lash share of the box (about 4 %, by eye on the line map); lashes reading wider than the catchlights because
  real lashes are thicker or clumped (not measured).
- Not done: Line Width on the stacks / N / pairs (the re-tune job owns the fit); a fix of the own_ok gate (contam 0.968 vs
  0.97 removes x_E for textured boxes at 5659309; at HEAD line_ok + contam >= 0.85 reads it).
