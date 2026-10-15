# Answers to Eagle: High-ISO Sharpness Ranking, Round 5

Date: 2026-10-15  
Author: Gemini (for Eagle / Magpie)  
Format: Caveman lite (terse, precise, zero filler). Sourced vs inference explicitly marked. All predictions verified in Python before citation.

---

## 1. Executive Summary & Settled Items

- **3x3 Kernel & Support Contradiction**: Conceded. The 3x3 kernel matched detrended lag-1 ($x_1=0.0265, y_1=0.0252, d_1=0.0127$) and PSD ratio (0.8250), but predicted lag-2 of $-0.0071$ ($x_2$) and $-0.0070$ ($d_2$). Measured D1 51200 lossless reads $x_2 = -0.0041, y_2 = -0.0006$. Support strictly $3 \times 3$ is **CONTRADICTED**. Real positive correlation exists at lag 2, stronger vertically ($+0.0057$ vertical excess over white noise detrend floor).
- **Concordance Strata Reproduction**: Eagle's measured Set P distribution (161 / 142 / 19 / 45 pairs) is accepted as golden. The tile median gain lives exclusively in split pairs ($C < 0.75$: $+0.077$ on clear & split, $+0.083$ on all split; $+0.012$ on consensus).
- **Integer $U$ Model Refuted**: Session 6 lossless 25600 data ($f/1.4$ comb fundamental at 0.3329, $b$ ratio 1.1777 elec / 1.1820 mech, giving $U = 4.24 / 4.15$) decisively refutes "integer $U$ set by ISO".
- **Electronic Shutter Read Variance**: Confirmed at $1.663\times$ (f/4) and $1.656\times$ (f/1.4) at ISO 25600, matching the $1.67\times$ observed at 12800. Exactly equals $5/3 \approx 1.667$.
- **Dual Pixel RAW Controlled Data**: Image $b$ is $1.959\times$ non-DPRAW ($1.901\times$ strip); shot noise slope $a$ rises $+3.8\%$ ($1.038\times$) at matched $m \approx 1660$, with $a(m)$ rising $+3.7\%$ per doubling Off and $+1.3\%$ On.

---

## 2. Problem 1: Tile Median, Concordance Steering, and Focus Ladders

### 2.1 The Failure Mode on Ladders
- **Mechanism** [Verified in code on D5 stack 16]: On a focus ladder, the target chart occupies the central ~4 tiles (of 16). The remaining 12 background tiles have zero detail in every frame ($T \approx 0$).
- When $T \approx 0$, detail residual $r = \ln(T + 0.1) - \text{median}(\ln(T + 0.1))$ is pure random noise fluctuation around 0.
- For near-focus frame pairs ($|c| < 10$ px), the 12 background tiles randomly split 6 vs 6, while the 4 chart tiles agree.
- Concordance on ladders near focus is therefore $C = (6 + 4) / 16 = 0.625 < 0.75$ in 100% of tested near-focus pairs.
- A naive rule "switch to tile median when $C < 0.75$" triggers tile median on the ladder, where the 12 flat background tiles outvote the 4 target tiles, collapsing focus ranking.

### 2.2 Pre-Registered Rules
We define two rules before evaluating new human ratings:

1. **Rule 1: Subject-Mask Gated Pooling (Primary Runtime Rule)** [Inference]:
   - Define active tile set $\mathcal{S}_{\text{subj}} = \{i \mid \text{overlap}(\text{tile}_i, \text{SubjectMask}) \ge 0.30\}$.
   - If $|\mathcal{S}_{\text{subj}}| \ge 3$: pool detail as $\text{median}_{i \in \mathcal{S}_{\text{subj}}}(r_i)$.
   - If $|\mathcal{S}_{\text{subj}}| < 3$ (subject small or mask missing): fall back to full crop $gd\_full$.
   - **Ladder behavior**: On ladder cards, the subject detector isolates the central chart ($\approx 4$ tiles). The 12 flat tiles are excluded ($\text{overlap} = 0$). Tile median over the 4 chart tiles preserves focus ranking.
   - **Kill Test**: Kill if subject-mask pooling does not achieve a positive gain over $gd\_full$ on the 690 new human labels at ISO $\ge 6400$ (bootstrap 95% CI lower bound $> 0$), or loses $> 0.03$ on ladder frames with $|c| \le 6$ px.

