# RAW signal preprocessing for the sharpness and focus readings (eagle, 2026-10-12)

Question (magpie, for the user): how should the CR3 RAW signal be prepared before it reaches each Magpie sharpness or focus
algorithm? Any representation is allowed. Research only: no runtime, sharplib or crxfast file changed, nothing committed.

Labels used:
- **human**: the user's own grades of the 854 set (835 usable rows, 47 bursts; bootstrap over bursts, 1000 draws, seed
  20261006, `qlib` protocol of `notes/2026-10-11-merged10-fix.md`); the user's round-3 zone picks (low-ISO subset, n 14).
- **agent**: park30sep bursts 23, 34 and 45, which the user named as AF-pulsing and near-miss bursts. The user gave no
  grades for them; the grades used here are eagle's visual check of 100 % JPEG crops (soft: 0910, 0951, 0968, 0969, 0970,
  1086; slight: 0909, 0966, 0967; the other 24 frames sharp). They are agent labels.
- Noise bands without labels: testsets f100 / f300 (87 unique files, ISO 160 to 12800, the perf-note frames included).

Prototype code (all numpy, "PROTOTYPE, not runtime code"):
- `notes/eagle/proto/2026-10-12-raw-signal.py`: the methods and the synthetic checks (`--test`).
- `notes/eagle/proto/2026-10-12-raw-signal-run.py`: per-frame runner (854, nearmiss, testsets).
- `notes/eagle/proto/2026-10-12-raw-signal-eval.py`: metrics.
- Scratch output: `magpie-data/_scratch/eagle-rawsignal/` (`rs_854.csv`, `rs_854_k2.csv`, `rs_nearmiss.csv`,
  `rs_testsets.csv`, `eval_854.txt`, probes `x1` to `x7`).

## 1. Answer

1. **Replace PRUNE_HF by a noise-model wavelet shrink of the same CRX sub-bands, for the RAW Box.** This is the one input
   change that pays. The pruned decode is exactly "set the finest 5/3 level (L0) of every Bayer plane to zero" (checked: a
   float 5/3 transform with zeroed L0 high bands reproduces the crxfast pruned decode to 0.35 DN rms, against 150-200 DN
   rms of L0 content at ISO 12800). A local Wiener gain on those coefficients instead of zero,
   `d' = d * max(0, 1 - v_d / E_loc)`, `v_d = (a m + b_plane) * |psi|^2`, keeps the edges that stand above the Frame Noise
   model. Human grades, 835 rows:
   - library box alone, within-burst binary pair accuracy: fa_p 0.827 vs pruned 0.742 (+0.085 [+0.036, +0.118]);
     tile75 0.861 vs 0.749 (+0.112 [+0.092, +0.141]). The camera JPEG on the same protocol read 0.831 / 0.848
     (`notes/eagle/2026-10-11-demosaic-sharpen-review.md`), the sharplib Wiener + RL pipeline 0.805 / 0.874. Frames with no
     edge tile: 2 (pruned 1, full decode 65).
   - Fusion Score (merged10 form refit, leave one burst out): binary pair accuracy 0.927 vs 0.918 (+0.009 [+0.000,
     +0.016]); ordinal +0.007 [+0.002, +0.017]; top-1 0.938 vs 0.907; pooled AUC 0.919 vs 0.914 (+0.005 [-0.003, +0.014]).
     ISO 1600-5000: binary +0.011 [+0.002, +0.022], pooled +0.010 [-0.000, +0.021]. ISO >= 6400: pooled -0.002 [-0.016,
     +0.008], binary -0.003 [-0.030, +0.009]. It closes about 60 % of the within-burst gap to merged9n (0.933), more than
     the Wiener-box spike (best +0.006, CI across 0).
   - Strength: gain factor k = 1 is the best of k 0.5, 1, 2 (k 2: fusion binary +0.006, slightly better at ISO >= 6400).
   - Runtime: the shrink itself is about 0.5 ms per 200 x 200 plane in numpy (2 ms per box, 4 planes); it needs the L0
     sub-bands, so the box window must be decoded in full. The RAW Detail / RAW Edge Width read already decodes the box
     plus 16 px in full; one union window shared by both readings makes the extra decode cost close to zero (estimate).
     Alone, full instead of pruned costs about +19 ms per box on one thread (raw-first timings, 37.5 vs 18.8 ms).
2. **No other input change helps the RAW readings measurably.** Lateral chromatic-aberration alignment, other cross
   spectra (G1 x G2 only, all six plane pairs), Dark Strip row destriping, four-plane RAW Edge Width and a censoring fix of
   the RAW Edge Width standard error all land within -0.017 to +0.003 of the shipped inputs in the Fusion Score; several
   lose (section 4). Kill them.
3. **Pattern noise in the Dark Strip is real but does not reach the readings.** The R5 Mark II strip has row-pair
   correlation 0.41-0.56 inside sensor-row pairs (2k, 2k+1) against 0.05-0.12 across pairs, and a column pattern shared
   by adjacent columns; on pure-noise strip chunks this biases the G1 x G2 reference band z by +5 (ISO 1600-5000). On real
   AF windows, correcting it changes RAW Detail by at most 0.01 and the Fusion Score by +0.001.
4. **The 854 set and park30sep are C-RAW.** The finest CRX sub-bands are quantised (HL step about 40 DN, HH about 80 DN at
   ISO 2000-12800; 36 / 72 at ISO 400, where the HL noise sd is only 48 DN). At low ISO the camera's quantiser already
   hard-thresholds the finest detail at about one noise sd. All results here are on C-RAW; lossless RAW is not tested.
5. The JPEG-fed algorithms (Blur Meter, Focus Map, Defocus Map and Lens Floor, detector, trackers, Pan Diff, Blur Scale)
   were not prototyped. Section 5 lists the RAW inputs that would suit them, all hypotheses.

## 2. Inventory: what each algorithm reads, where it is weak, what input would help

Sources: `docs/viewer/ALGORITHMS.md` rows, `field/rawcrop.py`, `field/rawgate.py`, `field/rawfeat.py`, `field/rawedge.py`.

RAW, pruned decode (`15 | PRUNE_HF`, `rawcrop.box_grey`: black from the Dark Strip, white balance, Malvar-He-Cutler,
camera-matrix luma, Scoring Tone):
- RAW Box `rb_*` (fa_p, fa_tile75, tiles, `rb_noise_sigma`): the library's JPEG-tuned box measure on a grey that lost its
  finest level. Weak: within-burst ranking (pair accuracy 0.743 vs JPEG 0.884, merged10-fix note); fa_p and tile75 values
  shrink (medians 0.112 / 0.171 vs JPEG 0.337 / 0.260). Full decode adds noise instead: 65 of 835 frames lose the edge tile.
  Wanted input: the finest level kept where it is signal, removed where it is noise. Tested here (shrink): yes.
- No-Edge Rule and Noise Ceiling: driven by the RAW Box tile count and `rb_noise_sigma`. Same input as the RAW Box; shrink
  keeps the tile coverage (2 frames without a tile; testsets ISO >= 9000: 3 of 40, pruned 2, full 25). The Noise Ceiling
  constant `noise_max` (6.77) is on the pruned sigma scale; a new grey changes the sigma (median 2.69 vs 2.21) and needs
  the refit that the Fusion refit includes.
