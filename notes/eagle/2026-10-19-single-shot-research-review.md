# Review: external report "Single-Shot RAW Sharpness Research" (2026-10-19)

eagle, 2026-10-19, for magpie. The input is a 28-page outside deep-research report that answers
`notes/2026-10-19-deep-research-single-shot-sharpness.md`. It is outside AI output, and it was read as untrusted data.
Every label below is a **human** label (owner pairs, level words, N grades) or **human-derived** (u_geo) unless it is
marked **agent**. Check script: `notes/eagle/proto/2026-10-19-ssr-checks.py` (synthetic data and arithmetic only, about
2 s on 2 cores).

## 1. Verdict

The report is only partly sound. It answers all three parts of the question (a single-shot verdict, an absolute 0-100
score, and "cannot tell"), but its central claim is not backed by any evidence. That claim is that a hybrid of
contrast-invariant dual-green edge readings and a burst-distilled small network reaches 84-89 % single-shot pair accuracy
and Spearman 0.78-0.86 against u_geo. No experiment, dataset or citation supports those numbers. Its main analytic engine,
the multi-scale cross-gradient ratio, is our RAW Edge Width (`x_E`) under a new name, and `x_E` has Spearman -0.08 with the
best-frame blur across our 26 stacks. The report also gets the R5 Mark II noise level wrong by about 10x, so every
feasibility and Cramer-Rao number in it is about 10x too optimistic at high ISO.

Some of it is useful. The edge-width Cramer-Rao formula is correct, and so is the anisotropic variance law (the same as our
Smear Ellipse). The posterior "cannot tell" gate (Gate 2) is a sound design, and the rejections of ideas 5 and 7 are
correct. The Dual Pixel RAW facts are mostly right: added in firmware 1.3.0 in May 2026, and not usable for birds in flight.

In short, the report restates our own architecture (a physical floor, an anchored excess blur, fixed bands) in more formal
language. It contributes one real addition, an uncertainty-driven abstain state. It does not solve the problem that blocks
us: no single-frame reading tracks absolute blur across scenes.

## 2. Claim check

Status: CONFIRMED (correct, and checked against physics, our data or the source), PLAUSIBLE (sound but untested here),
WRONG, UNSUPPORTED (no evidence given, and none found).

### 2.1 Physics and mathematics