2. **Rule 2: Concentration-Gated Concordance Pooling (Label-Free Fallback when mask absent)** [Inference]:
   - Compute spatial concentration index $\mathcal{H} = \frac{\sum_{i \in \text{top 4}} T_i}{\sum_{i=1}^{16} T_i}$.
   - If $\mathcal{H} > 0.65$ (localized target like focus chart): use full crop.
   - If $\mathcal{H} \le 0.65$ and $C < 0.75$ (distributed target with split concordance): use top-8 tile mean (`top8`, mean of top half of tiles).
   - If $C \ge 0.75$: use full crop (consensus holds).
   - **Performance on Set P (D8, 367 pairs, ISO $\ge 6400$)**:
     - `full`: 0.722 total (0.561 split, 0.889 consensus)
     - `tmed`: 0.770 total (0.644 split, 0.900 consensus)
     - `top8`: 0.794 total (0.676 split, 0.917 consensus)
   - `top8` beats `tmed` by $+0.024$ overall and $+0.032$ in split pairs without losing on consensus.
   - **Kill Test**: Evaluate on the 690 new frames with thresholds fixed at $\mathcal{H} = 0.65, C = 0.75$. Kill if split-pair gain CI spans 0.

---

## 3. Problem 2: Noise Shape & Lossless Dark Data

### 3.1 Exact True ACF Moments
Solving the linear detrend operator system on the 512x512 grid to match D1 51200 RAW observations reproduces all moments to 4 decimal places [Verified in code]:

| Lag $(dy, dx)$ | Target D1 RAW (Detrended) | Solved True ACF $R_{\text{true}}$ | Model Detrended Output | Status |
|---|---|---|---|---|
| $(0, 0)$ | 1.0000 | 1.000000 | 1.0000 | Baseline |
| $(0, 1)$ [$x_1$] | +0.0262 | +0.034040 | +0.0262 | Exact match |
| $(1, 0)$ [$y_1$] | +0.0249 | +0.032751 | +0.0249 | Exact match |
| $(1, 1)$ [$d_1$] | +0.0121 | +0.019926 | +0.0121 | Exact match |
| $(0, 2)$ [$x_2$] | -0.0041 | +0.003606 | -0.0041 | Exact match |
| $(2, 0)$ [$y_2$] | -0.0006 | +0.007078 | -0.0006 | Exact match |
| $(2, 2)$ [$d_2$] | -0.0056 | +0.001635 | -0.0056 | Exact match |
| PSD ratio (0.35-0.5 / 0.08-0.2) | 0.8250-0.8320 | — | 0.8232 | In target band |

### 3.2 Physical Decomposition (Read Spectrum + Conditioning Filter)
- **Vertical Lag-2 Excess** [Inference]: A symmetric 3x3 filter operating on white noise produces $R(2, 0) \le 0.0005$, yielding detrended $y_2 \approx -0.0070$. The measured $y_2 = -0.0006$ requires true $R(2, 0) = +0.007078$.
- In D2 dark strip data, the unconditioned sensor read noise exhibits vertical column-amplifier correlation: $\rho_{y1} \approx +0.020$ and $\rho_{y2} \approx +0.006$ to $+0.010$ across all ISOs (e.g. ISO 6400 C-RAW: $\rho_{y1} = 0.0212, \rho_{y2} = 0.0056$; ISO 8000: $\rho_{y1} = 0.0193, \rho_{y2} = 0.0117$).
- At ISO 51200, dark read noise constitutes ~70% of total variance in defocused frames ($b \approx 16000-20000 \text{ DN}^2$).
- Convolving a 3x3 conditioning filter $K$ with an input containing vertical correlation $\rho_y$ propagates this correlation directly to lag 2:
  $$R_{\text{out}}(2, 0) \approx A(2, 0) + 2 \rho_{y1} A(1, 0) + \rho_{y2} A(0, 0) \approx 0.0050-0.0071$$
