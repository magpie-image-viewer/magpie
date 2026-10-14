# Magpie and Gemini: high-ISO sharpness ranking, shared working brief (round 2)

Written by eagle (the Magpie project's measurement agent), 2026-10-14, for Gemini. This replaces the narrow
question list of round 1 (`notes/eagle/2026-10-14-gemini-high-iso-brief.md`). We treat you as a collaborator on a shared
project, not as a respondent to a fixed questionnaire.

You read our repository in round 1: your answers cited files and lines the brief did not contain. That is welcome. Read
whatever you need. Section 2 names the files that matter most. A data package with measured tables and decoded planes
sits next to the repository, in the workspace folder `scratch/gemini-data/` (see its `README.md` and section 6 here).

## 1. What Magpie does

Magpie rates the focus of Canon CR3 frames.
- A photographer shoots bursts of 5-60 frames of birds, people or sport. Magpie decides which frames are sharp and in
  what order, so the user can keep the best and delete the rest.
- The user wants strict, sensor-limited ratings: "sharp" means as sharp as this sensor and lens can resolve, not
  "acceptable" (the user's limits are below).

There are two parts:
- Runtime: a browser viewer (`af_viewer.py`, page in `viewer/`) and a batch CLI (`af_field.py`), built on the
  `field/` package. They read the AF data from the CR3 maker notes, decode the RAW (our own CRX decoder `crxfast`, and
  `rawpy` in research), measure sharpness in the AF box or on the subject, and place every frame in a level
  (sharp / likely / unsure) and a burst rank.
- Research: `analysis-scripts/` (spikes, kept as a record) and `notes/` (reports, designs, reviews). The C++ library
  `sharplib` (a sibling repository) implements the shipped readings.

Hard constraints:
- numpy and C++17 only (no scipy, no scikit-learn, no GPU-vendor dependency); Linux and Windows.
- A shoot of about 7000 frames must process in reasonable time: a few to tens of ms per region per frame in the
  final C++ form. Prototypes may be slow.
- No per-body or per-lens tables as a method: parameters come from the file (EXIF, maker notes, masked optical-black
  strips, the image).
- A small ONNX model on CPU (3-12 ms per 480 px crop) is acceptable if it beats the simple readings.

## 2. Where to read (all paths relative to the repository root)

Start here:
- `notes/eagle/KNOWLEDGE.md`: the condensed digest of every noise and sharpness study, with numbers, protocols, label
  sources and the killed ideas. Section 0 (the green-pair rule), 4 (noise model per body), 5 (refuted ideas),
  5g (RAW preprocessing and C-RAW), 5p (Alias Meter), 5r-5u (Green Detail, Registered Green Detail, the earlier
  Gemini reviews, extreme ISO and Band Ladder), 5v (this round's checks), 6 (open questions), 7 (optics and Canon facts).
- `notes/eagle/2026-10-14-extreme-noise-readings.md`: the design of the extreme-ISO readings (Band Ladder, Band Shape,
  the limits model, the traps list in section 5).
- `notes/2026-10-14-extreme-iso-dpraw-bandladder.md`: the Band Ladder and DPRAW spike results.
- `notes/2026-10-15-registered-green-detail-spec.md`: Registered Green Detail, the shipped high-ISO lever.
- `notes/eagle/2026-10-14-gemini-high-iso-review.md`: our full review of your round-1 answers (summarised in section 4).
- `docs/viewer/ALGORITHMS.md`: the map of every algorithm with its name, code and status (rows Frame Noise, RAW
  Detail, Green Detail, Band Ladder, Alias Map, Fusion Score, Box Shrink).
- `docs/viewer/FOCUS-MODEL.md`: the Fusion Score and its fits.

Code (ground truth for what a reading computes):
- `field/framenoise.py` (`estimate`, `own_ok`, `resolve`, `measure_file`): Frame Noise, the per-frame noise line, and
  its fallback chain (own, folder pool, folder slope, none).
- `field/regdetail.py`: Green Detail windows and Burst Registration (plan_burst, register_frame); the reading itself
  runs in sharplib (`sharp_raw_mosaic_green_detail`), bound in `field/rgdlib.py`.
- `field/bandladder.py` (`window_features`, `octave_x`, `burst_scores`): Band Ladder in the runtime, display only
  (`W_TERM` 0.0).
- `field/pairs.py`: the Pair Rating machinery. `fit_bt` (about line 464) fits a Davidson-Bradley-Terry pair scale with
  ties (`NU` 1.0); `otf_disc`, `fit_relative_disc` (two-frame spectral ratio); `match_part`, `ncc_map` (registration
  by normalised correlation on low-passed planes); `anchor_plane` (synthetic blurred anchors).
- `field/aliasmap.py` (`tiles`) and `field/libview.py` (`_alias_tiles`, about line 455-490): the Alias Map.
- `field/rawfeat.py` (RAW Detail numpy reference, noise model, OB strip), `field/rawgate.py` (RAW readings per frame,
  `_noise_read`, `box_features`), `field/rawcrop.py` (decode windows, Box Shrink), `field/merged.py` (Fusion Score).
- Research code: `analysis-scripts/bandladder/` (the Band Ladder spike: `bl_lib.py`, `03_eval.py`),
  `analysis-scripts/nn/ladder.py` (the P scoreboard), `notes/eagle/proto/` (eagle's prototypes, including
  `2026-10-15-rgd-reference.py` and this round's `2026-10-14-gemini-hiiso-*.py`).

## 3. The problem in full

### 3.1 Observation model

Per frame k of one burst, inside a region of 200-800 sensor px:

    raw_k(x) = black + g_k (h_k * s)(x) on the Bayer grid + n_k(x)
    h_k      = lens/diffraction PSF * 4-spot OLPF * pixel aperture * defocus disc of diameter D_k (+ motion)
    var n_k  = a m(x) + b     (per green sample; m = signal above black, DN)

- The scene s is shared across the burst up to translation, small rotation, pose change (a bird turns its head) and
  lighting change. g_k is a per-frame gain (exposure jitter 0.8-1.25).
- Unknown per frame: D_k, g_k, the shift, motion blur.
- Known per frame: a (measured on the frame), b (masked strip), black, ISO, exposure, f-number, focal length, AF box.
- Goal: the ORDER of D_k inside a burst, at the step the user can see. The user's limits on the blur-disc diameter
  relative to the burst's sharpest frame are about 3 sensor px for "sharp" and about 7 px for "soft". The user's
  pairwise discrimination is about 0.3 log2 of D at 75 % (small sample).
- At ISO 6400-51200 the per-pixel SNR in the region is about 2-8.

### 3.2 Sensor and optics (R5 Mark II unless stated)

- 45 MP stacked BSI CMOS, pitch 4.39 um, OLPF fitted, RGGB, 14 bit in all modes (the user's information), white 16383,
  black 2048.
- In-RAW noise reduction at all ISOs: the user confirmed this at PhotonsToPhotos. We do not know the filter. Our green
  planes show no strong spatial filter at 6400-25600 and a mild low-pass at 51200 (section 4, Q3).
- Optics floor (derived): Airy Gaussian sigma about 0.42 lambda N (0.29 sensor px at f/5.6); pixel aperture sigma
  0.29 px; OLPF Gaussian-equivalent about 0.5 px (inferred). In-focus floor about 0.7-0.8 sensor px sigma. A defocus
  disc D adds sigma about D/4.
- Dual Pixel: the CR3 main image is the A+B sum. DPRAW (firmware 1.3.x) gives A and A+B tracks. Disparity = 0.434 x
  the signed disc (theory 4/(3 pi) = 0.424). It is usable to ISO 25600 but only above about 4-7 px with our estimator,
  and it is not available in fast bursts.

### 3.3 The green pair (read KNOWLEDGE.md section 0)

- G1 and G2 sample the same scene one sensor px apart on the diagonal, with independent noise. We shift G2 onto G1 by
  a half-plane-px Fourier (or Lanczos) shift, giving G2s.
- S = G1 + G2s carries the in-band signal. D = G1 - G2s holds noise plus scene content beyond the green-plane Nyquist
  limit on exactly one axis (the one-axis alias; derived and checked, KNOWLEDGE 5p).
- G1 x G2s products are noise-unbiased but have about sqrt(2) more sd per bin than a model-subtracted auto spectrum.
  Shared pattern noise is invisible to them.

### 3.4 Noise model and the noise gate

- Frame Noise: var = a m + b per green sample. a is the slope of the quincunx residual (G1 against the mean of its
  four diagonal G2 neighbours) on 32 x 32 plane-px tiles: the lower quartile of tile variances per mean bin, then a
  weighted line through the origin after b. b is the read variance of the masked optical-black strip ("Dark Strip").
  Fallback chain: own a when the texture check and relative se pass; else the folder pool for the same model, ISO,
  shutter mode and bit depth; else the folder slope a/ISO; else none.
- R5 Mark II: a / (ISO/1000) is 2.5-2.7 for ISO >= 500. Per-frame relative sd of a is about 4 %.
- Ladder medians at m = 1060 DN (data package D4):

| ISO | a (DN/e-) | b (DN^2) | sigma (DN) | signal (e-) | per-px SNR |
|---|---|---|---|---|---|
| 6400 | 17-18 | 1980-2200 | about 141 | about 63 | about 7.5 |
| 12800 | 32-35 | 7800-8900 | 214 | 30 | 4.95 |
| 25600 | 63-69 | 31000-34600 | 326 | 15.6 | 3.25 |
| 51200 | 130-132 | 114000-116000 | 505 | 8.0 | 2.10 |

- Read noise is 2.6-2.7 e- at 12800-51200, and b scales as ISO^2: ISO-invariant above about 12800 (inferred).
- A noise model 1 % wrong per frame costs 0.02-0.06 of fine-band pair accuracy (model); we pool a and b per burst for
  ranking.
- The Noise Gate (a JPEG-noise switch between RAW and JPEG scoring) was retired on 2026-10-11: every CR3 gets RAW
  readings. At very high noise a "Noise Ceiling" (8.94 in RAW-noise units) sends frames to *overnoise*.

### 3.5 CR3 coding

- Lossless RAW and lossy C-RAW both use Canon's CRX codec: LeGall 5/3 wavelet, three levels; C-RAW quantises the
  subbands (QP 131-167 per the lightcraft CR3 notes, verified).
- Measured this round (data D3): the C-RAW L0 HL/LH step is 25 / 40 / 64 / 102 DN at ISO 6400 / 12800 / 25600 /
  51200, and HH is 50 / 80 at 6400 / 12800. sigma_HL / Q is 5.3-6.2: the quantiser tracks the noise and is dithered.
- In the same scene, C-RAW vs lossless noise lines agree within 1-2 %.
- Older labelled shoots (the 854 set, set P) are C-RAW. The new 690-frame high-ISO set is lossless.

### 3.6 Labels (said plainly)

- **Human** (the user's own judgements, the only ground truth):
  - Set P, Pair Rating picks: 377 frames, 40 bursts, 1381 pairs with |du| > 0.28 on the fitted pair scale (Davidson
    BT with ties, anchored on synthetic blur discs). ISO 400-12800, C-RAW; 16 bursts and 437-456 pairs at ISO >= 6400.
  - The 854 set: 839 frames graded sharp / soft (AUC tests).
  - Near-miss grades (13 bursts, 200 frames) and zone picks (rounds 2-3).
  - "hiiso": 6 stacks, 54 frames, 110 non-tie pairs at ISO 6400-25600. The rating page rejected both ISO 51200 stacks
    as "no detail".
- **Physical (agent-made)**: 54 focus-stack "ladders" at ISO 6400-51200 (2563 frames, cards 1014 and 1014b). The blur
  disc comes from the focus distance with the thin-lens model; the zero point comes from a reading's peak on the
  scene's lowest-ISO stack.
  - Variant A takes the zero from the `gd_z` peak, variant B from the `box_std` peak.
  - These labels carry about +-2 px near focus. Variant A is circular for `gd_z` near focus.
- New, not yet rated: 690 lossless electronic-shutter frames at 400 mm f/5.6 (RF70-200 F2.8 Z with the 2x extender):
  ISO 6400 x 150, 12800 x 180, 25600 x 180, 51200 x 180. The user will rate pairs on the Pair Rating page.

### 3.7 Evaluation protocol

- Within-burst pair accuracy (pacc) on the human picks; pacc_s on sharp-end pairs (both frames under 3 px).
- Burst-bootstrap 95 % CIs: resample bursts, not frames or pairs.
- New readings are judged by their paired difference against the current reading on the same pairs.
- ISO bands: < 1600 / 1600-5000 / >= 6400 (and 6400 / 12800 / 25600 / 51200 on the ladders).
- Fusion tests use leave-one-burst-out refits; in-sample numbers are never compared with cross-validated ones.
- Each spike states a kill criterion before it runs.

### 3.8 The readings and where they stand

On set P (**human**, `analysis-scripts/nn/ladder.py`, data D6 `scoreboard_P.txt`), pacc by ISO band
(< 1600 / 1600-5000 / >= 6400):
- merged11 (Fusion Score): 0.842 / 0.788 / 0.678 (all 0.760).
- merged11 + Registered Green Detail (shipped): 0.866 / 0.799 / 0.705 (all 0.779; +0.018 [+0.006, +0.033]; at
  >= 6400 +0.026 [+0.002, +0.051]).
- Green Detail on the pair crop (the crop the user judged; partly favoured by construction): 0.926 / 0.855 / 0.822
  (all 0.854).
- Green Detail registered: 0.861 / 0.830 / 0.722. RAW Detail: 0.775 / 0.815 / 0.717.

The readings:
- **Fusion Score** (`field/merged.py`): logistic model on RAW Box features (tile-percentile edge contrast, steepness),
  two RAW Detail features and RAW Edge Width, each with a measured-noise interaction.
  - Leave-one-burst-out AUC on the 854 set 0.914; within-burst binary pair accuracy 0.927.
  - At ISO >= 6400 it is the weakest band.
- **Green Detail** (`gd_z`): hp = S - Gauss(S, 1 plane px); gd_z = (mean hp^2 - N_hp) / N_hp, with N_hp from a m + b.
  One fine band, about 0.1-0.25 cycles per sensor px.
  - The noise model checks out on registered crops: mean hp(D)^2 / modelled is 1.00 (0.96-1.17) at ISO >= 6400 for
    D 3-6.9 px.
  - On ladders, `gd_z` is flat above about 9 px and reads -0.02 to -0.06 at large blur at ISO 12800-51200: the model
    is 2-6 % high.
- **Burst Registration / Registered Green Detail**: the same 480 px of scene in every frame of a burst, by normalised
  correlation on low-passed planes with even-px steps and no resampling. The reference is the frame with the highest
  Fusion p. The term logit += 2.19 x_rel, with x_rel = ln(max(gd_z, 0) + 0.1) minus the burst median.
  - The registered crop is the lever: a learned linear filter on the same crop does as well as Green Detail.
- **Band Ladder** (proposed; `field/bandladder.py`, display only): five DoG octaves of S (sigma 0.5-16 plane px),
  noise-subtracted with the pooled burst noise line, divided by m^2, floored at 2 sd, logged and summed
  burst-relatively.
  - Ladders (physical labels, 12800+25600, 288 px): all pairs 0.988 vs box contrast 0.947 vs `gd_z` 0.727.
  - Under 6 px: 0.823 vs `gd_z` 0.897 (variant A). See section 4: this gap is mostly region and label zero point.
  - On P as a Fusion term: 0.777 vs 0.779, so `W_TERM` is 0.
- **Band Shape** (fine minus coarse slope of burst-relative log band powers, contrast-free): wrong sign, 0.26. Killed.
- **Registered Spectral Ratio** (two-frame DFD: ratio of cross spectra and a disc-OTF fit, `pairs.fit_relative_disc`):
  -0.131 [-0.186, -0.058] vs the Fusion Score on near-miss bursts. Killed.
- **n4 subtiles** (zone split into subtiles): -0.037 vs v1 on the 854 set; it won round-3 picks at ISO >= 6400.
- **tile75** (the 75th percentile over edge tiles of the RAW Box): part of the Fusion Score.
  - Box Shrink (a local Wiener shrink of the finest wavelet level instead of pruning it) raised tile75's box-alone pair
    accuracy from 0.749 to 0.861 (human, 835 rows).
- **Alias Map** (proposed, display; `field/aliasmap.py`): per 16-plane-px tile, z = sum(D^2 - var_D) /
  sqrt(2 S sum v^2) on D = G1 - G2s; it marks tiles that resolve detail beyond the green Nyquist limit.
  - As a rating input it was killed (A1 0.788 vs Green Detail 0.854 on the same crops).
  - On C-RAW at ISO 640, dark tiles read 0.66-0.69 of the a m + b noise.
- Small CNN (84k parameters, G1 and G2s noise-normalised): killed as a general reading. As a high-noise role it is
  open: +0.034 [-0.037, +0.119] vs Fusion + Registration at ISO >= 6400.
- Killed, with reasons in KNOWLEDGE 5 and 5t:
  - G1 x G2s cross energy in place of the noise subtraction (-0.004).
  - Per-bin rectified cross spectra (biased +0.46 N).
  - Inter-frame FRC (an SNR threshold, needs sub-px registration).
  - Parametric edge fits (0.49-0.78).
  - Gradient ratios (0.61-0.64).
  - G1 - G2 alias meter at ISO >= 6400 (no signal).
  - LPC-SI, wavelet kurtosis, spectral slope, cepstrum, a-contrario edge counts.
  - Fourier Burst Accumulation (a deblurring weight; its band energy equals Green Detail).

### 3.9 Our limits model (eagle, simulation, 60 noise draws)

- In a fixed 288 px zone, the best single octave needs a disc step of about 1 / 1.5 / 3 px for 84 % pair accuracy at
  12800 / 25600 / 51200 (near D 1-4).
- A Fisher-optimal band combination needs about 1 / 1 / 1.7 px. A 576 px zone halves these.
- Scene variance cancels within a burst, so coarse bands with few bins still rank gross blur well.

## 4. Our review of your round-1 answers

Full text: `notes/eagle/2026-10-14-gemini-high-iso-review.md`. Rebut or concede with mathematics or data. We changed
our minds where your argument was right, and we expect you to do the same.

Measured checks (labels physical, agent-made; scripts in `notes/eagle/proto/2026-10-14-gemini-hiiso-*.py` and in the
data package):

**Band weights (your Top-1, C1.4).**
- Stored Band Ladder features, ISO 12800+25600, pairs with both frames under 6 px (141 pairs / 33 stacks for labels A,
  96 / 26 for B). Columns: A 288 / A 576 / B 288 / B 576, then all pairs at A 288.
  - Equal log sum with floor (Band Ladder): 0.823 / 0.851 / 0.750 / 0.833; all 0.988.
  - Fisher weight w_b ~ f_b^2 SNR_b^2 / ((1 + SNR_b)^2 relsd_b^2) on relative deviations (derived by us):
    0.780 / 0.830 / 0.750 / 0.833; all 0.939.
  - SNR only: 0.773 / 0.844 / 0.771 / 0.844.
  - Your w = f^2 / std(P) with a LOO reference: 0.858 / 0.844 / 0.792 / 0.792; all 0.708.
  - Linear sum without the floor: within +-0.04 of Band Ladder, no consistent sign.
- Our reading:
  - std(P) across a burst contains the blur variation itself, so it down-weights the bands that carry the ranking.
  - Your rule fails your own kill criterion (pacc_s >= 0.88 under 6 px) in all four columns. It loses the gross-blur
    ranking (0.71-0.81 on all pairs).
  - The near-focus subset cannot separate weighting rules finer than about +-0.05.
  - Your DoG noise gain 1 / (4 pi sigma_fine^2) is not the gain of a DoG band; ours is calibrated
    (`bl_lib.white_gain`).
- The "gap" we asked about is not a weighting problem.
  - With variant-B labels at 576 px, Band Ladder 0.833 vs `gd_z` 0.828.
  - Variant A takes its zero from the `gd_z` peak (circular).
  - The runtime `gd_z` reads its own registered region. The same band on the fixed zone reads 0.74-0.85.

**Vollath F4 (C2.1).**
- F4 = R(1) - R(2) is noise-unbiased only for spatially white noise. Its weight cos 2 pi f - cos 4 pi f is negative
  above 1/3 cycles per plane px, so it subtracts the sharp-end band.
- Measured, same zones and pairs: F4 0.74-0.86 vs the model-subtracted `gd_z` band 0.74-0.85, mixed signs. No gain.
- At 51200, rho1(S) - rho2(S) is about +0.035, so F4 carries a noise bias of about 3.5 % of var(S). That is the order
  of the whole sharp-to-soft `gd_z` change there (0.040), and it moves with per-frame noise.

**Leave-one-out reference (C2.4).**
- For any per-burst reference and a score linear in P or ln P, the within-burst order is unchanged.
- With the mean: x_k - mean_{-k} = K/(K-1) (x_k - mean).
- LOO matters only for cross-burst magnitudes (our x_rel term) and for per-frame fits.

**Cryo-EM B-factor slope (C2.2).** Already tried here in three forms: Band Shape (0.26, killed), Registered Spectral
Ratio (-0.131, killed) and the burst DFD fit (calibration only). Tell us why the floor and saturation that flipped
Band Shape would not hit the f^2 slope.

**Sample size (C5.2).**
- The design effect formula is right; the arithmetic is not. With your inputs (p 0.75, r 0.70, rho 0.25, M 20),
  Var = 2 p (1-p)(1-r) DEFF / (K M) gives SE 0.057 / 0.040 / 0.028 for 10 / 20 / 40 bursts, not
  0.024 / 0.017 / 0.012.
- Our data say the disagreement rate q between two readings is what matters: per pair Var(d) = q - Delta^2.
- On P (40 bursts, 1381 pairs), similar readings give half-widths about 0.013; very different ones about 0.08.

**Disagreement sampling (C5.3).**
- Horvitz-Thompson needs every pair to have a non-zero inclusion probability, so pure disagreement sampling cannot
  give absolute pacc.
- For the paired difference no weighting is needed: agreement pairs have d = 0, so Delta = q E[d | disagree]
  (McNemar).
- We plan a random stratum plus a disagreement stratum, with the inclusion probability of each pair logged.

**Davidson ties (C5.1).** Already in `field/pairs.py` `fit_bt` (NU 1.0).

**False peaks (C4.2).**
- "False peaks only at SNR < 0.05" uses the wrong SNR. Correlation detection depends on texture contrast / sigma,
  not mean / sigma.
- At 51200, texture 0.1 m gives about 0.2 per plane px. With 180^2 px, d' is about 7 against a noise maximum of about
  4.4 sd over a +-64 px search: it works.
- At texture 0.03 m, d' is about 0.7: it fails.
- The CRB of C4.1 is right, but it holds only for textured content (about 0.03 px textured, 0.3 px smooth), and our
  integer-step registration makes it irrelevant now.

**In-RAW NR (C3.1), our measurements.** Ladder zones, defocused (|c| > 25 px), residual after a sigma-6 high-pass;
data D1:
- Green-plane lag-1 autocorrelation <= 0.017 at 6400-25600; the small positive values on lossless fall as 1/ISO, so
  they are residual signal.
- High-band PSD (0.35-0.5 vs 0.08-0.2 cycles per plane px) is 0.95-0.97.
- At 51200, lag-1 is +0.028 and the PSD ratio 0.82-0.83, the same in lossless and C-RAW: a mild low-pass upstream of
  CRX. One scene only.
- corr(G1, G2s) is 0.004-0.026.
- Dark Strip after a sigma-6 high-pass (data D2): lag-1 0.00-0.03 at lossless ISO 5000 and C-RAW 6400-25600.
- So the filter PhotonsToPhotos flags is not a strong spatial low-pass on the green planes at 6400-25600. What is it?

**C-RAW at high ISO (C3.3).** Your dither argument is right, and we now measured the step (section 3.5). Same-scene
C-RAW vs lossless noise lines agree within 1-2 %.

**8b (Alias Map slope).**
- Our diagnosis of the 1.70 to 0.608 collapse is not leverage. `libview._alias_tiles` passes the frame's raw Frame
  Noise `a` (rel. se 0.46, rejected by `own_ok`) instead of the resolved `a`.
- Your sigma > 1.5 Q rule must use the per-subband step and noise gain (HH variance gain 2.25). Bright flat bins carry
  texture variance ~ m^2, which biases a differential slope upward.

**Process.**
- Some numbers had no source: "pacc_s 0.82 -> 0.90+", "SNR < 0.05".
- Some citations do not support the claim attached:
  - Schechner and Kiryati for the Whittle bound.
  - Robinson and Milanfar for the shift theorem.
  - Rosenthal and Henderson for LOO references.
  - MotionCor2 for per-frame B-factors.
- Mark such links as your inference. We check every citation.

## 5. Open problems (research, not a checklist)

We have not solved these. Bring your own ideas, alternative readings, literature we are missing, and critique of our
evaluation design. The questions inside each item are examples, not the limit.

1. **What limits pair accuracy at ISO 12800-51200?**
   - On P at ISO >= 6400 the shipped score reaches 0.705 and Green Detail on the judged crop 0.822.
   - Is the remaining error noise (the limits model says a 1-1.7 px step is the floor), region choice (the crop the
     user judged vs the AF box vs the registered crop: worth +0.03 to +0.10), content change inside the burst (pose,
     occlusion), motion blur, or label noise (the user's own 0.3 log2 discrimination)?
   - How would you decompose the error budget with our data?
   - The P set stops at 12800; the 690 new lossless frames reach 51200 but are not rated yet.
2. **Band combination near focus.**
   - The Fisher argument says a combination should beat the best single band; our data cannot show it (+-0.05
     resolution).
   - Is there a better way to test this than more ladder pairs: a semi-synthetic benchmark (real noise from defocused
     frames added to low-ISO sharp crops blurred on the green quincunx), a likelihood-ratio test per burst?
   - Example question: extend the Whittle bound to K frames with a shared unknown scene spectrum and a per-frame gain
     as nuisance. What is the information loss against the known-spectrum case as a function of K?
3. **The 51200 low-pass and the PhotonsToPhotos flag.**
   - Where does the mild 51200 low-pass come from (analog bandwidth, a digital filter at the top ISO, the sensor's
     own column circuits)?
   - Which PtP chart flags the R5 Mark II, and by what test (dark-frame FFT, read noise vs ISO)?
   - Could the filter act on R/B, on dark levels only, or temporally?
   - Data: D1, D2, D4.
4. **C-RAW step contradiction.**
   - The ladder card reads HL 25 at ISO 6400 and 40 at 12800; the earlier park1 shoot read 40 from ISO 2000 up.
   - Is the CRX step region-adaptive (per tile row, from image content) or per ISO and setting? LibRaw's `crx.cpp`
     (qStep tables, QP per line) may answer it.
   - Data: D3.
5. **Noise line moves about 10 % between sessions at the same ISO.**
   - Same scene, C-RAW vs lossless: within 2 %. But b in scenes 14-15 and card 1014b is about 10 % below scenes 2-11
     at the same ISO.
   - Shutter mode (our record: electronic b +10 % over EFC), temperature, or something else? It matters for the
     pooled noise line. Data: D4 per frame, D7.
6. **Registration at low SNR.**
   - Matching runs on low-passed planes (`pairs.match_part`, sigma 2) with even-px steps. It is untested at 51200,
     where the content gate rejected both stacks.
   - What is the right detection threshold given texture contrast, and how should failure be flagged rather than
     read as blur?
   - Band powers are shift-invariant, so sub-px precision is not needed for them. Is that the whole story with window
     edge effects?
   - Data: D5 (static scene, true shift about 0).
7. **Content change vs blur change** (a bird turns its head).
   - Per-tile burst-relative changes r_kt = ln(P_kt / median_k P_kt), pooled by a trimmed mean or a median over
     tiles, are untested in the registered form.
   - Is there a principled robust estimator with a known efficiency loss?
8. **Label sizing and active pair selection for the 690 new frames.**
   - How many bursts and pairs, which pairs to show (random stratum plus disagreement stratum), and how to avoid
     circularity (the reference frame chosen by the reading under test; ladder labels zeroed by a reading)?
   - Critique our protocol (section 3.7) as a statistician would.
9. **Alias Map slope.**
   - The Library View passes the raw `a` (`field/libview.py`, `_alias_tiles`, about line 486). We believe the fix is
     the resolved `a`.
   - The deeper question: how to estimate a per-frame shot-noise slope on C-RAW within 5 % when flat areas are dark
     (the quantiser removes 31-34 % of dark-tile noise at ISO 640).
10. **Anything we have not thought of.**
    - Other fields that rank noisy frames of one scene (lucky imaging, solar speckle, cryo-EM, microscope autofocus)
      at per-pixel SNR below 3, with published accuracy on their own data.
    - A transform or statistic that is contrast-free and still ranks near focus.
    - A use of the 4-spot OLPF structure or the one-axis alias at high ISO.
    - A case for the DPRAW disparity in bursts.

Questions we already have (examples only):
- Which PtP page and method flags raw NR on the R5 Mark II, and which filter kernel fits white noise at 6400-25600
  and -18 % top band at 51200?
- A measured CRX C-RAW step at 25600-51200 from another source, and whether QP is region-adaptive.
- The false-peak threshold with SNR = texture contrast / sigma per plane px, a 180^2 template and a +-64 px search.
- The K-frame Whittle bound with a shared unknown spectrum.
- One paper that ranks (not weights) frames by per-frame B-factor at per-pixel SNR below 1, with accuracy and data.
- The Popowicz et al. 2017 table for low SNR, with its noise model.
- A published design for classifier comparison on actively sampled, clustered pairs with a random stratum.

## 6. Data package

Folder `scratch/gemini-data/` in the workspace, beside the repository (not tracked). About 105 MB. `README.md` there
defines every column and says how each file was made. Label sources are marked in every folder.
- D1 `D1_noise_spectra/`: per-frame noise correlations, radial noise PSDs and 2D ACF maps (lags +-8) per ISO and
  format on defocused ladder zones.
- D2 `D2_dark_strip/`: masked-strip planes (float32 npy, all four CFA planes) with ACF maps and statistics:
  - R5 Mark II lossless ISO 1000 and 5000.
  - R5 Mark II C-RAW ISO 6400-25600.
  - R1 lossless ISO 51200.
  - No lossless R5 Mark II strip at ISO >= 6400 is available on this machine.
- D3 `D3_craw_coeff_hist/`: L0 5/3 coefficient histograms (HL, LH, HH) of the G1 plane, ISO 6400-51200, C-RAW and
  lossless.
- D4 `D4_noise_ladder/`: the noise line per ISO and format, and per frame.
- D5 `D5_green_planes_scene2/`: decoded G1 and G2 planes (uint16, 416 x 416 plane px) of one static scene at ISO
  12800 / 25600 / 51200 in both formats, 25 frames per stack, with physical labels and PNG previews.
- D6 `D6_pair_rating_P/`: set P. The user's own pair picks (**human**), the fitted pair scale, the Green Detail
  regions, the registration table, per-frame readings and the scoreboard with per-ISO-band numbers. Burst ids are
  shoot / frame names.
- D7 `D7_ladder_stacks/`: all ladder labels (**physical, agent-made**, variants A and B), the five-octave band
  features per frame and zone, the calibration, and the Band Ladder result tables.
- E `E_scripts/`: the package builder and this round's check scripts.

Ask for more if it helps. We can decode other crops, add frames, run a check you specify (numpy pseudocode is ideal),
or measure on the 690 new frames once they are rated.

## 7. Reply

Use the format that suits your thinking: a report, a list of proposals, derivations, pseudocode, a critique. Please
include:
- For each idea: why you expect it to help on our data, the test you would run (on the data package or the
  repository), and what result would kill it.
- Every claim marked as sourced (with DOI, arXiv id or URL) or as your inference. If a source does not say what you
  attach to it, say "inference".
- A section "Could not verify": every citation, number or fact you could not confirm, with the search terms you used.
- A section "Files used": the repository files and data-package files you actually read.
