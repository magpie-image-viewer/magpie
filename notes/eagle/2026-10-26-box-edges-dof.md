# Box Edges: tile quantile, two-pass, depth of field (eagle, 2026-10-26)

Owner, 2026-10-26: "Box edges, do we take the average of all of the boxes or can we switch to selecting 75-90% of the sharpest
frames? Could we tie this into DOF?" ("boxes" / "frames" here mean the tiles inside the box.)

Prototype: `notes/eagle/proto/2026-10-26-box-edges-dof.py`. Scripts and outputs: `<magpie-data>/eagle-box-dof/` (`a_dof_table.py`,
`b_collect.py`, `c_tiles.py`, `d_eval.py`, `e_diag.py`, `eval.md`, `tiles_*.json`; the 2.4 GB of greys were deleted, `run_collect.sh`
rebuilds them).

Labels: the eye boxes (26 graded), the owner's in-focus card peaks and controls (12 + 4), N, the H/C/P pairs and the diag cases are
**human**. The u_geo stacks are **human-derived** (geometry fitted to focus steps and owner picks). The card-stack Burst Octaves peaks
are an **agent** reference that the owner endorsed. Eye boxes, card peaks and diag were used for acceptance only. The one constant
fitted here, the cluster's sigma_in, comes from u_geo in-focus crops.

## 1. Answer

1. **It is not an average.** Box Edges is already a sharp-side statistic: the 75th percentile, over every qualifying 160 px tile of 16
   overlapping grids, of each tile's median steepness over its steepest 10 % edge px. A higher quantile (q90, the best tile) cannot
   fix the f/2.8 eye shortfall. On the eye boxes the tiles overlap almost completely: a 206 px box has 4-41 qualifying 160 px tiles
   that all cover the same pixels, so q75, q90 and max differ by 0.02-0.07 log2. The shortfall is 0.13-0.55 log2. Measured: owner-sharp
   eyes in the in-focus range are 4/15 at q75, 4/15 at q90, 4/15 at max, 4/15 two-pass, 5/15 for the best variant (cluster).
2. **Depth of field does not explain the eye shortfall.** At the Sharp-level circle of confusion, the depth of field of every
   owner-sharp eye box is 0.65-2.84 times the box's lateral extent at the subject (median 1.46). The boxes span 40-62 mm of face at
   4-13 m. A 40-60 mm patch around an eye has about 10-25 mm of depth, so the whole box is in focus. A DOF-aware quantile therefore
   moves the eyes **down** (toward q50), and measured it does: 2-3/15.
3. **DOF matters where the eyes are not.** On the stack card (280 mm f/4 at 1.1-2.7 m, 940 px box) the depth of field is 0.04 of the
   box width. There a DOF quantile becomes the best tile, and it raises soft frames: card frames 4 or more after the peak in the
   in-focus range go from 1/633 (q75) to 10/633 (DOF, rho 1) and 16/633 (max). The kill criterion fires for every DOF variant, for max,
   and mildly for q90 (4/633; 11 vs 6 against the stack floor).
4. **Recommendation.** Keep q75. Do not tie the quantile to DOF: the file carries no depth extent, and where DOF is small the variant
   fails the kill rule. If sharplib is touched anyway, the **two-pass (120 + 240 px)** is the only variant with a measured gain:
   - card AUC peak v soft 0.940 vs 0.903; at ISO >= 12800 0.900 vs 0.833;
   - Box Edges alone on the pairs +1.0 point [+0.4, +1.4], mostly from coverage (746 vs 711 pairs read on both frames);
   - u_geo AUC 0.936 vs 0.946, inside the CI;
   - eyes unchanged at 4/15;
   - soft card frames in the in-focus range 3/633 vs 1/633.
   It is a coverage and stability change, not a fix for the eyes. The eye floor stays the open question of
   `2026-10-25-content-correction.md` (content, wide-open lens, owner tolerance). Only the f/2.8 through-focus stack (section 6) can
   split those.

## 2. What Box Edges does today (path:line)

