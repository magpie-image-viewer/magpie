Written by a Gemini session (2026-10-15..17), unreviewed; claims unverified.

# Research Brief: Optimal Neural Architectures, Loss Formulations, and Training Strategies for High-ISO RAW Photo Sharpness Ranking

**Target Audience**: Gemini 4 Argon (Deep Research)  
**Project**: Magpie (Canon CR3 RAW Burst Sharpness & Focus Evaluator)  
**Date**: 2026-10-15  
**Domain**: Computational Photography, Optical Physics, Bayesian Pairwise Ranking, Deep Learning on Bayer RAW Signals  

---

## Executive Summary & Objective

Magpie evaluates burst captures (20–30 consecutive frames in ~1 second) of moving wildlife (birds, mammals) taken with telephoto lenses (500–1000 mm effective) on Canon EOS R5 Mark II cameras. Inside each burst, the lens focus sweeps through a narrow depth-of-field, or subject motion introduces sub-pixel smear. The core objective is **within-burst relative sharpness ranking**: given a crop around the subject, the model must output a scalar sharpness score that orders the frames identically to a skilled human expert inspecting 100% crops.

Hand-built statistical and spectral energy metrics perform well at low-to-medium noise, but struggle at extreme ISO (6400 to 51200):
- **Fusion Score (`mg_p`)**: A calibrated logistic regression over edge width and fine-detail energy. Fails or drops on multi-point autofocus bursts (where single AF-box metadata is absent) and saturates under photon noise.
- **Green Detail (`gd_rel` / `gd_z`)**: High-frequency band energy in green Bayer channels. Drops from 0.854 pair accuracy at normal ISO to 0.750 at extreme ISO because fine-detail spatial frequencies sink below the sensor noise floor.
- **Band Ladder (`bl_rel`)**: A hand-built multi-octave filter ranker operating at spatial frequency bands where signal still exceeds noise. Currently the strongest benchmark on extreme ISO (0.924 pairwise accuracy on series 0–11).

Prior neural network attempts (85k parameter Architecture A) yielded mixed results:
- **Run 1 (Synthetic blur + noise top-up)**: Anti-correlated with human picks at high ISO (pairwise accuracy 0.400). It learned to mistake high-frequency noise and edge overshoot as sharpness detail.
- **Run 2 (Physical distance labels & Dual Pixel RAW disparity)**: Achieved 0.874 on top-round pairs near peak focus, but only 0.675 overall. It saturated on shoulders of focus sweeps ($\mu \approx 3.0$, ~8 px blur disc floor), making shoulder pair ordering a random coin flip.
- **Run Pairs (`run_pairs`, direct human pick fine-tuning)**: Reached 0.836 out-of-fold accuracy on clean held-out extreme-ISO series and 0.898 on top-round pairs (+0.102 over Band Ladder). However, it suffered severe **normal-ISO collapse** (Graded Set G AUC fell from 0.929 to 0.761; Field Set P fell from 0.780 to 0.731).

**The Challenge**:
We are opening Round 3 of model development. Computational training budget on large GPUs is **unconstrained**. Inference budget at runtime is expanded to **100 ms on 8 CPU threads** (with standard ONNX Runtime opset $\le 17$, dynamic shapes, or GPU acceleration via DirectML/CUDA). Network capacity is expanded to **1–4M parameters and ~10 GFLOPs**.

We require rigorous, actionable, mathematically sound advice from Gemini 4 Argon on how to structure the architecture, loss functions, synthetic data mixing, multi-ISO conditioning, and training curriculum to beat Band Ladder ($> 0.924$) at high ISO while maintaining the normal-ISO regression guard ($> 0.929$ AUC).

---

## 1. Physical Domain & Sensor Observation Model

