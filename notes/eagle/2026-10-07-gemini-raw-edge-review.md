# Review: "RAW Edge Sharpness Estimation" (second Gemini report, 2026-10-07) and its retrofit onto the RAW edge record

Reviewer: eagle. Source: `<downloads>/RAW Edge Sharpness Estimation.pdf` (23 pages), Gemini's answer to
`notes/2026-10-07-raw-edge-problem-statement.md`. Treated as untrusted claims. Checked against the record
(`notes/eagle/KNOWLEDGE.md`, `notes/2026-10-07-rawedge.md`, `notes/2026-10-07-edge-spread-typical.md`, the Edge Spread
evaluation `<scratch>/rawnoise/es/eval_es.md`), by derivation, by numerical checks on synthetic data, and by four cheap
probes on real frames (minutes each). Labels: the user's own HUMAN grades (854 study table) unless stated. No agent
labels are used.

## Verdict in five lines

- The report repeats the width-fitting route (detect, profile, erf fit, modal pooling) that the record has already run
  twice (e2 0.62-0.67, Edge Spread 0.488). Its new parts (a-contrario thresholds, a background slope in the fit, modal
  pooling, curvature limits) do not change that: measured below, none lifts a fitted width near v1 or the JPEG.
- The probes move the diagnosis: on R5 Mark II bursts up to ISO 12800 **detection is not the weak step; the edge model
  is**. Real edge profiles do not fit an erf step at the SNR of the edges that carry the information (95 % of contours with
  t >= 60 fail chi2r <= 1.6, median chi2r 6.4), and the fitted widths do not rank frames inside a burst (0.53-0.78 pair
  accuracy against 0.92 for v1 and 0.935 for the JPEG).
- Useful from the report: (1) the edge-gated cross-spectral ratio R_edge (v1 measured only near edges), (2) a-contrario
  calibration of detection thresholds (done here by simulation; the report's orientation-count test is the weaker
  statistic), (3) the alignment and correction facts for the JPEG-guided route (maker-note flags exist; off in park1).
- New from this review (not in the report): a split-green steepness ratio, the RAW counterpart of the JPEG library
  measure with the noise bias removed by a G1 x G2 cross product. It targets e1's measured failure at ISO >= 6400.
- Spike plan: (S1) Split-Green Steepness, (S2) Edge Gated Cross (masked v1), (S3) Edge Crisp calibration on S1.

## 1. Probes run for this review (measured)

All probes are throwaway prototypes under `notes/eagle/proto/`; outputs in `<scratch>/eagle-probe/`.

### P1. The report's modal pooling on the existing Edge Spread contour dump (no decode)
`proto/2026-10-07-probe-modal-pool.py`. 208 rows of the 854 set (130 sharp, 13 bursts), 2000 burst resamples, seed
20261006. Report weights w = L CNR / (1 + Var(sigma) / sigma_prior^2) approximated as t sqrt(n) / (1 + Var / 1 px^2),
its histogram rule (lowest mode with >= 15 % weight, window +-0.2 half px) and its KDE rule (h 0.15 half px, first mode
>= 20 % of the max), with and without its outlier rule; scopes: all contours with t >= 6, or the spike's valid set.
- v1 0.918 [0.877, 0.970], within-burst 0.894 (947 pairs).
- Modal pooling: AUC 0.474-0.614 (best rgb|val|kde 0.614 [0.482, 0.778], diff -0.303 [-0.425, -0.136]); within-burst
  0.445-0.675. Below the earlier best pooling (best10, 0.667). **Contradicted**: modal clustering does not rescue it.

### P2. Why the Edge Spread contours fail (from the same dump)
- Valid share 5.7 % of 38,977 contours (es fit). By fit-plane significance t: t 6-15 chi2r > 1.6 in 55 %; t 15-30 77 %;
  t 30-60 88 %; t >= 60 95 % (median chi2r 6.39). The gates threw away the edges with the most information.
- Detection confirmation (contours detected on G1 with combined t >= 6 on G2): 0.93 at ISO 1600-5000 (50 zones), 0.87 at
  ISO >= 6400 (158 zones); about 140 contours per zone in both bands.
- Visual (es vis, looked at): on the soft R52_8123 and very soft R52_8126 (ISO 3200, f/10) the high-contrast wing bars
  are not among the valid contours; the sharpest credible contour is foreground grass (115-131 valid contours; rank 0.96
  and 0.89 against v1 0.08 and 0.06). Two causes: model misfit removes the subject's strongest edges, and the minimum
  over many contours picks the sharpest clutter or a noise-favoured fit (an extreme-value bias).

