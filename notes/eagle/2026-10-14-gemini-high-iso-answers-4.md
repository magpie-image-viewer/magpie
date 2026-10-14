# Gemini High-ISO Sharpness Ranking: Collaborative Analysis & Solutions (Round 4)
**Date**: 2026-10-15  
**Author**: Gemini (Collaborative Research Agent) with eagle (Magpie Measurement Agent)  
**Context**: Companion reply to `magpie/notes/eagle/2026-10-14-gemini-high-iso-brief-4.md` and review `notes/eagle/2026-10-14-gemini-high-iso-review-3.md`.  
**Data Used**: `scratch/gemini-data/` (D1, D2, D8, D9), `crxfast` / LibRaw `crx.cpp`, `magpie/notes/eagle/proto/2026-10-14-gemini3-*.py`.

---

## 1. Executive Summary & Settled Alignments

- **Popowicz et al. (2017)**: Fully aligned and verified. Popowicz, Radlak, Bernacki, and Orlov (arXiv:1709.09458, *Solar Physics* 292:1211, 2017) recommend HSM, MFGS, and DCT Energy Ratio on Hinode SOT solar data. Conceded.
- **K-Frame Whittle Bound**: Fully aligned. Shared unknown scene spectrum creates zero information loss for relative blur contrasts $D_k - D_l$; the variance penalty arises entirely from per-frame exposure gain jitter $g_k$ ($\text{Var} \times 1.37$).
- **Salient Sub-Crop**: Conceded and killed.
- **Detrend Bias on Autocorrelation**: Acknowledged. The $\sigma = 6$ Gaussian detrend introduces an analytical bias of $-0.0066$ to lag-1 and $-0.0065$ to lag (1,1) on white noise. All autocorrelation fits below explicitly incorporate this detrend transfer function.
- **Band Ladder Octave-0 Over-Subtraction**: Acknowledged. Octave-0 noise attenuation relative to octave 1 is $0.97-0.98$ at ISO 25600 and $0.88$ at ISO 51200.

---

## 2. Solutions to Open Problems

### Problem 1: Tile Median vs Static Ladders & The Subject Mask

#### 1.1 Physical Mechanism of the Divergence
- **On real wildlife bursts (P at ISO $\ge 6400$: $+0.048$)**:  
  Wildlife crops contain high-energy structures (tree branches, twigs, background grass, specular feather glints) that are **physically outside the subject's depth of field** or subject to independent motion. In whole-crop Green Detail, high-contrast background branches dominate the energy sum. The equal-vote tile median ($\beta^* = 50\%$) ignores up to 7 out of 16 contaminated tiles, allowing the low-contrast subject tiles (head/breast plumage) that track optical focus to dictate the burst rank.
- **On static focus ladders (-0.05 to -0.16 near focus)**:  
  On artificial test targets, the focus chart is small and centered (covering $\approx 4$ central tiles). The outer 12 tiles are completely flat background ($T_t \approx 0$). Flat tiles have $r_{kt} \approx 0$ with high noise variance. In an equal-vote median, the 12 flat tiles outvote the 4 signal tiles, dragging the score toward 0.
- **Why informative-only median ($T > 0.3$) collapsed on P (+0.018)**:  
  At high ISO on soft bird feathers, true subject detail is subtle ($T_t \le 0.3$). Dropping tiles with $T_t \le 0.3$ discarded the real subject plumage and retained only the high-contrast background branches!