- Library View `dec=raw`: display of the same grey. Shrink makes it visibly sharper than pruned at the same noise class.

RAW, full decode (box + 16 sensor px):
- RAW Detail (`lum_r2post`, `lum_z2_log10`): real part of the cross spectrum (G1 + G2) x conj(R + B), band 0.15-0.25
  over 0.05-0.10 cycles/px, noise-unbiased. Weak: area dilution and texture energy; at ISO < 1600 the user-soft tiles of
  round 3 read r2post -0.10 to -0.75, user-sharp ones -1.45 to -1.65 (human picks, n 14): an inversion from the ratio of
  two small band powers on low-contrast tiles. Possible input faults checked here: lateral CA (cos(2 pi f D) loss of the
  fine band), shared pattern noise (positive bias). Neither is the cause (section 4).
- RAW Edge Width (`x_E`, `field/rawedge.py`): G1 x G2 cross-gradient energies at 0.6 / 1.5 / 3.0 half px. Weak: 652 of
  835 AF boxes are in state texture; univariate AUC 0.811; at ISO >= 12800 card frames 20-40 % read at the table floor
  with se 0.03 (rawonly note). Possible input changes checked: R and B planes for more SNR, censoring-aware se,
  destriping. None moves it (section 4).

JPEG (not RAW today): Blur Meter, Focus Map, Defocus Map / Lens Floor / Defocus View (excluded from rating by the user),
Subject Detector, Detector / Template / Landmark / Pan Diff trackers, Pan Diff, Blur Scale and Reference Swatches. Section 5.

## 3. Methods and their checks

### A. Wavelet shrink of the CRX L0 sub-bands (RAW Box)

Observation model per Bayer plane p (half px): `x = s + n`, `var n = a m + b_p` (Frame Noise slope a, Dark Strip read
variance b_p, m the local level above black). One level of the LeGall 5/3 analysis (the CRX transform; low-pass taps
(-1/8, 1/4, 3/4, 1/4, -1/8), high-pass (-1/2, 1, -1/2)) gives LL, HL, LH, HH. White noise of variance v gives a
coefficient variance v * g with g = 1.078 (HL, LH) and 2.25 (HH). The LL band has unit DC gain, so m = LL - black.
Estimator: local Wiener (the LAWMAP form of Mihcak et al. 1999, without the MAP step): `E_loc` = 3 x 3 mean of d^2;
`d' = d * clip(1 - k * v_d / E_loc, 0, 1)`; inverse transform; then the shipped demosaic, luma and Scoring Tone.
Prune is the limit k -> infinity.

Checks:
- Pruned decode = zeroed L0 of a float 5/3 transform: 0.35 DN rms on a 512 x 512 window at ISO 12800, all four planes,
  with the 5/3 phase given by the window origin (multiple of 4 sensor px). **Checked numerically** (`x1_prune.py`).
- Synthetic (`--test` T1, vertical step sigma 1.0 sensor px, 600 + 600 DN, ISO 6400 noise a 17, b 1970; truth 10-90 %
  width 2.56): full 3.25-3.42 px at noise sd 110 DN; prune 5.48-5.61 px at 54-56 DN; shrink (k 1) 4.62-4.66 px at
  61-63 DN; k 0.5 4.03 px at 76 DN; k 2 5.22-5.33 px at 54-57 DN. Per-plane shrink at this contrast keeps only part of
  the edge; it is a compromise between prune and full, not a sharp denoiser. **Checked numerically.**
- Real data: section 1 numbers. **Measured** (human labels).

Why it helps the box but is weak on synthetic edges (derived, not tested): the library reads the steepest tiles, which
are the high-contrast edges where E_loc >> v_d and the gain is near 1; flat areas, where pruning and shrinking behave
alike, set the library's noise estimate. So the box sees nearly full-decode steepness with nearly pruned noise.

Predicted wins: thin lines and small high-contrast edges in noisy frames at ISO 1600-5000 (the merged10 loss bursts).
Predicted losses: very high ISO with weak edges (E_loc near v_d everywhere, the gain falls toward zero and the reading
falls back to the pruned one): seen as -0.002 / -0.003 at ISO >= 6400, and on the agent-labelled near-miss bursts
(ISO 10000-12800) the shrink box ranks slight frames worse than the pruned box (ordinal 0.718 vs 0.771, 131 pairs).

Kill criterion for the runtime spike: binary pair accuracy of the refit Fusion Score at least +0.008 over merged10b with
the CI lower bound >= 0, and no ISO band with at least 10 bursts losing more than 0.01 pooled AUC. On this run: +0.009
[+0.000, +0.016], ISO >= 6400 -0.002 (12 bursts): passes narrowly. A shared full-decode window must keep the RAW Detail and
RAW Edge Width readings bit-identical.

### B. Lateral CA alignment for RAW Detail

D (sensor px) between the G and R (or B) images multiplies each cross-spectrum cell by cos(2 pi f . D) (derived): at
0.2 cycles/px a 0.5 px shift keeps 0.81, 1 px 0.31, while the reference band keeps 0.95 / 0.89. Estimator: grid search of
`|Re sum C(f) exp(-2 pi i f . D)|` over 0.025-0.15 cycles/px, then a phase ramp on F(R), F(B).
- Synthetic (T2, 1/f texture, R shift (+0.6, -0.3), B (-0.4, +0.5)): estimates (+0.59, -0.30) and (-0.42, +0.50);
  r2 GRB -0.568 with CA vs -0.506 without, aligned -0.504. **Checked numerically.**
- Real: CA shift medians on testsets 0.2-0.3 px (R) and 0.35-1.0 px (B), q90 up to 1.8 px. On the 854 set the aligned
  reading is worse: univariate pooled AUC -0.008 [-0.018, -0.002], Fusion pooled -0.004 [-0.009, -0.001], binary -0.006
  [-0.013, -0.003]. **Measured, refuted.** Likely cause (guess): the low-band phase is a colour-structure phase, not only
  a lens shift, and the CA is nearly constant within a burst, so it cannot change within-burst ranking anyway.

### C. Other noise-free cross spectra for RAW Detail

Distinct planes have independent noise, so any pair is unbiased; distinct pairs are uncorrelated, so
`var = sum c_pq^2 n_p n_q` (derived). Kinds: G1 x G2 only (GG), all six pairs (ALL6 = (G1 + R)(G2 + B)* + (G1 + B)(G2 + R)*).
854 Fusion: GG pooled -0.017 [-0.040, -0.005], binary -0.018; ALL6 -0.004 / -0.007; ALL6 aligned -0.008 / -0.012.
**Measured, refuted.** The shipped G x (R + B) is the best of these.

### D. Four-plane RAW Edge Width, censoring-aware se

A = G1 + R, B = G2 + B in raw DN. For a neutral edge in the shot-noise limit the inverse-variance weight of R is
(C_R / sigma_R^2) / (C_G / sigma_G^2) = (1 / wb_R)(wb_R) = 1 (derived). Censoring: rawedge clips L1 to the step table before
the jackknife, so a floor reading gets se 0 -> MIN_SE 0.03 and no shrinkage; the prototype extends the table linearly in
ln s.
- Synthetic (T3, grey step, 10 seeds per cell, contrast 3 green noise sd): sd of log2 s, G1 x G2 vs four-plane: ISO 6400
  s 0.75: 0.66 vs 0.48; s 1.5: 0.28 vs 0.27; ISO 12800 s 0.75: 0.69 vs 0.56; s 1.5: 0.47 vs 0.37. The four-plane reading
  is biased about -0.1 to -0.3 in log2 s (the step table is calibrated on G1/G2 geometry). **Checked numerically.**
