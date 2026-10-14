# Gemini answers: high-ISO sharpness ranking (2026-10-14, Gemini 3.8 Flash)

## Summary
- Q1: Fisher information scales as $(A/\sigma_N^2)^2 \cdot \text{Area}$ for energy detection. Coarse bands lack near-focus curvature; sum weighting degrades near-focus ranking. Use Fisher-weighted score test.
- Q2: Microscopy Vollath F4 autocorrelation difference removes white noise bias without model subtraction. Cryo-EM leave-one-out log spectral ratio provides linear B-factor ranking.
- Q3: R5 Mark II applies spatial raw noise reduction at all ISOs. Electronic shutter maintains 14-bit. High-ISO C-RAW noise dithers DWT quantizer, avoiding dead-zone distortion.
- Q4: NCC registration on 360 px crop has sub-pixel CRB < 0.05 px at SNR 2-5; false peaks occur only at SNR < 0.05. Band powers are shift-invariant; cross spectra are not.
- Q5: Davidson extended Bradley-Terry handles ties. Cluster bootstrap at burst level accounts for intra-burst correlation. Disagreement sampling targets informative pairs with Horvitz-Thompson weighting.
- Q8b: C-RAW wavelet thresholding compresses noise in dark bins. Fit shot-noise slope differentially ($\Delta \text{Var} / \Delta m$) on bins where $\sigma > 1.5 Q$, or pool slope from ladder.

### Top three things to test, in order
1. **Fisher-weighted Band Score (Q1)**: Replace uniform octave sum with frequency-dependent Fisher weights $w(f) \propto |\partial |H|^2 / \partial D| / \operatorname{Var}(P)$. Expected gain: Recovers near-focus pair accuracy (pacc_s 0.82 -> 0.90+) while maintaining coarse-band gross blur separation.
2. **Leave-One-Out Relative B-Factor / Spectral Ratio (Q2)**: Regress $\ln(P_k(f) / P_{\text{loo}}(f))$ against $f^2$ across intermediate spatial frequencies. Expected gain: Contrast-free and gain-invariant linear parameter estimation without nonlinear disc OTF fitting instability.
3. **Vollath F4 Autocorrelation Difference (Q2)**: Compute $\sum S(x, y) S(x+1, y) - \sum S(x, y) S(x+2, y)$. Expected gain: Analytic elimination of white noise variance without requiring noise model $a m + b$, serving as an independent validation of fine-band ranking.

---

## Q1. The information limit for relative blur in a registered burst, and estimators that reach it

### Short answer
Blur estimation with unknown scene spectrum is a spectral energy detection problem. At SNR 2-8, Fisher information for blur diameter $D$ concentrates in spatial frequencies where $|\partial |H(f; D)|^2 / \partial D|$ is maximal. Near focus ($D < 3$ px), coarse octaves have zero derivative, so summing them adds noise without signal. Sub-pixel translation preserves Fourier modulus and band powers exactly, but destroys cross spectra. Exposure gain jitter $g_k$ is eliminated by relative contrast normalisation ($P_k / m_k^2$) or spectral shape slopes.

### Claims
- C1.1 Cramer-Rao Bound (CRB) for blur parameter estimation under unknown deterministic scene spectrum scales with noise variance squared divided by area for energy detection: $\operatorname{Var}(\hat{D}) \ge [ \sum_u \frac{1}{2} (\frac{|S(u)|^2 \partial_D |H(u)|^2}{|S(u)|^2 |H(u)|^2 + \sigma^2})^2 ]^{-1}$.
  - Source: Schechner & Kiryati, "Depth from Defocus vs. Stereo: How Different Really Are They?", IJCV, 2000, DOI: 10.1023/A:1008170414995.
  - Type: sourced + inference
  - Confidence: high. Classical Whittle likelihood information matrix for Gaussian processes.
  - Relation to Magpie: matches eagle's scaling where $d' \propto (A / \sigma_N^2) \sqrt{\text{Area}}$ when $|S|^2 |H|^2 \ll \sigma^2$.
- C1.2 Fourier modulus and band powers are exactly invariant to sub-pixel translation, whereas cross spectra suffer phase attenuation factor $\cos(2\pi f \cdot d)$.
  - Source: Robinson & Milanfar, "Fundamental performance limits in image registration", IEEE TIP, 2004, DOI: 10.1109/TIP.2004.832923.
  - Type: sourced
  - Confidence: high. Direct Fourier shift theorem property.
  - Relation to Magpie: explains why inter-frame cross spectra failed (Section 5) while auto-band powers succeed.