### 1.1 Sensor & Optical Characteristics
- **Camera Body**: Canon EOS R5 Mark II.
- **Sensor Architecture**: Stacked CMOS, dual-pixel photodiode architecture, $4.4\,\mu\text{m}$ pixel pitch, 14-bit A/D conversion (recorded in CR3 / C-RAW lossless/lossy formats).
- **Color Filter Array (CFA)**: Bayer quincunx lattice. The two green sub-pixels ($G_1$ at $(2i, 2j+1)$ and $G_2$ at $(2i+1, 2j)$) form a 45-degree rotated Cartesian grid with spatial sampling density $2\times$ that of Red or Blue.
- **Nyquist Boundary**: Green channel Nyquist limit is defined by the diamond $|f_x| + |f_y| \le 0.5\text{ cycles/sensor px}$. Frequencies outside this diamond alias into lower bands.

### 1.2 Observation Equation
In raw digital numbers (DN) above the optical black level ($B \approx 512$ or $2048$):
$$G(\mathbf{x}) = \left[ \left( S \ast h_{\text{sys}} \ast h_{\text{extra}} \right)(\mathbf{x}) \right]_{\text{quincunx}} + n(\mathbf{x})$$

Where:
- $S(\mathbf{x})$: True continuous spectral radiance of the subject (natural feathers, fur, eye specularities).
- $h_{\text{sys}}$: Static system point-spread function (PSF), invariant across all frames of a single burst:
  $$h_{\text{sys}} = h_{\text{lens}}(N, \lambda) \ast h_{\text{diffraction}}(N) \ast h_{\text{pixel\_box}} \ast h_{\text{OLPF}}$$
  For long telephoto lenses (e.g. 500–800 mm at $f/5.6$–$f/11$), diffraction spot diameter ranges from $7\,\mu\text{m}$ to $15\,\mu\text{m}$ ($1.5$ to $3.5$ sensor pixels).
- $h_{\text{extra}}$: Variable degradation specific to frame $k$ in the burst:
  - **Defocus**: Geometric blur disc of diameter $D$ sensor pixels with possible spherical aberration rim weighting:
    $$h_{\text{defocus}}(r) \propto \left(1 + q \left(\frac{r}{R}\right)^2\right) \cdot \mathbf{1}_{r \le R}$$
  - **Motion Smear**: 1D line integral of length $L$ sensor pixels along angle $\phi$:
    $$h_{\text{motion}}(\mathbf{x}) \propto \mathbf{1}_{\mathbf{x} \in \text{line segment}(L, \phi)}$$
- $n(\mathbf{x})$: Heteroscedastic Poisson-Gaussian sensor noise:
  $$\mathbf{E}[n(\mathbf{x})] = 0, \quad \operatorname{Var}[n(\mathbf{x})] = a \cdot m(\mathbf{x}) + b$$
  where $m(\mathbf{x})$ is the local photon signal, $a$ is the camera's analog/digital gain factor (Photon Gain), and $b$ is the read noise variance measured per-frame from optical black margins. At ISO 51200, $a$ and $b$ are two orders of magnitude higher than at ISO 100.

### 1.3 The Subject Depth / Focus Sweep Geometry
In field focus sweeps, subjects are rarely planar targets. A bird perched at an angle or a cat's face presents depth variation across the $480 \times 480$ sensor pixel crop:
- In frame $k$, the eye may be in critical focus while the wing is blurred.
- In frame $k+3$, the wing is in critical focus while the eye has defocused.
- Human experts judge sharpness by looking for the **sharpest resolved feature** (the peak local detail), not the spatial average across the entire bounding box.
- Standard spatial mean pooling averages out the sharpest feature with defocused background, causing severe ranking errors.

---

## 2. Ground Truth & Dataset Inventory

| Dataset | Sample Volume | ISO Range | Ground Truth Source | Nature of Labels |
|---|---|---|---|---|
| **High-ISO Stacks (`nn-train-export`)** | 23 series (690 frames, 20 series with picks), 1,669 pair judgments (1,108 decided frame-vs-frame, 159 top-round) | 6400 to 51200 | Human Expert (Magpie Author) | Forced-choice pairwise ($A \succ B$, $B \succ A$, tie), evaluated on registered 480 px crops |
| **Field Set P** | 46 field bursts, 377 frames, 2,810 pair judgments | 100 to 12800 | Human Expert | Pairwise picks on live field bursts (birds in flight, perched, mammals) |
| **Graded Set G** | 47 bursts, 854 frames | 100 to 12800 | Human Expert | Absolute 4-tier categorical grades: Sharp, Slight, Soft, Very Soft |
| **Near-Miss Set N** | 14 bursts, 208 frames | 100 to 6400 | Human Expert | Within-burst pair accuracy on ambiguous/difficult near-focus frames |
| **Focus Ladders & DPRAW** | 118 focus sweeps, ~4,700 frames | 100 to 51200 | Synthetic / Physical Agents | Physical distance encoder readings & Dual Pixel disparity maps |
| **Unlabelled High-ISO RAWs** | 690 full-frame CR3 bursts | 6400 to 51200 | None | Raw pixel planes available for self-supervision and teacher distillation |

