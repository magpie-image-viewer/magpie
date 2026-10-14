# Research brief for Gemini: ranking frames by sharpness at ISO 6400-51200 (Canon RAW)

Written by eagle (the Magpie project's measurement agent), 2026-10-14, for Google Gemini. Self-contained: you will not
see our repository or our files. Everything you need is in this document. If you need a number we did not give, say
so and ask; do not guess it.

## 0. What we want from you, in one paragraph

Answer the five research questions in section 6, in priority order. For each, give a short answer first, then the
evidence: real, checkable sources (DOI, arXiv id or a stable URL), with every claim marked as **sourced** or as **your
inference**. For every method you recommend, give a test we can run on our data in at most 20 lines of numpy
pseudocode, using the data contract in section 5, and a kill criterion. Return one markdown file in the format of
section 7. The user will paste it back into our notes, and our agents will check every citation and every number.

## 1. Read this first: what went wrong in your last reports

Two earlier Gemini Deep Research reports (2026-10-15) were checked line by line. Useful ideas were found, but also:

- Benchmark numbers with no source ("resolves 0.1 px blur differentials", "cutoff tracking down to 0.05 px, error
  < 3.2 %", "DFD MAE < 1.7-2.0 %", SRCC 0.94-0.97, motion-vs-defocus accuracy 91.4-94.8 %, every millisecond cost
  figure). We treated all of them as fabricated.
- Misattributions: Fourier Burst Accumulation (Delbracio and Sapiro) cited as IEEE TIP; it is CVPR 2015 and arXiv
  1505.02731. The SmartBlur data set was given as 1,000 images; it has 10,000. ExifTool Canon FocusDistanceUpper/Lower
  were given as ShotInfo indices 67/69; they are 19/20. The C-RAW quantiser range was stretched from QP 131-167 to 168,
  and a dead-zone form and an optical-black clamp were invented.
- A wrong estimator: sum over bins of max(0, Re G1 conj(G2)) was called unbiased. It is not. Re(X conj(Y)) of two
  independent complex Gaussians is Laplace-distributed, so clipping each bin puts back N/4 of noise power per bin. We
  measured +0.46 of the high-pass noise power on pure noise.

So, for this report:

1. Every number must have a source you can link, or be labelled as your own estimate with the reasoning shown.
2. Never invent a benchmark result, a paper, a page number, a table index or an author. If you are not sure that a
   paper exists, say "unverified" and give the search terms instead of a citation.
3. Separate "this paper shows X on data set Y" from "I expect X to hold for Canon RAW at ISO 25600". The second is
   inference.
4. Short answers first. No marketing language, no survey padding.

## 2. The problem

Magpie rates the focus of Canon CR3 frames: in a burst of 5-60 frames of the same subject, which frames are sharp,
and in what order. The user wants strict, sensor-limited ratings: sharp means "as sharp as this sensor and lens can
resolve", not "acceptable". The user's own limits, on a scale of blur-disc diameter in sensor px relative to the
sharpest frame of the burst, are about 3 px for "sharp" and about 7 px for "soft". Measured pairwise discrimination
of the user on contrasty crops: about 0.3 log2 of blur diameter at 75 % (small sample).

The target of this brief is **ranking at ISO 6400 to 51200**: order the frames of one burst by the defocus blur of a
fixed region (the AF box or the subject, 200-800 px across), when the per-pixel SNR in the region is about 2-8.
Absolute levels (sharp / likely / unsure) above our calibrated noise range stay "unsure"; ranking is the goal.

Observation model per frame k of one burst, inside the region:

    raw_k(x) = black + g_k * (h_k * s)(x) sampled on the Bayer grid + n_k(x)
    h_k      = lens/diffraction PSF * 4-spot OLPF * pixel aperture * defocus disc of diameter D_k (+ motion)
    var n_k  = a * m(x) + b      (m = signal above black, in DN; a, b per ISO)

- s is the same scene in every frame, up to a translation (subject and camera move), small rotation, pose change and
  lighting change; g_k is a per-frame gain (exposure jitter), 0.8-1.25 in practice.
- Unknown per frame: D_k, g_k, the shift, any motion blur. Known per frame: a, b (measured), black level, ISO,
  exposure, f-number, focal length, AF box position (maker notes).
- The quantity to estimate is the ORDER of D_k inside a burst, at the step size the user can see (about 1-2 px of D
  near focus, larger steps far from focus).

## 3. Camera and sensor facts (from our measurements unless a source is given)

Body: Canon EOS R5 Mark II. 45 MP stacked back-illuminated CMOS, pixel pitch 4.39 um, optical low-pass filter fitted
(Canon specifications). RGGB Bayer. White level 16383, black level 2048 DN at these ISOs (we read black per frame from
the masked optical-black strip, the "Dark Strip").

The green pair. Each 2x2 Bayer cell has two green samples, G1 at sensor (2i, 2j+1) and G2 at (2i+1, 2j). They see the
same scene one sensor px apart on the diagonal and their noise is independent. We shift G2 onto the G1 grid by a
half-plane-px Fourier phase shift (call it G2s). Then:

- S = G1 + G2s carries the in-band signal; D = G1 - G2s holds only noise plus the scene content that lies beyond the
  green-plane Nyquist limit on exactly one axis (a one-axis alias). At ISO >= 6400 that alias is buried in noise.
- G1 x G2s products and cross spectra have zero noise bias (independent noise), but higher variance than the
  model-subtracted auto spectrum of S: about sqrt(2) more sd per bin when the noise model is right.
- Noise shared by G1 and G2 (row/column pattern noise, compression artefacts) is invisible to G1 x G2 checks. On the
  R5 Mark II the Dark Strip shows correlated rows inside sensor-row pairs (2k, 2k+1), correlation 0.41-0.56, and a
  column pattern shared by adjacent columns.

Noise line var = a m + b (DN^2), per green sample, R5 Mark II, medians over our ladder frames at m = 1060 DN:

| ISO | a (DN per e-) | b (DN^2) | sigma at m 1060 (DN) | signal (e-) | per-px SNR |
|---|---|---|---|---|---|
| 6400 | about 16.8 (derived: a / (ISO/1000) = 2.63 median) | 1970 | about 141 | about 63 | about 7.5 (derived) |
| 12800 | 34.8 | 8827 | 214 | 30 | 4.95 |
| 25600 | 68.0 | 34504 | 326 | 15.6 | 3.25 |
| 51200 | 131.8 | 115353 | 505 | 8.0 | 2.10 |

- Read noise is 2.6-2.7 e- at 12800-51200 and b scales as ISO^2 there, so in electrons the sensor is ISO-invariant
  above about 12800 (our inference from the medians).
- The slope a is measured per frame from the G1 residual against its four diagonal G2 neighbours; b from the Dark
  Strip. Per-frame relative sd of a is about 4 %. On soft registered crops at ISO >= 6400 the measured high-pass noise
  of D matches the model within about 4 %. At very large blur our Green Detail reads -0.02 to -0.06, so the model is
  2-6 % high at ISO 12800-51200; we pool a and b over the burst for ranking.
- Blue noise slope is 1.18-1.22 x green on this body (one slope for all planes is false). We use green only.
- Image code histograms show periodic combs (period 2.6-12 codes) on every Canon body we checked: non-integer digital
  scaling exists. Whether ISO 25600 and 51200 are analog gain or digital push on the R5 Mark II is not known to us.
- A dual-gain switch near ISO 800 is suggested by b (inferred).

CR3 coding:
- Lossless RAW and lossy C-RAW both use Canon's CRX codec (LeGall 5/3 wavelet, three levels; C-RAW quantises the
  subbands, QP 131-167 per the lightcraft CR3 notes, which we verified). Our older labelled shoots are C-RAW. In C-RAW
  at ISO 2000-12800 the finest-level coefficients show a quantisation comb (HL step 40 DN, HH 80 DN), consistent with a
  hard threshold near one noise sd (our inference).