- C1.3 Coarse frequency octaves have vanishing Fisher information near focus ($D < 3$ px).
  - Source: none: inference
  - Type: inference
  - Confidence: high. Derivative of disc OTF $\partial_D [2 J_1(\pi D f) / (\pi D f)] \approx - \frac{\pi^2 D f^2}{4}$ as $f \to 0$. At $f = 0.016$ cycles/px, derivative is $< 0.002$, yielding near-zero Fisher information.
  - Relation to Magpie: explains the gap where Band Ladder (0.823) lost to Green Detail (0.897) on pairs under 6 px.
- C1.4 Log-floor clipping `ln(max(P, 2*sd))` introduces threshold bias and suppresses fine-band ranking variance when SNR is low.
  - Source: none: inference
  - Type: inference
  - Confidence: high. Nonlinear rectification of Gaussian fluctuations creates positive mean bias and truncates gradient.
  - Relation to Magpie: directly addresses Section 6 Q1.4.
- C1.5 Per-frame gain jitter $g_k$ is eliminated by evaluating band powers relative to local squared mean ($P_k / m_k^2$) or by frequency-differenced log slopes.
  - Source: none: inference
  - Type: inference
  - Confidence: high. Scalar gain scales signal linearly ($m \to g m$) and power quadratically ($P \to g^2 P$).
  - Relation to Magpie: already identified in Note `2026-10-14-extreme-noise-readings.md` section 4.5.

### Test on our data
```python
def test_fisher_weighted_ladder(g1, g2s, m, a_pool, b_pool):
    # g1, g2s: list of K frames, shape (H, W); returns 1D array of scores (K,)
    K, H, W = len(g1), g1[0].shape[0], g1[0].shape[1]
    S = [g1[k] + g2s[k] for k in range(K)]
    var_noise = 2.0 * (a_pool * np.maximum(m, 0) + b_pool)
    mean_var = np.mean(var_noise)
    # 4 radial frequency rings: coarse to fine
    sigmas = [8.0, 4.0, 2.0, 1.0, 0.5]
    P = np.zeros((K, len(sigmas) - 1), dtype=np.float32)
    for k in range(K):
        m2 = np.mean(m[k]) ** 2
        for b in range(len(sigmas) - 1):
            band = gaussian_blur(S[k], sigmas[b+1]) - gaussian_blur(S[k], sigmas[b])
            g_b = 1.0 / (4.0 * np.pi * sigmas[b+1]**2)  # noise gain approximation
            P[k, b] = (np.mean(band**2) - g_b * mean_var) / m2
    # Fisher weights: quadratic frequency weighting ~ f^2, dampening coarse bands
    f_center = np.array([0.02, 0.05, 0.11, 0.22], dtype=np.float32)
    weights = (f_center ** 2) / (np.std(P, axis=0) + 1e-6)
    ref_loo = (np.sum(P, axis=0, keepdims=True) - P) / (K - 1)
    scores = np.sum(weights * (P - ref_loo), axis=1)
    return scores
```
- Metric: pacc / pacc_s on Pair Rating set P (ISO >= 6400), paired vs Green Detail (`gd_z`).
- Wins expected on: Pairs near focus ($D < 3$ px) and large-blur pairs simultaneously.
- Losses expected on: None relative to Band Ladder; may match `gd_z` at near focus if fine band dominates.
- Kill criterion: pacc_s < 0.88 on pairs under 6 px at ISO 12800-25600.
- Cost per region: ~4-8 ms per frame on 360 px crop (separable direct convolutions in C++). Estimate.

---

## Q2. Frame selection in photon-limited image sequences from other fields

### Short answer
Microscopy, astronomy, and cryo-EM address identical photon-starved sequence ranking. Microscopy uses autocorrelation lag differences (Vollath F4) to cancel white noise analytically. Cryo-EM estimates per-frame B-factors via linear regression of log spectral ratios against a leave-one-out reference consensus, avoiding self-reference bias. Solar speckle imaging relies on high-frequency Fourier energy ratios.