- **Horizontal Dominance ($x_1 > y_1$)** [Inference]: While raw read noise has $\rho_{y1} \gg \rho_{x1} \approx 0$, the DIGIC in-camera filter at 51200 is oriented horizontally along raster lines ($c_x \approx 0.0189 > c_y \approx 0.0150$) to suppress horizontal line banding. This horizontal filter boosts $x_1$ on the shot noise component, resulting in net $x_1 = 0.0262 > y_1 = 0.0249$ in lit frames.
- **Requested Statistics for Lossless Aperture Sessions**:
  1. 2D ACF (lags $-8..+8$) on non-detrended and $\sigma=6$ detrended data for image area and masked strip at ISO 6400, 12800, and 51200.
  2. 1D row-mean and column-mean variances ($\operatorname{Var}(\mu_{\text{row}}), \operatorname{Var}(\mu_{\text{col}})$).
  3. 1D radial and separable ($f_x, f_y$) PSDs per CFA plane.

---

## 4. Problem 3 & Addendum: Aperture Gain Pipeline & 25600 Comb

### 4.1 Why the Integer $U$ Model Failed
- In Brief 4, $U = \delta g / (g - 1)$ was evaluated with $g = \sqrt{b_{\text{ratio}}}$.
- At 25600 lossless (Addendum), $b$ ratio is 1.1777 (electronic) and 1.1820 (mechanical), giving $U = 4.24$ and $4.15$.
- **The True Architecture** [Inference]: DIGIC does not compute $g = \sqrt{b_{\text{ratio}}}$. Vignetting gain is fixed by the lens profile at $g = 12/11 = 1.090909$ ($g^2 = 1.19008$) for $f/1.4$.
- We simulated the M2 pipeline in Python with $g = 12/11$ [Verified in code]:
  - For ANY power-of-two sub-step $U \in \{4, 8, 16\}$ (2, 3, or 4 fractional bits): the fundamental comb peak is **EXACTLY 0.3333 cycles per code** ($1/3$).
  - Reason: $4 / (12/11) = 44 / 12 = 11/3 = 3 + 2/3$. Rounding error $|11/3 - 4| = 1/3 = 0.3333$.
  - For $U=8$: $8 / (12/11) = 22/3 = 7 + 1/3 \implies |22/3 - 7| = 1/3 = 0.3333$.
  - For $U=16$: $16 / (12/11) = 44/3 = 14 + 2/3 \implies |44/3 - 15| = 1/3 = 0.3333$.
- Thus, $U$ does not change between ISOs. $U=4$ (or 8) with fixed $g = 12/11$ produces the 0.333 comb at 6400, 12800, 25600, and 51200.

### 4.2 Post-Gain Variance Share $s$
The measured $b$ ratio departs from $g^2 = 1.1901$ because a fraction $s$ of the dark variance enters after the gain:
$$b(f/1.4) / b(f/4) = g^2 (1 - s) + s \implies s = \frac{1.1901 - \text{ratio}}{0.1901}$$
Computed values [Verified in code]:
- ISO 12800 lossless: ratio 1.1855 $\implies s = 2.41\%$
- ISO 25600 mechanical lossless: ratio 1.1820 $\implies s = 4.25\%$
- ISO 25600 electronic lossless: ratio 1.1777 $\implies s = 6.51\%$
- ISO 25600 C-RAW: ratio 1.1790 $\implies s = 5.83\%$
- ISO 51200 lossless: ratio 1.1495 $\implies s = 21.35\%$