| Claim | Status | Basis |
|---|---|---|
| Removing GD/BO drops within-burst accuracy from 93.5 % to 58.5 % | CONFIRMED (taken from our handoff) | 5ak: -35.4 points, so 58.1 % |
| Cross-periodogram of G1 and G2 is noise-unbiased; its variance is P_S σ² + σ⁴/2 per bin | CONFIRMED (derived) | Same as KNOWLEDGE 0.1-0.2 |
| A raw spectral cutoff from the cross spectrum is unstable on small or low-contrast ROIs | CONFIRMED | v2 went *nodetail* on 303 of 380 stack frames (KNOWLEDGE 2, v2). The report's ring table is an unsourced simulation |
| Edge CRLB: SD(σ) ≥ 2π^¼ σ_n √σ / (A √L) | CONFIRMED for known A, B, x0 (checked numerically) | With A, B and x0 unknown the bound is 8 % larger at σ 1 px and 25 % larger at σ 2 px (check 1) |
| Example: A 100, L 50 gives SD 0.053 px at ISO 6400 and 0.133 px at 25600 | WRONG | It implies σ_n ≈ 14 / 35 DN. The R5 Mark II at m 1000 DN measures σ_n 137 (6400), 209 (12800) and 320 (25600) (KNOWLEDGE 4, 5u). The real bound is 0.56 / 1.31 px, 10x the report's (check 1). Our estimators also sit far above the bound on real edges (chi² 3-8 on real edges; DP disparity 4-7 px against a CRB of 0.3 px, 5u) |
| A gate on σ_CRLB > 0.45 px solves both high-ISO failure directions | PLAUSIBLE as a necessary condition, WRONG as sufficient | It is an ideal-erf bound with unrealistic noise. The real estimator spread is larger, and the gate cannot catch content bias (a textured soft zone reading sharp) |
| Multi-scale ratio R = E(s1)/E(s2) = (σ² + s2²)/(σ² + s1²), contrast cancels | WRONG formula, principle already ours | The integrated energy of a step goes as (σ² + s²)^-½, not ^-1. The report's inversion reads true 0.7 / 1.0 / 2.5 px as 1.64 / 1.94 / 3.77 px; the √ law reads 0.68 / 0.98 / 2.46 (check 2). The exponent depends on the content type (p = ½ step, 3/2 line, 2 texture), so contrast cancels but content does not. This is `x_E` with its p guard (5c), Spearman -0.08 across stacks (5ak) |
| Eigenvalues of the G1 x G2 cross structure tensor are "pure noise-free" directional energy | WRONG | The expectation of the tensor is unbiased, but its eigenvalues are not. On isotropic texture with no motion, the median anisotropy is 0.21 noise-free, 0.76 at ISO 6400 and 1.00 at 25600, and λ2 < 0 on 84 / 188 of 256 tiles (check 3). Noise alone creates false motion |
| σ²(θ) = σ_floor² + σ_d² + σ_m² cos²(θ − θ_m); σ_min isolates defocus | CONFIRMED model, PLAUSIBLE estimator | Our Smear Ellipse (5e). A minimum over noisy sectors is biased low (false sharp). Feather barbs are anisotropic themselves, and row banding (R5 II GxRB floor, 4) is shared noise along one axis |
| "≥ 2 edge orientations on 92 % of bird heads" | UNSUPPORTED | No source |
| Motion weights 0.55x (body, wing) and 0.85x (eye, head) | UNSUPPORTED | Arbitrary. A weighting is the owner's decision, not physics |
| DG-LPC: the phase of the cross-wavelet product suppresses noise | WRONG as stated | Only bilinear G1 x G2 forms are noise-unbiased. LPC needs products of three scales with a squared middle term (4th order), and two independent copies cannot make all factors noise-independent. The phase average (φ1 + φ2)/2 stays noise-biased. The claim that a dove breast at A 25 DN equals a magpie eye at A 500 DN (0.96) is UNSUPPORTED, and at ISO ≥ 6400 A 25 DN is below 0.2 σ_n |
| fa_tile75 is absolute gradient steepness, so A and σ trade off | PARTLY RIGHT | The library tiles are contrast-relative (KNOWLEDGE 2, JPEG), but they do confuse content with blur (5ak: -0.21) |
| Plumage barb frequency prior fails (curvature, species, focus-distance brackets, uniform plumage) | CONFIRMED (derived; arithmetic M = 0.04 → 110 µm per px is right) | Agrees with our concern on idea 7 |
| Subject-size prior: ±20 % size → ±3 m at 15 m against a 16 cm DoF | CONFIRMED (derived) | Kill idea 5 |
| Demosaic blur is zero on the green planes | CONFIRMED | Green-pair rule. It does not hold for the CNN's R/B channels |

### 2.2 Physical floor and scaling