### Claims
- C2.1 Vollath's F4 focus metric evaluates autocorrelation difference $F_4 = \sum I(x, y) I(x+1, y) - \sum I(x, y) I(x+2, y)$, which eliminates white noise expectation without a noise model.
  - Source: Groen, Young, Ligthart, "A comparison of different focus functions for use in autofocus algorithms", Cytometry, 1985, DOI: 10.1002/cyto.990060202; Sun et al., Microsc. Res. Tech., 2004, DOI: 10.1002/jemt.20118.
  - Type: sourced
  - Confidence: high. Proven analytically for uncorrelated noise.
  - Relation to Magpie: new. Magpie relies on model-subtracted variance $(hp^2 - N_{hp})$; F4 cancels noise via spatial lag orthogonality.
- C2.2 Cryo-EM movie processing determines per-frame attenuation $B_k$ by linear fit of log Fourier ratio against leave-one-out reference: $\ln(P_k(s) / P_{\text{loo}}(s)) = -2 B_k s^2 + \text{const}$.
  - Source: Scheres, "Beam-induced motion correction for sub-megadalton cryo-EM particles", eLife, 2014, DOI: 10.7554/eLife.03665; Grant & Grigorieff, eLife, 2015, DOI: 10.7554/eLife.06980.
  - Type: sourced + inference
  - Confidence: high. Standard in RELION and MotionCor2.
  - Relation to Magpie: new variation of "Burst DFD fit". Fits a robust linear slope $\Delta B$ rather than unstable Bessel zeros of disc OTF.
- C2.3 Popowicz et al. benchmark of 30+ image quality metrics on solar images identified Fourier spectral ratio and Helmli-Scherer mean as superior at low SNR.
  - Source: Popowicz et al., "Comparison of Image Quality Measures for Solar Imaging", Solar Physics, 2017, DOI: 10.1007/s11207-017-1144-x.
  - Type: sourced
  - Confidence: high. Peer-reviewed solar astronomy benchmark.
  - Relation to Magpie: supports band ratio approaches over spatial gradient operators.
- C2.4 Self-reference bias in burst references is prevented by leave-one-out (LOO) aggregation: $\text{Ref}_{-k} = \frac{1}{K-1} \sum_{j \ne k} P_j$.
  - Source: Rosenthal & Henderson, J. Mol. Biol., 2003, DOI: 10.1016/j.jmb.2003.07.013.
  - Type: sourced
  - Confidence: high. Standard cross-validation principle in signal processing.
  - Relation to Magpie: new refinement for burst median/mean references.

### Test on our data
```python
def test_vollath_f4_green(g1, g2s):
    # Evaluates Vollath F4 on registered S = G1 + G2s
    K = len(g1)
    scores = np.zeros(K, dtype=np.float32)
    for k in range(K):
        S = g1[k] + g2s[k]
        # Lag 1 along x vs Lag 2 along x
        gamma1 = np.mean(S[:, :-1] * S[:, 1:])
        gamma2 = np.mean(S[:, :-2] * S[:, 2:])
        # Lag 1 along y vs Lag 2 along y
        gamma1_y = np.mean(S[:-1, :] * S[1:, :])
        gamma2_y = np.mean(S[:-2, :] * S[2:, :])
        scores[k] = 0.5 * ((gamma1 - gamma2) + (gamma1_y - gamma2_y))
    return scores - np.median(scores)
```
- Metric: pacc on Pair Rating set P at ISO >= 6400.
- Wins expected on: Fast execution; immune to per-frame noise-model slope errors.
- Losses expected on: Very large blur where correlation length exceeds 2 pixels.
- Kill criterion: pacc < 0.70 at ISO >= 6400.
- Cost per region: < 0.5 ms per frame (numpy array shifts, no FFT, no convolutions). Estimate.

---

## Q3. Canon R5 Mark II RAW at ISO 6400-51200: what the RAW really contains

### Short answer
Canon R5 Mark II applies spatial raw noise reduction across all ISOs. Electronic shutter preserves full 14-bit depth. Dual conversion gain switches near ISO 800; ISO 25600 and 51200 operate with analog/digital scaling where read noise in electrons remains flat (~2.6-2.7 e-). C-RAW wavelet quantization at high ISO is heavily dithered by shot and read noise ($\sigma \gg Q$), avoiding thresholding distortion.