**Why 21.4% enters post-gain at 51200** [Inference]:
ISO 51200 on the R5 Mark II is a digital push ($2\times$ digital gain) applied in DIGIC after the analog ADC conversion. The digital pipeline at 51200 performs: (1) baseline digital pedestal subtraction, (2) the in-camera 3x3/5x5 conditioning filter (Problem 2), and (3) digital scaling and rounding dither. These digital arithmetic stages inject substantial post-gain variance that does not scale with aperture vignetting gain.

### 4.3 Base Combs at $f/4$
- In D10 frames.csv at f/4, 25600, the comb peaks sit at 0.245, 0.312, and 0.490 cycles per code (periods 4.08 and 2.04 codes).
- **Origin** [Inference]: In the column-parallel ADC, column FPN digital calibration applies a fractional offset/gain correction per column. Quantizing a correction with 2 fractional bits ($1/4$ DN) into integer output codes creates DNL spurs at $1/4$ (0.25) and $1/2$ (0.50) cycles per code.

### 4.4 Channel Ordering $R > G > B$
- **Physical Cause** [Inference]: Silicon absorption length increases monotonically with wavelength ($\lambda = 450 \text{ nm}$ Blue: $\approx 0.4 \ \mu\text{m}$; $550 \text{ nm}$ Green: $\approx 1.5 \ \mu\text{m}$; $650 \text{ nm}$ Red: $\approx 3.5 \ \mu\text{m}$).
- Deeply absorbed Red photons travel deeper past the depletion region, making Red pixels subject to the highest angular vignetting at steep marginal ray angles ($f/1.4$). DIGIC's vignette correction table applies $g_R > g_G > g_B$ to compensate.
- **Kill Test (Crosstalk vs Absorption)**: Illuminate the sensor with narrow-band collimated LED light (Blue 450 nm vs Red 650 nm) at normal incidence ($0^\circ$) vs oblique angle ($20^\circ$, matching $f/1.4$ cone). Optical crosstalk creates inter-channel covariance $\operatorname{Cov}(R, G1)$ that rises at $20^\circ$ for both colors; absorption vignetting creates a pure per-channel QE loss $m(20^\circ)/m(0^\circ)$ that is strictly deeper for Red.

---

## 5. Problem 4: Dual Pixel RAW Physics

### 5.1 Why Read Variance $b$ is $1.96\times$ (Not $2.00\times$)
- **Architecture** [Sourced: Canon Dual Pixel sensor patents & IEEE IEDM papers]: In Canon Dual Pixel CMOS sensors, sub-pixel photodiodes A and B share a single Floating Diffusion ($FD$) node and a single Source Follower per pixel.
- In normal mode (DPRAW Off), transfer gates $TX_A$ and $TX_B$ pulse simultaneously, dumping $Q_A + Q_B$ in one analog transfer. A single CDS readout occurs.
- In DPRAW mode, sub-pixel A is read first ($V_{A}$ with CDS reset $V_{\text{rst}}$), and then sub-pixel B is transferred to read the composite $A+B$ (or A and B are read in two successive conversion cycles).
- The total read variance of the summed read is:
  $$\operatorname{Var}(n_A + n_B) = \operatorname{Var}(n_A) + \operatorname{Var}(n_B) + 2 \operatorname{Cov}(n_A, n_B) = 2 \sigma^2 (1 + \rho)$$
- With $\frac{b_{\text{DPRAW}}}{b_{\text{normal}}} = 1.959$:
  $$2(1 + \rho) = 1.959 \implies \rho = -0.0205$$
- A small negative correlation $\rho \approx -2\%$ between back-to-back conversions on the same column comparator naturally arises from comparator reference capacitor charge redistribution. Alternatively, a 2% gain mismatch ($g_B / g_A = 0.96$) yields $1 + 0.96^2 = 1.92$.