### Key Benchmark Numbers on Series 0–11 (773 Decided Pairs)
- **Band Ladder (`bl_rel`)**: 0.924 [0.900, 0.948] overall | 0.918 on top-round pairs.
- **Green Detail (`gd_rel` / `gd_z`)**: 0.750 [0.703, 0.796] overall | 0.899 on top-round pairs.
- **Shipped NN Run 2**: 0.675 [0.636, 0.709] overall | 0.874 on top-round pairs.
- **Run Pairs (`run_pairs`)**: 0.836 [0.818, 0.863] on clean held-out series 8–11 | 0.898 on top-round pairs (+0.102 over Band Ladder).

---

## 3. The 10 Proposed Techniques (S1 to S10)

### S1. 5-Fold Nested CV with Extended Architecture & Attention Pooling
- **Concept**: Replace Architecture A (84k params, stride 8, inverse-variance mean) with Architecture A-Wide (1–4M params, receptive field $\ge 128$ plane pixels) featuring learned spatial attention pooling ($w = \operatorname{softmax}(\alpha)$ over cells).
- **Validation**: Strict 5-fold cross-validation partitioned by series (4 series held out per fold, balancing ISOs). Epoch selection and hyperparameter choices performed strictly inside inner folds.
- **Open Questions**:
  - What receptive field is optimal? Does a receptive field covering the full crop ($> 240$ plane px) blur out localized fine detail?
  - Does spatial softmax attention overfit to high-contrast edges or specular highlights rather than genuine focus sharpness?

### S2. Dense Teacher Distillation from Band Ladder
- **Concept**: Band Ladder achieves 0.924 on extreme ISO. Use it as a teacher over all 690 unlabelled frames across multiple random crop positions:
  $$\mathcal{L}_{\text{distill}} = \sum_{(i, j) \in \text{burst}} | \sigma(s_i^{\text{student}} - s_j^{\text{student}}) - \sigma(z(\text{bl}_i) - z(\text{bl}_j)) |^2$$
  Followed by low-learning-rate fine-tuning on human picks with frozen early layers.
- **Open Questions**:
  - How to prevent the student from merely copying Band Ladder's systematic failure modes (e.g., contrast bias)?
  - How to weight the distillation loss relative to the teacher's margin $|\text{bl}_i - \text{bl}_j|$?

### S3. Matched-Noise Synthetic Ordered Chains
- **Concept**: Repair Run 1's failure by taking the sharpest registered burst frames, applying continuous green-quincunx FFT blur (discs $D \in [0.5, 30]$ px), and topping up Poisson-Gaussian noise to match the target frame's exact $(a, b)$ noise parameters. Train on chains of 4–6 blur steps via Plackett-Luce listwise ranking loss.
- **Open Questions**:
  - What noise top-up distribution avoids creating spectral color artifacts?
  - Should synthetic chains be mixed 1:1 per batch with human picks, or used as a pre-training phase?

