# Review: Gemini answers on high-ISO ranking (eagle, 2026-10-14)

Inputs: brief `notes/eagle/2026-10-14-gemini-high-iso-brief.md` (ours), answers
`notes/eagle/2026-10-14-gemini-high-iso-answers.md` (Gemini 3.8 Flash output, not the user). Only the two "UPDATE from
the human" lines in the brief are the user's facts (R5 Mark II in-RAW noise reduction at all ISOs per PhotonsToPhotos;
R5 Mark II and R1 14 bit in all modes). Every label used in the checks below is a physical (agent-made) ladder label,
not a human rating.

Check scripts (PROTOTYPE, numpy, on the Band Ladder zone caches and stored features):
- `notes/eagle/proto/2026-10-14-gemini-hiiso-weights.py`: band-combination weights (Q1).
- `notes/eagle/proto/2026-10-14-gemini-hiiso-f4.py`: Vollath F4 against model-subtracted fine energy (Q2).
- `notes/eagle/proto/2026-10-14-gemini-hiiso-noise-acf.py`: spatial correlation of RAW noise, lossless vs C-RAW (Q3).

## 1. Bottom line

- Nothing in the answers changes what we build next. Of 20 claims: 0 new and useful as a reading. 2 are useful as
  evaluation method. 8 are already in our record, often restated from our own notes. 5 are wrong or wrongly computed.
  5 are plausible but unverified.
- Provenance problem: the answers cite our internal files, which the brief never named or contained:
  `2026-10-14-extreme-noise-readings.md` section 4.5, `2026-10-14-alias-map-bright-background.md`, frame R52_9639 and
  `field/libview.py:486`. Gemini had repository or note access, or someone pasted extra context. As a result, its
  "confirmed by empirical measurement" (C8b.1) is our own measurement quoted back, not independent evidence.
- The brief rule "no unsourced benchmark numbers" was broken again. The expected gain "pacc_s 0.82 -> 0.90+" (Top 1) and
  "false peaks only at SNR < 0.05" (C4.2) have no source.
- Measured here, cheaply:
  1. Fisher-type band weights do not beat the equal Band Ladder sum near focus. Gemini's own weighting fails its own
     kill criterion and loses gross blur (all-pairs 0.71-0.81 vs 0.99).
  2. Vollath F4 is no better than model-subtracted fine energy near focus.
  3. Green-plane RAW noise is close to white at ISO 6400-25600 in both lossless RAW and C-RAW. ISO 51200 shows a
     small low-pass (lag-1 +0.028, high-band PSD -18 %), the same in RAW and C-RAW. So it does not come from CRX.
  4. The Band Ladder "gap" to `gd_z` (0.823 vs 0.897) is mostly the label zero point and the region, not the band
     weights.
- Brief coverage: the brief has Q1-Q5 and 8b only; there is no Q6, Q7 or Q8a to skip. The answers are thin or absent on
  Q1.2 (reference-estimation penalty versus K), Q1.3 (how the shift enters the likelihood), Q2.1 (comparative studies
  with data, SNR and result), Q3.2 (analog vs digital gain staging: "not answered"), Q3.3 (published C-RAW
  measurement: none, theory only) and Q3.4 (pattern-noise magnitudes: none, our own numbers restated).

## 2. Verdict per claim

Verdicts: NEW+USEFUL / ALREADY KNOWN / WRONG / UNVERIFIED.

