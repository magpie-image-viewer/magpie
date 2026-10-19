# Edge / texture push-pull: a RAW tile class map and class-masked readings (eagle, 2026-10-20)

Brief (magpie, for the owner): "Establish a push-pull system between algos that measure texture vs edges using same/similar
techniques. I want an algo that, if presented with a crop that consists of a bird in front of the sky or a blurred bg, will be
able to segment the image correctly, and pick the required algo for each section." Example: R52_0501 (debug package), ISO
2500, a dark crow on bright smooth sky with out-of-focus branches crossing the 760 x 846 px AF box; merged14n says *likely*
(S 66).

Labels: pair picks are the owner's (**human**), scratch copies (H, C, P, R, V1 + V2). The low-ISO state's picks were not
read. u_geo and the R pair-fit u are **human-derived**. The class maps are **agent-made** and label free. The content words
in section 4 are **agent** descriptions.

## 1. Verdict

- **The segmenter works and is cheap.** A 32 px tile class map (flat, defocus, coarse, edge, texture, saturated) from G1 x G2
  products and the RAW Edge Width core separates sky, out-of-focus background, outlines and plumage on real AF boxes. On pure
  noise it gives 222-223 of 224 tiles flat at ISO 100-25600 (z sd 0.89-1.08). Numpy: 190 ms per 512 px window, 254 ms
  median per AF box.
- **The owner's premise does not hold on R52_0501.** The blurred branches do not drag RAW Edge Width down there. The whole box
  reads x_E -0.25 (1.18 px). The edge tiles alone read -0.16 (1.11 px), and the push-pull reads -0.24. The *likely* comes
  from the absolute stage: stage B and the limit at ISO 2500. The edge reading is not the cause. On the shipped weights, the
  x_E change moves S by about 2 points (derived from stage B: b_zx 0.263 per z, sd 0.555).
- **No class-masked reading beats merged14n on the judged crops** (2452 pairs, 131 bursts, held out by scene). Every arm is
  within -0.8..+0.6 points overall. The edge-only Box Edges arm (BXE) loses at ISO 1600-5000: -4.1 [-6.3, -1.9]. The x_E
  arms cannot show anything, because the refit gives x_E a stage-A weight of about 0 (z_x_E -0.01, Lx -0.03). x_E acts only
  through stage B.