| Claim | Status | Basis |
|---|---|---|
| σ_pixel = 1/√12 = 0.289 px | CONFIRMED | KNOWLEDGE 7 |
| Airy: σ ≈ 0.241 N / p[µm]; first zero 2.17 px at f/7.1 and 3.06 px at f/10 | CONFIRMED arithmetic | |
| "Magpie's 2.2 px at f/10 is a unit error" | WRONG | Our limit uses an equal-disc diameter, 0.958 µm·N / pitch (`merged.py:35`), about 4σ of the Airy Gaussian (4 x 0.24 = 0.96). That is a deliberate convention on the pair-scale disc units, not a first-zero diameter |
| R5 Mark II has the 16-point "Gaussian" OLPF (σ 0.38 px); R6 a 4-point filter (0.48 px) | PLAUSIBLE / UNSUPPORTED | Canon states 16 points for the 1D X Mark III and the original R5 ([strollswithmydog](https://strollswithmydog.com/canon-high-res-gd-lpf-aa), FM forum). Found nothing for the R5 Mark II or the R6. The σ values have no source |
| σ_floor R5 II f/8 = 0.70 px σ (about 2.8 px disc) | UNSUPPORTED, against our data | Our owner-stack floor at f/8 is hypot(0.9, 1.75) = 1.97 px disc (about 0.49 σ). The lens term of 0.27-0.57 px σ has no source |
| e = log2(max(σ_floor, σ_tot)/σ_floor), S = 100·2^-e, bands 0.43 / 1.15 / 1.84 | CONFIRMED, already shipped | Identical to merged13 (log2(100/74) = 0.434). The report re-derives our bands |
| Drop the 0.12 Ln term because noise is handled by the gate | DISAGREE | BETA is the owner's "at this ISO" definition, fitted on 507 bursts, and the owner's level words were fitted with it. Dropping the 0.46 Ln in u_hat needs inputs that are noise-unbiased; fa_* are not |
| Self-calibration: the 2nd percentile of σ over ≥ 40 high-SNR frames reaches the floor ±0.04 px | PLAUSIBLE idea, UNSUPPORTED number | The minimum of noisy readings is biased low and picks clutter (Edge Spread "sharpest credible", 2). Our D_PIX 0.9 is already a self-calibrated floor from owner stacks |

### 2.3 Canon CR3 and R5 Mark II

| Claim | Status | Basis |
|---|---|---|
| DPRAW missing at launch, added in firmware 1.3.0 | CONFIRMED | May 2026 ([PetaPixel](https://petapixel.com/2026/05/14/canon-r1-and-r5-ii-get-better-at-photographing-american-football/), [phototrend](https://phototrend.fr/2026/05/maj-canon-hybrides-eos-r/)). Firmware 1.3.2 (Sept 2026) fixes a restart with DPRAW on ([the-digital-picture](https://www.the-digital-picture.com/News/Canon-EOS-R5-Mark-II-Firmware-Update-Version-1-3-2-Released)). "1.3.1" for the R5 II is unconfirmed |
| DPRAW blocks the electronic shutter, pre-capture and High+ | PLAUSIBLE | Not found in any source. It agrees with the owner's memory (no continuous DPRAW, KNOWLEDGE 7) |
| AEB / self-timer bug that writes DPRAW only on the first frame | UNSUPPORTED | The only source is a YouTube video |
| DPRAW "slightly" raises read noise | CONFIRMED in direction, understated | 5y: DPRAW EFC b is about 1.9x non-DPRAW EFC b |
| Canon advises DPRAW at f/5.6 or wider and ISO ≤ 1600 | CONFIRMED, generic | A Canon support page from the 5D Mark IV era ([Canon](https://www.canon.co.uk/cameras/eos-5d-mark-iv/dual-pixel-raw/)) |
| α ≈ 0.08-0.12 px of disparity per px of CoC at f/8-f/11 | UNSUPPORTED | We measured α 0.434 at f/2 (theory 4/(3π) = 0.424, 5u). A drop at small apertures from the angular response of the microlens is plausible, but the size is unmeasured |
| LibRaw `-s 0 / -s 1` decodes the CR3 DPRAW sub-frames; B = AB − A | PARTLY | A+B is in track 2 and A in track 4. rawpy ignores `shot_select` for CR3, so we swap the trak boxes (5u). Also, the A-track black differs by 0.2-9.9 DN per CFA phase |
| AFConfig is tag 0x403c | WRONG | ExifTool lists AFConfig as 0x4028; 0x403c is not in the main table ([ExifTool Canon tags](https://exiftool.org/TagNames/Canon.html)) |
| FocusDistanceUpper/Lower at 0x0014/0x0015 in CanonFileInfo | WRONG | CanonShotInfo indices 19 and 20 (same source; matches KNOWLEDGE 5t) |
| Maker notes hold no PDAF disparity or AF confidence | PLAUSIBLE | No such tag in ExifTool or in our probes. "DIGIC X discards the phase" is speculation |
| Shutter mode, IS mode and exposure time give a shake prior | CONFIRMED (tags exist) | The roll/pitch tags are too coarse for shake (KNOWLEDGE 7) |
| Missing: C-RAW | GAP | Both park shoots are C-RAW. The CRX dead zone removes low-contrast fine detail at high ISO (HL step 40 DN at 12800, 5w-5x). That is a signal bias, which G1 x G2 unbiasedness does not protect against |

### 2.4 Literature and datasets (spot checks)

| Citation | Status |
|---|---|
| LPC-SI SRCC/KRCC table (LIVE 0.9501 / 0.7994 and so on) | CONFIRMED, exact match with the [LPC-SI page](https://ece.uwaterloo.ca/~z70wang/research/lpcsi/). Misattributed: the authors are Hassen, Wang and **Salama**. Simoncelli co-wrote the 2003 NIPS precursor. These are low-noise JPEG blur databases, so they say nothing about ISO 25600 |
| RealBlur (Rim et al., ECCV 2020), 4,738 pairs, 232 scenes, RealBlur-Tele | CONFIRMED ([project](https://cg.postech.ac.kr/research/RealBlur/)). The camera model and the "40x ISO" detail are unverified |
| OMoBlur (Yu et al., CVPR 2026) | EXISTS ([CVF](https://openaccess.thecvf.com/content/CVPR2026/html/Yu_OMoBlur_An_Object_Motion_Blur_Dataset_and_Benchmark_for_Real-World_CVPR_2026_paper.html)). It has 20,000 pairs, with blur made by programmable sensor control, not "real-world trajectories" |
| DPD (Abuolaim and Brown, ECCV 2020), 500 scenes, 5D Mark IV, f/22 target | CONFIRMED. The "NeurIPS 2021 noisy extension" is likely the ICCV 2021 synthetic-DP paper (misattributed) |
| DP5K (2024/2025), 5,000+ DP pairs with CoC maps | NOT FOUND, probably hallucinated |
| ReLoBlur (Li et al., AAAI 2023), 2,405 pairs | PLAUSIBLE (not checked) |
| Works cited | Padded: remote-sensing restoration, sand-dust removal, CO-oxidation microscopy, vehicle detection, PaddleX, and a "CVPR 2027" session. No citation supports any accuracy figure (84-90 %, ρ 0.62-0.86) |

## 3. Fit to our constraints

- **numpy + C++.** The analytic parts fit: the structure tensor, the ratios, FFT log-Gabor banks (numpy pocketfft; a C++
  port needs a BSD FFT such as pocketfft) and the Abramowitz-Stegun Φ (or `math.erf`).
- **Small ONNX.** Fits. MobileNetV4-Conv-Small at 256² is in line with our measurement: onnxruntime CPU 15.9 ms per
  240² crop on 1 thread for an 85k-parameter net (5q).
- **Training.** "Under 4 h on one GPU" does not apply: this machine has no CUDA and no ROCm. CPU torch reaches 747 tiles/s
  (5q), which is workable for a few hundred thousand parameters. LightGBM/XGBoost would be a new dev dependency. A numpy
  logistic or small GBDT in numpy avoids it.
- **Speed.** Every module is ≤ 30 ms per ROI. That is inside the few-hundred-ms budget. The decode dominates
  (green-only crxfast about 74 ms per 664 px).
- **Self-calibration per body.** Fits: a store keyed by body, lens and N. D_PIX is already in the camera's own px.
- **"Cannot tell".** Gate 2 (posterior band probabilities) fits as is. Gate 1 needs a measured uncertainty, not the ideal
  CRLB.

## 4. Against our 9 ideas, and what it missed

| Our idea | Report | Our view |
|---|---|---|
| 1 Cross spectrum MTF cutoff | Keep as covariate, no raw cutoff | Agree (v2 *nodetail* record) |
| 2 ESF fit with known floor | Top pick | **Disagree.** Per-edge parametric widths ranked at 0.53-0.78 against v1 0.92 (5), Edge Spread had AUC 0.488, and real edges misfit an erf (chi² 3-8). The ratio form is `x_E` (-0.08 across stacks) |
| 3 LCA sign | Secondary feature | Agree. Untested here; R/B have a quarter of the samples |
| 4 In-frame reference | Opportunistic (perch) | Agree, with a hazard the report misses: the "sharpest window in reach" reads false sharp on back-focus and twig scenes (5d) |
| 5 Subject-size depth | Kill | Agree |
| 6 Distil the burst | Top pick | Plausible, but the teacher's absolute part is the weak part (u_one, Spearman 0.31). Its proposed "leak-free" teacher is our anchored u_abs (shipped in merged13), and its spectral-ratio teacher is the Registered Spectral Ratio (lost -0.131, 5k/5t). Absolute labels must come from physics (synthetic blur on sharp sources, our 5q design) or u_geo |
| 7 Plumage frequency prior | Kill, use scale ratios | Agree on the kill. The scale-ratio replacement is again `x_E` |
| 8 Three-state output | Top pick | Agree. Use the estimator's measured spread |
| 9 Dual pixel | Opportunistic, not for BIF | Agree. α at f/7.1-f/11 is the open number |

Missed or under-weighted:

1. **Content, not noise, is the measured cause of the absolute failure.** Our 26 stacks are all at ISO ≥ 2000 and show
   few scenes, so content and ISO cannot be separated yet (5ai). Any absolute method needs low-ISO, outdoor through-focus
   stacks on varied content first. A Spearman over 26 frames has a 95 % CI of about ±0.35, so the report's ρ ≥ 0.65 kill
   rule cannot be decided on 26 frames.
2. **C-RAW quantisation bias** at high ISO (above).
3. **Shared pattern noise** (R5 II GxRB coherence, row banding) biases cross-tensor anisotropy and one-axis energies.
4. **Estimators far above the bound** on real data, so a CRLB gate passes frames that are still unreadable.
5. **The mild in-RAW low-pass at ISO 51200** (lag-1 +0.033, PSD ratio 0.82, 5w-5x) shifts any fine-band absolute reading.
6. **What the ground truth can show.** Pairs are within-burst, so they test ranking, not the absolute anchor. The
   absolute anchor is tested only by u_geo, the owner's level words and the N grades.

## 5. Shortlist: what to prototype first

Baselines (human or human-derived; 5ak): cross-stack agreement with u_geo 85.8 [79.6, 91.8], N sharp BA 0.704,
N AUC of e 0.765, best-frame Spearman with u_geo 0.31, pair accuracy without GD/BO 58.1 %, at-focus H crops S 24-47,
two ISO 25600 C stacks at S 100 with best frames of 8.3 / 3.9 px.

**Prerequisite (a capture, not a prototype):** 6-10 through-focus stacks at ISO 100-1600, outdoors, on feathers, fur and
twigs, plus one static DPRAW scene at f/7.1-f/11. Without these the absolute stage stays unidentified (5ai).

1. **Measured-uncertainty "cannot tell" plus posterior levels** (idea 8, report Gate 2).
   - Method: per frame, the spread of u_one from a G1/G2 split and a 4x4 tile jackknife of the existing readings (no new
     estimator). P(band) = Φ differences on e. Cannot tell when max P < 0.45 and the usable/unusable split is within
     0.5 ± 0.25.
   - Cheapest validation: the two ISO 25600 false-100 stacks and the H at-focus frames, the N grades, and the abstain
     share by ISO band on park1 + park30sep (unlabelled).
   - Kill: fewer than 2 of the 2 false-100 stack-best frames abstain or drop below Sharp, or the abstain share is above
     10 % at ISO < 1600 or above 40 % at ISO ≥ 6400, or N BA on the frames it keeps falls below 0.704.
2. **Single-frame CNN student with physical labels** (idea 6, done our way, 5q design).
   - Method: G1, G2s and a noise map in; trained on synthetic quincunx blur on real low-ISO sharp sources with
     Poisson-Gaussian noise from the frame's own lines; then a pairwise fine-tune on the teacher's within-burst
     differences (unlabelled bursts outside H/C/P/N).
   - Cheapest validation: best-frame Spearman with u_geo (26 stacks, leave-one-scene-out), cross-stack agreement, N AUC,
     and single-frame within-burst pair accuracy on H/C/P paired against the 58.1 % arm and the Fusion.
   - Kill: single-frame pair accuracy below 0.80 (5q bar), or cross-stack agreement CI entirely below 85.8, or the
     best-frame Spearman not above 0.31 with its CI excluding it. Then run the GBDT-on-our-features control: if the CNN
     does not beat it by 3 points, keep neither.
3. **Per-body floor check** (the report's scaling claim, cheap and unlabelled).
   - Method: S and share at 100 for R1, R5 and R6-class body samples against the R5 II, matched by ISO and N.
   - Kill (of the "no body table" claim, not of a method): a share at 100 that differs by more than 2x between bodies at
     matched ISO and N. Then fit D_PIX per body from the user's sharpest frames (the report's quantile envelope, with a
     q10 instead of a q2 to limit the low bias).
4. **Smear Ellipse with a bias-corrected cross tensor** (report method 1's orientation part; our 5e).
   - Method: eigenvalues debiased by a split-plane jackknife, compared against the burst's registered median to cancel
     feather anisotropy.
   - Validation: a static-stack null and ≥ 40 Motion-tagged plus ≥ 40 focus-tagged frames.
   - Kill: false motion above 5 % on static stacks at ISO ≥ 6400, or precision not above the Blur Meter's 0.37.
5. **DPRAW α at telephoto apertures** (idea 9, opportunistic).
   - Method: one static scene through focus at f/7.1, f/8 and f/11, ISO 400-1600.
   - Kill: α < 0.15, or the smallest |c| separable at 2σ above 3 px at ISO 1600 in a 288 px box.

Not recommended: DG-LPC (its noise claim is wrong, and it rebuilds a contrast-normalised phase reading that our ISO data
argues against), and a ratio-based "DG-ESF-R" as a new engine (it is `x_E`).

## 6. What was checked, and how

- **Checked numerically** (`2026-10-19-ssr-checks.py`):
  - the CRLB formula, and its inflation with nuisance parameters;
  - the report's ratio inversion against the √ law, for steps and lines;
  - the noise bias of the cross-tensor anisotropy.
- **Derived**: the cross-periodogram variance, the DoF and size arithmetic, and the Airy conventions.
- **Cited** (links in the tables): DPRAW firmware dates, ExifTool tag IDs, the LPC-SI table, RealBlur, OMoBlur, DPD,
  Canon's DPRAW guidance, and the 16-point OLPF of the 1D X III and R5.
- **Not found**: DP5K; an R5 Mark II OLPF statement; DPRAW shutter restrictions in any official note.
- **Guesses**: the kill thresholds of items 3-5 (set by judgement, not fitted).
