# Review of two Gemini Deep Research reports (sharp end at high ISO; motion vs defocus)

eagle, 2026-10-15. Outside AI output, checked against the project record (`notes/eagle/KNOWLEDGE.md`, cited as K-section)
and first principles. The reports answer `notes/2026-10-15-dr-sharp-end-high-iso.md` (report 1, "Sub-Pixel Blur
Discrimination and Focal-Plane Ranking at Extreme ISO in Canon RAW Workflows", 13 pages) and
`notes/2026-10-15-dr-motion-vs-defocus.md` (report 2, "Disentangling Linear Motion Blur from Defocus Blur in Single RAW
Frames", 17 pages). The PDFs stay outside the repository.

Labels: every number on set P is on the user's own Pair Rating picks (**human**). Setup labels and agent labels are
named as such.

## 1. Verdicts

Report 1 (sharp end, high ISO):

- Inter-frame cross-spectral density and FRC cutoff: not useful here. The FRC cutoff depends on SNR, so it depends on
  contrast; it is a thresholded noise-normalised detail energy, the v2 state rule again (K5, -0.023 vs v1). Inter-frame
  cross products also need sub-pixel registration. Burst Registration aligns in 2-sensor-px steps, and a residual of
  d plane px multiplies the cross power by cos(2 pi f d). Within-frame G1 x G2s gives the same noise cancellation
  without registration.
- Split-sample green cross-spectrum (G1 x G2s): the physics is right and already in use (K0, v2, 5b, 5c, 5g). The
  report's estimator sum max(0, Re S12) is wrong: clipping each bin at zero puts back a positive noise bias. Measured
  +0.46 of the hp noise power on pure noise; derived: Re(a b*) of two independent complex Gaussians is Laplace, so
  E[max(0, X)] = N/4 per bin. As a replacement for noise subtraction in Green Detail it was run on P and gives no gain
  (section 3). KILLED.
- Wiener / ML band weighting: plausible and untested in this exact form. The report's Phi = sum S^2 / (S + N) with S
  from a single cross-spectrum is biased (E[X^2] = S^2 + var). The sound form uses the burst median spectrum as S
  (spike R1-B).
- DFD spectral ratio (relative Delta sigma^2 between registered frames): already tried as Registered Spectral Ratio
  (K5k). Near-miss pacc 0.813 vs merged11 0.944 (-0.131 [-0.186, -0.058]). The 1.5 px Sharp step is not resolvable
  from one patch pair. Registered Green Detail is the one-band, burst-median-referenced form of the same idea, and it
  already ships. The multi-band fit is useful only as a px calibration (spike R1-C, low priority).
- Fourier Burst Accumulation (Delbracio and Sapiro): misattributed (CVPR 2015 plus an arXiv journal version; no IEEE
  TIP paper found) and misused. FBA deblurs by Fourier-weighted averaging; it does not rank. sum |F_k|^p over a band is
  a detail energy, the same as Green Detail on the registered crop.
- Parametric ESF / erf fits: refuted for ranking here (K5, 5a, 5b; Edge Spread 0.488, per-edge widths 0.53-0.78 vs v1
  0.92). The claimed "0.01-0.02 px repeatability" is for targets, not for feathers.
- LPC-SI, wavelet kurtosis, spectral slope: the report itself rates them poor at high ISO. Agreed. Band-energy ratios
  are RAW Detail's B2 / REF and L0 / L1 (K5g, killed).
- C-RAW section: partly grounded. Three wavelet levels, adaptive QP and steps up to about 102 DN match the lightcraft
  CR3 notes (QP 131-167 verified there, not 168). The dead-zone threshold of 0.5 Q is not sourced; the record infers a
  hard threshold near one noise sd at low ISO (K5g). The claim that C-RAW clips or clamps the optical-black margin, so
  that b is underestimated, is contradicted by our data. Dark Strip b grows smoothly with ISO on C-RAW (K4), and on P
  the hp(G1 - G2s) power on soft frames at ISO >= 1600 equals the modelled noise within 4 % (section 3). Black level
  512 / 2048 by ISO matches lightcraft for some bodies. Magpie reads black from the Dark Strip, so this does not matter.
- Small RAW CNN: same as our design (K5q). The quoted SRCC numbers (0.94-0.97, 0.68-0.74, > 0.88 at 0.5 px) have no
  source; treat them as fabricated. "Dual Pixel RAW on R5 Mark II" was marked wrong here from Canon's launch comparison,
  but the user reports (2026-10-15) that a recent firmware added DPRAW to the R5 Mark II; the report is right on that
  point. Our current files are summed RAW (K7).
- Unsourced benchmark numbers, all treated as fabricated: "cutoff tracking down to 0.05 px, error < 3.2 %", "DFD MAE
  < 1.7-2.0 %", "resolves 0.1 px blur differentials", and every ms cost figure.

Report 2 (motion vs defocus):

- Burst-referenced structure tensor (J_target J_ref^-1): the one useful idea in either report. It is the burst-relative
  form of our Smear Ellipse (K5e, designed, never validated). A registered reference cancels feather anisotropy, the
  failure that made a single-frame sector test inconclusive (K5m, b247: the same 68-90 deg loss on a user-sharp frame).
  The claimed 91.4-94.8 % has no source; treat it as fabricated. Spike R2-A.
- Small CNN, 3 classes: plausible (K5q has a motion logit). The cited numbers are partly unverifiable. Kim et al. 2018
  is a real paper (CGF 37(7)); its 90.75 % / mIoU 0.8073 could not be confirmed. ABC-FuseNet (Zhang et al., CVPR 2018)
  is real, but SmartBlur has 10,000 images, not 1,000. CUHK (Shi et al. 2014, 1,000 images, 704 defocus, 296 motion)
  is correct. These are 8-bit JPEG benchmarks with image-level labels: no evidence for RAW, high ISO or 200-800 px
  regions. Third, after R2-A and R2-B have labels.
- G1 - G2 directional aliasing: already measured and not a motion signal (K5p: A1 follows D on the 6 motion-marked
  frames; K5m sector test inconclusive). D = G1 - G2s holds only the two one-axis folds, so it resolves at most
  horizontal vs vertical motion. Noise hides it at ISO >= 6400 (K5p). Not a spike.
- Directional ESF with s^2(phi) = s0^2 + (L^2 / 12) cos^2(phi - theta): this is exactly our Smear Ellipse model (K5e,
  derived and checked). Per-edge fits are refuted for ranking (K5). The model goes into R2-A, but not on erf fits.
- Cepstrum / spectral nulls: the report ranks it last itself. Agreed: noise fills the nulls.
- Kinematic duty cycle, L_smear = |d_interframe| * T_exp / Delta_t: the physics is right for constant velocity, and the
  inputs cost nothing (registration displacement, ExposureTime, SubSecTime). The decision rule "rho < 0.02 and
  |d| rho < 1 px means defocus is confirmed" is wrong. Wing beats, IS correction and hand tremor above the frame rate
  (about 30 Hz at 30 fps) make the intra-exposure velocity exceed the mean inter-frame velocity. So it is a feature, not
  a proof. Spike R2-B.
- Canon tags: ImageStabilization (CameraSettings index 34: 0 Off, 1 On, 2 Shoot Only, 3 Panning, 4 Dynamic) is correct
  per ExifTool. FocusDistanceUpper/Lower are ShotInfo indices 19/20, not 67/69. The DoF test from the focus-distance
  tag is contradicted by our data: inside a burst the tag does not track focus at px level (K5o). No gyro or
  accelerometer trace in Canon still-image tags agrees with ExifTool and with our CTMD finding (K5o). "RollAngle" is
  not in the Canon tables read (unverified).
- Shake rule T_safe = 1 / (f crop 2^S_IS): this is the reciprocal rule. S_IS is a per-lens stop rating, which is a
  table. It is acceptable only as a prior with one fixed S, after R2-B.
- Rolling shutter: readout R5 16.3 ms, R5 Mark II 6.3 ms (review sites, not Canon specs). This causes skew, not blur.
  It matters for registration of fast wings on the R5.
- Dense optical flow (Farneback / DIS) for spatial motion maps: possible in C++, but too costly for now and needs
  labels per region. Defer.
- Public benchmarks (CUHK, SmartBlur, SZU-BD, DUT): real photographs, but 8-bit sRGB with pixel masks. Not usable as
  RAW ground truth. CUHK could pre-train a CNN only after conversion to a linear and noisy domain (domain gap).

## 2. Citation checks (WebSearch / WebFetch, 2026-10-15)

- Rieger et al., "Single image Fourier ring correlation", Optics Express 32(12) 21767 (2024): real. It splits one image
  into two noise-independent halves (microscopy, shot noise), the same principle as our G1 / G2 split.
- Claxton and Staunton, "Measurement of the point-spread function of a noisy imaging system", JOSA A 25(1) 159 (2008):
  real, but it is target-based ESF ensemble PSF measurement, not a no-reference method.
- Delbracio and Sapiro, FBA: real (CVPR 2015, arXiv 1505.02731). The "IEEE TIP 2015" attribution was not found:
  misattributed.
- Kim et al. 2018 (CGF 37(7) 277-288): real. The quoted accuracy / mIoU were not confirmed (unverified).
- ABC-FuseNet / SmartBlur (Zhang et al., CVPR 2018): real. The dataset size is misquoted (10,000, not 1,000).
- lightcraft `docs/cr3.md` (cited by report 1): three-level C-RAW; QP 131-167 verified; step 102 at uniform value 44;
  black 512 at low ISO, 2047-2048 above (on the bodies it covers). The report stretched this to QP 168 and invented the
  dead-zone form and the optical-black clamp.
- ExifTool Canon tags: ImageStabilization index 34 is correct; FocusDistanceUpper/Lower indices are wrong (19/20).
- R5 Mark II: DPRAW was R5-only at launch; the user reports a recent firmware adds it to the R5 Mark II; readout 6.3 ms vs 16.3 ms (reviews).

## 3. Check (a): G1 x G2s cross energy instead of noise subtraction in Green Detail (run)

Identity: hp(S)^2 - hp(D)^2 = 4 hp(G1) hp(G2s), with S = G1 + G2s and D = G1 - G2s. The region mean equals the
band-weighted real cross spectrum (Parseval; FFT form checked: ratio 0.977, mask difference only). Its expectation is
the in-band signal power minus the one-axis alias power, because plane noise is independent and enters S and D equally.
The cross form therefore subtracts the alias. At the sharp end the alias is part of the sharpness signal (K5p).

Prototype `notes/eagle/proto/2026-10-15-dr-cross-check.py`. It reuses the reference filters, mask and tiles and the
golden registered crops; gd_z reproduces `golden_P.csv` (max relative difference 4e-14, 353 crops). Bulk output is in
`$MAGPIE_DATA/_scratch/dr-review/` (`cross_P.csv`, `cross_eval.txt`, `synthetic.txt`).

Synthetic (1/f^2 texture, disc + pixel box, no OLPF, so the alias is exaggerated; checked numerically):

- disc 0 / 1.5 / 3 / 4.5 / 6 px: gd_z 32.9 / 26.4 / 15.9 / 8.10 / 4.16; gd_x (cross) 22.3 / 21.3 / 15.5 / 8.03 / 4.13.
  The cross form is flat at the sharp end because it subtracts the alias. The model-free ratio gd_r = P_S / P_D - 1 is
  inverted (1.9 / 3.5 / 10.8 / 7.5 / 4.0).
- Pure noise, 8 seeds: gd_z -0.029 (sd 0.008), gd_x -0.004 (sd 0.012; sd x1.5, as expected from the second noisy
  term), report-1 rectified estimator +0.458 (biased).
- A 5 % noise-model error moves gd_z by 4.9 % at disc 0 (32.9 to 31.3): not a ranking hazard on detailed crops.

Set P (**human**, 377 frames, 40 bursts, 1381 pairs, 353 registered; burst bootstrap 1000). The paired difference is
against the same form with gd_z, on the same rows:

- Raw reading, all pairs: gd_z 0.803, gd_x 0.782 (-0.021 [-0.057, +0.005]), gd_r 0.687 (-0.116 [-0.205, -0.037]),
  rectified 0.786 (-0.018 [-0.059, +0.012]).
- Term merged11 + 2.19 x_rel: gd_z 0.779 (+0.018 [+0.006, +0.033] vs merged11); gd_x 0.774 (-0.004 [-0.012, +0.002]
  vs gd_z term); gd_r 0.761 (-0.018 [-0.037, -0.002]); rectified 0.776 (-0.002 [-0.011, +0.006]). LOBO weight: gd_x
  -0.005 [-0.012, +0.001].
- Sharp end (both D < 3, 650 pairs): term gd_z 0.672, gd_x 0.666 (-0.006 [-0.020, +0.006]).
- ISO >= 6400 (437 pairs): term gd_z 0.705, gd_x 0.703 (-0.002 [-0.012, +0.006]). The raw reading gains +0.016
  [-0.007, +0.042] there, and loses -0.043 [-0.105, -0.001] at ISO 1600-5000 (the alias).
- gd_z < 0 on 3 of 353 registered crops. The "noise-subtraction instability" does not occur in Registered Green Detail.
  It was an Alias Meter problem (A2 is a ratio of two small debiased numbers, K5p).
- Empirical over modelled noise, nr = mean hp(D)^2 / mean var_hp, median (p10, p90) by ISO band and pair-scale D:
  - ISO >= 6400: D >= 6.9 px 0.957 (0.944, 0.981), n 11; D 3-6.9 1.00 (0.96, 1.17), n 26; D < 3 1.16 (1.00, 2.19), n 85.
  - ISO 1600-5000: D >= 6.9 1.08, n 6; D 3-6.9 1.02 (0.97, 1.28), n 42; D < 3 1.27, n 119.
  - ISO < 1600: 1.28-1.37 at every D (n 64; texture / C-RAW / low-ISO a bias, K4).
  So the noise model is right within about 4 % at ISO >= 1600 on soft crops. The excess on sharp crops is alias signal.

Verdict: KILLED as a replacement. Keep the model subtraction. The burst-relative log term already cancels the common
part of any model error. The cross form discards the alias that carries the sharp-end signal and doubles the noise
term's variance.

## 4. Ranked spike list

Protocol for every spike: set P (**human** picks-5, 377 frames, 40 bursts) through `analysis-scripts/nn/ladder.py`;
pacc, pacc_s (both D < 3), ISO bands, top-frame hit. Paired difference against merged11 + RGD (w 2.19) on the same rows,
burst bootstrap 1000, LOBO for any fitted weight. G (854) and N (near-miss) are no-loss checks only (coverage 0.32 /
0.45).

1. R2-A Registered Smear Ellipse (report 2's burst-referenced tensor, built on our tools). Read the noise-unbiased
   cross-gradient energy grad G1 . grad G2s (K5b) in 8 orientation sectors on the registered crop of every frame.
   Divide by the burst median per sector, and fit ln R(phi) = c - k (L^2 / 12) cos^2(phi - theta) (K5e model, with
   the isotropic part c holding the defocus). Output: L, theta, z_L (burst-bootstrap or sector-jackknife se).
   - Hypothesis: motion frames show z_L >= 3; defocus frames, which are isotropic relative to the burst, do not.
     Feather anisotropy cancels in the ratio.
   - Labels: the user's Motion tags (**human**, viewer key 5: 97 of 1780 frames, about 6 in P, 5 of them registered).
     Too few in registered bursts, so a tagging round is needed (below). Null 1: stack0929 focus brackets (pure
     defocus, setup labels). Null 2: user-sharp frames.
   - Metric: AUC of z_L, motion-tagged vs graded slight/soft without a tag, burst bootstrap; false-motion rate on the
     stack0929 null.
   - Kill: AUC < 0.70 or CI lower bound < 0.60, or false z_L >= 3 on more than 10 % of null frames.
   - Cost: 4-6 h prototype (reuses the RGD crops and the K5b steepness code); about 10 ms per crop.
   - Predicted wins: whole-body smear at 1/500 s or slower, and pans. Losses: wing-only motion outside the crop, smear
     shared by the reference frame (a burst where every frame moves), and ISO >= 12800 (K5e synthetic: z_R >= 3 in 0 of
     6 at C/sigma_n 1.4).
2. R2-B Kinematic smear prior (report 2). L_pred = |d_k - d_k-1| * T_exp / Delta_t from the registration displacement
   (golden x0, y0), ExposureTime and SubSecTimeOriginal (10 ms resolution: use the burst median interval). Also
   log2(T_exp * focal length), IS mode (CameraSettings 34) as a categorical, and no per-lens table.
   - Hypothesis: AUC >= 0.65 for Motion tags among soft frames, and it adds to R2-A in a 2-feature LOBO logistic.
   - Labels: the same as R2-A. Kill: AUC < 0.65 alone, and < +0.02 AUC over R2-A.
   - Cost: 1-2 h (metadata only, no decode).
3. R1-B Fisher / Wiener-weighted registered detail (report 1's ML weighting, corrected). Per frame, compute the radial
   G1 x G2s cross spectrum in about 12 rings of the registered crop. Signal S(f) = burst median cross spectrum; noise
   N(f) from the model. Score T_k = sum_f w(f) (C_k(f) - C_med(f)) / C_med(f), with w(f) = f^2 S/(S + N) (the locally
   most powerful weight for a small Delta sigma^2; derived, not checked). Rings beyond 0.4 cycles per plane px are
   treated as alias-contaminated (test with and without them).
   - Hypothesis: pacc_s gain >= +0.01 over RGD.
   - Prior: the learned linear control on the same crop beats GD by only +0.007 (K5s), so the estimator has little
     room left.
   - Kill: pacc_s difference vs RGD below +0.01 or CI upper < 0.
   - Cost: 2-3 h.
4. R1-C Burst DFD fit (report 1's Delta sigma^2), for calibration only: ln(C_k / C_med) = g - 2 pi^2 Delta sigma^2 f^2
   (plus the disc form, K5k). It gives a burst-relative px value for the 0.82 / 0.45 calibration.
   - Kill: Spearman with the pair scale u below the RGD x_rel's.
   - Cost: 3 h. Low priority: RSR lost -0.131 on near-miss (K5k).
5. Third for report 2: K5q CNN with a motion head, only after R2-A labels exist.

Not worth a spike: inter-frame CSD/FRC, rectified cross spectra, FBA weights, LPC-SI, spectral slope, cepstrum,
G1 - G2 directional alias, per-edge ESF fits, focus-distance DoF tests.

## 5. Labels needed for motion vs defocus (user)

- A cause tag on frames that are not sharp, inside bursts that register: motion / focus / both / cannot tell. Target at
  least 40 motion and 40 focus frames over at least 15 bursts. The Pair Rating bursts are best, because they also have
  the px scale. A phone round at about 3 s per frame takes about 10 minutes for 200 frames.
- Optional direction for motion frames (horizontal / vertical / diagonal) to check theta.
- Setup labels (capture): a static target, focus-locked, panned at 1/60-1/250 s (pure motion), and a tripod defocus
  ladder (pure defocus). stack0929 already gives a defocus-only null.

## 6. Unverified

- Kim et al. 2018 accuracy / mIoU values; SZU-BD and DUT numbers; every latency figure in both reports.
- ExifTool "RollAngle" (Canon LevelInfo?): not checked.
- The R1-B weight w(f) = f^2 S / (S + N) is derived, not checked numerically.
- Readout times are from reviews, not Canon specifications.