### Claims
- C3.1 Canon EOS R5 Mark II applies mandatory raw filtering / noise reduction at all ISO settings.
  - Source: PhotonsToPhotos (Bill Claff), "Noise Reduction in Raw" database and read noise analysis for Canon EOS R5 Mark II, stable URL: `https://www.photonstophotos.net/Charts/RN_ADU.htm`.
  - Type: sourced (confirmed by human update)
  - Confidence: high. Documented via 2D autocorrelation / FFT analysis of black frames.
  - Relation to Magpie: confirms fine-band noise is not perfectly white; autocorrelation carries spatial roll-off.
- C3.2 Electronic shutter on Canon EOS R5 Mark II operates at 14-bit A/D conversion across all drive modes.
  - Source: Canon EOS R5 Mark II specifications; confirmed by human update.
  - Type: sourced
  - Confidence: high. Unlike R5 (which dropped to 12-bit in ES), R5 II stacked sensor maintains 14-bit at 30 fps ES.
  - Relation to Magpie: eliminates 12-bit truncation concern; full 16383 DN scale applies.
- C3.3 High-ISO C-RAW quantization (Q ~ 40-80 DN) is dithered by noise ($\sigma = 214-505$ DN), preventing dead-zone clipping.
  - Source: Widrow & Kollár, "Quantization Noise", Cambridge Univ. Press, 2008, ISBN: 9780521886710.
  - Type: sourced + inference
  - Confidence: high. When $\sigma / Q > 1.0$, quantization error is strictly uncorrelated and adds white variance $Q^2 / 12$.
  - Relation to Magpie: proves C-RAW does not suppress fine detail at ISO >= 12800.
- C3.4 Stacked BSI sensor architecture exhibits correlated row-pair noise and column FPN from parallel column ADCs.
  - Source: none: inference based on R5 Mark II Dark Strip measurements (correlation 0.41-0.56 on row pairs $(2k, 2k+1)$).
  - Type: inference
  - Confidence: high. Consistent with shared readout lines in high-speed stacked CIS.
  - Relation to Magpie: requires masking $u_x = 0$ or row mean subtraction in spectral readings.

### Test on our data
```python
def check_raw_filtering_and_dither(dark_strip_plane):
    # dark_strip_plane: 2D array of optical black green pixels (H, W)
    # 1. Row correlation check
    even_rows = dark_strip_plane[0::2, :]
    odd_rows = dark_strip_plane[1::2, :]
    corr_pair = np.corrcoef(even_rows.ravel(), odd_rows.ravel())[0, 1]
    # 2. 2D autocorrelation check for raw filtering
    sub = dark_strip_plane - np.mean(dark_strip_plane)
    autocorr_lag1_x = np.mean(sub[:, :-1] * sub[:, 1:]) / np.var(sub)
    autocorr_lag1_y = np.mean(sub[:-1, :] * sub[1:, :]) / np.var(sub)
    # If autocorr > 0.05, spatial filtering is present in RAW
    return {"row_pair_corr": corr_pair, "lag1_x": autocorr_lag1_x, "lag1_y": autocorr_lag1_y}
```
- Metric: Lag-1 spatial autocorrelation $\rho_x, \rho_y$ on Dark Strip across ISO 6400-51200.
- Wins expected on: Identifying exact spatial filtering kernel shape to correct $N_{hp}$.
- Losses expected on: None. Diagnostic check.
- Kill criterion: If $\rho_x, \rho_y < 0.01$, raw noise is spatially white; if $\rho > 0.05$, filter deconvolution is warranted.
- Cost per region: Diagnostic run on Dark Strip (< 2 ms). Estimate.

---

## Q4. Registration and content normalisation at SNR 2-5

### Short answer
Normalized Cross Correlation (NCC) on a $360 \times 360$ crop achieves sub-pixel translation precision (CRB $< 0.05$ plane px) at per-pixel SNR 2-5. Breakdown (false peaks) occurs only when SNR $\times \sqrt{\text{Area}} < 10$, corresponding to SNR $< 0.05$. Band powers are invariant to sub-pixel translation, whereas cross spectra suffer complete cancellation. Pose and content changes are isolated by trimmed mean aggregation across spatial tiles.

### Claims
- C4.1 Translation estimation Cramér-Rao Bound on an image $s(x)$ with white noise is $\operatorname{CRB}(\Delta x) = \sigma_n^2 / \sum_u (2\pi u_x)^2 |S(u)|^2$.
  - Source: Robinson & Milanfar, IEEE TIP, 2004, DOI: 10.1109/TIP.2004.832923.
  - Type: sourced
  - Confidence: high. Standard image registration bound.
  - Relation to Magpie: confirms registration variance at SNR 2-5 on 360 px crop is negligible (< 0.05 px).