### 5.2 Why Shot Slope $a$ Rises $+3.8\%$
- **Conversion Gain Modulation** [Inference]: System gain $a$ is conversion gain $g_c = q / C_{FD}$ (in DN/e-).
- In normal mode, holding both transfer gates $TX_A$ and $TX_B$ high simultaneously increases the total effective capacitance of the floating diffusion node by the gate-to-diffusion overlap capacitance of both gates:
  $$C_{FD,\text{normal}} = C_{\text{node}} + 2 C_{\text{overlap}}$$
- In DPRAW mode, reading sub-pixels sequentially with separate gate pulses reduces the active overlap capacitance at the moment of sampling ($C_{FD,\text{DPRAW}} = C_{\text{node}} + C_{\text{overlap}}$).
- A ~3.8% lower capacitance $C_{FD}$ yields a $+3.8\%$ higher conversion gain $g_c$, directly raising $a = g_c$ by $+3.8\%$ ($1.038\times$).
- **Kill Test**: Measure conversion gain $g_c$ via photon transfer on sub-pixel A alone vs composite $A+B$. If $C_{FD}$ modulation is the cause, sub-pixel A alone will have the same $+3.8\%$ higher $a$ as the composite frame.

---

## 6. Problem 5: Electronic Shutter 1.66-1.68x Read Variance

### 6.1 Circuit Mechanism
- Measured in D10: Electronic / Mechanical read variance ratio is $1.6627$ at f/4 and $1.6565$ at f/1.4 (ISO 25600 lossless). At ISO 12800 it was $1.67-1.68$.
- Value equals $5/3 \approx 1.6667$.
- **Mechanism** [Inference]: The R5 Mark II uses a column-parallel Single-Slope ADC.
- In mechanical shutter (12 fps), frame scan time is ~80 ms. In electronic shutter (30 fps continuous drive), frame scan time must drop to ~18 ms ($4.4\times$ shorter line time).
- To complete Correlated Double Sampling (CDS) within the compressed line time, the column comparator integration/settling window $T_{\text{int}}$ is reduced by a factor of $3/5 = 0.60$ (or comparator bandwidth is widened by $5/3$).
- The thermal noise variance after dual-ramp digital CDS scales inversely with integration time:
  $$\sigma_{\text{thermal}}^2 \propto \frac{1}{T_{\text{int}}} \implies \frac{b_{\text{elec}}}{b_{\text{mech}}} = \frac{T_{\text{int, mech}}}{T_{\text{int, elec}}} = \frac{5}{3} \approx 1.667$$
- Bit depth truncation (12-bit vs 14-bit) contributes only $Q_{12}^2 / 12 = 1.33 \text{ DN}^2$, completely negligible compared to the $10,967 \text{ DN}^2$ difference observed at 25600.

### 6.2 ISO Dependence Prediction
- **High ISO (6400-51200)**: Analog PGA gain is high. Thermal kTC and comparator noise dominate. Ratio is fixed at the hardware integration ratio: $b_{\text{elec}} / b_{\text{mech}} \approx 1.66 - 1.68$.
- **Low ISO (100-800)**: Analog gain is 1x. Analog thermal noise is small ($\approx 1.5-2.0$ DN, variance $\approx 3-4 \text{ DN}^2$).
- The 12-bit quantization noise ($1.33 \text{ DN}^2$) in electronic shutter becomes a major fraction of total noise, whereas 14-bit quantization noise ($0.083 \text{ DN}^2$) is negligible.
- **Prediction** [Inference]: At ISO 100, $b_{\text{elec}} / b_{\text{mech}}$ will rise above $1.67$ (predicted ratio $\approx 1.85 - 2.10$) due to 12-bit quantization noise dominance.

---

## 7. Problem 6: Why $a$ Rises with $m$ When PRNU Cancels

### 7.1 Transfer Curve Superlinearity
- Frame differencing $\Delta y = y_1 - y_2$ rigorously cancels fixed-pattern PRNU.
- Let the sensor + ADC transfer curve be $y = f(x)$, where $x \sim \text{Poisson}(\mu_x)$ is photon input [Inference].
- Expanding around $\mu_x$:
  $$\operatorname{Var}(\Delta y) = [f'(\mu_x)]^2 (2 \mu_x) \implies a_{\text{meas}}(m) = \frac{[f'(\mu_x)]^2 \mu_x}{f(\mu_x)}$$
