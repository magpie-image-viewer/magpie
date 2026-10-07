# Review: "High-ISO Edge Detection and Absolute Crispness Evaluation in Bayer RAW Data" (third Gemini report, 2026-10-07)

Reviewer: eagle. Source: `<downloads>/RAW Edge Detection Research.pdf` (14 pages), Gemini's answer to
`notes/2026-10-07-raw-edge-problem-statement.md` (version 3). Checked against the sensor record
(`notes/eagle/KNOWLEDGE.md`, `notes/eagle/2026-10-07-gemini-raw-edge-review.md`, Spike S1 benchmark results),
analytical derivations, and synthetic probes in `magpie/notes/eagle/proto/2026-10-07-verify-s2-gating.py`.

## Verdict in five lines

- The report correctly identifies the core dilemma (area dilution vs high-ISO variance collapse) but commits fatal
  mathematical and physical category errors in three of its four core recommendations.
- Phase Congruency (Q3) is physically invariant to symmetric blur (defocus, Airy, Gaussian): a symmetric optical PSF
  possesses a purely real transfer function, preserving Fourier phase alignment across blurs; it cannot rank focus.
- James-Stein shrinkage (Q4) algebraically cancels out when averaging shrunk estimates into a single scalar zone score
  ($\sum w_i (\hat{\mu}_i^{JS} - \bar{X}) \equiv 0$); it reduces identically to the precision-weighted BLUE grand mean.
- Noise stabilization (Q1) confuses auto-power with cross-power: adding an artificial noise floor $\epsilon = \operatorname{Var}(n)$
  injects massive bias into zero-mean cross-power, forcing pure noise and soft focus frames to score $1.0$ (rated sharp).
- Salvaged for Spike S2: smooth spatial mask apodization $W(x, y)$ to eliminate boundary sinc-splatter, Parseval band
  inversion to spatial domain, and $v1$ log-ratio Bayesian shrinkage with $\gamma(M) = \sum W^4 w^4 / \sum w^4$.

## 1. Claim-by-Claim Triage

### Already known or adopted here (correct)
- Dual-green photosite independence $n_1 \perp n_2$ and affine noise model $\operatorname{Var}(n) = a S + b$.
- Area dilution mechanism of $v1$ on thin wires and mixed bokeh.
- Sparse-pixel variance explosion $\operatorname{Var}(Q_k) \approx \sigma_1^2 \sigma_2^2$ observed in Spike S1 ($es\_steep$).
- Parseval identity linking spatial band-product integration to Fourier cross-spectral density.

### Mathematically sound & adopted for Spike S2
- **Apodized Spatial Envelope $W(x, y)$ (p. 4–5)**: Hard binary truncation introduces sinc sidelobes in the frequency domain,
  leaking low-frequency bokeh into high-frequency measurement bands. Applying a cosine or Gaussian transition to the
  dilated edge mask ($D = 3$–$4$ half-res px) confines spatial evaluation without spectral splatter.
- **Parseval Band Inversion Architecture**: Inverting Fourier annuli ($B2$ and $REF$) to the spatial domain first,
  then accumulating point-wise cross-products $P_{\text{band}} = (H \cdot W)(g_{\text{band}} \cdot rb_{\text{band}})$ under mask $W(x, y)$,
  reproduces Fourier $v1$ when unmasked (relative error $< 10^{-7}$) while enabling spatial edge gating.
- **Degrees of Freedom Preservation**: Gating across dilated edge envelopes ($N \sim 500$–$2000$ px) retains sufficient
  degrees of freedom to beat down photon noise variance at ISO 12800, unlike S1's sparse 50–200 px mask.

### Refuted or flawed (physics, mathematics, or citations)
- **Phase Congruency for Focus Sharpness (p. 7)**:
  - *Physics refutation*: For any symmetric PSF $h(x) = h(-x)$, $\mathcal{H}(\omega) \in \mathbb{R}^+$, so $\angle [S(\omega) \mathcal{H}(\omega)] = \angle S(\omega)$.
    Defocused edges possess identical phase congruency to sharp edges ($PC \approx 1.0$). Phase congruency measures feature symmetry/edge type, not blur width.
  - *Formulation error*: Omitted filter $L_2$ norm from Rayleigh parameter ($\mu_R = \sigma_G \sqrt{\pi/2}$ is dimensionally wrong); placed summation over scale outside energy floor, destroying cross-scale vector phase cancellation.