### S4. Burst-Relative (Reference-Conditioned) Pair Network
- **Concept**: Rather than outputting independent scalar scores, the network takes a 4-channel input of Frame $A$ and Frame $B$ (or Frame $A$ concatenated with the burst's temporal median reference). An antisymmetric Siamese or cross-attention head directly outputs $P(A \succ B)$.
- **Open Questions**:
  - How to resolve the $O(N \log N)$ runtime tournament evaluation efficiently within the 100 ms budget?
  - How to mathematically guarantee transitivity and prevent cyclic ranking triples ($A \succ B \succ C \succ A$)?

### S5. Residual Model on Hand-Built Band Ladder
- **Concept**: Directly parameterize the sharpness score as:
  $$s(\text{crop}) = z(\text{bl\_rel}) + \lambda \cdot g(\text{crop}, a, b)$$
  with $\lambda$ initialized to 0, regularized via an $L_2$ penalty $\beta \|g\|^2$.
- **Open Questions**:
  - Can gradient backpropagation through $g$ learn meaningful corrections without destabilizing the calibrated Band Ladder ranking?
  - Should $g$ take Band Ladder octave energies as auxiliary conditioning inputs?

### S6. Soft Labels via Davidson Bradley-Terry Latent Fit
- **Concept**: Human picks are sparse (~50 per series out of 435 possible pairs). Fit a Bradley-Terry model with Davidson ties on each training series to estimate latent sharpness $\theta_i$ and posterior covariance $\mathbf{\Sigma}$. Train on all $N(N-1)/2$ within-series pairs weighted by Bayesian confidence:
  $$w_{ij} = \Phi\left(\frac{|\theta_i - \theta_j|}{\sqrt{\sigma_i^2 + \sigma_j^2}}\right)$$
- **Open Questions**:
  - Does expanding sparse picks into a full dense graph introduce compounding bias if the rater's transitive consistency is imperfect?
  - What tie parameter $\nu$ best balances inconclusive human picks against true ties?

### S7. Joint Normal-ISO and Extreme-ISO Training (Multi-ISO Conditioning)
- **Concept**: Jointly train on High-ISO Stacks (ISO 6400–51200) and Normal-ISO Field Sets P and G (ISO 100–3200). Use FiLM (Feature-wise Linear Modulation) conditioned on $\log(\text{ISO})$ or $(a, b)$ to adapt convolutional filters dynamically across noise regimes.
- **Open Questions**:
  - How to prevent gradients from low-noise high-contrast frames from dominating the subtle noise-limited gradients of extreme-ISO frames?
  - Is an explicit ISO-balanced batch sampler sufficient, or is a multi-task Pareto optimization necessary?

### S8. Rendered RGB Crops vs RAW Green Bayer Planes
- **Concept**: Compare backbones operating on rendered 480 px sRGB crops (what the human rater viewed on screen, including camera gamma and noise reduction) against backbones operating on linear RAW green Bayer planes.
- **Open Questions**:
  - Does the camera's built-in non-linear tone curve and chroma denoise provide a more perceptually consistent signal than linear RAW DN?
  - Can late fusion of RGB features and RAW plane features outperform either representation alone?

### S9. Hard-Pair Mining & Top-Round Curriculum
- **Concept**: Weight training pairs dynamically based on focus difficulty. Start by training on shoulder-vs-peak pairs; progressively shift loss weighting toward near-peak hard pairs ($|\theta_a - \theta_b| < 1.0$) and top-round human picks (`top == 1`).
- **Open Questions**:
  - What curriculum transition schedule prevents catastrophic forgetting of shoulder ordering while sharpening near-peak discrimination?

### S10. 5-Fold Ensembles & Calibrated Uncertainty
- **Concept**: Combine the 5 fold models from Strategy S1 into a unified ensemble. Measure the variance of predicted frame rankings across the 5 models as an uncertainty metric $\sigma_{\text{ensemble}}$.
- **Open Questions**:
  - Can ensemble variance be calibrated into a statistical confidence certificate (e.g., "Frame $k$ is top-1 with probability $\ge 0.95$")?

---

## 4. Key Questions for Gemini 4 Argon Deep Research

We request deep analytical research, mathematical derivations, and concrete architectural recommendations on the following six core questions:

### Question 1: Optimal Loss & Pairwise Ranking Formulation
- For sparse, noisy, human pairwise choices with ties ($A \succ B$, $B \succ A$, $A \sim B$):
  - Is Bradley-Terry binary cross-entropy with Davidson ties mathematically optimal, or would a listwise Plackett-Luce formulation over the full focus sweep provide stronger structural regularisation?
  - How should ties ($y = 0.5$) and conflicting judgments be formulated in the loss function to avoid pulling the model toward a trivial constant floor?
  - Should we enforce a margin-ranking penalty $\max(0, m - (s_a - s_b))$ scaled by human vote consensus?

### Question 2: Noise-Resilient Architecture for Bayer RAW Under Extreme Poisson-Gaussian Noise
- At ISO 25600–51200, pixel variance $\sigma^2 = a \cdot m + b$ dominates fine-detail spatial frequencies:
  - How should convolutional backbones be structured to extract sub-pixel phase/edge sharpness without hallucinating high-frequency noise grains as texture?
  - What is the optimal spatial pooling mechanism for tilted subjects? How can we mathematically pool spatial sharpness cells (e.g., generalized mean $L_p$ with learned $p$, spatial softmax attention, or soft top-$k$) so that localized peak focus is preserved without being contaminated by out-of-focus background cells?
  - Does GroupNorm / LayerNorm alter the relative intra-burst contrast cues needed for ranking? What normalization layers are strictly safe for batch-size-1 runtime evaluation?

### Question 3: Multi-ISO Conditioning & Preventing Normal-ISO Regression
- `run_pairs` trained on ISO 6400–51200 collapsed at normal ISO (Set G AUC dropped from 0.929 to 0.761):
  - Why did fine-tuning on noisy planes destroy low-noise feature representations?
  - What architectural conditioning (FiLM, Cross-Attention with noise embeddings, or scale-space gating) allows a single model to act as a high-frequency energy estimator at ISO 100 while transitioning to a multi-scale band-contrast estimator at ISO 51200?
  - What batch sampling and loss re-weighting strategies guarantee that high-ISO performance stays $> 0.90$ while normal-ISO AUC stays $> 0.929$?

### Question 4: Distillation and Synthetic Data Blending Strategy
- Given Band Ladder's 0.924 benchmark and the ability to generate unlimited synthetic quincunx blurs:
  - What is the most effective distillation loss to transfer Band Ladder's within-burst ordering to unlabelled bursts without transferring its contrast bias?
  - How should synthetic ordered chains (Strategy S3) be scheduled relative to real human picks? What loss function prevents synthetic disc blurs from overfitting the model to idealized geometric PSFs?

### Question 5: Representation Space: Linear RAW Quincunx vs Rendered RGB
- Humans rate rendered, tone-mapped sRGB crops on an OLED display; the network has historically processed linear RAW green Bayer planes:
  - What information is lost or distorted in the camera's image processing pipeline (bilinear/demosaicing, gamma 2.2 tone curves, edge sharpening, chroma noise reduction)?
  - Is there a theoretical advantage to a dual-stream architecture (one stream reading linear green quincunx planes, one stream reading rendered RGB) joined via late fusion?

### Question 6: Breaking Through the 0.924 Ceiling
- Band Ladder reaches 0.924 on all pairs and 0.918 on top pairs using fixed octave filters.
- What mathematical or optical signals exist in RAW Bayer data that a linear filter cannot extract, but a non-linear neural network can? (e.g., green quincunx phase disparity, asymmetric coma/spherical aberration rim profiles, non-linear edge kurtosis).
- Provide a concrete, phased research roadmap and recommended model architecture configuration to clear 0.950 pairwise accuracy on extreme-ISO focus sweeps.

---

## 5. Required Output Format

Please provide:
1. **Theoretical Analysis**: Mathematical justifications for each recommendation.
2. **Architecture Specification**: Exact layer-by-layer blueprints (channel counts, kernel sizes, dilation rates, activation functions, normalization, and pooling heads) with parameter counts and GFLOP estimates.
3. **Loss Functions & Equations**: Explicit mathematical equations for all loss terms, sampling probabilities, and curriculum schedules.
4. **Concrete Training Recipes**: Recommended optimizers, learning rate warmup/decay schedules, weight decay, batch composition, and convergence criteria.
5. **Ablation & Validation Matrix**: Prioritized sequence of empirical experiments to validate hypotheses on the existing 20-series dataset.