### Q1
- C1.1 Whittle/CRB form `Var(D) >= [sum 1/2 (|S|^2 dD|H|^2 / (|S|^2|H|^2 + s^2))^2]^-1`: ALREADY KNOWN. The formula
  is the standard Whittle Fisher information for one frame with known spectra, and it gives our scaling
  (d' ~ contrast x sqrt(area) / noise variance in the noise-dominated band; KNOWLEDGE 5u). Two caveats:
  - It assumes a known scene spectrum. The brief's case (shared unknown S, K frames) was not treated.
  - The attribution to Schechner and Kiryati (IJCV 2000) is doubtful: that paper compares DFD with stereo and is not
    a Whittle CRB derivation. Treat the citation as unverified.
- C1.2 Band powers are shift-invariant; inter-frame cross spectra are attenuated by cos(2 pi f d): ALREADY KNOWN (brief
  section 5, FRC kill). Robinson and Milanfar is a registration-bound paper, not the source of the shift theorem.
  Missing caveat: our G1 x G2s cross spectrum is same-frame with a known half-plane-px shift, so this does not apply to
  it. Its loss (KNOWLEDGE 5t) came from alias subtraction and 1.5x sd, not phase.
- C1.3 Coarse octaves carry vanishing information near focus: ALREADY KNOWN (KNOWLEDGE 5u; Band Ladder: coarse bands
  rank gross blur, fine band the sharp end). The maths checks: disc OTF 2 J1(x)/x ~ 1 - x^2/8 with x = pi D f, so
  dH/dD ~ -pi^2 D f^2 / 4; at D 3 px, f 0.016 cycles/px it is 0.0019 (checked by hand).
- C1.4 The log floor `ln max(P, 2 sd)` causes the near-focus loss: UNVERIFIED as a cause, and contradicted as the main
  one. The floor bias is common to the burst and cancels in ranking; only ties at the floor matter. Measured: a
  linear, floor-free equal sum `lin_equal` vs Band Ladder near focus (12800+25600, 33 stacks, 141 pairs under 6 px)
  is +0.021 [-0.012, +0.062] at 288 px, +0.000 at 576 px, and -0.042 [-0.114, +0.010] at 576 px with variant-B
  labels. No consistent effect.
- C1.5 Gain removal by P / m^2: ALREADY KNOWN. It is our note's section 4.5, which Gemini cites.
- Top-1 test "Fisher-weighted Band Score", w = f^2 / std(P) with a LOO reference: WRONG.
  - Derivation (mine): with relative deviations x_b = (P_b - ref_b) / ref_b and Var(P_b) ~ (S_b + N_b)^2 relsd_b^2,
    the locally optimal weight near focus is w_b ~ f_b^2 SNR_b^2 / ((1 + SNR_b)^2 relsd_b^2), where SNR_b = S_b / N_b.
  - std(P) across the burst includes the blur variation itself, so it down-weights exactly the bands that move with
    blur. It also has no SNR term.
  - Its pseudocode noise gain 1 / (4 pi sigma_fine^2) for a DoG band is wrong. Our calibrated gains are in
    `bl_lib.white_gain`.
  - Measured (stored features, physical labels, pairs under 6 px):

| weights | A 288 | A 576 | B 288 | B 576 | all pairs, A 288 |
|---|---|---|---|---|---|
| Band Ladder (equal log, floor) | 0.823 | 0.851 | 0.750 | 0.833 | 0.988 |
| Fisher (derived above) | 0.780 | 0.830 | 0.750 | 0.833 | 0.939 |
| SNR only (no f^2) | 0.773 | 0.844 | 0.771 | 0.844 | 0.984 |
| Gemini f^2 / std(P), LOO | 0.858 | 0.844 | 0.792 | 0.792 | 0.708 |
| runtime `gd_z` | 0.897 | 0.897 | 0.828 | 0.828 | 0.727 |

  - Columns: ISO 12800+25600; A = labels with the zero from the `gd_z` peak; B = labels with the zero from the
    `box_std` peak; 141 (A) or 96 (B) pairs.
  - Every difference to Band Ladder lies inside about +-0.05, and the CIs span 0 except Gemini A/288
    (+0.035 [+0.007, +0.077]).
  - Gemini's own kill criterion (pacc_s < 0.88 under 6 px at 12800-25600) fails in all four columns. Its all-pairs
    accuracy collapses to 0.71-0.81, so it gives up the gross-blur ranking that was Band Ladder's reason to exist.
  - Fisher weights: no gain. The near-focus subset (96-141 pairs, 26-33 stacks) cannot separate weighting rules
    finer than about +-0.05.
- Cause of the Q1.4 gap (my reading of the numbers above, checked):
  - With variant-B labels at 576 px, Band Ladder 0.833 vs `gd_z` 0.828 (-0.005 [-0.085, +0.066]): no gap.
  - With variant A (zero from the `gd_z` peak of the lowest-ISO stack), `gd_z` leads. This is label circularity; the
    labels carry about +-2 px near focus.
  - The runtime `gd_z` also uses its own registered region. On the same fixed zone, the `gd_z` band
    (hp = S - G(1 plane px), model-subtracted) reads 0.851 / 0.801 (A 288 / 576) and 0.760 / 0.740 (B), so region
    choice moves `gd_z` by +0.03 to +0.10.
  - Conclusion: the gap is region plus label zero point, not band weights.

### Q2
- C2.1 Vollath F4 = R(1) - R(2) removes white-noise bias without a noise model: correct for spatially white noise
  (E n(x) n(x+k) = 0 for k = 1, 2). As a reading it is NEW, but measured with no gain. Caveats:
  - The F4 frequency weight is cos(2 pi f) - cos(4 pi f) (1-D lags in plane px). It is negative above 1/3 cycles per
    plane px (-2 at the plane Nyquist limit), so it subtracts the finest band, which carries the sharp-end and alias
    signal. At low f it is ~ 6 pi^2 f^2: a noise-unbiased gradient energy, dominated by mid frequencies.
  - Noise bias = (rho1 - rho2) var(S) whenever the noise is correlated. Measured at ISO 51200:
    rho1(S) - rho2(S) ~ +0.035, so the bias is about 3.5 % of var(S). That is the same order as the whole sharp-to-soft
    `gd_z` change there (0.040 of noise). The bias moves with per-frame noise variance (gain, exposure), so F4 is not
    model-free at 51200.
  - Measured (288 / 576 px, ISO 12800+25600, pairs under 6 px, physical labels): F4 0.809 / 0.830 (A) and
    0.740 / 0.802 (B) vs the model-subtracted `gd_z` band on the same zone 0.851 / 0.801 (A) and 0.760 / 0.740 (B).
    Mixed signs; one CI excludes 0 each way. ISO 6400 is the same picture. ISO 51200 has 5-9 pairs (no information).
  - Verdict: no consistent gain. Do not build. If wanted, one paired run on P (human) is cheap (section 3, item 3).
- C2.2 Cryo-EM per-frame B-factor: slope of ln(P_k / P_loo) vs s^2: ALREADY TRIED, in three forms.
  - Band Shape (slope of burst-relative log band powers across octaves): wrong sign, 0.26, killed.
  - Registered Spectral Ratio (two-frame): -0.131, killed.
  - Burst DFD fit: proposed for px calibration only (KNOWLEDGE 5t).
  - The f^2 regression with an intercept is gain-free, but it throws away the band level, which carries the coarse
    ranking. The floor and saturation that flipped Band Shape apply to it too.
  - Citation checks: Scheres 2014 eLife (DOI 10.7554/eLife.03665) is real and does per-frame B-factors
    (RELION polishing). Grant and Grigorieff 2015 is a fixed exposure filter, not per-frame estimation. "Standard in
    MotionCor2" is wrong: MotionCor2 applies the fixed dose-weighting curve.
- C2.3 Popowicz et al. 2017 found the Fourier spectral ratio and Helmli-Scherer mean superior at low SNR: UNVERIFIED.
  Verify the DOI and the table: data set, SNR range and noise model of the solar images.
- C2.4 Leave-one-out reference prevents self-reference bias: WRONG as a ranking improvement.
  - For any per-burst reference (median, mean, or a per-band vector) and a score linear in P_k or in ln P_k, the
    reference is a burst constant and the within-burst order is unchanged.
  - With the mean, x_k - mean_{-k} = K/(K-1) (x_k - mean): monotone in x_k (derived).
  - Gemini's own pseudocode is linear in P, so LOO changes nothing there.
  - LOO matters only for magnitudes used across bursts (our x_rel term in the Fusion logit, where it rescales by
    K/(K-1), up to 25 % at K = 5) and for per-frame fits. Rosenthal and Henderson 2003 is a real paper on FSC and
    B-factors, not a source for LOO references.

### Q3
- C3.1 In-RAW NR at all ISOs on the R5 Mark II: the user confirmed this at PhotonsToPhotos (human fact). The mechanism
  and its kernel are unknown; Gemini's "documented via 2D autocorrelation" and the RN_ADU chart URL are UNVERIFIED.
  What our frames show (measured, ladder card 1014, strongly defocused zones |c| > 25 px, residual G - Gauss(G, 6 plane
  px), medians):

| ISO | quality | n | lag-1 x / y / diag (G1) | lag-2 x | PSD 0.35-0.5 / 0.08-0.2 | corr(G1, G2s) |
|---|---|---|---|---|---|---|
| 6400 | C-RAW | 137 | 0.002 / 0.001 / -0.000 | -0.002 | 0.969 | 0.006 |
| 6400 | RAW | 252 | 0.017 / 0.017 / 0.016 | 0.013 | 0.972 | 0.026 |
| 12800 | C-RAW | 172 | 0.000 / 0.001 / -0.002 | -0.003 | 0.972 | 0.004 |
| 12800 | RAW | 242 | 0.006 / 0.005 / 0.003 | 0.003 | 0.972 | 0.012 |
| 25600 | C-RAW | 129 | 0.004 / 0.003 / -0.001 | -0.003 | 0.951 | 0.004 |
| 25600 | RAW | 176 | 0.007 / 0.005 / 0.002 | -0.000 | 0.952 | 0.007 |
| 51200 | C-RAW | 35 | 0.028 / 0.029 / 0.013 | -0.004 | 0.821 | 0.007 |
| 51200 | RAW | 35 | 0.026 / 0.025 / 0.012 | -0.004 | 0.832 | 0.008 |

  - Reading of the table:
    - At 6400-25600 the green-plane noise is nearly white. The small positive lags on lossless RAW fall as 1/ISO, so
      they are residual defocused signal, not noise filtering (the RAW and C-RAW stacks show different scenes).
    - The plain same-index corr(G1, G2) on lossless RAW (0.126 / 0.073 / 0.036 at 6400 / 12800 / 25600) times the
      noise variance is a nearly constant 3000-5000 DN^2. That is shared defocused signal, not shared noise.
    - At 51200 lag-1 is +0.028 and the high-band PSD drops 18 % in both RAW and C-RAW, while signal leakage is
      smallest there. This is a real mild low-pass at 51200, upstream of CRX. Caveat: 51200 is one scene, two stacks.
    - G1 and G2 noise stay independent after the shift (corr 0.004-0.026): the green-pair rule holds.
  - Consequence for us:
    - A spatial NR strong enough to matter would make the high-band noise PSD fall. At 6400-25600 it falls 3-5 %, and
      `gd_z` uses a per-frame `a` measured from the same fine-band residual, so it stays self-consistent.
    - This fits the 2-6 % model-high reading at large blur (KNOWLEDGE 5u). It also means the white-noise gains of the
      coarse Band Ladder octaves can be off by a few %, at 51200 most.
    - The PtP flag may describe a filter that acts on R/B, on dark levels, or below our sensitivity. Our green-plane
      data show no strong spatial filter at 6400-25600.
- C3.2 14 bit in electronic shutter: human fact, accepted. The added comparison "unlike the R5 (12 bit in ES)" is
  UNVERIFIED.
- C3.3 C-RAW quantiser dithered by noise, no dead-zone effect at high ISO: ALREADY KNOWN (extreme-noise note section 5;
  same argument, same numbers). The theory is sound: for Gaussian input the quantiser-error characteristic-function
  term is exp(-2 pi^2 sigma^2 / Q^2), about 3e-9 at sigma = Q. But "Q 40-80 at 25600-51200" is unmeasured: our comb is
  measured only at ISO <= 12800, and CRX can vary the quantisation per tile row. The measurement above supports the
  practical conclusion: at 6400-51200, C-RAW and lossless show the same noise spectrum within 1-2 %.
  - Addendum (measured later the same day, ladder card 1014, comb period of the L0 5/3 coefficient histogram of G1,
    6 frames per cell): the C-RAW HL/LH step is 25 / 40 / 64 / 102 DN at ISO 6400 / 12800 / 25600 / 51200; the HH step
    is 50 / 80 DN at 6400 / 12800 (not found in the +-300 DN window above that). The step tracks the noise:
    sigma_HL / Q is about 6.2 / 5.8 / 5.5 / 5.3. So Q^2 / 12 adds about 0.3 % of the noise variance: fully dithered.
  - Same scene (scene 2), C-RAW vs lossless: b ratio 0.980 / 0.987 / 0.989 and a ratio about 0.99 at
    12800 / 25600 / 51200. Between sessions b differs by about 10 % at the same ISO, for both formats. The cause is
    open; shutter mode is a candidate (our record: electronic b +10 % over EFC).
  - Contradiction: the earlier park1 C-RAW record reads HL 40 at ISO 2000-12800; the ladder card reads 25 at 6400.
- C3.4 Row-pair and column pattern noise: ALREADY KNOWN (our Dark Strip numbers restated). No outside magnitude given.

### Q4
- C4.1 Translation CRB sigma^2 / sum (2 pi u)^2 |S(u)|^2: correct (Robinson and Milanfar 2004 is a real paper).
  "< 0.05 px at SNR 2-5" holds only for textured content. My estimate:
  - Textured: gradient rms 0.1 m, m / sigma = 2, 180^2 plane px gives about 0.03 px.
  - Smooth content (gradient 0.01 m): about 0.3 px.
  - Irrelevant to the current pipeline anyway: registration uses integer plane-px steps, and band powers do not need
    sub-px alignment (C1.2).
- C4.2 "False peaks only at SNR < 0.05": WRONG as stated. The per-px SNR of the brief is mean / sigma; correlation
  detection depends on texture contrast / sigma.
  - At 51200, texture 0.1 m gives a texture SNR of about 0.2 per px. With 180^2 px the peak d' is about 7, against a
    maximum of about 4.4 sd over a +-64 px search. This works with margin.
  - At texture 0.03 m, d' is about 0.7: it fails.
  - Weiss and Weinstein 1983 is about passive time-delay thresholds; the 0.05 number is not in it as stated.
- C4.3 Register on low-pass data: plausible (Wiener argument), UNVERIFIED for us. Cheap test in section 3.
- C4.4 Trimmed tile pooling: partly ALREADY TRIED (n4 subtiles -0.037; tile75; Sharpest Region). The burst-relative
  per-tile form is new, but the pseudocode is wrong:
  - The white-noise gain of S - G(1) is about 0.76 on unit-variance noise, not 1/(4 pi) = 0.08. Noise is
    under-subtracted about 10x, so the score is mostly noise.
  - It trims raw tile scores (scene, the same tiles in every frame) rather than per-tile burst-relative log changes
    r_kt = ln(P_kt / median_k P_kt).
  - Verdict: UNVERIFIED in the corrected form.

### Q5
- C5.1 Davidson ties model: correct formula (Davidson 1970 JASA is real). ALREADY KNOWN: `field/pairs.py` `fit_bt`
  already fits the pair scale with the Davidson tie term (`NU` 1.0, fitted on the pr3-pr5 picks).
- C5.2 DEFF = 1 + (M - 1) rho: correct (Kish). The power numbers are WRONG by about 2.4x. With the answer's own
  inputs (p 0.75, r 0.70, rho 0.25, M 20):
  - Var = 2 p (1 - p)(1 - r) DEFF / (K M) gives SE 0.057 / 0.040 / 0.028 for 10 / 20 / 40 bursts, not
    0.024 / 0.017 / 0.012 (recomputed).
  - The inputs are guesses. Our own record is better: on P (40 bursts, 1381 pairs) similar readings give paired
    half-widths about 0.013 (for example +0.018 [+0.006, +0.033]); different readings give about 0.08 (CNN).
  - Power scales with the disagreement rate q of the two readings: Var(d) per pair = q - Delta^2. Size from q
    measured on P: half-width(B) ~ half-width_40 x sqrt(40 / B).
- C5.3 Horvitz-Thompson for disagreement sampling: correct but incomplete, NEW+USEFUL with a correction.
  - Pure disagreement sampling gives the agreement pairs probability 0, so HT cannot recover absolute pacc from it.
  - For the paired difference no weighting is needed: agreement pairs have d = 0, so
    Delta = q x E[d | disagree] (McNemar logic).
  - Design: about half random pairs (absolute pacc, future readings, HT-free) and half disagreement pairs between
    the two readings under test, with each pair's inclusion probability logged.
- C5.4 A reference frame chosen by the reading under test biases the test: ALREADY KNOWN (the brief listed it). The
  mechanism given ("aligns high-frequency noise") is vague. The real effect is that the crop is placed where reading A
  thinks the frame is sharpest.

### 8b
- C8b.1 The 0.66-0.69 dark-tile compression comes from C-RAW thresholding: ALREADY KNOWN (our note, quoted back).
- C8b.2 A leverage fit collapses a from 1.70 to 0.608: WRONG cause. Our diagnosis: `libview._alias_tiles` passes the
  frame's raw `a` (0.608, rel. se 0.46, rejected by `own_ok`) instead of the resolved `a`. The fix is to pass the
  resolved or pooled slope.
- C8b.3 Differential slope on bins with sigma > 1.5 Q: plausible, UNVERIFIED.
  - Q must be the per-subband step in the subband noise units: HL/LH gain 1.078, HH 2.25 (KNOWLEDGE 5g), so the HH
    condition is stricter.
  - Bright flat bins carry texture variance ~ m^2, which biases the slope up (+32 % at 30 % texture in our synthetic
    check, KNOWLEDGE 4).
  - Test: the differential slope vs the flat-tile Laplacian 1.70 and the pool 1.48 on the ISO 640 frame and five
    park1 ISO 640 frames. Kill if the error is above 5 %.

## 3. Items worth a test (ranked)

1. Evaluation design for the new pair labels (C5.2 corrected, C5.3 corrected). Feeds: how many bursts to rate and
   which pairs to show.
   - Input: the P set, pairs with scores of merged11 + RGD and of Band Ladder / `gd_z`.
   - Compute the disagreement rate q per reading pair and the burst-bootstrap half-width, then project
     half-width(B) = hw_40 sqrt(40 / B).
   - Decision: the target number of high-ISO bursts and the share of disagreement pairs on the rating page. No kill
     criterion; it is a sizing step. Cost: minutes.
2. Registration on low-pass data at 51200 (C4.3). Feeds: whether Burst Registration is trusted at 51200.
   - Input: ladder stacks (static scene, true shift about 0) at 25600 and 51200, and the two 51200 stacks the
     content gate rejected.
   - Metric: share of frames whose integer shift differs from the median stack shift, raw NCC vs NCC on
     Gauss(sigma 2 plane px) data.
   - Kill: no difference at 51200, or both above 95 % agreement.
3. Vollath F4 on P (human), only if magpie wants a model-free check at ISO >= 6400.
   - Input: registered P crops (golden_P frames).
   - Metric: paired pacc of F4 vs `gd_z` with burst bootstrap, ISO bands < 1600 / 1600-5000 / >= 6400.
   - Kill: CI upper bound < +0.01 in the >= 6400 band. The ladder check above predicts this kill.

Not worth a test: the Fisher or Gemini weights (measured above, no gain), LOO references (no effect on order,
derived), and the B-factor slope (already killed as Band Shape).

## 4. Follow-up questions for Gemini

Ask for sources with DOI or URL, and "unknown" where none exist.

1. C3.1: Which PhotonsToPhotos page or chart marks the R5 Mark II with raw noise reduction, and what is Claff's
   documented detection method (dark-frame FFT, read-noise vs ISO, a histogram test)? Does the flag say anything about
   which planes or which frequencies are filtered? Our green-plane noise is white within 3-5 % at 6400-25600 and drops
   18 % in the top band at 51200 (data item D1). Which filter kernel fits that?
2. C3.3: Give a measurement (not theory) of the CRX C-RAW quantisation step at ISO 25600 and 51200, or point to the
   LibRaw `crx.cpp` code path (qStep table, per-tile-row QP) that sets it. Is the QP region-adaptive inside a frame?
3. C4.2: Re-derive the false-peak threshold with SNR defined as texture contrast / noise sd per plane px, a 180 x 180
   plane-px template and a +-64 px search. State the d' at which the miss rate is 1 %, with the source of the formula.
4. C1.1: Extend the Whittle bound to K frames that share an unknown scene spectrum, with per-frame gain g_k as a
   nuisance. What is the information loss for delta_D against the known-spectrum case, as a function of K? Source or
   derivation.
5. C2.2: Name one cryo-EM or astronomy paper that ranks frames (not weights them) with a per-frame B-factor at a
   per-pixel SNR below 1, and give its accuracy and data. If none exists, say so.
6. C2.3: Quote the Popowicz et al. 2017 table that ranks the measures at low SNR, with the noise model and the SNR
   values used.
7. Q5: Give a published design for comparing two classifiers on actively sampled, clustered pairs that combines a
   random stratum with a disagreement stratum. Cite it.
8. Provenance: did you have access to files other than the brief (the answers cite
   `2026-10-14-extreme-noise-readings.md`, `libview.py:486`, R52_9639)? List the files you saw.

## 5. Data package we could send (no personal data, no serial numbers, no GPS; strip EXIF from any image)

- D1 (questions 1, 2): the per-frame noise-correlation table behind section 2 Q3 (CSV: ISO, quality, |c| bin, lag
  autocorrelations, PSD ratio, G1-G2 correlation). Plus radially averaged noise PSDs (64 bins) per ISO and quality.
- D2 (question 1): Dark Strip crops (float32 npy, black-subtracted, 256 x 2048 px) at ISO 1000, 6400, 12800, 25600 and
  51200, lossless and C-RAW, with 2D autocorrelation maps (+-8 lags).
- D3 (question 2): L0 HL/LH/HH coefficient histograms of the 5/3 transform of a G1 plane at ISO 6400-51200 on C-RAW
  frames (CSV counts per DN), with the grid phase stated.
- D4 (question 4): the noise ladder (ISO, a, b, m, frame count) as a CSV.
- D5 (question 3): decoded green-plane crops (float32, 416 x 416 plane px) of one static ladder stack at 51200, with
  the integer shifts found by our NCC.
- D6 (question 7): the anonymised pair table of P (burst id, frame ids, pick, the scores of two readings), no images.

## 6. Status

- Derived and checked numerically: Fisher weight comparison, F4 comparison and noise correlation (scripts above, real
  ladder data, physical labels).
- Derived only: the LOO invariance, the F4 frequency weight, the corrected power arithmetic and the registration d'
  estimates.
- Cited and not re-verified online: Davidson 1970, Horvitz and Thompson 1952, Scheres 2014, Robinson and Milanfar
  2004, Weiss and Weinstein 1983.
- Guesses: the PtP filter location (R/B or dark levels) and the cause of the 51200 low-pass (analog bandwidth vs
  digital NR).