### P3. Detection against a null with the frame's own noise model (decode, 84 frames)
`proto/2026-10-07-probe-edge-models.py` (DET_ONLY, NULL_FLAT). Five mixed bursts of the 854 set: 100EOSR5/19 (ISO
1600), /77 (2500), /2 (8000), /6 (10000), /1 (12800); 84 frames, 42 sharp. Detector: es.detect_pieces (oriented matched
filters, z = response / its noise sd, NMS, pieces of 12 x 12 half px, piece mean z).
- Homogeneous null (Gaussian noise at the zone's median level with the frame's a, b): false pieces per zone at piece
  mean z >= 4 (the spike's Z_PIECE): 1.10 (ISO < 6400) / 1.62 (ISO >= 6400); >= 4.5: 0.08 / 0.07; >= 5: 0.00 / 0.02.
- Real G1 planes at z >= 5: median 255 pieces per zone (q10 100) at ISO < 6400; 57 (q10 18) at ISO 8000-12800.
- An empirical a-contrario threshold z >= 5 (expected false pieces per zone <= 0.02) keeps dozens of real edge pieces per
  zone at ISO 12800. **Detection is not the bottleneck on these bursts.**
- Caution (measured): a null whose variance follows the real brightness map while the detector assumes a flat level
  gives 34-36 false pieces per zone at z >= 4. The z score is only as good as its local variance; the detector takes it
  from the 2-px smoothed mean of the same plane, which is right on flat areas and biased across strong brightness steps
  (untested).

### P4. Fit models on the detected pieces (decode, same 84 frames, 371 within-burst pairs)
Pieces detected on G1, fitted on G2 at true sensor positions (independent noise). M0 = the Edge Spread model (base +
amplitude x erf or Gaussian line, band +-12 sensor px); M1 = the report's VARPRO model (adds a background slope); M2 =
the slope model on the edge core only (band +-5 sensor px).
- Reduced chi2 (median) by t band 6-15 / 15-30 / 30-60 / >= 60: M0 1.87 / 2.90 / 4.63 / 8.34; M1 2.19 / 4.14 / 6.25 /
  10.81; M2 (t 6-15 / 15-30 / 30-60) 3.31 / 4.20 / 4.32. **The slope term does not fix the misfit**; even the +-5 px core
  does not fit. Slope and a wide erf are nearly collinear: pieces with t >= 6 fall from 91 % (M0) to 72 % (M1) and 27 %
  (M2).
- Within-burst pair accuracy: v1 0.922, JPEG fa_p 0.935, e1_t75 0.900, e1_p 0.865. Pools of per-piece log2 sigma
  (weighted median, q25, median of the top 20 % by t, median of chi2r-valid pieces): M0 0.628-0.712, M1 0.623-0.768,
  M2 0.531-0.714 (coverage 0.93).
- Shorter pieces (6 x 6 half px; the report's curvature argument): chi2r drops a little (M0 t >= 30: 5.32 to 4.69; M2
  4.34 to 3.41), pair accuracy M0 0.606-0.782, M1 0.679-0.774. Curvature is a minor part of the misfit.
- Reading: a parametric width per edge does not rank frames on real bird scenes, with or without the report's changes.
  The JPEG library statistic (steepness relative to contrast at the steepest points, tile quantiles) does. Natural edges
  carry shading, neighbouring structure and non-Gaussian PSFs (OLPF, defocus disc); a full-profile model absorbs them
  into sigma.

### P5. Edge-gated cross ratio (decode, same 84 frames)
`proto/2026-10-07-probe-edge-gated-cross.py`. G2 shifted onto the G1 positions by a Fourier phase ramp; band images of G1
and G2s (REF 0.05-0.10, B2 0.15-0.25 cycles per half px, as v1); r = log10(sum B2 G1 x B2 G2s / sum REF G1 x REF G2s) over
a mask. Masks: whole zone; pieces detected on G1 (z >= 5) dilated by 3 half px; pieces detected on (R + B) / 2 (no shared
noise with the greens).
- Within-burst: zone 0.836, G1 mask 0.841, RB mask 0.841; v2 0.887; v1 0.922. The masks cover a median 57 % of the zone
  on these edge-rich bird zones, so they gate little. **Neutral here**; its test case (thin line on flat sky, mixed bokeh)
  is not in these bursts. This crude form lacks v1's G x (R+B) cross and posterior; a fair test must gate inside v1.

### P6. Within-burst accuracy of the existing readings by ISO band (854 set, all 839 rows, no decode)
- ISO 1600-5000 (4570 pairs): v1 0.902, fa_p 0.907, e1_t75 0.893, fa_tile75 0.876, e0_t75 0.827.
- ISO >= 6400 (890 pairs): v1 0.893, fa_p 0.737, fa_tile75 0.700, e0_t75 0.676, e1_t75 0.667, e1_p 0.644.
- e1's high-ISO loss is inside bursts, not only a cross-scene calibration offset: a noise failure of the steepness
  statistic on a denoised grey.

### Numerical checks of report formulas (`proto/2026-10-07-gemini2-checks.py`, synthetic)
- Gradient-magnitude null (p4 table): measured E|grad Y| 19.82 for v = 1000; derived sqrt(pi v / 8) = 19.82; the report's
  sqrt(pi v / 4) = 28.02 is high by sqrt(2).
- Curvature (p10): mean offset L^2 / (24 R) and variance L^4 / (720 R^2) confirmed (L 24, R 50: var 0.1843 both).
- Path integration (p5): with gradient SNR 1.5 per px over L = 12 px, an LSD-style alignment count (p = 1/8, N_tests
  2e5) reaches NFA < 1 in 3.0 % of trials; the matched sum of the gradient along the normal reaches it in 78 %. At SNR
  2.5: 37.7 % vs 100 %. The report's "1.5 sqrt(12) = 5.2 sigma passes NFA" is the matched-sum number attached to the
  orientation-count test.

### Lens-correction flags (exiftool, read only)
- Canon maker notes carry DistortionCorrectionSetting, ChromaticAberrationSetting, DigitalLensOptimizerSetting,
  PeripheralIlluminationCorr. 24 sampled park1 R5 Mark II files: distortion, CA and DLO Off; peripheral illumination
  On (a gain map: it changes JPEG tone, not edge positions).

## 2. Claim-by-claim triage (report page; our evidence)

### Already tried here (our number)
- p1-2 affine noise model a S + b, b from the masked strip, a from the green residual; G1, G2 noise independent: Frame
  Noise (`field/framenoise.py`), v2. Correct.
- p2-3 dual-green cross structure tensor and its coherence: reviewed in `notes/eagle/2026-10-07-gemini-review.md`
  (false-alarm rate 34x the claim; the cross tensor is not positive semi-definite, so coherence is unbounded; lambda1
  saturates at about 1.1 half px). Not changed by this report.
- p9 "no detail" by a G1 x G2 high-band chi-square: the v2 state; too conservative (303 of 380 frames nodetail).
- p12-13 variable projection (linear parameters in closed form, grid over x0, sigma): es.fit_grid and e2 already do this.
  The background slope is new: P4 (no chi2 fix; within-burst 0.62-0.77).
- p13 step vs line model choice (AICc): es picks the lower chi2 of erf and Gaussian line (same parameter count; same
  decision).
- p15-16 joint ML width shared along a contour: Edge Spread shares sigma per contour (0.488).
- p14 "median fails in mixed zones; low percentiles latch onto noise-narrowed fits": both seen (e2 R52_1761 median 6.4 px;
  Edge Spread sharpest credible picks grass or noise-favoured contours, P2).
- p16-17 quadrature blur budget, Airy sigma 0.42 lambda N / p: KNOWLEDGE.md section 7 and 7a; Diffraction Correction.

### Contradicted by our data
- p15 "uncertainty-weighted modal clustering isolates the subject and is robust": P1, 0.47-0.61 AUC, worse than best10.
- p12 "VARPRO with a background slope gives stable widths at ISO 25600": P4, chi2r 2-11 on real pieces, and the widths
  do not rank frames (pair accuracy 0.62-0.77 against v1 0.92).
- p2-5 implicit premise that detection is the bottleneck at high ISO: P2 and P3 (87 % of contours confirmed on the
  independent plane at ISO >= 6400; dozens of pieces per zone above an empirical NFA of 0.02 at ISO 12800).
- p9 "kappa > 0.7 edges vs kappa < 0.3 texture" and "L >= 8 removes micro-texture": untested as such, but the related
  chi2 gate of Edge Spread removed real edges along with texture (P2); a coherence gate on the noisy cross tensor has the
  false-alarm problems of the first review.

### Wrong (mathematics or facts)
- p4 table: null gradient magnitude sqrt(pi/4 (a Y + b)); correct sqrt(pi/8 (a Y + b)) (checked).
- p5: "a 1.5 sigma step accumulates 5.2 sigma over 12 px and passes the NFA test": true for a matched sum, false for the
  binomial alignment count the report uses (3 % vs 78 % detection, checked).
- p17 "sigma_pixel = 0.289 half-res px": the photosite aperture is one sensor pitch, sigma 0.289 SENSOR px = 0.144
  half-res px; half-res sampling does not widen the aperture. The low-pass filter (about 0.5 sensor px, inferred) is
  missing from the budget, and the Gaussian Airy approximation under-predicts the exact diffraction loss in band ratios
  by about 2x at f/5.6 (KNOWLEDGE.md 7a). The f/4 and f/11 worked examples inherit both errors.
- p17-18 sigma_intrinsic = sqrt(sigma^2 - sigma_diff^2 - sigma_pix^2): correct algebra, but unstable near the floor
  (infinite slope at sigma = floor; noise below the floor clips to 0). Report log2(sigma / floor) instead.
- p7 "weight edges inversely by JPEG contrast / RAW contrast to remove sharpening": that ratio is set mainly by the tone
  curve at the edge's brightness, not by sharpening.
- p9 second "no detail" test, residual variance of (G1 - G2) / sqrt(2) <= 1.05 (a Y + b): circular when a is estimated
  from the same residual (our Frame Noise does this), and the residual carries signal at sharp edges (G1 and G2 sit one
  sensor px apart diagonally).
- p8, p14 numbers (subject sigma 0.4-1.2 half px, background 2.5-8, noise fits 0.1-0.2), p5 "NFA 1e-20 on true edges",
  p19 latencies (0.25 / 0.35 / 1.2 / 0.2 ms), p13 "12 us per edge": no source (reference 34 is "unknown_url"); our
  measured sharp-frame widths are 2-4.7 sensor px per contour on f/10 bursts and s0 (10th percentile, N <= 5.6) 1.73.
- Several references are forum threads, an AI-image-detection blog and diffusion-model papers (refs 16, 22, 25, 31, 32,
  39); none is a measurement on camera RAW edges.

### Plausible and untested here (candidates)
- p18 edge-gated spectral cross-power R_edge: P5 neutral on edge-rich zones; untested where it should win. Spike S2.
- p3-4 a-contrario (NFA) control of detection: the principle is right; use a matched-filter statistic with a threshold
  calibrated on a simulated null of the frame's own noise model (P3: z >= 5 gives <= 0.02 false pieces per zone), not
  orientation counts.
- p5-7 detect in the JPEG, measure in the RAW: sound as a selection device (the edges the user sees in the JPEG), not as
  a sensitivity gain (the JPEG is a function of the RAW; P3 shows RAW detection already finds the edges). Alignment:
  nominal mapping x_RAW = (x_JPEG - crop origin) / 2 per plane with its CFA offset when the maker-note
  DistortionCorrectionSetting is Off (park1: Off); phase correlation (p7, the parabola vertex formula is correct) when On.
- p10-11 curvature bound on the profile length (formula checked): a real but minor bias here (P4, short pieces).
- p20 one feature vector [width, R_edge, JPEG edge, ln noise] in a small logistic model: that is the Fusion form.

### Correct facts
- R5 Mark II JPEG 8192 x 5464 (exiftool: CroppedImageWidth 8192, height 5464; sensor width 8480 incl. masked area).
- Sagitta, VARPRO linear algebra, the parabola sub-pixel vertex, the Airy core sigma 0.42 lambda N / p.

## 3. What the record and probes now say about RAW edges

- Fitted edge widths (erf / line, any pooling) do not rank frames: e2 0.62-0.67, Edge Spread 0.488-0.667, P4 0.53-0.78
  within-burst. Stop spending spikes on per-edge parametric width for ranking.
- Steepness relative to local contrast at the steepest points, pooled by tile quantiles, does rank: JPEG fa_p 0.935, e1
  0.900 within-burst on P4's bursts; e1 0.893 at ISO 1600-5000 on the 854 set. It fails at ISO >= 6400 inside bursts
  (e1 0.667), where v1 holds (0.893).
- The synthetic split-green test (below) shows the mechanism: on a noisy (or denoised-with-residual) grey the squared
  fine gradient carries noise energy, so low-contrast edges and noise read maximally steep; a G1 x G2 cross product
  removes that bias.

## 4. Retrofit onto existing code and data

### (a) Edge detection at high noise in the Bayer data
- Keep `es.detect_pieces` (matched oriented filters with the frame's a, b; P3 calibrates it). Change only the piece
  threshold to the simulated-null value (piece mean z >= 5) and run detection on a plane whose noise is independent of
  the measuring planes: (R + B) / 2, variance (a_R m_R + b_R + a_B m_B + b_B) / 4 (P5 code `piece_mask` uses a/2 and
  (b_R + b_B)/4, which ignores the blue shot gain 1.18-1.22 of the R5 Mark II: slightly liberal), or fold G1/G2 as es does.
- G1/G2 agreement is used as a measurement (cross products), not as a detector: P2 shows 87-93 % confirmation anyway.
- Path following: the NMS connected components cut into tiles already integrate along the edge; no LSD needed.
- Local variance: z needs a variance from a mean that is not smeared across the edge. Option: the minimum of the
  smoothed means on the two sides of the candidate normal (untested; P3 caution).

### (b) JPEG-detect, RAW-measure
- The library already returns outline points (`sharp_debug_point`: x, y, sigma, weight, ratio, amp, pass; `libview` d
  ['points']) and the steepness candidate tiles (edges_c / edges_n layers). No gradient direction is exported; take it
  from the RAW structure tensor at the point (es.detect_pieces does this per piece) or add it to the struct (a sharplib
  ABI change in both repositories).
- Mapping: JPEG pixel to sensor px via the crop origin (rawcrop 'crop'), then to each plane with its CFA offset. Gate on
  DistortionCorrectionSetting Off; otherwise skip the frame or align by phase correlation on the zone.
- Use: as an arm of S1 (points from the JPEG instead of the RAW mask), to see whether "the edges the user sees" beat the
  RAW-detected set. Not a sensitivity fix.

### (c) Pooling within a zone
- Use the library's pooling, which works on the JPEG: per 32 half-px tile the median of the top 10 % points by contrast,
  then the 75th percentile over the zone's qualified tiles. It is local (a thin line on sky fills its tile), resists
  bokeh (bokeh tiles sit at the low end) and avoids the extreme-value bias of a zone minimum.
- Do not use: a zone minimum (sharpest credible), modal clustering, or a median over all edges.

## 5. Spike plan (for magpie to brief; ranked)

Common protocol: 854 set (839 rows, the user's HUMAN grades, target a and b), burst bootstrap 2000, seed 20261006;
paired differences vs v1 (lum_r2post) and vs the best existing edge reading (e1_t75); per measured-noise tertile (zone
SNR, as the regime-vote note) and per ISO band; within-burst pair accuracy; Fusion add-on (merged5 LOBO ridge 5, the
candidate next to v1 and in place of v1). Picks: round-2 tiles (FB flat-background 77, J-picked 159; HUMAN picks),
round-3 picks (n 119, HUMAN; ISO < 1600 n 14), round-4 picks (104 items, HUMAN), round-5 blind grades (84 local items,
HUMAN). Decodes: rawdetail_v2.prepare per zone (about 90 ms); 854 zones x 8 workers is minutes. No agent labels.

### S1. Split-Green Steepness (proposed name "Edge Steepness", `es_steep`) - first
- Hypothesis: e1's within-burst collapse at ISO >= 6400 (0.667 vs v1 0.893) is the noise bias of the squared fine
  gradient; replacing |grad L|^2 by grad G1 . grad G2s (G2 Fourier-shifted to the G1 positions) removes it while keeping
  the JPEG-like locality that wins at low ISO (round-3 ISO < 1600: JPEG 0.93 agreement, v1 0.07).
- Method: `notes/eagle/proto/2026-10-07-split-green-steepness.py` (estimator and synthetic test). Per zone: pieces from
  (R + B)/2 detection at z >= 5 (arm A) or the JPEG library's passing outline points (arm B); per piece the means of
  Q_f = grad_f G1 . grad_f G2s and Q_c (scales 0.7 and 2.0 half px) over its pixels; rho^2 = mean Q_f / mean Q_c; gate
  mean Q_c >= 4 x its null sd (from a, b; derive in the spike); per 32 half-px tile the median rho of the top 10 % pieces
  by mean Q_c; zone = 75th percentile over tiles with >= 3 pieces; "nodetail" when no tile qualifies. Report rho and
  sigma_eq = 2 sqrt((sc^2 - rho^2 sf^2)/(rho^2 - 1)) sensor px.
- Synthetic (measured, 20 edges per cell, C = 800 on 600 DN, 96 px zone): cross sigma median 0.93-0.96 / 1.14-1.16 /
  1.57-1.61 / 2.46-2.56 for true 0.7 / 1.0 / 1.5 / 2.5 at ISO 100-12800 (monotone; the small-sigma offset is the half-res
  sampling and fine scale, a fixed calibration). Naive (L) reads 0.86 / 1.06 / 1.46 / 2.22 at ISO 12800. Low contrast
  C = 200, true 0.7: cross 0.86-0.95 (q10-q90 0.00-1.66 at ISO 12800), naive 0.26 (6400) and 0.00 (12800): naive calls
  noise-dominated edges maximally sharp. Pure noise: naive 0.00 (sharp), cross undefined in 70-90 % (the Q_c gate must
  reject the rest).
- Predicted wins: ISO >= 6400 within bursts; FB tiles (local like e1: 77 of 77); round-3 ISO < 1600 (JPEG-like).
  Losses: low-contrast-only subjects at ISO >= 12800 (nodetail); motion blur (orientation-pooled; add a per-orientation
  output later); sharp clutter in the zone (grass), shared with every zone reading.
- Kill: within-burst at ISO >= 6400 below 0.80, or pooled 854 AUC not above e1 by >= 0.03 [CI lower > 0], or round-3
  ISO < 1600 agreement below 0.5. Keep as a Fusion term only with LOBO gain >= +0.005 (CI lower > 0) or >= +0.02 in the
  noisiest tertile.
- Budget: 6 FFTs of a 128 x 128 window plus per-piece sums: about 1-3 ms numpy, under 1 ms C++ (estimate, not
  measured).
- Why the test can see it: 890 within-burst pairs at ISO >= 6400 (e1 0.667 vs v1 0.893) and 4570 at 1600-5000; the
  predicted move is 0.15-0.2, far above the pair-accuracy noise.

### S2. Edge Gated Cross (masked v1, `v1_edge`) - second
- Hypothesis: v1 restricted to pixels near edges fixes area dilution (FB tiles: v1 30 of 77 sharp) and mixed zones
  without losing v1's noise handling at high ISO.
- Method: inside v1's own estimator (G x (R+B) cross, same bins, posterior), compute band images first and gate the
  cross products by the S1 piece mask dilated by 3 half px (gating after band filtering avoids the spectral leakage of a
  spatial mask applied before the FFT). Fall back to the whole zone when the mask covers < 2 % of it.
  Prototype of the gating: `notes/eagle/proto/2026-10-07-probe-edge-gated-cross.py`.
- P5 (measured): neutral on edge-rich bursts (0.841 vs zone 0.836); the crude G1 x G2 form is 0.08 below v1 there.
- Predicted wins: FB tiles, thin lines on sky, sharp subject plus bokeh. No fix for low-ISO texture false sharp.
- Kill: FB tiles sharp <= 50 of 77, or 854 paired vs v1 below -0.01 with CI below 0.
- Budget: band images (4 FFTs) plus masked sums, about 1 ms.

### S3. Edge Crisp calibration (`crisp_edge`) on S1 - third, only if S1 survives
- Hypothesis: sigma_eq from S1 is a stable absolute width for sharp frames of one body, lens and aperture, so a top
  level above "sharp" can be shown.
- Method: on frames the user graded sharp, per body / lens / N: median and spread of log2 sigma_eq; floor model
  sigma_floor^2 = pixel (0.289 sensor px)^2 + OLPF^2 + diffraction (exact MTF, `field/diffraction.py`), with OLPF fitted
  per body as the residual of the sharpest decile at N <= 5.6 (not assumed). Reading crisp_edge = log2(sigma_eq /
  sigma_floor) (not the report's quadrature subtraction).
- Kill: between-shoot spread of the sharp-frame median > 0.15 log2 at fixed body, lens and N, or within-burst sharp-frame
  sd > 0.2 log2.
- Detail Crisp (`crisp_detail`): the S2 band ratio restricted to texture pieces (short contours, not edges), on the same
  sharp-frame calibration; the fine-texture counterpart of crisp_edge.

## 6. Guesses and open items
- Why real edges misfit an erf at +-5 px (P4): PSF shape (4-spot OLPF, defocus disc), neighbouring structure, and
  non-step scene profiles (feather shading) are the candidates; not separated.
- Whether the JPEG-point arm of S1 beats the RAW-mask arm: unknown; the user grades what the JPEG shows, which favours it.
- Pattern noise (R5 Mark II GxRB coherence floor) is not in the P3 null; the real false-alarm count may be higher.