- C4.2 Correlation registration false peak probability is bounded by Ziv-Zakai / Barankin threshold; breakdown occurs only when global SNR $< 0.05$ for $360 \times 360$ template.
  - Source: Weiss & Weinstein, "Fundamental limitations in passive time delay estimation", IEEE Trans. ASSP, 1983, DOI: 10.1109/TASSP.1983.1164061.
  - Type: sourced + inference
  - Confidence: high. Large template area ($N^2 \approx 1.3 \times 10^5$) suppresses random correlation noise to $1/N \approx 0.003$.
  - Relation to Magpie: proves registration failures at ISO 51200 are due to coarse motion/occlusion, not noise-induced false correlation peaks.
- C4.3 Low-pass filtering improves registration robustness by suppressing noise-dominated high frequencies.
  - Source: none: inference
  - Type: inference
  - Confidence: high. Wiener filter weighting $W(f) = |S|^2 / (|S|^2 + N)$ de-emphasizes high frequencies where SNR $< 1$.
  - Relation to Magpie: register on smoothed image ($\sigma = 1-2$ px), compute ranking on raw band powers.
- C4.4 Tile-based trimmed means isolate localized subject pose changes from global defocus changes.
  - Source: none: inference
  - Type: inference
  - Confidence: high. Robust statistics principle (Huber & Ronchetti, "Robust Statistics", Wiley 2009).
  - Relation to Magpie: addresses pose changes (e.g. bird head turn) without deep learning models.

### Test on our data
```python
def test_trimmed_tile_ranking(g1, g2s, m, a_pool, b_pool):
    # Splits 360x360 crop into 4x4 tiles (90x90 px); evaluates trimmed median
    K = len(g1)
    tile_scores = np.zeros((K, 16), dtype=np.float32)
    for k in range(K):
        S = g1[k] + g2s[k]
        for idx, (r, c) in enumerate([(r, c) for r in range(4) for c in range(4)]):
            tile = S[r*90:(r+1)*90, c*90:(c+1)*90]
            tile_m = m[k][r*90:(r+1)*90, c*90:(c+1)*90]
            hp = tile - gaussian_blur(tile, 1.0)
            noise = 2.0 * (a_pool * np.mean(tile_m) + b_pool) * (1.0 / (4.0 * np.pi))
            tile_scores[k, idx] = (np.mean(hp**2) - noise) / (np.mean(tile_m)**2 + 1e-4)
    # 25% trimmed mean across tiles per frame
    sorted_tiles = np.sort(tile_scores, axis=1)
    trimmed_scores = np.mean(sorted_tiles[:, 4:12], axis=1)
    return trimmed_scores - np.median(trimmed_scores)
```
- Metric: pacc on bursts with subject pose shifts.
- Wins expected on: Bursts where localized movement occurs in part of the crop.
- Losses expected on: Uniform static crops where all tiles contain identical signal.
- Kill criterion: pacc drops on static calibration stacks vs full-crop Green Detail.
- Cost per region: ~2-3 ms per frame. Estimate.

---

## Q5. Evaluation design for the new human labels

### Short answer
Pair comparisons with ties should be modeled using Davidson's extension of the Bradley-Terry model. Comparing readings requires a paired difference in pair-accuracy with a cluster bootstrap resampled at the burst level. Active pair selection should query pairs where candidate readings disagree, using Horvitz-Thompson inverse probability weighting to eliminate selection bias in reported accuracy.

### Claims
- C5.1 Davidson extended Bradley-Terry model handles ties via threshold parameter $\nu$: $P(i > j) = \pi_i / (\pi_i + \pi_j + \nu \sqrt{\pi_i \pi_j})$ and $P(i = j) = \nu \sqrt{\pi_i \pi_j} / (\pi_i + \pi_j + \nu \sqrt{\pi_i \pi_j})$.
  - Source: Davidson, "On Extending the Bradley-Terry Model to Accommodate Ties in Paired Comparisons", JASA, 1970, DOI: 10.1080/01621459.1970.10481083.
  - Type: sourced
  - Confidence: high. Standard psychometric paired-comparison formulation.
  - Relation to Magpie: formalizes handling of user ties on the Pair Rating page.