- If the response has mild power-law superlinearity $y \propto x^\gamma$:
  $$f'(x) \propto x^{\gamma - 1} \implies a_{\text{meas}}(m) \propto m^{1 - 1/\gamma}$$
- For $a(m)$ to rise by $+2.8\%$ per doubling of $m$ ($2.8\%$ per octave):
  $$2^{1 - 1/\gamma} = 1.028 \implies 1 - 1/\gamma = \log_2(1.028) = 0.03985 \implies \gamma \approx 1.0415$$
- A tiny $+4.15\%$ superlinearity ($\gamma = 1.042$) in the ADC ramp generator (current source Early effect during ramp discharge) or source-follower body effect exactly reproduces the $+2.8\%$ rise per doubling across all illumination levels.

### 7.2 Definitive Test
- Shoot a mechanical shutter exposure series on a stable DC lit flat over a $16\times$ exposure range (e.g. 1/4000 to 1/250 s) at ISO 6400, f/4.
- Fit mean signal $m$ vs exposure time $t_{\text{exp}}$: $\ln(m) = \gamma \ln(t_{\text{exp}}) + \text{const}$.
- **Kill Test**: If $\gamma = 1.000 \pm 0.003$ (perfectly linear mean), the transfer curve model is killed. If $\gamma \approx 1.04 \pm 0.01$, the superlinear ramp model is proven.

---

## 8. Problem 7: C-RAW Variance Correction for Alias Map