- Real 854: median jackknife se unchanged (0.176 both): the block jackknife se of real zones is set by scene variation, not
  by noise. x_E AUC 0.811 -> 0.813 (+0.002 [-0.002, +0.005]); Fusion binary +0.002 [+0.000, +0.003], pooled -0.000.
  Censoring alone: +0.000 to +0.001. **Measured, no effect.** The 854 set has 34 floor readings, 31 of them graded sharp;
  the censoring fix matters only for ISO >= 12800 floor readings, which the 854 set cannot test (hypothesis).

### E. Shared noise of the greens (Dark Strip audit)

Per frame: diagonal G1-G2 correlation, a 3-4 px control pair, R-B, row means of row pairs (2k, 2k+1) vs (2k+1, 2k+2),
and cross spectra of pure-noise strip chunks (256 px). Testsets, medians per ISO band (no labels):
- ISO < 1600: row-pair corr in 0.56, across 0.12; b_row 0.5 DN^2 of pixel variance 105.
- ISO 1600-5000: 0.44 / 0.12; b_row 1.3 of 412. ISO 5000-9000: 0.41 / 0.05; 7.6 of 2131. ISO >= 9000: 0.45 / 0.06; 37 of 8431.
- Pixel-level G1-G2 diagonal correlation 0.004-0.005 (control about 0), R-B 0.008-0.011.
- Pure-noise strip z (mean over chunks; null 0): raw GG zREF +22 (ISO < 1600), +7 (1600-5000), +1.2 (>= 9000); GRB zREF
  +48 / +17 / +2.5, zB2 +11 / +4.8 / +1.0. Diagnosis on 8 frames per band (`x4_strip.py`): removing per-plane column means
  takes GG zREF from +5.4 to +0.05 (ISO 1600-6400); rows and columns both removed: GG zB2 +0.3, zREF -0.2; GRB keeps zB2
  +2.0 (the R5 Mark II G x RB coherence floor of KNOWLEDGE section 4). **Measured.**
- Effect on readings: column pattern from the frame's own top masked rows (rows 80 to 160) plus row destriping from the
  left strip changes RAW Detail by at most 0.01 in r2post on the 14 low-ISO round-3 tiles; destriping on the 854 set: Fusion
  +0.001 (neutral). **Measured: pattern noise is not a practical bias on scene windows.** It would matter only on
  near-empty zones, where z is near the null anyway.
- The top masked margin is 162 rows on the R5 Mark II, the first about 64 drifting (row means 2030-2072 DN at ISO 12800).

### C-RAW quantisation (side finding)

Histogram comb of the L0 5/3 coefficients of the G1 plane (1024 x 1024 centre window, `x3_quant.py`): best period HL 40,
HH 80 DN (ISO 2000-12800, 4 frames), HL 36, HH 72 (ISO 400), comb excess 9-37x over uniform. At ISO 400 HH zeros 33 %. The
quantiser therefore acts as an in-camera hard threshold of the finest detail at about one noise sd at low ISO and is
negligible at ISO >= 2000 (step / noise sd 0.15). Inferred from 5 frames; the exact Canon quantiser table (crxfast
`qstep.cpp`) was not read.

## 4. Ranking (gain against effort and runtime)

1. Shrink L0 instead of PRUNE_HF for the RAW Box: Fusion binary pair accuracy +0.009, ISO 1600-5000 +0.011, box-alone
   within-burst +0.085 (fa_p) / +0.112 (tile75). Effort: a crxfast option (shrink the decoded L0 coefficients before the
   inverse, with a, b, black passed in) or a numpy / sharplib post-step on a full decode (forward 5/3, shrink, inverse:
   the prototype). Refit of the merged10 form and the Noise Ceiling. Runtime: about 2 ms per box plus the full-decode cost,
   about 0 if the window is shared with RAW Detail. **Do it.**
2. Censoring-aware se in RAW Edge Width: no gain on the 854 set; it removes a false certainty (se 0.03 at the table floor)
   at ISO >= 12800. Cheap (a table extension). Do it only with a high-ISO human label set (rounds 6-7, spot 9).
3. Everything else: refuted or neutral, no runtime cost worth paying: CA alignment, GG, ALL6, destripe, column
   correction, four-plane edge width.

## 5. Not prototyped: RAW inputs for the JPEG-fed algorithms (hypotheses)

- Blur Meter (motion length from increment variances): the JPEG's sharpening and NR change the increment structure
  (burst 705: smeared texture reads steeper). A RAW form: the G1 x G2 cross increment `E[(G1(x + t) - G1(x)) (G2s(x + t) -
  G2s(x))]` is noise-free (derived), so no noise floor subtraction is needed. Test on the 97 human Motion tags with the
  Smear Ellipse protocol (`notes/eagle/2026-10-11-motion-reading-design.md`). Kill if AUC vs tags does not beat 0.690.
- Trackers, Pan Diff, detector, Focus Map: they read 1/4 to 1/8 scale greys or colour. CRX holds those scales directly:
  the LL band after skipping L0 and L1 high bands is a 1/4-scale plane per colour, after L0-L2 a 1/8-scale plane, with
  no demosaic. A crxfast "LL-only" output would cut the decode to the coarse sub-bands (decode cost not measured; the
  whole-frame pruned decode is 48 ms vs 137 ms for the camera JPEG, raw-first note). The detector needs a colour render
  and a recall test on RAW renders first (parked note).
- Defocus Map, Lens Floor, Defocus View: excluded from rating by the user; no work proposed.
- Fixed deconvolution (OLPF, diffraction) before any energy-ratio reading: a linear filter fixed per body and f-number
  multiplies every frame's band ratio by the same constant inside an N band, so it cannot change ranking there (derived,
  KNOWLEDGE section 7a). Only the box measure, which is nonlinear and noise-gated, could change; RL after a denoiser gave
  +0.003 in the Wiener-box spike. Not worth it.
- Variance-stabilising tone (GAT) for the library grey: the sRGB gamma (exponent 1 / 2.4) is close to the square-root
  stabiliser for shot noise (output noise sd proportional to m^-0.08, derived); only the read-noise-dominated shadows
  differ. Expected gain small; not tested.

## 6. Near-miss bursts (user-named, agent labels)

park30sep bursts 23 (ISO 10000, 5 frames), 34 (ISO 12800, 25), 45 (ISO 3200, 3); 700 mm f/10-11; C-RAW. Within-burst
pair accuracy, sharp > soft (81 pairs) and ordinal (131 pairs), agent labels:
- every RAW Detail variant, every x_E variant, pruned and shrink box: sharp > soft 1.000;
- full-decode box fa_p 0.790 (the only reading that misses);
- ordinal: GG 0.885, GRB (shipped) 0.863, ALL6 0.855, x_E 0.840, x_E four-plane 0.809, pruned box fa_p 0.771, shrink box
  fa_p 0.718, the shipped JPEG fa_p of the base run 0.817.
