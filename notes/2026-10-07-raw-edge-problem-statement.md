# Problem statement: detecting and measuring edges in camera RAW files

Revised 2026-10-07 (third version): updated with findings from the second Gemini report review and empirical benchmark spikes on Canon EOS R5 Mark II bursts up to ISO 12800.

## 1. Goal

Given a camera RAW file and a small square zone in it (the autofocus zone, typically 256 x 256 sensor pixels), output one number that says how sharply that zone is focused, so frames can be ranked sharp to soft within high-speed bursts. It must work for any subject: birds, mammals, people, foliage, and thin twigs/wires against flat sky.

A second goal is an absolute "crispness" reading for the very best frames (how thin the sharpest edges are, in sensor pixels), so that a top level above "sharp" can be shown.

The core unsolved challenge: **How to obtain an edge-local measurement that cures flat-background area dilution without collapsing into noise at ISO 6400–25600.**

---

## 2. The Data & Constraints

- **Sensor & Files**: Canon CR3 files (primarily EOS R5 Mark II 45 MP stacked sensor). 14-bit Bayer mosaic (RGGB), black level 512–2048 DN, white level 16383. Lossless decode yielding half-res planes (R, G1, G2, B, each 128 x 128 for a 256 x 256 sensor zone).
- **ISO Range**: ISO 100 to 25600 (predominantly ISO 1600 to 12800 in real wildlife bursts).
- **Independent Noise**: G1 and G2 sit on separate photosites diagonally adjacent:
  $$\text{G1}(i, j) = (2i, 2j+1), \quad \text{G2}(i, j) = (2i+1, 2j)$$
  Their sensor noise is statistically independent: $n_1 \perp n_2$, with affine variance $\operatorname{Var}(n) = a \cdot \text{signal} + b$ measured directly on the frame (slope $a$ from the green residual, $b$ from the optically black dark strip).
- **Diffraction & Optics**: Known from metadata (Airy core $\sigma_{\text{Airy}} = 0.42 \lambda N / p$). In-camera maker notes verify that Distortion, Chromatic Aberration, and Digital Lens Optimizer (DLO) are set to Off on camera files.
- **Speed & Stack**: NumPy and C++ only (no SciPy, no scikit-learn). Target budget is $\le 2$–$5$ ms per zone beyond decode.
- **Evaluation Benchmark**: 839 real wildlife frames across 47 bursts (5,472 within-burst frame pairs), with ground-truth blind HUMAN focus grades ($y_a \in \{\text{sharp}, \text{soft}\}$). Repeat human grading consistency is 67% exact and never $> 1$ grade off.

---

## 3. What Exists Today & The Performance Gap

| Method | Overall AUC | ISO 1600–5000 Pair Acc | ISO $\ge 6400$ Pair Acc | Primary Failure Mode |
|:---|:---:|:---:|:---:|:---|
| **$v1$: Full-Zone Cross-Spectral Ratio** | **0.882** | **0.902** | **0.894** | **Area dilution**: Integrates whole zone. Thin sharp twig on sky reads soft (scores 30/77 sharp). Averages bokeh into subject. |
| **$e1$: Camera JPEG Gradient Steepness** | 0.820 | 0.876 | 0.700 | **High-ISO collapse**: Noise reduction smears edges; squared gradient $|\nabla L|^2$ latches onto noise energy. |
| **Edge Spread / Parametric erf Fit** | 0.488–0.675 | 0.62–0.78 | 0.53–0.68 | **Model misfit & extreme-value bias**: Natural edges are not erf steps ($\chi_r^2 \gg 1$). Low percentiles latch onto noise/clutter. |
| **$es\_steep$: Split-Green Cross Steepness (S1)** | 0.675 | 0.827 | 0.667 | **Sparse-pixel variance explosion**: Local cross-gradient $Q_k$ has zero noise mean but huge variance per pixel at ISO $\ge 6400$. |

---

## 4. What Was Probed & Triaged from the Second Gemini Report

The second Gemini report proposed parametric erf width fitting via VARPRO with a background slope, a-contrario orientation testing, and uncertainty-weighted modal clustering. We rigorously probed these claims on the 854 benchmark set:

1. **Modal Pooling / Clustering on Fitted Widths (Contradicted)**:
   - Probed on real contour dumps: AUC was 0.474–0.614, within-burst pair accuracy 0.445–0.675. Modal clustering does not rescue fitted widths.
2. **Background Slope in Edge Fitting (Contradicted)**:
   - Probed on 84 real frames (371 burst pairs): real edges with high contrast ($t \ge 60$) had median reduced $\chi_r^2 = 6.4$ (95% fail $\chi_r^2 \le 1.6$). Adding a background slope term worsened collinearity and did not reduce $\chi_r^2$ (median $\chi_r^2$ 4.1–10.8). Even restricting to a tight $\pm 5$ px edge core failed ($\chi_r^2 \approx 4.2$). Natural bird edges carry texture, shading, and optical asymmetry; they are not erf steps.