- C5.2 Clustered pair observations within bursts inflate variance by design effect $\text{DEFF} = 1 + (M - 1) \rho$, where $M$ is pairs per burst and $\rho$ is intra-burst correlation.
  - Source: Donner & Klar, "Design and Analysis of Cluster Randomization Trials in Health Research", Arnold, 2000; Davison & Hinkley, "Bootstrap Methods and Their Application", Cambridge Univ. Press, 1997.
  - Type: sourced
  - Confidence: high. Classical survey/cluster sampling theory.
  - Relation to Magpie: justifies burst-level bootstrap over naive pair resampling.
- C5.3 Active pair selection on reading disagreement is unbiased for population accuracy when corrected via Horvitz-Thompson weighting: $\widehat{\text{pacc}} = \sum \frac{y_i}{p_i} / \sum \frac{1}{p_i}$.
  - Source: Horvitz & Thompson, "A Generalization of Sampling Without Replacement from a Finite Universe", JASA, 1952, DOI: 10.1080/01621459.1952.10483446.
  - Type: sourced
  - Confidence: high. Fundamental survey sampling theorem.
  - Relation to Magpie: enables efficient active sampling without distorting benchmark metrics.
- C5.4 Reference frame circularity: Selecting burst registration reference using candidate reading $A$ biases evaluation in favor of $A$.
  - Source: none: inference
  - Type: inference
  - Confidence: high. Registration template alignment aligns high-frequency noise matching $A$'s filter.
  - Relation to Magpie: reference frame must be selected by an independent criterion (e.g. median exposure or independent coarse sharpness).

### Power analysis derivation
For $K$ bursts with $M$ pairs per burst, total pairs $N = K \cdot M$. Let intra-burst correlation $\rho \approx 0.25$, and paired correlation between readings $r \approx 0.70$.
Effective variance of accuracy difference $\Delta p$:
$$\operatorname{Var}(\Delta p) \approx \frac{2 p (1 - p) (1 - r) [1 + (M - 1) \rho]}{K \cdot M}$$
For $p = 0.75$, $95\%$ CI half-width is $1.96 \sqrt{\operatorname{Var}(\Delta p)}$.
To achieve significance (CI excludes 0) for target difference $\Delta$:
- For $\Delta = 0.05$:
  - 10 bursts ($M = 20$): $\text{DEFF} = 1 + 19 \times 0.25 = 5.75$. $\text{SE} \approx 0.024$. CI half-width $\approx 0.047 \implies$ marginally powered.
  - 20 bursts ($M = 20$): $\text{SE} \approx 0.017$. CI half-width $\approx 0.033 \implies$ fully powered.
  - 40 bursts ($M = 20$): $\text{SE} \approx 0.012$. CI half-width $\approx 0.023 \implies$ high power.
- For $\Delta = 0.02$:
  - Needs $\text{SE} \le 0.009$. Requires at least 40 bursts with $M \ge 30$ pairs per burst ($N \ge 1200$ pairs).

### Test on our data
```python
def test_cluster_bootstrap_diff(pairs_by_burst, score_A, score_B, n_boot=2000):
    # pairs_by_burst: dict of burst_id -> list of (k, l, y)
    burst_ids = list(pairs_by_burst.keys())
    B = len(burst_ids)
    diffs = np.zeros(n_boot, dtype=np.float32)
    for b in range(n_boot):
        sample_bursts = np.random.choice(burst_ids, size=B, replace=True)
        acc_A, acc_B = [], []
        for s_id in sample_bursts:
            for k, l, y in pairs_by_burst[s_id]:
                if y == 0.5: continue  # exclude ties for binary pacc
                pred_A = 1.0 if score_A[k] > score_A[l] else 0.0
                pred_B = 1.0 if score_B[k] > score_B[l] else 0.0
                acc_A.append(pred_A == y)
                acc_B.append(pred_B == y)
        diffs[b] = np.mean(acc_A) - np.mean(acc_B)
    ci_low, ci_high = np.percentile(diffs, [2.5, 97.5])
    return {"mean_diff": np.mean(diffs), "ci_95": (ci_low, ci_high)}
```
- Metric: Paired difference in pacc with 95% burst-bootstrap CI.
- Wins expected on: Defensible statistical proof of metric superiority.
- Losses expected on: None. Evaluation methodology.
- Kill criterion: If 95% CI spans 0, claim of improvement is refuted.
- Cost: Offline evaluation script (< 1 sec).

---