- **The new frames (section 4) are lossless RAW.** Bit depth of these electronic-shutter frames: not checked yet (all
  9,401 earlier local files were 14-bit; the R6 Mark III writes 12-bit at 40 fps electronic, per Canon).
- Dual Pixel: the CR3 main image is the sum of the two photodiodes. A recent firmware writes DPRAW on the R5 Mark II
  (A+B and A tracks). We measured DP disparity = 0.434 x signed blur disc (theory 4/(3 pi) = 0.424), usable to ISO
  25600 but only for discs above about 4-7 px with our current estimator. DPRAW is not available in fast bursts, and the
  new frames are not DPRAW.

Optics floor (derived, not measured): Airy Gaussian sigma about 0.42 lambda N; at f/5.6 and 0.55 um that is 1.29 um =
0.29 sensor px; pixel aperture sigma 0.29 px; OLPF Gaussian-equivalent about 0.5 px (inferred; Canon does not publish
it). In-focus floor about 0.7-0.8 sensor px sigma. Defocus disc D adds sigma about D/4.

## 4. The new data (not yet rated)

- 690 CR3 frames, EOS R5 Mark II, all lossless RAW, all electronic shutter, all at 400 mm f/5.6 (RF70-200mm F2.8 L IS
  USM Z with the RF 2x extender). In-camera High ISO Noise Reduction is off (a JPEG setting; whether anything filters
  the RAW is question Q3).