- Kernel, `../sharplib/src/kernels_impl.inl`:
  - 888-1011: the per-px gate and value. A px is a candidate when its half-grid structure-tensor coherence HA >= 0.7 and its local range
    RG >= 40 grey. RG is the max - min over 11 x 11 half px, about 22 sensor px. The px value is v = |grad Y| / RG (line 963).
  - 921: cell CS = tile / 4 = 40 px.
  - 1268-1276: `spans`. A partial tile is kept when it is longer than half a tile (80 px) or spans the whole box axis.
  - 1281-1296: n_off = 4. The x and y offsets are independent, so there are 16 grids at offsets 0 / 40 / 80 / 120 px.
  - 1426-1453: per tile, at least 400 candidates (`min_cand`); `top_values` (1056-1076) keeps the top 10 % by |grad Y|; at least 40 of
    those (`min_edge_px`); the tile value is their median.
  - 1460-1475: `es_q75` = the 75th percentile (`quantile_sorted`, linear) over **all qualifying tiles of all 16 grids**. `rb_tiles` is
    their count.
- Constants: `../sharplib/src/internal.h:92-97` (tile 160, n_off 4, coh 0.7, floor 40, min_cand 400, min_edge_px 40).
- Use in the runtime:
  - `field/cppmodel.py:241-243` (`scoring_box`): `rb_es_q75` goes through `diffraction.tile75`.
  - `field/diffraction.py:216-221`, 100-133: the Airy sigma is taken out of the Gaussian width that the steepness implies, with a floor
    of 0.578 px. The Airy sigma comes from N_eff = N (1 + m), with m from `optics.magnification` (thin lens, `fd_mm`).
  - `field/rawgate.py:752-787` (`merged_inputs`) gives `fa_tile75`. Below `sn_ref` 1.70 it is the JPEG box's `lib_es_q75` instead.
  - The Fusion Score's Stage A reads it as `z_fa_tile75` (`field/merged.py:260`, 311).
  - `field/levelv3.py` (off by default) reads it as `be = -log2 fa_tile75`.
- How it depends on box size and tile count:
  - A box under 240 px a side has 1-2 distinct tile positions per axis, but the 16 offsets still produce up to 16 tiles, nearly all over
    the same pixels. q75 is then effectively the box's single-tile value, so the quantile choice is moot.
  - A box under about 80 px in an axis gets a tile only when one tile spans that whole axis.
  - Measured, 5bm: fa_tile75 has a slope of about 0 per doubling of the box side on co-focal sub-windows.
- Doc drift found:
  - `../sharplib/include/sharp/heatbox.h:20-25` and the kernel comment at `kernels_impl.inl:919-920` say the legacy `es_q75` uses grid
    offset 0 only. The code at 1426-1453 loops over all 16 grids, and the numpy replay that matches the library to 0.000 log2 uses all 16.
  - The heat-box doc is stale; the edge heat map draws the offset-0 grid only.

## 3. Depth of field: what the file gives and what it does not

Derivation (thin lens; derived, the T3 numbers checked in the prototype):

- Magnification: m = f / (s - f).
- The box of B px covers W_obj = B p / m at the subject (p = pitch).
- Total depth of field for a defocus disc of kappa px: DOF = 2 N kappa p (1 + m) / m^2, valid while DOF << s.
- So **R = DOF / W_obj = 2 N kappa (1 + m) / (m B)**. The pitch cancels.
- kappa is the defocus disc that keeps the frame inside the Sharp band: hypot(L, kappa) = L 2^0.434, so kappa = 0.909 L, with
  L = hypot(D_PIX, airy) the system limit (0.82-1.1 px here).
- For a subject whose depth across the box is rho W_obj, the in-focus share is phi = min(1, R / rho). The quantile that takes the median
  of the in-focus tiles is q = 1 - phi / 2: q50 when the whole box is in focus, today's q75 at phi = 0.5, q90 at phi = 0.2.

Inputs on the R5 Mark II CR3:

- **N**: EXIF FNumber, which includes the extender.
- **f**: EXIF FocalLength.
- **pitch**: the FocalPlaneX/YResolution tags (4.40 um). The runtime gets it from `sensor_diag` (`field/optics.py`).
- **Focus distance**:
  - Canon maker-note tag 0x4058, word 1, float32, read into `fd_mm` by `field/meta.py`. It moves in 1-20 mm steps at 6-50 m and is
    steady through a sweep. Its tag jitter is up to about 1 step, and it lags by about 2.5 stills at 30 fps (KB 5an).
  - FocusDistanceUpper/Lower (CanonShotInfo 19/20) are about 20 % bins and useless here.
  - Absolute accuracy is unknown. `optics.py` takes s as the object distance (the tag is measured from the focal plane, an offset of
    about f). At 4-13 m with 70-200 mm the offset is 1-5 % of s and changes R by about the same.
  - Focus breathing of internal-focus telephotos changes the real f at close range. It is not modelled and has not been checked against
    a lens chart (inferred to be small at these distances, larger on the card at 1.1 m).
- **rho, the depth extent of the box content: not in the file.** The CR3 main image is the sum of the two dual-pixel photodiodes
  (KB 7: no DPAF trace in the summed RAW). Only DPRAW keeps the halves, and on the R5 Mark II DPRAW allows no bursts (owner, firmware
  1.3.x unconfirmed). A depth extent would need either a subject prior (eye about 0.3-0.5, bird body about 1: a table by subject class,
  against the universality rule) or depth from defocus inside the box. Depth from defocus is circular: it uses the same blur that is
  being rated.