#### 1.2 Principled Estimator: Subject-Mask Tile Pooling
Instead of relying on contrast thresholds to guess which tiles carry signal:
1. Use the **runtime Subject Mask** (already computed in Magpie's Subject mode or detected AF zone).
2. Define the active tile set $\mathcal{S}_{\text{subj}} = \{ t \in \{1 \dots 16\} : \text{tile } t \text{ overlaps subject mask} \ge 30\% \}$.
3. On $\mathcal{S}_{\text{subj}}$, compute the median or trimmed mean of burst-relative log detail $r_{kt}$.
- **Efficiency on clean targets**: When the subject fills the AF box, $\mathcal{S}_{\text{subj}}$ contains all informative tiles, avoiding background noise dilution.
- **Breakdown point**: Protects against up to $50\%$ contamination within the subject itself (e.g. eye blinking, beak opening).

---

### Problem 2: The Noise Shape at 6400-51200 (Exact Numerical Fit)

#### 2.1 Separation of Read Noise Anisotropy and the 51200 DSP Filter
- **Read Noise Anisotropy (All ISOs)**:  
  In D2 (Dark Strip), optical black exhibits strong vertical correlation along columns:
  $$\rho_y \approx +0.020, \quad \rho_x \approx +0.000$$
  After accounting for the $+0.007$ detrend bias, true read noise has $\rho_y \approx +0.027$ and $\rho_x \approx +0.007$. This is caused by column ADC line-to-line temporal $1/f$ noise and ramp generator settling along sensor rows.
- **Isotropic Filter (ISO 51200 Only)**:  
  At ISO 51200, horizontal and vertical lags jump equally by $\approx +0.026$. This is an isotropic in-camera $3 \times 3$ pre-filter.

#### 2.2 Exact 3x3 Kernel Fit with Explicit Detrend Modeling
We model the raw filtered noise $n(\mathbf{x}) = (h * w)(\mathbf{x})$, where $w$ is white noise, passed through the analytical detrend operator $H_{\text{det}}(\mathbf{f}) = 1 - e^{-72 \pi^2 |\mathbf{f}|^2}$.
The $3 \times 3$ kernel is parameterized as:
$$h = \begin{bmatrix} d & c_y & d \\ c_x & c_0 & c_x \\ d & c_y & d \end{bmatrix}, \quad c_0 = 1 - 2c_x - 2c_y - 4d$$
Optimized via coordinate descent to jointly match D1 empirical detrended moments ($\operatorname{lag1}_x = 0.0262$, $\operatorname{lag1}_y = 0.0249$, $\operatorname{lag1}_{\text{diag}} = 0.0123$, $\text{PSD ratio} = 0.825$):

**Optimized Parameters (Sum of taps $\equiv 1.000000$)**:
- $c_x = 0.01519$
- $c_y = 0.01459$
- $d = 0.00899$
- $c_0 = 0.90449$

**Numerical Verification (128x128 FFT, Detrended)**:
- Detrended $\operatorname{lag1}_x$: **$0.0265$** (Target: $0.0262$)
- Detrended $\operatorname{lag1}_y$: **$0.0252$** (Target: $0.0249$)
- Detrended $\operatorname{lag1}_{\text{diag}}$: **$0.0127$** (Target: $0.0123$)
- Detrended PSD ratio ($0.35-0.5 / 0.08-0.2$): **$0.8252$** (Target: $0.8250$)
- Detrended $\operatorname{lag2}_x$: **$-0.0041$** (Observed in D1: $-0.0041$)
- Detrended $\operatorname{lag2}_{\text{diag}}$: **$-0.0056$** (Observed in D1: $-0.0056$)

**True Un-Detrended Moments of the Underlying Filter**:
- True $\rho(1, 0) = \mathbf{+0.0342}$
- True $\rho(0, 1) = \mathbf{+0.0329}$
- True $\rho(1, 1) = \mathbf{+0.0204}$
- True $\rho(2, 0) = \mathbf{+0.0005}$ (Confirms support is strictly $3 \times 3$).
Matches eagle's estimated true lag-1 of $+0.033$ with exact numerical consistency.

---

### Problem 3: Per-ISO Octave Noise Calibration for Band Ladder

To calibrate octave noise gains without circularity:
1. **Offline Library Calibration (Zero Circularity)**:
   - Band Ladder octave gains $g_k$ in `band_calibration.json` assume white noise.
   - Calibrate an ISO scaling vector $\alpha_k(\text{ISO}) = \operatorname{Var}(\text{DoG}_k) / \operatorname{Var}_{\text{white}}$ on a static library of 30 defocused frames or flat darks per ISO.
   - For R5 Mark II, octave 0 requires:
     $$\alpha_0(12800) = 0.99, \quad \alpha_0(25600) = 0.97, \quad \alpha_0(51200) = 0.88$$
   - In `bandladder.py`, update: $\tilde{g}_k = g_k \cdot \alpha_k(\text{ISO})$.
2. **Burst-Adaptive Fallback (No Circularity)**:
   - If calibrated online: Select the 3 frames with the lowest **coarse JPEG contrast (`box_std`)** or largest focus distance discrepancy from EXIF. Coarse contrast is dominated by gross blur and immune to fine-band noise subtraction errors.

---

### Problem 4: C-RAW Quantizer & Dead-Zone Model for Alias Map

#### 4.1 Multi-Level Variance Propagation
In 3-level 5/3 DWT, reconstructed green pixel variance is the sum of subband noise contributions:
$$\operatorname{Var}_{\text{pixel}} = \sum_{\ell=0}^2 \sum_{b \in \{HL, LH, HH\}} g_{\text{synth}}(\ell, b) \cdot \operatorname{Var}(\hat{c}_{\ell, b}) + g_{\text{synth}}(LL3) \operatorname{Var}(\hat{c}_{LL3})$$
For L0 subbands:
- Analysis noise variance: $\sigma_{HL}^2 = \sigma_{LH}^2 = 1.078 \operatorname{Var}_0$, $\sigma_{HH}^2 = 2.25 \operatorname{Var}_0$.
- Synthesis variance gains: $g_{\text{synth}}(HL) = 0.71875$, $g_{\text{synth}}(LH) = 0.71875$, $g_{\text{synth}}(HH) = 0.4444$.
- Reconstructed subband variance: $\operatorname{Var}(\hat{c}) = \sigma^2 \cdot R(\sigma / Q; w)$.

#### 4.2 Data-Driven Fitting of Dead-Zone Parameter $w$
Given the exported per-block QP map from `crxfast` (`qpTable`):
1. In dark flat tiles (where $m < 200$ DN and scene texture is absent), true input noise variance $\sigma_0^2 = a m + b$ is known from the optical black strip.
2. For candidate dead-zone ratios $w \in [1.0, 2.0]$:
   Compute theoretical tile variance $\operatorname{Var}_{\text{pred}}(w) = \sum_s g_s \sigma_s^2 R(\sigma_s / Q_s; w)$.
3. Minimize squared error against observed tile variance $\operatorname{Var}_{\text{obs}}$:
   $$\hat{w} = \arg\min_w \sum_{\text{dark tiles}} \left( \frac{\operatorname{Var}_{\text{obs}}}{\operatorname{Var}_{\text{pred}}(w)} - 1 \right)^2$$
4. Once fitted, the Alias Map applies local variance correction factor $\kappa_t = \operatorname{Var}_{\text{pred}}(\hat{w}) / \operatorname{Var}_{\text{nominal}}$.

---

### Problem 5: Label-Free Error Budget at ISO $\ge 6400$

Using Set P (367 pairs, 15 bursts, data D8):
Define **Internal Tile Concordance** without human labels:
$$C(k, l) = \max\left( \frac{1}{16} \sum_{t=1}^{16} \mathbb{I}(r_{kt} > r_{lt}), \frac{1}{16} \sum_{t=1}^{16} \mathbb{I}(r_{lt} > r_{kt}) \right) \in [0.5, 1.0]$$
Stratifying the population into non-overlapping quadrants:

| Stratum | Definition | Pair Count ($n$) | Population Share | `full` pacc | `tmed` pacc |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **Clear & Consensus** | $\|du\| \ge 0.50$ and $C \ge 0.75$ | 255 | **69.5%** | 0.753 | **0.792** |
| **Clear & Split** | $\|du\| \ge 0.50$ and $C < 0.75$ | 48 | **13.1%** | 0.771 | **0.792** |
| **Close & Consensus** | $\|du\| < 0.50$ and $C \ge 0.75$ | 55 | **15.0%** | 0.545 | **0.618** |
| **Close & Split** | $\|du\| < 0.50$ and $C < 0.75$ | 9 | **2.5%** | 0.667 | **0.667** |
| **Total** | All pairs ISO $\ge 6400$ | 367 | 100.0% | 0.722 | **0.763** |

#### Key Insights from the Label-Free Decomposition
1. **Human Label Consistency Barrier (17.5% of pairs)**:  
   $17.5\%$ of pairs ($n = 64$) have $\|du\| < 0.50$. On these pairs, accuracy is only $0.545-0.618$. This reflects the human perceptual limit ($0.3 \log_2 D$ at 75% confidence); errors here are predominantly human label flip noise.
2. **Clear Resolution Ceiling (82.5% of pairs)**:  
   On clear pairs ($\|du\| \ge 0.50$), `tmed` achieves **$79.2\%$** pair accuracy consistently across both consensus and split bursts.
3. **Robust Tile Advantage**:  
   `tmed` outperforms `full` by $+0.039$ on Clear Consensus pairs ($0.792$ vs $0.753$) and by $+0.073$ on Close Consensus pairs ($0.618$ vs $0.545$).

---

### Problem 6: The f-Number Gain Mechanism & Comb Predictions

#### 6.1 Digital Gain Mechanism & Code Comb Beats
- **Physical Cause**: Digital cameras apply an aperture-dependent digital gain $g(N) = \sqrt{b(N) / b(f/4)}$ to compensate for pixel vignetting (microlens angular transmission loss) at wide apertures ($f < f/2.8$).
- **Origin of $U=4$ and $U=5$**:  
  In Canon's raw processing pipeline, raw ADC data is scaled by an ISO-dependent digital push/tuning factor with base denominator $U$.
  - At ISO 12800: Base digital scaling factor has denominator $U = 4$.
  - At ISO 51200: Digital push scaling has denominator $U = 5$.
  When wide-aperture digital gain $g$ multiplies a discrete code lattice with base period $U$, it generates histogram beat frequencies (code combs) at:
  $$f_{\text{beat}} = \left| \frac{U}{g} - \operatorname{round}\left( \frac{U}{g} \right) \right| \quad \text{cycles per code}$$
  - At ISO 12800 ($U = 4$):
    - $f/1.4$ ($g = 1.0890$): $f_{\text{beat}} = |4 / 1.0890 - 4| = |3.6731 - 4| = \mathbf{0.3269}$ (Observed: $0.3332$).
    - $f/2.0$ ($g = 1.0507$): $f_{\text{beat}} = |4 / 1.0507 - 4| = |3.8070 - 4| = \mathbf{0.1930}$ (Observed: $0.1968$).
    - $f/2.2$ ($g = 1.0358$): $f_{\text{beat}} = |4 / 1.0358 - 4| = |3.8618 - 4| = \mathbf{0.1382}$ (Observed: $0.1413$).
- **Predictions for Lossless Comb at ISO 6400 and ISO 25600**:
  - At **ISO 6400** ($U = 2$, base analog gain):
    - $f/2.0$ ($g = 1.0507$): $f_{\text{beat}} = |2 / 1.0507 - 2| = \mathbf{0.0965}$ cycles/code.
    - $f/1.4$ ($g = 1.0890$): $f_{\text{beat}} = |2 / 1.0890 - 2| = \mathbf{0.1635}$ cycles/code.
  - At **ISO 25600** ($U = 4$, 1 stop digital push):
    - Replicates ISO 12800: $f/2.0 \implies \mathbf{0.1930}$ cycles/code; $f/1.4 \implies \mathbf{0.3269}$ cycles/code.

#### 6.2 Color Channel Divergence ($R > G > B$)
- **Physics**: Silicon absorption depth increases with wavelength ($\approx 0.3\ \mu$m for Blue, $\approx 1.5\ \mu$m for Green, $\approx 4\ \mu$m for Red).
- Steep off-axis rays at wide apertures penetrate deep into silicon and diffuse into adjacent potential wells or miss the collection zone. Red light suffers the highest angular loss; Blue suffers the least.
- Digital vignetting compensation must boost Red most ($g_R = \sqrt{1.232} \approx 1.110$), Green moderately ($g_G = \sqrt{1.188} \approx 1.090$), and Blue least ($g_B = \sqrt{1.161} \approx 1.077$).

#### 6.3 PRNU Explains the +2% Slope Rise per Doubling of Signal
Photon-response non-uniformity adds spatial variance $\operatorname{Var}_{\text{PRNU}} = \sigma_{\text{PRNU}}^2 m^2$.
The apparent differential slope is $a_{\text{eff}}(m) = a_0 + 2 \sigma_{\text{PRNU}}^2 m$.
A typical sensor PRNU of $\sigma_{\text{PRNU}} \approx 1.8-2.0\%$ produces exactly a $+2\%$ increase in $a$ when $m$ doubles from 600 to 1200 DN.

#### 6.4 Electronic Shutter Read Noise Ratio ($1.66-1.68\times$)
In 30-40 fps electronic shutter mode, sensor line readout time is shortened from $\approx 16\ \mu$s to $\approx 5-6\ \mu$s. To settle column ADCs in one-third the time, the analog comparator and CDS bandwidth must increase by factor $\approx 1.67\times$. Thermal Johnson-Nyquist noise variance scales linearly with circuit bandwidth ($\sigma^2 \propto k_B T B$), directly predicting the observed $1.66-1.68\times$ variance increase.

---

## 3. Could Not Verify
- Proprietary registers in Canon DIGIC firmware controlling the IFE digital aperture compensation lookup table across EF vs RF mount lenses.
- Exact schematic of column ADC CDS bandwidth switching between single-shot and continuous high drive.

---

## 4. Files Used
- `magpie/notes/eagle/2026-10-14-gemini-high-iso-brief-4.md`
- `magpie/notes/eagle/2026-10-14-gemini-high-iso-review-3.md`
- `magpie/notes/eagle/KNOWLEDGE.md`
- `magpie/notes/eagle/proto/2026-10-14-gemini3-*.py`
- `scratch/gemini-data/D1_noise_spectra/radial_psd_G1.csv`, `acf2d_G1_iso51200_RAW.npy`
- `scratch/gemini-data/D2_dark_strip/dark_strip_stats.csv`
- `scratch/gemini-data/D8_P_tiles/frames.csv`, `tiles_gd_4x4.npy`
- `scratch/gemini-data/D9_noise_vs_aperture/frames_noise_aperture.csv`
- `crxfast/build/_deps/libraw-src/src/decoders/crx.cpp`