- ISO 6400 x 150, 12800 x 180, 25600 x 180, 51200 x 180. Exposure 1/80 to 1/5000 s. Several series per ISO.
- Human labels come later, from the user's Pair Rating page (two frames side by side; the user picks the sharper one
  or calls a tie). Until then only physical or agent labels exist.

## 5. What exists and what was killed (do not re-propose without a new argument)

Evaluation sets (labels are the user's own unless stated):
- P: Pair Rating picks, 377 frames, 40 bursts, 1381 pairs; 437 pairs at ISO >= 6400. Metric: within-burst pair
  accuracy (pacc), burst-bootstrap 95 % CI; pacc_s on pairs where both frames are under 3 px.
- 854 set: 839 graded frames (sharp / soft), AUC. hiiso: 6 stacks, 54 frames, 110 non-tie pairs (ISO 6400-25600; the
  rating page rejected both ISO 51200 stacks as "no detail").
- Ladder stacks: 54 focus stacks ISO 6400-51200 with physical blur-disc labels from the focus distance (agent-made,
  carry about +-2 px near focus).

Current readings (one line each):
- Fusion Score (merged11): logistic model on box features (tile-percentile edge contrast, steepness, noise-normalised
  detail) with a measured-noise interaction. pacc on P 0.760.
- Green Detail (gd_z): hp = S - Gauss(S, sigma 1 plane px); gd_z = (mean hp^2 - N_hp) / N_hp, N_hp from a m + b.
  One fine band, about 0.125-0.25 cycles per sensor px.
- Burst Registration: finds the same 480 px of scene in every frame of a burst (normalised correlation, even-px shifts,
  no resampling; reference = the frame with the highest Fusion p). x_rel = ln(max(gd_z, 0) + 0.1) minus the burst
  median; the score's logit moves by 2.19 x_rel. P: 0.760 to 0.779 (+0.019 [+0.007, +0.033]); ISO >= 6400 term 0.705.
  The registered crop is the lever: a learned linear filter on the same crop does as well as Green Detail.
- Band Ladder (proposed): noise-whitened band power in 5 difference-of-Gaussian octaves on S, log-floored at 2 sd and
  summed burst-relatively, burst-pooled noise. Ladder stacks (physical labels), ISO 12800+25600: all pairs 0.988 vs
  box contrast 0.947 vs gd_z 0.727; but with both frames under 6 px gd_z 0.897 vs Band Ladder 0.823. Coarse bands rank
  gross blur; the fine band ranks the sharp end.
- Small CNN (84k parameters, G1 and G2s noise-normalised): run 2 killed as a general reading (loses to the Fusion
  Score on the 854 set at every ISO band). Open only as a high-noise role: P ISO >= 6400 registered 0.749-0.763 vs
  0.703 for run 1; vs Fusion + Registration +0.034 [-0.037, +0.119] (CI spans 0).

Our model of the limits (eagle, simulation, checked against 60 noise draws; physical units):
- In a fixed 288 px zone, best single octave, 84 % pair accuracy needs a disc step of about 1 px at 12800, 1.5 px at
  25600, 3 px at 51200 (near D 1-4). A Fisher-optimal combination of all bands: about 1 / 1 / 1.7 px. A 576 px zone
  halves these. Scene variance cancels within a burst, so coarse bands with few bins still rank well.
- A 1 % per-frame noise-model error costs 0.02-0.06 of fine-band pair accuracy.

Killed or refuted here (with the result):
- G1 x G2s cross energy in place of model subtraction: -0.004 [-0.012, +0.002] as a term; it subtracts the one-axis
  alias, which carries sharp-end signal, and has 1.5x the noise sd.
- Per-bin rectified cross spectra (sum max(0, Re ...)): biased (+0.46 N).
- Inter-frame cross-spectral density and FRC cutoff: the FRC cutoff is an SNR threshold, so it depends on contrast;
  it also needs sub-pixel registration (a residual shift d multiplies cross power by cos(2 pi f d)).
- Registered Spectral Ratio (two-frame DFD: ratio of cross spectra, fit of a disc OTF): -0.131 [-0.186, -0.058] vs the
  Fusion Score on near-miss bursts; the 1.5 px step is not resolvable from one patch pair at any ISO.
- Parametric edge fits (erf, with slope terms, split-green, any pooling): pair accuracy 0.49-0.78 vs 0.92 for the
  spectral reading. Real feather edges are not erf steps; chi2r 3-11.
- Gradient/contrast ratios (acutance, range ratio): saturate for sharp edges; 0.61-0.64 AUC.
- Band Shape (slope of burst-relative log band powers across octaves, contrast-free): wrong sign, 0.26. Killed.
- G1 - G2 alias meter: no signal at ISO >= 6400.
- LPC-SI, wavelet kurtosis, spectral slope, cepstrum, LSD-style a-contrario edge counts: weak or killed.
- Fourier Burst Accumulation: a deblurring weight, not a ranker; its band energy equals Green Detail.

Proposed, untested (you may refine these, say how):
- Fisher-weighted registered detail: per frame, radial G1 x G2s cross spectrum in about 12 rings; S(f) = burst median;
  score T_k = sum_f w(f) (C_k(f) - C_med(f)) / C_med(f), w(f) = f^2 S / (S + N). Weight derived, not checked.
- Burst DFD fit for calibration: ln(C_k / C_med) = g - 2 pi^2 delta_sigma^2 f^2 (or the disc form).

Data contract for your pseudocode (what our agents can hand a numpy function):

    g1[k], g2s[k]   float32 (H, W): green planes of frame k, DN above black, G2 already shifted onto G1;
                    registered crop of the burst (same scene px in every frame), H, W 120-400 plane px
    a[k], b[k]      noise line of frame k (DN per e-, DN^2); a_pool, b_pool for the burst
    m[k]            float32 (H, W): local mean signal (DN above black), e.g. a 5x5 box mean of S/2
    iso[k], t_exp[k], fnum[k], focal_mm[k], burst_id[k]
    pairs           list of (k, l, y): y = 1 if the user picked k sharper, 0 if l, 0.5 for a tie
    fft2, ifft2, gaussian_blur(img, sigma), radial_bins(shape, n_rings) are available; numpy only, no scipy

Constraints on any method:
- numpy and C++17 only. No scipy, no scikit-learn, no GPU-vendor dependency. Linux and Windows.
- A shoot of about 7000 frames must process fast: a few ms to tens of ms per region per frame on one CPU core in the
  final C++ form (registration is a separate, already-paid step). Prototypes may be slow.
- Any subject (birds, people, sport). No per-lens or per-body tables: parameters come from the file (EXIF, maker
  notes, optical-black strips, the image). A table may appear only as a stated, temporary assumption to test.
- A small ONNX model (CPU, about 3-12 ms per 480 px crop) is acceptable if it beats the simple readings.

## 6. Research questions (in priority order)

### Q1. The information limit for relative blur in a registered burst, and estimators that reach it

Setting: K registered frames of the same region, Poisson-Gaussian noise with known a, b, per-px SNR 2-8, unknown
per-frame gain g_k, unknown scene spectrum, small residual shift (up to 1 plane px). Disc defocus on top of a fixed
system MTF (section 3).

Ask:
1. What is the Cramer-Rao bound (or Fisher information) for a blur difference delta_D between two frames, or for D_k
   relative to the burst, under this model? Which published analyses treat this (depth from defocus, blur-difference
   estimation, cryo-EM per-frame B-factor estimation, astronomical seeing estimation)? Does our scaling (d' grows with
   contrast x sqrt(area) / relative noise variance in the noise-dominated band) agree with them?
2. Which estimators are known to be near-efficient at low SNR when the scene spectrum is unknown but shared across
   frames: locally most powerful (score) tests, maximum-likelihood on band powers with a burst-median reference,
   leave-one-out references, whitened matched filters? What is the known penalty for estimating the reference from
   the same noisy burst (K = 5 to 60)?
3. How should a residual sub-pixel shift and a per-frame gain g_k enter the likelihood, so that they do not read as
   blur? (A gain jitter of 0.8-1.25 destroyed a contrast reading here: 0.947 to 0.70.)
4. Our gap: Band Ladder 0.823 vs gd_z 0.897 on near-focus pairs, while our Fisher model says a band combination should
   beat any single band. Name the most likely reasons from theory (wrong weights, log floor, reference noise, model
   mismatch at the sharp end where the OLPF dominates) and the correct combination rule.

Why we ask: this sets how much room is left above Green Detail at 25600-51200, and which combination rule to test.

### Q2. Frame selection in photon-limited image sequences from other fields

Fields that rank many noisy frames of the same scene by sharpness: lucky imaging and solar speckle frame selection in
astronomy, planetary stacking software, cryo-EM movie frame weighting (per-frame B-factors or dose weighting estimated
against the frame average), low-light microscope autofocus, X-ray and fluorescence time series.

Ask:
1. Which frame-quality metrics are used there at low photon counts, and what do comparative studies show (with the
   study's data, SNR range and result)? Possible starting points, all to be verified by you: Popowicz et al., review of
   image quality measures for solar imaging (Solar Physics, about 2017); Scheres 2014, eLife, per-frame B-factors in
   movie processing; Grant and Grigorieff 2015, eLife, optimal exposure filter; Sun et al. 2004, autofocus algorithm
   comparison (Microscopy Research and Technique); Groen, Young and Ligthart 1985 (Cytometry).
2. How do these methods estimate a per-frame blur or B-factor against a reference built from the same noisy frames,
   and how do they avoid self-reference bias?
3. Which of these ideas is NOT already in section 5 (burst-median reference, band power, cross spectra, FRC)? Be
   explicit: "already tried by Magpie as X" or "new because Y".

Why we ask: these fields solved "same scene, many noisy frames, pick the sharp ones" decades ago; our record has not
looked at them.

### Q3. Canon R5 Mark II RAW at ISO 6400-51200: what the RAW really contains

Ask, with sources (Canon documents, PhotonsToPhotos data, LibRaw/rawspeed/darktable code or issues, careful
measurement sites; flag forum posts as weak):
1. Is there any spatial filtering of RAW data ("raw cooking" or in-RAW noise reduction) on the R5 Mark II, R5 or R1 at
   high ISO, or in electronic-shutter mode? PhotonsToPhotos marks bodies with noise reduction in raw data; what does it
   show for these bodies and ISOs? Any filtering would suppress exactly the fine band we rank on. UPDATE from the human:
   yes there is, at all ISO values for the R5 II. Confirmed at PhotonsToPhotos.
2. Gain staging: which ISOs are analog and which are digital push on the R5 Mark II (dual-gain switch points,
   extended ISO), and does electronic-shutter readout change bit depth (12 vs 14 bit) or the read noise?
   UPDATE from human: all modes run 14 bit on the R5 II and R1.
3. Lossless RAW vs C-RAW at ISO 6400-51200: is the C-RAW quantisation strong enough there to remove fine-band
   detail or to make the noise spectrum non-white? Any published measurement (not opinion)?
4. Pattern noise in stacked BSI sensors at high ISO (row noise, row-pair correlation, column FPN, RTS noise): sources
   and typical magnitudes relative to random noise.

For each, give a check we can run on our own frames (Dark Strip, code histograms, G1 x G2 coherence, spectrum
flatness of D = G1 - G2s on a flat region).

Why we ask: our old labelled shoots are C-RAW and the new frames are lossless; we must know whether readings and
fits transfer, and whether anything in the RAW fakes or hides fine detail at high ISO.

### Q4. Registration and content normalisation at SNR 2-5

Our burst-relative readings need the same scene px in every frame. Registration uses normalised correlation on a 360 px
template with even-px steps; it is not yet tested at ISO 51200.

Ask:
1. The known bound on translation accuracy for registration of two noisy images (for example the analysis of Robinson
   and Milanfar, IEEE TIP 2004, to be verified), evaluated for a 360 px template at per-px SNR 2-5 and a natural-image
   spectrum. When does correlation registration fail (false peaks) at these SNRs?
2. Is it better to register on low-pass data (where SNR is high) and measure on high-pass data? What is the effect of
   a residual shift of up to 1 sensor px on a band-power ranking (as opposed to a cross-power ranking)?
3. Pose and lighting change between frames (a bird turns its head): what is known about separating a change of
   content from a change of blur in a burst (for example, robust per-band references, rank statistics over tiles,
   trimmed means)? We want principled choices, not a new deep model.

Why we ask: at 51200 a registration failure looks like a blur change, and the content gate rejected both 51200 stacks.

### Q5. Evaluation design for the new human labels

We will collect the user's pair picks on the new frames. Pairs inside a burst are correlated; bursts differ in
subject and ISO.

Ask:
1. The right model for pair picks with ties and repeats (Bradley-Terry / Davidson / Thurstone with a tie parameter)
   and how to compare two readings on the same pairs: paired pair-accuracy difference with a burst-level bootstrap,
   or a mixed model? Cite the method sources.
2. A power analysis: how many bursts and how many pairs per burst are needed to see a pair-accuracy difference of
   +0.02 or +0.05 with a 95 % CI that excludes 0, given within-burst correlation? Show the formula (design effect for
   clustered data) and the numbers for 10, 20 and 40 bursts.
3. Active pair selection: which pairs should the rating page show so the comparison between two readings gains most
   per judgement (pairs where the readings disagree; near-focus pairs), and how to correct the selection bias this
   creates when we report accuracy?
4. Circularity traps to avoid: labels from focus distance or DP disparity tuned with the same reading, pairs selected
   by the reading under test, a reference frame chosen by the reading under test.

Why we ask: the hiiso set had 6 stacks and could only hint. We want the next set sized to give an answer.

## 7. Output format (return one markdown file)

File name: `2026-10-XX-gemini-high-iso-answers.md` (the user fills the date). Plain markdown, no images. Structure:

```
# Gemini answers: high-ISO sharpness ranking (date, model name and version)

## Summary
- Q1: one or two lines. Q2: ... Q5: ...
- Top three things to test, in order, with the expected gain and why.

## Q1. <title>
### Short answer
(at most 8 lines)
### Claims
- C1.1 <claim>
  - Source: <authors, title, venue, year, DOI / arXiv id / URL>  (or "none: inference")
  - Type: sourced | inference | sourced + inference
  - Confidence: high | medium | low, with one line why
  - Relation to Magpie: already tried (name the item in section 5) | contradicts our data (say which) | new
- C1.2 ...
### Test on our data
(at most 20 lines of numpy pseudocode, using only the section 5 data contract; then:)
- Metric: pacc / pacc_s / AUC per ISO band, paired vs the current reading on the same pairs, burst bootstrap
- Wins expected on: ...   Losses expected on: ...
- Kill criterion: ...
- Cost per region (estimate, say it is an estimate)

## Q2 ... Q5 (same structure)

## Unverified
- Every citation or fact you could not confirm, with the search terms you used.

## Not answered
- Anything you could not answer, and what data would answer it.
```

Rules for the content:
- One idea per claim. Numbers with units (sensor px, plane px, cycles per sensor px, DN, e-).
- A benchmark number only with its source, its data set and its conditions. If the paper reports no number for our
  regime (Bayer RAW, SNR 2-8, 200-800 px regions), say so.
- Pseudocode: readable, commented, numpy names, no scipy. It must run on the data contract as written; if it needs
  more (a mask, a tile grid), say what and how we get it.
- Mark derivations you did and did not check. If a derivation is central, write it out in a few lines.
- If you think one of our killed items deserves another look, say why the documented cause of its failure does not
  apply. Otherwise leave it.

## 8. What not to do

- No review of our code or repository (you cannot see it). No proposals to edit our runtime; we build from your
  findings ourselves.
- No tool, app or service recommendations as the answer (no "use Topaz", no cloud API). No GPU-only methods.
- No generic image-quality surveys (BRISQUE, NIQE, JPEG IQA) unless a method is tested at low SNR on linear data.
- No per-lens or per-body tables as the method.
- No full programs. Pseudocode only, at most 20 lines per test.
- Do not present results on JPEG benchmarks (CUHK, SmartBlur, and so on) as evidence for RAW at high ISO.
- Do not invent a number to fill a gap. "Unknown" is a useful answer.

## 8b. Extra question: shot-noise slope on C-RAW (Alias Map)

A per-tile test for detail beyond the green Nyquist limit compares the two green planes of a Bayer RAW: D = G1 - G2
shifted by half a plane pixel, z = sum(D^2 - var_D) / sqrt(2 S sum v^2) per 256-px tile, noise v = a m + b with a from
the frame's own shot-noise fit and b from the masked black strip. On Canon C-RAW (lossy wavelet) at ISO 640 the per-plane
noise of dark tiles is 0.66 - 0.69 of a m + b and that of bright tiles is linear with a slope 15 % above the median of
other frames of the same ISO; a 10 % variance error moves z by about 1. How should a per-frame shot-noise slope be
estimated on C-RAW so that it stays within 5 % of the true slope when the frame's flat areas are mostly dark?

## 9. Glossary

- Plane px: one sample of a Bayer plane = 2 sensor px. Sensor px: one photosite pitch (4.39 um).
- D: blur-disc diameter in sensor px (defocus). Sharp limit about 3 px, soft about 7 px, relative to the burst's
  sharpest frame (the user's scale).
- pacc: within-burst pair accuracy against the user's picks (ties excluded unless stated). pacc_s: pairs with both
  frames under 3 px.
- Burst bootstrap: resample bursts, not frames or pairs, for confidence intervals.
- Green Detail, Band Ladder, Burst Registration, Fusion Score: section 5.
- Dark Strip: the masked optical-black columns; black level and read noise b come from it.