- **On the camera AF box (the owner's case) the texture family helps, but not on V.** AF-box frames: 1242 fit pairs, 88
  bursts; H has no single AF box. Results against the m14n refit on the same AF boxes (73.0 %):
  - Detail SNR on the texture tiles (T): +1.7 [+0.1, +3.5] by burst, +1.7 [-0.2, +3.5] by scene. At ISO >= 6400 it gives
    +4.1 [+0.2, +8.5].
  - Push-pull plus Detail SNR on edge + texture tiles plus the masked cutoff (PP+F+cutF): +2.0 [+0.1, +4.4] by scene.
  - V (72 pairs, never fitted): -1.4 and -1.4, with CIs of +-6-9 points.

  This is a candidate, not a change. Section 6 gives the kill rule.
- **Recommendation:** keep merged14n.
  - Ship the class map as a display layer and as the target-content description: it explains the Empty Target and
    No-Edge cases tile by tile.
  - Re-test T and PP+F on AF boxes when V grows. Pre-register it now.
  - Do not mask the Box Edges (tile75, es_n50) by class: it is neutral (BXF) or harmful (BXE) on both target kinds.

## 2. The measurement problem

Target: a box or mask region of a Bayer window. Per green plane, in DN above black and G1-grid half px:
G1 = h * scene + n1, G2 = (h * scene)(x + d) + n2, with d = (0.5, -0.5) on RGGB. The noise is var = a m + b (a is the frame's
Frame Noise slope, b the Dark Strip read variance), and n1 and n2 are independent. We want h, the blur at the subject. The
scene is unknown and differs between parts of the box:

- sky: no shared signal;
- bokeh / defocused branches: shared signal only at low frequency, with h wide there (another depth);
- outline: a step, blur from the profile;
- plumage: a broadband texture with an unknown spectral exponent, which confounds blur with content (5ac).

Every rule below is a ratio to a noise SD of a G1 x G2 product (green-pair rule), so it reads the same at ISO 100 and 25600.

## 3. The class map (formulas; `notes/eagle/proto/2026-10-20-pp-lib.py`)

Per 16 x 16 plane-px tile t (32 sensor px, the RAW Edge Width jackknife block):

- **Energies.** E_k = sum_t grad_k G1 . grad_k G2 at k = f, m, c (Gaussian derivative sigma 0.6 / 1.5 / 3.0 half px, G2
  sampled at the G1 positions, `rawedge.gradient`). The ramp-free energies used for detection are
  E'_k = E_k - N <grad_k G1> . <grad_k G2>. A sky gradient or vignetting has the same gradient at every scale; it lifts every
  E_k by N |g|^2 and carries no blur information.
- **Noise SD.** SD_k = sqrt(var1 var2 V_k), with var_i = a m_i + b_i at the tile's own mean level. V_k is derived from the
  kernels: Cov(Q_i, Q_j) = Rx1 Rx2 + Ry1 Ry2 + Rxy1 Rxy2 + Ryx1 Ryx2 (separable kernel cross-correlations), and
  V = sum_l (16 - |ly|)(16 - |lx|) Cov(l). For 16 x 16 tiles V = 93.66 / 0.362 / 0.00444. Checked on pure noise: z sd
  0.89-1.08, mean within 0.15.
- **Detection.** z_k = E'_k / SD_k. A tile is detected when max_k z_k >= 3, or when it has any confirmed RAW Edge Width core
  px (per-plane z, direction agreement, FDR threshold; 0 core px on pure noise, 5c).
- **Orientation.** coh = |mean exp(2 i theta)| over the tile's core px (theta from grad G1 + grad G2). A tile is edgy when
  core >= 8 px and coh >= 0.6.
- **Blur evidence, pooled.**
  - Guided neighbourhood: E and SD^2 are summed over the tiles within 2 tiles that are detected, of the same kind (edgy or
    not) and of similar level (|ln m_u - ln m_t| <= 0.4). This gives up to 5 x the tile SNR without crossing a dark-bird /
    bright-sky boundary.
  - Fine-scale bound: y, p = `rawedge.solve`(E_pooled) (step table with the p guard). y_lo is the same with E_f + 2 SD_f:
    the sharpest blur the neighbourhood is compatible with.
  - Edge tiles also get a mid / coarse step bound. q = ((E_m + 2 SD_m) / (E_c - 2 SD_c))^2, and
    s_lo = 2 sqrt((sc^2 - q sm^2) / (q - 1)) sensor px (from E(sigma) = A (s^2 + sigma^2)^-1/2). A line or texture has a
    larger ratio at the same blur, so this bound never widens it.
- **Reference.** s_ref is the 25th percentile of 2^y over tiles with pooled z_f >= 5 (at least 3 such tiles).
  S_DEF = max(3.0 px, 2 s_ref).
- **Classes**, in this order:
  - OUTSIDE: outside the ROI mask (covered < 50 %).
  - SAT: > 50 % of the tile is in the saturation exclusion.
  - FLAT: not detected.
  - DEFOCUS: z_m >= 3 and (2^y_lo >= S_DEF, or edgy and s_lo >= S_DEF).
  - EDGE: edgy.
  - TEXTURE: z_f or z_m >= 3.
  - COARSE: otherwise (coarse only, unresolved: excluded, no vote).
- **Mask (Subject ROI).** Tiles under 50 % mask cover are OUTSIDE (`rawedge.TILE_COVER`). The mask cuts the zone before
  every family reading, as `rawedge.edge_mask(mask=)` and `emptytarget.measure(mask=)` do now. Inside a mask, DEFOCUS tiles
  belong to the target: see the push-pull rule.

Synthetic check (bird disc with s_focus plumage and outline, defocused leaves and branch at 7 px, sky; tile truth by content):

| ISO | s_true | whole x_E s | edge family | texture family | push-pull | class agreement E / T / F / D |
|---|---|---|---|---|---|---|
| 100 | 1.0 | 1.22 | 1.01 [0.06] | 0.81 [0.10] | 0.95 [0.05] | 0.74 / 1.00 / 0.68 / 0.89 |
| 1600 | 1.0 | 1.21 | 1.00 [0.05] | 0.82 [0.12] | 0.97 [0.05] | 0.82 / 1.00 / 0.74 / 0.57 |
| 6400 | 2.0 | 2.22 | 2.07 [0.03] | 2.03 [0.24] | 2.07 [0.03] | 1.00 / 0.67 / 0.74 / 0.29 |
| 12800 | 1.0 | 1.16 | 0.99 [0.05] | 1.44 [0.41] | 0.99 [0.05] | 1.00 / 0.66 / 0.74 / 0.27 |

Failure modes seen:

- **DEFOCUS recall falls at high ISO** (0.89 to 0.27). This is physics: proving a wide blur needs the fine-scale energy,
  whose SNR is lowest exactly on blurred content (5a). The mid / coarse bound alone confounds blur with structure size for
  non-edge tiles (a 3-12 px bar or feather looks blurred), so it is used only on edge tiles. Unproven bokeh falls into
  TEXTURE. The push-pull then carries the texture family's larger se: at ISO 12800 the texture family reads 1.44 px, the
  push-pull stays at 0.99 px.
- **The texture family reads 0.1-0.3 log2 sharper than the edge family** on the same content. Synthetic: -0.2..-0.3.
  Label-free on real frames, median y_T - y_E is -0.15 on crops and -0.10 on AF boxes (223 / 213 frames with both se <
  0.15). DELTA_T stays 0 in the tested arms. Set it to -0.12 before any further use.
- **Smooth dark plumage can read DEFOCUS** (spectral exponent near 4; on the R52_0501 crow flank). In box mode this is
  harmless: those tiles hold no fine detail, and DEFOCUS votes only when no in-focus family reads.

## 4. Overlays (real frames; scratch `magpie-data/eagle-pushpull/shots/`, not in git)

Left: RAW green at plane resolution. Right: tiles tinted flat blue, defocus orange, coarse grey, edge red, texture green,
saturated magenta. The readings are printed below each image. Content words are **agent** descriptions.

| file | frame | content | whole x_E (s) | edge x_Ee | x_PP (edge share) |
|---|---|---|---|---|---|
| `pp-raw-R52_0501.png` | R52_0501, ISO 2500, AF box | crow on sky, defocused branches | -0.25 (1.18 px) | -0.16 | -0.24 (0.55) |
| `pp-101EOSR5-R52_1430.png` | ISO 2000 | seed heads and stem on flat sky | -0.65 | -0.73 | -0.74 (0.34) |
| `pp-101EOSR5-R52_1325.png` | ISO 400 (park1) | woodpecker on bokeh | +1.32 (0.40 px, texture state) | +0.37 | +0.85 (0.26) |
| `pp-101EOSR5-R52_1536.png` | ISO 640 | plumage-filled 200 px box | -0.50 | -0.57 | -0.51 (0.58) |
| `pp-101EOSR5-R52_1920.png` | ISO 4000 (park1) | plumage-filled box | -0.26 | -0.41 | -0.25 (0.04) |
| `pp-101EOSR5-R52_1406.png` | ISO 1250 | soft branch across a small box | -0.98 | -1.46 | -1.36 (0.91) |
| `pp-101EOSR5-R52_0562.png` | ISO 200 | bud on sky, small box | +1.10 (0.40 px) | -0.69 | -0.29 (0.73) |
| `pp-park30sep-R52_0965.png` | ISO 12800 | hooded crow on grass, 2730 px box | -0.25 | -0.15 | -0.21 (0.38) |
| `pp-100EOSR5-R52_9753.png` | ISO 25600 | card stack, mostly flat | -2.18 | -2.21 | -2.18 (0.97) |

What the maps show:

- **R52_0501:** sky flat, outline and beak edge, the thick out-of-focus branch top right defocus, plumage texture or coarse.
  The crow's flank partly reads defocus (smooth plumage).
- **R52_1325:** the whole bokeh background reads defocus, the bird reads edge and texture.
- **R52_0965 (ISO 12800):** the black head and wing read flat; nothing shared is detectable there. The grey plumage and grass
  read texture or edge.
- **Whole-window x_E at the step-table floor.** On R52_1325 and R52_0562 the whole-window x_E sits at 0.40 px (state texture,
  or a 224 px box). The class-masked edge reading gives 0.55 / 1.79 px. The floor is a known artefact class of the
  whole-window reading on texture-dominated windows.

## 5. Push-pull (formulas) and the held-out test

Family readings:

- **Edge family:** RAW Edge Width (core re-chosen on the masked zone, band sums, step table, block jackknife) inside the EDGE
  tiles -> y_E, se_E, x_Ee. Also the library Box Edges (heatbox tile values -> q75; subject-mode es_n50) on EDGE tiles (BXE)
  or on EDGE + TEXTURE (BXF).
- **Texture family:** the three-scale solve on the summed TEXTURE tile energies, tile jackknife -> y_T, se_T. Also the Detail
  SNR (Empty Target band sums with the masked Tukey window) on TEXTURE tiles (tdfT, tdmT) or on EDGE + TEXTURE (tdfF, tdmF),
  and the Spectral Cutoff cut_i (the `include/sharp/rawcutoff.h` definition, masked window) on TEXTURE (cutT), EDGE + TEXTURE
  (cutF) and the whole window (cutW).
- **Defocus family:** the same solve on DEFOCUS tiles -> y_D, se_D.

Push-pull, on the RAW Edge Width scale (log2 sensor px):

- w_E = 1 / se_E^2 and w_T = 1 / se_T^2. A family with fewer than 4 tiles or an unsolvable sum gets 0.
- y_PP = (w_E y_E + w_T (y_T - DELTA_T)) / (w_E + w_T), se_PP = (w_E + w_T)^-1/2. The family with the smaller se takes over
  smoothly. Measured edge share w_E / (w_E + w_T): median 0.42 on crops (10-90 % 0.00-0.95), 0.57 on AF boxes.
- **"Not in focus here" vote:** if w_E + w_T = 0 or se_PP > 0.5, and the defocus family reads, then y_PP = y_D (state
  `defocus`; 94 of 1380 crop frames, 12 of 786 AF boxes).
- **Mask ROI:** DEFOCUS tiles join with weight w_D when w_D > w_E + w_T. The subject is defocused there; the push-pull then
  does not hide it.
- x_PP = -(posterior mean of y_PP under N(MU0, TAU0^2)), as x_E.

Protocol: the 5ar / 5ax harness (`2026-10-19-m14-eval.py`), unchanged.

- Terms T8+td, sqrt row weights, stage A and B refit, leaving one scene out on H, C, P, R. V1 + V2 are scored with the
  all-rows fit.
- The JPEG box below ISO 1600 (identical to merged14n's sn_ref < 1.70 on every pair).
- A class-masked reading replaces the shipped one only where the shipped one exists.
- Box Edges arms change RAW-Box frames only. The control BX0 runs the same library path on the whole box: tile75 parity with
  the scored es_q75 is 1.5e-8, and x_E parity is 5.7e-14.
- Agreement % by burst bootstrap; the headline differences also by scene bootstrap.

Judged crops (2452 pairs, 131 bursts), arm minus m14n, points [95 % CI, burst]:

| group (pairs) | m14n | E | PP | T | F | PP+F | +cutW | +cutF | BXF | BXE |
|---|---|---|---|---|---|---|---|---|---|---|
| fit sets (2380) | 80.3 | -0.0 | +0.0 | -0.0 | -0.8 | -0.5 | +0.6 [-0.3, +1.5] | -0.3 | +0.2 | -0.8 |
| H (1108) | 82.9 | -0.1 | +0.2 | +1.6 | -1.0 | -0.7 | +1.4 [+0.2, +2.8] | -0.5 | +0.3 | +0.0 |
| C (323) | 91.6 | -0.9 | -0.6 | -0.9 | +0.6 | -0.3 | -1.5 [-3.2, -0.3] | +0.3 | +0.0 | -1.2 |
| P (47) | 95.7 | +0.0 | +2.1 | -4.3 | -4.3 | -4.3 | -2.1 | +0.0 | +0.0 | +4.3 |
| R (902) | 72.2 | +0.3 | -0.1 | -1.6 | -1.0 | -0.2 | +0.4 | -0.2 | +0.2 | -2.0 |
| V (72, never fitted) | 70.8 | +0.0 | +0.0 | -2.8 | +0.0 | +0.0 | -2.8 | +1.4 | -1.4 | -1.4 |
| ISO < 1600 (262) | 87.4 | -0.4 | -0.4 | -0.4 | +0.8 | +1.1 | +0.8 | +0.0 | +0.0 | -1.1 |
| ISO 1600-5000 (561) | 81.3 | +0.4 | -0.4 | -1.6 | -2.1 [-3.7, -0.6] | -1.6 [-3.0, -0.2] | +0.7 | -0.2 | -1.1 | -4.1 [-6.3, -1.9] |
| ISO >= 6400 (1557) | 78.7 | -0.1 | +0.2 | +0.6 | -0.6 | -0.4 | +0.5 | -0.3 | +0.7 | +0.4 |

Scene bootstrap, fit sets: every arm's CI includes 0 (E -0.0 [-0.4, +0.3], PP +0.0 [-0.6, +0.6], T -0.0 [-2.8, +2.0], BXE
-0.8 [-2.0, +0.1]). Cross-stack against u_geo (26 stacks, 633 frames; m14n 80.6): PP -0.2 [-0.7, +0.1], +cutT +0.9 [+0.1,
+2.0], +cutF +0.8 [+0.0, +1.9], F -3.6 [-8.2, +0.9], PP+F -3.4 [-8.0, +1.2], BXE +0.5 [-0.4, +1.5].

Camera AF box (`2026-10-20-pp-score-af.py`; 786 of 1380 frames have a single AF box; 1242 fit pairs, 88 bursts; H none):

| group (pairs) | m14n | E | PP | T | F | PP+F | PP+F+cutF | +cutW | BXF | BXE |
|---|---|---|---|---|---|---|---|---|---|---|
| fit sets (1242), burst | 73.0 | +0.4 | +0.8 | +1.7 [+0.1, +3.5] | +0.3 | +1.9 [-0.2, +4.1] | see scene | +0.2 | -0.2 | -2.2 |
| fit sets, scene (57) | | +0.4 [-1.0, +2.0] | +0.8 [-0.4, +2.3] | +1.7 [-0.2, +3.5] | +0.3 | +1.9 [-0.1, +4.2] | +2.0 [+0.1, +4.4] | +0.2 | -0.2 [-2.1, +1.8] | -2.2 [-4.4, +0.3] |
| C (317) | 89.6 | -0.3 | -0.3 | +2.8 [+0.0, +6.5] | +0.9 | +0.6 | | +0.9 | | |
| R (889) | 66.8 | +0.7 | +1.1 | +1.5 | +0.1 | +2.4 [-0.2, +5.3] | | +0.0 | | |
| P (36) | 80.6 | +0.0 | +2.8 | -2.8 | +0.0 | +0.0 | | +0.0 | | |
| V (72) | 68.1 | +1.4 | +1.4 | -1.4 [-7.7, +4.3] | -1.4 | -2.8 [-12.3, +5.4] | -1.4 | +2.8 | -1.4 | +1.4 |
| ISO < 1600 (256) | 83.6 | -0.4 | +0.0 | -0.8 | -0.4 | +0.4 | | -0.4 | | |
| ISO 1600-5000 (545) | 75.8 | +1.3 | +2.2 [+0.0, +4.6] | +0.9 | +0.0 | +2.2 | | -0.2 | | |
| ISO >= 6400 (441) | 63.5 | -0.2 | -0.5 | +4.1 [+0.2, +8.5] | +1.1 | +2.3 | | +1.1 | | |

The AF box costs merged14n agreement against the judged crop (C 89.6 vs 91.6, R 66.8 vs 72.2, V 68.1 vs 70.8; the pair
counts differ slightly). That loss is where class masking has room, and the texture family takes back part of it at ISO >=
6400. Full tables: scratch `eval-crops.md`, `eval-afbox.md`.

Why so little:

- In-burst pairs see only what changes inside a burst. The background is equally out of focus in every frame of a burst, so
  masking it out removes a near-constant. It does not reorder frames.
- The class mask moves x_E by more than 0.3 log2 on 33 % of frames. But the in-burst sd of the readings stays the same
  (x_E 0.51, x_Ee 0.46, x_PP 0.56), and x_E has no stage-A weight.
- Detail SNR is a per-area SNR: masking cuts the area and so the SNR, and that costs at ISO 1600-5000 on crops.

## 6. What to ship, and the kill rule

- **Ship as a layer (display only, no score change):** the class map in the Library View. It replaces the owner's reading of
  "RAW noise vs RAW Edge Width" heat maps with one map that names each tile. It needs the C++ export of section 7.
- **Pre-registered candidate (merged15-AF):** on the camera AF box only, T (Detail SNR on TEXTURE tiles), with DELTA_T -0.12
  for PP. Test it on the grown V.
  - Kill if the T arm minus merged14n on AF boxes has a scene-bootstrap 95 % CI entirely below 0 in any set or ISO band.
  - Kill if the overall gain is below +1.0 point.
  - Kill if V (AF box) is below -3 points.
  - Judged crops keep merged14n.
- **Killed here:** Box Edges on EDGE tiles (BXE: crops ISO 1600-5000 -4.1 [-6.3, -1.9]; AF -2.2), and F on crops (ISO
  1600-5000 -2.1 [-3.7, -0.6]).
- **Predicted wins and losses (not yet measured by labels):**
  - Wins: a thin twig on flat sky (texture or edge tiles alone carry the reading); bokeh-heavy AF boxes (R52_1325-like:
    whole-window x_E at the table floor).
  - Losses: backfocus with a sharp background inside the box. Masking DEFOCUS out keeps the sharp background twigs, so the
    frame reads sharper. The same holds for the sharpest-region rule (5d), and only a subject mask avoids it.

## 7. C++ spec for sparrow (sharplib)

One export, one pass over the window, reusing the RAW Edge Width kernels:

```c
/* include/sharp/classmap.h, SHARP_CLASSMAP_VERSION 1 */
enum { SHARP_TC_OUTSIDE, SHARP_TC_FLAT, SHARP_TC_DEFOCUS, SHARP_TC_COARSE, SHARP_TC_EDGE, SHARP_TC_TEXTURE, SHARP_TC_SAT };
typedef struct sharp_classmap_tile {
    int32_t i0, j0, h, w;        /* plane-px rectangle of the tile in the window (16 x 16, cut at the border) */
    int32_t cls, core;           /* SHARP_TC_*, confirmed RAW Edge Width core px */
    float coh, m;                /* core orientation coherence, mean level (DN above black) */
    double E[3], Er[3], SD[3];   /* cross-gradient energies (full, ramp-free) and noise SD at sigma 0.6 / 1.5 / 3.0 half px */
    double y, y_lo, s_lo_step;   /* pooled log2 blur, its sharp bound, the edge step bound (sensor px) */
} sharp_classmap_tile;
typedef struct sharp_classmap_family { int32_t state, n; double y, se, p, x; } sharp_classmap_family;
typedef struct sharp_classmap_result {
    int version, ny, nx, counts[7];
    double s_ref, s_def;
    sharp_classmap_family edge, texture, defocus, pushpull;  /* pushpull.state: 0 none, 1 focus, 2 defocus, 3 roi-defocus */
    double alpha_E, delta_t;                                   /* edge share; the texture offset applied */
    double tdm_T, tdf_T, tdm_F, tdf_F, cut_T, cut_F, cut_W;  /* Detail SNR and Spectral Cutoff on the class masks */
    double total_ms, reserved[8];
} sharp_classmap_result;
SHARP_API ic_status sharp_raw_classmap(const ic_image *win, int32_t cfa, const double black[4], double white, double a,
                                       const double obv[4], double b_g, double delta_t, const uint8_t *roi, ptrdiff_t stride_roi,
                                       sharp_classmap_tile *tiles, int32_t cap, sharp_classmap_result *out);
```

The pass:

1. Planes and saturation exclusion as `rawedge`. Detection-scale gradients and the edge mask as
   `sharp_raw_mosaic_edge_width`.
2. Three-scale gradients of G1 and G2 once. Tile sums of the products and of the gradients (for E').
3. Noise V_k once per tile shape (closed form above). Pooled sums over the guided 5 x 5 neighbourhood. The solves with the
   `rawedge` step table.
4. Classes in the order of section 3.
5. The edge family: `edge_mask` on the EDGE-tile mask, then band sums, solve and jackknife. The texture and defocus families:
   tile jackknife.
6. Two masked FFT pairs (TEXTURE; EDGE + TEXTURE) feed both the Detail SNR band sums (`emptytarget.measure` with mask) and
   the 40-bin cutoff (`sharp_raw_cutoff` with mask). One unmasked pair gives cut_W.

Constants: Z_DET 3, Z_REF 5, S_ABS 3.0 px, K_REL 2, N_EDGE 8, R_EDGE 0.6, R_POOL 2, M_GUIDE 0.4, MIN_TILES 4, SE_MAX 0.5.

Test vectors: `notes/eagle/proto/2026-10-20-pp-vectors.py OUTDIR` writes four cases. Each is a little-endian u16 mosaic of
384 x 384 px plus JSON of every expected output:

| case | counts | push-pull y |
|---|---|---|
| noise100 | 120 flat | none |
| noise25600 | 120 flat | none |
| bird100_s1 | flat 13, defocus 41, coarse 4, edge 40, texture 22 | 0.117 [se 0.067] (1.08 px, truth 1.0) |
| bird6400_s2 | flat 17, defocus 5, coarse 9, edge 52, texture 37 | 1.151 [0.058] (2.22 px, truth 2.0) |

null_V for 16 x 16 tiles is 93.659 / 0.36224 / 0.0044419.

Tolerance: classes identical; doubles to 1e-9 relative, with sums in numpy's order as in the RAW Edge Width port. The
vectors were generated in `magpie-data/eagle-pushpull/vectors/`.

Cost: numpy 190 ms per 512 px window, 254 ms median (p90 1.1 s) per AF box. A C++ guess is 10-20 ms per 512 px window
(**guess**, not measured; the six gradient filters dominate and three of them are already in RAW Edge Width).

## 8. Derived, checked, cited, guessed

- **Derived and checked numerically:**
  - null_V (z sd 0.89-1.08 on pure noise, three ISOs);
  - the step bound (synthetic defocus recall 0.11-0.38 at ISO 6400-12800, up from 0.02-0.20 without it);
  - the ramp removal (R52_0501's right-hand sky moved from texture to flat; synthetic unchanged);
  - the push-pull on synthetic frames (table, section 3);
  - parity of the whole-window x_E (5.7e-14) and of the heatbox tile75 (1.5e-8).
- **Derived only:** the mid / coarse confound for non-edge tiles (structure size vs blur); the S effect of x_Ee on R52_0501.
- **Guessed:** the C++ time; DELTA_T -0.12 as the default (label-free median, not tested in an arm).
- **Multiple comparisons:** 15 arms by 2 target kinds on one pair set. The AF-box T gain (+1.7, burst CI lower bound +0.1)
  is at the level one such arm reaches by chance. Hence the pre-registration.

## 9. Files

Prototypes (`notes/eagle/proto/`):

| file | what it does |
|---|---|
| `2026-10-20-pp-lib.py` | class map, families, push-pull, synthetic self-test |
| `2026-10-20-pp-score.py` | pass 1 on the judged crops: the 5ar cache plus the window, grey and box per frame |
| `2026-10-20-pp-score-af.py` | pass 1 on the camera AF box |
| `2026-10-20-pp-readings.py` | pass 2: class-masked readings, Box Edges on class sets, parity |
| `2026-10-20-pp-eval.py` | pass 3: held-out arms |
| `2026-10-20-pp-compose.py` | label-free shares and shifts |
| `2026-10-20-pp-overlay.py` | the overlays |
| `2026-10-20-pp-vectors.py` | C++ test vectors |

Rerun (local roots of `testsets/_copies/ROOTS.md`, `taskset -c 4-11`, scratch `<magpie-data>/eagle-pushpull`):

1. Copy the picks as in 5ax.
2. Run `pp-score.py` and `pp-score-af.py` per set, then merge.
3. Run `pp-readings.py` on both, with the agent env (sharplib).
4. Run `pp-eval.py` on both with `M14_SCRATCH` set.
5. Run `pp-overlay.py`.