3. **Detection in RAW is NOT the Bottleneck (Measured Fact)**:
   - Oriented matched filters on G1 against a simulated noise null showed that a threshold of $z \ge 5.0$ yields expected false-alarm rate $\le 0.02$ pieces per zone while retaining dozens of genuine edge pieces at ISO 12800 (87% confirmed on the independent G2 plane).
4. **Split-Green Cross-Gradient Steepness ($es\_steep$, Spike S1 Tested)**:
   - To eliminate noise bias without fitting an erf, we Fourier phase-shifted G2 onto G1 positions ($\Delta r = -0.5, \Delta c = +0.5$) and accumulated the cross-gradient product:
     $$Q_k = \nabla G1_k \cdot \nabla G2s_k, \quad \rho^2 = \frac{\overline{Q_f}}{\overline{Q_c}}$$
   - Because $n_1 \perp n_2$, $E[Q_k] = |\nabla s|^2$ has zero noise energy expectation.
   - **Empirical result**: On the 839-frame benchmark, within-burst pair accuracy at ISO $\ge 6400$ collapsed to **0.667** (identically failing like $e1$).
   - **Diagnosis**: While $E[Q_k]$ is unbiased, the variance per pixel $\operatorname{Var}(Q_k) \approx \sigma_1^2 \sigma_2^2$ at ISO 6400–12800 is immense ($\sigma^2 \sim 500$–$1500$). Averaged over only 50–200 sparse edge pixels, the standard error of the mean cross product swamps natural edge contrast differences.

---

## 5. The Core Dilemma

- **Why $v1$ wins at ISO 12800 (0.894 accuracy)**: $v1$ computes full 2D Fourier transforms over the entire $128 \times 128$ half-res plane. The cross-spectral power $S_{B2} = \sum_{k \in B2} \operatorname{Re}(F_{G1}[k] F_{G2s}^*[k])$ integrates over thousands of Fourier bins. The noise variance drops as $1/\sqrt{N_{\text{bins}}}$, and a Bayesian prior contracts noisy estimates.
- **Why $v1$ fails on thin lines & mixed zones**: Summing over the whole spatial zone dilutes a crisp thin wire covering 5% of the frame with 95% empty sky or blurry background.
- **Why local edge measures fail at ISO 12800**: Any measure evaluated strictly on sparse pixels (erf profile slices, pixel-wise gradients) has insufficient sample support ($N \sim 10^1$–$10^2$) to beat down the high-ISO photon/read noise variance.

---

## 6. Questions for Deep Research (Third Round)

We need concrete mathematical formulations and algorithmic designs that solve this bias-variance conflict:

### Q1. Edge-Gated Cross-Spectral Analysis ($R_{\text{edge}}$ / Masked $v1$)
How should cross-spectral energy be gated spatially without destroying spectral properties?
- If we band-pass filter G1 and G2s in Fourier space first to produce band images $B(G1)$ and $B(G2s)$, and then accumulate cross-product energy only over an edge mask $M$:
  $$S_{\text{band}}(M) = \sum_{p \in M} B(G1)[p] \cdot B(G2s)[p]$$
  1. How should the spatial edge mask $M$ be formed to maximize sample support (e.g. dilating $z \ge 5$ edges to cover $N \sim 500$–$2000$ pixels) while preventing leakage from distant bokeh?
  2. Does spatial gating after Fourier band-pass filtering introduce boundary artifacts, and how can they be normalized?
  3. How should the ratio $R_{\text{edge}} = S_{B2}(M) / S_{REF}(M)$ be stabilized when edge support $M$ is small?

### Q2. Multi-Scale / Wavelet Dual-Green Cross Correlation
Instead of FFT annuli or pixel gradients, is there an optimal dual-channel wavelet, steerable pyramid, or multi-scale filter bank that provides:
- Compact spatial support (localization to edge regions),
- Closed-form uncorrelated noise cancellation between G1 and G2,
- Sufficient statistical degrees of freedom to avoid high-ISO variance collapse?

### Q3. Texture vs. Edge Disambiguation at High ISO
At ISO 12800, fine stochastic texture (bird plumage, grass) and high-frequency sensor noise both have power near the Nyquist limit.
- How can a RAW metric distinguish between:
  (a) In-focus fine coherent edge structure,
  (b) In-focus incoherent micro-texture,
  (c) Defocused subject + noise?
- Can cross-channel coherence between $(R+B)/2$ and Green provide an independent gating signal without noise leakage?

### Q4. Robust Pooling Across Heterogeneous Edge Populations
When a zone contains multiple edges with varying contrast, orientation, and local SNR:
- Why do non-linear poolings (modal clustering, quantiles, trimmed means) consistently underperform linear spectral integration on real bursts?
- What is the statistically optimal pooling estimator for multi-edge focus ranking under heavy-tailed non-Gaussian noise?