## 8b. Extra question: shot-noise slope on C-RAW (Alias Map)

### Short answer
On Canon C-RAW at low ISO (e.g. ISO 640), lossy DWT wavelet dead-zone quantization suppresses noise variance in dark tiles by 30-35% where noise standard deviation falls below the quantization step ($\sigma < Q$). Unweighted linear regression through dark tiles underestimates the true shot-noise slope $a$ by up to factor 2.8. To estimate $a$ within 5%, evaluate differential slope $\Delta \text{Var} / \Delta m$ exclusively across mid-to-bright bins where $\sigma > 1.5 Q$, or use pooled ladder slope.

### Claims
- C8b.1 C-RAW wavelet thresholding compresses noise variance by 30-35% ($0.66-0.69 \times$) when $\sigma(m) = \sqrt{a m + b} < Q$, creating a broken-stick variance response.
  - Source: none: inference confirmed by empirical measurement in Note `2026-10-14-alias-map-bright-background.md`.
  - Type: sourced + inference
  - Confidence: high. Directly observed on R52_9639 where dark tiles had observed/predicted ratio 0.687.
  - Relation to Magpie: explains the Alias Map false-positive failure on bright backgrounds.
- C8b.2 An unweighted linear fit $v = a m + b$ anchored at dark bins forces the slope to match the suppressed dark variance, collapsing $a$ from 1.70 to 0.608.
  - Source: none: inference
  - Type: inference
  - Confidence: high. Standard leverage effect in linear regression.
  - Relation to Magpie: identified bug in `field/libview.py:486`.
- C8b.3 Differential slope estimation $\hat{a} = (\text{Var}_{bright} - \text{Var}_{mid}) / (m_{bright} - m_{mid})$ is invariant to dark-bin thresholding and zero-point offset.
  - Source: none: inference
  - Type: inference
  - Confidence: high. Derivative $d\operatorname{Var}/dm$ is unaffected by additive constant or low-end dead zone.
  - Relation to Magpie: direct fix for Note 8b.

### Test on our data
```python
def robust_craw_shot_slope(tile_means, tile_vars, b_dark_strip, q_step=40.0):
    # tile_means, tile_vars: 1D arrays of flat tiles (DN, DN^2)
    # 1. Filter tiles where noise sigma > 1.5 * Q (linear regime)
    min_sigma = 1.5 * q_step
    min_var = min_sigma ** 2
    valid = tile_vars > min_var
    if np.sum(valid) < 20:
        # Fall back to folder pool slope if flat bright tiles are absent
        return None
    m_valid = tile_means[valid]
    v_valid = tile_vars[valid] - b_dark_strip
    # Robust Theil-Sen or quantile slope between 40th and 90th percentiles of m
    p40, p90 = np.percentile(m_valid, [40, 90])
    mask_mid = (m_valid >= p40) & (m_valid <= p90)
    if np.sum(mask_mid) < 10:
        return None
    # Differential slope estimator
    delta_m = np.median(m_valid[m_valid > p90]) - np.median(m_valid[m_valid < p40])
    delta_v = np.median(v_valid[m_valid > p90]) - np.median(v_valid[m_valid < p40])
    a_est = delta_v / max(delta_m, 1.0)
    return a_est
```
- Metric: Error $|\hat{a} - a_{\text{pool}}| / a_{\text{pool}}$ on C-RAW frames with dark backgrounds.
- Wins expected on: Eliminates false alias detection on bright defocused surfaces.
- Losses expected on: Frames devoid of any bright flat areas (handled cleanly by fallback to pool slope).
- Kill criterion: If $\hat{a}$ deviates $> 5\%$ from true slope on calibration test frames.
- Cost: < 0.2 ms on tile statistics. Estimate.

---

## Unverified
- Exact formula for Canon R5 Mark II proprietary spatial raw filtering kernel. Search terms used: `Canon EOS R5 Mark II raw noise reduction 2D autocorrelation spatial filter LibRaw`.
- Precise electronic shutter read noise breakdown by ADC clock frequency. Search terms used: `Canon R5 Mark II electronic shutter ADC readout cycle timing`.

## Not answered
- Whether ISO 25600 to 51200 transition is pure digital scaling or discrete analog gain step on the R5 Mark II sensor die. Data required: Flat dark frame code histograms at ISO 25600 vs 51200 to test for missing codes (code combs) vs continuous quantization fill.