Measured R (`a_dof_table.py`, round-2 rows, the file's tags; median [q10, q90]):

| set | n | R | share R < 0.5 |
|---|---|---|---|
| eye boxes (stage, 70-200 f/2.8-5, 4-15 m, 128-312 px) | 29 | 1.58 [0.81, 5.17] | 0.00 |
| diag | 50 | 1.51 [0.68, 3.75] | 0.08 |
| stack card (280 mm f/4, 1.1-2.7 m, 940 px) | 871 | 0.04 [0.04, 0.09] | 1.00 |
| N (500-1000 mm f/7.1-14, 820 px) | 134 | 0.86 [0.57, 5.00] | 0.08 |
| pair crops H/C/P (480 px) | 1214 | 0.72 [0.14, 4.33] | 0.44 |

Owner-sharp eye boxes have R 0.65-2.84, so their depth of field is at least 30 mm. Interpretation: DOF can limit the in-focus share
only on close, magnified set-ups such as the card, and on wide-open portraits closer than about 3 m. An 85 mm f/1.4 at 2 m with a 400 px
box gives R 0.14 (prototype T3). None of the 26 graded eyes is in that regime.

## 4. Approaches considered

| approach | idea | predicted failure | measured |
|---|---|---|---|
| A. Fixed higher quantile (q90 / max) | more weight on the sharpest tiles | moot on small boxes (overlapping tiles); on big boxes with depth it reads "some part is sharp" and lifts after-peak frames; best-tile bias grows with tile count and noise (T2: max +0.10..+0.12 log2 over q75 at 480-940 px, a box-size-dependent offset) | eyes 4/15 (q90, max); card soft in the range 4 and 16 of 633 (vs 1); N AUC 0.846 / 0.715 vs 0.823 |
| B. Two-pass 120 + 240 px (owner's) | two grid scales, median of their q75 | small coverage gain; no change to the eye content floor | card AUC 0.940 vs 0.903; pairs +1.0 [+0.4, +1.4]; eyes 4/15; card soft 3/633 |
| C. DOF quantile, q = 1 - min(1, R/rho)/2 | follow the expected in-focus share | rho unknown; R >= 1 on eyes means q50 (worse); R << 1 on the card means max (lifts soft) | eyes 2-3/15; card soft 7-10/633; card AUC 0.82-0.84; pairs -1.2..-1.9 points |
| D. Sharpest in-focus cluster (64 px tiles, grow from the 3 best while consistent within 2 sqrt(sigma_in^2 + se^2), sigma_in 0.286 log2 from u_geo) | let the tile distribution find the in-focus mode, no geometry | 64 px tiles are noisy and few on small boxes (1-9 on eyes); min-3 start biases upward | eyes 5/15; card soft 2/633; card AUC 0.877 (ISO <= 1600 0.913 vs 1.000); eye AUC sharp v slight 0.812 vs 0.782; N 0.876 |

Every variant keeps the u_geo sharp v soft AUC within 0.936-0.955 (CI [0.85, 0.99]). u_geo is f/5.6 at 400 mm with R about 1.6, so the
in-focus share is 1 and the statistic hardly matters there.

## 5. Results (`eval.md`; Box Edges alone on the RAW Box grey, numpy replay = library q75 to 0.000 log2 median on 1459 targets with both readings)

Floors are the 10th percentile of each variant's own in-focus reference. "peak" uses the 12 owner in-focus card peaks (sparrow's
definition; today's 4/15 is reproduced exactly).

| variant | eyes owner-sharp in range /15 | slight /11 | card controls /4 | card soft >= 4 after /633 (peak floor / stack floor) | u_geo soft /290 | u_geo AUC | card AUC | eye AUC | N AUC | pairs alone (1478) vs today |
|---|---|---|---|---|---|---|---|---|---|---|
| q75_160 (today) | 4 | 2 | 0 | 1 / 6 | 9 | 0.946 | 0.903 | 0.782 | 0.823 | 0.737 |
| q90_160 | 4 | 2 | 0 | 4 / 11 | 9 | 0.949 | 0.900 | 0.794 | 0.846 | +0.07 [-0.8, +0.8] |
| max_160 | 4 | 1 | 0 | 16 / 18 | 12 | 0.947 | 0.889 | 0.758 | 0.715 | -0.8 [-2.8, +0.6] |
| two-pass 120 + 240 | 4 | 2 | 0 | 3 / 9 | 12 | 0.936 | **0.940** | 0.800 | 0.826 | **+1.0 [+0.4, +1.4]** |
| q75_64 | 3 | 2 | 0 | 1 / 3 | 6 | 0.954 | 0.877 | 0.776 | 0.874 | -0.3 [-1.7, +1.3] |
| DOF_160 rho 1 | 3 | 1 | 0 | 10 / 16 | 13 | 0.939 | 0.843 | 0.776 | 0.824 | -1.2 [-5.2, +0.9] |
| DOF_64 rho 1 | 2 | 2 | 0 | 7 / 10 | 10 | 0.947 | 0.821 | 0.806 | 0.874 | -1.9 [-5.8, +0.4] |
| cluster_64 | 5 | 2 | 0 | 2 / 4 | 5 | 0.953 | 0.877 | 0.812 | 0.876 | -0.1 [-1.2, +1.2] |

Notes on the table:

- Pair numbers are Box Edges **alone**: a frame with no reading loses, and equal readings count 0.5. This is not the Fusion Order
  Stability table. A runtime change must take the Fusion Score through `validate.py` at the commit.
- The eye shortfall per frame (section E of `eval.md`), owner-sharp eyes, distance below the peak floor:
  - q75: -0.13..-0.55 log2 on 11 of 15;
  - q90: -0.14..-0.60;
  - cluster: -0.01..-0.35.
- Card separation by distance from the peak (section C): q75 drops -0.65 log2 at 4 frames after the peak, q90 -0.65, max -0.59,
  two-pass -0.63, cluster -0.60. On the real card the high-quantile loss is smaller than in synthetic T1, because most card boxes hold
  a fronto-parallel target. The kill-rule failures of max and DOF come from a few depth scenes.
- Diag order cases, Box Edges alone (acceptance only):
  - Case 4 (1262 > 1261) and Case 6 (1969 > 1966) pass under every variant.
  - Case 2 (0609 > 0608) is a tie within 0.07 log2 under every variant (q75 -0.04, q50 +0.01, cluster +0.04). Box Edges cannot
    arbitrate it, and the case asks the frequency reading to do so.

Synthetic checks (prototype, numerically checked):

- **T1, tilted plane, 480 px box, in-focus strip about 11 % of the box.** At the peak, q75 reads 0.11 log2 below the flat in-focus
  plane and q90 0.11 below its own flat value. Four steps on, while the strip is still inside the box: q75 has dropped 0.30, q90 0.09,
  max 0.08, cluster 0.05. The same scene fully defocused drops q75 by 0.81. This is the mechanism behind the kill rule: a high quantile
  rates "a strip is sharp", not "the target is sharp".
- **T2, all in focus.** The best tile reads +0.10..+0.12 log2 above q75 at 480-940 px but only +0.04 at 200 px. A best-tile statistic
  carries a box-size offset in px that does not scale with the box.

## 6. What the f/2.8 / f/1.4 through-focus stack would settle

It separates the three remaining candidates for the eye floor:

1. **Content.** Low-contrast skin, lashes and catchlights inside the 22 px range window. Test: the same target at f/5.6, where u_geo is
   calibrated, gives the content floor at a known lens.
2. **Wide-open lens.** Aberrations at f/2.8 and f/1.4 are not in u_lim. Test: the in-focus floor of the same target versus N.
3. **Depth.** Whether a depth-ramped target (a tilted card at R << 1) makes high quantiles or DOF shares read after-peak frames sharp.
   Test: R from the tags against the measured in-focus share.

Shooting spec for the owner:

- **Target:** a printed portrait-like face (eye with lashes, skin texture, catchlight dot), A4 or larger, flat on a stand, plus the same
  print tilted about 45 degrees beside it. Use static light, tripod, IS off.
- **Lenses and distance:** 70-200 at 200 mm, 4 m (eye box about 300 px); the f/1.4 lens at its usual portrait distance (2-3 m).
- **Apertures:** wide open (f/2.8, f/1.4), f/4, f/5.6, f/8. One stack each.
- **Steps:** manual focus or in-camera Focus Bracketing, 25-30 frames, step 2-3 (small), starting about 10 frames in front of the eye
  and ending 10-15 behind it. Log `fd_mm` (it is in the file).
- **ISO:** 400, 3200 and 12800 at the f/2.8 setting (noise drift); ISO 400 only at the others.
- **The owner's input:** draw the box on the eye in the first frame of each stack (same box for the whole stack) and pick the sharpest
  frame of each stack, plus 3-4 pairs near the peak.

Output: the in-focus floor of every reading per N on eye content, R against the measured in-focus share on the tilted print, and a
held-out test of any statistic change. The kill criterion applies there too: no frame 4 or more steps after the peak may enter the
in-focus range.

## 7. What sparrow must build (only if magpie takes the two-pass forward)

1. sharplib: a `tile_px` parameter for the legacy Box Edges block (cell = tile / 4), with `min_cand` and `min_edge_px` scaled by
   (tile / 160)^2 as in `c_tiles.py`. A new reading `es_q75_2p` = the mean of log2 q75 at 120 and 240 px; rb_es_q75 stays for parity.
   Bump `CACHE_V` / `GATE_V`.
2. Then refit `z_fa_tile75`'s standardisation and the levelv3 Box Edges line on u_geo (LOSO). Run `validate.py` at the commit for the
   Ground Truth Order Stability table on H/C/P, with all four columns, per set and ISO band, scene bootstrap. Run levelcheck for the
   eyes, card peaks, diag and N.
3. Kill: soft card frames (4 or more after the peak) or owner controls in the in-focus range above the q75 baseline by more than 2 of
   633; any top-5 flip without an owner-side reason; a paired CI entirely below 0 in any set or ISO band.
4. To measure a tile statistic without code changes: `c_tiles.py` runs on any rows file `b_collect.py` writes, and the heat-box export
   (`sharp_heatbox` edges) already returns every tile of a grid.

## 8. Derived, checked, cited, guessed

- **Derived:** R = 2 N kappa (1 + m) / (m B); kappa = 0.909 L; q = 1 - phi / 2.
- **Checked numerically:**
  - the R values (prototype T3 and `a_dof_table.py`);
  - the tilted-plane and order-bias behaviour (T1, T2);
  - the numpy tile replay against the library (median 0.000 log2; q05 down to -0.11 on N from tie handling in the top-10 % selection);
  - every table in section 5.
- **Cited:** KB 5an (0x4058 precision and lag), KB 7 (dual-pixel sum, pitch), `field/optics.py` (thin-lens convention).
- **Guessed:**
  - rho for faces, 0.3-0.5. The eye conclusion holds for any rho below 0.65.
  - Focus breathing is small at 4-13 m.
  - The 64 px tile standard error is a lower bound (correlated px).
