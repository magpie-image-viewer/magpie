# Own JPEG encode, JPEG XL and AVIF on the RAW Box grey below ISO 1600 (eagle, 2026-10-20)

Brief (magpie, with the owner's additions): does encoding the RAW crop ourselves, at Canon's quantisation or with another
codec, reproduce the camera JPEG box's advantage below ISO 1600? Read Canon's tables, check the owner's "quality 81", and run
the arms on the 5ar harness with its four kill rules. Added during the run: JPEG XL and AVIF sweeps, a strength curve per
codec, and the arms that would make "RAW + Canon tone + Canon tables" shippable without the JPEG.

Labels:
- The pair picks are the owner's (**human**).
- The stage-B target (the R pair-fit u) is **human-derived**.
- The sweep target u is **agent-derived** geometry.
- Tables, curves, codec settings and strength numbers use no pick.

## 1. Answer

**The JPEG box stays.** No RAW-only arm reproduces its advantage in a way that survives the refit and the multiple
comparisons:
- 44 RAW-only arms were scored. 2 pass all four 5ar kill rules: JPEG XL at distance 2 and AVIF at quality 90, both on the
  Exposure Tone grey.
  - Both are isolated points on curves that have no trend with strength. Their neighbours (JPEG XL 1.5 and 3, AVIF 80)
    fail rule 3.
  - Both pass rule 3 by a single V pair: 1 of 49 pairs is 2.0 points, and the bar is -3.
  - With 44 tries on one V set, two such passes are expected by chance.
- Canon's own quantisation on the RAW grey does not help:
  - On the Exposure Tone: 85.9 on the fit sets, V 69.4. Without it: 86.3, V 67.3.
  - On the shipped grey: 86.3, V 65.3. Without it: 85.5, V 61.2.
- The frequency-flat DCT denoiser does no better, and neither does any IJG quality from 50 to 95.

**What is left unexplained** is small and not resolved by this data:
- On the fit sets below ISO 1600 every arm is within 2.3 points of the JPEG box. Every rule-1 CI includes 0, except the
  shipped grey through Pillow at q 81.
- On V the gap is 2 to 6 V pairs. Every CI is 10 to 20 points wide.
- The oracle tone (O) comes closest: -0.8 on the fit sets and -4.1 on V. O is the RAW mapped onto the camera JPEG's own grey
  levels window by window, so it reads the JPEG. Adding Canon's DCT to it lowers V (O_dC 67.3).
- So whatever remains in the JPEG is neither its quantisation nor its global tone shape. The candidates are its local tone
  (the per-window part of O, which a fixed curve cannot reproduce: P 84.0, E 86.3 against O 86.6) and noise in a 49-pair
  validation set.

**Correction of the interim number.** The interim file `frozen_vs.md` showed O_dC at 75.5 on V (+2.0 against the JPEG). That
number came from the FROZEN merged14 weights, whose stage A was fitted with JPEG box inputs below ISO 1600. It is not an
acceptance number:
- Refit held out, O_dC reads 67.3 on V (-6.1).
- O_dC also depends on the JPEG, so it cannot ship as RAW-only (confirmed: O is fitted per window from the camera JPEG).
- The shippable versions of "RAW + Canon tone + Canon tables" both fail rules 1 to 3:
  - P_dC, one fixed pooled Canon curve plus Canon's table.
  - E_dC, the Exposure Tone, the same curve anchored to the exposure.

## 2. Canon's quantisation (task 1)

Read with `proto/2026-10-20-oj-dqt.py`, which parses the DQT and SOF markers of the embedded full-size JPEG, on 128 CR3 files:
- Bodies: R1 8, R5 9, R5 Mark II 66, R8 45.
- Quality: lossless RAW and C-RAW.
- ISO 100 to 65535.

| | value |
|---|---|
| Luma table | `6 4 4 6 10 15 19 23 / 4 4 6 8 10 21 21 25 / 6 4 6 10 15 21 25 21 / 6 6 8 12 19 33 29 23 / 6 8 13 21 25 40 38 29 / 10 13 19 23 29 38 40 33 / 17 23 29 33 38 44 44 36 / 27 33 35 36 40 36 38 36` (natural order) |
| Chroma table | `6 6 10 17 36... / 6 8 10 25 36... / 10 10 21 36... / 17 25 36...`, 36 everywhere else |
| Per frame? | **Fixed.** The same luma and chroma tables on all 124 full-size JPEGs (8192 x 5464 and 6000 x 4000), every body, ISO and RAW mode. No adaptive tables. |
| IJG fit, luma | Best Q **82**: sum abs error 44 over the 64 entries, max 5. Q81: 62 / 4 (signed sum +38, coarser). Q82 is signed -34, finer. Canon's table is the Annex K table scaled by 0.3725 (sd 0.026), which is IJG Q81.4. |
| IJG fit, chroma | Q82: sum abs error 7, max 1 (almost exact). |
| ImageMagick `identify -format %Q` | 82 |
| Chroma subsampling | **4:2:2** (Y 2x1, Cb and Cr 1x1), baseline (not progressive) |
| Fine vs Normal | Not testable. The owner shoots RAW only, and no RAW+JPEG sidecar .JPG exists on the local roots. The CR3's embedded JPEG has one fixed table whatever the RAW mode. |

- **Does "81" hold?** Approximately. No note in magpie, notes, sharplib, crxfast or r5m2dec records it. The grep found only
  sharplib's ladder, which re-encodes with "the camera's own luma table", read from the file, with no number. Measured, the
  table sits between IJG 81 and 82 (scale 0.3725 = Q81.4). The standard estimators (best fit, ImageMagick) report 82.
- **Grid check on the pair crops.** On 529 frames:
  - Re-quantising the decoded camera JPEG grey with this table, on the grid of section 3, changes it by 0.015 grey levels
    (median), 0.07 at most.
  - Shifted 4 px off the grid it changes it by 0.92.
  - So the table, the 8 x 8 grid at JPEG px (0, 0) and the crop-origin mapping are confirmed exactly.
- **Side finding:** for 4 lossless-RAW R8 files the runtime's reader (`fastframe._meta`) returns only the 1620 x 1080 preview,
  whose table is about Q98. Not investigated.

## 3. Method

Data and protocol:
- **Harness:** the 5ar harness unchanged (`2026-10-20-et-eval.py`, on `2026-10-19-m14-eval.py`).
  - Term set T8+td, 1/sqrt row weights.
  - Stage A and stage B refit leaving one scene out on H, C, P and R. V1 and V2 are scored with the all-rows fit.
  - Burst bootstrap, 2000 draws; paired on the pairs both arms order.
- **What an arm changes:** an arm replaces fa_p, fa_tile75 and es_n50 below EXIF ISO 1600, read against J5's mu and sd as the
  JPEG box is. ISO 1600 and above read the shipped shrink in every arm.
- **Reproduction:** the harness reproduces 5ar exactly:
  - JPEG minus shrink +2.3 [-0.5, +5.0], 262 pairs in 29 bursts.
  - V below 1600: shrink 61.2, JPEG 73.5, Exposure Tone 67.3, on 49 pairs in 13 bursts.
  - 17 low-ISO sweeps.
  - 2452 pairs in all.
- **One measurement for all arms:** every arm is measured by one library call on one region (`jl-ablate.box_feats`:
  `cppbox.measure_u8`, Diffraction Correction fa_p, `diffraction.tile75`, `es_n50`, prefix `rb_`), on the RAW Box decode region
  Rd of the judged crop.
  - es_n50 is measured from each arm's grey, never taken from `track.measure`. This avoids the 5ar trap.
- **Data roots:** local copies only, as `testsets/_copies/ROOTS.md` lists them.
  - One R burst (`park30sep/R52_0854+2`, 2 frames, anchor rows only) is missing there, as in 5ar.
  - The first scoring pass read the external drives until the owner closed them. It was stopped, and all sets were rescored
    from the local copies.

Inputs, per frame below ISO 1600:

| input | what it is | needs the JPEG? |
|---|---|---|
| S | the shipped RAW Box grey (shrink, MHC, camera-matrix luma, Scoring Tone) | no |
| E | the Exposure Tone (5aq) of the same shrunk luma | no |
| P | one fixed Canon curve: log2 luma to grey, 96-bin pooled medians over 723 low-ISO frames, label free (`oj-curve.py`). rms to the per-block JPEG grey 4.56; differs from E by 4.5 grey rms, at most 7 | no (fitted once, offline) |
| O | ORACLE: the RAW mapped onto this frame's JPEG grey levels per window (`rawcrop.tone_curve`) | **yes** |
| J | the camera JPEG box grey | yes |

Steps:
- **_dC:** numpy 8 x 8 DCT-II with Canon's luma table on the camera's grid, then quantise, round and dequantise.
  - The first block boundary in the crop is at column (-Rd.x0) mod 8 and row (-Rd.y0) mod 8. The crop is padded by edge
    replication, so that only the outer at most 7 px of the 32 px margin see invented pixels.
  - Rounding is half away from zero (libjpeg).
  - Checked against libjpeg-turbo with the same table: mean |diff| 0.36 grey, max 8 (coefficients on a rounding boundary).
- **_q\<Q\>:** the same numpy DCT with the IJG table at Q.
- **_st\<k\>:** the "is it just denoising" control. A frequency-flat DCT soft threshold at k times sigma(m), on the same blocks.
  - sigma(m) is estimated from the crop: the MAD of the 28 highest-frequency coefficients of each block, then the 25th
    percentile per decile of block mean.
- **_pj\<q\>:** Pillow (libjpeg-turbo) grey JPEG at IJG q, on the camera grid.
- **_jx\<d\>:** `cjxl -d d -e 7 --num_threads=2`, decoded with `djxl`. Grey PGM, so luma only.
- **_av\<q\>:** `avifenc -q q -s 6 -y 444 -j 2 -c aom`, decoded with `avifdec -d 8`. The grey is replicated to RGB and
  converted back to L.
  - `E_av65nf` turns CDEF and loop restoration off. AV1's deblocking filter cannot be switched off from avifenc.
  - `E_av65dn` uses aom's denoiser with film-grain synthesis (`denoise-noise-level=10`). dav1d adds the grain back when it
    decodes.

Strength axis:
- Measured on 40 random low-ISO pair frames, E input (`oj-strength.py`): median bits per pixel, and the rms change of the grey
  in grey levels.
- The camera's table on E changes it by 1.48 grey rms, the same as IJG q 81 through libjpeg.

## 4. Results (held out; fit sets = H, C, P, R below ISO 1600, 262 pairs in 29 bursts; V = 49 pairs in 13 bursts)

The rules are 5ar's:
1. Minus the JPEG box: the CI must not lie entirely below 0, and the point must not be below -1.5.
2. Minus the shrink: the point must be at least +1.5.
3. V minus the JPEG box: not worse than -3.
4. Sweeps (Spearman) minus the shrink: not below -0.01.

| arm | bpp | rms change (grey) | fit < 1600 | minus shrink (rule 2) | minus JPEG (rule 1) | V < 1600 | V minus JPEG (rule 3) | sweeps minus shrink (rule 4) | rules |
|---|---|---|---|---|---|---|---|---|---|
| shrink (shipped RAW Box) | - | - | 85.1 | 0 | -2.3 [-5.0, +0.5] | 61.2 | -12.2 | 0 | reference |
| jpeg (camera JPEG box) | - | - | 87.4 | +2.3 [-0.5, +5.0] | 0 | 73.5 | 0 | +0.002 | reference |
| S (J5 z-map) | - | - | 85.5 | +0.4 [+0.0, +1.3] | -1.9 [-4.3, +0.7] | 61.2 | -12.2 | +0.001 | fails 1,2,3 |
| E (Exposure Tone, 5ar) | - | - | 86.3 | +1.1 [-0.8, +2.9] | -1.1 [-3.7, +1.2] | 67.3 | -6.1 | +0.003 | fails 2,3 |
| P (fixed Canon curve) | - | - | 84.0 | -1.1 [-3.4, +1.1] | -3.4 [-7.0, +0.0] | 67.3 | -6.1 | +0.001 | fails 1,2,3 |
| O (oracle tone, reads the JPEG) | - | - | 86.6 | +1.5 [+0.0, +3.1] | -0.8 [-3.3, +1.5] | 69.4 | -4.1 | +0.004 | fails 3 |
| **(a) S_dC** | - | - | 86.3 | +1.1 [+0.0, +2.3] | -1.1 [-3.3, +1.0] | 65.3 | -8.2 | -0.003 | fails 2,3 |
| **(b) E_dC** | - | 1.48 | 85.9 | +0.8 [-1.4, +2.8] | -1.5 [-4.9, +1.3] | 69.4 | -4.1 | +0.003 | fails 1,2,3 |
| P_dC (owner's "Canon tone + tables", RAW-only) | - | - | 85.5 | +0.4 [-2.0, +3.6] | -1.9 [-4.8, +1.0] | 65.3 | -8.2 | +0.001 | fails 1,2,3 |
| **(c) O_dC** (reads the JPEG) | - | - | 86.3 | +1.1 [-0.9, +3.5] | -1.1 [-3.6, +1.4] | 67.3 | -6.1 | +0.004 | fails 2,3 |
| (d) E_q75 | - | - | 87.0 | +1.9 [+0.0, +3.6] | -0.4 [-2.7, +1.9] | 67.3 | -6.1 | +0.004 | fails 3 |
| (d) E_q81 | - | - | 85.9 | +0.8 [-1.4, +2.6] | -1.5 [-3.9, +0.8] | 65.3 | -8.2 | +0.004 | fails 1,2,3 |
| (d) E_q90 | - | - | 85.9 | +0.8 [-1.0, +2.5] | -1.5 [-4.1, +0.9] | 67.3 | -6.1 | +0.004 | fails 1,2,3 |
| (d) E_q95 | - | - | 86.3 | +1.1 [-0.4, +2.9] | -1.1 [-3.7, +1.6] | 67.3 | -6.1 | +0.004 | fails 2,3 |
| (e) E_st1 (NR, k 1) | - | 0.58 | 86.3 | +1.1 [-1.1, +3.2] | -1.1 [-3.6, +1.2] | 67.3 | -6.1 | +0.004 | fails 2,3 |
| (e) E_st2 (NR, k 2) | - | 0.97 | 85.5 | +0.4 [-1.8, +2.7] | -1.9 [-4.6, +0.8] | 67.3 | -6.1 | +0.004 | fails 1,2,3 |
| (e) S_st1 | - | - | 85.5 | +0.4 [-1.6, +3.5] | -1.9 [-4.6, +1.1] | 63.3 | -10.2 | -0.002 | fails 1,2,3 |
| E_pj50 | 0.32 | 2.03 | 87.8 | +2.7 [+0.0, +5.5] | +0.4 [-2.5, +2.9] | 67.3 | -6.1 | +0.004 | fails 3 |
| E_pj75 | 0.48 | 1.61 | 86.3 | +1.1 [-0.8, +3.0] | -1.1 [-4.1, +1.7] | 67.3 | -6.1 | +0.004 | fails 2,3 |
| E_pj81 | 0.59 | 1.48 | 86.3 | +1.1 [-0.9, +2.9] | -1.1 [-3.4, +1.1] | 65.3 | -8.2 | +0.004 | fails 2,3 |
| E_pj90 | 0.92 | 1.23 | 86.3 | +1.1 [-0.8, +3.0] | -1.1 [-3.3, +1.1] | 67.3 | -6.1 | +0.004 | fails 2,3 |
| E_pj95 | 1.49 | 0.98 | 85.9 | +0.8 [-0.7, +2.5] | -1.5 [-4.1, +1.2] | 67.3 | -6.1 | +0.004 | fails 1,2,3 |
| E_jx0.5 | 1.06 | 0.92 | 85.9 | +0.8 [-1.0, +2.7] | -1.5 [-3.6, +0.8] | 67.3 | -6.1 | +0.004 | fails 1,2,3 |
| E_jx1 | 0.58 | 1.21 | 85.5 | +0.4 [-0.9, +1.7] | -1.9 [-4.9, +1.0] | 67.3 | -6.1 | +0.004 | fails 1,2,3 |
| E_jx1.5 | 0.40 | 1.44 | 87.0 | +1.9 [-0.5, +4.9] | -0.4 [-3.2, +2.5] | 69.4 | -4.1 | +0.004 | fails 3 |
| E_jx2 | 0.31 | 1.59 | 87.0 | +1.9 [-0.5, +4.9] | -0.4 [-3.2, +2.5] | 71.4 | -2.0 | +0.004 | passes (see section 1) |
| E_jx3 | 0.22 | 1.87 | 85.1 | +0.0 [-2.6, +2.7] | -2.3 [-5.0, +0.5] | 63.3 | -10.2 | +0.005 | fails 1,2,3 |
| E_av50 | 0.16 | 1.93 | 85.1 | +0.0 [-2.1, +2.3] | -2.3 [-4.8, +0.3] | 69.4 | -4.1 | +0.005 | fails 1,2,3 |
| E_av65 | 0.25 | 1.63 | 85.1 | +0.0 [-1.6, +1.6] | -2.3 [-4.9, +0.4] | 67.3 | -6.1 | +0.005 | fails 1,2,3 |
| E_av80 | 0.46 | 1.29 | 86.6 | +1.5 [-0.5, +3.4] | -0.8 [-2.9, +1.3] | 69.4 | -4.1 | +0.005 | fails 3 |
| E_av90 | 0.91 | 0.95 | 86.6 | +1.5 [-0.5, +3.3] | -0.8 [-3.0, +1.3] | 71.4 | -2.0 | +0.004 | passes (see section 1) |
| E_av65nf (CDEF, LR off) | - | - | 85.1 | +0.0 [-1.6, +1.6] | -2.3 [-4.9, +0.4] | 69.4 | -4.1 | +0.005 | fails 1,2,3 |
| E_av65dn (denoise + grain) | - | - | 86.6 | +1.5 [-1.2, +4.6] | -0.8 [-3.6, +1.9] | 67.3 | -6.1 | +0.004 | fails 3 |
| S_pj50 / 75 / 81 / 90 / 95 | - | - | 84.7 / 85.9 / 84.7 / 85.5 / 85.1 | -0.4 / +0.8 / -0.4 / +0.4 / 0 | -2.7 / -1.5 / **-2.7 [-5.2, -0.4]** / -1.9 / -2.3 | 67.3 / 61.2 / 61.2 / 61.2 / 61.2 | -6.1 / -12.2 / -12.2 / -12.2 / -12.2 | <= +0.001 | all fail 1,2,3 |
| S_jx0.5 / 1 / 1.5 / 2 / 3 | - | - | 85.9 / 85.1 / 85.5 / 85.1 / 85.5 | +0.8 / 0 / +0.4 / 0 / +0.4 | -1.5 / -2.3 / -1.9 / -2.3 / -1.9 | 61.2 / 63.3 / 63.3 / 65.3 / 67.3 | -12.2 / -10.2 / -10.2 / -8.2 / -6.1 | <= +0.000 | all fail 1,2,3 |
| S_av50 / 65 / 80 / 90 | - | - | 84.7 / 85.1 / 86.3 / 84.4 | -0.4 / 0 / +1.1 / -0.8 | -2.7 / -2.3 / -1.1 / -3.1 | 67.3 / 65.3 / 59.2 / 63.3 | -6.1 / -8.2 / -14.3 / -10.2 | <= -0.000 | fail 1,2,3 (S_av80: 2,3) |

Rows outside the band move little:
- All fit sets: 80.2 to 80.4 for every arm.
- ISO 1600 and above minus shrink: -0.7 to +0.4.
- Sweeps (17, agent-derived u): every arm is within +-0.005 of the shrink.

Reading the curves (accuracy against strength):
- **No codec has a sweet spot.** On the E input, the fit-set agreement moves between 85.1 and 87.8 with no order in bpp or rms,
  for JPEG, JPEG XL and AVIF alike. V moves between 63.3 and 71.4, in steps of one or two pairs, also with no order. The
  spread is the size of a single pair flip on V, and of a burst bootstrap CI of about +-2.5 points on the fit sets.
- **The input matters more than the codec.** On V the E arms read 63 to 71 (median 67.3) and the S arms 59 to 67 (median
  63.3). Encoding
  the shipped grey never brings it near the JPEG: its rule-1 CIs reach 0 or below, and on V it is 6 to 14 points under. The
  Scoring Tone's clipping (9.6 % of low-ISO frames have > 10 % of the box at 255; E and J 0.9 %) is lost information that no
  codec puts back.
- **Denoising is not the missing piece.**
  - The frequency-flat NR control (E_st1, E_st2) gives the same as the Exposure Tone alone.
  - So does AVIF's denoiser plus grain (E_av65dn).
  - Turning off AV1's CDEF and loop restoration changes 1 V pair.
  - At low ISO the noise in the grey is a few grey levels, and the codecs change the grey by 0.6 to 2 levels rms. Most of
    that change is quantisation of texture, not noise.
- **The DCT step of Canon's JPEG adds nothing measurable on our RAW grey:**
  - E_dC minus E: fit -0.4, V +2.0 (1 pair).
  - S_dC minus S: fit +0.8, V +4.1 (2 pairs).
  - O_dC minus O: fit -0.3, V -2.0.
  - The signs disagree across inputs, and every difference is one or two pairs.
- Synthetic check (`oj-codecs.py selftest`): the Canon table on an Exposure-Tone edge leaves the 10-90 rise unchanged (2.09 vs
  2.11, 2.73 vs 2.75, 5.03 vs 5.15 px for true 1.79 / 2.56 / 5.13). At low-ISO noise (flat sd 4.5 grey) it removes a quarter of
  the noise sd (4.5 to 3.4). At about 10x more shot noise (sd 16) it removes none (16.0 to 17.1). A detail-and-noise filter
  this weak cannot move an edge-width or detail-contrast reading by much, which matches the pair results.

Frozen model, local data only (the interim run while the fit sets were not readable, `oj-frozen.py`), V below ISO 1600:
- The arms: shrink 61.2, JPEG 73.5, E 71.4, E_dC 67.3, O 69.4, O_dC 75.5, S_dC 65.3.
- The frozen merged14 weights were fitted with JPEG box inputs, so they favour inputs that resemble the JPEG; the refit
  removes that. Use the held-out table above, not these numbers.

## 5. Runtime cost per crop (544 x 544 px: a 480 px box plus the 32 px margin; one or two cores)

| step | ms | what shipping it would need |
|---|---|---|
| numpy 8 x 8 DCT round trip, Canon table (`dct_quantise`) | 12.7 | nothing new (numpy). In C, a separable 8 x 8 DCT should take about 1 ms (an estimate, not timed). |
| numpy soft-threshold NR | 16.6 | nothing new |
| Pillow (libjpeg-turbo) grey JPEG round trip | 0.8 to 1.2 | Pillow is already a runtime dependency (`field/fastframe.py`) |
| JPEG XL, cjxl e7 + djxl, CLI | 62 to 79 | libjxl through sharplib's C++ build or ctypes: a new native dependency on Linux and Windows (BSD license) |
| AVIF, avifenc s6 + avifdec, CLI | 107 to 141; 274 with the denoiser | libavif + libaom (or dav1d) through the C++ library or ctypes: a new native dependency, the heavier of the two |
| AVIF, Pillow 12.3 in process, s6 | 38 | Pillow's AVIF plugin (needs a Pillow build with libavif on every platform) |

- Process start of the CLIs is about 2 ms. The CLI times are mostly encode effort.
- At 7000 frames, JPEG XL would add about 8 min per core and AVIF about 13. The numpy DCT adds about 1.5 min.

## 6. Recommendation

1. **Keep the camera JPEG box below ISO 1600**, with the Distortion Correction fallback of 5ar. Give sparrow no constants from
   this study: no arm passes the four rules with a margin that survives the multiple comparisons.
2. **Do not pursue "RAW + Canon tone + Canon tables."**
   - Its JPEG-free forms (P_dC, E_dC) fail rules 1 to 3.
   - Its one good-looking number (O_dC 75.5) was a frozen-model artefact, and it reads the JPEG.
3. **No libjxl or libavif dependency.**
   - The two passing arms (E_jx2, E_av90) are what 44 arms on one 49-pair V set produce by chance.
   - Shipping either would add a native codec for a gain that does not exist on the fit sets: +1.5 to +1.9 against the shrink,
     where 5ar's own E reads +1.1. If magpie wants to test one of them anyway, pre-register E_jx2 alone on the next V growth,
     with the same four rules. Kill if V minus the JPEG is below -3 again.
4. **What the JPEG still has that we do not reproduce: its local tone.**
   - The per-window oracle tone (O) is the best RAW-based input on the fit sets (+1.5 against the shrink, -0.8 against the
     JPEG). A fixed curve, pooled (P) or parametric (E), is 0.3 to 2.6 points below it.
   - A next step, if any, is a local tone operator on the RAW (Canon's Picture Style plus any local contrast it applies; not
     identified). That is a research question, not a build.
   - The V set must grow before any sub-3-point difference below ISO 1600 can be resolved: 49 pairs give CIs of +-10 points.

## 7. Checked, derived, cited, guessed

- **Checked numerically:**
  - Every table.
  - The harness reproduction of 5ar.
  - The DQT tables on 128 files.
  - The grid alignment (0.015 vs 0.92).
  - numpy DCT vs libjpeg-turbo with the same table.
  - The synthetic edge.
  - The codec timings and strengths.
- **Derived:** why rounding at step Q zeroes coefficients below Q/2 and adds Q^2/12 elsewhere; why an orthonormal DCT keeps
  white-noise sd per coefficient.
- **Cited:** IJG `jpeg_quality_scaling` (libjpeg jcparam.c: S = 5000/Q below 50, else 200 - 2Q) and the Annex K tables
  (ITU-T T.81).
- **Not established:**
  - Why the R8 lossless-RAW files return only the preview.
  - Whether Canon's in-camera Normal quality uses a different table.
  - The AF-coordinate geometry (unchanged from 5aq).

## 8. Prototypes (PROTOTYPE, not runtime code)

- `notes/eagle/proto/2026-10-20-oj-dqt.py`: the DQT and SOF reader, the IJG fit and the ImageMagick-style estimate.
- `notes/eagle/proto/2026-10-20-oj-codecs.py`: the numpy 8 x 8 DCT quantiser on the camera grid, the DCT soft-threshold NR,
  and the Pillow, cjxl and avifenc wrappers. Run it for the self-test: the synthetic edge, and numpy vs libjpeg.
- `notes/eagle/proto/2026-10-20-oj-score.py`: pass 1, the 5ar cache plus an npz per low-ISO frame (shrunk luma, JPEG grey,
  region, row).
- `notes/eagle/proto/2026-10-20-oj-curve.py`: the pooled fixed Canon curve (label free).
- `notes/eagle/proto/2026-10-20-oj-arms.py`: pass 2, every arm's box readings with one library call. `--curve` adds P and
  P_dC.
- `notes/eagle/proto/2026-10-20-oj-eval.py`: pass 3, held out, with the four kill rules per arm.
- `notes/eagle/proto/2026-10-20-oj-frozen.py`: the frozen-model check on V and the sweeps (the interim, local-only run).
- `notes/eagle/proto/2026-10-20-oj-strength.py`: bpp and rms change per codec setting.

Rerun from local roots (scratch cleaned after this run):
1. Build `sweeps.json` with `2026-10-19-m14-sweeps.py` (iso-max 3200).
2. Run `oj-score.py` with the ROOTS.md roots and `--sweep-root <raws>/shoots/2026-October-16-card` (about 45 min on two cores).
3. Run `oj-curve.py`.
4. Run `oj-arms.py`, then again with `--curve curve.json --only P,P_dC` (about 50 min, the codec arms dominate).
5. Run `oj-eval.py` with `M14_TERMS=T8+td M14_WEIGHT=sqrt` (about 2 min).
6. Run `oj-strength.py`.