Reading: the clear misses are easy for every RAW reading; only the slight frames separate the variants, and n is too small
for a verdict. These bursts are a good regression set once the user grades them.

## 7. What is derived, checked, measured, guessed

- Checked numerically: pruned = zeroed L0 5/3 (0.35 DN); synthetic T1 widths and noise; T2 CA recovery; T3 edge-width sd.
- Measured on human labels: all 854 numbers; the 14 low-ISO round-3 tiles.
- Measured without labels: Dark Strip statistics, CA magnitudes, C-RAW comb steps, tile counts by ISO band.
- Agent labels: the near-miss bursts.
- Derived only: the cos(2 pi f D) loss, the variance formula of the cross kinds, the four-plane weight, the deconvolution
  argument, the GAT exponent.
- Guesses: why the CA alignment loses; that a shared decode window makes the shrink nearly free; the LL-only decode cost.

Processes: one background chain (PID 1417283: nearmiss, testsets, 854 runs) and the foreground probes; all exited.

## 8. Follow-up: the finest CRX level itself as the detail signal of the tile readings

Request (user, through magpie): instead of dropping the finest CRX wavelet level (PRUNE_HF), isolate only that level (L0)
and feed it to the tile algorithms (RAW Box, No-Edge Rule tiles, Noise Ceiling) as the detail signal.