- **James-Stein Shrinkage for Scalar Pooling (pp. 8–10)**:
  - *Mathematical refutation*: James-Stein shrinkage applies to estimating vectors of dimension $p \ge 3$ under Euclidean loss $E[\|\hat{\boldsymbol{\theta}} - \boldsymbol{\theta}\|^2]$.
    When shrunk estimates $\hat{\mu}_i^{JS}$ are averaged into a single scalar zone score, $\sum w_i (\hat{\mu}_i^{JS} - \bar{X}) = c \sum w_i (X_i - \bar{X}) \equiv 0$.
    The shrinkage identically cancels out (verified numerically to machine epsilon $2.22 \times 10^{-16}$). Under Gaussian noise, scalar BLUE is the precision-weighted mean $\bar{X} = \sum w_i X_i / \sum w_i$. James-Stein adds zero value to scalar pooling.
- **Additive Noise Floor $\epsilon$ in Cross-Spectral Ratio (p. 5)**:
  - In cross-spectral density between independent channels $n_1 \perp n_2$, expected noise is zero: $E[S_{B2}(M)] = 0$.
  - Adding $\epsilon = \operatorname{Var}(n)$ to both numerator and denominator forces $(0 + \epsilon) / (0 + \epsilon) = 1.0$ on pure noise or soft focus, destroying contrast.
- **Structure Tensor Coherence $C = (\lambda_1 - \lambda_2)/(\lambda_1 + \lambda_2)$ for Noise Rejection (p. 8)**:
  - Refuted by numerical test: on pure Gaussian white noise, sample coherence has mean 0.266, 90th percentile 0.456, max 0.832. Wishart sample eigenvalues repel.
  - R5 Mark II dark strip has empirical coherence floor of 0.50–0.85 (`KNOWLEDGE.md` §4).
- **Hallucinated Citations (pp. 11–14)**:
  - Ref 10: "Daily Papers - Hugging Face - Qwak, url?q=spectral%20leakage"
  - Ref 22: TechPowerUp forum thread on CPU benchmarking
  - Ref 33: "The Achilles tendon enthesis rebuilds its mineralization front" (arXiv 2608.23210)
  - Ref 39: "Glossary - Computational Photography, an AI-powered Slopendium"

## 2. Actionable Specification for Spike S2 (Edge Gated Cross)

Use the formulation verified in `notes/eagle/proto/2026-10-07-verify-s2-gating.py`:
1. **Inputs**: $128 \times 128$ half-res planes $G1, G2, R, B$, noise slope $a$, dark strip variances $\mathbf{obv}$, origin parity.
2. **2D FFTs**: $F_g = \operatorname{rfft2}(g \cdot w)$, $F_{rb} = \operatorname{rfft2}(rb \cdot w)$ with 2D Hann window $w$.
3. **Radial Annuli Inversion**:
   $$H_{\text{REF}} = (0.05 \le f_r < 0.10) \cap \text{diamond}, \quad H_{B2} = (0.15 \le f_r < 0.25) \cap \text{diamond}$$
   $$g_{\text{ref}} = \operatorname{irfft2}(F_g H_{\text{REF}}), \quad rb_{\text{ref}} = \operatorname{irfft2}(F_{rb} H_{\text{REF}})$$
   $$g_{b2} = \operatorname{irfft2}(F_g H_{B2}), \quad rb_{b2} = \operatorname{irfft2}(F_{rb} H_{B2})$$
   $$P_{\text{REF}} = (H \cdot W)(g_{\text{ref}} \cdot rb_{\text{ref}}), \quad P_{B2} = (H \cdot W)(g_{b2} \cdot rb_{b2})$$
4. **Mask Formation & Fallback**:
   - Detect edges on $G1$ via oriented matched filter ($z \ge 5.0$, false pieces $\le 0.02$).
   - Dilate by radius $R = 4$ half-res px and apply boundary roll-off $\to W(x, y) \in [0, 1]$.
   - Fallback: if $\sum W < 0.02 \times \text{ZoneArea}$ or $\sum W < 16$, set $W \equiv 1$ (reverts to standard $v1$).
5. **Accumulation & Posterior**:
   $$S_{B2}(W) = \sum_{x,y} W(x, y) P_{B2}(x, y), \quad S_{\text{REF}}(W) = \sum_{x,y} W(x, y) P_{\text{REF}}(x, y)$$
   $$\gamma = \frac{\sum W^4 w^4}{\sum w^4}, \quad z_{B2} = \frac{S_{B2}(W)}{\sqrt{\gamma v_{\text{pb}} n_{B2}}}, \quad z_{\text{REF}} = \frac{S_{\text{REF}}(W)}{\sqrt{\gamma v_{\text{pb}} n_{\text{REF}}}}$$
   $$r_2 = \log_{10}\left(\frac{\max(S_{B2}(W), 10^{-3} |S_{\text{REF}}(W)|)}{S_{\text{REF}}(W)}\right), \quad v1\_edge = \operatorname{posterior}(r_2, z_{B2}, z_{\text{REF}})$$

## 3. Recommendation

- Do not implement DTCWT wavelet banks, Phase Congruency, or James-Stein shrinkage.
- Proceed with Spike S2 implementation in `sharplib` and benchmark against the 854 study dataset.