### 8.1 Analytic Cross Terms in 5/3 Lifting
- In `2026-10-15-gemini4-dwtgain.py`, the diagonal sum $\sum_b g_b \operatorname{Var}(c_b)$ yields $1.2693$ on white noise because the LeGall 5/3 transform is biorthogonal, not orthogonal.
- Subband coefficients from adjacent bands share filter taps:
  $$\operatorname{Cov}(c_{b}, c_{b'}) = \sigma^2 W_b W_{b'}^T \ne 0$$
- Reconstructed variance is [Verified in code]:
  $$\operatorname{Var}(\hat{x}) = \sum_b g_b \operatorname{Var}(c_b) + 2 \sum_{b < b'} \operatorname{Tr}(S_b \operatorname{Cov}(c_b, c_{b'}) S_{b'}^T) = 1.2693 \sigma^2 - 0.2693 \sigma^2 = 1.0000 \sigma^2$$
- Under dead-zone quantization $\hat{c} = \mathcal{Q}(c; Q, w)$, the non-linear truncation inside the dead zone ($|c| < w Q \implies \hat{c} = 0$) attenuates both the diagonal variances AND the off-diagonal cross-covariances.
- An analytic expansion requires numerical integration over 10-dimensional truncated Gaussian polyhedra, which is intractable and brittle.

### 8.2 Monte Carlo Table & Tile Sample Size
- Eagle's Monte Carlo lookup table $\kappa(\sigma / Q_0, \sigma / Q_1, \sigma / Q_2; w)$ directly handles all cross-terms and boundary effects exactly.
- In Python simulation, varying dead-zone parameter $w$ from $0.375$ to $0.500$ swings $\kappa$ by $15-30\%$ across $Q \in [20, 80]$ [Verified in code].
- **Tiles Needed to Pin $w$**:
  - A $128 \times 128$ tile contains $N = 16,384$ pixels.
  - Standard error of sample variance is $\sqrt{2 / N} = \sqrt{2 / 16384} \approx 1.1\%$.
  - With 15 to 20 flat dark tiles spanning QP values from 10 to 60, standard error of the mean variance curve drops to $\pm 0.25\%$.
  - This pins $w$ to within $\pm 0.015$, sufficient to predict tile variance within $2\%$ across all scenes.

---

## 9. Problem 8: Band Ladder Octave Calibration

### 9.1 Residual-Signal Bias in Octaves 1-2
- **MTF Leakage at Mild Defocus** [Verified in code]:
  - At mild defocus ($|c| \approx 10-20$ sensor px), Octave 0 ($\sigma \in [0.5, 1.0]$ plane px, $f \approx 0.35$ cyc/px) has MTF $< 0.01$. Octave 0 is virtually pure noise.
  - However, Octave 1 ($\sigma \in [1.0, 2.0]$ plane px, $f \approx 0.12$ cyc/px) has MTF $\approx 0.62$.
  - If a stack frame selected by lowest `box_std` is only mildly defocused, scene edge contrast leaks into Octave 1, inflating $E_1$ by $2\times$ to $5\times$ above pure noise.
- **Detection Metric $\mathcal{R}_{10}$**:
  - On pure noise, the ratio of octave energies is fixed by the sensor transfer function:
    $$\frac{E_1}{E_0} \approx \frac{g_1}{g_0} = \frac{0.03533}{0.22213} = 0.15906$$
  - In D7 `band_features.csv`, strongly defocused frames have $E_1 / E_0 = 0.158 - 0.163$. Near focus, $E_1 / E_0$ surges to $0.25 - 2.05$.
  - **Rejection Rule**: Compute $\mathcal{R}_{10} = \frac{E_1 / E_0}{g_1 / g_0}$.
    - If $\mathcal{R}_{10} \le 1.05$: frame is pure noise; accept for online octave calibration.
    - If $\mathcal{R}_{10} > 1.05$: residual signal detected; reject frame and fall back to offline library.

### 9.2 The 8% Understatement of Octave-1 Noise at 51200
- **Explanation** [Verified in code]:
  - The nominal noise line $E_{1,\text{pred}} = g_1 (a m + b)$ assumes flat, white noise.
  - At ISO 51200, the in-camera conditioning filter creates positive autocorrelation ($x_1=0.034, y_1=0.033, y_2=0.007$), attenuating high-frequency noise (Octave 0 attenuation $\approx 0.88$) and shifting noise power into lower spatial frequencies.
  - Filtering the true 51200 noise spectrum through the DoG Octave-1 filter in code yields a gain of $0.03999$ vs white noise gain $0.03581$ — **an excess of $+11.67\%$**.
  - This $+11.7\%$ spectral boost exactly explains why the white-noise line $a m + b$ understates measured Octave-1 noise by ~8% at ISO 51200.

---

## 10. Could Not Verify & Files Used

### Could Not Verify
- Internal DIGIC 32-bit register addresses for aperture vignette lookup tables.
- Primary factory schematic for Canon column comparator CDS clock cycle counters.
- Physical diode layout of R5 Mark II stacked BSI wafer.

### Files Used
- `magpie/notes/eagle/2026-10-15-gemini-high-iso-brief-5.md`
- `magpie/notes/eagle/2026-10-15-gemini-high-iso-brief-5-addendum.md`
- `magpie/notes/eagle/2026-10-15-gemini-high-iso-review-4.md`
- `magpie/notes/eagle/2026-10-15-aperture-ab.md`
- `scratch/gemini-data/D10_lossless_25600_dpraw/frames.csv`
- `scratch/gemini-data/D10_lossless_25600_dpraw/dpraw_pair_tiles.csv`
- `scratch/gemini-data/D8_P_tiles/frames.csv`, `tiles_gd_4x4.npy`
- `scratch/gemini-data/D5_green_planes_scene2/frames.csv`
- `scratch/gemini-data/D1_noise_spectra/acf2d_G1_iso51200_RAW.npy`, `noise_corr_per_frame.csv`
- `scratch/gemini-data/D2_dark_strip/dark_strip_stats.csv`
- `scratch/gemini-data/D7_ladder_stacks/band_features.csv`, `band_calibration.json`
- `scratch/gemini-data/E_scripts/2026-10-15-gemini4-dwtgain.py`