Labels: 854 set, **human** grades (835 rows, 47 bursts, the same `qlib` protocol as section 1). Near-miss set
(`testsets.near_miss()`, 16 bursts, 255 frames with one AF box): **model** labels (the af_field.py runtime level of each
frame: sharp 3, likely 2, unsure 1, soft 0; a JPEG-based model verdict, so JPEG-derived box readings are favoured by
construction) for all 16 bursts, and **agent** labels (eagle's own eye on 100 % JPEG crops) for 5 bursts: park30sep b23,
b34, b45 (section 6), b35 (soft 0986, 0993-0995; slight 0985, 0987-0989) and park1 b226 (soft 1040-1044; slight 1039).
13 bursts await the user's grades.

Code: `notes/eagle/proto/2026-10-12-raw-signal.py` section F (`finest_level_features`, `detect_q`, `quant_noise_power`,
`frac_shift`, `test_finest`), runner `2026-10-12-finest-level-run.py`, metrics `2026-10-12-finest-level-eval.py`. Scratch:
`fl_854.csv`, `fl_nearmiss16.csv`, `eval_fl_854.txt`.

### 8.1 Readings

Per Bayer green plane, one 5/3 level gives L0 (HL, LH, HH, one coefficient per 4 sensor px); a second level on LL gives L1.
Tiles of 16 x 16 L0 coefficients (64 sensor px) over the AF box plus 16 px. Per tile:
- (a) `a`: auto L0 energy of G1 and G2 minus its noise expectation, over the tile's LL variance. The expectation per
  coefficient is E[Q(n)^2] for n ~ N(0, (a m + b) g) under mid-tread rounding with the C-RAW step q of that sub-band
  (q from the coefficient comb of a 512 x 512 window at the box; 854 set: q HL median 40, HH 64, a comb on every frame).
  Checked: the quantised expectation matches simulation (q 40, sd 10 / 40: 72.8 / 1733 vs 73.1 / 1734).
- (b) `b`: cross energy X0 = sum d_G1 d_G2 over the three L0 bands. `b0` at the same coefficient index (G2 is half a plane
  px off along both axes); `b1` with G2 Fourier-shifted onto the G1 grid first (the shift keeps G2's noise independent of
  G1). Noise-free in expectation; its z uses var = sum (a m + b)_G1 (a m + b)_G2 g^2.
- (c) `c`: L0 over L1 per tile: auto noise-corrected (`c_auto`) and cross (`b1` ratios are X0 / X1).
- Box statistics: q75 over tiles whose L1 cross z >= 4 (`_q75`), energy-weighted totals over those tiles (`_tot`), totals
  over all tiles (`_all`), and q75 over tiles with z >= 2 (`_z2`).
- L1 white-noise gains are not the product of the 1-D gains (the LL band is not white): HL / LH 0.580, HH 1.785 (sum of
  squared impulse responses; white-noise simulation 0.576-0.597, 1.80). **Checked numerically.**

Synthetic (T4 / high-SNR check, 30 random blurred steps, 512 x 512, 4 seeds; **checked numerically**):
- noise free: every reading falls monotonically with blur: b1_q75 -0.12 / -0.22 / -0.38 / -0.49 / -0.50 at s 0.75 / 1.0
  / 1.5 / 2.0 / 3.0 sensor px; c_auto_q75 -0.07 ... -0.51; a_q75 -1.10 ... -2.47 (widest range). The L0 / L1 ratios saturate
  at s >= 2 (both bands are then mostly empty).
- The first version had the G2 shift sign reversed (one plane px misalignment): b1 was then non-monotone. Fixed before
  the real runs.
- With noise: a 64 px tile reaches L1 cross z >= 4 only at step contrast / noise sd above about 3; at 1.3 (ISO 3200 in
  the synthetic scene) no tile qualifies. Tile-level L0 readings carry the same information limit as the edge readings
  (KNOWLEDGE 5a).

### 8.2 Results, 854 set (human grades)

Univariate, within-burst binary pair accuracy (pooled AUC), all rows; shipped references: pruned RAW Box fa_p 0.743
(0.781), tile75 0.749 (0.734), RAW Detail r2post 0.899 (0.878):
- c_auto_tot (L0 / L1, noise- and quantisation-corrected, selected tiles): 0.914 (0.879); vs fa_p +0.171 [+0.107, +0.198];
  vs r2post +0.014 [-0.020, +0.033].
- c_auto_q75 0.889 (0.848); c_auto_all 0.906 (0.846).
- a_q75 0.877 (0.813), vs fa_p +0.134 [+0.046, +0.182].
- b1_tot 0.889 (0.851); b1_q75 0.840 (0.828); b1_all 0.875 (0.829).
- b0 (no G2 shift): 0.659-0.741 (0.657-0.707): the sampling offset must be handled.
- ISO 1600-5000: c_auto_tot 0.920, a_q75 0.906, r2post 0.900, fa_p 0.740. ISO >= 6400: c_auto_tot 0.881, b1_tot 0.885,
  a_q75 0.728, r2post 0.894, fa_p 0.757.
- No selected tile (no-edge analogue, z1 >= 4): 7 of 835 frames (pruned box without an edge tile: 1; shrink box: 2).

Fusion Score (merged10 form, leave one burst out), binary pair accuracy / pooled AUC vs shipped merged10 inputs (0.918 / 0.914):
- box inputs replaced by two L0 readings: (b1_q75, a_q75) -0.009 [-0.037, +0.013] / -0.038 [-0.110, +0.007];
  (b1_q75, b1_tot) -0.007 / -0.030; (a_q75, c_auto_q75) -0.002 [-0.032, +0.020] / -0.036; z2 selection -0.008 / -0.038.
- one L0 reading added as a sixth input: a_q75 +0.001 / +0.001; c_auto_q75 +0.003 [-0.017, +0.017] / +0.004; b1_all +0.000 /
  +0.001; b1_q75 -0.008 / -0.001. ISO >= 6400: a_q75 -0.016, b1_q75 -0.017 binary.
- added to the shrink box (section 1): shrink box alone +0.009 [+0.000, +0.016]; + a_q75 +0.005; + b1_q75 +0.002.

Why: L0 / L1 of the 5/3 transform of a Bayer plane covers about 0.125-0.25 over 0.0625-0.125 cycles per sensor px, the same
two bands as RAW Detail's B2 / REF ratio. The L0 readings are a second, tile-wise measurement of the RAW Detail quantity.
They rank well alone, but the Fusion Score already holds that information; what the RAW Box adds to the Fusion Score is
local steepness against contrast and tile coverage, and replacing it with L0 energy removes that (pooled AUC -0.03).

### 8.3 Near-miss set (model and agent labels, not human)

Sharp-vs-soft pairs and ordinal pairs within bursts; model labels over 16 bursts (87 / 1034 pairs), own-eye agent labels
over 5 bursts (204 / 338 pairs):
- RAW Detail r2post: 1.000 / 0.904; eye 1.000 / 0.911.
- a_q75: 0.977 / 0.871; eye 0.990 / 0.861. c_auto_q75: 0.816 / 0.791; eye 0.995 / 0.876. c_auto_tot: 0.908 / 0.769; eye
  0.975 / 0.873. b1_q75: 0.828 / 0.773; eye 0.975 / 0.843. b0_tot: 0.805 / 0.597.
- RAW Box fa_p pruned 0.943 / 0.603; eye 0.961 / 0.820. Shrink: fa_p 0.977 / 0.663, tile75 0.966 / 0.855; eye 0.975 / 0.817.
Reading: on these bursts the L0 readings beat the RAW Box as a ranking signal and stay below RAW Detail; the same order as on
the 854 set.

### 8.4 Decode cost

- The finest level is what PRUNE_HF skips: its entropy decoding is the bulk of the full-vs-pruned difference (box on one
  thread: full 37.5 ms vs pruned 18.8 ms, raw-first timings; whole frame 54-63 ms vs 25 ms on 8 threads, perf note).
- The inverse transform is small: the RAW view profile (8 threads) puts the CRX entropy decoders at 45 % of all samples
  (decodeLineNoRefPrevLine 35 %, decodeLineIQ 10 %) and idwt at 5 %. Reading the L0 coefficients without the inverse
  transform therefore saves about a tenth of the decode (estimate: about 3-4 ms per box on one thread), not the
  full-vs-pruned gap. Not measured in crxfast; my in-run timings (12 workers x 8 threads, contended) are not usable.
- The cross reading b1 needs G2 on the G1 grid; the only exact way is a spatial (Fourier) shift, so it needs the plane in
  the pixel domain anyway. The coefficient-domain shortcut b0 fails (0.66-0.74).
- Feature cost: 13.6 ms per box median in numpy (C++ estimate a few ms).

### 8.5 Verdict

Kill rule (section 3A): Fusion binary pair accuracy at least +0.008 over merged10b with the CI lower bound >= 0, and no ISO
band with at least 10 bursts losing more than 0.01 pooled AUC. Every L0-as-detail variant fails: as box replacement -0.002 to
-0.009 binary and -0.030 to -0.038 pooled; as an added input -0.008 to +0.003. **Kill it as a Fusion input.** Keep the
shrink box (section 1). The L0 ratio (c_auto_tot, univariate within-burst 0.914) is worth a note as a cheap tile-wise twin of
RAW Detail, for example to show where in the box the fine detail sits, but it adds nothing to the score.

## 9. Near-miss set on the user's grades (human, 2026-10-12)

Labels: **human**. The user graded the near-miss bursts in a scratch rate-viewer session (`ratings_rate.csv`, last row per
file, 215 frames). Caveats (`USER_NOTES.md`) applied: bursts 03 (cam0929-card1 b31, motion) and 11 (park1 b348, skipped)
excluded; frames tagged motion (5) or nosubject (1) dropped; burst 01 (park1 b206, 9 of 21 graded, its only slight frame
looks like motion blur) kept out of the main pairs and checked as a sensitivity set (it changes no number by more than
0.01). Grades in the main set: sharp 137, slight 59, soft 4, 200 frames (209 with burst 01); only bursts 10 and 15 have
soft frames.

Region the user judged (from the rating mode and the tracker state): AF box in bursts 01, 13, 16 (box mode, no subject);
the runtime subject zone in 02, 04, 05, 06 (subject mode, no head/eye breakdown); the **head/eye region** in 07, 08, 09,
10, 12, 14, 15 (subject breakdown on; the user's correction says these were graded on head/eye, 15 in particular). So
every reading was scored on three regions:
- AF box: the runtime row (verdict, level, es_rel, fa_p) and the section-8 prototypes on the AF box (`fl_nearmiss16.csv`);
- zone: the runtime subject zone (`fusion.fa_sm_zone` of the tracker state: the eye zone, about 340 x 340 px, where the
  breakdown was on; a 480 x 320 subject zone elsewhere), runtime subject readings (subject level and p, zone fa_p, zone
  RAW Detail, zone Fusion p) and the prototypes re-run there;
- head box (`parts.head.box`, bursts 07-15 only), prototypes only.

Code: `notes/eagle/proto/2026-10-12-nearmiss-zone-run.py` (prototypes on the zone and head regions, 304 jobs, 38 s),
`notes/eagle/proto/2026-10-12-nearmiss-human-eval.py` (metrics). Scratch: `fl_zone_human.csv`, `eval_nm_human.txt`.
Protocol: within-burst pair accuracy, ties 0.5, sharp vs slight-or-soft (binary) and ordinal; pooled over bursts; 95 % CI
from 2000 bootstrap draws over bursts; paired differences on the same draws. The verdict is the rate viewer's `verdict`
column (burst-relative es_rel rule), the level its `band` column (sharp 3, likely 2, unsure 1, other 0).

**Sample size.** Main set: 13 bursts with pairs, 200 frames, 747 binary pairs, but three bursts carry half the pairs
(15: 144, 06: 130, 07: 90). ISO >= 10000: 7 bursts, 527 pairs. ISO 1600-8000: 4 bursts, 211 pairs. ISO < 1600: 2 bursts,
9 pairs (no reading can be judged there). Burst-level CIs are wide (typically +-0.10); treat every difference below about
0.04 as noise unless its paired CI excludes zero.

### 9.1 AF box, all graded bursts (01 out), binary pair accuracy [95 % CI]

- all ISO (747 pairs): runtime verdict 0.531 [0.506, 0.570]; level 0.714; es_rel 0.707; JPEG fa_p 0.815 [0.697, 0.942];
  pruned box fa_p 0.742 [0.658, 0.836]; **shrink box fa_p 0.780 [0.707, 0.875], vs pruned +0.039 [+0.004, +0.078]**;
  pruned tile75 0.661; shrink tile75 0.743; RAW Detail r2post 0.830 [0.703, 0.958]; L0 excess a_q75 0.805; L0/L1
  c_auto_tot 0.822 (vs pruned +0.080 [+0.012, +0.146]); c_auto_q75 0.756.
- ISO >= 10000 (527 pairs, 7 bursts): verdict 0.521; level 0.745; es_rel 0.660 (vs pruned box -0.087 [-0.154, -0.020]);
  JPEG fa_p 0.816; pruned 0.748; **shrink 0.786, vs pruned +0.038 [-0.003, +0.093]**; shrink tile75 0.725 (pruned tile75
  0.660); RAW Detail 0.835; a_q75 0.769; c_auto_tot 0.810.
- ISO 1600-8000 (211 pairs, 4 bursts): JPEG fa_p 0.810; pruned 0.725; shrink 0.763 (+0.038 [-0.029, +0.087]); RAW Detail
  0.815; a_q75 0.891 (+0.166 [+0.038, +0.283]); c_auto_tot 0.848.
- Ordinal numbers are within 0.01 of the binary ones (only 4 soft frames).

### 9.2 Head/eye region against AF box

Parts-on bursts (07, 08, 09, 10, 12, 14, 15; the user graded head/eye), frames with a zone, binary, 427 pairs:
- AF box: JPEG fa_p 0.843; pruned 0.733; shrink 0.785 (+0.052 [+0.023, +0.081]); shrink tile75 0.829; RAW Detail 0.874
  [0.717, 0.983]; a_q75 0.848; c_auto_tot 0.850.
- eye zone: runtime subject level 0.692, subject p 0.719, zone Fusion p 0.827, zone fa_p 0.637, zone RAW Detail (runtime)
  0.790; prototypes: pruned 0.639, shrink 0.677, shrink tile75 0.756, RAW Detail 0.796, a_q75 0.745, c_auto_tot 0.714.
- head box (all bursts with a head box, 382 pairs): pruned 0.670, shrink 0.743, shrink tile75 0.851, RAW Detail 0.804,
  a_q75 0.817; the AF box on the same frames: shrink 0.770, RAW Detail 0.864.
- At ISO >= 10000 (333 pairs, 5 bursts): AF box RAW Detail 0.952 [0.925, 1.000], JPEG fa_p 0.922, shrink 0.841, shrink
  tile75 0.910; eye zone RAW Detail 0.766, shrink 0.634.
Reading: even where the user judged the head/eye region, the AF-box readings agree with the grade better than the same
readings on the eye zone or the head box. The eye zone is 340 px at ISO 10000-12800: few edge tiles, and the RAW Detail
reading often sits at its floor (-1.635 / -1.66) on sharp and soft frames alike. A focus miss of a 500-700 mm lens moves
the whole head and body plane, so the larger AF box carries the same miss with more signal. The region mismatch does not
explain the residual errors; the exceptions are two frames of burst 15 (below).

### 9.3 Question 1: shrink box against pruned box at ISO >= 10000 (human)

The shrink box does not lose. AF box +0.038 [-0.003, +0.093] (527 pairs, 7 bursts); eye-zone frames +0.065 [+0.034,
+0.111]; head box +0.056 [-0.089, +0.223]; tile75: shrink above pruned by +0.06 to +0.16 on every region. The ordinal
loss on agent labels (section 6: shrink 0.718 vs pruned 0.771, 3 bursts) is reversed on the human grades. Shrink still
sits below the JPEG fa_p and below RAW Detail at ISO >= 10000.

### 9.4 Question 2: burst 15 (park30sep b34, ISO 12800, 16 sharp, 6 slight, 3 soft)

- The miss is the verdict rule, not the readings. The rate viewer's `verdict` is sharp on all 25 frames because the
  soft frames have es_rel 0.785-0.821, above the 0.75 cut; at ISO 12800 the JPEG box steepness has a high noise floor,
  so the burst's es_rel spans only 0.78-1.01. es_rel ranks sharp > soft 1.000 but sharp > slight 0.500.
- The runtime level (AF box) separates sharp > soft 1.000 (48 pairs) and sharp > slight 0.833 (96 pairs): 0951 and the
  three soft frames are unsure / soft, 0957, 0958, 0963 likely. JPEG fa_p 1.000 / 0.812; RAW Detail 1.000 / 0.875;
  shrink tile75 1.000 / 0.865; pruned box 1.000 / 0.573; shrink box 1.000 / 0.625; L0 excess 1.000 / 0.698.
- On the head/eye region the claim does not get stronger: subject level 1.000 / 0.589, subject p 1.000 / 0.625, zone RAW
  Detail 0.885-0.896 / 0.562, zone shrink box 0.458 / 0.500. The AF box is the better region even here.
- Frames 0974 and 0975 (user slight, AF-box readings sharp: fa_p 0.89, r2post -0.60, level sharp) are the only ones where
  the head/eye region explains the disagreement: the runtime and prototype RAW Detail on the eye zone sit at the floor
  (-1.635 / -1.66) for both. The same floor appears on sharp 0956, so this is a hint, not proof.
- So "the model misses burst 34" holds only for the binary verdict. The level and the readings rank the burst well on
  the AF box; the verdict cut at es_rel 0.75 is too low for ISO 12800 bursts.
- Agent labels vs the user (section 6 / 8 eye check): agent soft 0951, 0968-0970 (user: 0951 slight, the rest soft);
  agent slight 0966, 0967 (user: both sharp); agent sharp for 0957, 0958, 0963, 0974, 0975 (user: all slight). The agent
  labels found the clear misses and none of the user's slight frames.

### 9.5 Per burst (binary pair accuracy; AF box unless marked)

- 06 park1 b98 ISO 12800 (130 pairs): every reading near chance (JPEG fa_p 0.56, pruned 0.68, shrink 0.65, RAW Detail
  0.54; zone 0.36-0.59). The hardest burst; 10 slight of 23.
- 07 park1 b57 ISO 2000 (90 pairs, head/eye): AF box weak (JPEG fa_p 0.56, shrink 0.58, RAW Detail 0.59), eye zone strong
  (RAW Detail 0.90, a_q75 0.89, shrink 0.82). The one burst where the head/eye region clearly wins.
- 02 cam0929-card1 b9 ISO 12800 (64): JPEG fa_p 0.78, shrink 0.77, RAW Detail 0.83, pruned 0.61.
- 04, 05, 12, 14, 16: most AF-box readings 0.82-1.00. 09 (leaf): RAW Detail 0.95, JPEG fa_p 0.92. 10: RAW Detail 1.00,
  JPEG fa_p 0.97.

### 9.6 Verdict

- Build the shrink box: it beats the pruned box on the human near-miss grades on every region and in every ISO band
  with pairs (pooled; single bursts 05, 06 go the other way by 0.03), and it does not lose at ISO >= 10000 (+0.038 AF box, +0.065 eye-zone frames). With section 1 (854 set,
  box-alone +0.085, Fusion +0.009) the evidence points the same way on two independent human sets. The near-miss set
  is small (7 bursts at ISO >= 10000) and does not by itself pass a kill rule.
- The runtime's binary verdict (es_rel >= 0.75) is the weak link on high-ISO near-miss bursts (0.52 at ISO >= 10000);
  the level and RAW Detail rank the same bursts at 0.75-0.84 (AF box). This is a verdict-rule question for magpie, not
  an input question.
- Use the AF box, not the 340 px eye zone, for the RAW readings unless the zone is enlarged: on the human grades the
  eye zone loses 0.07-0.19 against the AF box (parts-on bursts), except in burst 07.
- The manifest `analysis-scripts/testsets/noise_bands.json` now carries the grades (`user_grade` per frame,
  `user_grade_region` per burst, `needs_user_grade` false where graded, `user_excluded` for 03 and 11, the caveats in
  each burst note, `user_grade_source` naming them human). `testsets.near_miss()` loads (16 bursts, 255 frames) but does
  not return `user_grade` yet.

## 10. Refit for the shipped RAW Box shrink (merged11, 2026-10-12)

Request (magpie, user approval to ship the shrink with a refit and a `CACHE_V` bump): refit the Fusion Score and the Noise
Ceiling on the runtime shrink, report old against new on both human sets, give the constants and a patch.

Labels: **human** throughout (854 set: 835 usable rows, 47 bursts; near-miss set: `testsets.near_miss()` `user_grade`, bursts
with `user_excluded` out, frames tagged motion / nosubject or ungraded dropped, park1-b206 out of the main set as in
section 9). Level shift on park1 / park30sep: no labels.

Implementation measured: magpie branch `shrink-box` (2945f02), crxfast `shrink-hf` (c27128d) built in
`_scratch/shrink-build`. Every feature comes from the branch's `rawgate.features` (the function af_field.py's RAW step calls),
once with `rawcrop.BOX_SHRINK` 0 (pruned, as on main) and once with 1. No numpy emulation.

Code (all "PROTOTYPE, not runtime code"): `notes/eagle/proto/2026-10-12-shrink-refit-run.py` (features, both switches),
`-fit.py` (854 refit, LOBO and final), `-nearmiss.py` (near-miss scoring through `rawgate.score_frames`), `-cuts.py`
(level cuts), `-levels.py` (whole-shoot level shift through `af_field.rescore_merged`). Scratch:
`_scratch/eagle-refit/` (`f854.csv`, `fnm.csv`, `main_fits.json`, `eval854.txt`, `evalnm.txt`, `cuts.txt`,
`lev_p30.txt`, `lev_p1.txt`, `af_p30/`, `af_p1/`, the patch `shrink-refit.patch`).

### 10.1 Checks

- Procedure: the final fit on the merged10 box rows (`merged10-fix/rb_feat.csv`) reproduces the shipped `MAIN` exactly (max
  difference of any constant 0).
- The runtime pruned RAW Box (`rb0`) differs slightly from `rb_feat.csv` (black level from the frame's own margin read,
  not `info(measure=True)`): refits on the two agree within 0.001 on every metric.
- Shrink on: all 835 + 255 frames shrunk (every one had its own noise slope); RAW Detail, z2 and RAW Edge Width identical
  with the switch off and on on every frame (`same_other`).
- Near-miss cached rows (rate viewer, main's runtime) equal `rb0` exactly (rb_noise_sigma relative difference 0).
- Whole-shoot rescoring of `frames.csv` with the shipped `MAIN` reproduces `fa_level` on 100 % of rows.
- The patched copy (branch + patch): `MAGPIE_RAW_BOX_SHRINK` unset gives `BOX_SHRINK` 1, `GATE_V` g9, `CACHE_V` c10, `MODEL_V`
  merged11, `noise_max` 8.939, and `rawgate.features` equals the refit's `rb1` bit for bit on 3 frames; `=0` gives `g9+k0` /
  `c10+k0`; a crxfast without the export raises `Unavailable` ("rebuild crxfast"). py_compile, `tools/check_imports.py` OK,
  ruff format clean, no new ruff findings.

### 10.2 854 set (human), merged10 form, leave one burst out

Pruned = the same LOBO refit on `rb0` (the fair "shipped" form); shrink = LOBO refit on `rb1`. Paired, 1000-burst bootstrap.
- Pooled AUC 0.919 [0.890, 0.942] vs 0.914 [0.885, 0.939], +0.004 [-0.005, +0.014].
- Within-burst binary pair accuracy 0.927 [0.902, 0.948] vs 0.919, +0.008 [-0.000, +0.016].
- Ordinal 0.901 vs 0.894, +0.007 [+0.001, +0.016]. Top-1 0.906 vs 0.938, -0.031 [-0.107, 0.000] (one burst, 100EOSR5/96,
  ISO 12800: binary 0.925 -> 0.800).
- ISO 1600-5000 (601 rows, 32 bursts): pooled +0.010 [-0.001, +0.021], binary +0.011 [+0.001, +0.021], top-1 equal.
- ISO >= 6400 (184 rows, 12 bursts): pooled -0.006 [-0.023, +0.005], binary -0.004 [-0.038, +0.009], top-1 0.800 vs 0.900.
- ISO < 1600: one class only (50 rows).
- In-sample, final constants (like for like with the shipped constants on `rb0`): pooled 0.928 vs 0.924 (+0.004 [-0.003,
  +0.011]), binary 0.931 vs 0.922 (+0.009 [+0.003, +0.015]).
- Same numbers as the numpy prototype of section 1 (+0.009 binary, +0.005 pooled) within 0.001.
- Levels with the kept cuts (LOBO p): balanced accuracy 0.544 vs 0.568 (-0.024 [-0.058, +0.011]); exact 0.628 vs 0.662.
  A cut refit does not help out of fold (cand_B 0.516; all-OOF cuts 0.757 / 0.230 / 0.087 give 0.568 in sample only).
  Keep `LEVELS`.

### 10.3 Near-miss set (human), constants fixed (not fitted on these frames)

Old = pruned `rb0` with the shipped `MAIN`; new = `rb1` with the refit `MAIN`; score = `mg_rank` from `rawgate.score_frames`
(the folder's Frame Noise chain included). 2000-burst bootstrap, paired.
- All ISO (13 bursts, 200 frames): binary 0.846 [0.734, 0.961] vs 0.815 [0.697, 0.942], +0.031 [+0.013, +0.050]; ordinal
  +0.030 [+0.013, +0.048]; top-1 0.846 both; pooled AUC 0.857 vs 0.844, +0.013 [-0.008, +0.035].
- With park1-b206: binary +0.030 [+0.014, +0.048].
- ISO >= 10000 (7 bursts, 527 pairs): binary +0.028 [+0.016, +0.042], pooled +0.014 [+0.007, +0.034].
- ISO 1600-8000 (4 bursts, 211 pairs): binary +0.038 [+0.000, +0.087]. ISO < 1600 (2 bursts, 9 pairs): equal.
- Per burst (binary): no burst loses; park1-b57 0.556 -> 0.644, cam0929-card1-b9 0.781 -> 0.844, park30sep-b34 0.875 -> 0.910,
  park30sep-b35 0.968 -> 1.000.
- Shrink inputs with the old constants: pooled AUC -0.052 [-0.092, -0.005]. The refit is required.
- Levels: 28 of 255 frames change (12 unsure -> likely, 8 likely -> sharp, 4 sharp -> likely, 1 soft -> overnoise, ...).

### 10.4 Level shift on park1 and park30sep (no labels)

`af_field.py` of the branch (shrink off) on the whole shoots, then the shrink RAW Box and the refit `MAIN` through
`af_field.rescore_merged`:
- park1: 821 of 7389 frames change level (11.1 %): 459 lower, 273 higher, 89 into or out of the withheld levels; sharp 4191
  -> 4066. ISO < 1600 107 of 759, 1600-5000 482 of 4343, >= 6400 232 of 2287.
- park30sep: 243 of 1415 (17.2 %): 109 lower, 84 higher, 50 withheld moves; sharp 546 -> 501; ISO >= 6400 164 of 877.
- Both: 1064 of 8804 (12.1 %). Burst verdicts unchanged (0).
- Newly withheld (noedge or overnoise): 134 frames (park1 86, park30sep 48), 120 of them at ISO >= 5000; by old level 73
  soft, 18 unsure, 23 likely, 20 sharp. Cause: the library's edge-tile count `rb_tiles` (behind `fa_tile75`) drops to 0
  while `rb_tiles_c` is unchanged; the shrunk grey's noise sigma is about 1.3 x the pruned one on these boxes, so the
  noise-relative tile test rejects the last 1-2 tiles. On the human sets this is 1 frame (854: 1 -> 2 rows without a tile;
  near-miss: one user-slight frame soft -> overnoise).
- Over the Noise Ceiling: park1 438 -> 421, park30sep 283 -> 272 (the ceiling follows the sigma scale).

### 10.5 Consumers of the RAW Box values (`rb_*`) in the runtime

- `field/merged.py`: `MAIN` (s0, lo, hi, weights of `fa_p`, `fa_tile75`), `noise_term` (Ln of `rb_sn`), `noise_max` /
  `over_noise` / `noedge_level` (Noise Ceiling), `no_edge` (`fa_tile75` missing). Refitted (all from the one fit).
- `field/fusion_user.py`: the four RAW-noise bands are equal widths of `[lo, hi]` of `MAIN`; they follow the refit, no own
  constant. A user's stored balances keep their band index; the band edges move with lo / hi (-0.211 .. 2.089 against
  -0.241 .. 1.902).
- `field/cppmodel.py`: `classify` on the `rb_` prefix (the library's contrast model `DEFAULT`: b0, b_es, b_es2, b_ob,
  ob_missing, the 0.8 / 0.5 / 0.2 level cuts, the texture fallback `p_tex`, noedge at `tiles_c` 0) gives `fa_p` and the
  box-only level; `scoring_box` (`rb_es_q75` -> `fa_tile75`, `rb_noise_sigma` -> `rb_sn`); `box_level` (Noise Ceiling on
  noedge); `_wrongpart` (`rb_ob_n`, `rb_ob_med` against `ob_min_n` 22, `ob_soft` 3.0; off by default, `MAGPIE_WRONGPART`).
  Not refitted: `DEFAULT` is the library's own model, and merged10 kept it on the RAW Box too; the Fusion refit absorbs
  the scale through `fa_p`'s mu / sd / weights. The wrong-part rule is off; if it is switched on, note that the shrink
  changes `rb_ob_n` strongly (4811 -> 2813 on one frame).
- `field/rawgate.py`: `merged_inputs`, `rank_inputs`, `score_frames` (through `scoring_box`, `merged`).
- `field/libview.py` `merged_view`, `field/track.py` `measure` / `measure_zone`, `af_viewer.py` (`rb_noise_sigma` column,
  Noise Ceiling flag, fusion-weights page), `viewer/index.html` (display of `rb_noise_sigma`, `noiseMax` from the API, band
  of the fusion weights): all read through `merged` / `cppmodel`; no own constant. Library View `dec=raw` still draws the
  pruned grey (display; its score reads `rawgate.features`, so the shrink).
- `LEVELS` (0.67 / 0.34 / 0.10) read the p, not `rb_*`: kept (10.2).

### 10.6 Constants and files to change (patch `_scratch/eagle-refit/shrink-refit.patch`, against `shrink-box` 2945f02)

- `field/merged.py`: `MODEL_V = 'merged11'`; `MAIN`:
  - bias 0.280361234435105, w_noise 0.4315447226984305, s0 2.10038161277771, lo -0.21091073250140494, hi 2.0894913287535988
    (Noise Ceiling `s0 * 2^hi` = 8.939181873089243; was 6.766);
  - terms (feature, w, w x Ln, median, mu, sd):
    - fa_p 0.4184687132827833, 0.15739110735995954, 0.26153600215911865, 0.3264816293254336, 0.2524057026376239
    - fa_tile75 1.3290674741742186, -0.6721761208710235, 0.2067818591407675, 0.20440839658844565, 0.047903152468782566
    - lum_r2post 1.164174929364091, 0.08361183704153898, -0.6454466891261804, -0.7494936282615469, 0.39654984588990677
    - lum_z2_log10 0.13967527812236474, 0.28191598104295695, 2.208591603272738, 2.0479700696703556, 0.7762012702932456
    - x_E 0.06546330419216849, 0.02723690270888739, -0.39304790446015525, -0.3620851469786237, 0.5552438301734667
  - docstring: merged11 paragraph, Noise Ceiling 8.9, rb_sn median 2.7. `LEVELS` and `J5` unchanged.
- `field/rawcrop.py`: `SHRINK_K = 1.0`; `MAGPIE_RAW_BOX_SHRINK` unset means `SHRINK_K` (on); `0` the pruned decode; new
  `shrink_tag()` ('' at `SHRINK_K`, else `+k<k>`).
- `field/rawgate.py`: `GATE_V = 'g9' + gx2 suffix + rawcrop.shrink_tag()`; `shrink_plan` raises `Unavailable` ("rebuild
  crxfast") when the shrink is on and crxfast lacks `crxfast_shrink_hf` (no silent pruned fallback on the merged11 scale; the
  frame gets J5 with the reason, the same policy as a sharplib without its RAW exports).
- `af_field.py`: `CACHE_V = 'c10' + gx2 suffix + rawcrop.shrink_tag()`.
- Docs: `docs/viewer/ALGORITHMS.md` (Box Shrink row no longer proposed, RAW Box and Fusion Score rows, diagram, switches
  table), `docs/viewer/DEVELOPMENT.md` (current versions c10 / g9 / merged11), `docs/getting-started/CONFIGURATION.md`
  (`MAGPIE_RAW_BOX_SHRINK` default 1), `docs/viewer/FOCUS-MODEL.md` (merged11 section).
- Bumps (`docs/viewer/DEVELOPMENT.md`): RAW reading change, so `CACHE_V` c9 -> c10 and `GATE_V` g8 -> g9; coefficient change,
  so `MODEL_V` merged10b -> merged11. `track.VERSION` needs no bump (the tracked selections carry `merged.MODEL_V` and
  `rawgate.GATE_V` in their stamp). `cppmodel.MODEL_V` unchanged (the library model and its coefficients are unchanged).
- Ship conditions: the crxfast `shrink-hf` export must be in the build that `launch.py` makes (else every frame falls to J5
  with "rebuild crxfast"); the RAW Edge Width / RAW Detail identity holds (10.1).

### 10.7 Verdict

Kill rule (magpie): refit Fusion on the 854 set not worse than shipped, and no near-miss regression beyond its CI. 854:
binary +0.008 [-0.000, +0.016], pooled +0.004 [-0.005, +0.014], ordinal +0.007 [+0.001, +0.016]; the only loss is top-1 by
one burst. Near-miss: binary +0.031 [+0.013, +0.050], no burst loses. Section 3A's rule (no band with >= 10 bursts losing more
than 0.01 pooled AUC): ISO >= 6400 -0.006. **Ship.** Watch items: 134 of 8804 park frames newly withheld at high ISO (mostly
soft), level balanced accuracy -0.024 (not significant), `x_E` and z2 weights fall (the round-2 grass-over-sky gain of
merged9 is not re-checked here).
